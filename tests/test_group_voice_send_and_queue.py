"""Regression suite: stateless voice authoring, deferred whole voice,
definite platform rejection classification, group tool step cap,
followup guard queue preservation & same-speaker folding, and smooth long streaming.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from copy import deepcopy
from dataclasses import asdict
import json
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, patch

from tests import test_astrbot_staging_host as _host_import  # noqa: F401
from astrbot.core.agent.hooks import BaseAgentRunHooks
from astrbot.core.agent.message import Message
from astrbot.core.agent.runners.tool_loop_agent_runner import ToolLoopAgentRunner
from astrbot.core.agent.tool import ToolSet
from astrbot.core.message.components import Plain, Record
from astrbot.core.message.message_event_result import MessageChain
from astrbot.core.provider.entities import LLMResponse, ProviderRequest, TokenUsage

from astrbot_host.core_reply import (
    CORE_REPLY_CONTEXT_EXTRA,
    activate_core_reply_delivery_guard,
    is_definite_platform_rejection,
    prepare_core_reply_event,
)
from astrbot_host.core_reply_followup_guard import CoreReplyFollowUpGuard
from astrbot_host.core_reply_media_prompt import finalize_core_reply_media_prompt
from astrbot_host.core_reply_native_send import CurrentReplySendTool, SendMessageToUserTool
from astrbot_host.core_reply_segmentation import (
    prepare_core_reply_segmentation,
    send_managed_core_stream,
)
from astrbot_host.core_reply_tool_guard import (
    close_core_reply_tool_guard,
    install_core_reply_tool_guard,
)
from tests.astrbot_test_compat import bind_active_core_runner
from astrbot_host.core_reply_tools import resolve_group_max_tool_steps
from astrbot_host.core_reply_voice import (
    observe_core_voice_response,
    prepare_core_reply_voice_message,
    synthesize_deferred_whole_voice,
)
from astrbot_host.core_reply_voice_authoring import (
    bind_core_voice_authoring,
    restore_core_voice_authoring,
)
from astrbot_host.host_options_api import HostOptionsWebAPI
from astrbot_host.settings import DEFAULT_GROUP_MAX_TOOL_STEPS, read_group_max_tool_steps
from companion_v2.conversation.segment_control import LLM_SEGMENT_MARKER as MARKER
from companion_v2.conversation.segmentation import SegmentationPolicy
from companion_v2.conversation.stream_segments import TextSegmentStream
from companion_v2.conversation.voice_reply import VoiceReplyPolicy
from companion_v2.execution.models import TaskError
from companion_v2.foundation.outcome import Outcome
from tests.test_core_reply_voice import FakeEvent


class _ActionFailed(Exception):
    """Minimal stand-in matching aiocqhttp.exceptions.ActionFailed."""

    def __init__(self, result):
        super().__init__(f"<ActionFailed result={result!r}>")
        self.result = result


_ActionFailed.__name__ = "ActionFailed"


class _NetworkError(Exception):
    pass


_NetworkError.__name__ = "NetworkError"


class _HTTPStatusError(Exception):
    def __init__(self, status_code: int):
        super().__init__(f"HTTP {status_code}")
        self.status_code = status_code


class _StatelessTestProvider:
    provider_config = {"id": "test-voice-provider"}

    def __init__(self, stream_chunks: list[str], repair_output: str, *, repair_gate: asyncio.Event | None = None):
        self.stream_chunks = list(stream_chunks)
        self.repair_output = repair_output
        self.repair_gate = repair_gate
        self.repair_started = asyncio.Event()
        self.stream_calls = 0
        self.repair_calls = []

    def get_model(self):
        return "test-voice-model"

    async def text_chat_stream(self, **kwargs):
        if kwargs.get("func_tool") is None and self.stream_calls >= 1:
            self.repair_calls.append(
                {"contexts": deepcopy(kwargs.get("contexts")), "func_tool": kwargs.get("func_tool")}
            )
            self.repair_started.set()
            if self.repair_gate is not None:
                await self.repair_gate.wait()
            yield LLMResponse(
                role="assistant",
                completion_text=self.repair_output,
                is_chunk=False,
                usage=TokenUsage(input_other=60, output=20),
            )
            return
        self.stream_calls += 1
        full = "".join(self.stream_chunks)
        for piece in self.stream_chunks:
            yield LLMResponse(role="assistant", completion_text=piece, is_chunk=True)
        yield LLMResponse(
            role="assistant",
            completion_text=full,
            is_chunk=False,
            usage=TokenUsage(input_other=120, output=40),
        )

    async def text_chat(self, **kwargs):
        self.repair_calls.append(
            {"contexts": deepcopy(kwargs.get("contexts")), "func_tool": kwargs.get("func_tool")}
        )
        self.repair_started.set()
        if self.repair_gate is not None:
            await self.repair_gate.wait()
        return LLMResponse(
            role="assistant",
            completion_text=self.repair_output,
            usage=TokenUsage(input_other=60, output=20),
        )


def _voice_plan(*speeches: str) -> str:
    return json.dumps(
        {"segments": [{"index": idx, "speech": text} for idx, text in enumerate(speeches, 1)]},
        ensure_ascii=False,
    )


def _group_stub_event(
    *,
    umo: str = "onebot_qq:GroupMessage:88801",
    sender_id: str = "u-1",
    message_id: str = "m-1",
    text: str = "你好",
    components=None,
    self_id: str = "999999",
):
    parts = list(components) if components is not None else [NS(type="Plain", text=text)]
    extras: dict = {}
    ev = NS(
        unified_msg_origin=umo,
        session_id=umo,
        message_str=text,
        platform_meta=NS(name="aiocqhttp"),
        _stopped=False,
        message_obj=NS(
            type=NS(value="GroupMessage"),
            message=parts,
            message_id=message_id,
            message_str=text,
            self_id=self_id,
            sender=NS(user_id=sender_id, nickname=f"nick-{sender_id}"),
        ),
        get_sender_id=lambda: sender_id,
        get_self_id=lambda: self_id,
        get_messages=lambda: parts,
        get_message_str=lambda: ev.message_str,
        get_message_outline=lambda: ev.message_str,
        get_extra=lambda key, default=None: extras.get(key, default),
        set_extra=lambda key, val: extras.__setitem__(key, val),
        stop_event=lambda: setattr(ev, "_stopped", True),
        is_stopped=lambda: ev._stopped,
    )
    return ev


class StatelessVoiceAuthoringAndDeferredWholeVoiceTests(unittest.IsolatedAsyncioTestCase):
    """Stateless voice repair and deferred whole-voice delivery tests."""

    async def test_stateless_repair_never_reenters_runner_and_delivers_once_with_whole_voice(self):
        event = FakeEvent()
        event.get_platform_name = lambda: "aiocqhttp"
        policy = VoiceReplyPolicy(
            trigger_mode="always",
            generation_mode="model_tag",
            segment_mode="whole",
            language="ja",
            foreign_text_mode="translation",
        )
        prepared = {
            "context": object(),
            "event_id": "voice-evt-1",
            "event_ref": "voice-ref-1",
            "channel": "group",
            "native_input": NS(text="跟我说说维也纳"),
            "voice_reply_policy": policy,
            "voice_provider_instruction": "",
            "streaming_enabled": True,
            "segmentation_settings": {
                **asdict(SegmentationPolicy(threshold=40, min_segment_chars=4, max_segments=4)),
                "part_gap_ms": 0,
            },
        }
        rendered: list[str] = []
        sent_voice_payloads: list = []

        async def render(_, text, **__):
            rendered.append(text)
            return {"type": "record", "data": {"file": "base64://YQ=="}}

        async def allow(*_):
            return Outcome.success(True)

        async def prepare_send(current, message, check, index, count):
            return await prepare_core_reply_voice_message(
                event,
                current,
                message,
                renderer=render,
                delivery=None,
                authorize=check,
                segment_index=index,
                segment_count=count,
            )

        prepare_core_reply_event(event, prepared, authorize=allow, prepare_send=prepare_send)
        prepare_core_reply_segmentation(event)

        provider = _StatelessTestProvider(
            ["维也纳的冬天很冷，", "金色大厅的琴声却一直很暖。"],
            _voice_plan("ウィーンの冬は寒いけど、楽友協会のピアノはいつも温かいよ。"),
        )
        req = ProviderRequest(
            prompt="跟我说说维也纳",
            system_prompt="角色身份",
            func_tool=ToolSet(tools=[SendMessageToUserTool()]),
        )
        runner = ToolLoopAgentRunner()
        run_ctx = NS(context=NS(event=event), messages=[])

        class _Hooks(BaseAgentRunHooks):
            async def on_agent_done(self, rc, resp):
                observe_core_voice_response(rc.context.event, resp)
                restore_core_voice_authoring(rc.context.event)

        await runner.reset(
            provider=provider,
            request=req,
            run_context=run_ctx,
            tool_executor=None,
            agent_hooks=_Hooks(),
            streaming=True,
        )
        finalize_core_reply_media_prompt(event, run_ctx)
        bind_core_voice_authoring(event, runner)

        iter_llm_calls = 0
        orig_iter_llm = runner._iter_llm_responses

        async def _spied_iter_llm(*args, **kwargs):
            nonlocal iter_llm_calls
            iter_llm_calls += 1
            async for item in orig_iter_llm(*args, **kwargs):
                yield item

        runner._iter_llm_responses = _spied_iter_llm
        seen_message_ids: set[str] = set()
        completed_messages: list = []

        async for step_resp in runner.step():
            mid = getattr(step_resp, "message_id", None) or getattr(runner, "_message_id", None)
            if mid:
                seen_message_ids.add(mid)
            if getattr(step_resp, "type", None) == "message.completed":
                completed_messages.append(step_resp)

        self.assertEqual(iter_llm_calls, 1, "_repair must NEVER re-enter runner._iter_llm_responses")
        self.assertEqual(len(seen_message_ids), 1, "runner._message_id must not rotate during repair")
        if completed_messages:
            self.assertEqual(len(completed_messages), 1, "only one assistant message.completed may be emitted")
        self.assertEqual(len(provider.repair_calls), 1)
        self.assertEqual(runner.stats.token_usage.total, 240)
        self.assertIs(runner.req, req)
        self.assertFalse(
            any(getattr(m, "role", None) == "system" and "刚才的回复正文" in str(getattr(m, "content", "")) for m in run_ctx.messages),
            "stateless repair must never mutate run_context.messages",
        )

        # Deliver through synthesize_deferred_whole_voice using authored spans
        core = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
        authored = core.get("_voice_authored")
        self.assertIsInstance(authored, dict)
        self.assertEqual(len(authored["spans"]), 1)

        voice_msg = await synthesize_deferred_whole_voice(
            event,
            prepared,
            visible_text="维也纳的冬天很冷，金色大厅的琴声却一直很暖。",
            spans=authored["spans"],
            singing=False,
            renderer=render,
            delivery=None,
            authorize=allow,
        )
        self.assertIsNotNone(voice_msg)
        sent_voice_payloads.append(voice_msg)
        self.assertEqual(rendered, ["ウィーンの冬は寒いけど、楽友協会のピアノはいつも温かいよ。"])
        self.assertEqual(len(sent_voice_payloads), 1)

    async def test_deferred_whole_voice_authoring_runs_after_text_delivery_completes(self):
        event = FakeEvent()
        event.get_platform_name = lambda: "aiocqhttp"
        policy = VoiceReplyPolicy(
            trigger_mode="always",
            generation_mode="model_tag",
            segment_mode="whole",
            language="ja",
            foreign_text_mode="translation",
        )
        prepared = {
            "context": object(),
            "event_id": "deferred-voice-1",
            "event_ref": "deferred-voice-ref-1",
            "channel": "group",
            "native_input": NS(text="写一段长评"),
            "voice_reply_policy": policy,
            "voice_provider_instruction": "",
            "streaming_enabled": True,
            "segmentation_settings": {
                **asdict(SegmentationPolicy(threshold=30, min_segment_chars=4, max_segments=4)),
                "part_gap_ms": 0,
            },
        }
        rendered: list[str] = []
        repair_gate = asyncio.Event()
        dispatched_specs: list[dict] = []

        async def render(_, text, **__):
            rendered.append(text)
            return {"type": "record", "data": {"file": "base64://YQ=="}}

        async def allow(*_):
            return Outcome.success(True)

        prepare_core_reply_event(event, prepared, authorize=allow)
        prepare_core_reply_segmentation(event)
        core = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
        core["_voice_async_runtime"] = {"renderer": render, "delivery": None}
        core["_dispatch_post_text_delivery"] = lambda *, voice_spec=None, deliver_reaction=False: (
            dispatched_specs.append({"voice_spec": voice_spec, "deliver_reaction": deliver_reaction}) or None
        )

        provider = _StatelessTestProvider(
            ["第一段文字内容很清晰。", "第二段也很连贯。"],
            _voice_plan("最初の内容ははっきりしてる。二つ目も自然だよ。"),
            repair_gate=repair_gate,
        )
        req = ProviderRequest(prompt="写一段长评", system_prompt="角色身份", func_tool=ToolSet(tools=[]))
        runner = ToolLoopAgentRunner()
        run_ctx = NS(context=NS(event=event), messages=[])

        class _Hooks(BaseAgentRunHooks):
            async def on_agent_done(self, rc, resp):
                observe_core_voice_response(rc.context.event, resp)
                restore_core_voice_authoring(rc.context.event)

        await runner.reset(
            provider=provider,
            request=req,
            run_context=run_ctx,
            tool_executor=None,
            agent_hooks=_Hooks(),
            streaming=True,
        )
        bind_core_voice_authoring(event, runner)

        async def _upstream_stream() -> AsyncIterator[MessageChain]:
            yielded_delta = False
            async for resp in runner.step():
                rtype = getattr(resp, "type", None)
                if rtype == "text.delta":
                    text = getattr(resp, "text", "")
                    if text:
                        yielded_delta = True
                        yield MessageChain(chain=[Plain(text)])
                    continue
                data = getattr(resp, "data", None)
                if data is None:
                    continue
                if rtype == "streaming_delta":
                    yielded_delta = True
                    if isinstance(data, MessageChain):
                        yield data
                    elif getattr(data, "chain", None):
                        yield MessageChain(chain=list(data.chain))
                elif rtype == "llm_result" and not yielded_delta:
                    if isinstance(data, MessageChain):
                        yield data
                    elif getattr(data, "chain", None):
                        yield MessageChain(chain=list(data.chain))
                    else:
                        text = getattr(data, "completion_text", "")
                        if text:
                            yield MessageChain(chain=[Plain(text)])

        # Must finish text delivery WITHOUT waiting on repair_gate!
        await asyncio.wait_for(send_managed_core_stream(event, _upstream_stream()), timeout=1.5)
        self.assertFalse(provider.repair_started.is_set(), "repair must not block Stream 1 text delivery")
        visible_sent = "".join(msg.get_plain_text() for msg in event.sent if hasattr(msg, "get_plain_text"))
        self.assertIn("第一段文字内容很清晰。", visible_sent)
        self.assertIn("第二段也很连贯。", visible_sent)
        self.assertEqual(core["_voice_response_diagnostics"]["reason"], "deferred_authoring")
        self.assertEqual(len(dispatched_specs), 1)
        voice_spec = dispatched_specs[0]["voice_spec"]
        self.assertIsNotNone(voice_spec)
        self.assertTrue(callable(voice_spec.get("repair_fn")))

        # Now run deferred whole-voice synthesis (simulating post-lock background task).
        synth_task = asyncio.create_task(
            synthesize_deferred_whole_voice(
                event,
                prepared,
                visible_text=voice_spec["visible_text"],
                spans=voice_spec["spans"],
                singing=voice_spec["singing"],
                renderer=voice_spec["renderer"],
                delivery=voice_spec["delivery"],
                authorize=allow,
                repair_fn=voice_spec["repair_fn"],
            )
        )
        await asyncio.wait_for(provider.repair_started.wait(), timeout=1.0)
        repair_gate.set()
        voice_chain = await asyncio.wait_for(synth_task, timeout=1.5)
        self.assertIsNotNone(voice_chain)
        self.assertEqual(rendered, ["最初の内容ははっきりしてる。二つ目も自然だよ。"])

    def test_observe_core_voice_response_prefers_repaired_over_incremental_stream(self):
        event = FakeEvent()
        policy = VoiceReplyPolicy(
            trigger_mode="always",
            generation_mode="model_tag",
            segment_mode="each",
            language="ja",
            foreign_text_mode="translation",
        )
        response = LLMResponse(role="assistant", completion_text="刚写完代码。")
        event.set_extra(
            CORE_REPLY_CONTEXT_EXTRA,
            {
                "prepared": {"event_ref": "inc-ref", "voice_reply_policy": policy},
                "_voice_authored": {
                    "_incremental_stream": True,
                    "visible": "刚写完代码。",
                    "spans": (),
                    "cursor": 5,
                    "used": set(),
                    "singing": True,
                },
                "_voice_repaired_response": {
                    "response": response,
                    "plan": {
                        "visible": "刚写完代码。",
                        "spans": ((0, "コード書き終わったよ。"),),
                        "cursor": 0,
                        "used": set(),
                    },
                },
            },
        )
        observe_core_voice_response(event, response)
        core = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
        self.assertEqual(core["_voice_authored"]["spans"], ((0, "コード書き終わったよ。"),))
        self.assertTrue(core["_voice_authored"]["singing"])
        self.assertEqual(core["_voice_response_diagnostics"]["reason"], "authored")


class DefinitePlatformRejectionTests(unittest.IsolatedAsyncioTestCase):
    """Definite platform rejection vs indeterminate delivery-failure classification."""

    def test_classifier_distinguishes_definite_rejections_from_indeterminate_errors(self):
        self.assertTrue(
            is_definite_platform_rejection(
                _ActionFailed({"status": "failed", "retcode": 100, "wording": "group file upload failed: code=-36"})
            )
        )
        self.assertTrue(is_definite_platform_rejection(_HTTPStatusError(403)))
        self.assertTrue(is_definite_platform_rejection(_HTTPStatusError(400)))
        self.assertTrue(is_definite_platform_rejection(PermissionError("forbidden")))
        # Indeterminate failures must stay False (send_unknown)
        self.assertFalse(is_definite_platform_rejection(TimeoutError("timed out")))
        self.assertFalse(is_definite_platform_rejection(ConnectionError("reset")))
        self.assertFalse(is_definite_platform_rejection(_NetworkError("broken pipe")))
        self.assertFalse(is_definite_platform_rejection(asyncio.CancelledError()))
        self.assertFalse(is_definite_platform_rejection(_HTTPStatusError(408)))
        self.assertFalse(is_definite_platform_rejection(_HTTPStatusError(502)))
        self.assertFalse(is_definite_platform_rejection(RuntimeError("ambiguous")))

    async def test_action_failed_allows_plain_fallback_while_timeout_blocks_without_crashing_stream(self):
        # Case A: ActionFailed on file upload -> send_failed=1, send_unknown=0 -> plain fallback & final send succeed!
        event = FakeEvent()
        event.unified_msg_origin = "onebot_qq:GroupMessage:77701"
        streamed_final: list[str] = []

        async def _orig_send_streaming(gen, *args, **kwargs):
            async for chunk in gen:
                if hasattr(chunk, "get_plain_text"):
                    streamed_final.append(chunk.get_plain_text())

        event.send_streaming = _orig_send_streaming
        sent_wires: list[str] = []

        class _OrigHostContext:
            async def send_message(self, session, wire):
                text = wire.get_plain_text() if hasattr(wire, "get_plain_text") else ""
                if "FILE_UPLOAD_FAIL" in text:
                    raise _ActionFailed({"status": "failed", "retcode": 100, "wording": "code=-36"})
                sent_wires.append(text)
                return True

        class _FakeSendTool(SendMessageToUserTool):
            async def call(self, context, **kwargs):
                msg_text = kwargs.get("text") or ""
                ok = await context.context.context.send_message(
                    event.unified_msg_origin,
                    MessageChain(chain=[Plain(msg_text)]),
                )
                return "sent" if ok else "error: failed"

        prepared = {
            "context": object(),
            "event_id": "e-reject",
            "event_ref": "ref-reject",
            "channel": "group",
            "native_input": NS(text="发个文件"),
        }
        allow = AsyncMock(return_value=Outcome.success(True))
        prepare_core_reply_event(event, prepared, authorize=allow)
        core = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
        wrapped_tool = CurrentReplySendTool(_FakeSendTool(), event, core, submit=None)
        run_ctx = NS(context=NS(context=_OrigHostContext(), event=event))

        with self.assertRaises(_ActionFailed):
            await wrapped_tool.call(run_ctx, text="FILE_UPLOAD_FAIL")

        self.assertEqual(core["send_failed"], 1)
        self.assertEqual(core["send_unknown"], 0)

        # Fallback plain send with different content succeeds cleanly!
        res_plain = await wrapped_tool.call(run_ctx, text="群里不让传文件，我直接贴给你")
        self.assertIn("sent", res_plain)
        self.assertEqual(sent_wires, ["群里不让传文件，我直接贴给你"])

        # Final streaming reply also succeeds!
        async def _final_gen():
            yield MessageChain(chain=[Plain("搞定啦")])

        activate_core_reply_delivery_guard(event)
        await event.send_streaming(_final_gen())
        self.assertEqual(core["send_unknown"], 0)

        # Case B: TimeoutError sets send_unknown=1, blocks replay, and guarded_streaming catches cleanly (no bus crash)
        event2 = FakeEvent()
        event2.unified_msg_origin = "onebot_qq:GroupMessage:77702"

        async def _orig_send_streaming2(gen, *args, **kwargs):
            async for _chunk in gen:
                pass

        event2.send_streaming = _orig_send_streaming2

        class _TimeoutHostContext:
            async def send_message(self, session, wire):
                raise TimeoutError("socket read timed out")

        class _FakeSendTool2(SendMessageToUserTool):
            async def call(self, context, **kwargs):
                msg_text = kwargs.get("text") or ""
                await context.context.context.send_message(
                    event2.unified_msg_origin,
                    MessageChain(chain=[Plain(msg_text)]),
                )
                return "sent"

        prepare_core_reply_event(event2, dict(prepared, event_id="e-timeout"), authorize=allow)
        core2 = event2.get_extra(CORE_REPLY_CONTEXT_EXTRA)
        wrapped_tool2 = CurrentReplySendTool(_FakeSendTool2(), event2, core2, submit=None)
        run_ctx2 = NS(context=NS(context=_TimeoutHostContext(), event=event2))

        with self.assertRaises(TimeoutError):
            await wrapped_tool2.call(run_ctx2, text="你好")
        self.assertEqual(core2["send_unknown"], 1)

        with self.assertRaises(TaskError) as cm:
            await wrapped_tool2.call(run_ctx2, text="再发一次")
        self.assertEqual(cm.exception.code, "core_reply_delivery_unknown")

        ran_body = False

        async def _stream_after_unknown():
            nonlocal ran_body
            ran_body = True
            yield MessageChain(chain=[Plain("不会重复发出")])

        gen = _stream_after_unknown()
        activate_core_reply_delivery_guard(event2)
        res = await event2.send_streaming(gen)
        self.assertIsNone(res)
        self.assertFalse(ran_body, "stream after send_unknown must not emit any chunks")
        self.assertIsNone(gen.ag_frame, "generator must be closed cleanly via aclose() on delivery_unknown")


class GroupMaxToolStepsTests(unittest.IsolatedAsyncioTestCase):
    """Group-only soft cap (`group_max_tool_steps`: default 0 + HostOptionsWebAPI)."""

    def test_default_is_zero_and_only_applies_to_group_channel(self):
        self.assertEqual(DEFAULT_GROUP_MAX_TOOL_STEPS, 0)
        self.assertEqual(read_group_max_tool_steps({}), 0)
        self.assertEqual(read_group_max_tool_steps({"runtime": {"group_max_tool_steps": 8}}), 8)
        self.assertEqual(
            resolve_group_max_tool_steps({"channel": "private"}, config={"runtime": {"group_max_tool_steps": 8}}),
            0,
        )
        self.assertEqual(
            resolve_group_max_tool_steps({"channel": "group"}, config={"runtime": {"group_max_tool_steps": 8}}),
            8,
        )
        self.assertEqual(
            resolve_group_max_tool_steps({"channel": "group"}, config={"runtime": {"group_max_tool_steps": 0}}),
            0,
        )

    async def test_tool_guard_soft_caps_group_turns_only_and_restores_runner_tools(self):
        event = _group_stub_event(text="查一下资料")
        orig_tools = ToolSet(tools=[SendMessageToUserTool()])
        req = ProviderRequest(prompt="查一下资料", system_prompt="sys", func_tool=orig_tools)
        run_context = NS(context=NS(event=event), messages=[], tools=orig_tools)
        orig_calls: list[str] = []

        async def _orig_handle_tools(request, llm_response):
            for cid in getattr(llm_response, "tools_call_ids", ()):
                orig_calls.append(cid)
            blocks = [
                Message(role="tool", tool_call_id=cid, content="tool ok")
                for cid in getattr(llm_response, "tools_call_ids", ())
            ]
            yield NS(kind="tool_call_result_blocks", tool_call_result_blocks=blocks)

        runner = NS(
            req=req,
            run_context=run_context,
            _step_budget_max=30,
            _handle_function_tools=_orig_handle_tools,
        )
        prepared = {"channel": "group", "event_ref": "cap-ref", "group_max_tool_steps": 2}
        event.set_extra(CORE_REPLY_CONTEXT_EXTRA, {"prepared": prepared})

        with bind_active_core_runner(event, run_context, runner):
            state = install_core_reply_tool_guard(event, run_context)
            self.assertIsNotNone(state)
            self.assertEqual(runner._step_budget_max, 2)

            # Round 1: executes normally, tools intact
            resp1 = NS(tools_call_name=["memory_companion_sources"], tools_call_ids=["c1"])
            out1 = [item async for item in runner._handle_function_tools(req, resp1)]
            self.assertEqual(len(out1), 1)
            self.assertIs(runner.req.func_tool, orig_tools)
            self.assertEqual(orig_calls, ["c1"])

            # Round 2: hits cap=2 -> keeps wire tools intact (KV-cache safe), sets tool_choice="none",
            # and appends soft wrap-up notice to tool_call_result_blocks
            resp2 = NS(tools_call_name=["memory_companion_sources"], tools_call_ids=["c2"])
            out2 = [item async for item in runner._handle_function_tools(req, resp2)]
            self.assertEqual(len(out2), 1)
            self.assertIs(
                runner.req.func_tool,
                orig_tools,
                "req.func_tool must stay untouched after soft cap to preserve KV-cache prefix",
            )
            self.assertIs(
                runner.run_context.tools,
                orig_tools,
                "run_context.tools must stay untouched after soft cap to preserve KV-cache prefix",
            )
            self.assertEqual(getattr(runner.req, "extra_body", {}).get("tool_choice"), "none")
            self.assertIn("Group turn tool-step limit reached (2/2)", str(out2[0].tool_call_result_blocks[-1].content))
            self.assertEqual(orig_calls, ["c1", "c2"])

            # Round 3: rogue extra tool call is short-circuited cleanly with paired tool result
            resp3 = NS(tools_call_name=["memory_companion_sources"], tools_call_ids=["c3"])
            out3 = [item async for item in runner._handle_function_tools(req, resp3)]
            self.assertEqual(len(out3), 1)
            self.assertEqual(orig_calls, ["c1", "c2"], "original tool executor must NOT run after cap tripped")
            self.assertEqual(out3[0].tool_call_result_blocks[0].tool_call_id, "c3")
            self.assertIn("limit reached", str(out3[0].tool_call_result_blocks[0].content))

            # Closing restores extra_body and step budget cleanly while keeping wire tools intact
            close_core_reply_tool_guard(event, run_context)
            self.assertIs(runner.req.func_tool, orig_tools)
            self.assertFalse(hasattr(runner.req, "extra_body"))
            self.assertEqual(runner._step_budget_max, 30)

        # Private chat must NEVER be capped even if group_max_tool_steps is configured
        priv_event = _group_stub_event(umo="onebot_qq:FriendMessage:1001", text="私聊查资料")
        priv_req = ProviderRequest(prompt="私聊查资料", system_prompt="sys", func_tool=orig_tools)
        priv_ctx = NS(context=NS(event=priv_event), messages=[], tools=orig_tools)
        priv_runner = NS(
            req=priv_req,
            run_context=priv_ctx,
            _step_budget_max=30,
            _handle_function_tools=_orig_handle_tools,
        )
        priv_event.set_extra(
            CORE_REPLY_CONTEXT_EXTRA,
            {"prepared": {"channel": "private", "event_ref": "priv-cap", "group_max_tool_steps": 2}},
        )
        with bind_active_core_runner(priv_event, priv_ctx, priv_runner):
            pstate = install_core_reply_tool_guard(priv_event, priv_ctx)
            self.assertIsNotNone(pstate)
            self.assertEqual(pstate["group_tool_step_cap"], 0)
            self.assertEqual(priv_runner._step_budget_max, 30)
            close_core_reply_tool_guard(priv_event, priv_ctx)

    def test_host_options_api_group_tool_budget_round_trip(self):
        saved_configs: list[dict] = []
        controller = NS(
            config={"runtime": {"group_max_tool_steps": 0}},
            settings=NS(group_max_tool_steps=0),
            settings_error=None,
            refresh_settings=lambda: setattr(
                controller.settings,
                "group_max_tool_steps",
                controller.config["runtime"]["group_max_tool_steps"],
            ),
            save_plugin_config=lambda cfg: (saved_configs.append(deepcopy(cfg)), controller.config.update(cfg)),
            context=None,
            session=None,
            last_session=None,
            runtime=NS(installation_id="inst-test"),
        )
        api = HostOptionsWebAPI(controller)
        view = api._view()
        self.assertEqual(view["group_tool_budget"]["group_max_tool_steps"], 0)
        self.assertEqual(view["group_tool_budget_bounds"]["max_steps"], 256)
        token = view["edit_tokens"]["group_tool_budget"]

        updated = api._configure("admin", "group_tool_budget", {"edit_token": token, "changes": {"group_max_tool_steps": 6}})
        self.assertTrue(updated["saved"])
        self.assertEqual(updated["group_tool_budget"]["group_max_tool_steps"], 6)
        self.assertEqual(saved_configs[-1]["runtime"]["group_max_tool_steps"], 6)

        with self.assertRaises(TaskError) as bad:
            api._configure(
                "admin",
                "group_tool_budget",
                {"edit_token": updated["edit_tokens"]["group_tool_budget"], "changes": {"group_max_tool_steps": 999}},
            )
        self.assertEqual(bad.exception.code, "host_options_invalid")

    def test_host_options_api_group_tool_economy_round_trip(self):
        saved_configs: list[dict] = []
        controller = NS(
            config={"runtime": {"group_max_tool_steps": 4, "tool_result_compaction_preset": "legacy-typo"}},
            settings=NS(group_max_tool_steps=4),
            settings_error=None,
            refresh_settings=lambda: None,
            save_plugin_config=lambda cfg: (saved_configs.append(deepcopy(cfg)), controller.config.update(cfg)),
            context=None,
            session=None,
            last_session=None,
            runtime=NS(installation_id="inst-test"),
        )
        api = HostOptionsWebAPI(controller)
        view = api._view()
        # Unknown legacy values read as "off" exactly like the runtime parser, instead of
        # taking the whole host-options page down.
        self.assertEqual(view["group_tool_budget"], {"group_max_tool_steps": 4,
                                                     "group_tool_discovery_enabled": False,
                                                     "tool_result_compaction_enabled": False,
                                                     "tool_result_compaction_min_chars": 2000,
                                                     "tool_result_compaction_max_chars": 600,
                                                     "tool_result_compaction_preset": "off"})
        # Legacy AstrBot JSON defaults (enabled=False, 2000, 600) must NOT silently
        # suppress conservative_lossless once the user selects that preset.
        controller.config["runtime"].update({
            "tool_result_compaction_enabled": False,
            "tool_result_compaction_min_chars": 2000,
            "tool_result_compaction_max_chars": 600,
        })
        view = api._view()
        updated = api._configure("admin", "group_tool_budget", {
            "edit_token": view["edit_tokens"]["group_tool_budget"],
            "changes": {"group_tool_discovery_enabled": True, "tool_result_compaction_preset": "conservative_lossless"},
        })
        self.assertEqual(updated["group_tool_budget"]["group_tool_discovery_enabled"], True)
        self.assertEqual(updated["group_tool_budget"]["tool_result_compaction_preset"], "conservative_lossless")
        self.assertEqual(updated["group_tool_budget"]["group_max_tool_steps"], 4, "partial saves keep the step cap")
        self.assertEqual(saved_configs[-1]["runtime"]["group_tool_discovery_enabled"], True)
        self.assertTrue(updated["group_tool_budget"]["tool_result_compaction_enabled"])
        self.assertEqual(updated["group_tool_budget"]["tool_result_compaction_min_chars"], 3500)
        self.assertEqual(updated["group_tool_budget"]["tool_result_compaction_max_chars"], 800)
        # Explicitly turning off tool_result_compaction_enabled transitions preset back to off.
        customized = api._configure("admin", "group_tool_budget", {
            "edit_token": updated["edit_tokens"]["group_tool_budget"],
            "changes": {"tool_result_compaction_min_chars": 4500, "tool_result_compaction_enabled": False}})
        self.assertFalse(customized["group_tool_budget"]["tool_result_compaction_enabled"])
        self.assertEqual(customized["group_tool_budget"]["tool_result_compaction_preset"], "off")
        self.assertEqual(customized["group_tool_budget"]["tool_result_compaction_min_chars"], 4500)
        updated = api._configure("admin", "group_tool_budget", {
            "edit_token": customized["edit_tokens"]["group_tool_budget"],
            "changes": {"tool_result_compaction_preset": "conservative_lossless"},
            "reset": ["tool_result_compaction_min_chars", "tool_result_compaction_enabled"]})
        self.assertNotIn("tool_result_compaction_enabled", saved_configs[-1]["runtime"])
        self.assertTrue(updated["group_tool_budget"]["tool_result_compaction_enabled"])
        self.assertEqual(updated["group_tool_budget"]["tool_result_compaction_min_chars"], 3500)
        for bad_changes in ({"group_tool_discovery_enabled": "yes"},
                            {"tool_result_compaction_preset": "aggressive"},
                            {"post_reply_sticker_enabled": True}):
            with self.assertRaises(TaskError) as bad:
                api._configure("admin", "group_tool_budget", {
                    "edit_token": updated["edit_tokens"]["group_tool_budget"], "changes": bad_changes})
            self.assertIn(bad.exception.code, {"host_options_invalid", "host_options_request_invalid"})


class FollowupGuardQueueAndFoldingTests(unittest.IsolatedAsyncioTestCase):
    """Test 5: Active live runner preserves multitarget_batch + same-speaker queued folding."""

    async def test_live_host_runner_keeps_waiters_in_queue_for_multitarget_batch_past_base_timeout(self):
        umo = "onebot_qq:GroupMessage:99001"
        ev_a = _group_stub_event(umo=umo, sender_id="u-a", message_id="m-a", text="长任务")
        ev_b = _group_stub_event(umo=umo, sender_id="u-b", message_id="m-b", text="我问个问题")
        ev_c = _group_stub_event(umo=umo, sender_id="u-c", message_id="m-c", text="我也问个问题")

        live_runner = NS(
            run_context=NS(context=NS(event=ev_a), messages=["m1"]),
            _done=False,
            _stop=False,
            done=lambda: live_runner._done,
            _is_stop_requested=lambda: live_runner._stop,
        )
        active_runners = {umo: live_runner}
        guard = CoreReplyFollowUpGuard(
            wait_timeout_seconds=0.05,
            max_live_wait_timeout_seconds=1.0,
            host_poll_interval_seconds=0.01,
            active_runners_getter=lambda: active_runners,
        )
        # Enter B and C while A's host runner is actively running past wait_timeout_seconds (0.05s)
        task_b = asyncio.create_task(guard.enter(ev_b, channel="group", event_ref="ref-b"))
        await asyncio.sleep(0.015)
        task_c = asyncio.create_task(guard.enter(ev_c, channel="group", event_ref="ref-c"))
        # Wait 0.11s (> 2x base timeout 0.05s) while runner A is still live
        await asyncio.sleep(0.11)
        self.assertFalse(task_b.done(), "B must NOT leak out of group queue while host runner A is live")
        self.assertFalse(task_c.done(), "C must NOT leak out of group queue while host runner A is live")

        # Now A finishes -> B becomes multitarget_batch leader absorbing C!
        live_runner._done = True
        active_runners.clear()
        res_b, res_c = await asyncio.wait_for(asyncio.gather(task_b, task_c), timeout=1.0)
        self.assertEqual(res_b["reason"], "multitarget_batch")
        self.assertEqual(res_c["reason"], "multitarget_batched")
        self.assertEqual(len(res_b["multitarget_slots"]), 2)
        guard.close()

    async def test_orphaned_turn_without_live_host_runner_still_times_out_safely(self):
        umo = "onebot_qq:GroupMessage:99002"
        ev_a = _group_stub_event(umo=umo, sender_id="u-a", message_id="m-a", text="孤儿轮次")
        ev_b = _group_stub_event(umo=umo, sender_id="u-b", message_id="m-b", text="等等我")
        guard = CoreReplyFollowUpGuard(
            wait_timeout_seconds=0.04,
            max_live_wait_timeout_seconds=1.0,
            host_poll_interval_seconds=0.01,
            active_runners_getter=lambda: {},
        )
        hold_a = asyncio.Event()

        async def _run_orphan_a():
            await guard.enter(ev_a, channel="group", event_ref="ref-a")
            await hold_a.wait()

        task_a = asyncio.create_task(_run_orphan_a())
        await asyncio.sleep(0.01)
        res_b = await asyncio.wait_for(guard.enter(ev_b, channel="group", event_ref="ref-b"), timeout=1.0)
        self.assertEqual(res_b["reason"], "timeout")
        hold_a.set()
        await task_a
        guard.close()

    async def test_same_speaker_followup_folds_into_unstarted_waiter_but_skips_at_other_and_media(self):
        umo = "onebot_qq:GroupMessage:99003"
        ev_a = _group_stub_event(umo=umo, sender_id="u-a", message_id="m-a", text="正在处理")
        ev_b1 = _group_stub_event(umo=umo, sender_id="u-b", message_id="m-b1", text="第一句问题")
        ev_b1.set_extra(CORE_REPLY_CONTEXT_EXTRA, {"prepared": {"text": "第一句问题", "native_input": NS(text="第一句问题")}})
        ev_b2 = _group_stub_event(umo=umo, sender_id="u-b", message_id="m-b2", text="补充第二句")
        ev_b_at_other = _group_stub_event(
            umo=umo,
            sender_id="u-b",
            message_id="m-b3",
            text="@别人 说句话",
            components=[NS(type="At", qq="555555"), NS(type="Plain", text="说句话")],
        )
        ev_b_img = _group_stub_event(
            umo=umo,
            sender_id="u-b",
            message_id="m-b4",
            text="",
            components=[NS(type="Image", file="a.jpg")],
        )

        guard = CoreReplyFollowUpGuard(wait_timeout_seconds=1.0, active_runners_getter=lambda: {})
        await guard.enter(ev_a, channel="group", event_ref="ref-a")
        task_b1 = asyncio.create_task(guard.enter(ev_b1, channel="group", event_ref="ref-b1"))
        await asyncio.sleep(0.02)

        self.assertTrue(guard.has_unstarted_group_waiter(ev_b2))
        folded = guard.fold_same_speaker_group_followup(ev_b2, event_ref="ref-b2", bot_account_id="999999")
        self.assertIsNotNone(folded)
        self.assertEqual(folded["target_event_ref"], "ref-b1")
        self.assertIn("补充第二句", ev_b1.message_str)
        self.assertIn("补充第二句", ev_b1.get_extra(CORE_REPLY_CONTEXT_EXTRA)["prepared"]["text"])

        # @other-only and media must NOT fold
        self.assertIsNone(guard.fold_same_speaker_group_followup(ev_b_at_other, event_ref="ref-b3", bot_account_id="999999"))
        self.assertIsNone(guard.fold_same_speaker_group_followup(ev_b_img, event_ref="ref-b4", bot_account_id="999999"))

        guard.finish_turn(ev_a)
        res_b1 = await asyncio.wait_for(task_b1, timeout=1.0)
        self.assertEqual(res_b1["reason"], "prior_turn_finished")
        guard.close()


class SmoothLongReplyStreamingTests(unittest.TestCase):
    """Test 6 (P2-1): Smooth bounded paragraph streaming without tiny heading shards or 2200-char monoliths."""

    def test_structured_long_essay_with_opening_marker_splits_smoothly_and_preserves_code(self):
        p1 = "第一部分介绍背景与动机。" + "这里有充分展开的细节说明与铺垫，让读者清楚来龙去脉。" * 12
        p2 = "第二部分分析核心架构。" + "我们把控制面和数据面拆开，避免在主线程里重复阻塞。" * 12
        code = "```python\ndef demo(x):\n    return x * 2\n```"
        p3 = "第三部分总结落地效果。" + "整段回复既有节奏感，又不会切出十几个字的小碎片。" * 12
        p4 = "第四部分给出后续建议。" + "每段控制在舒适的阅读长度以内，体验自然很多。" * 12
        essay = f"先给你整理一下整体思路。{MARKER}\n{p1}\n\n{p2}\n\n{code}\n\n{p3}\n\n{p4}"
        self.assertGreater(len(essay), 1000)

        policy = SegmentationPolicy(
            enabled=True,
            threshold=240,
            max_segments=4,
            min_segment_chars=4,
            llm_controlled=True,
        )
        stream = TextSegmentStream(policy)
        emitted: list[str] = []
        step = 37
        for i in range(0, len(essay), step):
            emitted.extend(stream.feed(essay[i : i + step]))
        emitted.extend(stream.finish())

        self.assertGreaterEqual(len(emitted), 2, "long multi-paragraph essay should not dump as 1 giant blob")
        self.assertLessEqual(len(emitted), policy.max_segments)
        joined = "\n\n".join(emitted)
        self.assertIn("def demo(x):\n    return x * 2", joined)
        # Code block must stay completely inside a single emitted segment (never torn across bubbles)
        code_owners = [seg for seg in emitted if "def demo(x):" in seg]
        self.assertEqual(len(code_owners), 1)
        self.assertIn("```python", code_owners[0])
        self.assertEqual(code_owners[0].count("```"), 2)
        # No massive 85%+ monolith tail
        self.assertLess(max(len(seg) for seg in emitted), len(essay) * 0.75)


if __name__ == "__main__":
    unittest.main()
