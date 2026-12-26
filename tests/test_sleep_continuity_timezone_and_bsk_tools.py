"""Regression suite for sleep continuity, time-aware interrupted projection,
intervention mid-chat routine lease, private-chat semantic somatic elision,
follow_user timezone unification, date-bound open_loop memo expiry, and BSK
read-only tool whitelists.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace as NS
import unittest
from zoneinfo import ZoneInfo

from astrbot_host.core_reply_observations import CoreReplyObservations
from astrbot_host.core_reply_tools import is_lean_preserved_host_tool
from astrbot_host.core_reply_zone_c_delta import (
    ZoneCStateFingerprintTracker,
    apply_zone_c_state_delta,
    render_companion_scene,
)
from companion_v2.agenda.models import (
    OPEN_ITEM_AFTER_DUE_GRACE,
    OPEN_ITEM_TTL,
    AgendaTarget,
    Memo,
    extract_explicit_deadline,
    open_item_expiry,
)
from companion_v2.configuration.models import ConfigLayer, ConfigTarget
from companion_v2.execution.background_research import (
    WEB_READONLY_EXACT,
    classify_readonly_tool,
)
from companion_v2.execution.models import TaskContext, encode
from companion_v2.foundation.refs import (
    AudienceRef,
    ScopeKind,
    ScopeRef,
    SubjectKind,
    SubjectRef,
)
from companion_v2.identity_policy.models import (
    AuthenticatedHostPrincipal,
    ResolvedIdentity,
    RoleBinding,
)
from companion_v2.proactive.configuration import (
    GROUP as CONTACT_GROUP,
    ContactConfigurationOwner,
    configuration_fields as contact_fields,
)
from companion_v2.role_work.life.body_clock import MAX_ACTIVE_CHAT_PAUSE_MINUTES
from companion_v2.role_work.life.configuration import (
    GROUP as LIFE_GROUP,
    LifeConfigurationOwner,
    configuration_fields as life_fields,
)
from companion_v2.role_work.life.timezone_policy import (
    effective_conversation_timezone,
    effective_planning_timezone,
    effective_sleep_settings,
)
from companion_v2.role_work.models import RoleActivityState as State
from companion_v2.role_work.state import humanized
from companion_v2.role_work.state.configuration import (
    GROUP as STATE_GROUP,
    StateConfigurationOwner,
    configuration_fields as state_fields,
)
from companion_v2.role_work.state.continuity import read_recent_self_utterances
from companion_v2.role_work.state.projection_policy import (
    _FOREGROUND_ACTIVE_SLEEP_KEYS,
    EmbodiedProseStateProjectionPolicy,
    slim_foreground_simulation,
)
from companion_v2.storage.runtime import StorageRuntime
from tests.test_role_state import StateFixture, state_data
from tests.test_role_tool_loop import answered


SHANGHAI = ZoneInfo("Asia/Shanghai")


def _write_cfg(owner, target, fields, changes, *, at):
    snap = owner.read(target, fields)
    owner.write(
        target,
        fields,
        changes=changes,
        reset=(),
        expected_revision=snap.revision,
        observed_at=at,
    )


def _make_scope_and_actor(installation: str = "inst-w8"):
    role = SubjectRef(installation, SubjectKind.BOT, "role-1")
    user = SubjectRef(installation, SubjectKind.HUMAN, "user-1")
    scope = ScopeRef(
        installation, "aiocqhttp", ScopeKind.PRIVATE, "u-1", "bot-1", "acc-1", "conv-1", "sess-1"
    )
    actor = ResolvedIdentity(
        AuthenticatedHostPrincipal(installation, "host-1", "aiocqhttp", "u-1", "bot-1", "acc-1"),
        user,
        "bind-1",
        1,
        1,
    )
    ctx = TaskContext(actor, RoleBinding(scope, role, 1), AudienceRef(scope, (user,)))
    return scope, role, user, actor, ctx


class SlidingWakeGraceAndMaintenanceTests(StateFixture, unittest.IsolatedAsyncioTestCase):
    async def test_sliding_active_chat_wake_grace_prevents_mid_chat_resleep_and_caps_safely(self):
        host, app, context, manager = self.setup_state()
        self.configure(manager, enabled=True)
        await self.start(host)
        self.grant(context.actor, context.scope, "role.life.run")
        self.grant(context.actor, context.scope, "role.life.read")

        # 2026-12-25 00:33 CST == 2026-12-24 16:33 UTC
        sleep_start = datetime(2026, 12, 24, 16, 33, tzinfo=timezone.utc)
        self.clock.set(sleep_start)
        routine = app.life_runtime.bind(context, "测试角色")
        sleep_act = routine.start_sleep("daily-sleep-2026-12-25", 480, sleep_kind="night")
        self.assertIs(sleep_act.state, State.ACTIVE)

        # Turn 1 at 01:09 CST: interrupts sleep -> PAUSED with wake_until = 01:39 CST.
        t1 = sleep_start + timedelta(minutes=36)
        self.clock.set(t1)
        res1 = app.life_runtime.notify_active_reply_wakeup(context, t1, grace_minutes=30)
        self.assertTrue(res1["transitioned"])
        self.assertEqual(res1["state"], "interrupted")
        self.assertEqual(res1["action"], "sleep.interrupted")
        paused1 = app.role_life.activity(sleep_act.activity_id, owner=routine.owner)
        self.assertIs(paused1.state, State.PAUSED)
        self.assertEqual(paused1.sleep.interruptions, 1)
        self.assertEqual(paused1.sleep.wake_until, t1 + timedelta(minutes=30))
        pause_anchor = paused1.updated_at

        # Turn 2 at 01:19 CST (+10m): slides wake_until to 01:49 CST without resetting awake_minutes or interruptions.
        t2 = t1 + timedelta(minutes=10)
        self.clock.set(t2)
        res2 = app.life_runtime.notify_active_reply_wakeup(context, t2, grace_minutes=30)
        self.assertTrue(res2["transitioned"])
        self.assertEqual(res2["state"], "interrupted")
        self.assertEqual(res2["action"], "sleep.pause_extended")
        paused2 = app.role_life.activity(sleep_act.activity_id, owner=routine.owner)
        self.assertIs(paused2.state, State.PAUSED)
        self.assertEqual(paused2.sleep.interruptions, 1)
        self.assertEqual(paused2.sleep.wake_until, t2 + timedelta(minutes=30))
        self.assertEqual(paused2.updated_at, pause_anchor)

        # Turn 3 at 01:33 CST (+24m): slides wake_until to 02:03 CST and awake_minutes reads accurately as 24!
        t3 = t1 + timedelta(minutes=24)
        self.clock.set(t3)
        res3 = app.life_runtime.notify_active_reply_wakeup(context, t3, grace_minutes=30)
        self.assertTrue(res3["transitioned"])
        self.assertEqual(res3["action"], "sleep.pause_extended")
        read_t3 = app.role_state.body_clock.read(context, now=t3)
        self.assertEqual(read_t3["state"], "interrupted")
        self.assertEqual(read_t3["awake_minutes"], 24)

        # At 01:39:46 CST (original wake_until), resume_due MUST NOT force re-sleep mid-chat!
        old_deadline = t1 + timedelta(minutes=30, seconds=1)
        self.assertEqual(app.role_state.body_clock.resume_due(context, observed_at=old_deadline), ())
        still_paused = app.role_life.activity(sleep_act.activity_id, owner=routine.owner)
        self.assertIs(still_paused.state, State.PAUSED)

        # Stale/out-of-order reply earlier than pause anchor is a safe noop.
        self.assertIsNone(
            app.role_state.body_clock.extend_pause_if_active_chat(
                context, t1 - timedelta(minutes=1), 30
            )
        )

        # Bounded safety cap: replies beyond pause_anchor + MAX_ACTIVE_CHAT_PAUSE_MINUTES cap wake_until.
        cap_at = pause_anchor + timedelta(minutes=MAX_ACTIVE_CHAT_PAUSE_MINUTES)
        late_reply = cap_at - timedelta(minutes=10)
        self.clock.set(late_reply)
        res_cap = app.life_runtime.notify_active_reply_wakeup(context, late_reply, grace_minutes=30)
        self.assertTrue(res_cap["transitioned"])
        capped = app.role_life.activity(sleep_act.activity_id, owner=routine.owner)
        self.assertEqual(capped.sleep.wake_until, cap_at)

        # Further replies after hitting the cap return noop so a forgotten/endless session settles.
        after_cap_reply = cap_at - timedelta(minutes=2)
        res_noop = app.life_runtime.notify_active_reply_wakeup(context, after_cap_reply, grace_minutes=30)
        self.assertFalse(res_noop["transitioned"])
        self.assertEqual(res_noop["action"], "noop")

        # After silence past wake_until, resume_due cleanly resumes sleep.
        resumed = app.role_state.body_clock.resume_due(context, observed_at=cap_at + timedelta(seconds=1))
        self.assertEqual(len(resumed), 1)
        self.assertIs(resumed[0].state, State.ACTIVE)

    async def test_paused_sleep_finishes_cleanly_on_explicit_awake_reply(self):
        host, app, context, manager = self.setup_state()
        self.configure(manager, enabled=True)
        await self.start(host)
        self.grant(context.actor, context.scope, "role.life.run")
        self.grant(context.actor, context.scope, "role.life.read")

        sleep_start = datetime(2026, 12, 24, 16, 33, tzinfo=timezone.utc)
        self.clock.set(sleep_start)
        routine = app.life_runtime.bind(context, "测试角色")
        sleep_act = routine.start_sleep("daily-sleep-explicit", 480, sleep_kind="night")

        t1 = sleep_start + timedelta(minutes=30)
        self.clock.set(t1)
        app.life_runtime.notify_active_reply_wakeup(context, t1, grace_minutes=30)
        self.assertIs(app.role_life.activity(sleep_act.activity_id, owner=routine.owner).state, State.PAUSED)

        t2 = t1 + timedelta(minutes=10)
        self.clock.set(t2)
        res = app.life_runtime.notify_active_reply_wakeup(context, t2, explicit_awake=True)
        self.assertTrue(res["transitioned"])
        self.assertEqual(res["state"], "awake")
        self.assertEqual(res["action"], "sleep.wake")
        self.assertIs(app.role_life.activity(sleep_act.activity_id, owner=routine.owner).state, State.COMPLETED)

    async def test_group_context_never_extends_paused_private_sleep(self):
        host, app, context, manager = self.setup_state()
        self.configure(manager, enabled=True)
        await self.start(host)
        self.grant(context.actor, context.scope, "role.life.run")
        self.grant(context.actor, context.scope, "role.life.read")

        sleep_start = datetime(2026, 12, 24, 16, 33, tzinfo=timezone.utc)
        self.clock.set(sleep_start)
        routine = app.life_runtime.bind(context, "测试角色")
        sleep_act = routine.start_sleep("daily-sleep-group-guard", 480, sleep_kind="night")

        # Private chat interrupts night sleep -> PAUSED with initial wake_until.
        t1 = sleep_start + timedelta(minutes=30)
        self.clock.set(t1)
        res1 = app.life_runtime.notify_active_reply_wakeup(context, t1, grace_minutes=30)
        self.assertTrue(res1["transitioned"])
        paused = app.role_life.activity(sleep_act.activity_id, owner=routine.owner)
        self.assertIs(paused.state, State.PAUSED)
        original_wake_until = paused.sleep.wake_until
        original_revision = paused.revision

        # Build a GROUP context for the same role.
        group_scope = ScopeRef(
            context.scope.installation_id,
            context.scope.platform,
            ScopeKind.GROUP,
            "group-sleep-guard",
            context.scope.bot_id,
            context.scope.account_id,
            "conv-group-sleep-guard",
            "sess-group-sleep-guard",
        )
        group_ctx = TaskContext(
            context.actor,
            RoleBinding(group_scope, context.role_binding.role, 1),
            AudienceRef(group_scope, (context.actor.subject,)),
        )

        # Group reply while private sleep is PAUSED must NOT extend wake_until or finish sleep.
        t2 = t1 + timedelta(minutes=15)
        self.clock.set(t2)
        direct_ext = app.role_state.body_clock.extend_pause_if_active_chat(group_ctx, t2, 30)
        self.assertIsNone(direct_ext)
        res_group = app.life_runtime.notify_active_reply_wakeup(group_ctx, t2, grace_minutes=30)
        self.assertFalse(res_group["transitioned"])
        self.assertEqual(res_group["action"], "noop")
        after = app.role_life.activity(sleep_act.activity_id, owner=routine.owner)
        self.assertIs(after.state, State.PAUSED)
        self.assertEqual(after.revision, original_revision)
        self.assertEqual(after.sleep.wake_until, original_wake_until)

    async def test_intervention_maintenance_preserves_recent_assistant_replies_and_mid_chat_lease(self):
        from companion_v2.conversation.native_observations import NativeConversationObservations

        host, app, context, manager = self.setup_state()
        self.configure(manager, enabled=True)
        await self.start(host)
        self.grant(context.actor, context.scope, "role.state.maintain")
        self.grant(context.actor, context.scope, "role.state.read")
        self.grant(context.actor, context.scope, "role.state.intervene")
        self.grant(context.actor, context.scope, "conversation.native_input")
        self.grant(context.actor, context.scope, "conversation.native_output")
        self.grant(context.actor, context.scope, "conversation.history.read")

        t0 = datetime(2026, 12, 24, 17, 10, tzinfo=timezone.utc)
        self.clock.set(t0)
        app.state_maintenance.bind(context, "测试角色")
        obs = NativeConversationObservations(app.messages)

        # Record 3 active late-night turns across 24 minutes (01:10, 01:20, 01:34 CST).
        for idx, offset in enumerate((0, 10, 23), start=1):
            at = t0 + timedelta(minutes=offset)
            self.clock.set(at)
            native_input = NS(
                route=NS(scope=context.scope),
                principal=context.actor.principal,
                role=context.role_binding.role,
                recipients=context.audience,
                event_id=f"ev-u-{idx}",
                text=f"第{idx}轮还没睡呢，帮我看个链接",
                instruction="测试角色",
                at=at,
                images=(),
                audios=(),
                videos=(),
                files=(),
                forwards=(),
                observation_media_counts=(),
            )
            obs.capture_input(context, native_input, turn_id=f"turn-{idx}")
            obs.capture_output(
                context,
                turn_id=f"turn-{idx}",
                event_id=f"ev-a-{idx}",
                text=f"第{idx}轮收到，我正拿着手机看呢",
                at=at + timedelta(seconds=15),
                state="send_returned",
            )

        run_at = t0 + timedelta(minutes=24)
        self.clock.set(run_at)
        captured_requests = []

        async def fake_model(envelope):
            captured_requests.append(envelope.original)
            return answered(
                encode(
                    state_data(
                        energy=48,
                        sleep="夜里醒着聊了一会儿",
                        busy="正拿着手机陪对方聊着",
                        presence="拿着手机聊天",
                        mood="清醒平和",
                    )
                )
            )

        self.model_behavior = fake_model
        res = await app.state_maintenance.run(context, "测试角色", "int-mid-chat-1", intervention=True)
        self.assertEqual(res["state"], "succeeded", res)
        self.assertTrue(captured_requests)

        req = captured_requests[-1]
        basis_mat = next(m for m in req.context.materials if m.purpose == "maintenance_basis")
        basis_doc = json.loads(basis_mat.payload)
        self.assertGreaterEqual(len(basis_doc["recent_assistant_replies"]), 3)
        self.assertLessEqual(len(basis_doc["recent_assistant_replies"]), 6)
        self.assertIn("mid_chat_routine_lease", basis_doc)
        self.assertEqual(basis_doc["mid_chat_routine_lease"]["kind"], "mid_chat_routine_lease")
        self.assertIn("active_chat_window", basis_doc)
        self.assertGreaterEqual(basis_doc["active_chat_window"]["span_minutes"], 20)
        self.assertGreaterEqual(basis_doc["active_chat_window"]["turn_count"], 3)
        self.assertIn("mid_chat_routine_lease", req.user_instruction)
        self.assertIn("不要将 busy 或 presence 改写成已放下手机", req.user_instruction)


class InterruptedProjectionAndHumanizedTests(unittest.TestCase):
    def test_interrupted_sleep_text_graduates_by_awake_minutes_and_stops_is_sleepy_after_20m(self):
        base = {"state": "saved", "values": {"energy": 55, "mood": "平稳"}}

        # <= 5m: still freshly woken up and sleepy
        for mins in (0, 5):
            sim = {**base, "sleep_execution": {"state": "interrupted", "awake_minutes": mins}}
            self.assertEqual(humanized._sleep_execution_text(sim), "睡眠刚被唤醒，人还有点困意")
            self.assertTrue(humanized.is_sleepy(sim))
            early = {**base, "sleep_execution": {"state": "interrupted", "awake_minutes": mins, "early_interruptions": 1}}
            self.assertEqual(humanized._sleep_execution_text(early), "刚入睡不久被唤醒，人还有点迷糊")
            self.assertTrue(humanized.is_sleepy(early))

        # 6..20m: waking up, still moderately sleepy
        for mins in (6, 12, 20):
            sim = {**base, "sleep_execution": {"state": "interrupted", "awake_minutes": mins, "early_interruptions": 1}}
            self.assertEqual(humanized._sleep_execution_text(sim), "夜里醒了一会儿，人已经清醒些")
            self.assertTrue(humanized.is_sleepy(sim))

        # > 20m: extended active chat awake, no longer freshly woken or sleepy!
        for mins in (21, 24, 45):
            sim = {**base, "sleep_execution": {"state": "interrupted", "awake_minutes": mins, "early_interruptions": 1}}
            self.assertEqual(
                humanized._sleep_execution_text(sim),
                f"夜里已经醒着聊了一阵（约 {mins} 分钟），不再是刚被吵醒的状态",
            )
            self.assertFalse(humanized.is_sleepy(sim))

    def test_foreground_projection_preserves_awake_minutes_for_interrupted_sleep(self):
        self.assertIn("awake_minutes", _FOREGROUND_ACTIVE_SLEEP_KEYS)
        raw = {
            "state": "saved",
            "revision": 42,
            "values": {"energy": 50, "mood": "平稳"},
            "sleep_execution": {
                "state": "interrupted",
                "timezone": "Asia/Shanghai",
                "slept_minutes": 37,
                "awake_minutes": 24,
                "sleep_pressure": 100,
                "early_interruptions": 1,
                "workload_score": 18,
            },
        }
        slim = slim_foreground_simulation(raw)
        self.assertEqual(slim["sleep_execution"]["state"], "interrupted")
        self.assertEqual(slim["sleep_execution"]["awake_minutes"], 24)
        self.assertNotIn("workload_score", slim["sleep_execution"])

        embodied = EmbodiedProseStateProjectionPolicy().project(raw)
        self.assertEqual(embodied["sleep_execution"]["awake_minutes"], 24)
        self.assertIn("不再是刚被吵醒的状态", embodied["embodied_prose"])

        # Sleeping state does not expose awake_minutes in slim foreground projection.
        raw_sleeping = {
            **raw,
            "sleep_execution": {**raw["sleep_execution"], "state": "sleeping", "awake_minutes": 0},
        }
        self.assertNotIn("awake_minutes", slim_foreground_simulation(raw_sleeping)["sleep_execution"])


class CoreReplyObservationsSelfUtteranceTests(unittest.IsolatedAsyncioTestCase):
    async def test_send_returned_records_self_utterance_alongside_active_reply_wakeup(self):
        with tempfile.TemporaryDirectory(prefix="obs-utter-") as tmp:
            runtime = StorageRuntime.open(data_root=Path(tmp), installation_id="inst-w8")
            try:
                _scope, _role, _user, _actor, ctx = _make_scope_and_actor()
                at = datetime(2026, 12, 24, 17, 20, tzinfo=timezone.utc)
                wakeup_calls = []
                app = NS(
                    runtime=runtime,
                    messages=NS(runtime=runtime, tasks=None),
                    state_maintenance=NS(_input_epochs={}),
                    tools=NS(semantic=None),
                    notify=lambda: None,
                )
                session = NS(
                    runtime=runtime,
                    application=app,
                    now=lambda: at,
                    authorize=lambda _ctx: None,
                    notify_active_reply_wakeup=lambda c, now=None: wakeup_calls.append((c.key, now)),
                )
                observations = CoreReplyObservations(session)
                observations.owner = NS(capture_output=lambda *a, **k: "obs-1")

                prepared = {
                    "context": ctx,
                    "turn_id": "turn-obs-1",
                    "event_id": "ev-obs-1",
                    "text": "睡了吗",
                }
                # output_observed does NOT write self utterance yet
                task_obs = observations.output(prepared, "还没呢，刚点开链接", state="output_observed")
                await task_obs
                self.assertEqual(read_recent_self_utterances(runtime, ctx, now=at), ())
                self.assertEqual(wakeup_calls, [])

                # send_returned records both wakeup notification and self utterance
                task_sent = observations.output(prepared, "还没呢，刚点开链接", state="send_returned")
                await task_sent
                self.assertEqual(len(wakeup_calls), 1)
                utterances = read_recent_self_utterances(runtime, ctx, now=at + timedelta(minutes=1))
                self.assertEqual(len(utterances), 1)
                self.assertEqual(utterances[0]["text"], "还没呢，刚点开链接")
                self.assertEqual(utterances[0]["scope_kind"], "private")
            finally:
                runtime.close()


class PrivateChatSemanticSomaticElisionTests(unittest.TestCase):
    def _sleep_details(
        self,
        *,
        rev: int,
        awake_minutes: int,
        presence: str,
        prose: str,
        sleep_state: str = "interrupted",
        energy: int = 45,
        room: str = "卧室",
    ):
        return {
            "companion_background": {
                "sections": [
                    {
                        "title": "角色当前状态",
                        "materials": [
                            {
                                "kind": "role_state",
                                "content": {
                                    "simulation": {
                                        "state": "saved",
                                        "revision": rev,
                                        "sleep_execution": {
                                            "state": sleep_state,
                                            "awake_minutes": awake_minutes,
                                        },
                                        "values": {
                                            "energy": energy,
                                            "sleep_level": "sleepy" if sleep_state == "interrupted" else "awake",
                                            "busy_level": "free",
                                            "room_category": "bedroom" if room == "卧室" else "living_room",
                                            "presence": presence,
                                            "mood": prose,
                                        },
                                    }
                                },
                            }
                        ],
                    }
                ]
            },
            "conversation": {
                "local_calendar_context": {
                    "local_date": "2026-12-25",
                    "weekday": "周五",
                    "local_time": "01:20",
                    "period": "凌晨",
                    "timezone": "Asia/Shanghai",
                }
            },
            "world_location": {"room": room},
        }

    def test_private_chat_elides_repeated_sleep_somatic_prose_across_rev_and_presence_churn(self):
        app = NS()
        scope, _role, _user, _actor, ctx = _make_scope_and_actor()
        ev = NS(unified_msg_origin="aiocqhttp:FriendMessage:u-1")
        base = datetime(2026, 12, 24, 17, 10, tzinfo=timezone.utc)

        # Turn 1 (awake_minutes=8, rev=1773): first turn renders [身心体感] once.
        d1 = self._sleep_details(rev=1773, awake_minutes=8, presence="被窝里看手机", prose="夜里醒了一会儿，人还有点懒")
        out1, m1 = apply_zone_c_state_delta(
            d1,
            event=ev,
            request=NS(conversation=NS(cid="cid-p1"), contexts=[{}] * 2),
            prepared={"context": ctx, "channel": "private", "turn_id": "pt-1"},
            application=app,
            now=base,
            persisted_in_history=False,
        )
        self.assertFalse(m1["role_state_somatic_elided"])
        scene1 = render_companion_scene(out1, elide_somatic=m1["role_state_somatic_elided"])
        self.assertIn("[身心体感]", scene1)

        # Turn 2 (rev bumped 1773->1774, presence reworded, same waking band 12m): elided cleanly!
        d2 = self._sleep_details(rev=1774, awake_minutes=12, presence="手机放枕边闭眼养神", prose="重新缩回被窝养神")
        out2, m2 = apply_zone_c_state_delta(
            d2,
            event=ev,
            request=NS(conversation=NS(cid="cid-p1"), contexts=[{}] * 4),
            prepared={"context": ctx, "channel": "private", "turn_id": "pt-2"},
            application=app,
            now=base + timedelta(minutes=4),
            persisted_in_history=False,
        )
        self.assertTrue(m2["role_state_somatic_elided"])
        scene2 = render_companion_scene(out2, elide_somatic=m2["role_state_somatic_elided"])
        self.assertNotIn("[身心体感]", scene2)
        self.assertNotIn("缩回被窝", scene2)
        self.assertIn("[当前在场] 卧室", scene2)

        # Turn 3 (awake_minutes crosses >20m -> 24m, band changes waking -> awake_long): surfaces fresh once!
        d3 = self._sleep_details(rev=1775, awake_minutes=24, presence="靠床头聊着", prose="夜里已经醒着聊了一阵，脑子清楚多了")
        out3, m3 = apply_zone_c_state_delta(
            d3,
            event=ev,
            request=NS(conversation=NS(cid="cid-p1"), contexts=[{}] * 6),
            prepared={"context": ctx, "channel": "private", "turn_id": "pt-3"},
            application=app,
            now=base + timedelta(minutes=16),
            persisted_in_history=False,
        )
        self.assertFalse(m3["role_state_somatic_elided"])
        scene3 = render_companion_scene(out3, elide_somatic=m3["role_state_somatic_elided"])
        self.assertIn("[身心体感]", scene3)
        self.assertIn("醒着聊了一阵", scene3)

        # Turn 4 (rev=1776, awake_minutes=26, still awake_long band): elides again!
        d4 = self._sleep_details(rev=1776, awake_minutes=26, presence="靠枕上看消息", prose="夜里聊着天")
        out4, m4 = apply_zone_c_state_delta(
            d4,
            event=ev,
            request=NS(conversation=NS(cid="cid-p1"), contexts=[{}] * 8),
            prepared={"context": ctx, "channel": "private", "turn_id": "pt-4"},
            application=app,
            now=base + timedelta(minutes=18),
            persisted_in_history=False,
        )
        self.assertTrue(m4["role_state_somatic_elided"])

        # Turn 5: explicit opt-out via presentation_settings disables private elision cleanly.
        out5, m5 = apply_zone_c_state_delta(
            d4,
            event=ev,
            request=NS(conversation=NS(cid="cid-p1"), contexts=[{}] * 10),
            prepared={
                "context": ctx,
                "channel": "private",
                "turn_id": "pt-5",
                "presentation_settings": {"private_zone_c_somatic_elision_enabled": False},
            },
            application=app,
            now=base + timedelta(minutes=20),
            persisted_in_history=False,
        )
        self.assertFalse(m5["role_state_somatic_elided"])


class FollowUserTimezoneUnificationTests(unittest.TestCase):
    def test_follow_user_propagates_effective_timezone_to_planning_and_calendar(self):
        with tempfile.TemporaryDirectory(prefix="tz-unify-") as tmp:
            runtime = StorageRuntime.open(data_root=Path(tmp), installation_id="inst-w8")
            try:
                _scope, role, _user, _actor, ctx = _make_scope_and_actor()
                now = datetime(2026, 12, 24, 17, 33, tzinfo=timezone.utc)
                inst = ctx.scope.installation_id

                _write_cfg(
                    ContactConfigurationOwner(runtime),
                    ConfigTarget(inst, ConfigLayer.INSTALLATION),
                    contact_fields(),
                    {CONTACT_GROUP + ".quiet_timezone": "Asia/Shanghai"},
                    at=now,
                )
                _write_cfg(
                    LifeConfigurationOwner(runtime),
                    ConfigTarget(inst, ConfigLayer.ROLE, role, bot_id=ctx.scope.bot_id),
                    life_fields(),
                    {
                        LIFE_GROUP + ".timezone_mode": "follow_user",
                        LIFE_GROUP + ".timezone": "Europe/Vienna",
                        LIFE_GROUP + ".sleep_timezone": "Europe/Vienna",
                    },
                    at=now,
                )
                _write_cfg(
                    StateConfigurationOwner(runtime),
                    ConfigTarget(inst, ConfigLayer.ROLE, role, bot_id=ctx.scope.bot_id),
                    state_fields(),
                    {STATE_GROUP + ".planning_timezone": "Europe/Vienna"},
                    at=now,
                )

                resolved, policy = effective_sleep_settings(
                    runtime,
                    ctx,
                    {
                        "timezone_mode": "follow_user",
                        "timezone": "Europe/Vienna",
                        "sleep_timezone": "Europe/Vienna",
                        "planning_timezone": "Europe/Vienna",
                        "calendar_timezone": "Europe/Vienna",
                    },
                )
                self.assertEqual(policy.effective_mode, "follow_user")
                self.assertEqual(resolved["sleep_timezone"], "Asia/Shanghai")
                self.assertEqual(resolved["timezone"], "Asia/Shanghai")
                self.assertEqual(resolved["planning_timezone"], "Asia/Shanghai")
                self.assertEqual(resolved["calendar_timezone"], "Asia/Shanghai")
                self.assertEqual(effective_planning_timezone(runtime, "Europe/Vienna", context=ctx), "Asia/Shanghai")
                self.assertEqual(effective_conversation_timezone(runtime, "Europe/Vienna", context=ctx), "Asia/Shanghai")

                # Dict-only call without runtime also propagates when timezone_mode == "follow_user".
                dict_resolved, dict_policy = effective_sleep_settings(
                    None,
                    None,
                    {
                        "timezone_mode": "follow_user",
                        "timezone": "Europe/Vienna",
                        "sleep_timezone": "Europe/Vienna",
                        "planning_timezone": "Europe/Vienna",
                        "calendar_timezone": "Europe/Vienna",
                    },
                    user_timezone="Asia/Shanghai",
                )
                self.assertEqual(dict_policy.effective_mode, "follow_user")
                self.assertEqual(dict_resolved["timezone"], "Asia/Shanghai")
                self.assertEqual(dict_resolved["planning_timezone"], "Asia/Shanghai")
                self.assertEqual(dict_resolved["calendar_timezone"], "Asia/Shanghai")

                # Explicit role_city mode preserves Europe/Vienna overrides untouched.
                _write_cfg(
                    LifeConfigurationOwner(runtime),
                    ConfigTarget(inst, ConfigLayer.ROLE, role, bot_id=ctx.scope.bot_id),
                    life_fields(),
                    {LIFE_GROUP + ".timezone_mode": "role_city"},
                    at=now + timedelta(seconds=1),
                )
                city_resolved, city_policy = effective_sleep_settings(
                    runtime,
                    ctx,
                    {
                        "timezone_mode": "role_city",
                        "timezone": "Europe/Vienna",
                        "sleep_timezone": "Europe/Vienna",
                        "planning_timezone": "Europe/Vienna",
                        "calendar_timezone": "Europe/Vienna",
                    },
                )
                self.assertEqual(city_policy.effective_mode, "role_city")
                self.assertEqual(city_resolved["sleep_timezone"], "Europe/Vienna")
                self.assertEqual(city_resolved["planning_timezone"], "Europe/Vienna")
                self.assertEqual(city_resolved["calendar_timezone"], "Europe/Vienna")
            finally:
                runtime.close()


class DateBoundOpenLoopExpiryTests(unittest.TestCase):
    def test_open_item_expiry_caps_unscheduled_date_bound_memo_to_deadline_plus_grace(self):
        created = datetime(2026, 12, 2, 10, 0, tzinfo=timezone.utc)
        text = "酒店只保留房型到下周一（2026-12-07），记得确认"
        deadline = extract_explicit_deadline(text, created_at=created)
        self.assertEqual(deadline, datetime(2026, 12, 8, 0, 0, tzinfo=timezone.utc))

        expiry = open_item_expiry(created, None, 0, text=text)
        self.assertEqual(expiry, deadline + OPEN_ITEM_AFTER_DUE_GRACE)
        self.assertLess(expiry, created + OPEN_ITEM_TTL)

        # Date range uses the later end deadline (2026-12-07, not 2026-12-05).
        range_deadline = extract_explicit_deadline("2026-12-05 到 2026-12-07 期间确认", created_at=created)
        self.assertEqual(range_deadline, datetime(2026, 12, 8, 0, 0, tzinfo=timezone.utc))

        # Historical / same-day dates are ignored and keep full 30-day TTL.
        self.assertIsNone(extract_explicit_deadline("2026-12-02 问了客服还没回", created_at=created))
        self.assertIsNone(extract_explicit_deadline("2025-08-19 买的东西还在修", created_at=created))
        self.assertEqual(
            open_item_expiry(created, None, 0, text="2025-08-19 买的东西还在修"),
            created + OPEN_ITEM_TTL,
        )

        # Far-future date without Schedule never extends past default 30-day OPEN_ITEM_TTL.
        self.assertEqual(
            open_item_expiry(created, None, 0, text="计划 2027-03-01 去旅行"),
            created + OPEN_ITEM_TTL,
        )

        # Chinese date format supported and invalid dates safely skipped.
        zh_deadline = extract_explicit_deadline("截止 2026年12月7日，顺便忽略 2026-02-30", created_at=created)
        self.assertEqual(zh_deadline, datetime(2026, 12, 8, 0, 0, tzinfo=timezone.utc))

    def test_memo_expired_catches_persisted_date_bound_memo_and_respects_explicit_reopen(self):
        scope, role, user, actor, _ctx = _make_scope_and_actor()
        target = AgendaTarget(scope, role, user)
        created = datetime(2026, 12, 2, 10, 0, tzinfo=timezone.utc)
        persisted = Memo(
            memo_id="memo-hotel-hold",
            target=target,
            revision=1,
            state="active",
            title="确认酒店房型",
            body="只保留房型到下周一（2026-12-07）",
            pinned=False,
            schedule=None,
            sequence=0,
            completion_count=0,
            creator=actor,
            purpose="open_loop",
            expires_at=created + OPEN_ITEM_TTL,  # 2027-01-01 as stored before fix
            created_at=created,
        )
        # Before deadline + 7d grace (2026-12-14): still active
        self.assertFalse(persisted.expired(datetime(2026, 12, 14, 12, 0, tzinfo=timezone.utc)))
        # Past deadline + 7d grace (2026-12-25): expired!
        self.assertTrue(persisted.expired(datetime(2026, 12, 25, 1, 33, tzinfo=timezone.utc)))

        # Explicitly reopened memo with expires_at beyond original created_at + 30d stays active!
        reopened = Memo(
            memo_id="memo-hotel-hold",
            target=target,
            revision=2,
            state="active",
            title="确认酒店房型",
            body="只保留房型到下周一（2026-12-07）",
            pinned=False,
            schedule=None,
            sequence=0,
            completion_count=0,
            creator=actor,
            purpose="open_loop",
            expires_at=datetime(2027, 1, 24, 10, 0, tzinfo=timezone.utc),
            created_at=created,
        )
        self.assertFalse(reopened.expired(datetime(2026, 12, 25, 1, 33, tzinfo=timezone.utc)))


class BskReadOnlyToolWhitelistTests(unittest.TestCase):
    def test_real_readonly_bsk_tools_preserved_and_dead_or_mutating_ones_excluded(self):
        for real_tool in ("bsk_session", "bsk_page", "bsk_inspect"):
            self.assertTrue(is_lean_preserved_host_tool(real_tool), real_tool)
            self.assertIn(real_tool, WEB_READONLY_EXACT)
            allowed, category, _reason = classify_readonly_tool(real_tool)
            self.assertTrue(allowed, real_tool)
            self.assertEqual(category, "web", real_tool)

        for dead_or_mutating in ("bsk_search", "bsk_fetch", "bsk_interact", "bsk_tabs", "bsk_debug"):
            self.assertFalse(is_lean_preserved_host_tool(dead_or_mutating), dead_or_mutating)
            self.assertNotIn(dead_or_mutating, WEB_READONLY_EXACT)
            allowed, _category, _reason = classify_readonly_tool(dead_or_mutating)
            self.assertFalse(allowed, dead_or_mutating)


if __name__ == "__main__":
    unittest.main()
