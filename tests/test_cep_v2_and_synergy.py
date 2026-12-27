"""Comprehensive unit & integration tests for CEP v2 microkernel and Android/Map synergy."""

from __future__ import annotations

import asyncio
import base64
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import tempfile
import time
from types import SimpleNamespace as NS
import unittest
import unittest.mock

from astrbot_host.core_reply import CORE_REPLY_CONTEXT_EXTRA
from astrbot_host.core_reply_image_prompt import append_image_scene_context
from astrbot_host.core_reply_mobile import life_signals_scene_snapshot
from astrbot_host.core_reply_perception import (
    inject_core_reply_perception_context,
    prefetch_core_reply_perception_io,
)
from astrbot_host.extension_bus import (
    ACTIVITY_LEASE_MAX_TTL_SECONDS,
    ACTIVITY_LEASE_MIN_TTL_SECONDS,
    AFTERGLOW_MAX_MOOD_CUE_CHARS,
    AFTERGLOW_MAX_SUMMARY_CHARS,
    ALLOWED_EXTENSION_DATA_CAPABILITIES,
    CEP_PROTOCOL_VERSION,
    CEP_V1_PROTOCOL_VERSION,
    CEP_V2_PROTOCOL_VERSION,
    EXTERNAL_PROACTIVE_PROTOCOL_VERSION,
    EXTERNAL_STATE_MAX_SUMMARY_CHARS,
    EXTERNAL_STATE_PROTOCOL_VERSION,
    EXTENSION_ARTIFACT_PROTOCOL_VERSION,
    GAME_SESSION_PROTOCOL_VERSION,
    STANDARD_EVENT_TOPICS,
    desensitize_for_group,
    negotiate_cep_capabilities,
)
from astrbot_host.integration_registry import UnifiedCompanionExtensionAPI
from astrbot_host.multi_session import MultiHostSession
from astrbot_host.native_extensions.reality.mobile_gateway import (
    MobileGatewayMixin,
    _MobileRequestState,
    _mobile_request_state,
)
from astrbot_host.native_extensions.reality.mobile_life_signals_helper import (
    MAX_EPHEMERAL_TOKENS,
    estimate_tokens,
)
from companion_v2.diagnostics.extension_readonly import (
    PROACTIVE_CONTACT_STATUS_SCHEMA,
    read_role_context_snapshot,
)
from companion_v2.execution.models import encode, stamp
from companion_v2.foundation.refs import AudienceRef, ScopeKind, ScopeRef, SubjectKind, SubjectRef
from companion_v2.identity_policy.models import AuthenticatedHostPrincipal, ResolvedIdentity, RoleBinding
from companion_v2.proactive.scheduling import ContactSchedule
from companion_v2.proactive.service import ProactiveContacts
from companion_v2.storage.runtime import StorageRuntime


NOW = datetime(2026, 12, 10, 14, 0, 0, tzinfo=timezone.utc)
TOKEN = "cep-v2-mobile-test-token-0123456789abcdef"


def _make_private_context(
    user_id: str = "u-1001",
    *,
    role_id: str = "role-alpha",
    platform: str = "qq-main",
    account_id: str = "acc-1",
    bot_id: str = "bot-1",
    installation_id: str = "inst-cep2",
):
    scope = ScopeRef(
        installation_id,
        platform,
        ScopeKind.PRIVATE,
        user_id,
        bot_id,
        account_id,
        f"conv-{user_id}",
        f"sess-{user_id}",
    )
    principal = AuthenticatedHostPrincipal(
        installation_id, "host-1", platform, user_id, bot_id=bot_id, account_id=account_id,
    )
    user_subject = SubjectRef(installation_id, SubjectKind.HUMAN, f"human-{user_id}")
    role_subject = SubjectRef(installation_id, SubjectKind.BOT, role_id)
    actor = ResolvedIdentity(principal, user_subject, f"bind-{user_id}", 1, 1)
    binding = RoleBinding(scope, role_subject, 1)
    return NS(
        key=f"ctx-{user_id}-{role_id}",
        scope=scope,
        actor=actor,
        role_binding=binding,
        audience=AudienceRef(scope, (user_subject,)),
    )


def _make_group_context(group_id: str = "g-9001", *, role_id: str = "role-alpha"):
    scope = ScopeRef("inst-cep2", "qq-main", ScopeKind.GROUP, group_id, "bot-1", "acc-1", f"conv-{group_id}", group_id)
    principal = AuthenticatedHostPrincipal("inst-cep2", "host-1", "qq-main", "member-1", bot_id="bot-1", account_id="acc-1")
    user_subject = SubjectRef("inst-cep2", SubjectKind.HUMAN, "human-member-1")
    role_subject = SubjectRef("inst-cep2", SubjectKind.BOT, role_id)
    actor = ResolvedIdentity(principal, user_subject, "bind-g", 1, 1)
    binding = RoleBinding(scope, role_subject, 1)
    return NS(key=f"ctx-group-{group_id}", scope=scope, actor=actor, role_binding=binding)


def _make_stub_api(*, session=None, settings=None, native_extensions=None):
    host_ctx = NS(get_all_stars=lambda: ())
    controller = NS(
        context=host_ctx,
        _terminated=False,
        now=lambda: NOW,
        session=session,
        last_session=None,
        settings=settings,
        native_extensions=native_extensions,
        runtime=getattr(getattr(session, "application", None), "runtime", None),
    )
    api = UnifiedCompanionExtensionAPI(controller, claim=True)
    return controller, host_ctx, api


class _TestMobileGateway(MobileGatewayMixin):
    def __init__(self, api, *, context=None):
        api.reality_mobile_context = lambda uid: {
            "schema": "companion.reality-mobile-context.v1",
            "user_id": uid,
            "context_key": f"ctx-{uid}",
            "scope_key": f"scope-{uid}",
            "subject_ref": f"human:{uid}",
            "snapshot_authorized": True,
            "camera_authorized": False,
        }
        self.api = api
        self.context = context if context is not None else NS(get_all_stars=lambda: ())
        self._mobile_gateway_init()
        self._cfg_map = {
            "mobile.enabled": True,
            "mobile.pairing_token": "pair-tok-cep-v2-0123456789abcdef",
            "mobile.proxy_rooms": True,
            "mobile.activity_enabled": False,
            "mobile.telemetry_enabled": False,
            "mobile.screen_upload_enabled": False,
        }

    def _cfg_bool(self, key: str, default: bool = False) -> bool:
        return bool(self._cfg_map.get(key, default))

    def _cfg_str(self, key: str, default: str = "") -> str:
        return str(self._cfg_map.get(key, default))

    def _cfg_int(self, key: str, default: int = 0, low: int = 0, high: int = 65535) -> int:
        return max(low, min(high, int(self._cfg_map.get(key, default))))

    def v2_host_api(self):
        return self.api

    def store_test_session(self, token: str, user_id: str) -> None:
        self._cfg_map["mobile.allowed_user_id"] = user_id
        now = time.time()
        self._mobile_store_session(
            token,
            {
                "user_id": user_id,
                "device_name": "TestAndroid",
                "created_at": now,
                "last_seen_at": now,
                "expires_at": now + 3600,
                "snapshot_subject_ref": f"human:{user_id}",
                "snapshot_context_key": f"ctx-{user_id}",
            },
        )

    def _mobile_location_snapshot(self, user_id: str, *, prompt_safe: bool = False, precise_location: bool = False):
        return {"available": False}

    def _mobile_device_snapshot(self, user_id: str):
        return {"available": False}

    def _mobile_activity_snapshot(self, user_id: str, *, prompt_safe: bool = False):
        return {"available": False}

    def _mobile_telemetry_snapshot(self, user_id: str, *, prompt_safe: bool = False):
        return {"available": False}


def _register_and_grant(
    api: UnifiedCompanionExtensionAPI,
    extension_id: str,
    *,
    capabilities,
    accounts,
    roles=None,
    windows=None,
) -> str:
    token = api.register_extension(extension_id, capabilities=capabilities)
    api.grant_extension_accounts(
        extension_id,
        accounts,
        authorized_roles=roles,
        authorized_windows=windows,
        host_grant_authority=api.controller._cep_v2_grant_authority,
    )
    return token


