"""Comprehensive tests for T2-3 pre-first-token real-time steering.

Verifies the three non-interrupt guardrails, sender/mention scoping,
zero duplicate bubbles / zero dangling partial tools, real segmentation
first-bubble locking, real ``core_reply_tool_execution.py`` SQLite side-effect
barrier reuse, ``MultiHostSession`` thin wiring, and schema/search catalog
exposure for ``conversation.runtime.pre_first_token_steering_enabled``.
"""

from __future__ import annotations

import asyncio
from contextlib import contextmanager
import json
from pathlib import Path
import sqlite3
from types import SimpleNamespace as NS
import unittest

from tests import astrbot_data_root  # noqa: F401 - Establish isolation before SDK import.

from astrbot.core.message.components import Plain
from astrbot.core.message.message_event_result import MessageChain

from astrbot_host.core_reply import CORE_REPLY_CONTEXT_EXTRA, is_core_reply_turn_discarded
from astrbot_host.core_reply_segmentation import (
    prepare_core_reply_segmentation,
    send_managed_core_stream,
)
from astrbot_host.core_reply_steering import (
    DEFAULT_MAX_INTERRUPTS,
    STEERING_CONFIG_KEY,
    STEERING_SCHEMA_PATH,
    PreFirstTokenSteeringCoordinator,
    SteeringBlockReason,
    SteeringInterruptedError,
    SteeringPhase,
    attach_steering_handle,
    claim_steering_first_bubble,
    get_steering_handle,
    has_executed_side_effect_tool,
    mark_steering_side_effect_executed,
    resolve_pre_first_token_steering_enabled,
)
from astrbot_host.search_catalog import CONF_SCHEMA_PATH, build_search_catalog, resolve_plugin_config_meta
from companion_v2.conversation.external_tools import CORE_TOOL_KIND_PREFIX
from companion_v2.execution.models import SideEffect


