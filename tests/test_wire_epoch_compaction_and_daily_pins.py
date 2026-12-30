"""Regression tests for KV-cache Epoch checkpoint batch freezing, SQLite watermark
persistence/cleanup, deferred Qzone catalog disclosure, and daily-frozen static prefixes.
"""

from __future__ import annotations

import base64
import io
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
import unittest

from astrbot.core.agent.message import ImageURLPart, Message, TextPart, ToolCall
from astrbot.core.agent.tool import FunctionTool, ToolSet
from PIL import Image as PILImage

from astrbot_host.core_reply import CORE_REPLY_CONTEXT_EXTRA
from astrbot_host.core_reply_extra_slimmer import (
    DailyPinnedHoistCache,
    compact_growth_payload_for_pin,
    render_group_network_daily_anchor,
)
from astrbot_host.core_reply_media import LayeredImageBudgetPolicy
from astrbot_host.core_reply_perception import _resolve_daily_pinned_zone_b_card
from astrbot_host.core_reply_tool_guard import mark_managed_turn
from astrbot_host.core_reply_wire_projection import (
    WireCompactionRuntime,
    attach_core_reply_wire_compaction,
    project_wire_messages,
)
from companion_v2.conversation.tool_result_condenser import ToolCondenserConfig
from companion_v2.conversation.wire_epoch_compaction import WIRE_EPOCH_METADATA_NS
from companion_v2.foundation.refs import ScopeKind
from companion_v2.qzone.topic_prompt import (
    CONVERSATION_GUIDANCE,
    DEFERRED_CONVERSATION_GUIDANCE,
)
from companion_v2.storage.runtime import StorageRuntime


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
    def __init__(self, umo: str = "qq:GroupMessage:g-epoch"):
        self.unified_msg_origin = umo
        self._extra: dict = {}

    def get_extra(self, key, default=None):
        return self._extra.get(key, default)

    def set_extra(self, key, value):
        self._extra[key] = value


def _tiny_jpeg_data_url(seed: int, *, size: int = 64) -> str:
    img = PILImage.new("RGB", (size, size), color=((seed * 41) % 255, (seed * 73) % 255, 120))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=85)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode("ascii")


class ToolEpochBatchFreezingTests(unittest.TestCase):
    def test_condenser_config_validates_max_handles(self):
        with self.assertRaises(ValueError):
            ToolCondenserConfig(max_handles=0)

    def test_single_turn_tool_stays_append_only_until_epoch_threshold_crossed(self):
        runtime = WireCompactionRuntime()
        config = {
            "runtime": {
                "tool_result_compaction_enabled": True,
                "tool_result_compaction_min_chars": 2000,
                "tool_result_compaction_max_chars": 600,
                "tool_result_epoch_min_chars": 15_000,
                "tool_result_epoch_min_items": 4,
            }
        }
        event = _FakeEvent("qq:GroupMessage:g-tool-epoch")
        mark_managed_turn(event, channel="group", event_ref="ev-1")

        big_a = "A" * 4000 + " https://example.test/doc-a"
        big_b = "B" * 4000 + " https://example.test/doc-b"
        call_a = ToolCall(id="call_a", function=ToolCall.FunctionBody(name="astr_kb_search", arguments="{}"))
        call_b = ToolCall(id="call_b", function=ToolCall.FunctionBody(name="astr_kb_search", arguments="{}"))

        # Turn 2: 1 completed tool result (4KB < 15KB and 1 < 4) -> append-only
        msgs_t2 = [
            Message(role="system", content="sys"),
            Message(role="user", content="查 A"),
            Message(role="assistant", content=None, tool_calls=[call_a]),
            Message(role="tool", tool_call_id="call_a", content=big_a),
            Message(role="assistant", content="答 A"),
            Message(role="user", content="继续聊"),
        ]
        req_t2 = NS(
            prompt="继续聊",
            conversation=NS(cid="cid-epoch-1"),
            func_tool=ToolSet(tools=[_DummyTool("astr_kb_search")]),
        )
        attach_core_reply_wire_compaction(event, req_t2, config=config, runtime=runtime)
        proj_t2, stats_t2 = project_wire_messages(msgs_t2, event=event, req=req_t2)
        self.assertEqual(stats_t2.tool_results_condensed, 0)
        self.assertEqual(proj_t2[3].content, big_a)

        # Turn 3: 2nd tool output (8KB < 15KB) -> prefix stays byte-identical
        msgs_t3 = [
            *msgs_t2,
            Message(role="assistant", content="好呀"),
            Message(role="user", content="查 B"),
            Message(role="assistant", content=None, tool_calls=[call_b]),
            Message(role="tool", tool_call_id="call_b", content=big_b),
            Message(role="assistant", content="答 B"),
            Message(role="user", content="再聊"),
        ]
        req_t3 = NS(
            prompt="再聊",
            conversation=NS(cid="cid-epoch-1"),
            func_tool=ToolSet(tools=[_DummyTool("astr_kb_search")]),
        )
        attach_core_reply_wire_compaction(event, req_t3, config=config, runtime=runtime)
        proj_t3, stats_t3 = project_wire_messages(msgs_t3, event=event, req=req_t3)
        self.assertEqual(stats_t3.tool_results_condensed, 0)
        self.assertEqual(proj_t3[3].content, big_a)
        self.assertEqual(proj_t3[9].content, big_b)

        # Turn 5: 4 items crosses epoch threshold -> freezes all 4 in one batch
        call_c = ToolCall(id="call_c", function=ToolCall.FunctionBody(name="astr_kb_search", arguments="{}"))
        call_d = ToolCall(id="call_d", function=ToolCall.FunctionBody(name="astr_kb_search", arguments="{}"))
        msgs_t5 = [
            *msgs_t3,
            Message(role="assistant", content="嗯"),
            Message(role="user", content="查 C"),
            Message(role="assistant", content=None, tool_calls=[call_c]),
            Message(role="tool", tool_call_id="call_c", content="C" * 4000),
            Message(role="assistant", content="答 C"),
            Message(role="user", content="查 D"),
            Message(role="assistant", content=None, tool_calls=[call_d]),
            Message(role="tool", tool_call_id="call_d", content="D" * 4000),
            Message(role="assistant", content="答 D"),
            Message(role="user", content="下一轮"),
        ]
        req_t5 = NS(
            prompt="下一轮",
            conversation=NS(cid="cid-epoch-1"),
            func_tool=ToolSet(tools=[_DummyTool("astr_kb_search")]),
        )
        attach_core_reply_wire_compaction(event, req_t5, config=config, runtime=runtime)
        proj_t5, stats_t5 = project_wire_messages(msgs_t5, event=event, req=req_t5)
        self.assertEqual(stats_t5.tool_results_condensed, 4)

        # Turn 6: new 5th tool result stays raw while turns 1..4 stay frozen identically
        call_e = ToolCall(id="call_e", function=ToolCall.FunctionBody(name="astr_kb_search", arguments="{}"))
        big_e = "E" * 4000
        msgs_t6 = [
            *msgs_t5,
            Message(role="assistant", content="ok"),
            Message(role="user", content="查 E"),
            Message(role="assistant", content=None, tool_calls=[call_e]),
            Message(role="tool", tool_call_id="call_e", content=big_e),
            Message(role="assistant", content="答 E"),
            Message(role="user", content="继续"),
        ]
        req_t6 = NS(
            prompt="继续",
            conversation=NS(cid="cid-epoch-1"),
            func_tool=ToolSet(tools=[_DummyTool("astr_kb_search")]),
        )
        attach_core_reply_wire_compaction(event, req_t6, config=config, runtime=runtime)
        proj_t6, stats_t6 = project_wire_messages(msgs_t6, event=event, req=req_t6)
        self.assertEqual(stats_t6.tool_results_condensed, 4)
        self.assertEqual(proj_t6[3].content, proj_t5[3].content)
        self.assertEqual(proj_t6[-3].content, big_e)


