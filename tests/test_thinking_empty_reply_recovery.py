"""Tests for reasoning-model pure-thinking empty-reply in-place KV-preserving recovery."""

from __future__ import annotations

import asyncio
import copy
import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from tests import astrbot_data_root  # noqa: F401 - Establish isolation before SDK import.

from astrbot.core.agent.message import Message, TextPart, ThinkPart, dump_messages
from astrbot.core.astr_agent_runtime.history import ConversationHistoryObserver
from astrbot.core.exceptions import EmptyModelOutputError
from astrbot.core.message.components import Plain
from astrbot.core.message.message_event_result import MessageChain
from astrbot.core.provider.entities import LLMResponse, ProviderRequest

from astrbot_host.core_reply import (
    CORE_REPLY_CONTEXT_EXTRA,
    prepare_core_reply_event,
)
from astrbot_host.core_reply_thinking_recovery import (
    DEFAULT_THINKING_CONTINUATION_PROMPT,
    MAX_THINKING_CONTINUATIONS,
    THINKING_CONTINUATION_INVOKER_KEY,
    ThinkingRecoveryPolicy,
    build_thinking_continuation_contexts,
    extract_reasoning_signature,
    extract_reasoning_text,
    get_thinking_recovery_tracker,
    is_safety_refusal_response,
    mark_thinking_recovery_tool_invoked,
    parse_thinking_recovery_policy,
    recover_thinking_only_responses,
    response_has_tool_calls,
    response_has_visible_content,
    wrap_managed_stream_with_thinking_recovery,
)
from astrbot_host.core_reply_wire_projection import install_core_reply_wire_projection
from astrbot_host.search_catalog import build_search_catalog


class _FakeEvent:
    def __init__(self, *, platform: str = "webchat") -> None:
        self._extras: dict[str, Any] = {}
        self._has_send_oper = False
        self._stopped = False
        self.delivery_attempts: list[Any] = []
        self.sent_chains: list[Any] = []
        self.streamed_chunks: list[Any] = []
        self.platform_meta = SimpleNamespace(name=platform)
        self._result: Any = None

    def get_result(self) -> Any:
        return self._result

    def get_extra(self, key: str, default: Any = None) -> Any:
        return self._extras.get(key, default)

    def set_extra(self, key: str, value: Any) -> None:
        self._extras[key] = value

    def is_stopped(self) -> bool:
        return self._stopped

    def stop_event(self) -> None:
        self._stopped = True

    def get_platform_name(self) -> str:
        return self.platform_meta.name

    async def send(self, message: Any) -> Any:
        self._has_send_oper = True
        self.sent_chains.append(message)
        return {"message_id": f"m-{len(self.sent_chains)}"}

    async def send_streaming(self, generator: Any, *args: Any, **kwargs: Any) -> Any:
        async for chunk in generator:
            self.streamed_chunks.append(chunk)
        return True


def _base_kv_prefix() -> list[Message]:
    return [
        Message(role="system", content="You are a helpful companion."),
        Message(role="user", content="昨晚睡得怎么样？"),
        Message(role="assistant", content="睡得还不错，早上醒来窗外有点起雾。"),
        Message(role="user", content="那今天下午有什么安排吗？"),
    ]


def _make_reasoning_chunk(text: str, *, signature: str | None = None) -> LLMResponse:
    resp = LLMResponse(role="assistant", is_chunk=True, completion_text="")
    resp.reasoning_content = text
    if signature:
        resp.reasoning_signature = signature
    return resp


def _make_text_chunk(text: str) -> LLMResponse:
    return LLMResponse(role="assistant", is_chunk=True, completion_text=text)


