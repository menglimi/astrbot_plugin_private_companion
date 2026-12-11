"""Concurrent multi-turn follow-up and host steering delivery tests (Issue #1319)."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, patch

from astrbot_host.core_reply import CORE_REPLY_CONTEXT_EXTRA
from astrbot_host.core_reply_tool_dispatch import (
    CORE_TOOL_DISPATCH_EXTRA,
    observe_core_tool_dispatch_begin,
    restore_core_tool_dispatch,
)
from astrbot_host.core_reply_turn_gate import (
    RESPONSE_STREAM,
    close_core_reply_turn,
    install_core_reply_turn,
    turn_gate,
)
from astrbot_host.private_debounce import PrivateDebounce, is_steered_followup_event
from companion_v2.conversation.private_debounce import Policy


class _ModelInterruptedBySteering(Exception):
    """Test double matching AstrBot's internal steering preemption exception."""


def _make_event(
    *,
    umo: str = "onebot:FriendMessage:u-1319",
    sender_id: str = "u-1319",
    message_id: str = "msg-1",
    text: str = "你好",
    extras: dict | None = None,
):
    store = {"enable_streaming": False}
    if extras:
        store.update(extras)
    sent = []

    async def send(message):
        sent.append(message)

    ev = NS(
        unified_msg_origin=umo,
        session_id=umo,
        message_str=text,
        message_obj=NS(
            type="FriendMessage",
            message=[NS(type="Plain", text=text)],
            message_str=text,
            message_id=message_id,
            sender=NS(user_id=sender_id),
            raw_message={"message_id": message_id},
        ),
        platform_meta=NS(name="aiocqhttp", id="qq-test"),
        created_at=1_700_000_000,
        sent=sent,
        get_platform_name=lambda: "aiocqhttp",
        get_platform_id=lambda: "qq-test",
        get_sender_id=lambda: sender_id,
        get_session_id=lambda: umo,
        get_extra=lambda key, default=None: store.get(key, default),
        set_extra=lambda key, value: store.__setitem__(key, value),
        is_stopped=lambda: False,
        send=send,
    )
    ev._extras = store
    return ev


def _llm_resp(text: str = "", *, tool: str = "", call_id: str = "call-1", is_chunk: bool = False):
    return NS(
        role="tool" if tool else "assistant",
        completion_text=text,
        result_chain=None,
        is_chunk=is_chunk,
        reasoning_content=None,
        reasoning_signature=None,
        usage=None,
        tools_call_name=[tool] if tool else [],
        tools_call_args=[{}] if tool else [],
        tools_call_ids=[call_id] if tool else [],
    )