class ImageEpochBatchFreezingTests(unittest.TestCase):
    def test_image_epoch_honors_total_limit_auto_attaches_sqlite_and_cleans_on_discard(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        storage = StorageRuntime.open(data_root=Path(folder.name), installation_id="inst-img-ep")
        self.addCleanup(storage.close)

        # Runtime auto-attaches storage_runtime from event's core.application.runtime!
        runtime = WireCompactionRuntime()
        policy = LayeredImageBudgetPolicy(enabled=True, active_image_limit=2, thumbnail_image_limit=2)
        event = _FakeEvent("qq:GroupMessage:g-img-epoch")
        event.set_extra(CORE_REPLY_CONTEXT_EXTRA, {"application": NS(runtime=storage), "prepared": {}})
        mark_managed_turn(event, channel="group", event_ref="ev-img")
        req = NS(prompt="继续", conversation=NS(cid="cid-img-1"), func_tool=ToolSet(tools=[]))

        # 4 image turns == total_image_limit(4): zero eviction yet
        messages_4 = [Message(role="system", content="sys")]
        for i in range(4):
            messages_4.append(
                Message(
                    role="user",
                    content=[
                        TextPart(text=f"图{i} [图片：测试图{i}]"),
                        ImageURLPart(image_url=ImageURLPart.ImageURL(url=_tiny_jpeg_data_url(i))),
                    ],
                )
            )
            messages_4.append(Message(role="assistant", content=f"看到了{i}"))
        messages_4.append(Message(role="user", content="继续"))

        proj_4, stats_4 = project_wire_messages(
            messages_4, event=event, req=req, compaction_runtime=runtime, layered_image_budget=policy,
        )
        self.assertEqual(stats_4.layered_images_evicted, 0)

        # 5th image crosses total_image_limit(4) -> advances Image Epoch in one batch to retain active_image_limit(2)
        messages_5 = [
            *messages_4[:-1],
            Message(
                role="user",
                content=[
                    TextPart(text="图4 [图片：测试图4]"),
                    ImageURLPart(image_url=ImageURLPart.ImageURL(url=_tiny_jpeg_data_url(4))),
                ],
            ),
            Message(role="assistant", content="看到了4"),
            Message(role="user", content="继续"),
        ]
        proj_5, stats_5 = project_wire_messages(
            messages_5, event=event, req=req, compaction_runtime=runtime, layered_image_budget=policy,
        )
        self.assertEqual(stats_5.layered_images_evicted, 3)

        # 6th image still fits unfrozen tail (2 + 1 <= 4) -> frozen prefix stays 100% byte-identical!
        messages_6 = [
            *messages_5[:-1],
            Message(
                role="user",
                content=[
                    TextPart(text="图5 [图片：测试图5]"),
                    ImageURLPart(image_url=ImageURLPart.ImageURL(url=_tiny_jpeg_data_url(5))),
                ],
            ),
            Message(role="assistant", content="看到了5"),
            Message(role="user", content="继续"),
        ]
        proj_6, _ = project_wire_messages(
            messages_6, event=event, req=req, compaction_runtime=runtime, layered_image_budget=policy,
        )
        self.assertEqual(proj_5[1].content, proj_6[1].content)

        # Fresh runtime after restart restores exact watermark from SQLite!
        runtime_restarted = WireCompactionRuntime()
        proj_5_restarted, _ = project_wire_messages(
            messages_5, event=event, req=req, compaction_runtime=runtime_restarted, layered_image_budget=policy,
        )
        self.assertEqual(proj_5[1].content, proj_5_restarted[1].content)

        # discard_scope deletes persisted SQLite watermark cleanly even on cold restart
        # (when runtime has NOT hydrated _epoch_watermarks in RAM yet)!
        before_rows = storage.read_all(
            "SELECT key FROM runtime_metadata WHERE key LIKE ?",
            (f"{WIRE_EPOCH_METADATA_NS}%",),
        )
        self.assertTrue(before_rows)
        runtime_cold = WireCompactionRuntime()
        runtime_cold.attach_storage_runtime(storage)
        runtime_cold.discard_scope("qq:GroupMessage:g-img-epoch")
        after_rows = storage.read_all(
            "SELECT key FROM runtime_metadata WHERE key LIKE ?",
            (f"{WIRE_EPOCH_METADATA_NS}%",),
        )
        self.assertEqual(after_rows, ())

    def test_image_epoch_live_tail_large_images_stay_byte_identical_between_checkpoints(self):
        runtime = WireCompactionRuntime()
        policy = LayeredImageBudgetPolicy(enabled=True, active_image_limit=2, thumbnail_image_limit=2)
        event = _FakeEvent("qq:GroupMessage:g-img-large")
        mark_managed_turn(event, channel="group", event_ref="ev-img-lg")
        req = NS(prompt="继续", conversation=NS(cid="cid-img-lg"), func_tool=ToolSet(tools=[]))

        def _turn_msgs(n_imgs: int):
            msgs = [Message(role="system", content="sys")]
            for i in range(n_imgs):
                msgs.append(
                    Message(
                        role="user",
                        content=[
                            TextPart(text=f"大图{i} [图片：清晰场景{i}]"),
                            ImageURLPart(image_url=ImageURLPart.ImageURL(url=_tiny_jpeg_data_url(i + 1, size=1200))),
                        ],
                    )
                )
                msgs.append(Message(role="assistant", content=f"看到了{i}"))
            msgs.append(Message(role="user", content="继续"))
            return msgs

        # Turn 5 crosses total_image_limit(4) -> freezes turns 0..2, keeps turns 3..4 in live_tail at uniform HD
        proj_5, stats_5 = project_wire_messages(
            _turn_msgs(5), event=event, req=req, compaction_runtime=runtime, layered_image_budget=policy,
        )
        self.assertEqual(stats_5.layered_images_evicted, 3)

        # Turn 6 adds 1 more live image (3 in live_tail <= 4): NO epoch advance -> live_tail historical
        # image proj_5[7] MUST stay 100% byte-identical (zero HD->thumbnail churn on default preserve=False)!
        proj_6, stats_6 = project_wire_messages(
            _turn_msgs(6), event=event, req=req, compaction_runtime=runtime, layered_image_budget=policy,
        )
        self.assertEqual(stats_6.layered_images_decayed, 0)
        self.assertEqual(proj_5[7].content, proj_6[7].content)
        self.assertEqual(proj_5[9].content, proj_6[9].content)

    def test_image_epoch_respects_32_limit_invariant_and_never_overshoots_total_image_limit(self):
        # 1. Legal high policy total_image_limit=32 (16+16) MUST NOT crash with ValueError!
        high_policy = LayeredImageBudgetPolicy(enabled=True, active_image_limit=16, thumbnail_image_limit=16)
        rt_high = WireCompactionRuntime()
        ev_high = _FakeEvent("qq:GroupMessage:g-img-high")
        mark_managed_turn(ev_high, channel="group", event_ref="ev-high")
        req_high = NS(prompt="hi", conversation=NS(cid="cid-high"), func_tool=ToolSet(tools=[]))
        msgs_high = [
            Message(role="system", content="sys"),
            Message(
                role="user",
                content=[
                    TextPart(text="图 [图片：清晰]"),
                    ImageURLPart(image_url=ImageURLPart.ImageURL(url=_tiny_jpeg_data_url(1))),
                ],
            ),
        ]
        proj_high, _ = project_wire_messages(
            msgs_high, event=ev_high, req=req_high, compaction_runtime=rt_high, layered_image_budget=high_policy,
        )
        self.assertEqual(len(proj_high), 2)

        # 2. Regular policy total_image_limit=4 MUST NEVER emit > 4 images in single-turn or multi-image bursts!
        policy4 = LayeredImageBudgetPolicy(enabled=True, active_image_limit=2, thumbnail_image_limit=2)
        def _count_out_images(wire_msgs):
            total = 0
            for m in wire_msgs:
                c = getattr(m, "content", None)
                if isinstance(c, list):
                    total += sum(1 for p in c if getattr(p, "type", None) == "image_url")
            return total

        # Scenario A: 1 history msg (4 imgs) + current msg (4 imgs) = 8 imgs -> capped <= 4
        rt_a = WireCompactionRuntime()
        ev_a = _FakeEvent("qq:GroupMessage:g-img-scA")
        mark_managed_turn(ev_a, channel="group", event_ref="ev-scA")
        msgs_a = [
            Message(role="system", content="sys"),
            Message(role="user", content=[TextPart(text="h"), *(ImageURLPart(image_url=ImageURLPart.ImageURL(url=_tiny_jpeg_data_url(i))) for i in range(4))]),
            Message(role="assistant", content="ok"),
            Message(role="user", content=[TextPart(text="c"), *(ImageURLPart(image_url=ImageURLPart.ImageURL(url=_tiny_jpeg_data_url(10 + i))) for i in range(4))]),
        ]
        proj_a, _ = project_wire_messages(
            msgs_a, event=ev_a, req=NS(prompt="c", conversation=NS(cid="cid-a"), func_tool=ToolSet(tools=[])),
            compaction_runtime=rt_a, layered_image_budget=policy4,
        )
        self.assertLessEqual(_count_out_images(proj_a), 4)

        # Scenario C: single-turn 8 images -> capped <= 4
        rt_c = WireCompactionRuntime()
        ev_c = _FakeEvent("qq:GroupMessage:g-img-scC")
        mark_managed_turn(ev_c, channel="group", event_ref="ev-scC")
        msgs_c = [
            Message(role="system", content="sys"),
            Message(role="user", content=[TextPart(text="burst"), *(ImageURLPart(image_url=ImageURLPart.ImageURL(url=_tiny_jpeg_data_url(20 + i))) for i in range(8))]),
        ]
        proj_c, _ = project_wire_messages(
            msgs_c, event=ev_c, req=NS(prompt="burst", conversation=NS(cid="cid-c"), func_tool=ToolSet(tools=[])),
            compaction_runtime=rt_c, layered_image_budget=policy4,
        )
        self.assertLessEqual(_count_out_images(proj_c), 4)

    def test_persisted_epoch_watermarks_prune_to_max_sessions(self):
        from companion_v2.conversation.wire_epoch_compaction import WireEpochWatermark
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        storage = StorageRuntime.open(data_root=Path(folder.name), installation_id="inst-prune")
        self.addCleanup(storage.close)
        runtime = WireCompactionRuntime(max_sessions=16)
        runtime.attach_storage_runtime(storage)
        for i in range(25):
            runtime.persist_epoch_watermark(f"qq:GroupMessage:g-{i}", WireEpochWatermark(tool_epoch_end=i))
        rows = storage.read_all(
            "SELECT key FROM runtime_metadata WHERE key LIKE ?",
            (f"{WIRE_EPOCH_METADATA_NS}%",),
        )
        self.assertLessEqual(len(rows), 16)


class StaticPrefixFreezeAndDedupTests(unittest.TestCase):
    def test_qzone_deferred_guidance_is_compact_pointer(self):
        self.assertGreater(len(CONVERSATION_GUIDANCE), 1200)
        self.assertLess(len(DEFERRED_CONVERSATION_GUIDANCE), 200)
        self.assertIn("qzone.post.publish", DEFERRED_CONVERSATION_GUIDANCE)

    def test_private_daily_scene_card_freezes_midday_outfit_and_invalidates_on_policy_revision(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        storage = StorageRuntime.open(data_root=Path(folder.name), installation_id="inst-pin")
        self.addCleanup(storage.close)
        cache = DailyPinnedHoistCache(runtime=storage)
        app = NS(runtime=storage, _daily_pinned_hoist_cache=cache)

        ctx_r1 = NS(
            key="priv-ctx-1",
            scope=NS(kind=ScopeKind.PRIVATE),
            role_binding=NS(role=NS(subject_id="role-alpha")),
            actor=NS(policy_revision=1),
        )
        prepared_morning = {
            "context": ctx_r1,
            "channel": "private",
            "daily_pin_date": "2026-12-29",
            "zone_c_format": "scene",
            "perception_context": '{"today_outfit":{"summary":"黑色针织衫"}}',
            "prompt_context_blocks": [
                {"title": "角色生活", "materials": [{"kind": "life", "content": "早上九点起床练琴"}]},
            ],
        }
        card1, _, _ = _resolve_daily_pinned_zone_b_card(prepared_morning, {"application": app})
        self.assertTrue(card1)

        # Midday diary/outfit changes stay pinned within the same policy_revision
        prepared_afternoon = {
            "context": ctx_r1,
            "channel": "private",
            "daily_pin_date": "2026-12-29",
            "zone_c_format": "scene",
            "perception_context": '{"today_outfit":{"summary":"米色风衣"}}',
            "prompt_context_blocks": [
                {"title": "角色生活", "materials": [{"kind": "life", "content": "下午去琴房排练"}]},
                {"title": "相处背景", "materials": [{"kind": "rel", "content": "关系融洽"}]},
            ],
        }
        card2, _, _ = _resolve_daily_pinned_zone_b_card(prepared_afternoon, {"application": app})
        self.assertEqual(card1, card2)

        # Policy revision bump invalidates stale card immediately so revoked/updated facts never persist
        ctx_r2 = NS(
            key="priv-ctx-1",
            scope=NS(kind=ScopeKind.PRIVATE),
            role_binding=NS(role=NS(subject_id="role-alpha")),
            actor=NS(policy_revision=2),
        )
        prepared_rev2 = {**prepared_afternoon, "context": ctx_r2}
        card_rev2, _, _ = _resolve_daily_pinned_zone_b_card(prepared_rev2, {"application": app})
        self.assertNotEqual(card1, card_rev2)
        self.assertIn("米色风衣", card_rev2)
        self.assertIn("关系融洽", card_rev2)

        # Fresh cache hydrated from SQLite after restart restores rev2 card
        cache_restarted = DailyPinnedHoistCache(runtime=storage)
        app_restarted = NS(runtime=storage, _daily_pinned_hoist_cache=cache_restarted)
        card_rev2_restarted, _, _ = _resolve_daily_pinned_zone_b_card(prepared_rev2, {"application": app_restarted})
        self.assertEqual(card_rev2, card_rev2_restarted)

    def test_group_network_daily_anchor_selects_active_regulars_then_sorts_by_id_and_honors_budget(self):
        doc = {
            "version": "relationships.group-network.v1",
            "members": {
                "00001": {"account_id": "00001", "aliases": [{"value": "潜水号"}], "message_count": 1, "active_days": 1},
                "30003": {"account_id": "30003", "aliases": [{"value": "丙"}], "message_count": 99, "active_days": 20},
                "20002": {"account_id": "20002", "aliases": [{"value": "乙"}], "message_count": 95, "active_days": 14},
                "10001": {"account_id": "10001", "aliases": [{"value": "甲"}], "message_count": 88, "active_days": 12},
            },
            "edges": {
                "20002|30003": {"a": "20002", "b": "30003", "relation": "很长很长的互动关系说明文本ABC", "count": 50},
                "10001|20002": {"a": "10001", "b": "20002", "relation": "斗嘴", "count": 12},
                "10001|30003": {"a": "10001", "b": "30003", "relation": "合奏搭档", "count": 8},
            },
            "updated_at": "2026-12-29T00:00:00+00:00",
        }
        # Selects top-2 by message_count (30003 & 20002), drops low-UID lurker 00001, then sorts chosen subset by ID
        anchor_top2, pairs_top2 = render_group_network_daily_anchor(doc, group_id="g1", max_members=2)
        self.assertNotIn("00001", anchor_top2)
        regular_line = next(ln for ln in anchor_top2.splitlines() if "常驻熟人" in ln)
        self.assertIn("20002", regular_line)
        self.assertIn("30003", regular_line)
        self.assertNotIn("10001", regular_line)
        self.assertLess(regular_line.index("20002"), regular_line.index("30003"))
        self.assertIn(("20002", "30003"), pairs_top2)

        # Tight max_total_chars=120 is genuinely enforced (not silently raised to 320)
        anchor_tight, pairs_tight = render_group_network_daily_anchor(
            doc, group_id="g1", max_total_chars=120, external_group_people_active=True,
        )
        self.assertLessEqual(len(anchor_tight), 120)
        for left, right in pairs_tight:
            self.assertIn(left, anchor_tight)
            self.assertIn(right, anchor_tight)

        anchor_dedup, _ = render_group_network_daily_anchor(
            doc, group_id="g1", external_group_people_active=True,
        )
        self.assertNotIn("常驻熟人", anchor_dedup)
        self.assertIn("10001(甲)", anchor_dedup)

    def test_schema_and_code_epoch_defaults_and_peer_bot_ids_are_aligned(self):
        import json
        from companion_v2.conversation.wire_epoch_compaction import (
            DEFAULT_TOOL_EPOCH_MIN_CHARS,
            DEFAULT_TOOL_EPOCH_MIN_ITEMS,
        )
        schema_path = Path(__file__).resolve().parents[1] / "_conf_schema.json"
        schema = json.loads(schema_path.read_text(encoding="utf-8"))
        rt_items = schema["runtime"]["items"]
        self.assertEqual(rt_items["tool_result_epoch_min_chars"]["default"], DEFAULT_TOOL_EPOCH_MIN_CHARS)
        self.assertEqual(rt_items["tool_result_epoch_min_items"]["default"], DEFAULT_TOOL_EPOCH_MIN_ITEMS)
        if "group_peer_bot_ids" in rt_items:
            self.assertEqual(rt_items["group_peer_bot_ids"]["default"], [])

        # MultiHostSettings.fingerprint stays invariant for empty/disabled compaction defaults (zero upgrade drift)
        from astrbot_host.multi_settings import MultiHostSettings
        from dataclasses import replace as dc_replace
        m_default = MultiHostSettings.parse({
            "multi_host": {
                "installation_id": "main",
                "targets": [{
                    "target_id": "t1",
                    "platform_id": "aiocqhttp",
                    "account_id": "100",
                    "bot_id": "b1",
                    "participant_id": "u1",
                }],
                "personas": [{
                    "bot_id": "b1",
                    "persona_id": "p1",
                    "role_id": "r1",
                }],
            }
        })
        m_zero_epoch = dc_replace(
            m_default,
            common=dc_replace(
                m_default.common,
                compaction=dc_replace(
                    m_default.common.compaction,
                    tool_result=dc_replace(
                        m_default.common.compaction.tool_result,
                        epoch_batch_min_chars=0,
                        epoch_batch_min_items=0,
                    ),
                ),
            ),
        )
        self.assertEqual(m_default.fingerprint, m_zero_epoch.fingerprint)

        # Enabled compaction with min_chars < 2000 also has zero fingerprint drift for default epoch=0
        m_small_min = MultiHostSettings.parse({
            "runtime": {
                "tool_result_compaction_enabled": True,
                "tool_result_compaction_min_chars": 1000,
            },
            "multi_host": {
                "installation_id": "main",
                "targets": [{
                    "target_id": "t1",
                    "platform_id": "aiocqhttp",
                    "account_id": "100",
                    "bot_id": "b1",
                    "participant_id": "u1",
                }],
                "personas": [{
                    "bot_id": "b1",
                    "persona_id": "p1",
                    "role_id": "r1",
                }],
            },
        })
        from companion_v2.execution.models import digest as _fp_digest
        from dataclasses import asdict as _dc_asdict
        legacy_small = _dc_asdict(m_small_min)
        for k in ("streaming", "segmentation", "forward_intake", "budget_soft"):
            legacy_small["common"].pop(k, None)
        legacy_small["common"]["compaction"]["tool_result"].pop("epoch_batch_min_chars", None)
        legacy_small["common"]["compaction"]["tool_result"].pop("epoch_batch_min_items", None)
        for k in ("voice_reply_enabled", "voice_reply_policy", "voice_singsing_enabled",
                  "additional_providers", "fallback_provider_id", "fallback_provider_ids",
                  "replacement_rules", "fallback_on_refusal"):
            legacy_small["common"].pop(k, None)
        legacy_small.pop("group_targets", None)
        legacy_small.pop("_role_aliases", None)
        legacy_small.pop("_legacy_group_delivery_shape", None)
        legacy_small.pop("_storage_installation_id", None)
        if m_small_min._legacy_group_delivery_shape:
            legacy_small.pop("group_delivery_mode", None)
        self.assertEqual(m_small_min.fingerprint, _fp_digest(legacy_small))

    def test_compact_growth_payload_strips_shells_and_sorts_deterministically(self):
        raw_a = {
            "schema": "v2",
            "updated_at": "2026-12-29T10:00:00Z",
            "goals": [
                {"id": "g2", "title": "练琴", "revision": 3, "empty": ""},
                {"id": "g1", "title": "早睡", "revision": 1},
            ],
        }
        raw_b = {
            "schema": "v2",
            "updated_at": "2026-12-29T15:00:00Z",
            "goals": [
                {"id": "g1", "title": "早睡", "revision": 2},
                {"id": "g2", "title": "练琴", "revision": 4},
            ],
        }
        self.assertEqual(compact_growth_payload_for_pin(raw_a), compact_growth_payload_for_pin(raw_b))
        self.assertNotIn("schema", compact_growth_payload_for_pin(raw_a))

    def test_image_epoch_enforces_total_limit_with_preserve_history_and_32_cap_alignment(self):
        from unittest.mock import patch

        with TemporaryDirectory() as tmp:
            st = StorageRuntime.open(data_root=Path(tmp), installation_id="inst-img-limit")
            try:
                rt = WireCompactionRuntime()
                rt.attach_storage_runtime(st)
                ev = _FakeEvent("qq:GroupMessage:g-img-limit")
                mark_managed_turn(ev, channel="group", event_ref="ev-img-limit")
                req = NS(prompt="当前四图", conversation=NS(cid="cid-img-limit"), func_tool=ToolSet(tools=[]))

                def _img_part(idx: int) -> ImageURLPart:
                    return ImageURLPart(image_url=ImageURLPart.ImageURL(url=_tiny_jpeg_data_url(idx)))

                # 1. preserve_history_images=True, total_image_limit=8: 5 hist imgs + 5 curr imgs ->
                #    total <= 8 AND ALL 5 current-turn user images MUST survive (older hist yields first)!
                msgs_5_5 = [
                    Message(role="system", content="sys"),
                    Message(role="user", content=[TextPart(text="历史五图"), *[_img_part(i) for i in range(5)]]),
                    Message(role="assistant", content="看到了"),
                    Message(role="user", content=[TextPart(text="当前五图"), *[_img_part(10 + i) for i in range(5)]]),
                ]
                policy8 = LayeredImageBudgetPolicy(enabled=True, active_image_limit=4, thumbnail_image_limit=4)
                projected, _ = project_wire_messages(
                    msgs_5_5,
                    event=ev,
                    req=req,
                    preserve_history_images=True,
                    layered_image_budget=policy8,
                    compaction_runtime=rt,
                    include_orphan_pairing=False,
                )
                per_msg_counts = [
                    sum(1 for p in m.content if isinstance(p, ImageURLPart))
                    if isinstance(m.content, list) else 0
                    for m in projected
                ]
                self.assertEqual(sum(per_msg_counts), 8)
                self.assertEqual(per_msg_counts[-1], 5)
                self.assertEqual(per_msg_counts[1], 3)

                # 2. Non-Epoch fallback with preserve_history_images=True and 1 hist msg (10 imgs) + curr (6 imgs):
                #    MUST enforce total_image_limit=8 (never 16!) while preserving all 6 current-turn images!
                msgs_10_6 = [
                    Message(role="system", content="sys"),
                    Message(role="user", content=[TextPart(text="历史十图"), *[_img_part(i) for i in range(10)]]),
                    Message(role="assistant", content="看到了"),
                    Message(role="user", content=[TextPart(text="当前六图"), *[_img_part(20 + i) for i in range(6)]]),
                ]
                proj_no_ep, _ = project_wire_messages(
                    msgs_10_6,
                    event=ev,
                    req=None,
                    preserve_history_images=True,
                    layered_image_budget=policy8,
                    compaction_runtime=None,
                    include_orphan_pairing=False,
                )
                no_ep_counts = [
                    sum(1 for p in m.content if isinstance(p, ImageURLPart))
                    if isinstance(m.content, list) else 0
                    for m in proj_no_ep
                ]
                self.assertLessEqual(sum(no_ep_counts), 8)
                self.assertEqual(no_ep_counts[-1], 6)

                # 3. active=20, thumb=20 (total=40 > 32): resolve_image_epoch_boundary MUST receive total_image_limit=32!
                seen_limits: list[int] = []
                import companion_v2.conversation.wire_epoch_compaction as wec

                real_resolve = wec.resolve_image_epoch_boundary

                def _spy_resolve(*args, **kwargs):
                    seen_limits.append(int(kwargs["total_image_limit"]))
                    return real_resolve(*args, **kwargs)

                policy40 = LayeredImageBudgetPolicy(enabled=True, active_image_limit=20, thumbnail_image_limit=20)
                req40 = NS(prompt="当前五图", conversation=NS(cid="cid-img-limit-40"), func_tool=ToolSet(tools=[]))
                with patch.object(wec, "resolve_image_epoch_boundary", side_effect=_spy_resolve):
                    project_wire_messages(
                        msgs_5_5,
                        event=ev,
                        req=req40,
                        layered_image_budget=policy40,
                        compaction_runtime=rt,
                        include_orphan_pairing=False,
                    )
                self.assertEqual(seen_limits, [32])
            finally:
                st.close()

    def test_tool_epoch_watermark_does_not_commit_when_condensation_raises(self):
        from unittest.mock import patch
        import astrbot_host.core_reply_wire_projection as wp

        with TemporaryDirectory() as tmp:
            st = StorageRuntime.open(data_root=Path(tmp), installation_id="inst-atomic")
            try:
                rt = WireCompactionRuntime()
                rt.attach_storage_runtime(st)
                tool_cfg = ToolCondenserConfig(
                    enabled=True,
                    threshold_chars=100,
                    epoch_batch_min_chars=100,
                    epoch_batch_min_items=1,
                )
                call = ToolCall(id="tc-fail", function=ToolCall.FunctionBody(name="web_search", arguments="{}"))
                body = [
                    Message(role="user", content="查一下"),
                    Message(role="assistant", content=None, tool_calls=[call]),
                    Message(role="tool", tool_call_id="tc-fail", content="x" * 500),
                    Message(role="assistant", content="好了"),
                ]
                reader = wp.CompanionReadToolResultTool(
                    _FakeEvent("qq:GroupMessage:g-atomic"), runtime=rt, session_key="s-atomic", request=None,
                )
                with patch.object(wp, "_condense_one_completed_text", side_effect=RuntimeError("boom")):
                    with self.assertRaises(RuntimeError):
                        wp._condense_completed_tool_results(
                            body, tool_cfg, rt, session_key="s-atomic", reader=reader,
                        )
                wm = rt.epoch_watermark_for("s-atomic")
                self.assertEqual(wm.tool_epoch_end, 0)
                self.assertEqual(wm.tool_epoch_advances, 0)
                # Fresh runtime reading SQLite must also see 0 (nothing persisted on failure!)
                rt2 = WireCompactionRuntime()
                rt2.attach_storage_runtime(st)
                wm2 = rt2.epoch_watermark_for("s-atomic")
                self.assertEqual(wm2.tool_epoch_end, 0)
            finally:
                st.close()

    def test_tool_epoch_rebase_commits_and_persists_reset_watermark(self):
        import astrbot_host.core_reply_wire_projection as wp
        from companion_v2.conversation.wire_epoch_compaction import WireEpochWatermark

        with TemporaryDirectory() as tmp:
            st = StorageRuntime.open(data_root=Path(tmp), installation_id="inst-rebase")
            try:
                rt = WireCompactionRuntime()
                rt.attach_storage_runtime(st)
                rt.persist_epoch_watermark(
                    "s-rebase",
                    WireEpochWatermark(tool_epoch_end=10, tool_epoch_advances=2),
                )
                tool_cfg = ToolCondenserConfig(
                    enabled=True,
                    threshold_chars=100,
                    epoch_batch_min_chars=15_000,
                    epoch_batch_min_items=4,
                )
                # Shortened body (5 < 10) with 1 candidate tool below epoch batch threshold
                # triggers rebase to tool_epoch_end=0 with freeze_end==0 and epoch_advanced==True
                call_rb = ToolCall(id="tc-rb", function=ToolCall.FunctionBody(name="web_search", arguments="{}"))
                short_body = [
                    Message(role="user", content="新话题"),
                    Message(role="assistant", content=None, tool_calls=[call_rb]),
                    Message(role="tool", tool_call_id="tc-rb", content="r" * 300),
                    Message(role="assistant", content="嗯嗯"),
                    Message(role="user", content="继续"),
                ]
                reader = wp.CompanionReadToolResultTool(
                    _FakeEvent("qq:GroupMessage:g-rebase"), runtime=rt, session_key="s-rebase", request=None,
                )
                wp._condense_completed_tool_results(
                    short_body, tool_cfg, rt, session_key="s-rebase", reader=reader,
                )
                self.assertEqual(rt.epoch_watermark_for("s-rebase").tool_epoch_end, 0)
                rt_fresh = WireCompactionRuntime()
                rt_fresh.attach_storage_runtime(st)
                self.assertEqual(rt_fresh.epoch_watermark_for("s-rebase").tool_epoch_end, 0)
            finally:
                st.close()

    def test_wire_epoch_sqlite_persistence_and_discard_never_block_running_event_loop(self):
        import asyncio
        from companion_v2.conversation.wire_epoch_compaction import WireEpochWatermark
        from companion_v2.storage.runtime import guard_main_thread_sync_sqlite

        async def _verify():
            with TemporaryDirectory() as tmp:
                st = StorageRuntime.open(data_root=Path(tmp), installation_id="inst-async-io")
                try:
                    rt = WireCompactionRuntime()
                    rt.attach_storage_runtime(st)
                    with guard_main_thread_sync_sqlite("raise"):
                        await rt.preload_epoch_watermark_async("qq:GroupMessage:g-async")
                        rt.persist_epoch_watermark(
                            "qq:GroupMessage:g-async",
                            WireEpochWatermark(tool_epoch_end=4, image_epoch_end=2),
                        )
                        await rt.flush_epoch_persistence(timeout=2.0)

                        rows_after_write = await asyncio.to_thread(
                            st.read_all,
                            "SELECT key FROM runtime_metadata WHERE key LIKE ?",
                            (f"{WIRE_EPOCH_METADATA_NS}%",),
                        )
                        self.assertEqual(len(rows_after_write), 1)

                        rt_cold = WireCompactionRuntime()
                        rt_cold.attach_storage_runtime(st)
                        wm_loaded = await rt_cold.preload_epoch_watermark_async("qq:GroupMessage:g-async")
                        self.assertEqual(wm_loaded.tool_epoch_end, 4)
                        self.assertEqual(wm_loaded.image_epoch_end, 2)

                        rt_cold.discard_scope("qq:GroupMessage:g-async")
                        await rt_cold.flush_epoch_persistence(timeout=2.0)

                        rows_after_discard = await asyncio.to_thread(
                            st.read_all,
                            "SELECT key FROM runtime_metadata WHERE key LIKE ?",
                            (f"{WIRE_EPOCH_METADATA_NS}%",),
                        )
                        self.assertEqual(rows_after_discard, ())

                        # In-flight pre-discard persist MUST NEVER resurrect stale tool_epoch_end
                        # even if a fresh watermark is immediately recreated in RAM after discard_scope!
                        sk_race = "qq:GroupMessage:g-async-race"
                        orig_run = rt_cold._run_storage_op_off_loop
                        held_fns: list = []

                        def _capture_first_persist(fn, *, label):
                            if label == "persist_watermark" and not held_fns:
                                held_fns.append(fn)
                                return True
                            return orig_run(fn, label=label)

                        rt_cold._run_storage_op_off_loop = _capture_first_persist
                        rt_cold.persist_epoch_watermark(
                            sk_race,
                            WireEpochWatermark(tool_epoch_end=10, tool_epoch_prefix_hash="stale"),
                        )
                        rt_cold._run_storage_op_off_loop = orig_run
                        rt_cold.discard_scope("qq:GroupMessage:g-async-race")
                        await rt_cold.flush_epoch_persistence(timeout=2.0)
                        fresh_wm = rt_cold.epoch_watermark_for(sk_race)
                        self.assertEqual(fresh_wm.tool_epoch_end, 0)
                        # Release the stale pre-discard persist closure now
                        await asyncio.to_thread(held_fns[0])
                        rows_after_race = await asyncio.to_thread(
                            st.read_all,
                            "SELECT key FROM runtime_metadata WHERE key LIKE ?",
                            (f"{WIRE_EPOCH_METADATA_NS}%",),
                        )
                        self.assertEqual(rows_after_race, ())
                finally:
                    st.close()

        asyncio.run(_verify())


if __name__ == "__main__":
    unittest.main()
