"""Layer 2 deep regression tests for QQ merged-forward card self-healing.

Covers all 5 core Layer 2 capabilities without depending on AstrBot Core patches:
1. Top-level & nested forward shapes (Forward/Node/Nodes, Json multimsg, Xml
   viewMultiMsg, vanilla Core Unknown downgrades, CQ codes, ARK card previews).
2. Protocol robustness (self_id routing, negative signed int IDs, resid/res_id
   probing, 2-4 level nested recursion, cycle guard, MAX_NESTED_RPC_FETCHES).
3. Shared cache anti-pollution & automatic v2 upgrade from degraded external
   caches (e.g. memory_companion), plus zero-RPC reuse for v2-tagged caches.
4. Forward embedded image multimodal delivery (sub_type=1 stickers, mface URLs,
   bare MD5 get_image resolution with self_id, bounded safe local temp
   materialization tracked via event.track_temporary_local_file).
5. Private debounce coalescing (text-before-card & card-before-text, header
   preservation on single/multi-card merges, non-polluting debounce placeholders).
"""

from __future__ import annotations

import base64
import io
import json
from pathlib import Path
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock

from PIL import Image as PILImage

from astrbot_host.core_reply_forward_cards import (
    forward_image_temp_root,
    parse_card_json,
    parse_card_xml,
    verified_materialized_image_path,
)
from astrbot_host.core_reply_forwards import (
    FORWARD_DEBOUNCE_PLACEHOLDER,
    FORWARD_EXTRACTOR_CAPABILITY,
    MATERIALIZED_FORWARD_IMAGES_EXTRA,
    MAX_CORE_FORWARD_IMAGES,
    MAX_NESTED_RPC_FETCHES,
    PARSED_FORWARDS_EXTRA,
    await_event_forwards_parsed,
    claim_core_reply_forward_injection,
    coalesce_debounced_forwards,
    describe_forward_debounce_entries,
    describe_forward_debounce_entry,
    ensure_event_forwards_parsed,
    event_has_top_level_forwards,
    extract_private_debounce_input,
    format_forward_debounce_combined_text,
    get_parsed_forwards,
    inject_core_reply_forwards,
    materialize_forward_images,
    merge_parsed_forward_payloads,
    needs_forward_cache_upgrade,
    parse_event_forwards,
    prepare_and_inject_core_reply_forwards,
    prepare_forward_only_request,
    top_level_forward_components,
    _fetch_forward_nodes,
)
from companion_v2.conversation.forwards.models import ForwardIntakePolicy


def _png_bytes(color=(220, 80, 40), size=(16, 16)) -> bytes:
    buf = io.BytesIO()
    PILImage.new("RGB", size, color).save(buf, format="PNG")
    return buf.getvalue()


def _make_event(
    parts,
    *,
    message_str="",
    message_id="-2066291913",
    self_id="10086",
    scene="FriendMessage",
    call_action=None,
    raw_message=None,
    created_at=1_700_000_000.0,
    platform="aiocqhttp",
    group_id=None,
):
    extra: dict = {}
    tracked_files: list[str] = []
    bot = NS(api=NS(call_action=call_action)) if call_action is not None else None
    raw = raw_message if raw_message is not None else {"post_type": "message", "self_id": self_id}
    event = NS(
        platform_meta=NS(id="qq-main", name=platform),
        message_obj=NS(
            type=NS(value=scene),
            message=list(parts),
            message_id=message_id,
            message_str=message_str,
            raw_message=raw,
            self_id=self_id,
            group_id=group_id,
            sender=NS(user_id="200", nickname="测试好友"),
        ),
        message_str=message_str,
        created_at=created_at,
        unified_msg_origin=f"qq-main:{scene}:{'900' if group_id else '200'}",
        bot=bot,
        extra=extra,
        tracked_files=tracked_files,
        get_platform_name=lambda: platform,
        get_platform_id=lambda: "qq-main",
        get_self_id=lambda: str(self_id) if self_id is not None else "",
    )
    event.get_extra = lambda key, default=None: extra.get(key, default)
    event.set_extra = lambda key, value: extra.__setitem__(key, value)
    event.track_temporary_local_file = lambda path: tracked_files.append(path)
    return event


def _node(sender_name, segments, *, user_id="300", ts=1_700_000_100):
    return {
        "type": "node",
        "data": {
            "sender": {"user_id": user_id, "nickname": sender_name},
            "time": ts,
            "message": segments,
        },
    }


def _fake_native_context():
    conversation = NS(cid="conv-test-fwd", history="[]")
    conv_mgr = NS(
        get_curr_conversation_id=AsyncMock(return_value="conv-test-fwd"),
        get_conversation=AsyncMock(return_value=conversation),
        new_conversation=AsyncMock(return_value="conv-test-fwd"),
    )
    return NS(conversation_manager=conv_mgr)