class _SimulatedSteerableRunner:
    """Minimal multi-step runner faithful to ToolLoopAgentRunner's steering fields."""

    def __init__(self, event, round_scripts, *, streaming: bool = False):
        self.streaming = streaming
        self.req = NS(func_tool=NS(empty=lambda: False, tools=["tool_a"]), tool_calls_result=[])
        self.run_context = NS(context=NS(event=event), messages=[], run_end_reason=None)
        self._round_scripts = list(round_scripts)
        self._round_index = 0
        self._done = False
        self._aborted = False
        self._stop_requested = False
        self._pending_follow_ups: list[NS] = []
        self._steering_signal = asyncio.Event()
        self._follow_up_seq = 0
        self.final_llm_resp = None
        self.delivered_texts: list[str] = []

    def done(self) -> bool:
        return self._done

    def was_aborted(self) -> bool:
        return self._aborted

    def _is_stop_requested(self) -> bool:
        return self._stop_requested

    def follow_up(self, *, message_text: str, message_id: str | None = None):
        if self._done or self._stop_requested:
            return None
        ticket = NS(
            seq=self._follow_up_seq,
            text=message_text,
            message_id=message_id,
            consumed=False,
        )
        self._follow_up_seq += 1
        self._pending_follow_ups.append(ticket)
        self._steering_signal.set()
        return ticket

    async def _append_pending_follow_ups(self) -> None:
        if not self._pending_follow_ups:
            return
        for ticket in self._pending_follow_ups:
            ticket.consumed = True
            self.run_context.messages.append(NS(role="user", content=ticket.text))
        self._pending_follow_ups = []
        self._steering_signal.clear()

    async def _handle_function_tools(self, req, llm_response):
        yield NS(kind="tool_call_result_blocks", tool_call_result_blocks=[])

    async def _iter_llm_responses_with_fallback(self):
        script = self._round_scripts[self._round_index]
        self._round_index += 1
        if callable(script):
            script = await script(self)
        if script.get("raise") is not None:
            raise script["raise"]
        for chunk in script.get("chunks", ()):
            yield _llm_resp(chunk, is_chunk=True)
        yield _llm_resp(
            script.get("text", ""),
            tool=script.get("tool", ""),
            call_id=script.get("call_id", f"call-{self._round_index}"),
        )

    async def step(self):
        while True:
            try:
                await self._append_pending_follow_ups()
                final = None
                async for resp in self._iter_llm_responses_with_fallback():
                    if getattr(resp, "is_chunk", False):
                        if resp.completion_text:
                            self.delivered_texts.append(resp.completion_text)
                        yield NS(type="streaming_delta", text=resp.completion_text)
                        continue
                    final = resp
                if final is None:
                    return
                if final.tools_call_name:
                    if final.completion_text:
                        self.delivered_texts.append(final.completion_text)
                    async for _ in self._handle_function_tools(self.req, final):
                        pass
                    await self._append_pending_follow_ups()
                    return
                if final.completion_text and not self.streaming:
                    self.delivered_texts.append(final.completion_text)
                yield NS(type="llm_result", text=final.completion_text)
                self.final_llm_resp = final
                if self._pending_follow_ups and self.run_context.run_end_reason != "max_steps":
                    await self._append_pending_follow_ups()
                    self.final_llm_resp = None
                    return
                self._done = True
                return
            except _ModelInterruptedBySteering:
                continue


