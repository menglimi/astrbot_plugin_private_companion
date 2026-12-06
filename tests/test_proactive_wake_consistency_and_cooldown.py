"""Regression tests for proactive cross-trigger serialization/cooldown and cross-timezone sleep-wake consistency."""

from __future__ import annotations

import ast
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch
from zoneinfo import ZoneInfo

from companion_v2.agenda.models import Schedule
from companion_v2.delivery.service import DeliveryRequest
from companion_v2.execution.models import TaskError, digest, encode, stamp
from companion_v2.proactive.events import ActivityContactEvents
from companion_v2.proactive.greetings import GreetingContactEvents
from companion_v2.proactive.meal_events import MealContactEvents
from companion_v2.proactive.persona_judge import CROSS_TIMEZONE_JUDGE_INSTRUCTION, DRAFT_PURPOSE, judge_request
from companion_v2.proactive.prompts import CROSS_TIMEZONE_INSTRUCTION, local_time_fields, request_for
from companion_v2.proactive.service import GROUP as CONTACT_GROUP, is_cooldown_exempt_origin
from companion_v2.proactive.wake_events import WakeContactEvents
from companion_v2.role_work.life.configuration import (
    GROUP as LIFE_GROUP,
    LifeConfigurationOwner,
    configuration_fields as life_fields,
    target_for as life_target_for,
)
from companion_v2.role_work.life.management import RoleLifeManagement
from companion_v2.role_work.life.rest_gate import read_settings as read_rest_gate_settings
from companion_v2.role_work.life.timezone_policy import (
    RoleTimezonePolicy,
    is_night_sleep_consistent_with_schedule,
    resolve_role_timezone_policy,
    sleep_receipt_plausible_for_wake,
)
from companion_v2.role_work.models import RoleActivity, RoleActivityState as State, RoleSleepReceipt
from companion_v2.role_work.state.management import StateManagement
from companion_v2.role_work.work_models import RoleWorkSpec
from tests.contact_schedule_support import ContactScheduleFixture
from tests.multi_host_support import multi_config
from tests.multi_life_support import MultiLifeFixture
from tests.test_proactive_appointments_and_judge import AppointmentFixture, JudgeFixture
from tests.test_proactive_morning_chain import FakePreferences, FakeRuntime, values as morning_values
from tests.test_role_tool_loop import answered


