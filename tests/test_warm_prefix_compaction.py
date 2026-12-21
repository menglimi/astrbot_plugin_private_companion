"""Comprehensive tests for warm-prefix async companion history compaction.

Covers:
1. Schema, settings & independent Private/Group switches (opt-in default OFF + legacy compat).
2. Dynamic model-limit auto-trigger (1M / 200K / 128K follow real max_context_tokens without
   artificial premature caps, plus optional per-scope manual overrides).
3. True KV-cache warm-prefix piggyback (exact system + static tools + history prefix,
   tool_choice="none", off-loop threadpool serialization, zero live-reply stall).
4. Atomic double-buffer next-turn swap, turn-consistent byte-locked multi-tool rounds,
   and zero-loss persisted history (zero AstrBot 4.30 context.rebased).
5. Zero-conflict auto-reset on /reset or host llm_compress rebasing (stale commit discard).
6. 6-dimension companion-native Chinese summary (mood_vibe + topics + background + progress +
   pending + agreements), noise stripping, and group topic card sync.
7. Contract-only single retry (malformed JSON, forbidden tool call, empty summary), no retry on
   timeout/provider error, multimodal text-only retry, cooldown & critical-pressure fallback.
8. Per-session dedup, optional provider_id override, token-pressure atomic floor relaxation,
   and 陪伴小屋 telemetry snapshot accuracy.
"""

from __future__ import annotations

import asyncio
import copy
import json
from pathlib import Path
import threading
import time
from types import SimpleNamespace as NS
import unittest

from tests import astrbot_data_root  # noqa: F401 - isolate AstrBot SDK root before imports
from astrbot.core.agent.message import (
    Message,
    ToolCall,
    dump_messages,
)
from astrbot.core.agent.tool import FunctionTool, ToolSet
from astrbot.core.astr_agent_runtime.history import ConversationHistoryObserver
from astrbot.core.provider.entities import LLMResponse, ProviderRequest, TokenUsage

from astrbot_host.core_reply import CORE_REPLY_CONTEXT_EXTRA
from astrbot_host.core_reply_tool_guard import mark_managed_turn
from astrbot_host.core_reply_warm_compaction import (
    WarmCompactionCoordinator,
    WarmPrefixSnapshot,
    estimate_messages_tokens,
    evaluate_warm_compaction_trigger,
    resolve_model_max_context_tokens,
)
from astrbot_host.core_reply_wire_projection import (
    CORE_WIRE_PROJECTION_EXTRA,
    _to_compaction_dict,
    restore_core_reply_wire_projection,
)
from astrbot_host.settings import (
    HostControlError,
    HostSettings,
    parse_runtime_compaction_settings,
)
from companion_v2.conversation.history_compaction import (
    COMPACTION_MATERIAL_NOTICE,
    COMPACTION_SUMMARY_HEADER,
    CompactionConfig,
    CompactionOutputContractError,
    GroupTopicCardCache,
    RollingContextSummary,
    build_warm_compaction_instruction,
    choose_step_batch_split,
    encode_message_for_compaction,
    history_prefix_digest,
    parse_companion_summary_json,
    strip_compaction_noise,
    validate_tool_span_integrity,
)
from companion_v2.conversation.history_legality import tool_call_pairing_is_legal
from tests.test_main_no_reply import ENTRY


REPO_ROOT = Path(__file__).resolve().parents[1]


class _DummyTool(FunctionTool):
    def __init__(self, name: str):
        super().__init__(
            name=name,
            description=f"tool {name}",
            parameters={"type": "object", "properties": {}, "additionalProperties": False},
        )

    async def call(self, context, **kwargs):
        return "{}"


class _FakeEvent:
    def __init__(self, umo: str = "qq:FriendMessage:u-warm", *, is_group: bool = False):
        self.unified_msg_origin = umo
        self._extra: dict = {}
        if is_group:
            self._extra[CORE_REPLY_CONTEXT_EXTRA] = {
                "prepared": {
                    "channel": "group",
                    "event_ref": f"ev-{umo}",
                    "context": NS(key=f"ctx-{umo}", scope=NS(key=f"scope-{umo}")),
                }
            }

    def get_extra(self, key, default=None):
        return self._extra.get(key, default)

    def set_extra(self, key, value):
        self._extra[key] = value


class _RecordingHistoryWriter:
    def __init__(self, initial_history: list[dict]):
        self.closed = False
        self.current = copy.deepcopy(initial_history)
        self.events: list[tuple[str, str]] = []

    def stage_history(self, history: list[dict], *, origin: str = "unknown") -> None:
        normalized = copy.deepcopy(history)
        if normalized == self.current:
            return
        if len(normalized) >= len(self.current) and normalized[: len(self.current)] == self.current:
            self.events.append(("context.appended", origin))
        else:
            self.events.append(("context.rebased", origin))
        self.current = normalized


def _token_usage(*, input_tokens, cached, output_tokens):
    factory = getattr(TokenUsage, "from_report", None)
    if callable(factory):
        return factory(input_tokens=input_tokens, cached=cached, output_tokens=output_tokens)
    return TokenUsage(input_other=input_tokens - cached, input_cached=cached, output=output_tokens)


class _MockWarmProvider:
    def __init__(
        self,
        *,
        provider_id: str = "main-prov",
        model: str = "gemini-2.5-pro",
        max_context_tokens: int = 1_000_000,
        responses: list[Any] | None = None,
        delay_seconds: float = 0.0,
    ):
        self.provider_config = {
            "id": provider_id,
            "max_context_tokens": max_context_tokens,
        }
        self.model_name = model
        self._responses = list(responses or [])
        self._delay_seconds = delay_seconds
        self.calls: list[dict[str, Any]] = []

    def get_model(self) -> str:
        return self.model_name

    async def text_chat(
        self,
        prompt=None,
        session_id=None,
        contexts=None,
        system_prompt=None,
        func_tool=None,
        model=None,
        tool_choice="auto",
        request_max_retries=None,
        **kwargs,
    ) -> LLMResponse:
        self.calls.append({
            "session_id": session_id,
            "contexts": copy.deepcopy(contexts),
            "system_prompt": system_prompt,
            "func_tool": func_tool,
            "model": model,
            "tool_choice": tool_choice,
            "request_max_retries": request_max_retries,
            "kwargs": dict(kwargs),
        })
        if self._delay_seconds > 0:
            await asyncio.sleep(self._delay_seconds)
        if not self._responses:
            return LLMResponse(
                role="assistant",
                completion_text=_valid_summary_json(),
                usage=_token_usage(input_tokens=10000, cached=9600, output_tokens=220),
            )
        nxt = self._responses.pop(0)
        if isinstance(nxt, BaseException):
            raise nxt
        if callable(nxt):
            return nxt(self.calls[-1])
        return nxt


class _FakeWarmRunner:
    def __init__(
        self,
        event,
        req,
        messages: list[Message],
        *,
        provider: _MockWarmProvider,
        host_context: Any = None,
        reply_text: str = "好的，我记下来啦。",
        reply_input_tokens: int = 0,
        max_context_tokens: int | None = None,
    ):
        self.req = req
        self.provider = provider
        self.streaming = False
        self.context = host_context
        self.reply_text = reply_text
        self.reply_input_tokens = reply_input_tokens
        if max_context_tokens is not None:
            self.request_context_manager_config = NS(max_context_tokens=max_context_tokens)
        self.run_context = NS(
            messages=messages,
            context=NS(
                event=event,
                context=host_context,
                _output_turn=NS(session=NS(_runner=self)),
            ),
        )
        self.wire_snapshots: list[list[Message]] = []

    async def _recorded_responses(self, payload, *, contexts, streaming):
        self.wire_snapshots.append(list(contexts))
        usage = (
            _token_usage(input_tokens=self.reply_input_tokens, cached=0, output_tokens=64)
            if self.reply_input_tokens > 0
            else None
        )
        yield LLMResponse(role="assistant", completion_text=self.reply_text, usage=usage)


