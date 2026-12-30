"""World-globe window_id, room-layout<->room-sync bridge, and proactive_vitality API tests."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from urllib.parse import urlencode

import tests.astrbot_data_root  # noqa: F401
from astrbot.api.web import PluginRequest, bind_request_context
from starlette.requests import Request

from astrbot_host.extension_bus import WORLD_GLOBE_TELEMETRY_SCHEMA, shared_extension_bus
from astrbot_host.page_api import PREFIX, PageWebAPI
from companion_v2.storage.runtime import StorageRuntime


class _FakeScope:
    def __init__(self, *, kind="private", user_id="u-100", account_id="bot-1", bot_id="bot-1"):
        self.kind = SimpleNamespace(value=kind)
        self.native_scope_id = user_id
        self.account_id = account_id
        self.bot_id = bot_id


class _FakeContext:
    def __init__(self, *, key="win-private-1", role_id="role-demo", user_id="u-100", account_id="bot-1", bot_id="bot-1"):
        self.key = key
        self.scope = _FakeScope(kind="private", user_id=user_id, account_id=account_id, bot_id=bot_id)
        self.role_binding = SimpleNamespace(role=SimpleNamespace(subject_id=role_id))


class _FakeAuthority:
    def __init__(self, target_id="target-priv-1", bot_id="bot-1", role_id="role-demo", window_id="win-private-1"):
        self._target = SimpleNamespace(
            target_id=target_id,
            bot_id=bot_id,
            participant_id="u-100",
            group_id=None,
        )
        self._ctx = _FakeContext(key=window_id, role_id=role_id, user_id="u-100", account_id=bot_id, bot_id=bot_id)
        self._target_id = target_id
        self._role_id = role_id

    def target(self, target_id):
        if target_id != self._target_id:
            raise KeyError(target_id)
        return self._target

    def context(self, target_id, role_id):
        if target_id != self._target_id or role_id != self._role_id:
            raise KeyError((target_id, role_id))
        return self._ctx


def _make_runtime(directory: Path) -> StorageRuntime:
    return StorageRuntime.open(data_root=directory, installation_id="inst-c4")


class CottageGlobeRoomSyncVitalityTests(unittest.IsolatedAsyncioTestCase):
    async def test_world_globe_forwards_authenticated_dashboard_window_id_on_private_only(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            runtime = _make_runtime(root)
            try:
                authority = _FakeAuthority()
                settings = SimpleNamespace(all_targets=[authority._target], personas=[SimpleNamespace(bot_id="bot-1", role_id="role-demo")])
                ctx = SimpleNamespace(get_all_stars=lambda: ())
                bus = shared_extension_bus(ctx)
                controller = SimpleNamespace(
                    data_root=root,
                    _terminated=False,
                    context=ctx,
                    runtime=runtime,
                    authority=authority,
                    settings=settings,
                    session=SimpleNamespace(application=None, bridge=SimpleNamespace(personas={})),
                )
                seen_contexts: list[dict] = []

                async def _cep_v2_guarded_globe(req_ctx):
                    seen_contexts.append(dict(req_ctx))
                    # Simulate CEP v2 ExtensionWindow guard requiring window_id on private scope
                    if req_ctx.get("scope") == "private" and not req_ctx.get("window_id"):
                        return None
                    return {
                        "primary": {"label": "维也纳公寓", "sub_label": "钢琴房", "lat": 48.2082, "lon": 16.3738},
                        "companion_peer": {"label": "上海", "lat": 31.2304, "lon": 121.4737},
                    }

                bus.register_ui_extension_card({
                    "id": "map_world",
                    "plugin_id": "ext_world_demo",
                    "title": "陪伴地图",
                    "route": "/#/plugin-view/ext_world_demo/main",
                    "furniture": {"kind": "world_globe", "model": "globe"},
                    "get_telemetry": _cep_v2_guarded_globe,
                })
                api = PageWebAPI(controller)

                # 1) Even with only role_id (legacy frontend query), page_api resolves window_id automatically!
                with patch("astrbot_host.page_api.request", SimpleNamespace(username="admin", query={"role_id": "role-demo"})):
                    resp_priv = await api.world_globe()
                self.assertEqual(resp_priv["status"], "ok")
                self.assertEqual(resp_priv["data"]["schema"], WORLD_GLOBE_TELEMETRY_SCHEMA)
                self.assertTrue(resp_priv["data"]["connected"])
                self.assertIsNotNone(resp_priv["data"]["telemetry"])
                self.assertEqual(resp_priv["data"]["telemetry"]["primary"]["label"], "维也纳公寓")
                self.assertEqual(seen_contexts[-1]["window_id"], "win-private-1")
                self.assertEqual(seen_contexts[-1]["user_id"], "u-100")
                self.assertEqual(seen_contexts[-1]["account_id"], "bot-1")

                # 2) Group scope MUST strip window_id / user_id / account_id for strict privacy isolation
                with patch("astrbot_host.page_api.request", SimpleNamespace(username="admin", query={"scope": "group", "role_id": "role-demo"})):
                    resp_grp = await api.world_globe()
                self.assertEqual(resp_grp["status"], "ok")
                self.assertNotIn("window_id", seen_contexts[-1])
                self.assertNotIn("user_id", seen_contexts[-1])
                self.assertIsNone(resp_grp["data"]["telemetry"]["companion_peer"])
            finally:
                bus.close()
                runtime.close()

    async def test_room_layout_atomically_bridges_room_sync_and_emits_event_and_merges_external_style(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            runtime = _make_runtime(root)
            try:
                authority = _FakeAuthority()
                settings = SimpleNamespace(all_targets=[authority._target], personas=[])
                ctx = SimpleNamespace(get_all_stars=lambda: ())
                bus = shared_extension_bus(ctx)
                emitted: list[tuple[str, dict]] = []
                bus.subscribe_event("room.state_synced", lambda payload: emitted.append(("room.state_synced", dict(payload))))
                controller = SimpleNamespace(
                    data_root=root,
                    _terminated=False,
                    context=ctx,
                    runtime=runtime,
                    authority=authority,
                    settings=settings,
                    session=SimpleNamespace(application=None, bridge=SimpleNamespace(personas={})),
                )
                api = PageWebAPI(controller)
                scope = json.dumps(["inst-c4", "bot-1", "target-priv-1", "role-demo"], ensure_ascii=False)
                layout = {"version": 1, "houseStyle": "washitsu", "items": {"desk": {"x": 1.0, "y": 0, "z": -2.0}}}

                async def _call(layout_body=None):
                    async def receive():
                        body = json.dumps({"scope": scope, "layout": layout_body}, ensure_ascii=False).encode("utf-8")
                        return {"type": "http.request", "body": body}

                    raw = Request(
                        {
                            "type": "http",
                            "method": "GET" if layout_body is None else "POST",
                            "path": PREFIX + "/page/room-layout",
                            "headers": [],
                            "query_string": urlencode({"scope": scope}).encode("ascii") if layout_body is None else b"",
                        },
                        receive,
                    )
                    with bind_request_context(PluginRequest(raw, username="admin", plugin_name=PREFIX[1:])):
                        res = await (api.room_layout() if layout_body is None else api.save_room_layout())
                    return res if isinstance(res, dict) else json.loads(res.body)

                # Save from Cottage -> writes both JSON and extension.room-sync.window.v1:win-private-1 + emits room.state_synced
                saved = await _call(layout)
                self.assertTrue(saved["data"]["saved"])
                row = runtime.read_one(
                    "SELECT value FROM runtime_metadata WHERE key = ?",
                    ("extension.room-sync.window.v1:win-private-1",),
                )
                self.assertIsNotNone(row)
                synced = json.loads(row["value"])
                self.assertEqual(synced["house_style"], "washitsu")
                self.assertEqual(synced["revision"], 1)
                self.assertEqual(synced["source_plugin"], "astrbot_plugin_private_companion")

                # Allow event loop tick for emit_event_nowait callback
                import asyncio
                await asyncio.sleep(0.05)
                self.assertTrue(any(ev[0] == "room.state_synced" and ev[1].get("window_id") == "win-private-1" for ev in emitted))

                # External plugin (ext_world_demo) writes a newer house_style -> Cottage GET merges confirmed external style!
                future_iso = (datetime.now(timezone.utc) + timedelta(minutes=5)).isoformat()
                external_state = {
                    **synced,
                    "revision": 2,
                    "house_style": "coastal",
                    "source_plugin": "ext_world_demo",
                    "updated_at": future_iso,
                }
                with runtime.transaction() as conn:
                    conn.execute(
                        "UPDATE runtime_metadata SET value = ? WHERE key = ?",
                        (json.dumps(external_state, ensure_ascii=False), "extension.room-sync.window.v1:win-private-1"),
                    )
                loaded = await _call(None)
                self.assertEqual(loaded["data"]["layout"]["houseStyle"], "coastal")
                self.assertEqual(loaded["data"]["layout"]["items"], layout["items"])
            finally:
                bus.close()
                runtime.close()

    async def test_proactive_vitality_endpoint_plugs_native_provider_and_degrades_gracefully(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            runtime = _make_runtime(root)
            try:
                authority = _FakeAuthority()
                settings = SimpleNamespace(all_targets=[authority._target], personas=[])
                sample_snapshot = {
                    "has_samples": True,
                    "sample_count": 16,
                    "metrics": {
                        "delivery_rate": 0.81,
                        "self_abandon_rate": 0.12,
                        "judge_block_rate": 0.06,
                        "short_message_ratio": 0.62,
                        "schedule_anchor_repeat_rate": 0.08,
                        "afterglow_active_count": 2,
                        "voice_attach_rate": 0.25,
                    },
                    "period_reservoirs": [
                        {"label": "早间", "remaining": 1, "capacity": 2, "active": False},
                        {"label": "午后", "remaining": 2, "capacity": 2, "active": True},
                    ],
                    "cooldown": {"remaining_seconds": 180},
                    "afterglow": {"stage": "轻唤阶段"},
                    "recent_events": [{"outcome": "sent", "reason": "自然惦记，短句问候", "at_label": "14:20"}],
                }
                app_with_provider = SimpleNamespace(proactive_vitality_snapshot=lambda _ctx, window_days=7: sample_snapshot)
                controller = SimpleNamespace(
                    data_root=root,
                    _terminated=False,
                    runtime=runtime,
                    authority=authority,
                    settings=settings,
                    session=SimpleNamespace(application=app_with_provider, bridge=SimpleNamespace(personas={})),
                )
                api = PageWebAPI(controller)
                with patch("astrbot_host.page_api.request", SimpleNamespace(username="admin", query={"role_id": "role-demo"})):
                    raw_resp = await api.proactive_vitality()
                parsed = raw_resp if isinstance(raw_resp, dict) else json.loads(raw_resp.body)
                self.assertEqual(parsed["status"], "ok")
                self.assertTrue(parsed["data"]["has_samples"])
                self.assertEqual(parsed["data"]["metrics"]["delivery_rate"], 0.81)

                # Without native provider or metadata rows -> clean empty state (no crash!)
                controller.session = SimpleNamespace(application=None, bridge=SimpleNamespace(personas={}))
                with patch("astrbot_host.page_api.request", SimpleNamespace(username="admin", query={"role_id": "role-demo"})):
                    empty_resp = await api.proactive_vitality()
                empty_parsed = empty_resp if isinstance(empty_resp, dict) else json.loads(empty_resp.body)
                self.assertEqual(empty_parsed["status"], "ok")
                self.assertTrue(empty_parsed["data"]["available"])
                self.assertFalse(empty_parsed["data"]["has_samples"])

                # _resolve_dashboard_window falls back to session.application.runtime when controller.runtime is None
                controller_rt_fallback = SimpleNamespace(
                    data_root=root,
                    _terminated=False,
                    runtime=None,
                    authority=authority,
                    settings=settings,
                    session=SimpleNamespace(application=SimpleNamespace(runtime=runtime), bridge=SimpleNamespace(personas={})),
                )
                resolved_fb = PageWebAPI(controller_rt_fallback)._resolve_dashboard_window(
                    scope="private", role_id="role-demo",
                )
                self.assertIs(resolved_fb.get("runtime"), runtime)

                # Multi-user deployment sharing a role MUST NOT fall back to legacy extension.room-sync.v1:{role}
                with runtime.transaction() as conn:
                    conn.execute(
                        "INSERT OR REPLACE INTO runtime_metadata(key, value) VALUES (?, ?)",
                        ("extension.room-sync.v1:role-demo", json.dumps({"house_style": "user_a_secret"})),
                    )
                t_a = SimpleNamespace(target_id="target-a", participant_id="user-a", bot_id="bot-1", group_id=None)
                t_b = SimpleNamespace(target_id="target-b", participant_id="user-b", bot_id="bot-1", group_id=None)
                multi_settings = SimpleNamespace(all_targets=[t_a, t_b], personas=[])
                multi_ctrl = SimpleNamespace(
                    data_root=root,
                    _terminated=False,
                    runtime=runtime,
                    authority=authority,
                    settings=multi_settings,
                    session=SimpleNamespace(application=SimpleNamespace(runtime=runtime), bridge=SimpleNamespace(personas={})),
                )
                self.assertIsNone(
                    PageWebAPI(multi_ctrl)._read_room_sync_state(["inst-1", "bot-1", "target-b", "role-demo"]),
                    "multi-user shared role must not leak legacy role-scoped room-sync state",
                )

                # _aggregate_proactive_vitality_from_db resets schedule anchor repeat streak on judge_blocked / self_abandoned
                fake_rows = [
                    {
                        "contact_id": "pc-streak-2",
                        "origin_key": "win-streak-test",
                        "record_json": json.dumps({"decision": "send", "purpose": "morning"}),
                        "body": "午安前补一句",
                        "created_at": "2026-12-29T10:00:00+00:00",
                    },
                    {
                        "contact_id": "pc-streak-1",
                        "origin_key": "win-streak-test",
                        "record_json": json.dumps({"decision": "skip", "purpose": "morning", "judge": {"allowed": False, "decision": "drop"}}),
                        "body": "",
                        "created_at": "2026-12-29T09:00:00+00:00",
                    },
                    {
                        "contact_id": "pc-streak-0",
                        "origin_key": "win-streak-test",
                        "record_json": json.dumps({"decision": "send", "purpose": "morning"}),
                        "body": "早安呀",
                        "created_at": "2026-12-29T08:00:00+00:00",
                    },
                ]
                agg = PageWebAPI._aggregate_proactive_vitality_from_db(
                    SimpleNamespace(read_all=lambda _sql, _params: fake_rows),
                    window_id="win-streak-test",
                    window_days=7,
                    now=datetime(2026, 12, 29, 12, 0, 0, tzinfo=timezone.utc),
                )
                self.assertIsNotNone(agg)
                self.assertEqual(agg["metrics"]["schedule_anchor_repeat_rate"], 0.0)
            finally:
                runtime.close()

    def test_local_weather_projection_exposes_map_companion_fields(self):
        from datetime import timedelta
        from companion_v2.role_work.state.snapshot_projection import read_local_weather_projection

        now = datetime(2026, 12, 29, 12, 0, 0, tzinfo=timezone.utc)
        valid_until = now + timedelta(minutes=60)
        loc_json = json.dumps({"name": "Tokyo", "latitude": 35.6762, "longitude": 139.6503})
        app = SimpleNamespace(
            role_state=SimpleNamespace(
                settings=lambda _ctx: ({"planning_weather_location": loc_json, "planning_timezone": "Asia/Tokyo"}, None)
            ),
            calendar_planning=SimpleNamespace(weather_port=SimpleNamespace(cache={})),
        )
        material = {
            "provider": "open_meteo",
            "condition": "Clear",
            "temperature_c": 12.5,
            "humidity_pct": 48.0,
            "wind_kph": 9.2,
            "observed_at": now.isoformat(),
            "valid_until": valid_until.isoformat(),
            "role_location": "Tokyo",
            "weather_code": 0,
        }
        controller = SimpleNamespace(
            web_api=SimpleNamespace(state=SimpleNamespace(_weather_reading=SimpleNamespace(material=material)))
        )
        ctx = SimpleNamespace(key="win-map-weather-1")
        projected = read_local_weather_projection(app, None, ctx, controller=controller, now=now)
        self.assertIsNotNone(projected)
        self.assertEqual(projected["location_name"], "Tokyo")
        self.assertAlmostEqual(projected["lat"], 35.6762, places=4)
        self.assertAlmostEqual(projected["lng"], 139.6503, places=4)
        self.assertEqual(projected["timezone"], "Asia/Tokyo")
        self.assertEqual(datetime.fromisoformat(projected["valid_until"]), valid_until)


if __name__ == "__main__":
    unittest.main()
