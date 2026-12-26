"""Regression suite for global physiological state SSOT, natural sleep projection,
and resilient calendar planning & binding.
"""

from __future__ import annotations

import asyncio
from dataclasses import replace
from datetime import datetime, timedelta, timezone
import json
import logging
from pathlib import Path
import tempfile
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, MagicMock, patch
from zoneinfo import ZoneInfo

from astrbot.core.message.components import Plain
from companion_v2.adapters.astrbot.model_wire import ModelWire, decode_text_response
from companion_v2.agenda.planning_output import parse_intervention, parse_output
from companion_v2.conversation.foreground import ContextContribution, ContributionState
from companion_v2.conversation.participation import CONFIG_DEFAULTS as PARTICIPATION_DEFAULTS
from companion_v2.conversation.state_context import ConversationStateContext
from companion_v2.decision.turn_intent_bundle import TurnIntentBundle
from companion_v2.execution.models import (
    AudienceRef,
    TaskContext,
    TaskError,
    digest,
    encode,
    stamp,
)
from companion_v2.foundation.refs import ScopeKind, ScopeRef, SubjectKind, SubjectRef
from companion_v2.identity_policy.models import (
    AuthenticatedHostPrincipal,
    AuthorizationTier,
    ResolvedIdentity,
    RoleBinding,
)
from companion_v2.proactive.scheduling import ContactSchedule
from companion_v2.role_work.life.configuration import (
    GROUP as LIFE_GROUP,
    LifeConfigurationOwner,
    configuration_fields as life_fields,
    target_for as life_target_for,
)
from companion_v2.role_work.life.rest_actions import (
    REST_SLEEP_ACTION_HOLD,
    private_sleep_hold_decision,
)
from companion_v2.role_work.life.runtime import default_sleep_title, normalize_sleep_title
from companion_v2.role_work.models import RoleActivityState as State
from companion_v2.role_work.state.continuity import (
    apply_life_lease,
    clear_life_lease,
    read_active_life_lease,
)
from companion_v2.role_work.state.maintenance import StateMaintenance
from companion_v2.role_work.state.management import _project_ui_sleep_display
from companion_v2.role_work.state.projection_policy import (
    STATE_PROJECTION_STYLE_EMBODIED_PROSE,
    EmbodiedProseStateProjectionPolicy,
    render_embodied_prose,
)
from companion_v2.role_work.state.service import frame_active_sleep_state
from companion_v2.storage.runtime import StorageRuntime
from tests.test_management_access import NOW
from tests.test_role_state import StateFixture, state_data


SHANGHAI = ZoneInfo("Asia/Shanghai")


def _sample_daily_job(*, at=None, end=None, max_items=6, occupied=(), goal_refs=None, calendar_refs=None):
    base_at = at or datetime(2026, 12, 17, 1, 0, tzinfo=timezone.utc)  # 09:00+08:00
    base_end = end or datetime(2026, 12, 17, 16, 0, tzinfo=timezone.utc)  # 24:00+08:00
    return {
        "mode": "daily",
        "slot": "daily:Asia/Shanghai:2026-12-17",
        "at": base_at,
        "end": base_end,
        "settings": {"planning_timezone": "Asia/Shanghai", "planning_max_items": max_items},
        "goal_refs": goal_refs if goal_refs is not None else {},
        "calendar_refs": calendar_refs if calendar_refs is not None else {},
        "existing": set(),
        "occupied_intervals": occupied,
        "material": {},
    }


