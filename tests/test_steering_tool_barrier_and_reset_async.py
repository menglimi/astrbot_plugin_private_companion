"""Regression tests for Steering Iron Rule 2b (active tool barrier), merge fidelity,
Laya intent floor preservation across steering reruns, and async /reset offload.
"""

from __future__ import annotations

import asyncio
from contextlib import nullcontext
from datetime import datetime, timezone
from pathlib import Path
import tempfile
import threading
import time
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, patch

from tests import test_astrbot_staging_host as _host_import  # noqa: F401 - Establish AstrBot SDK path & isolation.

from astrbot.core.message.components import At, Plain

from astrbot_host.core_reply import CORE_REPLY_CONTEXT_EXTRA
from astrbot_host.core_reply_decision import core_decision_facts
from astrbot_host.core_reply_steering import (
    PreFirstTokenSteeringCoordinator,
    SteeringBlockReason,
    SteeringPhase,
    apply_steering_intent_floor,
    format_steering_event_text,
    get_steering_handle,
    mark_steering_tool_round_started,
)
from astrbot_host.core_reply_tool_dispatch import (
    CORE_TOOL_DISPATCH_EXTRA,
    has_core_tool_round_started,
    is_core_tool_batch_active,
    observe_core_tool_dispatch_begin,
)
from astrbot_host.group_admission import mentioned_other_account_ids
from astrbot_host.core_reply_wire_projection import WireCompactionRuntime, _compaction_session_key
from astrbot_host.group_settings import GroupTarget
from astrbot_host.multi_session import MultiHostSession
from companion_v2.adapters.astrbot.native import ConversationRoute, NativeConversationInput
from companion_v2.conversation.history_compaction import CompactionConfig
from companion_v2.conversation.tool_result_condenser import (
    PersistentToolResultCAS,
    ToolResultHandleStore,
)
from companion_v2.decision.turn_intent_bundle import TurnIntentBundle
from companion_v2.execution.models import TaskContext
from companion_v2.foundation.outcome import Outcome
from companion_v2.foundation.refs import (
    AudienceRef,
    ScopeKind,
    ScopeRef,
    SubjectKind,
    SubjectRef,
)
from companion_v2.identity_policy.models import AuthenticatedHostPrincipal, ResolvedIdentity, RoleBinding


NOW = datetime(2026, 12, 21, 6, 0, tzinfo=timezone.utc)


def _make_group_context(group_id: str = "100001", user_id: str = "200001") -> TaskContext:
    scope = ScopeRef(
        "inst-1",
        "aiocqhttp",
        ScopeKind.GROUP,
        group_id,
        "bot-1",
        "bot-acc-1",
        f"conv-{group_id}",
        f"sess-{group_id}",
    )
    subject = SubjectRef("inst-1", SubjectKind.HUMAN, f"human-{user_id}")
    principal = AuthenticatedHostPrincipal("inst-1", "host-1", "aiocqhttp", user_id, "bot-1", "bot-acc-1")
    actor = ResolvedIdentity(principal, subject, f"bind-{user_id}", 1, 1)
    role = SubjectRef("inst-1", SubjectKind.BOT, "role-default")
    binding = RoleBinding(scope, role, revision=1)
    audience = AudienceRef(scope, (subject,))
    return TaskContext(actor, binding, audience)


def _make_event(
    *,
    parts=None,
    text: str = "",
    message_id: str = "mid-1",
    self_id: str = "bot-acc-1",
    extras: dict | None = None,
):
    store = dict(extras or {})
    resolved_parts = list(parts) if parts is not None else [Plain(text=text)]
    msg_obj = NS(
        message=resolved_parts,
        message_str=text,
        message_id=message_id,
        self_id=self_id,
        raw_message=None,
    )
    return NS(
        unified_msg_origin="aiocqhttp:GroupMessage:100001",
        session_id="100001",
        message_str=text,
        message_obj=msg_obj,
        platform_meta=NS(name="aiocqhttp", id="aiocqhttp"),
        get_platform_name=lambda: "aiocqhttp",
        is_at_or_wake_command=False,
        get_extra=lambda k, default=None: store.get(k, default),
        set_extra=lambda k, v: store.__setitem__(k, v),
        is_stopped=lambda: False,
        _extras=store,
    )


