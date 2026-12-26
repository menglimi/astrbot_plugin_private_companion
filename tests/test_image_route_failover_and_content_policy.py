"""Regression tests for image route failover, account isolation and content-policy fallback."""

from __future__ import annotations

import base64
import json
import unittest
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
from unittest import mock
from unittest.mock import AsyncMock

from PIL import Image

from astrbot_host.native_extensions.image_native import output_configuration, output_routing
from astrbot_host.native_extensions.image_native.adapter import NativeImageProvider, scope_key
from astrbot_host.native_extensions.image_native.nai_backend import NAIImageBackend
from astrbot_host.native_extensions.image_native.owner import NativeImageOwner
from astrbot_host.native_extensions.image_native.types import (
    ImageInvocation,
    NativeImageError,
)
from companion_v2.conversation.tool_failures import (
    IMAGE_CONTENT_POLICY_DETAIL,
    failure_guidance,
    retry_disposition_for,
)

def _make_png_bytes() -> bytes:
    buf = BytesIO()
    Image.new("RGB", (4, 4), (240, 240, 240)).save(buf, format="PNG")
    return buf.getvalue()


PNG_BYTES = _make_png_bytes()

CONTENT_400_BODY = json.dumps({
    "error": {
        "code": "content_policy_violation",
        "type": "invalid_request_error",
        "message": "[400] The request did not pass the content check. Request ID: req-secret-9981",
    }
}).encode("utf-8")

BILLING_402_BODY = json.dumps({
    "error": {
        "code": "insufficient_quota",
        "type": "billing_error",
        "message": "Insufficient balance on this relay account.",
    }
}).encode("utf-8")

AUTH_401_BODY = json.dumps({
    "error": {
        "code": "invalid_api_key",
        "type": "authentication_error",
        "message": "Incorrect API key provided.",
    }
}).encode("utf-8")