def test_ten_pure_thinking_empty_failures_recover_100_percent_preserving_kv_prefix():
    """Acceptance gate: 10 simulated pure-thinking empty-reply failures -> 10/10 (100%) recovery."""

    scenarios: list[dict[str, Any]] = [
        # 1. Gemini Thinking non-streaming: reasoning_content + signature, empty completion
        {
            "name": "gemini_non_stream_reasoning_with_sig",
            "streaming": False,
            "attempt1": [
                LLMResponse(
                    role="assistant",
                    completion_text="",
                    reasoning_content="用户问下午安排，结合上午状态给出自然简短回答。",
                    reasoning_signature="gem-sig-01",
                )
            ],
            "recovered_text": "下午打算把桌上的手账补完，再去楼下买杯热茶。",
            "expect_sig": "gem-sig-01",
        },
        # 2. Gemini Thinking streaming: multi-delta reasoning + empty final
        {
            "name": "gemini_stream_multi_delta",
            "streaming": True,
            "attempt1": [
                _make_reasoning_chunk("First check context. ", signature="gem-sig-02"),
                _make_reasoning_chunk("Keep the reply warm and brief."),
                LLMResponse(role="assistant", completion_text=""),
            ],
            "recovered_text": "下午没排太满，打算听会儿歌顺便整理照片。",
            "expect_sig": "gem-sig-02",
            "expect_reasoning_exact": "First check context. Keep the reply warm and brief.",
        },
        # 3. DeepSeek-R1 non-streaming: reasoning_content + MessageChain().message("")
        {
            "name": "deepseek_r1_empty_plain_chain",
            "streaming": False,
            "attempt1": [
                LLMResponse(
                    role="assistant",
                    result_chain=MessageChain().message(""),
                    reasoning_content="分析问题重点，直接回应今天下午的计划即可。",
                )
            ],
            "recovered_text": "下午先处理完手头的小事，晚点出去散个步。",
        },
        # 4. DeepSeek-R1 OpenAI-compatible relay returning inline <think>...</think> only
        {
            "name": "deepseek_r1_inline_think_tag_only",
            "streaming": False,
            "attempt1": [
                LLMResponse(
                    role="assistant",
                    completion_text="<think>先想清楚下午想做什么，不用太冗长。</think>   ",
                )
            ],
            "recovered_text": "想窝在窗边看两章书，顺便晒会儿太阳。",
        },
        # 5. DeepSeek-R1 streaming: reasoning chunks + empty final
        {
            "name": "deepseek_r1_stream_reasoning_only",
            "streaming": True,
            "attempt1": [
                _make_reasoning_chunk("先想想今天天气"),
                _make_reasoning_chunk("，再回答下午安排。"),
                LLMResponse(role="assistant", completion_text="", result_chain=MessageChain(chain=[])),
            ],
            "recovered_text": "看外面雾散了点，下午想去巷口面包店逛逛。",
        },
        # 6. Claude Thinking non-streaming: ThinkPart with encrypted signature in raw_completion
        {
            "name": "claude_thinking_raw_block_and_sig",
            "streaming": False,
            "attempt1": [
                LLMResponse(
                    role="assistant",
                    completion_text="",
                    raw_completion=SimpleNamespace(
                        stop_reason="max_tokens",
                        content=[
                            SimpleNamespace(
                                type="thinking",
                                thinking="Organize afternoon plan concisely.",
                                signature="claude-enc-sig-06",
                            )
                        ],
                    ),
                )
            ],
            "recovered_text": "打算泡壶乌龙茶，把昨天没看完的纪录片看完。",
            "expect_sig": "claude-enc-sig-06",
        },
        # 7. Claude Thinking streaming: ThinkPart in result_chain + empty final
        {
            "name": "claude_stream_think_part",
            "streaming": True,
            "attempt1": [
                LLMResponse(
                    role="assistant",
                    is_chunk=True,
                    result_chain=MessageChain(
                        chain=[ThinkPart(think="Recall today's calm mood.", encrypted="claude-enc-sig-07")]
                    ),
                ),
                LLMResponse(role="assistant", completion_text=""),
            ],
            "recovered_text": "下午没什么紧要事，准备听听雨声放空一下。",
            "expect_sig": "claude-enc-sig-07",
        },
        # 8. Streaming reasoning deltas followed by EmptyModelOutputError
        {
            "name": "stream_reasoning_then_empty_model_output_error",
            "streaming": True,
            "raise_empty_after_chunks": True,
            "attempt1": [
                _make_reasoning_chunk("Thinking through the afternoon schedule..."),
            ],
            "recovered_text": "下午就慢慢来，先把窗台那盆绿植浇浇水。",
        },
        # 9. Dict-format contexts (legacy/proxy callers) with reasoning_content only
        {
            "name": "dict_contexts_reasoning_only",
            "streaming": False,
            "dict_contexts": True,
            "attempt1": [
                LLMResponse(
                    role="assistant",
                    completion_text="",
                    reasoning_content="用轻松口吻回答下午安排。",
                )
            ],
            "recovered_text": "打算把桌面收拾清爽，晚上再决定吃什么。",
        },
        # 10. Gemini raw candidates thought=True part with empty visible text
        {
            "name": "gemini_raw_candidate_thought_part",
            "streaming": False,
            "attempt1": [
                LLMResponse(
                    role="assistant",
                    completion_text="",
                    raw_completion=SimpleNamespace(
                        candidates=[
                            SimpleNamespace(
                                finish_reason="MAX_TOKENS",
                                content=SimpleNamespace(
                                    parts=[SimpleNamespace(thought=True, text="Drafting a brief reply.")]
                                ),
                            )
                        ]
                    ),
                )
            ],
            "recovered_text": "下午想画两页速写，顺便听张老唱片。",
        },
    ]

    assert len(scenarios) == 10

    async def _run_all() -> int:
        recovered_count = 0
        for scenario in scenarios:
            event = _FakeEvent()
            prefix: list[Any] = (
                [
                    {"role": "system", "content": "You are a helpful companion."},
                    {"role": "user", "content": "下午有什么安排？"},
                ]
                if scenario.get("dict_contexts")
                else _base_kv_prefix()
            )
            prefix_snapshot = json.dumps(
                [m if isinstance(m, dict) else m.model_dump() for m in prefix],
                ensure_ascii=False,
                sort_keys=True,
            )
            recorded_calls: list[list[Any]] = []

            async def fake_recorded(payload, *, contexts, streaming, **kwargs):
                recorded_calls.append(list(contexts))
                call_idx = len(recorded_calls)
                if call_idx == 1:
                    for item in scenario["attempt1"]:
                        yield item
                    if scenario.get("raise_empty_after_chunks"):
                        raise EmptyModelOutputError("empty visible text after thinking")
                else:
                    if streaming:
                        yield _make_text_chunk(scenario["recovered_text"])
                    yield LLMResponse(role="assistant", completion_text=scenario["recovered_text"])

            emitted: list[LLMResponse] = []
            async for resp in recover_thinking_only_responses(
                fake_recorded,
                {"model": "reasoning-model"},
                contexts=prefix,
                streaming=scenario["streaming"],
                event=event,
                policy=ThinkingRecoveryPolicy(enabled=True),
            ):
                emitted.append(resp)

            finals = [r for r in emitted if not r.is_chunk]
            assert len(finals) == 1, f"{scenario['name']} expected 1 final response"
            assert finals[0].completion_text == scenario["recovered_text"]
            assert len(recorded_calls) == 2, f"{scenario['name']} must invoke strictly 1 continuation"

            # Verify KV-Cache prefix preservation (exact byte identity on prefix[0..N-1])
            cont_ctx = recorded_calls[1]
            assert len(cont_ctx) == len(prefix) + 2
            cont_prefix_snapshot = json.dumps(
                [m if isinstance(m, dict) else m.model_dump() for m in cont_ctx[: len(prefix)]],
                ensure_ascii=False,
                sort_keys=True,
            )
            assert cont_prefix_snapshot == prefix_snapshot

            # Original caller contexts must never be mutated
            after_snapshot = json.dumps(
                [m if isinstance(m, dict) else m.model_dump() for m in prefix],
                ensure_ascii=False,
                sort_keys=True,
            )
            assert after_snapshot == prefix_snapshot

            # Verify preserved thinking prefix & signature + neutral cue
            think_msg, cue_msg = cont_ctx[-2], cont_ctx[-1]
            if scenario.get("dict_contexts"):
                assert think_msg["role"] == "assistant"
                assert think_msg["reasoning_content"]
                assert think_msg["_no_save"] is True
                assert cue_msg["role"] == "user"
                assert cue_msg["content"] == DEFAULT_THINKING_CONTINUATION_PROMPT
                assert cue_msg["_no_save"] is True
                assert cue_msg["_turn_continuation"] is True
            else:
                assert isinstance(think_msg, Message) and think_msg.role == "assistant"
                assert isinstance(think_msg.content, list) and isinstance(think_msg.content[0], ThinkPart)
                assert think_msg.content[0].think
                if scenario.get("expect_reasoning_exact"):
                    assert think_msg.content[0].think == scenario["expect_reasoning_exact"]
                if scenario.get("expect_sig"):
                    assert think_msg.content[0].encrypted == scenario["expect_sig"]
                assert getattr(think_msg, "_no_save", False) is True
                assert isinstance(cue_msg, Message) and cue_msg.role == "user"
                assert cue_msg.content == DEFAULT_THINKING_CONTINUATION_PROMPT
                assert getattr(cue_msg, "_no_save", False) is True
                assert getattr(cue_msg, "_turn_continuation", False) is True

            tracker = get_thinking_recovery_tracker(event)
            assert tracker.attempts == 1
            assert tracker.recovered is True
            assert tracker.exhausted is False
            assert tracker.prefix_preserved is True
            recovered_count += 1
        return recovered_count

    recovered_total = asyncio.run(_run_all())
    assert recovered_total == 10