def _make_captured(
    ctx: TaskContext,
    *,
    event_id: str,
    text: str,
    group_message_text: str | None = None,
) -> NativeConversationInput:
    return NativeConversationInput(
        event_id=event_id,
        principal=ctx.actor.principal,
        route=ConversationRoute(ctx.scope, group_id=ctx.scope.native_scope_id),
        recipients=ctx.audience,
        text=text,
        at=NOW,
        role=ctx.role_binding.role,
        instruction="persona-default",
        group_message_text=group_message_text if group_message_text is not None else text,
    )


class SteeringToolBarrierTests(unittest.IsolatedAsyncioTestCase):
    async def test_iron_rule_2b_blocks_steering_during_active_tool_batch_and_after_tool_round(self):
        """Iron Rule 2b: never cancel once a native tool batch is active or a tool round has started."""
        coordinator = PreFirstTokenSteeringCoordinator()
        ev = _make_event(
            text="检索一下大群的记忆",
            extras={CORE_REPLY_CONTEXT_EXTRA: {"send_attempts": 0, "send_returns": 0}},
        )
        handle = coordinator.begin_turn(
            "scope:group:100001",
            turn_id="turn-recall-1",
            channel="group",
            speaker_id="200001",
            initial_text="检索一下大群的记忆",
            event=ev,
            event_id="ev-a",
        )

        in_tool = asyncio.Event()
        release_tool = asyncio.Event()

        async def fake_handle_function_tools(run_context, llm_response):
            in_tool.set()
            await release_tool.wait()
            yield NS(kind="tool_call_result_blocks", tool_call_result_blocks=[])

        async def fake_step(*args, **kwargs):
            if False:
                yield None

        run_context = NS(context=NS(event=ev))
        runner = NS(
            run_context=run_context,
            req=NS(func_tool=None),
            _handle_function_tools=fake_handle_function_tools,
            step=fake_step,
            done=lambda: False,
        )

        with (
            patch("astrbot_host.core_reply_tool_dispatch.active_core_runner", return_value=runner),
            patch("astrbot_host.core_reply.assert_core_reply_connection"),
            patch("astrbot_host.core_reply.watch_core_reply_connection"),
            patch("astrbot_host.core_reply_tools.observe_core_tool_calls"),
            patch("astrbot_host.core_reply_tool_dispatch.begin_core_reply_tool_batch"),
            patch("astrbot_host.core_reply_tool_dispatch.discard_skipped_core_reply", return_value=False),
        ):
            state = observe_core_tool_dispatch_begin(ev, run_context)
            self.assertIsNotNone(state)

            llm_resp = NS(
                tools_call_name=["astrbot_invoke_tool"],
                tools_call_args=[{"name": "memory_companion_recall", "arguments": {"target_person": "200002"}}],
                tools_call_ids=["call-1"],
            )

            async def _drain_tools():
                return [item async for item in runner._handle_function_tools(run_context, llm_resp)]

            tool_task = asyncio.create_task(_drain_tools())
            await asyncio.wait_for(in_tool.wait(), timeout=2.0)

            self.assertTrue(is_core_tool_batch_active(ev))
            self.assertTrue(has_core_tool_round_started(ev))
            self.assertEqual(handle.phase, SteeringPhase.TOOL_ROUND_LOCKED)
            self.assertFalse(coordinator.has_active_turn("scope:group:100001"))

            # Supplement arrives mid-flight while memory_companion_recall is running -> MUST NOT cancel!
            d_mid = coordinator.try_interrupt(
                "scope:group:100001",
                sender_id="200001",
                text="O.o",
                event_id="ev-b",
            )
            self.assertFalse(d_mid.interrupted)
            self.assertEqual(d_mid.block_reason, SteeringBlockReason.TOOL_ROUND_ACTIVE)
            self.assertTrue(d_mid.defer_to_next_turn)
            self.assertIn("memory_companion_recall", d_mid.tool_round_actions)
            self.assertFalse(handle.abort_signal.aborted)

            release_tool.set()
            await asyncio.wait_for(tool_task, timeout=2.0)

            # Even AFTER Round 1 finishes (batch_active=False, waiting for Round 2 LLM response),
            # tool_round_started remains True -> MUST STILL NOT cancel!
            self.assertFalse(is_core_tool_batch_active(ev))
            self.assertTrue(has_core_tool_round_started(ev))
            d_between = coordinator.try_interrupt(
                "scope:group:100001",
                sender_id="200001",
                text="怎么还没好",
                event_id="ev-c",
            )
            self.assertFalse(d_between.interrupted)
            self.assertEqual(d_between.block_reason, SteeringBlockReason.TOOL_ROUND_ACTIVE)
            self.assertTrue(d_between.defer_to_next_turn)
            self.assertFalse(handle.abort_signal.aborted)
            self.assertEqual([s.text for s in handle.deferred_supplements], ["O.o", "怎么还没好"])

    async def test_iron_rule_2b_triggers_from_event_dispatch_extra_without_prior_mark(self):
        """Even if only CORE_TOOL_DISPATCH_EXTRA.batch_active is set on event, try_interrupt still defers."""
        coordinator = PreFirstTokenSteeringCoordinator()
        ev = _make_event(
            text="查记忆",
            extras={
                CORE_REPLY_CONTEXT_EXTRA: {},
                CORE_TOOL_DISPATCH_EXTRA: {"batch_active": True, "tool_round_names": ["memory_companion_recall"]},
            },
        )
        handle = coordinator.begin_turn(
            "scope:group:direct-flag",
            turn_id="turn-direct",
            channel="group",
            speaker_id="u-1",
            initial_text="查记忆",
            event=ev,
            event_id="e-1",
        )
        decision = coordinator.try_interrupt(
            "scope:group:direct-flag",
            sender_id="u-1",
            text="O.o",
            event_id="e-2",
        )
        self.assertFalse(decision.interrupted)
        self.assertEqual(decision.block_reason, SteeringBlockReason.TOOL_ROUND_ACTIVE)
        self.assertTrue(decision.defer_to_next_turn)
        self.assertEqual(decision.tool_round_actions, ("memory_companion_recall",))
        self.assertEqual(handle.phase, SteeringPhase.TOOL_ROUND_LOCKED)
        self.assertFalse(handle.abort_signal.aborted)

        # Direct helper works too on a fresh handle.
        ev2 = _make_event(text="查记忆2", extras={CORE_REPLY_CONTEXT_EXTRA: {}})
        h2 = coordinator.begin_turn(
            "scope:group:helper-flag",
            turn_id="turn-helper",
            channel="group",
            speaker_id="u-1",
            initial_text="查记忆2",
            event=ev2,
            event_id="e-10",
        )
        self.assertTrue(mark_steering_tool_round_started(ev2, tool_names=("astrbot_tool_search",)))
        self.assertIs(get_steering_handle(ev2), h2)
        d2 = coordinator.try_interrupt(
            "scope:group:helper-flag",
            sender_id="u-1",
            text="补一句",
            event_id="e-11",
        )
        self.assertFalse(d2.interrupted)
        self.assertEqual(d2.block_reason, SteeringBlockReason.TOOL_ROUND_ACTIVE)
        self.assertEqual(d2.tool_round_actions, ("astrbot_tool_search",))


