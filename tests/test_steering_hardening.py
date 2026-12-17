"""Targeted regression tests for pre-first-token steering hardening and guardrails."""

from __future__ import annotations

import asyncio
from contextlib import nullcontext
from datetime import datetime, timezone
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from tests import test_astrbot_staging_host as _host_import  # noqa: F401 - Establish AstrBot SDK path & isolation.

from astrbot.core.message.components import Plain
from astrbot.core.message.message_event_result import MessageChain

from astrbot_host.core_reply import CORE_REPLY_CONTEXT_EXTRA
from astrbot_host.core_reply_steering import (
    PreFirstTokenSteeringCoordinator,
    SteeringBlockReason,
    apply_steered_merged_text_to_event,
    finish_steering_turn,
    is_steering_aborted,
    mark_steering_side_effect_executed,
)
from companion_v2.execution.models import SideEffect, TaskContext, TaskError
from companion_v2.foundation.refs import AudienceRef, ScopeKind, ScopeRef, SubjectKind, SubjectRef
from companion_v2.identity_policy.models import AuthenticatedHostPrincipal, ResolvedIdentity, RoleBinding


NOW = datetime(2026, 12, 17, 10, 0, tzinfo=timezone.utc)


def _make_context(
    *,
    role_id: str = "role-default",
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


class SteeringHardeningTests(unittest.IsolatedAsyncioTestCase):
    async def test_core_reply_context_extra_key_enforces_first_bubble_lock_and_abort_flag(self):
        coordinator = PreFirstTokenSteeringCoordinator()
        core = {"send_attempts": 1, "send_returns": 0}
        ev1 = _make_event(text="帮我发图", extras={CORE_REPLY_CONTEXT_EXTRA: core})
        coordinator.begin_turn(
            "scope:private:u-1",
            turn_id="turn-1",
            channel="private",
            speaker_id="u-1",
            initial_text="帮我发图",
            event=ev1,
            event_id="e-1",
        )
        # Canonical CORE_REPLY_CONTEXT_EXTRA send_attempts=1 locks Guardrail 1.
        blocked = coordinator.try_interrupt(
            "scope:private:u-1",
            sender_id="u-1",
            text="换个风格",
            event_id="e-2",
        )
        self.assertFalse(blocked.interrupted)
        self.assertEqual(blocked.block_reason, SteeringBlockReason.FIRST_BUBBLE_EMITTED)

        # Fresh turn with send_attempts=0: interrupt writes _steering_aborted onto canonical core dict.
        core2 = {"send_attempts": 0, "send_returns": 0}
        ev2 = _make_event(text="帮我查 Python 报错", extras={CORE_REPLY_CONTEXT_EXTRA: core2})
        coordinator.begin_turn(
            "scope:group:g-1",
            turn_id="turn-2",
            channel="group",
            speaker_id="u-alice",
            initial_text="帮我查 Python 报错",
            event=ev2,
            event_id="e-10",
        )
        ev3 = _make_event(text="是 3.13 版本的")
        decision = coordinator.try_interrupt(
            "scope:group:g-1",
            sender_id="u-alice",
            text="是 3.13 版本的",
            event_id="e-11",
            event=ev3,
        )
        self.assertTrue(decision.interrupted)
        self.assertTrue(core2.get("_steering_aborted"))
        self.assertEqual(core2.get("_steering_merged_text"), "帮我查 Python 报错\n是 3.13 版本的")
        self.assertTrue(is_steering_aborted(ev2))

        # Pending rerun survives ev2 finish_turn and hands off into begin_rerun with interrupt_count=1.
        finish_steering_turn(ev2)
        pending = coordinator.consume_pending_rerun("scope:group:g-1", event_id="e-11", event=ev3)
        self.assertIsNotNone(pending)
        rerun = coordinator.begin_rerun(pending, event=ev3, event_id="e-11")
        self.assertEqual(rerun.interrupt_count, 1)
        self.assertEqual(rerun.merged_text, "帮我查 Python 报错\n是 3.13 版本的")
        apply_steered_merged_text_to_event(ev3, rerun.merged_text)
        self.assertEqual(ev3.message_str, "帮我查 Python 报错\n是 3.13 版本的")
        self.assertEqual(ev3.message_obj.message[0].text, "帮我查 Python 报错\n是 3.13 版本的")

        # Turn 3 cannot interrupt the rerun (Guardrail 3 max_interrupts=1 preserved).
        d3 = coordinator.try_interrupt(
            "scope:group:g-1",
            sender_id="u-alice",
            text="还有一行日志",
            event_id="e-12",
        )
        self.assertFalse(d3.interrupted)
        self.assertEqual(d3.block_reason, SteeringBlockReason.MAX_INTERRUPTS_REACHED)

        # Completing ev3 clears the active handle completely (zero handle leak).
        self.assertTrue(finish_steering_turn(ev3))
        self.assertIsNone(coordinator.active_turn("scope:group:g-1"))

    async def test_mark_side_effect_accepts_tool_name_and_locks_guardrail_2(self):
        coordinator = PreFirstTokenSteeringCoordinator()
        ev = _make_event(text="戳我一下", extras={CORE_REPLY_CONTEXT_EXTRA: {}})
        coordinator.begin_turn(
            "scope:private:u-2",
            turn_id="turn-se",
            channel="private",
            speaker_id="u-2",
            initial_text="戳我一下",
            event=ev,
            event_id="e-se-1",
        )
        self.assertTrue(
            mark_steering_side_effect_executed(
                ev,
                tool_name="interaction.poke",
                side_effect=SideEffect.MESSAGE_DELIVERY,
                effect="unknown",
            )
        )
        decision = coordinator.try_interrupt(
            "scope:private:u-2",
            sender_id="u-2",
            text="算了别戳",
            event_id="e-se-2",
        )
        self.assertFalse(decision.interrupted)
        self.assertEqual(decision.block_reason, SteeringBlockReason.SIDE_EFFECT_TOOL_EXECUTED)
        self.assertIn("interaction.poke", decision.side_effect_actions)

    async def test_native_send_and_phone_task_lock_steering_barriers(self):
        from astrbot_host.core_reply_native_send import _CurrentReplyContext
        from astrbot_host.core_reply_tools import CoreReplyToolSession

        coordinator = PreFirstTokenSteeringCoordinator()
        core_state = {
            "prepared": {"channel": "private"},
            "send_attempts": 0,
            "send_returns": 0,
            "send_failed": 0,
            "send_unknown": 0,
            "_authorize_delivery": AsyncMock(),
            "_notify_sent": MagicMock(),
            "_native_send_outcomes": {},
        }
        ev = _make_event(text="发个消息", extras={CORE_REPLY_CONTEXT_EXTRA: core_state})
        coordinator.begin_turn(
            "scope:private:u-send",
            turn_id="turn-send-1",
            channel="private",
            speaker_id="u-send",
            initial_text="发个消息",
            event=ev,
            event_id="ev-s-1",
        )
        # Interrupt before send -> _CurrentReplyContext refuses delivery via claim_steering_first_bubble.
        d = coordinator.try_interrupt(
            "scope:private:u-send",
            sender_id="u-send",
            text="等下别发",
            event_id="ev-s-2",
        )
        self.assertTrue(d.interrupted)
        fake_tool = NS(
            _event=ev,
            _state=core_state,
            _origin=ev.unified_msg_origin,
            _submit=None,
            name="send_message_to_user",
            assert_current=lambda: None,
            observe=lambda *a, **kw: None,
        )
        sender_ctx = _CurrentReplyContext(NS(send_message=AsyncMock(return_value=True)), fake_tool, "hi")
        with self.assertRaises(TaskError) as err:
            await sender_ctx._send_message(ev.unified_msg_origin, MessageChain(chain=[Plain("hi")]))
        self.assertEqual(err.exception.code, "steering_aborted")
        self.assertEqual(core_state["send_attempts"], 0)

        # Fresh turn: _phone_task marks Guardrail 2 side-effect before service.create.
        ev_phone = _make_event(text="帮我操作手机", extras={CORE_REPLY_CONTEXT_EXTRA: {}})
        coordinator.begin_turn(
            "scope:private:u-phone",
            turn_id="turn-phone-1",
            channel="private",
            speaker_id="u-phone",
            initial_text="帮我操作手机",
            event=ev_phone,
            event_id="ev-p-1",
        )
        phone_sess = object.__new__(CoreReplyToolSession)
        phone_sess.event = ev_phone
        phone_sess.context = _make_context(scope_kind=ScopeKind.PRIVATE)
        phone_sess.prepared = {"native_input": NS(text="帮我操作手机")}
        phone_sess.turn_id = "turn-phone-1"
        phone_sess.application = NS(
            phone_actions=NS(
                available=lambda ctx: True,
                create=lambda *a, **kw: {"id": "pt-1", "state": "queued"},
            )
        )
        phone_res = phone_sess._phone_task("phone.task.start", {"goal": "打开天气"})
        self.assertEqual(phone_res["state"], "queued")
        blocked = coordinator.try_interrupt(
            "scope:private:u-phone",
            sender_id="u-phone",
            text="顺便查明天",
            event_id="ev-p-2",
        )
        self.assertFalse(blocked.interrupted)
        self.assertEqual(blocked.block_reason, SteeringBlockReason.SIDE_EFFECT_TOOL_EXECUTED)
        self.assertIn("phone.task.start", blocked.side_effect_actions)

    async def test_prepare_group_never_steers_on_silent_or_sleep_mute_and_steers_after_admission(self):
        from astrbot_host.group_settings import GroupTarget
        from astrbot_host.multi_session import MultiHostSession
        from companion_v2.foundation.outcome import Outcome

        ctx = _make_context(scope_kind=ScopeKind.GROUP, native_scope_id="g-steer-1", user_id="u-alice")
        target = GroupTarget(
            target_id="group:aiocqhttp:g-steer-1",
            platform_id="aiocqhttp",
            account_id="bot-acc-1",
            bot_id="bot-1",
            group_id="g-steer-1",
        )
        coordinator = PreFirstTokenSteeringCoordinator()
        ev1_core = {"send_attempts": 0, "send_returns": 0}
        ev1 = _make_event(text="@bot 帮我查报错", extras={CORE_REPLY_CONTEXT_EXTRA: ev1_core})
        coordinator.begin_turn(
            ctx.scope.key,
            turn_id="turn-group-1",
            channel="group",
            speaker_id="u-alice",
            initial_text="@bot 帮我查报错",
            event=ev1,
            event_id="ev-g-1",
        )

        candidate_return = {"value": ""}
        sleep_return = {"muted": False, "reason": "", "allow_wake": False, "sleep_source": ""}

        def _make_captured(ev_id: str, text: str, speaker: str = "u-alice"):
            return NS(
                route=NS(scope=ctx.scope),
                principal=NS(native_account_id=speaker),
                role=ctx.role_binding.role,
                instruction="persona-default",
                text=text,
                at=NOW,
                event_id=ev_id,
            )

        session = object.__new__(MultiHostSession)
        session._intake = {target.target_id: asyncio.Lock()}
        session.reply_steering = coordinator
        session.group_rhythm = None
        session.core_reply_observations = None
        session.now = lambda: NOW
        session._raw_runtime_config = lambda: {}
        session._record_platform_names = lambda *a, **kw: None
        session._record_group_standing = lambda *a, **kw: None
        session._observe_group_joke_boundary = lambda *a, **kw: None
        session._materialize_core_conversation = AsyncMock(side_effect=lambda ev, tgt, cap: cap)
        session.runtime = NS(transaction=lambda: nullcontext())
        session.authority = NS(groups=NS(select=lambda tgt, cap: ctx))
        session.group_courtesy = NS(
            observe=lambda ev, tgt: NS(unsolicited=False, facts={"reply_ids": ()}),
            needs_wakeup_settings=lambda turn: False,
        )
        captured_holder = {}
        session.bridge = NS(
            connections=NS(acquire=lambda k: "lease-1", assert_current=lambda l: None),
            capture_text_only=AsyncMock(side_effect=lambda ev, **kw: Outcome.success(captured_holder["cur"])),
            target_for_scope=lambda scope: target,
            groups=NS(personas={}),
        )
        admission_stub = NS(
            continuation_status=lambda *a, **kw: {"limit_reached": False},
            candidate=lambda *a, **kw: candidate_return["value"],
            question_reference=lambda *a, **kw: None,
            natural_view_fallback=lambda *a, **kw: False,
        )
        participation_stub = NS(
            observe_early=lambda *a, **kw: None,
            admission=admission_stub,
            high_intensity_state=lambda *a, **kw: {},
            evaluate_air_guard=lambda *a, **kw: NS(allowed=True, reason="", debt_turns=0, turns_since_bot_reply=1, inspect_probability=1.0),
            air_settings=lambda settings: {"group_high_intensity_enabled": False},
        )
        session.application = NS(
            require_running=lambda: None,
            reply_settings=NS(snapshot=lambda *a, **kw: NS(values={}, fields={})),
            tools=NS(group_participation=participation_stub),
            _core_reply_tool_executor=None,
        )

        with (
            patch("astrbot_host.multi_session.group_participation_settings", return_value={"sleep_mute_group_enabled": True, "sleep_mute_group_allow_wake": False, "enable_group_interjection": True, "mention_force_reply_enabled": False}),
            patch("astrbot_host.multi_session.group_trigger_facts", return_value={"mentioned": False, "native_wakeup": False, "mentions_others": False, "reply_ids": (), "has_image": False}),
            patch("companion_v2.role_work.life.rest_gate.group_sleep_mute_decision", side_effect=lambda *a, **kw: dict(sleep_return)),
            patch("astrbot_host.core_reply_decision.group_admission_pre_gate_active", return_value=True),
        ):
            # Case 1: reply_candidate=False (pure observation) never kills in-flight turn.
            captured_holder["cur"] = _make_captured("ev-g-obs", "路过说一句")
            out_obs = await session.prepare_group(_make_event(text="路过说一句"), target, reply_candidate=False)
            self.assertTrue(out_obs.is_success)
            self.assertFalse(is_steering_aborted(ev1))

            # Case 2: reply_candidate=True but sleep_mute=True never kills in-flight turn.
            sleep_return["muted"] = True
            sleep_return["reason"] = "sleep_mute_group"
            captured_holder["cur"] = _make_captured("ev-g-sleep", "睡着了吗")
            out_sleep = await session.prepare_group(_make_event(text="睡着了吗"), target, reply_candidate=True)
            self.assertTrue(out_sleep.is_success)
            self.assertFalse(out_sleep.value["admitted"])
            self.assertFalse(is_steering_aborted(ev1))

            # Case 3: reply_candidate=True, awake, but candidate="" never kills in-flight turn.
            sleep_return["muted"] = False
            candidate_return["value"] = ""
            captured_holder["cur"] = _make_captured("ev-g-silent", "随便聊聊")
            out_silent = await session.prepare_group(_make_event(text="随便聊聊"), target, reply_candidate=True)
            self.assertTrue(out_silent.is_success)
            self.assertFalse(out_silent.value["admitted"])
            self.assertFalse(is_steering_aborted(ev1))

            # Case 4: admitted follow-up from same speaker steers cleanly and queues pending rerun.
            candidate_return["value"] = "continuation"
            ev_follow = _make_event(text="是 3.13 版本的")
            captured_holder["cur"] = _make_captured("ev-g-follow", "是 3.13 版本的")
            out_admit = await session.prepare_group(ev_follow, target, reply_candidate=True)
            self.assertTrue(out_admit.is_success)
            self.assertTrue(out_admit.value["admitted"])
            self.assertTrue(out_admit.value["steering_decision"]["interrupted"])
            self.assertTrue(is_steering_aborted(ev1))
            pending = coordinator.consume_pending_rerun(ctx.scope.key, event_id="ev-g-follow", event=ev_follow)
            self.assertIsNotNone(pending)
            rerun = coordinator.begin_rerun(pending, event=ev_follow, event_id="ev-g-follow")
            self.assertEqual(rerun.interrupt_count, 1)
            self.assertEqual(rerun.merged_text, "@bot 帮我查报错\n是 3.13 版本的")

    async def test_guard_companion_core_delivery_clears_chain_when_steering_aborted(self):
        from tests.test_main_no_reply import ENTRY

        chain = [Plain("旧回复不该发出")]
        ev = _make_event(
            text="old",
            extras={CORE_REPLY_CONTEXT_EXTRA: {"_steering_aborted": True}},
        )
        ev.get_result = lambda: NS(chain=chain)
        plugin = object.__new__(ENTRY.PrivateCompanionV2StagingPlugin)
        with patch.object(ENTRY, "suppress_recalled_turn_history") as suppress_mock:
            await plugin.guard_companion_core_delivery(ev)
        self.assertEqual(chain, [])
        suppress_mock.assert_called_once_with(ev)

    async def test_core_reply_tracking_tool_send_trips_first_bubble_guardrail(self):
        from astrbot_host.core_reply_tracking import CORE_REPLY_TRACKING_EXTRA

        coordinator = PreFirstTokenSteeringCoordinator()
        ev = _make_event(
            text="@bot 发图",
            extras={
                CORE_REPLY_CONTEXT_EXTRA: {"send_attempts": 0, "send_returns": 0},
                CORE_REPLY_TRACKING_EXTRA: {"send_attempts": 1, "send_returns": 1},
            },
        )
        coordinator.begin_turn(
            "scope:group:g-track",
            turn_id="turn-track-1",
            channel="group",
            speaker_id="u-1",
            initial_text="@bot 发图",
            event=ev,
            event_id="e-t-1",
        )
        blocked = coordinator.try_interrupt(
            "scope:group:g-track",
            sender_id="u-1",
            text="再补充一点",
            event_id="e-t-2",
        )
        self.assertFalse(blocked.interrupted)
        self.assertEqual(blocked.block_reason, SteeringBlockReason.FIRST_BUBBLE_EMITTED)


if __name__ == "__main__":
    unittest.main()
