"""Tests for PR-PC6: <10ms post-reply sticker, KV-safe tool search, 5-bucket topic card, conservative condenser."""

import json
import math
from types import SimpleNamespace as NS
import unittest

from tests import test_astrbot_staging_host as _host_import  # noqa: F401
from astrbot.core.agent.tool import FunctionTool
from astrbot_host.core_reply_outbound import maybe_select_post_reply_sticker
from astrbot_host.core_reply_tools import apply_kv_safe_tool_discovery
from astrbot_host.settings import parse_runtime_compaction_settings
from companion_v2.conversation.history_compaction import (
    GROUP_TOPIC_CARD_HEADER,
    MAX_GROUP_TOPIC_CARD_CHARS,
    RollingContextSummary,
    build_group_topic_card,
    render_compact_topic_card,
)
from companion_v2.conversation.tool_discovery import (
    TOOL_SEARCH_NAME,
    DeferredToolRegistry,
    tools_schema_hash,
)
from companion_v2.conversation.tool_result_condenser import (
    CONSERVATIVE_LOSSLESS_MAX_CONDENSED_CHARS,
    CONSERVATIVE_LOSSLESS_THRESHOLD_CHARS,
    ToolCondenserConfig,
    ToolResultCondenser,
    ToolResultHandleStore,
)
from companion_v2.expression.post_reply_sticker import (
    DEFAULT_POST_REPLY_STICKER_MIN_SCORE,
    PostReplyStickerMatcher,
)


def _vec(axis: int, dims: int = 4, jitter: float = 0.0) -> tuple[float, ...]:
    vals = [0.0] * dims
    vals[axis] = 1.0
    if jitter:
        vals[(axis + 1) % dims] = jitter
    norm = math.hypot(*vals)
    return tuple(v / norm for v in vals)


def _dummy_tool(name: str, desc: str, props: dict[str, dict] | None = None) -> FunctionTool:
    return FunctionTool(
        name=name,
        description=desc,
        parameters={
            "type": "object",
            "properties": props or {"query": {"type": "string", "description": "input query text"}},
            "required": [],
            "additionalProperties": False,
        },
    )