class ProactiveCrossTriggerSerializationAndCooldownTests(JudgeFixture, unittest.IsolatedAsyncioTestCase):
    def _configure_life_sleep_completed(self, app, origin, *, identifier="sleep-completed-1"):
        now = self.clock.now()
        activity = app.role_life.add_activity(
            RoleActivity(
                identifier,
                origin.role_binding.role.subject_id,
                origin.scope,
                now - timedelta(minutes=2),
                State.ACTIVE,
                work=RoleWorkSpec("sleep", origin.key, identifier, due_at=now),
            )
        )
        return app.role_life.transition_activity(
            identifier,
            owner=activity.owner,
            expected_revision=activity.revision,
            state=State.COMPLETED,
            operation_id="wake-" + identifier,
            observed_at=now,
        )

    async def test_inflight_judge_pending_blocks_second_proactive_trigger_and_direct_admission(self):
        # Reproduce the exact race: greeting composes and enters judge_pending;
        # 26s later a completed sleep activity becomes eligible while judge is still running.
        self.clock.set(datetime(2026, 12, 2, 0, 39, 0, tzinfo=timezone.utc))  # 08:39 Asia/Shanghai
        host, batch = await self.scheduled(automatic=False)
        app = host.application
        origin = self.context(app, batch)
        self.settings(
            app,
            {
                "automatic_enabled": True,
                "enable_daily_greetings": True,
                "greeting_morning_window": "07:45-10:20",
                "greeting_idle_minutes": 0,
                "enable_llm_proactive_persona_judge": True,
                "interval_seconds": 600,
                "idle_seconds": 60,
                "dedup_enabled": False,
                "chat.enabled": False,
                "affection.enabled": False,
                "care.enabled": False,
                "play.enabled": False,
                "repair.enabled": False,
                "invitation.enabled": False,
                "greeting.enabled": True,
                "life.enabled": True,
            },
        ).unwrap()

        # Advance 73s to 08:40:13 Asia/Shanghai; greeting_events selects morning_greeting.
        self.clock.advance(timedelta(seconds=73))
        row = app.contact_schedule.latest_conversation(origin)
        plan1 = app.contact_schedule._plan(row, self.clock.now())
        self.assertIsNotNone(plan1)
        self.assertIn("greeting_event", plan1[4])

        # Run only compose (which seals contact-1 in decision=judge_pending).
        async def compose_greeting(_env):
            return answered(
                json.dumps({"decision": "send", "text": "早啊，我这边差不多也该去睡了。"}, ensure_ascii=False)
            )

        self.model_behavior = compose_greeting
        outcome1 = await app.contact_schedule._run(plan1)
        self.assertTrue(outcome1.is_success, outcome1.failure)
        records = self.records(app)
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["decision"], "judge_pending")

        # 26s later, sleep activity finishes while contact-1 is STILL judge_pending!
        self.clock.advance(timedelta(seconds=26))
        self._configure_life_sleep_completed(app, origin)

        # Scheduler must block the second trigger because contact-1 is still in flight.
        self.assertIsNotNone(app.proactive.has_inflight_contact(origin, self.clock.now()))
        plan2 = app.contact_schedule._plan(row, self.clock.now())
        self.assertIsNone(plan2)
        diag = app.contact_schedule.diagnostic_for(origin, at=self.clock.now())
        self.assertEqual(diag["evaluation"]["reason_code"], "proactive_contact_in_flight")

        # Even direct automatic contact admission must atomically reject the concurrent trigger.
        candidate, _ = app.contact_schedule.events.select(origin, self.preferences(app), self.clock.now())
        self.assertIsNotNone(candidate)
        opp2, intents2, marker2 = candidate
        direct = await app.proactive.contact(
            origin,
            opp2,
            intents2,
            role_instruction="原角色人格提示",
            selection_seed="race-test",
            automatic_origin={**plan1[4], "activity_event": marker2},
        )
        self.assertFalse(direct.is_success)
        self.assertEqual(direct.failure.code, "contact_in_flight")

    async def test_delivered_greeting_enforces_cross_trigger_cooldown_37_seconds_later(self):
        # Reproduce the exact 37-second gap: greeting delivers at 08:42:18,
        # and at 08:42:55 a sleep_completed activity tries to fire.
        self.clock.set(datetime(2026, 12, 2, 0, 41, 0, tzinfo=timezone.utc))  # 08:41 Asia/Shanghai
        host, batch = await self.scheduled(automatic=False)
        app = host.application
        origin = self.context(app, batch)
        self.settings(
            app,
            {
                "automatic_enabled": True,
                "enable_daily_greetings": True,
                "greeting_morning_window": "07:45-10:20",
                "greeting_idle_minutes": 0,
                "enable_llm_proactive_persona_judge": False,
                "interval_seconds": 600,
                "idle_seconds": 60,
                "dedup_enabled": False,
                "chat.enabled": False,
                "affection.enabled": False,
                "care.enabled": False,
                "play.enabled": False,
                "repair.enabled": False,
                "invitation.enabled": False,
                "greeting.enabled": True,
                "life.enabled": True,
            },
        ).unwrap()

        # Deliver greeting at 08:42:18 Asia/Shanghai.
        self.clock.advance(timedelta(seconds=78))
        row = app.contact_schedule.latest_conversation(origin)
        plan1 = app.contact_schedule._plan(row, self.clock.now())
        self.assertIsNotNone(plan1)
        self.assertIn("greeting_event", plan1[4])
        res1 = (await app.contact_schedule._run(plan1)).unwrap()
        await self.delivery_state(app, res1.task.task_id, "delivered")

        # 37 seconds later (08:42:55): completed sleep activity appears.
        self.clock.advance(timedelta(seconds=37))
        self._configure_life_sleep_completed(app, origin, identifier="sleep-37s")

        plan2 = app.contact_schedule._plan(row, self.clock.now())
        self.assertIsNone(plan2)
        diag = app.contact_schedule.diagnostic_for(origin, at=self.clock.now())
        self.assertEqual(diag["evaluation"]["reason_code"], "recent_attempt_cooldown")

        # Once the 600s mutual cooldown elapses, the next trigger can cleanly run.
        self.clock.advance(timedelta(seconds=600))
        plan3 = app.contact_schedule._plan(row, self.clock.now())
        self.assertIsNotNone(plan3)
        self.assertIn("activity_event", plan3[4])

    async def test_judge_drops_second_draft_within_cooldown_without_calling_judge_llm(self):
        # Defense-in-depth: if two drafts somehow both reached judge_pending, once Draft 1
        # delivers, Draft 2's judge drops immediately on recent_contact_cooldown with 0 LLM calls.
        self.clock.set(datetime(2026, 12, 2, 0, 41, 0, tzinfo=timezone.utc))
        host, batch = await self.scheduled(automatic=False)
        app = host.application
        origin = self.context(app, batch)
        self.settings(
            app,
            {
                "automatic_enabled": True,
                "enable_daily_greetings": True,
                "greeting_morning_window": "07:45-10:20",
                "greeting_idle_minutes": 0,
                "enable_llm_proactive_persona_judge": True,
                "interval_seconds": 600,
                "idle_seconds": 60,
                "dedup_enabled": False,
                "chat.enabled": False,
                "greeting.enabled": True,
                "life.enabled": True,
            },
        ).unwrap()

        # 1) Create & deliver Draft 1 (greeting) at 08:42:18.
        self.clock.advance(timedelta(seconds=78))
        row = app.contact_schedule.latest_conversation(origin)
        plan1 = app.contact_schedule._plan(row, self.clock.now())
        res1 = (await app.contact_schedule._run(plan1)).unwrap()
        record1 = await self.judged(app)
        self.assertEqual(record1["decision"], "send")
        await self.delivery_state(app, res1.task.task_id, "delivered")
        judge_calls_before = len(self.judge_calls)

        # 2) Simulate a second draft (activity_event) that entered judge_pending 20s later.
        self.clock.advance(timedelta(seconds=20))
        self._configure_life_sleep_completed(app, origin, identifier="sleep-judge-drop")
        candidate, _ = app.contact_schedule.events.select(origin, self.preferences(app), self.clock.now())
        self.assertIsNotNone(candidate)
        opp2, intents2, marker2 = candidate
        origin2 = {
            **{k: v for k, v in plan1[4].items() if k != "greeting_event"},
            "activity_event": marker2,
        }
        # Bypass admission guard once via patch to test judge-stage defense-in-depth directly.
        with patch.object(app.proactive, "recent_contact_cooldown_blocking", return_value=False):
            outcome2 = await app.proactive.contact(
                origin,
                opp2,
                intents2,
                role_instruction="原角色人格提示",
                selection_seed="judge-defense",
                automatic_origin=origin2,
            )
        self.assertTrue(outcome2.is_success, outcome2.failure)
        draft2 = next(r for r in self.records(app) if r["purpose"] == "life")
        self.assertEqual(draft2["decision"], "judge_pending")

        # 3) Advance 17s (37s total after Draft 1) and run Draft 2's judge task.
        self.clock.advance(timedelta(seconds=17))
        judge_task_id = draft2["judge"]["task_id"]
        judge_outcome = await app.proactive.judge_runner.run(origin, judge_task_id)
        self.assertTrue(judge_outcome.is_success, judge_outcome.failure)
        draft2_after = next(r for r in self.records(app) if r["purpose"] == "life")
        self.assertEqual(draft2_after["decision"], "skip")
        self.assertEqual(draft2_after["skip_reason"], "recent_contact_cooldown")
        self.assertEqual(len(self.judge_calls), judge_calls_before)  # Zero extra judge LLM calls!

    async def test_delivery_text_blocks_second_automatic_contact_at_wire_boundary(self):
        self.clock.set(datetime(2026, 12, 2, 0, 41, 0, tzinfo=timezone.utc))
        host, batch = await self.scheduled(automatic=False)
        app = host.application
        origin = self.context(app, batch)
        self.settings(
            app,
            {
                "automatic_enabled": True,
                "enable_daily_greetings": True,
                "greeting_morning_window": "07:45-10:20",
                "greeting_idle_minutes": 0,
                "enable_llm_proactive_persona_judge": False,
                "interval_seconds": 600,
                "idle_seconds": 60,
                "dedup_enabled": False,
                "chat.enabled": False,
                "greeting.enabled": True,
                "life.enabled": True,
            },
        ).unwrap()

        self.clock.advance(timedelta(seconds=78))
        row = app.contact_schedule.latest_conversation(origin)
        plan1 = app.contact_schedule._plan(row, self.clock.now())
        res1 = (await app.contact_schedule._run(plan1)).unwrap()
        await self.delivery_state(app, res1.task.task_id, "delivered")

        # Create a second draft bypassing admission cooldown to exercise wire-boundary delivery_text().
        self.clock.advance(timedelta(seconds=37))
        self._configure_life_sleep_completed(app, origin, identifier="sleep-wire-guard")
        candidate, _ = app.contact_schedule.events.select(origin, self.preferences(app), self.clock.now())
        opp2, intents2, marker2 = candidate
        origin2 = {
            **{k: v for k, v in plan1[4].items() if k != "greeting_event"},
            "activity_event": marker2,
        }
        # Bypass admission & queue-time cooldown once to exercise wire-boundary delivery_text() directly.
        with patch.object(app.proactive, "recent_contact_cooldown_blocking", return_value=False), \
                patch.object(app.proactive, "other_contact_sent_since", return_value=False):
            res2 = (await app.proactive.contact(
                origin,
                opp2,
                intents2,
                role_instruction="原角色人格提示",
                selection_seed="wire-guard",
                automatic_origin=origin2,
            )).unwrap()
        contact2_row = app.runtime.read_one(
            "SELECT * FROM proactive_contacts WHERE task_id = ?", (res2.task.task_id,)
        )
        self.assertIsNotNone(contact2_row)
        delivery_row = app.runtime.read_one(
            "SELECT request_json FROM background_deliveries WHERE json_extract(request_json, '$.source_ref') = ?",
            (contact2_row["contact_id"],),
        )
        delivery_req = DeliveryRequest.restore(delivery_row["request_json"])
        wire_outcome = app.proactive.delivery_text(delivery_req, self.clock.now())
        self.assertFalse(wire_outcome.is_success)
        self.assertEqual(wire_outcome.failure.code, "contact_recent_cooldown")

    async def test_exempt_appointment_reminder_still_fires_after_greeting_and_judge_sees_fresh_history(self):
        # Verify accepted calendar reminders are NOT starved by a prior greeting cooldown,
        # and when an exempt draft enters judge after another contact delivered, judge sees fresh history!
        self.clock.set(datetime(2026, 12, 2, 0, 41, 0, tzinfo=timezone.utc))
        host, batch = await self.scheduled(automatic=False)
        app = host.application
        origin = self.context(app, batch)
        manager = StateManagement(app, origin)
        before = manager.status(self.core).unwrap()
        manager.command(
            self.core,
            dict(
                action="configure",
                operation_key="enable-cal-reminder",
                edit_token=before["edit_token"],
                role_edit_token=before["role_edit_token"],
                changes={"calendar_enabled": True},
            ),
        ).unwrap()
        self.settings(
            app,
            {
                "automatic_enabled": True,
                "enable_daily_greetings": True,
                "greeting_morning_window": "07:45-10:20",
                "greeting_idle_minutes": 0,
                "enable_llm_proactive_persona_judge": True,
                "proactive_persona_judge_exempt_purposes": "",
                "interval_seconds": 600,
                "idle_seconds": 60,
                "appointment_lead_minutes": 5,
                "appointment_pre_silence_minutes": 0,
                "dedup_enabled": False,
                "chat.enabled": False,
                "greeting.enabled": True,
                "reminder.enabled": True,
            },
        ).unwrap()

        # Deliver greeting at 08:42:18.
        self.clock.advance(timedelta(seconds=78))
        row = app.contact_schedule.latest_conversation(origin)
        plan1 = app.contact_schedule._plan(row, self.clock.now())
        self.assertIn("greeting_event", plan1[4])
        async def compose_greeting(_env):
            return answered(
                json.dumps({"decision": "send", "text": "早啊，今天也要顺顺利利的。"}, ensure_ascii=False)
            )

        self.model_behavior = compose_greeting
        res1 = (await app.contact_schedule._run(plan1)).unwrap()
        await self.judged(app)
        await self.delivery_state(app, res1.task.task_id, "delivered")

        # 40 seconds later, an accepted appointment is due in 2 minutes.
        self.clock.advance(timedelta(seconds=40))
        from tests.test_role_state import calendar_data
        due = self.clock.now() + timedelta(minutes=2)
        cal_data = calendar_data(
            kind="commitment",
            title="晨间线上会议",
            detail="提前确认会议链接",
            schedule=json.loads(encode(Schedule(due, "Asia/Shanghai"))),
        )
        app.calendar.command(
            origin,
            identifier="appt-1",
            action="create",
            expected_revision=0,
            operation_key="create-appt-1",
            data=cal_data,
        )
        app.calendar.command(
            origin,
            identifier="appt-1",
            action="accept",
            expected_revision=1,
            operation_key="accept-appt-1",
            operator=self.core,
        )

        plan2 = app.contact_schedule._plan(row, self.clock.now())
        self.assertIsNotNone(plan2)
        self.assertIn("calendar_event", plan2[4])
        self.assertTrue(is_cooldown_exempt_origin(plan2[4]))

        # Run reminder compose -> clear its stored compose-time history to simulate a
        # stale snapshot captured before Draft 1 delivered -> verify judge refreshes
        # and still sees Draft 1 ("早啊，今天也要顺顺利利的。")!
        async def compose_reminder(_env):
            return answered(
                json.dumps({"decision": "send", "text": "晨间线上会议快开始了，记得核对链接。"}, ensure_ascii=False)
            )

        self.model_behavior = compose_reminder
        res2 = (await app.contact_schedule._run(plan2)).unwrap()
        reminder_row = app.runtime.read_one(
            "SELECT contact_id, record_json FROM proactive_contacts WHERE task_id = ?", (res2.task.task_id,)
        )
        reminder_doc = json.loads(reminder_row["record_json"])
        self.assertEqual(reminder_doc["decision"], "judge_pending")
        if isinstance(reminder_doc.get("history"), dict):
            reminder_doc["history"]["references"] = []
            with app.runtime.transaction() as connection:
                connection.execute(
                    "UPDATE proactive_contacts SET record_json = ? WHERE contact_id = ?",
                    (encode(reminder_doc), reminder_row["contact_id"]),
                )
        judge_outcome = await app.proactive.judge_runner.run(origin, reminder_doc["judge"]["task_id"])
        self.assertTrue(judge_outcome.is_success, judge_outcome.failure)
        last_judge_materials = [
            m.payload for m in self.judge_calls[-1].original.context.materials if m.owner == "delivery.history"
        ]
        self.assertTrue(
            any("早啊，今天也要顺顺利利的。" in payload for payload in last_judge_materials),
            f"judge must see freshly delivered proactive contact, got: {last_judge_materials}",
        )