class TurnGateSteeredContinuationTests(unittest.IsolatedAsyncioTestCase):
    async def test_turn_gate_resets_emitted_and_draft_across_steered_followup_steps(self):
        event = _make_event()
        event.set_extra(CORE_REPLY_CONTEXT_EXTRA, {"prepared": {"channel": "private", "event_ref": "t-1319"}})

        async def round2_plain_then_steer(runner):
            # A follow-up arrives right as Round 2 completes a plain reply.
            runner.follow_up(message_text="顺便帮我查一下明天的安排", message_id="m-steer-2")
            return {"text": "今天已经确认好了。"}

        runner = _SimulatedSteerableRunner(
            event,
            [
                {"text": "我先翻一下记录。", "tool": "lookup_today", "call_id": "c-1"},
                round2_plain_then_steer,
                {"text": "我再看看明天的。", "tool": "lookup_tomorrow", "call_id": "c-2"},
                {"text": "明天的安排我也核对完了。"},
            ],
        )
        event.set_extra(CORE_TOOL_DISPATCH_EXTRA, {"runner": runner, "run_context": runner.run_context})
        with patch("astrbot_host.core_reply_turn_gate.discover_runner", return_value=runner):
            gate = install_core_reply_turn(event, runner.run_context)
        self.assertIsNotNone(gate)

        # Step 1: tool round prose is withheld as draft.
        _ = [item async for item in runner.step()]
        self.assertIsNotNone(gate["draft"])
        self.assertFalse(gate["closed"])

        # Step 2: plain reply delivered AND follow-up queued -> runner stays active.
        _ = [item async for item in runner.step()]
        self.assertFalse(runner.done())
        self.assertFalse(gate["closed"])
        self.assertFalse(gate["emitted"], "gate must reset emitted state for steered continuation")
        self.assertIsNone(gate["draft"])
        self.assertGreaterEqual(gate["steered_continuations"], 1)

        # Simulated after_message_sent between Step 2 and Step 3 must NOT close the gate!
        await close_core_reply_turn(event, release=False)
        self.assertFalse(gate["closed"])

        # Step 3: post-steer tool round prose is withheld again (no double-send!).
        _ = [item async for item in runner.step()]
        self.assertIsNotNone(gate["draft"])
        self.assertFalse(gate["closed"])

        # Step 4: final non-tool answer wins over Step 3 draft, then turn closes cleanly.
        _ = [item async for item in runner.step()]
        await close_core_reply_turn(event, runner.final_llm_resp, release=True)

        self.assertTrue(runner.done())
        self.assertTrue(gate["closed"])
        self.assertTrue(gate["restored"])
        self.assertNotIn(RESPONSE_STREAM, runner.__dict__)
        self.assertEqual(
            runner.delivered_texts,
            ["今天已经确认好了。", "明天的安排我也核对完了。"],
        )
        self.assertEqual(event.sent, [])

    async def test_turn_gate_survives_model_interrupted_by_steering_without_premature_send(self):
        event = _make_event()
        event.set_extra(CORE_REPLY_CONTEXT_EXTRA, {"prepared": {"channel": "private", "event_ref": "t-steer-int"}})

        async def round2_preempted(runner):
            runner.follow_up(message_text="改成查后天的", message_id="m-preempt")
            return {"raise": _ModelInterruptedBySteering()}

        runner = _SimulatedSteerableRunner(
            event,
            [
                {"text": "我先查一下今天的。", "tool": "lookup_a", "call_id": "c-1"},
                round2_preempted,
                {"text": "好的，改查后天的。这是最新结果。"},
            ],
        )
        event.set_extra(CORE_TOOL_DISPATCH_EXTRA, {"runner": runner, "run_context": runner.run_context})
        with patch("astrbot_host.core_reply_turn_gate.discover_runner", return_value=runner):
            gate = install_core_reply_turn(event, runner.run_context)

        # Step 1: tool round sets draft.
        _ = [item async for item in runner.step()]
        self.assertIsNotNone(gate["draft"])

        # Step 2: round 2 raises _ModelInterruptedBySteering -> runner retries inside step()
        # and produces the steered final answer!
        _ = [item async for item in runner.step()]
        await close_core_reply_turn(event, runner.final_llm_resp, release=True)

        self.assertEqual(event.sent, [], "steering interrupt must never prematurely send draft as provider_error")
        self.assertEqual(runner.delivered_texts, ["好的，改查后天的。这是最新结果。"])
        self.assertEqual(gate["released"], 0)
        self.assertGreaterEqual(gate["steered_continuations"], 1)
        self.assertTrue(gate["closed"])
        self.assertTrue(gate["restored"])

    async def test_close_core_reply_turn_keeps_gate_open_while_pending_follow_ups_without_seq(self):
        event = _make_event()
        event.set_extra(CORE_REPLY_CONTEXT_EXTRA, {"prepared": {"channel": "private", "event_ref": "t-noseq"}})
        runner = NS(
            streaming=False,
            req=NS(func_tool=None),
            run_context=NS(context=NS(event=event), messages=[], run_end_reason=None),
            _pending_follow_ups=[NS(text="追发消息")],
            done=lambda: False,
            was_aborted=lambda: False,
            _handle_function_tools=AsyncMock(),
            _iter_llm_responses_with_fallback=AsyncMock(),
            step=AsyncMock(),
        )
        event.set_extra(CORE_TOOL_DISPATCH_EXTRA, {"runner": runner, "run_context": runner.run_context})
        with patch("astrbot_host.core_reply_turn_gate.discover_runner", return_value=runner):
            gate = install_core_reply_turn(event, runner.run_context)

        gate["emitted"] = True
        gate["draft"] = {"text": "旧草稿", "chain": None, "fragments": []}

        # Even if release=False or req.func_tool is None, queued _pending_follow_ups must keep gate open!
        await close_core_reply_turn(event, release=False)
        self.assertFalse(gate["closed"])
        self.assertFalse(gate["emitted"])
        self.assertIsNone(gate["draft"])
        self.assertEqual(gate["steered_continuations"], 1)

        # Once follow-ups drain and runner completes, close_core_reply_turn closes cleanly.
        runner._pending_follow_ups.clear()
        runner.done = lambda: True
        await close_core_reply_turn(event, _llm_resp("最终回答"), release=True)
        self.assertTrue(gate["closed"])

    async def test_max_steps_with_pending_follow_ups_still_releases_draft_once(self):
        event = _make_event()
        event.set_extra(CORE_REPLY_CONTEXT_EXTRA, {"prepared": {"channel": "private", "event_ref": "t-max"}})
        runner = _SimulatedSteerableRunner(
            event,
            [{"text": "这是工具轮草稿。", "tool": "lookup", "call_id": "c-1"}],
        )
        event.set_extra(CORE_TOOL_DISPATCH_EXTRA, {"runner": runner, "run_context": runner.run_context})
        with patch("astrbot_host.core_reply_turn_gate.discover_runner", return_value=runner):
            gate = install_core_reply_turn(event, runner.run_context)

        _ = [item async for item in runner.step()]
        self.assertIsNotNone(gate["draft"])
        if gate["draft"].get("chain") is None:
            gate["draft"]["chain"] = NS(
                chain=[NS(type=NS(name="Plain"), text="这是工具轮草稿。")],
                get_plain_text=lambda: "这是工具轮草稿。",
            )
        # Simulate max_steps exhaustion with an unconsumed follow-up still queued.
        runner.follow_up(message_text="来不及消费的追发", message_id="m-late")
        runner.run_context.run_end_reason = "max_steps"
        runner.req.func_tool = None
        runner._done = True

        await close_core_reply_turn(event, _llm_resp(""), release=True)
        self.assertTrue(gate["closed"])
        self.assertEqual(gate["released"], 1)
        self.assertEqual(len(event.sent), 1)