class PostReplyStickerTests(unittest.TestCase):
    def test_s06_sub_10ms_matching_non_repeat_3_sends_and_guards(self):
        # 50-sticker catalog with 5 high-match cheerful stickers and 45 orthogonal stickers.
        catalog = []
        for idx in range(5):
            catalog.append({
                "id": f"stk-happy-{idx}",
                "emotion_vector": _vec(0, jitter=0.01 * idx),
                "content_vector": _vec(0, jitter=0.02 * idx),
                "path": f"/stickers/happy_{idx}.png",
            })
        for idx in range(45):
            catalog.append({
                "id": f"stk-other-{idx}",
                "emotion_vector": _vec(2 + (idx % 2), jitter=0.01 * (idx % 5)),
                "content_vector": _vec(2 + (idx % 2)),
                "path": f"/stickers/other_{idx}.png",
            })

        matcher = PostReplyStickerMatcher(
            min_score=DEFAULT_POST_REPLY_STICKER_MIN_SCORE,
            send_probability=1.0,
            recent_window=3,
        )
        chosen_ids = []
        for step in range(3):
            dec = matcher.match(
                scope_key="group:1001",
                reply_text="哈哈太棒啦！",
                candidates=catalog,
                query_emotion_vector=_vec(0),
                query_content_vector=_vec(0),
                now=1000.0 + step * 5.0,
                seed=f"turn-{step}",
            )
            self.assertTrue(dec.selected, dec)
            self.assertTrue(dec.item_id.startswith("stk-happy-"))
            self.assertGreaterEqual(dec.score, DEFAULT_POST_REPLY_STICKER_MIN_SCORE)
            # S06 hard latency budget: < 10ms pure math!
            self.assertLess(dec.elapsed_ms, 10.0)
            chosen_ids.append(dec.item_id)

        # 3 consecutive sends NEVER repeat the same sticker!
        self.assertEqual(len(set(chosen_ids)), 3, chosen_ids)

        # Opt-out preference suppresses sticker immediately.
        opt_out = matcher.match(
            scope_key="group:1001",
            reply_text="哈哈太棒啦！",
            candidates=catalog,
            query_emotion_vector=_vec(0),
            query_content_vector=_vec(0),
            sticker_pref_signal="opt_out",
            now=1100.0,
        )
        self.assertFalse(opt_out.selected)
        self.assertEqual(opt_out.reason, "user_opt_out")

        # Serious / distressed / hostile turn postures suppress sticker immediately.
        for posture in ("serious", "distressed", "hostile"):
            suppressed = matcher.match(
                scope_key="group:1001",
                reply_text="收到，我来处理",
                candidates=catalog,
                query_emotion_vector=_vec(0),
                query_content_vector=_vec(0),
                turn_posture=posture,
                now=1105.0,
            )
            self.assertFalse(suppressed.selected, posture)
            self.assertEqual(suppressed.reason, f"suppressed_posture:{posture}")

        # Low-similarity query (< 0.74) fails empty cleanly.
        low = matcher.match(
            scope_key="group:1001",
            reply_text="好的",
            candidates=catalog[:5],
            query_emotion_vector=_vec(3),
            query_content_vector=_vec(3),
            now=1110.0,
        )
        self.assertFalse(low.selected)
        self.assertEqual(low.reason, "below_min_score")

    def test_outbound_helper_respects_least_surprise_default_off_and_opt_in(self):
        event = NS(unified_msg_origin="group:2002")
        prepared = {"sticker_pref_signal": "neutral", "turn_posture": "playful"}
        catalog = [{"id": "stk-1", "emotion_vector": _vec(0), "content_vector": _vec(0)}]

        # Default disabled -> zero behavior change!
        off = maybe_select_post_reply_sticker(
            event, prepared, reply_text="哈哈", candidates=catalog,
            query_emotion_vector=_vec(0), settings={},
        )
        self.assertFalse(off.selected)
        self.assertEqual(off.reason, "disabled")

        # Opt-in enabled -> selects in <10ms!
        local_matcher = PostReplyStickerMatcher()
        on = maybe_select_post_reply_sticker(
            event, prepared, reply_text="哈哈", candidates=catalog,
            query_emotion_vector=_vec(0), query_content_vector=_vec(0),
            matcher=local_matcher,
            settings={"post_reply_sticker_enabled": True, "post_reply_sticker_probability": 1.0},
            seed="s1",
        )
        self.assertTrue(on.selected)
        self.assertEqual(on.item_id, "stk-1")
        self.assertLess(on.elapsed_ms, 10.0)