def test_strict_one_shot_ceiling_prevents_infinite_loop_and_hands_back_to_fallback():
    """If the single continuation still returns empty (or raises), strictly stop at 1 attempt."""

    async def _run() -> None:
        # Case A: Continuation also returns thinking-only empty
        event_a = _FakeEvent()
        calls_a = 0

        async def always_thinking_empty(payload, *, contexts, streaming, **kwargs):
            nonlocal calls_a
            calls_a += 1
            yield LLMResponse(
                role="assistant",
                completion_text="",
                reasoning_content=f"still thinking round {calls_a}",
            )

        out_a = [
            r
            async for r in recover_thinking_only_responses(
                always_thinking_empty,
                {},
                contexts=_base_kv_prefix(),
                streaming=False,
                event=event_a,
            )
        ]
        assert calls_a == 2  # 1 initial + strictly 1 continuation
        assert len(out_a) == 1 and out_a[0].completion_text == ""
        tracker_a = get_thinking_recovery_tracker(event_a)
        assert tracker_a.attempts == MAX_THINKING_CONTINUATIONS == 1
        assert tracker_a.recovered is False
        assert tracker_a.exhausted is True
        assert tracker_a.last_reason == "continuation_still_empty"

        # A second invocation on the SAME turn/event must make 0 additional continuation calls
        calls_before_reinvoke = calls_a
        out_a2 = [
            r
            async for r in recover_thinking_only_responses(
                always_thinking_empty,
                {},
                contexts=_base_kv_prefix(),
                streaming=False,
                event=event_a,
            )
        ]
        assert calls_a == calls_before_reinvoke + 1  # only the direct call, zero continuation
        assert len(out_a2) == 1
        assert tracker_a.attempts == 1
        assert tracker_a.last_reason == "max_attempts_reached"

        # Case B: Continuation raises an exception -> cleanly yields original response to fallback
        event_b = _FakeEvent()
        calls_b = 0

        async def fail_on_continuation(payload, *, contexts, streaming, **kwargs):
            nonlocal calls_b
            calls_b += 1
            if calls_b == 1:
                yield LLMResponse(role="assistant", completion_text="", reasoning_content="thought first")
                return
            raise RuntimeError("transient upstream reset")

        out_b = [
            r
            async for r in recover_thinking_only_responses(
                fail_on_continuation,
                {},
                contexts=_base_kv_prefix(),
                streaming=False,
                event=event_b,
            )
        ]
        assert calls_b == 2
        assert len(out_b) == 1 and out_b[0].reasoning_content == "thought first"
        tracker_b = get_thinking_recovery_tracker(event_b)
        assert tracker_b.attempts == 1
        assert tracker_b.exhausted is True
        assert tracker_b.last_reason == "continuation_error:RuntimeError"

    asyncio.run(_run())


