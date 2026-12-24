"""Tests for mobile health snapshot -> fused device.context_updated & pull snapshot sync.

Covers:
1. `POST /health/snapshot` routes through `_mobile_emit_device_context_nowait` so emitted
   `device.context_updated` events ALWAYS carry `schema`, `available=True`, `observed_at`,
   current `location`, `device`, `travel`, and normalized `health` (never a bare
   `{"kind": "health_snapshot"}` missing `available` / `location`).
2. `mobile_device_context_snapshot()` extracts today's normalized health summary
   (`steps`, `sleep_duration`, `sleep_unit`, `heart_rate`, `active_calories`, `measurements`,
   `summary`) from `unified_health.db` whenever available, even when `mobile.telemetry_enabled`
   is False or when no GPS has been reported yet.
3. Merging live telemetry (`_mobile_telemetry_snapshot`) with daily `unified_health.db`
   records combines fields cleanly without losing activity state or newer metrics.
4. No lazy creation of `unified_health.db` on read-only `mobile_device_context_snapshot()`.

Synthetic IDs and generic cities only.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace as NS

from tests.test_mobile_location_chain import _ensure_astrbot_stubs

if "astrbot" not in sys.modules:
    _ensure_astrbot_stubs()

from astrbot_host.extension_bus import CompanionExtensionBus
from astrbot_host.native_extensions.reality.mobile_gateway import (
    MobileGatewayMixin,
    _MobileRequestState,
    _mobile_request_state,
)


class _HealthDeviceContextHarness(MobileGatewayMixin):
    def __init__(self, data_dir: Path, bus: CompanionExtensionBus, *, telemetry_enabled: bool = False):
        self.data_dir = data_dir
        self._bus = bus
        self._cfg = {
            "mobile.enabled": True,
            "mobile.host": "127.0.0.1",
            "mobile.port": 6322,
            "mobile.pairing_token": "health-device-context-pairing-token-123456",
            "mobile.allowed_user_id": "20088",
            "mobile.session_ttl_hours": 168,
            "mobile.location_ttl_seconds": 1800,
            "mobile.telemetry_enabled": telemetry_enabled,
            "mobile.activity_enabled": True,
            "mobile.amap_reverse_geocode_enabled": False,
        }
        self._host_api = NS(
            extension_bus=bus,
            reality_mobile_context=lambda uid: {
                "schema": "companion.reality-mobile-context.v1",
                "user_id": uid,
                "subject_ref": f"subject:user:{uid}",
                "context_key": f"ctx-{uid}",
                "snapshot_authorized": True,
            },
            mobile_persona_read=lambda uid: {"bot_name": "小禾"},
        )
        self._mobile_gateway_init()

    def _cfg_bool(self, key, default=False):
        return bool(self._cfg.get(key, default))

    def _cfg_str(self, key, default=""):
        return str(self._cfg.get(key, default))

    def _cfg_int(self, key, default=0, minimum=None, maximum=None):
        val = int(self._cfg.get(key, default))
        if minimum is not None:
            val = max(minimum, val)
        if maximum is not None:
            val = min(maximum, val)
        return val

    def v2_host_api(self):
        return self._host_api

    def _user(self, uid, create=False):
        return {"user_id": uid, "bot_name": "小禾"}

    async def call(self, handler, *, token: str = "", payload: dict | None = None):
        headers = {"authorization": f"Bearer {token}"} if token else {}
        state = _MobileRequestState(
            headers=headers,
            host="127.0.0.1:6322",
            remote_addr="127.0.0.1",
            payload=dict(payload or {}),
        )
        tok = _mobile_request_state.set(state)
        try:
            return await handler()
        finally:
            _mobile_request_state.reset(tok)


class MobileHealthDeviceContextSyncTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="pc-health-dev-ctx-")
        self.addCleanup(self._tmp.cleanup)
        self.data_dir = Path(self._tmp.name)

    async def _pair(self, gw: _HealthDeviceContextHarness) -> str:
        body, status = await gw.call(
            gw.mobile_pair,
            token=gw._cfg["mobile.pairing_token"],
            payload={"user_id": "20088", "device_name": "TestAndroid"},
        )
        self.assertEqual(status, 200)
        return body["data"]["session_token"]

    async def test_health_snapshot_emits_fused_device_context_with_location_device_and_health(self) -> None:
        bus = CompanionExtensionBus()
        received: list[dict] = []
        bus.events.subscribe(
            "device.context_updated",
            lambda payload: received.append(dict(payload)),
            subscriber_id="test_map_subscriber",
        )
        gw = _HealthDeviceContextHarness(self.data_dir, bus, telemetry_enabled=False)
        token = await self._pair(gw)

        # 1. Upload GPS + device status first
        loc_body, loc_status = await gw.call(
            gw.mobile_location,
            token=token,
            payload={"latitude": 31.2304, "longitude": 121.4737, "accuracy_m": 12.0},
        )
        self.assertEqual(loc_status, 200)
        self.assertTrue(loc_body["ok"])

        dev_body, dev_status = await gw.call(
            gw.mobile_device_status,
            token=token,
            payload={"app_state": "foreground", "battery_percent": 86, "charging": False},
        )
        self.assertEqual(dev_status, 200)
        self.assertTrue(dev_body["ok"])
        await asyncio.sleep(0.05)
        before_count = len(received)

        # 2. Upload daily health snapshot (exact flow that previously emitted bare kind='health_snapshot')
        now_dt = datetime.now(timezone.utc)
        today_str = now_dt.date().isoformat()
        h_body, h_status = await gw.call(
            gw.mobile_health_snapshot,
            token=token,
            payload={
                "schema_version": 1,
                "source": "health_connect",
                "timezone": "Asia/Shanghai",
                "captured_at": now_dt.timestamp() - 5.0,
                "days": [
                    {
                        "date": today_str,
                        "steps": 4520,
                        "resting_hr": 60,
                        "active_energy_kcal": 280.5,
                        "sleep": {"asleep_min": 440, "deep_min": 105},
                    }
                ],
            },
        )
        self.assertEqual(h_status, 200)
        self.assertTrue(h_body["data"]["accepted"])
        await asyncio.sleep(0.05)

        self.assertGreater(len(received), before_count)
        ev = received[-1]
        # Must carry full device-context envelope (NEVER bare health_snapshot lacking available/location!)
        self.assertEqual(ev.get("schema"), "companion.user-device-context.v1")
        self.assertTrue(ev.get("available"))
        self.assertEqual(ev.get("user_id"), "20088")
        self.assertEqual(ev.get("kind"), "health_snapshot")
        self.assertEqual(ev.get("days_written"), 1)
        self.assertIn("observed_at", ev)
        self.assertIsInstance(ev.get("travel"), dict)
        # Current location & device preserved alongside health
        self.assertTrue((ev.get("location") or {}).get("available"))
        self.assertAlmostEqual(ev["location"]["latitude"], 31.2304, places=4)
        self.assertTrue((ev.get("device") or {}).get("available"))
        self.assertEqual(ev["device"]["battery_percent"], 86)
        # Normalized health summary included with both flat fields and measurements[]
        health = ev.get("health") or {}
        self.assertTrue(health.get("available"))
        self.assertEqual(health.get("steps"), 4520)
        self.assertEqual(health.get("heart_rate"), 60)
        self.assertEqual(health.get("sleep_duration"), 440)
        self.assertEqual(health.get("sleep_unit"), "min")
        self.assertEqual(health.get("active_calories"), 280.5)
        self.assertEqual(health.get("date"), today_str)
        self.assertEqual(health.get("source"), "unified_health:health_connect")
        self.assertTrue(health.get("measurements"))
        self.assertIn("4520", health.get("summary", ""))

        # 3. Pull snapshot mobile_device_context_snapshot() ALSO includes normalized health!
        pulled = gw.mobile_device_context_snapshot("20088")
        self.assertTrue(pulled["available"])
        self.assertTrue(pulled["location"]["available"])
        self.assertTrue(pulled["device"]["available"])
        self.assertTrue(pulled["health"]["available"])
        self.assertEqual(pulled["health"]["steps"], 4520)
        self.assertEqual(pulled["health"]["heart_rate"], 60)
        self.assertEqual(pulled["health"]["sleep_duration"], 440)
        self.assertEqual(pulled["health"]["sleep_unit"], "min")

    async def test_health_only_snapshot_works_without_gps_and_does_not_create_db_lazily(self) -> None:
        bus = CompanionExtensionBus()
        received: list[dict] = []
        bus.events.subscribe(
            "device.context_updated",
            lambda payload: received.append(dict(payload)),
            subscriber_id="test_health_only",
        )
        gw = _HealthDeviceContextHarness(self.data_dir, bus, telemetry_enabled=False)
        token = await self._pair(gw)

        # Reading snapshot before any health upload MUST NOT create unified_health.db on disk
        empty_snap = gw.mobile_device_context_snapshot("20088")
        self.assertFalse(empty_snap["available"])
        self.assertFalse((self.data_dir / "unified_health.db").exists())

        # Health-only upload (no GPS uploaded yet)
        now_dt = datetime.now(timezone.utc)
        today_str = now_dt.date().isoformat()
        _, status = await gw.call(
            gw.mobile_health_snapshot,
            token=token,
            payload={
                "schema_version": 1,
                "source": "mi_fitness",
                "timezone": "UTC",
                "captured_at": now_dt.timestamp() - 2.0,
                "days": [{"date": today_str, "steps": 39}],
            },
        )
        self.assertEqual(status, 200)
        await asyncio.sleep(0.05)

        self.assertEqual(len(received), 1)
        ev = received[0]
        self.assertTrue(ev["available"])
        self.assertEqual((ev.get("location") or {}).get("reason"), "no_recent_location")
        self.assertTrue(ev["health"]["available"])
        self.assertEqual(ev["health"]["steps"], 39)

        # Both explicit user_id and auto-resolved user_id="" return available=True with health
        for pull_uid in ("20088", ""):
            pulled = gw.mobile_device_context_snapshot(pull_uid)
            self.assertTrue(pulled["available"], f"pull_uid={pull_uid!r}")
            self.assertEqual(pulled["health"]["steps"], 39)

    async def test_combined_telemetry_and_daily_health_merges_activity_and_metrics(self) -> None:
        bus = CompanionExtensionBus()
        gw = _HealthDeviceContextHarness(self.data_dir, bus, telemetry_enabled=True)
        token = await self._pair(gw)
        now_ts = time.time()
        today_str = datetime.fromtimestamp(now_ts, tz=timezone.utc).date().isoformat()

        # Upload daily sleep + steps via /health/snapshot
        _, h_status = await gw.call(
            gw.mobile_health_snapshot,
            token=token,
            payload={
                "schema_version": 1,
                "source": "health_connect",
                "timezone": "UTC",
                "captured_at": now_ts - 60.0,
                "days": [{"date": today_str, "steps": 3100, "sleep": {"asleep_min": 420}}],
            },
        )
        self.assertEqual(h_status, 200)

        # Upload newer live telemetry (steps=3450, heart_rate=82, walking activity)
        _, t_status = await gw.call(
            gw.mobile_telemetry,
            token=token,
            payload={
                "source": "wear_os",
                "captured_at": now_ts - 5.0,
                "measurements": [
                    {"type": "steps", "value": 3450, "unit": "steps"},
                    {"type": "heart_rate", "value": 82, "unit": "bpm"},
                ],
                "activity": {"state": "walking", "label": "步行中", "duration_minutes": 18},
            },
        )
        self.assertEqual(t_status, 200)

        pulled = gw.mobile_device_context_snapshot("20088")
        self.assertTrue(pulled["available"])
        health = pulled["health"]
        self.assertTrue(health["available"])
        # Newer telemetry steps & live heart_rate + walking activity preserved alongside daily sleep!
        self.assertEqual(health["steps"], 3450)
        self.assertEqual(health["heart_rate"], 82)
        self.assertEqual(health["sleep_duration"], 420)
        self.assertEqual(health["sleep_unit"], "min")
        self.assertEqual(health["activity_state"], "walking")
        self.assertEqual(health["activity_label"], "步行中")


if __name__ == "__main__":
    unittest.main()