def _valid_summary_json(**overrides: Any) -> str:
    payload = {
        "mood_vibe": ["轻松带点撒娇，聊到周末出游时氛围明显轻快起来"],
        "topics": ["周末露营行程", "手冲咖啡豆选购"],
        "background": [
            "用户（事实）：周六上午计划和朋友去城郊营地",
            "小王（玩笑）：调侃说要带全自动咖啡机上山，并非认真计划",
        ],
        "progress": ["已选定浅烘耶加雪菲豆子，工具查天气确认周六晴天"],
        "pending": ["用户待确认最终出发时间"],
        "agreements": ["用户提出之后聊露营清单时直接按轻量装备推荐"],
    }
    payload.update(overrides)
    return json.dumps(payload, ensure_ascii=False)


def _make_plugin(config: dict):
    plugin = ENTRY.PrivateCompanionV2StagingPlugin.__new__(ENTRY.PrivateCompanionV2StagingPlugin)
    plugin.config = config
    return plugin


def _build_conversation(turns: int, *, system_text: str = "稳定角色系统提示词") -> list[Message]:
    msgs: list[Message] = [Message(role="system", content=system_text)]
    for i in range(turns):
        msgs.append(Message(role="user", content=f"第 {i} 轮用户消息：聊聊周末安排和咖啡豆 {i}"))
        msgs.append(Message(role="assistant", content=f"第 {i} 轮陪伴回复：记住了第 {i} 个细节呢"))
    return msgs


