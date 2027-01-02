"""End-to-end regression tests for Issue #1285:
Qzone host transport activation, OneBot get_cookies + g_tk adaptive credentials,
silent 401/403/-3000 refresh retry, zero-leak secret redaction, configuration
consumer lifecycle, local capability diagnostics, and model tool exposure.
"""

from __future__ import annotations

import asyncio
from dataclasses import replace
from datetime import datetime, timezone
import io
import json
import logging
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from PIL import Image

from tests import astrbot_data_root  # noqa: F401 - isolate ASTRBOT_ROOT before SDK imports

from astrbot.core.agent.tool import ToolSet

from astrbot_host.core_reply import CORE_REPLY_CONTEXT_EXTRA
from astrbot_host.core_reply_tools import inject_core_reply_tools, native_tool_name
from astrbot_host.qzone_client import QzoneHttpClient
from astrbot_host.qzone_transport import (
    COOKIE_FILE_NAME,
    build_qzone_transport,
    has_configured_onebot_platform,
    qzone_bot_candidates,
)
from companion_v2.adapters.astrbot.tools import QzoneToolPort
from companion_v2.capabilities.models import CapabilityAuthorizationState
from companion_v2.capabilities.repositories import CapabilityRepository
from companion_v2.configuration.models import ConfigLayer, ConfigTarget
from companion_v2.conversation.external_tools import ExternalToolInvocation
from companion_v2.diagnostics.models import CheckStatus, DiagnosticContext, DiagnosticQuery
from companion_v2.execution.models import TaskContext, TaskError
from companion_v2.foundation.refs import (
    AudienceRef,
    OperationRef,
    ScopeKind,
    ScopeRef,
    SubjectKind,
    SubjectRef,
    VersionRef,
)
from companion_v2.qzone.configuration import (
    GROUP as QZONE_GROUP,
    OWNER as QZONE_CONFIG_OWNER,
    target_for as qzone_target_for,
)
from companion_v2.identity_policy.models import (
    AuthenticatedHostPrincipal,
    AuthorizationTier,
    RoleBinding,
)
from companion_v2.identity_policy.object_access import ObjectAccessPolicy
from companion_v2.identity_policy.personas import (
    ConversationRoute,
    PersonaBinding,
    PersonaDirectory,
    PersonaSelector,
    SelectorKind,
)
from companion_v2.identity_policy.repository import PersistentIdentityDirectory
from companion_v2.qzone import protocol as P
from companion_v2.qzone.capability import (
    ALBUM_LIST_ACTION,
    COMMENT_ACTION,
    EXTENSION as QZONE_EXTENSION,
    LIKE_ACTION,
    PUBLISH_ACTION,
    READ_ACTION,
    TOPIC_SCENE_MENU,
    tool_descriptors,
)
from companion_v2.qzone.images import PublishImage
from companion_v2.qzone.service import QzoneService, owner_key
from companion_v2.qzone.topic_prompt import CONVERSATION_GUIDANCE as QZONE_CONVERSATION_GUIDANCE
from companion_v2.qzone.transport import TransportOutcome
from tests.test_host_application import HostFixture, NOW, SCOPE


SECRET_PSKEY = "pSkeySuperSecretToken998877"
SECRET_SKEY = "@skeySecret665544"
SECRET_PSKEY_NEW = "pSkeyRotatedFreshToken112233"
SECRET_SKEY_NEW = "@skeyRotated443322"


def _png_bytes(color=(30, 120, 210), size=(24, 24)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, format="PNG")
    return buf.getvalue()


class _FakeClock:
    def __init__(self, start: float = 1000.0):
        self.now = float(start)

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> float:
        self.now += float(seconds)
        return self.now


class _FakeOneBot:
    def __init__(self, *, responses=None, ws_clients=None, self_id: str = ""):
        self.calls: list[tuple[str, dict]] = []
        self._responses = dict(responses or {})
        if ws_clients is not None:
            self._wsr_api_clients = dict(ws_clients)
        if self_id:
            self.self_id = self_id

    async def call_action(self, action: str, **params):
        self.calls.append((action, dict(params)))
        domain = params.get("domain")
        for key in ((action, domain), action):
            if key in self._responses:
                val = self._responses[key]
                return val(params) if callable(val) else val
        return None


class _FakeEvent:
    def __init__(self, state: dict, *, platform_name: str = "aiocqhttp"):
        self._extras = {CORE_REPLY_CONTEXT_EXTRA: state}
        self.platform_meta = SimpleNamespace(name=platform_name)

    def get_extra(self, key, default=None):
        return self._extras.get(key, default)


class _FakeReq:
    def __init__(self, system_prompt: str = "BASE_SYSTEM_PROMPT"):
        self.func_tool = ToolSet(tools=[])
        self.system_prompt = system_prompt