class PhysiologicalSSOTTests(StateFixture, unittest.IsolatedAsyncioTestCase):
    async def test_group_sleep_mute_defaults_to_true(self):
        self.assertTrue(PARTICIPATION_DEFAULTS["sleep_mute_group_enabled"])

    async def test_active_reply_wakeup_finishes_near_wake_and_interrupts_mid_night_with_three_side_effects(self):
        host, app, context, manager = self.setup_state()
        self.configure(manager, enabled=True)
        self.grant(context.actor, context.scope, "role.life.run")
        self.grant(context.actor, context.scope, "role.life.read")
        await self.start(host)
        app.state_maintenance.bind(context, "原角色人格提示")

        cep_events = []
        app.emit_extension_event = lambda topic, payload: cep_events.append((topic, payload))
        self.runtime.emit_extension_event = app.emit_extension_event

        routine = app.life_runtime.bind(context, "原角色人格提示")

        # 1. Start an 8h night sleep (00:00 -> 08:00 UTC) and freeze state schedule until wake+1m.
        sleep_act = routine.start_sleep("ssot-night-1", 480, sleep_kind="night")
        self.assertEqual(sleep_act.description, "夜间睡眠")
        frozen_until = stamp(self.clock.now() + timedelta(hours=8, minutes=1))
        with self.runtime.transaction() as conn:
            conn.execute(
                "UPDATE role_state_schedules SET next_at = ? WHERE enabled = 1",
                (frozen_until,),
            )

        # 2. Mid-night urgent private wake (30m into 8h sleep) -> PAUSED + CEP event + wake refresh!
        life_owner = LifeConfigurationOwner(self.runtime)
        life_target = life_target_for(context)
        fields = life_fields()
        snap = life_owner.read(life_target, fields)
        life_owner.write(
            life_target,
            fields,
            changes={
                f"{LIFE_GROUP}.enable_rest_reply_simulation": True,
                f"{LIFE_GROUP}.rest_sleep_action": REST_SLEEP_ACTION_HOLD,
            },
            reset=(),
            expected_revision=snap.revision,
            observed_at=self.clock.now(),
        )
        mid_night = self.clock.now() + timedelta(minutes=30)
        self.clock.advance(timedelta(minutes=30))
        urgent_bundle = TurnIntentBundle(
            source="laya_bundle",
            evaluated_heads=frozenset({"wake_urgency"}),
            wake_urgency="urgent",
        )
        cep_events.clear()
        decision = private_sleep_hold_decision(
            self.runtime,
            context,
            now=mid_night,
            text="出了点急事需要确认",
            event_id="ev-mid-night-urgent",
            turn_intent_bundle=urgent_bundle,
        )
        self.assertFalse(decision["held"])
        self.assertFalse(decision["resting"])
        self.assertEqual(decision["wakeup"]["state"], "interrupted")
        self.assertTrue(decision["wakeup"]["wake_refresh_scheduled"])
        reloaded = app.role_life.activity(sleep_act.activity_id, owner=routine.owner)
        self.assertIs(reloaded.state, State.PAUSED)
        self.assertIsNotNone(reloaded.sleep.wake_until)
        self.assertTrue(
            any(topic == "role.state_changed" and p.get("kind") == "sleep" and p.get("sleep_state") == "interrupted"
                for topic, p in cep_events),
            cep_events,
        )
        sched_row = self.runtime.read_one("SELECT next_at FROM role_state_schedules LIMIT 1", ())
        self.assertLessEqual(sched_row["next_at"], stamp(mid_night))

        # 3. Near-morning wake (within 60m of planned_wake_at):
        #    GROUP context must NOT interrupt or early-complete private night sleep;
        #    PRIVATE context completes it cleanly -> COMPLETED!
        routine.wake(sleep_act.activity_id, expected_revision=reloaded.revision, operation_id="close-1")
        self.clock.advance(timedelta(hours=16))
        sleep2 = routine.start_sleep("ssot-night-2", 480, sleep_kind="night")
        near_wake = sleep2.work.due_at - timedelta(minutes=45)  # 45m remaining <= 60m
        self.clock.advance(near_wake - self.clock.now())
        with self.runtime.transaction() as conn:
            conn.execute(
                "UPDATE role_state_schedules SET next_at = ? WHERE enabled = 1",
                (stamp(near_wake + timedelta(minutes=46)),),
            )
        group_scope = ScopeRef(
            context.scope.installation_id,
            context.scope.platform,
            ScopeKind.GROUP,
            "group-999",
            context.scope.bot_id,
            context.scope.account_id,
            "conv-g999",
            "sess-g999",
        )
        group_ctx = TaskContext(
            context.actor,
            RoleBinding(group_scope, context.role_binding.role, 1),
            AudienceRef(group_scope, (context.actor.subject,)),
        )
        cep_events.clear()
        group_res = app.life_runtime.notify_active_reply_wakeup(group_ctx, near_wake, reason="group_reply")
        self.assertFalse(group_res["transitioned"])
        self.assertEqual(group_res["action"], "noop")
        self.assertIs(app.role_life.activity(sleep2.activity_id, owner=routine.owner).state, State.ACTIVE)
        self.assertEqual(cep_events, [])

        res = app.life_runtime.notify_active_reply_wakeup(context, near_wake, reason="private_reply")
        self.assertTrue(res["transitioned"])
        self.assertEqual(res["state"], "awake")
        self.assertEqual(res["action"], "sleep.wake")
        self.assertTrue(res["wake_refresh_scheduled"])
        done2 = app.role_life.activity(sleep2.activity_id, owner=routine.owner)
        self.assertIs(done2.state, State.COMPLETED)
        self.assertTrue(
            any(topic == "role.state_changed" and p.get("action") == "sleep.wake" and p.get("asleep") is False
                for topic, p in cep_events),
            cep_events,
        )

        # 4. Mid-night with explicit_awake=True -> immediately COMPLETED!
        self.clock.advance(timedelta(hours=16))
        sleep3 = routine.start_sleep("ssot-night-3", 480, sleep_kind="night")
        early_now = self.clock.now() + timedelta(minutes=20)
        self.clock.advance(timedelta(minutes=20))
        res3 = app.life_runtime.notify_active_reply_wakeup(context, early_now, explicit_awake=True)
        self.assertEqual(res3["state"], "awake")
        self.assertIs(app.role_life.activity(sleep3.activity_id, owner=routine.owner).state, State.COMPLETED)

    def test_natural_sleep_titles_and_legacy_normalization(self):
        self.assertEqual(default_sleep_title("night"), "夜间睡眠")
        self.assertEqual(default_sleep_title("nap"), "午间小憩")
        self.assertEqual(default_sleep_title("manual"), "睡眠休息")
        self.assertEqual(normalize_sleep_title("角色开始一段睡眠", sleep_kind="night"), "夜间睡眠")
        self.assertEqual(normalize_sleep_title("角色开始一段睡眠", sleep_kind="manual"), "睡眠休息")
        self.assertEqual(normalize_sleep_title("角色短暂午休", sleep_kind="nap"), "午间小憩")
        self.assertEqual(normalize_sleep_title("自定义标题", sleep_kind="night"), "自定义标题")

    def test_clear_life_lease_tombstone_blocks_late_async_resurrection(self):
        with tempfile.TemporaryDirectory(prefix="lease-tomb-") as tmp:
            runtime = StorageRuntime.open(data_root=Path(tmp), installation_id="inst-1")
            try:
                role = SubjectRef("inst-1", SubjectKind.BOT, "role-1")
                user = SubjectRef("inst-1", SubjectKind.HUMAN, "user-1")
                scope = ScopeRef("inst-1", "qq", ScopeKind.PRIVATE, "u1", "bot-1", "acc-1", "c1", "s1")
                actor = ResolvedIdentity(
                    AuthenticatedHostPrincipal("inst-1", "h1", "qq", "u1", "bot-1", "acc-1"),
                    user, "b1", 1, 1,
                )
                ctx = TaskContext(actor, RoleBinding(scope, role, 1), AudienceRef(scope, (user,)))
                t0 = datetime(2026, 12, 16, 16, 0, tzinfo=timezone.utc)
                t1 = t0 + timedelta(minutes=2)
                t2 = t1 + timedelta(minutes=2)

                apply_life_lease(runtime, ctx, {"activity": "睡前热牛奶", "minutes": 30}, at=t0)
                self.assertTrue(clear_life_lease(runtime, ctx, at=t1))
                self.assertIsNone(read_active_life_lease(runtime, ctx, now=t1 + timedelta(seconds=10)))

                # Late async reply observation carrying pre-sleep timestamp T0 < T1 MUST be rejected!
                resurrected = apply_life_lease(runtime, ctx, {"activity": "旧活动", "minutes": 45}, at=t0)
                self.assertIsNone(resurrected)
                self.assertIsNone(read_active_life_lease(runtime, ctx, now=t1 + timedelta(minutes=1)))

                # Newer post-wake lease at T2 > T1 succeeds cleanly.
                fresh = apply_life_lease(runtime, ctx, {"activity": "晨间散步", "minutes": 20}, at=t2)
                self.assertIsNotNone(fresh)
                self.assertIsNotNone(read_active_life_lease(runtime, ctx, now=t2 + timedelta(minutes=1)))
            finally:
                runtime.close()

    def test_date_event_is_in_ambient_sleep_events(self):
        self.assertIn("date_event", ContactSchedule._AMBIENT_SLEEP_EVENTS)


