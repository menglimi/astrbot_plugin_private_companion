"""后台状态与表达学习柔韧校验、预约退避与前台让位日志级别回归测试。"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
import json
import logging
import unittest

from companion_v2.execution.models import (
    Lane,
    ProviderBinding,
    SideEffect,
    TaskDefinition,
    TaskError,
    TaskRegistration,
    TaskSpec,
    encode,
    stamp,
)
from companion_v2.execution.runner import ExactTaskRunner
from companion_v2.expression import learning, style_service
from companion_v2.foundation.outcome import Outcome
from companion_v2.role_work.state import review_appointment
from companion_v2.role_work.state.maintenance import StateMaintenance
from companion_v2.role_work.state.ownership import role_schedule_key
from companion_v2.role_work.state.service import validate_state
from tests.test_management_access import NOW
from tests.test_role_state import StateFixture, state_data
from tests.test_role_tool_loop import answered


class LenientStateCoercionTests(StateFixture, unittest.IsolatedAsyncioTestCase):
    def test_coerce_state_candidate_handles_presence_extra_keys_energy_and_conditions(self):
        candidate = state_data(
            energy="74.6%",
            presence="在客厅听音乐，稍微休息一会儿",
            online_mode="idle",
            conditions=[
                {"kind": "health", "text": "有点困", "extra": "ignored"},
                {"kind": "unknown_kind", "text": "刚刚练完琴", "expires_at": "2026-12-16T12:00:00"},
                {"kind": "mood", "text": "   "},  # malformed blank -> dropped
                "not-a-dict",  # malformed non-dict -> dropped
            ],
            extra_reasoning="model added helpful note",
            confidence_score=0.95,
        )
        with self.assertLogs("companion_v2.role_work.state.maintenance", "DEBUG") as logs:
            StateMaintenance._coerce_state_candidate(candidate, at=NOW)
        self.assertNotIn("extra_reasoning", candidate)
        self.assertNotIn("confidence_score", candidate)
        self.assertEqual(candidate["energy"], 75)
        self.assertLessEqual(len(candidate["presence"]), 8)
        self.assertEqual(candidate["presence"], "在客厅听音乐")
        self.assertEqual(candidate["online_mode"], "away")
        self.assertEqual(len(candidate["conditions"]), 2)
        self.assertIsNone(candidate["conditions"][0]["expires_at"])
        self.assertEqual(candidate["conditions"][0]["kind"], "health")
        self.assertEqual(candidate["conditions"][1]["kind"], "other")
        self.assertTrue(candidate["conditions"][1]["expires_at"].endswith("+00:00"))
        self.assertTrue(any("忽略未知附加键" in msg for msg in logs.output))
        validated = validate_state(candidate, NOW)
        self.assertEqual(validated["energy"], 75)
        self.assertEqual(validated["presence"], "在客厅听音乐")

    def test_coerce_state_candidate_clamps_energy_and_bounds_plain_9_char_presence(self):
        for raw_energy, expected in ((65.4, 65), (65.6, 66), (120.8, 100), (-5.0, 0), ("88", 88), ("-10", 0), ("150", 100)):
            with self.subTest(raw_energy=raw_energy):
                payload = state_data(energy=raw_energy, presence="正在安静地练琴呀～")
                StateMaintenance._coerce_state_candidate(payload, at=NOW)
                self.assertEqual(payload["energy"], expected)
                self.assertEqual(len(payload["presence"]), 8)
                self.assertEqual(payload["presence"], "正在安静地练琴呀")
                validate_state(payload, NOW)

    def test_coerce_state_candidate_backfills_from_previous_but_rejects_missing_core_without_previous(self):
        previous = state_data(energy=70, presence="看书中")
        partial = {"energy": 68.2, "presence": "刚泡好热茶准备休息一下"}
        StateMaintenance._coerce_state_candidate(partial, previous_values=previous, at=NOW)
        validated = validate_state(partial, NOW)
        self.assertEqual(validated["energy"], 68)
        self.assertLessEqual(len(validated["presence"]), 8)
        self.assertEqual(validated["hunger"], previous["hunger"])

        # Without previous fallback, missing required core fields must still fail validate_state.
        bare = {"energy": 68.2, "presence": "看书中"}
        StateMaintenance._coerce_state_candidate(bare, previous_values=None, at=NOW)
        with self.assertRaises(TaskError) as raised:
            validate_state(bare, NOW)
        self.assertEqual(raised.exception.code, "role_state_contract")

    async def test_maintenance_round_commits_coerced_payload_smoothly_in_one_call(self):
        host, app, context, manager = self.setup_state()
        self.configure(manager, enabled=True, mood_enabled=False, cycle_enabled=False)
        app.state_maintenance.bind(context, "原角色人格提示")
        with self.runtime.transaction() as connection:
            connection.execute("UPDATE role_state_schedules SET next_at = ?", ((NOW + timedelta(days=1)).isoformat(),))
        await self.start(host)

        raw_payload = state_data(
            energy="78.4",
            presence="正在窗边安静地看书",
            conditions=[
                {"kind": "busy", "text": "在看乐谱"},
                {"kind": "health", "text": ""},
            ],
            bonus_field="model extra commentary",
        )
        self.model_behavior = lambda _env: asyncio.sleep(0, result=answered(json.dumps(raw_payload, ensure_ascii=False)))

        result = await app.state_maintenance.run(context, "原角色人格提示", "req-lenient-1")
        self.assertEqual(result["state"], "succeeded", result)
        # Single model call — zero wasted validation retries!
        self.assertEqual(len(self.called), 1)
        projected = app.role_state.read(context)
        self.assertEqual(projected["values"]["energy"], 78)
        self.assertEqual(projected["values"]["presence"], "正在窗边安静地看")
        self.assertEqual(len(projected["values"]["conditions"]), 1)
        self.assertIsNone(projected["values"]["conditions"][0]["expires_at"])


class ExpressionLearningLenientNormalizationTests(unittest.TestCase):
    def _signal(self, **overrides):
        base = {
            "dimension": "diction",
            "observation": "喜欢用轻快的语气词收尾",
            "proposal": "轻松聊天时自然带一点短促语气词",
            "confidence": 0.82,
            "applicability": {
                "channels": ["private"],
                "relationship_stages": ["familiar"],
                "emotion_gates": ["normal"],
                "intent": "casual",
                "keywords": ["闲聊"],
            },
            "expression": {
                "kind": "style",
                "situation": "轻松搭话时",
                "pattern": "那倒也是啦",
                "avoid": "对方难过时",
            },
            "evidence_handles": ["sample:1"],
        }
        base.update(overrides)
        return base

    def test_live_learning_normalizes_aliases_and_unknown_enums_safely(self):
        payload = {
            "summary": "别名和拼写差异批次",
            "signals": [
                self._signal(
                    dimension="tone",
                    applicability={
                        "channels": ["Private"],
                        "relationship_stages": ["friend", "亲密"],
                        "emotion_gates": ["calm", "开心"],
                        "intent": "casual",
                        "keywords": ["闲聊"],
                    },
                ),
                self._signal(
                    dimension="vibe_check",
                    observation="完全未知的维度和情绪门控回落默认值",
                    applicability={
                        "channels": ["private"],
                        "relationship_stages": ["coworker_unknown"],
                        "emotion_gates": ["melancholic_unknown"],
                        "intent": "casual",
                        "keywords": [],
                    },
                    expression={
                        "kind": "STYLE",
                        "situation": "日常闲聊时",
                        "pattern": "嗯哼，算你说的对",
                        "avoid": None,
                        "extra_expr_note": "ignored",
                    },
                    evidence_handles=[" sample:1 "],
                ),
            ],
        }
        parsed = style_service.parse_output(
            json.dumps(payload, ensure_ascii=False),
            allowed_evidence={"sample:1"},
            default_channels=("private",),
            limit=4,
        )
        self.assertEqual(len(parsed.signals), 2)
        self.assertEqual(parsed.rejected_signals, ())

        first = parsed.signals[0]
        self.assertEqual(first.dimension, "directness")
        self.assertEqual(first.applicability["relationship_stages"], ["familiar", "close"])
        self.assertEqual(first.applicability["emotion_gates"], ["normal", "positive"])

        second = parsed.signals[1]
        self.assertEqual(second.dimension, "other")
        self.assertEqual(second.applicability["relationship_stages"], ["any"])
        self.assertEqual(second.applicability["emotion_gates"], ["any"])
        self.assertEqual(second.expression["kind"], "style")
        self.assertEqual(second.expression["avoid"], "")
        self.assertEqual(second.evidence_handles, ("sample:1",))

    def test_strict_learning_still_rejects_unknown_enums(self):
        with self.assertRaises(learning.ExpressionOutputParseError):
            learning.normalize_applicability({"channels": ["private"], "emotion_gates": ["calm"]}, tolerate_minor=False)
        with self.assertRaises(learning.ExpressionOutputParseError):
            learning.parse_output(
                {"summary": "严格模式", "signals": [self._signal(dimension="tone")]},
                allowed_evidence={"sample:1"},
                tolerate_invalid_signals=False,
            )


class ReviewAppointmentBackoffAndAutoSettleTests(StateFixture, unittest.IsolatedAsyncioTestCase):
    async def test_exponential_backoff_5m_15m_45m_120m_on_transient_failures(self):
        host, app, context, manager = self.setup_state()
        self.configure(manager, enabled=True, mood_enabled=False, cycle_enabled=False)
        app.state_maintenance.bind(context, "原角色人格提示")
        await self.start(host)

        service = app.state_maintenance
        schedule_key = role_schedule_key(context)
        service.review_command(context, action="set", after_minutes=10)
        self.clock.advance(timedelta(minutes=10))
        review = service.review_status(context)
        rev = review["revision"]

        expected_delays = (5, 15, 45, 120, 120)
        for idx, expected_minutes in enumerate(expected_delays, start=1):
            now = self.clock.now()
            with self.runtime.transaction() as conn:
                res = review_appointment.record_failure(
                    self.runtime, conn, schedule_key, rev, code="model_timeout", at=now,
                )
            self.assertEqual(res["action"], "backoff")
            self.assertEqual(res["delay_minutes"], expected_minutes)
            self.assertEqual(res["failures"], idx)
            current = service.review_status(context)
            self.assertIsNotNone(current["due_at"])
            self.assertEqual(current["retry_at"], stamp(now + timedelta(minutes=expected_minutes)))
            # Advance to 1 second before retry_at -> still NOT due
            self.assertFalse(review_appointment.is_due(current, now + timedelta(minutes=expected_minutes) - timedelta(seconds=1), include_retry=True))
            # Advance to exact retry_at -> due again
            self.clock.advance(timedelta(minutes=expected_minutes))
            self.assertTrue(review_appointment.is_due(current, self.clock.now(), include_retry=True))

    async def test_three_consecutive_same_contract_failures_auto_settle_review_appointment(self):
        host, app, context, manager = self.setup_state()
        self.configure(manager, enabled=True, mood_enabled=False, cycle_enabled=False)
        app.state_maintenance.bind(context, "原角色人格提示")
        with self.runtime.transaction() as connection:
            connection.execute("UPDATE role_state_schedules SET next_at = ?", ((NOW + timedelta(days=1)).isoformat(),))
        await self.start(host)

        service = app.state_maintenance
        service.review_command(context, action="set", after_minutes=10)
        self.clock.advance(timedelta(minutes=10))

        # Return a completely empty object (missing all required fields, no previous state) -> role_state_contract
        self.model_behavior = lambda _env: asyncio.sleep(0, result=answered("{}"))

        def _advance_and_get_worker():
            service.advance()
            if context.key not in service.workers:
                service.advance()
            return service.workers[context.key]

        # Failure 1 -> 5m backoff
        res1 = await _advance_and_get_worker()
        self.assertEqual(res1["state"], "failed")
        self.assertEqual(res1["code"], "role_state_contract")
        service._reap_completed_workers()
        after1 = service.review_status(context)
        self.assertIsNotNone(after1["due_at"])
        self.assertEqual(after1["retry_at"], stamp(self.clock.now() + timedelta(minutes=5)))
        self.assertEqual(after1["same_code_failures"], 1)

        # Advance 5m -> Failure 2 -> 15m backoff
        self.clock.advance(timedelta(minutes=5))
        res2 = await _advance_and_get_worker()
        self.assertEqual(res2["code"], "role_state_contract")
        service._reap_completed_workers()
        after2 = service.review_status(context)
        self.assertIsNotNone(after2["due_at"])
        self.assertEqual(after2["retry_at"], stamp(self.clock.now() + timedelta(minutes=15)))
        self.assertEqual(after2["same_code_failures"], 2)

        # Advance 15m -> Failure 3 -> AUTO-SETTLED (due_at=None, back to regular periodic cycle)
        self.clock.advance(timedelta(minutes=15))
        res3 = await _advance_and_get_worker()
        self.assertEqual(res3["code"], "role_state_contract")
        with self.assertLogs("companion_v2.role_work.state.maintenance", "WARNING") as logs:
            service._reap_completed_workers()
        after3 = service.review_status(context)
        self.assertIsNone(after3["due_at"])
        self.assertIsNone(after3["retry_at"])
        self.assertGreater(after3["revision"], after2["revision"])
        self.assertTrue(any("自动结案" in msg for msg in logs.output))

    async def test_foreground_active_does_not_trip_auto_settle_and_logs_info_not_error(self):
        host, app, context, manager = self.setup_state()
        self.configure(manager, enabled=True, mood_enabled=False, cycle_enabled=False)
        await self.start(host)

        service = app.state_maintenance
        schedule_key = role_schedule_key(context)
        service.review_command(context, action="set", after_minutes=10)
        self.clock.advance(timedelta(minutes=10))
        rev = service.review_status(context)["revision"]

        for _ in range(4):
            with self.runtime.transaction() as conn:
                out = review_appointment.record_failure(
                    self.runtime, conn, schedule_key, rev, code="state_foreground_active", at=self.clock.now(),
                )
            self.assertEqual(out["action"], "deferred")
        self.assertIsNotNone(service.review_status(context)["due_at"])

        # Verify ExactTaskRunner logs state_foreground_active at INFO, NEVER at ERROR.
        service.bind(context, "原角色人格提示")
        with self.runtime.transaction() as connection:
            connection.execute("UPDATE role_state_schedules SET next_at = ?", ((NOW + timedelta(days=1)).isoformat(),))
        busy_flag = {"active": False}
        orig_busy = service.foreground_busy

        def _fake_busy(_ctx):
            return busy_flag["active"]

        async def _trigger_busy_during_call(_env):
            busy_flag["active"] = True
            return answered(encode(state_data()))

        service.foreground_busy = _fake_busy
        self.model_behavior = _trigger_busy_during_call

        records: list[logging.LogRecord] = []

        class _Capture(logging.Handler):
            def emit(self, record):
                records.append(record)

        runner_logger = logging.getLogger("companion_v2.execution.runner")
        orig_level = runner_logger.level
        runner_logger.setLevel(logging.INFO)
        handler = _Capture()
        runner_logger.addHandler(handler)
        try:
            outcome = await service.run(context, "原角色人格提示", "req-fg-defer-1")
        finally:
            runner_logger.removeHandler(handler)
            runner_logger.setLevel(orig_level)
            service.foreground_busy = orig_busy

        self.assertEqual(outcome["code"], "state_foreground_active")
        error_records = [r for r in records if r.levelno >= logging.ERROR]
        info_records = [r for r in records if r.levelno == logging.INFO and "state_foreground_active" in r.getMessage()]
        self.assertEqual(error_records, [], f"state_foreground_active must not log ERROR: {[r.getMessage() for r in error_records]}")
        self.assertTrue(info_records, "expected INFO deferral log for state_foreground_active")


if __name__ == "__main__":
    unittest.main()