class CepV2CapabilitiesAndEmptyShortCircuitTests(unittest.IsolatedAsyncioTestCase):
    def test_capabilities_matrix_and_standard_event_topics(self):
        self.assertEqual(CEP_PROTOCOL_VERSION, "cep.v2")
        self.assertEqual(CEP_V1_PROTOCOL_VERSION, "cep.v1")
        self.assertEqual(CEP_V2_PROTOCOL_VERSION, "cep.v2")
        required_topics = {
            "world.presence_changed",
            "external.state.updated",
            "external.activity.changed",
            "game.session.ended",
            "proactive.contact.delivered",
            "turn.semantics_resolved",
            "room.state_synced",
            "extension.media_moment.active_chat",
        }
        self.assertTrue(required_topics.issubset(STANDARD_EVENT_TOPICS))

        _ctrl, _ctx, api = _make_stub_api()
        caps = api.capabilities()
        self.assertEqual(caps["api_version"], "companion.product.v1")
        self.assertEqual(caps["lifecycle_state"], "ready")
        self.assertEqual(caps["cep_protocol_version"], "cep.v1")
        self.assertEqual(caps["cep_v2_version"], "cep.v2")
        self.assertEqual(caps["supported_cep_versions"], ["cep.v1", "cep.v2", "cep.v2.5"])
        self.assertIn("product_id", caps)
        self.assertIn("implemented_domains", caps)
        expected_matrix = {
            "cep": "cep.v2",
            "external_memory": "companion.external-memory.v1",
            "readonly_context": "companion.readonly-context.v1",
            "external_state": EXTERNAL_STATE_PROTOCOL_VERSION,
            "external_proactive": EXTERNAL_PROACTIVE_PROTOCOL_VERSION,
            "game_session": GAME_SESSION_PROTOCOL_VERSION,
            "artifact_read": EXTENSION_ARTIFACT_PROTOCOL_VERSION,
        }
        for key, version in expected_matrix.items():
            self.assertEqual(caps[key], version)
            self.assertEqual(caps["protocols"][key], version)
        self.assertTrue(api.negotiate_cep(client_versions=("cep.v2", "cep.v1"))["ok"])
        self.assertEqual(
            negotiate_cep_capabilities({"cep_protocol_version": "cep.v1", "cep_primitives": ["event_bus"]}, client_versions=("cep.v2", "cep.v1"))["negotiated_version"],
            "cep.v1",
        )

    async def test_o1_empty_bus_adds_zero_scene_parts_and_preserves_system_hash(self):
        priv = _make_private_context("u-1")
        app = NS(state_maintenance=NS(bindings={priv.key: (priv, "R")}))
        _ctrl, host_ctx, api = _make_stub_api(session=NS(application=app))
        tok_idle = _register_and_grant(
            api,
            "ext_idle_probe",
            capabilities=ALLOWED_EXTENSION_DATA_CAPABILITIES,
            accounts=("u-1",),
        )
        self.assertEqual(api.list_external_states(extension_id="ext_idle_probe", extension_token=tok_idle, user_id="u-1"), [])
        self.assertEqual(api.active_activity_leases(extension_id="ext_idle_probe", extension_token=tok_idle, user_id="u-1"), [])
        self.assertEqual(api.recent_external_afterglows(extension_id="ext_idle_probe", extension_token=tok_idle, user_id="u-1"), [])
        self.assertEqual(api.list_proactive_abilities(), [])
        self.assertFalse(api.extension_bus.has_external_scene_data())
        self.assertFalse(api.extension_bus.is_external_busy(user_id="u-1"))
        self.assertEqual(api.extension_bus.build_scene_snapshot(user_id="u-1"), {})
        self.assertEqual(await api.extension_bus.collect_visual_brief_v2(user_id="u-1"), "")

        sys_prompt = "STATIC_LAYER1_PREFIX_IMMUTABLE"
        before_hash = hashlib.sha256(sys_prompt.encode("utf-8")).hexdigest()
        req = NS(system_prompt=sys_prompt, prompt="hi", extra_user_content_parts=[], contexts=[], model="m1")
        state = {"prepared": {"context": priv, "turn_id": "t-1"}}
        ev = NS(get_extra=lambda k, d=None: state if k == CORE_REPLY_CONTEXT_EXTRA else d)
        prefetched = await prefetch_core_reply_perception_io(ev, req, native_context=host_ctx, application=None)
        self.assertNotIn("companion_scene", prefetched)
        await inject_core_reply_perception_context(ev, req, native_context=host_ctx, application=None, prefetched=prefetched)
        self.assertEqual(hashlib.sha256(req.system_prompt.encode("utf-8")).hexdigest(), before_hash)
        self.assertEqual(req.extra_user_content_parts, [])