class MoodCoercionAndSleepProjectionTests(unittest.TestCase):
    def test_coerce_mood_cleans_malformed_dict_and_preserves_fresh_description_on_hold(self):
        prev = {
            "mood": {
                "baseline": 6, "joy": 7, "anger": 1, "sorrow": 1, "fear": 1,
                "intensity": "mild", "description": "下午练琴挺顺",
            }
        }
        # Hold gate: model only outputs description + unknown key -> fills axes from prev & keeps fresh description!
        coerced_hold = StateMaintenance._coerce_mood(
            {"description": "准备钻被窝睡觉", "reason": "extra_key"},
            previous_mood=prev["mood"],
            mood_round={"gate": "hold", "baseline": 6},
        )
        self.assertEqual(
            coerced_hold,
            {
                "baseline": 6, "joy": 7, "anger": 1, "sorrow": 1, "fear": 1,
                "intensity": "mild", "description": "准备钻被窝睡觉",
            },
        )

        # Floats, string numbers, out-of-range axes, bad intensity -> coerced & clamped 1..10 cleanly!
        coerced_dirty = StateMaintenance._coerce_mood(
            {
                "joy": "8.4", "anger": 0.2, "sorrow": 15, "fear": "2",
                "intensity": "none", "description": "  心情松快了一些  ", "extra": 123,
            },
            previous_mood=prev["mood"],
        )
        self.assertEqual(coerced_dirty["baseline"], 6)
        self.assertEqual(coerced_dirty["joy"], 8)
        self.assertEqual(coerced_dirty["anger"], 1)
        self.assertEqual(coerced_dirty["sorrow"], 10)
        self.assertEqual(coerced_dirty["fear"], 2)
        self.assertIsNone(coerced_dirty["intensity"])
        self.assertEqual(coerced_dirty["description"], "心情松快了一些")

    def test_retain_previous_mood_strips_stale_description_after_2_hours(self):
        maint = StateMaintenance.__new__(StateMaintenance)
        maint.app = None
        maint._idle_timezone = lambda _settings, _ctx=None: "Asia/Shanghai"

        old_at = datetime(2026, 12, 16, 6, 31, tzinfo=timezone.utc)  # 14:31 CST
        now_at = datetime(2026, 12, 16, 15, 25, tzinfo=timezone.utc)  # 23:25 CST (~9h later)
        prev_mood = {
            "baseline": 6, "joy": 7, "anger": 1, "sorrow": 1, "fear": 1,
            "intensity": "mild", "description": "趁课前把曲子过渡顺一下",
        }
        job = {
            "at": now_at,
            "settings": {
                "mood_enabled": True,
                "mood_decay_half_life_minutes": 90,
                "mood_update_max_delta": 2,
                "planning_timezone": "Asia/Shanghai",
            },
            "record": {
                "updated_at": stamp(old_at),
                "values": {"mood": prev_mood},
                "mood_dynamics": {"updated_at": stamp(old_at)},
            },
        }
        data = {"mood": 99999}  # invalid type triggers fallback
        err = maint._retain_previous_mood(job, data)
        self.assertIsNotNone(err)
        self.assertIsInstance(data["mood"], dict)
        self.assertEqual(data["mood"]["joy"], 7)
        self.assertIsNone(data["mood"]["description"])

    def test_embodied_prose_preserves_sleep_guardrails_and_ui_projects_sleeping_state(self):
        started_at = "2026-12-16T16:28:00+00:00"
        planned_wake_at = "2026-12-17T00:28:00+00:00"
        updated_before = "2026-12-16T15:25:00+00:00"
        observed_at = datetime(2026, 12, 16, 23, 39, tzinfo=timezone.utc)

        raw_state = {
            "state": "saved",
            "revision": 1542,
            "updated_at": updated_before,
            "values": {
                "energy": 48,
                "sleep": "准备睡了",
                "sleep_level": "sleepy",
                "busy": "随时能闲聊",
                "busy_level": "free",
                "presence": "在屋里",
                "location": "卧室",
                "mood": {
                    "baseline": 6, "joy": 7, "anger": 1, "sorrow": 1, "fear": 1,
                    "intensity": "mild", "description": "趁课前把曲子过渡顺一下",
                },
                "conditions": [],
            },
            "sleep_execution": {
                "state": "sleeping",
                "kind": "night",
                "started_at": started_at,
                "planned_wake_at": planned_wake_at,
                "interruptions": 0,
            },
        }

        # 1. frame_active_sleep_state isolates stale pre-bedtime mood.description
        framed_state, framed_sleep = frame_active_sleep_state(raw_state, raw_state["sleep_execution"], at=observed_at)
        self.assertTrue(framed_sleep["pre_bedtime_state_stale"])
        self.assertIsNone(framed_state["values"]["mood"]["description"])
        self.assertEqual(framed_state["values"]["mood"]["joy"], 7)

        # 2. embodied_prose preserves slept_minutes/minutes_until_wake/pre_bedtime_state_stale & injects guardrail
        sim = {**framed_state, "sleep_execution": framed_sleep}
        projected = EmbodiedProseStateProjectionPolicy().project(sim)
        self.assertNotIn("趁课前把曲子过渡顺一下", projected["embodied_prose"])
        self.assertEqual(projected["sleep_execution"]["state"], "sleeping")
        self.assertEqual(projected["sleep_execution"]["slept_minutes"], 431)
        self.assertEqual(projected["sleep_execution"]["minutes_until_wake"], 49)
        self.assertTrue(projected["sleep_execution"]["pre_bedtime_state_stale"])

        # Even if raw unframed simulation with pre_bedtime_state_stale is passed directly to render_embodied_prose:
        prose_direct = render_embodied_prose({**raw_state, "sleep_execution": framed_sleep})
        self.assertNotIn("趁课前把曲子过渡顺一下", prose_direct)
        self.assertNotIn("随时能闲聊", prose_direct)

        materials = (
            ContextContribution(
                "role-state",
                "role.state",
                "role_state",
                ContributionState.READY,
                json.dumps({"simulation": projected, "activities": {"items": []}, "observed_at": observed_at.isoformat()}),
            ),
        )
        inst = ConversationStateContext.instruction(materials)
        self.assertIn("当前睡眠进度", inst)
        self.assertIn("冻结于本次入睡之前", inst)

        # 3. UI sleep projection replaces stale busy & mood with calm sleeping labels
        ui_state = _project_ui_sleep_display(raw_state, at=observed_at)
        self.assertTrue(ui_state["sleep_display_projected"])
        self.assertTrue(ui_state["pre_bedtime_state_stale"])
        self.assertEqual(ui_state["sleep_display_projection"]["stale"], True)
        self.assertEqual(ui_state["sleep_display_projection"]["busy"], "休息中 · 暂不打扰")
        self.assertEqual(ui_state["sleep_display_projection"]["mood"], "安睡中")
        self.assertEqual(ui_state["values"]["busy"], "休息中 · 暂不打扰")
        self.assertEqual(ui_state["values"]["mood"]["description"], "安睡中")

        # 4. Transitional awake state (after wakeup, before post-wake LLM refresh commits) also strips stale prose
        awake_sleep = {**raw_state["sleep_execution"], "state": "awake", "ended_at": observed_at.isoformat()}
        trans_state, trans_sleep = frame_active_sleep_state(raw_state, awake_sleep, at=observed_at)
        self.assertTrue(trans_sleep["pre_bedtime_state_stale"])
        self.assertIsNone(trans_state["values"]["busy"])
        self.assertIsNone(trans_state["values"]["mood"]["description"])


