"""Production settings and Runner wire-projection tests for completed-turn compaction.

Verifies the full real production chain:
  _conf_schema.json -> HostSettings / parse_runtime_compaction_settings
  -> main.py (on_llm_request + on_agent_begin + on_agent_done)
  -> core_reply_wire_projection (runner._recorded_responses / _sanitize_contexts_for_provider)
  -> StepBatchHistoryCompactor & ToolResultCondenser

Guarantees proven:
1. Default-off strict no-op: zero req.contexts/run_context mutation, zero allocations, zero behavior drift.
2. Completed-turns-only: active turn (user + in-progress tool calls + tool results) is 100% untouched.
3. Tool-pairing integrity: assistant(tool_calls) <-> tool(tool_call_id) pairs are NEVER split/orphaned,
   and tool_call_id / role / non-text media parts survive tool-result compaction verbatim.
4. Non-destructive wire projection: zero AstrBot 4.30 context.rebased(origin="plugin") events and
   zero mutation of persisted history.
5. Prefix cache stability: byte-identical serialized wire prefix across growth turns until step threshold,
   and across multi-round tool calls within a turn.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
from types import SimpleNamespace as NS
import unittest

from tests import astrbot_data_root  # noqa: F401 - Establish isolation before SDK import.
from astrbot.core.agent.message import (
    ImageURLPart,
    Message,
    TextPart,
    ToolCall,
    dump_messages,
)
from astrbot.core.agent.tool import FunctionTool, ToolSet
from astrbot.core.astr_agent_runtime.history import ConversationHistoryObserver
from astrbot.core.provider.entities import LLMResponse, ProviderRequest

from astrbot_host.core_reply import CORE_REPLY_CONTEXT_EXTRA
from astrbot_host.core_reply_tool_guard import mark_managed_turn
from astrbot_host.core_reply_wire_projection import (
    CORE_WIRE_COMPACTION_EXTRA,
    CORE_WIRE_PROJECTION_EXTRA,
    WireCompactionRuntime,
    _to_compaction_dict,
    install_core_reply_wire_projection,
    project_wire_messages,
    restore_core_reply_wire_projection,
)
from astrbot_host.settings import (
    HostControlError,
    HostSettings,
    RuntimeCompactionSettings,
    parse_runtime_compaction_settings,
)
from companion_v2.conversation.history_compaction import (
    COMPACTION_SUMMARY_HEADER,
    CompactionConfig,
    history_prefix_digest,
    validate_tool_span_integrity,
)
from companion_v2.conversation.history_legality import tool_call_pairing_is_legal
from companion_v2.conversation.tool_result_condenser import ToolCondenserConfig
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
    def __init__(self, umo: str = "qq:FriendMessage:u-compact"):
        self.unified_msg_origin = umo
        self._extra: dict = {}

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


class _FakeRunner430:
    def __init__(self, event, req, messages: list[Message]):
        self.req = req
        self.streaming = False
        self.run_context = NS(
            messages=messages,
            context=NS(
                event=event,
                _output_turn=NS(session=NS(_runner=self)),
            ),
        )
        self.wire_snapshots: list[list[Message]] = []

    async def _recorded_responses(self, payload, *, contexts, streaming):
        self.wire_snapshots.append(list(contexts))
        yield LLMResponse(role="assistant", completion_text="ok")


class _FakeRunner429:
    def __init__(self, event, req, messages: list[Message]):
        self.req = req
        self.run_context = NS(
            messages=messages,
            context=NS(
                event=event,
                _output_turn=NS(session=NS(_runner=self)),
            ),
        )
        self.sanitized_inputs: list[list[Message]] = []

    def _sanitize_contexts_for_provider(self, contexts):
        self.sanitized_inputs.append(list(contexts))
        return contexts


def _make_plugin(config: dict):
    plugin = ENTRY.PrivateCompanionV2StagingPlugin.__new__(ENTRY.PrivateCompanionV2StagingPlugin)
    plugin.config = config
    return plugin


def _big_tool_payload(tag: str, *, lines: int = 85) -> str:
    body = [
        f"Report id=RPT-{tag} for https://docs.example.org/spec/{tag}",
        f"Artifact path: /srv/reports/2026/{tag}.json",
        *(f"Line {i:03d}: telemetry record {tag} payload value={i * 19}" for i in range(1, lines)),
        f"Line {lines:03d}: NEEDLE_{tag}=secret-token-{tag}",
    ]
    return "\n".join(body)


def _wire_digest(messages: list[Message], *, up_to: int | None = None) -> str:
    canonical = [_to_compaction_dict(m) for m in messages]
    return history_prefix_digest(canonical, up_to=up_to)


class CompactionSettingsSchemaTests(unittest.TestCase):
    def test_schema_and_host_settings_defaults_are_strictly_opt_in_disabled(self):
        schema = json.loads((REPO_ROOT / "_conf_schema.json").read_text(encoding="utf-8-sig"))
        runtime_items = schema["runtime"]["items"]

        self.assertIn("kv_history_compaction_enabled", runtime_items)
        self.assertIs(runtime_items["kv_history_compaction_enabled"]["default"], False)
        self.assertEqual(runtime_items["kv_history_compaction_enabled"]["type"], "bool")

        self.assertIn("tool_result_compaction_enabled", runtime_items)
        self.assertIs(runtime_items["tool_result_compaction_enabled"]["default"], False)
        self.assertEqual(runtime_items["tool_result_compaction_enabled"]["type"], "bool")

        # Numeric defaults align with domain compactor defaults.
        self.assertEqual(runtime_items["kv_history_compaction_max_messages"]["default"], CompactionConfig().max_messages)
        self.assertEqual(runtime_items["kv_history_compaction_max_chars"]["default"], CompactionConfig().max_chars)
        self.assertAlmostEqual(
            runtime_items["kv_history_compaction_step_ratio"]["default"],
            CompactionConfig().target_retain_ratio,
        )
        self.assertEqual(
            runtime_items["tool_result_compaction_min_chars"]["default"],
            ToolCondenserConfig().threshold_chars,
        )
        self.assertEqual(
            runtime_items["tool_result_compaction_max_chars"]["default"],
            ToolCondenserConfig().max_condensed_chars,
        )

        # Missing keys -> disabled by default in both HostSettings and parse_runtime_compaction_settings.
        parsed_default = HostSettings.parse({})
        self.assertFalse(parsed_default.compaction.history.enabled)
        self.assertFalse(parsed_default.compaction.tool_result.enabled)
        self.assertFalse(parsed_default.compaction.any_enabled)
        self.assertEqual(parsed_default.compaction.history.max_messages, 40)
        self.assertEqual(parsed_default.compaction.tool_result.threshold_chars, 2000)

        # Opt-in enabled values parse accurately.
        parsed_on = HostSettings.parse({
            "runtime": {
                "kv_history_compaction_enabled": True,
                "kv_history_compaction_max_messages": 18,
                "kv_history_compaction_max_chars": 9000,
                "kv_history_compaction_step_ratio": 0.25,
                "tool_result_compaction_enabled": True,
                "tool_result_compaction_min_chars": 1200,
                "tool_result_compaction_max_chars": 480,
            }
        })
        self.assertTrue(parsed_on.compaction.any_enabled)
        self.assertTrue(parsed_on.compaction.history.enabled)
        self.assertEqual(parsed_on.compaction.history.max_messages, 18)
        self.assertEqual(parsed_on.compaction.history.max_chars, 9000)
        self.assertAlmostEqual(parsed_on.compaction.history.target_retain_ratio, 0.25)
        self.assertTrue(parsed_on.compaction.tool_result.enabled)
        self.assertEqual(parsed_on.compaction.tool_result.threshold_chars, 1200)
        self.assertEqual(parsed_on.compaction.tool_result.max_condensed_chars, 480)

        # Strict mode rejects invalid types/bounds; non-strict fails closed to safe defaults.
        for bad_runtime in (
            {"kv_history_compaction_enabled": "yes"},
            {"tool_result_compaction_enabled": 1},
            {"kv_history_compaction_step_ratio": 0.95},
            {"tool_result_compaction_min_chars": 20},
        ):
            with self.assertRaises(HostControlError):
                HostSettings.parse({"runtime": bad_runtime})
            safe = parse_runtime_compaction_settings({"runtime": bad_runtime}, strict=False)
            self.assertFalse(safe.any_enabled)


class ProductionRunnerCompactionTests(unittest.IsolatedAsyncioTestCase):
    async def test_default_disabled_is_strict_noop_through_real_plugin_hooks(self):
        plugin = _make_plugin({})  # Default config: both switches disabled!
        event = _FakeEvent("qq:FriendMessage:u-default-off")
        mark_managed_turn(event, channel="private", event_ref="ev-off-1")
        event.set_extra(CORE_REPLY_CONTEXT_EXTRA, {"prepared": {"event_ref": "ev-off-1", "turn_id": "t-off-1"}})

        big_done = _big_tool_payload("done-off")
        call_old = ToolCall(id="call_old", function=ToolCall.FunctionBody(name="web_fetch", arguments="{}"))
        messages = [
            Message(role="system", content="稳定人格系统提示"),
            *[
                msg
                for i in range(25)
                for msg in (
                    Message(role="user", content=f"已完成提问 {i}"),
                    Message(role="assistant", content=f"已完成回答 {i}"),
                )
            ],
            Message(role="assistant", content=None, tool_calls=[call_old]),
            Message(role="tool", tool_call_id="call_old", content=big_done),
            Message(role="assistant", content="旧工具结果已整理完毕"),
            Message(role="user", content="当前新问题"),
        ]
        initial_contexts = dump_messages(messages[1:], include_temporary=True)
        req = ProviderRequest(
            prompt="当前新问题",
            contexts=copy.deepcopy(initial_contexts),
            conversation=NS(cid="conv-off-1"),
            func_tool=ToolSet(tools=[_DummyTool("web_fetch")]),
        )
        writer = _RecordingHistoryWriter(initial_contexts)
        observer = ConversationHistoryObserver(writer, request=req)
        observer("unknown")

        # Real on_llm_request hook
        await plugin.repair_companion_core_request_history(event, req)
        observer("plugin")
        self.assertEqual(req.contexts, initial_contexts)
        self.assertIsNone(event.get_extra(CORE_WIRE_COMPACTION_EXTRA))
        # Zero lazy runtime allocation when disabled!
        self.assertIsNone(getattr(plugin, "_core_wire_compaction_runtime", None))

        # Real on_agent_begin hook
        runner = _FakeRunner430(event, req, messages)
        observer.runtime_context = runner.run_context
        before_msgs = copy.deepcopy(messages)
        await plugin.repair_companion_core_runner_history(event, runner.run_context)
        observer("plugin")

        # Execute outbound provider call
        async for _ in runner._recorded_responses({"func_tool": req.func_tool}, contexts=runner.run_context.messages, streaming=False):
            pass

        restore_core_reply_wire_projection(event, runner.run_context)
        observer("plugin")

        self.assertEqual([ev for ev in writer.events if ev[0] == "context.rebased"], [])
        self.assertEqual(runner.run_context.messages, before_msgs)
        self.assertEqual(len(runner.wire_snapshots), 1)
        wire = runner.wire_snapshots[0]
        # Wire payload is 100% untouched: all 55 messages + full raw tool output!
        self.assertEqual(len(wire), len(before_msgs))
        self.assertEqual(wire[-3].content, big_done)
        self.assertFalse(any(COMPACTION_SUMMARY_HEADER in str(m.content or "") for m in wire))

    async def test_enabled_invokes_both_compactors_on_completed_turns_and_keeps_active_turn_untouched(self):
        plugin = _make_plugin({
            "runtime": {
                "kv_history_compaction_enabled": True,
                "kv_history_compaction_max_messages": 12,
                "kv_history_compaction_max_chars": 24000,
                "kv_history_compaction_step_ratio": 0.25,
                "tool_result_compaction_enabled": True,
                "tool_result_compaction_min_chars": 800,
                "tool_result_compaction_max_chars": 450,
            }
        })
        event = _FakeEvent("qq:FriendMessage:u-both-on")
        mark_managed_turn(event, channel="private", event_ref="ev-on-1")
        event.set_extra(CORE_REPLY_CONTEXT_EXTRA, {"prepared": {"event_ref": "ev-on-1", "turn_id": "t-on-1"}})

        completed_big = _big_tool_payload("completed-recent")
        active_big = _big_tool_payload("active-inflight")
        self.assertGreater(len(completed_big), 2000)
        self.assertGreater(len(active_big), 2000)

        call_recent_done = ToolCall(id="call_done_recent", function=ToolCall.FunctionBody(name="web_fetch", arguments="{}"))
        call_active = ToolCall(id="call_active_now", function=ToolCall.FunctionBody(name="web_fetch", arguments="{}"))

        raw_messages = [
            Message(role="system", content="核心人格系统提示词_NEVER_EVICT"),
            # Early completed turns (will be batch-compacted into rolling summary)
            *[
                msg
                for i in range(6)
                for msg in (
                    Message(role="user", content=f"早期历史用户消息 {i}"),
                    Message(role="assistant", content=f"早期历史助手回复 {i}"),
                )
            ],
            # Recent completed turn with oversized tool output (retained in 25% tail, tool result condensed!)
            Message(role="user", content="帮我查一下那份报告"),
            Message(role="assistant", content=None, tool_calls=[call_recent_done]),
            Message(role="tool", tool_call_id="call_done_recent", content=completed_big),
            Message(role="assistant", content="报告已经查好了。"),
            # Active in-flight turn with its OWN oversized tool chain (MUST STAY 100% UNTOUCHED!)
            Message(role="user", content="现在查最新的实时状态"),
            Message(role="assistant", content=None, tool_calls=[call_active]),
            Message(role="tool", tool_call_id="call_active_now", content=active_big),
        ]
        initial_contexts = dump_messages(raw_messages[1:], include_temporary=True)
        req = ProviderRequest(
            prompt="现在查最新的实时状态",
            contexts=copy.deepcopy(initial_contexts),
            conversation=NS(cid="conv-both-on"),
            func_tool=ToolSet(tools=[_DummyTool("web_fetch")]),
        )
        writer = _RecordingHistoryWriter(initial_contexts)
        observer = ConversationHistoryObserver(writer, request=req)
        observer("unknown")

        # Real on_llm_request + on_agent_begin hooks
        await plugin.repair_companion_core_request_history(event, req)
        observer("plugin")
        self.assertEqual(req.contexts, initial_contexts)

        runner = _FakeRunner430(event, req, raw_messages)
        observer.runtime_context = runner.run_context
        before_messages = copy.deepcopy(raw_messages)
        await plugin.repair_companion_core_runner_history(event, runner.run_context)
        observer("plugin")

        async for _ in runner._recorded_responses({"func_tool": req.func_tool}, contexts=runner.run_context.messages, streaming=False):
            pass

        proj_state = event.get_extra(CORE_WIRE_PROJECTION_EXTRA)
        stats = proj_state["last_stats"]
        restore_core_reply_wire_projection(event, runner.run_context)
        observer("plugin")

        # 1. Non-destructive: ZERO context.rebased & persisted messages untouched!
        self.assertEqual([ev for ev in writer.events if ev[0] == "context.rebased"], [])
        self.assertEqual(runner.run_context.messages, before_messages)
        self.assertEqual(req.contexts, initial_contexts)

        # 2. Both compactors ran on wire projection!
        self.assertEqual(stats.tool_results_condensed, 1)
        self.assertGreater(stats.tool_result_chars_saved, 1500)
        self.assertGreater(stats.history_compacted, 0)
        self.assertTrue(stats.history_summary_active)

        wire = runner.wire_snapshots[0]
        # 3. Leading system prompt stays verbatim at index 0; rolling summary at index 1 with _no_save=True.
        self.assertEqual(wire[0].role, "system")
        self.assertEqual(wire[0].content, "核心人格系统提示词_NEVER_EVICT")
        self.assertEqual(wire[1].role, "system")
        self.assertTrue(wire[1].content.startswith(COMPACTION_SUMMARY_HEADER))
        self.assertTrue(getattr(wire[1], "_no_save", False))

        # 4. Completed oversized tool output was condensed (<= 450 chars) while preserving tool_call_id & anchors!
        completed_tool_msg = next(m for m in wire if m.role == "tool" and m.tool_call_id == "call_done_recent")
        self.assertLessEqual(len(completed_tool_msg.content), 450)
        self.assertIn("[condensed tool=web_fetch", completed_tool_msg.content)
        self.assertIn("https://docs.example.org/spec/completed-recent", completed_tool_msg.content)
        # Since read_tool_result is not in req.func_tool, do not prompt the model to call an undeclared tool.
        self.assertNotIn("Use read_tool_result(", completed_tool_msg.content)
        # Full original payload is still retrievable from the runtime handle store!
        handle_id = completed_tool_msg.content.split("handle=", 1)[1].split("]", 1)[0]
        lookup = plugin._wire_compaction_runtime().read_tool_result(
            handle_id, keyword="NEEDLE_completed-recent",
        )
        self.assertTrue(lookup["ok"], lookup)
        self.assertIn("secret-token-completed-recent", lookup["content"])

        # 5. Active turn (user + assistant tool_call + oversized tool output) is 100% UNTOUCHED!
        self.assertEqual(wire[-3].role, "user")
        self.assertEqual(wire[-3].content, "现在查最新的实时状态")
        self.assertEqual(wire[-2].role, "assistant")
        self.assertEqual(wire[-2].tool_calls, [call_active])
        self.assertEqual(wire[-1].role, "tool")
        self.assertEqual(wire[-1].tool_call_id, "call_active_now")
        self.assertEqual(wire[-1].content, active_big)

        # 6. Tool-call pairing is 100% legal on the projected wire!
        self.assertTrue(tool_call_pairing_is_legal(wire))
        self.assertTrue(validate_tool_span_integrity([_to_compaction_dict(m) for m in wire]))

    async def test_atomic_tool_call_pairs_straddling_retention_boundary_are_never_split(self):
        plugin = _make_plugin({
            "runtime": {
                "kv_history_compaction_enabled": True,
                "kv_history_compaction_max_messages": 10,
                "kv_history_compaction_step_ratio": 0.20,
                "tool_result_compaction_enabled": True,
                "tool_result_compaction_min_chars": 800,
                "tool_result_compaction_max_chars": 400,
            }
        })
        event = _FakeEvent("qq:FriendMessage:u-atomic-pair")
        mark_managed_turn(event, channel="private", event_ref="ev-atomic-1")

        # Place a 3-message multi-tool group [assistant(c1,c2), tool(c1), tool(c2)]
        # directly across the 5-message min_recent_messages retention cutoff!
        c1 = ToolCall(id="call_pair_1", function=ToolCall.FunctionBody(name="search", arguments="{}"))
        c2 = ToolCall(id="call_pair_2", function=ToolCall.FunctionBody(name="fetch", arguments="{}"))
        big_c2 = _big_tool_payload("pair-c2")
        messages = [
            Message(role="system", content="sys"),
            Message(role="user", content="u0"),
            Message(role="assistant", content="a0"),
            Message(role="user", content="u1"),
            Message(role="assistant", content="a1"),
            Message(role="user", content="u2"),
            Message(role="assistant", content="a2"),
            Message(role="user", content="同时查两个接口"),
            Message(role="assistant", content=None, tool_calls=[c1, c2]),
            Message(role="tool", tool_call_id="call_pair_1", content="short_result_1"),
            Message(role="tool", tool_call_id="call_pair_2", content=big_c2),
            Message(role="assistant", content="两个接口都查完了"),
            Message(role="user", content="上一轮总结一下"),
            Message(role="assistant", content="好的已总结"),
            # Active turn
            Message(role="user", content="本轮最新问题"),
        ]
        req = ProviderRequest(
            prompt="本轮最新问题",
            contexts=dump_messages(messages[1:], include_temporary=True),
            conversation=NS(cid="conv-atomic"),
            func_tool=ToolSet(tools=[_DummyTool("search"), _DummyTool("fetch")]),
        )

        # Exercise AstrBot <=4.29 synchronous _sanitize_contexts_for_provider path as well!
        runner429 = _FakeRunner429(event, req, messages)
        await plugin.repair_companion_core_request_history(event, req)
        await plugin.repair_companion_core_runner_history(event, runner429.run_context)
        projected = runner429._sanitize_contexts_for_provider(runner429.run_context.messages)
        restore_core_reply_wire_projection(event, runner429.run_context)

        # Must be 100% legal, never orphaning call_pair_1 or call_pair_2!
        self.assertTrue(tool_call_pairing_is_legal(projected))
        self.assertTrue(validate_tool_span_integrity([_to_compaction_dict(m) for m in projected]))
        # Both assistant tool_calls AND both tool results survived intact together in retained tail.
        tool_msgs = [m for m in projected if m.role == "tool"]
        self.assertEqual([m.tool_call_id for m in tool_msgs], ["call_pair_1", "call_pair_2"])
        self.assertEqual(tool_msgs[0].content, "short_result_1")
        self.assertLessEqual(len(tool_msgs[1].content), 400)
        # Original messages remain completely unmutated.
        self.assertEqual(messages[10].content, big_c2)

    async def test_prefix_cache_stays_byte_locked_across_growth_turns_and_tool_loops(self):
        plugin = _make_plugin({
            "runtime": {
                "kv_history_compaction_enabled": True,
                "kv_history_compaction_max_messages": 12,
                "kv_history_compaction_step_ratio": 0.20,
                "tool_result_compaction_enabled": True,
                "tool_result_compaction_min_chars": 800,
                "tool_result_compaction_max_chars": 450,
            }
        })
        runtime = plugin._wire_compaction_runtime()
        persisted_history: list[Message] = [Message(role="system", content="稳定系统提示词")]
        tool_set = ToolSet(tools=[_DummyTool("web_fetch")])

        anchor_len = 0
        anchor_digest: str | None = None
        growth_turns_checked = 0
        compactions_observed = 0

        # Simulate 16 sequential turns where persisted AstrBot history grows append-only
        # (never mutated!) and turn 6 has an oversized tool result that survives compaction #1.
        for turn in range(1, 17):
            event = _FakeEvent("qq:FriendMessage:u-kv-stable")
            mark_managed_turn(event, channel="private", event_ref=f"ev-kv-{turn}")
            prompt_text = f"第 {turn} 轮用户问题"

            turn_messages = list(persisted_history)
            turn_messages.append(Message(role="user", content=prompt_text))

            req = ProviderRequest(
                prompt=prompt_text,
                contexts=dump_messages(turn_messages[1:], include_temporary=True),
                conversation=NS(cid="conv-kv-stable"),
                func_tool=tool_set,
            )
            runner = _FakeRunner430(event, req, turn_messages)
            await plugin.repair_companion_core_request_history(event, req)
            await plugin.repair_companion_core_runner_history(event, runner.run_context)

            # Round 1 of this turn
            async for _ in runner._recorded_responses({"func_tool": tool_set}, contexts=runner.run_context.messages, streaming=False):
                pass
            wire_round1 = runner.wire_snapshots[-1]
            stats_round1 = event.get_extra(CORE_WIRE_PROJECTION_EXTRA)["last_stats"]

            # On turn 6, simulate an in-turn tool call (Round 2) and verify Round 1 prefix stays byte-locked!
            if turn == 6:
                c_t6 = ToolCall(id="call_t6", function=ToolCall.FunctionBody(name="web_fetch", arguments="{}"))
                t6_payload = _big_tool_payload("turn6-big")
                runner.run_context.messages.append(Message(role="assistant", content=None, tool_calls=[c_t6]))
                runner.run_context.messages.append(Message(role="tool", tool_call_id="call_t6", content=t6_payload))
                async for _ in runner._recorded_responses({"func_tool": tool_set}, contexts=runner.run_context.messages, streaming=False):
                    pass
                wire_round2 = runner.wire_snapshots[-1]
                # Exact byte-locked prefix across Round 1 -> Round 2 within the same turn!
                self.assertEqual(
                    _wire_digest(wire_round2, up_to=len(wire_round1)),
                    _wire_digest(wire_round1),
                )
                # In-flight tool payload in Round 2 is NOT condensed!
                self.assertEqual(wire_round2[-1].content, t6_payload)
                # Commit turn 6 to persisted history
                persisted_history.append(Message(role="user", content=prompt_text))
                persisted_history.append(Message(role="assistant", content=None, tool_calls=[c_t6]))
                persisted_history.append(Message(role="tool", tool_call_id="call_t6", content=t6_payload))
                persisted_history.append(Message(role="assistant", content=f"第 {turn} 轮最终回答"))
            else:
                persisted_history.append(Message(role="user", content=prompt_text))
                persisted_history.append(Message(role="assistant", content=f"第 {turn} 轮助手回复"))

            restore_core_reply_wire_projection(event, runner.run_context)
            self.assertTrue(tool_call_pairing_is_legal(wire_round1))

            if stats_round1.history_compacted > 0:
                compactions_observed += 1
                # Lock prefix up to the end of compacted completed history (before active user msg).
                anchor_len = len(wire_round1) - 1
                anchor_digest = _wire_digest(wire_round1, up_to=anchor_len)
            elif anchor_digest is not None:
                growth_turns_checked += 1
                current_prefix_digest = _wire_digest(wire_round1, up_to=anchor_len)
                self.assertEqual(
                    current_prefix_digest,
                    anchor_digest,
                    f"KV prefix drifted on growth turn {turn}!",
                )

        # Must have observed >= 2 step-batch compactions AND multiple byte-locked growth turns between them!
        self.assertGreaterEqual(compactions_observed, 2)
        self.assertGreaterEqual(growth_turns_checked, 4)

        # Session reset (conversation shrunk to fresh turn 1) must clear stale summary cleanly!
        fresh_event = _FakeEvent("qq:FriendMessage:u-kv-stable")
        mark_managed_turn(fresh_event, channel="private", event_ref="ev-reset")
        fresh_msgs = [
            Message(role="system", content="稳定系统提示词"),
            Message(role="user", content="全新会话第一句"),
        ]
        fresh_req = ProviderRequest(
            prompt="全新会话第一句",
            contexts=dump_messages(fresh_msgs[1:], include_temporary=True),
            conversation=NS(cid="conv-kv-stable"),
            func_tool=tool_set,
        )
        fresh_wire, fresh_stats = project_wire_messages(
            fresh_msgs,
            event=fresh_event,
            req=fresh_req,
            config=plugin.config,
            compaction_runtime=runtime,
        )
        self.assertFalse(fresh_stats.history_summary_active)
        self.assertEqual(len(fresh_wire), 2)

    def test_multipart_completed_tool_result_preserves_images_and_metadata(self):
        event = _FakeEvent("qq:FriendMessage:u-multipart")
        mark_managed_turn(event, channel="private", event_ref="ev-mp-1")
        big_text = _big_tool_payload("multipart-tool")
        call = ToolCall(id="call_mp", function=ToolCall.FunctionBody(name="inspect_page", arguments="{}"))
        img_part = ImageURLPart(image_url=ImageURLPart.ImageURL(url="https://cdn.example.org/shot.png"))
        messages = [
            Message(role="system", content="sys"),
            Message(role="user", content="看看这个页面"),
            Message(role="assistant", content=None, tool_calls=[call]),
            Message(
                role="tool",
                tool_call_id="call_mp",
                content=[TextPart(text=big_text), img_part],
            ),
            Message(role="assistant", content="看完了"),
            Message(role="user", content="下一题"),
        ]
        req = NS(
            prompt="下一题",
            conversation=NS(cid="conv-mp"),
            func_tool=ToolSet(tools=[_DummyTool("inspect_page"), _DummyTool("read_tool_result")]),
        )
        runtime = WireCompactionRuntime()
        projected, stats = project_wire_messages(
            messages,
            event=event,
            req=req,
            config={
                "runtime": {
                    "tool_result_compaction_enabled": True,
                    "tool_result_compaction_min_chars": 800,
                    "tool_result_compaction_max_chars": 450,
                }
            },
            compaction_runtime=runtime,
        )
        self.assertEqual(stats.tool_results_condensed, 1)
        tool_msg = projected[3]
        self.assertEqual(tool_msg.role, "tool")
        self.assertEqual(tool_msg.tool_call_id, "call_mp")
        self.assertIsInstance(tool_msg.content, list)
        self.assertEqual(len(tool_msg.content), 2)
        self.assertEqual(tool_msg.content[0].type, "text")
        self.assertLessEqual(len(tool_msg.content[0].text), 450)
        # Because read_tool_result IS declared in req.func_tool, lookup hint is included!
        self.assertIn("read_tool_result(", tool_msg.content[0].text)
        # Image part is preserved verbatim!
        self.assertEqual(tool_msg.content[1], img_part)
        # Original input message was never mutated!
        self.assertEqual(messages[3].content[0].text, big_text)
        self.assertTrue(tool_call_pairing_is_legal(projected))

    async def test_signed_reasoning_preserved_while_unsigned_trimmed_and_never_leaked_to_summary(self):
        from astrbot.core.agent.message import ThinkPart

        plugin = _make_plugin({
            "trim_historical_reasoning": True,
            "runtime": {
                "kv_history_compaction_enabled": True,
                "kv_history_compaction_max_messages": 6,
                "kv_history_compaction_max_chars": 900,
                "kv_history_compaction_step_ratio": 0.25,
                "tool_result_compaction_enabled": True,
                "tool_result_compaction_min_chars": 600,
                "tool_result_compaction_max_chars": 350,
            },
        })
        event = _FakeEvent("qq:FriendMessage:u-signed-reason")
        mark_managed_turn(event, channel="private", event_ref="ev-signed-1")

        call_signed = ToolCall(
            id="call_signed_1",
            function=ToolCall.FunctionBody(name="lookup_schedule", arguments='{"day":"today"}'),
        )
        big_out = _big_tool_payload("signed-tool")
        messages = [
            Message(role="system", content="稳定系统提示词"),
            # Early turns with unsigned & encrypted/signed thinking to be compacted into rolling summary
            Message(role="user", content="第一轮聊一下旅行计划"),
            Message(
                role="assistant",
                content=[
                    ThinkPart(think="SECRET_UNSIGNED_THOUGHT_1"),
                    TextPart(text="好的，我们先整理路线和预算。"),
                ],
            ),
            Message(role="user", content="第二轮补充酒店预算"),
            Message(
                role="assistant",
                content=[
                    ThinkPart(think="SECRET_SIGNED_COMPACTED_THOUGHT", encrypted="ENC_BLOB_OLD_001"),
                    TextPart(text="预算先定在每晚六百以内。"),
                ],
            ),
            # Later completed turn retained after compaction, carrying BOTH signed reasoning and a tool-call pair
            Message(role="user", content="第三轮查一下今天的行程"),
            Message(
                role="assistant",
                content=[
                    ThinkPart(think="RETAINED_SIGNED_THOUGHT", encrypted="ENC_BLOB_RETAINED_999"),
                    TextPart(text="我帮你查一下今天的日程。"),
                ],
                tool_calls=[call_signed],
            ),
            Message(role="tool", tool_call_id="call_signed_1", name="lookup_schedule", content=big_out),
            Message(
                role="assistant",
                content=[
                    ThinkPart(think="RETAINED_UNSIGNED_THOUGHT_SHOULD_TRIM"),
                    TextPart(text="下午三点有咖啡约会。"),
                ],
            ),
            # Active in-flight turn (must keep unsigned think + untouched)
            Message(role="user", content="那我现在出发"),
            Message(
                role="assistant",
                content=[
                    ThinkPart(think="ACTIVE_TURN_THOUGHT_MUST_STAY"),
                    TextPart(text="路上注意安全呀。"),
                ],
            ),
        ]
        tool_set = ToolSet(tools=[_DummyTool("lookup_schedule")])
        req = ProviderRequest(
            prompt="那我现在出发",
            contexts=dump_messages(messages[1:], include_temporary=True),
            conversation=NS(cid="conv-signed"),
            func_tool=tool_set,
        )
        captured_kwargs = {}

        class _KwargsRunner(_FakeRunner430):
            async def _recorded_responses(self, payload, *, contexts, streaming, **kwargs):
                captured_kwargs.update(kwargs)
                async for item in super()._recorded_responses(payload, contexts=contexts, streaming=streaming):
                    yield item

        runner = _KwargsRunner(event, req, messages)
        await plugin.repair_companion_core_request_history(event, req)
        await plugin.repair_companion_core_runner_history(event, runner.run_context)
        async for _ in runner._recorded_responses(
            {"func_tool": tool_set},
            contexts=runner.run_context.messages,
            streaming=False,
            custom_option="preserved-430",
        ):
            pass

        self.assertEqual(captured_kwargs.get("custom_option"), "preserved-430")
        wire = runner.wire_snapshots[-1]
        self.assertTrue(tool_call_pairing_is_legal(wire))

        # Summary must NOT leak unsigned or encrypted/signed think content!
        summary_msg = wire[1]
        self.assertEqual(summary_msg.role, "system")
        self.assertIn("[Rolling Context Summary]", summary_msg.content)
        self.assertNotIn("SECRET_UNSIGNED_THOUGHT_1", summary_msg.content)
        self.assertNotIn("SECRET_SIGNED_COMPACTED_THOUGHT", summary_msg.content)
        self.assertNotIn("ENC_BLOB_OLD_001", summary_msg.content)

        # Retained signed-reasoning + tool_calls assistant message MUST keep encrypted ThinkPart & tool_calls verbatim!
        signed_tool_assistant = next(
            m for m in wire if getattr(m, "role", None) == "assistant" and getattr(m, "tool_calls", None)
        )
        think_parts = [p for p in signed_tool_assistant.content if getattr(p, "type", None) == "think"]
        self.assertEqual(len(think_parts), 1)
        self.assertEqual(think_parts[0].encrypted, "ENC_BLOB_RETAINED_999")
        self.assertEqual(signed_tool_assistant.tool_calls[0].id, "call_signed_1")

        # Paired tool result was condensed while preserving tool_call_id & name!
        paired_tool = next(m for m in wire if getattr(m, "role", None) == "tool")
        self.assertEqual(paired_tool.tool_call_id, "call_signed_1")
        self.assertLessEqual(len(paired_tool.content), 350)

        # Retained completed assistant with UNSIGNED think was trimmed, while active turn kept its think!
        completed_reply = next(
            m for m in wire
            if getattr(m, "role", None) == "assistant"
            and isinstance(getattr(m, "content", None), list)
            and any(getattr(p, "text", "") == "下午三点有咖啡约会。" for p in m.content)
        )
        self.assertFalse(any(getattr(p, "type", None) == "think" for p in completed_reply.content))
        active_reply = wire[-1]
        self.assertTrue(any(getattr(p, "think", "") == "ACTIVE_TURN_THOUGHT_MUST_STAY" for p in active_reply.content))

        # When trim_historical_reasoning=False, unsigned historical reasoning is preserved alongside compaction!
        plugin_no_trim = _make_plugin({
            "trim_historical_reasoning": False,
            "runtime": {
                "tool_result_compaction_enabled": True,
                "tool_result_compaction_min_chars": 600,
                "tool_result_compaction_max_chars": 350,
            },
        })
        ev2 = _FakeEvent("qq:FriendMessage:u-signed-notrim")
        mark_managed_turn(ev2, channel="private", event_ref="ev-signed-2")
        runner2 = _FakeRunner430(ev2, req, list(messages))
        await plugin_no_trim.repair_companion_core_request_history(ev2, req)
        await plugin_no_trim.repair_companion_core_runner_history(ev2, runner2.run_context)
        async for _ in runner2._recorded_responses({"func_tool": tool_set}, contexts=runner2.run_context.messages, streaming=False):
            pass
        wire2 = runner2.wire_snapshots[-1]
        completed_reply2 = next(
            m for m in wire2
            if getattr(m, "role", None) == "assistant"
            and isinstance(getattr(m, "content", None), list)
            and any(getattr(p, "text", "") == "下午三点有咖啡约会。" for p in m.content)
        )
        self.assertTrue(any(getattr(p, "think", "") == "RETAINED_UNSIGNED_THOUGHT_SHOULD_TRIM" for p in completed_reply2.content))

    async def test_legacy_dict_session_compatibility_no_private_wire_keys_and_atomic_legacy_tools(self):
        """Legacy AstrBot 4.27-4.29 dict histories (without cid, with legacy dict tool_calls/function_call) stay safe."""
        plugin = _make_plugin({
            "runtime": {
                "kv_history_compaction_enabled": True,
                "kv_history_compaction_max_messages": 6,
                "kv_history_compaction_max_chars": 700,
                "kv_history_compaction_step_ratio": 0.25,
                "tool_result_compaction_enabled": True,
                "tool_result_compaction_min_chars": 500,
                "tool_result_compaction_max_chars": 300,
            },
        })
        event = _FakeEvent("qq:FriendMessage:u-legacy-session")
        mark_managed_turn(event, channel="private", event_ref="ev-legacy-1")
        big_legacy_tool = _big_tool_payload("legacy-tool")
        legacy_contexts = [
            {"role": "system", "content": "旧版系统提示词"},
            {"role": "user", "content": "旧对话第一句，聊聊周末安排"},
            {"role": "assistant", "content": "周末可以去逛公园，顺便吃甜品。"},
            {"role": "user", "content": "旧对话第二句，查下天气"},
            {
                "role": "assistant",
                "content": None,
                "tool_calls": [
                    {"id": "legacy_c1", "type": "function", "function": {"name": "get_weather", "arguments": "{}"}},
                ],
                "reasoning_signature": "sig_legacy_keep_01",
            },
            {"role": "tool", "tool_call_id": "legacy_c1", "content": big_legacy_tool},
            {"role": "assistant", "content": "天气晴朗适合出门。"},
            {"role": "user", "content": "旧对话第三句，再确认一下时间"},
            {"role": "assistant", "content": "定在周六上午十点吧。"},
            # Active turn in legacy dict format
            {"role": "user", "content": "好，就这么定了"},
        ]
        original_snapshot = copy.deepcopy(legacy_contexts)
        # Legacy request with conversation=None (no cid!) and no func_tool
        req = NS(prompt="好，就这么定了", contexts=legacy_contexts, conversation=None, func_tool=None)
        runner = _FakeRunner429(event, req, legacy_contexts)

        await plugin.repair_companion_core_request_history(event, req)
        await plugin.repair_companion_core_runner_history(event, runner.run_context)
        projected = runner._sanitize_contexts_for_provider(legacy_contexts)

        # Persisted legacy dicts are 100% untouched
        self.assertEqual(legacy_contexts, original_snapshot)
        # Pure dict output with ZERO private keys (e.g., no _pc_compaction_summary) on wire!
        for item in projected:
            self.assertIsInstance(item, dict)
            self.assertNotIn("_pc_compaction_summary", item)
            self.assertNotIn("_no_save", item)
        self.assertEqual(projected[0], {"role": "system", "content": "旧版系统提示词"})
        self.assertEqual(projected[1]["role"], "system")
        self.assertIn("[Rolling Context Summary]", projected[1]["content"])
        self.assertEqual(projected[-1], {"role": "user", "content": "好，就这么定了"})
        self.assertTrue(tool_call_pairing_is_legal(projected))
        # Retained legacy tool pair keeps reasoning_signature & tool_call_id, and condenses payload!
        legacy_tool_msgs = [m for m in projected if m.get("role") == "tool"]
        if legacy_tool_msgs:
            self.assertEqual(legacy_tool_msgs[0]["tool_call_id"], "legacy_c1")
            self.assertLessEqual(len(legacy_tool_msgs[0]["content"]), 300)
        legacy_assistant_calls = [m for m in projected if m.get("tool_calls")]
        if legacy_assistant_calls:
            self.assertEqual(legacy_assistant_calls[0].get("reasoning_signature"), "sig_legacy_keep_01")


if __name__ == "__main__":
    unittest.main()