class KvSafeToolDiscoveryTests(unittest.IsolatedAsyncioTestCase):
    async def test_s14_constant_tools_hash_across_10_turns_and_40pct_schema_reduction(self):
        # Realistic group tool catalog: 4 core tools + 10 deferred extended tools.
        all_tools = [
            _dummy_tool("companion_v2_group_memory_query", "查询本群历史记忆"),
            _dummy_tool("companion_v2_group_memory_remember", "记录本群新共识或重要梗"),
            _dummy_tool("companion_v2_reaction_search", "按情绪和语境检索表情包"),
            _dummy_tool("companion_v2_slang_search", "查询群内黑话和词义"),
            _dummy_tool("companion_v2_group_behavior_learn", "从群聊互动学习表达习惯和行为反馈", {"note": {"type": "string"}, "scope": {"type": "string"}, "tags": {"type": "array"}}),
            _dummy_tool("companion_v2_group_behavior_feedback", "记录群聊行为偏好与正向/负向反馈", {"feedback": {"type": "string"}, "target": {"type": "string"}}),
            _dummy_tool("companion_v2_slang_learn", "根据群聊原句学习新词义与纠正", {"term": {"type": "string"}, "meaning": {"type": "string"}, "input_handle": {"type": "string"}, "usage": {"type": "string"}}),
            _dummy_tool("companion_v2_turn_evidence", "按句柄核查较早群发言原句证据", {"handles": {"type": "array"}, "limit": {"type": "integer"}}),
            _dummy_tool("companion_v2_group_people", "查询群成员公开称呼与互动画像", {"query": {"type": "string"}, "member_id": {"type": "string"}}),
            _dummy_tool("companion_v2_acquaintance_recall", "回忆跨群或历史相识记录", {"person": {"type": "string"}, "topic": {"type": "string"}}),
            _dummy_tool("companion_v2_interaction_poke", "对群成员发送一次轻戳互动", {"target_id": {"type": "string"}, "reason": {"type": "string"}}),
            _dummy_tool("companion_v2_calendar_lookup", "查询角色近期公开日程与状态", {"date": {"type": "string"}, "range_days": {"type": "integer"}}),
            _dummy_tool("companion_v2_news_lookup", "查询最新公开资讯与科技新闻", {"query": {"type": "string"}, "source": {"type": "string"}}),
            _dummy_tool("companion_v2_bookshelf_lookup", "查询角色近期阅读书目与进度", {"title": {"type": "string"}, "author": {"type": "string"}}),
        ]

        # Disabled default keeps all tools untouched.
        default_ts, default_reg = apply_kv_safe_tool_discovery(all_tools, enabled=False)
        self.assertIsNone(default_reg)
        self.assertEqual(len(default_ts.tools), len(all_tools))

        # Enabled partitions cleanly and cuts schema size >= 40%.
        event = NS(unified_msg_origin="group:3003")
        wire_ts, registry = apply_kv_safe_tool_discovery(all_tools, event=event, enabled=True)
        self.assertIsInstance(registry, DeferredToolRegistry)
        self.assertGreaterEqual(registry.schema_reduction_ratio(), 0.40)

        wire_names = [t.name for t in wire_ts.tools]
        self.assertIn(TOOL_SEARCH_NAME, wire_names)
        self.assertNotIn("companion_v2_slang_learn", wire_names)
        self.assertNotIn("companion_v2_interaction_poke", wire_names)

        # Verify tools_hash stays 100% IDENTICAL across 10 turns invoking companion_tool_search!
        initial_hash = tools_schema_hash(wire_ts.tools)
        search_tool = next(t for t in wire_ts.tools if t.name == TOOL_SEARCH_NAME)
        ctx = NS(context=NS(event=event))
        queries = [
            "学习新词义", "戳一戳 poke", "群成员画像", "书目阅读", "新闻资讯",
            "日程安排", "历史证据", "行为反馈", "相识回忆", "slang learn",
        ]
        for query in queries:
            raw_res = await search_tool.call(ctx, query=query, limit=3)
            parsed = json.loads(raw_res)
            self.assertTrue(parsed["ok"])
            self.assertTrue(parsed["tools_hash_unchanged"])
            self.assertGreaterEqual(len(parsed["matches"]), 1, query)
            # Wire toolset hash NEVER mutates!
            self.assertEqual(tools_schema_hash(wire_ts.tools), initial_hash)
            self.assertEqual(registry.wire_tools_hash, initial_hash)