class CepV2ExternalStateProtocolTests(unittest.IsolatedAsyncioTestCase):
    async def test_external_state_ttl_unload_desensitize_exclude_actions_and_zone_c(self):
        priv_a = _make_private_context("u-a", role_id="role-a")
        priv_b = _make_private_context("u-b", role_id="role-a")
        app = NS(state_maintenance=NS(bindings={priv_a.key: (priv_a, "A"), priv_b.key: (priv_b, "B")}))
        _ctrl, host_ctx, api = _make_stub_api(session=NS(application=app))
        tok_world = _register_and_grant(
            api,
            "ext_world",
            capabilities=("external_state.write", "external_state.read"),
            accounts=("u-a", "u-b"),
        )

        events_seen = []
        api.subscribe_event("external.state.updated", lambda p: events_seen.append(p), subscriber_id="test-st")

        t0 = 1_700_000_000.0
        receipt = api.put_external_state(
            "world.scene",
            "current_place",
            {
                "summary": "在窗边书桌看雨 31.2304, 121.4737 电量85% " + ("x" * 200),
                "facts": {"city": "Vienna", "latitude": 48.2082, "battery": 85, "weather": "rain"},
                "room_category": "study",
                "busy_hint": "soft",
                "usage_hints": ["chat_ambient", "daily_selfie"],
                "exclude_actions": ["image.edit", "cosplay"],
            },
            extension_id="ext_world",
            extension_token=tok_world,
            user_id="u-a",
            role_id="role-a",
            scope="private",
            ttl_seconds=300,
            priority=80,
            now=t0,
        )
        self.assertTrue(receipt["ok"])
        self.assertEqual(receipt["revision"], 1)
        self.assertTrue(receipt["token"].startswith("extstate:"))
        await asyncio.sleep(0.02)
        self.assertTrue(events_seen and events_seen[-1]["action"] == "put")

        # Private read for u-a succeeds with bounded summary <=160 chars
        states_a = api.list_external_states(extension_id="ext_world", extension_token=tok_world, user_id="u-a", role_id="role-a", scope="private", now=t0 + 10)
        self.assertEqual(len(states_a), 1)
        self.assertLessEqual(len(states_a[0]["summary"]), EXTERNAL_STATE_MAX_SUMMARY_CHARS)
        self.assertEqual(states_a[0]["facts"]["city"], "Vienna")

        # Strict cross-user isolation: u-b NEVER sees u-a's private state; unknown user rejected
        self.assertEqual(api.list_external_states(extension_id="ext_world", extension_token=tok_world, user_id="u-b", role_id="role-a", scope="private", now=t0 + 10), [])
        spoof_res = api.put_external_state("world.scene", "hack", {"summary": "spoof"}, extension_id="ext_world", extension_token=tok_world, user_id="u-intruder", now=t0)
        self.assertFalse(spoof_res["ok"])
        self.assertEqual(spoof_res["error"], "target_not_found")
        with self.assertRaises(LookupError):
            api.list_external_states(extension_id="ext_world", extension_token=tok_world, user_id="u-intruder", now=t0)

        # Group scope NEVER leaks private user-bound state
        self.assertEqual(api.list_external_states(extension_id="ext_world", extension_token=tok_world, role_id="role-a", scope="group", now=t0 + 10), [])

        # Group-scoped state enforces desensitize_for_group on summary & facts
        grp_put = api.put_external_state(
            "world.scene",
            "public_mood",
            {
                "summary": "漫步城区 31.2304, 121.4737 电量70% wifi:HomeNet",
                "facts": {"city": "Vienna", "latitude": 48.2082, "battery": 70, "ssid": "HomeNet"},
            },
            extension_id="ext_world",
            extension_token=tok_world,
            role_id="role-a",
            scope="group",
            ttl_seconds=300,
            now=t0,
        )
        self.assertTrue(grp_put["ok"])
        group_states = api.list_external_states(extension_id="ext_world", extension_token=tok_world, role_id="role-a", scope="group", now=t0 + 10)
        self.assertEqual(len(group_states), 1)
        self.assertNotIn("31.2304", group_states[0]["summary"])
        self.assertNotIn("70%", group_states[0]["summary"])
        self.assertNotIn("HomeNet", group_states[0]["summary"])
        self.assertEqual(group_states[0]["facts"], {"city": "Vienna"})

        # exclude_actions filtering blocks image.edit & cosplay while allowing daily_selfie / image.generate
        self.assertEqual(api.list_external_states(extension_id="ext_world", extension_token=tok_world, user_id="u-a", role_id="role-a", action="image.edit", now=t0 + 10), [])
        self.assertEqual(api.list_external_states(extension_id="ext_world", extension_token=tok_world, user_id="u-a", role_id="role-a", action="cosplay", now=t0 + 10), [])
        self.assertEqual(len(api.list_external_states(extension_id="ext_world", extension_token=tok_world, user_id="u-a", role_id="role-a", action="image.generate", now=t0 + 10)), 1)

        brief_gen = await api.extension_bus.collect_visual_brief_v2(
            user_id="u-a", role_id="role-a", scope="private", action="image.generate", now=t0 + 10,
        )
        self.assertIn("窗边书桌", brief_gen)
        brief_win = await api.extension_bus.collect_visual_brief_v2(
            user_id="u-a", window_id=priv_a.key, role_id="role-a", scope="private", action="image.generate", now=t0 + 10,
        )
        self.assertIn("窗边书桌", brief_win)
        brief_other_win = await api.extension_bus.collect_visual_brief_v2(
            user_id="u-a", window_id="private:qq:other", role_id="role-a", scope="private", action="image.generate", now=t0 + 10,
        )
        self.assertEqual(brief_other_win, "")
        brief_edit = await api.extension_bus.collect_visual_brief_v2(
            user_id="u-a", role_id="role-a", scope="private", action="image.edit", now=t0 + 10,
        )
        self.assertEqual(brief_edit, "")

        # append_image_scene_context respects exclude_actions on image.edit / cosplay
        fake_session = NS(state={
            "_image_scene_extension_visual_brief": "书桌台灯室内环境",
            "_image_scene_ext_bus_ref": {"bus": api.extension_bus, "scope": "private", "role_id": "role-a", "user_id": "u-a"},
        })
        edit_args = {"prompt": "换一套中世纪盔甲立绘", "subject_mode": "edit_preserve"}
        append_image_scene_context(fake_session, "image.edit", edit_args)
        self.assertNotIn("书桌台灯", edit_args["prompt"])

        # Zone C <companion_scene> injection does NOT mutate Layer-1 system_prompt
        sys_prompt = "IMMUTABLE_SYSTEM_PROMPT_V2"
        sys_hash = hashlib.sha256(sys_prompt.encode("utf-8")).hexdigest()
        req = NS(system_prompt=sys_prompt, prompt="你在干嘛", extra_user_content_parts=[], contexts=[], model="m1")
        state = {"prepared": {"context": priv_a, "turn_id": "t-zone-c"}}
        ev = NS(get_extra=lambda k, d=None: state if k == CORE_REPLY_CONTEXT_EXTRA else d)
        # Re-put with live time.time() so prefetch uses live wall clock
        live_receipt = api.put_external_state(
            "world.scene",
            "live_place",
            {"summary": "午后咖啡馆靠窗位", "room_category": "cafe"},
            extension_id="ext_world",
            extension_token=tok_world,
            user_id="u-a",
            role_id="role-a",
            scope="private",
            ttl_seconds=600,
        )
        prefetched = await prefetch_core_reply_perception_io(ev, req, native_context=host_ctx, application=None)
        await inject_core_reply_perception_context(ev, req, native_context=host_ctx, application=None, prefetched=prefetched)
        self.assertEqual(hashlib.sha256(req.system_prompt.encode("utf-8")).hexdigest(), sys_hash)
        scene_parts = [p.text for p in req.extra_user_content_parts if "<companion_scene>" in getattr(p, "text", "")]
        self.assertEqual(len(scene_parts), 1)
        self.assertIn("午后咖啡馆靠窗位", scene_parts[0])

        # Clear by token cleans up immediately; TTL expiry cleans up automatically
        self.assertEqual(api.clear_external_state(extension_id="ext_world", extension_token=tok_world, token=live_receipt["token"]), 1)
        self.assertEqual(api.list_external_states(extension_id="ext_world", extension_token=tok_world, user_id="u-a", role_id="role-a", now=t0 + 301), [])

    async def test_activity_lease_clamping_heartbeat_expiry_busy_gate_and_unload(self):
        priv_1 = _make_private_context("u-1", role_id="role-1")
        priv_2 = _make_private_context("u-2", role_id="role-1")
        app = NS(state_maintenance=NS(bindings={priv_1.key: (priv_1, "R1"), priv_2.key: (priv_2, "R2")}))
        _ctrl, _ctx, api = _make_stub_api(session=NS(application=app))
        tok_coop = _register_and_grant(
            api,
            "coop_widget",
            capabilities=("activity_lease.manage",),
            accounts=("u-1", "u-2"),
        )
        events = []
        api.subscribe_event("external.activity.changed", lambda p: events.append(p), subscriber_id="act-sub")

        t0 = 1_700_000_000.0
        # Clamps low TTL (10 -> 60) and high TTL (9999 -> 1800)
        low = api.begin_activity_lease(
            "lease-1",
            extension_id="coop_widget",
            extension_token=tok_coop,
            user_id="u-1",
            role_id="role-1",
            source_plugin="coop_widget",
            kind="shared_game",
            label="五子棋对局中",
            ttl_seconds=10,
            now=t0,
        )
        self.assertEqual(low["ttl_seconds"], ACTIVITY_LEASE_MIN_TTL_SECONDS)
        high = api.begin_activity_lease(
            "lease-2",
            extension_id="coop_widget",
            extension_token=tok_coop,
            user_id="u-2",
            role_id="role-1",
            source_plugin="coop_widget",
            kind="co_watch",
            label="一起看纪录片",
            ttl_seconds=9999,
            now=t0,
        )
        self.assertEqual(high["ttl_seconds"], ACTIVITY_LEASE_MAX_TTL_SECONDS)
        self.assertTrue(api.extension_bus.is_external_busy(user_id="u-1", role_id="role-1", now=t0 + 30))

        # Heartbeat extends TTL; missed heartbeat auto-expires lease-1
        hb = api.heartbeat_activity_lease("lease-1", extension_id="coop_widget", extension_token=tok_coop, ttl_seconds=120, metadata={"round": 3}, now=t0 + 50)
        self.assertTrue(hb["ok"])
        self.assertEqual(hb["heartbeat_count"], 1)
        self.assertTrue(api.extension_bus.is_external_busy(user_id="u-1", role_id="role-1", now=t0 + 100))
        self.assertFalse(api.extension_bus.is_external_busy(user_id="u-1", role_id="role-1", now=t0 + 200))
        self.assertEqual(api.active_activity_leases(extension_id="coop_widget", extension_token=tok_coop, user_id="u-1", now=t0 + 200), [])

        # Heartbeat after expiry returns ok=False
        late = api.heartbeat_activity_lease("lease-1", extension_id="coop_widget", extension_token=tok_coop, now=t0 + 205)
        self.assertFalse(late["ok"])

        # Group scope never leaks private activity leases
        self.assertEqual(api.active_activity_leases(extension_id="coop_widget", extension_token=tok_coop, scope="group", now=t0 + 10), [])

        # End lease cleanly
        ended = api.end_activity_lease("lease-2", extension_id="coop_widget", extension_token=tok_coop, outcome="completed", summary="看完了第一集", now=t0 + 210)
        self.assertTrue(ended["ok"])
        self.assertTrue(ended["ended"])
        self.assertEqual(api.active_activity_leases(extension_id="coop_widget", extension_token=tok_coop, user_id="u-2", now=t0 + 211), [])
        await asyncio.sleep(0.02)
        actions = [item["action"] for item in events]
        self.assertIn("started", actions)
        self.assertIn("heartbeat", actions)
        self.assertIn("expired", actions)
        self.assertIn("ended", actions)

        # Unload cleanup
        api.begin_activity_lease("lease-3", extension_id="coop_widget", extension_token=tok_coop, user_id="u-1", source_plugin="coop_widget", kind="shared_game", label="对局", now=t0 + 300)
        api.close_extensions()
        self.assertFalse(api.extension_bus.is_external_busy(user_id="u-1", now=t0 + 305))

    async def test_external_afterglow_idempotency_decay_bounds_and_game_event(self):
        priv_1 = _make_private_context("u-1", role_id="role-1")
        priv_2 = _make_private_context("u-2", role_id="role-1")
        app = NS(state_maintenance=NS(bindings={priv_1.key: (priv_1, "R1"), priv_2.key: (priv_2, "R2")}))
        _ctrl, _ctx, api = _make_stub_api(session=NS(application=app))
        tok_coop = _register_and_grant(
            api,
            "coop_widget",
            capabilities=("afterglow.record",),
            accounts=("u-1", "u-2"),
        )
        game_events = []
        afterglow_events = []
        api.subscribe_event("game.session.ended", lambda p: game_events.append(p), subscriber_id="g-sub")
        api.subscribe_event("external.afterglow.recorded", lambda p: afterglow_events.append(p), subscriber_id="a-sub")

        t0 = 1_700_000_000.0
        first = api.record_external_afterglow(
            "match-42",
            extension_id="coop_widget",
            extension_token=tok_coop,
            user_id="u-1",
            role_id="role-1",
            source_plugin="coop_widget",
            kind="game",
            summary="险胜一局五子棋 " + ("a" * 400),
            mood_cue="畅快开心 " + ("b" * 120),
            invite_interest=0.85,
            ttl_seconds=100000,  # clamped to 86400
            now=t0,
        )
        self.assertTrue(first["ok"])
        self.assertFalse(first["deduplicated"])
        self.assertLessEqual(len(first["summary"]), AFTERGLOW_MAX_SUMMARY_CHARS)
        self.assertLessEqual(len(first["mood_cue"]), AFTERGLOW_MAX_MOOD_CUE_CHARS)
        self.assertEqual(first["ttl_seconds"], 86400.0)

        # Idempotent replay by (source_plugin, event_id)
        dup = api.record_external_afterglow(
            "match-42",
            extension_id="coop_widget",
            extension_token=tok_coop,
            user_id="u-1",
            role_id="role-1",
            source_plugin="coop_widget",
            kind="game",
            summary="重复提交不应覆写",
            now=t0 + 10,
        )
        self.assertTrue(dup["ok"])
        self.assertTrue(dup["deduplicated"])
        await asyncio.sleep(0.02)
        self.assertEqual(len(game_events), 1)
        self.assertEqual(len(afterglow_events), 1)

        # Decay weight decreases over time and expires after TTL
        early = api.recent_external_afterglows(extension_id="coop_widget", extension_token=tok_coop, user_id="u-1", now=t0 + 1000)
        later = api.recent_external_afterglows(extension_id="coop_widget", extension_token=tok_coop, user_id="u-1", now=t0 + 43200)
        self.assertGreater(early[0]["decay_weight"], later[0]["decay_weight"])
        self.assertEqual(api.recent_external_afterglows(extension_id="coop_widget", extension_token=tok_coop, user_id="u-1", now=t0 + 86401), [])
        # Strict user & group isolation
        self.assertEqual(api.recent_external_afterglows(extension_id="coop_widget", extension_token=tok_coop, user_id="u-2", now=t0 + 1000), [])
        self.assertEqual(api.recent_external_afterglows(extension_id="coop_widget", extension_token=tok_coop, scope="group", now=t0 + 1000), [])


