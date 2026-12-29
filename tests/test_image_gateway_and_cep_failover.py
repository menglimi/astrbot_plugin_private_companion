"""Regression tests for reverse-proxy/CDN HTML gateway failover, connect-error
failover, per-endpoint gateway cooldown demotion, and CEP v2 extension_request
multi-route failover.
"""

from __future__ import annotations

import asyncio
import base64
import json
import ssl
import unittest
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

import aiohttp
from aiohttp.client_reqrep import ConnectionKey
from PIL import Image

from astrbot_host.native_extensions.image_native import output_routing
from astrbot_host.native_extensions.image_native.owner import NativeImageOwner
from astrbot_host.native_extensions.image_native.types import (
    ImageInvocation,
    NativeImageError,
)

def _make_png_bytes() -> bytes:
    buf = BytesIO()
    Image.new("RGB", (4, 4), (240, 240, 240)).save(buf, format="PNG")
    return buf.getvalue()


PNG_BYTES = _make_png_bytes()
PROMPT_TEXT = "a calm coastal train station at dawn, watercolor style"
SECRET_KEY_A = "sk-synthetic-account-alpha-0001"
SECRET_KEY_B = "sk-synthetic-account-beta-0002"

CLOUDFLARE_502_HTML = (
    b'<!DOCTYPE html>\n'
    b'<!--[if lt IE 7]> <html class="no-js ie6 oldie" lang="en-US"> <![endif]-->\n'
    b'<html class="no-js" lang="en-US"><head><title>relay.example.test | 502: Bad gateway</title></head>\n'
    b'<body><div id="cf-wrapper"><div id="cf-error-details"><h1>Bad gateway</h1>'
    b'<p>Cloudflare Ray ID: 1234567890abcdef</p></div></div></body></html>'
)
NGINX_503_HTML = (
    b"<html><head><title>503 Service Temporarily Unavailable</title></head>"
    b"<body><center><h1>503 Service Temporarily Unavailable</h1></center>"
    b"<hr><center>nginx/1.26.0</center></body></html>"
)
CLOUDFLARE_522_HTML = (
    b"<!DOCTYPE html><html><head><title>522 Connection timed out</title></head>"
    b"<body><div class='cf-error-details'>Connection timed out</div></body></html>"
)
ORIGIN_JSON_500 = json.dumps({
    "error": {"code": "server_error", "type": "server_error", "message": "internal worker crash"}
}).encode("utf-8")
ORIGIN_JSON_502 = json.dumps({
    "error": {"code": "bad_gateway", "type": "upstream_error", "message": "origin proxy error"}
}).encode("utf-8")
ORIGIN_JSON_504 = json.dumps({
    "error": {"code": "gateway_timeout", "type": "timeout_error", "message": "origin generation timed out"}
}).encode("utf-8")
CONTENT_400_JSON = json.dumps({
    "error": {
        "code": "content_policy_violation",
        "type": "invalid_request_error",
        "message": "Your request was rejected by the safety system.",
    }
}).encode("utf-8")
BILLING_402_JSON = json.dumps({
    "error": {
        "code": "insufficient_quota",
        "type": "billing_error",
        "message": "Insufficient credit balance on this relay account.",
    }
}).encode("utf-8")
ENTITLEMENT_403_JSON = json.dumps({
    "error": {
        "code": "model_not_enabled",
        "type": "permission_error",
        "message": "This API key has not enabled the requested model.",
    }
}).encode("utf-8")
BAD_PARAM_400_JSON = json.dumps({
    "error": {
        "code": "invalid_value",
        "type": "invalid_request_error",
        "param": "quality",
        "message": "quality 'standard' is not supported",
    }
}).encode("utf-8")
RATE_429_JSON = json.dumps({
    "error": {"code": "rate_limit_exceeded", "type": "rate_limit_error", "message": "too many requests"}
}).encode("utf-8")


def _conn_key(host: str = "primary.example.test") -> ConnectionKey:
    return ConnectionKey(
        host=host,
        port=443,
        is_ssl=True,
        ssl=True,
        proxy=None,
        proxy_auth=None,
        proxy_headers_hash=None,
    )


class _FakeContent:
    def __init__(self, payload: bytes, *, error: BaseException | None = None):
        self.payload = payload
        self.error = error

    async def iter_chunked(self, size: int):
        if self.error is not None:
            raise self.error
        for offset in range(0, len(self.payload), size):
            yield self.payload[offset:offset + size]


class _FakeResponse:
    def __init__(self, payload: bytes = b"", status: int = 200, headers=None, *,
                 read_error: BaseException | None = None):
        self.status = status
        self.content = _FakeContent(payload, error=read_error)
        self.headers = dict(headers or {})


class _RequestCtx:
    def __init__(self, factory):
        self.factory = factory

    async def __aenter__(self):
        result = self.factory()
        if isinstance(result, BaseException):
            raise result
        return result

    async def __aexit__(self, *exc_info):
        return False


class _FakeSession:
    def __init__(self, http):
        self.http = http

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc_info):
        return False

    def post(self, url, **kwargs):
        return _RequestCtx(lambda: self.http.respond("POST", url, kwargs))

    def get(self, url, **kwargs):
        return _RequestCtx(lambda: self.http.respond("GET", url, kwargs))