def test_never_misfires_on_sent_bubble_tool_calls_refusal_pure_empty_or_disabled():
    """Verify every safety guard blocks false triggers cleanly."""

    async def _run_case(
        *,
        event: _FakeEvent | None = None,
        contexts: list[Any] | None = None,
        attempt1: list[LLMResponse],
        policy: ThinkingRecoveryPolicy | None = None,
        current_prompt: str | None = None,
    ) -> tuple[int, Any]:
        ev = event or _FakeEvent()
        calls = 0

        async def fake_recorded(payload, *, contexts, streaming, **kwargs):
            nonlocal calls
            calls += 1
            for item in attempt1:
                yield item

        req = SimpleNamespace(prompt=current_prompt) if current_prompt is not None else None
        _ = [
            r
            async for r in recover_thinking_only_responses(
                fake_recorded,
                {},
                contexts=contexts if contexts is not None else _base_kv_prefix(),
                streaming=any(r.is_chunk for r in attempt1),
                event=ev,
                req=req,
                policy=policy or ThinkingRecoveryPolicy(enabled=True),
            )
        ]
        return calls, get_thinking_recovery_tracker(ev)

    async def _run() -> None:
        # 1. First bubble already sent (core state send_attempts > 0)
        ev_sent = _FakeEvent()
        ev_sent.set_extra(CORE_REPLY_CONTEXT_EXTRA, {"send_attempts": 1, "send_returns": 1})
        calls, tr = await _run_case(
            event=ev_sent,
            attempt1=[LLMResponse(role="assistant", completion_text="", reasoning_content="extra thought")],
        )
        assert calls == 1 and tr.attempts == 0 and tr.last_reason == "bubble_already_sent"

        # 2. Event already had direct send oper (_has_send_oper=True)
        ev_direct = _FakeEvent()
        ev_direct._has_send_oper = True
        calls, tr = await _run_case(
            event=ev_direct,
            attempt1=[LLMResponse(role="assistant", completion_text="", reasoning_content="thought")],
        )
        assert calls == 1 and tr.attempts == 0 and tr.last_reason == "bubble_already_sent"

        # 3. Visible streaming chunk already emitted before empty final
        calls, tr = await _run_case(
            attempt1=[
                _make_reasoning_chunk("thinking..."),
                _make_text_chunk("前半句已经发出来了"),
                LLMResponse(role="assistant", completion_text=""),
            ],
        )
        assert calls == 1 and tr.attempts == 0 and tr.last_reason == "has_visible_content"

        # 4. Response invokes a tool call alongside reasoning
        tool_resp = LLMResponse(role="tool", completion_text="", reasoning_content="need weather")
        tool_resp.tools_call_name = ["get_weather"]
        tool_resp.tools_call_ids = ["call_1"]
        tool_resp.tools_call_args = [{"city": "Shanghai"}]
        calls, tr = await _run_case(attempt1=[tool_resp])
        assert calls == 1 and tr.attempts == 0

        # 5. Tool already invoked earlier in the active turn (via hook marker)
        ev_tool_hook = _FakeEvent()
        ev_tool_hook.set_extra(CORE_REPLY_CONTEXT_EXTRA, {})
        mark_thinking_recovery_tool_invoked(ev_tool_hook)
        calls, tr = await _run_case(
            event=ev_tool_hook,
            attempt1=[LLMResponse(role="assistant", completion_text="", reasoning_content="after tool thought")],
        )
        assert calls == 1 and tr.attempts == 0 and tr.last_reason == "already_had_tool_round"

        # 6. Active turn contexts already contain a tool call / tool result
        active_tool_ctx = [
            *_base_kv_prefix(),
            Message(role="assistant", content=[TextPart(text="")], tool_calls=[{"id": "c1", "type": "function", "function": {"name": "search", "arguments": "{}"}}]),
            Message(role="tool", tool_call_id="c1", content="result"),
        ]
        calls, tr = await _run_case(
            contexts=active_tool_ctx,
            attempt1=[LLMResponse(role="assistant", completion_text="", reasoning_content="post tool think")],
        )
        assert calls == 1 and tr.attempts == 0 and tr.last_reason == "already_had_tool_round"

        # 7. Historical completed tool call in a PREVIOUS turn must NOT block recovery on a fresh turn!
        historical_tool_ctx = [
            Message(role="system", content="sys"),
            Message(role="user", content="查一下昨天天气"),
            Message(role="assistant", content=[TextPart(text="")], tool_calls=[{"id": "old1", "type": "function", "function": {"name": "weather", "arguments": "{}"}}]),
            Message(role="tool", tool_call_id="old1", content="晴"),
            Message(role="assistant", content="昨天是晴天。"),
            Message(role="user", content="那今天下午干嘛？"),
        ]
        ev_fresh = _FakeEvent()
        fresh_calls = 0

        async def fresh_recorded(payload, *, contexts, streaming, **kwargs):
            nonlocal fresh_calls
            fresh_calls += 1
            if fresh_calls == 1:
                yield LLMResponse(role="assistant", completion_text="", reasoning_content="新回合思考中")
            else:
                yield LLMResponse(role="assistant", completion_text="今天下午准备听歌画画。")

        fresh_out = [
            r
            async for r in recover_thinking_only_responses(
                fresh_recorded,
                {},
                contexts=historical_tool_ctx,
                streaming=False,
                event=ev_fresh,
                req=SimpleNamespace(prompt="那今天下午干嘛？"),
            )
        ]
        assert fresh_calls == 2
        assert fresh_out[0].completion_text == "今天下午准备听歌画画。"

        # 8. Safety refusals across OpenAI / Gemini / Anthropic must NEVER trigger continuation
        refusal_variants = [
            LLMResponse(
                role="assistant",
                completion_text="",
                reasoning_content="evaluating policy",
                raw_completion=SimpleNamespace(choices=[SimpleNamespace(finish_reason="content_filter", message=SimpleNamespace(refusal=None))]),
            ),
            LLMResponse(
                role="assistant",
                completion_text="",
                reasoning_content="evaluating policy",
                raw_completion=SimpleNamespace(choices=[SimpleNamespace(finish_reason="stop", message=SimpleNamespace(refusal="I cannot assist with that."))]),
            ),
            LLMResponse(
                role="assistant",
                completion_text="",
                reasoning_content="evaluating policy",
                raw_completion=SimpleNamespace(candidates=[SimpleNamespace(finish_reason="SAFETY")]),
            ),
            LLMResponse(
                role="assistant",
                completion_text="",
                reasoning_content="evaluating policy",
                raw_completion=SimpleNamespace(prompt_feedback=SimpleNamespace(block_reason="SAFETY")),
            ),
            LLMResponse(
                role="assistant",
                completion_text="",
                reasoning_content="evaluating policy",
                raw_completion=SimpleNamespace(stop_reason="refusal"),
            ),
        ]
        for ref_resp in refusal_variants:
            assert is_safety_refusal_response(ref_resp) is True
            calls, tr = await _run_case(attempt1=[ref_resp])
            assert calls == 1 and tr.attempts == 0 and tr.last_reason == "safety_refusal"

        # 9. Pure empty output WITHOUT reasoning -> left to host retry/failover
        calls, tr = await _run_case(
            attempt1=[LLMResponse(role="assistant", completion_text="", reasoning_content="")],
        )
        assert calls == 1 and tr.attempts == 0 and tr.last_reason == "no_reasoning"

        # 10. Policy disabled -> never triggers
        calls, tr = await _run_case(
            attempt1=[LLMResponse(role="assistant", completion_text="", reasoning_content="thought")],
            policy=ThinkingRecoveryPolicy(enabled=False),
        )
        assert calls == 1 and tr.attempts == 0 and tr.last_reason == "disabled"

        # 11. Event stopped or turn discarded -> never triggers
        ev_stopped = _FakeEvent()
        ev_stopped.stop_event()
        calls, tr = await _run_case(
            event=ev_stopped,
            attempt1=[LLMResponse(role="assistant", completion_text="", reasoning_content="thought")],
        )
        assert calls == 1 and tr.attempts == 0 and tr.last_reason == "event_stopped"

        ev_discarded = _FakeEvent()
        ev_discarded.set_extra(CORE_REPLY_CONTEXT_EXTRA, {"recall_aborted": True})
        calls, tr = await _run_case(
            event=ev_discarded,
            attempt1=[LLMResponse(role="assistant", completion_text="", reasoning_content="thought")],
        )
        assert calls == 1 and tr.attempts == 0 and tr.last_reason == "turn_discarded"

    asyncio.run(_run())


