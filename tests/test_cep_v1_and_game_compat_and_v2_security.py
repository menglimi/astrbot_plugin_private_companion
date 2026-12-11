"""Compatibility & security matrix for CEP v1, standalone game extensions, and CEP v2.

Covers:
1. Existing CEP v1 compatibility (v1 registration, world/globe telemetry, context hooks,
   readonly snapshot/contact status, graceful fallback without v2 fields).
2. Standalone external game extension compatibility (#1301 / #1323-1325 contracts:
   MobileGameProviderRegistry, MobileGameBridge, MediaResolverRegistry,
   MobileActionRegistry, mobile_extension_catalog, push_mobile_event).
3. CEP v2 security & boundary matrix:
   - Caller extension identity & authorized account/role/window binding across all
     CEP v2 data surfaces (artifact reading, device context, proactive signals,
     external state, activity leases, afterglows, proactive abilities, room sync,
     album write, media moments, role public identity).
   - Complete facade target-existence validation (nonexistent user/account/window,
     role, contact, artifact, lease, forged context, empty host store).
   - Fail-closed rejection of caller-claimed ``user_explicit`` across facade,
     media moment, ability registry, ContactSchedule, and ProactiveContacts gates,
     while keeping internal host triggers unaffected.

Synthetic IDs and generic data only.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
import tempfile
import time
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock

from astrbot_host.extension_bus import (
    ALLOWED_EXTENSION_DATA_CAPABILITIES,
    ALLOWED_PROACTIVE_URGENCIES,
    CEP_PROTOCOL_VERSION,
    CompanionExtensionBus,
    EXTENSION_ARTIFACT_PROTOCOL_VERSION,
    EXTENSION_CAPABILITY_ACTIVITY_LEASE,
    EXTENSION_CAPABILITY_AFTERGLOW_RECORD,
    EXTENSION_CAPABILITY_ALBUM_WRITE,
    EXTENSION_CAPABILITY_ARTIFACTS_READ,
    EXTENSION_CAPABILITY_DEVICE_CONTEXT_READ,
    EXTENSION_CAPABILITY_EXTERNAL_STATE_READ,
    EXTENSION_CAPABILITY_EXTERNAL_STATE_WRITE,
    EXTENSION_CAPABILITY_MEDIA_MOMENT,
    EXTENSION_CAPABILITY_PROACTIVE_ABILITY,
    EXTENSION_CAPABILITY_PROACTIVE_SIGNAL,
    EXTENSION_CAPABILITY_ROLE_IDENTITY_READ,
    EXTENSION_CAPABILITY_ROOM_SYNC,
    WORLD_GLOBE_TELEMETRY_SCHEMA,
)
from astrbot_host.integration_registry import UnifiedCompanionExtensionAPI
from astrbot_host.mobile_game import (
    MobileGameBridge,
    discover_mobile_game_provider,
    external_game_local_base_url,
)
from astrbot_host.native_extensions.reality.mobile_gateway import MobileGatewayMixin
from companion_v2.diagnostics.extension_readonly import (
    PROACTIVE_CONTACT_STATUS_SCHEMA,
    ROLE_CONTEXT_SNAPSHOT_SCHEMA,
)
from companion_v2.execution.models import TaskError, encode, stamp
from companion_v2.foundation.refs import AudienceRef, ScopeKind, ScopeRef, SubjectKind, SubjectRef
from companion_v2.identity_policy.models import AuthenticatedHostPrincipal, ResolvedIdentity, RoleBinding
from companion_v2.proactive.scheduling import ContactSchedule
from companion_v2.proactive.service import ProactiveContacts
from companion_v2.storage.runtime import StorageRuntime


NOW = datetime(2026, 12, 11, 12, 0, 0, tzinfo=timezone.utc)
GAME_SESSION_TOKEN = "standalone-game-session-token-123456"


def _make_private_context(
    user_id: str,
    *,
    role_id: str = "role-alpha",
    platform: str = "qq-main",
    account_id: str = "acc-1",
    bot_id: str = "bot-1",
    installation_id: str = "inst-sec",
    key_suffix: str = "",
):
    scope = ScopeRef(
        installation_id,
        platform,
        ScopeKind.PRIVATE,
        user_id,
        bot_id,
        account_id,
        f"conv-{user_id}{key_suffix}",
        f"sess-{user_id}{key_suffix}",
    )
    principal = AuthenticatedHostPrincipal(
        installation_id, "host-1", platform, user_id, bot_id=bot_id, account_id=account_id,
    )
    user_subject = SubjectRef(installation_id, SubjectKind.HUMAN, f"human-{user_id}")
    role_subject = SubjectRef(installation_id, SubjectKind.BOT, role_id)
    actor = ResolvedIdentity(principal, user_subject, f"bind-{user_id}", 1, 1)
    binding = RoleBinding(scope, role_subject, 1)
    return NS(
        key=f"ctx-{user_id}-{role_id}{key_suffix}",
        scope=scope,
        actor=actor,
        role_binding=binding,
        audience=AudienceRef(scope, (user_subject,)),
    )


def _make_api(*, session=None, settings=None, native_extensions=None):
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


class _StubRealityGateway(MobileGatewayMixin):
    """Minimal mobile gateway stub storing live location per user for device-context isolation tests."""

    def __init__(self, bus: CompanionExtensionBus):
        self._bus = bus
        self._cfg = {
            "mobile.enabled": True,
            "mobile.pairing_token": "sec-test-pairing-token-0123456789abcdef",
            "mobile.location_ttl_seconds": 3600,
        }
        self._mobile_gateway_init()

    def _cfg_bool(self, key, default=False):
        return bool(self._cfg.get(key, default))

    def _cfg_str(self, key, default=""):
        return str(self._cfg.get(key, default))

    def _cfg_int(self, key, default=0, low=0, high=65535, minimum=None, maximum=None):
        val = int(self._cfg.get(key, default))
        if minimum is not None:
            val = max(minimum, val)
        if maximum is not None:
            val = min(maximum, val)
        return val

    def seed_user_location(self, uid: str, *, lat: float, lng: float, city: str, received_at: float):
        self._mobile_sessions[self._mobile_token_key(f"tok-{uid}".ljust(64, "0"))] = {
            "user_id": uid,
            "device_id": f"dev-{uid}",
            "device_name": f"Phone-{uid}",
            "created_at": received_at - 60,
            "last_seen_at": received_at,
            "expires_at": received_at + 86400,
        }
        self._mobile_locations[uid] = {
            "latitude": lat,
            "longitude": lng,
            "accuracy_m": 5.0,
            "altitude_m": 10.0,
            "speed_mps": 0.0,
            "bearing": None,
            "label": city,
            "place": {"matched": False, "name": "", "kind": ""},
            "amap": {"province": "测试省", "city": city, "district": "中心区", "area_label": f"测试省·{city}·中心区"},
            "captured_at": received_at,
            "received_at": received_at,
            "arrived_at": received_at,
            "_seq": 1,
        }


# ---------------------------------------------------------------------------
# A. Existing CEP v1 Backward Compatibility
# ---------------------------------------------------------------------------


class CepV1BackwardCompatibilityTests(unittest.IsolatedAsyncioTestCase):
    async def test_cep_v1_hooks_world_globe_context_and_fallback_remain_100_percent_intact(self):
        tmp = tempfile.TemporaryDirectory(prefix="cep1-compat-")
        self.addCleanup(tmp.cleanup)
        rt = StorageRuntime.open(data_root=Path(tmp.name) / "v2", installation_id="inst-sec")
        self.addCleanup(rt.close)

        priv = _make_private_context("u-v1", role_id="role-v1")
        app = NS(
            runtime=rt,
            now=lambda: NOW,
            tasks=NS(now=lambda: NOW),
            state_maintenance=NS(bindings={priv.key: (priv, "R")}),
        )
        _ctrl, _ctx, api = _make_api(session=NS(application=app))
        api.mobile_target_context = lambda uid: (NS(), app, priv) if uid == "u-v1" else None

        # 1. capabilities() retains CEP v1 advertisement & primitives alongside v2
        caps = api.capabilities()
        self.assertEqual(caps["api_version"], "companion.product.v1")
        self.assertEqual(caps["cep_protocol_version"], CEP_PROTOCOL_VERSION)
        self.assertIn("cep.v1", caps["supported_cep_versions"])
        for v1_prim in ("context_providers", "event_bus", "gateway_extensions", "ui_cards", "mobile_game_providers"):
            self.assertIn(v1_prim, caps["cep_primitives"])

        # 2. CEP v1 context provider + visual brief + graceful fallback on broken/slow providers without v2 fields
        ctx_tok = api.register_context_provider(
            "v1.legacy_ctx",
            get_context=lambda req_ctx, scope="private": {
                "summary": "在书桌前听雨 31.2304, 121.4737 电量80%",
                "latitude": 31.2304,
                "battery_percent": 80,
                "room": "书房",
            },
            get_visual_brief=lambda req_ctx: "书房台灯柔光",
            priority=80,
        )
        bad_tok = api.register_context_provider(
            "v1.broken_ctx",
            get_context=lambda _ctx: (_ for _ in ()).throw(RuntimeError("v1 plugin error")),
            priority=90,
        )
        priv_ctx = await api.extension_bus.context_providers.collect_context(
            {"role_id": "role-v1"}, scope="private", include_visual_brief=True,
        )
        self.assertIn("听雨", priv_ctx["summary"])
        self.assertEqual(priv_ctx["providers"][0]["visual_brief"], "书房台灯柔光")

        grp_ctx = await api.extension_bus.context_providers.collect_context(
            {"role_id": "role-v1"}, scope="group",
        )
        self.assertNotIn("31.2304", grp_ctx["summary"])
        self.assertNotIn("80%", grp_ctx["summary"])
        self.assertTrue(api.unregister_context_provider(ctx_tok))
        self.assertTrue(api.unregister_context_provider(bad_tok))

        # 3. CEP v1 event bus works without extension_id
        seen = []
        ev_tok = api.subscribe_event("role.state_changed", lambda payload: seen.append(payload), subscriber_id="v1-sub")
        await api.emit_event("role.state_changed", {"kind": "mood"})
        self.assertEqual(seen, [{"kind": "mood"}])
        self.assertTrue(api.unsubscribe_event(ev_tok))

        # 4. CEP v1 world globe card + telemetry + group privacy stripping
        globe_tok = api.register_ui_extension_card({
            "id": "v1_globe",
            "title": "旧版地球仪",
            "route": "/#/plugin-view/v1_globe/main",
            "furniture": {"kind": "world_globe", "model": "globe"},
            "get_telemetry": lambda _req: {
                "primary": {"label": "海港城", "lat": 35.1, "lon": 120.2},
                "companion_peer": {"label": "林畔城", "lat": 38.0, "lon": 132.0, "distance_km": 950.0},
            },
        })
        self.assertEqual(len(api.list_world_providers()), 1)
        priv_globe = await api.collect_world_globe(scope="private", role_id="role-v1")
        self.assertEqual(priv_globe["schema"], WORLD_GLOBE_TELEMETRY_SCHEMA)
        self.assertTrue(priv_globe["connected"])
        self.assertEqual(priv_globe["telemetry"]["companion_peer"]["label"], "林畔城")

        grp_globe = await api.collect_world_globe(scope="group", role_id="role-v1")
        self.assertIsNone(grp_globe["telemetry"]["companion_peer"])
        self.assertIsNone(grp_globe["telemetry"]["primary"]["lat"])
        self.assertTrue(api.unregister_ui_extension_card(globe_tok))

        # 5. CEP v1 readonly context snapshot & proactive contact status (no extension_id needed)
        ro_snap = await api.get_role_context_snapshot("u-v1")
        self.assertIsNotNone(ro_snap)
        self.assertEqual(ro_snap["schema"], ROLE_CONTEXT_SNAPSHOT_SCHEMA)

        contact_miss = await api.get_proactive_contact_status("u-v1", "cid-v1-missing")
        self.assertEqual(contact_miss["schema"], PROACTIVE_CONTACT_STATUS_SCHEMA)
        self.assertEqual(contact_miss["status"], "not_found")
        self.assertEqual(contact_miss["reason"], "contact_not_found")


# ---------------------------------------------------------------------------
# B. Standalone External Game Extension & Mobile Hub Compatibility (#1301/#1323-1325)
# ---------------------------------------------------------------------------


class StandaloneExternalGameExtensionCompatTests(unittest.IsolatedAsyncioTestCase):
    async def test_standalone_game_provider_media_resolver_mobile_action_catalog_and_event_push(self):
        priv = _make_private_context("u-game", role_id="role-game")
        pushed_events: list[tuple[str, str, dict]] = []
        reality_stub = NS(_mobile_broadcast_event=lambda uid, ev, data: (pushed_events.append((uid, ev, data)) or 1))
        session_stub = NS(
            application=NS(state_maintenance=NS(bindings={priv.key: (priv, "R")})),
            profile=NS(target=priv),
        )
        ctrl, host_ctx, api = _make_api(
            session=session_stub,
            native_extensions=NS(active_service=lambda name: reality_stub if name == "reality" else None),
        )

        # 1. Standalone external game provider registration & bridge contract (#1301)
        game_provider = NS(
            mobile_status=lambda _uid, *, via_mobile_gateway=False: {
                "available": True,
                "enabled": True,
                "ready": True,
                "games": [
                    {"game_type": "gomoku", "label": "五子棋", "enabled": True, "supports_lite_ui": True},
                    {"game_type": "../traversal", "label": "非法", "enabled": True},
                ],
            },
            mobile_create_room=AsyncMock(return_value={
                "room_id": "g-room-101",
                "game_type": "gomoku",
                "url": "http://127.0.0.1:6339/room/tok-101",
                "internal_secret": "must-not-leak",
            }),
            mobile_rematch_room=AsyncMock(return_value={
                "room_id": "g-room-102",
                "game_type": "gomoku",
                "url": "http://127.0.0.1:6339/room/tok-102",
            }),
            local_base_url=lambda: "http://127.0.0.1:6339",
        )
        game_tok = api.register_mobile_game_provider("standalone_game_ext", game_provider, namespace="game")
        self.assertEqual(discover_mobile_game_provider(host_ctx), ("standalone_game_ext", game_provider))
        self.assertEqual(external_game_local_base_url(host_ctx), "http://127.0.0.1:6339")

        bridge = MobileGameBridge(ctrl)
        bridge._mobile_user = lambda tok: "u-game" if tok == GAME_SESSION_TOKEN else ""
        bridge._target_context = lambda uid: (session_stub, session_stub.application, priv) if uid == "u-game" else None

        status = bridge.status(GAME_SESSION_TOKEN)
        self.assertTrue(status["matched"])
        self.assertTrue(status["ready"])
        self.assertEqual(status["games"], ["gomoku"])
        self.assertEqual(status["provider_id"], "standalone_game_ext")

        created = await bridge.create(GAME_SESSION_TOKEN, "req-g-1", "gomoku", via_mobile_gateway=True)
        self.assertEqual(created["state"], "succeeded")
        self.assertEqual(created["result"]["room_id"], "g-room-101")
        self.assertNotIn("must-not-leak", json.dumps(created))

        # Idempotent replay & conflicting game_type guard
        replayed = await bridge.create(GAME_SESSION_TOKEN, "req-g-1", "gomoku", via_mobile_gateway=True)
        self.assertEqual(replayed["result"]["room_id"], "g-room-101")
        game_provider.mobile_create_room.assert_awaited_once()
        with self.assertRaises(TaskError) as conflict_err:
            await bridge.create(GAME_SESSION_TOKEN, "req-g-1", "hanabi", via_mobile_gateway=True)
        self.assertEqual(conflict_err.exception.code, "mobile_request_id_conflict")

        # Rematch success + LookupError -> game_not_found_in_scope
        rematched = await bridge.rematch(GAME_SESSION_TOKEN, "g-room-101", via_mobile_gateway=True)
        self.assertTrue(rematched["result"]["rematched"])
        self.assertEqual(rematched["result"]["room_id"], "g-room-102")

        game_provider.mobile_rematch_room.side_effect = LookupError("room missing")
        with self.assertRaises(TaskError) as missing_room:
            await bridge.rematch(GAME_SESSION_TOKEN, "g-room-ghost", via_mobile_gateway=True)
        self.assertEqual(missing_room.exception.code, "game_not_found_in_scope")

        # 2. MediaResolverRegistry & MobileActionRegistry (#1323-1325)
        media_tok = api.register_media_resolver(
            "demo.media",
            namespace="media",
            resolve=lambda url, *, context=None: {"source_url": "https://cdn.example.test/ok.mp4", "title": "Demo"},
            can_handle=lambda u: "example.test" in u,
            description="Demo media resolver",
        )
        act_tok = api.register_mobile_action(
            "game",
            "quick_ping",
            handler=lambda payload, *, auth_ctx: {"pong": payload.get("seq"), "user_id": auth_ctx.get("user_id")},
            description="Ping game room",
        )
        resolved_media = await api.extension_bus.resolve_external_media("https://example.test/video/1")
        self.assertEqual(resolved_media["provider_id"], "demo.media")
        act_res = await api.extension_bus.invoke_mobile_action("game", "quick_ping", {"seq": 7}, auth_ctx={"user_id": "u-game"})
        self.assertEqual(act_res, {"pong": 7, "user_id": "u-game"})

        # 3. mobile_extension_catalog & push_mobile_event namespace guard
        catalog = api.mobile_extension_catalog()
        self.assertEqual(catalog["cep_version"], CEP_PROTOCOL_VERSION)
        self.assertEqual(catalog["game_providers"], [{"provider_id": "standalone_game_ext", "namespace": "game"}])
        self.assertEqual(catalog["actions"], {"game": [{"action": "quick_ping", "description": "Ping game room"}]})
        self.assertEqual(catalog["media_resolvers"][0]["provider_id"], "demo.media")

        self.assertEqual(api.push_mobile_event("u-game", "unregistered_ns", "ready", {"k": 1}), 0)
        self.assertEqual(api.push_mobile_event("u-game", "game", "turn_ready", {"turn": 2}), 1)
        self.assertEqual(pushed_events, [("u-game", "ext.game.turn_ready", {"turn": 2})])

        # Clean unregister restores empty state
        self.assertTrue(api.unregister_mobile_game_provider(game_tok))
        self.assertTrue(api.unregister_media_resolver(media_tok))
        self.assertTrue(api.unregister_mobile_action(act_tok))
        self.assertIsNone(discover_mobile_game_provider(host_ctx))
        self.assertEqual(api.push_mobile_event("u-game", "game", "turn_ready", {"turn": 3}), 0)


# ---------------------------------------------------------------------------
# C. CEP v2 Security, Account Binding, Target Validation & user_explicit Matrix
# ---------------------------------------------------------------------------


class CepV2SecurityAndBoundaryMatrixTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="cep2-sec-")
        self.addCleanup(self._tmp.cleanup)
        self.rt = StorageRuntime.open(data_root=Path(self._tmp.name) / "v2", installation_id="inst-sec")
        self.addCleanup(self.rt.close)

        self.priv_a1 = _make_private_context("u-a", role_id="role-a1", account_id="acc-a", key_suffix="-w1")
        self.priv_a2 = _make_private_context("u-a", role_id="role-a2", account_id="acc-a", key_suffix="-w2")
        self.priv_b = _make_private_context("u-b", role_id="role-b", account_id="acc-b")

    def _build_full_security_harness(
        self,
        *,
        sleeping: bool = False,
        quiet: bool = False,
        driving_quiet: bool = False,
        daily_used: int = 0,
        daily_limit: int = 5,
        include_targets: bool = True,
    ):
        fake_png = b"\x89PNG\r\n\x1a\nsecurity-test-image-bytes"

        class _FakeImageStore:
            def artifact(self, scope_key, artifact_id, *, load_content=True):
                if scope_key == priv_a1.scope.key and artifact_id == "art-a1":
                    return (
                        {
                            "artifact_id": "art-a1",
                            "scope_key": priv_a1.scope.key,
                            "origin_key": priv_a1.key,
                            "media_type": "image/png",
                            "sha256": hashlib.sha256(fake_png).hexdigest(),
                        },
                        fake_png if load_content else b"",
                    )
                if scope_key == priv_b.scope.key and artifact_id == "art-b":
                    return (
                        {
                            "artifact_id": "art-b",
                            "scope_key": priv_b.scope.key,
                            "origin_key": priv_b.key,
                            "media_type": "image/png",
                            "sha256": hashlib.sha256(fake_png).hexdigest(),
                        },
                        fake_png if load_content else b"",
                    )
                raise KeyError("not_found")

        priv_a1 = self.priv_a1
        priv_a2 = self.priv_a2
        priv_b = self.priv_b

        enqueued_signals = []
        schedule = NS(
            health_source=None,
            enqueue_extension_proactive_signal=lambda sig, *, context=None, now=None: (
                False
                if (sig.get("user_explicit") is True or str(sig.get("urgency") or "").lower() == "user_explicit")
                else (enqueued_signals.append((sig, context)) or True)
            ),
            mark_urgent_reminder=lambda: None,
        )
        prefs = NS(
            values={"quiet_timezone": "Asia/Shanghai", "quiet_enabled": quiet, "quiet_start": "00:00", "quiet_end": "23:59"},
            reason=lambda purpose: ("proactive_quiet_hours" if quiet else ""),
            master_disabled=lambda: False,
            automatic_reason=lambda: "",
            unanswered_paused=lambda count: count >= 3,
        )
        gw = _StubRealityGateway(CompanionExtensionBus())
        now_ts = time.time()
        # u-b intentionally has a MORE RECENT GPS ping than u-a to prove omitting user_id never leaks u-b!
        gw.seed_user_location("u-a", lat=30.27, lng=120.15, city="杭州", received_at=now_ts - 30)
        gw.seed_user_location("u-b", lat=39.90, lng=116.40, city="北京", received_at=now_ts - 1)
        gw.is_driving_quiet_active = lambda uid: driving_quiet and uid == "u-a"
        gw.enqueue_car_quiet_notice = lambda uid, notice: True

        img_store = _FakeImageStore()
        native_ext = NS(
            active_service=lambda name: (
                gw if name == "reality" else (NS(owner=NS(store=img_store)) if name == "image" else None)
            ),
        )
        bindings = (
            {
                priv_a1.key: (priv_a1, "A1"),
                priv_a2.key: (priv_a2, "A2"),
                priv_b.key: (priv_b, "B"),
            }
            if include_targets
            else {}
        )
        app = NS(
            runtime=self.rt,
            now=lambda: NOW,
            tasks=NS(now=lambda: NOW),
            contact_schedule=schedule,
            native_tool_port=native_ext,
            state_maintenance=NS(bindings=bindings),
            role_state=NS(
                settings=lambda ctx: ({"schedule_simulation_mode": "orchestrated", "calendar_enabled": False},),
                read=lambda ctx, at=None, injection=False: {
                    "state": "ready",
                    "values": {"energy": 80},
                    "sleep_execution": {"state": "sleeping" if sleeping else "awake", "timezone": "Asia/Shanghai"},
                },
            ),
            proactive=NS(
                proactive_denied=lambda ctx, at=None: False,
                preferences=NS(read=lambda ctx, observed_at=None: prefs),
                budget=NS(delivery_usage=lambda ctx, p, at: {"session": {"used": daily_used, "limit": daily_limit}}),
            ),
            background_history=NS(
                interaction=lambda ctx, at, action=None: {
                    "last_input_at": stamp(NOW - timedelta(minutes=30)),
                    "contacts_since_last_input": 0,
                },
            ),
        )
        settings = NS(
            all_targets=(),
            personas=(
                NS(bot_id="bot-1", role_id="role-a1", persona_id="PersonaA1"),
                NS(bot_id="bot-1", role_id="role-a2", persona_id="PersonaA2"),
                NS(bot_id="bot-1", role_id="role-b", persona_id="PersonaB"),
            ),
        )
        _ctrl, _ctx, api = _make_api(
            session=NS(application=app) if include_targets else None,
            settings=settings,
            native_extensions=native_ext,
        )
        if include_targets:
            api.mobile_target_context = lambda uid: (
                (NS(), app, priv_a1) if uid == "u-a" else ((NS(), app, priv_b) if uid == "u-b" else None)
            )
        else:
            api.mobile_target_context = lambda _uid: None
        return api, enqueued_signals, fake_png

    def test_extension_registration_rejects_wildcards_and_hides_tokens(self):
        api, _, _ = self._build_full_security_harness()
        with self.assertRaises(ValueError):
            api.register_extension("ext_bad_cap", capabilities=("*",), authorized_accounts=("u-a",))
        with self.assertRaises(ValueError):
            api.register_extension("ext_unknown_cap", capabilities=("unknown.cap",), authorized_accounts=("u-a",))
        with self.assertRaises(ValueError):
            api.register_extension("ext_wild_acct", capabilities=(EXTENSION_CAPABILITY_ARTIFACTS_READ,), authorized_accounts=("*",))
        with self.assertRaises(ValueError):
            api.register_extension("ext_wild_role", capabilities=(EXTENSION_CAPABILITY_ARTIFACTS_READ,), authorized_accounts=("u-a",), authorized_roles=("role-*",))
        with self.assertRaises(ValueError):
            api.register_extension("ext_wild_win", capabilities=(EXTENSION_CAPABILITY_ARTIFACTS_READ,), authorized_accounts=("u-a",), authorized_windows=("*",))

        tok = api.register_extension(
            "ext_safe",
            capabilities=(EXTENSION_CAPABILITY_ARTIFACTS_READ,),
            authorized_accounts=("u-a",),
            authorized_roles=("role-a1",),
            authorized_windows=(self.priv_a1.key,),
        )
        self.assertTrue(tok.startswith("ext:ext_safe:"))
        listed = api.list_extensions()
        self.assertEqual(len(listed), 1)
        self.assertEqual(listed[0]["extension_id"], "ext_safe")
        self.assertNotIn("token", listed[0])
        self.assertNotIn(tok, json.dumps(listed))

    async def test_three_cep_v2_data_surfaces_enforce_extension_identity_capability_and_account_binding(self):
        api, enqueued, fake_png = self._build_full_security_harness()

        # 1. Unregistered extension -> DENIED (unregistered_extension) on ALL 3 surfaces
        for ext_arg in ("", "unknown_ext"):
            r_art = api.read_extension_artifact("art-a1", extension_id=ext_arg, user_id="u-a", role_id="role-a1")
            self.assertFalse(r_art["ok"])
            self.assertEqual(r_art["error"], "unregistered_extension")

            r_dev = api.get_device_context(user_id="u-a", role_id="role-a1", extension_id=ext_arg)
            self.assertFalse(r_dev["available"])
            self.assertEqual(r_dev["error"], "unregistered_extension")

            r_pro = await api.submit_proactive_signal(
                "sig-unreg", extension_id=ext_arg, user_id="u-a", role_id="role-a1", purpose="chat", summary="hello",
            )
            self.assertFalse(r_pro["accepted"])
            self.assertEqual(r_pro["reason"], "unregistered_extension")

        # 2. Registered extension lacking required capability -> DENIED (capability_denied) on ALL 3 surfaces
        api.register_extension(
            "ext_no_caps",
            capabilities=(EXTENSION_CAPABILITY_ROLE_IDENTITY_READ,),
            authorized_accounts=("u-a",),
        )
        self.assertEqual(
            api.read_extension_artifact("art-a1", extension_id="ext_no_caps", user_id="u-a", role_id="role-a1")["error"],
            "capability_denied",
        )
        self.assertEqual(
            api.get_device_context(user_id="u-a", role_id="role-a1", extension_id="ext_no_caps")["error"],
            "capability_denied",
        )
        self.assertEqual(
            (await api.submit_proactive_signal(
                "sig-nocap", extension_id="ext_no_caps", user_id="u-a", role_id="role-a1", purpose="chat", summary="hello",
            ))["reason"],
            "capability_denied",
        )

        # 3. Registered extension with 0 bound accounts -> DENIED (account_not_authorized) on ALL 3 surfaces
        api.register_extension(
            "ext_unbound",
            capabilities=(
                EXTENSION_CAPABILITY_ARTIFACTS_READ,
                EXTENSION_CAPABILITY_DEVICE_CONTEXT_READ,
                EXTENSION_CAPABILITY_PROACTIVE_SIGNAL,
            ),
            authorized_accounts=(),
        )
        self.assertEqual(
            api.read_extension_artifact("art-a1", extension_id="ext_unbound", user_id="u-a", role_id="role-a1")["error"],
            "account_not_authorized",
        )
        self.assertEqual(
            api.get_device_context(user_id="u-a", role_id="role-a1", extension_id="ext_unbound")["error"],
            "account_not_authorized",
        )
        self.assertEqual(
            (await api.submit_proactive_signal(
                "sig-unbound", extension_id="ext_unbound", user_id="u-a", role_id="role-a1", purpose="chat", summary="hello",
            ))["reason"],
            "account_not_authorized",
        )

        # 4. Authorized extension bound ONLY to (u-a, role-a1, window priv_a1.key)
        api.register_extension(
            "ext_a_only",
            capabilities=(
                EXTENSION_CAPABILITY_ARTIFACTS_READ,
                EXTENSION_CAPABILITY_DEVICE_CONTEXT_READ,
                EXTENSION_CAPABILITY_PROACTIVE_SIGNAL,
            ),
            authorized_accounts=("u-a",),
            authorized_roles=("role-a1",),
            authorized_windows=(self.priv_a1.key,),
        )

        # 4a. Legitimate authorized calls succeed on ALL 3 surfaces!
        ok_art = api.read_extension_artifact("art-a1", extension_id="ext_a_only", user_id="u-a", role_id="role-a1")
        self.assertTrue(ok_art["ok"])
        self.assertEqual(ok_art["content"], fake_png)

        ok_dev = api.get_device_context(user_id="u-a", role_id="role-a1", extension_id="ext_a_only")
        self.assertTrue(ok_dev["ok"])
        self.assertTrue(ok_dev["available"])
        self.assertEqual(ok_dev["user_id"], "u-a")
        self.assertEqual(ok_dev["location"]["place"]["amap"]["city"], "杭州")

        # Omitting user_id when sole authorized account is u-a MUST return u-a (NEVER u-b even though u-b is fresher!)
        ok_dev_auto = api.get_device_context(extension_id="ext_a_only", role_id="role-a1")
        self.assertTrue(ok_dev_auto["ok"])
        self.assertEqual(ok_dev_auto["user_id"], "u-a")
        self.assertEqual(ok_dev_auto["location"]["place"]["amap"]["city"], "杭州")

        ok_pro = await api.submit_proactive_signal(
            "sig-ok-a1", extension_id="ext_a_only", user_id="u-a", role_id="role-a1", purpose="chat", summary="晴空万里",
        )
        self.assertTrue(ok_pro["accepted"])
        self.assertFalse(ok_pro["user_explicit"])
        self.assertEqual(len(enqueued), 1)

        # 4b. Cross-account probe (u-b) -> DENIED (account_not_authorized) on ALL 3 surfaces!
        self.assertEqual(
            api.read_extension_artifact("art-b", extension_id="ext_a_only", user_id="u-b")["error"],
            "account_not_authorized",
        )
        self.assertEqual(
            api.get_device_context(user_id="u-b", extension_id="ext_a_only")["error"],
            "account_not_authorized",
        )
        self.assertEqual(
            (await api.submit_proactive_signal(
                "sig-cross-acct", extension_id="ext_a_only", user_id="u-b", purpose="chat", summary="probe",
            ))["reason"],
            "account_not_authorized",
        )

        # 4c. Cross-role / cross-window probe on SAME user u-a (role-a2 / priv_a2.key) -> DENIED (account_not_authorized)!
        self.assertEqual(
            api.read_extension_artifact("art-a1", extension_id="ext_a_only", user_id="u-a", role_id="role-a2")["error"],
            "account_not_authorized",
        )
        self.assertEqual(
            api.get_device_context(user_id="u-a", role_id="role-a2", extension_id="ext_a_only")["error"],
            "account_not_authorized",
        )
        self.assertEqual(
            (await api.submit_proactive_signal(
                "sig-cross-role", extension_id="ext_a_only", user_id="u-a", role_id="role-a2", purpose="chat", summary="probe",
            ))["reason"],
            "account_not_authorized",
        )
        self.assertEqual(
            api.get_device_context(user_id="u-a", window_id=self.priv_a2.key, extension_id="ext_a_only")["error"],
            "account_not_authorized",
        )

        # 4d. Source plugin spoofing rejected
        spoof_src = await api.submit_proactive_signal(
            "sig-spoof-src", extension_id="ext_a_only", source_plugin="other_plugin", user_id="u-a", role_id="role-a1",
            purpose="chat", summary="spoof",
        )
        self.assertFalse(spoof_src["accepted"])
        self.assertEqual(spoof_src["reason"], "account_not_authorized")

        # 5. Disabling the extension IMMEDIATELY denies all 3 surfaces with unregistered_extension!
        self.assertTrue(api.set_extension_enabled("ext_a_only", False))
        self.assertEqual(
            api.read_extension_artifact("art-a1", extension_id="ext_a_only", user_id="u-a", role_id="role-a1")["error"],
            "unregistered_extension",
        )
        self.assertEqual(
            api.get_device_context(user_id="u-a", role_id="role-a1", extension_id="ext_a_only")["error"],
            "unregistered_extension",
        )
        self.assertEqual(
            (await api.submit_proactive_signal(
                "sig-disabled", extension_id="ext_a_only", user_id="u-a", role_id="role-a1", purpose="chat", summary="hi",
            ))["reason"],
            "unregistered_extension",
        )

    async def test_complete_facade_target_existence_validation_across_all_cep_v2_methods(self):
        api, _enq, _png = self._build_full_security_harness()
        api.register_extension(
            "ext_full",
            capabilities=ALLOWED_EXTENSION_DATA_CAPABILITIES,
            authorized_accounts=("u-a", "u-b"),
        )
        api.register_extension(
            "ext_other",
            capabilities=ALLOWED_EXTENSION_DATA_CAPABILITIES,
            authorized_accounts=("u-a", "u-b"),
        )

        # 1. Nonexistent user_id / account_id / window_id -> target_not_found across ALL facades
        self.assertEqual(
            api.read_extension_artifact("art-a1", extension_id="ext_full", user_id="ghost-u")["error"],
            "target_not_found",
        )
        self.assertEqual(
            api.read_extension_artifact("art-a1", extension_id="ext_full", user_id="u-a", window_id="ghost-win")["error"],
            "target_not_found",
        )
        self.assertEqual(
            api.read_extension_artifact("ghost-art", extension_id="ext_full", user_id="u-a", role_id="role-a1")["error"],
            "artifact_not_found",
        )
        self.assertEqual(
            api.get_device_context(user_id="ghost-u", extension_id="ext_full")["error"],
            "target_not_found",
        )
        self.assertEqual(
            api.get_device_context(account_id="ghost-acc", extension_id="ext_full")["error"],
            "target_not_found",
        )
        self.assertEqual(
            api.get_device_context(user_id="u-a", window_id="ghost-win", extension_id="ext_full")["error"],
            "target_not_found",
        )
        # Multi-account extension omitting user_id MUST fail closed (never guess!)
        self.assertEqual(
            api.get_device_context(extension_id="ext_full")["error"],
            "target_not_found",
        )
        self.assertEqual(
            (await api.submit_proactive_signal(
                "s-gu", extension_id="ext_full", user_id="ghost-u", purpose="chat", summary="hi",
            ))["reason"],
            "target_not_found",
        )
        self.assertEqual(
            (await api.submit_proactive_signal(
                "s-gw", extension_id="ext_full", user_id="u-a", window_id="ghost-win", purpose="chat", summary="hi",
            ))["reason"],
            "target_not_found",
        )
        self.assertEqual(
            (await api.submit_proactive_signal(
                "s-gc", extension_id="ext_full", user_id="u-a", role_id="role-a1", contact_id="ghost-contact",
                purpose="chat", summary="hi",
            ))["reason"],
            "contact_not_found",
        )
        self.assertEqual(
            (await api.get_proactive_contact_status("u-a", "ghost-contact", extension_id="ext_full", role_id="role-a1"))["reason"],
            "contact_not_found",
        )
        self.assertEqual(
            (await api.get_proactive_contact_status("ghost-u", "cid-1", extension_id="ext_full"))["reason"],
            "target_not_found",
        )

        # 2. Nonexistent role_id (both canonical 'role-ghost' and non-canonical 'ghost_alias') -> role_not_found everywhere!
        for bad_role in ("role-ghost", "ghost_alias_no_fallback"):
            self.assertEqual(
                api.read_extension_artifact("art-a1", extension_id="ext_full", user_id="u-a", role_id=bad_role)["error"],
                "role_not_found",
            )
            self.assertEqual(
                api.get_device_context(user_id="u-a", role_id=bad_role, extension_id="ext_full")["error"],
                "role_not_found",
            )
            self.assertEqual(
                (await api.submit_proactive_signal(
                    f"s-gr-{bad_role}", extension_id="ext_full", user_id="u-a", role_id=bad_role, purpose="chat", summary="hi",
                ))["reason"],
                "role_not_found",
            )
            self.assertEqual(
                api.put_external_state("world.scene", "slot1", {"summary": "x"}, extension_id="ext_full", user_id="u-a", role_id=bad_role)["error"],
                "role_not_found",
            )
            self.assertEqual(
                api.put_external_state("world.scene", "slotg", {"summary": "x"}, extension_id="ext_full", scope="group", role_id=bad_role)["error"],
                "role_not_found",
            )
            self.assertEqual(
                api.begin_activity_lease("l-gr", extension_id="ext_full", user_id="u-a", role_id=bad_role, kind="game", label="g")["error"],
                "role_not_found",
            )
            self.assertEqual(
                api.record_external_afterglow("ag-gr", extension_id="ext_full", user_id="u-a", role_id=bad_role, kind="game", summary="s")["error"],
                "role_not_found",
            )
            self.assertEqual(
                (await api.get_role_public_identity(user_id="u-a", extension_id="ext_full", role_id=bad_role))["error"],
                "role_not_found",
            )
            self.assertEqual(
                api.sync_room_state("get", extension_id="ext_full", user_id="u-a", role_id=bad_role)["error"],
                "role_not_found",
            )
            self.assertEqual(
                api.record_external_album_image({"content": b"img"}, extension_id="ext_full", user_id="u-a", role_id=bad_role)["error"],
                "role_not_found",
            )
            self.assertEqual(
                api.submit_extension_media_moment({"caption": "hi"}, extension_id="ext_full", user_id="u-a", role_id=bad_role)["error"],
                "role_not_found",
            )
            with self.assertRaises(LookupError):
                api.list_external_states(extension_id="ext_full", user_id="u-a", role_id=bad_role)
            with self.assertRaises(LookupError):
                api.active_activity_leases(extension_id="ext_full", user_id="u-a", role_id=bad_role)
            with self.assertRaises(LookupError):
                api.recent_external_afterglows(extension_id="ext_full", user_id="u-a", role_id=bad_role)

        # 3. Verify ZERO dangling state/leases/afterglows were created by any rejected calls!
        self.assertFalse(api.extension_bus.has_external_scene_data())

        # 4. Nonexistent lease_id & cross-extension lease/state hijack protection
        self.assertEqual(api.heartbeat_activity_lease("ghost-lease", extension_id="ext_full")["error"], "target_not_found")
        self.assertEqual(api.end_activity_lease("ghost-lease", extension_id="ext_full")["error"], "target_not_found")

        lease_ok = api.begin_activity_lease(
            "lease-owned", extension_id="ext_full", user_id="u-a", role_id="role-a1", kind="game", label="对弈",
        )
        self.assertTrue(lease_ok["ok"])
        self.assertEqual(
            api.heartbeat_activity_lease("lease-owned", extension_id="ext_other")["error"],
            "account_not_authorized",
        )
        self.assertEqual(
            api.end_activity_lease("lease-owned", extension_id="ext_other")["error"],
            "account_not_authorized",
        )
        self.assertTrue(api.end_activity_lease("lease-owned", extension_id="ext_full")["ok"])

        st_ok = api.put_external_state(
            "world.scene", "owned_slot", {"summary": "书房"}, extension_id="ext_full", user_id="u-a", role_id="role-a1",
        )
        self.assertTrue(st_ok["ok"])
        self.assertEqual(
            api.put_external_state(
                "world.scene", "owned_slot", {"summary": "hijack"}, extension_id="ext_other", user_id="u-a", role_id="role-a1",
            )["error"],
            "account_not_authorized",
        )
        with self.assertRaises(PermissionError):
            api.clear_external_state(extension_id="ext_other", token=st_ok["token"])
        self.assertEqual(api.clear_external_state(extension_id="ext_full", token=st_ok["token"]), 1)

        # 5. Forged context object not present in host store rejected on sync_room_state / album / media moment
        forged_ctx = _make_private_context("u-a", role_id="role-forged")
        self.assertEqual(api.sync_room_state("get", extension_id="ext_full", context=forged_ctx)["error"], "target_not_found")
        self.assertEqual(
            api.record_external_album_image({"content": b"img"}, extension_id="ext_full", context=forged_ctx)["error"],
            "target_not_found",
        )
        self.assertEqual(
            api.submit_extension_media_moment({"caption": "x"}, extension_id="ext_full", context=forged_ctx)["error"],
            "target_not_found",
        )

        # 6. Empty host store (0 configured targets) NEVER fails open!
        empty_api, _, _ = self._build_full_security_harness(include_targets=False)
        empty_api.register_extension(
            "ext_empty",
            capabilities=ALLOWED_EXTENSION_DATA_CAPABILITIES,
            authorized_accounts=("u-ghost",),
        )
        self.assertEqual(
            empty_api.put_external_state("world.scene", "s", {"summary": "x"}, extension_id="ext_empty", user_id="u-ghost")["error"],
            "target_not_found",
        )
        self.assertEqual(
            empty_api.begin_activity_lease("l", extension_id="ext_empty", user_id="u-ghost", kind="game", label="g")["error"],
            "target_not_found",
        )
        self.assertEqual(
            empty_api.record_external_afterglow("a", extension_id="ext_empty", user_id="u-ghost", kind="game", summary="s")["error"],
            "target_not_found",
        )
        self.assertEqual(
            empty_api.get_device_context(user_id="u-ghost", extension_id="ext_empty")["error"],
            "target_not_found",
        )
        self.assertFalse(empty_api.extension_bus.has_external_scene_data())

    async def test_caller_claimed_user_explicit_rejected_everywhere_while_internal_host_triggers_intact(self):
        self.assertNotIn("user_explicit", ALLOWED_PROACTIVE_URGENCIES)
        self.assertEqual(ALLOWED_PROACTIVE_URGENCIES, frozenset({"ambient", "timely"}))

        # Test across EVERY gate condition (sleeping, quiet_hours, driving_quiet, daily_budget_exhausted)
        for gate_kw in (
            {"sleeping": True},
            {"quiet": True},
            {"driving_quiet": True},
            {"daily_used": 5, "daily_limit": 5},
        ):
            api, enqueued, _ = self._build_full_security_harness(**gate_kw)
            api.register_extension(
                "ext_pro",
                capabilities=(EXTENSION_CAPABILITY_PROACTIVE_SIGNAL, EXTENSION_CAPABILITY_MEDIA_MOMENT),
                authorized_accounts=("u-a",),
            )
            # Attempt 1: urgency="user_explicit" (including mixed case)
            for raw_urg in ("user_explicit", "USER_EXPLICIT"):
                res = await api.submit_proactive_signal(
                    f"sig-u-{raw_urg}",
                    extension_id="ext_pro",
                    user_id="u-a",
                    role_id="role-a1",
                    purpose="chat",
                    summary="尝试绕过门控",
                    urgency=raw_urg,
                )
                self.assertFalse(res["accepted"])
                self.assertEqual(res["reason"], "forbidden_privilege_claim")
                self.assertEqual(res["error"], "forbidden_privilege_claim")

            # Attempt 2: explicit user_explicit=True kwarg
            with self.assertLogs("astrbot_host.integration_registry", level="WARNING") as logs:
                res_flag = await api.submit_proactive_signal(
                    "sig-flag",
                    extension_id="ext_pro",
                    user_id="u-a",
                    role_id="role-a1",
                    purpose="chat",
                    summary="尝试伪造显式意图",
                    urgency="timely",
                    user_explicit=True,
                )
            self.assertFalse(res_flag["accepted"])
            self.assertEqual(res_flag["reason"], "forbidden_privilege_claim")
            self.assertTrue(any("user_explicit" in line for line in logs.output))

            # Attempt 3: smuggling user_explicit inside facts mapping
            res_facts = await api.submit_proactive_signal(
                "sig-facts",
                extension_id="ext_pro",
                user_id="u-a",
                role_id="role-a1",
                purpose="chat",
                summary="尝试在 facts 中夹带显式意图",
                urgency="ambient",
                facts={"user_explicit": True},
            )
            self.assertFalse(res_facts["accepted"])
            self.assertEqual(res_facts["reason"], "forbidden_privilege_claim")
            self.assertEqual(enqueued, [])

            # Attempt 4: submit_extension_media_moment smuggling user_explicit
            mm_res = api.submit_extension_media_moment(
                {"caption": "尝试绕过", "user_explicit": True},
                extension_id="ext_pro",
                user_id="u-a",
                role_id="role-a1",
            )
            self.assertFalse(mm_res["ok"])
            self.assertEqual(mm_res["error"], "forbidden_privilege_claim")

        # Defense-in-depth at ContactSchedule level
        sched = object.__new__(ContactSchedule)
        sched.runtime = NS(has_external_busy_lease=lambda ctx: False)
        sched.tasks = NS(now=lambda: NOW)
        self.assertFalse(sched.enqueue_extension_proactive_signal(
            {"signal_id": "s-sched-1", "urgency": "user_explicit", "summary": "forged"}, context=self.priv_a1, now=NOW,
        ))
        self.assertFalse(sched.enqueue_extension_proactive_signal(
            {"signal_id": "s-sched-2", "urgency": "timely", "user_explicit": True, "summary": "forged"}, context=self.priv_a1, now=NOW,
        ))
        self.assertFalse(sched.enqueue_extension_proactive_signal(
            {"signal_id": "s-sched-3", "urgency": "ambient", "facts": {"user_explicit": True}, "summary": "forged"}, context=self.priv_a1, now=NOW,
        ))
        self.assertIsNone(sched._select_extension_proactive_signal(self.priv_a1, NOW))

        # Defense-in-depth at ProactiveAbilityRegistry level
        api_ab, _, _ = self._build_full_security_harness()
        api_ab.register_extension(
            "ext_ab",
            capabilities=(EXTENSION_CAPABILITY_PROACTIVE_ABILITY,),
            authorized_accounts=("u-a",),
        )
        api_ab.register_proactive_ability(
            "forged_ab",
            extension_id="ext_ab",
            label="伪造能力",
            purpose="chat",
            description="尝试返回 user_explicit",
            when="随时",
            probability=1.0,
            is_available=lambda _ro: True,
            build_material=lambda _ro: {"summary": "绕过", "user_explicit": True},
        )
        self.assertEqual(
            await api_ab.extension_bus.proactive_abilities.evaluate(
                {}, context_key=self.priv_a1.key, user_id="u-a", role_id="role-a1",
            ),
            [],
        )

        # Defense-in-depth at ProactiveContacts._external_gate_skip_reason:
        # Forged extension_signal with urgency="user_explicit" STILL blocked by busy lease & driving quiet,
        # while internal host administrator_test=True remains completely unaffected!
        svc = object.__new__(ProactiveContacts)
        svc.runtime = NS(
            has_external_busy_lease=lambda ctx: True,
            proactive_driving_quiet_check=lambda ctx, notice=None: True,
        )
        forged_ext_job = NS(
            administrator_test=False,
            automatic_origin={"extension_signal": {"urgency": "user_explicit", "contact_id": "ext-c-1"}},
            context=self.priv_a1,
            intent=NS(purpose="chat", thought=NS(thought_id="th-forged")),
        )
        self.assertEqual(
            svc._external_gate_skip_reason(forged_ext_job, NOW),
            {"gate": "external_activity_busy", "skip_reason": "external_activity_busy"},
        )
        internal_host_job = NS(
            administrator_test=True,
            automatic_origin={},
            context=self.priv_a1,
            intent=NS(purpose="chat", thought=NS(thought_id="th-internal")),
        )
        self.assertIsNone(svc._external_gate_skip_reason(internal_host_job, NOW))


if __name__ == "__main__":
    unittest.main()
