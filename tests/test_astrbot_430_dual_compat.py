"""Dual-version compatibility tests for AstrBot v4.28-v4.29.4 and v4.30.2+."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
import json
from pathlib import Path
import sys
import tempfile
import types
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, Mock, patch

from tests import astrbot_data_root  # noqa: F401 - isolate AstrBot SDK data root

from astrbot_host import astrbot_compat
from astrbot_host import core_reply_segmentation  # noqa: F401 - keep patch targets importable under SDK stubs
from astrbot_host.core_reply import CORE_REPLY_CONTEXT_EXTRA
from astrbot_host.core_reply_followup_guard import (
    CoreReplyFollowUpGuard,
    _default_active_runners,
    _default_host_serializes_media,
    runner_can_capture_followup,
)
from astrbot_host.core_reply_tool_dispatch import (
    CORE_TOOL_DISPATCH_EXTRA,
    observe_core_tool_dispatch_begin,
    restore_core_tool_dispatch,
)
from astrbot_host.core_reply_turn_gate import (
    CORE_TURN_GATE_EXTRA,
    install_core_reply_turn,
)
from astrbot_host.dsh.reply import deliver_report
from astrbot_host.dsh.store import BridgeStore
from astrbot_host.news import AstrBotWebSearchNewsPort
from astrbot_host.voice import singsing_route_available
from companion_v2.foundation.outcome import Outcome


def _make_module(name: str, **attrs) -> types.ModuleType:
    mod = types.ModuleType(name)
    mod.__dict__.update(attrs)
    return mod


def _stub_event(
    *,
    umo: str = "onebot_qq:FriendMessage:1001",
    sender_id: str = "u-1",
    text: str = "hello",
    components: list | tuple = (),
    extras: dict | None = None,
):
    extra_store = dict(extras or {})
    ev = NS(
        unified_msg_origin=umo,
        session_id=umo,
        message_str=text,
        call_llm=False,
        platform_meta=NS(name="aiocqhttp", id="qq-main"),
        message_obj=NS(
            sender=NS(user_id=sender_id),
            message=list(components),
            session_id="1001",
            message_id="msg-1",
        ),
        sent=[],
        _stopped=False,
        result=None,
    )
    ev.get_sender_id = lambda: sender_id
    ev.get_messages = lambda: ev.message_obj.message
    ev.get_extra = lambda key, default=None: extra_store.get(key, default)
    ev.set_extra = lambda key, value: extra_store.__setitem__(key, value)
    ev.is_stopped = lambda: ev._stopped
    ev.get_platform_id = lambda: "qq-main"
    ev.get_platform_name = lambda: "aiocqhttp"

    def set_result(result):
        ev.result = result

    def plain_result(body):
        res = NS(text=body, content_type=None)
        res.set_result_content_type = lambda ct: setattr(res, "content_type", ct) or res
        return res

    async def send(msg):
        ev.sent.append(msg)

    ev.set_result = set_result
    ev.plain_result = plain_result
    ev.send = send
    return ev


class _FakeModelValue:
    """Minimal stand-in matching Pydantic OutputValue / RunnerEventPayload."""

    def __init__(self, **kwargs):
        self.__dict__.update(kwargs)

    def model_copy(self, *, deep: bool = False):
        clone = type(self).__new__(type(self))
        clone.__dict__.update(self.__dict__)
        return clone


class _FakeTurnStatus:
    COMPLETED = NS(value="completed")
    CANCELLED = NS(value="cancelled")
    FAILED = NS(value="failed")


class _FakeTextDelta(_FakeModelValue):
    def __init__(self, *, message_id: str, part_index: int = 0, text: str = ""):
        super().__init__(type="text.delta", message_id=message_id, part_index=part_index, text=text)


class _FakeMessageCompleted(_FakeModelValue):
    def __init__(self, *, message_id: str, content=(), status=None):
        super().__init__(
            type="message.completed",
            message_id=message_id,
            content=tuple(content),
            status=status or _FakeTurnStatus.COMPLETED,
        )


class _FakeRequestFinished(_FakeModelValue):
    def __init__(self, *, request_id: str, status=None):
        super().__init__(
            type="request.finished",
            request_id=request_id,
            status=status or _FakeTurnStatus.COMPLETED,
        )


class _FakePlainOutput(_FakeModelValue):
    def __init__(self, *, text: str):
        super().__init__(type="plain", text=text)


class _FakeAgentResponse:
    def __init__(self, *, type: str, data=None):
        self.type = type
        self.data = data


class _FakeAgentResponseData:
    def __init__(self, *, chain=None):
        self.chain = chain


class _FakeMessageChain:
    def __init__(self, *, type: str | None = None, chain=None):
        self.type = type
        self.chain = list(chain or [])

    def message(self, text: str):
        self.chain.append(NS(type=NS(name="Plain"), text=text))
        return self

    def get_plain_text(self):
        return "".join(getattr(p, "text", "") for p in self.chain)


class Seam1ToolDispatchDualCompatTests(unittest.IsolatedAsyncioTestCase):
    """Seam 1: follow-up consumption pause, single on_agent_done, and image_parts."""

    async def test_430_append_pending_follow_ups_paused_during_batch_and_skip(self):
        umo = "onebot_qq:GroupMessage:4302"
        event = _stub_event(
            umo=umo,
            extras={CORE_REPLY_CONTEXT_EXTRA: {"prepared": {"channel": "group"}}},
        )
        appended = []
        resolved = []
        done_hooks = []

        class MockRunner430:
            MAX_STEPS_REACHED_PROMPT = "max steps"

            def __init__(self, run_context):
                self.run_context = run_context
                self.req = NS(func_tool=NS(tools=[]), tool_calls_result=[])
                self._step_budget_max = 8
                self._step_budget_used = 1
                self._done = False
                self._done_hook_called = False
                self.final_llm_resp = None
                self.stats = NS(end_time=0)
                self.agent_hooks = NS(
                    on_agent_done=AsyncMock(side_effect=lambda rc, resp: done_hooks.append(resp))
                )

            def done(self):
                return self._done

            def _transition_state(self, _state):
                self._done = True

            async def _append_pending_follow_ups(self):
                appended.append("flushed")

            def _resolve_unconsumed_follow_ups(self):
                resolved.append("resolved")

            async def _handle_function_tools(self, req, llm_response):
                # Calling _append_pending_follow_ups inside an active batch must be deferred.
                await self._append_pending_follow_ups()
                self.batch_checked_appended = list(appended)
                if event.get_extra(CORE_REPLY_CONTEXT_EXTRA).get("trigger_skip"):
                    event.get_extra(CORE_REPLY_CONTEXT_EXTRA)["group_participation"] = {"mode": "skip"}
                yield NS(kind="tool_call_result_blocks", tool_call_result_blocks=[NS(content="ok")])

            async def step(self):
                async for _ in self._handle_function_tools(self.req, NS(tools_call_name=["t"], tools_call_ids=["c1"], tools_call_args=[{}])):
                    pass
                # Matches AstrBot 4.30 ToolLoopAgentRunner._step line 1503:
                await self._append_pending_follow_ups()
                if False:
                    yield None

        session = NS(_runner=None)
        turn = NS(session=session)
        runtime = NS(active_turn=lambda key: turn if key == umo else None)
        run_context = NS(context=NS(event=event, _runtime=runtime), messages=[])
        runner = MockRunner430(run_context)
        session._runner = runner

        follow_up_430 = _make_module("astrbot.core.pipeline.process_stage.follow_up")
        base_mod = _make_module("astrbot.core.agent.runners.base", AgentState=NS(DONE="done"))
        entities_mod = _make_module("astrbot.core.provider.entities", LLMResponse=lambda **kw: NS(**kw))

        # Case A: Non-skipped batch defers during batch, then flushes cleanly.
        with patch.dict(sys.modules, {
            "astrbot.core.pipeline.process_stage.follow_up": follow_up_430,
            "astrbot.core.agent.runners.base": base_mod,
            "astrbot.core.provider.entities": entities_mod,
        }), patch("astrbot_host.core_reply.assert_core_reply_connection"), patch(
            "astrbot_host.core_reply.watch_core_reply_connection"
        ):
            state = observe_core_tool_dispatch_begin(event, run_context)
            self.assertIsNotNone(state)
            self.assertIn("_append_pending_follow_ups", state["methods"])
            async for _ in runner.step():
                pass
            self.assertEqual(runner.batch_checked_appended, [])
            self.assertGreaterEqual(len(appended), 1)
            restore_core_tool_dispatch(event, run_context)

        # Case B: Skipped batch pauses _append_pending_follow_ups both during batch AND at step exit,
        # releases unconsumed follow-ups on silent completion, and fires on_agent_done once.
        appended.clear()
        resolved.clear()
        done_hooks.clear()
        event.get_extra(CORE_REPLY_CONTEXT_EXTRA)["trigger_skip"] = True
        runner2 = MockRunner430(run_context)
        session._runner = runner2
        with patch.dict(sys.modules, {
            "astrbot.core.pipeline.process_stage.follow_up": follow_up_430,
            "astrbot.core.agent.runners.base": base_mod,
            "astrbot.core.provider.entities": entities_mod,
        }), patch("astrbot_host.core_reply.assert_core_reply_connection"), patch(
            "astrbot_host.core_reply.watch_core_reply_connection"
        ):
            state2 = observe_core_tool_dispatch_begin(event, run_context)
            self.assertIsNotNone(state2)
            async for _ in runner2.step():
                pass
            self.assertEqual(appended, [], "skipped turn must never consume pending follow-ups")
            self.assertGreaterEqual(len(resolved), 1, "unconsumed follow-ups must be released")
            self.assertEqual(len(done_hooks), 1)
            self.assertTrue(runner2._done_hook_called)
            self.assertTrue(state2["restored"])

    async def test_429_cached_image_and_430_image_parts_and_prepare_tool_result(self):
        umo = "onebot_qq:FriendMessage:4303"
        event = _stub_event(
            umo=umo,
            extras={CORE_REPLY_CONTEXT_EXTRA: {"prepared": {"channel": "private"}}},
        )
        observed_gen, observed_react, observed_ext = [], [], []

        def fake_gen(ev, img):
            observed_gen.append((img.tool_name, img.tool_call_id, img.file_path))

        def fake_react(ev, img):
            observed_react.append((img.tool_name, img.tool_call_id, img.file_path))

        def fake_ext(ev, img):
            observed_ext.append((img.tool_name, img.tool_call_id, img.file_path))

        # 1. Mocked v4.29.4: kind == "cached_image"
        run_ctx_429 = NS(context=NS(event=event), messages=[])

        class Runner429:
            def __init__(self):
                self.run_context = run_ctx_429
                self.req = NS(func_tool=None)

            def done(self):
                return True

            def _consume_follow_up_notice(self):
                return ""

            async def _handle_function_tools(self, req, llm_response):
                yield NS(
                    kind="cached_image",
                    cached_image=NS(
                        tool_name="mcp_flux_generate",
                        tool_call_id="call-429",
                        file_path="/tmp/call-429_0.png",
                        mime_type="image/png",
                    ),
                )
                yield NS(kind="tool_call_result_blocks", tool_call_result_blocks=[NS(content="ok")])

            async def step(self):
                if False:
                    yield None

        runner_429 = Runner429()
        follow_up_429 = _make_module(
            "astrbot.core.pipeline.process_stage.follow_up",
            _ACTIVE_AGENT_RUNNERS={umo: runner_429},
        )
        with patch.dict(sys.modules, {"astrbot.core.pipeline.process_stage.follow_up": follow_up_429}), \
             patch("astrbot_host.core_reply.assert_core_reply_connection"), \
             patch("astrbot_host.core_reply.watch_core_reply_connection"), \
             patch("astrbot_host.core_reply_image_delivery.observe_generated_image_cache", side_effect=fake_gen), \
             patch("astrbot_host.core_reply_reactions.observe_core_cached_image", side_effect=fake_react), \
             patch("astrbot_host.core_reply_external_images.observe_external_cached_image", side_effect=fake_ext):
            observe_core_tool_dispatch_begin(event, run_ctx_429)
            resp = NS(tools_call_name=["mcp_flux_generate"], tools_call_ids=["call-429"], tools_call_args=[{}])
            async for _ in runner_429._handle_function_tools(runner_429.req, resp):
                pass
            restore_core_tool_dispatch(event, run_ctx_429)

        self.assertEqual(observed_gen, [("mcp_flux_generate", "call-429", "/tmp/call-429_0.png")])
        self.assertEqual(observed_react, [("mcp_flux_generate", "call-429", "/tmp/call-429_0.png")])
        self.assertEqual(observed_ext, [("mcp_flux_generate", "call-429", "/tmp/call-429_0.png")])

        # 2. Mocked v4.30.2+: kind == "image_parts" (without prepare_tool_result)
        observed_gen.clear()
        observed_react.clear()
        observed_ext.clear()
        session = NS(_runner=None)
        turn = NS(session=session)
        runtime = NS(active_turn=lambda key: turn if key == umo else None)
        run_ctx_430 = NS(context=NS(event=event, _runtime=runtime), messages=[])

        class Runner430ImageParts:
            def __init__(self):
                self.run_context = run_ctx_430
                self.req = NS(func_tool=None)

            def done(self):
                return True

            async def _handle_function_tools(self, req, llm_response):
                yield NS(
                    kind="image_parts",
                    image_parts=[
                        NS(type="text", text="[Image from tool 'companion_v2_reaction_search', path='/tmp/call-430_0.webp']"),
                        NS(
                            type="image_url",
                            image_url=NS(
                                url="data:image/webp;base64,UklGRg==",
                                id="/tmp/call-430_0.webp",
                                tool_result_index=0,
                            ),
                        ),
                    ],
                )
                yield NS(kind="tool_call_result_blocks", tool_call_result_blocks=[NS(content="ok")])

            async def step(self):
                if False:
                    yield None

        runner_430 = Runner430ImageParts()
        session._runner = runner_430
        follow_up_430 = _make_module("astrbot.core.pipeline.process_stage.follow_up")
        with patch.dict(sys.modules, {"astrbot.core.pipeline.process_stage.follow_up": follow_up_430}), \
             patch("astrbot_host.core_reply.assert_core_reply_connection"), \
             patch("astrbot_host.core_reply.watch_core_reply_connection"), \
             patch("astrbot_host.core_reply_image_delivery.observe_generated_image_cache", side_effect=fake_gen), \
             patch("astrbot_host.core_reply_reactions.observe_core_cached_image", side_effect=fake_react), \
             patch("astrbot_host.core_reply_external_images.observe_external_cached_image", side_effect=fake_ext):
            observe_core_tool_dispatch_begin(event, run_ctx_430)
            resp = NS(tools_call_name=["companion_v2_reaction_search"], tools_call_ids=["call-430"], tools_call_args=[{}])
            async for _ in runner_430._handle_function_tools(runner_430.req, resp):
                pass
            restore_core_tool_dispatch(event, run_ctx_430)

        self.assertEqual(observed_gen, [("companion_v2_reaction_search", "call-430", "/tmp/call-430_0.webp")])
        self.assertEqual(observed_react, [("companion_v2_reaction_search", "call-430", "/tmp/call-430_0.webp")])
        self.assertEqual(observed_ext, [("companion_v2_reaction_search", "call-430", "/tmp/call-430_0.webp")])

        # 3. Mocked v4.30.2+ with prepare_tool_result AND image_parts: deduplicated (only 1 notify!),
        #    and still captures when image_parts is empty (text-only model).
        observed_gen.clear()
        observed_react.clear()
        observed_ext.clear()

        class Runner430WithPrepare:
            def __init__(self):
                self.run_context = run_ctx_430
                self.req = NS(func_tool=None)

            def done(self):
                return True

            async def prepare_tool_result(self, *, result, tool_call_id, tool_name):
                return "cached", [
                    NS(tool_name=tool_name, tool_call_id=tool_call_id, file_path="/tmp/prep_0.png", mime_type="image/png"),
                    NS(tool_name=tool_name, tool_call_id=tool_call_id, file_path="/tmp/prep_textonly_1.png", mime_type="image/png"),
                ]

            async def _handle_function_tools(self, req, llm_response):
                await self.prepare_tool_result(result=None, tool_call_id="call-prep", tool_name="mcp_flux_generate")
                # Only first image echoed in image_parts; second omitted (simulating modality filter).
                yield NS(
                    kind="image_parts",
                    image_parts=[
                        NS(type="text", text="[Image from tool 'mcp_flux_generate', path='/tmp/prep_0.png']"),
                        NS(type="image_url", image_url=NS(url="data:image/png;base64,AA==", id="/tmp/prep_0.png", tool_result_index=0)),
                    ],
                )
                yield NS(kind="tool_call_result_blocks", tool_call_result_blocks=[NS(content="ok")])

            async def step(self):
                if False:
                    yield None

        runner_prep = Runner430WithPrepare()
        session._runner = runner_prep
        with patch.dict(sys.modules, {"astrbot.core.pipeline.process_stage.follow_up": follow_up_430}), \
             patch("astrbot_host.core_reply.assert_core_reply_connection"), \
             patch("astrbot_host.core_reply.watch_core_reply_connection"), \
             patch("astrbot_host.core_reply_image_delivery.observe_generated_image_cache", side_effect=fake_gen), \
             patch("astrbot_host.core_reply_reactions.observe_core_cached_image", side_effect=fake_react), \
             patch("astrbot_host.core_reply_external_images.observe_external_cached_image", side_effect=fake_ext):
            observe_core_tool_dispatch_begin(event, run_ctx_430)
            resp = NS(tools_call_name=["mcp_flux_generate"], tools_call_ids=["call-prep"], tools_call_args=[{}])
            async for _ in runner_prep._handle_function_tools(runner_prep.req, resp):
                pass
            restore_core_tool_dispatch(event, run_ctx_430)

        self.assertEqual(
            observed_ext,
            [
                ("mcp_flux_generate", "call-prep", "/tmp/prep_0.png"),
                ("mcp_flux_generate", "call-prep", "/tmp/prep_textonly_1.png"),
            ],
        )


class Seam2FollowUpGuardDualCompatTests(unittest.IsolatedAsyncioTestCase):
    """Seam 2: _default_active_runners and _default_host_serializes_media on 4.29 & 4.30."""

    async def test_429_and_430_active_runner_discovery_and_media_barrier(self):
        umo = "onebot_qq:GroupMessage:4305"
        ev1 = _stub_event(umo=umo, sender_id="u1", text="hi", components=[NS(type="Plain", text="hi")])
        ev2 = _stub_event(umo=umo, sender_id="u1", text="", components=[NS(type="Image", file="a.png")])
        ev_other_sender = _stub_event(umo=umo, sender_id="u2", text="", components=[NS(type="Image", file="b.png")])

        # 1. Mocked v4.29.4
        runner_429 = NS(done=lambda: False, _is_stop_requested=lambda: False, run_context=NS(context=NS(event=ev1)))
        follow_up_429 = _make_module(
            "astrbot.core.pipeline.process_stage.follow_up",
            _ACTIVE_AGENT_RUNNERS={umo: runner_429},
            _FOLLOW_UP_ORDER_STATE={},
        )
        with patch.dict(sys.modules, {"astrbot.core.pipeline.process_stage.follow_up": follow_up_429}):
            self.assertIs(_default_active_runners(), follow_up_429._ACTIVE_AGENT_RUNNERS)
            self.assertFalse(_default_host_serializes_media())
            guard = CoreReplyFollowUpGuard(host_poll_interval_seconds=0.01)
            self.assertTrue(guard.has_active_turn(ev2))
            self.assertFalse(guard.has_active_turn(ev_other_sender))

        # 2. Mocked v4.30.2+ (no _ACTIVE_AGENT_RUNNERS, uses runtime.active_turn(umo))
        active_turns: dict[str, object] = {}
        runner_430 = NS(done=lambda: False, _is_stop_requested=lambda: False, run_context=NS(context=NS(event=ev1)))
        turn_430 = NS(
            done=False,
            cancellation_requested=False,
            _cancel_requested=False,
            _stop_task=None,
            input=NS(event=ev1),
            session=NS(_runner=runner_430),
        )
        active_turns[umo] = turn_430
        runtime_430 = NS(
            _active_main=active_turns,
            active_turn=lambda key: active_turns.get(key),
        )
        star_cls = NS(context=NS(agent=NS(_runtimes={"astrbot": runtime_430})))
        star_mod = _make_module(
            "astrbot.core.star.star",
            star_registry=[NS(star_cls=star_cls)],
            star_map={"plugin.main": NS(star_cls=star_cls)},
        )
        follow_up_430 = _make_module(
            "astrbot.core.pipeline.process_stage.follow_up",
            _FOLLOW_UP_ORDER_STATE={},
        )
        mention_render_stock = _make_module(
            "astrbot.core.message.mention_render",
            follow_up_text=lambda _e: ("", None),
        )
        with patch.dict(sys.modules, {
            "astrbot.core.pipeline.process_stage.follow_up": follow_up_430,
            "astrbot.core.star.star": star_mod,
            "astrbot.core.message.mention_render": mention_render_stock,
        }):
            runners = _default_active_runners()
            self.assertIsNotNone(runners)
            self.assertIs(runners.get(umo), runner_430)
            # Stale session._runner belonging to a later turn must not match turn_430.
            later_ev = _stub_event(umo=umo, sender_id="u1", text="later")
            turn_430.session._runner = NS(
                run_context=NS(context=NS(event=later_ev)),
                done=lambda: False,
                _is_stop_requested=lambda: False,
            )
            self.assertIsNone(runners.get(umo))
            turn_430.session._runner = runner_430
            self.assertFalse(_default_host_serializes_media())
            guard = CoreReplyFollowUpGuard(host_poll_interval_seconds=0.01)
            self.assertTrue(guard.has_active_turn(ev2))
            self.assertFalse(guard.has_active_turn(ev_other_sender))

            # Media follow-up waits until the 4.30 runtime clears active_turn(umo)!
            waiter = asyncio.create_task(guard.enter(ev2, event_ref="m-430", channel="group"))
            await asyncio.sleep(0.03)
            self.assertFalse(waiter.done())
            active_turns.pop(umo, None)
            outcome = await asyncio.wait_for(waiter, timeout=1.0)
            self.assertTrue(outcome["waited"])
            self.assertEqual(outcome["reason"], "prior_turn_finished")
            guard.finish_turn(ev2)

        # 3. Direct AgentTurn (without session._runner) eligibility checks
        bare_turn = NS(
            done=False,
            cancellation_requested=False,
            _cancel_requested=False,
            _stop_task=None,
            input=NS(event=ev1),
        )
        self.assertTrue(runner_can_capture_followup(bare_turn, "u1", exclude_event=ev2))
        bare_turn.done = True
        self.assertFalse(runner_can_capture_followup(bare_turn, "u1", exclude_event=ev2))
        bare_turn.done = False
        bare_turn.cancellation_requested = True
        self.assertFalse(runner_can_capture_followup(bare_turn, "u1", exclude_event=ev2))

        # 4. Patched host with extract_plain_steering_text on mention_render returns True
        mention_render_patched = _make_module(
            "astrbot.core.message.mention_render",
            extract_plain_steering_text=lambda _e: None,
        )
        with patch.dict(sys.modules, {
            "astrbot.core.pipeline.process_stage.follow_up": follow_up_430,
            "astrbot.core.message.mention_render": mention_render_patched,
        }):
            self.assertTrue(_default_host_serializes_media())


class Seam3TurnGateDualCompatTests(unittest.IsolatedAsyncioTestCase):
    """Seam 3: core_reply_turn_gate gated_step on 4.29 AgentResponse and 4.30 RunnerEventPayload."""

    def _install_gate_with_step(self, event, step_fn, *, streaming=False, aborted_ref=None, done_ref=None, is_430=False):
        aborted_ref = aborted_ref or [False]
        done_ref = done_ref or [False]

        class StubRunner:
            def __init__(self):
                self.streaming = streaming
                self.req = NS(func_tool=NS(tools=[NS(name="t")]), tool_calls_result=[])
                self.run_context = NS(context=NS(event=event))
                if is_430:
                    self._events = NS(active=True)

            async def _iter_llm_responses_with_fallback(self):
                if False:
                    yield None

            async def _handle_function_tools(self, *args, **kwargs):
                if False:
                    yield None

            async def step(self):
                async for item in step_fn():
                    yield item

            def done(self):
                return done_ref[0]

            def was_aborted(self):
                return aborted_ref[0]

        runner = StubRunner()
        event.set_extra(CORE_REPLY_CONTEXT_EXTRA, {"prepared": {"channel": "group"}})
        event.set_extra(CORE_TOOL_DISPATCH_EXTRA, {"runner": runner, "run_context": runner.run_context})
        with patch("astrbot_host.core_reply_turn_gate.discover_runner", return_value=runner):
            gate = install_core_reply_turn(event, runner.run_context)
        self.assertIsNotNone(gate)
        return runner, gate

    async def test_429_aborted_agent_response_releases_draft_before_abort(self):
        event = _stub_event(extras={"enable_streaming": False})
        aborted = [False]
        done = [False]

        async def step_429():
            aborted[0] = True
            done[0] = True
            yield _FakeAgentResponse(type="aborted", data=_FakeAgentResponseData(chain=_FakeMessageChain(type="aborted")))

        runner, gate = self._install_gate_with_step(event, step_429, streaming=False, aborted_ref=aborted, done_ref=done, is_430=False)
        gate["draft"] = {"fragments": [], "text": "草稿内容", "chain": None}

        resp_mod = _make_module(
            "astrbot.core.agent.response",
            AgentResponse=_FakeAgentResponse,
            AgentResponseData=_FakeAgentResponseData,
        )
        chain_mod = _make_module(
            "astrbot.core.message.message_event_result",
            MessageChain=_FakeMessageChain,
        )
        with patch.dict(sys.modules, {
            "astrbot.core.agent.response": resp_mod,
            "astrbot.core.message.message_event_result": chain_mod,
        }):
            items = [item async for item in runner.step()]

        self.assertEqual([item.type for item in items], ["llm_result", "aborted"])
        self.assertEqual(items[0].data.chain.get_plain_text(), "草稿内容")
        self.assertEqual(gate["released"], 1)
        self.assertIsNone(gate["draft"])

    async def test_430_cancelled_runner_event_releases_pydantic_payload_and_preserves_cancel(self):
        events_mod = _make_module(
            "astrbot.core.agent.events",
            MessageCompleted=_FakeMessageCompleted,
            TextDelta=_FakeTextDelta,
            TurnStatus=_FakeTurnStatus,
        )
        output_mod = _make_module("astrbot.core.agent.output", PlainOutput=_FakePlainOutput)
        content_mod = _make_module("astrbot.core.agent_output_content", content_from_chain=lambda c: (_FakePlainOutput(text=c.get_plain_text()),))

        for streaming in (False, True):
            with self.subTest(streaming=streaming):
                event = _stub_event(extras={"enable_streaming": streaming})
                aborted = [False]
                done = [False]
                cancelled_msg = _FakeMessageCompleted(
                    message_id="orig-1",
                    content=(),
                    status=_FakeTurnStatus.CANCELLED,
                )

                async def step_430():
                    # Steering RequestFinished(cancelled) while NOT aborted must NOT release early!
                    yield _FakeRequestFinished(request_id="req-steer", status=_FakeTurnStatus.CANCELLED)
                    self.assertIsNotNone(gate["draft"], "mid-turn steering cancel must not prematurely release draft")
                    aborted[0] = True
                    done[0] = True
                    yield cancelled_msg

                runner, gate = self._install_gate_with_step(
                    event, step_430, streaming=streaming, aborted_ref=aborted, done_ref=done, is_430=True
                )
                gate["draft"] = {
                    "fragments": [NS(completion_text="第一段"), NS(completion_text="第二段")] if streaming else [],
                    "text": "第一段第二段",
                    "chain": None,
                }
                with patch.dict(sys.modules, {
                    "astrbot.core.agent.events": events_mod,
                    "astrbot.core.agent.output": output_mod,
                    "astrbot.core.agent_output_content": content_mod,
                }):
                    items = [item async for item in runner.step()]

                # Every emitted item must support model_copy(deep=True) (AgentTurn.emit contract).
                for item in items:
                    copied = item.model_copy(deep=True)
                    self.assertEqual(copied.type, item.type)
                self.assertIs(items[-1], cancelled_msg, "cancellation payload must never be dropped")
                self.assertEqual(items[-1].status, _FakeTurnStatus.CANCELLED)
                self.assertEqual(gate["released"], 1)
                self.assertIsNone(gate["draft"])
                if streaming:
                    self.assertEqual([item.type for item in items], [
                        "request.finished", "text.delta", "text.delta", "message.completed", "message.completed"
                    ])
                    self.assertEqual(items[1].message_id, items[3].message_id)
                    self.assertEqual(items[1].text + items[2].text, "第一段第二段")
                else:
                    self.assertEqual([item.type for item in items], [
                        "request.finished", "message.completed", "message.completed"
                    ])
                    self.assertEqual(items[1].content[0].text, "第一段第二段")

    async def test_430_recall_abort_suppresses_draft_on_empty_abort_and_cancelled_message(self):
        events_mod = _make_module(
            "astrbot.core.agent.events",
            MessageCompleted=_FakeMessageCompleted,
            TextDelta=_FakeTextDelta,
            TurnStatus=_FakeTurnStatus,
        )
        output_mod = _make_module("astrbot.core.agent.output", PlainOutput=_FakePlainOutput)
        event = _stub_event(extras={"enable_streaming": False})
        aborted = [True]
        done = [True]

        async def empty_aborted_step():
            if False:
                yield None

        runner, gate = self._install_gate_with_step(
            event, empty_aborted_step, streaming=False, aborted_ref=aborted, done_ref=done, is_430=True
        )
        event.get_extra(CORE_REPLY_CONTEXT_EXTRA)["recall_aborted"] = True
        gate["draft"] = {"fragments": [], "text": "被撤回不应发出", "chain": None}

        with patch.dict(sys.modules, {
            "astrbot.core.agent.events": events_mod,
            "astrbot.core.agent.output": output_mod,
        }):
            items = [item async for item in runner.step()]

        self.assertEqual(items, [])
        self.assertEqual(gate["released"], 0)
        self.assertIsNone(gate["draft"])


class Seam4DshReplyDualCompatTests(unittest.IsolatedAsyncioTestCase):
    """Seam 4: dsh/reply.py routing through astrbot_compat on both 4.29 and 4.30."""

    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.store = BridgeStore(Path(self.tmpdir.name) / "bridge.sqlite3")
        self.session = {
            "externalSessionId": "task-1",
            "role_key": "role-1",
            "title": "Demo Task",
            "platform_id": "qq-main",
            "account_id": "10000",
            "peer_id": "20000",
        }

    def tearDown(self):
        self.store.close()
        self.tmpdir.cleanup()

    def _setup_service_and_report(self, report_id: str, event):
        report = {"id": report_id, "owner": "owner-1", "payload": {"kind": "error", "status": "failed"}}
        self.store.enqueue(report_id, "owner-1", "task-1", report["payload"])
        prepared = {"context": NS(key="role-1")}

        class FakeStaging:
            session = NS(runtime=object())

            def target_for_event(self, _ev):
                return NS(target_id="t-1")

            async def prepare_core_reply(self, _ev, _target):
                return Outcome.success(dict(prepared))

            async def authorize_core_reply(self, _ev, _target, _prep):
                return Outcome.success(True)

        plugin = NS(
            staging=FakeStaging(),
            _core_reply_delivery_callbacks=lambda ev, prep, target=None: {},
            _core_reply_owner_token=lambda: "owner-token",
        )
        service = NS(
            store=self.store,
            plugin=plugin,
            context=NS(conversation_manager=NS(to_legacy_conversation=lambda conv: NS(cid=conv.cid, legacy=True))),
            _closed=False,
            _locks={},
            live_report_binding=lambda owner, sess: sess,
            check_binding=lambda sess, ctx: None,
        )
        return service, report

    async def test_dsh_deliver_report_on_430_without_astr_main_agent(self):
        event = _stub_event()

        async def fake_send(res):
            event.sent.append(res)
            state = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
            if isinstance(state, dict):
                state["send_returns"] = [True]

        event.send = fake_send
        service, report = self._setup_service_and_report("rep-430", event)

        @dataclass(slots=True)
        class BuildConfig430:
            tool_call_timeout: int
            streaming_response: bool = True
            computer_use_runtime: str = "none"
            add_cron_tools: bool = True
            provider_settings: dict = field(default_factory=dict)
            call_request_hook: bool = False

        captured = {}

        class FakeRunner430:
            def __init__(self, req):
                self.req = req
                self.run_context = NS(tools="dirty")
                self.tool_executor = None

            async def step_until_done(self, _steps):
                captured["sealed_req_tools"] = self.req.func_tool
                captured["sealed_ctx_tools"] = self.run_context.tools
                captured["executor_type"] = type(self.tool_executor).__name__
                if False:
                    yield None

            def get_final_llm_resp(self):
                return NS(completion_text="任务刚刚报错了，我先记下来。", tools_call_name=[])

        async def build_main_agent_430(*, event, plugin_context, config, req=None):
            captured["config"] = config
            captured["contexts"] = list(req.contexts)
            captured["legacy_conv"] = req.conversation
            return NS(
                agent_runner=FakeRunner430(req),
                provider_request=req,
                provider=NS(),
            )

        async def get_session_conv_430(*, event, plugin_context):
            return NS(cid="conv-430", content=[{"role": "user", "content": "hi"}])

        class FakeToolSet:
            pass

        class FakeProviderRequest:
            def __init__(self):
                self.conversation = None
                self.contexts = []
                self.prompt = ""
                self.func_tool = "initial"

        modules = {
            "astrbot.core.astr_main_agent": None,
            "astrbot.core.astr_main_agent.builder": None,
            "astrbot.core.astr_agent_runtime.main_agent": _make_module(
                "astrbot.core.astr_agent_runtime.main_agent",
                MainAgentBuildConfig=BuildConfig430,
                build_main_agent=build_main_agent_430,
            ),
            "astrbot.core.astr_agent_runtime.main_agent.request": _make_module(
                "astrbot.core.astr_agent_runtime.main_agent.request",
                _get_session_conv=get_session_conv_430,
            ),
            "astrbot.core.agent.tool": _make_module("astrbot.core.agent.tool", ToolSet=FakeToolSet),
            "astrbot.core.provider.entities": _make_module("astrbot.core.provider.entities", ProviderRequest=FakeProviderRequest),
            "astrbot.core.message.message_event_result": _make_module(
                "astrbot.core.message.message_event_result",
                ResultContentType=NS(LLM_RESULT="llm"),
            ),
        }

        def fake_prepare_event(ev, prep, **kw):
            ev.set_extra(CORE_REPLY_CONTEXT_EXTRA, {"prepared": prep})

        with patch.dict(sys.modules, modules), \
             patch("astrbot_host.dsh.reply.make_event", return_value=event), \
             patch("companion_v2.conversation.native_turns.has_inflight_turn", return_value=False), \
             patch("companion_v2.conversation.native_turns.end_inflight_turn"), \
             patch("astrbot_host.core_reply.prepare_core_reply_event", side_effect=fake_prepare_event), \
             patch("astrbot_host.core_reply.finish_core_reply_presence"), \
             patch("astrbot_host.core_reply_segmentation.prepare_core_reply_segmentation"):
            await deliver_report(service, self.session, report)

        self.assertTrue(captured["config"].call_request_hook)
        self.assertEqual(captured["config"].tool_call_timeout, 45)
        self.assertTrue(captured["config"].streaming_response)
        self.assertEqual(captured["contexts"], [{"role": "user", "content": "hi"}])
        self.assertTrue(captured["legacy_conv"].legacy)
        self.assertIsInstance(captured["sealed_req_tools"], FakeToolSet)
        self.assertIsInstance(captured["sealed_ctx_tools"], FakeToolSet)
        self.assertEqual(captured["executor_type"], "NoReportTools")
        self.assertEqual(len(event.sent), 1)
        self.assertEqual(event.sent[0].text, "任务刚刚报错了，我先记下来。")

    async def test_dsh_deliver_report_on_429_legacy_astr_main_agent(self):
        event = _stub_event()

        async def fake_send(res):
            event.sent.append(res)
            state = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
            if isinstance(state, dict):
                state["send_returns"] = [True]

        event.send = fake_send
        service, report = self._setup_service_and_report("rep-429", event)

        @dataclass(slots=True)
        class BuildConfig429:
            tool_call_timeout: int
            streaming_response: bool = True
            computer_use_runtime: str = "none"
            add_cron_tools: bool = True
            provider_settings: dict = field(default_factory=dict)
            subagent_orchestrator: dict = field(default_factory=dict)

        captured = {"reset_awaited": False, "hook_called": False}

        class FakeRunner429:
            def __init__(self):
                self.tool_executor = None

            async def step_until_done(self, _steps):
                if False:
                    yield None

            def get_final_llm_resp(self):
                return NS(completion_text="4.29 汇报已送达。", tools_call_name=[])

        async def build_main_agent_429(*, event, plugin_context, config, req=None, apply_reset=True):
            captured["apply_reset"] = apply_reset
            captured["contexts"] = list(req.contexts)

            async def _do_reset():
                captured["reset_awaited"] = True

            return NS(
                agent_runner=FakeRunner429(),
                provider_request=req,
                provider=NS(),
                reset_coro=_do_reset(),
            )

        async def get_session_conv_429(*, event, plugin_context):
            return NS(cid="conv-429", history=json.dumps([{"role": "user", "content": "old"}]))

        async def fake_call_hook(_ev, _hook_type, _req):
            captured["hook_called"] = True
            return False

        class FakeToolSet:
            pass

        class FakeProviderRequest:
            def __init__(self):
                self.conversation = None
                self.contexts = []
                self.prompt = ""
                self.func_tool = None

        modules = {
            "astrbot.core.astr_agent_runtime.main_agent": None,
            "astrbot.core.astr_main_agent": _make_module(
                "astrbot.core.astr_main_agent",
                MainAgentBuildConfig=BuildConfig429,
                _get_session_conv=get_session_conv_429,
                build_main_agent=build_main_agent_429,
            ),
            "astrbot.core.pipeline.context": _make_module(
                "astrbot.core.pipeline.context",
                call_event_hook=fake_call_hook,
            ),
            "astrbot.core.star.star_handler": _make_module(
                "astrbot.core.star.star_handler",
                EventType=NS(OnLLMRequestEvent="on_llm_request"),
            ),
            "astrbot.core.agent.tool": _make_module("astrbot.core.agent.tool", ToolSet=FakeToolSet),
            "astrbot.core.provider.entities": _make_module("astrbot.core.provider.entities", ProviderRequest=FakeProviderRequest),
            "astrbot.core.message.message_event_result": _make_module(
                "astrbot.core.message.message_event_result",
                ResultContentType=NS(LLM_RESULT="llm"),
            ),
        }

        def fake_prepare_event(ev, prep, **kw):
            ev.set_extra(CORE_REPLY_CONTEXT_EXTRA, {"prepared": prep})

        with patch.dict(sys.modules, modules), \
             patch("astrbot_host.dsh.reply.make_event", return_value=event), \
             patch("companion_v2.conversation.native_turns.has_inflight_turn", return_value=False), \
             patch("companion_v2.conversation.native_turns.end_inflight_turn"), \
             patch("astrbot_host.core_reply.prepare_core_reply_event", side_effect=fake_prepare_event), \
             patch("astrbot_host.core_reply.finish_core_reply_presence"), \
             patch("astrbot_host.core_reply_segmentation.prepare_core_reply_segmentation"):
            await deliver_report(service, self.session, report)

        self.assertFalse(captured["apply_reset"])
        self.assertTrue(captured["hook_called"])
        self.assertTrue(captured["reset_awaited"])
        self.assertEqual(captured["contexts"], [{"role": "user", "content": "old"}])
        self.assertEqual(len(event.sent), 1)
        self.assertEqual(event.sent[0].text, "4.29 汇报已送达。")


class SessionConversationHistoryCompatTests(unittest.IsolatedAsyncioTestCase):
    """ConversationRead.content and legacy Conversation.history decoding."""

    async def test_prefers_430_content_when_history_is_also_present(self):
        conversation = NS(
            cid="conv-430",
            content=[{"role": "user", "content": "new"}],
            history=json.dumps([{"role": "user", "content": "stale"}]),
        )
        legacy = NS(cid="conv-430", legacy=True)
        plugin_context = NS(
            conversation_manager=NS(
                to_legacy_conversation=Mock(return_value=legacy),
            ),
        )

        async def loader(*, event, plugin_context):
            return conversation

        loaded, contexts = await astrbot_compat.load_session_conversation(
            NS(),
            plugin_context,
            get_session_conv=loader,
        )

        self.assertIs(loaded, legacy)
        self.assertEqual(contexts, [{"role": "user", "content": "new"}])
        plugin_context.conversation_manager.to_legacy_conversation.assert_called_once_with(conversation)

    async def test_empty_or_corrupt_430_companion_history_falls_back_to_content(self):
        content = [{"role": "user", "content": "still here"}]
        for fallback_history in ("", "{not-json"):
            with self.subTest(history=fallback_history):
                conversation = NS(cid="conv-430", content=content, history=fallback_history)
                plugin_context = NS(conversation_manager=NS())

                async def loader(*, event, plugin_context, conversation=conversation):
                    return conversation

                loaded, contexts = await astrbot_compat.load_session_conversation(
                    NS(),
                    plugin_context,
                    get_session_conv=loader,
                )

                self.assertIs(loaded, conversation)
                self.assertEqual(contexts, content)

    async def test_429_history_string_is_decoded(self):
        history = [{"role": "user", "content": "old"}]
        conversation = NS(cid="conv-429", history=json.dumps(history))

        async def loader(*, event, plugin_context):
            return conversation

        loaded, contexts = await astrbot_compat.load_session_conversation(
            NS(),
            NS(),
            get_session_conv=loader,
        )

        self.assertIs(loaded, conversation)
        self.assertEqual(contexts, history)

    async def test_430_none_content_falls_back_to_history_json(self):
        history = [{"role": "assistant", "content": "fallback"}]
        conversation = NS(
            cid="conv-430",
            content=None,
            history=json.dumps(history),
        )
        plugin_context = NS(
            conversation_manager=NS(to_legacy_conversation=Mock()),
        )

        async def loader(*, event, plugin_context):
            return conversation

        loaded, contexts = await astrbot_compat.load_session_conversation(
            NS(),
            plugin_context,
            get_session_conv=loader,
        )

        self.assertIs(loaded, conversation)
        self.assertEqual(contexts, history)
        plugin_context.conversation_manager.to_legacy_conversation.assert_not_called()

    async def test_429_empty_or_missing_history_returns_empty_contexts_without_warning(self):
        cases = (
            ("empty_string", NS(cid="conv-429", history="")),
            ("empty_list", NS(cid="conv-429", history=[])),
            ("missing_attribute", NS(cid="conv-429")),
        )
        for label, conversation in cases:
            with self.subTest(case=label):
                async def loader(*, event, plugin_context, conversation=conversation):
                    return conversation

                with self.assertNoLogs("astrbot_host.astrbot_compat", level="WARNING"):
                    loaded, contexts = await astrbot_compat.load_session_conversation(
                        NS(),
                        NS(),
                        get_session_conv=loader,
                    )

                self.assertIs(loaded, conversation)
                self.assertEqual(contexts, [])

    async def test_429_corrupt_or_non_list_history_returns_empty_contexts(self):
        for raw_history in ("{not-json", json.dumps({"role": "user"})):
            with self.subTest(history=raw_history):
                conversation = NS(cid="conv-429", history=raw_history)

                async def loader(*, event, plugin_context, conversation=conversation):
                    return conversation

                with self.assertLogs("astrbot_host.astrbot_compat", level="WARNING"):
                    loaded, contexts = await astrbot_compat.load_session_conversation(
                        NS(),
                        NS(),
                        get_session_conv=loader,
                    )

                self.assertIs(loaded, conversation)
                self.assertEqual(contexts, [])

    async def test_429_history_list_is_preserved(self):
        history = [{"role": "user", "content": "old"}]
        conversation = NS(cid="conv-429", history=history)

        async def loader(*, event, plugin_context):
            return conversation

        loaded, contexts = await astrbot_compat.load_session_conversation(
            NS(),
            NS(),
            get_session_conv=loader,
        )

        self.assertIs(loaded, conversation)
        self.assertEqual(contexts, history)
        self.assertIsNot(contexts, history)


class Seam5VoiceSingSingDualCompatTests(unittest.IsolatedAsyncioTestCase):
    """Seam 5: voice.py SingSing TTS check with SessionServiceManager (4.29) and config fallback (4.30)."""

    async def test_singsing_route_available_429_and_430(self):
        umo = "test:GroupMessage:member_group"
        config_umo = "test:GroupMessage:group"
        provider = NS(
            provider_config={"type": "fishaudio_tts_api", "model": "drama-3"},
            headers={"model": "drama-3"},
        )
        cfg_map = {
            config_umo: {"provider_tts_settings": {"enable": True, "trigger_probability": 0}},
            umo: {"provider_tts_settings": {"enable": True, "trigger_probability": 1}},
        }
        context = NS(
            get_config=lambda origin: cfg_map[origin],
            get_using_tts_provider_async=AsyncMock(return_value=provider),
        )

        # 1. Mocked v4.29.4: SessionServiceManager present (no 4.30 session_overrides)
        session_check = AsyncMock(return_value=True)
        mgr_mod = _make_module(
            "astrbot.core.star.session_llm_manager",
            SessionServiceManager=NS(is_tts_enabled_for_session=session_check),
        )
        with patch.dict(sys.modules, {
            "astrbot.core.session_overrides": None,
            "astrbot.core.star.session_llm_manager": mgr_mod,
        }):
            self.assertTrue(await singsing_route_available(context, umo, "", config_umo=config_umo))
            session_check.assert_awaited_with(umo)
            session_check.return_value = False
            self.assertFalse(await singsing_route_available(context, umo, "", config_umo=config_umo))

        # 2. Mocked v4.30.2+: SessionServiceManager deleted -> honors SessionOverridesCompat
        #    config_binding overrides and falls back to context.get_config(umo)["provider_tts_settings"].
        binding_store: dict[str, dict] = {}
        fake_sp = NS(
            get_async=AsyncMock(side_effect=lambda scope, scope_id, key, default=None: binding_store.get(scope_id, default)),
        )
        with patch.dict(sys.modules, {"astrbot.core.star.session_llm_manager": None}), \
             patch.object(astrbot_compat, "_host_sp", return_value=fake_sp):
            self.assertTrue(await singsing_route_available(context, umo, "", config_umo=config_umo))
            binding_store[umo] = {"overrides": {"provider_tts_settings.enable": False}}
            self.assertFalse(await singsing_route_available(context, umo, "", config_umo=config_umo))
            binding_store.clear()
            cfg_map[umo] = {"provider_tts_settings": {"enable": False, "trigger_probability": 0}}
            self.assertFalse(await singsing_route_available(context, umo, "", config_umo=config_umo))
            cfg_map[umo] = {"provider_tts_settings": {"enable": True, "trigger_probability": 0}}
            cfg_map[config_umo] = {"provider_tts_settings": {"enable": True, "trigger_probability": 0.5}}
            self.assertFalse(await singsing_route_available(context, umo, "", config_umo=config_umo))


class Seam6NewsWebSearchDualCompatTests(unittest.IsolatedAsyncioTestCase):
    """Seam 6: news.py web_search_tools import across 4.30+ and <=4.29."""

    async def test_web_search_tools_430_first_then_429_fallback(self):
        context = NS(
            get_config=lambda **kwargs: {
                "provider_settings": {
                    "web_search": True,
                    "websearch_provider": "tavily",
                    "websearch_tavily_key": ["fixture-key"],
                }
            }
        )
        port = AstrBotWebSearchNewsPort(context=context, query="科技新闻", result_count=2)

        # 1. Mocked v4.30.2+: astrbot.core.astr_agent_runtime.tools.web_search_tools present, old path deleted
        search_430 = AsyncMock(return_value=[{"title": "4.30 新闻", "url": "https://example.test/430", "snippet": "摘要"}])
        mod_430 = _make_module("astrbot.core.astr_agent_runtime.tools.web_search_tools", _tavily_search=search_430)
        pkg_430 = _make_module("astrbot.core.astr_agent_runtime.tools", web_search_tools=mod_430)
        with patch.dict(sys.modules, {
            "astrbot.core.astr_agent_runtime.tools": pkg_430,
            "astrbot.core.astr_agent_runtime.tools.web_search_tools": mod_430,
            "astrbot.core.tools": None,
            "astrbot.core.tools.web_search_tools": None,
        }):
            batch_430 = await port.fetch()
        search_430.assert_awaited_once()
        self.assertEqual(batch_430.items[0].title, "4.30 新闻")

        # 2. Mocked v4.29.4: new path deleted, falls back to astrbot.core.tools.web_search_tools
        search_429 = AsyncMock(return_value=[{"title": "4.29 新闻", "url": "https://example.test/429", "snippet": "摘要"}])
        mod_429 = _make_module("astrbot.core.tools.web_search_tools", _tavily_search=search_429)
        pkg_429 = _make_module("astrbot.core.tools", web_search_tools=mod_429)
        with patch.dict(sys.modules, {
            "astrbot.core.astr_agent_runtime.tools": None,
            "astrbot.core.astr_agent_runtime.tools.web_search_tools": None,
            "astrbot.core.tools": pkg_429,
            "astrbot.core.tools.web_search_tools": mod_429,
        }):
            batch_429 = await port.fetch()
        search_429.assert_awaited_once()
        self.assertEqual(batch_429.items[0].title, "4.29 新闻")


if __name__ == "__main__":
    unittest.main()
