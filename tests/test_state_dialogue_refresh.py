"""Tests for debounced dialogue/proactive-driven role_state dirty-marking and fast refresh."""

import asyncio
from datetime import timedelta
import json
import unittest

from companion_v2.execution.models import encode, stamp
from companion_v2.role_work.state.maintenance import (
    DIALOGUE_REFRESH_DEBOUNCE_SECONDS,
    DIALOGUE_STALE_FALLBACK_MINUTES,
)
from companion_v2.role_work.state.ownership import role_schedule_key
from tests.test_management_access import NOW
from tests.test_role_state import StateFixture, state_data
from tests.test_role_tool_loop import answered


class DialogueStateRefreshTests(StateFixture, unittest.IsolatedAsyncioTestCase):
    async def _ready(self):
        host, app, context, manager = self.setup_state()
        self.configure(manager, enabled=True)
        app.state_maintenance.bind(context, "原角色人格提示")
        with self.runtime.transaction() as connection:
            connection.execute(
                "UPDATE role_state_schedules SET next_at = ?",
                (stamp(NOW + timedelta(minutes=30)),),
            )
        await self.start(host)
        return host, app, context, manager

    async def test_transition_dialogue_marks_stale_pulls_next_at_and_bypasses_idle_skip(self):
        _, app, context, _ = await self._ready()
        schedule_key = role_schedule_key(context)

        async def _model(env):
            if env.original.output_format == "role_state":
                return answered(encode(state_data(busy="准备下楼喝粥", energy=78)))
            return answered("好的。")

        self.model_behavior = _model

        def state_calls():
            return sum(1 for item in self.called if item.original.output_format == "role_state")

        # 1. Seed initial state & idle fingerprint.
        first = await app.state_maintenance.run(context, "原角色人格提示", "seed-refresh")
        self.assertEqual(first["state"], "succeeded", first)
        self.assertEqual(state_calls(), 1)

        with self.runtime.transaction() as connection:
            connection.execute(
                "UPDATE role_state_schedules SET next_at = ? WHERE context_key = ?",
                (stamp(self.clock.now() + timedelta(minutes=30)), schedule_key),
            )

        # 2. Casual short chat 2 minutes after refresh does NOT trigger early churn.
        self.clock.advance(timedelta(minutes=2))
        self.assertFalse(app.state_maintenance.mark_dialogue_stale(context, text="嗯嗯好呀", source="dialogue"))
        row = self.runtime.read_one("SELECT next_at FROM role_state_schedules WHERE context_key = ?", (schedule_key,))
        self.assertGreater(row["next_at"], stamp(self.clock.now() + timedelta(minutes=20)))

        # 3. Life-stage transition dialogue marks stale_by_dialogue and pulls next_at to now + 60s.
        marked = app.state_maintenance.mark_dialogue_stale(context, text="刚吃完早饭回来晒被子", source="dialogue")
        self.assertTrue(marked)
        expected_due = stamp(self.clock.now() + timedelta(seconds=DIALOGUE_REFRESH_DEBOUNCE_SECONDS))
        row = self.runtime.read_one("SELECT next_at FROM role_state_schedules WHERE context_key = ?", (schedule_key,))
        self.assertEqual(row["next_at"], expected_due)
        self.assertIsNotNone(app.state_maintenance._read_dialogue_stale(context))

        # 4. A second transition 10s later does not push next_at backward past the existing debounced due time.
        self.clock.advance(timedelta(seconds=10))
        app.state_maintenance.mark_dialogue_stale(context, text="顺便把衣服晾完了", source="dialogue")
        row = self.runtime.read_one("SELECT next_at FROM role_state_schedules WHERE context_key = ?", (schedule_key,))
        self.assertEqual(row["next_at"], expected_due)

        # 5. Once debounce elapses, advance() bypasses idle_no_change, passes stale_by_dialogue, and clears marker.
        self.clock.advance(timedelta(seconds=DIALOGUE_REFRESH_DEBOUNCE_SECONDS))
        app.state_maintenance.advance()
        await self.until(lambda: state_calls() == 2)
        self.assertEqual(state_calls(), 2)
        envelope = self.called[-1].original
        basis = json.loads(next(m.payload for m in envelope.context.materials if m.purpose == "maintenance_basis"))
        self.assertEqual(basis.get("dialogue_refresh_reason"), "stale_by_dialogue")
        await self.until(lambda: app.state_maintenance._read_dialogue_stale(context) is None)

    async def test_fallback_elapsed_dialogue_marks_stale_and_idle_skip_logs_structured_info(self):
        _, app, context, _ = await self._ready()
        schedule_key = role_schedule_key(context)
        self.model_behavior = lambda env: asyncio.sleep(0, result=answered(encode(state_data(energy=75))))

        first = await app.state_maintenance.run(context, "原角色人格提示", "seed-fallback")
        self.assertEqual(first["state"], "succeeded", first)

        # Unchanged idle skip logs structured info instead of failing silently.
        self.clock.advance(timedelta(minutes=5))
        with self.runtime.transaction() as connection:
            connection.execute(
                "UPDATE role_state_schedules SET next_at = ? WHERE context_key = ?",
                (stamp(self.clock.now()), schedule_key),
            )
        with self.assertLogs("companion_v2.role_work.state.maintenance", level="INFO") as logs:
            app.state_maintenance.advance()
        self.assertTrue(any("reason=idle_no_change" in line for line in logs.output))

        # After >= DIALOGUE_STALE_FALLBACK_MINUTES (15m), even non-keyword dialogue triggers debounced refresh.
        self.clock.advance(timedelta(minutes=DIALOGUE_STALE_FALLBACK_MINUTES))
        with self.runtime.transaction() as connection:
            connection.execute(
                "UPDATE role_state_schedules SET next_at = ? WHERE context_key = ?",
                (stamp(self.clock.now() + timedelta(minutes=25)), schedule_key),
            )
        self.assertTrue(app.state_maintenance.mark_dialogue_stale(context, text="今天聊得挺开心的", source="dialogue"))
        row = self.runtime.read_one("SELECT next_at FROM role_state_schedules WHERE context_key = ?", (schedule_key,))
        self.assertEqual(row["next_at"], stamp(self.clock.now() + timedelta(seconds=DIALOGUE_REFRESH_DEBOUNCE_SECONDS)))

    async def test_active_sleep_and_earlier_manual_queue_are_respected(self):
        _, app, context, _ = await self._ready()
        schedule_key = role_schedule_key(context)
        self.grant(context.actor, context.scope, "role.life.run")
        self.grant(context.actor, context.scope, "role.life.read")

        # Already-due schedule (e.g. manual refresh) must NEVER be pushed backward to now + 60s.
        immediate = stamp(self.clock.now() - timedelta(seconds=5))
        with self.runtime.transaction() as connection:
            connection.execute(
                "UPDATE role_state_schedules SET next_at = ? WHERE context_key = ?",
                (immediate, schedule_key),
            )
        self.assertTrue(app.state_maintenance.mark_dialogue_stale(context, text="刚起床喝水", source="dialogue"))
        row = self.runtime.read_one("SELECT next_at FROM role_state_schedules WHERE context_key = ?", (schedule_key,))
        self.assertEqual(row["next_at"], immediate)

        # Active sleep execution must not be interrupted by dialogue stale marking.
        routine = app.life_runtime.bind(context, "原角色人格提示")
        routine.start_sleep("sleep-no-interrupt", 30)
        self.assertFalse(app.state_maintenance.mark_dialogue_stale(context, text="刚起床喝水", source="dialogue"))

    async def test_proactive_transition_marks_stale_while_casual_proactive_does_not(self):
        _, app, context, _ = await self._ready()
        schedule_key = role_schedule_key(context)
        self.model_behavior = lambda env: asyncio.sleep(0, result=answered(encode(state_data(energy=80))))
        first = await app.state_maintenance.run(context, "原角色人格提示", "seed-proactive")
        self.assertEqual(first["state"], "succeeded", first)
        with self.runtime.transaction() as connection:
            connection.execute(
                "UPDATE role_state_schedules SET next_at = ? WHERE context_key = ?",
                (stamp(self.clock.now() + timedelta(minutes=30)), schedule_key),
            )
        # Casual proactive text without a life-stage transition does not force early refresh.
        self.assertFalse(app.state_maintenance.mark_dialogue_stale(context, text="外面风好舒服呀", source="proactive"))
        # Proactive text expressing an activity transition triggers a debounced refresh.
        self.assertTrue(app.state_maintenance.mark_dialogue_stale(context, text="刚晾完衣服回屋喝水", source="proactive"))
        marker = app.state_maintenance._read_dialogue_stale(context)
        self.assertEqual((marker["source"], marker["transition"]), ("proactive", True))


if __name__ == "__main__":
    unittest.main()
