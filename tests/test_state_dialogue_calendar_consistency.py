"""Regression tests for sleep manual/wake refresh, bounded morning wake-up,
user-speech attribution in mood materials, and self-utterance continuity."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
import json
import sys
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch

from astrbot_host.core_reply_observations import CoreReplyObservations
from companion_v2.adapters.astrbot.native import NativeConversationInput
from companion_v2.conversation.native_observations import NativeConversationObservations
from companion_v2.conversation.reset import ConversationWindow
from companion_v2.execution.models import digest, encode, stamp
from companion_v2.foundation.refs import ScopeKind
from companion_v2.host.tick_offload import (
    advance_life_runtime_async,
    advance_state_maintenance_async,
    stage_state_maintenance,
)
from companion_v2.identity_policy.personas import ConversationRoute
from companion_v2.role_work.state import continuity, maintenance_context
from companion_v2.role_work.state.continuity import (
    SELF_UTTERANCE_WINDOW_MINUTES,
    apply_life_lease,
    read_recent_self_utterances,
    record_self_utterance,
)
from companion_v2.role_work.state.ownership import role_schedule_key
from companion_v2.system_prompts import background_rules
from tests.test_management_access import NOW, SCOPE
from tests.test_role_state import StateFixture, state_data
from tests.test_role_tool_loop import answered


class StateSleepRefreshAndConsistencyTests(StateFixture, unittest.IsolatedAsyncioTestCase):
    async def _ready_state(self, *, automatic=False, **changes):
        host, app, context, manager = self.setup_state()
        self.configure(manager, enabled=True, **changes)
        app.state_maintenance.bind(context, "原角色人格提示")
        with self.runtime.transaction() as connection:
            connection.execute(
                "UPDATE role_state_schedules SET next_at = ?",
                (stamp(NOW + timedelta(days=1)),),
            )
        if automatic:
            await self.start(host)
        else:
            with patch.object(app, "_drive", return_value=None):
                await self.start(host)
        return host, app, context, manager

    def _start_night_sleep(self, app, context, *, minutes=480, request_id="daily-sleep-test"):
        self.grant(context.actor, context.scope, "role.life.run")
        self.grant(context.actor, context.scope, "role.life.read")
        routine = app.life_runtime.bind(context, "原角色人格提示")
        return routine, routine.start_sleep(request_id, minutes, sleep_kind="night")

    async def test_manual_maintain_runs_during_sleep_for_both_advance_and_offload(self):
        _, app, context, manager = await self._ready_state(automatic=False)
        service = app.state_maintenance
        self._start_night_sleep(app, context, minutes=480, request_id="sleep-manual-refresh")
        self.model_behavior = lambda env: asyncio.sleep(0, result=answered(encode(state_data(busy="熟睡中"))))

        # 1. Ordinary periodic due tick is still deferred to planned_wake_at + 1m while sleeping.
        schedule_key = role_schedule_key(context)
        with self.runtime.transaction() as connection:
            connection.execute(
                "UPDATE role_state_schedules SET next_at = ? WHERE context_key = ?",
                (stamp(self.clock.now()), schedule_key),
            )
        service.advance()
        self.assertEqual(service.workers, {})
        deferred_row = self.runtime.read_one(
            "SELECT next_at FROM role_state_schedules WHERE context_key = ?", (schedule_key,),
        )
        self.assertGreater(deferred_row["next_at"], stamp(self.clock.now() + timedelta(hours=7)))

        # 2. Clicking manual "立即更新" runs immediately via advance() even while sleeping.
        status = manager.status(self.core).unwrap()["state"]
        cmd1 = manager.command(
            self.core,
            {
                "action": "maintain",
                "operation_key": "manual-during-sleep-advance",
                "expected_revision": status["revision"],
                "view_token": status["maintain_token"],
            },
        )
        self.assertTrue(cmd1.is_success, cmd1.failure)
        service.advance()
        self.assertIn(context.key, service.workers)
        self.assertEqual((await service.workers[context.key])["state"], "succeeded")
        service._reap_completed_workers()
        self.assertEqual(len(self.called), 1)

        # 3. Clicking manual "立即更新" also runs immediately via offloaded stage_state_maintenance().
        self.clock.advance(timedelta(minutes=5))
        status2 = manager.status(self.core).unwrap()["state"]
        cmd2 = manager.command(
            self.core,
            {
                "action": "maintain",
                "operation_key": "manual-during-sleep-offload",
                "expected_revision": status2["revision"],
                "view_token": status2["maintain_token"],
            },
        )
        self.assertTrue(cmd2.is_success, cmd2.failure)
        await advance_state_maintenance_async(service)
        self.assertIn(context.key, service.workers)
        self.assertEqual((await service.workers[context.key])["state"], "succeeded")
        self.assertEqual(len(self.called), 2)

    async def test_manual_run_bypasses_sleep_guard_while_review_run_still_defers(self):
        _, app, context, _ = await self._ready_state(automatic=False)
        service = app.state_maintenance
        self._start_night_sleep(app, context, minutes=480, request_id="sleep-manual-run-flag")
        service.review_command(context, action="set", after_minutes=5)
        self.clock.advance(timedelta(minutes=10))
        review = service.review_status(context)
        self.model_behavior = lambda env: asyncio.sleep(0, result=answered(encode(state_data())))

        # Automatic due review defers while sleeping.
        deferred = await service.run(
            context, "原角色人格提示", "auto-review-while-sleeping",
            review_revision=review["revision"],
        )
        self.assertEqual(deferred["state"], "deferred")
        self.assertEqual(len(self.called), 0)

        # Explicit manual run (reason="manual") proceeds even while sleeping.
        manual_res = await service.run(
            context, "原角色人格提示", "manual-review-while-sleeping",
            review_revision=review["revision"], reason="manual",
        )
        self.assertEqual(manual_res["state"], "succeeded", manual_res)
        self.assertEqual(len(self.called), 1)

    async def test_status_exposes_review_deferred_by_sleep_without_mutating_due_at(self):
        _, app, context, manager = await self._ready_state(automatic=False)
        service = app.state_maintenance
        routine, sleep_act = self._start_night_sleep(app, context, minutes=480, request_id="sleep-review-flag")
        due_at = service.review_command(context, action="set", after_minutes=10)["payload"]["due_at"]

        # Future review while sleeping -> review_deferred_by_sleep is False.
        before = manager.status(self.core).unwrap()["maintenance"]
        self.assertEqual(before["review_due_at"], due_at)
        self.assertIs(before["review_deferred_by_sleep"], False)

        # Overdue review while sleeping -> review_deferred_by_sleep is True, DB due_at untouched.
        self.clock.advance(timedelta(minutes=15))
        during = manager.status(self.core).unwrap()["maintenance"]
        self.assertEqual(during["review_due_at"], due_at)
        self.assertIs(during["review_deferred_by_sleep"], True)
        self.assertEqual(service.review_status(context)["due_at"], due_at)

        # Once awake -> review_deferred_by_sleep becomes False while overdue due_at remains for immediate run.
        routine.wake(sleep_act.activity_id, expected_revision=sleep_act.revision, operation_id="wake-review-flag")
        after = manager.status(self.core).unwrap()["maintenance"]
        self.assertEqual(after["review_due_at"], due_at)
        self.assertIs(after["review_deferred_by_sleep"], False)

    async def test_schedule_wake_refresh_pulls_next_at_immediately_preserving_overdue_review(self):
        _, app, context, _ = await self._ready_state(automatic=False)
        service = app.state_maintenance
        schedule_key = role_schedule_key(context)
        self.model_behavior = lambda env: asyncio.sleep(0, result=answered(encode(state_data(energy=82))))

        # Seed initial state + idle fingerprint + future next_at + overdue review.
        self.assertEqual((await service.run(context, "原角色人格提示", "seed-wake"))["state"], "succeeded")
        due_at = service.review_command(context, action="set", after_minutes=5)["payload"]["due_at"]
        self.clock.advance(timedelta(minutes=10))
        with self.runtime.transaction() as connection:
            connection.execute(
                "UPDATE role_state_schedules SET next_at = ? WHERE context_key = ?",
                (stamp(self.clock.now() + timedelta(hours=3)), schedule_key),
            )

        wake_now = self.clock.now()
        self.assertTrue(service.schedule_wake_refresh(context, wake_now))
        row = self.runtime.read_one(
            "SELECT next_at FROM role_state_schedules WHERE context_key = ?", (schedule_key,),
        )
        self.assertEqual(row["next_at"], stamp(wake_now))
        self.assertEqual(service.review_status(context)["due_at"], due_at)

        # Very next offloaded tick refreshes state with 0-second delay (not idle-skipped).
        await advance_state_maintenance_async(service)
        self.assertIn(context.key, service.workers)
        self.assertEqual((await service.workers[context.key])["state"], "succeeded")
        self.assertEqual(len(self.called), 2)

    async def test_tick_offload_life_scan_calls_alarm_sync_oversleep_and_wake_refresh(self):
        from companion_v2.role_work.life.management import RoleLifeManagement

        _, app, context, _ = await self._ready_state(automatic=False)
        routine, sleep_act = self._start_night_sleep(app, context, minutes=60, request_id="sleep-offload-alarm")
        life_mgr = RoleLifeManagement(app, context)
        life_status = life_mgr.status(self.core)
        cfg = await life_mgr.command(
            self.core,
            {
                "action": "configure",
                "operation_key": "enable-life-offload-test",
                "view_token": life_status["view_token"],
                "edit_token": life_status["edit_token"],
                "changes": {"enabled": True, "diary_enabled": False, "sleep_enabled": True},
            },
        )
        self.assertTrue(cfg.is_success, cfg)
        routine.refresh()

        schedule_key = role_schedule_key(context)
        with self.runtime.transaction() as connection:
            connection.execute(
                "UPDATE role_state_schedules SET next_at = ? WHERE context_key = ?",
                (stamp(self.clock.now() + timedelta(hours=4)), schedule_key),
            )
        # Advance to due wake time.
        self.clock.advance(timedelta(minutes=61))
        now = self.clock.now()

        sync_calls = []
        oversleep_calls = []
        finish_kwargs = []
        original_finish_due = app.role_state.body_clock.finish_due

        def _fake_sync(ctx, at):
            sync_calls.append((ctx.key, at))
            return True

        def _fake_allow(ctx, activity, at):
            oversleep_calls.append((ctx.key, activity.activity_id, at))
            return False

        def _wrapped_finish_due(ctx, *, allow_oversleep=True):
            finish_kwargs.append(allow_oversleep)
            return original_finish_due(ctx, allow_oversleep=allow_oversleep)

        with patch.object(routine, "sync_active_sleep_alarm", _fake_sync, create=True), \
             patch.object(routine, "should_allow_oversleep", _fake_allow, create=True), \
             patch.object(app.role_state.body_clock, "finish_due", _wrapped_finish_due):
            await advance_life_runtime_async(app.life_runtime)
            # Wait for launched wake worker to complete.
            wake_key = routine.wake_key(sleep_act)
            self.assertIn(wake_key, routine._workers)
            await routine._workers[wake_key]

        self.assertEqual(len(sync_calls), 1)
        self.assertEqual(len(oversleep_calls), 1)
        self.assertEqual(len(finish_kwargs), 1)
        self.assertTrue(callable(finish_kwargs[0]))
        self.assertFalse(finish_kwargs[0](sleep_act))
        # Sleep ended -> schedule_wake_refresh pulled next_at immediately to <= now.
        self.assertEqual(app.role_state.body_clock.active(context, "sleep"), ())
        row = self.runtime.read_one(
            "SELECT next_at FROM role_state_schedules WHERE context_key = ?", (schedule_key,),
        )
        self.assertLessEqual(row["next_at"], stamp(now))

    async def test_stage_state_maintenance_defers_active_life_lease_but_allows_manual_queue(self):
        _, app, context, manager = await self._ready_state(automatic=False)
        service = app.state_maintenance
        schedule_key = role_schedule_key(context)
        apply_life_lease(self.runtime, context, {"activity": "听唱片", "minutes": 30}, at=self.clock.now())
        with self.runtime.transaction() as connection:
            connection.execute(
                "UPDATE role_state_schedules SET next_at = ? WHERE context_key = ?",
                (stamp(self.clock.now()), schedule_key),
            )
        staged = stage_state_maintenance(service)
        launch, _ = staged.scan()
        self.assertIsNone(launch)
        row = self.runtime.read_one(
            "SELECT next_at FROM role_state_schedules WHERE context_key = ?", (schedule_key,),
        )
        self.assertEqual(row["next_at"], stamp(self.clock.now() + timedelta(minutes=31)))

        # Manual queue bypasses life_lease deferral in stage_state_maintenance too.
        status = manager.status(self.core).unwrap()["state"]
        manager.command(
            self.core,
            {
                "action": "maintain",
                "operation_key": "manual-over-lease",
                "expected_revision": status["revision"],
                "view_token": status["maintain_token"],
            },
        ).unwrap()
        staged2 = stage_state_maintenance(service)
        launch2, _ = staged2.scan()
        self.assertIsNotNone(launch2)
        staged2.cleanup()

    async def test_mood_tags_historical_user_speech_and_gate_strips_prefix(self):
        _, app, context, _ = await self._ready_state(automatic=False, mood_enabled=True)
        observations = NativeConversationObservations(app.messages)
        user_msg = "我刚点了番茄鸡蛋面，已经吃完啦"
        observations.capture_together(
            context, observation_id="nat-takeout-1", event_id="nat-takeout-1",
            text=user_msg, at=self.clock.now(), kind="input",
        )
        # Advance state + monotonic dialogue cursor past the user message.
        self.clock.advance(timedelta(minutes=5))
        app.role_state.write(
            context, data=state_data(busy="正去食堂打饭"), expected_revision=0, operation_key="seed-before-noon",
        )
        maintenance_context.settle_dialogue(app.state_maintenance, context, self.clock.now())
        self.clock.advance(timedelta(minutes=30))

        job = app.state_maintenance.prepare(context, "原角色人格提示", "noon-mood-attribution")
        self.assertEqual(job["recent_dialogue"], ())
        reported = [m for m in job["materials"] if m.purpose == "reported_conversation"]
        self.assertEqual(len(reported), 1)
        self.assertEqual(reported[0].payload, "[用户发言] " + user_msg)
        # Character count for structural interest remains raw payload length.
        self.assertEqual(job["mood_round"]["characters"], len(user_msg))

        # Background gate dialogue slice strips "[用户发言] " prefix cleanly.
        gate_slice = app.state_maintenance._gate_dialogue_slice(job)
        self.assertEqual(gate_slice[0]["speaker"], "user")
        self.assertEqual(gate_slice[0]["text"], user_msg)

    async def test_recent_self_utterances_survive_cursor_settlement_for_2h_and_respect_reset(self):
        self.assertEqual(SELF_UTTERANCE_WINDOW_MINUTES, 120)
        _, app, context, _ = await self._ready_state(automatic=False)
        self.model_behavior = lambda env: asyncio.sleep(0, result=answered(encode(state_data(hunger="刚吃过午饭"))))

        # 1. Empty buffer -> omitted from maintenance_basis.
        r0 = await app.state_maintenance.run(context, "原角色人格提示", "no-utterance-yet")
        self.assertEqual(r0["state"], "succeeded")
        basis0 = json.loads(next(
            m.payload for m in self.called[-1].original.context.materials if m.purpose == "maintenance_basis"
        ))
        self.assertNotIn("recent_self_utterances", basis0)

        # 2. Record assistant's self-utterance, settle cursor past it, advance 50 min -> STILL injected!
        self.clock.advance(timedelta(minutes=5))
        statement = "我刚吃完午饭回宿舍休息一会儿，今天上午挺顺利的"
        record_self_utterance(self.runtime, context, statement, at=self.clock.now(), scope_kind="private")
        maintenance_context.settle_dialogue(app.state_maintenance, context, self.clock.now() + timedelta(minutes=4))
        self.clock.advance(timedelta(minutes=50))

        r1 = await app.state_maintenance.run(context, "原角色人格提示", "after-cursor-noon")
        self.assertEqual(r1["state"], "succeeded")
        basis1 = json.loads(next(
            m.payload for m in self.called[-1].original.context.materials if m.purpose == "maintenance_basis"
        ))
        self.assertEqual(basis1["recent_dialogue"], [])
        self.assertIn("recent_self_utterances", basis1)
        self.assertTrue(any(statement in item["text"] for item in basis1["recent_self_utterances"]))

        # 3. After a window reset, pre-reset self-utterances are filtered out from maintenance_basis.
        self.clock.advance(timedelta(minutes=5))
        reset_at = stamp(self.clock.now())
        with self.runtime.transaction() as connection:
            connection.execute(
                """INSERT INTO runtime_metadata(key, value) VALUES (?, ?)
                   ON CONFLICT(key) DO UPDATE SET value = excluded.value""",
                (
                    ConversationWindow.from_scope(context.scope).key,
                    encode({"version": 1, "batch_sequence": 0, "background_sequence": 0, "reset_at": reset_at}),
                ),
            )
        self.clock.advance(timedelta(seconds=5))
        job_after_reset = app.state_maintenance.prepare(context, "原角色人格提示", "post-reset-check")
        self.assertEqual(job_after_reset["recent_self_utterances"], ())

    def test_state_maintenance_guidance_rules_and_length_budget(self):
        guidance = background_rules.STATE_MAINTENANCE_GUIDANCE
        self.assertLessEqual(len(guidance), 1100)
        self.assertIn("[用户发言]", guidance)
        self.assertIn("recent_self_utterances", guidance)
        self.assertIn("now_schedule.current", guidance)
        self.assertNotIn("关心、建议、邀请", guidance)


class MorningPrivateChatWakeAndSelfUtteranceObservationTests(StateFixture, unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.host, self.app, self.context, self.manager = self.setup_state()
        self.configure(self.manager, enabled=True)
        self.app.state_maintenance.bind(self.context, "原角色人格提示")
        with self.runtime.transaction() as connection:
            connection.execute(
                "UPDATE role_state_schedules SET next_at = ?",
                (stamp(NOW + timedelta(days=1)),),
            )
        with patch.object(self.app, "_drive", return_value=None):
            await self.start(self.host)
        fake_media = NS(bind_native_quoted_image_sources=lambda _app: NS(close=lambda: None))
        with patch.dict(sys.modules, {"astrbot_host.core_reply_media": fake_media}):
            self.observer = CoreReplyObservations(NS(
                application=self.app,
                runtime=self.app.runtime,
                now=self.clock.now,
                authorize=lambda _ctx: None,
            ))
        self.addAsyncCleanup(self.observer.close)

    def _set_local_time(self, local_dt: datetime):
        target_utc = local_dt.astimezone(timezone.utc)
        delta = target_utc - self.clock.now()
        self.assertGreaterEqual(delta, timedelta(0))
        if delta:
            self.clock.advance(delta)

    async def _prepared_at(self, local_dt: datetime, *, identifier: str, text: str = "早上好，你起床了吗"):
        self._set_local_time(local_dt)
        native_input = NativeConversationInput(
            identifier,
            self.context.actor.principal,
            ConversationRoute(SCOPE, user=self.context.actor.subject),
            self.context.audience,
            text,
            self.clock.now(),
            self.context.role_binding.role,
            "原角色人格提示",
        )
        turn_id = "core-reply:" + digest([self.context.key, identifier])
        pending = self.observer.input(self.context, native_input, turn_id=turn_id)
        await pending
        return {
            "context": self.context,
            "event_id": identifier,
            "turn_id": turn_id,
            "instruction": "原角色人格提示",
            "native_input": native_input,
            "native_source_future": pending,
        }

    def _start_sleep_at(self, context, local_start: datetime, *, minutes: int = 495,
                        sleep_kind: str = "night", request_id: str = "night-sleep"):
        self._set_local_time(local_start)
        self.grant(context.actor, context.scope, "role.life.run")
        self.grant(context.actor, context.scope, "role.life.read")
        routine = self.app.life_runtime.bind(context, "原角色人格提示")
        return routine, routine.start_sleep(request_id, minutes, sleep_kind=sleep_kind)

    async def test_deep_night_and_back_to_sleep_and_nap_never_wake(self):
        cst = timezone(timedelta(hours=8))
        prep0 = await self._prepared_at(datetime(2026, 9, 22, 0, 20, tzinfo=cst), identifier="pre-sleep")
        context = prep0["context"]
        self._start_sleep_at(context, datetime(2026, 9, 22, 0, 31, tzinfo=cst), minutes=495, request_id="sleep-night-1")

        # 1. Deep night 02:00 (slept 89m < 180m) with awake text -> MUST NOT wake!
        prep_deep = await self._prepared_at(datetime(2026, 9, 22, 2, 0, tzinfo=cst), identifier="deep-night")
        await self.observer.output(prep_deep, "早安，我已经醒了在教室", state="send_returned")
        self.assertEqual(self.app.role_state.body_clock.read(context, now=self.clock.now())["state"], "sleeping")
        self.assertFalse(self.app.state_maintenance.mark_dialogue_stale(context, text="刚起床喝水", source="dialogue"))

        # 2. Pre-dawn 04:00 (slept 209m >= 180m, but hour=4 not in 05:30..11:59 and planned wake 08:46 > 90m away) -> MUST NOT wake!
        prep_predawn = await self._prepared_at(datetime(2026, 9, 22, 4, 0, tzinfo=cst), identifier="pre-dawn")
        await self.observer.output(prep_predawn, "刚醒看一眼手机", state="send_returned")
        self.assertEqual(self.app.role_state.body_clock.read(context, now=self.clock.now())["state"], "sleeping")

        # 3. Morning 08:08 with back-to-sleep cue -> MUST NOT wake!
        prep_back = await self._prepared_at(datetime(2026, 9, 22, 8, 8, tzinfo=cst), identifier="back-to-sleep")
        await self.observer.output(prep_back, "早呀，不过太困了我继续睡回笼觉", state="send_returned")
        self.assertEqual(self.app.role_state.body_clock.read(context, now=self.clock.now())["state"], "sleeping")

        # 4. Morning 08:10 with clear awake/morning activity reply -> WAKES + schedules immediate state refresh!
        schedule_key = role_schedule_key(context)
        with self.app.runtime.transaction() as conn:
            conn.execute(
                "UPDATE role_state_schedules SET next_at = ?, enabled = 1 WHERE context_key = ?",
                (stamp(datetime(2026, 9, 22, 8, 47, tzinfo=cst).astimezone(timezone.utc)), schedule_key),
            )
        prep_wake = await self._prepared_at(datetime(2026, 9, 22, 8, 10, tzinfo=cst), identifier="morning-class")
        await self.observer.output(prep_wake, "我已经到教室准备上课啦", state="output_observed")
        # output_observed must NOT wake or record self-utterance prematurely!
        self.assertEqual(self.app.role_state.body_clock.read(context, now=self.clock.now())["state"], "sleeping")
        await self.observer.output(prep_wake, "我已经到教室准备上课啦", state="send_returned")
        sleep_after = self.app.role_state.body_clock.read(context, now=self.clock.now())
        self.assertEqual(sleep_after["state"], "awake")
        row = self.app.runtime.read_one(
            "SELECT next_at FROM role_state_schedules WHERE context_key = ?", (schedule_key,),
        )
        self.assertLessEqual(row["next_at"], stamp(self.clock.now()))

        # 5. Private delivered reply was also recorded in recent_self_utterances.
        utterances = read_recent_self_utterances(self.app.runtime, context, now=self.clock.now())
        self.assertTrue(any("我已经到教室准备上课啦" in item["text"] for item in utterances))

    async def test_approaching_planned_wake_before_0530_still_wakes_and_nap_does_not(self):
        cst = timezone(timedelta(hours=8))
        prep0 = await self._prepared_at(datetime(2026, 9, 21, 22, 40, tzinfo=cst), identifier="early-bed")
        context = prep0["context"]
        # Bedtime 22:45 for 420m -> planned_wake_at = 05:45.
        self._start_sleep_at(context, datetime(2026, 9, 21, 22, 45, tzinfo=cst), minutes=420, request_id="sleep-early-1")

        # 05:00 CST: slept 375m >= 180m, 45m <= 90m before planned_wake_at (05:45) -> WAKES!
        prep_0500 = await self._prepared_at(datetime(2026, 9, 22, 5, 0, tzinfo=cst), identifier="wake-0500")
        await self.observer.output(prep_0500, "早呀，刚醒准备洗漱", state="send_returned")
        self.assertEqual(self.app.role_state.body_clock.read(context, now=self.clock.now())["state"], "awake")

        # Nap (even if somehow 240m and in morning) MUST NOT be woken by night-sleep morning hook.
        self._start_sleep_at(
            context, datetime(2026, 9, 22, 6, 0, tzinfo=cst), minutes=240,
            sleep_kind="nap", request_id="nap-no-wake",
        )
        prep_nap = await self._prepared_at(datetime(2026, 9, 22, 9, 30, tzinfo=cst), identifier="nap-chat")
        await self.observer.output(prep_nap, "醒了，刚起床吃早饭", state="send_returned")
        self.assertEqual(self.app.role_state.body_clock.read(context, now=self.clock.now())["state"], "sleeping")


if __name__ == "__main__":
    unittest.main()