class SleepTimezoneReconciliationAndPolicyTests(MultiLifeFixture, unittest.IsolatedAsyncioTestCase):
    def shared_role_config(self):
        config = multi_config()
        config["multi_host"]["targets"][1]["bot_id"] = "bot-a"
        config["multi_host"]["personas"] = [
            mapping for mapping in config["multi_host"]["personas"] if mapping["bot_id"] == "bot-a"
        ]
        return config

    async def test_switching_sleep_timezone_reconciles_stale_night_sleep_instead_of_deep_night_wake(self):
        # Reproduce the exact live incident:
        # 1) Role starts daily-sleep-2026-12-02 at 00:25 Asia/Shanghai (16:25 UTC, 17:25 Europe/Berlin).
        # 2) Operator switches timezone_mode="role_city", sleep_timezone="Europe/Berlin".
        # 3) Refresh cancels the stale Asia/Shanghai night sleep cleanly instead of waking at 01:40 Berlin!
        await self.initialize(self.shared_role_config())
        await self.enable(
            sleep_enabled=True,
            timezone_mode="role_city",
            sleep_time="00:30",
            sleep_timezone="Asia/Shanghai",
            sleep_variation_minutes=0,
            sleep_window_minutes=120,
            sleep_minutes=480,
        )
        self.clock.set(datetime(2026, 12, 1, 16, 30, tzinfo=timezone.utc))  # 00:30 Asia/Shanghai
        app = await self.start()
        routine = self.routine()
        context = self.context()
        routine.refresh()
        started = routine.start_sleep("daily-sleep-2026-12-02", 480, sleep_kind="night")
        self.assertEqual(started.state, State.ACTIVE)

        # Operator switches sleep_timezone to Europe/Berlin at 04:35 Shanghai (21:35 Berlin).
        self.clock.set(datetime(2026, 12, 1, 20, 35, tzinfo=timezone.utc))
        await self.command(
            "configure",
            "first",
            "role-a",
            key="switch-tz-berlin",
            changes={"timezone_mode": "role_city", "sleep_timezone": "Europe/Berlin"},
        )
        routine.refresh()

        reconciled = app.role_life.activity(started.activity_id, owner=routine.owner)
        self.assertEqual(reconciled.state, State.CANCELLED)
        self.assertIn("时区或作息策略", reconciled.checkpoint)
        # Reconciled sleep must not linger as active or trigger a bogus wake-up at 01:40 Berlin.
        self.assertEqual(app.role_state.body_clock.active(context, "sleep"), ())
        self.assertIsNone(app.role_state.body_clock.latest(context))
        # Next scheduled bedtime must project to Europe/Berlin 00:30 (23:30 UTC), not Asia/Shanghai.
        self.assertEqual(routine._next_sleep, datetime(2026, 12, 1, 23, 30, tzinfo=timezone.utc))

    async def test_finish_due_cancels_unreconciled_stale_sleep_after_offline_timezone_switch(self):
        # Defense-in-depth: even if finish_due() runs before refresh() after a cold restart,
        # a timezone-mismatched daily-sleep-* is cancelled rather than completed at 01:40 role time.
        await self.initialize(self.shared_role_config())
        await self.enable(
            sleep_enabled=True,
            timezone_mode="role_city",
            sleep_time="00:30",
            sleep_timezone="Asia/Shanghai",
            sleep_variation_minutes=0,
            sleep_window_minutes=120,
            sleep_minutes=480,
        )
        self.clock.set(datetime(2026, 12, 1, 16, 30, tzinfo=timezone.utc))
        app = await self.start()
        routine = self.routine()
        context = self.context()
        routine.refresh()
        started = routine.start_sleep("daily-sleep-2026-12-02", 480, sleep_kind="night")

        # Update config directly without calling routine.refresh(), then jump to 00:40 UTC (01:40 Berlin).
        await self.command(
            "configure",
            "first",
            "role-a",
            key="switch-tz-offline",
            changes={"timezone_mode": "role_city", "sleep_timezone": "Europe/Berlin"},
        )
        self.clock.set(datetime(2026, 12, 2, 0, 40, tzinfo=timezone.utc))
        app.role_state.body_clock.finish_due(context)

        after = app.role_life.activity(started.activity_id, owner=routine.owner)
        self.assertEqual(after.state, State.CANCELLED)
        self.assertFalse(sleep_receipt_plausible_for_wake(app.runtime, context, started))

    async def test_follow_user_vs_role_city_and_legacy_backward_compatibility(self):
        await self.initialize(self.shared_role_config())
        app = await self.start()
        context = self.context()

        # 1) Default (unset timezone_mode, default sleep_timezone): follow_user -> Asia/Shanghai.
        default_policy = resolve_role_timezone_policy(app.runtime, context, user_timezone="Asia/Shanghai")
        self.assertEqual(default_policy.effective_mode, "follow_user")
        self.assertEqual(default_policy.effective_role_timezone, "Asia/Shanghai")
        self.assertFalse(default_policy.is_cross_timezone)

        # 2) Legacy explicit sleep_timezone without setting timezone_mode -> respects role_city!
        await self.enable(sleep_enabled=True, sleep_timezone="Europe/Berlin")
        legacy_policy = resolve_role_timezone_policy(app.runtime, context, user_timezone="Asia/Shanghai")
        self.assertEqual(legacy_policy.effective_mode, "role_city")
        self.assertEqual(legacy_policy.effective_role_timezone, "Europe/Berlin")
        self.assertTrue(legacy_policy.is_cross_timezone)

        # 3) Explicitly choosing follow_user unifies sleep_schedule, rest_gate, and policy onto user_timezone!
        await self.command(
            "configure",
            "first",
            "role-a",
            key="select-follow-user",
            changes={"timezone_mode": "follow_user"},
        )
        follow_policy = resolve_role_timezone_policy(app.runtime, context, user_timezone="Asia/Shanghai")
        self.assertEqual(follow_policy.effective_mode, "follow_user")
        self.assertEqual(follow_policy.effective_role_timezone, "Asia/Shanghai")
        self.assertFalse(follow_policy.is_cross_timezone)

        status = await self.status("first", "role-a")
        self.assertEqual(status["sleep_schedule"]["timezone_mode"], "follow_user")
        self.assertEqual(status["sleep_schedule"]["effective_role_timezone"], "Asia/Shanghai")
        self.assertEqual(status["sleep_schedule"]["timezone"], "Asia/Shanghai")
        self.assertEqual(read_rest_gate_settings(app.runtime, context).sleep_timezone, "Asia/Shanghai")

        # 4) Explicitly choosing role_city uses configured Europe/Berlin cleanly.
        await self.command(
            "configure",
            "first",
            "role-a",
            key="select-role-city",
            changes={"timezone_mode": "role_city"},
        )
        city_policy = resolve_role_timezone_policy(app.runtime, context, user_timezone="Asia/Shanghai")
        self.assertEqual(city_policy.effective_mode, "role_city")
        self.assertEqual(city_policy.effective_role_timezone, "Europe/Berlin")
        self.assertTrue(city_policy.is_cross_timezone)
        status_city = await self.status("first", "role-a")
        self.assertEqual(status_city["sleep_schedule"]["timezone_mode"], "role_city")
        self.assertEqual(status_city["sleep_schedule"]["effective_role_timezone"], "Europe/Berlin")
        self.assertEqual(read_rest_gate_settings(app.runtime, context).sleep_timezone, "Europe/Berlin")

        # 5) Invalid timezone_mode is rejected cleanly.
        bad = await self.request(
            "first",
            "role-a",
            data=await self.body(
                "configure", "first", "role-a", key="bad-tz-mode", changes={"timezone_mode": "mars_time"}
            ),
        )
        self.assertEqual(bad["status"], "error")

        # 6) UnifiedCompanionExtensionAPI exposes timezone policy & companion snapshot cleanly.
        from astrbot_host.integration_registry import UnifiedCompanionExtensionAPI

        api = UnifiedCompanionExtensionAPI(self.controller, claim=False)
        tz_doc = api.get_timezone_policy()
        self.assertEqual(tz_doc["schema"], "companion.timezone-policy.v1")
        self.assertEqual(tz_doc["timezone_mode"], "role_city")
        self.assertEqual(tz_doc["effective_role_timezone"], "Europe/Berlin")
        self.assertTrue(tz_doc["is_cross_timezone"])
        snap = api.get_companion_snapshot()
        self.assertEqual(snap["schema"], "companion.snapshot.v1")
        self.assertEqual(snap["timezone_mode"], "role_city")
        self.assertEqual(snap["effective_role_timezone"], "Europe/Berlin")