class ForwardTopLevelAndProtocolTests(unittest.IsolatedAsyncioTestCase):
    async def test_top_level_json_multimsg_and_vanilla_unknown_xml_or_forward_all_admitted(self):
        multimsg_json = json.dumps(
            {
                "app": "com.tencent.multimsg",
                "config": {"forward": 1},
                "meta": {
                    "detail": {
                        "resid": "res-top-json-1",
                        "source": "项目群的聊天记录",
                        "news": [{"text": "甲: 计划提前"}, {"text": "乙: 明白"}],
                        "summary": "查看2条转发消息",
                    }
                },
            },
            ensure_ascii=False,
        )
        xml_card = (
            "<?xml version='1.0' encoding='UTF-8'?>"
            '<msg serviceID="35" action="viewMultiMsg" brief="[聊天记录]" m_resid="res-top-xml-1">'
            "<item><title>群聊的聊天记录</title><title>丙: 周末聚餐</title>"
            "<summary>查看1条转发消息</summary></item><source name=\"聊天记录\"/></msg>"
        )

        rpc_log = []

        async def call_action(action, **params):
            rpc_log.append((action, dict(params)))
            fid = params.get("id") or params.get("message_id") or params.get("resid")
            if fid == "res-top-json-1":
                return {"data": {"messages": [_node("甲", [{"type": "text", "data": {"text": "顶层JSON已展开"}}])]}}
            if fid == "res-top-xml-1":
                return {"data": {"messages": [_node("丙", [{"type": "text", "data": {"text": "顶层XML已展开"}}])]}}
            if fid == "res-unknown-fwd":
                return {"data": {"messages": [_node("丁", [{"type": "text", "data": {"text": "Unknown转发已恢复"}}])]}}
            return {}

        # Case 1: Top-level Comp.Json(com.tencent.multimsg)
        ev_json = _make_event([NS(type="Json", data=multimsg_json)], message_id="m-json", call_action=call_action)
        self.assertTrue(event_has_top_level_forwards(ev_json))
        self.assertEqual(len(top_level_forward_components(ev_json)), 1)
        deb_json = extract_private_debounce_input(ev_json)
        self.assertIsNotNone(deb_json)
        self.assertTrue(deb_json.has_forward)
        parsed_json = await parse_event_forwards(ev_json)
        self.assertEqual(parsed_json["extractor_capabilities"], FORWARD_EXTRACTOR_CAPABILITY)
        self.assertIn("顶层JSON已展开", parsed_json["combined_text"])
        self.assertTrue(await prepare_forward_only_request(ev_json, native_context=_fake_native_context()))
        self.assertIsNotNone(ev_json.get_extra("provider_request"))

        # Case 2: Vanilla Core Unknown downgrade backed by raw XML(viewMultiMsg)
        ev_xml_unknown = _make_event(
            [NS(type="Unknown", text="[Unsupported message segment]")],
            message_id="m-xml-unk",
            raw_message={
                "self_id": "10086",
                "message": [{"type": "xml", "data": {"data": xml_card}}],
            },
            call_action=call_action,
        )
        self.assertTrue(event_has_top_level_forwards(ev_xml_unknown))
        deb_xml = extract_private_debounce_input(ev_xml_unknown)
        self.assertIsNotNone(deb_xml)
        self.assertTrue(deb_xml.has_forward)
        parsed_xml = await parse_event_forwards(ev_xml_unknown)
        self.assertIn("顶层XML已展开", parsed_xml["combined_text"])

        # Case 3: Vanilla Core Unknown downgrade backed by raw forward(res_id=...)
        ev_fwd_unknown = _make_event(
            [NS(type="Plain", text="帮我看下"), NS(type="Unknown", text="[Unsupported message segment]")],
            message_str="帮我看下",
            message_id="m-fwd-unk",
            raw_message={
                "self_id": "10086",
                "message": [
                    {"type": "text", "data": {"text": "帮我看下"}},
                    {"type": "forward", "data": {"res_id": "res-unknown-fwd"}},
                ],
            },
            call_action=call_action,
        )
        deb_fwd_unk = extract_private_debounce_input(ev_fwd_unknown)
        self.assertIsNotNone(deb_fwd_unk)
        self.assertEqual(deb_fwd_unk.plain_text, "帮我看下")
        self.assertTrue(deb_fwd_unk.has_forward)
        parsed_unk = await parse_event_forwards(ev_fwd_unknown)
        self.assertIn("Unknown转发已恢复", parsed_unk["combined_text"])

        # Case 4: Vanilla Pydantic Forward stripped inline content -> recovered from raw_message["message"] with 0 RPC!
        rpc_zero = AsyncMock(side_effect=AssertionError("inline content recovered from raw_message needs 0 RPC"))
        ev_inline_raw = _make_event(
            [NS(type="Forward", id="fwd-inline-stripped")],
            message_id="m-inline",
            raw_message={
                "self_id": "10086",
                "message": [{
                    "type": "forward",
                    "data": {
                        "id": "fwd-inline-stripped",
                        "content": [_node("内联好友", [{"type": "text", "data": {"text": "来自raw内联正文"}}])],
                    },
                }],
            },
            call_action=rpc_zero,
        )
        parsed_inline = await parse_event_forwards(ev_inline_raw)
        self.assertIn("来自raw内联正文", parsed_inline["combined_text"])
        rpc_zero.assert_not_awaited()

        # Case 5: Ordinary non-multimsg Json card is NOT misclassified as forward.
        ordinary_json = json.dumps({"app": "com.tencent.structmsg", "prompt": "[分享] 新闻"}, ensure_ascii=False)
        ev_ordinary = _make_event([NS(type="Json", data=ordinary_json)], message_id="m-ord")
        self.assertFalse(event_has_top_level_forwards(ev_ordinary))
        self.assertIsNone(extract_private_debounce_input(ev_ordinary))

        # Every RPC included self_id routing parameter!
        self.assertTrue(rpc_log)
        for _act, params in rpc_log:
            self.assertEqual(params.get("self_id"), "10086")

    async def test_fetch_forward_nodes_probes_self_id_negative_signed_int_and_resid_aliases(self):
        # Negative signed int: tries integer message_id first, injects self_id.
        neg_calls = []

        async def neg_rpc(action, **params):
            neg_calls.append(dict(params))
            if params.get("id") == -2066291913 and params.get("self_id") == 999001:
                return {"data": {"messages": [_node("负数ID", [{"type": "text", "data": {"text": "ok"}}])]}}
            return {}

        nodes = await _fetch_forward_nodes(
            neg_rpc,
            "-2066291913",
            self_id=999001,
            fetch_timeout=2.0,
            deadline=10.0,
            clock=lambda: 0.0,
        )
        self.assertIsNotNone(nodes)
        self.assertEqual(neg_calls[0], {"self_id": 999001, "message_id": -2066291913})
        self.assertEqual(neg_calls[1], {"self_id": 999001, "id": -2066291913})

        # Non-numeric resid: probes id -> message_id -> resid -> res_id with self_id.
        res_calls = []

        async def resid_rpc(action, **params):
            res_calls.append(dict(params))
            if params.get("res_id") == "b64_resid_token_xyz":
                return {"messages": [_node("ResId", [{"type": "text", "data": {"text": "hit"}}])]}
            return {}

        nodes2 = await _fetch_forward_nodes(
            resid_rpc,
            "b64_resid_token_xyz",
            self_id="10086",
            fetch_timeout=2.0,
            deadline=10.0,
            clock=lambda: 0.0,
        )
        self.assertIsNotNone(nodes2)
        self.assertEqual(
            res_calls,
            [
                {"self_id": "10086", "id": "b64_resid_token_xyz"},
                {"self_id": "10086", "message_id": "b64_resid_token_xyz"},
                {"self_id": "10086", "resid": "b64_resid_token_xyz"},
                {"self_id": "10086", "res_id": "b64_resid_token_xyz"},
            ],
        )


