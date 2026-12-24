"""Regression tests for Wave 7 residual fixes:
- Class 1: semantic.db hot-reload cache invalidation, Breeze TTS local probe cache
  401/403 non-caching & invalidation on save, and group/lifecycle perception cache invalidation.
- Class 2: secret-redacted logger.warning diagnostics across TTS provider test,
  voice synthesis probe, Laya client/API failures, local ComfyUI/SD WebUI probe, and balance test.
- Class 3: whitespace and case-insensitive Bearer prefix normalization + whitespace-preserves-saved
  secret hygiene across Laya, TTS providers, legacy service_balance, quota stations, and
  native ExtensionSettings.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from astrbot_host import breeze_provider
from astrbot_host.breeze_provider import (
    BREEZE_PROVIDER_TYPE,
    LOCAL_IMPL_MLX,
    LOCAL_IMPL_OFFICIAL,
    _LOCAL_PROBE_CACHE,
    clear_local_probe_cache,
)
from astrbot_host.core_reply_tools import (
    CoreReplyToolSession,
    _MANIFEST_CACHE_BY_APP,
    clear_core_reply_tool_caches,
)
from astrbot_host.group_model_api import GroupModelWebAPI
from astrbot_host.host_options_api import HostOptionsWebAPI
from astrbot_host.integration_api import IntegrationWebAPI
from astrbot_host.laya_client import LayaDecisionClient
from astrbot_host.model_api import ModelWebAPI
from astrbot_host.native_extensions.image_native import local_probe
from astrbot_host.native_extensions.settings import ExtensionSettings
from astrbot_host.semantic_api import SemanticWebAPI
from companion_v2.decision.client import LayaClientError
from companion_v2.decision.store import LayaSettingsStore
from companion_v2.execution.models import TaskContext, TaskError
from companion_v2.foundation.outcome import Outcome
from companion_v2.foundation.refs import (
    AudienceRef,
    ScopeKind,
    ScopeRef,
    SubjectKind,
    SubjectRef,
)
from companion_v2.identity_policy.models import (
    AuthenticatedHostPrincipal,
    ResolvedIdentity,
    RoleBinding,
)
from companion_v2.model_gateway.models import ToolSpec
from companion_v2.model_gateway.quota import QuotaStationSpec, QuotaStationStore
from companion_v2.storage.semantic import SemanticStore


NOW = datetime(2026, 12, 24, 12, 0, tzinfo=timezone.utc)


def _make_context(scope_kind: ScopeKind = ScopeKind.PRIVATE, *, native_scope_id: str = "u-1") -> TaskContext:
    scope = ScopeRef(
        "inst-1",
        "qq-main",
        scope_kind,
        native_scope_id,
        "bot-1",
        "acc-1",
        f"conv-{native_scope_id}",
        f"sess-{native_scope_id}",
    )
    subject = SubjectRef("inst-1", SubjectKind.HUMAN, f"sub-{native_scope_id}")
    principal = AuthenticatedHostPrincipal("inst-1", "host-1", "qq-main", native_scope_id, "bot-1", "acc-1")
    actor = ResolvedIdentity(principal, subject, f"bind-{native_scope_id}", 1, 1)
    role = SubjectRef("inst-1", SubjectKind.BOT, "role-1")
    binding = RoleBinding(scope, role, revision=1)
    audience = AudienceRef(scope, (subject,))
    return TaskContext(actor, binding, audience)


class _DummyRuntime:
    def __init__(self, epoch: int = 1):
        self.write_epoch = epoch

    def config_epoch_token(self):
        return ("epoch", self.write_epoch)


class _FakeSemanticService:
    """Minimal semantic service backed by a real SQLite SemanticStore."""

    def __init__(self, store: SemanticStore):
        self.store = store
        self.closed = False
        self.news_context = None
        self._reaction_spec = ToolSpec(
            action="reaction.search",
            description="Search owned reactions",
            parameters_json=json.dumps({"type": "object", "properties": {}}),
        )
        self._slang_spec = ToolSpec(
            action="slang.search",
            description="Search group slang",
            parameters_json=json.dumps({"type": "object", "properties": {}}),
        )

    def catalog_for(self, context, turn_id=None, *, mount_stable=False):
        cfg = self.store.settings()
        if not cfg["enabled"] or self.closed:
            return ()
        tools = []
        if cfg["reactions_enabled"] and (
            (context.scope.kind is ScopeKind.PRIVATE and cfg["reactions_private_enabled"])
            or (context.scope.kind is ScopeKind.GROUP and cfg["reactions_group_enabled"])
        ):
            tools.append(self._reaction_spec)
        if cfg["slang_enabled"] and context.scope.kind is ScopeKind.GROUP:
            tools.append(self._slang_spec)
        return tuple(tools)


class _FakeSemanticApp:
    def __init__(self, semantic: _FakeSemanticService, runtime: _DummyRuntime):
        self.runtime = runtime
        self.tasks = SimpleNamespace(now=lambda: NOW)
        self.tools = SimpleNamespace(
            catalog=(),
            agenda=False,
            diagnostics=None,
            memory=None,
            calendar=None,
            group_participation=None,
            group_memory=None,
            acquaintance=None,
            weather=None,
            semantic=semantic,
            authoring=None,
            external=None,
            _memory_is_external=lambda _ctx: False,
        )
        self.state_maintenance = None
        self.proactive = None
        self.life_runtime = None
        self.relay_settings = None
        self.phone_actions = None
        self.messages = None

    def require_running(self):
        return None


class _FakeResponseContext:
    def __init__(self, status: int, body: bytes = b""):
        self.status = status
        self._body = body
        self.content = SimpleNamespace(
            read=AsyncMock(return_value=body),
            iter_chunked=self._iter_chunked,
        )

    async def _iter_chunked(self, _size: int):
        if self._body:
            yield self._body

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return False


class Class1HotReloadCacheTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        clear_core_reply_tool_caches()
        clear_local_probe_cache()

    def tearDown(self):
        clear_core_reply_tool_caches()
        clear_local_probe_cache()

    def test_semantic_db_toggle_immediately_refreshes_manifest_without_restart(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = SemanticStore(Path(tmp))
            try:
                initial = store.settings()
                store.configure(
                    {"enabled": True, "reactions_enabled": True, "reactions_private_enabled": True},
                    initial["revision"],
                )
                semantic = _FakeSemanticService(store)
                runtime = _DummyRuntime(epoch=7)
                app = _FakeSemanticApp(semantic, runtime)
                ctx = _make_context(ScopeKind.PRIVATE)
                event = SimpleNamespace(platform_meta=SimpleNamespace(name="aiocqhttp"))
                state1 = {"prepared": {"context": ctx, "event_id": "evt-1"}, "authorize": lambda: None}
                state2 = {"prepared": {"context": ctx, "event_id": "evt-2"}, "authorize": lambda: None}

                with patch("astrbot_host.core_reply_tools.capability_config_epoch_token", return_value=("epoch", 7)):
                    session1 = CoreReplyToolSession(event, state1, app)
                    actions_on = [item.spec.action for item in session1.catalog()]
                    self.assertIn("reaction.search", actions_on)

                    # Toggle reactions off in sidecar semantic.db without touching main runtime epoch.
                    rev = store.settings()["revision"]
                    store.configure({"reactions_enabled": False}, rev)

                    # Both the existing session and a fresh session sharing _MANIFEST_CACHE_BY_APP refresh immediately.
                    actions_same_session = [item.spec.action for item in session1.catalog()]
                    self.assertNotIn("reaction.search", actions_same_session)

                    session2 = CoreReplyToolSession(event, state2, app)
                    actions_new_session = [item.spec.action for item in session2.catalog()]
                    self.assertNotIn("reaction.search", actions_new_session)

                    # Toggle reactions back on and confirm immediate re-mount.
                    rev2 = store.settings()["revision"]
                    store.configure({"reactions_enabled": True}, rev2)
                    actions_restored = [item.spec.action for item in session2.catalog()]
                    self.assertIn("reaction.search", actions_restored)

                    # Defensive safety: a stub semantic lacking `.store` or raising `.settings()` never errors.
                    stub_app_no_store = _FakeSemanticApp(SimpleNamespace(catalog_for=lambda *a, **kw: ()), runtime)
                    session_stub = CoreReplyToolSession(event, state1, stub_app_no_store)
                    self.assertEqual(session_stub._semantic_manifest_token(), (None, False))
                    self.assertIsNotNone(session_stub._manifest_cache_key(("epoch", 7)))

                    bad_store_sem = SimpleNamespace(
                        store=SimpleNamespace(settings=MagicMock(side_effect=RuntimeError("db locked"))),
                        closed=False,
                        catalog_for=lambda *a, **kw: (),
                    )
                    session_bad = CoreReplyToolSession(event, state1, _FakeSemanticApp(bad_store_sem, runtime))
                    self.assertEqual(session_bad._semantic_manifest_token(), (None, False))
            finally:
                store.close()

    async def test_semantic_api_configure_clears_core_reply_tool_caches(self):
        controller = SimpleNamespace()
        api = SemanticWebAPI(controller)
        fake_service = SimpleNamespace(configure=AsyncMock(return_value={"revision": 2, "enabled": True}))
        fake_request = SimpleNamespace(
            username="admin",
            query={},
            body=AsyncMock(return_value=b'{"action":"configure","changes":{"enabled":true},"revision":1}'),
        )
        class _WeakApp:
            pass

        dummy_app = _WeakApp()
        _MANIFEST_CACHE_BY_APP[dummy_app] = {("k",): ("stale",)}

        with (
            patch("astrbot_host.semantic_api.request", fake_request),
            patch.object(
                api,
                "_prepare_post_sync",
                return_value=("configure", {"changes": {"enabled": True}, "revision": 1}, {}, fake_service, None, None),
            ),
            patch.object(api, "recheck", return_value=None),
            patch("astrbot_host.semantic_api.invalidate_perception_cache") as mock_invalidate,
            patch.object(api, "response", side_effect=lambda payload: payload),
        ):
            res = await api.post()

        self.assertEqual(res["settings"]["revision"], 2)
        self.assertEqual(len(_MANIFEST_CACHE_BY_APP), 0)
        mock_invalidate.assert_called_once_with(controller, "semantic")

    async def test_breeze_401_403_not_cached_as_mlx_and_save_clears_probe_cache(self):
        import aiohttp
        from astrbot.core.provider.register import provider_cls_map

        previous_entry = provider_cls_map.pop(BREEZE_PROVIDER_TYPE, None)
        try:
            breeze_provider.ensure_breeze_provider()
            provider_cls = provider_cls_map[BREEZE_PROVIDER_TYPE].cls_type

            class _FakeClientSession(aiohttp.ClientSession):
                def __init__(self, responses):
                    self._responses = list(responses)

                def get(self, url, **kwargs):
                    status, body = self._responses.pop(0)
                    return _FakeResponseContext(status, body)

            base_url = "http://127.0.0.1:8123/v1"
            instance = object.__new__(provider_cls)
            instance.api_base = base_url
            instance.api_key = "bad-key"
            instance.config_values = {"api_base": base_url, "api_key": "bad-key"}
            instance._local_impl = None
            instance._local_probe_info = None
            instance._shared_client_owner = None
            instance.client = None

            fake_session = _FakeClientSession([
                (401, b'{"detail":"unauthorized"}'),
                (403, b'{"detail":"forbidden"}'),
                (200, b'{"frame_rate":24,"model_digest":"abc"}'),
            ])
            instance._session = AsyncMock(return_value=fake_session)
            instance._request_headers = lambda: {"Authorization": "Bearer bad-key"}

            # 401 & 403 must NOT populate _LOCAL_PROBE_CACHE or lock _local_impl.
            self.assertEqual(await instance._probe_local(), LOCAL_IMPL_MLX)
            self.assertNotIn(base_url, breeze_provider._LOCAL_PROBE_CACHE)
            self.assertIsNone(instance._local_impl)

            self.assertEqual(await instance._probe_local(), LOCAL_IMPL_MLX)
            self.assertNotIn(base_url, breeze_provider._LOCAL_PROBE_CACHE)
            self.assertIsNone(instance._local_impl)

            # Once credentials are fixed and /model returns 200 official metadata, probe succeeds immediately.
            self.assertEqual(await instance._probe_local(), LOCAL_IMPL_OFFICIAL)
            self.assertIn(base_url, breeze_provider._LOCAL_PROBE_CACHE)
            self.assertEqual(breeze_provider._LOCAL_PROBE_CACHE[base_url][0], LOCAL_IMPL_OFFICIAL)

            # 404 still caches deterministically as MLX.
            clear_local_probe_cache()
            instance._local_impl = None
            fake_session_404 = _FakeClientSession([(404, b"not found")])
            instance._session = AsyncMock(return_value=fake_session_404)
            self.assertEqual(await instance._probe_local(), LOCAL_IMPL_MLX)
            self.assertIn(base_url, breeze_provider._LOCAL_PROBE_CACHE)
            self.assertEqual(breeze_provider._LOCAL_PROBE_CACHE[base_url][0], LOCAL_IMPL_MLX)

            # Saving the Breeze provider via ModelWebAPI.tts_provider_update must clear the probe cache.
            current_cfg = {
                "id": "breeze-local",
                "type": BREEZE_PROVIDER_TYPE,
                "provider_type": "text_to_speech",
                "api_base": base_url,
                "api_key": "old-key",
                "enable": True,
            }
            manager = SimpleNamespace(
                providers_config=[current_cfg],
                get_provider_config_by_id=lambda pid: current_cfg if pid == "breeze-local" else None,
                update_provider=AsyncMock(),
            )
            controller = SimpleNamespace(_control_lock=asyncio.Lock())
            model_api = ModelWebAPI(controller)
            fake_req = SimpleNamespace(
                body=AsyncMock(
                    return_value=json.dumps({
                        "provider_id": "breeze-local",
                        "values": {"api_key": "  Bearer sk-breeze-new  ", "api_base": f" {base_url} "},
                    }).encode("utf-8")
                )
            )
            with (
                patch("astrbot_host.model_api.request", fake_req),
                patch.object(model_api, "_authorized", return_value=None),
                patch.object(model_api, "_provider_manager", return_value=manager),
                patch.object(model_api, "_tts_schema_bundle", return_value={"by_type": {BREEZE_PROVIDER_TYPE: breeze_provider.breeze_editor_template()}, "templates": []}),
                patch.object(model_api, "_tts_provider_payload", return_value={"items": []}),
                patch.object(model_api, "_response", side_effect=lambda outcome: outcome),
                patch("astrbot_host.model_api.invalidate_perception_cache"),
            ):
                outcome = await model_api.tts_provider_update()

            self.assertTrue(outcome.is_success)
            self.assertNotIn(base_url, breeze_provider._LOCAL_PROBE_CACHE)
            saved_cfg = manager.update_provider.await_args.args[1]
            self.assertEqual(saved_cfg["api_key"], "sk-breeze-new")
            self.assertEqual(saved_cfg["api_base"], base_url)
        finally:
            if previous_entry is not None:
                provider_cls_map[BREEZE_PROVIDER_TYPE] = previous_entry

    async def test_group_model_api_and_integration_api_invalidate_perception_cache(self):
        controller = SimpleNamespace(context=None, _control_lock=asyncio.Lock())
        gapi = GroupModelWebAPI(controller, "target-1", "role-1")

        # 1) group_model_api.laya_save
        fake_laya_service = SimpleNamespace(save=MagicMock(), status=MagicMock(return_value={"enabled": True}))
        req_laya = SimpleNamespace(body=AsyncMock(return_value=b'{"revision":"r1","changes":{"enabled":true}}'))
        with (
            patch("astrbot_host.group_model_api.request", req_laya),
            patch.object(gapi, "_laya_authorized", AsyncMock(return_value=(object(), object()))),
            patch.object(gapi, "_laya_service", return_value=fake_laya_service),
            patch("astrbot_host.group_model_api.invalidate_perception_cache") as mock_inv_laya,
            patch("astrbot_host.group_model_api.outcome_response", side_effect=lambda o: o),
        ):
            res = await gapi.laya_save()
        self.assertTrue(res.is_success)
        mock_inv_laya.assert_called_once_with(controller, "model")

        # 2) group_model_api.configure
        fake_manager = SimpleNamespace(configure=MagicMock(return_value=Outcome.success({"task": {}})))
        req_cfg = SimpleNamespace(
            body=AsyncMock(
                return_value=json.dumps({
                    "kind": "memory.reflect",
                    "operation_key": "op-1",
                    "edit_token": "a" * 64,
                    "changes": {"provider": "p1"},
                    "reset": [],
                    "layer": "role",
                }).encode("utf-8")
            )
        )
        with (
            patch("astrbot_host.group_model_api.request", req_cfg),
            patch.object(gapi, "_prepare", AsyncMock(return_value=(object(), fake_manager, None))),
            patch("astrbot_host.group_model_api.invalidate_perception_cache") as mock_inv_cfg,
            patch("astrbot_host.group_model_api.outcome_response", side_effect=lambda o: o),
        ):
            res = await gapi.configure()
        self.assertTrue(res.is_success)
        mock_inv_cfg.assert_called_once_with(controller, "model")

        # 3) integration_api.lifecycle
        fake_registry = SimpleNamespace(
            reconcile_service=AsyncMock(),
            status=MagicMock(return_value={"state": "paused"}),
        )
        fake_ctrl = SimpleNamespace(
            _control_lock=asyncio.Lock(),
            _terminated=False,
            runtime=SimpleNamespace(installation_id="inst-1"),
            native_extensions=fake_registry,
            now=lambda: NOW,
        )
        iapi = IntegrationWebAPI(fake_ctrl)
        req_lc = SimpleNamespace(
            username="admin",
            query={},
            body=AsyncMock(
                return_value=json.dumps({
                    "extension_id": "together",
                    "action": "pause",
                    "expected_revision": 1,
                    "operation_key": "op-1",
                }).encode("utf-8")
            ),
        )
        fake_scope = ScopeRef("inst-1", "system", ScopeKind.PRIVATE, "ext:together", "bot-1", "acc-1", "conv-1", "sess-1")
        fake_mgmt = SimpleNamespace(
            OWNER="capability-mgmt",
            management_scope=MagicMock(return_value=fake_scope),
            change_lifecycle=MagicMock(return_value=Outcome.success({"revision": 2})),
        )
        fake_repo = SimpleNamespace(installation=MagicMock(return_value=Outcome.success({"extension_id": "together"})))
        with (
            patch("astrbot_host.integration_api.request", req_lc),
            patch("astrbot_host.integration_api.dashboard_operator", return_value=object()),
            patch("astrbot_host.integration_api.CapabilityManagementService", return_value=fake_mgmt),
            patch("astrbot_host.integration_api.CapabilityRepository", return_value=fake_repo),
            patch("astrbot_host.integration_api.invalidate_perception_cache") as mock_inv_ext,
            patch("astrbot_host.web_api.outcome_response", side_effect=lambda o: o),
        ):
            res = await iapi.lifecycle()
        self.assertTrue(res.is_success)
        mock_inv_ext.assert_called_once_with(fake_ctrl, "extensions")


class Class2RedactedDiagnosticLoggingTests(unittest.IsolatedAsyncioTestCase):
    async def test_tts_provider_test_logs_redacted_warning_on_failure_and_timeout(self):
        secret = "tok-tts-secret-9981"
        current_cfg = {
            "id": "tts-openai",
            "type": "openai_tts_api",
            "provider_type": "text_to_speech",
            "api_key": secret,
        }
        failing_instance = SimpleNamespace(
            test=AsyncMock(side_effect=RuntimeError(f"HTTP 401 Bearer {secret} api_key={secret} https://user:pw@tts.example/v1"))
        )
        manager = SimpleNamespace(
            providers_config=[current_cfg],
            inst_map={"tts-openai": failing_instance},
            get_provider_config_by_id=lambda _pid: current_cfg,
        )
        controller = SimpleNamespace(_control_lock=asyncio.Lock())
        api = ModelWebAPI(controller)
        req = SimpleNamespace(body=AsyncMock(return_value=b'{"provider_id":"tts-openai"}'))

        with (
            patch("astrbot_host.model_api.request", req),
            patch.object(api, "_authorized", return_value=None),
            patch.object(api, "_provider_manager", return_value=manager),
            patch.object(api, "_response", side_effect=lambda o: o),
            self.assertLogs("astrbot_host.model_api", level="WARNING") as cm,
        ):
            outcome = await api.tts_provider_test()

        self.assertTrue(outcome.is_success)
        self.assertEqual(outcome.value["code"], "tts_provider_test_failed")
        self.assertNotIn(secret, outcome.value["error"])
        joined_logs = "\n".join(cm.output)
        self.assertIn("tts-openai", joined_logs)
        self.assertNotIn(secret, joined_logs)
        self.assertNotIn("user:pw", joined_logs)

        # Timeout path also emits warning.
        timeout_instance = SimpleNamespace(test=AsyncMock(side_effect=asyncio.TimeoutError()))
        manager.inst_map["tts-openai"] = timeout_instance
        with (
            patch("astrbot_host.model_api.request", req),
            patch.object(api, "_authorized", return_value=None),
            patch.object(api, "_provider_manager", return_value=manager),
            patch.object(api, "_response", side_effect=lambda o: o),
            self.assertLogs("astrbot_host.model_api", level="WARNING") as cm_to,
        ):
            outcome_to = await api.tts_provider_test()
        self.assertEqual(outcome_to.value["code"], "tts_provider_test_timeout")
        self.assertTrue(any("超时" in line for line in cm_to.output))

    async def test_probe_voice_candidates_logs_redacted_warning(self):
        secret = "tok-voice-secret-4412"
        provider = SimpleNamespace(
            provider_config={"api_key": secret},
            get_audio=AsyncMock(side_effect=RuntimeError(f"403 rejected Authorization: Bearer {secret} api_key={secret}")),
        )
        controller = SimpleNamespace(_control_lock=asyncio.Lock(), context=object())
        api = ModelWebAPI(controller)

        with (
            patch.object(api, "_authorized", return_value=None),
            patch("astrbot_host.model_api._find_tts_provider", return_value=provider),
            self.assertLogs("astrbot_host.model_api", level="WARNING") as cm,
        ):
            res = await api._probe_voice_candidates(
                projection={"providers": [{"id": "tts-bad"}], "timeout_seconds": 3.0},
                language="zh",
                provider_id="tts-bad",
            )

        self.assertEqual(res["code"], "model_voice_probe_failed")
        self.assertNotIn(secret, res["error"])
        joined = "\n".join(cm.output)
        self.assertIn("model_voice_probe_failed", joined)
        self.assertNotIn(secret, joined)

    async def test_laya_client_and_api_failure_emit_redacted_warnings(self):
        secret = "tok-laya-primary-551"
        fb_secret = "tok-laya-fallback-772"
        fake_service = SimpleNamespace(
            store=SimpleNamespace(raw=lambda: {"api_key": secret, "fallback_api_key": fb_secret})
        )
        err = LayaClientError("laya_http_error", f"Laya HTTP 403：denied key {secret} fb {fb_secret}", http_status=403)

        with self.assertLogs("astrbot_host.model_api", level="WARNING") as cm_m:
            payload_m = ModelWebAPI._laya_client_failure(err, fake_service)
        self.assertEqual(payload_m["status"], "failed")
        self.assertNotIn(secret, payload_m["reason"])
        self.assertNotIn(fb_secret, payload_m["reason"])
        self.assertNotIn(secret, "\n".join(cm_m.output))
        self.assertNotIn(fb_secret, "\n".join(cm_m.output))

        with self.assertLogs("astrbot_host.group_model_api", level="WARNING") as cm_g:
            payload_g = GroupModelWebAPI._laya_client_failure(err, fake_service)
        self.assertEqual(payload_g["status"], "failed")
        self.assertNotIn(secret, "\n".join(cm_g.output))
        self.assertNotIn(fb_secret, "\n".join(cm_g.output))

        # LayaDecisionClient._post also emits a redacted warning on final HTTP failure.
        client = LayaDecisionClient(
            mode="remote",
            endpoint="https://laya.example.test/v1/systemone",
            api_key=secret,
            max_retries=0,
        )
        with (
            patch.object(
                client,
                "_post_httpx",
                AsyncMock(side_effect=LayaClientError("laya_http_error", f"Laya HTTP 401：bad {secret}", http_status=401)),
            ),
            patch.object(
                client,
                "_post_urllib",
                AsyncMock(side_effect=LayaClientError("laya_http_error", f"Laya HTTP 401：bad {secret}", http_status=401)),
            ),
            self.assertLogs("astrbot_host.laya_client", level="WARNING") as cm_c,
        ):
            with self.assertRaises(LayaClientError):
                await client._post("state", {"action": ["reply", "silent"]})
        self.assertNotIn(secret, "\n".join(cm_c.output))
        self.assertTrue(any("laya_http_error" in line for line in cm_c.output))

    async def test_local_probe_logs_redacted_warning_and_normalizes_bearer_header(self):
        secret = "tok-local-probe-883"
        self.assertEqual(
            local_probe._auth_headers(f"  Bearer {secret}  "),
            {"Authorization": f"Bearer {secret}", "X-API-Key": secret},
        )

        # ComfyUI HTTP 401
        with (
            patch("astrbot_host.native_extensions.image_native.local_probe._fetch_json_bounded", AsyncMock(return_value=(401, None))),
            self.assertLogs("astrbot_host.native_extensions.image_native.local_probe", level="WARNING") as cm_c401,
        ):
            res_c401 = await local_probe.probe_comfyui("http://127.0.0.1:8188", api_key=f"Bearer {secret}")
        self.assertFalse(res_c401["ok"])
        self.assertEqual(res_c401["status"], 401)
        self.assertTrue(any("401" in line for line in cm_c401.output))
        self.assertNotIn(secret, "\n".join(cm_c401.output))

        # ComfyUI transport error containing secret
        with (
            patch(
                "astrbot_host.native_extensions.image_native.local_probe._fetch_json_bounded",
                AsyncMock(side_effect=RuntimeError(f"failed with Bearer {secret}")),
            ),
            self.assertLogs("astrbot_host.native_extensions.image_native.local_probe", level="WARNING") as cm_cexc,
        ):
            res_cexc = await local_probe.probe_comfyui("http://127.0.0.1:8188", api_key=secret)
        self.assertFalse(res_cexc["ok"])
        self.assertNotIn(secret, res_cexc["error"])
        self.assertNotIn(secret, "\n".join(cm_cexc.output))

        # SD WebUI HTTP 403
        with (
            patch("astrbot_host.native_extensions.image_native.local_probe._fetch_json_bounded", AsyncMock(return_value=(403, None))),
            self.assertLogs("astrbot_host.native_extensions.image_native.local_probe", level="WARNING") as cm_s403,
        ):
            res_s403 = await local_probe.probe_sd_webui("http://127.0.0.1:7860", api_key=secret)
        self.assertFalse(res_s403["ok"])
        self.assertEqual(res_s403["status"], 403)
        self.assertTrue(any("403" in line for line in cm_s403.output))
        self.assertNotIn(secret, "\n".join(cm_s403.output))

    async def test_balance_test_logs_redacted_warning_on_failure_and_timeout(self):
        secret = "tok-balance-secret-612"
        controller = SimpleNamespace(
            _control_lock=asyncio.Lock(),
            config={"service_balance": {"api_key": secret}},
        )
        api = HostOptionsWebAPI(controller)
        req = SimpleNamespace(
            body=AsyncMock(
                return_value=json.dumps({"edit_token": "a" * 64, "changes": {"use_current": True}}).encode("utf-8")
            )
        )

        failing_port = SimpleNamespace(
            provider="newapi",
            provider_label="NewAPI",
            fetch=AsyncMock(side_effect=ValueError(f"401 Bearer {secret} api_key={secret} https://bill.example/api")),
        )
        with (
            patch("astrbot_host.host_options_api.request", req),
            patch.object(api, "_operator", return_value=object()),
            patch.object(api, "_balance_test_port", return_value=failing_port),
            patch("astrbot_host.web_api.outcome_response", side_effect=lambda o: o),
            self.assertLogs("astrbot_host.host_options_api", level="WARNING") as cm,
        ):
            outcome = await api.balance_test()
        self.assertFalse(outcome.is_success)
        self.assertEqual(outcome.failure.code, "balance_test_failed")
        joined = "\n".join(cm.output)
        self.assertIn("newapi", joined)
        self.assertNotIn(secret, joined)
        self.assertNotIn("bill.example", joined)

        timeout_port = SimpleNamespace(
            provider="newapi",
            provider_label="NewAPI",
            fetch=AsyncMock(side_effect=asyncio.TimeoutError()),
        )
        with (
            patch("astrbot_host.host_options_api.request", req),
            patch.object(api, "_operator", return_value=object()),
            patch.object(api, "_balance_test_port", return_value=timeout_port),
            patch("astrbot_host.web_api.outcome_response", side_effect=lambda o: o),
            self.assertLogs("astrbot_host.host_options_api", level="WARNING") as cm_to,
        ):
            outcome_to = await api.balance_test()
        self.assertEqual(outcome_to.failure.code, "balance_test_timeout")
        self.assertTrue(any("超时" in line for line in cm_to.output))


class Class3SecretAndFieldHygieneTests(unittest.TestCase):
    def test_laya_store_normalizes_bearer_whitespace_and_preserves_saved_keys_on_spaces(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = LayaSettingsStore(Path(tmp))
            rev1 = store.read()["revision"]
            saved = store.update(
                rev1,
                {
                    "mode": "remote",
                    "endpoint": "  https://laya.example.test/v1/systemone  ",
                    "remote_model": "  multilingual  ",
                    "api_key": "  Bearer  bEaReR  sk-laya-primary-01  ",
                    "fallback_mode": "jev",
                    "fallback_endpoint": "  https://jev.example.test/v1/chat/completions  ",
                    "fallback_api_key": "  bearer sk-laya-fallback-02  ",
                },
            )
            raw = store.raw()
            self.assertEqual(raw["endpoint"], "https://laya.example.test/v1/systemone")
            self.assertEqual(raw["remote_model"], "multilingual")
            self.assertEqual(raw["api_key"], "sk-laya-primary-01")
            self.assertEqual(raw["fallback_endpoint"], "https://jev.example.test/v1/chat/completions")
            self.assertEqual(raw["fallback_api_key"], "sk-laya-fallback-02")

            # Whitespace-only or bare "Bearer   " must preserve existing saved keys (never wipe them).
            saved2 = store.update(
                saved["revision"],
                {
                    "api_key": "     ",
                    "fallback_api_key": "  Bearer   ",
                },
            )
            raw2 = store.raw()
            self.assertEqual(raw2["api_key"], "sk-laya-primary-01")
            self.assertEqual(raw2["fallback_api_key"], "sk-laya-fallback-02")

            # Tokens starting with "bearer" WITHOUT whitespace (e.g., bearer_...) remain intact.
            saved3 = store.update(saved2["revision"], {"api_key": "  sk-bearer-inside-03  "})
            self.assertEqual(store.raw()["api_key"], "sk-bearer-inside-03")
            store.update(saved3["revision"], {"api_key": "  bearer_no_space_04  "})
            self.assertEqual(store.raw()["api_key"], "bearer_no_space_04")

    def test_tts_provider_update_normalizes_urls_models_bearer_and_preserves_secrets_on_spaces(self):
        api = ModelWebAPI(SimpleNamespace())
        schema_bundle = {
            "by_type": {
                "openai_tts_api": {
                    "fields": [
                        {"key": "api_key", "type": "string", "label": "API Key", "secret": True},
                        {"key": "api_base", "type": "string", "label": "API Base", "secret": False},
                        {"key": "model", "type": "string", "label": "Model", "secret": False},
                        {"key": "proxy", "type": "string", "label": "Proxy", "secret": True},
                    ]
                }
            }
        }
        current = {
            "id": "tts-1",
            "type": "openai_tts_api",
            "provider_type": "text_to_speech",
            "api_key": "saved-tts-key",
            "api_base": "https://old.example/v1",
            "model": "tts-old",
            "proxy": "http://127.0.0.1:7890",
        }
        # Normalize whitespace + Bearer on update.
        updated = api._normalized_tts_provider_update(
            current,
            {
                "values": {
                    "api_key": "  Bearer sk-tts-01  ",
                    "api_base": "  https://api.example/v1  ",
                    "model": "  gpt-4o-mini-tts  ",
                    "proxy": "  http://127.0.0.1:10809  ",
                }
            },
            schema_bundle=schema_bundle,
        )
        self.assertEqual(updated["api_key"], "sk-tts-01")
        self.assertEqual(updated["api_base"], "https://api.example/v1")
        self.assertEqual(updated["model"], "gpt-4o-mini-tts")
        self.assertEqual(updated["proxy"], "http://127.0.0.1:10809")

        # Submitting whitespace-only or "Bearer   " preserves existing saved secrets.
        kept = api._normalized_tts_provider_update(
            updated,
            {
                "values": {
                    "api_key": "   ",
                    "proxy": "   ",
                }
            },
            schema_bundle=schema_bundle,
        )
        self.assertEqual(kept["api_key"], "sk-tts-01")
        self.assertEqual(kept["proxy"], "http://127.0.0.1:10809")

        kept2 = api._normalized_tts_provider_update(
            updated,
            {"values": {"api_key": "  Bearer   "}},
            schema_bundle=schema_bundle,
        )
        self.assertEqual(kept2["api_key"], "sk-tts-01")

        # Keys starting with "bearer_" (no space) must never be corrupted.
        no_space = api._normalized_tts_provider_update(
            updated,
            {"values": {"api_key": "  bearer_tts_nospace  "}},
            schema_bundle=schema_bundle,
        )
        self.assertEqual(no_space["api_key"], "bearer_tts_nospace")

    def test_service_balance_normalizes_bearer_and_preserves_saved_secret_on_spaces(self):
        controller = SimpleNamespace(
            config={
                "service_balance": {
                    "url": "https://api.example.test",
                    "api_key": "saved-bal-key",
                    "user_id": "42",
                    "value_divisor": "500000",
                    "advanced_enabled": False,
                }
            },
            context=None,
        )
        api = HostOptionsWebAPI(controller)

        # Strip whitespace + Bearer prefix on save; keep bearer_ without space intact.
        cand, port = api._balance_candidate({"api_key": "  Bearer sk-bal-new-01  "})
        self.assertEqual(cand["service_balance"]["api_key"], "sk-bal-new-01")
        self.assertEqual(port.headers["Authorization"], "Bearer sk-bal-new-01")
        cand_ns, _ = api._balance_candidate({"api_key": "  bearer_bal_nospace  "})
        self.assertEqual(cand_ns["service_balance"]["api_key"], "bearer_bal_nospace")

        # Whitespace-only or "Bearer   " keeps existing saved key.
        controller.config["service_balance"]["api_key"] = "sk-bal-new-01"
        cand_space, _ = api._balance_candidate({"api_key": "   "})
        self.assertEqual(cand_space["service_balance"]["api_key"], "sk-bal-new-01")

        cand_bearer_only, _ = api._balance_candidate({"api_key": "  Bearer   "})
        self.assertEqual(cand_bearer_only["service_balance"]["api_key"], "sk-bal-new-01")

        # Clear with whitespace-only passes secret() validation (and advanced script mode can clear optional token).
        with patch("astrbot_host.host_options_api.configured_balance_port", return_value=SimpleNamespace(provider="newapi")):
            cand_cleared, _ = api._balance_candidate({"api_key": "   ", "clear_api_key": True})
        self.assertEqual(cand_cleared["service_balance"]["api_key"], "")

        # Advanced mode normalizes advanced_api_key, advanced_access_token, and strips advanced_proxy_url.
        adv_ctrl = SimpleNamespace(
            config={
                "service_balance": {
                    "advanced_enabled": True,
                    "advanced_from_astrbot": False,
                    "advanced_base_url": "https://adv.example.test",
                    "advanced_api_key": "old-adv-key",
                    "advanced_access_token": "old-adv-tok",
                    "advanced_proxy_url": "http://127.0.0.1:7890",
                    "advanced_script": "function run() { return {balance: 1}; }",
                    "advanced_user_id": "12",
                }
            },
            context=None,
        )
        adv_api = HostOptionsWebAPI(adv_ctrl)
        with patch("astrbot_host.host_options_api.configured_balance_port", return_value=SimpleNamespace(provider="script")):
            cand_adv, _ = adv_api._balance_candidate({
                "advanced_api_key": "  Bearer sk-adv-key-01  ",
                "advanced_access_token": "  bearer sk-adv-tok-02  ",
                "advanced_proxy_url": "  http://127.0.0.1:10809  ",
            })
        self.assertEqual(cand_adv["service_balance"]["advanced_api_key"], "sk-adv-key-01")
        self.assertEqual(cand_adv["service_balance"]["advanced_access_token"], "sk-adv-tok-02")
        self.assertEqual(cand_adv["service_balance"]["advanced_proxy_url"], "http://127.0.0.1:10809")

        with patch("astrbot_host.host_options_api.configured_balance_port", return_value=SimpleNamespace(provider="script")):
            cand_adv_keep, _ = adv_api._balance_candidate({
                "advanced_api_key": "   ",
                "advanced_access_token": "  Bearer   ",
                "advanced_proxy_url": "   ",
            })
        self.assertEqual(cand_adv_keep["service_balance"]["advanced_api_key"], "old-adv-key")
        self.assertEqual(cand_adv_keep["service_balance"]["advanced_access_token"], "old-adv-tok")
        self.assertEqual(cand_adv_keep["service_balance"]["advanced_proxy_url"], "http://127.0.0.1:7890")

        with self.assertRaises(TaskError):
            api._balance_candidate({"api_key": "sk-conflict", "clear_api_key": True})

    def test_quota_station_strips_bearer_and_preserves_token_on_spaces(self):
        spec = QuotaStationSpec(
            id="st-1",
            name="Test Relay",
            adapter_id="newapi",
            base_url="https://relay.example.test",
            auth_token="  bEaReR  sk-quota-01  ",
        )
        self.assertEqual(spec.auth_token, "sk-quota-01")
        spec_ns = QuotaStationSpec(
            id="st-2",
            name="Test Relay 2",
            adapter_id="newapi",
            base_url="https://relay.example.test",
            auth_token="  bearer_quota_nospace  ",
        )
        self.assertEqual(spec_ns.auth_token, "bearer_quota_nospace")

        with tempfile.TemporaryDirectory() as tmp:
            store = QuotaStationStore(Path(tmp))
            _, _, token0 = store.read()
            created, _, _, token1 = store.upsert_station(
                token0,
                {
                    "id": "st-1",
                    "name": "Test Relay",
                    "adapter_id": "newapi",
                    "base_url": "https://relay.example.test",
                    "auth_token": "  Bearer sk-quota-02  ",
                },
            )
            self.assertEqual(created.auth_token, "sk-quota-02")

            # Whitespace-only and "Bearer   " preserve existing token.
            updated, _, _, token2 = store.upsert_station(
                token1,
                {
                    "id": "st-1",
                    "name": "Test Relay",
                    "adapter_id": "newapi",
                    "base_url": "https://relay.example.test",
                    "auth_token": "   ",
                },
            )
            self.assertEqual(updated.auth_token, "sk-quota-02")

            updated2, _, _, _ = store.upsert_station(
                token2,
                {
                    "id": "st-1",
                    "name": "Test Relay",
                    "adapter_id": "newapi",
                    "base_url": "https://relay.example.test",
                    "auth_token": "  Bearer   ",
                },
            )
            self.assertEqual(updated2.auth_token, "sk-quota-02")

    def test_native_extension_settings_strips_urls_bearer_and_preserves_secrets_on_spaces(self):
        with tempfile.TemporaryDirectory() as tmp:
            reality = ExtensionSettings(Path(tmp), "reality")
            reality.update_fields({
                "home": {
                    "base_url": "  http://127.0.0.1:8123  ",
                    "access_token": "  Bearer sk-ha-token-01  ",
                },
                "mobile": {
                    "public_base_url": "  https://home.example.test  ",
                    "amap_api_key": "  bearer sk-amap-key-02  ",
                },
            })
            self.assertEqual(reality["home"]["base_url"], "http://127.0.0.1:8123")
            self.assertEqual(reality["home"]["access_token"], "sk-ha-token-01")
            self.assertEqual(reality["mobile"]["public_base_url"], "https://home.example.test")
            self.assertEqual(reality["mobile"]["amap_api_key"], "sk-amap-key-02")

            # Whitespace-only or bare "Bearer   " must NOT wipe saved secrets; bearer_ stays intact.
            reality.update_fields({
                "home": {"access_token": "   "},
                "mobile": {"amap_api_key": "  Bearer   "},
            })
            self.assertEqual(reality["home"]["access_token"], "sk-ha-token-01")
            self.assertEqual(reality["mobile"]["amap_api_key"], "sk-amap-key-02")
            reality.update_fields({"home": {"access_token": "  bearer_ext_nospace  "}})
            self.assertEqual(reality["home"]["access_token"], "bearer_ext_nospace")

            # Together ASR key/base also normalize cleanly.
            together = ExtensionSettings(Path(tmp), "together")
            together.update_fields({
                "speech": {
                    "deepseek_asr_api_base": "  https://asr.example.test/v1  ",
                    "deepseek_asr_api_key": "  Bearer sk-asr-key-03  ",
                },
            })
            self.assertEqual(together["speech"]["deepseek_asr_api_base"], "https://asr.example.test/v1")
            self.assertEqual(together["speech"]["deepseek_asr_api_key"], "sk-asr-key-03")
            together.update_fields({"speech": {"deepseek_asr_api_key": "   "}})
            self.assertEqual(together["speech"]["deepseek_asr_api_key"], "sk-asr-key-03")

            # Live password strips outer spaces but preserves literal content (no Bearer strip on password).
            live = ExtensionSettings(Path(tmp), "live")
            live.update_fields({"obs_ws_password": "  Bearer my-pass  "})
            self.assertEqual(live["obs_ws_password"], "Bearer my-pass")
            live.update_fields({"obs_ws_password": "   "})
            self.assertEqual(live["obs_ws_password"], "Bearer my-pass")


if __name__ == "__main__":
    unittest.main()