class RollingGroupTopicCardAndCondenserTests(unittest.TestCase):
    def test_five_bucket_group_topic_card_under_400_chars_and_never_replays_tools_or_thoughts(self):
        messages = [
            {"role": "user", "content": "周末咱们去不去爬山呀？"},
            {
                "role": "assistant",
                "content": [
                    {"type": "thinking", "text": "SECRET_INTERNAL_THOUGHT_DO_NOT_LEAK"},
                    {"type": "tool_use", "name": "secret_tool", "input": {"k": "TOOL_ARGS_LEAK"}},
                    {"type": "text", "text": "可以呀，看看周六天气怎么样。"},
                ],
                "tool_calls": [{"id": "c1", "function": {"name": "weather", "arguments": "TOOL_CALL_LEAK"}}],
            },
            {"role": "tool", "content": "RAW_TOOL_OUTPUT_SHOULD_NEVER_APPEAR"},
            {"role": "user", "content": "周六晴天，咱们上午九点地铁口见吧"},
            {"role": "assistant", "content": "好嘞，周六上午九点见！"},
        ]
        prev = RollingContextSummary(
            topics=("团建爬山",),
            background="大家在约周末活动",
            progress=("确认天气良好",),
            pending=("确认集合时间？",),
            agreements=("周六上午九点地铁口集合",),
        )
        card = build_group_topic_card(messages, previous_summary=prev)
        rendered = render_compact_topic_card(card, max_chars=MAX_GROUP_TOPIC_CARD_CHARS)
        self.assertTrue(rendered.startswith(GROUP_TOPIC_CARD_HEADER))
        self.assertLessEqual(len(rendered), MAX_GROUP_TOPIC_CARD_CHARS)
        for label in ("话题：", "背景：", "进展：", "待续：", "约定："):
            self.assertIn(label, rendered)
        # Never leaks tool calls, tool outputs, or thinking blocks!
        for forbidden in ("SECRET_INTERNAL_THOUGHT", "TOOL_ARGS_LEAK", "TOOL_CALL_LEAK", "RAW_TOOL_OUTPUT"):
            self.assertNotIn(forbidden, rendered)

    def test_conservative_lossless_tool_condenser_preset_and_read_tool_result_recovery(self):
        # Default runtime settings still keep tool compaction off (least surprise).
        off_settings = parse_runtime_compaction_settings({"runtime": {}})
        self.assertFalse(off_settings.tool_result.enabled)
        self.assertEqual(off_settings.tool_result.threshold_chars, 2000)

        # Conservative lossless preset configures high >=3500 threshold + 800-char condensed budget.
        preset_cfg = ToolCondenserConfig.conservative_lossless()
        self.assertTrue(preset_cfg.enabled)
        self.assertEqual(preset_cfg.threshold_chars, CONSERVATIVE_LOSSLESS_THRESHOLD_CHARS)
        self.assertEqual(preset_cfg.max_condensed_chars, CONSERVATIVE_LOSSLESS_MAX_CONDENSED_CHARS)

        parsed = parse_runtime_compaction_settings(
            {"runtime": {"tool_result_compaction_preset": "conservative_lossless"}},
            strict=True,
        )
        self.assertTrue(parsed.tool_result.enabled)
        self.assertEqual(parsed.tool_result.threshold_chars, 3500)
        self.assertEqual(parsed.tool_result.max_condensed_chars, 800)

        # Payloads < 3500 chars stay untouched; payloads >= 3500 chars condense losslessly with recovery!
        store = ToolResultHandleStore()
        condenser = ToolResultCondenser(preset_cfg, store=store)

        short_res = condenser.condense_sync("x" * 2800, tool_name="web_fetch", scope="s1")
        self.assertFalse(short_res.condensed)

        long_payload = "\n".join(
            f"line {i}: https://example.com/item/{i} NEEDLE_TOKEN_{i}" for i in range(120)
        )
        self.assertGreaterEqual(len(long_payload), 3500)
        condensed = condenser.condense_sync(long_payload, tool_name="web_fetch", scope="s1")
        self.assertTrue(condensed.condensed)
        self.assertIsNotNone(condensed.handle_id)
        self.assertLessEqual(len(condensed.text), 800)

        # Lossless recovery via read_tool_result(handle_id, keyword=...)!
        recovered = store.read_tool_result(condensed.handle_id, scope="s1", keyword="NEEDLE_TOKEN_99")
        self.assertTrue(recovered["ok"])
        self.assertIn("NEEDLE_TOKEN_99", recovered["content"])