class CepV2ArtifactAndGameSessionTests(unittest.IsolatedAsyncioTestCase):
    def test_read_extension_artifact_reads_verified_bytes_and_blocks_cross_user_or_group(self):
        priv_a = _make_private_context("u-a", role_id="role-a")
        priv_b = _make_private_context("u-b", role_id="role-b")
        fake_png = b"\x89PNG\r\n\x1a\nfake-bytes"

        class _FakeImageStore:
            def artifact(self, scope_key, artifact_id, *, load_content=True):
                if scope_key == priv_a.scope.key and artifact_id == "imgart_123456":
                    return (
                        {
                            "artifact_id": "imgart_123456",
                            "scope_key": priv_a.scope.key,
                            "origin_key": priv_a.key,
                            "operation": "image.generate",
                            "ordinal": 0,
                            "media_type": "image/png",
                            "width": 512,
                            "height": 512,
                            "sha256": hashlib.sha256(fake_png).hexdigest(),
                        },
                        fake_png if load_content else b"",
                    )
                raise KeyError("not found")

        fake_native = NS(active_service=lambda ext_id: NS(owner=NS(store=_FakeImageStore())) if ext_id == "image" else None)
        app = NS(
            state_maintenance=NS(bindings={priv_a.key: (priv_a, "A"), priv_b.key: (priv_b, "B")}),
            native_tool_port=fake_native,
        )
        _ctrl, _ctx, api = _make_stub_api(session=NS(application=app), native_extensions=fake_native)
        api.mobile_target_context = lambda uid: (
            (NS(), app, priv_a) if uid == "u-a" else ((NS(), app, priv_b) if uid == "u-b" else None)
        )
        tok_art = _register_and_grant(
            api,
            "ext_art_reader",
            capabilities=("artifacts.read",),
            accounts=("u-a", "u-b"),
        )

        ok = api.read_extension_artifact("imgart_123456", extension_id="ext_art_reader", extension_token=tok_art, user_id="u-a", scope="private")
        self.assertTrue(ok["ok"])
        self.assertEqual(ok["schema"], EXTENSION_ARTIFACT_PROTOCOL_VERSION)
        self.assertEqual(ok["content"], fake_png)
        self.assertEqual(ok["media_type"], "image/png")
        self.assertNotIn("path", ok)

        # Cross-user blocked
        cross = api.read_extension_artifact("imgart_123456", extension_id="ext_art_reader", extension_token=tok_art, user_id="u-b", scope="private")
        self.assertFalse(cross["ok"])
        self.assertEqual(cross["error"], "artifact_not_found")

        # Group scope forbidden
        grp = api.read_extension_artifact("imgart_123456", extension_id="ext_art_reader", extension_token=tok_art, user_id="u-a", scope="group")
        self.assertFalse(grp["ok"])
        self.assertEqual(grp["error"], "group_scope_forbidden")

        # Path traversal rejected
        bad = api.read_extension_artifact("../native_image.sqlite3", extension_id="ext_art_reader", extension_token=tok_art, user_id="u-a")
        self.assertFalse(bad["ok"])
        self.assertEqual(bad["error"], "invalid_artifact_id")

    async def test_get_role_public_identity_never_leaks_persona_prompt(self):
        tmp = tempfile.TemporaryDirectory(prefix="cep2-id-")
        self.addCleanup(tmp.cleanup)
        rt = StorageRuntime.open(data_root=Path(tmp.name) / "v2", installation_id="inst-cep2")
        self.addCleanup(rt.close)
        priv = _make_private_context("u-1", role_id="role-star", platform="qq-main", account_id="acc-9")
        with rt.transaction() as conn:
            conn.execute(
                "INSERT INTO runtime_metadata(key, value) VALUES (?, ?)",
                ("role.avatar_url:role-star", "https://cdn.example.test/avatars/role-star.png"),
            )
        app = NS(
            runtime=rt,
            state_maintenance=NS(bindings={priv.key: (priv, "SECRET_RAW_SYSTEM_PROMPT_NEVER_LEAK")}),
        )
        settings = NS(
            all_targets=(),
            personas=(NS(bot_id="bot-1", role_id="role-star", persona_id="StarlightPersona"),),
        )
        _ctrl, _ctx, api = _make_stub_api(session=NS(application=app), settings=settings)
        tok_ident = _register_and_grant(
            api,
            "ext_game_ident",
            capabilities=("role_identity.read",),
            accounts=("u-1",),
        )

        ident = await api.get_role_public_identity(
            user_id="u-1", platform_id="qq-main", account_id="acc-9", extension_id="ext_game_ident", extension_token=tok_ident,
        )
        self.assertTrue(ident["available"])
        self.assertEqual(ident["role_id"], "role-star")
        self.assertEqual(ident["persona_name"], "StarlightPersona")
        self.assertEqual(ident["avatar_url"], "https://cdn.example.test/avatars/role-star.png")
        self.assertNotIn("SECRET_RAW_SYSTEM_PROMPT_NEVER_LEAK", json.dumps(ident, ensure_ascii=False))
        self.assertNotIn("prompt", ident)

        # Wrong platform returns unavailable with structured target_not_found
        miss = await api.get_role_public_identity(
            user_id="u-1", platform_id="other-platform", extension_id="ext_game_ident", extension_token=tok_ident,
        )
        self.assertFalse(miss["available"])
        self.assertEqual(miss["error"], "target_not_found")


class CepV2ExternalProactiveProtocolTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="cep2-pro-")
        self.addCleanup(self._tmp.cleanup)
        self.runtime = StorageRuntime.open(data_root=Path(self._tmp.name) / "v2", installation_id="inst-cep2")
        self.addCleanup(self.runtime.close)
        self.priv_a = _make_private_context("u-a", role_id="role-a")
        self.priv_b = _make_private_context("u-b", role_id="role-b")

    def _build_api_with_gates(self, *, quiet=False, sleeping=False, daily_used=0, daily_limit=5,
                              unanswered=0, driving_quiet=False, denied=False):
        prefs = NS(
            values={"quiet_timezone": "Asia/Shanghai", "quiet_enabled": quiet,
                    "quiet_start": "00:00", "quiet_end": "23:59"},
            reason=lambda purpose: ("proactive_quiet_hours" if quiet else ""),
            master_disabled=lambda: False,
            automatic_reason=lambda: "",
            unanswered_paused=lambda count: count >= 3,
        )
        enqueued = []
        woke = []

        class _FakeSchedule:
            health_source = None

            def enqueue_extension_proactive_signal(self, sig, *, context=None, now=None):
                enqueued.append((sig, context))
                return True

            def mark_urgent_reminder(self):
                woke.append(True)

        buffered_car = []
        fake_reality = NS(
            is_driving_quiet_active=lambda uid: driving_quiet and uid == "u-a",
            enqueue_car_quiet_notice=lambda uid, notice: buffered_car.append((uid, notice)) or True,
        )
        fake_native = NS(active_service=lambda ext_id: fake_reality if ext_id == "reality" else None)
        app = NS(
            runtime=self.runtime,
            now=lambda: NOW,
            tasks=NS(now=lambda: NOW),
            contact_schedule=_FakeSchedule(),
            native_tool_port=fake_native,
            state_maintenance=NS(bindings={self.priv_a.key: (self.priv_a, "A"), self.priv_b.key: (self.priv_b, "B")}),
            role_state=NS(
                settings=lambda ctx: ({"schedule_simulation_mode": "orchestrated", "calendar_enabled": False},),
                read=lambda ctx, at=None, injection=False: {
                    "state": "ready",
                    "values": {"energy": 80},
                    "sleep_execution": {"state": "sleeping" if sleeping else "awake", "timezone": "Asia/Shanghai"},
                },
            ),
            proactive=NS(
                proactive_denied=lambda ctx, at=None: denied,
                preferences=NS(read=lambda ctx, observed_at=None: prefs),
                budget=NS(delivery_usage=lambda ctx, p, at: {"session": {"used": daily_used, "limit": daily_limit}}),
            ),
            background_history=NS(
                interaction=lambda ctx, at, action=None: {
                    "last_input_at": stamp(NOW - timedelta(minutes=30)),
                    "contacts_since_last_input": unanswered,
                },
            ),
        )
        _ctrl, _ctx, api = _make_stub_api(session=NS(application=app), native_extensions=fake_native)
        api.mobile_target_context = lambda uid: (
            (NS(), app, self.priv_a) if uid == "u-a" else ((NS(), app, self.priv_b) if uid == "u-b" else None)
        )
        tok_ext1 = _register_and_grant(
            api,
            "ext1",
            capabilities=("proactive.signal", "activity_lease.manage"),
            accounts=("u-a",),
        )
        return api, tok_ext1, enqueued, woke, buffered_car

    async def test_submit_proactive_signal_enforces_all_host_gates_and_tracks_contact_status(self):
        # 1. Invalid urgency & forbidden user_explicit claim rejected
        api, tok, enqueued, woke, _car = self._build_api_with_gates()
        bad_urg = await api.submit_proactive_signal(
            "s-bad", extension_id="ext1", extension_token=tok, user_id="u-a", source_plugin="ext1", purpose="chat", summary="hi", urgency="urgent_hack",
        )
        self.assertFalse(bad_urg["accepted"])
        self.assertEqual(bad_urg["reason"], "invalid_urgency")

        explicit_urg = await api.submit_proactive_signal(
            "s-exp-urg", extension_id="ext1", extension_token=tok, user_id="u-a", source_plugin="ext1", purpose="chat", summary="hi", urgency="user_explicit",
        )
        self.assertFalse(explicit_urg["accepted"])
        self.assertEqual(explicit_urg["reason"], "forbidden_privilege_claim")

        explicit_flag = await api.submit_proactive_signal(
            "s-exp-flag", extension_id="ext1", extension_token=tok, user_id="u-a", source_plugin="ext1", purpose="chat", summary="hi", user_explicit=True,
        )
        self.assertFalse(explicit_flag["accepted"])
        self.assertEqual(explicit_flag["reason"], "forbidden_privilege_claim")

        # 2. Sleep gate blocks ambient & timely
        api_sleep, tok_s, enq_s, _, _ = self._build_api_with_gates(sleeping=True)
        res_sleep = await api_sleep.submit_proactive_signal(
            "s-sleep", extension_id="ext1", extension_token=tok_s, user_id="u-a", source_plugin="ext1", purpose="chat", summary="到达车站", urgency="timely",
        )
        self.assertFalse(res_sleep["accepted"])
        self.assertEqual(res_sleep["reason"], "role_sleeping")
        self.assertEqual(enq_s, [])

        # 3. Quiet hours (DND) blocks ambient & timely
        api_dnd, tok_d, _, _, _ = self._build_api_with_gates(quiet=True)
        res_dnd = await api_dnd.submit_proactive_signal(
            "s-dnd", extension_id="ext1", extension_token=tok_d, user_id="u-a", source_plugin="ext1", purpose="chat", summary="打卡成功", urgency="timely",
        )
        self.assertFalse(res_dnd["accepted"])
        self.assertEqual(res_dnd["reason"], "quiet_hours")

        # 4. Daily budget exhausted blocks ambient & timely
        api_bud, tok_b, _, _, _ = self._build_api_with_gates(daily_used=5, daily_limit=5)
        res_bud = await api_bud.submit_proactive_signal(
            "s-bud", extension_id="ext1", extension_token=tok_b, user_id="u-a", source_plugin="ext1", purpose="chat", summary="分享见闻", urgency="timely",
        )
        self.assertFalse(res_bud["accepted"])
        self.assertEqual(res_bud["reason"], "daily_budget_exhausted")

        # 5. Driving quiet shield blocks & buffers notice
        api_car, tok_c, _, _, car_buf = self._build_api_with_gates(driving_quiet=True)
        res_car = await api_car.submit_proactive_signal(
            "s-car", extension_id="ext1", extension_token=tok_c, user_id="u-a", source_plugin="ext1", purpose="chat", summary="路况播报", urgency="timely",
        )
        self.assertFalse(res_car["accepted"])
        self.assertEqual(res_car["reason"], "driving_quiet_shield")
        self.assertEqual(len(car_buf), 1)

        # 6. Active activity lease blocks proactive signal
        api.begin_activity_lease("lease-play", extension_id="ext1", extension_token=tok, user_id="u-a", role_id="role-a", source_plugin="ext1", kind="shared_game", label="对局中")
        res_busy = await api.submit_proactive_signal(
            "s-busy", extension_id="ext1", extension_token=tok, user_id="u-a", source_plugin="ext1", purpose="chat", summary="打扰消息", urgency="ambient",
        )
        self.assertFalse(res_busy["accepted"])
        self.assertEqual(res_busy["reason"], "external_activity_busy")
        api.end_activity_lease("lease-play", extension_id="ext1", extension_token=tok)

        # 7. Clean acceptance + idempotency + get_proactive_contact_status compatibility + cross-user isolation
        ok = await api.submit_proactive_signal(
            "s-ok",
            extension_id="ext1",
            extension_token=tok,
            user_id="u-a",
            source_plugin="ext1",
            purpose="share",
            summary="刚拍到晚霞照片",
            facts={"weather": "clear"},
            urgency="timely",
            idempotency_key="idem-sunset-1",
        )
        self.assertTrue(ok["accepted"])
        self.assertFalse(ok["user_explicit"])
        self.assertTrue(ok["contact_id"].startswith("ext-contact-"))
        self.assertEqual(len(enqueued), 1)
        self.assertFalse(enqueued[0][0]["user_explicit"])
        self.assertEqual(len(woke), 1)

        # Duplicate idempotency_key deduplicated cleanly
        dup = await api.submit_proactive_signal(
            "s-ok-2",
            extension_id="ext1",
            extension_token=tok,
            user_id="u-a",
            source_plugin="ext1",
            purpose="share",
            summary="重复晚霞",
            urgency="timely",
            idempotency_key="idem-sunset-1",
        )
        self.assertFalse(dup["accepted"])
        self.assertTrue(dup["deduplicated"])
        self.assertEqual(dup["contact_id"], ok["contact_id"])

        # Owner sees status=pending via get_proactive_contact_status; cross-user gets not_found / account_not_authorized
        status_a = await api.get_proactive_contact_status("u-a", ok["contact_id"], extension_id="ext1", extension_token=tok)
        self.assertEqual(status_a["schema"], PROACTIVE_CONTACT_STATUS_SCHEMA)
        self.assertEqual(status_a["status"], "pending")
        self.assertFalse(status_a["delivered"])

        status_b = await api.get_proactive_contact_status("u-b", ok["contact_id"])
        self.assertEqual(status_b["status"], "not_found")
        status_b_v2 = await api.get_proactive_contact_status("u-b", ok["contact_id"], extension_id="ext1", extension_token=tok)
        self.assertEqual(status_b_v2["reason"], "account_not_authorized")

        # Nonexistent user rejected with target_not_found; unauthorized real user rejected with account_not_authorized
        spoof = await api.submit_proactive_signal(
            "s-spoof", extension_id="ext1", extension_token=tok, user_id="u-unknown", source_plugin="ext1", purpose="chat", summary="hi",
        )
        self.assertFalse(spoof["accepted"])
        self.assertEqual(spoof["reason"], "target_not_found")
        cross_acct = await api.submit_proactive_signal(
            "s-cross", extension_id="ext1", extension_token=tok, user_id="u-b", source_plugin="ext1", purpose="chat", summary="hi",
        )
        self.assertFalse(cross_acct["accepted"])
        self.assertEqual(cross_acct["reason"], "account_not_authorized")

    async def test_proactive_ability_lifecycle_cooldown_timeout_and_exception_isolation(self):
        _ctrl, _ctx, api = _make_stub_api()
        ext_tokens = {}
        for ext_id in ("slow_plugin", "broken_plugin", "coop_plugin"):
            ext_tokens[ext_id] = _register_and_grant(
                api,
                ext_id,
                capabilities=("proactive.ability",),
                accounts=("u-a",),
            )

        async def slow_avail(_ro):
            await asyncio.sleep(5.0)
            return True

        def broken_avail(_ro):
            raise RuntimeError("plugin bug")

        api.register_proactive_ability(
            "slow_ab",
            extension_id="slow_plugin",
            extension_token=ext_tokens["slow_plugin"],
            plugin="slow_plugin",
            label="慢探针",
            purpose="chat",
            description="会超时",
            when="随时",
            probability=1.0,
            is_available=slow_avail,
            build_material=lambda ro: {"summary": "never"},
            timeout_seconds=0.05,
        )
        api.register_proactive_ability(
            "broken_ab",
            extension_id="broken_plugin",
            extension_token=ext_tokens["broken_plugin"],
            plugin="broken_plugin",
            label="异常探针",
            purpose="chat",
            description="会抛异常",
            when="随时",
            probability=1.0,
            is_available=broken_avail,
            build_material=lambda ro: {"summary": "never"},
        )
        good_tok = api.register_proactive_ability(
            "good_invite",
            extension_id="coop_plugin",
            extension_token=ext_tokens["coop_plugin"],
            plugin="coop_plugin",
            label="邀约再战",
            purpose="invitation",
            description="邀请来一局轻松棋局",
            when="双方空闲",
            avoid="忙碌时",
            cooldown_hours=6.0,
            probability=1.0,
            is_available=lambda ro: ro.get("proactive_status", {}).get("share_channel_available") is True,
            build_material=lambda ro: {"summary": "想顺手邀对方再来一局五子棋", "facts": {"mode": "casual"}},
        )

        listed = api.list_proactive_abilities()
        self.assertEqual({item["ability_id"] for item in listed}, {"slow_ab", "broken_ab", "good_invite"})

        t0 = 1_700_000_000.0
        ro_ctx = {"proactive_status": {"share_channel_available": True}}
        # Unauthorized account receives 0 abilities; authorized u-a receives good_invite
        self.assertEqual(
            await api.extension_bus.proactive_abilities.evaluate(ro_ctx, context_key="ctx-1", user_id="u-other", now=t0),
            [],
        )
        cands = await api.extension_bus.proactive_abilities.evaluate(ro_ctx, context_key="ctx-1", user_id="u-a", now=t0)
        self.assertEqual(len(cands), 1)
        self.assertEqual(cands[0]["ability_id"], "good_invite")
        self.assertFalse(cands[0]["user_explicit"])
        self.assertIn("五子棋", cands[0]["summary"])

        # Cooldown prevents immediate re-trigger; after 6h passes again
        self.assertEqual(
            await api.extension_bus.proactive_abilities.evaluate(ro_ctx, context_key="ctx-1", user_id="u-a", now=t0 + 60),
            [],
        )
        after_cd = await api.extension_bus.proactive_abilities.evaluate(ro_ctx, context_key="ctx-1", user_id="u-a", now=t0 + 6 * 3600 + 1)
        self.assertEqual(len(after_cd), 1)

        # Unregister immediately cleans up
        self.assertTrue(api.unregister_proactive_ability(good_tok))
        self.assertEqual(
            await api.extension_bus.proactive_abilities.evaluate(ro_ctx, context_key="ctx-1", user_id="u-a", now=t0 + 20 * 3600),
            [],
        )


