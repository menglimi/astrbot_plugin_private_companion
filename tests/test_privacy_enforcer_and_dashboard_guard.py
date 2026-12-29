"""Contract & security invariant tests for PrivacyBoundaryEnforcer and DashboardEndpointGuard."""

from __future__ import annotations

import ast
import asyncio
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import threading
from types import SimpleNamespace
import unittest

from tests import astrbot_data_root  # noqa: F401 - isolate ASTRBOT_ROOT before SDK imports

from astrbot.api.web import PluginMultiDict
from companion_v2.capabilities import privacy as legacy_privacy
from companion_v2.capabilities.privacy_enforcer import (
    AudienceChannel,
    DEFAULT_PRIVATE_STATE_FIELDS,
    DEFAULT_PUBLIC_BLOCKED_TOOLS,
    GuardDecision,
    PrivacyBoundaryEnforcer,
    REDACTED,
    redact_secrets,
    sanitize_cookie_fields,
    sanitize_cookie_header,
    sanitize_cookie_value,
)
from companion_v2.execution.models import TaskError
from companion_v2.foundation.outcome import Outcome
from companion_v2.foundation.refs import ScopeKind, ScopeRef
from companion_v2.identity_policy.models import AuthorizationTier
from companion_v2.identity_policy.object_access import ObjectAccessPolicy
from companion_v2.model_gateway.models import ToolSpec
from companion_v2.storage.runtime import StorageOpenError, StorageRuntime

from astrbot_host.dashboard_endpoint_guard import (
    DashboardEndpointGuard,
    DashboardGuardError,
    DashboardRequestContext,
    dashboard_endpoint,
)
from astrbot_host.management_identity import dashboard_operator
from astrbot_host.web_api import http_handler


REPO_ROOT = Path(__file__).resolve().parent.parent
NOW = datetime(2026, 12, 6, 8, 0, 0, tzinfo=timezone.utc)
VALID_HEX64 = "a1b2c3d4" * 8
OTHER_HEX64 = "f0e1d2c3" * 8


def _fake_google_key() -> str:
    return "AIza" + "SyDummyTestKey" + "0123456789abcdefghijk"


def _fake_openai_key() -> str:
    return "sk-" + "proj-" + "testkey" * 6


def _fake_github_token() -> str:
    return "ghp_" + "AbCdEf0123456789" * 2


def _fake_astrbot_token() -> str:
    return "abk_" + "9876543210abcdef" * 2


def _decode_response(resp) -> tuple[int, dict]:
    if isinstance(resp, dict):
        return int(resp.get("data", {}).get("http_status", 200)), resp
    body_bytes = resp.body if isinstance(resp.body, (bytes, bytearray)) else bytes(resp.body)
    return int(resp.status_code), json.loads(body_bytes.decode("utf-8"))


class _SpyRequest:
    """Test double that tracks whether body/stream/query were ever touched."""

    def __init__(
        self,
        *,
        username="admin",
        query=None,
        payload: bytes = b"",
        headers=None,
        chunks: list[bytes] | None = None,
        username_error: Exception | None = None,
    ) -> None:
        self._username = username
        self._username_error = username_error
        self.query = query if query is not None else PluginMultiDict([])
        self.headers = dict(headers or {})
        self._payload = payload
        self._chunks = chunks
        self.body_calls = 0
        self.stream_calls = 0
        self.chunks_yielded = 0

    @property
    def username(self):
        if self._username_error is not None:
            raise self._username_error
        return self._username

    async def body(self) -> bytes:
        self.body_calls += 1
        return self._payload

    def _stream_impl(self):
        async def _gen():
            self.stream_calls += 1
            for chunk in self._chunks or ():
                self.chunks_yielded += 1
                yield chunk

        return _gen()


class _StreamingSpyRequest(_SpyRequest):
    def stream(self):
        return self._stream_impl()


class ArchitectureAndCompatibilityTests(unittest.TestCase):
    def test_privacy_enforcer_has_zero_host_or_web_framework_imports(self):
        path = REPO_ROOT / "companion_v2" / "capabilities" / "privacy_enforcer.py"
        tree = ast.parse(path.read_text(encoding="utf-8-sig"), filename=str(path))
        forbidden_roots = {"astrbot_host", "astrbot", "starlette", "fastapi", "quart", "aiohttp"}
        offenders: list[str] = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name.split(".", 1)[0] in forbidden_roots:
                        offenders.append(alias.name)
            elif isinstance(node, ast.ImportFrom) and node.module:
                if node.module.split(".", 1)[0] in forbidden_roots:
                    offenders.append(node.module)
            elif isinstance(node, ast.Call) and node.args and isinstance(node.args[0], ast.Constant):
                fn_name = (
                    node.func.id
                    if isinstance(node.func, ast.Name)
                    else node.func.attr
                    if isinstance(node.func, ast.Attribute)
                    else ""
                )
                arg = node.args[0].value
                if fn_name in {"import_module", "__import__"} and isinstance(arg, str):
                    if arg.split(".", 1)[0] in forbidden_roots:
                        offenders.append(arg)
        self.assertEqual(offenders, [])

    def test_entire_companion_v2_tree_does_not_reverse_import_astrbot_host(self):
        offenders: list[tuple[str, str]] = []
        for path in sorted((REPO_ROOT / "companion_v2").rglob("*.py")):
            tree = ast.parse(path.read_text(encoding="utf-8-sig"), filename=str(path))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        if alias.name == "astrbot_host" or alias.name.startswith("astrbot_host."):
                            offenders.append((path.relative_to(REPO_ROOT).as_posix(), alias.name))
                elif isinstance(node, ast.ImportFrom) and node.module:
                    if node.module == "astrbot_host" or node.module.startswith("astrbot_host."):
                        offenders.append((path.relative_to(REPO_ROOT).as_posix(), node.module))
        self.assertEqual(offenders, [])

    def test_compatible_with_existing_capabilities_privacy_module(self):
        self.assertTrue(legacy_privacy.PRIVACY_ACTIONS.issubset(DEFAULT_PUBLIC_BLOCKED_TOOLS))
        self.assertTrue(legacy_privacy.CORE_GROUP_ACTIONS.issubset(DEFAULT_PUBLIC_BLOCKED_TOOLS))
        self.assertTrue(callable(legacy_privacy.subject_tier))
        self.assertTrue(callable(legacy_privacy.is_core))