class QzoneHostTransportDiscoveryTests(unittest.IsolatedAsyncioTestCase):
    def test_discovers_aiocqhttp_across_all_astrbot_platform_surfaces(self):
        client_a = _FakeOneBot(ws_clients={"100001": object()})
        platform_a = SimpleNamespace(meta=lambda: SimpleNamespace(name="aiocqhttp"), get_client=lambda: client_a)
        non_onebot = SimpleNamespace(meta=lambda: SimpleNamespace(name="qq_official"), get_client=lambda: object())

        # 1. AstrBot 4.28+ platform_manager.get_insts() without platform_insts attribute
        ctx_get_insts = SimpleNamespace(
            platform_manager=SimpleNamespace(get_insts=lambda: [non_onebot, platform_a]),
        )
        with patch.dict(os.environ, {"QZONE_COOKIE": ""}):
            self.assertEqual(qzone_bot_candidates(ctx_get_insts), (client_a,))
            self.assertIsNotNone(build_qzone_transport(ctx_get_insts))

        # 2. platform_manager._inst_map with .bot attribute fallback (no get_client)
        platform_bot_attr = SimpleNamespace(meta=SimpleNamespace(name="aiocqhttp"), bot=client_a)
        ctx_inst_map = SimpleNamespace(
            platform_manager=SimpleNamespace(_inst_map={"qq-1": {"inst": platform_bot_attr}}),
        )
        with patch.dict(os.environ, {"QZONE_COOKIE": ""}):
            self.assertEqual(qzone_bot_candidates(ctx_inst_map), (client_a,))
            self.assertIsNotNone(build_qzone_transport(ctx_inst_map))

        # 3. context.platforms dict
        ctx_platforms = SimpleNamespace(platforms={"qq-1": platform_a, "tg-1": non_onebot})
        with patch.dict(os.environ, {"QZONE_COOKIE": ""}):
            self.assertEqual(qzone_bot_candidates(ctx_platforms), (client_a,))
            self.assertIsNotNone(build_qzone_transport(ctx_platforms))

        # 4. Configured enabled aiocqhttp in platforms_config before load_platform completes
        ctx_cold = SimpleNamespace(
            platform_manager=SimpleNamespace(
                platform_insts=(),
                platforms_config=[{"id": "qq-1", "type": "aiocqhttp", "enable": True}],
            ),
        )
        with TemporaryDirectory() as tmp, patch.dict(os.environ, {"QZONE_COOKIE": ""}):
            self.assertTrue(has_configured_onebot_platform(ctx_cold))
            transport = build_qzone_transport(ctx_cold, data_root=Path(tmp))
            self.assertIsNotNone(transport)
            self.assertFalse(transport.is_transport_ready())

        # 5. Non-OneBot host without manual cookie degrades to None
        ctx_non_onebot = SimpleNamespace(
            platform_manager=SimpleNamespace(
                platform_insts=(non_onebot,),
                platforms_config=[{"id": "qq-off", "type": "qq_official", "enable": True}],
            ),
        )
        with TemporaryDirectory() as tmp, patch.dict(os.environ, {"QZONE_COOKIE": ""}):
            self.assertFalse(has_configured_onebot_platform(ctx_non_onebot))
            self.assertIsNone(build_qzone_transport(ctx_non_onebot, data_root=Path(tmp)))

    async def test_multi_bot_self_id_routing_and_fast_p_skey_plus_login_info_activation(self):
        bot_1 = _FakeOneBot(ws_clients={})
        bot_2 = _FakeOneBot(
            ws_clients={"200002": object()},
            responses={
                # NapCat / Lagrange frequently returns p_skey without uin on user.qzone.qq.com
                ("get_cookies", "user.qzone.qq.com"): {"cookies": f"p_skey={SECRET_PSKEY}; skey={SECRET_SKEY}"},
                "get_login_info": {"user_id": 200002, "nickname": "role-bot"},
            },
        )
        platforms = (
            SimpleNamespace(meta=lambda: SimpleNamespace(name="aiocqhttp"), get_client=lambda: bot_1),
            SimpleNamespace(meta=lambda: SimpleNamespace(name="aiocqhttp"), get_client=lambda: bot_2),
        )
        context = SimpleNamespace(platform_manager=SimpleNamespace(platform_insts=platforms))
        with patch.dict(os.environ, {"QZONE_COOKIE": ""}):
            transport = build_qzone_transport(context)
            self.assertIsNotNone(transport)
            # Without self_id, default stays pinned to first bot (no accidental cross-account switch).
            self.assertIs(transport._connection(), bot_1)
            self.assertFalse(transport.is_transport_ready())
            # With explicit self_id, routes to bot_2 cleanly.
            self.assertTrue(transport.is_transport_ready(self_id="200002"))
            cred = await transport.credential(self_id="200002")

        self.assertEqual(cred.uin, 200002)
        self.assertEqual(cred.secret, SECRET_PSKEY)
        self.assertEqual(cred.g_tk, P.gtk(SECRET_PSKEY))
        self.assertEqual(cred.source, "runtime")
        # Immediate get_login_info after obtaining p_skey: only 2 RPC calls instead of 18!
        self.assertEqual([name for name, _ in bot_2.calls], ["get_cookies", "get_login_info"])
        # Second call within TTL hits memory cache with zero new RPC calls.
        cached = await transport.credential(self_id="200002")
        self.assertEqual(cached, cred)
        self.assertEqual(len(bot_2.calls), 2)

    async def test_manual_cookie_file_takes_priority_over_onebot_and_never_leaks_secrets(self):
        bot = _FakeOneBot(
            ws_clients={"100001": object()},
            responses={("get_cookies", "user.qzone.qq.com"): {"cookies": f"uin=o100001; p_skey={SECRET_PSKEY}"}},
        )
        platform = SimpleNamespace(meta=lambda: SimpleNamespace(name="aiocqhttp"), get_client=lambda: bot)
        context = SimpleNamespace(platform_manager=SimpleNamespace(platform_insts=(platform,)))
        with TemporaryDirectory() as tmp, patch.dict(os.environ, {"QZONE_COOKIE": ""}):
            root = Path(tmp)
            (root / COOKIE_FILE_NAME).write_text(
                f"uin=o999888; p_skey={SECRET_PSKEY_NEW}; skey={SECRET_SKEY_NEW}",
                encoding="utf-8",
            )
            transport = build_qzone_transport(context, data_root=root)
            cred = await transport.credential()
            self.assertEqual(cred.source, "manual")
            self.assertEqual(cred.uin, 999888)
            self.assertEqual(cred.g_tk, P.gtk(SECRET_PSKEY_NEW))
            self.assertEqual(bot.calls, [])

            # Redaction check on note_auth_failure + diagnostic_snapshot + logs
            records: list[str] = []

            class _ListHandler(logging.Handler):
                def emit(self, record):
                    records.append(self.format(record))

            test_logger = logging.getLogger("test.qzone.redaction")
            test_logger.setLevel(logging.INFO)
            handler = _ListHandler()
            test_logger.addHandler(handler)
            transport._logger = test_logger
            try:
                leaked_error = (
                    f"HTTP 401 cookie=uin=o999888; p_skey={SECRET_PSKEY_NEW}; skey={SECRET_SKEY_NEW}; "
                    f"g_tk={cred.g_tk} bkn={cred.g_tk}"
                )
                transport.note_auth_failure(leaked_error)
                snap = transport.diagnostic_snapshot()
                state = transport.last_credential_state
            finally:
                test_logger.removeHandler(handler)

            serialized = json.dumps({"snap": snap, "state": state, "logs": records}, ensure_ascii=False)
            for secret in (SECRET_PSKEY_NEW, SECRET_SKEY_NEW, str(cred.g_tk), "999888"):
                self.assertNotIn(secret, serialized)
            self.assertEqual(state["state"], "failed")
            self.assertFalse(snap["has_cached_credential"])