def test_wire_projection_and_managed_stream_exit_integration():
    """Verify end-to-end wiring in install_core_reply_wire_projection and core_reply.guarded_streaming."""

    async def _run() -> None:
        # Part 1: Runner wire projection recovers without mutating run_context.messages
        event = _FakeEvent()
        event.unified_msg_origin = "webchat:u1"
        event.set_extra(CORE_REPLY_CONTEXT_EXTRA, {"prepared": {}})
        messages = _base_kv_prefix()
        orig_len = len(messages)
        calls = 0
        saved_users = []

        class _FakeRunner:
            def __init__(self) -> None:
                self.req = SimpleNamespace(prompt="那今天下午有什么安排吗？")
                self.active_provider = None
                self.provider = SimpleNamespace(agy_persisted_user_version=1)
                self.run_context: Any = None

            async def _recorded_responses(self, payload, *, contexts, streaming, **kwargs):
                nonlocal calls
                saved_users.append(payload.get("agy_persisted_user"))
                calls += 1
                if calls == 1:
                    yield _make_reasoning_chunk("先整理一下想法")
                    yield LLMResponse(role="assistant", completion_text="")
                else:
                    yield _make_text_chunk("下午准备先看会儿书，再出去走走。")
                    yield LLMResponse(role="assistant", completion_text="下午准备先看会儿书，再出去走走。")

        runner = _FakeRunner()
        ctx = SimpleNamespace(
            event=event,
            _output_turn=SimpleNamespace(session=SimpleNamespace(_runner=runner)),
        )
        run_context = SimpleNamespace(messages=messages, context=ctx)
        runner.run_context = run_context

        class _RecordingHistoryWriter:
            def __init__(self, initial_history: list[dict[str, Any]]) -> None:
                self.closed = False
                self.current = copy.deepcopy(initial_history)
                self.events: list[tuple[str, str]] = []

            def stage_history(self, history: list[dict[str, Any]], *, origin: str = "unknown") -> None:
                normalized = copy.deepcopy(history)
                if normalized == self.current:
                    return
                if len(normalized) >= len(self.current) and normalized[: len(self.current)] == self.current:
                    self.events.append(("context.appended", origin))
                else:
                    self.events.append(("context.rebased", origin))
                self.current = normalized

        initial_contexts = dump_messages(messages[1:], include_temporary=True)
        req = ProviderRequest(prompt="那今天下午有什么安排吗？", contexts=copy.deepcopy(initial_contexts))
        runner.req = req
        writer = _RecordingHistoryWriter(initial_contexts)
        observer = ConversationHistoryObserver(writer, request=req)
        observer("unknown")
        observer.runtime_context = run_context
        installed = install_core_reply_wire_projection(
            event,
            run_context,
            thinking_recovery=ThinkingRecoveryPolicy(enabled=True),
        )
        assert installed is True
        observer("plugin")
        emitted = [
            r
            async for r in runner._recorded_responses(
                {"model": "gemini-2.5-pro", "session_id": "session-1"},
                contexts=run_context.messages,
                streaming=True,
            )
        ]
        observer("plugin")
        assert calls == 2
        assert saved_users == [dump_messages(messages[-1:])[0], None]
        assert len(run_context.messages) == orig_len  # zero in-place mutation
        assert writer.events == []  # ZERO context.rebased(origin="plugin")
        assert [r for r in emitted if not r.is_chunk][0].completion_text == "下午准备先看会儿书，再出去走走。"

        # Part 2: Managed stream exit (prepare_core_reply_event -> guarded_streaming)
        stream_event = _FakeEvent(platform="webchat")
        stream_event._result = SimpleNamespace(
            result_content_type=SimpleNamespace(name="STREAMING_RESULT")
        )
        invoker_calls: list[dict[str, Any]] = []

        async def stream_continuation_invoker(*, reasoning_text, reasoning_signature, continuation_prompt):
            invoker_calls.append(
                {
                    "reasoning_text": reasoning_text,
                    "reasoning_signature": reasoning_signature,
                    "continuation_prompt": continuation_prompt,
                }
            )
            yield MessageChain().message("续写出来的正式回复内容。")

        from companion_v2.foundation.outcome import Outcome

        async def _allow_delivery(_prepared: Any) -> Outcome:
            return Outcome.success(True)

        prepare_core_reply_event(
            stream_event,
            prepared={
                "event_ref": "ev-think-stream-1",
                "origin_key": "webchat:u1",
                "thinking_continuation_invoker": stream_continuation_invoker,
                "thinking_recovery_policy": ThinkingRecoveryPolicy(enabled=True),
            },
            authorize=_allow_delivery,
        )

        async def thinking_only_stream():
            yield SimpleNamespace(type="reasoning", text="正在组织语言，但差点漏发正文。")

        await stream_event.send_streaming(thinking_only_stream())
        assert len(invoker_calls) == 1
        assert invoker_calls[0]["reasoning_text"] == "正在组织语言，但差点漏发正文。"
        assert invoker_calls[0]["continuation_prompt"] == DEFAULT_THINKING_CONTINUATION_PROMPT
        sent_texts = [
            c.get_plain_text()
            for c in stream_event.streamed_chunks
            if hasattr(c, "get_plain_text") and c.get_plain_text().strip()
        ]
        assert sent_texts == ["续写出来的正式回复内容。"]

        # Part 3: Shared tracker across runner + managed stream prevents double continuation
        shared_event = _FakeEvent()
        shared_state: dict[str, Any] = {}
        shared_event.set_extra(CORE_REPLY_CONTEXT_EXTRA, shared_state)
        tracker = get_thinking_recovery_tracker(shared_event, shared_state)
        tracker.attempts = 1  # Already consumed by runner layer
        second_invoker_called = False

        async def should_not_run(**kwargs):
            nonlocal second_invoker_called
            second_invoker_called = True
            yield MessageChain().message("不应该被二次触发")

        async def raw_think_stream():
            yield SimpleNamespace(type="reasoning", text="already retried once")

        drained = [
            chunk
            async for chunk in wrap_managed_stream_with_thinking_recovery(
                shared_event,
                shared_state,
                raw_think_stream(),
                continuation_invoker=should_not_run,
            )
        ]
        assert len(drained) == 1
        assert second_invoker_called is False
        assert tracker.attempts == 1

    asyncio.run(_run())