class ProductionSubscribersAndRoomSyncTests(unittest.IsolatedAsyncioTestCase):
    async def test_media_moment_active_chat_truthful_delivery_and_proactive_queuing(self):
        priv = _make_private_context("u-1", role_id="role-1")
        queued_signals = []

        class _DedupSchedule:
            def __init__(self):
                self._seen = set()

            def enqueue_extension_proactive_signal(self, sig, *, context=None, now=None):
                sid = sig.get("signal_id")
                if sid in self._seen:
                    return False
                self._seen.add(sid)
                queued_signals.append(sig)
                return True

        sent_messages = []
        host_ctx = NS(
            get_all_stars=lambda: (),
            send_message=lambda origin, chain: sent_messages.append((origin, chain)) or True,
        )
        app = NS(
            tasks=NS(now=lambda: NOW),
            contact_schedule=_DedupSchedule(),
            state_maintenance=NS(bindings={priv.key: (priv, "R")}),
        )
        controller = NS(
            context=host_ctx,
            _terminated=False,
            now=lambda: NOW,
            session=NS(application=app),
            last_session=None,
            native_extensions=None,
            runtime=None,
        )
        api = UnifiedCompanionExtensionAPI(controller, claim=True)
        tok_media = _register_and_grant(
            api,
            "ext_media",
            capabilities=("media_moment.submit",),
            accounts=("u-1",),
        )

        # 1. Active chat with 0 subscribers MUST NOT fake ok=True!
        no_sub = api.submit_extension_media_moment(
            {"event_id": "m-1", "caption": "海边日落"}, extension_id="ext_media", extension_token=tok_media, mode="active_chat", context=priv,
        )
        self.assertFalse(no_sub["ok"])
        self.assertFalse(no_sub["delivered"])
        self.assertFalse(no_sub["queued"])
        self.assertEqual(no_sub["reason"], "no_active_chat_subscriber")

        # 2. Proactive mode returns truthful ok == queued (True first time, False on duplicate!)
        p1 = api.submit_extension_media_moment(
            {"event_id": "pm-1", "caption": "路过花店"}, extension_id="ext_media", extension_token=tok_media, mode="proactive", context=priv,
        )
        self.assertTrue(p1["ok"])
        self.assertTrue(p1["queued"])
        p2 = api.submit_extension_media_moment(
            {"event_id": "pm-1", "caption": "路过花店"}, extension_id="ext_media", extension_token=tok_media, mode="proactive", context=priv,
        )
        self.assertFalse(p2["ok"])
        self.assertFalse(p2["queued"])

        # 3. Wired MultiHostSession host subscriber dispatches real MessageChain on active_chat
        stub_session = object.__new__(MultiHostSession)
        stub_session.application = app
        stub_session.bridge = NS(context=host_ctx, _umo=lambda p, s: f"{p}:FriendMessage:{s}")
        stub_session.runtime = None
        stub_session._extension_bus_tokens = []
        stub_session._bind_extension_media_moment_subscriber(host_ctx)

        dispatched = await api.dispatch_extension_media_moment(
            {"event_id": "m-2", "caption": "刚画好的风景插画"}, extension_id="ext_media", extension_token=tok_media, mode="active_chat", context=priv,
        )
        self.assertTrue(dispatched["ok"])
        self.assertTrue(dispatched["delivered"])
        self.assertEqual(len(sent_messages), 1)
        self.assertEqual(sent_messages[0][0], "qq-main:FriendMessage:sess-u-1")

    async def test_room_state_synced_emits_with_optimistic_revision(self):
        tmp = tempfile.TemporaryDirectory(prefix="cep2-room-")
        self.addCleanup(tmp.cleanup)
        rt = StorageRuntime.open(data_root=Path(tmp.name) / "v2", installation_id="inst-cep2")
        self.addCleanup(rt.close)
        priv = _make_private_context("u-1", role_id="role-home")
        app = NS(runtime=rt, tasks=NS(now=lambda: NOW), state_maintenance=NS(bindings={priv.key: (priv, "R")}))
        _ctrl, _ctx, api = _make_stub_api(session=NS(application=app))
        tok_room = _register_and_grant(
            api,
            "spatial_ext",
            capabilities=("room_state.sync",),
            accounts=("u-1",),
        )

        synced_events = []
        api.subscribe_event("room.state_synced", lambda p: synced_events.append(p), subscriber_id="room-sub")

        initial = api.sync_room_state("get", extension_id="spatial_ext", extension_token=tok_room, context=priv)
        self.assertTrue(initial["ok"])
        self.assertEqual(initial["state"]["revision"], 0)

        applied = api.sync_room_state(
            "apply",
            {"expected_revision": 0, "house_style": "nordic_warm", "source_plugin": "spatial_ext"},
            extension_id="spatial_ext",
            extension_token=tok_room,
            context=priv,
        )
        self.assertTrue(applied["ok"])
        self.assertEqual(applied["state"]["revision"], 1)
        self.assertEqual(applied["state"]["house_style"], "nordic_warm")
        await asyncio.sleep(0.02)
        self.assertEqual(len(synced_events), 1)
        self.assertEqual(synced_events[0]["role_id"], "role-home")
        self.assertEqual(synced_events[0]["house_style"], "nordic_warm")

        conflict = api.sync_room_state("apply", {"expected_revision": 0, "house_style": "stale"}, extension_id="spatial_ext", extension_token=tok_room, context=priv)
        self.assertFalse(conflict["ok"])
        self.assertEqual(conflict["error"], "revision_conflict")