class CalendarPlanningResilienceTests(unittest.TestCase):
    def test_wire_recovers_value_error_prose_brackets_duplicate_keys_truncation_and_bare_array(self):
        wire = ModelWire([], (), {}, {}, output_format="calendar_planning")

        # 1. Surrounding prose > 2048 chars + [今日日程] brackets + duplicate key -> recovered!
        long_prose = "[今日日程] " + ("思考过程说明。" * 400) + "\n```json\n"
        payload = '{"items":[{"title":"练琴","title":"上午练琴","start":"2026-12-17T10:00:00+08:00","minutes":60}]}\n```'
        draft, calls = decode_text_response(long_prose + payload, wire)
        self.assertEqual(calls, ())
        parsed = json.loads(draft.text)
        self.assertEqual(parsed["items"][0]["title"], "上午练琴")

        # 2. Bare JSON array -> auto-wrapped as {"items": [...]}
        bare = '[{"title":"午间散步","start":"2026-12-17T12:30:00+08:00","minutes":30}]'
        draft_bare, _ = decode_text_response(bare, wire)
        self.assertEqual(json.loads(draft_bare.text)["items"][0]["title"], "午间散步")

        # 3. Multiple JSON blocks (scratchpad + real plan) -> picks schema-aligned plan
        multi = '草稿：{"step": 1}\n最终日程：\n```json\n{"items":[{"title":"读谱","start":"2026-12-17T14:00:00+08:00","minutes":45}]}\n```'
        draft_multi, _ = decode_text_response(multi, wire)
        self.assertEqual(json.loads(draft_multi.text)["items"][0]["title"], "读谱")

        # 4. Truncated with complete item -> repaired; truncated empty {"items":[ -> still rejected!
        trunc_ok = '{"items":[{"title":"练琴","start":"2026-12-17T10:00:00+08:00","minutes":40},{"title":"半截'
        draft_trunc, _ = decode_text_response(trunc_ok, wire)
        self.assertEqual(json.loads(draft_trunc.text)["items"][0]["title"], "练琴")
        with self.assertRaises(ValueError):
            decode_text_response('{"items":[', wire)

    def test_parse_output_resilient_cleaning_and_precise_error_feedback(self):
        job = _sample_daily_job(max_items=3)
        raw = json.dumps({
            "summary": "额外顶层说明应被剥离",
            "outfit_prompt": "未启用穿搭时应被剥离",
            "items": [
                {
                    "title": "上午练琴",
                    "start": "2026-12-17T10:00:00",  # naive -> target_zone +08:00
                    "end": "2026-12-17T11:30:00+08:00",  # derives minutes=90 when missing!
                    "description": "用 description 兜底 detail",
                    "location": "多余字段剥离",
                    "phone": None,
                    "routine": "invalid_routine",
                    "interruptibility": "unknown_level",
                    "room_category": "unknown_room",
                    "outing_kind": "unknown_outing",
                    "goal_id": "nonexistent-goal",
                    "parent_id": "nonexistent-parent",
                },
                {
                    "title": "轻度重叠的午饭",
                    "start": "2026-12-17T11:20:00+08:00",  # 10m overlap <= 15m -> self-heals to 11:30!
                    "minutes": "45.0",
                    "presence": 123,  # non-string degrades to ""
                },
                {
                    "title": "UTC 下午阅读",
                    "start": "2026-12-17T06:00:00Z",  # 14:00+08:00 -> normalized!
                    "minutes": 60,
                },
                {
                    "title": "跨午夜晚间收尾",
                    "start": "2026-12-17T23:30:00+08:00",
                    "minutes": 90,  # exceeds 24:00 -> clipped to 30m (if kept within max_items)
                },
            ],
        }, ensure_ascii=False)
        accepted, rejected = parse_output(raw, job)
        self.assertEqual(len(accepted), 3)  # truncated cleanly from 4 -> max_items=3
        self.assertEqual(rejected, ())
        self.assertEqual(accepted[0][0]["duration_minutes"], 90)
        self.assertEqual(accepted[0][0]["detail"], "用 description 兜底 detail")
        self.assertIsNone(accepted[0][1]["goal"])
        self.assertIsNone(accepted[0][1]["parent"])
        self.assertNotIn("routine", accepted[0][1])
        # Second item shifted from 11:20 -> 11:30 CST (03:30 UTC)
        self.assertEqual(
            datetime.fromisoformat(accepted[1][0]["schedule"]["anchor"]).astimezone(SHANGHAI).strftime("%H:%M"),
            "11:30",
        )
        self.assertEqual(accepted[1][0]["duration_minutes"], 45)
        # Third item converted from 06:00Z -> 14:00+08:00
        self.assertEqual(
            datetime.fromisoformat(accepted[2][0]["schedule"]["anchor"]).astimezone(SHANGHAI).strftime("%H:%M"),
            "14:00",
        )

        # Cross-midnight clipping when within max_items
        midnight_job = _sample_daily_job(max_items=6)
        clip_acc, clip_rej = parse_output(json.dumps({
            "items": [{"title": "睡前放松", "start": "2026-12-17T23:20:00+08:00", "minutes": 90}]
        }, ensure_ascii=False), midnight_job)
        self.assertEqual(clip_rej, ())
        self.assertEqual(clip_acc[0][0]["duration_minutes"], 40)

        # Unsalvageable item returns precise field-level reason (eliminating blind retries!)
        with self.assertRaises(TaskError) as err:
            parse_output(json.dumps({
                "items": [{"title": "坏时长", "start": "2026-12-17T10:00:00+08:00", "minutes": -5}]
            }, ensure_ascii=False), midnight_job)
        self.assertEqual(err.exception.code, "planning_output_invalid")
        self.assertIn("item[0]", str(err.exception))
        self.assertIn("minutes", str(err.exception))

    def test_parse_intervention_strips_unknown_keys_and_truncates(self):
        job = _sample_daily_job(max_items=1)
        job["mode"] = "intervention"
        accepted, rejected = parse_intervention({
            "extra_top": "ignored",
            "changes": [
                {
                    "action": "create",
                    "title": "临时加练",
                    "start": "2026-12-17T15:00:00",
                    "minutes": "40",
                    "detail": "顺一下副歌",
                    "location": "ignored_extra_key",
                    "interruptibility": "bogus",
                },
                {
                    "action": "create",
                    "title": "超上限项",
                    "start": "2026-12-17T17:00:00+08:00",
                    "minutes": 30,
                    "detail": "会被截断",
                },
            ],
        }, job)
        self.assertEqual(rejected, ())
        self.assertEqual(len(accepted), 1)
        self.assertEqual(accepted[0]["data"]["duration_minutes"], 40)