class ForwardNestedXmlJsonAndCycleTests(unittest.IsolatedAsyncioTestCase):
    async def test_four_level_nested_xml_json_cq_recursion_and_depth_limit_with_lossless_preview(self):
        xml_l1 = (
            '<msg serviceID="35" action="viewMultiMsg" brief="[聊天记录]" m_resid="res-L1">'
            "<item><title>一层群聊记录</title><title>一层预览: 备选摘要</title>"
            "<summary>查看2条转发消息</summary></item><source name=\"聊天记录\"/></msg>"
        )
        json_l2 = json.dumps(
            {
                "app": "com.tencent.multimsg",
                "meta": {
                    "detail": {
                        "resid": "res-L2",
                        "source": "二层子记录",
                        "news": [{"text": "二层预览甲"}],
                        "summary": "查看1条转发消息",
                    }
                },
            },
            ensure_ascii=False,
        )
        xml_l3_cq = (
            '<msg serviceID="35" action="viewMultiMsg" m_fileName="MultiMsg_L3">'
            "<item><title>三层子记录</title><title>三层预览乙</title>"
            "<summary>查看1条转发消息</summary></item></msg>"
        )
        json_l4_over_depth = json.dumps(
            {
                "app": "com.tencent.multimsg",
                "meta": {
                    "detail": {
                        "resid": "res-L4-should-not-fetch",
                        "source": "四层超深记录",
                        "news": [{"text": "超深保留摘要A"}, {"text": "超深保留摘要B"}],
                        "summary": "查看2条转发消息",
                    }
                },
            },
            ensure_ascii=False,
        )

        fetched = []

        async def call_action(action, **params):
            fid = str(params.get("id") or params.get("message_id") or "")
            fetched.append(fid)
            if fid == "res-L0":
                return {"messages": [_node("L0成员", [{"type": "xml", "data": {"data": xml_l1}}])]}
            if fid == "res-L1":
                return {"messages": [_node("L1成员", [{"type": "json", "data": {"data": json_l2}}])]}
            if fid == "res-L2":
                # Level 2 embeds Level 3 via CQ xml code!
                return {"messages": [_node("L2成员", f"看这条 [CQ:xml,data={xml_l3_cq}]")]}
            if fid == "MultiMsg_L3":
                # Level 3 (depth=3) embeds Level 4 (depth=4 >= max_depth=4) -> must NOT fetch L4, keep preview!
                return {
                    "messages": [
                        _node(
                            "L3成员",
                            [
                                {"type": "text", "data": {"text": "三层真实正文"}},
                                {"type": "json", "data": {"data": json_l4_over_depth}},
                            ],
                        )
                    ]
                }
            raise AssertionError(f"unexpected fetch: {fid}")

        event = _make_event([NS(type="Forward", id="res-L0")], call_action=call_action)
        parsed = await parse_event_forwards(event, policy=ForwardIntakePolicy(max_depth=4, parse_nested=True))
        self.assertIsNotNone(parsed)
        self.assertEqual(fetched, ["res-L0", "res-L1", "res-L2", "MultiMsg_L3"])
        text = parsed["combined_text"]
        self.assertIn("L0成员", text)
        self.assertIn("L1成员", text)
        self.assertIn("L2成员", text)
        self.assertIn("三层真实正文", text)
        # Depth-4 exceeded max_depth=4 -> lossless preview preserved + depth marker, zero L4 RPC!
        self.assertIn("超深保留摘要A / 超深保留摘要B", text)
        self.assertIn("已达最大深度", text)
        self.assertTrue(parsed["truncated"])

    async def test_piggyback_xml_and_json_without_resid_or_failed_rpc_degrade_losslessly_and_block_xxe(self):
        # Exact reproduction of SnowLuma piggyback downgrade (#321):
        # XML serviceID="35" with missing m_resid (or failing m_fileName) + unescaped '&' in title!
        xml_no_resid = (
            "<?xml version='1.0' encoding='UTF-8'?>"
            '<msg serviceID="35" action="viewMultiMsg" brief="[聊天记录]">'
            "<item><title>技术群的聊天记录</title>"
            "<title>张三: R&D 方案已敲定，明天上午联调</title>"
            "<title>李四: [图片] 流程图在这里</title>"
            "<summary>查看2条转发消息</summary></item>"
            '<source name="聊天记录"/></msg>'
        )
        json_rpc_fails = json.dumps(
            {
                "app": "com.tencent.multimsg",
                "meta": {
                    "detail": {
                        "resid": "res-expired-piggyback",
                        "source": "好友A和好友B的聊天记录",
                        "news": [
                            {"text": "好友A: 周五去看展吗"},
                            {"text": "好友B: [图片] 票买好了"},
                        ],
                        "summary": "查看2条转发消息",
                    }
                },
            },
            ensure_ascii=False,
        )
        ark_rich_json = json.dumps(
            {
                "app": "com.tencent.miniapp_01",
                "prompt": "[QQ小程序] 哔哩哔哩",
                "meta": {
                    "detail_1": {
                        "title": "哔哩哔哩",
                        "desc": "十分钟看懂量子计算核心原理",
                    }
                },
            },
            ensure_ascii=False,
        )
        xxe_xml = (
            '<?xml version="1.0"?>'
            '<!DOCTYPE foo [<!ENTITY xxe SYSTEM "file:///etc/passwd">]>'
            '<msg serviceID="35"><item><title>&xxe;</title></item></msg>'
        )

        rpc_calls = []

        async def call_action(action, **params):
            fid = str(params.get("id") or params.get("message_id") or params.get("resid") or params.get("res_id") or "")
            rpc_calls.append(fid)
            if fid == "res-outer":
                return {
                    "messages": [
                        _node("转发者1", [{"type": "xml", "data": {"data": xml_no_resid}}]),
                        _node("转发者2", [{"type": "json", "data": {"data": json_rpc_fails}}]),
                        _node("转发者3", [{"type": "json", "data": {"data": ark_rich_json}}]),
                        _node("转发者4", [{"type": "xml", "data": {"data": xxe_xml}}]),
                    ]
                }
            # Simulate piggyback sub-card not fetchable via get_forward_msg
            return {"status": "failed", "retcode": 1200, "data": None}

        event = _make_event([NS(type="Forward", id="res-outer")], call_action=call_action)
        parsed = await parse_event_forwards(event)
        text = parsed["combined_text"]

        # Never collapses to bare "[卡片消息]" for XML/JSON multimsg or rich ARK cards!
        self.assertIn("技术群的聊天记录", text)
        self.assertIn("R&D 方案已敲定", text)
        self.assertIn("查看2条转发消息", text)
        self.assertIn("好友A和好友B的聊天记录", text)
        self.assertIn("周五去看展吗", text)
        self.assertIn("好友B: [图片] 票买好了", text)
        self.assertIn("十分钟看懂量子计算核心原理", text)
        # XXE payload is cleanly neutralized (never expanded, never crashes).
        self.assertNotIn("root:", text)
        self.assertFalse(parse_card_xml(xxe_xml).is_multimsg)
        self.assertEqual(parse_card_json(ark_rich_json).is_multimsg, False)

    async def test_cycle_guard_and_max_nested_rpc_fetches_cap_prevent_loops_and_storms(self):
        # Cycle: A -> B -> A via XML m_resid and forward resid alias
        cycle_calls = []

        async def cycle_rpc(action, **params):
            fid = str(params.get("id") or params.get("message_id") or "")
            cycle_calls.append(fid)
            if fid == "cyc-A":
                return {"messages": [_node("A", [{"type": "forward", "data": {"res_id": "cyc-B"}}])]}
            if fid == "cyc-B":
                xml_back = '<msg serviceID="35" action="viewMultiMsg" m_resid="cyc-A"><item><title>回到A</title></item></msg>'
                return {"messages": [_node("B", [{"type": "xml", "data": {"data": xml_back}}])]}
            return {}

        ev_cyc = _make_event([NS(type="Forward", id="cyc-A")], call_action=cycle_rpc)
        parsed_cyc = await parse_event_forwards(ev_cyc, policy=ForwardIntakePolicy(max_depth=4))
        self.assertEqual(cycle_calls, ["cyc-A", "cyc-B"])
        self.assertIn("[嵌套合并转发未重复展开]", parsed_cyc["combined_text"])

        # Storm: 12 nested XML sub-cards in one outer node -> capped strictly at MAX_NESTED_RPC_FETCHES (8),
        # while the remaining 4 degrade cleanly to their XML preview!
        storm_calls = []

        async def storm_rpc(action, **params):
            fid = str(params.get("id") or params.get("message_id") or "")
            storm_calls.append(fid)
            if fid == "storm-root":
                segs = [
                    {
                        "type": "xml",
                        "data": {
                            "data": (
                                f'<msg serviceID="35" action="viewMultiMsg" m_resid="sub-{i}">'
                                f"<item><title>子卡{i}预览</title></item></msg>"
                            )
                        },
                    }
                    for i in range(MAX_NESTED_RPC_FETCHES + 4)
                ]
                return {"messages": [_node("轰炸者", segs)]}
            return {"messages": [_node(f"成员{fid}", [{"type": "text", "data": {"text": f"展开-{fid}"}}])]}

        ev_storm = _make_event([NS(type="Forward", id="storm-root")], call_action=storm_rpc)
        parsed_storm = await parse_event_forwards(ev_storm, policy=ForwardIntakePolicy(max_nodes=100, max_depth=4))
        # 1 root fetch + exactly MAX_NESTED_RPC_FETCHES nested fetches
        self.assertEqual(len(storm_calls), 1 + MAX_NESTED_RPC_FETCHES)
        self.assertIn(f"展开-sub-{MAX_NESTED_RPC_FETCHES - 1}", parsed_storm["combined_text"])
        self.assertIn(f"子卡{MAX_NESTED_RPC_FETCHES}预览", parsed_storm["combined_text"])
        self.assertTrue(parsed_storm["truncated"])