class SteeringMergeFidelityAndIntentFloorTests(unittest.IsolatedAsyncioTestCase):
    def test_format_steering_event_text_preserves_mentions_and_names(self):
        ev = _make_event(
            parts=[
                At(qq="bot-acc-1", name="小助手"),
                Plain(text=" 检索一下在主群关于"),
                At(qq="200002", name="林小夏"),
                Plain(text=" 的记忆"),
            ],
            text="检索一下在主群关于 的记忆",
        )
        rendered = format_steering_event_text(ev, fallback_text="fallback", account_id="bot-acc-1")
        self.assertEqual(
            rendered,
            "检索一下在主群关于@林小夏(200002) 的记忆",
        )
        self.assertEqual(mentioned_other_account_ids(ev, "bot-acc-1"), ("200002",))

        # When At.name is empty, fall back to display_names map cleanly.
        ev_no_name = _make_event(
            parts=[
                At(qq="bot-acc-1"),
                Plain(text=" 查一下"),
                At(qq="200002"),
                Plain(text=" 的记录"),
            ],
        )
        rendered_mapped = format_steering_event_text(
            ev_no_name,
            account_id="bot-acc-1",
            display_names={"200002": "林小夏"},
        )
        self.assertEqual(rendered_mapped, "查一下@林小夏(200002) 的记录")

        # When only group_message_text has [提及账号 uid], upgrade cleanly too.
        ev_plain = _make_event(parts=[Plain(text="查一下 的记录")])
        rendered_gmt = format_steering_event_text(
            ev_plain,
            fallback_text="查一下 的记录",
            account_id="bot-acc-1",
            display_names={"200002": "林小夏"},
            group_message_text="<提及自己> 查一下[提及账号 200002] 的记录",
        )
        self.assertEqual(rendered_gmt, "查一下@林小夏(200002) 的记录")

    def test_core_decision_facts_uses_merged_text_on_steering_rerun(self):
        ctx = _make_group_context()
        stale_native = _make_captured(ctx, event_id="ev-b", text="O.o", group_message_text="O.o")
        ev = _make_event(text="O.o")
        prepared = {
            "channel": "group",
            "context": ctx,
            "native_input": stale_native,
            "event_id": "ev-b",
            "text": "检索一下在主群关于@林小夏(200002) 的记忆\nO.o",
            "steering_rerun": True,
            "steering_merged_text": "检索一下在主群关于@林小夏(200002) 的记忆\nO.o",
            "group_trigger": {
                "mentioned": True,
                "native_wakeup": False,
                "mentions_others": True,
                "mentioned_other_ids": ("200002",),
                "reply_ids": (),
                "mentions_all": False,
                "quoted_bot": False,
                "quoted_other": False,
                "has_image": False,
            },
        }
        facts = core_decision_facts(ev, prepared, application=NS(tools=None, role_state=None), at=NOW)
        self.assertEqual(
            facts["user_text"],
            "检索一下在主群关于@林小夏(200002) 的记忆\nO.o",
        )
        self.assertTrue(facts["mentioned"])
        self.assertTrue(facts["mentions_others"])

    def test_apply_steering_intent_floor_prevents_downgrade_and_allows_escalation(self):
        coordinator = PreFirstTokenSteeringCoordinator()
        h1 = coordinator.begin_turn(
            "scope:group:floor",
            turn_id="t-floor",
            channel="group",
            speaker_id="u-1",
            initial_text="帮我查大群记忆",
            event_id="e-1",
        )
        initial_bundle = TurnIntentBundle(
            source="laya_bundle",
            scope_kind="group",
            turn_posture="serious",
            media_request="none",
            turn_tone="stressed",
            memory_recall_need="light",
            group_mood="help_request",
            evaluated_heads=("turn_posture", "media_request", "turn_tone", "memory_recall_need", "group_mood"),
        )
        self.assertTrue(h1.record_initial_intent(initial_bundle))
        self.assertIs(h1.initial_was_banter, False)

        d = coordinator.try_interrupt("scope:group:floor", sender_id="u-1", text="O.o", event_id="e-2")
        self.assertTrue(d.interrupted)
        rerun_handle = coordinator.begin_rerun(d.previous_handle, event_id="e-2")
        self.assertIs(rerun_handle.initial_was_banter, False)

        # Downgraded rerun classification from Laya must be lifted back to Turn A's floor.
        downgraded = TurnIntentBundle(
            source="laya_bundle",
            scope_kind="group",
            turn_posture="casual",
            media_request="none",
            turn_tone="neutral",
            memory_recall_need="none",
            group_mood="calm",
            evaluated_heads=("turn_posture", "media_request", "turn_tone", "memory_recall_need", "group_mood"),
        )
        floored, changed = apply_steering_intent_floor(downgraded, rerun_handle)
        self.assertTrue(changed)
        self.assertEqual(floored.turn_posture, "serious")
        self.assertEqual(floored.memory_recall_need, "light")
        self.assertEqual(floored.group_mood, "help_request")
        self.assertEqual(floored.turn_tone, "stressed")

        # Escalated rerun classification (distressed / deep / heated / upset) must NOT be clamped down.
        escalated = TurnIntentBundle(
            source="laya_bundle",
            scope_kind="group",
            turn_posture="distressed",
            media_request="none",
            turn_tone="upset",
            memory_recall_need="deep",
            group_mood="heated",
            evaluated_heads=("turn_posture", "media_request", "turn_tone", "memory_recall_need", "group_mood"),
        )
        kept, changed2 = apply_steering_intent_floor(escalated, rerun_handle)
        self.assertFalse(changed2)
        self.assertEqual(kept, escalated)

        # Pure banter Turn A records initial_was_banter=True.
        h_banter = coordinator.begin_turn(
            "scope:group:banter",
            turn_id="t-banter",
            channel="group",
            speaker_id="u-1",
            initial_text="哈哈哈笑死",
            event_id="e-20",
        )
        banter_bundle = TurnIntentBundle(
            source="laya_bundle",
            scope_kind="group",
            turn_posture="playful",
            media_request="none",
            turn_tone="playful",
            memory_recall_need="none",
            group_mood="playful_tease",
            evaluated_heads=("turn_posture", "media_request", "turn_tone", "memory_recall_need", "group_mood"),
        )
        self.assertTrue(h_banter.record_initial_intent(banter_bundle))
        self.assertIs(h_banter.initial_was_banter, True)

    async def test_multi_session_prepare_core_reply_preserves_mention_group_text_and_laya_floor(self):
        """End-to-end Turn A -> interrupt('O.o') -> Turn B rerun in MultiHostSession.prepare_core_reply."""
        ctx = _make_group_context()
        target = GroupTarget(
            target_id="group:aiocqhttp:100001",
            platform_id="aiocqhttp",
            account_id="bot-acc-1",
            bot_id="bot-1",
            group_id="100001",
        )
        coordinator = PreFirstTokenSteeringCoordinator()

        session = object.__new__(MultiHostSession)
        session._intake = {target.target_id: asyncio.Lock()}
        session.reply_steering = coordinator
        session.group_rhythm = None
        session.group_roster = None
        session.group_topic_cards = None
        session.core_reply_observations = None
        session.core_reply_maintenance = NS(schedule=lambda *a, **kw: None)
        session.now = lambda: NOW
        session._raw_runtime_config = lambda: {"pre_first_token_steering_enabled": True}
        session._is_recall_silenced = lambda *a, **kw: False
        session._actor_is_core = lambda *a, **kw: False
        session._private_group_context = AsyncMock(return_value=None)
        session._huawei_health_material = AsyncMock(return_value=None)
        session._materialize_core_conversation = AsyncMock(side_effect=lambda ev, tgt, cap: cap)
        session.runtime = NS(transaction=lambda: nullcontext())
        session.authority = NS(groups=NS(select=lambda tgt, cap: ctx))
        session.settings = NS(common=NS(voice_reply_enabled=False, voice_reply_policy=None))

        captured_holder: dict[str, NativeConversationInput] = {}
        session.bridge = NS(
            context=None,
            connections=NS(acquire=lambda k: "lease-1", assert_current=lambda l: None),
            capture_text_only=AsyncMock(side_effect=lambda ev, **kw: Outcome.success(captured_holder["cur"])),
            target_for_scope=lambda scope: target,
        )
        session.application = NS(
            require_running=lambda: None,
            presence=None,
            keyword_materials=None,
            reply_settings=None,
            tools=NS(semantic=None),
            _core_reply_tool_executor=None,
            tasks=NS(check_context_access=lambda *a, **kw: Outcome.success(True)),
        )

        # Turn A: "@小助手 检索一下在主群关于@林小夏 的记忆"
        ev_a = _make_event(
            parts=[
                At(qq="bot-acc-1", name="小助手"),
                Plain(text=" 检索一下在主群关于"),
                At(qq="200002", name="林小夏"),
                Plain(text=" 的记忆"),
            ],
            text="检索一下在主群关于 的记忆",
            message_id="ev-turn-a",
        )
        captured_holder["cur"] = _make_captured(
            ctx,
            event_id="ev-turn-a",
            text="<提及自己> 检索一下在主群关于[提及账号 200002] 的记忆",
            group_message_text="<提及自己> 检索一下在主群关于[提及账号 200002] 的记忆",
        )
        turn_a_bundle = TurnIntentBundle(
            source="laya_bundle",
            scope_kind="group",
            turn_posture="serious",
            media_request="none",
            turn_tone="neutral",
            memory_recall_need="light",
            group_mood="help_request",
            evaluated_heads=("turn_posture", "media_request", "turn_tone", "memory_recall_need", "group_mood"),
        )
        turn_b_downgraded = TurnIntentBundle(
            source="laya_bundle",
            scope_kind="group",
            turn_posture="casual",
            media_request="none",
            turn_tone="neutral",
            memory_recall_need="none",
            group_mood="calm",
            evaluated_heads=("turn_posture", "media_request", "turn_tone", "memory_recall_need", "group_mood"),
        )
        laya_seen: list[dict] = []

        async def fake_prepare_turn_intent_bundle(**kwargs):
            prepared_arg = kwargs.get("prepared") or {}
            cap_arg = kwargs.get("captured")
            facts = core_decision_facts(
                kwargs.get("event"),
                prepared_arg,
                application=NS(tools=None, role_state=None),
                at=NOW,
            )
            laya_seen.append({
                "facts_user_text": facts["user_text"],
                "captured_text": getattr(cap_arg, "text", None),
                "captured_group_message_text": getattr(cap_arg, "group_message_text", None),
                "group_trigger": dict(kwargs.get("group_trigger") or {}),
            })
            return turn_a_bundle if len(laya_seen) == 1 else turn_b_downgraded

        prompt_stub = NS(
            instruction="ctx",
            context_instruction="ctx",
            context_blocks=(),
            section_snapshots=(),
            daily_pin_date="",
            stable_instruction="",
            sections=(),
            expression_signal_ids=(),
            materials=(),
            build_ms=1,
        )

        with (
            patch("companion_v2.conversation.native_turns.begin_inflight_turn"),
            patch("astrbot_host.turn_intent_router.prepare_turn_intent_bundle", side_effect=fake_prepare_turn_intent_bundle),
            patch("astrbot_host.external_memory.prepare_external_memory", new=AsyncMock(return_value=None)),
            patch("astrbot_host.knowledge_sources.prepare_official_knowledge_hits", new=AsyncMock(return_value=())),
            patch("astrbot_host.core_reply_context.build_core_reply_prompt_async", new=AsyncMock(return_value=prompt_stub)),
            patch("astrbot_host.core_reply_context.prepare_live_style_recall", new=AsyncMock(return_value=None)),
            patch("astrbot_host.core_reply_reaction_delivery.prepare_reaction_turn", return_value=False),
            patch("astrbot_host.fish_audio.provider_direction", new=AsyncMock(return_value="")),
            patch("astrbot_host.fish_audio.provider_is_breeze", new=AsyncMock(return_value=False)),
        ):
            out_a = await session.prepare_core_reply(
                ev_a,
                target,
                group_admission={
                    "admitted": True,
                    "reason": "mention",
                    "mentioned": True,
                    "context_key": ctx.key,
                    "event_id": "ev-turn-a",
                },
            )
            self.assertTrue(out_a.is_success)
            handle_a = out_a.value["steering_handle"]
            self.assertIn("@林小夏(200002)", handle_a.initial_text)
            self.assertEqual(handle_a.initial_mentioned_other_ids, ("200002",))
            self.assertIs(handle_a.initial_was_banter, False)
            self.assertEqual(handle_a.initial_turn_posture, "serious")
            self.assertEqual(handle_a.initial_memory_recall_need, "light")
            self.assertEqual(handle_a.initial_group_mood, "help_request")

            # Now Turn B ("O.o") interrupts Turn A before any tool round or first bubble.
            ev_b = _make_event(parts=[Plain(text="O.o")], text="O.o", message_id="ev-turn-b")
            captured_holder["cur"] = _make_captured(
                ctx,
                event_id="ev-turn-b",
                text="O.o",
                group_message_text="O.o",
            )
            out_b = await session.prepare_core_reply(
                ev_b,
                target,
                group_admission={
                    "admitted": True,
                    "reason": "continuation",
                    "mentioned": False,
                    "context_key": ctx.key,
                    "event_id": "ev-turn-b",
                },
            )
            self.assertTrue(out_b.is_success)
            prep_b = out_b.value

        expected_merged = "检索一下在主群关于@林小夏(200002) 的记忆\nO.o"
        self.assertTrue(prep_b["steering_rerun"])
        self.assertEqual(prep_b["steering_merged_text"], expected_merged)
        self.assertEqual(prep_b["text"], expected_merged)
        self.assertEqual(ev_b.message_str, expected_merged)
        # Observation ledger text stays "O.o", while group_message_text carries full merged text!
        self.assertEqual(prep_b["native_input"].text, "O.o")
        self.assertEqual(prep_b["native_input"].group_message_text, expected_merged)
        # Mention metadata survives across steering rerun!
        self.assertTrue(prep_b["group_trigger"]["mentioned"])
        self.assertTrue(prep_b["group_trigger"]["mentions_others"])
        self.assertEqual(prep_b["group_trigger"]["mentioned_other_ids"], ("200002",))
        self.assertEqual(prep_b["steering_initial_mentioned_other_ids"], ("200002",))
        # Laya received the FULL merged text (NEVER "O.o" alone)!
        self.assertEqual(len(laya_seen), 2)
        self.assertEqual(laya_seen[1]["facts_user_text"], expected_merged)
        self.assertEqual(laya_seen[1]["captured_text"], expected_merged)
        self.assertEqual(laya_seen[1]["captured_group_message_text"], expected_merged)
        # Severity & recall-need floor restored Turn A's serious/help_request/light over downgraded casual/calm/none!
        final_bundle = prep_b["laya_turn_bundle"]
        self.assertEqual(final_bundle.turn_posture, "serious")
        self.assertEqual(final_bundle.memory_recall_need, "light")
        self.assertEqual(final_bundle.group_mood, "help_request")
        self.assertIs(prep_b["steering_initial_was_banter"], False)
        self.assertEqual(prep_b["steering_initial_posture"], "serious")
        self.assertEqual(prep_b["steering_initial_recall_need"], "light")
        self.assertEqual(prep_b["steering_initial_group_mood"], "help_request")