def test_continuation_recovering_into_tool_call_is_accepted():
    """If the 1-shot continuation resolves into a valid tool call, accept and mark recovered."""

    async def _run() -> None:
        event = _FakeEvent()
        calls = 0

        async def recorded_turns_into_tool(payload, *, contexts, streaming, **kwargs):
            nonlocal calls
            calls += 1
            if calls == 1:
                yield LLMResponse(role="assistant", completion_text="", reasoning_content="需要先查一下天气")
            else:
                resp = LLMResponse(role="tool", completion_text="")
                resp.tools_call_name = ["get_weather"]
                resp.tools_call_ids = ["call_w1"]
                resp.tools_call_args = [{"city": "Beijing"}]
                yield resp

        out = [
            r
            async for r in recover_thinking_only_responses(
                recorded_turns_into_tool,
                {},
                contexts=_base_kv_prefix(),
                streaming=False,
                event=event,
            )
        ]
        assert calls == 2
        assert len(out) == 1 and out[0].tools_call_name == ["get_weather"]
        tracker = get_thinking_recovery_tracker(event)
        assert tracker.attempts == 1
        assert tracker.recovered is True
        assert tracker.last_reason == "recovered_tool_call"

    asyncio.run(_run())


def test_config_schema_policy_parser_and_search_catalog_exposure():
    """Verify _conf_schema.json, parser, and global search catalog expose the toggle cleanly."""
    schema_path = Path(__file__).resolve().parents[1] / "_conf_schema.json"
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    model_items = schema["model"]["items"]
    entry = model_items["thinking_empty_reply_continuation_enabled"]
    assert entry["type"] == "bool"
    assert entry["default"] is True
    assert entry["description"] == "推理模型纯思考空回复原地自愈"
    assert "KV" in entry["hint"] or "原地" in entry["hint"]

    # Policy parser behavior
    assert parse_thinking_recovery_policy(None).enabled is True
    assert parse_thinking_recovery_policy({}).enabled is True
    assert parse_thinking_recovery_policy({"model": {"thinking_empty_reply_continuation_enabled": False}}).enabled is False
    assert parse_thinking_recovery_policy({"model": {"thinking_empty_reply_continuation_enabled": "bad"}}, strict=False).enabled is True
    with pytest.raises(ValueError):
        parse_thinking_recovery_policy({"model": {"thinking_empty_reply_continuation_enabled": "bad"}}, strict=True)
    with pytest.raises(ValueError):
        ThinkingRecoveryPolicy(max_continuations=2)

    # Search catalog exposure & SSOT routing
    catalog = build_search_catalog()
    plugin_configs = catalog["plugin_config"]
    matched = [item for item in plugin_configs if item["path"] == "model.thinking_empty_reply_continuation_enabled"]
    assert len(matched) == 1
    meta = matched[0]
    assert meta["label"] == "推理模型纯思考空回复原地自愈"
    assert meta["default"] is True
    assert meta["location"]["tab"] == "models"
    assert "纯思考空回复" in meta["aliases"]


def test_thinking_recovery_extracts_gemini_thought_signature():
    """Verify Gemini thought_signature extraction for both string and bytes forms."""
    resp_str = SimpleNamespace(
        raw_completion=SimpleNamespace(
            candidates=[
                SimpleNamespace(
                    content=SimpleNamespace(
                        parts=[SimpleNamespace(thought=True, text="思考", thought_signature="gem-sig-1")]
                    )
                )
            ]
        )
    )
    assert extract_reasoning_signature(resp_str) == "gem-sig-1"

    resp_bytes = SimpleNamespace(
        raw_completion=SimpleNamespace(
            candidates=[
                SimpleNamespace(
                    content=SimpleNamespace(
                        parts=[SimpleNamespace(thought=True, text="思考", thought_signature=b"\x01\x02\xff")]
                    )
                )
            ]
        )
    )
    assert extract_reasoning_signature(resp_bytes) == "AQL/"