class _FakeHTTP:
    def __init__(self):
        self.calls: list[dict] = []
        self.replies: dict[str, object] = {}

    def reply(self, url: str, value):
        self.replies[url] = value

    def session(self, *, timeout=None, trust_env=None):
        return _FakeSession(self)

    def respond(self, method: str, url: str, kwargs: dict):
        self.calls.append({"method": method.upper(), "url": url, "kwargs": kwargs})
        value = self.replies.get(url)
        if value is None:
            raise AssertionError(f"unexpected {method} {url}: {sorted(self.replies)}")
        value = value(url, kwargs) if callable(value) else value
        if isinstance(value, BaseException):
            raise value
        return value

    def posted_urls(self) -> list[str]:
        return [call["url"] for call in self.calls if call["method"] == "POST"]


class _RecordingForm:
    def __init__(self):
        self.fields = []

    def add_field(self, name, value, *, filename=None, content_type=None):
        self.fields.append({"name": name, "value": value, "filename": filename, "content_type": content_type})


def _b64_ok() -> _FakeResponse:
    payload = json.dumps({"data": [{"b64_json": base64.b64encode(PNG_BYTES).decode("ascii")}]})
    return _FakeResponse(payload.encode("utf-8"), status=200, headers={"Content-Type": "application/json"})


def _endpoint(
    endpoint_id: str,
    *,
    host: str | None = None,
    model: str = "gpt-image-2.6-flare",
    api_key: str = SECRET_KEY_A,
) -> dict:
    resolved_host = host or f"{endpoint_id}.example.test"
    return {
        "id": endpoint_id,
        "name": endpoint_id,
        "enabled": True,
        "platform": "openai",
        "model": model,
        "width": 1024,
        "height": 1024,
        "size_label": "1024x1024",
        "quality": "",
        "response_format": "",
        "max_reference_images": 4,
        "base_url": f"https://{resolved_host}/v1",
        "api_key": api_key,
        "custom_headers": {},
        "timeout_seconds": 60,
        "ratio": "",
    }


def _gen_url(endpoint_id: str, *, host: str | None = None) -> str:
    resolved_host = host or f"{endpoint_id}.example.test"
    return f"https://{resolved_host}/v1/images/generations"


def _settings(endpoints, routes=None, *, content_policy_fallback: bool = False,
              timeout_failover: bool = False) -> dict:
    route_ids = list(routes) if routes is not None else [f"online:{ep['id']}" for ep in endpoints]
    return {
        "enabled": True,
        "backend": "auto",
        "endpoints": list(endpoints),
        "network": {},
        "sd_webui": {},
        "comfyui": {},
        "content_policy_fallback": content_policy_fallback,
        "timeout_failover": timeout_failover,
        "operation_routes": {"generate": list(route_ids), "edit": list(route_ids)},
    }


def _invocation(*, request_id: str = "req-1", extension_request: bool = False) -> ImageInvocation:
    envelope = {"extension_request": True} if extension_request else {}
    return ImageInvocation(
        "scope-1",
        request_id,
        f"inv-{request_id}",
        "origin-1",
        "generate",
        PROMPT_TEXT,
        envelope=envelope,
    )


