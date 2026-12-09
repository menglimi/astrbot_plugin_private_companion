"""Regression tests for PC #730 End-to-End Dry-Run Request Assembly Inspector."""

from __future__ import annotations

from datetime import datetime, timezone
from types import SimpleNamespace as NS
import unittest

from companion_v2.conversation.request_assembly_inspector import (
    SCENARIOS,
    VALID_SLOTS,
    inspect_request_assembly,
)
from companion_v2.foundation.refs import ScopeKind


class RequestAssemblyInspectorTests(unittest.TestCase):
    def test_all_five_scenarios_dry_run_schema_latency_and_zero_side_effects(self):
        self.assertEqual(
            SCENARIOS,
            ("private", "group", "proactive_single", "proactive_staged", "state_maintenance"),
        )
        now = datetime(2026, 12, 7, 11, 30, 0, tzinfo=timezone.utc)
        writes = []
        llm_calls = []

        fake_runtime = NS(
            transaction=lambda: (_ for _ in ()).throw(AssertionError("Inspector must perform 0 SQLite writes")),
        )
        fake_gateway = NS(
            generate=lambda *_a, **_kw: llm_calls.append(1),
        )
        fake_app = NS(
            runtime=fake_runtime,
            gateway=fake_gateway,
            role_state=NS(records=NS(get=lambda _c, _k: {"summary": "温柔耐心的日常伙伴。"})),
        )
        fake_ctx = NS(
            key="win-inspect-1",
            scope=NS(kind=ScopeKind.PRIVATE, platform="qq", native_scope_id="u1"),
        )

        for scenario in SCENARIOS:
            with self.subTest(scenario=scenario):
                result = inspect_request_assembly(fake_app, fake_ctx, scenario=scenario, now=now)
                self.assertEqual(result["scenario"], scenario)
                self.assertTrue(result["dry_run"])
                self.assertEqual(result["llm_calls"], 0)
                self.assertEqual(result["sqlite_writes"], 0)
                self.assertLessEqual(result["elapsed_ms"], 100.0, f"{scenario} exceeded 100ms budget")
                self.assertGreater(result["total_chars"], 0)
                self.assertGreater(result["total_est_tokens"], 0)

                segments = result["segments"]
                self.assertGreaterEqual(len(segments), 3)
                slots_seen = set()
                for seg in segments:
                    self.assertIn(seg["slot"], VALID_SLOTS)
                    slots_seen.add(seg["slot"])
                    self.assertTrue(seg["source_module"])
                    self.assertIn("editable_key", seg)
                    self.assertTrue(seg["trigger_reason"])
                    self.assertIsInstance(seg["chars"], int)
                    self.assertIsInstance(seg["est_tokens"], int)
                    self.assertGreaterEqual(seg["pct"], 0.0)
                    self.assertLessEqual(seg["pct"], 100.0)
                # Every scenario must populate all three slots (system, context_block, round_guidance).
                self.assertEqual(slots_seen, VALID_SLOTS)
                pct_sum = sum(seg["pct"] for seg in segments)
                self.assertAlmostEqual(pct_sum, 100.0, delta=0.5)

        self.assertEqual(writes, [])
        self.assertEqual(llm_calls, [])

    def test_invalid_scenario_raises_value_error(self):
        with self.assertRaises(ValueError):
            inspect_request_assembly(None, None, scenario="invalid_mode")


if __name__ == "__main__":
    unittest.main()