class AsyncResetOffloadTests(unittest.IsolatedAsyncioTestCase):
    async def test_reset_discards_warm_state_and_durable_handles_only_for_target_window(self):
        from tests.test_main_no_reply import ENTRY

        event = _make_event(text="/reset")
        scope = event.unified_msg_origin
        key = _compaction_session_key(event, NS(conversation=NS(cid="current")))
        neighbor = scope + "0::cid:current"
        legacy = scope + "|cid:legacy"
        plugin = object.__new__(ENTRY.PrivateCompanionV2StagingPlugin)
        plugin.staging = NS(observe_context_reset=AsyncMock(return_value=Outcome.success({"handled": True})))
        plugin._clear_session_outbound_images_for_reset = lambda **kw: None
        with tempfile.TemporaryDirectory() as tmp:
            runtime = WireCompactionRuntime(cas_dir=Path(tmp))
            plugin._core_wire_compaction_runtime = runtime
            coordinator = runtime.warm_coordinator
            store = runtime.handle_store
            entries = {}
            for current in (scope, key, legacy, neighbor):
                runtime.cursor_for(current, CompactionConfig(enabled=True))
                entries[current] = store.put("shared blob", scope=current)
                coordinator.record_snapshot(NS(session_key=current, captured_at=time.monotonic()))
            coordinator._store_pending_commit(NS(session_key=legacy))
            task = asyncio.create_task(asyncio.Event().wait())
            coordinator._in_flight[scope + "::cid:evicted"] = task
            await plugin.observe_companion_context_reset(event)
            self.assertTrue(task.cancelled())
            self.assertIsNone(coordinator.peek_pending_commit(legacy))
            for current in (scope, key, legacy):
                self.assertIsNone(runtime.get_cursor(current))
                self.assertIsNone(runtime.get_warm_snapshot(current))
                self.assertIsNone(store.get(entries[current].handle_id, scope=current))
                self.assertIsNone(store.get_persistent(entries[current].handle_id, scope=current))
            self.assertIsNotNone(runtime.get_cursor(neighbor))
            self.assertIsNotNone(runtime.get_warm_snapshot(neighbor))
            self.assertEqual(store.get_persistent(entries[neighbor].handle_id, scope=neighbor).payload, "shared blob")

    async def test_observe_companion_context_reset_offloads_clear_scope_to_worker_thread(self):
        """/reset must offload synchronous clear_scope() via asyncio.to_thread without blocking the loop."""
        from tests.test_main_no_reply import ENTRY

        loop_tid = threading.get_ident()
        call_records: list[tuple[int, str, bool]] = []

        class _SlowHandleStore:
            def clear_scope(self, scope: str, *, prefix_match: bool = False) -> int:
                call_records.append((threading.get_ident(), scope, prefix_match))
                time.sleep(0.08)
                return 3

        plugin = object.__new__(ENTRY.PrivateCompanionV2StagingPlugin)
        plugin.staging = NS(
            observe_context_reset=AsyncMock(return_value=Outcome.success({"handled": True, "replayed": False})),
            target_for_event=lambda ev: None,
        )
        plugin._clear_session_outbound_images_for_reset = lambda **kw: None
        plugin._kv_prefix_drift_guard = None
        plugin._core_wire_compaction_runtime = NS(handle_store=_SlowHandleStore())

        ev = _make_event(text="/reset")
        ticks = 0
        stop_ticker = asyncio.Event()

        async def _heartbeat():
            nonlocal ticks
            while not stop_ticker.is_set():
                ticks += 1
                await asyncio.sleep(0.01)

        ticker = asyncio.create_task(_heartbeat())
        try:
            await plugin.observe_companion_context_reset(ev)
        finally:
            stop_ticker.set()
            await ticker

        self.assertEqual(len(call_records), 1)
        worker_tid, scope_arg, prefix_flag = call_records[0]
        self.assertNotEqual(worker_tid, loop_tid, "clear_scope must execute off the asyncio event loop thread")
        self.assertEqual(scope_arg, ev.unified_msg_origin)
        self.assertTrue(prefix_flag)
        self.assertGreaterEqual(ticks, 3, "Event loop must keep ticking freely during clear_scope disk I/O")

    async def test_tool_result_handle_store_clear_scope_is_thread_safe_with_concurrent_puts(self):
        with tempfile.TemporaryDirectory() as tmp:
            cas = PersistentToolResultCAS(Path(tmp) / "cas")
            store = ToolResultHandleStore(persistent_store=cas)
            errors: list[BaseException] = []

            def _writer():
                try:
                    for idx in range(40):
                        store.put(
                            f"payload-{idx}-" + ("x" * 200),
                            tool_name="memory_companion_recall",
                            scope="aiocqhttp:GroupMessage:100001|conv-1",
                        )
                except BaseException as exc:
                    errors.append(exc)

            def _clearer():
                try:
                    for _ in range(15):
                        store.clear_scope("aiocqhttp:GroupMessage:100001", prefix_match=True)
                except BaseException as exc:
                    errors.append(exc)

            await asyncio.gather(
                asyncio.to_thread(_writer),
                asyncio.to_thread(_clearer),
                asyncio.to_thread(_writer),
            )
            self.assertEqual(errors, [])


if __name__ == "__main__":
    unittest.main()