class WarmCompactionConfigAndTriggerTests(unittest.TestCase):
    def test_schema_keys_defaults_and_independent_private_group_truth_table(self):
        schema = json.loads((REPO_ROOT / "_conf_schema.json").read_text(encoding="utf-8-sig"))
        rt = schema["runtime"]["items"]

        expected_defaults = {
            "kv_history_compaction_enabled": False,
            "kv_history_compaction_private_enabled": False,
            "kv_history_compaction_group_enabled": False,
            "kv_history_compaction_mode": "warm_llm",
            "kv_history_compaction_trigger_ratio": 0.75,
            "kv_history_compaction_private_max_messages": 0,
            "kv_history_compaction_private_max_chars": 0,
            "kv_history_compaction_group_max_messages": 0,
            "kv_history_compaction_group_max_chars": 0,
            "kv_history_compaction_provider_id": "",
            "kv_history_compaction_timeout_seconds": 45.0,
            "kv_history_compaction_max_messages": 40,
            "kv_history_compaction_max_chars": 24000,
            "kv_history_compaction_step_ratio": 0.2,
        }
        for key, default in expected_defaults.items():
            self.assertIn(key, rt, f"missing schema key {key}")
            self.assertEqual(rt[key]["default"], default, f"wrong default for {key}")
        self.assertIn("模型上下文上限", rt["kv_history_compaction_trigger_ratio"]["hint"])

        # Default config keeps everything strictly off.
        off = HostSettings.parse({}).compaction
        self.assertFalse(off.any_enabled)
        self.assertFalse(off.history.is_enabled_for_scope(is_group=False))
        self.assertFalse(off.history.is_enabled_for_scope(is_group=True))

        # Independent group-only toggle leaves private 100% off!
        grp_only = HostSettings.parse({
            "runtime": {"kv_history_compaction_group_enabled": True}
        }).compaction
        self.assertTrue(grp_only.any_enabled)
        self.assertFalse(grp_only.history.is_enabled_for_scope(is_group=False))
        self.assertTrue(grp_only.history.is_enabled_for_scope(is_group=True))

        # Independent private-only toggle leaves group 100% off!
        prv_only = HostSettings.parse({
            "runtime": {"kv_history_compaction_private_enabled": True}
        }).compaction
        self.assertTrue(prv_only.any_enabled)
        self.assertTrue(prv_only.history.is_enabled_for_scope(is_group=False))
        self.assertFalse(prv_only.history.is_enabled_for_scope(is_group=True))

        # Legacy master switch alone enables both scopes for 100% backward compat.
        legacy_both = HostSettings.parse({
            "runtime": {"kv_history_compaction_enabled": True}
        }).compaction
        self.assertTrue(legacy_both.history.is_enabled_for_scope(is_group=False))
        self.assertTrue(legacy_both.history.is_enabled_for_scope(is_group=True))

        # Master + group_enabled=True + private_enabled=False -> strictly group-only!
        master_grp = HostSettings.parse({
            "runtime": {
                "kv_history_compaction_enabled": True,
                "kv_history_compaction_private_enabled": False,
                "kv_history_compaction_group_enabled": True,
            }
        }).compaction
        self.assertFalse(master_grp.history.is_enabled_for_scope(is_group=False))
        self.assertTrue(master_grp.history.is_enabled_for_scope(is_group=True))

        # Strict validation rejects bad values; non-strict fails closed safely.
        for bad in (
            {"kv_history_compaction_mode": "invalid_mode"},
            {"kv_history_compaction_trigger_ratio": 0.1},
            {"kv_history_compaction_trigger_ratio": 0.99},
            {"kv_history_compaction_private_max_messages": -1},
            {"kv_history_compaction_timeout_seconds": 1.0},
            {"kv_history_compaction_group_enabled": "yes"},
        ):
            with self.assertRaises(HostControlError):
                HostSettings.parse({"runtime": bad})
            safe = parse_runtime_compaction_settings({"runtime": bad}, strict=False)
            self.assertEqual(safe.history.mode, "warm_llm")
            self.assertAlmostEqual(safe.history.trigger_ratio, 0.75)

    def test_auto_follows_real_model_context_window_without_artificial_throttling(self):
        # 1M model: 200K tokens & 80 messages must NOT prematurely compact when manual caps = 0!
        cfg = CompactionConfig(private_enabled=True, group_enabled=True, trigger_ratio=0.75)
        long_msgs = [{"role": "user" if i % 2 == 0 else "assistant", "content": f"消息 {i}"} for i in range(80)]

        ok_200k, reason_200k, _ = evaluate_warm_compaction_trigger(
            long_msgs,
            config=cfg,
            is_group=False,
            effective_context_tokens=200_000,
            max_context_tokens=1_000_000,
        )
        self.assertFalse(ok_200k)
        self.assertEqual(reason_200k, "below_threshold")

        # At 750K tokens on a 1M model -> triggers cleanly!
        ok_750k, reason_750k, _ = evaluate_warm_compaction_trigger(
            long_msgs,
            config=cfg,
            is_group=False,
            effective_context_tokens=750_000,
            max_context_tokens=1_000_000,
        )
        self.assertTrue(ok_750k)
        self.assertEqual(reason_750k, "model_context_ratio")

        # 128K model triggers around 96K tokens.
        ok_96k, reason_96k, _ = evaluate_warm_compaction_trigger(
            long_msgs,
            config=cfg,
            is_group=False,
            effective_context_tokens=96_000,
            max_context_tokens=128_000,
        )
        self.assertTrue(ok_96k)
        self.assertEqual(reason_96k, "model_context_ratio")

        # Optional manual group cap (60) triggers group while private (0) stays on 1M auto limit!
        split_cfg = CompactionConfig(
            private_enabled=True,
            group_enabled=True,
            trigger_ratio=0.75,
            private_max_messages=0,
            group_max_messages=60,
        )
        grp_ok, grp_reason, _ = evaluate_warm_compaction_trigger(
            long_msgs,
            config=split_cfg,
            is_group=True,
            effective_context_tokens=20_000,
            max_context_tokens=1_000_000,
        )
        self.assertTrue(grp_ok)
        self.assertEqual(grp_reason, "manual_max_messages")

        prv_ok, _, _ = evaluate_warm_compaction_trigger(
            long_msgs,
            config=split_cfg,
            is_group=False,
            effective_context_tokens=20_000,
            max_context_tokens=1_000_000,
        )
        self.assertFalse(prv_ok)

        # Model context window resolver respects priority: runner -> provider -> fallback.
        prov_200k = _MockWarmProvider(max_context_tokens=200_000)
        runner_1m = NS(request_context_manager_config=NS(max_context_tokens=1_048_576))
        self.assertEqual(resolve_model_max_context_tokens(runner=runner_1m, provider=prov_200k), 1_048_576)
        self.assertEqual(resolve_model_max_context_tokens(provider=prov_200k), 200_000)
        self.assertEqual(resolve_model_max_context_tokens(provider=NS(provider_config={})), 128_000)

    def test_six_dimension_summary_noise_stripping_and_backward_compat(self):
        # 6-dimension JSON parses strictly, deduplicates, and renders cleanly with mood_vibe.
        summary = parse_companion_summary_json(
            "```json\n" + _valid_summary_json() + "\n```",
            prev_count=10,
            evicted_count=14,
            prev_version=1,
        )
        self.assertEqual(summary.version, 2)
        self.assertEqual(summary.compacted_message_count, 24)
        self.assertEqual(summary.mood_vibe, ("轻松带点撒娇，聊到周末出游时氛围明显轻快起来",))
        self.assertEqual(len(summary.background_items), 2)
        self.assertIn("小王（玩笑）", summary.background)
        rendered = summary.render_text(max_chars=2400)
        self.assertTrue(rendered.startswith(COMPACTION_SUMMARY_HEADER))
        self.assertIn(COMPACTION_MATERIAL_NOTICE, rendered)
        self.assertIn("氛围与情绪：\n- 轻松带点撒娇", rendered)
        self.assertIn("人物与背景：\n- 用户（事实）", rendered)
        self.assertIn("未完事项：\n- 用户待确认最终出发时间", rendered)
        self.assertIn("既有约定：\n- 用户提出之后聊露营清单时直接按轻量装备推荐", rendered)

        # Round-trip & legacy string-background dict compatibility!
        legacy = RollingContextSummary.from_dict({
            "topics": ["老话题"],
            "background": "旧版纯字符串背景",
            "progress": ["完成"],
        })
        self.assertEqual(legacy.background, "旧版纯字符串背景")
        self.assertEqual(legacy.mood_vibe, ())
        self.assertIn("前文背景：旧版纯字符串背景", legacy.render_text())
        roundtrip = RollingContextSummary.from_dict(summary.to_dict())
        self.assertEqual(roundtrip.mood_vibe, summary.mood_vibe)
        self.assertEqual(roundtrip.background_items, summary.background_items)

        # Noise stripping strips <think>, <pc_instr>, injected memory/context blocks; keeps dialogue!
        noisy = (
            "<think>SECRET_THOUGHT</think>"
            "<companion_memory>INJECTED_LONG_TERM_MEM</companion_memory>"
            "<pc_instr>语气轻快</pc_instr>"
            "明天下午三点咖啡店见呀"
        )
        cleaned = strip_compaction_noise(noisy)
        self.assertEqual(cleaned, "明天下午三点咖啡店见呀")
        self.assertNotIn("SECRET_THOUGHT", cleaned)
        self.assertNotIn("INJECTED_LONG_TERM_MEM", cleaned)
        self.assertNotIn("语气轻快", cleaned)

        # Material encoder encodes tool calls/results structurally and drops system/thinking noise.
        self.assertEqual(encode_message_for_compaction({"role": "system", "content": "PERSONA"}), "")
        tc_line = encode_message_for_compaction({
            "role": "assistant",
            "content": [{"type": "think", "think": "INTERNAL"}, {"type": "text", "text": "我帮你查下天气"}],
            "tool_calls": [{"id": "c1", "function": {"name": "weather", "arguments": '{"city":"Tokyo"}'}}],
        })
        self.assertNotIn("INTERNAL", tc_line)
        self.assertIn('"kind": "tool_call"', tc_line)
        self.assertIn('"tool": "weather"', tc_line)
        tr_line = encode_message_for_compaction({
            "role": "tool",
            "tool_call_id": "c1",
            "name": "weather",
            "content": '{"ok": false, "error": "timeout"}',
        })
        self.assertIn('"ok": false', tr_line)

        # Contract validator rejects empty, non-JSON, non-object, and all-empty summaries.
        for bad_raw, expected_code in (
            ("", "empty_response"),
            ("not json at all", "invalid_json"),
            ("[1, 2, 3]", "non_object_json"),
            ('{"other": ["x"]}', "missing_summary_fields"),
            ('{"mood_vibe":[],"topics":[],"background":[],"progress":[],"pending":[],"agreements":[]}', "empty_summary"),
            ('{"topics": [123]}', "invalid_field_type"),
        ):
            with self.assertRaises(CompactionOutputContractError) as ctx:
                parse_companion_summary_json(bad_raw)
            self.assertEqual(ctx.exception.code, expected_code)

        # Group instruction includes speaker attribution rule while private stays lean.
        self.assertIn("群聊归属", build_warm_compaction_instruction(is_group=True))
        self.assertNotIn("群聊归属", build_warm_compaction_instruction(is_group=False))

    def test_token_pressure_relaxes_five_message_floor_while_preserving_atomic_tool_spans(self):
        # Only 2 complete turns (Turn 0 has a big multi-tool chain + _turn_continuation image;
        # Turn 1 is a single user+assistant turn = 2 messages < min_recent_messages=5).
        messages = [
            {"role": "user", "content": "查两个大接口"},
            {
                "role": "assistant",
                "content": "",
                "tool_calls": [
                    {"id": "c1", "type": "function", "function": {"name": "s1", "arguments": "{}"}},
                    {"id": "c2", "type": "function", "function": {"name": "s2", "arguments": "{}"}},
                ],
            },
            {"role": "tool", "tool_call_id": "c1", "content": "A" * 5000},
            {"role": "tool", "tool_call_id": "c2", "content": "B" * 5000},
            {"role": "user", "_turn_continuation": True, "content": "tool image"},
            {"role": "assistant", "content": "查完了"},
            {"role": "user", "content": "最新问题"},
            {"role": "assistant", "content": "最新回答"},
        ]
        # Default strict min_recent_messages=5 cannot split without cutting Turn 0.
        self.assertEqual(choose_step_batch_split(messages, target_retain_ratio=0.20, min_recent_messages=5), 0)
        # Under token pressure, allow_relax_min_recent=True splits cleanly at index 6!
        split_idx = choose_step_batch_split(
            messages,
            target_retain_ratio=0.20,
            min_recent_messages=5,
            allow_relax_min_recent=True,
        )
        self.assertEqual(split_idx, 6)
        self.assertTrue(validate_tool_span_integrity(messages[split_idx:]))
        self.assertEqual(messages[split_idx]["content"], "最新问题")