class _InMemorySQLiteRuntime:
    """Minimal SQLite runtime matching ``CoreReplyToolExecutor``'s ``runtime_metadata`` table."""

    def __init__(self) -> None:
        self.conn = sqlite3.connect(":memory:")
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("CREATE TABLE runtime_metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
        self.conn.commit()

    def write_tool_row(self, row: dict) -> None:
        key = CORE_TOOL_KIND_PREFIX + str(row["invocation_id"])
        self.conn.execute(
            "INSERT INTO runtime_metadata (key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, json.dumps(row, ensure_ascii=True)),
        )
        self.conn.commit()

    def read_all(self, sql: str, params=()):
        return self.conn.execute(sql, params).fetchall()

    def read_one(self, sql: str, params=()):
        return self.conn.execute(sql, params).fetchone()

    @contextmanager
    def transaction(self):
        yield self.conn
        self.conn.commit()

    def close(self) -> None:
        self.conn.close()


def _make_stream_event(
    *,
    channel: str = "group",
    streaming_mode: str = "incremental",
    send_hook=None,
    propagate_interrupt: bool = False,
):
    sent: list[str] = []
    extras: dict = {}

    async def raw_send(message, *args, **kwargs):
        core = extras[CORE_REPLY_CONTEXT_EXTRA]
        core["send_attempts"] += 1
        if callable(send_hook):
            maybe = send_hook(message)
            if asyncio.iscoroutine(maybe) or hasattr(maybe, "__await__"):
                await maybe
        text = "".join(
            getattr(part, "text", "")
            for part in (getattr(message, "chain", ()) or ())
            if isinstance(part, Plain)
        )
        sent.append(text)
        core["send_returns"] += 1
        return {"message_id": f"mid-{len(sent)}"}

    prepared = {
        "channel": channel,
        "event_id": "ev-1",
        "event_ref": "ev-1",
        "turn_id": "core-reply:turn-1",
        "segmentation_settings": {
            "enabled": True,
            "streaming": True,
            "streaming_mode": streaming_mode,
            "rule_mode": "words",
            "split_words": '["。", "！", "？"]',
            "min_segment_chars": 2,
            "max_segments": 6,
            "threshold": 500,
            "part_gap_mode": "fixed",
            "part_gap_ms": 0,
        },
    }
    core = {
        "prepared": prepared,
        "send_attempts": 0,
        "send_returns": 0,
        "delivery_guard_active": True,
        "silent_suppressed": False,
        "reply_interrupted": False,
        "_steering_propagate_interrupt": propagate_interrupt,
    }
    extras[CORE_REPLY_CONTEXT_EXTRA] = core

    event = NS(
        unified_msg_origin="qq:GroupMessage:10001" if channel == "group" else "qq:FriendMessage:u-1",
        session_id="10001" if channel == "group" else "u-1",
        platform_meta=NS(name="aiocqhttp", id="qq"),
        get_platform_name=lambda: "aiocqhttp",
        get_extra=lambda k, default=None: extras.get(k, default),
        set_extra=lambda k, v: extras.__setitem__(k, v),
        send=raw_send,
        sent=sent,
        _extras=extras,
    )
    prepare_core_reply_segmentation(event)
    return event, sent, core


class PreFirstTokenSteeringTests(unittest.IsolatedAsyncioTestCase):
    async def test_1_supplement_before_first_token_merges_and_reruns_once_with_zero_duplicates_or_partial_tools(self):
        """Criterion ①: pre-first-token supplement aborts attempt 1 cleanly, merges input, emits 0 duplicate bubbles."""
        coordinator = PreFirstTokenSteeringCoordinator()
        active_readonly_tools: set[str] = set()
        aborted_readonly_tools: list[str] = []
        emitted_bubbles: list[str] = []
        seen_inputs: list[str] = []
        attempt1_started = asyncio.Event()
        attempt1_cleaned = asyncio.Event()

        async def attempt_fn(merged_input: str, handle):
            seen_inputs.append(merged_input)
            if len(seen_inputs) == 1:
                tool_id = "readonly-kb-lookup-1"
                active_readonly_tools.add(tool_id)
                attempt1_started.set()
                try:
                    # Simulate thinking + in-flight read-only tool wait before any bubble
                    await asyncio.sleep(5.0)
                    # Must never reach emission after abort
                    if handle.claim_first_bubble():
                        emitted_bubbles.append("stale-bubble-must-not-appear")
                except asyncio.CancelledError:
                    aborted_readonly_tools.append(tool_id)
                    raise
                finally:
                    active_readonly_tools.discard(tool_id)
                    attempt1_cleaned.set()
            # Attempt 2 receives merged input and emits final clean bubbles
            self.assertTrue(handle.claim_first_bubble())
            emitted_bubbles.append(f"好的，{merged_input}，马上安排！")
            return emitted_bubbles[-1]

        runner = asyncio.create_task(
            coordinator.execute_steered_turn(
                "scope:group:10001",
                turn_id="turn-coffee",
                channel="group",
                speaker_id="u-alice",
                initial_text="帮我点杯美式",
                event_id="msg-1",
                attempt_fn=attempt_fn,
            )
        )

        await asyncio.wait_for(attempt1_started.wait(), timeout=2.0)
        decision = coordinator.try_interrupt(
            "scope:group:10001",
            sender_id="u-alice",
            text="对了别忘了加冰",
            event_id="msg-2",
        )
        self.assertTrue(decision.interrupted)
        self.assertEqual(decision.block_reason, SteeringBlockReason.NONE)
        self.assertFalse(decision.defer_to_next_turn)
        self.assertEqual(decision.interrupt_count, 1)
        self.assertEqual(decision.merged_text, "帮我点杯美式\n对了别忘了加冰")

        outcome = await asyncio.wait_for(runner, timeout=2.0)
        self.assertTrue(attempt1_cleaned.is_set())
        self.assertEqual(active_readonly_tools, set(), "No lingering partial tools may remain")
        self.assertEqual(aborted_readonly_tools, ["readonly-kb-lookup-1"])
        self.assertEqual(outcome.attempts, 2)
        self.assertEqual(outcome.interrupt_count, 1)
        self.assertEqual(outcome.merged_text, "帮我点杯美式\n对了别忘了加冰")
        self.assertEqual(seen_inputs, ["帮我点杯美式", "帮我点杯美式\n对了别忘了加冰"])
        self.assertEqual(len(emitted_bubbles), 1, "Zero duplicate bubbles allowed")
        self.assertEqual(emitted_bubbles[0], "好的，帮我点杯美式\n对了别忘了加冰，马上安排！")
        self.assertEqual(outcome.deferred_supplements, ())

    async def test_1b_stream_delivery_integration_aborts_during_thinking_with_zero_emitted_bubbles(self):
        """Real send_managed_core_stream integration: abort during thinking/reasoning emits 0 bubbles and closes generator."""
        coordinator = PreFirstTokenSteeringCoordinator()
        event, sent, core = _make_stream_event(channel="group", streaming_mode="incremental")
        handle = coordinator.begin_turn(
            "scope:group:10001",
            turn_id="turn-stream-1",
            channel="group",
            speaker_id="u-alice",
            initial_text="帮我点杯拿铁",
            event=event,
            event_id="ev-1",
        )
        self.assertIs(get_steering_handle(event), handle)

        thinking_entered = asyncio.Event()
        gen_closed = asyncio.Event()

        async def slow_thinking_stream():
            try:
                yield NS(type="reasoning", chain=[])
                thinking_entered.set()
                await asyncio.sleep(5.0)
                yield MessageChain(chain=[Plain("这句不应该发出。")])
            finally:
                gen_closed.set()

        stream_task = asyncio.create_task(send_managed_core_stream(event, slow_thinking_stream()))
        await asyncio.wait_for(thinking_entered.wait(), timeout=2.0)

        # Cross-speaker @bot in group must NEVER hijack Alice's in-flight turn
        cross_decision = coordinator.try_interrupt(
            "scope:group:10001",
            sender_id="u-bob",
            text="顺便帮我也加冰",
            event_id="ev-bob",
            explicit_mention_bot=True,
        )
        self.assertFalse(cross_decision.interrupted)
        self.assertEqual(cross_decision.block_reason, SteeringBlockReason.UNRELATED_SENDER)
        self.assertTrue(cross_decision.defer_to_next_turn)
        self.assertFalse(handle.abort_signal.aborted)

        # Same speaker (Alice) sending a supplement before first token cleanly steers
        decision = coordinator.try_interrupt(
            "scope:group:10001",
            sender_id="u-alice",
            text="对了帮我加冰",
            event_id="ev-2",
            explicit_mention_bot=True,
        )
        self.assertTrue(decision.interrupted)
        self.assertTrue(handle.abort_signal.aborted)

        await asyncio.wait_for(stream_task, timeout=2.0)
        self.assertTrue(gen_closed.is_set(), "Upstream generator must be cleanly closed on steering abort")
        self.assertEqual(sent, [], "Zero bubbles may be emitted when interrupted before first bubble")
        self.assertTrue(core.get("_steering_interrupted"))
        self.assertFalse(handle.first_bubble_emitted)

    async def test_1c_unrelated_group_bystander_without_mention_never_interrupts(self):
        """Group safety: unrelated bystander without @bot must NEVER interrupt current turn."""
        coordinator = PreFirstTokenSteeringCoordinator()
        handle = coordinator.begin_turn(
            "scope:group:10001",
            turn_id="turn-bystander",
            channel="group",
            speaker_id="u-alice",
            initial_text="明天天气怎么样",
            event_id="ev-1",
        )
        decision = coordinator.try_interrupt(
            "scope:group:10001",
            sender_id="u-charlie",
            text="哈哈哈我也刚吃完",
            event_id="ev-2",
            explicit_mention_bot=False,
        )
        self.assertFalse(decision.interrupted)
        self.assertEqual(decision.block_reason, SteeringBlockReason.UNRELATED_SENDER)
        self.assertTrue(decision.defer_to_next_turn)
        self.assertFalse(handle.abort_signal.aborted)
        self.assertEqual(handle.interrupt_count, 0)

    async def test_2_first_bubble_emitted_never_interrupts_and_defers_to_next_turn(self):
        """Guardrail 1: once bubble #1 starts sending or is sent, NEVER interrupt."""
        coordinator = PreFirstTokenSteeringCoordinator()
        bubble1_sending = asyncio.Event()
        release_bubble1 = asyncio.Event()

        async def slow_first_send(message):
            if not bubble1_sending.is_set():
                bubble1_sending.set()
                await release_bubble1.wait()

        event, sent, _core = _make_stream_event(
            channel="private",
            streaming_mode="incremental",
            send_hook=slow_first_send,
        )
        handle = coordinator.begin_turn(
            "scope:private:u-1",
            turn_id="turn-bubble-lock",
            channel="private",
            speaker_id="u-1",
            initial_text="讲两个冷笑话",
            event=event,
            event_id="ev-1",
        )

        async def two_bubble_stream():
            yield MessageChain(chain=[Plain("第一条气泡先发出去。")])
            await asyncio.sleep(0.02)
            yield MessageChain(chain=[Plain("第二条气泡必须完整发完！")])

        stream_task = asyncio.create_task(send_managed_core_stream(event, two_bubble_stream()))
        # Pause right while bubble #1 is mid-flight to QQ (started delivering, not even returned yet)
        await asyncio.wait_for(bubble1_sending.wait(), timeout=2.0)
        self.assertTrue(handle.first_bubble_emitted, "first_bubble_emitted must lock before QQ send completes")
        self.assertEqual(handle.phase, SteeringPhase.FIRST_BUBBLE_EMITTED)

        # Follow-up arrives while bubble #1 is mid-flight -> MUST NOT interrupt!
        d1 = coordinator.try_interrupt(
            "scope:private:u-1",
            sender_id="u-1",
            text="其实我想听关于猫的",
            event_id="ev-2",
        )
        self.assertFalse(d1.interrupted)
        self.assertEqual(d1.block_reason, SteeringBlockReason.FIRST_BUBBLE_EMITTED)
        self.assertTrue(d1.defer_to_next_turn)
        self.assertFalse(handle.abort_signal.aborted)

        # Release bubble #1 and let bubble #2 complete normally
        release_bubble1.set()
        await asyncio.wait_for(stream_task, timeout=2.0)
        self.assertEqual(sent, ["第一条气泡先发出去。", "第二条气泡必须完整发完！"])

        # Follow-up arriving after bubble #1 & #2 sent -> still MUST NOT interrupt
        d2 = coordinator.try_interrupt(
            "scope:private:u-1",
            sender_id="u-1",
            text="再来一个",
            event_id="ev-3",
        )
        self.assertFalse(d2.interrupted)
        self.assertEqual(d2.block_reason, SteeringBlockReason.FIRST_BUBBLE_EMITTED)
        self.assertTrue(d2.defer_to_next_turn)
        self.assertEqual([s.text for s in handle.deferred_supplements], ["其实我想听关于猫的", "再来一个"])

    async def test_3_side_effect_tool_executed_blocks_steering_via_core_reply_tool_execution_barrier(self):
        """Guardrail 2: reuse core_reply_tool_execution.py runtime_metadata + SideEffect barrier."""
        rt = _InMemorySQLiteRuntime()
        self.addCleanup(rt.close)
        origin_key = "origin-ctx-key-1"
        turn_id = "core-reply:turn-side-effect"

        # 3a. Read-only tool (SideEffect.NONE, effect="none") MUST NOT block steering
        rt.write_tool_row({
            "invocation_id": "native-tool-read-1",
            "origin_key": origin_key,
            "turn_id": turn_id,
            "action": "source.read",
            "state": "succeeded",
            "effect": "none",
            "provider_json": json.dumps({"side_effect": SideEffect.NONE.value}),
        })
        # 3b. Pre-dispatch failed tool (effect="not_committed") MUST NOT block steering
        rt.write_tool_row({
            "invocation_id": "native-tool-fail-1",
            "origin_key": origin_key,
            "turn_id": turn_id,
            "action": "image.generate",
            "state": "failed",
            "effect": "not_committed",
            "provider_json": json.dumps({"side_effect": SideEffect.EXTERNAL_NETWORK.value}),
        })
        blocked, actions = has_executed_side_effect_tool(rt, origin_key=origin_key, turn_id=turn_id)
        self.assertFalse(blocked)
        self.assertEqual(actions, ())

        # 3c. Once an irreversible side-effect tool runs (e.g. poke / image / calendar write / relay send)
        for idx, (action, state, effect, side_effect) in enumerate((
            ("interaction.poke", "succeeded", "committed", SideEffect.MESSAGE_DELIVERY),
            ("image.generate", "running", "unknown", SideEffect.EXTERNAL_NETWORK),
            ("calendar.command", "succeeded", "committed", SideEffect.LOCAL),
            ("relay.send", "unknown", "unknown", SideEffect.MESSAGE_DELIVERY),
        )):
            sub_rt = _InMemorySQLiteRuntime()
            self.addCleanup(sub_rt.close)
            sub_turn = f"{turn_id}-{idx}"
            sub_rt.write_tool_row({
                "invocation_id": f"native-tool-eff-{idx}",
                "origin_key": origin_key,
                "turn_id": sub_turn,
                "action": action,
                "state": state,
                "effect": effect,
                "provider_json": json.dumps({"side_effect": side_effect.value}),
            })
            coordinator = PreFirstTokenSteeringCoordinator(runtime=sub_rt)
            handle = coordinator.begin_turn(
                f"scope:private:{idx}",
                turn_id=sub_turn,
                channel="private",
                speaker_id="u-1",
                origin_key=origin_key,
                initial_text="帮我发张图并记个日程",
                event_id=f"ev-{idx}",
            )
            decision = coordinator.try_interrupt(
                f"scope:private:{idx}",
                sender_id="u-1",
                text="算了先别发",
                event_id=f"ev-sup-{idx}",
            )
            self.assertFalse(decision.interrupted, f"Side-effect action {action} must block steering")
            self.assertEqual(decision.block_reason, SteeringBlockReason.SIDE_EFFECT_TOOL_EXECUTED)
            self.assertTrue(decision.defer_to_next_turn)
            self.assertIn(action, decision.side_effect_actions)
            self.assertEqual(handle.phase, SteeringPhase.SIDE_EFFECT_LOCKED)
            self.assertFalse(handle.abort_signal.aborted)

        # 3d. Direct in-memory mark_steering_side_effect_executed helper also locks out steering
        coordinator = PreFirstTokenSteeringCoordinator()
        ev = NS(
            _extras={},
            get_extra=lambda k, d=None: ev._extras.get(k, d),
            set_extra=lambda k, v: ev._extras.__setitem__(k, v),
        )
        handle = coordinator.begin_turn(
            "scope:private:mem",
            turn_id="turn-mem",
            channel="private",
            speaker_id="u-1",
            initial_text="戳一下我",
            event=ev,
            event_id="ev-mem-1",
        )
        # Read-only marker returns False and does not lock
        self.assertFalse(
            mark_steering_side_effect_executed(ev, "memory.read", side_effect=SideEffect.NONE, effect="none")
        )
        self.assertFalse(handle.side_effect_tool_executed)
        # Irreversible marker returns True and permanently locks
        self.assertTrue(
            mark_steering_side_effect_executed(
                ev, "interaction.poke", side_effect=SideEffect.MESSAGE_DELIVERY, effect="committed"
            )
        )
        decision = coordinator.try_interrupt(
            "scope:private:mem", sender_id="u-1", text="等一下", event_id="ev-mem-2"
        )
        self.assertFalse(decision.interrupted)
        self.assertEqual(decision.block_reason, SteeringBlockReason.SIDE_EFFECT_TOOL_EXECUTED)

    async def test_3b_real_core_reply_tool_executor_barrier_integration(self):
        """End-to-end barrier check directly against real CoreReplyToolExecutor.local / local_async."""
        from astrbot_host.core_reply_tool_execution import CoreReplyToolExecutor

        rt = _InMemorySQLiteRuntime()
        self.addCleanup(rt.close)
        app = NS(runtime=rt, tools=NS(external=None))
        executor = CoreReplyToolExecutor(app)
        session = NS(context=NS(key="origin:real-exec"), turn_id="core-reply:real-exec-turn")
        coordinator = PreFirstTokenSteeringCoordinator(runtime=rt)
        coordinator.begin_turn(
            "scope:private:real-exec",
            turn_id=session.turn_id,
            channel="private",
            speaker_id="u-1",
            origin_key=session.context.key,
            initial_text="帮我看下日程再写一条",
            event_id="ev-rx-1",
            tool_executor=executor,
        )

        # 1. Real read-only local tool (effect="none") -> steering STILL allowed
        executor.local(
            session,
            "call-read-1",
            "source.read",
            {"id": "1"},
            lambda _: {"state": "succeeded", "effect": "none", "ok": True},
        )
        blocked, actions = has_executed_side_effect_tool(
            rt, origin_key=session.context.key, turn_id=session.turn_id, tool_executor=executor
        )
        self.assertFalse(blocked)
        self.assertEqual(actions, ())

        # 2. Real effectful local_async tool (e.g., calendar / authoring / slang write)
        in_tool = asyncio.Event()
        release_tool = asyncio.Event()

        async def write_cmd():
            in_tool.set()
            await release_tool.wait()
            return {"state": "succeeded", "effect": "committed"}

        tool_task = asyncio.create_task(
            executor.local_async(
                session,
                "call-write-1",
                "calendar.command",
                {"title": "练琴"},
                write_cmd,
                effectful=True,
            )
        )
        await asyncio.wait_for(in_tool.wait(), timeout=2.0)

        # While effectful tool is RUNNING (effect="unknown") -> MUST block steering!
        d_running = coordinator.try_interrupt(
            "scope:private:real-exec",
            sender_id="u-1",
            text="改成明天吧",
            event_id="ev-rx-2",
            tool_executor=executor,
        )
        self.assertFalse(d_running.interrupted)
        self.assertEqual(d_running.block_reason, SteeringBlockReason.SIDE_EFFECT_TOOL_EXECUTED)
        self.assertIn("calendar.command", d_running.side_effect_actions)

        release_tool.set()
        res = await asyncio.wait_for(tool_task, timeout=2.0)
        self.assertEqual(res["effect"], "committed")

        # After committed -> STILL blocked!
        d_done = coordinator.try_interrupt(
            "scope:private:real-exec",
            sender_id="u-1",
            text="还是算了",
            event_id="ev-rx-3",
            tool_executor=executor,
        )
        self.assertFalse(d_done.interrupted)
        self.assertEqual(d_done.block_reason, SteeringBlockReason.SIDE_EFFECT_TOOL_EXECUTED)

    async def test_4_three_consecutive_supplements_interrupt_strictly_once_without_livelock(self):
        """Guardrail 3: 3 rapid supplements trigger strictly 1 interrupt (max_interrupts=1)."""
        coordinator = PreFirstTokenSteeringCoordinator()
        self.assertEqual(coordinator.max_interrupts, DEFAULT_MAX_INTERRUPTS)
        self.assertEqual(coordinator.max_interrupts, 1)

        attempt1_ready = asyncio.Event()
        attempt2_ready = asyncio.Event()
        release_attempt2 = asyncio.Event()
        seen_inputs: list[str] = []
        emitted: list[str] = []

        async def attempt_fn(merged_input: str, handle):
            seen_inputs.append(merged_input)
            if len(seen_inputs) == 1:
                attempt1_ready.set()
                await asyncio.sleep(5.0)
                return "never"
            attempt2_ready.set()
            await release_attempt2.wait()
            self.assertTrue(handle.claim_first_bubble())
            emitted.append(f"最终回复：{merged_input}")
            return emitted[-1]

        runner = asyncio.create_task(
            coordinator.execute_steered_turn(
                "scope:group:hot-chat",
                turn_id="turn-burst",
                channel="group",
                speaker_id="u-alice",
                initial_text="点杯奶茶",
                event_id="m-0",
                attempt_fn=attempt_fn,
            )
        )

        await asyncio.wait_for(attempt1_ready.wait(), timeout=2.0)

        # Supplement #1 -> ALLOWED (interrupt 1/1)
        d1 = coordinator.try_interrupt(
            "scope:group:hot-chat", sender_id="u-alice", text="加冰", event_id="m-1"
        )
        self.assertTrue(d1.interrupted)
        self.assertEqual(d1.interrupt_count, 1)

        # Wait until attempt 2 starts (still pre-first-bubble!)
        await asyncio.wait_for(attempt2_ready.wait(), timeout=2.0)

        # Supplement #2 -> BLOCKED by max_interrupts=1 (no livelock!)
        d2 = coordinator.try_interrupt(
            "scope:group:hot-chat", sender_id="u-alice", text="三分糖", event_id="m-2"
        )
        self.assertFalse(d2.interrupted)
        self.assertEqual(d2.block_reason, SteeringBlockReason.MAX_INTERRUPTS_REACHED)
        self.assertTrue(d2.defer_to_next_turn)

        # Supplement #3 from a DIFFERENT speaker (Bob) with @bot is strictly isolated
        d3 = coordinator.try_interrupt(
            "scope:group:hot-chat",
            sender_id="u-bob",
            text="帮我也来一杯",
            event_id="m-3",
            explicit_mention_bot=True,
        )
        self.assertFalse(d3.interrupted)
        self.assertEqual(d3.block_reason, SteeringBlockReason.UNRELATED_SENDER)
        self.assertTrue(d3.defer_to_next_turn)

        release_attempt2.set()
        outcome = await asyncio.wait_for(runner, timeout=2.0)

        self.assertEqual(outcome.attempts, 2, "Strictly 1 initial attempt + 1 merged rerun")
        self.assertEqual(outcome.interrupt_count, 1)
        self.assertEqual(seen_inputs, ["点杯奶茶", "点杯奶茶\n加冰"])
        self.assertEqual(emitted, ["最终回复：点杯奶茶\n加冰"])
        self.assertEqual(
            [item.text for item in outcome.deferred_supplements],
            ["三分糖"],
        )

    async def test_5_disabled_config_blocks_steering_and_schema_search_metadata_complete(self):
        """Config default=True, disabling blocks steering, schema + search catalog carry Chinese label & aliases."""
        self.assertTrue(resolve_pre_first_token_steering_enabled(None))
        self.assertTrue(resolve_pre_first_token_steering_enabled({}))
        self.assertFalse(
            resolve_pre_first_token_steering_enabled({"runtime": {"pre_first_token_steering_enabled": False}})
        )
        self.assertFalse(
            resolve_pre_first_token_steering_enabled({STEERING_CONFIG_KEY: False})
        )
        self.assertFalse(
            resolve_pre_first_token_steering_enabled(
                {"conversation": {"runtime": {"pre_first_token_steering_enabled": False}}}
            )
        )
        self.assertFalse(
            resolve_pre_first_token_steering_enabled(
                {"runtime": {"pre_first_token_steering_enabled": True}},
                prepared={"pre_first_token_steering_enabled": False},
            )
        )

        # Disabled coordinator refuses to interrupt
        coordinator = PreFirstTokenSteeringCoordinator(enabled_resolver=lambda: False)
        handle = coordinator.begin_turn(
            "scope:private:off",
            turn_id="turn-off",
            channel="private",
            speaker_id="u-1",
            initial_text="你好",
            event_id="e-1",
        )
        decision = coordinator.try_interrupt(
            "scope:private:off", sender_id="u-1", text="补一句", event_id="e-2"
        )
        self.assertFalse(decision.interrupted)
        self.assertEqual(decision.block_reason, SteeringBlockReason.DISABLED)
        self.assertFalse(handle.abort_signal.aborted)

        # Verify _conf_schema.json contract
        schema = json.loads(Path(CONF_SCHEMA_PATH).read_text(encoding="utf-8-sig"))
        field = schema["runtime"]["items"]["pre_first_token_steering_enabled"]
        self.assertEqual(field["description"], "首字发出前实时补话打断")
        self.assertEqual(field["type"], "bool")
        self.assertIs(field["default"], True)
        self.assertIn("第 1 条可见气泡", field["hint"])
        self.assertIn("副作用工具", field["hint"])
        for alias in ("实时打断", "思考中补话", "steering", "中途改口", STEERING_CONFIG_KEY):
            self.assertIn(alias, field["search_aliases"])

        # Verify search catalog exposes it cleanly without wrong-domain toast
        catalog = build_search_catalog()
        by_path = {item["path"]: item for item in catalog["plugin_config"]}
        self.assertIn(STEERING_SCHEMA_PATH, by_path)
        entry = by_path[STEERING_SCHEMA_PATH]
        self.assertEqual(entry["label"], "首字发出前实时补话打断")
        self.assertIn(STEERING_CONFIG_KEY, entry.get("aliases", []))
        meta = resolve_plugin_config_meta(STEERING_SCHEMA_PATH)
        self.assertIsNotNone(meta)
        self.assertEqual(meta.canonical_key, STEERING_CONFIG_KEY)
        self.assertNotIn("运行期等待超时与任务槽位上限", meta.host_hint_override)

    async def test_6_atomic_claim_after_abort_suppresses_raced_bubble_emission(self):
        """Atomic TOCTOU guard: if abort wins the race right before send, claim_steering_first_bubble returns False."""
        coordinator = PreFirstTokenSteeringCoordinator()
        event, sent, _core = _make_stream_event(channel="private", streaming_mode="buffered")
        handle = coordinator.begin_turn(
            "scope:private:race",
            turn_id="turn-race",
            channel="private",
            speaker_id="u-1",
            initial_text="帮我查一下",
            event=event,
            event_id="e-1",
        )
        self.assertFalse(is_core_reply_turn_discarded(event))
        decision = coordinator.try_interrupt(
            "scope:private:race", sender_id="u-1", text="顺便查明天", event_id="e-2"
        )
        self.assertTrue(decision.interrupted)
        self.assertTrue(is_core_reply_turn_discarded(event))
        self.assertFalse(claim_steering_first_bubble(event))
        self.assertFalse(handle.first_bubble_emitted)
        self.assertEqual(sent, [])

    async def test_7_multi_session_thin_wiring_exposes_steering_and_try_steer_helper(self):
        """MultiHostSession exposes reply_steering, config resolution, and try_steer_inflight_turn."""
        from astrbot_host.multi_session import MultiHostSession

        fake_session = object.__new__(MultiHostSession)
        fake_session._config_reader = lambda: {"runtime": {"pre_first_token_steering_enabled": True}}
        fake_session.runtime = _InMemorySQLiteRuntime()
        self.addCleanup(fake_session.runtime.close)
        fake_session.application = NS(_core_reply_tool_executor=None)
        fake_session.reply_steering = PreFirstTokenSteeringCoordinator(
            runtime=fake_session.runtime,
            enabled_resolver=fake_session._resolve_pre_first_token_steering_enabled,
        )
        self.assertTrue(fake_session._resolve_pre_first_token_steering_enabled())
        fake_session._config_reader = lambda: {"runtime": {"pre_first_token_steering_enabled": False}}
        self.assertFalse(fake_session._resolve_pre_first_token_steering_enabled())
        fake_session._config_reader = lambda: {"runtime": {"pre_first_token_steering_enabled": True}}

        ctx_alice = NS(key="origin:alice", scope=NS(key="scope:group:g1"))
        ctx_bob = NS(key="origin:bob", scope=NS(key="scope:group:g1"))
        handle = fake_session.reply_steering.begin_turn(
            ctx_alice.scope.key,
            turn_id="turn-ms-1",
            channel="group",
            speaker_id="alice",
            origin_key=ctx_alice.key,
            initial_text="帮我查资料",
            event_id="m-1",
        )
        # Bob (different sender, same group scope) with explicit @bot must NOT hijack Alice's turn
        bob_decision = fake_session.try_steer_inflight_turn(
            NS(),
            context=ctx_bob,
            speaker_id="bob",
            text="顺便也看下周三",
            event_id="m-2",
            explicit_mention_bot=True,
            channel="group",
        )
        self.assertFalse(bob_decision.interrupted)
        self.assertEqual(bob_decision.block_reason, SteeringBlockReason.UNRELATED_SENDER)
        self.assertFalse(handle.abort_signal.aborted)

        # Alice (same sender) cleanly steers via scope.key
        decision = fake_session.try_steer_inflight_turn(
            NS(),
            context=ctx_alice,
            speaker_id="alice",
            text="顺便也看下周三",
            event_id="m-3",
            explicit_mention_bot=False,
            channel="group",
        )
        self.assertTrue(decision.interrupted)
        self.assertEqual(decision.merged_text, "帮我查资料\n顺便也看下周三")
        self.assertTrue(handle.abort_signal.aborted)


if __name__ == "__main__":
    unittest.main()