class ForwardCacheUpgradeAndIncidentTests(unittest.IsolatedAsyncioTestCase):
    async def test_mc_degraded_cache_auto_upgrades_and_v2_cache_reuses_with_zero_rpc(self):
        # Exact reproduction of #321 10:12 production incident:
        # 1) User sends 3-char comment first (plain text), then forwards group card (negative message_id).
        # 2) memory_companion (priority=1000) runs BEFORE PC and pollutes _astrbot_parsed_forwards with
        #    headless summary where nested XML sub-card collapsed to "[卡片消息]".
        nested_xml = (
            '<msg serviceID="35" action="viewMultiMsg" brief="[聊天记录]">'
            "<item><title>内部讨论记录</title>"
            "<title>群友1: 新版本周四上线</title>"
            "<title>群友2: 收到，我来盯灰度</title>"
            "<summary>查看2条转发消息</summary></item>"
            '<source name="聊天记录"/></msg>'
        )
        rpc_calls = []

        async def call_action(action, **params):
            rpc_calls.append((action, dict(params)))
            return {
                "data": {
                    "messages": [
                        _node("群友A", [{"type": "xml", "data": {"data": nested_xml}}]),
                        _node("群友B", [{"type": "text", "data": {"text": "太棒了终于定下来了"}}]),
                        _node("群友C", [{"type": "text", "data": {"text": "辛苦大家啦"}}]),
                    ]
                }
            }

        ev_text = _make_event(
            [NS(type="Plain", text="你看这")],
            message_str="你看这",
            message_id="100501",
            created_at=1_700_000_000.0,
        )
        ev_card = _make_event(
            [NS(type="Forward", id="64char_resid_prod_incident")],
            message_str="",
            message_id="-2066291913",
            call_action=call_action,
            created_at=1_700_000_000.4,
        )

        # MC writes degraded cache without extractor_capabilities and without card header!
        mc_polluted_cache = {
            "version": 1,
            "source": "memory_companion",
            "cards": [{
                "forward_id": "64char_resid_prod_incident",
                "message_id": "-2066291913",
                "node_count": 3,
                "truncated": False,
                "summary_text": "群友A: [卡片消息]\n群友B: 太棒了终于定下来了\n群友C: 辛苦大家啦",
                "image_urls": [],
                "fallback": False,
            }],
            "combined_text": "[合并转发聊天记录(3条)]\n群友A: [卡片消息]\n群友B: 太棒了终于定下来了\n群友C: 辛苦大家啦",
            "total_nodes": 3,
            "image_urls": [],
            "truncated": False,
        }
        ev_card.set_extra(PARSED_FORWARDS_EXTRA, mc_polluted_cache)
        self.assertTrue(needs_forward_cache_upgrade(mc_polluted_cache))

        # ensure_event_forwards_parsed starts background upgrade task instead of blindly trusting MC!
        task = ensure_event_forwards_parsed(ev_card)
        self.assertIsNotNone(task)

        # Coalesce "先话后卡" (text arrived first, card arrived second -> card is winning_event)
        merged = await coalesce_debounced_forwards(
            ev_card,
            ((ev_text, "你看这", ev_text.created_at), (ev_card, "", ev_card.created_at)),
        )
        self.assertIsNotNone(merged)
        self.assertEqual(len(rpc_calls), 1)
        self.assertEqual(merged["extractor_capabilities"], FORWARD_EXTRACTOR_CAPABILITY)
        self.assertIn("[合并转发聊天记录 · 共3条]", merged["combined_text"])
        self.assertIn("新版本周四上线", merged["combined_text"])
        self.assertIn("收到，我来盯灰度", merged["combined_text"])
        self.assertNotIn(": [卡片消息]", merged["combined_text"])

        # Written back to _astrbot_parsed_forwards with v2 capability -> subsequent calls make 0 RPC!
        written = get_parsed_forwards(ev_card)
        self.assertIsNotNone(written)
        self.assertFalse(needs_forward_cache_upgrade(written))
        again = await parse_event_forwards(ev_card)
        again2 = await await_event_forwards_parsed(ev_card)
        self.assertIs(again, written)
        self.assertIs(again2, written)
        self.assertEqual(len(rpc_calls), 1)

    async def test_failed_upgrade_rpc_never_clobbers_existing_valid_external_cache(self):
        async def broken_rpc(action, **params):
            raise RuntimeError("backend temporarily unavailable")

        ev = _make_event([NS(type="Forward", id="fwd-keep-ext")], call_action=broken_rpc)
        ext_cache = {
            "version": 1,
            "source": "memory_companion",
            "cards": [{
                "forward_id": "fwd-keep-ext",
                "message_id": "m-ext",
                "node_count": 1,
                "truncated": False,
                "summary_text": "好友甲: 还能看到的外部正文",
                "image_urls": [],
                "fallback": False,
            }],
            "combined_text": "好友甲: 还能看到的外部正文",
            "total_nodes": 1,
            "image_urls": [],
            "truncated": False,
        }
        ev.set_extra(PARSED_FORWARDS_EXTRA, ext_cache)

        result = await parse_event_forwards(ev)
        self.assertIs(result, ext_cache)
        self.assertIn("还能看到的外部正文", result["combined_text"])

    async def test_fallback_true_external_cache_upgrades_via_await_event_forwards_parsed(self):
        async def ok_rpc(action, **params):
            return {"messages": [_node("恢复者", [{"type": "text", "data": {"text": "升级恢复成功"}}])]}

        ev = _make_event([NS(type="Forward", id="fwd-fb")], call_action=ok_rpc)
        ev.set_extra(PARSED_FORWARDS_EXTRA, {
            "version": 1,
            "source": "memory_companion",
            "cards": [{
                "forward_id": "fwd-fb",
                "message_id": "m-fb",
                "node_count": 0,
                "truncated": False,
                "summary_text": "[合并转发聊天记录（未能拉取详情）]",
                "image_urls": [],
                "fallback": True,
            }],
            "combined_text": "[合并转发聊天记录（未能拉取详情）]",
            "total_nodes": 0,
            "image_urls": [],
            "truncated": False,
        })
        upgraded = await await_event_forwards_parsed(ev)
        self.assertEqual(upgraded["extractor_capabilities"], FORWARD_EXTRACTOR_CAPABILITY)
        self.assertIn("升级恢复成功", upgraded["combined_text"])
        self.assertFalse(upgraded["cards"][0]["failed"])