class WarmPrefixAsyncEndToEndTests(unittest.IsolatedAsyncioTestCase):
    async def test_warm_prefix_non_blocking_double_buffer_swap_and_byte_locked_tool_loops(self):
        """Full production hook E2E: Turn N triggers non-blocking warm compaction -> Turn N+1 swaps atomically."""
        provider = _MockWarmProvider(
            provider_id="main-1m",
            model="gemini-2.5-pro",
            max_context_tokens=1_000_000,
            delay_seconds=0.18,  # Simulate real async LLM latency!
            responses=[
                LLMResponse(
                    role="assistant",
                    completion_text=_valid_summary_json(),
                    usage=_token_usage(input_tokens=760_000, cached=740_000, output_tokens=260),
                )
            ],
        )
        plugin = _make_plugin({
            "runtime": {
                "kv_history_compaction_private_enabled": True,
                "kv_history_compaction_mode": "warm_llm",
                "kv_history_compaction_trigger_ratio": 0.75,
                "kv_history_compaction_step_ratio": 0.25,
            }
        })
        runtime = plugin._wire_compaction_runtime()
        tool_set = ToolSet(tools=[_DummyTool("weather"), _DummyTool("web_fetch")])

        # Build 8 completed turns + Turn 9 active prompt.
        persisted = _build_conversation(8, system_text="和纱稳定系统人设_WARM_PREFIX")
        turn9_msgs = [*persisted, Message(role="user", content="第 9 轮：帮我总结下这周心情")]
        initial_contexts = dump_messages(turn9_msgs[1:], include_temporary=True)
        ev9 = _FakeEvent("qq:FriendMessage:u-e2e-warm")
        mark_managed_turn(ev9, channel="private", event_ref="ev-warm-9")
        req9 = ProviderRequest(
            prompt="第 9 轮：帮我总结下这周心情",
            contexts=copy.deepcopy(initial_contexts),
            conversation=NS(cid="cid-warm-e2e"),
            func_tool=tool_set,
        )
        writer = _RecordingHistoryWriter(initial_contexts)
        observer = ConversationHistoryObserver(writer, request=req9)
        observer("unknown")

        await plugin.repair_companion_core_request_history(ev9, req9)
        runner9 = _FakeWarmRunner(
            ev9,
            req9,
            turn9_msgs,
            provider=provider,
            reply_text="这周整体都很开心呀！",
            reply_input_tokens=760_000,  # Crosses 75% of 1M model!
            max_context_tokens=1_000_000,
        )
        observer.runtime_context = runner9.run_context
        before_turn9 = copy.deepcopy(turn9_msgs)
        await plugin.repair_companion_core_runner_history(ev9, runner9.run_context)

        # Measure live chat reply latency: MUST NOT block on the 180ms compaction call!
        provider._accepts_prompt_cache_persona_id = True
        t0 = time.monotonic()
        replies9 = [
            resp
            async for resp in runner9._recorded_responses(
                {
                    "func_tool": req9.func_tool,
                    "model": "gemini-2.5-pro",
                    "session_id": "sess-warm-9",
                    "conversation_id": "cid-warm-e2e",
                    "persona_id": "persona-kazusa",
                },
                contexts=runner9.run_context.messages,
                streaming=False,
            )
        ]
        live_elapsed = time.monotonic() - t0
        self.assertEqual(len(replies9), 1)
        self.assertLess(live_elapsed, 0.12, f"Live reply stalled on background compaction: {live_elapsed:.3f}s")
        self.assertTrue(ev9.get_extra(CORE_WIRE_PROJECTION_EXTRA)["last_stats"].warm_compaction_scheduled)
        restore_core_reply_wire_projection(ev9, runner9.run_context)
        observer("plugin")

        # Turn 9 outbound wire was NOT stalled or prematurely rewritten; DB history 100% untouched!
        self.assertEqual(len(runner9.wire_snapshots[0]), len(before_turn9))
        self.assertEqual([e for e in writer.events if e[0] == "context.rebased"], [])
        self.assertEqual(runner9.run_context.messages, before_turn9)

        # Wait for the background warm compaction task to complete.
        session_key = "qq:FriendMessage:u-e2e-warm::cid:cid-warm-e2e"
        waited = await runtime.await_warm_compaction(session_key, timeout=5.0)
        self.assertTrue(waited)
        self.assertEqual(len(provider.calls), 1)

        # Verify true KV-cache warm-prefix piggyback properties on the compaction LLM call!
        call = provider.calls[0]
        self.assertEqual(call["tool_choice"], "none")
        self.assertIs(call["func_tool"], req9.func_tool)
        self.assertEqual(call["model"], "gemini-2.5-pro")
        # Sticky KV-cache routing identifiers forwarded cleanly on warm-prefix reuse!
        self.assertEqual(call["session_id"], "sess-warm-9")
        self.assertEqual(call["kwargs"].get("conversation_id"), "cid-warm-e2e")
        self.assertEqual(call["kwargs"].get("persona_id"), "persona-kazusa")
        # Leading system + history prefix bytes match Turn 9's exact outbound wire!
        turn9_wire_dicts = [_to_compaction_dict(m) for m in runner9.wire_snapshots[0]]
        self.assertEqual(
            history_prefix_digest(call["contexts"], up_to=len(turn9_wire_dicts)),
            history_prefix_digest(turn9_wire_dicts),
        )
        # Assistant reply appended cleanly + trailing user compaction instruction with retention anchor!
        self.assertEqual(call["contexts"][-2]["role"], "assistant")
        self.assertEqual(call["contexts"][-2]["content"], "这周整体都很开心呀！")
        self.assertEqual(call["contexts"][-1]["role"], "user")
        self.assertIn("mood_vibe", call["contexts"][-1]["content"])
        self.assertIn("【收拢边界提示】", call["contexts"][-1]["content"])
        # Consumed warm snapshot is released immediately after commit for low RAM footprint!
        self.assertIsNone(runtime.get_warm_snapshot(session_key))

        # Turn 10 arrives: persisted history now includes Turn 9 (100% lossless in DB!).
        persisted_t10 = [
            *persisted,
            Message(role="user", content="第 9 轮：帮我总结下这周心情"),
            Message(role="assistant", content="这周整体都很开心呀！"),
            Message(role="user", content="第 10 轮：那周六装备怎么带？"),
        ]
        ev10 = _FakeEvent("qq:FriendMessage:u-e2e-warm")
        mark_managed_turn(ev10, channel="private", event_ref="ev-warm-10")
        req10 = ProviderRequest(
            prompt="第 10 轮：那周六装备怎么带？",
            contexts=dump_messages(persisted_t10[1:], include_temporary=True),
            conversation=NS(cid="cid-warm-e2e"),
            func_tool=tool_set,
        )
        await plugin.repair_companion_core_request_history(ev10, req10)
        runner10 = _FakeWarmRunner(
            ev10,
            req10,
            persisted_t10,
            provider=provider,
            reply_text="按轻量装备走就好！",
            reply_input_tokens=200_000,
            max_context_tokens=1_000_000,
        )
        await plugin.repair_companion_core_runner_history(ev10, runner10.run_context)

        # Turn 10 Round 1 atomically swaps in the 6-dimension warm summary!
        async for _ in runner10._recorded_responses(
            {"func_tool": req10.func_tool, "model": "gemini-2.5-pro"},
            contexts=runner10.run_context.messages,
            streaming=False,
        ):
            pass
        wire10_r1 = runner10.wire_snapshots[-1]
        stats10_r1 = ev10.get_extra(CORE_WIRE_PROJECTION_EXTRA)["last_stats"]
        self.assertTrue(stats10_r1.warm_summary_promoted)
        self.assertTrue(stats10_r1.history_summary_active)
        self.assertEqual(wire10_r1[0].role, "system")
        self.assertEqual(wire10_r1[0].content, "和纱稳定系统人设_WARM_PREFIX")
        self.assertEqual(wire10_r1[1].role, "user")
        self.assertIn("氛围与情绪：\n- 轻松带点撒娇", wire10_r1[1].content)
        self.assertIn("人物与背景：\n- 用户（事实）", wire10_r1[1].content)
        self.assertTrue(getattr(wire10_r1[1], "_no_save", False))
        # Retained tail starts on a real user turn and keeps Turn 9 verbatim!
        self.assertEqual(wire10_r1[2].role, "user")
        self.assertEqual(wire10_r1[-2].content, "这周整体都很开心呀！")
        self.assertEqual(wire10_r1[-1].content, "第 10 轮：那周六装备怎么带？")
        self.assertTrue(tool_call_pairing_is_legal(wire10_r1))

        # Turn 10 Round 2 (in-turn tool call): prefix MUST stay 100% byte-locked!
        tc10 = ToolCall(id="call_t10", function=ToolCall.FunctionBody(name="weather", arguments="{}"))
        runner10.run_context.messages.append(Message(role="assistant", content=None, tool_calls=[tc10]))
        runner10.run_context.messages.append(Message(role="tool", tool_call_id="call_t10", content='{"ok": true}'))
        async for _ in runner10._recorded_responses(
            {"func_tool": req10.func_tool, "model": "gemini-2.5-pro"},
            contexts=runner10.run_context.messages,
            streaming=False,
        ):
            pass
        wire10_r2 = runner10.wire_snapshots[-1]
        self.assertEqual(
            history_prefix_digest([_to_compaction_dict(m) for m in wire10_r2], up_to=len(wire10_r1)),
            history_prefix_digest([_to_compaction_dict(m) for m in wire10_r1]),
        )
        restore_core_reply_wire_projection(ev10, runner10.run_context)

        # Verify telemetry snapshot for 陪伴小屋 diagnostics!
        telem = runtime.warm_compaction_telemetry()
        self.assertEqual(telem["scheduled_count"], 1)
        self.assertEqual(telem["completed_count"], 1)
        self.assertEqual(telem["applied_count"], 1)
        self.assertEqual(telem["retry_count"], 0)
        self.assertEqual(telem["fallback_count"], 0)
        self.assertEqual(telem["total_prompt_tokens"], 760_000)
        self.assertEqual(telem["total_cached_input_tokens"], 740_000)
        self.assertAlmostEqual(telem["avg_cache_hit_rate"], round(740_000 / 760_000, 4), places=4)
        self.assertGreater(telem["last_latency_ms"], 0.0)

    async def test_off_loop_threadpool_serialization_never_blocks_event_loop(self):
        main_thread_id = threading.get_ident()
        observed_threads: list[int] = []

        import astrbot_host.core_reply_warm_compaction as warm_mod

        orig_builder = warm_mod._build_compaction_call_sync

        def spy_builder(**kwargs):
            observed_threads.append(threading.get_ident())
            return orig_builder(**kwargs)

        warm_mod._build_compaction_call_sync = spy_builder
        try:
            provider = _MockWarmProvider()
            coord = WarmCompactionCoordinator()
            snap = WarmPrefixSnapshot(
                session_key="s-thread",
                is_group=False,
                group_key="",
                wire_messages=(
                    {"role": "system", "content": "sys"},
                    {"role": "user", "content": "u0"},
                    {"role": "assistant", "content": "a0"},
                ),
                system_prompt="sys",
                func_tool=None,
                model="gemini-2.5-pro",
                provider=provider,
                host_context=None,
                assistant_reply_text="a1",
                prompt_tokens=1000,
                max_context_tokens=128_000,
                captured_at=time.monotonic(),
            )
            scheduled = coord.schedule_compaction(
                snapshot=snap,
                config=CompactionConfig(enabled=True),
                config_signature=("sig",),
                previous_summary=None,
                evicted_canonical=[{"role": "user", "content": "u0"}, {"role": "assistant", "content": "a0"}],
                retained_canonical=[{"role": "user", "content": "u1"}, {"role": "assistant", "content": "a1"}],
                new_compacted_through=2,
                new_compacted_prefix_hash=history_prefix_digest([
                    {"role": "user", "content": "u0"},
                    {"role": "assistant", "content": "a0"},
                ]),
                trigger_reason="model_context_ratio",
            )
            self.assertTrue(scheduled)
            await coord.wait_for_session("s-thread", timeout=5.0)
            self.assertEqual(len(observed_threads), 1)
            self.assertNotEqual(observed_threads[0], main_thread_id)
        finally:
            warm_mod._build_compaction_call_sync = orig_builder

    async def test_contract_only_single_retry_tool_rejection_timeout_and_fallback(self):
        # 1. Forbidden tool call on attempt 1 -> rejected + 1 clean retry (NO tool replay!) -> succeeds!
        prov_tool = _MockWarmProvider(responses=[
            LLMResponse(
                role="assistant",
                completion_text="我调用工具查一下",
                tools_call_name=["web_fetch"],
                tools_call_ids=["bad_call_1"],
                tools_call_args=[{"q": "x"}],
            ),
            LLMResponse(
                role="assistant",
                completion_text=_valid_summary_json(),
                usage=_token_usage(input_tokens=5000, cached=4800, output_tokens=180),
            ),
        ])
        coord = WarmCompactionCoordinator()
        evicted = [{"role": "user", "content": "u0"}, {"role": "assistant", "content": "a0"}]
        retained = [{"role": "user", "content": "u1"}, {"role": "assistant", "content": "a1"}]
        snap = WarmPrefixSnapshot(
            session_key="s-retry",
            is_group=False,
            group_key="",
            wire_messages=({"role": "system", "content": "sys"}, *evicted, {"role": "user", "content": "u1"}),
            system_prompt="sys",
            func_tool=ToolSet(tools=[_DummyTool("web_fetch")]),
            model="m1",
            provider=prov_tool,
            host_context=None,
            assistant_reply_text="a1",
            prompt_tokens=5000,
            max_context_tokens=128_000,
            captured_at=time.monotonic(),
        )
        coord.schedule_compaction(
            snapshot=snap,
            config=CompactionConfig(enabled=True),
            config_signature=("sig",),
            previous_summary=None,
            evicted_canonical=evicted,
            retained_canonical=retained,
            new_compacted_through=2,
            new_compacted_prefix_hash=history_prefix_digest(evicted),
            trigger_reason="model_context_ratio",
        )
        await coord.wait_for_session("s-retry", timeout=5.0)
        self.assertEqual(len(prov_tool.calls), 2)
        # Retry call must NOT replay the forbidden assistant tool call!
        retry_contexts = prov_tool.calls[1]["contexts"]
        self.assertFalse(any(m.get("tool_calls") for m in retry_contexts))
        self.assertEqual(retry_contexts[-1]["role"], "user")
        self.assertIn("禁止调用任何工具", retry_contexts[-1]["content"])
        pending = coord.peek_pending_commit("s-retry")
        self.assertIsNotNone(pending)
        self.assertEqual(pending.source_mode, "warm_llm")
        telem = coord.telemetry_snapshot()
        self.assertEqual(telem["retry_count"], 1)
        self.assertEqual(telem["tool_call_rejected_count"], 1)

        # 2. Timeout MUST NOT trigger JSON contract retry and keeps history untouched on first failure!
        prov_timeout = _MockWarmProvider(responses=[asyncio.TimeoutError()])
        coord_t = WarmCompactionCoordinator()
        snap_t = WarmPrefixSnapshot(
            session_key="s-timeout",
            is_group=False,
            group_key="",
            wire_messages=tuple(evicted),
            system_prompt=None,
            func_tool=None,
            model="m1",
            provider=prov_timeout,
            host_context=None,
            assistant_reply_text="a1",
            prompt_tokens=5000,
            max_context_tokens=128_000,
            captured_at=time.monotonic(),
        )
        coord_t.schedule_compaction(
            snapshot=snap_t,
            config=CompactionConfig(enabled=True),
            config_signature=("sig",),
            previous_summary=None,
            evicted_canonical=evicted,
            retained_canonical=retained,
            new_compacted_through=2,
            new_compacted_prefix_hash=history_prefix_digest(evicted),
            trigger_reason="model_context_ratio",
            critical_pressure=False,
        )
        await coord_t.wait_for_session("s-timeout", timeout=5.0)
        self.assertEqual(len(prov_timeout.calls), 1)  # Strictly NO contract retry on timeout!
        self.assertIsNone(coord_t.peek_pending_commit("s-timeout"))  # Keeps current conversation intact!
        self.assertEqual(coord_t.telemetry_snapshot()["timeout_count"], 1)
        self.assertEqual(coord_t.telemetry_snapshot()["retry_count"], 0)

        # 3. Under critical pressure (>=90% context), failure gracefully falls back to deterministic extractive!
        prov_fail = _MockWarmProvider(responses=[
            LLMResponse(role="assistant", completion_text="not json"),
            LLMResponse(role="assistant", completion_text="still not json"),
        ])
        coord_f = WarmCompactionCoordinator()
        snap_f = WarmPrefixSnapshot(
            session_key="s-fallback",
            is_group=False,
            group_key="",
            wire_messages=tuple(evicted),
            system_prompt=None,
            func_tool=None,
            model="m1",
            provider=prov_fail,
            host_context=None,
            assistant_reply_text="a1",
            prompt_tokens=120_000,
            max_context_tokens=128_000,
            captured_at=time.monotonic(),
        )
        coord_f.schedule_compaction(
            snapshot=snap_f,
            config=CompactionConfig(enabled=True),
            config_signature=("sig",),
            previous_summary=None,
            evicted_canonical=evicted,
            retained_canonical=retained,
            new_compacted_through=2,
            new_compacted_prefix_hash=history_prefix_digest(evicted),
            trigger_reason="model_context_ratio",
            critical_pressure=True,
        )
        await coord_f.wait_for_session("s-fallback", timeout=5.0)
        self.assertEqual(len(prov_fail.calls), 2)
        fb = coord_f.peek_pending_commit("s-fallback")
        self.assertIsNotNone(fb)
        self.assertEqual(fb.source_mode, "extractive_fallback")
        self.assertIn("对话摘录：\n", fb.summary.render_text())
        self.assertEqual(coord_f.telemetry_snapshot()["fallback_count"], 1)

    async def test_multimodal_media_error_retries_text_only_and_dedup_prevents_duplicate_jobs(self):
        # 1. Media error on first attempt -> strips image blocks and succeeds on text-only retry!
        def media_fail_once(call_info):
            has_img = any(
                isinstance(m.get("content"), list)
                and any(isinstance(p, dict) and p.get("type") == "image_url" for p in m["content"])
                for m in call_info["contexts"]
            )
            if has_img:
                raise RuntimeError("unsupported image url")
            return LLMResponse(role="assistant", completion_text=_valid_summary_json())

        prov_media = _MockWarmProvider(responses=[media_fail_once, media_fail_once])
        coord = WarmCompactionCoordinator()
        evicted = [
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": "看这张照片"},
                    {"type": "image_url", "image_url": {"url": "data:image/png;base64,AAA"}},
                ],
            },
            {"role": "assistant", "content": "真好看！"},
        ]
        retained = [{"role": "user", "content": "下一句"}, {"role": "assistant", "content": "好呀"}]
        snap = WarmPrefixSnapshot(
            session_key="s-media",
            is_group=False,
            group_key="",
            wire_messages=tuple(evicted),
            system_prompt=None,
            func_tool=None,
            model="m1",
            provider=prov_media,
            host_context=None,
            assistant_reply_text="好呀",
            prompt_tokens=5000,
            max_context_tokens=128_000,
            captured_at=time.monotonic(),
        )
        coord.schedule_compaction(
            snapshot=snap,
            config=CompactionConfig(enabled=True),
            config_signature=("sig",),
            previous_summary=None,
            evicted_canonical=evicted,
            retained_canonical=retained,
            new_compacted_through=2,
            new_compacted_prefix_hash=history_prefix_digest(evicted),
            trigger_reason="model_context_ratio",
        )
        await coord.wait_for_session("s-media", timeout=5.0)
        self.assertIsNotNone(coord.peek_pending_commit("s-media"))
        self.assertEqual(coord.telemetry_snapshot()["media_text_only_retry_count"], 1)

        # 2. Per-session dedup: second schedule while in-flight is cleanly skipped!
        prov_slow = _MockWarmProvider(delay_seconds=0.15)
        coord_dup = WarmCompactionCoordinator()
        snap_dup = WarmPrefixSnapshot(
            session_key="s-dup",
            is_group=False,
            group_key="",
            wire_messages=({"role": "user", "content": "u0"}, {"role": "assistant", "content": "a0"}),
            system_prompt=None,
            func_tool=None,
            model="m1",
            provider=prov_slow,
            host_context=None,
            assistant_reply_text="a1",
            prompt_tokens=5000,
            max_context_tokens=128_000,
            captured_at=time.monotonic(),
        )
        h = history_prefix_digest([{"role": "user", "content": "u0"}, {"role": "assistant", "content": "a0"}])
        first = coord_dup.schedule_compaction(
            snapshot=snap_dup,
            config=CompactionConfig(enabled=True),
            config_signature=("sig",),
            previous_summary=None,
            evicted_canonical=[{"role": "user", "content": "u0"}, {"role": "assistant", "content": "a0"}],
            retained_canonical=retained,
            new_compacted_through=2,
            new_compacted_prefix_hash=h,
            trigger_reason="model_context_ratio",
        )
        second = coord_dup.schedule_compaction(
            snapshot=snap_dup,
            config=CompactionConfig(enabled=True),
            config_signature=("sig",),
            previous_summary=None,
            evicted_canonical=[{"role": "user", "content": "u0"}, {"role": "assistant", "content": "a0"}],
            retained_canonical=retained,
            new_compacted_through=2,
            new_compacted_prefix_hash=h,
            trigger_reason="model_context_ratio",
        )
        self.assertTrue(first)
        self.assertFalse(second)
        await coord_dup.wait_for_session("s-dup", timeout=5.0)
        self.assertEqual(len(prov_slow.calls), 1)
        self.assertEqual(coord_dup.telemetry_snapshot()["deduped_count"], 1)

    async def test_stale_reset_auto_discards_pending_commit_and_provider_id_override_works(self):
        # 1. Explicit provider_id override routes to cheap provider WITHOUT heavy main persona/tools!
        main_prov = _MockWarmProvider(provider_id="main-expensive", model="claude-opus-4")
        cheap_prov = _MockWarmProvider(provider_id="cheap-mini", model="gpt-4o-mini")
        host_ctx = NS(get_provider_by_id=lambda pid: cheap_prov if pid == "cheap-mini" else None)

        plugin = _make_plugin({
            "runtime": {
                "kv_history_compaction_group_enabled": True,
                "kv_history_compaction_mode": "warm_llm",
                "kv_history_compaction_group_max_messages": 10,
                "kv_history_compaction_provider_id": "cheap-mini",
                "kv_history_compaction_step_ratio": 0.25,
            }
        })
        shared_cards = GroupTopicCardCache()
        runtime = plugin._wire_compaction_runtime()
        runtime.group_topic_cards = shared_cards

        msgs = _build_conversation(6, system_text="HUGE_MAIN_PERSONA_SHOULD_NOT_GO_TO_CHEAP_MODEL")
        msgs.append(Message(role="user", content="群聊最新一句"))
        ev = _FakeEvent("qq:GroupMessage:g-override", is_group=True)
        mark_managed_turn(ev, channel="group", event_ref="ev-grp-1")
        req = ProviderRequest(
            prompt="群聊最新一句",
            contexts=dump_messages(msgs[1:], include_temporary=True),
            conversation=NS(cid="cid-grp-1"),
            func_tool=ToolSet(tools=[_DummyTool("weather")]),
        )
        await plugin.repair_companion_core_request_history(ev, req)
        runner = _FakeWarmRunner(
            ev,
            req,
            msgs,
            provider=main_prov,
            host_context=host_ctx,
            reply_text="哈哈好主意！",
            reply_input_tokens=5000,
            max_context_tokens=200_000,
        )
        await plugin.repair_companion_core_runner_history(ev, runner.run_context)
        cheap_prov._accepts_prompt_cache_persona_id = True
        async for _ in runner._recorded_responses(
            {
                "func_tool": req.func_tool,
                "session_id": "sess-grp-1",
                "conversation_id": "cid-grp-1",
                "persona_id": "persona-grp-1",
            },
            contexts=runner.run_context.messages,
            streaming=False,
        ):
            pass
        restore_core_reply_wire_projection(ev, runner.run_context)

        skey = "qq:GroupMessage:g-override::cid:cid-grp-1::ctx-qq:GroupMessage:g-override"
        await runtime.await_warm_compaction(skey, timeout=5.0)
        self.assertEqual(len(main_prov.calls), 0)
        self.assertEqual(len(cheap_prov.calls), 1)
        self.assertIsNone(cheap_prov.calls[0]["func_tool"])
        # Override provider does NOT reuse main KV prefix -> omits main sticky cache routing keys!
        self.assertIsNone(cheap_prov.calls[0]["session_id"])
        self.assertNotIn("conversation_id", cheap_prov.calls[0]["kwargs"])
        self.assertNotIn("persona_id", cheap_prov.calls[0]["kwargs"])
        self.assertNotIn("HUGE_MAIN_PERSONA", json.dumps(cheap_prov.calls[0]["contexts"], ensure_ascii=False))

        # 2. Simulate /reset or AstrBot core llm_compress rewriting history before next turn!
        rebased_msgs = [
            Message(role="system", content="HUGE_MAIN_PERSONA_SHOULD_NOT_GO_TO_CHEAP_MODEL"),
            Message(role="user", content="Our previous history conversation summary: host compressed"),
            Message(role="assistant", content="Acknowledged."),
            Message(role="user", content="重置后的全新话题"),
        ]
        ev_reset = _FakeEvent("qq:GroupMessage:g-override", is_group=True)
        mark_managed_turn(ev_reset, channel="group", event_ref="ev-grp-2")
        req_reset = ProviderRequest(
            prompt="重置后的全新话题",
            contexts=dump_messages(rebased_msgs[1:], include_temporary=True),
            conversation=NS(cid="cid-grp-1"),
            func_tool=ToolSet(tools=[_DummyTool("weather")]),
        )
        await plugin.repair_companion_core_request_history(ev_reset, req_reset)
        runner_reset = _FakeWarmRunner(
            ev_reset,
            req_reset,
            rebased_msgs,
            provider=main_prov,
            host_context=host_ctx,
            reply_text="好的新话题！",
            reply_input_tokens=1200,
            max_context_tokens=200_000,
        )
        await plugin.repair_companion_core_runner_history(ev_reset, runner_reset.run_context)
        async for _ in runner_reset._recorded_responses(
            {"func_tool": req_reset.func_tool}, contexts=runner_reset.run_context.messages, streaming=False,
        ):
            pass
        wire_reset = runner_reset.wire_snapshots[-1]
        restore_core_reply_wire_projection(ev_reset, runner_reset.run_context)

        # Stale pending commit MUST be discarded cleanly without injecting stale summary!
        self.assertFalse(any(COMPACTION_SUMMARY_HEADER in str(m.content or "") for m in wire_reset))
        self.assertGreaterEqual(runtime.warm_compaction_telemetry()["stale_discarded_count"], 1)

        # 3. Verify private chat stayed 100% disabled while group_enabled=True, private_enabled=False!
        ev_priv = _FakeEvent("qq:FriendMessage:u-private-untouched", is_group=False)
        mark_managed_turn(ev_priv, channel="private", event_ref="ev-priv-1")
        priv_msgs = _build_conversation(8)
        priv_msgs.append(Message(role="user", content="私聊深聊"))
        req_priv = ProviderRequest(
            prompt="私聊深聊",
            contexts=dump_messages(priv_msgs[1:], include_temporary=True),
            conversation=NS(cid="cid-priv-1"),
            func_tool=ToolSet(tools=[_DummyTool("weather")]),
        )
        await plugin.repair_companion_core_request_history(ev_priv, req_priv)
        runner_priv = _FakeWarmRunner(
            ev_priv,
            req_priv,
            priv_msgs,
            provider=main_prov,
            reply_text="嗯嗯我在听呢",
            reply_input_tokens=190_000,
            max_context_tokens=200_000,
        )
        await plugin.repair_companion_core_runner_history(ev_priv, runner_priv.run_context)
        async for _ in runner_priv._recorded_responses(
            {"func_tool": req_priv.func_tool}, contexts=runner_priv.run_context.messages, streaming=False,
        ):
            pass
        self.assertFalse(ev_priv.get_extra(CORE_WIRE_PROJECTION_EXTRA)["last_stats"].warm_compaction_scheduled)
        restore_core_reply_wire_projection(ev_priv, runner_priv.run_context)
        await runtime.shutdown_warm_compaction()

    async def test_group_warm_compaction_syncs_group_topic_card_on_promotion(self):
        provider = _MockWarmProvider(max_context_tokens=128_000)
        plugin = _make_plugin({
            "runtime": {
                "kv_history_compaction_group_enabled": True,
                "kv_history_compaction_mode": "warm_llm",
                "kv_history_compaction_group_max_messages": 10,
                "kv_history_compaction_step_ratio": 0.25,
            }
        })
        shared_cards = GroupTopicCardCache()
        runtime = plugin._wire_compaction_runtime()
        runtime.group_topic_cards = shared_cards

        msgs1 = _build_conversation(6)
        msgs1.append(Message(role="user", content="周六去露营带什么？"))
        ev1 = _FakeEvent("qq:GroupMessage:g-card", is_group=True)
        mark_managed_turn(ev1, channel="group", event_ref="ev-gc-1")
        req1 = ProviderRequest(
            prompt="周六去露营带什么？",
            contexts=dump_messages(msgs1[1:], include_temporary=True),
            conversation=NS(cid="cid-gc"),
            func_tool=ToolSet(tools=[]),
        )
        await plugin.repair_companion_core_request_history(ev1, req1)
        r1 = _FakeWarmRunner(ev1, req1, msgs1, provider=provider, reply_text="带帐篷和咖啡！")
        await plugin.repair_companion_core_runner_history(ev1, r1.run_context)
        async for _ in r1._recorded_responses({}, contexts=r1.run_context.messages, streaming=False):
            pass
        restore_core_reply_wire_projection(ev1, r1.run_context)

        skey = "qq:GroupMessage:g-card::cid:cid-gc::ctx-qq:GroupMessage:g-card"
        await runtime.await_warm_compaction(skey, timeout=5.0)

        # Turn 2 promotes warm summary AND updates GroupTopicCardCache!
        msgs2 = [*msgs1, Message(role="assistant", content="带帐篷和咖啡！"), Message(role="user", content="那周日呢？")]
        ev2 = _FakeEvent("qq:GroupMessage:g-card", is_group=True)
        mark_managed_turn(ev2, channel="group", event_ref="ev-gc-2")
        req2 = ProviderRequest(
            prompt="那周日呢？",
            contexts=dump_messages(msgs2[1:], include_temporary=True),
            conversation=NS(cid="cid-gc"),
            func_tool=ToolSet(tools=[]),
        )
        await plugin.repair_companion_core_request_history(ev2, req2)
        r2 = _FakeWarmRunner(ev2, req2, msgs2, provider=provider, reply_text="周日睡懒觉~")
        await plugin.repair_companion_core_runner_history(ev2, r2.run_context)
        async for _ in r2._recorded_responses({}, contexts=r2.run_context.messages, streaming=False):
            pass
        restore_core_reply_wire_projection(ev2, r2.run_context)

        card = shared_cards.get("scope-qq:GroupMessage:g-card")
        self.assertIsNotNone(card)
        self.assertGreater(card.message_count, 0)
        await runtime.shutdown_warm_compaction()

    def test_token_estimator_guards_against_severe_provider_underreporting(self):
        big_msgs = [
            {"role": "user", "content": "这是一段很长的中文对话内容" * 400},
            {"role": "assistant", "content": "这是一段很长的中文回复内容" * 400},
        ]
        local_only = estimate_messages_tokens(big_msgs, reported_input_tokens=0)
        self.assertGreater(local_only, 4000)
        # Provider severely underreports (100 tokens vs >4000 local) -> guarded floor kicks in!
        guarded = estimate_messages_tokens(big_msgs, reported_input_tokens=100)
        self.assertEqual(guarded, local_only)
        # Provider reports accurate higher usage -> trusted!
        trusted = estimate_messages_tokens(big_msgs, reported_input_tokens=local_only + 500)
        self.assertEqual(trusted, local_only + 500)

    def test_priority_render_budget_and_embedded_json_fence_parsing(self):
        # Priority trimming drops bulky excerpts first and shrinks verbose bullets so mood_vibe,
        # pending, and agreements NEVER get blindly sliced away at the bottom!
        rich = RollingContextSummary(
            mood_vibe=("温柔带点调皮，氛围轻松",),
            topics=("周末露营", "手冲咖啡"),
            background="；".join([f"背景细节条目{i}" * 6 for i in range(6)]),
            background_items=tuple(f"成员{i}（事实）：详细说明信息" * 4 for i in range(5)),
            progress=tuple(f"进展阶段{i}：" + "详情" * 20 for i in range(5)),
            pending=("确认周六出发时间",),
            agreements=("推荐装备优先轻量化",),
            excerpts=tuple(f"用户：冗余摘录内容第{i}段" * 8 for i in range(10)),
            compacted_message_count=30,
            version=3,
        )
        rendered = rich.render_text(max_chars=520)
        self.assertLessEqual(len(rendered), 520)
        self.assertTrue(rendered.startswith(COMPACTION_SUMMARY_HEADER))
        self.assertIn("氛围与情绪：", rendered)
        self.assertIn("确认周六出发时间", rendered)
        self.assertIn("推荐装备优先轻量化", rendered)

        # Embedded fenced JSON with brief preamble parses cleanly on first attempt without burning a retry.
        embedded = "整理好的摘要如下：\n```json\n" + _valid_summary_json() + "\n```"
        parsed = parse_companion_summary_json(embedded, evicted_count=4)
        self.assertEqual(parsed.mood_vibe, ("轻松带点撒娇，聊到周末出游时氛围明显轻快起来",))

    async def test_generation_fencing_cancels_inflight_on_reset_and_snapshot_ttl_evicts(self):
        fake_now = [1000.0]
        started_event = asyncio.Event()
        release_event = asyncio.Event()

        class _GateProvider(_MockWarmProvider):
            async def text_chat(self, **kwargs):
                started_event.set()
                await release_event.wait()
                return LLMResponse(role="assistant", completion_text=_valid_summary_json())

        coord = WarmCompactionCoordinator(snapshot_ttl_seconds=60.0, clock=lambda: fake_now[0])
        evicted = [{"role": "user", "content": "old u"}, {"role": "assistant", "content": "old a"}]
        retained = [{"role": "user", "content": "new u"}, {"role": "assistant", "content": "new a"}]
        snap = WarmPrefixSnapshot(
            session_key="s-fence",
            is_group=False,
            group_key="",
            wire_messages=tuple(evicted),
            system_prompt=None,
            func_tool=None,
            model="m1",
            provider=_GateProvider(),
            host_context=None,
            assistant_reply_text="new a",
            prompt_tokens=1000,
            max_context_tokens=128_000,
            captured_at=fake_now[0],
        )
        coord.record_snapshot(snap)
        self.assertIsNotNone(coord.get_snapshot("s-fence"))

        # TTL eviction drops expired snapshots cleanly!
        fake_now[0] += 120.0
        self.assertIsNone(coord.get_snapshot("s-fence"))

        # Schedule job, then trigger discard_session (/reset) while job is in-flight!
        fresh_snap = WarmPrefixSnapshot(
            **{**snap.__dict__, "captured_at": fake_now[0]}
        )
        coord.schedule_compaction(
            snapshot=fresh_snap,
            config=CompactionConfig(enabled=True),
            config_signature=("sig",),
            previous_summary=None,
            evicted_canonical=evicted,
            retained_canonical=retained,
            new_compacted_through=2,
            new_compacted_prefix_hash=history_prefix_digest(evicted),
            trigger_reason="model_context_ratio",
        )
        await asyncio.wait_for(started_event.wait(), timeout=2.0)
        coord.discard_session("s-fence", count_stale=True)
        release_event.set()
        await asyncio.sleep(0.05)

        self.assertIsNone(coord.peek_pending_commit("s-fence"))
        self.assertFalse(coord.is_in_flight("s-fence"))
        self.assertGreaterEqual(coord.telemetry_snapshot()["stale_discarded_count"], 1)

    async def test_streaming_chunks_and_trailing_usage_frame_trigger_warm_compaction(self):
        provider = _MockWarmProvider(max_context_tokens=128_000)
        plugin = _make_plugin({
            "runtime": {
                "kv_history_compaction_private_enabled": True,
                "kv_history_compaction_mode": "warm_llm",
                "kv_history_compaction_trigger_ratio": 0.75,
                "kv_history_compaction_step_ratio": 0.25,
            }
        })
        runtime = plugin._wire_compaction_runtime()
        msgs = _build_conversation(6)
        msgs.append(Message(role="user", content="流式回复测试"))
        ev = _FakeEvent("qq:FriendMessage:u-stream")
        mark_managed_turn(ev, channel="private", event_ref="ev-stream-1")
        req = ProviderRequest(
            prompt="流式回复测试",
            contexts=dump_messages(msgs[1:], include_temporary=True),
            conversation=NS(cid="cid-stream"),
            func_tool=ToolSet(tools=[]),
        )
        await plugin.repair_companion_core_request_history(ev, req)

        class _StreamingRunner(_FakeWarmRunner):
            async def _recorded_responses(self, payload, *, contexts, streaming):
                self.wire_snapshots.append(list(contexts))
                yield LLMResponse(role="assistant", completion_text="  Hello ", is_chunk=True)
                yield LLMResponse(role="assistant", completion_text="world", is_chunk=True)
                yield LLMResponse(role="assistant", completion_text=" — 前半句，后半句！ ", is_chunk=True)
                yield LLMResponse(
                    role="assistant",
                    completion_text="",
                    is_chunk=False,
                    usage=_token_usage(input_tokens=100_000, cached=0, output_tokens=30),
                )

        runner = _StreamingRunner(
            ev,
            req,
            msgs,
            provider=provider,
            max_context_tokens=128_000,
        )
        await plugin.repair_companion_core_runner_history(ev, runner.run_context)
        responses = runner._recorded_responses(
            {"conversation_id": "cid-stream", "persona_id": "persona-should-skip"},
            contexts=runner.run_context.messages,
            streaming=True,
        )
        chunks = []
        async for response in responses:
            chunks.append(response)
            if not response.is_chunk:
                break
        await responses.aclose()
        self.assertEqual(len(chunks), 4)
        restore_core_reply_wire_projection(ev, runner.run_context)

        skey = "qq:FriendMessage:u-stream::cid:cid-stream"
        await runtime.await_warm_compaction(skey, timeout=5.0)
        self.assertEqual(len(provider.calls), 1)
        # Full streamed assistant reply preserves inter-chunk whitespace cleanly!
        self.assertEqual(provider.calls[0]["contexts"][-2]["content"], "Hello world — 前半句，后半句！")
        # conversation_id is forwarded, while persona_id is gated off when provider lacks _accepts_prompt_cache_persona_id!
        self.assertEqual(provider.calls[0]["kwargs"].get("conversation_id"), "cid-stream")
        self.assertNotIn("persona_id", provider.calls[0]["kwargs"])
        await runtime.shutdown_warm_compaction()


if __name__ == "__main__":
    unittest.main()