class AndroidLifeSignalsAndVoiceMomentTests(unittest.IsolatedAsyncioTestCase):
    async def test_life_signals_stage_app_package_ride_removed_keys_and_prod_chat_proactive_wiring(self):
        _ctrl, host_ctx, api = _make_stub_api()
        gw = _TestMobileGateway(api, context=host_ctx)
        gw.store_test_session(TOKEN, "u-1")

        # 1. Ride card with kind="ride", stage="en_route", app_package="com.sdu.didi.psnger"
        req1 = _MobileRequestState(
            headers={"authorization": f"Bearer {TOKEN}"},
            payload={
                "cards": [
                    {
                        "card_key": "ride:didi:1",
                        "kind": "ride",
                        "stage": "en_route",
                        "app_package": "com.sdu.didi.psnger",
                        "app_label": "滴滴出行",
                        "destination": "虹桥站",
                        "eta_minutes": 14,
                    },
                    {
                        "card_key": "drink:tea:1",
                        "kind": "drink",
                        "stage": "preparing",
                        "app_label": "奶茶店",
                        "pickup_code": "A108",
                    },
                ],
                "system_context": {"car_bluetooth_connected": True, "wifi_anchor": "commute"},
            },
        )
        tok = _mobile_request_state.set(req1)
        try:
            body1, code1 = await gw.mobile_life_signals()
        finally:
            _mobile_request_state.reset(tok)
        self.assertEqual(code1, 200)
        self.assertEqual(body1["data"]["active_count"], 2)
        self.assertEqual(body1["data"]["removed_count"], 0)
        self.assertTrue(body1["data"]["driving_quiet_shield"])
        self.assertEqual(body1["data"]["travel"]["mode"], "taxi")
        self.assertTrue(body1["data"]["travel"]["active"])
        self.assertLessEqual(estimate_tokens(body1["data"]["ephemeral_line"]), MAX_EPHEMERAL_TOKENS)

        # 2. Production chat wiring: life_signals_scene_snapshot -> Zone C <companion_scene>
        priv = _make_private_context("u-1")
        grp = _make_group_context("g-1")
        tmp_ls = tempfile.TemporaryDirectory(prefix="cep2-ls-")
        self.addCleanup(tmp_ls.cleanup)
        rt = StorageRuntime.open(data_root=Path(tmp_ls.name) / "v2", installation_id="inst-cep2")
        self.addCleanup(rt.close)
        fake_svc = NS(
            mobile_context=lambda uid, precise_location=False: gw.mobile_context(uid, precise_location=precise_location),
            is_driving_quiet_active=gw.is_driving_quiet_active,
            enqueue_car_quiet_notice=gw.enqueue_car_quiet_notice,
        )
        with unittest.mock.patch(
            "astrbot_host.core_reply_mobile.authorized_mobile_snapshot",
            side_effect=lambda app_obj, ctx: fake_svc.mobile_context("u-1") if ctx.scope.kind is ScopeKind.PRIVATE else None,
        ):
            chat_ls = life_signals_scene_snapshot(NS(runtime=rt), priv, NOW)
            self.assertIsNotNone(chat_ls)
            self.assertLessEqual(estimate_tokens(chat_ls["ephemeral_line"]), MAX_EPHEMERAL_TOKENS)
            self.assertIn("A108", chat_ls["ephemeral_line"])
            self.assertIsNone(life_signals_scene_snapshot(NS(runtime=rt), grp, NOW))

            # Proactive service driving-quiet skip & ephemeral life-signals extra
            svc = object.__new__(ProactiveContacts)
            svc.runtime = NS(
                has_external_busy_lease=lambda ctx: False,
                proactive_driving_quiet_check=lambda ctx, notice=None: (
                    fake_svc.enqueue_car_quiet_notice("u-1", notice or {}) if fake_svc.is_driving_quiet_active("u-1") else False
                ),
                proactive_life_signals_for=lambda ctx: chat_ls,
                external_afterglows_for=lambda ctx: [{"summary": "刚一起听完一张专辑", "mood_cue": "惬意"}],
            )
            fake_job = NS(
                administrator_test=False,
                automatic_origin={},
                context=priv,
                intent=NS(purpose="chat", thought=NS(thought_id="th-1")),
            )
            skip = svc._external_gate_skip_reason(fake_job, NOW)
            self.assertEqual(skip, {"gate": "driving_quiet_shield", "skip_reason": "driving_quiet_shield"})
            extra = svc._external_scene_extra_for_contact(priv, administrator_test=False)
            self.assertIn("A108", extra)
            self.assertIn("刚一起听完一张专辑", extra)

        # 3. Terminal stage + removed_card_keys clear ended cards immediately
        req2 = _MobileRequestState(
            headers={"authorization": f"Bearer {TOKEN}"},
            payload={
                "cards": [{"card_key": "ride:didi:1", "kind": "ride", "stage": "completed"}],
                "removed_card_keys": ["drink:tea:1"],
                "system_context": {"car_bluetooth_connected": False},
            },
        )
        tok2 = _mobile_request_state.set(req2)
        try:
            body2, code2 = await gw.mobile_life_signals()
        finally:
            _mobile_request_state.reset(tok2)
        self.assertEqual(code2, 200)
        self.assertEqual(body2["data"]["active_count"], 0)
        self.assertEqual(body2["data"]["removed_count"], 2)
        self.assertEqual(body2["data"]["ephemeral_line"], "")
        self.assertFalse(body2["data"]["driving_quiet_shield"])
        # Idle -> 0 tokens
        self.assertEqual(gw.mobile_context("u-1")["life_signals"]["ephemeral_line"], "")

    async def test_post_moment_voice_never_mislabeled_as_photo_and_transcribes_safely(self):
        _ctrl, host_ctx, api = _make_stub_api()
        seen_events = []
        api.subscribe_event("moment.created", lambda p: seen_events.append(p) or {"pinned": False}, subscriber_id="mom-sub")

        stt_calls = []

        class _FakeSTT:
            async def get_text(self, path):
                stt_calls.append(path)
                return "刚下地铁，外面风好大"

        host_ctx.get_using_stt_provider = lambda: _FakeSTT()
        gw = _TestMobileGateway(api, context=host_ctx)
        gw.store_test_session(TOKEN, "u-1")

        audio_b64 = base64.b64encode(b"FAKE-M4A-AUDIO-BYTES").decode("ascii")
        req_voice = _MobileRequestState(
            headers={"authorization": f"Bearer {TOKEN}"},
            payload={
                "kind": "voice",
                "media_mime": "audio/m4a",
                "media_base64": audio_b64,
                "duration_seconds": 6,
            },
        )
        tok = _mobile_request_state.set(req_voice)
        try:
            body, code = await gw.mobile_moment()
        finally:
            _mobile_request_state.reset(tok)
        self.assertEqual(code, 200)
        self.assertEqual(body["data"]["media_kind"], "voice")
        self.assertEqual(body["data"]["media_label"], "[附带手机语音]")
        self.assertNotIn("[附带手机照片]", body["data"]["summary_text"])
        self.assertIn("[附带手机语音]", body["data"]["summary_text"])
        self.assertEqual(body["data"]["transcript"], "刚下地铁，外面风好大")
        self.assertIn("刚下地铁，外面风好大", body["data"]["summary_text"])
        self.assertEqual(len(stt_calls), 1)
        # Voice bytes must NOT be misclassified as image_base64 in event payload
        self.assertNotIn("image_base64", seen_events[-1])
        self.assertEqual(seen_events[-1]["audio_base64"], audio_b64)

        # Broken / missing STT never crashes voice moment
        host_ctx.get_using_stt_provider = lambda: NS(get_text=lambda _p: (_ for _ in ()).throw(RuntimeError("stt down")))
        tok2 = _mobile_request_state.set(req_voice)
        try:
            body_degraded, code_degraded = await gw.mobile_moment()
        finally:
            _mobile_request_state.reset(tok2)
        self.assertEqual(code_degraded, 200)
        self.assertEqual(body_degraded["data"]["media_label"], "[附带手机语音]")
        self.assertNotIn("[附带手机照片]", body_degraded["data"]["summary_text"])
        self.assertEqual(body_degraded["data"]["transcript"], "")

        # Photo moment retains [附带手机照片]
        req_photo = _MobileRequestState(
            headers={"authorization": f"Bearer {TOKEN}"},
            payload={"kind": "photo", "caption": "晚霞", "image_base64": base64.b64encode(b"JPG").decode("ascii")},
        )
        tok3 = _mobile_request_state.set(req_photo)
        try:
            body_photo, code_photo = await gw.mobile_moment()
        finally:
            _mobile_request_state.reset(tok3)
        self.assertEqual(code_photo, 200)
        self.assertEqual(body_photo["data"]["media_kind"], "photo")
        self.assertEqual(body_photo["data"]["media_label"], "[附带手机照片]")
        self.assertIn("[附带手机照片]", body_photo["data"]["summary_text"])