class QzoneSilentAuthRefreshAndPublishTests(HostFixture, unittest.IsolatedAsyncioTestCase):
    def _core_context(self, app):
        scope = replace(
            SCOPE,
            native_scope_id=self.core.subject.subject_id,
            conversation_id="conv-qzone-silent",
            session_id="sess-qzone-silent",
        )
        personas = PersonaDirectory(app.runtime)
        if personas.route(scope) is None:
            personas.register_route(ConversationRoute(scope, user=self.core.subject), observed_at=NOW)
        role_binding = app.tasks.identity.resolve_role(scope, observed_at=NOW).unwrap()
        for cap in ("conversation.reply", "capability.view", "configuration.read", "configuration.write"):
            self.grant(self.core, scope, cap)
        return TaskContext(self.core, role_binding, AudienceRef(scope, (self.core.subject,)))

    def _configure_qzone_settings(self, app, context, changes: dict):
        target = qzone_target_for(context)
        snap = app.configuration.read(context.actor, target=target, group_id=QZONE_GROUP, observed_at=NOW).unwrap()
        op_id = f"cfg-{len(changes)}-{snap.revision}"
        op = OperationRef(op_id, QZONE_CONFIG_OWNER, target.authorization_scope, VersionRef(op_id, 1), op_id)
        app.configuration.patch(
            context.actor,
            target=target,
            group_id=QZONE_GROUP,
            operation=op,
            expected_edit_token=snap.edit_token,
            changes={f"{QZONE_GROUP}.{k}": v for k, v in changes.items()},
            observed_at=NOW,
        ).unwrap()

    async def test_401_and_3000_trigger_single_silent_refresh_and_retry_with_new_gtk(self):
        clock = _FakeClock()
        cookie_version = {"v": 1}

        def get_cookies_reply(_params):
            if cookie_version["v"] == 1:
                return {"cookies": f"uin=o100001; p_skey={SECRET_PSKEY}; skey={SECRET_SKEY}"}
            return {"cookies": f"uin=o100001; p_skey={SECRET_PSKEY_NEW}; skey={SECRET_SKEY_NEW}"}

        bot = _FakeOneBot(
            ws_clients={"100001": object()},
            responses={("get_cookies", "user.qzone.qq.com"): get_cookies_reply},
        )
        transport = QzoneHttpClient(bot_provider=lambda: bot, clock=clock)
        sent_requests = []

        async def fake_exchange(request, credential, timeout):
            sent_requests.append((request.description, request.params.get("g_tk"), credential.secret))
            # First request with stale p_skey is rejected with HTTP 401; rotate OneBot cookie before refresh!
            if credential.secret == SECRET_PSKEY:
                cookie_version["v"] = 2
                return TransportOutcome(status=401, text="", error=f"HTTP 401 p_skey={SECRET_PSKEY}")
            if request.description == "image.upload":
                return TransportOutcome(
                    status=200,
                    text=json.dumps({
                        "code": 0,
                        "data": {
                            "albumid": "alb-1",
                            "lloc": "lloc-1",
                            "sloc": "sloc-1",
                            "pic_bo": "bo-1",
                            "width": "24",
                            "height": "24",
                            "type": "1",
                        },
                    }),
                )
            if request.description == "post.publish":
                return TransportOutcome(status=200, text=json.dumps({"code": 0, "tid": "tid-img-1"}))
            if request.description == "feed.list":
                return TransportOutcome(
                    status=200,
                    text=json.dumps({
                        "code": 0,
                        "msglist": [{
                            "tid": "tid-img-1",
                            "uin": 100001,
                            "content": "带着小猫照片发一条说说",
                            "pic": [{"lloc": "lloc-1", "sloc": "sloc-1", "url1": "https://img.example/1.png"}],
                        }],
                    }),
                )
            return TransportOutcome(status=200, text=json.dumps({"code": 0}))

        transport._exchange = fake_exchange
        host = self.host(qzone_transport=transport)
        app = host.application
        await self.start(host)
        ctx = self._core_context(app)
        self._configure_qzone_settings(app, ctx, {
            "enabled": True,
            "publish_enabled": True,
            "topic_auto_enabled": True,
            "topic_require_confirmation": False,
        })
        from astrbot_host.qzone_access import ensure_qzone_access
        ensure_qzone_access(app, ctx, observed_at=NOW)

        image = PublishImage.read(_png_bytes(), mime_type="image/png", source_id="imgart_test_1")
        result = await app.qzone.publish(
            ctx,
            text="带着小猫照片发一条说说",
            topic="life_documentary",
            scene="role_activity",
            confidence=0.92,
            topic_confirmed=False,
            images=(image,),
            source_refs=("imgart_test_1",),
            operation_key="pub-img-401-refresh",
        )
        self.assertEqual(result["status"], "done")
        self.assertTrue(result["verified"])
        self.assertTrue(result["images_verified"])
        self.assertEqual(result["image_count"], 1)
        # First upload failed 401 with old g_tk -> silently refreshed -> retried with new g_tk -> published + verified!
        api_requests = [item for item in sent_requests if item[0] != "credential.qzonetoken"]
        self.assertEqual(api_requests[0], ("image.upload", P.gtk(SECRET_PSKEY), SECRET_PSKEY))
        self.assertEqual(api_requests[1], ("image.upload", P.gtk(SECRET_PSKEY_NEW), SECRET_PSKEY_NEW))
        self.assertEqual(api_requests[2], ("post.publish", P.gtk(SECRET_PSKEY_NEW), SECRET_PSKEY_NEW))
        self.assertEqual(api_requests[3], ("feed.list", P.gtk(SECRET_PSKEY_NEW), SECRET_PSKEY_NEW))
        self.assertEqual(len(bot.calls), 2)

    async def test_403_silent_refresh_and_delivery_unknown_never_retries(self):
        clock = _FakeClock()
        cookie_version = {"v": 1}

        def get_cookies_reply(_params):
            if cookie_version["v"] == 1:
                return {"cookies": f"uin=o100001; p_skey={SECRET_PSKEY}; skey={SECRET_SKEY}"}
            return {"cookies": f"uin=o100001; p_skey={SECRET_PSKEY_NEW}; skey={SECRET_SKEY_NEW}"}

        bot = _FakeOneBot(
            ws_clients={"100001": object()},
            responses={("get_cookies", "user.qzone.qq.com"): get_cookies_reply},
        )
        transport = QzoneHttpClient(bot_provider=lambda: bot, clock=clock)
        publish_calls = []

        async def fake_exchange(request, credential, timeout):
            publish_calls.append((request.description, credential.secret))
            if request.description == "feed.list" and credential.secret == SECRET_PSKEY:
                cookie_version["v"] = 2
                return TransportOutcome(status=403, text="", error="HTTP 403 Forbidden")
            if request.description == "feed.list":
                return TransportOutcome(
                    status=200,
                    text=json.dumps({"code": 0, "msglist": [{"tid": "t1", "uin": 100001, "content": "晴天"}]}),
                )
            if request.description == "post.publish":
                return TransportOutcome(status=0, error="投递结果未知", retryable=False, delivery_unknown=True)
            return TransportOutcome(status=200, text=json.dumps({"code": 0}))

        transport._exchange = fake_exchange
        host = self.host(qzone_transport=transport)
        app = host.application
        await self.start(host)
        ctx = self._core_context(app)
        self._configure_qzone_settings(app, ctx, {
            "enabled": True,
            "publish_enabled": True,
            "topic_auto_enabled": True,
            "topic_require_confirmation": False,
        })
        from astrbot_host.qzone_access import ensure_qzone_access
        ensure_qzone_access(app, ctx, observed_at=NOW)

        scanned = await app.qzone.scan(ctx, scope="own")
        self.assertEqual(scanned["count"], 1)
        self.assertEqual(publish_calls, [("feed.list", SECRET_PSKEY), ("feed.list", SECRET_PSKEY_NEW)])

        # Delivery-unknown POST must NEVER retry even once!
        with self.assertRaises(TaskError) as caught:
            await app.qzone.publish(
                ctx,
                text="超时未知测试",
                topic="life_documentary",
                scene="role_activity",
                confidence=0.9,
                topic_confirmed=False,
                operation_key="pub-unknown-no-retry",
            )
        self.assertEqual(caught.exception.code, "qzone_delivery_unknown")
        self.assertEqual([item for item in publish_calls if item[0] == "post.publish"],
                         [("post.publish", SECRET_PSKEY_NEW)])

    async def test_persistent_3000_auth_failure_blocks_and_redacts_secrets_without_looping(self):
        bot = _FakeOneBot(
            ws_clients={"100001": object()},
            responses={
                ("get_cookies", "user.qzone.qq.com"): {
                    "cookies": f"uin=o100001; p_skey={SECRET_PSKEY}; skey={SECRET_SKEY}",
                },
            },
        )
        transport = QzoneHttpClient(bot_provider=lambda: bot)
        calls = []

        async def always_3000(request, credential, timeout):
            calls.append(request.description)
            return TransportOutcome(
                status=200,
                text=json.dumps({
                    "code": -3000,
                    "message": f"请先登录 p_skey={SECRET_PSKEY} g_tk={credential.g_tk}",
                }),
            )

        transport._exchange = always_3000
        host = self.host(qzone_transport=transport)
        app = host.application
        await self.start(host)
        ctx = self._core_context(app)
        self._configure_qzone_settings(app, ctx, {"enabled": True})
        from astrbot_host.qzone_access import ensure_qzone_access
        ensure_qzone_access(app, ctx, observed_at=NOW)

        with self.assertRaises(TaskError) as caught:
            await app.qzone.scan(ctx, scope="own")
        self.assertEqual(caught.exception.code, "qzone_auth_blocked")
        # Same dead credential returned on refresh -> no redundant duplicate HTTP call!
        self.assertEqual(calls, ["feed.list"])
        # Neither exception, runtime state, nor transport state leaks p_skey or g_tk.
        err_text = str(caught.exception)
        state = app.qzone.state(ctx)
        t_state = transport.last_credential_state
        combined = json.dumps({"err": err_text, "state": state.document(), "transport": t_state}, ensure_ascii=False)
        self.assertNotIn(SECRET_PSKEY, combined)
        self.assertNotIn(str(P.gtk(SECRET_PSKEY)), combined)
        self.assertEqual(t_state["state"], "failed")
        self.assertEqual(state.last_auth_status, "blocked")