class _BaseFailoverCase(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.http = _FakeHTTP()
        for patch in (
            mock.patch.object(output_routing.aiohttp, "ClientSession", self.http.session),
            mock.patch.object(output_routing.aiohttp, "FormData", _RecordingForm),
        ):
            patch.start()
            self.addCleanup(patch.stop)


class GatewayHtmlAndConnectFailoverTests(_BaseFailoverCase):
    async def test_cloudflare_and_nginx_html_gateway_errors_fail_over_to_backup(self):
        cases = (
            (502, CLOUDFLARE_502_HTML, {"Content-Type": "text/html; charset=UTF-8", "Retry-After": "60"}),
            (503, NGINX_503_HTML, {"content-type": "text/html", "retry-after": "45"}),
            (522, CLOUDFLARE_522_HTML, {}),
            (521, b"<!DOCTYPE html><html><title>521 Web server is down</title></html>", {}),
            (523, b"<html><body><h1>523 Origin Is Unreachable</h1><center>cloudflare</center></body></html>", {}),
            (525, b"<html><body><h1>525 SSL Handshake Failed</h1></body></html>", {"Content-Type": "text/html"}),
            (526, b"<html><body><h1>526 Invalid SSL Certificate</h1></body></html>", {"Content-Type": "text/html"}),
            (530, b"<html><body><h1>530 Origin DNS Error</h1></body></html>", {"Content-Type": "text/html"}),
        )
        for index, (status, body, headers) in enumerate(cases):
            with self.subTest(status=status):
                self.http.calls.clear()
                ep1 = _endpoint("primary")
                ep2 = _endpoint("backup", model="gpt-image-2.6-flare-upscale", api_key=SECRET_KEY_B)
                self.http.reply(_gen_url("primary"), _FakeResponse(body, status=status, headers=headers))
                self.http.reply(_gen_url("backup"), _b64_ok())

                # Direct OnlineImageBackend classification check
                online = output_routing.OnlineImageBackend(ep1)
                with self.assertRaises(output_routing.Rejected) as caught:
                    await online.execute(_invocation(request_id=f"cls-{index}"), (), lambda: None)
                err = caught.exception
                self.assertTrue(err.switchable)
                self.assertFalse(err.unconfirmed)
                self.assertEqual(err.kind, output_routing.REJECTED_UNAVAILABLE)
                self.assertEqual(err.scope, output_routing.SCOPE_ENDPOINT)
                self.assertEqual(err.reason, "gateway_unavailable")
                diag = err.diagnostics[0]
                self.assertEqual(diag["status"], status)
                self.assertEqual(diag["reason"], "gateway_unavailable")
                self.assertIs(diag["submitted"], False)
                self.assertIs(diag["may_be_billed"], False)
                self.assertIs(diag["retryable"], True)

                # Full multi-route failover check
                self.http.calls.clear()
                router = output_routing.OutputRoutingBackend(_settings([ep1, ep2]), self.root / f"gw-{index}")
                result = await router.execute(_invocation(request_id=f"route-{index}"), (), lambda: None)
                self.assertEqual(result.images, (PNG_BYTES,))
                self.assertEqual(result.receipt["endpoint_id"], "backup")
                self.assertEqual(self.http.posted_urls(), [_gen_url("primary"), _gen_url("backup")])

    async def test_origin_json_5xx_and_504_stay_unconfirmed_and_never_fail_over(self):
        cases = (
            (500, ORIGIN_JSON_500, {"Content-Type": "application/json"}),
            (502, ORIGIN_JSON_502, {"Content-Type": "application/json"}),
            (502, ORIGIN_JSON_502, {}),
            (502, ORIGIN_JSON_502, {"Content-Type": "text/html"}),
            (502, b"plain text upstream proxy failure", {"Content-Type": "text/plain"}),
            (504, ORIGIN_JSON_504, {"Content-Type": "application/json"}),
            (504, b"<!DOCTYPE html><html><title>504 Gateway Timeout</title></html>", {"Content-Type": "text/html"}),
            (500, b"<!DOCTYPE html><html><title>500 Internal Server Error</title></html>", {"Content-Type": "text/html"}),
        )
        for index, (status, body, headers) in enumerate(cases):
            with self.subTest(status=status, ct=headers.get("Content-Type", "")):
                self.http.calls.clear()
                ep1 = _endpoint("primary")
                ep2 = _endpoint("backup", api_key=SECRET_KEY_B)
                self.http.reply(_gen_url("primary"), _FakeResponse(body, status=status, headers=headers))
                self.http.reply(_gen_url("backup"), _b64_ok())

                router = output_routing.OutputRoutingBackend(_settings([ep1, ep2]), self.root / f"orig-{index}")
                owner = NativeImageOwner(self.root / f"owner-orig-{index}", router)
                op = await owner.execute(_invocation(request_id=f"orig-{index}"), before_dispatch=lambda: None)

                self.assertEqual(op["state"], "unknown")
                self.assertEqual(op["error"], "backend_result_unconfirmed")
                self.assertEqual(self.http.posted_urls(), [_gen_url("primary")])

    async def test_mid_response_timeout_and_server_disconnect_stay_unconfirmed(self):
        for index, exc in enumerate((
            asyncio.TimeoutError(),
            aiohttp.ServerDisconnectedError("upstream closed mid-response"),
        )):
            with self.subTest(error=type(exc).__name__):
                self.http.calls.clear()
                ep1 = _endpoint("primary")
                ep2 = _endpoint("backup", api_key=SECRET_KEY_B)
                self.http.reply(_gen_url("primary"), exc)
                self.http.reply(_gen_url("backup"), _b64_ok())

                router = output_routing.OutputRoutingBackend(_settings([ep1, ep2]), self.root / f"mid-{index}")
                with self.assertRaises(NativeImageError) as caught:
                    await router.execute(_invocation(request_id=f"mid-{index}"), (), lambda: None)
                self.assertTrue(caught.exception.unconfirmed)
                self.assertEqual(caught.exception.code, "backend_result_unconfirmed")
                self.assertEqual(self.http.posted_urls(), [_gen_url("primary")])

    async def test_connect_phase_errors_fail_over_cleanly_to_backup(self):
        key = _conn_key("primary.example.test")
        connect_errors = (
            aiohttp.ClientConnectorError(key, OSError("connection refused")),
            aiohttp.ClientProxyConnectionError(key, OSError("proxy tunnel failed")),
            aiohttp.ClientConnectorSSLError(key, ssl.SSLError("handshake failed")),
        )
        for index, exc in enumerate(connect_errors):
            with self.subTest(error=type(exc).__name__):
                self.http.calls.clear()
                ep1 = _endpoint("primary")
                ep2 = _endpoint("backup", api_key=SECRET_KEY_B)
                self.http.reply(_gen_url("primary"), exc)
                self.http.reply(_gen_url("backup"), _b64_ok())

                online = output_routing.OnlineImageBackend(ep1)
                with self.assertRaises(output_routing.Rejected) as caught:
                    await online.execute(_invocation(request_id=f"conn-cls-{index}"), (), lambda: None)
                err = caught.exception
                self.assertTrue(err.switchable)
                self.assertFalse(err.unconfirmed)
                self.assertEqual(err.reason, "connect_error")
                self.assertEqual(err.kind, output_routing.REJECTED_UNAVAILABLE)
                self.assertEqual(err.scope, output_routing.SCOPE_ENDPOINT)
                diag = err.diagnostics[0]
                self.assertIs(diag["submitted"], False)
                self.assertIs(diag["may_be_billed"], False)
                self.assertEqual(diag["failure_stage"], "connect")
                self.assertIs(diag["retryable"], True)

                self.http.calls.clear()
                router = output_routing.OutputRoutingBackend(_settings([ep1, ep2]), self.root / f"conn-{index}")
                result = await router.execute(_invocation(request_id=f"conn-{index}"), (), lambda: None)
                self.assertEqual(result.images, (PNG_BYTES,))
                self.assertEqual(result.receipt["endpoint_id"], "backup")
                self.assertEqual(self.http.posted_urls(), [_gen_url("primary"), _gen_url("backup")])

    async def test_gateway_html_error_redacts_secrets_and_prompts(self):
        ep1 = _endpoint("primary", api_key=SECRET_KEY_A)
        dirty_html = (
            f"<!DOCTYPE html><html><body>502 Bad Gateway key={SECRET_KEY_A} "
            f"prompt={PROMPT_TEXT}</body></html>"
        ).encode("utf-8")
        self.http.reply(_gen_url("primary"), _FakeResponse(
            dirty_html, status=502, headers={"Content-Type": "text/html"},
        ))
        online = output_routing.OnlineImageBackend(ep1)
        with self.assertRaises(output_routing.Rejected) as caught:
            await online.execute(_invocation(), (), lambda: None)
        detail = caught.exception.diagnostics[0]["detail"]
        self.assertLessEqual(len(detail), output_routing.MAX_ERROR_DETAIL_CHARS)
        self.assertNotIn(SECRET_KEY_A, detail)
        self.assertNotIn(PROMPT_TEXT, detail)


class GatewayCooldownDemotionTests(_BaseFailoverCase):
    async def test_retry_after_cooldown_demotes_broken_route_and_still_tries_last_and_clears_on_recovery(self):
        clock = [1000.0]
        ep1 = _endpoint("primary")
        ep2 = _endpoint("backup", api_key=SECRET_KEY_B)
        router = output_routing.OutputRoutingBackend(_settings([ep1, ep2]), self.root / "cooldown")

        with mock.patch.object(output_routing.time, "monotonic", side_effect=lambda: clock[0]):
            # Call 1: primary returns Cloudflare HTML 502 with Retry-After: 90 -> fails over to backup.
            self.http.reply(_gen_url("primary"), _FakeResponse(
                CLOUDFLARE_502_HTML, status=502, headers={"Content-Type": "text/html", "Retry-After": "90"},
            ))
            self.http.reply(_gen_url("backup"), _b64_ok())
            res1 = await router.execute(_invocation(request_id="c1"), (), lambda: None)
            self.assertEqual(res1.receipt["endpoint_id"], "backup")
            self.assertEqual(self.http.posted_urls(), [_gen_url("primary"), _gen_url("backup")])

            # Call 2 (30s later, still within 90s cooldown): backup is tried FIRST; primary is NOT hit!
            clock[0] += 30.0
            self.http.calls.clear()
            res2 = await router.execute(_invocation(request_id="c2"), (), lambda: None)
            self.assertEqual(res2.receipt["endpoint_id"], "backup")
            self.assertEqual(self.http.posted_urls(), [_gen_url("backup")])

            # Call 3 (still within cooldown): backup now fails with HTML 503, primary has recovered ->
            # demoted primary is STILL tried last (never blackholed!) and succeeds, clearing primary cooldown!
            clock[0] += 10.0
            self.http.calls.clear()
            self.http.reply(_gen_url("backup"), _FakeResponse(
                NGINX_503_HTML, status=503, headers={"Content-Type": "text/html", "Retry-After": "60"},
            ))
            self.http.reply(_gen_url("primary"), _b64_ok())
            res3 = await router.execute(_invocation(request_id="c3"), (), lambda: None)
            self.assertEqual(res3.receipt["endpoint_id"], "primary")
            self.assertEqual(self.http.posted_urls(), [_gen_url("backup"), _gen_url("primary")])

            # Call 4: primary's cooldown was cleared on success (while backup is now cooled down) ->
            # primary is immediately tried first!
            clock[0] += 5.0
            self.http.calls.clear()
            res4 = await router.execute(_invocation(request_id="c4"), (), lambda: None)
            self.assertEqual(res4.receipt["endpoint_id"], "primary")
            self.assertEqual(self.http.posted_urls(), [_gen_url("primary")])

    async def test_cooldown_duration_clamps_retry_after_and_expires_cleanly(self):
        self.assertEqual(output_routing._gateway_cooldown_seconds(""), 60.0)
        self.assertEqual(output_routing._gateway_cooldown_seconds("5"), 30.0)
        self.assertEqual(output_routing._gateway_cooldown_seconds("75"), 75.0)
        self.assertEqual(output_routing._gateway_cooldown_seconds("9999"), 180.0)

        clock = [500.0]
        ep1 = _endpoint("primary")
        ep2 = _endpoint("backup", api_key=SECRET_KEY_B)
        router = output_routing.OutputRoutingBackend(_settings([ep1, ep2]), self.root / "clamp")

        with mock.patch.object(output_routing.time, "monotonic", side_effect=lambda: clock[0]):
            # Retry-After: 5 clamps to 30s.
            self.http.reply(_gen_url("primary"), _FakeResponse(
                CLOUDFLARE_502_HTML, status=502, headers={"Content-Type": "text/html", "Retry-After": "5"},
            ))
            self.http.reply(_gen_url("backup"), _b64_ok())
            await router.execute(_invocation(request_id="cl1"), (), lambda: None)

            # At +29s, primary is still demoted.
            clock[0] += 29.0
            self.http.calls.clear()
            await router.execute(_invocation(request_id="cl2"), (), lambda: None)
            self.assertEqual(self.http.posted_urls(), [_gen_url("backup")])

            # At +31s, cooldown has expired -> primary is tried first again!
            clock[0] += 2.0
            self.http.calls.clear()
            self.http.reply(_gen_url("primary"), _b64_ok())
            res = await router.execute(_invocation(request_id="cl3"), (), lambda: None)
            self.assertEqual(res.receipt["endpoint_id"], "primary")
            self.assertEqual(self.http.posted_urls(), [_gen_url("primary")])

    async def test_connect_error_activates_default_cooldown_demotion(self):
        clock = [200.0]
        ep1 = _endpoint("primary")
        ep2 = _endpoint("backup", api_key=SECRET_KEY_B)
        router = output_routing.OutputRoutingBackend(_settings([ep1, ep2]), self.root / "conn-cd")

        with mock.patch.object(output_routing.time, "monotonic", side_effect=lambda: clock[0]):
            self.http.reply(
                _gen_url("primary"),
                aiohttp.ClientConnectorError(_conn_key("primary.example.test"), OSError("refused")),
            )
            self.http.reply(_gen_url("backup"), _b64_ok())
            res1 = await router.execute(_invocation(request_id="cd1"), (), lambda: None)
            self.assertEqual(res1.receipt["endpoint_id"], "backup")

            clock[0] += 15.0
            self.http.calls.clear()
            res2 = await router.execute(_invocation(request_id="cd2"), (), lambda: None)
            self.assertEqual(res2.receipt["endpoint_id"], "backup")
            self.assertEqual(self.http.posted_urls(), [_gen_url("backup")])


class CepExtensionRequestFailoverTests(_BaseFailoverCase):
    async def test_extension_request_fails_over_on_429_400_403_html502_and_connect_error(self):
        scenarios = (
            ("rate_429", _FakeResponse(RATE_429_JSON, status=429, headers={"Retry-After": "15"})),
            ("shape_400", _FakeResponse(BAD_PARAM_400_JSON, status=400)),
            ("entitlement_403", _FakeResponse(ENTITLEMENT_403_JSON, status=403)),
            ("html_502", _FakeResponse(
                CLOUDFLARE_502_HTML, status=502, headers={"Content-Type": "text/html", "Retry-After": "60"},
            )),
            ("connect_err", aiohttp.ClientConnectorError(_conn_key("primary.example.test"), OSError("refused"))),
        )
        for name, first_reply in scenarios:
            with self.subTest(scenario=name):
                self.http.calls.clear()
                ep1 = _endpoint("primary", api_key=SECRET_KEY_A)
                ep2 = _endpoint("backup", model="gpt-image-2.6-flare-upscale", api_key=SECRET_KEY_B)
                self.http.reply(_gen_url("primary"), first_reply)
                self.http.reply(_gen_url("backup"), _b64_ok())

                router = output_routing.OutputRoutingBackend(_settings([ep1, ep2]), self.root / f"ext-{name}")
                owner = NativeImageOwner(self.root / f"owner-ext-{name}", router)
                op = await owner.execute(
                    _invocation(request_id=f"cep-{name}", extension_request=True),
                    before_dispatch=lambda: None,
                )

                self.assertEqual(op["state"], "succeeded")
                self.assertEqual(op["receipt"]["backend"]["endpoint_id"], "backup")
                self.assertEqual(self.http.posted_urls(), [_gen_url("primary"), _gen_url("backup")])

    async def test_extension_request_distinct_account_402_failover_skips_same_key(self):
        ep_a1 = _endpoint("acct-a1", api_key=SECRET_KEY_A)
        ep_a2 = _endpoint("acct-a2", model="gemini-nano-banana-3", api_key=SECRET_KEY_A)
        ep_b = _endpoint("acct-b", model="gpt-image-2.6-flare", api_key=SECRET_KEY_B)
        self.http.reply(_gen_url("acct-a1"), _FakeResponse(BILLING_402_JSON, status=402))
        self.http.reply(_gen_url("acct-a2"), _b64_ok())
        self.http.reply(_gen_url("acct-b"), _b64_ok())

        router = output_routing.OutputRoutingBackend(_settings([ep_a1, ep_a2, ep_b]), self.root / "ext-402")
        owner = NativeImageOwner(self.root / "owner-ext-402", router)
        op = await owner.execute(
            _invocation(request_id="cep-402", extension_request=True),
            before_dispatch=lambda: None,
        )

        self.assertEqual(op["state"], "succeeded")
        self.assertEqual(op["receipt"]["backend"]["endpoint_id"], "acct-b")
        self.assertEqual(self.http.posted_urls(), [_gen_url("acct-a1"), _gen_url("acct-b")])

    async def test_extension_request_content_policy_fallback_hits_heterogeneous_route(self):
        ep1 = _endpoint("primary", model="gpt-image-2.6-flare", api_key=SECRET_KEY_A)
        ep1_same = _endpoint("primary-up", model="gpt-image-2.6-flare-超分", api_key=SECRET_KEY_B)
        ep_hetero = _endpoint("hetero", model="gemini-nano-banana-3", api_key=SECRET_KEY_B)
        self.http.reply(_gen_url("primary"), _FakeResponse(CONTENT_400_JSON, status=400))
        self.http.reply(_gen_url("primary-up"), _b64_ok())
        self.http.reply(_gen_url("hetero"), _b64_ok())

        router = output_routing.OutputRoutingBackend(
            _settings([ep1, ep1_same, ep_hetero], content_policy_fallback=True),
            self.root / "ext-policy",
        )
        owner = NativeImageOwner(self.root / "owner-ext-policy", router)
        op = await owner.execute(
            _invocation(request_id="cep-policy", extension_request=True),
            before_dispatch=lambda: None,
        )

        self.assertEqual(op["state"], "succeeded")
        self.assertEqual(op["receipt"]["backend"]["endpoint_id"], "hetero")
        self.assertEqual(self.http.posted_urls(), [_gen_url("primary"), _gen_url("hetero")])

    async def test_extension_request_all_routes_confirmed_failed_marks_unbilled_diagnostics(self):
        ep1 = _endpoint("primary", api_key=SECRET_KEY_A)
        ep2 = _endpoint("backup", api_key=SECRET_KEY_B)
        self.http.reply(_gen_url("primary"), _FakeResponse(
            CLOUDFLARE_502_HTML, status=502, headers={"Content-Type": "text/html", "Retry-After": "60"},
        ))
        self.http.reply(_gen_url("backup"), _FakeResponse(
            NGINX_503_HTML, status=503, headers={"Content-Type": "text/html"},
        ))

        router = output_routing.OutputRoutingBackend(_settings([ep1, ep2]), self.root / "ext-all-fail")
        owner = NativeImageOwner(self.root / "owner-ext-all-fail", router)
        op = await owner.execute(
            _invocation(request_id="cep-all-fail", extension_request=True),
            before_dispatch=lambda: None,
        )

        self.assertEqual(op["state"], "failed")
        self.assertEqual(op["error"], "native_endpoints_rejected")
        diags = op["receipt"]["diagnostics"]
        self.assertEqual(len(diags), 2)
        for diag in diags:
            self.assertIs(diag["submitted"], False)
            self.assertIs(diag["may_be_billed"], False)
            self.assertEqual(diag["reason"], "gateway_unavailable")

    async def test_extension_request_still_aborts_on_unconfirmed_origin_5xx_or_billed_flag(self):
        ep1 = _endpoint("primary", api_key=SECRET_KEY_A)
        ep2 = _endpoint("backup", api_key=SECRET_KEY_B)
        self.http.reply(_gen_url("primary"), _FakeResponse(
            ORIGIN_JSON_502, status=502, headers={"Content-Type": "application/json"},
        ))
        self.http.reply(_gen_url("backup"), _b64_ok())

        router = output_routing.OutputRoutingBackend(_settings([ep1, ep2]), self.root / "ext-unconfirmed")
        owner = NativeImageOwner(self.root / "owner-ext-unconfirmed", router)
        op = await owner.execute(
            _invocation(request_id="cep-unconfirmed", extension_request=True),
            before_dispatch=lambda: None,
        )
        self.assertEqual(op["state"], "unknown")
        self.assertEqual(op["error"], "backend_result_unconfirmed")
        self.assertEqual(self.http.posted_urls(), [_gen_url("primary")])

        # Defensive check: a Rejected explicitly flagged may_be_billed=True must NEVER fail over.
        class _BilledRejectedBackend:
            operations = ("generate",)
            config = {"id": "custom-billed"}

            async def execute(self, invocation, references, before_dispatch):
                await before_dispatch()
                raise output_routing.Rejected(
                    "native_endpoint_rejected",
                    endpoint_id="custom-billed",
                    status=400,
                    reason="bad_request",
                    switchable=True,
                    submitted=True,
                    may_be_billed=True,
                )

        router2 = output_routing.OutputRoutingBackend(_settings([ep2]), self.root / "ext-billed-guard")
        with mock.patch.object(
            router2,
            "_route_entries",
            return_value=[("online:custom-billed", _BilledRejectedBackend()),
                          ("online:backup", output_routing.OnlineImageBackend(ep2))],
        ):
            self.http.calls.clear()
            with self.assertRaises(NativeImageError) as caught:
                await router2.execute(
                    _invocation(request_id="cep-billed-guard", extension_request=True),
                    (),
                    lambda: None,
                )
            self.assertTrue(caught.exception.unconfirmed)
            self.assertEqual(self.http.posted_urls(), [])

    async def test_503_json_upstream_overloaded_fails_over_and_preserves_failover_diagnostics(self):
        ep1 = _endpoint("primary", api_key=SECRET_KEY_A)
        ep2 = _endpoint("secondary", api_key=SECRET_KEY_B)
        ep3 = _endpoint("tertiary", api_key="sk-synthetic-account-gamma-0003")
        overload_503 = json.dumps({
            "error": {
                "code": "UPSTREAM_OVERLOADED",
                "type": "api_error",
                "message": "[上游拥挤] 当前模型处于高峰期或上游负载过高 (HTTP 503), 请稍后重试或切换其他模型.",
            }
        }).encode("utf-8")
        self.http.reply(_gen_url("primary"), _FakeResponse(
            CLOUDFLARE_502_HTML, status=502, headers={"Content-Type": "text/html", "Retry-After": "60"},
        ))
        self.http.reply(_gen_url("secondary"), _FakeResponse(
            overload_503, status=503, headers={"Content-Type": "application/json"},
        ))
        self.http.reply(_gen_url("tertiary"), _b64_ok())

        router = output_routing.OutputRoutingBackend(_settings([ep1, ep2, ep3]), self.root / "ext-503-overload")
        owner = NativeImageOwner(self.root / "owner-ext-503-overload", router)
        op = await owner.execute(
            _invocation(request_id="cep-503-overload", extension_request=True),
            before_dispatch=lambda: None,
        )

        self.assertEqual(op["state"], "succeeded")
        self.assertEqual(self.http.posted_urls(), [_gen_url("primary"), _gen_url("secondary"), _gen_url("tertiary")])
        self.assertEqual(op["receipt"]["backend"]["route_id"], "online:tertiary")
        self.assertEqual(op["receipt"]["backend"]["endpoint_id"], "tertiary")
        self.assertNotIn("diagnostics", op["receipt"]["backend"])
        self.assertTrue(router._is_gateway_cooled_down("primary"))
        self.assertTrue(router._is_gateway_cooled_down("secondary"))

    async def test_generic_json_503_remains_unconfirmed_and_preserves_prior_route_diagnostics(self):
        ep1 = _endpoint("primary", api_key=SECRET_KEY_A)
        ep2 = _endpoint("secondary", api_key=SECRET_KEY_B)
        ep3 = _endpoint("tertiary", api_key="sk-synthetic-account-gamma-0003")
        generic_503 = json.dumps({"error": {"message": "internal server error"}}).encode("utf-8")
        self.http.reply(_gen_url("primary"), _FakeResponse(
            CLOUDFLARE_502_HTML, status=502, headers={"Content-Type": "text/html"},
        ))
        self.http.reply(_gen_url("secondary"), _FakeResponse(
            generic_503, status=503, headers={"Content-Type": "application/json"},
        ))
        self.http.reply(_gen_url("tertiary"), _b64_ok())

        router = output_routing.OutputRoutingBackend(_settings([ep1, ep2, ep3]), self.root / "ext-503-generic")
        owner = NativeImageOwner(self.root / "owner-ext-503-generic", router)
        op = await owner.execute(
            _invocation(request_id="cep-503-generic", extension_request=True),
            before_dispatch=lambda: None,
        )

        self.assertEqual(op["state"], "unknown")
        self.assertEqual(op["error"], "backend_result_unconfirmed")
        self.assertEqual(self.http.posted_urls(), [_gen_url("primary"), _gen_url("secondary")])
        diags = op["receipt"].get("diagnostics") or []
        self.assertEqual([d["endpoint_id"] for d in diags], ["primary", "secondary"])
        self.assertEqual([d["status"] for d in diags], [502, 503])


class TimeoutCooldownAndOptInFailoverTests(_BaseFailoverCase):
    async def test_default_timeout_preserves_fence_and_activates_cooldown_for_next_call(self):
        clock = [300.0]
        ep1 = _endpoint("starbridge-gpt26-flare", api_key=SECRET_KEY_A)
        ep2 = _endpoint("hajimi-gpt26-flare", api_key=SECRET_KEY_B)
        router = output_routing.OutputRoutingBackend(_settings([ep1, ep2]), self.root / "to-default")
        owner = NativeImageOwner(self.root / "owner-to-default", router)

        with mock.patch.object(output_routing.time, "monotonic", side_effect=lambda: clock[0]):
            self.http.reply(_gen_url("starbridge-gpt26-flare"), asyncio.TimeoutError())
            self.http.reply(_gen_url("hajimi-gpt26-flare"), _b64_ok())

            op1 = await owner.execute(_invocation(request_id="to-1", extension_request=True), before_dispatch=lambda: None)
            self.assertEqual(op1["state"], "unknown")
            self.assertEqual(op1["error"], "backend_result_unconfirmed")
            self.assertEqual(self.http.posted_urls(), [_gen_url("starbridge-gpt26-flare")])
            self.assertTrue(router._is_gateway_cooled_down("starbridge-gpt26-flare"))
            self.assertEqual(
                output_routing.safe_image_failure_reason(op1["receipt"].get("diagnostics")),
                "timeout",
            )

            # Subsequent call within cooldown routes directly to healthy standby first.
            clock[0] += 15.0
            self.http.calls.clear()
            op2 = await owner.execute(_invocation(request_id="to-2", extension_request=True), before_dispatch=lambda: None)
            self.assertEqual(op2["state"], "succeeded")
            self.assertEqual(op2["receipt"]["backend"]["endpoint_id"], "hajimi-gpt26-flare")
            self.assertEqual(self.http.posted_urls(), [_gen_url("hajimi-gpt26-flare")])

    async def test_opt_in_timeout_failover_switches_to_next_distinct_route_without_retrying_same_endpoint(self):
        clock = [400.0]
        ep1 = _endpoint("starbridge-gpt26-flare", api_key=SECRET_KEY_A)
        ep2 = _endpoint("hajimi-gpt26-flare", api_key=SECRET_KEY_B)
        router = output_routing.OutputRoutingBackend(
            _settings([ep1, ep2], timeout_failover=True),
            self.root / "to-optin",
        )
        owner = NativeImageOwner(self.root / "owner-to-optin", router)

        with mock.patch.object(output_routing.time, "monotonic", side_effect=lambda: clock[0]):
            self.http.reply(_gen_url("starbridge-gpt26-flare"), asyncio.TimeoutError())
            self.http.reply(_gen_url("hajimi-gpt26-flare"), _b64_ok())

            op = await owner.execute(_invocation(request_id="to-opt-1", extension_request=True), before_dispatch=lambda: None)
            self.assertEqual(op["state"], "succeeded")
            self.assertEqual(op["receipt"]["backend"]["route_id"], "online:hajimi-gpt26-flare")
            self.assertEqual(op["receipt"]["backend"]["endpoint_id"], "hajimi-gpt26-flare")
            self.assertEqual(
                self.http.posted_urls(),
                [_gen_url("starbridge-gpt26-flare"), _gen_url("hajimi-gpt26-flare")],
            )
            self.assertTrue(router._is_gateway_cooled_down("starbridge-gpt26-flare"))

            # When all distinct routes time out, state stays unknown (never refunds/retries same endpoint).
            self.http.calls.clear()
            self.http.reply(_gen_url("hajimi-gpt26-flare"), asyncio.TimeoutError())
            op_all = await owner.execute(_invocation(request_id="to-opt-2", extension_request=True), before_dispatch=lambda: None)
            self.assertEqual(op_all["state"], "unknown")
            self.assertEqual(op_all["error"], "backend_result_unconfirmed")
            self.assertEqual(len(self.http.posted_urls()), 2)
            self.assertEqual(len(set(self.http.posted_urls())), 2)
            self.assertEqual(
                output_routing.safe_image_failure_reason(op_all["receipt"].get("diagnostics")),
                "timeout",
            )

    def test_timeout_failover_configuration_defaults_false_and_validates_bool(self):
        from types import SimpleNamespace
        from astrbot_host.native_extensions.image_native import output_configuration

        class _Cfg(dict):
            def save_config(self):
                pass

        provider = SimpleNamespace(
            _closed=False,
            owner=SimpleNamespace(_tasks=set(), backend=None),
            task_timeout_seconds=lambda: 180.0,
            wait_budget_seconds=180.0,
        )
        plugin = SimpleNamespace(data_dir=str(self.root / "cfg"), config=_Cfg(), _native_v2_provider=provider, context=None)
        initial = output_configuration.public_configuration(plugin)
        self.assertIs(initial["settings"]["timeout_failover"], False)
        saved = output_configuration.save_configuration(plugin, initial["revision"], {"timeout_failover": True})
        self.assertIs(saved["settings"]["timeout_failover"], True)
        with self.assertRaises(NativeImageError):
            output_configuration.save_configuration(plugin, saved["revision"], {"timeout_failover": "yes"})
        reverted = output_configuration.save_configuration(plugin, saved["revision"], {"timeout_failover": False})
        self.assertIs(reverted["settings"]["timeout_failover"], False)

    def test_safe_image_failure_reason_redacts_urls_and_secrets(self):
        dirty = [{
            "endpoint_id": "relay-x",
            "status": 0,
            "reason": "transport_error",
            "detail": f"TimeoutError at https://secret.relay.invalid/v1?key={SECRET_KEY_A}",
            "scope": "unconfirmed",
        }]
        token = output_routing.safe_image_failure_reason(dirty, fallback_code="backend_result_unconfirmed")
        self.assertEqual(token, "timeout")
        self.assertNotIn(SECRET_KEY_A, token)
        self.assertNotIn("https://", token)


if __name__ == "__main__":
    unittest.main()
