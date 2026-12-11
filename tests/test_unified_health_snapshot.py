"""Tests for platform-agnostic POST /health/snapshot & multi-source health projection."""

from __future__ import annotations

from datetime import datetime, timezone
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS

from astrbot_host.core_reply_health import health_perception_snapshot
from astrbot_host.huawei_health.api import HuaweiHealthWebAPI
from astrbot_host.native_extensions.settings import ExtensionSettings
from companion_v2.conversation.unified_health import (
    HealthSnapshotError,
    project_daily_health_context,
    validate_health_snapshot_request,
)
from companion_v2.foundation.refs import ScopeKind
from tests.test_mobile_gateway_v2_auth_and_persistence import _MobileV2Harness


class UnifiedHealthDomainTests(unittest.TestCase):
    def test_validates_multiple_sources_and_rejects_identity_spoofing(self):
        now = datetime(2026, 12, 10, 12, 0, 0, tzinfo=timezone.utc)
        for source in ("healthkit", "health_connect", "mi_fitness", "huawei_health"):
            res = validate_health_snapshot_request(
                {
                    "schema_version": 1,
                    "source": source,
                    "timezone": "Asia/Shanghai",
                    "captured_at": now.timestamp() - 60,
                    "days": [
                        {
                            "date": "2026-12-10",
                            "steps": 6800,
                            "resting_hr": 58,
                            "sleep": {"asleep_min": 450, "deep_min": 110},
                            "workouts": [
                                {"type": "running", "start": now.timestamp() - 3600, "duration_sec": 1800}
                            ],
                        }
                    ],
                },
                now=now,
            )
            self.assertEqual(res["source"], source)
            self.assertEqual(len(res["days"]), 1)
            self.assertEqual(res["rejected"], [])

        with self.assertRaises(HealthSnapshotError) as ctx:
            validate_health_snapshot_request(
                {
                    "schema_version": 1,
                    "user_id": "spoofed",
                    "source": "healthkit",
                    "timezone": "Asia/Shanghai",
                    "captured_at": now.timestamp(),
                    "days": [{"date": "2026-12-10", "steps": 100}],
                },
                now=now,
            )
        self.assertEqual(ctx.exception.status, 403)

    def test_structural_422_vs_per_day_rejections(self):
        now = datetime(2026, 12, 10, 12, 0, 0, tzinfo=timezone.utc)
        with self.assertRaises(HealthSnapshotError) as ctx:
            validate_health_snapshot_request(
                {
                    "schema_version": 2,
                    "source": "healthkit",
                    "timezone": "Asia/Shanghai",
                    "captured_at": now.timestamp(),
                    "days": [{"date": "2026-12-10", "steps": 100}],
                },
                now=now,
            )
        self.assertEqual(ctx.exception.status, 422)

        with self.assertRaises(HealthSnapshotError) as range_ctx:
            validate_health_snapshot_request(
                {
                    "schema_version": 1,
                    "source": "mi_fitness",
                    "timezone": "Asia/Shanghai",
                    "captured_at": now.timestamp(),
                    "days": [{"date": "2026-12-10", "steps": 99999999}],
                },
                now=now,
            )
        self.assertEqual(range_ctx.exception.status, 422)

        partial = validate_health_snapshot_request(
            {
                "schema_version": 1,
                "source": "health_connect",
                "timezone": "Asia/Shanghai",
                "captured_at": now.timestamp(),
                "days": [
                    {"date": "2026-12-10", "steps": 4200},
                    {"date": "2026-12-09"},
                    {"date": "2020-01-01", "steps": 1000},
                ],
            },
            now=now,
        )
        self.assertEqual(len(partial["days"]), 1)
        reasons = {r["date"]: r["reason"] for r in partial["rejected"]}
        self.assertEqual(reasons["2026-12-09"], "no_metrics")
        self.assertEqual(reasons["2020-01-01"], "date_out_of_range")

    def test_projection_picks_freshest_source_without_stacking(self):
        now = datetime(2026, 12, 10, 12, 0, 0, tzinfo=timezone.utc)
        records = [
            {
                "source": "mi_fitness",
                "date": "2026-12-10",
                "captured_at": now.timestamp() - 600,
                "updated_at": now.timestamp() - 600,
                "payload": {"date": "2026-12-10", "steps": 3000},
            },
            {
                "source": "healthkit",
                "date": "2026-12-10",
                "captured_at": now.timestamp() - 60,
                "updated_at": now.timestamp() - 60,
                "payload": {"date": "2026-12-10", "steps": 5200, "resting_hr": 60},
            },
        ]
        proj = project_daily_health_context(records, observed_at=now)
        self.assertIsNotNone(proj)
        self.assertEqual(proj["source"], "unified_health:healthkit")
        self.assertEqual(proj["privacy"], "private_only")
        self.assertIn("5200", proj["summary"])
        self.assertNotIn("3000", proj["summary"])


class UnifiedHealthGatewayTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="companion-unified-health-")
        self.addCleanup(self._tmp.cleanup)
        self.data_dir = Path(self._tmp.name)

    async def test_dashboard_uses_registered_reality_service_storage(self):
        reality_dir = self.data_dir / "companion #健康"
        reality_dir.mkdir()
        gw = _MobileV2Harness(reality_dir)
        paired, status = await gw.call(gw.mobile_pair, token=gw._mobile_pairing_token())
        self.assertEqual(status, 200)
        token = paired["data"]["session_token"]
        now = datetime.now(timezone.utc)
        _, status = await gw.call(gw.mobile_health_snapshot, token=token, payload={
            "schema_version": 1, "source": "health_connect", "timezone": "UTC",
            "captured_at": now.timestamp() - 5,
            "days": [{"date": now.date().isoformat(), "steps": 500}],
        })
        self.assertEqual(status, 200)

        controller = NS(
            runtime=NS(data_root=self.data_dir / "runtime"),
            native_extensions=NS(service=lambda extension_id: gw if extension_id == "reality" else None),
        )
        data = await HuaweiHealthWebAPI.read_cached_status(controller, bypass_cache=True)
        self.assertEqual(data["mobile_snapshots"]["latest_source"], "health_connect")

    async def test_gateway_upsert_dedup_stale_guard_and_context_injection(self):
        runtime_root = self.data_dir / "runtime"
        reality_dir = ExtensionSettings(runtime_root, "reality").root
        gw = _MobileV2Harness(reality_dir)
        controller = NS(runtime=NS(data_root=runtime_root), data_root=self.data_dir)
        empty = await HuaweiHealthWebAPI.read_cached_status(controller, bypass_cache=True)
        self.assertFalse(empty["bound"])
        self.assertFalse(empty["mobile_snapshots"]["available"])
        self.assertFalse((reality_dir / "unified_health.db").exists())
        self.assertFalse((runtime_root / "huawei_health").exists())

        h_body, h_status = await gw.call(gw.mobile_health)
        self.assertEqual(h_status, 200)
        self.assertTrue(h_body["data"]["features"]["health_snapshot"])

        p_body, p_status = await gw.call(
            gw.mobile_pair,
            token=gw._mobile_pairing_token(),
            payload={"device_id": "ios-h1", "device_name": "iPhone"},
        )
        self.assertEqual(p_status, 200)
        session_token = p_body["data"]["session_token"]

        now_ts = int(datetime.now(timezone.utc).timestamp())
        today_str = datetime.now(timezone.utc).date().isoformat()

        u_body, u_status = await gw.call(gw.mobile_health_snapshot, payload={})
        self.assertEqual(u_status, 401)
        self.assertFalse(u_body["ok"])

        payload = {
            "schema_version": 1,
            "request_id": "req-001",
            "source": "healthkit",
            "timezone": "UTC",
            "captured_at": now_ts - 30,
            "device": {"platform": "ios", "name": "iPhone"},
            "days": [{"date": today_str, "steps": 7777, "resting_hr": 59}],
        }
        b1, s1 = await gw.call(gw.mobile_health_snapshot, token=session_token, payload=payload)
        self.assertEqual(s1, 200)
        self.assertTrue(b1["data"]["accepted"])
        self.assertEqual(b1["data"]["days_written"], 1)
        self.assertFalse(b1["data"]["deduplicated"])

        b2, s2 = await gw.call(gw.mobile_health_snapshot, token=session_token, payload=payload)
        self.assertEqual(s2, 200)
        self.assertTrue(b2["data"]["deduplicated"])

        stale_payload = dict(payload, captured_at=now_ts - 600)
        b3, s3 = await gw.call(gw.mobile_health_snapshot, token=session_token, payload=stale_payload)
        self.assertEqual(s3, 200)
        self.assertFalse(b3["data"]["accepted"])
        self.assertEqual(b3["data"]["days_rejected"][0]["reason"], "stale_captured_at")

        mi_payload = {
            "schema_version": 1,
            "source": "mi_fitness",
            "timezone": "UTC",
            "captured_at": now_ts - 5,
            "days": [{"date": today_str, "steps": 8123, "sleep": {"asleep_min": 420}}],
        }
        b4, s4 = await gw.call(gw.mobile_health_snapshot, token=session_token, payload=mi_payload)
        self.assertEqual(s4, 200)
        self.assertTrue(b4["data"]["accepted"])

        dashboard = await HuaweiHealthWebAPI.read_cached_status(controller, bypass_cache=True)
        summary = dashboard["mobile_snapshots"]
        self.assertFalse(dashboard["bound"])
        self.assertTrue(summary["available"])
        self.assertEqual(summary["total_days"], 1)
        self.assertEqual(summary["latest_source"], "mi_fitness")
        self.assertEqual(summary["latest_date"], today_str)
        self.assertEqual(
            [(item["source"], item["days"]) for item in summary["sources"]],
            [("mi_fitness", 1), ("healthkit", 1)],
        )
        self.assertFalse((runtime_root / "huawei_health").exists())

        ctx_snap = gw.mobile_context("200")
        self.assertGreaterEqual(len(ctx_snap["health_daily"]), 2)
        proj = project_daily_health_context(ctx_snap["health_daily"], observed_at=datetime.now(timezone.utc))
        self.assertIsNotNone(proj)
        self.assertEqual(proj["source"], "unified_health:mi_fitness")
        self.assertIn("8123", proj["summary"])

        group_ctx = NS(scope=NS(kind=ScopeKind.GROUP))
        self.assertIsNone(health_perception_snapshot(NS(), group_ctx, datetime.now(timezone.utc)))


if __name__ == "__main__":
    unittest.main()