class ForwardEmbeddedImagesAndMaterializationTests(unittest.IsolatedAsyncioTestCase):
    async def test_stickers_mface_and_bare_md5_get_image_materialize_safely_and_track_cleanup(self):
        md5_name = "a1b2c3d4e5f60718293a4b5c6d7e8f90.png"
        png_a = _png_bytes((255, 0, 0))
        png_b = _png_bytes((0, 255, 0))
        png_c = _png_bytes((0, 0, 255))
        png_inline = _png_bytes((120, 120, 0))
        inline_b64 = "base64://" + base64.b64encode(png_inline).decode("ascii")

        get_image_calls = []

        async def call_action(action, **params):
            if action == "get_forward_msg":
                return {
                    "messages": [
                        _node(
                            "图友",
                            [
                                {"type": "image", "data": {"url": "https://img.example.com/sticker.png", "sub_type": 1}},
                                {"type": "mface", "data": {"summary": "开心", "url": "https://img.example.com/mface.png"}},
                                {"type": "image", "data": {"file": md5_name}},
                                {"type": "image", "data": {"file": r"C:\Windows\win.ini"}},
                                {"type": "image", "data": {"file": inline_b64}},
                            ],
                        )
                    ]
                }
            if action == "get_image":
                get_image_calls.append(dict(params))
                if params.get("file") == md5_name and params.get("self_id") == "10086":
                    return {"data": {"url": "https://img.example.com/resolved_md5.png"}}
            return {}

        event = _make_event([NS(type="Forward", id="fwd-imgs")], self_id="10086", call_action=call_action)
        parsed = await parse_event_forwards(event)
        self.assertIsNotNone(parsed)
        self.assertEqual(len(get_image_calls), 1)
        self.assertEqual(get_image_calls[0], {"self_id": "10086", "file": md5_name})
        self.assertEqual(
            parsed["image_urls"],
            [
                "https://img.example.com/sticker.png",
                "https://img.example.com/mface.png",
                "https://img.example.com/resolved_md5.png",
                inline_b64,
            ],
        )

        # Materialize safely with injected fetcher -> temp files written inside companion_forward_images
        # and registered via event.track_temporary_local_file!
        by_url = {
            "https://img.example.com/sticker.png": png_a,
            "https://img.example.com/mface.png": png_b,
            "https://img.example.com/resolved_md5.png": png_c,
        }

        async def fake_fetcher(url: str) -> bytes:
            return by_url[url]

        claim_core_reply_forward_injection(event)
        req = NS(prompt=" ", extra_user_content_parts=[], image_urls=[])
        injected = await prepare_and_inject_core_reply_forwards(
            event, req, fetcher=fake_fetcher,
        )
        self.assertTrue(injected)
        self.assertEqual(len(req.image_urls), 4)
        self.assertEqual(len(event.tracked_files), 4)
        temp_root = forward_image_temp_root().resolve()
        for local_path in req.image_urls:
            p = Path(local_path)
            self.assertTrue(p.is_file())
            self.assertTrue(p.resolve().is_relative_to(temp_root))
            self.assertIn(local_path, event.tracked_files)

        # Cleanup generated temp files after assertion
        for local_path in event.tracked_files:
            Path(local_path).unlink(missing_ok=True)

    async def test_materialization_respects_budget_adaptation_toggle_and_rejects_tampered_paths(self):
        png_bytes = _png_bytes((10, 200, 100))
        urls = [f"https://img.example.com/pic-{i}.png" for i in range(MAX_CORE_FORWARD_IMAGES + 3)]
        event = _make_event([NS(type="Forward", id="fwd-cap")])
        event.set_extra(PARSED_FORWARDS_EXTRA, {
            "version": 1,
            "source": "private_companion",
            "extractor_capabilities": FORWARD_EXTRACTOR_CAPABILITY,
            "cards": [{
                "forward_id": "fwd-cap",
                "message_id": "m-cap",
                "node_count": 1,
                "truncated": False,
                "summary_text": "[合并转发聊天记录 · 共1条]\n甲: 多图",
                "image_urls": list(urls),
                "failed": False,
            }],
            "combined_text": "[合并转发聊天记录 · 共1条]\n甲: 多图",
            "total_nodes": 1,
            "image_urls": list(urls),
            "truncated": False,
        })

        # forward_adaptation_enabled=False -> 0 downloads!
        fetch_disabled = AsyncMock(side_effect=AssertionError("must not download when adaptation disabled"))
        res_disabled = await materialize_forward_images(
            event, prepared={"forward_adaptation_enabled": False}, fetcher=fetch_disabled,
        )
        self.assertEqual(res_disabled, {})
        fetch_disabled.assert_not_awaited()

        # Enabled -> bounded strictly to MAX_CORE_FORWARD_IMAGES!
        fetched = []

        async def bounded_fetch(url: str) -> bytes:
            fetched.append(url)
            return png_bytes

        mapping = await materialize_forward_images(event, fetcher=bounded_fetch)
        self.assertEqual(len(fetched), MAX_CORE_FORWARD_IMAGES)
        self.assertEqual(len(mapping), MAX_CORE_FORWARD_IMAGES)

        # Tampering with MATERIALIZED_FORWARD_IMAGES_EXTRA pointing outside temp root is strictly rejected!
        self.assertEqual(verified_materialized_image_path(__file__), "")
        event.set_extra(
            MATERIALIZED_FORWARD_IMAGES_EXTRA,
            {urls[0]: __file__, urls[1]: mapping[urls[1]]},
        )
        req = NS(prompt=" ", extra_user_content_parts=[], image_urls=[])
        inject_core_reply_forwards(event, req)
        self.assertEqual(req.image_urls[0], urls[0])  # rejected tampered path, fell back to safe remote URL
        self.assertEqual(req.image_urls[1], mapping[urls[1]])  # verified temp path used

        for local_path in event.tracked_files:
            Path(local_path).unlink(missing_ok=True)