class QzoneDiagnosticsConsumerAndToolExposureTests(HostFixture, unittest.IsolatedAsyncioTestCase):
    def _core_context(self, app, *, conversation_id: str = "conv-qzone-diag"):
        scope = replace(
            SCOPE,
            native_scope_id=self.core.subject.subject_id,
            conversation_id=conversation_id,
            session_id="sess-qzone-diag",
        )
        personas = PersonaDirectory(app.runtime)
        if personas.route(scope) is None:
            personas.register_route(ConversationRoute(scope, user=self.core.subject), observed_at=NOW)
        role_binding = app.tasks.identity.resolve_role(scope, observed_at=NOW).unwrap()
        for cap in ("conversation.reply", "capability.view", "configuration.read", "configuration.write"):
            self.grant(self.core, scope, cap)
        return TaskContext(self.core, role_binding, AudienceRef(scope, (self.core.subject,)))

    def _set_qzone_config(self, app, context, changes: dict, *, op_suffix: str):
        target = qzone_target_for(context)
        snap = app.configuration.read(context.actor, target=target, group_id=QZONE_GROUP, observed_at=NOW).unwrap()
        op_id = f"qzone-cfg-{op_suffix}-{snap.revision}"
        op = OperationRef(op_id, QZONE_CONFIG_OWNER, target.authorization_scope, VersionRef(op_id, 1), op_id)
        app.configuration.patch(
            context.actor,
            target=target,
            group_id=QZONE_GROUP,
            operation=op,
            expected_edit_token=snap.edit_token,
            changes={f"{QZONE_GROUP}.{k}": v for k, v in changes.items()},
            observed_at=NOW,
        ).unwrap()

    def _inject_tools(self, app, context, *, req=None, profile="full"):
        req = req or _FakeReq()
        state = {
            "prepared": {
                "context": context,
                "event_id": f"evt-{context.scope.conversation_id}",
                "private_tool_profile": profile,
            },
            "authorize": lambda: None,
        }
        event = _FakeEvent(state)
        actions = inject_core_reply_tools(event, req, application=app, provision_image_access=False)
        return req, actions

    def _inspect_qzone_capability(self, app, context, *, capability_id: str | None = PUBLISH_ACTION):
        diag_ctx = DiagnosticContext(context.actor, context.role_binding, context.audience)
        report = app.diagnostics.inspect(
            diag_ctx,
            DiagnosticQuery(extension_id=QZONE_EXTENSION, capability_id=capability_id),
        ).unwrap()
        result = report.results[0]
        return result.status, result.code, json.loads(result.details_json)

    def _inspect_qzone_config(self, app, context, *, layer: ConfigLayer = ConfigLayer.ROLE):
        diag_ctx = DiagnosticContext(context.actor, context.role_binding, context.audience)
        if layer is ConfigLayer.ROLE:
            target = ConfigTarget(
                context.scope.installation_id, ConfigLayer.ROLE, context.role_binding.role,
                bot_id=context.scope.bot_id,
            )
        else:
            target = qzone_target_for(context)
        report = app.diagnostics.inspect(
            diag_ctx,
            DiagnosticQuery(target=target, group_id=QZONE_GROUP),
        ).unwrap()
        result = report.results[0]
        return result.status, result.code, json.loads(result.details_json)

    async def test_default_disabled_hides_tools_and_keeps_kv_prefix_clean(self):
        bot = _FakeOneBot(ws_clients={"100001": object()})
        transport = QzoneHttpClient(bot_provider=lambda: bot)
        host = self.host(qzone_transport=transport)
        app = host.application
        await self.start(host)
        ctx = self._core_context(app)

        req, actions = self._inject_tools(app, ctx)
        self.assertTrue(all(not action.startswith("qzone.") for action in actions))
        self.assertNotIn(QZONE_CONVERSATION_GUIDANCE, req.system_prompt)
        # Consumer IS started (not consumer_not_started!) and adopted on turn even while disabled.
        cfg_status, cfg_code, _ = self._inspect_qzone_config(app, ctx, layer=ConfigLayer.ROLE)
        self.assertEqual((cfg_status, cfg_code), (CheckStatus.PASS, "applied"))
        cfg_win_status, cfg_win_code, _ = self._inspect_qzone_config(app, ctx, layer=ConfigLayer.WINDOW)
        self.assertEqual((cfg_win_status, cfg_win_code), (CheckStatus.PASS, "applied"))
        # Zero OneBot RPC calls were made during tool injection or diagnostics!
        self.assertEqual(bot.calls, [])

    async def test_enabled_core_admin_exposes_publish_and_diagnostics_reports_ready(self):
        bot = _FakeOneBot(ws_clients={"100001": object()})
        transport = QzoneHttpClient(bot_provider=lambda: bot)
        host = self.host(qzone_transport=transport)
        app = host.application
        await self.start(host)
        ctx = self._core_context(app)

        # Turn on Qzone master switch only: feed.read is exposed, publish/like/comment stay hidden.
        self._set_qzone_config(app, ctx, {"enabled": True}, op_suffix="enable-read")
        req_read, actions_read = self._inject_tools(app, ctx)
        self.assertIn(READ_ACTION, actions_read)
        self.assertNotIn(PUBLISH_ACTION, actions_read)
        self.assertNotIn(ALBUM_LIST_ACTION, actions_read)
        self.assertNotIn(LIKE_ACTION, actions_read)
        self.assertNotIn(COMMENT_ACTION, actions_read)
        self.assertNotIn(QZONE_CONVERSATION_GUIDANCE, req_read.system_prompt)

        cap_status, cap_code, cap_details = self._inspect_qzone_capability(app, ctx)
        self.assertEqual((cap_status, cap_code), (CheckStatus.WARN, "qzone_publish_disabled"))
        self.assertFalse(cap_details["runtime_ready"])
        self.assertTrue(cap_details["consumer_started"])

        # Enable publish_enabled: qzone.post.publish & qzone.album.list appear + guidance injected!
        self._set_qzone_config(app, ctx, {
            "enabled": True,
            "publish_enabled": True,
            "topic_auto_enabled": True,
            "topic_require_confirmation": False,
        }, op_suffix="enable-publish")
        req1, actions1 = self._inject_tools(app, ctx)
        req2, actions2 = self._inject_tools(app, ctx)
        self.assertIn(PUBLISH_ACTION, actions1)
        self.assertIn(ALBUM_LIST_ACTION, actions1)
        self.assertIn(READ_ACTION, actions1)
        self.assertNotIn(LIKE_ACTION, actions1)
        self.assertNotIn(COMMENT_ACTION, actions1)
        self.assertIn(QZONE_CONVERSATION_GUIDANCE, req1.system_prompt)
        publish_name = native_tool_name(PUBLISH_ACTION)
        publish = req1.func_tool.get_tool(publish_name)
        self.assertNotIn(TOPIC_SCENE_MENU, publish.description)
        self.assertIn("images_verified=true", publish.description)
        lazy, _ = self._inject_tools(app, ctx, profile="on_demand")
        self.assertNotIn(QZONE_CONVERSATION_GUIDANCE, lazy.system_prompt)
        self.assertIn(TOPIC_SCENE_MENU, lazy.func_tool.get_tool(publish_name).description)
        native = _FakeReq()
        native.tool_schema_mode = "deferred_tool_search"
        self._inject_tools(app, ctx, req=native, profile="on_demand")
        self.assertIsNone(native.func_tool.get_tool("companion_tool_search"))
        self.assertIn(TOPIC_SCENE_MENU, native.func_tool.get_tool(publish_name).description)
        # LocalRoleTools catalog also matches static switches!
        local_actions = {spec.action for spec in app.tools.catalog_for(ctx)}
        self.assertIn(PUBLISH_ACTION, local_actions)
        self.assertNotIn(LIKE_ACTION, local_actions)
        # KV-cache determinism: repeated turns yield byte-identical tool order and system prompt.
        self.assertEqual([t.name for t in req1.func_tool.tools], [t.name for t in req2.func_tool.tools])
        self.assertEqual(req1.system_prompt, req2.system_prompt)
        self.assertIn(native_tool_name(PUBLISH_ACTION), [t.name for t in req1.func_tool.tools])

        # Diagnostics now reports PASS + qzone_capability_ready (NOT capability_runtime_unobserved!)
        cap_status, cap_code, cap_details = self._inspect_qzone_capability(app, ctx)
        self.assertEqual((cap_status, cap_code), (CheckStatus.PASS, "qzone_capability_ready"))
        self.assertTrue(cap_details["runtime_ready"])
        self.assertTrue(cap_details["device_online"])
        self.assertTrue(cap_details["tool_exposed"])
        self.assertIn(PUBLISH_ACTION, cap_details["exposed_actions"])
        self.assertTrue(cap_details["consumer_started"])
        self.assertTrue(cap_details["topic_auto_publish_ready"])

        # Configuration check reports applied (NOT consumer_not_started!)
        cfg_status, cfg_code, _ = self._inspect_qzone_config(app, ctx, layer=ConfigLayer.ROLE)
        self.assertEqual((cfg_status, cfg_code), (CheckStatus.PASS, "applied"))

        # Conversation rotation (/new or persona switch) seamlessly carries over active Qzone access!
        rotated_ctx = self._core_context(app, conversation_id="conv-rotated-2")
        _req_rot, actions_rot = self._inject_tools(app, rotated_ctx)
        self.assertIn(PUBLISH_ACTION, actions_rot)
        self.assertEqual(bot.calls, [])

    async def test_revocation_non_core_group_and_disconnected_ws_are_honestly_guarded(self):
        bot = _FakeOneBot(ws_clients={})  # Reverse WS disconnected!
        transport = QzoneHttpClient(bot_provider=lambda: bot)
        host = self.host(qzone_transport=transport)
        app = host.application
        await self.start(host)
        ctx = self._core_context(app)

        self._set_qzone_config(app, ctx, {"enabled": True, "publish_enabled": True}, op_suffix="ws-down")
        _req, actions = self._inject_tools(app, ctx)
        self.assertIn(PUBLISH_ACTION, actions)
        # Capability diagnostic honestly reports WS channel not ready (NOT unobserved, NOT false PASS!).
        cap_status, cap_code, cap_details = self._inspect_qzone_capability(app, ctx)
        self.assertEqual((cap_status, cap_code), (CheckStatus.WARN, "qzone_host_channel_not_ready"))
        self.assertFalse(cap_details["runtime_ready"])
        self.assertFalse(cap_details["device_online"])

        # Explicit consent revocation is NEVER overwritten by ensure_qzone_access.
        repo = CapabilityRepository(app.runtime)
        existing = repo.consent(
            extension_id=QZONE_EXTENSION,
            capability_id=PUBLISH_ACTION,
            subject=ctx.actor.subject,
            scope=ctx.scope,
        ).unwrap()
        repo.set_authorization(
            extension_id=QZONE_EXTENSION,
            capability_id=PUBLISH_ACTION,
            subject=ctx.actor.subject,
            scope=ctx.scope,
            state=CapabilityAuthorizationState.REVOKED,
            expected_revision=existing.revision,
            observed_at=NOW,
        ).unwrap()
        _req_rev, actions_rev = self._inject_tools(app, ctx)
        self.assertNotIn(PUBLISH_ACTION, actions_rev)

        # Non-core private user is NEVER auto-provisioned.
        identities = PersistentIdentityDirectory(app.runtime)
        policy = ObjectAccessPolicy(app.runtime)
        std_principal = AuthenticatedHostPrincipal(
            SCOPE.installation_id, "host", "onebot", "standard-user", SCOPE.bot_id, SCOPE.account_id,
        )
        std_subject = SubjectRef(SCOPE.installation_id, SubjectKind.HUMAN, "standard-user")
        identities.bind(
            binding_id="std-bind", principal=std_principal, subject=std_subject,
            valid_from=NOW, expected_revision=identities.revision,
        )
        policy.set_tier(std_subject, AuthorizationTier.STANDARD, expected_revision=policy.revision, observed_at=NOW)
        std_actor = identities.resolve_authenticated(std_principal, observed_at=NOW).unwrap()
        std_scope = replace(SCOPE, native_scope_id="std-u", conversation_id="std-conv", session_id="std-sess")
        PersonaDirectory(app.runtime).register_route(
            ConversationRoute(std_scope, user=std_subject), observed_at=NOW,
        )
        std_ctx = TaskContext(
            std_actor,
            RoleBinding(std_scope, ctx.role_binding.role, 1),
            AudienceRef(std_scope, (std_subject,)),
        )
        _req_std, actions_std = self._inject_tools(app, std_ctx)
        self.assertTrue(all(not action.startswith("qzone.") for action in actions_std))

    async def test_absent_transport_reports_clear_unavailability_in_diagnostics(self):
        host = self.host(qzone_transport=None)
        app = host.application
        await self.start(host)
        ctx = self._core_context(app)

        self.assertIsNone(app.qzone)
        # No transport -> qzone tools are never mounted and diagnostics explains transport unavailability.
        req, actions = self._inject_tools(app, ctx)
        self.assertTrue(all(not action.startswith("qzone.") for action in actions))
        self.assertNotIn(QZONE_CONVERSATION_GUIDANCE, req.system_prompt)
        cap_status, cap_code, cap_details = self._inspect_qzone_capability(app, ctx)
        self.assertEqual((cap_status, cap_code), (CheckStatus.NOT_APPLICABLE, "capability_not_installed"))
        self.assertFalse(cap_details["service_assembled"])
        self.assertFalse(cap_details["transport_ready"])
        self.assertIn("aiocqhttp", cap_details["remediation"])

    async def test_tool_port_end_to_end_image_publish_and_group_chat_isolation(self):
        bot = _FakeOneBot(
            ws_clients={"100001": object()},
            responses={
                ("get_cookies", "user.qzone.qq.com"): {
                    "cookies": f"uin=o100001; p_skey={SECRET_PSKEY}; skey={SECRET_SKEY}; qzonetoken=tok-e2e",
                },
            },
        )
        transport = QzoneHttpClient(bot_provider=lambda: bot)

        async def fake_exchange(request, credential, timeout):
            if request.description == "image.upload":
                return TransportOutcome(
                    status=200,
                    text=json.dumps({
                        "code": 0,
                        "data": {
                            "albumid": "alb-e2e",
                            "lloc": "lloc-e2e",
                            "sloc": "sloc-e2e",
                            "pic_bo": "bo-e2e",
                            "width": "24",
                            "height": "24",
                            "type": "1",
                        },
                    }),
                )
            if request.description == "post.publish":
                return TransportOutcome(status=200, text=json.dumps({"code": 0, "tid": "tid-e2e"}))
            if request.description == "feed.list":
                return TransportOutcome(
                    status=200,
                    text=json.dumps({
                        "code": 0,
                        "msglist": [{
                            "tid": "tid-e2e",
                            "uin": 100001,
                            "content": "午后咖啡和阳光",
                            "pic": [{"lloc": "lloc-e2e", "sloc": "sloc-e2e", "url1": "https://img.example/e2e.png"}],
                        }],
                    }),
                )
            return TransportOutcome(status=200, text=json.dumps({"code": 0}))

        transport._exchange = fake_exchange
        host = self.host(qzone_transport=transport)
        app = host.application
        await self.start(host)
        ctx = self._core_context(app)
        self._set_qzone_config(app, ctx, {
            "enabled": True,
            "publish_enabled": True,
            "topic_auto_enabled": True,
            "topic_require_confirmation": False,
        }, op_suffix="e2e-pub")

        # 1. Private turn exposes qzone.post.publish and executes end-to-end with an album image via QzoneToolPort.
        _req, actions = self._inject_tools(app, ctx)
        self.assertIn(PUBLISH_ACTION, actions)
        descriptor = next(item for item in tool_descriptors() if item.tool.action == PUBLISH_ACTION)
        invocation = ExternalToolInvocation(
            invocation_id="inv-e2e-pub",
            parent_task_id="task-e2e",
            tool_call_id="call-e2e",
            context=ctx,
            descriptor=descriptor,
            arguments_json=json.dumps({
                "text": "午后咖啡和阳光",
                "topic": "life_documentary",
                "scene": "role_activity",
                "confidence": 0.91,
                "image_ids": ["imgart_e2e_1"],
            }),
            deadline_at=NOW,
        )
        image = PublishImage.read(_png_bytes(), mime_type="image/png", source_id="imgart_e2e_1")
        with patch("companion_v2.qzone.images.album_images", return_value=((image,), ("imgart_e2e_1",))):
            response = await app.native_tool_port.invoke("qzone:" + PUBLISH_ACTION, invocation)
        self.assertEqual((response.state, response.effect), ("succeeded", "committed"))
        payload = json.loads(response.source.payload)
        self.assertTrue(payload["verified"])
        self.assertTrue(payload["images_verified"])
        self.assertEqual(payload["image_count"], 1)
        # No secret leaks in tool response payload!
        self.assertNotIn(SECRET_PSKEY, response.source.payload)
        self.assertNotIn(SECRET_SKEY, response.source.payload)

        # 2. Group chat never exposes any Qzone tool even for core admin when Qzone is enabled.
        group_scope = replace(
            ctx.scope,
            kind=ScopeKind.GROUP,
            native_scope_id="group-99",
            conversation_id="group-conv-99",
            session_id="group-sess-99",
        )
        PersonaDirectory(app.runtime).register_route(
            ConversationRoute(group_scope, group_id="group-99"), observed_at=NOW,
        )
        from companion_v2.conversation.group_context import group_audience
        group_role = app.tasks.identity.resolve_role(group_scope, observed_at=NOW).unwrap()
        self.grant(self.core, group_scope, "conversation.reply")
        self.grant(self.core, group_scope, "text")
        group_ctx = TaskContext(self.core, group_role, group_audience(group_scope, self.core.subject))
        req_group, actions_group = self._inject_tools(app, group_ctx)
        self.assertTrue(all(not action.startswith("qzone.") for action in actions_group))
        self.assertNotIn(QZONE_CONVERSATION_GUIDANCE, req_group.system_prompt)


if __name__ == "__main__":
    unittest.main()