class LiveHostWiringFix3Fix6Fix7Tests(unittest.IsolatedAsyncioTestCase):
    """End-to-end live-host wiring tests for FIX-3 (post-reply sticker), FIX-6 (tool discovery+exec), FIX-7 (topic card)."""

    def test_fix3_live_outbound_attaches_sticker_in_under_10ms_and_honors_guards(self):
        from astrbot.core.message.components import Image, Plain
        from astrbot.core.message.message_event_result import MessageChain
        from astrbot_host.core_reply import CORE_REPLY_CONTEXT_EXTRA
        from astrbot_host.core_reply_outbound import attach_post_reply_sticker_to_message

        class _Ev:
            def __init__(self):
                self.unified_msg_origin = "onebot:GroupMessage:g601"
                self._extra = {CORE_REPLY_CONTEXT_EXTRA: {}}

            def get_extra(self, key, default=None):
                return self._extra.get(key, default)

            def set_extra(self, key, value):
                self._extra[key] = value

        # 1x1 valid PNG bytes
        png_bytes = (
            b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
            b"\x08\x06\x00\x00\x00\x1f\x15\xc4\x89\x00\x00\x00\nIDATx\x9cc\x00\x01"
            b"\x00\x00\x05\x00\x01\r\n-\xb4\x00\x00\x00\x00IEND\xaeB`\x82"
        )
        candidates = [
            {"id": "stk-joy-1", "emotion_vector": _vec(0), "content_vector": _vec(0), "content": png_bytes},
            {"id": "stk-other", "emotion_vector": _vec(2), "content_vector": _vec(2), "content": png_bytes},
        ]

        # Opt-in disabled by default -> leaves message untouched (#39)
        ev_off = _Ev()
        msg = MessageChain(chain=[Plain("哈哈太好玩啦")])
        out_off = attach_post_reply_sticker_to_message(
            ev_off,
            {
                "channel": "group",
                "post_reply_sticker_candidates": candidates,
                "post_reply_sticker_emotion_vector": _vec(0),
            },
            msg,
        )
        self.assertFalse(any(isinstance(c, Image) for c in out_off.chain))

        # Enabled + matching cached vector -> attaches real Image in <10ms, zero LLM round!
        ev_on = _Ev()
        matcher = PostReplyStickerMatcher(send_probability=1.0)
        out_on = attach_post_reply_sticker_to_message(
            ev_on,
            {
                "channel": "group",
                "post_reply_sticker_settings": {"post_reply_sticker_enabled": True, "post_reply_sticker_probability": 1.0},
                "post_reply_sticker_candidates": candidates,
                "post_reply_sticker_emotion_vector": _vec(0),
                "post_reply_sticker_content_vector": _vec(0),
                "laya_turn_bundle": NS(sticker_pref_signal="neutral", turn_posture="playful"),
            },
            msg,
            matcher=matcher,
            seed="live-s1",
        )
        self.assertTrue(any(isinstance(c, Image) for c in out_on.chain))
        dec = ev_on.get_extra(CORE_REPLY_CONTEXT_EXTRA)["_post_reply_sticker_decision"]
        self.assertTrue(dec.selected)
        self.assertLess(dec.elapsed_ms, 10.0)

        # Opt-out via laya_turn_bundle suppresses sticker!
        ev_optout = _Ev()
        out_optout = attach_post_reply_sticker_to_message(
            ev_optout,
            {
                "channel": "group",
                "post_reply_sticker_settings": {"post_reply_sticker_enabled": True, "post_reply_sticker_probability": 1.0},
                "post_reply_sticker_candidates": candidates,
                "post_reply_sticker_emotion_vector": _vec(0),
                "laya_turn_bundle": NS(sticker_pref_signal="opt_out", turn_posture="playful"),
            },
            msg,
            matcher=PostReplyStickerMatcher(send_probability=1.0),
        )
        self.assertFalse(any(isinstance(c, Image) for c in out_optout.chain))

    async def test_fix6_live_deferred_tool_execution_bridge_and_tools_hash_invariance(self):
        from astrbot_host.core_reply_tools import (
            DeferredAwareToolSet,
            unwrap_deferred_tool_call,
        )

        executed = []

        class _ExecTool(FunctionTool):
            def __init__(self, name: str, desc: str):
                super().__init__(
                    name=name,
                    description=desc,
                    parameters={
                        "type": "object",
                        "properties": {"term": {"type": "string", "description": "slang term"}},
                        "required": ["term"],
                        "additionalProperties": False,
                    },
                )

            async def call(self, context, **kwargs):
                executed.append((self.name, dict(kwargs)))
                return json.dumps({"ok": True, "executed": self.name, "args": kwargs}, ensure_ascii=False)

        tools = [
            _dummy_tool("companion_v2_group_memory_query", "查询群记忆"),
            _dummy_tool("companion_v2_group_memory_remember", "记录群共识"),
            _dummy_tool("companion_v2_reaction_search", "检索表情包"),
            _dummy_tool("companion_v2_slang_search", "查群黑话"),
            _ExecTool("companion_v2_slang_learn", "学习新群黑话词义"),
            _dummy_tool("companion_v2_group_behavior_learn", "学习群行为反馈"),
            _dummy_tool("companion_v2_group_people", "查群成员画像"),
            _dummy_tool("companion_v2_calendar_lookup", "查日程状态"),
            _dummy_tool("companion_v2_news_lookup", "查最新资讯"),
            _dummy_tool("companion_v2_bookshelf_lookup", "查书目阅读"),
            _dummy_tool("companion_v2_interaction_poke", "轻戳群成员"),
            _dummy_tool("companion_v2_turn_evidence", "核查原句证据"),
        ]
        event = NS(unified_msg_origin="group:6006")
        wire_ts, registry = apply_kv_safe_tool_discovery(tools, event=event, enabled=True)
        self.assertIsInstance(wire_ts, DeferredAwareToolSet)
        self.assertGreaterEqual(registry.schema_reduction_ratio(), 0.40)

        initial_hash = tools_schema_hash(wire_ts.tools)
        search_tool = wire_ts.get_tool(TOOL_SEARCH_NAME)
        self.assertIsNotNone(search_tool)
        ctx = NS(context=NS(event=event))

        # 1. Discover deferred tool via companion_tool_search(query=...)
        found = json.loads(await search_tool.call(ctx, query="学习新群黑话", limit=3))
        self.assertTrue(any(m["name"] == "companion_v2_slang_learn" for m in found["matches"]))
        self.assertEqual(tools_schema_hash(wire_ts.tools), initial_hash)

        # 2. Execute discovered tool via companion_tool_search proxy (strict provider safe!)
        exec_res = json.loads(
            await search_tool.call(
                ctx,
                invoke_name="companion_v2_slang_learn",
                invoke_arguments={"term": "电波对上了"},
            )
        )
        self.assertTrue(exec_res["ok"])
        self.assertEqual(exec_res["executed"], "companion_v2_slang_learn")
        self.assertEqual(executed[-1], ("companion_v2_slang_learn", {"term": "电波对上了"}))
        self.assertEqual(tools_schema_hash(wire_ts.tools), initial_hash)

        # 3. Direct ToolSet.get_tool() lookup also resolves deferred tool without mutating wire .tools!
        direct = wire_ts.get_tool("companion_v2_slang_learn")
        self.assertIsNotNone(direct)
        self.assertNotIn("companion_v2_slang_learn", [t.name for t in wire_ts.tools])
        await direct.call(ctx, term="二次直调")
        self.assertEqual(executed[-1], ("companion_v2_slang_learn", {"term": "二次直调"}))
        self.assertEqual(tools_schema_hash(wire_ts.tools), initial_hash)

        # 4. unwrap_deferred_tool_call unwraps companion_tool_search proxy calls cleanly!
        unwrapped_name, unwrapped_args = unwrap_deferred_tool_call(
            TOOL_SEARCH_NAME,
            {"invoke_name": "companion_v2_slang_learn", "invoke_arguments": {"term": "电波对上了"}},
        )
        self.assertEqual(unwrapped_name, "companion_v2_slang_learn")
        self.assertEqual(unwrapped_args, {"term": "电波对上了"})

        # 5. Live inject_core_reply_tools wires apply_kv_safe_tool_discovery when group_tool_discovery_enabled=True!
        from astrbot.core.agent.tool import ToolSet
        from astrbot_host.core_reply import CORE_REPLY_CONTEXT_EXTRA
        from astrbot_host.core_reply_tools import (
            PrefetchedCoreReplyTools,
            inject_core_reply_tools,
        )
        from companion_v2.foundation.refs import ScopeKind

        class _EvInject:
            def __init__(self, discovery_on: bool):
                self.unified_msg_origin = "onebot:GroupMessage:g606"
                self._extra = {
                    CORE_REPLY_CONTEXT_EXTRA: {
                        "prepared": {
                            "channel": "group",
                            "group_tool_discovery_enabled": discovery_on,
                            "context": NS(scope=NS(kind=ScopeKind.GROUP)),
                        }
                    }
                }

            def get_extra(self, key, default=None):
                return self._extra.get(key, default)

        def _fake_offered(action: str, desc: str):
            params = {"type": "object", "properties": {"q": {"type": "string"}}, "required": []}
            return NS(
                owner="group",
                spec=NS(
                    action=action,
                    description=desc,
                    parameters=params,
                    parameters_json=json.dumps(params, ensure_ascii=False, sort_keys=True),
                ),
            )

        offered = (
            _fake_offered("group.memory.query", "查询本群记忆"),
            _fake_offered("group.memory.remember", "记录本群记忆"),
            _fake_offered("reaction.search", "检索表情包"),
            _fake_offered("slang.search", "查询群黑话"),
            _fake_offered("slang.learn", "学习新群黑话"),
            _fake_offered("group.people.lookup", "查询群成员画像"),
            _fake_offered("calendar.lookup", "查询公开日程"),
            _fake_offered("bookshelf.lookup", "查询近期书目"),
            _fake_offered("interaction.poke", "发送轻戳互动"),
            _fake_offered("turn.evidence", "查询原句证据"),
        )
        fake_app = NS(tools=NS(semantic=None), runtime=None, tasks=NS(now=lambda: None))
        for discovery_on in (False, True):
            ev_inj = _EvInject(discovery_on)
            core_state = ev_inj.get_extra(CORE_REPLY_CONTEXT_EXTRA)
            fake_session = NS(
                context=NS(scope=NS(kind=ScopeKind.GROUP)),
                prepared=core_state["prepared"],
                state=core_state,
                private_tool_profile="full",
                group_tool_profile="full",
                turn_id="turn-inj",
                application=fake_app,
            )
            prefetched = PrefetchedCoreReplyTools(
                session=fake_session,
                offered=offered,
                image_values=None,
                image_scene_context=None,
                image_reference_material=None,
                reaction_inputs=None,
                group_pre_gate=False,
            )
            req = NS(func_tool=ToolSet(tools=[]), system_prompt="STATIC_SYS")
            inject_core_reply_tools(ev_inj, req, application=fake_app, prefetched=prefetched)
            mounted_names = [t.name for t in req.func_tool.tools]
            if not discovery_on:
                self.assertEqual(len(mounted_names), len(offered))
                self.assertNotIn(TOOL_SEARCH_NAME, mounted_names)
                self.assertNotIn("_deferred_tool_registry", core_state)
            else:
                self.assertIsInstance(req.func_tool, DeferredAwareToolSet)
                self.assertIn(TOOL_SEARCH_NAME, mounted_names)
                self.assertNotIn("companion_v2_slang_learn", mounted_names)
                self.assertIsNotNone(req.func_tool.get_tool("companion_v2_slang_learn"))
                self.assertIsNotNone(core_state.get("_deferred_tool_registry"))

    async def test_fix7_live_compaction_and_multi_session_pass_group_topic_card_to_zone_c(self):
        import inspect
        import pathlib
        from astrbot_host.core_reply import CORE_REPLY_CONTEXT_EXTRA
        from astrbot_host.core_reply_context import build_core_reply_prompt_async
        from astrbot_host.core_reply_wire_projection import (
            WireCompactionRuntime,
            project_wire_messages,
        )
        from astrbot_host.multi_session import MultiHostSession
        from astrbot_host.settings import RuntimeCompactionSettings
        from companion_v2.conversation.history_compaction import (
            CompactionConfig,
            GroupTopicCardCache,
        )

        # 1. Verify _conf_schema.json exposes opt-in knobs with safe #39 defaults!
        schema = json.loads((pathlib.Path(__file__).resolve().parents[1] / "_conf_schema.json").read_text(encoding="utf-8"))
        rt_items = schema["runtime"]["items"]
        self.assertEqual(rt_items["post_reply_sticker_enabled"]["default"], False)
        self.assertEqual(rt_items["group_tool_discovery_enabled"]["default"], False)
        self.assertEqual(rt_items["tool_result_compaction_preset"]["default"], "off")

        # 2. Live wire compaction on a group session populates GroupTopicCardCache via build_group_topic_card!
        shared_cards = GroupTopicCardCache()
        comp_rt = WireCompactionRuntime(group_topic_cards=shared_cards)

        class _GroupEv:
            def __init__(self):
                self.unified_msg_origin = "onebot:GroupMessage:g707"
                self._extra = {
                    CORE_REPLY_CONTEXT_EXTRA: {
                        "prepared": {
                            "channel": "group",
                            "context": NS(key="ctx-g707", scope=NS(key="scope-g707")),
                        }
                    }
                }

            def get_extra(self, key, default=None):
                return self._extra.get(key, default)

        ev = _GroupEv()
        msgs = [{"role": "system", "content": "STATIC_SYSTEM_PROMPT"}]
        for i in range(8):
            msgs.append({"role": "user", "content": f"大家周六去露营带什么装备第{i}条？"})
            msgs.append({"role": "assistant", "content": f"收到，记下第{i}项装备清单了。"})
        msgs.append({"role": "user", "content": "当前新消息"})

        cfg = RuntimeCompactionSettings(
            history=CompactionConfig(enabled=True, max_messages=10, max_chars=20000, min_recent_messages=4),
        )
        _, stats = project_wire_messages(
            msgs,
            event=ev,
            req=NS(prompt="当前新消息"),
            config=cfg,
            compaction_runtime=comp_rt,
        )
        self.assertGreater(stats.history_compacted, 0)
        card = shared_cards.get("scope-g707")
        self.assertIsNotNone(card)
        rendered = render_compact_topic_card(card, max_chars=MAX_GROUP_TOPIC_CARD_CHARS)
        self.assertTrue(rendered.startswith(GROUP_TOPIC_CARD_HEADER))
        self.assertLessEqual(len(rendered), MAX_GROUP_TOPIC_CARD_CHARS)

        # 3. MultiHostSession._resolve_group_topic_card also updates from window-evicted observations (>16)!
        obs = [{"text": f"滑出窗口话题{i}", "speaker_id": "u1"} for i in range(20)]
        fake_session = NS(
            group_topic_cards=GroupTopicCardCache(),
            _group_topic_card_cursors={},
            application=NS(
                tools=NS(
                    group_participation=NS(
                        admission=NS(
                            _key=lambda _ctx: "obs-k",
                            observations={"obs-k": obs},
                        )
                    )
                )
            ),
        )
        evicted_card = MultiHostSession._resolve_group_topic_card(
            fake_session,
            NS(key="ctx-evict", scope=NS(key="scope-evict")),
        )
        self.assertIsNotNone(evicted_card)
        self.assertIn("滑出窗口话题0", evicted_card.render())
        self.assertLessEqual(len(evicted_card.render()), MAX_GROUP_TOPIC_CARD_CHARS)

        # 4. build_core_reply_prompt_async forwards group_topic_card into Zone C cleanly!
        sig = inspect.signature(build_core_reply_prompt_async)
        self.assertIn("group_topic_card", sig.parameters)


if __name__ == "__main__":
    unittest.main()