class CrossTimezonePromptsAndProducersTests(unittest.TestCase):
    def test_cross_timezone_compose_and_judge_prompts_separate_user_morning_from_role_night(self):
        from companion_v2.foundation.refs import ScopeKind, ScopeRef, SubjectKind, SubjectRef
        from companion_v2.identity_policy.models import AuthenticatedHostPrincipal, RoleBinding

        at = datetime(2026, 12, 2, 0, 42, 18, tzinfo=timezone.utc)  # 08:42 Asia/Shanghai / 01:42 Europe/Berlin
        policy = RoleTimezonePolicy(
            configured_mode="role_city",
            effective_mode="role_city",
            mode_explicit=True,
            user_timezone="Asia/Shanghai",
            configured_role_timezone="Europe/Berlin",
            effective_role_timezone="Europe/Berlin",
            is_cross_timezone=True,
        )
        scope = ScopeRef("inst-1", "qq", ScopeKind.PRIVATE, "u-1", "bot-1", "acc-1", "conv-1", "sess-1")
        principal = AuthenticatedHostPrincipal("inst-1", "host-1", "qq", "u-1", "bot-1", "acc-1")
        role_binding = RoleBinding(scope, SubjectRef("inst-1", SubjectKind.BOT, "role-1"), 1)
        context = NS(
            key="ctx",
            scope=scope,
            actor=NS(principal=principal),
            role_binding=role_binding,
        )
        opportunity = NS(opportunity_id="opp-1", opened_at=at)
        thought = NS(summary="早上问候窗口", opportunity=opportunity)
        job = NS(
            intent=NS(purpose="greeting", thought=thought),
            context=context,
            role_instruction="角色人格",
            interaction=None,
            automatic_origin={"greeting_event": {"kind": "day_anchor", "anchor": "morning_greeting"}},
            administrator_test=False,
        )
        preferences = NS(
            observed_at=at,
            values={
                "note": "",
                "quiet_timezone": "Asia/Shanghai",
                "style_prompt": "",
                "dedup_enabled": False,
                "dedup_last_message_enabled": False,
                "proactive_intensity_preset": "custom",
                "proactive_intensity_body_chars": 0,
                "voice_action_max_chars": 80,
            },
            dedup_applies=lambda *_a, **_kw: False,
        )

        req = request_for(job, (), preferences, role_timezone_policy=policy)
        intent_payload = json.loads(req.context.materials[0].payload)
        self.assertEqual(intent_payload["timezone"], "Asia/Shanghai")
        self.assertEqual(intent_payload["local_time"], "08:42")
        self.assertEqual(intent_payload["timezone_mode"], "role_city")
        self.assertEqual(intent_payload["role_timezone"], "Europe/Berlin")
        self.assertEqual(intent_payload["role_local_time"], "01:42")
        self.assertEqual(intent_payload["role_period"], "凌晨")
        self.assertIn(CROSS_TIMEZONE_INSTRUCTION, req.user_instruction)

        judge_req = judge_request(
            {
                "context": context,
                "purpose": "life",
                "body": "刚醒，意识还有点发懵",
                "at": stamp(at),
                "note": "",
                "confidence": 0.9,
                "role_instruction": "角色人格",
                "observed_at": at,
                "local": local_time_fields(at, "Asia/Shanghai"),
                "timezone_mode": "role_city",
                "role_local": local_time_fields(at, "Europe/Berlin"),
                "cause_id": "judge-1",
            }
        )
        draft_payload = json.loads(
            next(m.payload for m in judge_req.context.materials if m.purpose == DRAFT_PURPOSE)
        )
        self.assertEqual(draft_payload["local_time"], "08:42")
        self.assertEqual(draft_payload["role_local_time"], "01:42")
        self.assertEqual(draft_payload["role_period"], "凌晨")
        self.assertIn(CROSS_TIMEZONE_JUDGE_INSTRUCTION, judge_req.instruction)

    def test_wake_events_never_claim_role_woke_up_at_role_deep_night_and_clarifies_mobile_user_wake(self):
        # 2026-12-02 00:42 UTC = 08:42 Asia/Shanghai (user morning), 01:42 Europe/Berlin (role deep night).
        at = datetime(2026, 12, 2, 0, 42, tzinfo=timezone.utc)
        cross_policy = RoleTimezonePolicy(
            configured_mode="role_city",
            effective_mode="role_city",
            mode_explicit=True,
            user_timezone="Asia/Shanghai",
            configured_role_timezone="Europe/Berlin",
            effective_role_timezone="Europe/Berlin",
            is_cross_timezone=True,
        )
        prefs = FakePreferences(
            morning_values(
                routine_learning_enabled=False,
                wake_morning_start="07:00",
                wake_morning_end="11:00",
            )
        )
        context = NS(key="ctx", scope=NS(key="scope"), actor=NS(principal=NS(native_account_id="200")))
        contacts = NS(
            runtime=FakeRuntime(),
            task_id=lambda _c, opp: "task-" + opp.opportunity_id,
            preferences=NS(read=lambda _c, observed_at: NS(is_success=True, failure=None, unwrap=lambda: prefs)),
            history=NS(interaction=lambda _c, _at, action=None: None),
        )
        events = WakeContactEvents(contacts, None, lambda _c: {})

        # 1) role_morning MUST NOT fire claiming "role woke up" when it's 01:42 AM in role's city!
        with patch("companion_v2.proactive.wake_events.resolve_role_timezone_policy", return_value=cross_policy):
            self.assertIsNone(events.select(context, prefs, at))
            self.assertEqual(events.last_diagnostic["reason"], "role_nighttime_cross_timezone")

        # 2) wake_nudge from a mobile user-wake signal MUST explicitly clarify it is the USER who woke up,
        #    NOT the role, and include role's actual 01:42 local time!
        prior_sent = at - timedelta(minutes=30)
        morning_row = {
            "contact_id": "c-morning",
            "created_at": prior_sent.isoformat(),
            "delivered_at": prior_sent.isoformat(),
            "record_json": json.dumps(
                {
                    "decision": "send",
                    "automatic_origin": {
                        "morning_event": {
                            "kind": "morning",
                            "action": "role_morning",
                            "episode_key": "morning-role:2026-12-02",
                            "local_date": "2026-12-02",
                            "window_start": "",
                            "window_end": "",
                            "confidence": 0,
                            "source": "manual",
                            "samples": 0,
                        }
                    },
                },
                ensure_ascii=False,
            ),
        }
        mobile_port = lambda _c: {
            "mobile": {
                "activity": {"available": True, "stale": False, "age_seconds": 15},
                "telemetry": {"available": True, "activity": {"state": "walking"}},
            }
        }
        contacts_nudge = NS(
            runtime=FakeRuntime((morning_row,)),
            task_id=lambda _c, opp: "task-" + opp.opportunity_id,
            preferences=NS(read=lambda _c, observed_at: NS(is_success=True, failure=None, unwrap=lambda: prefs)),
            history=NS(interaction=lambda _c, _at, action=None: {"last_input_at": (prior_sent - timedelta(hours=2)).isoformat()}),
        )
        nudge_events = WakeContactEvents(contacts_nudge, None, mobile_port)
        with patch("companion_v2.proactive.wake_events.resolve_role_timezone_policy", return_value=cross_policy):
            nudge = nudge_events.select(context, prefs, at)
        self.assertIsNotNone(nudge, nudge_events.last_diagnostic)
        _, intents, marker = nudge
        self.assertEqual(marker["action"], "wake_nudge")
        self.assertIn("仅代表用户本人刚醒来，不代表角色刚醒", intents[0].thought.summary)
        self.assertIn("01:42", intents[0].thought.summary)
        self.assertIn("Europe/Berlin", intents[0].thought.summary)

    def test_greeting_and_meal_events_respect_role_city_clock(self):
        at = datetime(2026, 12, 2, 0, 42, tzinfo=timezone.utc)  # 08:42 Asia/Shanghai / 01:42 Europe/Berlin
        cross_policy = RoleTimezonePolicy(
            configured_mode="role_city",
            effective_mode="role_city",
            mode_explicit=True,
            user_timezone="Asia/Shanghai",
            configured_role_timezone="Europe/Berlin",
            effective_role_timezone="Europe/Berlin",
            is_cross_timezone=True,
        )
        context = NS(key="ctx", scope=NS(key="scope"))
        contacts = NS(
            runtime=FakeRuntime(),
            task_id=lambda _c, opp: "task-" + opp.opportunity_id,
        )
        prefs = NS(
            values={
                "enable_daily_greetings": True,
                "allow_insomnia_night_message": False,
                "greeting_morning_window": "07:45-10:20",
                "greeting_noon_window": "12:05-13:35",
                "greeting_evening_window": "20:10-21:20",
                "greeting_idle_minutes": 0,
                "quiet_timezone": "Asia/Shanghai",
                "meal_checkin_enabled": True,
                "meal_lunch_time": "12:00",
                "meal_dinner_time": "18:30",
                "meal_care_followup_minutes": 45,
            },
            reason=lambda _p: None,
        )

        greetings = GreetingContactEvents(contacts)
        with patch("companion_v2.proactive.greetings.resolve_role_timezone_policy", return_value=cross_policy):
            picked = greetings.select(context, prefs, at)
        self.assertIsNotNone(picked)
        _, g_intents, _ = picked
        self.assertIn("异地时区", g_intents[0].thought.summary)
        self.assertIn("01:42", g_intents[0].thought.summary)
        self.assertIn("切勿因对方是早上就写成角色刚醒", g_intents[0].thought.summary)

        # Meal check-in at 12:00 Asia/Shanghai (05:00 Europe/Berlin) MUST NOT fire lunch in role_city mode!
        meals = MealContactEvents(contacts)
        meals._daily_plan = lambda _c, _d: ("lunch", "dinner")
        meals._opening = lambda _c, day, wall, zone, _n: datetime.combine(day, wall, tzinfo=zone)
        shanghai_noon = datetime(2026, 12, 2, 4, 5, tzinfo=timezone.utc)  # 12:05 Shanghai / 05:05 Berlin
        berlin_noon = datetime(2026, 12, 2, 11, 5, tzinfo=timezone.utc)  # 19:05 Shanghai / 12:05 Berlin
        with patch("companion_v2.proactive.meal_events.resolve_role_timezone_policy", return_value=cross_policy):
            self.assertEqual(meals._slots(context, prefs, shanghai_noon), ())
            berlin_slots = meals._slots(context, prefs, berlin_noon)
            self.assertEqual(len(berlin_slots), 1)
            self.assertEqual(berlin_slots[0][1]["slot"], "lunch")

    def test_night_sleep_schedule_consistency_helper(self):
        # Bedtime 00:30 Europe/Berlin:
        # - Started at 00:25 Asia/Shanghai (16:25 UTC = 17:25 Berlin) -> False (7h05m early!)
        # - Started at 00:25 Europe/Berlin (23:25 UTC) -> True!
        self.assertFalse(
            is_night_sleep_consistent_with_schedule(
                datetime(2026, 12, 1, 16, 25, tzinfo=timezone.utc),
                sleep_timezone="Europe/Berlin",
                sleep_time="00:30",
            )
        )
        self.assertTrue(
            is_night_sleep_consistent_with_schedule(
                datetime(2026, 12, 1, 23, 25, tzinfo=timezone.utc),
                sleep_timezone="Europe/Berlin",
                sleep_time="00:30",
            )
        )

    def test_companion_snapshot_exposes_live_mood_fields(self):
        from astrbot_host.integration_registry import UnifiedCompanionExtensionAPI

        projected = UnifiedCompanionExtensionAPI._project_live_mood({
            "updated_at": "2026-12-02T05:10:00+00:00",
            "values": {
                "mood": {
                    "baseline": 6,
                    "joy": 8,
                    "anger": 1,
                    "sorrow": 2,
                    "fear": 1,
                    "intensity": "moderate",
                    "description": "练琴很顺手，心里踏实又带着点惬意",
                }
            },
        })
        self.assertIsNotNone(projected)
        self.assertEqual(projected["mood"], "happy")
        self.assertEqual(projected["mood_label"], "开心")
        self.assertEqual(projected["mood_summary"], "练琴很顺手，心里踏实又带着点惬意")
        self.assertEqual(projected["mood_axes"], {"joy": 8, "anger": 1, "sadness": 2, "sorrow": 2, "fear": 1})
        self.assertEqual(projected["intensity"], "moderate")

        sad_projected = UnifiedCompanionExtensionAPI._project_live_mood({
            "values": {
                "mood": {
                    "baseline": 6,
                    "joy": 3,
                    "anger": 1,
                    "sorrow": 7,
                    "fear": 2,
                    "intensity": "mild",
                    "description": "窗外阴天，有点提不起劲",
                }
            },
        })
        self.assertEqual(sad_projected["mood"], "sad")
        self.assertEqual(sad_projected["mood_label"], "低落")
        self.assertEqual(sad_projected["mood_axes"]["sadness"], 7)

    def test_companion_snapshot_exposes_dynamic_private_owner_identity_and_qq_avatar_url(self):
        from types import SimpleNamespace as NS
        from astrbot_host.integration_registry import UnifiedCompanionExtensionAPI
        from companion_v2.foundation.refs import ScopeKind

        state_doc = {
            "updated_at": "2026-12-02T05:10:00+00:00",
            "values": {
                "mood": {
                    "baseline": 6,
                    "joy": 8,
                    "anger": 1,
                    "sorrow": 1,
                    "fear": 1,
                    "intensity": "mild",
                    "description": "阳光温和，心情舒展",
                }
            },
        }
        fake_role_state = NS(read=lambda _ctx, **kwargs: state_doc)
        qq_scope = NS(kind=ScopeKind.PRIVATE, platform="qq_primary", native_scope_id="2000012345")
        qq_context = NS(
            scope=qq_scope,
            actor=NS(principal=NS(native_account_id="2000012345")),
        )
        fake_app = NS(
            runtime=None,
            role_state=fake_role_state,
            life_runtime=NS(routines={"r1": NS(context=qq_context, _retired=False, _closed=False)}),
            state_maintenance=NS(bindings={}),
            now=lambda: datetime(2026, 12, 2, 5, 10, tzinfo=timezone.utc),
        )
        fake_ctx = NS(
            get_config=lambda: {"platform": [{"id": "qq_primary", "type": "aiocqhttp", "enable": True}]},
            get_all_stars=lambda: (),
        )
        ctrl = NS(
            context=fake_ctx,
            session=NS(application=fake_app),
            last_session=None,
            runtime=None,
            settings=None,
            _terminated=False,
            now=fake_app.now,
        )
        api = UnifiedCompanionExtensionAPI(ctrl, claim=False)
        snap = api.get_companion_snapshot()
        self.assertEqual(snap["user_id"], "2000012345")
        self.assertEqual(snap["platform"], "aiocqhttp")
        self.assertEqual(snap["user_avatar_url"], "https://q1.qlogo.cn/g?b=qq&nk=2000012345&s=640")
        self.assertEqual(snap["mood"]["mood_label"], "开心")
        self.assertEqual(snap["mood_label"], "开心")
        self.assertEqual(snap["mood_summary"], "阳光温和，心情舒展")
        self.assertEqual(snap["mood_axes"]["joy"], 8)
        self.assertEqual(snap["intensity"], "mild")

        # Non-QQ / official platforms never fabricate a qlogo URL.
        self.assertIsNone(api._build_user_avatar_url("2000012345", "telegram"))
        self.assertIsNone(api._build_user_avatar_url("2000012345", "qq_official"))
        self.assertIsNone(api._build_user_avatar_url("2000012345", "qq_official_webhook"))
        self.assertIsNone(api._build_user_avatar_url("openid_abc123", "aiocqhttp"))
        self.assertEqual(
            api._build_user_avatar_url("2000098765", "onebot_v11"),
            "https://q1.qlogo.cn/g?b=qq&nk=2000098765&s=640",
        )

        # Terminated host returns safe None defaults.
        ctrl._terminated = True
        stopped = api.get_companion_snapshot()
        self.assertEqual(stopped["lifecycle_state"], "stopped")
        self.assertIsNone(stopped["user_id"])
        self.assertIsNone(stopped["platform"])
        self.assertIsNone(stopped["user_avatar_url"])
        self.assertIsNone(stopped["mood"])

    def test_companion_v2_modules_have_zero_astrbot_or_host_imports(self):
        repo_root = Path(__file__).resolve().parents[1]
        checked = (
            "companion_v2/role_work/life/timezone_policy.py",
            "companion_v2/role_work/life/configuration.py",
            "companion_v2/role_work/life/body_clock.py",
            "companion_v2/role_work/life/runtime.py",
            "companion_v2/role_work/life/coordinator.py",
            "companion_v2/role_work/life/rest_gate.py",
            "companion_v2/role_work/state/maintenance.py",
            "companion_v2/proactive/service.py",
            "companion_v2/proactive/scheduling.py",
            "companion_v2/proactive/events.py",
            "companion_v2/proactive/greetings.py",
            "companion_v2/proactive/wake_events.py",
            "companion_v2/proactive/meal_events.py",
            "companion_v2/proactive/prompts.py",
            "companion_v2/proactive/staged_prompts.py",
            "companion_v2/proactive/persona_judge.py",
        )
        for rel in checked:
            tree = ast.parse((repo_root / rel).read_text(encoding="utf-8"), filename=rel)
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        top = alias.name.split(".", 1)[0]
                        self.assertNotIn(top, ("astrbot", "astrbot_host"), f"forbidden import in {rel}: {alias.name}")
                elif isinstance(node, ast.ImportFrom) and node.module:
                    top = node.module.split(".", 1)[0]
                    self.assertNotIn(top, ("astrbot", "astrbot_host"), f"forbidden import in {rel}: {node.module}")


if __name__ == "__main__":
    unittest.main()