class PrivateDebounceActiveRunnerSteerTests(unittest.IsolatedAsyncioTestCase):
    def _policy(self):
        return Policy(enabled=True, min_seconds=0.05, max_seconds=0.08, total_seconds=0.3)

    async def test_active_runner_bypasses_followup_without_dropping_or_clobbering_pending_owner(self):
        ev1 = _make_event(message_id="m-run-1", text="帮我查长任务")
        active_runner = NS(
            run_context=NS(context=NS(event=ev1)),
            done=lambda: False,
            was_aborted=lambda: False,
            _is_stop_requested=lambda: False,
            _pending_follow_ups=[],
        )
        runners: dict[str, object] = {ev1.unified_msg_origin: active_runner}
        manager = PrivateDebounce(
            self._policy(),
            log_enabled=False,
            active_runners_getter=lambda: runners,
        )
        self.addAsyncCleanup(manager.close)

        # Suppose an image burst is already pending for this target (non-steered media).
        img = NS(type="Image", file="pic.png")
        ev_img = _make_event(message_id="m-img-1", text="")
        img_res = manager.reserve("target-1", ev_img, "", attachments=(img,))
        self.assertIsNotNone(img_res)
        original_owner = img_res.pending.owner
        original_ticket = img_res.pending.owner_ticket

        # Plain-text follow-up arrives while runner1 is actively running:
        # must bypass debounce (return None) and MUST NOT clobber img_res owner/ticket!
        ev_followup = _make_event(message_id="m-steer-1", text="顺便也看下状态")
        self.assertTrue(manager.has_active_host_runner(ev_followup))
        self.assertIsNone(manager.reserve("target-1", ev_followup, "顺便也看下状态"))
        self.assertIs(img_res.pending.owner, original_owner)
        self.assertEqual(img_res.pending.owner_ticket, original_ticket)
        self.assertEqual(len(img_res.pending.entries), 1)

        # Same event as the active runner is NOT treated as another active runner.
        self.assertFalse(manager.has_active_host_runner(ev1))

        # Once the runner finishes, normal debounce resumes without regression.
        active_runner.done = lambda: True
        self.assertFalse(manager.has_active_host_runner(ev_followup))
        await manager.abort(img_res, event=ev_img)

        ev_next = _make_event(message_id="m-next", text="下一轮普通消息")
        res_next = manager.reserve("target-1", ev_next, "下一轮普通消息")
        self.assertIsNotNone(res_next)
        self.assertEqual(await manager.wait_for_quiet(res_next, ev_next), "ready")
        entries = await manager.finish(res_next, ev_next)
        self.assertEqual([item[1] for item in entries], ["下一轮普通消息"])

    async def test_explicitly_steered_event_bypasses_reserve_configure_and_wait(self):
        manager = PrivateDebounce(self._policy(), log_enabled=False, active_runners_getter=lambda: {})
        self.addAsyncCleanup(manager.close)

        ev_steered = _make_event(
            message_id="m-steered",
            text="追发一句",
            extras={"_steer_captured": True},
        )
        self.assertTrue(is_steered_followup_event(ev_steered))
        self.assertIsNone(manager.reserve("target-2", ev_steered, "追发一句"))

        # Event becomes marked as steered after reserve() but before configure().
        ev_late = _make_event(message_id="m-late", text="稍后被捕获")
        res_late = manager.reserve("target-2", ev_late, "稍后被捕获")
        self.assertIsNotNone(res_late)
        ev_late.set_extra("_follow_up_captured", True)
        self.assertEqual(await manager.configure(res_late, ev_late, self._policy()), "bypass")
        self.assertFalse(manager.has_active("target-2"))

    async def test_wait_for_quiet_exits_bypass_when_host_runner_becomes_live_mid_wait(self):
        runners: dict[str, object] = {}
        policy = Policy(enabled=True, min_seconds=0.4, max_seconds=0.5, total_seconds=2.0)
        manager = PrivateDebounce(
            policy,
            log_enabled=False,
            active_runners_getter=lambda: runners,
        )
        self.addAsyncCleanup(manager.close)

        ev_wait = _make_event(message_id="m-wait", text="先发一句")
        res = manager.reserve("target-3", ev_wait, "先发一句")
        self.assertIsNotNone(res)

        # Register an active runner on the same UMO while wait_for_quiet is waiting, then wake.
        ev_other = _make_event(message_id="m-other", text="另一条活跃任务")
        runners[ev_wait.unified_msg_origin] = NS(
            run_context=NS(context=NS(event=ev_other)),
            done=lambda: False,
            was_aborted=lambda: False,
            _is_stop_requested=lambda: False,
        )
        res.pending.wake.set()
        status = await asyncio.wait_for(manager.wait_for_quiet(res, ev_wait), 0.5)
        self.assertEqual(status, "bypass")
        self.assertFalse(manager.has_active("target-3"))

    async def test_soft_barge_in_rollback_and_media_still_use_debounce_normally(self):
        ev1 = _make_event(message_id="m-sb-1", text="第一句")
        runners = {
            ev1.unified_msg_origin: NS(
                run_context=NS(context=NS(event=ev1)),
                done=lambda: False,
                was_aborted=lambda: False,
                _is_stop_requested=lambda: False,
            )
        }
        manager = PrivateDebounce(
            self._policy(),
            log_enabled=False,
            active_runners_getter=lambda: runners,
        )
        self.addAsyncCleanup(manager.close)

        # Soft-barge-in carries rollback_count=1 and initial_entries -> MUST NOT bypass.
        ev2 = _make_event(message_id="m-sb-2", text="补充说明")
        res_sb = manager.reserve(
            "target-sb",
            ev2,
            "补充说明",
            rollback_count=1,
            initial_entries=((ev1, "第一句", ev1.created_at),),
        )
        self.assertIsNotNone(res_sb)
        self.assertEqual(len(res_sb.pending.entries), 2)

        # Non-text image attachment -> MUST NOT bypass for text steer.
        img = NS(type="Image", file="a.png")
        ev_img = _make_event(message_id="m-img", text="")
        res_img = manager.reserve("target-img", ev_img, "", attachments=(img,))
        self.assertIsNotNone(res_img)

    async def test_concurrent_multi_turn_steer_end_to_end_simulation(self):
        """Simulate Turn 1 running a multi-round tool loop while Turn 2 & Turn 3 steer concurrently."""
        ev1 = _make_event(message_id="m-conc-1", text="帮我执行长任务")
        ev1.set_extra(CORE_REPLY_CONTEXT_EXTRA, {"prepared": {"channel": "private", "event_ref": "conc-1"}})

        tool_started = asyncio.Event()
        steers_submitted = asyncio.Event()
        runners: dict[str, object] = {}

        async def round1_tool(runner):
            return {"text": "正在执行第一步工具。", "tool": "long_task", "call_id": "c-long-1"}

        async def round2_after_steers(runner):
            # Verify both concurrent user follow-ups were appended to runner context.
            user_texts = [getattr(m, "content", "") for m in runner.run_context.messages if getattr(m, "role", "") == "user"]
            assert "追发问题一" in user_texts and "追发问题二" in user_texts, user_texts
            return {"text": "长任务和你的两条追发都一起处理好啦。"}

        runner = _SimulatedSteerableRunner(ev1, [round1_tool, round2_after_steers])
        orig_tools = runner._handle_function_tools

        async def slow_tools(req, resp):
            tool_started.set()
            await asyncio.wait_for(steers_submitted.wait(), 2.0)
            async for item in orig_tools(req, resp):
                yield item

        runner._handle_function_tools = slow_tools
        runners[ev1.unified_msg_origin] = runner
        ev1.set_extra(CORE_TOOL_DISPATCH_EXTRA, {"runner": runner, "run_context": runner.run_context})

        debounce = PrivateDebounce(
            self._policy(),
            log_enabled=False,
            active_runners_getter=lambda: runners,
        )
        self.addAsyncCleanup(debounce.close)

        with patch("astrbot_host.core_reply_turn_gate.discover_runner", return_value=runner):
            gate = install_core_reply_turn(ev1, runner.run_context)

        async def run_turn1():
            while not runner.done():
                _ = [item async for item in runner.step()]
            await close_core_reply_turn(ev1, runner.final_llm_resp, release=True)

        turn1_task = asyncio.create_task(run_turn1())
        await asyncio.wait_for(tool_started.wait(), 2.0)

        # User sends two follow-ups while Turn 1's tool is executing.
        for mid, text in (("m-conc-2", "追发问题一"), ("m-conc-3", "追发问题二")):
            ev_f = _make_event(message_id=mid, text=text)
            # PrivateDebounce detects the active runner and bypasses without trapping/dropping.
            self.assertIsNone(debounce.reserve("target-conc", ev_f, text))
            ticket = runner.follow_up(message_text=text, message_id=mid)
            self.assertIsNotNone(ticket)

        steers_submitted.set()
        await asyncio.wait_for(turn1_task, 2.0)

        self.assertEqual(runner.delivered_texts, ["长任务和你的两条追发都一起处理好啦。"])
        self.assertEqual(ev1.sent, [])
        self.assertTrue(gate["closed"])
        self.assertTrue(gate["restored"])
        self.assertEqual(gate["steered_continuations"], 1)