class ForwardOrderHeaderAndDebouncePlaceholderTests(unittest.IsolatedAsyncioTestCase):
    async def test_text_before_card_and_card_before_text_preserve_headers_and_placeholders(self):
        # Headless external single-card payload (no header on summary_text) -> header restored on merge!
        headless_single = {
            "version": 1,
            "source": "memory_companion",
            "cards": [{
                "forward_id": "f-single",
                "message_id": "m-1",
                "node_count": 2,
                "truncated": False,
                "summary_text": "甲: 第一句\n乙: 第二句",
                "image_urls": [],
                "failed": False,
            }],
        }
        merged_single = merge_parsed_forward_payloads([headless_single])
        self.assertIsNotNone(merged_single)
        self.assertTrue(merged_single["combined_text"].startswith("[合并转发聊天记录 · 共2条]\n"))
        self.assertTrue(merged_single["cards"][0]["summary_text"].startswith("[合并转发聊天记录 · 共2条]\n"))

        # Multi-card merge preserves numbered header with node count!
        headless_second = {
            "version": 1,
            "source": "memory_companion",
            "cards": [{
                "forward_id": "f-second",
                "message_id": "m-2",
                "node_count": 3,
                "truncated": False,
                "summary_text": "[合并转发聊天记录(3条)]\n丙: 三\n丁: 四\n戊: 五",
                "image_urls": [],
                "failed": False,
            }],
        }
        merged_multi = merge_parsed_forward_payloads([headless_single, headless_second])
        self.assertIn("[合并转发聊天记录 #1 · 共2条]", merged_multi["combined_text"])
        self.assertIn("[合并转发聊天记录 #2 · 共3条]", merged_multi["combined_text"])

        # Pure-forward debounce placeholder helpers never mutate event.message_str!
        ev_card = _make_event([NS(type="Forward", id="f-1")], message_str="", message_id="m-card")
        ev_text = _make_event([NS(type="Plain", text="帮我看下")], message_str="帮我看下", message_id="m-txt")

        # Pure forward
        self.assertEqual(describe_forward_debounce_entry(ev_card, ""), FORWARD_DEBOUNCE_PLACEHOLDER)
        self.assertEqual(ev_card.message_str, "")

        # 先话后卡 (text -> card)
        entries_text_first = ((ev_text, "帮我看下", 1.0), (ev_card, "", 2.0))
        self.assertEqual(
            describe_forward_debounce_entries(entries_text_first),
            ("帮我看下", FORWARD_DEBOUNCE_PLACEHOLDER),
        )
        self.assertEqual(
            format_forward_debounce_combined_text(entries_text_first),
            f"帮我看下\n{FORWARD_DEBOUNCE_PLACEHOLDER}",
        )

        # 先卡后话 (card -> text)
        entries_card_first = ((ev_card, "", 1.0), (ev_text, "帮我看下", 2.0))
        self.assertEqual(
            describe_forward_debounce_entries(entries_card_first),
            (FORWARD_DEBOUNCE_PLACEHOLDER, "帮我看下"),
        )
        self.assertEqual(
            format_forward_debounce_combined_text(entries_card_first),
            f"{FORWARD_DEBOUNCE_PLACEHOLDER}\n帮我看下",
        )
        # event.message_str remained untouched throughout!
        self.assertEqual(ev_card.message_str, "")
        self.assertEqual(ev_text.message_str, "帮我看下")

        # Mixed plain + forward in single event
        ev_mixed = _make_event(
            [NS(type="Plain", text="顺便转一下"), NS(type="Forward", id="f-mix")],
            message_str="顺便转一下",
            message_id="m-mix",
        )
        self.assertEqual(
            describe_forward_debounce_entry(ev_mixed, "顺便转一下"),
            f"顺便转一下 {FORWARD_DEBOUNCE_PLACEHOLDER}",
        )
        self.assertEqual(ev_mixed.message_str, "顺便转一下")

    async def test_top_level_preview_fallback_cq_nested_and_materialized_carry_over(self):
        # Top-level Json(com.tencent.multimsg) without resid & Xml(viewMultiMsg) with failing RPC -> lossless preview!
        json_no_resid = json.dumps(
            {
                "app": "com.tencent.multimsg",
                "extra": json.dumps({"filename": "fn-fallback-1"}),
                "meta": {
                    "detail": {
                        "source": "产品群的聊天记录",
                        "news": [{"text": "产品A: 需求定稿"}, {"text": "研发B: 开始排期"}],
                        "summary": "查看2条转发消息",
                    }
                },
            },
            ensure_ascii=False,
        )
        malformed_xml = (
            '<msg serviceID="35" action="viewMultiMsg" m_resid="xml-broken-1">'
            "<item><title>群聊的聊天记录</title><title>甲: A & B 一起测试</title><hr>"
            "<summary>查看1条转发消息</summary></item><source name='聊天记录'/></msg>"
        )
        ordinary_xml = (
            '<msg serviceID="1" brief="[分享] 周末活动">'
            "<item><title>城市露营指南</title><summary>装备清单与路线推荐</summary></item>"
            '<source name="户外助手"/></msg>'
        )

        async def fail_rpc(action, **params):
            return {"status": "failed", "retcode": -1}

        ev_top_json = _make_event([NS(type="Json", data=json_no_resid)], message_id="m-top-j", call_action=fail_rpc)
        parsed_top_j = await parse_event_forwards(ev_top_json)
        self.assertFalse(parsed_top_j["cards"][0]["failed"])
        self.assertIn("产品群的聊天记录", parsed_top_j["combined_text"])
        self.assertIn("产品A: 需求定稿", parsed_top_j["combined_text"])
        self.assertIn("研发B: 开始排期", parsed_top_j["combined_text"])

        ev_top_xml = _make_event(
            [NS(type="Unknown", text="[Unsupported message segment]")],
            message_id="m-top-x",
            raw_message={"self_id": "10086", "message": [{"type": "xml", "data": {"data": malformed_xml}}]},
            call_action=fail_rpc,
        )
        parsed_top_x = await parse_event_forwards(ev_top_xml)
        self.assertFalse(parsed_top_x["cards"][0]["failed"])
        self.assertIn("A & B 一起测试", parsed_top_x["combined_text"])

        # Ordinary non-multimsg XML card renders rich metadata instead of black-box "[卡片消息]".
        ord_xml_res = parse_card_xml(ordinary_xml)
        self.assertFalse(ord_xml_res.is_multimsg)
        self.assertIn("城市露营指南", ord_xml_res.rendered_text)
        self.assertIn("装备清单与路线推荐", ord_xml_res.rendered_text)

        # Nested CQ codes: [CQ:forward,res_id=...], [CQ:json,data=...], [CQ:image,sub_type=1], [CQ:mface,url=...]
        nested_json_cq = json.dumps(
            {
                "app": "com.tencent.multimsg",
                "meta": {"detail": {"uniseq": "cq-uniseq-9", "news": [{"text": "备选预览"}]}},
            },
            ensure_ascii=False,
        )

        async def cq_rpc(action, **params):
            fid = str(params.get("id") or params.get("message_id") or "")
            if fid == "cq-root":
                return {
                    "messages": [
                        _node(
                            "CQ测试者",
                            (
                                f"[CQ:forward,res_id=cq-sub-1]"
                                f"[CQ:json,data={nested_json_cq}]"
                                f"[CQ:image,sub_type=1,url=https://img.example.com/cq_sticker.png]"
                                f"[CQ:mface,summary=比心,url=https://img.example.com/cq_mface.png]"
                            ),
                        ),
                        _node(
                            "多别名测试者",
                            [
                                {"type": "forward", "data": {"forward_id": "alias-fwd-id"}},
                                {"type": "nodes", "data": {"nodes": [_node("内联子人", [{"type": "text", "data": {"text": "内联nodes正文"}}])]}},
                            ],
                        ),
                    ]
                }
            if fid == "cq-sub-1":
                return {"messages": [_node("子1", [{"type": "text", "data": {"text": "CQ-forward展开成功"}}])]}
            if fid == "cq-uniseq-9":
                return {"messages": [_node("子2", [{"type": "text", "data": {"text": "CQ-json-uniseq展开成功"}}])]}
            if fid == "alias-fwd-id":
                return {"messages": [_node("子3", [{"type": "text", "data": {"text": "forward_id别名展开成功"}}])]}
            return {}

        ev_cq = _make_event([NS(type="Forward", id="cq-root")], message_id="m-cq", call_action=cq_rpc)
        parsed_cq = await parse_event_forwards(ev_cq)
        self.assertIn("CQ-forward展开成功", parsed_cq["combined_text"])
        self.assertIn("CQ-json-uniseq展开成功", parsed_cq["combined_text"])
        self.assertIn("forward_id别名展开成功", parsed_cq["combined_text"])
        self.assertIn("内联nodes正文", parsed_cq["combined_text"])
        self.assertEqual(
            parsed_cq["image_urls"],
            ["https://img.example.com/cq_sticker.png", "https://img.example.com/cq_mface.png"],
        )

        # Materialized images carry over cleanly across coalesce_debounced_forwards to winning_event!
        png_bytes = _png_bytes((50, 150, 250))

        async def ok_fetch(_url: str) -> bytes:
            return png_bytes

        mat = await materialize_forward_images(ev_cq, fetcher=ok_fetch)
        self.assertEqual(len(mat), 2)
        ev_winner = _make_event([NS(type="Plain", text="你看")], message_str="你看", message_id="m-win")
        merged = await coalesce_debounced_forwards(ev_winner, ((ev_cq, "", 1.0), (ev_winner, "你看", 2.0)))
        self.assertIsNotNone(merged)
        self.assertEqual(len(ev_winner.tracked_files), 2)
        req = NS(prompt="你看", extra_user_content_parts=[], image_urls=[])
        inject_core_reply_forwards(ev_winner, req)
        self.assertEqual(req.image_urls, [mat[u] for u in parsed_cq["image_urls"]])

        # "0" never emits integer 0 params in _fetch_forward_nodes
        zero_calls = []

        async def zero_rpc(action, **params):
            zero_calls.append(dict(params))
            return {}

        await _fetch_forward_nodes(zero_rpc, "0", fetch_timeout=1.0, deadline=10.0, clock=lambda: 0.0)
        self.assertEqual(zero_calls, [{"message_id": "0"}, {"id": "0"}])

        for p in set(ev_cq.tracked_files) | set(ev_winner.tracked_files):
            Path(p).unlink(missing_ok=True)


if __name__ == "__main__":
    unittest.main()