ENTITLEMENT_403_BODY = json.dumps({
    "error": {
        "code": "model_not_enabled",
        "type": "permission_error",
        "message": "This API key has not enabled the requested model.",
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
    return _FakeResponse(payload.encode("utf-8"), status=200)


def _endpoint(
    endpoint_id: str,
    *,
    model: str,
    host: str,
    api_key: str,
    custom_headers: dict | None = None,
) -> dict:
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
        "base_url": f"https://{host}/v1",
        "api_key": api_key,
        "custom_headers": dict(custom_headers or {}),
        "timeout_seconds": 60,
        "ratio": "",
    }


def _gen_url(host: str) -> str:
    return f"https://{host}/v1/images/generations"


def _make_nai_context(tmp_dir: Path, *, captured_requests: list[dict] | None = None):
    out_file = tmp_dir / "nai_out.png"
    out_file.write_bytes(PNG_BYTES)

    async def _generate(_owner, req):
        if captured_requests is not None:
            captured_requests.append(dict(req))
        return {
            "handled": True,
            "image_path": str(out_file),
            "metadata": {"effective_negative": req.get("negative", "")},
        }

    api = NS(
        status=lambda: {
            "call_mode": "openai",
            "reference_supported": True,
            "api_profile": "relay",
            "default_model": "nai-diffusion-5-curated",
            "default_style": "custom",
            "default_size": "832x1216",
            "prompt_format": "nai tag模式",
            "reference_mode": "director",
            "operations": ["generate", "edit"],
        },
        capability_status=lambda _owner: {"available": True, "reason": "ready", "operations": ["generate", "edit"]},
        generate_for_companion=AsyncMock(side_effect=_generate),
    )
    metadata = NS(activated=True, star_cls=NS(extension_api=api))
    return NS(get_registered_star=lambda _name: metadata), api


class RouteFamilyAndAccountFingerprintTests(unittest.TestCase):
    def test_content_route_family_groups_same_model_variants_and_separates_heterogeneous_routes(self):
        ep_flare = output_routing.OnlineImageBackend(
            _endpoint("relay-a", model="gpt-image-2.6-flare", host="a.example.test", api_key="sk-a")
        )
        ep_upscale = output_routing.OnlineImageBackend(
            _endpoint("relay-b", model="gpt-image-2.6-flare-超分", host="b.example.test", api_key="sk-b")
        )
        ep_sunburst = output_routing.OnlineImageBackend(
            _endpoint("relay-c", model="openai/gpt-image-2.6-sunburst:hd", host="c.example.test", api_key="sk-c")
        )
        ep_nb3 = output_routing.OnlineImageBackend(
            _endpoint("relay-d", model="gemini-nano-banana-3", host="b.example.test", api_key="sk-b")
        )
        ep_nb3_2k = output_routing.OnlineImageBackend(
            _endpoint("relay-e", model="gemini-nano-banana-3-2k", host="d.example.test", api_key="sk-d")
        )
        ep_gpt1 = output_routing.OnlineImageBackend(
            _endpoint("relay-f", model="gpt-image-1-mini", host="a.example.test", api_key="sk-a")
        )
        nai = NAIImageBackend(None, Path("."))
        comfy = NS(name="comfyui", config={"id": "comfyui"})

        self.assertEqual(output_routing.content_route_family(ep_flare), "online:gpt-image-2.6")
        self.assertEqual(output_routing.content_route_family(ep_upscale), "online:gpt-image-2.6")
        self.assertEqual(output_routing.content_route_family(ep_sunburst), "online:gpt-image-2.6")
        self.assertEqual(output_routing.content_route_family(ep_nb3), "online:gemini-nano-banana")
        self.assertEqual(output_routing.content_route_family(ep_nb3_2k), "online:gemini-nano-banana")
        self.assertEqual(output_routing.content_route_family(ep_gpt1), "online:gpt-image")
        self.assertEqual(output_routing.content_route_family(nai), "nai")

        with mock.patch.object(output_routing, "NativeTransportBackend", type(comfy)):
            self.assertEqual(output_routing.content_route_family(comfy), "local:comfyui")

    def test_account_fingerprint_isolates_distinct_keys_and_never_exposes_plaintext(self):
        secret_a = "sk-relay-alpha-secret-token"
        secret_b = "sk-relay-beta-secret-token"
        ep_a1 = output_routing.OnlineImageBackend(
            _endpoint("a1", model="m1", host="a1.example.test", api_key=secret_a)
        )
        ep_a2 = output_routing.OnlineImageBackend(
            _endpoint("a2", model="m2", host="a2.example.test", api_key=secret_a)
        )
        ep_b = output_routing.OnlineImageBackend(
            _endpoint("b1", model="m1", host="b.example.test", api_key=secret_b)
        )
        ep_nokey_1 = output_routing.OnlineImageBackend(
            _endpoint("n1", model="m1", host="host1.example.test", api_key="")
        )
        ep_nokey_2 = output_routing.OnlineImageBackend(
            _endpoint("n2", model="m1", host="host2.example.test", api_key="")
        )
        nai = NAIImageBackend(None, Path("."))

        fp_a1 = output_routing.account_fingerprint(ep_a1)
        fp_a2 = output_routing.account_fingerprint(ep_a2)
        fp_b = output_routing.account_fingerprint(ep_b)

        self.assertEqual(fp_a1, fp_a2)
        self.assertNotEqual(fp_a1, fp_b)
        self.assertNotIn(secret_a, repr(fp_a1))
        self.assertNotIn(secret_b, repr(fp_b))
        self.assertNotEqual(
            output_routing.account_fingerprint(ep_nokey_1),
            output_routing.account_fingerprint(ep_nokey_2),
        )
        self.assertEqual(output_routing.account_fingerprint(nai), ("nai",))
        self.assertNotEqual(fp_a1, output_routing.account_fingerprint(nai))


class ContentPolicyFallbackConfigTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)

        class _Config(dict):
            def save_config(self):
                pass

        self.plugin = NS(
            config=_Config({"native_v2": {"enabled": False, "backend": "auto"}}),
            data_dir=self.temp.name,
            context=None,
            _native_v2_provider=NS(
                owner=NS(_tasks={}, backend=None),
                _closed=False,
                task_timeout_seconds=lambda: 120,
                wait_budget_seconds=120,
            ),
        )

    def test_default_is_false_and_persists_across_partial_updates(self):
        initial = output_configuration.public_configuration(self.plugin)
        self.assertIs(initial["settings"]["content_policy_fallback"], False)

        first_save = output_configuration.save_configuration(
            self.plugin, initial["revision"], initial["settings"],
        )
        self.assertIs(first_save["settings"]["content_policy_fallback"], False)

        roundtrip = output_configuration.save_configuration(
            self.plugin, first_save["revision"], first_save["settings"],
        )
        self.assertEqual(roundtrip["revision"], first_save["revision"])
        self.assertIs(roundtrip["settings"]["content_policy_fallback"], False)

        enabled = output_configuration.save_configuration(
            self.plugin, roundtrip["revision"], {"content_policy_fallback": True},
        )
        self.assertIs(enabled["settings"]["content_policy_fallback"], True)

        unrelated = output_configuration.save_configuration(
            self.plugin, enabled["revision"], {"network": {"use_environment_proxy": True}},
        )
        self.assertIs(unrelated["settings"]["content_policy_fallback"], True)

        with self.assertRaises(NativeImageError) as caught:
            output_configuration.save_configuration(
                self.plugin, unrelated["revision"], {"content_policy_fallback": "yes"},
            )
        self.assertEqual(caught.exception.code, "invalid_configuration")

        disabled = output_configuration.save_configuration(
            self.plugin, unrelated["revision"], {"content_policy_fallback": False},
        )
        self.assertIs(disabled["settings"]["content_policy_fallback"], False)


class FailoverRoutingBehaviorTests(unittest.IsolatedAsyncioTestCase):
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

    def _base_config(self, endpoints, routes, *, content_policy_fallback=False):
        return {
            "enabled": True,
            "backend": "auto",
            "endpoints": endpoints,
            "network": {},
            "sd_webui": {},
            "comfyui": {},
            "content_policy_fallback": content_policy_fallback,
            "operation_routes": {"generate": list(routes), "edit": list(routes)},
        }

    def _invocation(self, *, online_style_prefix="", base_prompt="1girl, solo, blue eyes, smiling"):
        online_positive = f"{online_style_prefix}{base_prompt}"
        return ImageInvocation(
            "scope-1",
            "req-1",
            "inv-1",
            "origin-1",
            "generate",
            base_prompt,
            envelope={
                "image_prompt": {"positive": online_positive, "negative": "bad anatomy"},
                "nai_prompt": {"positive": base_prompt, "negative": "lowres", "negative_mode": "merge"},
            },
        )

    async def test_default_content_policy_fallback_false_keeps_upstream_stop_contract(self):
        ep_a = _endpoint("relay-a", model="gpt-image-2.6-flare", host="a.example.test", api_key="sk-a")
        ep_nb3 = _endpoint("relay-nb3", model="gemini-nano-banana-3", host="b.example.test", api_key="sk-b")
        self.http.reply(_gen_url("a.example.test"), _FakeResponse(CONTENT_400_BODY, status=400))
        self.http.reply(_gen_url("b.example.test"), _b64_ok())

        cfg = self._base_config(
            [ep_a, ep_nb3],
            ["online:relay-a", "online:relay-nb3"],
            content_policy_fallback=False,
        )
        backend = output_routing.OutputRoutingBackend(cfg, self.root / "t1")
        with self.assertRaises(NativeImageError) as caught:
            await backend.execute(self._invocation(), (), lambda: None)

        self.assertEqual(caught.exception.code, "native_endpoint_rejected")
        self.assertFalse(caught.exception.unconfirmed)
        self.assertEqual(self.http.posted_urls(), [_gen_url("a.example.test")])
        self.assertEqual(caught.exception.diagnostics[0]["scope"], output_routing.SCOPE_CONTENT)

    async def test_content_policy_fallback_true_skips_same_family_and_hits_heterogeneous_online(self):
        ep_a = _endpoint("relay-a", model="gpt-image-2.6-flare", host="a.example.test", api_key="sk-a")
        ep_b = _endpoint("relay-b", model="gpt-image-2.6-flare-超分", host="b.example.test", api_key="sk-b")
        ep_nb3 = _endpoint("relay-nb3", model="gemini-nano-banana-3", host="c.example.test", api_key="sk-b")

        self.http.reply(_gen_url("a.example.test"), _FakeResponse(CONTENT_400_BODY, status=400))
        self.http.reply(_gen_url("b.example.test"), _b64_ok())
        self.http.reply(_gen_url("c.example.test"), _b64_ok())

        cfg = self._base_config(
            [ep_a, ep_b, ep_nb3],
            ["online:relay-a", "online:relay-b", "online:relay-nb3"],
            content_policy_fallback=True,
        )
        backend = output_routing.OutputRoutingBackend(cfg, self.root / "t2")
        result = await backend.execute(self._invocation(), (), lambda: None)

        self.assertEqual(result.receipt["endpoint_id"], "relay-nb3")
        self.assertEqual(
            self.http.posted_urls(),
            [_gen_url("a.example.test"), _gen_url("c.example.test")],
        )

    async def test_content_policy_fallback_to_nai_isolates_online_style_prompt(self):
        ep_a = _endpoint("relay-a", model="gpt-image-2.6-flare", host="a.example.test", api_key="sk-a")
        ep_b = _endpoint("relay-b", model="gpt-image-2.6-sunburst", host="b.example.test", api_key="sk-b")
        ep_nb3 = _endpoint("relay-nb3", model="gemini-nano-banana-3", host="c.example.test", api_key="sk-b")

        self.http.reply(_gen_url("a.example.test"), _FakeResponse(CONTENT_400_BODY, status=400))
        self.http.reply(_gen_url("b.example.test"), _b64_ok())
        self.http.reply(_gen_url("c.example.test"), _FakeResponse(CONTENT_400_BODY, status=400))

        captured_nai: list[dict] = []
        nai_ctx, _ = _make_nai_context(self.root, captured_requests=captured_nai)
        style_prefix = "Painterly natural-language cinematic illustration style; avoid plastic glow. "
        base_prompt = "1girl, solo, white coat, gentle smile, anime style"

        cfg = self._base_config(
            [ep_a, ep_b, ep_nb3],
            ["online:relay-a", "online:relay-b", "online:relay-nb3", "nai"],
            content_policy_fallback=True,
        )
        backend = output_routing.OutputRoutingBackend(cfg, self.root / "t3", context=nai_ctx)
        result = await backend.execute(
            self._invocation(online_style_prefix=style_prefix, base_prompt=base_prompt),
            (),
            lambda: None,
        )

        self.assertEqual(result.receipt["backend"], "nai")
        self.assertEqual(
            self.http.posted_urls(),
            [_gen_url("a.example.test"), _gen_url("c.example.test")],
        )
        self.assertEqual(len(captured_nai), 1)
        self.assertEqual(captured_nai[0]["prompt_text"], base_prompt)
        self.assertNotIn("Painterly natural-language", captured_nai[0]["prompt_text"])
        self.assertEqual(captured_nai[0]["negative"], "lowres")
        self.assertEqual(captured_nai[0]["negative_mode"], "merge")

    async def test_content_policy_fallback_records_skipped_same_family_when_all_routes_refuse(self):
        ep_a = _endpoint("relay-a", model="gpt-image-2.6-flare", host="a.example.test", api_key="sk-a")
        ep_b = _endpoint("relay-b", model="gpt-image-2.6-flare-超分", host="b.example.test", api_key="sk-b")
        ep_nb3 = _endpoint("relay-nb3", model="gemini-nano-banana-3", host="c.example.test", api_key="sk-b")

        self.http.reply(_gen_url("a.example.test"), _FakeResponse(CONTENT_400_BODY, status=400))
        self.http.reply(_gen_url("c.example.test"), _FakeResponse(CONTENT_400_BODY, status=400))

        cfg = self._base_config(
            [ep_a, ep_b, ep_nb3],
            ["online:relay-a", "online:relay-b", "online:relay-nb3"],
            content_policy_fallback=True,
        )
        backend = output_routing.OutputRoutingBackend(cfg, self.root / "t4")
        with self.assertRaises(NativeImageError) as caught:
            await backend.execute(self._invocation(), (), lambda: None)

        self.assertEqual(caught.exception.code, "native_endpoints_rejected")
        self.assertEqual(
            self.http.posted_urls(),
            [_gen_url("a.example.test"), _gen_url("c.example.test")],
        )
        diags = caught.exception.diagnostics
        self.assertEqual(len(diags), 3)
        self.assertEqual(diags[0]["endpoint_id"], "relay-a")
        self.assertEqual(diags[0]["scope"], output_routing.SCOPE_CONTENT)
        self.assertEqual(diags[1]["endpoint_id"], "relay-b")
        self.assertEqual(diags[1]["reason"], "skipped_same_content_family")
        self.assertEqual(diags[1]["detail"], "family=online:gpt-image-2.6")
        self.assertEqual(diags[1]["scope"], output_routing.SCOPE_CONTENT)
        self.assertEqual(diags[2]["endpoint_id"], "relay-nb3")
        self.assertEqual(diags[2]["scope"], output_routing.SCOPE_CONTENT)

    async def test_account_refusal_fails_over_across_independent_accounts_and_skips_same_account(self):
        ep_a = _endpoint("relay-a", model="gpt-image-2.6-flare", host="a.example.test", api_key="sk-account-a")
        ep_b1 = _endpoint("relay-b1", model="gpt-image-2.6-flare", host="b.example.test", api_key="sk-account-b")
        ep_b2 = _endpoint("relay-b2", model="gemini-nano-banana-3", host="b.example.test", api_key="sk-account-b")

        self.http.reply(_gen_url("a.example.test"), _FakeResponse(BILLING_402_BODY, status=402))
        self.http.reply(_gen_url("b.example.test"), _b64_ok())

        cfg = self._base_config(
            [ep_a, ep_b1, ep_b2],
            ["online:relay-a", "online:relay-b1", "online:relay-b2"],
            content_policy_fallback=False,
        )
        backend = output_routing.OutputRoutingBackend(cfg, self.root / "t5")
        result = await backend.execute(self._invocation(), (), lambda: None)

        self.assertEqual(result.receipt["endpoint_id"], "relay-b1")
        self.assertEqual(
            self.http.posted_urls(),
            [_gen_url("a.example.test"), _gen_url("b.example.test")],
        )

        # Now relay-b1 also fails 401 -> relay-b2 (same key as relay-b1) is skipped -> falls back to NAI.
        self.http.calls.clear()
        self.http.reply(_gen_url("b.example.test"), _FakeResponse(AUTH_401_BODY, status=401))
        captured_nai: list[dict] = []
        nai_ctx, _ = _make_nai_context(self.root, captured_requests=captured_nai)
        cfg_with_nai = self._base_config(
            [ep_a, ep_b1, ep_b2],
            ["online:relay-a", "online:relay-b1", "online:relay-b2", "nai"],
            content_policy_fallback=False,
        )
        backend2 = output_routing.OutputRoutingBackend(cfg_with_nai, self.root / "t6", context=nai_ctx)
        result2 = await backend2.execute(
            self._invocation(online_style_prefix="Natural style prefix. ", base_prompt="1girl, solo, blue eyes"),
            (),
            lambda: None,
        )

        self.assertEqual(result2.receipt["backend"], "nai")
        self.assertEqual(
            self.http.posted_urls(),
            [_gen_url("a.example.test"), _gen_url("b.example.test")],
        )
        self.assertEqual(captured_nai[0]["prompt_text"], "1girl, solo, blue eyes")

    async def test_account_refusal_stops_when_all_routes_share_same_key(self):
        ep_a = _endpoint("relay-a", model="gpt-image-2.6-flare", host="a.example.test", api_key="sk-shared")
        ep_b = _endpoint("relay-b", model="gemini-nano-banana-3", host="b.example.test", api_key="sk-shared")

        self.http.reply(_gen_url("a.example.test"), _FakeResponse(BILLING_402_BODY, status=402))
        self.http.reply(_gen_url("b.example.test"), _b64_ok())

        cfg = self._base_config([ep_a, ep_b], ["online:relay-a", "online:relay-b"])
        backend = output_routing.OutputRoutingBackend(cfg, self.root / "t7")
        with self.assertRaises(NativeImageError) as caught:
            await backend.execute(self._invocation(), (), lambda: None)

        self.assertEqual(caught.exception.code, "native_endpoint_rejected")
        self.assertEqual(self.http.posted_urls(), [_gen_url("a.example.test")])
        self.assertEqual(len(caught.exception.diagnostics), 1)
        self.assertEqual(caught.exception.diagnostics[0]["scope"], output_routing.SCOPE_ACCOUNT)


class ContentPolicyErrorFeedbackTests(unittest.IsolatedAsyncioTestCase):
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
        self.ctx = {
            "installation_id": "inst-1",
            "platform": "qq",
            "account_id": "acc-1",
            "bot_id": "bot-1",
            "scope_kind": "group",
            "native_scope_id": "g-1",
        }

    async def _run_owner(self, cfg, inv_id: str):
        backend = output_routing.OutputRoutingBackend(cfg, self.root / f"transport-{inv_id}")
        owner = NativeImageOwner(self.root / f"owner-{inv_id}", backend, generation=f"gen-{inv_id}")
        adapter = NativeImageProvider(owner, package_version="test")
        self.addAsyncCleanup(adapter.close)
        inv = ImageInvocation(scope_key(self.ctx), f"req-{inv_id}", inv_id, "origin-1", "generate", "1girl, smile")
        op = await owner.execute(inv, before_dispatch=lambda: None)
        return adapter, op

    async def test_adapter_exposes_sanitized_content_policy_token_only_for_content_refusals(self):
        ep_a = _endpoint("relay-a", model="gpt-image-2.6-flare", host="a.example.test", api_key="sk-a")
        ep_b = _endpoint("relay-b", model="gpt-image-2.6-flare-超分", host="b.example.test", api_key="sk-b")
        ep_c = _endpoint("relay-c", model="gemini-nano-banana-3", host="c.example.test", api_key="sk-c")

        # 1. Default single-route content policy refusal
        self.http.reply(_gen_url("a.example.test"), _FakeResponse(CONTENT_400_BODY, status=400))
        cfg_single = {
            "enabled": True, "backend": "online_api", "endpoints": [ep_a],
            "network": {}, "sd_webui": {}, "comfyui": {},
            "content_policy_fallback": False,
            "operation_routes": {"generate": ["online:relay-a"], "edit": ["online:relay-a"]},
        }
        adapter1, op1 = await self._run_owner(cfg_single, "content-single")
        self.assertEqual(op1["state"], "failed")
        self.assertEqual(op1["error"], "native_endpoint_rejected")
        detail1 = adapter1.operation_error_detail({"context": self.ctx}, op1["id"])
        self.assertEqual(detail1, IMAGE_CONTENT_POLICY_DETAIL)
        self.assertNotIn("req-secret-9981", detail1)

        # 2. Multi-route content_policy_fallback=True where all heterogeneous routes refuse
        self.http.reply(_gen_url("c.example.test"), _FakeResponse(CONTENT_400_BODY, status=400))
        cfg_multi = {
            "enabled": True, "backend": "online_api", "endpoints": [ep_a, ep_b, ep_c],
            "network": {}, "sd_webui": {}, "comfyui": {},
            "content_policy_fallback": True,
            "operation_routes": {
                "generate": ["online:relay-a", "online:relay-b", "online:relay-c"],
                "edit": ["online:relay-a", "online:relay-b", "online:relay-c"],
            },
        }
        adapter2, op2 = await self._run_owner(cfg_multi, "content-multi")
        self.assertEqual(op2["state"], "failed")
        self.assertEqual(op2["error"], "native_endpoints_rejected")
        detail2 = adapter2.operation_error_detail({"context": self.ctx}, op2["id"])
        self.assertEqual(detail2, IMAGE_CONTENT_POLICY_DETAIL)

        # 3. Account 401/402 and endpoint 403 entitlement must NEVER return content_policy detail
        self.http.reply(_gen_url("a.example.test"), _FakeResponse(AUTH_401_BODY, status=401))
        adapter3, op3 = await self._run_owner(cfg_single, "acct-401")
        self.assertEqual(op3["error"], "native_endpoint_rejected")
        self.assertIsNone(adapter3.operation_error_detail({"context": self.ctx}, op3["id"]))

        self.http.reply(_gen_url("a.example.test"), _FakeResponse(ENTITLEMENT_403_BODY, status=403))
        adapter4, op4 = await self._run_owner(cfg_single, "ep-403")
        self.assertEqual(op4["error"], "native_endpoints_rejected")
        self.assertIsNone(adapter4.operation_error_detail({"context": self.ctx}, op4["id"]))

        # 4. Non-auth 400 parameter rejection exposes sanitized detail (no secrets/URLs)
        param_400 = json.dumps({
            "error": {
                "message": "Unsupported size 832x1216 on https://api.syuan.org/v1 Bearer sk-secret1234567890",
                "param": "size",
                "code": "invalid_value",
            }
        }).encode("utf-8")
        self.http.reply(_gen_url("a.example.test"), _FakeResponse(param_400, status=400))
        adapter5, op5 = await self._run_owner(cfg_single, "ep-400-size")
        self.assertEqual(op5["error"], "native_endpoints_rejected")
        detail5 = adapter5.operation_error_detail({"context": self.ctx}, op5["id"])
        self.assertIsNotNone(detail5)
        self.assertIn("Unsupported size 832x1216", detail5)
        self.assertNotIn("sk-secret1234567890", detail5)
        self.assertNotIn("https://api.syuan.org", detail5)
        guided5 = failure_guidance(op5["error"], "failed", action="image.generate", upstream_detail=detail5)
        self.assertIn("接口返回：", guided5["reason"])
        self.assertIn("Unsupported size 832x1216", guided5["reason"])

    def test_failure_guidance_distinguishes_content_policy_refusal_from_backend_outage(self):
        for code in ("native_endpoint_rejected", "native_endpoints_rejected"):
            self.assertEqual(retry_disposition_for(code, "failed"), "stop")
            guided = failure_guidance(
                code,
                "failed",
                action="image.edit",
                upstream_detail=IMAGE_CONTENT_POLICY_DETAIL,
            )
            self.assertIn("内容审核拦截", guided["reason"])
            self.assertIn("停止自动重试", guided["next_step"])
            self.assertIn("调整画面描述", guided["next_step"])
            self.assertIn("其他已启用的画风/生图路线", guided["next_step"])
            self.assertIn("不要误报为生图后端故障", guided["next_step"])

        generic = failure_guidance("native_endpoint_rejected", "failed", action="image.generate")
        self.assertNotIn("内容审核拦截", generic["reason"])
        self.assertIn("停止自动重试", generic["next_step"])


if __name__ == "__main__":
    unittest.main()