def _make_context(
    *,
    role_id: str = "role-kazusa",
    scope_kind: ScopeKind = ScopeKind.PRIVATE,
    native_scope_id: str = "u-100",
    user_id: str = "u-100",
    policy_revision: int = 1,
) -> TaskContext:
    scope = ScopeRef(
        "inst-1",
        "aiocqhttp",
        scope_kind,
        native_scope_id,
        "bot-1",
        "bot-acc-1",
        f"conv-{native_scope_id}",
        f"sess-{native_scope_id}",
    )
    subject = SubjectRef("inst-1", SubjectKind.HUMAN, f"human-{user_id}")
    principal = AuthenticatedHostPrincipal("inst-1", "host-1", "aiocqhttp", user_id, "bot-1", "bot-acc-1")
    actor = ResolvedIdentity(principal, subject, f"bind-{user_id}", 1, policy_revision)
    role = SubjectRef("inst-1", SubjectKind.BOT, role_id)
    binding = RoleBinding(scope, role, revision=1)
    audience = AudienceRef(scope, (subject,))
    return TaskContext(actor, binding, audience)


def _make_event(*, text: str = "hello", extras: dict | None = None):
    store = dict(extras or {})
    msg_obj = NS(message=[Plain(text=text)], message_str=text, message_id="mid-1")
    return NS(
        unified_msg_origin="aiocqhttp:GroupMessage:g-1",
        session_id="g-1",
        message_str=text,
        message_obj=msg_obj,
        get_extra=lambda k, default=None: store.get(k, default),
        set_extra=lambda k, v: store.__setitem__(k, v),
        is_stopped=lambda: False,
        _extras=store,
    )


