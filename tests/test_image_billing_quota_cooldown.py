"""Regression tests for HTTP 402/403 billing/quota classification and backend cooldown."""

from __future__ import annotations

import base64
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest import mock

from PIL import Image

from astrbot_host.native_extensions.image_native import output_routing
from astrbot_host.native_extensions.image_native.owner import NativeImageOwner
from astrbot_host.native_extensions.image_native.types import ImageInvocation


def _make_png_bytes() -> bytes:
    buf = BytesIO()
    Image.new("RGB", (4, 4), (220, 230, 240)).save(buf, format="PNG")
    return buf.getvalue()


PNG_BYTES = _make_png_bytes()
SECRET_KEY_A = "sk-billing-test-account-alpha-0001"
SECRET_KEY_B = "sk-billing-test-account-beta-0002"

UPSTREAM_BALANCE_403_ZH = json.dumps({
    "error": {
        "code": "UPSTREAM_BALANCE_INSUFFICIENT",
        "type": "bad_response_status_code",
        "message": "[上游通道] 该模型上游供应商余额不足 (HTTP 403), 请更换其他模型或联系站方处理.",
    }
}).encode("utf-8")

UPSTREAM_BALANCE_403_EN = json.dumps({
    "error": {
        "code": "UPSTREAM_BALANCE_INSUFFICIENT",
        "type": "billing_error",
        "message": "Upstream provider balance insufficient.",
    }
}).encode("utf-8")

INSUFFICIENT_BALANCE_403_EN = json.dumps({
    "error": {
        "code": "insufficient_balance",
        "message": "Account has insufficient_balance for image generation.",
    }
}).encode("utf-8")

INSUFFICIENT_QUOTA_402 = json.dumps({
    "error": {
        "code": "insufficient_quota",
        "type": "billing_error",
        "message": "You exceeded your current quota.",
    }
}).encode("utf-8")

ENTITLEMENT_403 = json.dumps({
    "error": {
        "code": "model_not_enabled",
        "type": "permission_error",
        "message": "This API key has not enabled the requested model.",
    }
}).encode("utf-8")

CREDENTIAL_403 = json.dumps({
    "error": {
        "code": "invalid_api_key",
        "type": "authentication_error",
        "message": "Incorrect API key provided.",
    }
}).encode("utf-8")


class _FakeContent:
    def __init__(self, payload: bytes):
        self.payload = payload

    async def iter_chunked(self, size: int):
        for offset in range(0, len(self.payload), size):
            yield self.payload[offset:offset + size]


class _FakeResponse:
    def __init__(self, payload: bytes = b"", status: int = 200, headers=None):
        self.status = status
        self.content = _FakeContent(payload)
        self.headers = dict(headers or {})


class _RequestCtx:
    def __init__(self, factory):
        self.factory = factory

    async def __aenter__(self):
        val = self.factory()
        if isinstance(val, BaseException):
            raise val
        return val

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


def _b64_ok() -> _FakeResponse:
    payload = json.dumps({"data": [{"b64_json": base64.b64encode(PNG_BYTES).decode("ascii")}]})
    return _FakeResponse(payload.encode("utf-8"), status=200, headers={"Content-Type": "application/json"})


def _endpoint(endpoint_id: str, *, api_key: str = SECRET_KEY_A, model: str = "gpt-image-2.6-flare") -> dict:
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
        "base_url": f"https://{endpoint_id}.example.test/v1",
        "api_key": api_key,
        "custom_headers": {},
        "timeout_seconds": 60,
        "ratio": "",
    }


def _gen_url(endpoint_id: str) -> str:
    return f"https://{endpoint_id}.example.test/v1/images/generations"


def _settings(endpoints) -> dict:
    route_ids = [f"online:{ep['id']}" for ep in endpoints]
    return {
        "enabled": True,
        "backend": "auto",
        "endpoints": list(endpoints),
        "network": {},
        "sd_webui": {},
        "comfyui": {},
        "content_policy_fallback": False,
        "operation_routes": {"generate": list(route_ids), "edit": list(route_ids)},
    }


