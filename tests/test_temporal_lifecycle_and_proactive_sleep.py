"""Focused regression and lifecycle tests for temporal pacing, proactive sleep framing,
foreground state overlays, and timely promised callbacks.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace as NS
import unittest

from tests import astrbot_data_root  # Isolate SDK paths before importing host modules.

from astrbot_host.core_reply import CORE_REPLY_CONTEXT_EXTRA
from astrbot_host.core_reply_perception import (
    SLIM_TRAILING_META_RULE,
    inject_core_reply_perception_context,
    inject_core_reply_perception_policy,
)
from companion_v2.agenda.models import AgendaTarget
from companion_v2.agenda.service import AgendaService, PROMISED_CALLBACK_MEMO_PREFIX
from companion_v2.conversation.trailing_meta import extract_trailing_meta
from companion_v2.execution.models import TaskContext, encode, stamp
from companion_v2.foundation.refs import AudienceRef, ScopeKind, ScopeRef, SubjectKind, SubjectRef
from companion_v2.identity_policy.models import AuthenticatedHostPrincipal, ResolvedIdentity, RoleBinding
from companion_v2.proactive.service import role_state_for_prompt
from companion_v2.role_work.background_gate import (
    evaluate_state_maintain_gate,
    has_proactive_activity_shift,
)
from companion_v2.role_work.life import configuration as life_configuration
from companion_v2.role_work.life.configuration import LifeConfigurationOwner
from companion_v2.role_work.state.continuity import (
    apply_foreground_state_overlay,
    apply_life_lease,
    extract_promised_callback_directive,
    read_active_foreground_state_overlay,
    read_active_life_lease,
)
from companion_v2.role_work.state.maintenance import (
    DIALOGUE_REFRESH_DEBOUNCE_SECONDS,
    EXPLICIT_TRANSITION_DEBOUNCE_SECONDS,
)
from companion_v2.role_work.state.management import StateManagement
from companion_v2.storage.runtime import StorageRuntime
from companion_v2.system_prompts.background_rules import (
    CONTACT_FORMAT,
    STATE_EVIDENCE,
    STATE_MAINTENANCE_FORMAT,
    STATE_MAINTENANCE_GUIDANCE,
)
from tests.contact_schedule_support import ContactScheduleFixture
from tests.test_management_access import INSTALLATION, NOW, ROLE, SCOPE
from tests.test_role_state import StateFixture, state_data


def _make_private_context(user_id: str = "u-temporal") -> TaskContext:
    scope = ScopeRef(
        INSTALLATION,
        "onebot",
        ScopeKind.PRIVATE,
        user_id,
        SCOPE.bot_id,
        SCOPE.account_id,
        f"conv-priv-{user_id}",
        f"sess-priv-{user_id}",
    )
    subject = SubjectRef(INSTALLATION, SubjectKind.HUMAN, f"sub-{user_id}")
    principal = AuthenticatedHostPrincipal(
        INSTALLATION,
        "host-a",
        "onebot",
        f"native-{user_id}",
        bot_id=SCOPE.bot_id,
        account_id=SCOPE.account_id,
    )
    resolved = ResolvedIdentity(principal, subject, f"binding-{user_id}", 1, 1)
    return TaskContext(resolved, RoleBinding(scope, ROLE, 1), AudienceRef(scope, (subject,)))


class TrailingMetaAndContinuityOverlayUnitTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="temporal-unit-")
        self.addCleanup(self._tmp.cleanup)
        self.runtime = StorageRuntime.open(data_root=Path(self._tmp.name) / "v2", installation_id=INSTALLATION)
        self.addCleanup(self.runtime.close)
        self.ctx = _make_private_context()

    def test_slim_trailing_meta_rule_documents_full_schema_and_callback(self) -> None:
        for required_token in (
            "life_lease",
            "minutes",
            "callback",
            "done",
            "state_delta",
            "needs_maintain",
            "activity",
            "room_hint",
        ):
            self.assertIn(required_token, SLIM_TRAILING_META_RULE)

    def test_trailing_meta_state_delta_accepts_busy_and_location_compat_aliases(self) -> None:
        # Standard 3-key shape remains byte-compatible with existing callers.
        clean_std, meta_std = extract_trailing_meta(
            '先去散步啦。<pc_meta>{"state_delta":{"needs_maintain":true,"activity":"校园散步"}}</pc_meta>'
        )
        self.assertEqual(clean_std, "先去散步啦。")
        self.assertEqual(
            meta_std.state_delta,
            {"needs_maintain": True, "mood_shift": "", "activity": "校园散步"},
        )

        # Fallback compatibility when model emits busy/location inside state_delta and omits needs_maintain.
        _, meta_alias = extract_trailing_meta(
            '回到房间脱掉外套啦。<pc_meta>{"state_delta":{"location":"宿舍卧室","busy":"刚回宿舍休息"},'
            '"life_lease":{"activity":"冲热水澡","minutes":20,"callback":true}}</pc_meta>'
        )
        self.assertEqual(meta_alias.state_delta["activity"], "刚回宿舍休息")
        self.assertEqual(meta_alias.state_delta["location"], "宿舍卧室")
        self.assertEqual(meta_alias.room_hint, {"room": "宿舍卧室", "mood": "", "surprise": ""})
        self.assertEqual(
            meta_alias.life_lease,
            {"activity": "冲热水澡", "minutes": 20, "callback": True},
        )
        gate = evaluate_state_maintain_gate(text="回到房间脱掉外套啦。", state_delta=meta_alias.state_delta)
        self.assertTrue(gate.should_run)
        self.assertEqual(gate.source, "trailing_meta")

    def test_foreground_overlay_supersedes_older_state_and_yields_once_persisted_catches_up(self) -> None:
        persisted_at = NOW
        overlay_at = NOW + timedelta(minutes=2)
        apply_foreground_state_overlay(
            self.runtime,
            self.ctx,
            location="宿舍床上",
            activity="回宿舍躺着聊天",
            at=overlay_at,
        )
        active = read_active_foreground_state_overlay(
            self.runtime,
            self.ctx,
            after_updated_at=stamp(persisted_at),
            now=overlay_at + timedelta(minutes=1),
        )
        self.assertIsNotNone(active)
        self.assertEqual(active["location"], "宿舍床上")
        self.assertEqual(active["room_category"], "bedroom")
        self.assertEqual(active["outing_kind"], "stay_in")

        # Once StateMaintenance writes a newer revision, overlay yields automatically.
        superseded = read_active_foreground_state_overlay(
            self.runtime,
            self.ctx,
            after_updated_at=stamp(overlay_at + timedelta(seconds=15)),
            now=overlay_at + timedelta(minutes=1),
        )
        self.assertIsNone(superseded)

    def test_promised_callback_directive_extraction_and_proactive_shift_detector(self) -> None:
        from_lease = extract_promised_callback_directive(
            "我去洗漱一下哦",
            life_lease={"activity": "冲热水澡", "minutes": 25, "callback": True},
        )
        self.assertEqual(from_lease, {"activity": "冲热水澡", "minutes": 25, "source": "life_lease"})

        from_prose = extract_promised_callback_directive("我先去冲个热水澡，大概二十五分钟，洗完出来找你哦~")
        self.assertIsNotNone(from_prose)
        self.assertEqual(from_prose["minutes"], 25)

        self.assertIsNone(extract_promised_callback_directive("今天天气挺舒服的，你在干嘛呀？"))
        self.assertTrue(has_proactive_activity_shift("把书收起来啦，准备去食堂吃口热乎的"))
        self.assertFalse(has_proactive_activity_shift("哈哈是吗"))

    def test_background_guidance_preserves_contract_and_documents_transitional_review_after_minutes(self) -> None:
        self.assertIn("review_after_minutes", STATE_MAINTENANCE_GUIDANCE)
        self.assertIn("review_after_minutes", STATE_MAINTENANCE_FORMAT)
        self.assertIn("日常起居过渡态", STATE_EVIDENCE)
        # Ensure proactive_contact JSON contract keys are strictly untouched for tunnel compatibility.
        self.assertNotIn("activity_started", CONTACT_FORMAT)


class ProactiveSleepAndPromisedCallbackIntegrationTests(ContactScheduleFixture, unittest.IsolatedAsyncioTestCase):
    async def test_proactive_sleep_hold_blocks_ambient_location_and_frames_stale_pre_bedtime_milk(self) -> None:
        host, _ = await self.scheduled()
        app = host.application
        context = self.contact_context()
        self.grant(context.actor, context.scope, "role.state.read")
        self.grant(context.actor, context.scope, "role.state.maintain")
        self.grant(context.actor, context.scope, "role.life.run")
        self.grant(context.actor, context.scope, "role.life.read")

        state_mgr = StateManagement(app, context)
        st = state_mgr.status(self.core).unwrap()
        res = state_mgr.command(
            self.core,
            {
                "action": "configure",
                "operation_key": "enable-state-for-sleep-framing-test",
                "edit_token": st["edit_token"],
                "role_edit_token": st["role_edit_token"],
                "changes": {
                    "enabled": True,
                    "hunger_enabled": True,
                    "location_enabled": True,
                    "busy_enabled": True,
                    "sleep_enabled": True,
                },
            },
        )
        self.assertTrue(res.is_success, res)

        # 1. Pre-bedtime state written 6 minutes before active sleep starts.
        app.role_state.write(
            context,
            data=state_data(
                location="宿舍卧室",
                busy="刚换好睡衣，准备喝热牛奶钻被窝",
                hunger="热牛奶还没喝",
                sleep="有点困了准备关灯",
            ),
            expected_revision=0,
            operation_key="pre-sleep-milk-state",
        )
        apply_life_lease(app.runtime, context, {"activity": "睡前热牛奶", "minutes": 30}, at=self.clock.now())

        self.clock.advance(timedelta(minutes=6))
        routine = app.life_runtime.bind(context, "温和角色设定")
        routine.start_sleep("night-sleep-receipt", 420)
        # Starting sleep clears any lingering pre-bedtime life_lease.
        self.assertIsNone(read_active_life_lease(app.runtime, context, now=self.clock.now()))

        # 2. 79 minutes into active sleep: ambient location/weather triggers MUST be held until wake_at!
        self.clock.advance(timedelta(minutes=79))
        asleep_now = self.clock.now()
        expected_wake = asleep_now + timedelta(minutes=420 - 79)
        self.assertEqual(
            app.contact_schedule._sleep_hold(
                context,
                {"reality_location_event": {"captured_at": 1, "source_id": "reality-location-1", "place_fingerprint": "home"}},
                asleep_now,
            ),
            expected_wake,
        )
        self.assertEqual(
            app.contact_schedule._sleep_hold(context, {"weather_event": {"kind": "rain"}}, asleep_now),
            expected_wake,
        )
        # Commitment reminders remain exempt.
        self.assertIsNone(
            app.contact_schedule._sleep_hold(context, {"calendar_event": {"kind": "commitment"}}, asleep_now)
        )

        # 3. Even if proactive reads _role_state_summary during sleep, stale pre-bedtime busy & warm-milk hunger are stripped
        #    and active sleep duration (79m) is surfaced!
        summary = app.proactive._role_state_summary(context, asleep_now)
        self.assertIsNotNone(summary)
        self.assertNotIn("busy", summary)
        self.assertNotIn("sleep", summary)
        self.assertNotIn("hunger", summary)
        self.assertEqual(summary["sleep_execution"]["state"], "sleeping")
        self.assertEqual(summary["sleep_execution"]["slept_minutes"], 79)
        self.assertTrue(summary["sleep_execution"]["pre_bedtime_state_stale"])
        self.assertIn("已持续入睡", summary["sleep_execution"]["sleep_progress_note"])

        projected_env = role_state_for_prompt(summary, "environment", injection_mode="full", intensity=60)
        self.assertNotIn("hunger", projected_env)
        self.assertEqual(projected_env["sleep_execution"]["slept_minutes"], 79)

    async def test_promised_callback_fast_lane_bypasses_1h_idle_and_45m_closing_grace(self) -> None:
        host, _ = await self.scheduled()
        app = host.application
        context = self.contact_context()
        # Configure heavy 1h idle + 2h interval + 45m closing grace + 60m normal followup delay.
        self.settings(
            app,
            {
                "idle_seconds": 3600,
                "interval_seconds": 7200,
                "proactive_closing_grace_minutes": 45,
                "contact_followup_after_minutes": 60,
            },
        ).unwrap()

        # Register a 20-minute role-promised callback right after the latest turn.
        promise_at = self.clock.now()
        target = AgendaTarget(context.scope, context.role_binding.role, context.actor.subject)
        memo = AgendaService(app.runtime).register_promised_open_loop(
            target=target,
            creator=context.actor,
            activity="冲热水澡",
            minutes=20,
            timezone_name="Asia/Shanghai",
            observed_at=promise_at,
            source_excerpt="我先去冲个热水澡，二十分钟洗完出来找你哦~",
        )
        self.assertTrue(memo.memo_id.startswith(PROMISED_CALLBACK_MEMO_PREFIX))

        # Before 20 minutes (at +10m): fast-lane reports future next_at and does NOT fire prematurely.
        self.clock.advance(timedelta(minutes=10))
        mid_now = self.clock.now()
        row = app.contact_schedule.latest_conversation(context)
        prefs_mid = app.proactive.preferences.read(context, observed_at=mid_now).unwrap()
        origin_mid, batch_mid, event_mid = app.contact_schedule._origin(
            context, row["batch_id"], mid_now, check_foreground=False
        )
        act_mid = app.contact_schedule._conversation_activity_at(context, event_mid, batch_mid, at=mid_now)
        early_plan, early_next = app.contact_schedule._plan_promised_callback_fast_lane(
            context,
            row,
            origin_mid,
            batch_mid,
            event_mid,
            prefs_mid,
            mid_now,
            activity_at=act_mid,
            linked_group=None,
            coordinator=None,
            group_contexts=(context,),
        )
        self.assertIsNone(early_plan)
        self.assertEqual(early_next, promise_at + timedelta(minutes=20))

        # At +21 minutes (well inside the 60m idle_seconds and 60m contact_followup_after_minutes):
        # fast-lane & validate_origin MUST succeed right on schedule!
        self.clock.advance(timedelta(minutes=11))
        due_now = self.clock.now()
        prefs = app.proactive.preferences.read(context, observed_at=due_now).unwrap()
        origin, batch, event = app.contact_schedule._origin(context, row["batch_id"], due_now, check_foreground=False)
        act_due = app.contact_schedule._conversation_activity_at(context, event, batch, at=due_now)
        due_plan, _ = app.contact_schedule._plan_promised_callback_fast_lane(
            context,
            row,
            origin,
            batch,
            event,
            prefs,
            due_now,
            activity_at=act_due,
            linked_group=None,
            coordinator=None,
            group_contexts=(context,),
        )
        self.assertIsNotNone(due_plan)
        _, opportunity, intents, _, candidate_origin = due_plan
        self.assertEqual(intents[0].purpose, "followup")
        self.assertIn("亲自答应做完后回来找对方的约定事项", intents[0].thought.summary)
        self.assertTrue(
            AgendaService(app.runtime).repository.claim_open_loop_followup(memo.memo_id, at=due_now)
        )
        validated = app.contact_schedule.validate_origin(
            context,
            candidate_origin,
            due_now,
        )
        self.assertIsNotNone(validated)


class ExplicitTransitionDebounceAndPromptClockTests(StateFixture, unittest.IsolatedAsyncioTestCase):
    async def test_explicit_transition_uses_15s_debounce_and_proactive_delivery_triggers_refresh(self) -> None:
        _, app, context, manager = self.setup_state()
        self.configure(manager, enabled=True)
        app.state_maintenance.bind(context, "温和人设")
        far_future = stamp(NOW + timedelta(hours=4))
        with self.runtime.transaction() as connection:
            connection.execute("UPDATE role_state_schedules SET next_at = ?", (far_future,))

        # 1. Explicit state_delta schedules refresh in 15s (not 240s!).
        app.state_maintenance.note_input(context, "ev-fast-1")
        marked = app.state_maintenance.mark_dialogue_stale(
            context,
            text="刚回到宿舍把外套脱了",
            source="dialogue",
            at=NOW,
            state_delta={"needs_maintain": True, "activity": "回宿舍脱外套休息"},
        )
        self.assertTrue(marked)
        sched_row = self.runtime.read_one("SELECT next_at FROM role_state_schedules", ())
        self.assertEqual(sched_row["next_at"], stamp(NOW + timedelta(seconds=EXPLICIT_TRANSITION_DEBOUNCE_SECONDS)))
        self.assertLess(EXPLICIT_TRANSITION_DEBOUNCE_SECONDS, DIALOGUE_REFRESH_DEBOUNCE_SECONDS)
        self.assertIsNone(
            app.state_maintenance._dialogue_debounce_until(
                context,
                NOW + timedelta(seconds=EXPLICIT_TRANSITION_DEBOUNCE_SECONDS + 1),
            )
        )

        # 2. Proactive message announcing a routine/location shift also marks state stale!
        with self.runtime.transaction() as connection:
            connection.execute("UPDATE role_state_schedules SET next_at = ?", (far_future,))
        proactive_marked = app.state_maintenance.mark_dialogue_stale(
            context,
            text="把书收好啦，先去食堂吃口热乎晚饭",
            source="proactive",
            at=NOW + timedelta(minutes=5),
        )
        self.assertTrue(proactive_marked)

    async def test_recent_turn_clock_injected_in_structured_zone_c_without_touching_system_prefix(self) -> None:
        base_now = datetime(2026, 12, 14, 4, 28, 27, tzinfo=timezone.utc)  # 12:28:27 CST
        app = NS(tasks=NS(now=lambda: base_now), messages=None)
        ctx = NS(
            key="role:temporal:priv",
            scope=NS(kind=ScopeKind.PRIVATE, platform="aiocqhttp", conversation_id="cid-clock"),
        )
        ev = NS(
            extra={},
            unified_msg_origin="aiocqhttp:FriendMessage:u_clock",
        )
        ev.get_extra = lambda k, d=None: ev.extra.get(k, d)
        ev.set_extra = lambda k, v: ev.extra.__setitem__(k, v)
        raw_priv = {
            "input_received_at": base_now.isoformat(),
            "before_input": [
                {"speaker": "assistant", "at": (base_now - timedelta(minutes=3)).isoformat(), "text": "刚出食堂慢慢往回走", "turn_id": "t1"},
                {"speaker": "user", "at": (base_now - timedelta(minutes=2)).isoformat(), "text": "到宿舍没呀", "turn_id": "t2"},
                {"speaker": "assistant", "at": (base_now - timedelta(minutes=1)).isoformat(), "text": "还在路上走着呢", "turn_id": "t2"},
            ],
            "after_input": [],
            "current_inputs": [{"text": "快点嘛", "at": base_now.isoformat()}],
        }
        prepared = {
            "context": ctx,
            "turn_id": "t3",
            "channel": "private",
            "zone_c_format": "structured",
            "native_input": NS(text="快点嘛"),
            "perception_context": json.dumps(
                {
                    "local_calendar_context": {
                        "timezone": "Asia/Shanghai",
                        "local_date": "2026-12-14",
                        "local_time": "12:28",
                        "period": "中午",
                    }
                },
                ensure_ascii=False,
            ),
        }
        ev.set_extra(CORE_REPLY_CONTEXT_EXTRA, {"prepared": prepared, "application": app})
        req = NS(
            system_prompt="固定角色设定",
            prompt="快点嘛",
            contexts=[],
            conversation=NS(cid="cid-clock"),
            extra_user_content_parts=[],
        )
        inject_core_reply_perception_policy(ev, req)
        sys_before = req.system_prompt
        await inject_core_reply_perception_context(
            ev,
            req,
            application=app,
            prefetched={
                "private_bundle": {
                    "now": base_now,
                    "contacts": (),
                    "eligible_parts": set(),
                    "private_context": raw_priv,
                    "reply_budget": {},
                }
            },
        )
        self.assertEqual(req.system_prompt, sys_before)
        zone_c = req.extra_user_content_parts[-1].text
        self.assertIn("recent_turn_clock", zone_c)
        self.assertIn('"elapsed_minutes":3', zone_c)
        self.assertIn('"local_time":"12:25:27"', zone_c)


if __name__ == "__main__":
    unittest.main()