class PrivacyBoundaryEnforcerTests(unittest.TestCase):
    def test_public_error_text_masks_authorization(self):
        from companion_v2.sources.privacy import redact_secret_text

        for text in ("Authorization: Basic dGVzdDp0ZXN0", "socks5h://user:private-value@example.test:1080"):
            safe = redact_secret_text(text)
            self.assertNotIn("private-value", safe)
            self.assertNotIn("dGVzdDp0ZXN0", safe)

    def setUp(self) -> None:
        self.enforcer = PrivacyBoundaryEnforcer()

    def test_is_private_owner_context_strict_fail_closed(self):
        private_ref = ScopeRef("inst-1", "qq", ScopeKind.PRIVATE, "u-1")
        group_ref = ScopeRef("inst-1", "qq", ScopeKind.GROUP, "g-1")

        # Positive private owner cases
        self.assertTrue(self.enforcer.is_private_owner_context(ScopeKind.PRIVATE))
        self.assertTrue(self.enforcer.is_private_owner_context("private"))
        self.assertTrue(self.enforcer.is_private_owner_context(" PRIVATE "))
        self.assertTrue(self.enforcer.is_private_owner_context(private_ref))
        self.assertTrue(
            self.enforcer.is_private_owner_context(
                ScopeKind.PRIVATE,
                is_owner=True,
                audience_size=1,
                channel=AudienceChannel.PRIVATE,
            )
        )

        # Fail-closed cases: None, empty, unknown, group, thread, device, system, wrong types
        for bad_scope in (
            None,
            "",
            "   ",
            "unknown",
            "public",
            "qzone",
            "group",
            "private_group",
            ScopeKind.GROUP,
            ScopeKind.THREAD,
            ScopeKind.DEVICE,
            ScopeKind.SYSTEM,
            group_ref,
            123,
            True,
            object(),
        ):
            with self.subTest(scope=bad_scope):
                self.assertFalse(self.enforcer.is_private_owner_context(bad_scope))

        # Non-owner, non-bool owner, multi-recipient, or public channel override -> False
        self.assertFalse(self.enforcer.is_private_owner_context(ScopeKind.PRIVATE, is_owner=False))
        self.assertFalse(self.enforcer.is_private_owner_context(ScopeKind.PRIVATE, is_owner="true"))  # type: ignore[arg-type]
        self.assertFalse(self.enforcer.is_private_owner_context(ScopeKind.PRIVATE, audience_size=2))
        self.assertFalse(self.enforcer.is_private_owner_context(ScopeKind.PRIVATE, audience_size=0))
        self.assertFalse(self.enforcer.is_private_owner_context(ScopeKind.PRIVATE, audience_size=True))  # type: ignore[arg-type]
        self.assertFalse(
            self.enforcer.is_private_owner_context(
                ScopeKind.PRIVATE,
                channel=AudienceChannel.PUBLIC_QZONE,
            )
        )
        self.assertFalse(self.enforcer.is_private_owner_context(ScopeKind.PRIVATE, channel="group"))
        self.assertEqual(self.enforcer.resolve_channel(None), AudienceChannel.UNKNOWN)
        self.assertEqual(self.enforcer.resolve_channel(ScopeKind.GROUP), AudienceChannel.GROUP)
        self.assertEqual(
            self.enforcer.resolve_channel(ScopeKind.PRIVATE, channel=AudienceChannel.PUBLIC_QZONE),
            AudienceChannel.PUBLIC_QZONE,
        )

    def test_filter_public_tools_strips_sensitive_peripherals_and_opaque_tools(self):
        schema = '{"type":"object","properties":{},"additionalProperties":false}'
        tools = [
            "memory.search",
            "screen.capture",
            ToolSpec("reality.snapshot.read", "read phone snapshot", schema),
            ToolSpec("reality.camera.observe", "camera observe", schema),
            {"action": "reality.device.control", "description": "control device"},
            {"type": "function", "function": {"name": "location.read"}},
            {"type": "function", "function": {"name": "weather.read"}},
            SimpleNamespace(descriptor=SimpleNamespace(tool=SimpleNamespace(action="camera.capture"))),
            SimpleNamespace(tool=SimpleNamespace(action="image.generate")),
            object(),  # opaque unidentifiable tool must be dropped fail-closed in public scope
        ]

        # Private owner keeps everything
        private_kept = self.enforcer.filter_public_tools(tools, ScopeKind.PRIVATE)
        self.assertEqual(len(private_kept), len(tools))

        # Group and None (fail-closed) strip all sensitive & opaque tools, preserving order of safe ones
        for scope in (ScopeKind.GROUP, None, "unknown"):
            with self.subTest(scope=scope):
                kept = self.enforcer.filter_public_tools(tools, scope)
                self.assertEqual(len(kept), 3)
                self.assertEqual(kept[0], "memory.search")
                self.assertEqual(kept[1]["function"]["name"], "weather.read")
                self.assertEqual(kept[2].tool.action, "image.generate")

        # Override alone without allow_sensitive_tools=True is ignored (fail-closed)
        ignored = self.enforcer.filter_public_tools(
            ["screen.capture", "reality.device.status", "weather.read"],
            ScopeKind.GROUP,
            allowed_tool_overrides=("reality.device.status",),
        )
        self.assertEqual(ignored, ["weather.read"])

        # Explicit opt-in only permits explicitly named override
        opted_in = self.enforcer.filter_public_tools(
            ["screen.capture", "reality.device.status", "reality.camera.observe", "weather.read"],
            ScopeKind.GROUP,
            allow_sensitive_tools=True,
            allowed_tool_overrides=("reality.device.status",),
        )
        self.assertEqual(opted_in, ["reality.device.status", "weather.read"])

    def test_redact_public_state_fields_strips_cycle_and_private_contact_without_mutation(self):
        original_state = {
            "values": {
                "mood": {"joy": 0.7},
                "energy": 80,
                "busy": False,
                "cycle": {"phase": "luteal", "day": 21},
                "conditions": [
                    {"kind": "cycle", "note": "cramps"},
                    {"kind": "tired", "note": "worked late"},
                ],
            },
            "cycle_timeline": {"next_start": "2026-12-20"},
            "cycle_feeling": "uncomfortable",
            "private_note": "secret note for owner",
            "legacy_private_contact": "sweetheart",
            "person": {
                "display_name": "XiaoMing",
                "address_name": "MySweetBaby",
                "address_basis": "legacy_private_contact",
                "contexts": {
                    "private": {"msg_count": 500, "last_seen": "2026-12-06T01:00:00Z"},
                    "group:10086": {"msg_count": 12, "last_seen": "2026-12-05T12:00:00Z"},
                },
            },
        }
        snapshot_before = json.dumps(original_state, sort_keys=True)

        # Private owner preserves all fields
        private_view = self.enforcer.redact_public_state_fields(original_state, ScopeKind.PRIVATE)
        self.assertIn("cycle", private_view["values"])
        self.assertIn("cycle_timeline", private_view)
        self.assertIn("private", private_view["person"]["contexts"])
        self.assertEqual(private_view["person"]["address_name"], "MySweetBaby")

        # Group and None (fail-closed) strip cycle, private notes, legacy contact alias, and private stats
        for scope in (ScopeKind.GROUP, None, "unknown"):
            with self.subTest(scope=scope):
                public_view = self.enforcer.redact_public_state_fields(original_state, scope)
                serialized = json.dumps(public_view, ensure_ascii=False)
                self.assertNotIn("cycle", public_view["values"])
                self.assertNotIn("cycle_timeline", public_view)
                self.assertNotIn("cycle_feeling", public_view)
                self.assertNotIn("private_note", public_view)
                self.assertNotIn("legacy_private_contact", public_view)
                self.assertEqual(public_view["values"]["conditions"], [{"kind": "tired", "note": "worked late"}])
                self.assertNotIn("address_name", public_view["person"])
                self.assertNotIn("address_basis", public_view["person"])
                self.assertNotIn("private", public_view["person"]["contexts"])
                self.assertIn("group:10086", public_view["person"]["contexts"])
                self.assertNotIn("MySweetBaby", serialized)
                self.assertNotIn("secret note for owner", serialized)
                self.assertEqual(public_view["values"]["energy"], 80)

        # Original dict was never mutated
        self.assertEqual(json.dumps(original_state, sort_keys=True), snapshot_before)
        self.assertEqual(self.enforcer.redact_public_state_fields(None, ScopeKind.GROUP), {})
        self.assertIn("cycle_timeline", DEFAULT_PRIVATE_STATE_FIELDS)

    def test_public_text_guard_clean_text_and_empty_text(self):
        clean = "今天晚霞真好看\n顺路去买了杯热奶茶，https://apnews.com/article/risk-supply-chain-demo"
        decision = self.enforcer.public_text_guard(clean)
        self.assertIsInstance(decision, GuardDecision)
        self.assertTrue(decision.allowed)
        self.assertEqual(decision.sanitized_text, clean)
        self.assertEqual(decision.reasons, ())

        for empty in ("", "   \n\t ", None):
            dec = self.enforcer.public_text_guard(empty)
            self.assertFalse(dec.allowed)
            self.assertEqual(dec.sanitized_text, "")
            self.assertIn("empty_text", dec.reasons)

    def test_public_text_guard_blocks_internal_terms_and_intimate_aliases(self):
        internal = self.enforcer.public_text_guard(
            "刚刚在私聊里听老大说今天要改系统提示", intimate_aliases=("老大",)
        )
        self.assertFalse(internal.allowed)
        self.assertIn("internal_term_leak", internal.reasons)
        self.assertNotIn("私聊", internal.sanitized_text)
        self.assertNotIn("老大", internal.sanitized_text)
        self.assertNotIn("系统提示", internal.sanitized_text)

        alias_secret = "亲爱的小乖(私)"
        aliased = self.enforcer.public_text_guard(
            f"今天和{alias_secret}一起去看了电影！",
            intimate_aliases=("小乖", alias_secret),
        )
        self.assertFalse(aliased.allowed)
        self.assertIn("intimate_alias_leak", aliased.reasons)
        self.assertNotIn(alias_secret, aliased.sanitized_text)
        self.assertNotIn("小乖", aliased.sanitized_text)
        # Reasons must never leak the intimate alias itself
        self.assertNotIn(alias_secret, " ".join(aliased.reasons))
        self.assertNotIn("小乖", " ".join(aliased.reasons))

    def test_public_text_guard_redacts_and_blocks_all_secret_families_and_cookie_crlf(self):
        gkey = _fake_google_key()
        okey = _fake_openai_key()
        gh = _fake_github_token()
        abk = _fake_astrbot_token()
        custom_secret = "my-runtime-ephemeral-secret-7788"

        cases = [
            ("google_aiza", f"调用失败 key={gkey}", gkey),
            ("url_query_key", f"请求 https://generativelanguage.googleapis.com/v1beta/decisions?key={gkey}&alt=json", gkey),
            ("url_query_short_key", "访问 https://api.example.com/v1/run?key=shortSecret123&mode=1", "shortSecret123"),
            ("url_query_api_key", "访问 https://api.example.com/v1/run?foo=1&api_key=mySecretVal99", "mySecretVal99"),
            ("openai_sk", f"配置错误 {okey}", okey),
            ("github_pat", f"拉取失败 {gh}", gh),
            ("astrbot_key", f"内部凭证 {abk}", abk),
            ("bearer_header", "Authorization: Bearer super_secret_bearer_tok_999", "super_secret_bearer_tok_999"),
            ("basic_header", "Authorization: Basic dXNlcjpwYXNzMTIzNDU=", "dXNlcjpwYXNzMTIzNDU="),
            ("api_key_assign", "api_key=live_secret_value_abc123", "live_secret_value_abc123"),
            ("extra_secret", f"不要泄露 {custom_secret} 哦", custom_secret),
        ]
        for label, sample, needle in cases:
            with self.subTest(case=label):
                decision = self.enforcer.public_text_guard(sample, extra_secrets=(custom_secret,))
                self.assertFalse(decision.allowed)
                self.assertIn("secret_leak", decision.reasons)
                self.assertNotIn(needle, decision.sanitized_text)
                self.assertNotIn(needle, " ".join(decision.reasons))
                self.assertIn(REDACTED, decision.sanitized_text)
                # Redactor must be idempotent
                self.assertEqual(
                    redact_secrets(decision.sanitized_text, extra_secrets=(custom_secret,)),
                    decision.sanitized_text,
                )

        # Cookie CR/LF header injection detection & cleaning
        injected = "Cookie: p_skey=secretCookieVal888\r\nX-Injected: evil\x00"
        cookie_dec = self.enforcer.public_text_guard(injected)
        self.assertFalse(cookie_dec.allowed)
        self.assertIn("cookie_crlf_injection", cookie_dec.reasons)
        self.assertIn("secret_leak", cookie_dec.reasons)
        self.assertNotIn("\r", cookie_dec.sanitized_text)
        self.assertNotIn("\x00", cookie_dec.sanitized_text)
        self.assertNotIn("secretCookieVal888", cookie_dec.sanitized_text)

        # Dedicated cookie sanitizers
        cleaned_fields = sanitize_cookie_fields(
            {"p_skey": "val123\r\nX-Evil: 1", "uin\r\n": "o12345\x00", "bad=key": "x"}
        )
        self.assertEqual(cleaned_fields, {"p_skey": "val123X-Evil: 1", "uin": "o12345"})
        self.assertEqual(sanitize_cookie_value("  \"abc\r\ndef\x00\" "), "abcdef")
        self.assertEqual(sanitize_cookie_header("p_skey=abc\r\nSet-Cookie: x=1"), "p_skey=abcSet-Cookie: x=1")


class DashboardEndpointGuardTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self._tmp = TemporaryDirectory(prefix="guard-rbac-")
        self.addCleanup(self._tmp.cleanup)
        self.runtime = StorageRuntime.open(
            data_root=Path(self._tmp.name),
            installation_id="guard-test-inst",
        )
        self.addCleanup(self.runtime.close)

    def _controller(
        self,
        *,
        runtime=None,
        terminated: bool = False,
        target_id: str | None = None,
        role_id: str | None = None,
        canonical_map: dict[str, str] | None = None,
    ):
        cmap = dict(canonical_map or {})
        settings = SimpleNamespace(canonical_role_id=lambda r: cmap.get(r, r))
        return SimpleNamespace(
            _terminated=terminated,
            runtime=runtime,
            now=lambda: NOW,
            target_id=target_id,
            role_id=role_id,
            settings=settings,
        )

    async def test_unauthenticated_and_api_key_requests_never_touch_body_or_db(self):
        db_touched = 0

        class _ExplodingRuntime:
            def __getattr__(self, name):
                nonlocal db_touched
                db_touched += 1
                raise AssertionError(f"DB/runtime should not be touched: {name}")

        controller = self._controller(runtime=_ExplodingRuntime())
        handler_called = 0

        async def _handler(ctx):
            nonlocal handler_called
            handler_called += 1
            return {"status": "ok"}

        guard = DashboardEndpointGuard(parse_json_body=True)

        # 1. Missing/blank/whitespace/error username -> 401, 0 body calls, 0 DB touches
        for req in (
            _SpyRequest(username="", payload=b'{"x":1}'),
            _SpyRequest(username="   ", payload=b'{"x":1}'),
            _SpyRequest(username=None, payload=b'{"x":1}'),
            _SpyRequest(username=" admin ", payload=b'{"x":1}'),
            _SpyRequest(username_error=RuntimeError("no request context"), payload=b'{"x":1}'),
        ):
            status, payload = _decode_response(await guard.execute(controller, _handler, web_request=req))
            self.assertEqual(status, 401)
            self.assertEqual(payload["message"], "dashboard_identity_required")
            self.assertEqual(req.body_calls, 0)
            self.assertEqual(db_touched, 0)
            self.assertEqual(handler_called, 0)

        # 2. api_key: pseudo-credential -> 403, 0 body calls, 0 DB touches
        api_key_req = _SpyRequest(username="api_key:forged-service-key", payload=b'{"x":1}')
        status, payload = _decode_response(await guard.execute(controller, _handler, web_request=api_key_req))
        self.assertEqual(status, 403)
        self.assertEqual(payload["message"], "dashboard_identity_required")
        self.assertEqual(payload["data"]["reason_code"], "api_key_forbidden")
        self.assertEqual(api_key_req.body_calls, 0)
        self.assertEqual(db_touched, 0)
        self.assertEqual(handler_called, 0)

    async def test_rbac_runs_off_event_loop_and_blocks_downgraded_user_before_body_read(self):
        # Bind and downgrade a user in real StorageRuntime
        operator = dashboard_operator(self.runtime, "low-priv", at=NOW)
        policy = ObjectAccessPolicy(self.runtime)
        policy.set_tier(
            operator.subject,
            AuthorizationTier.STANDARD,
            expected_revision=policy.revision,
            observed_at=NOW,
        )
        controller = self._controller(runtime=self.runtime)

        # Downgraded user rejected with 403 before reading body
        req_low = _SpyRequest(username="low-priv", payload=b'{"changes":{"a":1}}')
        handler_called = False

        async def _handler(ctx: DashboardRequestContext):
            nonlocal handler_called
            handler_called = True
            return {"status": "ok", "data": {"user": ctx.username}}

        guard = DashboardEndpointGuard(parse_json_body=True)
        status, payload = _decode_response(await guard.execute(controller, _handler, web_request=req_low))
        self.assertEqual(status, 403)
        self.assertEqual(payload["message"], "core_access_required")
        self.assertEqual(req_low.body_calls, 0)
        self.assertFalse(handler_called)

        # Core admin runs auth off the event loop and succeeds
        loop_thread = threading.get_ident()
        auth_threads: list[int] = []

        def _sync_auth_checker(ctrl, username, web_req):
            auth_threads.append(threading.get_ident())
            return dashboard_operator(ctrl.runtime, username, at=NOW)

        req_core = _SpyRequest(username="core-admin", payload=b'{"changes":{"a":1}}')
        guard_checked = DashboardEndpointGuard(parse_json_body=True, auth_checker=_sync_auth_checker)
        resp = await guard_checked.execute(controller, _handler, web_request=req_core)
        status, payload = _decode_response(resp)
        self.assertEqual(status, 200)
        self.assertEqual(payload["data"]["user"], "core-admin")
        self.assertEqual(resp.headers.get("cache-control"), "no-store")
        self.assertEqual(resp.headers.get("x-content-type-options"), "nosniff")
        self.assertEqual(len(auth_threads), 1)
        self.assertNotEqual(auth_threads[0], loop_thread)

    async def test_single_role_route_scope_lock_blocks_cross_target_and_cross_role_hijack(self):
        controller = self._controller(
            runtime=self.runtime,
            target_id="target-A",
            role_id="role-A",
            canonical_map={"alias-A": "role-A", "alias-B": "role-B"},
        )
        guard = DashboardEndpointGuard(parse_json_body=True, lock_route_scope=True)

        async def _ok(ctx: DashboardRequestContext):
            return {"status": "ok", "data": {"target": ctx.target_id, "role": ctx.role_id}}

        # Query target_id hijack -> 403 before even reading body!
        req_q_target = _SpyRequest(
            username="core-admin",
            query=PluginMultiDict([("target_id", "target-B")]),
            payload=b'{"x":1}',
        )
        status, payload = _decode_response(await guard.execute(controller, _ok, web_request=req_q_target))
        self.assertEqual(status, 403)
        self.assertEqual(payload["message"], "dashboard_scope_mismatch")
        self.assertEqual(req_q_target.body_calls, 0)

        # Query role_id hijack (via alias -> role-B) -> 403
        req_q_role = _SpyRequest(
            username="core-admin",
            query=PluginMultiDict([("role_id", "alias-B")]),
            payload=b'{"x":1}',
        )
        status, payload = _decode_response(await guard.execute(controller, _ok, web_request=req_q_role))
        self.assertEqual(status, 403)
        self.assertEqual(payload["message"], "dashboard_scope_mismatch")
        self.assertEqual(req_q_role.body_calls, 0)

        # Body target_id hijack -> 403
        req_b_target = _SpyRequest(
            username="core-admin",
            payload=json.dumps({"target_id": "target-B", "role_id": "role-A"}).encode("utf-8"),
        )
        status, payload = _decode_response(await guard.execute(controller, _ok, web_request=req_b_target))
        self.assertEqual(status, 403)
        self.assertEqual(payload["message"], "dashboard_scope_mismatch")

        # Body role_id hijack -> 403
        req_b_role = _SpyRequest(
            username="core-admin",
            payload=json.dumps({"target_id": "target-A", "role_id": "role-B"}).encode("utf-8"),
        )
        status, payload = _decode_response(await guard.execute(controller, _ok, web_request=req_b_role))
        self.assertEqual(status, 403)
        self.assertEqual(payload["message"], "dashboard_scope_mismatch")

        # Non-string scope field -> 400
        req_bad_type = _SpyRequest(
            username="core-admin",
            payload=json.dumps({"target_id": ["target-B"]}).encode("utf-8"),
        )
        status, payload = _decode_response(await guard.execute(controller, _ok, web_request=req_bad_type))
        self.assertEqual(status, 400)
        self.assertEqual(payload["message"], "dashboard_scope_invalid")

        # Canonical alias matching bound role -> 200 and locked to canonical scope
        req_match = _SpyRequest(
            username="core-admin",
            payload=json.dumps({"target_id": "target-A", "role_id": "alias-A"}).encode("utf-8"),
        )
        status, payload = _decode_response(await guard.execute(controller, _ok, web_request=req_match))
        self.assertEqual(status, 200)
        self.assertEqual(payload["data"], {"target": "target-A", "role": "role-A"})

        # Unbound route still rejects query vs body conflict -> 403
        unbound_ctrl = self._controller(runtime=self.runtime)
        req_conflict = _SpyRequest(
            username="core-admin",
            query=PluginMultiDict([("target_id", "target-A")]),
            payload=json.dumps({"target_id": "target-B"}).encode("utf-8"),
        )
        status, payload = _decode_response(await guard.execute(unbound_ctrl, _ok, web_request=req_conflict))
        self.assertEqual(status, 403)
        self.assertEqual(payload["message"], "dashboard_scope_mismatch")

    async def test_bounded_json_body_parsing_rejects_oversize_413_duplicates_and_malformed(self):
        controller = self._controller(runtime=self.runtime)
        guard = DashboardEndpointGuard(
            parse_json_body=True,
            max_body_bytes=64,
            max_json_depth=4,
            required_body_keys=frozenset({"name"}),
            allowed_body_keys=frozenset({"name", "nested"}),
        )

        async def _ok(ctx):
            return {"status": "ok", "data": ctx.body}

        # 1. Content-Length fast-reject -> 413 without reading body
        req_cl = _SpyRequest(username="core-admin", headers={"Content-Length": "999999"}, payload=b"{}")
        status, payload = _decode_response(await guard.execute(controller, _ok, web_request=req_cl))
        self.assertEqual(status, 413)
        self.assertEqual(payload["message"], "dashboard_payload_too_large")
        self.assertEqual(req_cl.body_calls, 0)

        # 2. Streaming oversize aborts early -> 413 without reading all chunks
        req_stream = _StreamingSpyRequest(
            username="core-admin",
            chunks=[b"a" * 40, b"b" * 40, b"c" * 40, b"d" * 40],
        )
        status, payload = _decode_response(await guard.execute(controller, _ok, web_request=req_stream))
        self.assertEqual(status, 413)
        self.assertEqual(payload["message"], "dashboard_payload_too_large")
        self.assertEqual(req_stream.chunks_yielded, 2)  # aborted immediately on chunk 2

        # 3. Fallback body() oversize -> 413
        req_big = _SpyRequest(username="core-admin", payload=b'{"name":"' + b"x" * 100 + b'"}')
        status, payload = _decode_response(await guard.execute(controller, _ok, web_request=req_big))
        self.assertEqual(status, 413)
        self.assertEqual(payload["message"], "dashboard_payload_too_large")

        # 4. Duplicate JSON key smuggling -> 400
        req_dup = _SpyRequest(username="core-admin", payload=b'{"name":"a","name":"b"}')
        status, payload = _decode_response(await guard.execute(controller, _ok, web_request=req_dup))
        self.assertEqual(status, 400)
        self.assertEqual(payload["message"], "dashboard_body_invalid")

        # 5. NaN / Infinity -> 400
        req_nan = _SpyRequest(username="core-admin", payload=b'{"name":NaN}')
        status, payload = _decode_response(await guard.execute(controller, _ok, web_request=req_nan))
        self.assertEqual(status, 400)
        self.assertEqual(payload["message"], "dashboard_body_invalid")

        # 6. Deep nesting (> max_json_depth=4) -> 400
        req_deep = _SpyRequest(username="core-admin", payload=b'{"name":"a","nested":[[[[]]]]}')
        status, payload = _decode_response(await guard.execute(controller, _ok, web_request=req_deep))
        self.assertEqual(status, 400)
        self.assertEqual(payload["message"], "dashboard_body_invalid")

        # 7. Unexpected / missing keys -> 400
        req_extra = _SpyRequest(username="core-admin", payload=b'{"name":"a","extra":1}')
        status, _ = _decode_response(await guard.execute(controller, _ok, web_request=req_extra))
        self.assertEqual(status, 400)

        # 8. Valid bounded JSON -> 200
        req_ok = _SpyRequest(username="core-admin", payload=b'{"name":"alice"}')
        status, payload = _decode_response(await guard.execute(controller, _ok, web_request=req_ok))
        self.assertEqual(status, 200)
        self.assertEqual(payload["data"], {"name": "alice"})

    async def test_mandatory_edit_token_optimistic_lock_and_decorator_composition(self):
        controller = self._controller(runtime=self.runtime, target_id="t1", role_id="r1")
        active_request: list[_SpyRequest] = []

        class _DemoAPI:
            def __init__(self, ctrl) -> None:
                self.controller = ctrl

            @dashboard_endpoint(
                require_edit_token=True,
                edit_token_verifier=lambda ctrl, token, ctx: VALID_HEX64,
                request_getter=lambda: active_request[0],
            )
            async def save_settings(self, ctx: DashboardRequestContext):
                return Outcome.success({"saved": True, "token": ctx.edit_token, "role": ctx.role_id})

        api = _DemoAPI(controller)
        # Wrapped handler is recognized by web_api.http_handler without double wrapping
        bound = api.save_settings
        self.assertIs(http_handler(bound), bound)

        # Missing edit_token -> 409
        active_request[:] = [_SpyRequest(username="core-admin", payload=b'{"changes":{"a":1}}')]
        status, payload = _decode_response(await api.save_settings())
        self.assertEqual(status, 409)
        self.assertEqual(payload["message"], "dashboard_edit_token_required")

        # Malformed edit_token -> 400
        active_request[:] = [_SpyRequest(username="core-admin", payload=b'{"edit_token":"not-hex64"}')]
        status, payload = _decode_response(await api.save_settings())
        self.assertEqual(status, 400)
        self.assertEqual(payload["message"], "dashboard_edit_token_invalid")

        # Stale edit_token -> 409 conflict
        active_request[:] = [
            _SpyRequest(username="core-admin", payload=json.dumps({"edit_token": OTHER_HEX64}).encode("utf-8"))
        ]
        status, payload = _decode_response(await api.save_settings())
        self.assertEqual(status, 409)
        self.assertEqual(payload["message"], "dashboard_edit_token_conflict")

        # Matching edit_token -> 200
        active_request[:] = [
            _SpyRequest(username="core-admin", payload=json.dumps({"edit_token": VALID_HEX64}).encode("utf-8"))
        ]
        status, payload = _decode_response(await api.save_settings())
        self.assertEqual(status, 200)
        self.assertEqual(payload["data"], {"saved": True, "token": VALID_HEX64, "role": "r1"})

    async def test_exception_responses_hide_tracebacks_and_zero_plaintext_secrets(self):
        controller = self._controller(runtime=self.runtime)
        guard = DashboardEndpointGuard(parse_json_body=False)
        req = _SpyRequest(username="core-admin")

        gkey = _fake_google_key()
        okey = _fake_openai_key()

        # 1. Unhandled RuntimeError carrying secrets and traceback-like strings -> 500 clean Chinese
        async def _boom(ctx):
            raise RuntimeError(
                f"Traceback (most recent call last):\n"
                f"  File 'secret_internal.py', line 42\n"
                f"GET https://generativelanguage.googleapis.com/v1beta/decisions?key={gkey} "
                f"Authorization: Bearer {okey}"
            )

        status, payload = _decode_response(await guard.execute(controller, _boom, web_request=req))
        serialized = json.dumps(payload, ensure_ascii=False)
        self.assertEqual(status, 500)
        self.assertEqual(payload["message"], "dashboard_internal_error")
        self.assertNotIn("Traceback", serialized)
        self.assertNotIn("secret_internal.py", serialized)
        self.assertNotIn(gkey, serialized)
        self.assertNotIn(okey, serialized)
        self.assertNotIn("?key=", serialized)
        self.assertIn("失败", payload["reason"])

        # 2. Domain TaskError carrying raw secret in message and details -> 400 clean Chinese, 0 secret leak
        async def _domain_err(ctx):
            raise TaskError(
                "custom_upstream_error",
                f"upstream failed with ?key={gkey} and Bearer {okey}",
                details={"url": f"https://api.example.com?key={gkey}", "traceback": "hidden stack"},
            )

        status, payload = _decode_response(await guard.execute(controller, _domain_err, web_request=req))
        serialized = json.dumps(payload, ensure_ascii=False)
        self.assertEqual(status, 400)
        self.assertEqual(payload["message"], "custom_upstream_error")
        self.assertNotIn(gkey, serialized)
        self.assertNotIn(okey, serialized)
        self.assertNotIn("hidden stack", serialized)

        # 3. StorageOpenError / sqlite3.OperationalError -> 503 clean Chinese
        for exc in (StorageOpenError("locked /secret/path/state.db"), sqlite3.OperationalError("no such table: x")):
            async def _db_err(ctx, err=exc):
                raise err

            status, payload = _decode_response(await guard.execute(controller, _db_err, web_request=req))
            serialized = json.dumps(payload, ensure_ascii=False)
            self.assertEqual(status, 503)
            self.assertEqual(payload["message"], "dashboard_storage_unavailable")
            self.assertNotIn("state.db", serialized)
            self.assertNotIn("no such table", serialized)

        # 4. DashboardGuardError directly redacts any accidental secret in reason
        err = DashboardGuardError("dashboard_body_invalid", f"bad token {gkey}", status_code=400)
        status, payload = _decode_response(guard.error_response(err))
        self.assertEqual(status, 400)
        self.assertNotIn(gkey, json.dumps(payload, ensure_ascii=False))

    async def test_guard_extra_modes_terminated_query_dict_and_nonblocking_secret(self):
        # 1. Terminated host -> 503 before touching body
        term_ctrl = self._controller(runtime=self.runtime, terminated=True)
        req_term = _SpyRequest(username="core-admin", payload=b'{"x":1}')
        guard_body = DashboardEndpointGuard(parse_json_body=True)
        status, payload = _decode_response(
            await guard_body.execute(term_ctrl, lambda ctx: {"status": "ok"}, web_request=req_term)
        )
        self.assertEqual(status, 503)
        self.assertEqual(payload["message"], "staging_host_terminated")
        self.assertEqual(req_term.body_calls, 0)

        # 2. require_runtime=True with runtime=None -> 503
        no_rt_ctrl = self._controller(runtime=None)
        guard_rt = DashboardEndpointGuard(require_runtime=True)
        status, payload = _decode_response(
            await guard_rt.execute(no_rt_ctrl, lambda ctx: {"status": "ok"}, web_request=_SpyRequest(username="admin"))
        )
        self.assertEqual(status, 503)
        self.assertEqual(payload["message"], "staging_not_initialized")

        # 3. Duplicate query params & disallowed query keys -> 400
        ctrl = self._controller(runtime=self.runtime)
        guard_q = DashboardEndpointGuard(allowed_query_keys=frozenset({"scope"}))
        req_dup_q = _SpyRequest(
            username="core-admin",
            query=PluginMultiDict([("scope", "a"), ("scope", "b")]),
        )
        status, payload = _decode_response(await guard_q.execute(ctrl, lambda ctx: {"status": "ok"}, web_request=req_dup_q))
        self.assertEqual(status, 400)
        self.assertEqual(payload["message"], "dashboard_query_invalid")

        req_bad_q = _SpyRequest(
            username="core-admin",
            query=PluginMultiDict([("evil", "1")]),
        )
        status, payload = _decode_response(await guard_q.execute(ctrl, lambda ctx: {"status": "ok"}, web_request=req_bad_q))
        self.assertEqual(status, 400)
        self.assertEqual(payload["message"], "dashboard_query_invalid")

        # 4. Standalone function decorator, dict return mode, allow_empty_body, async nonempty edit_token
        req_box = [_SpyRequest(username="core-admin", payload=b'{"revision_token":"rev-42"}')]

        async def _async_token_check(c, tok, ctx):
            return tok == "rev-42"

        @dashboard_endpoint(
            controller=ctrl,
            return_json_response=False,
            require_edit_token=True,
            edit_token_field="revision_token",
            edit_token_format="nonempty",
            edit_token_verifier=_async_token_check,
            request_getter=lambda: req_box[0],
        )
        async def standalone_route(ctx: DashboardRequestContext):
            return {"status": "ok", "data": {"tok": ctx.edit_token}}

        raw_dict = await standalone_route()
        self.assertIsInstance(raw_dict, dict)
        self.assertEqual(raw_dict, {"status": "ok", "data": {"tok": "rev-42"}})

        # 5. Non-blocking secret mode sanitizes without blocking, but still blocks internal terms
        enforcer = PrivacyBoundaryEnforcer()
        gkey = _fake_google_key()
        soft = enforcer.public_text_guard(f"日志 url=https://x.test?key={gkey}", block_on_secret=False)
        self.assertTrue(soft.allowed)
        self.assertNotIn(gkey, soft.sanitized_text)
        self.assertIn("secret_leak", soft.reasons)

        still_blocked = enforcer.public_text_guard(f"私聊 url=https://x.test?key={gkey}", block_on_secret=False)
        self.assertFalse(still_blocked.allowed)
        self.assertIn("internal_term_leak", still_blocked.reasons)


if __name__ == "__main__":
    unittest.main()