def _invocation(request_id: str = "req-1") -> ImageInvocation:
    return ImageInvocation(
        "scope-1",
        request_id,
        f"inv-{request_id}",
        "origin-1",
        "generate",
        "a sunny courtyard with matcha tea",
    )


class ImageBillingQuotaCooldownTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.http = _FakeHTTP()
        patcher = mock.patch.object(output_routing.aiohttp, "ClientSession", self.http.session)
        patcher.start()
        self.addCleanup(patcher.stop)

    async def test_http_403_and_402_balance_exhaustion_classified_as_billing_never_unconfirmed(self):
        cases = (
            (403, UPSTREAM_BALANCE_403_ZH, "insufficient_balance", output_routing.SCOPE_ENDPOINT),
            (403, UPSTREAM_BALANCE_403_EN, "insufficient_balance", output_routing.SCOPE_ENDPOINT),
            (403, INSUFFICIENT_BALANCE_403_EN, "insufficient_balance", output_routing.SCOPE_ACCOUNT),
            (402, INSUFFICIENT_QUOTA_402, "payment_required", output_routing.SCOPE_ACCOUNT),
        )
        for idx, (status, body, expected_reason, expected_scope) in enumerate(cases):
            with self.subTest(status=status, idx=idx):
                self.http.calls.clear()
                ep = _endpoint("relay-primary", api_key=SECRET_KEY_A)
                self.http.reply(_gen_url("relay-primary"), _FakeResponse(body, status=status))

                online = output_routing.OnlineImageBackend(ep)
                with self.assertRaises(output_routing.Rejected) as caught:
                    await online.execute(_invocation(f"cls-{idx}"), (), lambda: None)

                err = caught.exception
                self.assertFalse(err.unconfirmed)
                self.assertEqual(err.scope, expected_scope)
                self.assertEqual(err.reason, expected_reason)
                self.assertEqual(err.diagnostics[0]["reason"], expected_reason)
                self.assertEqual(err.diagnostics[0]["scope"], expected_scope)

                # Owner records definitive failed (never unknown / backend_result_unconfirmed).
                router = output_routing.OutputRoutingBackend(_settings([ep]), self.root / f"own-{idx}")
                owner = NativeImageOwner(self.root / f"owner-{idx}", router)
                op = await owner.execute(_invocation(f"own-{idx}"), before_dispatch=lambda: None)
                self.assertEqual(op["state"], "failed")
                self.assertIn(op["error"], {"native_endpoint_rejected", "native_endpoints_rejected"})
                self.assertNotEqual(op["error"], "backend_result_unconfirmed")
                self.assertEqual(op["receipt"]["diagnostics"][0]["reason"], expected_reason)

    async def test_403_balance_exhaustion_fails_over_and_cools_down_endpoint_for_subsequent_calls(self):
        clock = [2000.0]
        ep1 = _endpoint("relay-primary", api_key=SECRET_KEY_A)
        ep2 = _endpoint("backup-nai", api_key=SECRET_KEY_B)
        router = output_routing.OutputRoutingBackend(_settings([ep1, ep2]), self.root / "billing-cd")

        with mock.patch.object(output_routing.time, "monotonic", side_effect=lambda: clock[0]):
            self.http.reply(_gen_url("relay-primary"), _FakeResponse(UPSTREAM_BALANCE_403_ZH, status=403))
            self.http.reply(_gen_url("backup-nai"), _b64_ok())

            # Call 1: fails over cleanly from exhausted relay-primary to backup-nai and cools down relay-primary.
            res1 = await router.execute(_invocation("b1"), (), lambda: None)
            self.assertEqual(res1.receipt["endpoint_id"], "backup-nai")
            self.assertEqual(self.http.posted_urls(), [_gen_url("relay-primary"), _gen_url("backup-nai")])
            self.assertTrue(router._is_gateway_cooled_down("relay-primary", now=clock[0]))

            # Call 2 (8 minutes / 480s later): relay-primary is still cooled down -> backup-nai tried first,
            # zero wasted request to exhausted relay-primary!
            clock[0] += 480.0
            self.http.calls.clear()
            res2 = await router.execute(_invocation("b2"), (), lambda: None)
            self.assertEqual(res2.receipt["endpoint_id"], "backup-nai")
            self.assertEqual(self.http.posted_urls(), [_gen_url("backup-nai")])

            # Call 3 (after 600s billing cooldown expires): relay-primary is eligible again and clears cooldown on recovery.
            clock[0] += 125.0
            self.http.calls.clear()
            self.http.reply(_gen_url("relay-primary"), _b64_ok())
            res3 = await router.execute(_invocation("b3"), (), lambda: None)
            self.assertEqual(res3.receipt["endpoint_id"], "relay-primary")
            self.assertEqual(self.http.posted_urls(), [_gen_url("relay-primary")])
            self.assertFalse(router._is_gateway_cooled_down("relay-primary", now=clock[0]))

    async def test_402_payment_required_cools_down_and_skips_same_account_backup(self):
        clock = [3000.0]
        ep_a1 = _endpoint("acct-a1", api_key=SECRET_KEY_A)
        ep_a2 = _endpoint("acct-a2", api_key=SECRET_KEY_A, model="gemini-nano-banana-3")
        ep_b = _endpoint("acct-b", api_key=SECRET_KEY_B)
        router = output_routing.OutputRoutingBackend(_settings([ep_a1, ep_a2, ep_b]), self.root / "billing-402")

        with mock.patch.object(output_routing.time, "monotonic", side_effect=lambda: clock[0]):
            self.http.reply(_gen_url("acct-a1"), _FakeResponse(INSUFFICIENT_QUOTA_402, status=402))
            self.http.reply(_gen_url("acct-a2"), _b64_ok())
            self.http.reply(_gen_url("acct-b"), _b64_ok())

            res = await router.execute(_invocation("p1"), (), lambda: None)
            self.assertEqual(res.receipt["endpoint_id"], "acct-b")
            self.assertEqual(self.http.posted_urls(), [_gen_url("acct-a1"), _gen_url("acct-b")])
            self.assertTrue(router._is_gateway_cooled_down("acct-a1", now=clock[0]))

            # Call 2 within cooldown must also skip sibling acct-a2 sharing the same exhausted account!
            clock[0] += 120.0
            self.http.calls.clear()
            res2 = await router.execute(_invocation("p2"), (), lambda: None)
            self.assertEqual(res2.receipt["endpoint_id"], "acct-b")
            self.assertEqual(self.http.posted_urls(), [_gen_url("acct-b")])

            # After 600s account cooldown expires, account A routes are eligible again.
            clock[0] += 500.0
            self.http.calls.clear()
            self.http.reply(_gen_url("acct-a1"), _b64_ok())
            res3 = await router.execute(_invocation("p3"), (), lambda: None)
            self.assertEqual(res3.receipt["endpoint_id"], "acct-a1")
            self.assertEqual(self.http.posted_urls(), [_gen_url("acct-a1")])

    async def test_upstream_channel_403_switches_to_same_relay_sibling_and_cools_only_broken_endpoint(self):
        clock = [4000.0]
        ep_a1 = _endpoint("relay-gpt", api_key=SECRET_KEY_A, model="gpt-image-2.6-flare")
        ep_a2 = _endpoint("relay-gem", api_key=SECRET_KEY_A, model="gemini-nano-banana-3")
        ep_b = _endpoint("backup-other", api_key=SECRET_KEY_B)
        router = output_routing.OutputRoutingBackend(_settings([ep_a1, ep_a2, ep_b]), self.root / "upstream-403")

        with mock.patch.object(output_routing.time, "monotonic", side_effect=lambda: clock[0]):
            self.http.reply(_gen_url("relay-gpt"), _FakeResponse(UPSTREAM_BALANCE_403_ZH, status=403))
            self.http.reply(_gen_url("relay-gem"), _b64_ok())
            self.http.reply(_gen_url("backup-other"), _b64_ok())

            # Call 1: relay-gpt upstream channel is out of balance -> immediately switches to healthy
            # sibling relay-gem on the same relay API key without cooling the whole relay account.
            res1 = await router.execute(_invocation("u1"), (), lambda: None)
            self.assertEqual(res1.receipt["endpoint_id"], "relay-gem")
            self.assertEqual(self.http.posted_urls(), [_gen_url("relay-gpt"), _gen_url("relay-gem")])
            self.assertTrue(router._is_gateway_cooled_down("relay-gpt", now=clock[0]))
            self.assertEqual(router._account_cooldowns, {})

            # Call 2 within 600s: relay-gpt is demoted, relay-gem is tried first directly.
            clock[0] += 300.0
            self.http.calls.clear()
            res2 = await router.execute(_invocation("u2"), (), lambda: None)
            self.assertEqual(res2.receipt["endpoint_id"], "relay-gem")
            self.assertEqual(self.http.posted_urls(), [_gen_url("relay-gem")])

    async def test_401_and_credential_or_bare_billing_403_never_misclassified_as_insufficient_balance(self):
        # 1) HTTP 401 mentioning "billing" stays unauthorized (never insufficient_balance).
        body_401 = json.dumps({
            "error": {
                "code": "invalid_api_key",
                "message": "Invalid API key - check your billing & API settings.",
            }
        }).encode("utf-8")
        self.assertFalse(output_routing.is_billing_quota_refusal(401, body_401.decode("utf-8")))
        ep401 = _endpoint("auth-401", api_key=SECRET_KEY_A)
        self.http.reply(_gen_url("auth-401"), _FakeResponse(body_401, status=401))
        with self.assertRaises(output_routing.Rejected) as err_401:
            await output_routing.OnlineImageBackend(ep401).execute(_invocation("a401"), (), lambda: None)
        self.assertEqual(err_401.exception.reason, "unauthorized")
        self.assertEqual(err_401.exception.scope, output_routing.SCOPE_ACCOUNT)

        # 2) HTTP 403 credential error mentioning "billing portal" or even "insufficient_balance" stays forbidden.
        body_403_cred = json.dumps({
            "error": {
                "code": "invalid_api_key",
                "message": "verify key in billing portal (insufficient_balance check skipped)",
            }
        }).encode("utf-8")
        self.assertFalse(output_routing.is_billing_quota_refusal(403, body_403_cred.decode("utf-8")))
        ep403_cred = _endpoint("cred-403-billing", api_key=SECRET_KEY_A)
        self.http.reply(_gen_url("cred-403-billing"), _FakeResponse(body_403_cred, status=403))
        with self.assertRaises(output_routing.Rejected) as err_403_cred:
            await output_routing.OnlineImageBackend(ep403_cred).execute(_invocation("a403c"), (), lambda: None)
        self.assertEqual(err_403_cred.exception.reason, "forbidden")
        self.assertEqual(err_403_cred.exception.scope, output_routing.SCOPE_ACCOUNT)

        # 3) HTTP 403 with bare "billing" support boilerplate is NOT classified as balance exhaustion.
        body_403_docs = json.dumps({
            "error": {
                "code": "policy_error",
                "message": "Account suspended for billing policy violation; visit billing docs.",
            }
        }).encode("utf-8")
        self.assertFalse(output_routing.is_billing_quota_refusal(403, body_403_docs.decode("utf-8")))
        ep403_docs = _endpoint("docs-403", api_key=SECRET_KEY_A)
        self.http.reply(_gen_url("docs-403"), _FakeResponse(body_403_docs, status=403))
        with self.assertRaises(output_routing.Rejected) as err_403_docs:
            await output_routing.OnlineImageBackend(ep403_docs).execute(_invocation("a403d"), (), lambda: None)
        self.assertEqual(err_403_docs.exception.reason, "forbidden")

        # 4) Non-402/403 statuses (400, 422, 429, 500) never trigger is_billing_quota_refusal.
        for status in (400, 401, 422, 429, 500):
            with self.subTest(status=status):
                self.assertFalse(output_routing.is_billing_quota_refusal(status, "insufficient_balance"))

    async def test_retry_after_http_date_parsing_and_clamping(self):
        future = datetime.now(timezone.utc) + timedelta(seconds=900)
        http_date = format_datetime(future, usegmt=True)
        resp = _FakeResponse(b"", status=402, headers={"Retry-After": http_date})
        parsed_header = output_routing._retry_after(resp)
        self.assertTrue(parsed_header.isdigit())
        self.assertGreaterEqual(int(parsed_header), 895)
        self.assertLessEqual(int(parsed_header), 905)

        cd_direct = output_routing._account_cooldown_seconds(http_date)
        self.assertGreaterEqual(cd_direct, 895.0)
        self.assertLessEqual(cd_direct, 905.0)

        far_future = format_datetime(datetime.now(timezone.utc) + timedelta(hours=3), usegmt=True)
        self.assertEqual(output_routing._account_cooldown_seconds(far_future), 1800.0)
        self.assertEqual(output_routing._gateway_cooldown_seconds(far_future), 180.0)

        past_date = format_datetime(datetime.now(timezone.utc) - timedelta(seconds=30), usegmt=True)
        self.assertEqual(output_routing._account_cooldown_seconds(past_date), 60.0)
        self.assertEqual(output_routing._gateway_cooldown_seconds(past_date), 30.0)

        # Invalid/garbage Retry-After headers are safely discarded and fall back to defaults.
        bad_resp = _FakeResponse(b"", status=402, headers={"Retry-After": "not-a-valid-date"})
        self.assertEqual(output_routing._retry_after(bad_resp), "")
        self.assertEqual(output_routing._account_cooldown_seconds("not-a-valid-date"), 600.0)

    async def test_account_cooldown_clamping_and_non_billing_403_isolation(self):
        self.assertEqual(output_routing._account_cooldown_seconds(""), 600.0)
        self.assertEqual(output_routing._account_cooldown_seconds("15"), 60.0)
        self.assertEqual(output_routing._account_cooldown_seconds("900"), 900.0)
        self.assertEqual(output_routing._account_cooldown_seconds("9999"), 1800.0)

        # Entitlement 403 and credential 403 stay distinct from billing exhaustion.
        ep1 = _endpoint("ent-ep", api_key=SECRET_KEY_A)
        self.http.reply(_gen_url("ent-ep"), _FakeResponse(ENTITLEMENT_403, status=403))
        online_ent = output_routing.OnlineImageBackend(ep1)
        with self.assertRaises(output_routing.Rejected) as err_ent:
            await online_ent.execute(_invocation("e1"), (), lambda: None)
        self.assertEqual(err_ent.exception.reason, "forbidden")
        self.assertEqual(err_ent.exception.scope, output_routing.SCOPE_ENDPOINT)

        ep2 = _endpoint("cred-ep", api_key=SECRET_KEY_A)
        self.http.reply(_gen_url("cred-ep"), _FakeResponse(CREDENTIAL_403, status=403))
        online_cred = output_routing.OnlineImageBackend(ep2)
        with self.assertRaises(output_routing.Rejected) as err_cred:
            await online_cred.execute(_invocation("c1"), (), lambda: None)
        self.assertEqual(err_cred.exception.reason, "forbidden")
        self.assertEqual(err_cred.exception.scope, output_routing.SCOPE_ACCOUNT)


if __name__ == "__main__":
    unittest.main()