class CalendarBindingAndCommandTests(unittest.IsolatedAsyncioTestCase):
    async def test_planning_guard_and_validate_ignore_policy_revision_drift(self):
        from companion_v2.agenda.planning import CalendarPlanning

        ctx_v1 = _make_context(policy_revision=100)
        ctx_v2 = _make_context(policy_revision=420)
        self.assertTrue(ctx_v1.same_window(ctx_v2))
        self.assertNotEqual(ctx_v1, ctx_v2)

        guard_calls = []

        async def _verify(scope, role_binding, instruction):
            guard_calls.append((scope, role_binding, instruction))

        planner = object.__new__(CalendarPlanning)
        planner.app = NS(
            state_maintenance=NS(bindings={ctx_v1.key: (ctx_v1, "persona-v1", _verify)})
        )
        # Same window, bumped global policy_revision -> MUST SUCCEED!
        await planner.guard(ctx_v2, "persona-v1")
        self.assertEqual(len(guard_calls), 1)

        # Different role -> MUST still reject with planning_role_changed!
        ctx_other = _make_context(role_id="role-setsuna", policy_revision=420)
        with self.assertRaises(TaskError) as err:
            await planner.guard(ctx_other, "persona-v1")
        self.assertEqual(err.exception.code, "planning_role_changed")

    async def test_multi_session_plan_calendar_auto_rebinds_and_command_logs_warning(self):
        from astrbot_host.calendar_command import receive_calendar_command
        from astrbot_host.multi_session import MultiHostSession

        ctx = _make_context(policy_revision=500)
        captured = NS(instruction="persona-live", event_id="ev-plan-1")
        bound = {}
        life_bound = []
        contact_bound = []
        run_calls = []

        session = object.__new__(MultiHostSession)
        session._intake = {"t-1": asyncio.Lock()}
        session._calendar_context = AsyncMock(return_value=(captured, ctx))
        session._emit_schedule_state_changed = AsyncMock()
        session.bridge = NS(verify_role=AsyncMock(return_value="persona-live"))
        session.application = NS(
            state_maintenance=NS(
                bindings=bound,
                bind=lambda c, instr, guard=None: bound.__setitem__(c.key, (c, instr, guard)),
            ),
            life_runtime=NS(bind=lambda c, instr, guard=None: life_bound.append((c, instr))),
            contact_schedule=NS(bind_context=lambda c: contact_bound.append(c)),
            presence=None,
            calendar_planning=NS(
                run=AsyncMock(
                    side_effect=lambda c, instr, **kw: (run_calls.append((c, instr, kw)), {"state": "succeeded", "saved": 2})[1]
                )
            ),
        )
        target = NS(target_id="t-1")
        # Empty bindings cache -> auto-rebinds instead of throwing planning_role_changed!
        res = await session.plan_calendar(_make_event(), target, mode="daily", refresh=True)
        self.assertEqual(res["state"], "succeeded")
        self.assertIn(ctx.key, bound)
        self.assertEqual(len(life_bound), 1)
        self.assertEqual(len(contact_bound), 1)
        self.assertEqual(len(run_calls), 1)

        # Verify calendar_command logs warning diagnostic code on TaskError
        event = NS(unified_msg_origin="qq:FriendMessage:200", text="重新生成日程")
        route = NS(login="100", peer="200")
        failing_session = NS(plan_calendar=AsyncMock(side_effect=TaskError("calendar_disabled", "disabled")))
        with (
            patch("astrbot_host.calendar_command.authenticate_notice_route", return_value=route),
            patch("astrbot_host.calendar_command.send_private_notice", new_callable=AsyncMock, return_value={"state": "delivered"}),
            self.assertLogs("astrbot_host.calendar_command", level=logging.WARNING) as logs,
        ):
            out = await receive_calendar_command(NS(), event, failing_session)
            self.assertTrue(out.is_success)
            self.assertTrue(any("calendar_disabled" in line for line in logs.output))

    async def test_state_api_calendar_plan_action_rebinds_and_deduplicates(self):
        from astrbot.api.web import PluginRequest, bind_request_context
        from starlette.requests import Request
        from astrbot_host.state_api import PREFIX, StateWebAPI

        ctx = _make_context(policy_revision=200)
        plan_gate = asyncio.Event()
        plan_runs = []
        bound = {}

        async def _fake_plan_run(target_ctx, instr, **kw):
            plan_runs.append((target_ctx, instr, kw))
            await plan_gate.wait()
            return {"state": "succeeded", "saved": 3}

        app = NS(
            state="running",
            require_running=lambda: None,
            notify=lambda: None,
            now=lambda: NOW,
            calendar=NS(access=NS(check=lambda c, cap, at=None: None)),
            role_state=NS(
                settings=lambda c: (
                    {
                        "calendar_enabled": True,
                        "planning_enabled": True,
                        "schedule_simulation_mode": "orchestrated",
                    },
                    None,
                )
            ),
            calendar_planning=NS(
                gateway=NS(router=NS(profiles={"calendar.plan": object()})),
                attempted=lambda c, slot: False,
                run=_fake_plan_run,
            ),
            state_maintenance=NS(
                bindings=bound,
                bind=lambda c, instr, guard=None: bound.__setitem__(c.key, (c, instr, guard)),
            ),
            life_runtime=NS(bind=lambda c, instr, guard=None: None),
            contact_schedule=NS(bind_context=lambda c: None),
            presence=None,
        )
        session = NS(
            application=app,
            profile=NS(target=ctx),
            bridge=NS(verify_role=AsyncMock(return_value="persona-from-bridge")),
        )
        controller = NS(
            _terminated=False,
            _control_lock=asyncio.Lock(),
            session=session,
            last_session=session,
            runtime=object(),
            now=lambda: NOW,
            context=None,
        )
        api = StateWebAPI(controller)

        async def _post(payload: dict):
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")

            async def _recv():
                return {"type": "http.request", "body": body, "more_body": False}

            req = Request(
                {"type": "http", "method": "POST", "path": PREFIX + "/command", "headers": [], "query_string": b""},
                receive=_recv,
            )
            with (
                bind_request_context(PluginRequest(req, username="admin")),
                patch("astrbot_host.state_api.dashboard_operator", return_value=NS(subject="admin")),
                patch("astrbot_host.state_api.StateManagement", return_value=NS(life=NS(authorize=lambda op: True))),
            ):
                return await api.command()

        # Invalid mode rejected cleanly
        bad = await _post({"action": "calendar.plan", "mode": "invalid"})
        self.assertEqual(bad["data"]["code"], "state_command_invalid")

        # First call auto-binds & queues async task
        first = await _post({"action": "calendar.plan", "mode": "daily", "refresh": True})
        self.assertEqual(first["status"], "ok", first)
        self.assertEqual(first["data"]["state"], "queued")
        self.assertFalse(first["data"]["replayed"])
        self.assertIn(ctx.key, bound)
        self.assertEqual(bound[ctx.key][1], "persona-from-bridge")

        # Second concurrent call deduplicates while task is still running
        second = await _post({"action": "calendar.plan", "mode": "daily", "refresh": True})
        self.assertEqual(second["status"], "ok", second)
        self.assertTrue(second["data"]["already_running"])
        self.assertTrue(second["data"]["replayed"])

        plan_gate.set()
        await asyncio.sleep(0.05)
        self.assertEqual(len(plan_runs), 1)
        self.assertEqual(plan_runs[0][2]["mode"], "daily")
        self.assertTrue(plan_runs[0][2]["refresh"])


if __name__ == "__main__":
    unittest.main()
