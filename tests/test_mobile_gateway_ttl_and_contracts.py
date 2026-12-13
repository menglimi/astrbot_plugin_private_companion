"""Regression tests for dual-layer mobile location TTL, /moment contracts, health RHR, WS relay, and home_base travel."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, Mock, patch

from astrbot_host.extension_bus import CompanionExtensionBus
from astrbot_host.integration_registry import UnifiedCompanionExtensionAPI
from astrbot_host.native_extensions.reality import mobile_gateway
from astrbot_host.native_extensions.reality.mobile_gateway import (
    MOBILE_LOCATION_FRESH_TTL_DEFAULT,
    MOBILE_LOCATION_GRACE_TTL_DEFAULT,
)
from companion_v2.conversation.location_context import project_location_context
from companion_v2.conversation.unified_health import validate_health_snapshot_request
from tests.test_mobile_gateway_v2_auth_and_persistence import _MobileV2Harness
from tests.test_pricing_catalog_expression_tolerance_mobile_persist import _PersistentMobileHarness


class MobileGatewayTTLAndContractsTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="companion-mobile-gw-contracts-")
        self.addCleanup(self._tmp.cleanup)
        self.data_dir = Path(self._tmp.name)

    async def test_dual_layer_ttl_fresh_grace_heartbeat_and_restart_preservation(self):
        now = 1_780_000_000.0
        gw = _PersistentMobileHarness(self.data_dir)
        # Remove test-harness explicit 900 override so defaults are exercised.
        gw._cfg.pop("mobile.location_ttl_seconds", None)
        gw._schedule_v2_location_notification = Mock()

        self.assertEqual(gw._mobile_location_ttl(), MOBILE_LOCATION_FRESH_TTL_DEFAULT)
        self.assertEqual(gw._mobile_location_grace_ttl(), MOBILE_LOCATION_GRACE_TTL_DEFAULT)
        self.assertEqual(MOBILE_LOCATION_FRESH_TTL_DEFAULT, 1800)
        self.assertEqual(MOBILE_LOCATION_GRACE_TTL_DEFAULT, 14400)

        # Primary config key mobile.location_grace_ttl_seconds + legacy fallback both work.
        gw._cfg["mobile.location_grace_ttl_seconds"] = 7200
        self.assertEqual(gw._mobile_location_grace_ttl(), 7200)
        gw._cfg.pop("mobile.location_grace_ttl_seconds", None)
        gw._cfg["mobile.location_heartbeat_grace_seconds"] = 10800
        self.assertEqual(gw._mobile_location_grace_ttl(), 10800)
        gw._cfg.pop("mobile.location_heartbeat_grace_seconds", None)
        self.assertEqual(gw._mobile_location_grace_ttl(), 14400)

        with patch.object(mobile_gateway.time, "time", return_value=now):
            token = gw.pair(ttl=24 * 3600)
            body, status = await gw.call(token, gw.mobile_location, {
                "latitude": 31.2304,
                "longitude": 121.4737,
                "place": {"matched": False, "name": "", "kind": ""},
            })
        self.assertEqual(status, 200)
        self.assertEqual(body["data"]["freshness"], "fresh")
        self.assertFalse(body["data"]["stale"])
        self.assertEqual(body["data"]["fresh_ttl_seconds"], 1800)
        self.assertEqual(body["data"]["grace_ttl_seconds"], 14400)

        # At 45 minutes (past 30m fresh window, within 4h grace window):
        # 1) Location survives AstrBot restart (no locations=0 wipe!).
        # 2) Snapshot reports available=True, freshness='grace', stale=True.
        # 3) POST /location/heartbeat returns 200 OK (no 409!) and renews back to fresh.
        t_grace = now + 45 * 60
        with patch.object(mobile_gateway.time, "time", return_value=t_grace):
            restarted = _PersistentMobileHarness(self.data_dir)
            restarted._cfg.pop("mobile.location_ttl_seconds", None)
            restarted._schedule_v2_location_notification = Mock()
            restored_sessions, restored_locations = restarted._mobile_load_persisted_state()
            self.assertEqual((restored_sessions, restored_locations), (1, 1))

            grace_snap = restarted._mobile_location_snapshot("200")
            self.assertTrue(grace_snap["available"])
            self.assertEqual(grace_snap["freshness"], "grace")
            self.assertTrue(grace_snap["stale"])
            self.assertGreater(grace_snap["grace_remaining_seconds"], 3 * 3600)

            hb_body, hb_status = await restarted.call(token, restarted.mobile_location_heartbeat)
            self.assertEqual(hb_status, 200)
            self.assertTrue(hb_body["ok"])
            self.assertEqual(hb_body["data"]["freshness"], "fresh")
            self.assertFalse(hb_body["data"]["stale"])
            self.assertEqual(hb_body["data"]["received_at"], t_grace)

        # Past 4 hours from last heartbeat -> evicted, heartbeat returns 409 reacquire_location=True.
        t_expired = t_grace + MOBILE_LOCATION_GRACE_TTL_DEFAULT + 60
        with patch.object(mobile_gateway.time, "time", return_value=t_expired):
            exp_body, exp_status = await restarted.call(token, restarted.mobile_location_heartbeat)
            self.assertEqual(exp_status, 409)
            self.assertEqual(exp_body["code"], "mobile_location_reacquire_required")
            self.assertTrue(exp_body["reacquire_location"])

    async def test_moment_contracts_duration_alias_deliver_to_chat_idempotency_and_ids(self):
        gw = _MobileV2Harness(self.data_dir)
        paired, status = await gw.call(gw.mobile_pair, token=gw._mobile_pairing_token())
        self.assertEqual(status, 200)
        token = paired["data"]["session_token"]

        received_events: list[dict] = []

        async def on_moment(payload):
            received_events.append(dict(payload))
            return {"pinned": True, "pin_id": "pin-42"}

        bus = CompanionExtensionBus()
        bus.events.subscribe("moment.created", on_moment, subscriber_id="map_companion")
        chat_recorder = AsyncMock(return_value={"recorded": True})
        gw._host_api.extension_bus = bus
        gw._host_api.record_reality_touch_output = chat_recorder

        payload = {
            "kind": "voice",
            "caption": "晚风很舒服",
            "transcript": "刚散完步回来",
            "audio_duration_sec": 12.4,
            "deliver_to_chat": True,
            "idempotency_key": "idem-moment-001",
        }
        b1, s1 = await gw.call(gw.mobile_moment, token=token, payload=payload)
        self.assertEqual(s1, 200)
        d1 = b1["data"]
        self.assertEqual(d1["kind"], "voice")
        self.assertEqual(d1["media_kind"], "voice")
        self.assertTrue(d1["moment_id"].startswith("mom_"))
        self.assertIsInstance(d1["received_at"], float)
        self.assertFalse(d1["deduplicated"])
        self.assertTrue(d1["delivered_to_chat"])
        self.assertEqual(d1["duration_seconds"], 12.4)
        self.assertIn("12秒", d1["summary_text"])
        self.assertEqual(d1["idempotency_key"], "idem-moment-001")
        self.assertEqual(len(received_events), 1)
        self.assertEqual(received_events[0]["moment_id"], d1["moment_id"])
        self.assertEqual(received_events[0]["duration_seconds"], 12.4)
        self.assertTrue(received_events[0]["deliver_to_chat"])
        chat_recorder.assert_awaited_once()

        # Duplicate retry with the same idempotency_key returns cached moment_id without re-emitting.
        b2, s2 = await gw.call(gw.mobile_moment, token=token, payload=payload)
        self.assertEqual(s2, 200)
        d2 = b2["data"]
        self.assertTrue(d2["deduplicated"])
        self.assertEqual(d2["kind"], "voice")
        self.assertEqual(d2["moment_id"], d1["moment_id"])
        self.assertEqual(d2["received_at"], d1["received_at"])
        self.assertEqual(len(received_events), 1)
        chat_recorder.assert_awaited_once()

        # duration_ms fallback works when neither duration_seconds nor audio_duration_sec is provided.
        b3, s3 = await gw.call(gw.mobile_moment, token=token, payload={
            "kind": "voice",
            "caption": "短语音",
            "duration_ms": 8400,
        })
        self.assertEqual(s3, 200)
        self.assertEqual(b3["data"]["kind"], "voice")
        self.assertEqual(b3["data"]["duration_seconds"], 8.4)
        self.assertIn("8秒", b3["data"]["summary_text"])

        # Pure text moment omitting explicit kind emits kind="text" and media_kind="none".
        b4, s4 = await gw.call(gw.mobile_moment, token=token, payload={"caption": "路过一家咖啡馆"})
        self.assertEqual(s4, 200)
        self.assertEqual(b4["data"]["kind"], "text")
        self.assertEqual(b4["data"]["media_kind"], "none")

    async def test_health_snapshot_and_telemetry_accept_resting_heart_rate_without_600s_drop(self):
        now_dt = datetime.now(timezone.utc)
        now_ts = now_dt.timestamp()
        today_str = now_dt.date().isoformat()

        # 1. POST /health/snapshot accepts resting_heart_rate alias, float value, and ms captured_at (24h old).
        validated = validate_health_snapshot_request(
            {
                "schema_version": 1,
                "source": "health_connect",
                "timezone": "UTC",
                "captured_at": int((now_ts - 24 * 3600) * 1000),
                "days": [{"date": today_str, "resting_heart_rate": 58.0, "steps": 6200}],
            },
            now=now_dt,
        )
        self.assertEqual(validated["days"][0]["resting_hr"], 58)
        self.assertEqual(validated["rejected"], [])

        gw = _MobileV2Harness(self.data_dir)
        gw._cfg["mobile.telemetry_enabled"] = True
        paired, _ = await gw.call(gw.mobile_pair, token=gw._mobile_pairing_token())
        token = paired["data"]["session_token"]

        snap_body, snap_status = await gw.call(gw.mobile_health_snapshot, token=token, payload={
            "schema_version": 1,
            "source": "health_connect",
            "timezone": "UTC",
            "captured_at": now_ts - 3600,
            "days": [{"date": today_str, "resting_heart_rate": 57}],
        })
        self.assertEqual(snap_status, 200)
        self.assertTrue(snap_body["data"]["accepted"])
        self.assertEqual(snap_body["data"]["days_written"], 1)

        # 2. Legacy POST /telemetry keeps 36-hour-old resting_heart_rate instead of dropping at 600s.
        tel_body, tel_status = await gw.call(gw.mobile_telemetry, token=token, payload={
            "source": "health_connect",
            "captured_at": now_ts,
            "measurements": [
                {
                    "type": "resting_heart_rate",
                    "value": 59,
                    "unit": "bpm",
                    "captured_at": now_ts - 36 * 3600,
                }
            ],
        })
        self.assertEqual(tel_status, 200)
        measurements = {entry["type"]: entry for entry in tel_body["data"]["measurements"]}
        self.assertIn("resting_heart_rate", measurements)
        self.assertEqual(measurements["resting_heart_rate"]["value"], 59.0)

    async def test_push_mobile_event_relays_ext_map_events_over_ws_without_double_prefix(self):
        gw = _MobileV2Harness(self.data_dir)
        sent_payloads: list[dict] = []

        class FakeWS:
            closed = False

            async def send_str(self, raw: str):
                sent_payloads.append(json.loads(raw))

        fake_ws = FakeWS()
        loop = asyncio.get_running_loop()
        with gw._mobile_state_lock:
            gw._mobile_event_ws_clients["200"] = {fake_ws}
            gw._mobile_event_ws_meta[id(fake_ws)] = {"user_id": "200", "loop": loop}

        controller = NS(
            _terminated=False,
            context=NS(),
            native_extensions=NS(active_service=lambda name: gw if name == "reality" else None),
        )
        api = UnifiedCompanionExtensionAPI(controller, claim=True)
        api.register_gateway_extension(
            "map",
            prefix="/map",
            http_handler=AsyncMock(return_value=({"ok": True}, 200)),
        )

        count1 = api.push_mobile_event("200", "map", "room_cobuild_delta", {"room": "living_room"})
        count2 = api.push_mobile_event("200", "map", "ext.map.photo_pinned", {"pin_id": "p-9"})
        await asyncio.sleep(0.05)

        self.assertEqual((count1, count2), (1, 1))
        self.assertEqual([item["type"] for item in sent_payloads], [
            "ext.map.room_cobuild_delta",
            "ext.map.photo_pinned",
        ])
        self.assertEqual(sent_payloads[0]["data"], {"room": "living_room"})
        self.assertEqual(sent_payloads[1]["data"], {"pin_id": "p-9"})

    async def test_home_base_preserved_across_traveling_away_updates_and_restarts(self):
        now = 1_780_010_000.0
        gw = _PersistentMobileHarness(self.data_dir)
        gw._cfg.pop("mobile.location_ttl_seconds", None)
        gw._schedule_v2_location_notification = Mock()

        home_base = {"city": "北京市", "latitude": 39.9042, "longitude": 116.4074}
        with patch.object(mobile_gateway.time, "time", return_value=now):
            token = gw.pair(ttl=24 * 3600)
            # First upload establishes home_base while at home.
            b_home, s_home = await gw.call(token, gw.mobile_location, {
                "latitude": 39.905,
                "longitude": 116.408,
                "home_base": home_base,
                "place": {"matched": True, "name": "家", "kind": "home"},
            })
            self.assertEqual(s_home, 200)
            self.assertEqual(b_home["data"]["stay_mode"], "at_home")
            self.assertEqual(b_home["data"]["home_base"]["city"], "北京市")

            # Subsequent away upload (~1068 km away) WITHOUT home_base in payload
            # must NOT overwrite home_base and must derive traveling_away cleanly.
            b_away, s_away = await gw.call(token, gw.mobile_location, {
                "latitude": 31.2304,
                "longitude": 121.4737,
                "place": {"matched": False, "name": "", "kind": ""},
            })
            self.assertEqual(s_away, 200)
            self.assertEqual(b_away["data"]["stay_mode"], "traveling_away")
            self.assertEqual(b_away["data"]["home_base"]["city"], "北京市")
            self.assertGreater(b_away["data"]["distance_from_home_km"], 500.0)

            # Prompt-safe mobile_context exposes home_city & stay_mode without leaking raw home coords.
            gw._mobile_locations["200"]["amap"] = {"city": "上海市", "area_label": "上海市黄浦区"}
            ctx_snap = gw.mobile_context("200")
            self.assertEqual(ctx_snap["location"]["stay_mode"], "traveling_away")
            self.assertEqual(ctx_snap["location"]["home_city"], "北京市")
            self.assertNotIn("home_base", ctx_snap["location"])

            projected = project_location_context(ctx_snap, observed_at=datetime.fromtimestamp(now + 60, tz=timezone.utc))
            self.assertIsNotNone(projected)
            self.assertEqual(projected["stay_mode"], "traveling_away")
            self.assertEqual(projected["home_city"], "北京市")

            # Restart preserves both the away location AND the untouched home_base.
            restarted = _PersistentMobileHarness(self.data_dir)
            restarted._cfg.pop("mobile.location_ttl_seconds", None)
            self.assertEqual(restarted._mobile_load_persisted_state(), (1, 1))
            restored_snap = restarted._mobile_location_snapshot("200")
            self.assertEqual(restored_snap["stay_mode"], "traveling_away")
            self.assertEqual(restored_snap["home_base"]["city"], "北京市")
            self.assertFalse(restored_snap["wifi_anchored"])

            # Android string wifi_anchor ("home" / "work") is recognized for both stay_mode and wifi_anchored.
            restarted._mobile_device_status["200"] = {"wifi_anchor": "home", "received_at": now}
            home_wifi_snap = restarted._mobile_location_snapshot("200")
            self.assertEqual(home_wifi_snap["stay_mode"], "at_home")
            self.assertTrue(home_wifi_snap["wifi_anchored"])
            prompt_snap = restarted._mobile_location_snapshot("200", prompt_safe=True)
            self.assertNotIn("wifi_anchored", prompt_snap)
            self.assertEqual(prompt_snap["stay_mode"], "at_home")

            restarted._mobile_device_status["200"] = {"wifi_anchor": "work", "received_at": now}
            work_wifi_snap = restarted._mobile_location_snapshot("200")
            self.assertEqual(work_wifi_snap["stay_mode"], "traveling_away")
            self.assertTrue(work_wifi_snap["wifi_anchored"])

            # wifi_anchor="home" sent directly inside POST /location payload (stored under _report_travel_payload)
            # also takes effect without requiring a prior /device/status call.
            restarted._mobile_device_status.pop("200", None)
            restarted._schedule_v2_location_notification = Mock()
            b_loc_wifi, s_loc_wifi = await restarted.call(token, restarted.mobile_location, {
                "latitude": 31.2304,
                "longitude": 121.4737,
                "wifi_anchor": "home",
                "place": {"matched": False, "name": "", "kind": ""},
            })
            self.assertEqual(s_loc_wifi, 200)
            self.assertEqual(b_loc_wifi["data"]["stay_mode"], "at_home")
            self.assertTrue(b_loc_wifi["data"]["wifi_anchored"])


if __name__ == "__main__":
    unittest.main()