try:
    from tests import astrbot_data_root  # noqa: F401
    from astrbot.core.agent.hooks import BaseAgentRunHooks
    from astrbot.core.agent.runners.tool_loop_agent_runner import ToolLoopAgentRunner
    from astrbot.core.agent.tool import FunctionTool, ToolSet
    from astrbot.core.provider.entities import ProviderRequest
    from tests.astrbot_test_compat import (
        bind_active_core_runner,
        import_function_tool_executor,
        import_run_agent,
    )
    from tests.test_core_reply_turn_gate import (
        GateEvent,
        ScriptedProvider,
        plain_text,
        sent_text,
        text_round,
        tool_round,
    )
    _HAS_ASTRBOT_RUNNER = hasattr(ToolLoopAgentRunner, "follow_up")
except Exception:
    _HAS_ASTRBOT_RUNNER = False


@unittest.skipUnless(_HAS_ASTRBOT_RUNNER, "AstrBot ToolLoopAgentRunner with follow_up() not installed")
class RealToolLoopRunnerSteerTests(unittest.IsolatedAsyncioTestCase):
    async def test_real_tool_loop_runner_delivers_steered_followup_without_double_send(self):
        run_agent = import_run_agent()
        FunctionToolExecutor = import_function_tool_executor()

        class SteerTriggerTool(FunctionTool):
            def __init__(self):
                super().__init__(
                    name="companion_v2_group_participation_choose",
                    description="Steer test tool",
                    parameters={"type": "object", "properties": {}},
                )
                self.runner = None
                self.calls = 0

            async def call(self, context, **kwargs):
                self.calls += 1
                if self.calls == 1 and self.runner is not None:
                    self.runner.follow_up(message_text="顺便帮我再核对一下明天")
                return '{"state":"succeeded","effect":"none","payload":{}}'

        for streaming in (False, True):
            with self.subTest(streaming=streaming):
                event = GateEvent(buffered=True)
                event.set_extra(CORE_REPLY_CONTEXT_EXTRA, {"prepared": {"channel": "private", "event_ref": "real-1319"}})
                tool = SteerTriggerTool()
                provider = ScriptedProvider([
                    tool_round("我先查一下今天的。"),
                    tool_round("收到追发，顺便核对明天。", call_id="call-2"),
                    text_round("今天和明天的安排都核对好了。"),
                ])
                request = ProviderRequest(prompt="帮我查今天", func_tool=ToolSet(tools=[tool]), contexts=[])
                wrapper = NS(context=NS(event=event), messages=[], tool_call_timeout=5)
                gate_holder: dict = {}

                class Hooks(BaseAgentRunHooks):
                    async def on_agent_begin(self, run_context):
                        observe_core_tool_dispatch_begin(event, run_context)
                        gate_holder["gate"] = install_core_reply_turn(event, run_context)

                    async def on_agent_done(self, run_context, response):
                        await close_core_reply_turn(event, response, release=True)
                        restore_core_tool_dispatch(event, run_context)

                runner = ToolLoopAgentRunner()
                await runner.reset(
                    provider, request, wrapper, FunctionToolExecutor(), Hooks(), streaming=streaming,
                )
                tool.runner = runner
                chains = []
                with bind_active_core_runner(event, wrapper, runner):
                    async for chain in run_agent(runner, 8, False, False):
                        chains.append(chain)

                delivered = "".join(plain_text(c) for c in chains) + sent_text(event)
                self.assertEqual(delivered, "今天和明天的安排都核对好了。")
                self.assertEqual(tool.calls, 2)
                self.assertTrue(gate_holder["gate"]["closed"])
                self.assertGreaterEqual(gate_holder["gate"]["steered_continuations"], 1)

    async def test_real_tool_loop_runner_plain_reply_then_steered_continuation_delivers_both(self):
        run_agent = import_run_agent()
        FunctionToolExecutor = import_function_tool_executor()

        class SimpleTool(FunctionTool):
            def __init__(self):
                super().__init__(
                    name="companion_v2_group_participation_choose",
                    description="Simple tool",
                    parameters={"type": "object", "properties": {}},
                )
                self.calls = 0

            async def call(self, context, **kwargs):
                self.calls += 1
                return '{"state":"succeeded","effect":"none","payload":{}}'

        event = GateEvent(buffered=True)
        event.set_extra(CORE_REPLY_CONTEXT_EXTRA, {"prepared": {"channel": "private", "event_ref": "real-plain-steer"}})
        tool = SimpleTool()
        runner_ref: dict = {}

        class SteerOnPlainResponseHooks(BaseAgentRunHooks):
            def __init__(self):
                self.steered = False

            async def on_agent_begin(self, run_context):
                observe_core_tool_dispatch_begin(event, run_context)
                runner_ref["gate"] = install_core_reply_turn(event, run_context)

            async def on_llm_response(self, run_context, resp):
                if not self.steered and not getattr(resp, "tools_call_name", None):
                    self.steered = True
                    # Follow-up arrives right before _complete_with_assistant_response checks _pending_follow_ups!
                    runner_ref["runner"].follow_up(message_text="再帮我查一个细节")

            async def on_agent_done(self, run_context, response):
                await close_core_reply_turn(event, response, release=True)
                restore_core_tool_dispatch(event, run_context)

        provider = ScriptedProvider([
            text_round("第一部分已经答复。"),
            tool_round("正在补查这个细节。", call_id="call-steer-2"),
            text_round("细节查好了，结果在这里。"),
        ])
        request = ProviderRequest(prompt="先答第一部分", func_tool=ToolSet(tools=[tool]), contexts=[])
        wrapper = NS(context=NS(event=event), messages=[], tool_call_timeout=5)
        runner = ToolLoopAgentRunner()
        runner_ref["runner"] = runner
        await runner.reset(
            provider, request, wrapper, FunctionToolExecutor(), SteerOnPlainResponseHooks(), streaming=False,
        )
        chains = []
        with bind_active_core_runner(event, wrapper, runner):
            async for chain in run_agent(runner, 8, False, False):
                chains.append(chain)

        visible = [plain_text(c) for c in chains if plain_text(c)]
        self.assertEqual(visible, ["第一部分已经答复。", "细节查好了，结果在这里。"])
        self.assertEqual(sent_text(event), "")
        self.assertEqual(tool.calls, 1)
        self.assertTrue(runner_ref["gate"]["closed"])
        self.assertGreaterEqual(runner_ref["gate"]["steered_continuations"], 1)


if __name__ == "__main__":
    unittest.main()