class CepV2ScheduleDeliveryAndPreservedHooksTests(unittest.IsolatedAsyncioTestCase):
    async def test_proactive_delivered_event_ledger_link_schedule_priority_and_preserved_hooks(self):
        tmp = tempfile.TemporaryDirectory(prefix="cep2-link-")
        self.addCleanup(tmp.cleanup)
        rt = StorageRuntime.open(data_root=Path(tmp.name) / "v2", installation_id="inst-cep2")
        self.addCleanup(rt.close)
        priv = _make_private_context("u-1", role_id="role-1")

        # Seed one delivered proactive contact row in SQLite
        with rt.transaction() as conn:
            conn.execute(
                """INSERT INTO operations(
                       operation_id, owner, installation_id, platform, scope_kind, native_scope_id,
                       lineage_id, operation_revision, idempotency_key, parameter_hash,
                       state, commit_state, created_at, updated_at
                   ) VALUES ('op-real-1', 'proactive.contact', 'inst-cep2', 'qq-main', 'private', 'u-1',
                             'lin-1', 1, 'idem-real-1', 'hash-op', 'completed', 'committed', ?, ?)""",
                (stamp(NOW), stamp(NOW)),
            )
            conn.execute(
                """INSERT INTO proactive_contacts(contact_id, task_id, origin_key, record_json, body, payload_hash, operation_id, created_at)
                   VALUES ('real-cid-9', 'task-real-9', ?, ?, 'PRIVATE_BODY_DO_NOT_LEAK', 'hash-b', 'op-real-1', ?)""",
                (priv.key, encode({"decision": "send", "purpose": "share"}), stamp(NOW)),
            )
            conn.execute(
                """INSERT INTO background_deliveries(
                       delivery_id, owner, origin_key, request_json, payload_hash, sender_json,
                       task_id, state, operation_id, dispatched_at, receipt_ref, platform_ref,
                       delivered_at, reason
                   ) VALUES ('del-real-9', 'proactive.contact', ?, ?, 'hash-d', '{}', 'task-del-9',
                             'delivered', NULL, NULL, NULL, NULL, ?, '')""",
                (priv.key, encode({"source_ref": "real-cid-9"}), stamp(NOW)),
            )

        app = NS(runtime=rt, tasks=NS(now=lambda: NOW))
        _ctrl, _ctx, api = _make_stub_api(session=NS(application=app))
        api.mobile_target_context = lambda uid: (NS(), app, priv) if uid == "u-1" else None

        # Record a pending pushed signal in ledger, then simulate delivery confirmation
        api.extension_bus.proactive_signals.record(
            contact_id="ext-contact-abc123",
            origin_key=priv.key,
            user_id="u-1",
            signal_id="sig-1",
            source_plugin="ext1",
            idempotency_key="idem-1",
            urgency="timely",
            ttl_seconds=1800,
            now=NOW.timestamp(),
        )
        delivered_events = []
        api.subscribe_event(
            "proactive.contact.delivered",
            lambda p: delivered_events.append(p),
            subscriber_id="deliv-sub",
        )
        svc = object.__new__(ProactiveContacts)
        svc.runtime = NS(
            emit_extension_event=lambda t, p: api.emit_event_nowait(t, p),
            has_extension_subscribers=lambda t: api.extension_bus.events.has_subscribers(t),
            link_extension_proactive_contact=lambda scid, **kw: api.extension_bus.proactive_signals.link_dispatched(scid, **kw),
        )
        svc._emit_proactive_contact_delivered(
            priv,
            "real-cid-9",
            {"purpose": "share", "automatic_origin": {"extension_signal": {"contact_id": "ext-contact-abc123"}}},
            stamp(NOW),
        )
        await asyncio.sleep(0.02)
        self.assertEqual(len(delivered_events), 1)
        self.assertEqual(delivered_events[0]["contact_id"], "real-cid-9")
        self.assertNotIn("PRIVATE_BODY_DO_NOT_LEAK", json.dumps(delivered_events[0]))

        # Polling original signal contact_id now resolves through linked row to delivered=True!
        st = await api.get_proactive_contact_status("u-1", "ext-contact-abc123")
        self.assertEqual(st["status"], "delivered")
        self.assertTrue(st["delivered"])
        self.assertEqual(st["contact_id"], "ext-contact-abc123")

        # ContactSchedule signal queue urgency ordering & dedup & consume
        sched = object.__new__(ContactSchedule)
        sched.runtime = NS(has_external_busy_lease=lambda ctx: False)
        sched.tasks = NS(now=lambda: NOW)
        self.assertTrue(sched.enqueue_extension_proactive_signal(
            {"signal_id": "amb-1", "urgency": "ambient", "summary": "low"}, context=priv, now=NOW,
        ))
        self.assertTrue(sched.enqueue_extension_proactive_signal(
            {"signal_id": "tim-1", "urgency": "timely", "summary": "high"}, context=priv, now=NOW,
        ))
        self.assertFalse(sched.enqueue_extension_proactive_signal(
            {"signal_id": "tim-1", "urgency": "timely", "summary": "dup"}, context=priv, now=NOW,
        ))
        picked = sched._select_extension_proactive_signal(priv, NOW)
        self.assertEqual(picked["_signal_id"], "tim-1")
        self.assertTrue(sched.consume_extension_proactive_signal("tim-1", now=NOW))
        self.assertEqual(sched._select_extension_proactive_signal(priv, NOW)["_signal_id"], "amb-1")

        # Readonly snapshot reflects active external activity lease as foreground_busy=True
        snap_busy = read_role_context_snapshot(
            NS(runtime=rt, now=lambda: NOW, has_external_busy_lease=lambda ctx: True),
            priv,
            now=NOW,
        )
        self.assertTrue(snap_busy["proactive_status"]["foreground_busy"])

        # Verify preserved CEP v1 hooks (UI card, gateway extension, mobile game provider)
        card_tok = api.register_ui_extension_card({"id": "widget-1", "title": "Widget", "route": "/ext/widget"})
        gw_tok = api.register_gateway_extension("widget", prefix="/widget", http_handler=lambda req, sub, auth: None)
        mg_tok = api.register_mobile_game_provider(
            "mg-1", NS(mobile_status=lambda *a, **kw: {}, mobile_create_room=lambda *a, **kw: {}),
        )
        self.assertEqual(len(api.list_ui_extension_cards()), 1)
        self.assertEqual(len(api.list_gateway_extensions()), 1)
        self.assertEqual(len(api.list_mobile_game_providers()), 1)
        self.assertTrue(api.unregister_ui_extension_card(card_tok))
        self.assertTrue(api.unregister_gateway_extension(gw_tok))
        self.assertTrue(api.unregister_mobile_game_provider(mg_tok))


if __name__ == "__main__":
    unittest.main()
