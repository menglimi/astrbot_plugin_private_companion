"""Outbound rhythm, trailing bubble comma stripping, stickers, and voice delivery tests."""

from __future__ import annotations

import asyncio
from dataclasses import asdict
import json
import logging
from pathlib import Path
import time
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, patch

from tests import astrbot_data_root as _astrbot_data_root  # noqa: F401
from astrbot.core.message.components import Plain
from astrbot.core.message.message_event_result import MessageChain

from astrbot_host.core_reply import (
    CORE_REPLY_CONTEXT_EXTRA,
    activate_core_reply_delivery_guard,
    prepare_core_reply_event,
)
from astrbot_host.core_reply_segmentation import (
    prepare_core_reply_segmentation,
    prepare_core_reply_streaming_boundary,
)
from companion_v2.conversation.reply_settings import validate as validate_reply_settings
from companion_v2.conversation.segment_control import LLM_SEGMENT_MARKER as MARKER
from companion_v2.conversation.segmentation import (
    SegmentationPolicy,
    TRAILING_BUBBLE_COMMA_CHARS,
    strip_trailing_bubble_commas,
    verify_segmentation_zero_tampering,
)
from companion_v2.conversation.stream_segments import TextSegmentStream
from companion_v2.foundation.outcome import Outcome
from tests.test_astrbot_core_reply import FakeEvent


class TrailingBubbleCommaAndZeroTamperingTests(unittest.TestCase):
    def test_100_colloquial_group_messages_zero_trailing_comma_residue_and_sub_1ms(self):
        words = json.dumps(["。", "？", "！", "~", "～", "?", "!", ";", "；", "……", "…", "，", ",", "、"], ensure_ascii=False)
        policy = SegmentationPolicy(
            enabled=True,
            llm_controlled=True,
            rule_mode="words",
            split_words=words,
            min_segment_chars=2,
            max_segments=6,
            strip_trailing_bubble_comma=True,
        )
        templates = (
            "嗯，好的，我去看看",
            "等一下，刚练完琴，马上过来！",
            "这首歌挺好听的；就是后面高音有点难~",
            "先吃饭，吃完再说，别急嘛！",
            "我也觉得，上次那家拉面确实香，下次一起去？",
            "哈哈哈哈，你这也太离谱了吧！",
            "其实没事的；休息一会儿就好啦…",
            "不对啊，刚才不是说八点吗，怎么提前了？",
            "行吧，那就这样定下来，明天见~",
            f"先别吵，\n{MARKER}\n听我把话说完，\n{MARKER}\n这次真没骗你！",
            "苹果、香蕉、橘子我都买了，放在桌上了",
            "ok, got it, see you soon!",
            "算了算了，不跟你计较；快去写作业吧！",
            "诶，你刚发的什么，我这边卡住了",
            "昨晚睡太晚了，今天整个人晕乎乎的…",
            "确实，感觉冬天越来越冷了，记得多穿点！",
            "哇，这也太帅了吧，截图保存了！",
            "唔，让我想想，好像在哪见过这句话？",
            "刚才路过琴房；里面居然还有人在练琴~",
            f"好耶，\n{MARKER}\n终于放假了；\n{MARKER}\n今晚通宵打游戏！",
        )
        corpus = [f"{templates[i % len(templates)]}" for i in range(100)]

        residue_count = 0
        total_bubbles = 0
        max_ms = 0.0
        # Warm up MarkdownIt once and avoid cross-test root DEBUG log capture
        # inflating per-token markdown_it debug logging overhead under xdist.
        md_logger = logging.getLogger("markdown_it")
        prev_md_level = md_logger.level
        md_logger.setLevel(logging.WARNING)
        try:
            policy.parts(corpus[0])
            started = time.perf_counter()
            for sample in corpus:
                t0 = time.perf_counter()
                parts = policy.parts(sample)
                elapsed_ms = (time.perf_counter() - t0) * 1000.0
                max_ms = max(max_ms, elapsed_ms)
                self.assertGreaterEqual(len(parts), 1)
                for bubble in parts:
                    total_bubbles += 1
                    tail = bubble.rstrip()
                    if tail and tail[-1] in TRAILING_BUBBLE_COMMA_CHARS:
                        residue_count += 1
                # Zero-tampering holds against marker-stripped source
                clean_src = sample.replace(f"\n{MARKER}\n", "\n")
                self.assertTrue(verify_segmentation_zero_tampering(clean_src, parts), (sample, parts))
            avg_ms = ((time.perf_counter() - started) * 1000.0) / len(corpus)
        finally:
            md_logger.setLevel(prev_md_level)

        self.assertEqual(residue_count, 0, f"expected 0% trailing comma residue across {total_bubbles} bubbles")
        self.assertGreater(total_bubbles, 150)
        self.assertLess(avg_ms, 1.0, f"average segmentation latency {avg_ms:.3f}ms exceeded 1ms budget")

    def test_preserves_emotion_punctuation_code_urls_numeric_lists_and_unclosed_quotes(self):
        policy = SegmentationPolicy(
            enabled=True,
            llm_controlled=False,
            rule_mode="words",
            split_words=json.dumps(["。", "？", "！", "~", "～", "?", "!", ";", "；", "…", "，", ","], ensure_ascii=False),
            min_segment_chars=2,
            max_segments=6,
            strip_trailing_bubble_comma=True,
        )
        # Emotion punctuation MUST remain intact
        emo_parts = policy.parts("真的吗？太棒啦！好耶~呜呜…")
        self.assertEqual("".join(emo_parts), "真的吗？太棒啦！好耶~呜呜…")
        self.assertTrue(emo_parts[0].endswith("？"))
        self.assertTrue(any(p.endswith("！") for p in emo_parts))
        self.assertTrue(any(p.endswith("~") for p in emo_parts))
        self.assertTrue(any(p.endswith("…") for p in emo_parts))

        # Fenced code & inline code & URLs & numeric lists & unclosed quotes MUST NOT be stripped or mis-split
        protected_cases = (
            "```python\nx = 1;\ny = [1, 2, 3,];\n```",
            "`foo(a, b);`",
            "https://example.com/a,b,c,",
            "1, 2, 3,",
            "1、2、3、",
            "1. 第一项，\n2. 第二项，",
            "他说“明天见，",
            "const value = 42;",
            "entity &amp;",
        )
        for sample in protected_cases:
            with self.subTest(sample=sample):
                cleaned = strip_trailing_bubble_commas((sample,), source=sample, enabled=True)
                self.assertEqual(cleaned, (sample,))

        # Code block and URL inside surrounding prose: zero mis-split!
        code_reply = "看这段代码，\n```python\na = 1;\nb = 2;\n```\n你试试看！"
        parts = policy.parts(code_reply)
        self.assertTrue(any("```python\na = 1;\nb = 2;\n```" in p for p in parts), parts)
        self.assertEqual(parts[0].strip(), "看这段代码")

        url_reply = "去这个链接看看，https://example.com/path?a=1&b=2，待会告诉我！"
        url_parts = policy.parts(url_reply)
        self.assertTrue(any("https://example.com/path?a=1&b=2" in p for p in url_parts), url_parts)

    def test_zero_tampering_verifier_rejects_edits_and_falls_back_safely(self):
        self.assertTrue(verify_segmentation_zero_tampering("嗯，好的，我去看看", ("嗯", "好的", "我去看看")))
        self.assertTrue(verify_segmentation_zero_tampering("先等等，\n我马上来", ("先等等\n", "我马上来")))
        # Single-char edit / insertion / deletion / stripping emotion punctuation MUST fail verification
        self.assertFalse(verify_segmentation_zero_tampering("嗯，好的，我去看看", ("嗯", "好哒", "我去看看")))
        self.assertFalse(verify_segmentation_zero_tampering("嗯，好的，我去看看", ("嗯", "好的", "我去看看!")))
        self.assertFalse(verify_segmentation_zero_tampering("嗯，好的，我去看看", ("嗯", "的", "我去看看")))
        self.assertFalse(verify_segmentation_zero_tampering("嗯！好的，我去看看", ("嗯", "好的", "我去看看")))

        # Mismatched source triggers automatic safe fallback to untouched raw parts
        raw_parts = ("嗯，", "好的，", "我去看看")
        fallback = strip_trailing_bubble_commas(raw_parts, source="完全不同的原文", enabled=True)
        self.assertEqual(fallback, raw_parts)

    def test_incremental_stream_also_strips_trailing_bubble_commas(self):
        policy = SegmentationPolicy(
            enabled=True,
            llm_controlled=True,
            rule_mode="words",
            split_words=json.dumps(["；", "，", "。"], ensure_ascii=False),
            min_segment_chars=2,
            max_segments=5,
            streaming_mode="incremental",
            strip_trailing_bubble_comma=True,
        )
        stream = TextSegmentStream(policy)
        emitted: list[str] = []
        for chunk in ("先去", "练琴，", f"\n{MARKER}\n", "待会回来；", "再聊。"):
            emitted.extend(stream.feed(chunk))
        emitted.extend(stream.finish())
        self.assertEqual([p.strip() for p in emitted], ["先去练琴", "待会回来", "再聊。"])

    def test_schema_and_reply_settings_support_strip_trailing_bubble_comma_and_legacy_payloads(self):
        schema = json.loads((Path(__file__).resolve().parents[1] / "_conf_schema.json").read_text(encoding="utf-8"))
        item = schema["segmentation"]["items"]["strip_trailing_bubble_comma"]
        self.assertIs(item["default"], True)
        self.assertEqual(item["type"], "bool")
        self.assertIn("去尾逗号", item["description"])

        # Legacy dict omitting strip_trailing_bubble_comma validates cleanly and defaults to True
        legacy_payload = {**asdict(SegmentationPolicy()), "streaming": False, "part_gap_ms": 0}
        legacy_payload.pop("strip_trailing_bubble_comma")
        parsed = validate_reply_settings(legacy_payload)
        self.assertTrue(parsed.strip_trailing_bubble_comma)

        # Explicit False is respected
        disabled = validate_reply_settings({**legacy_payload, "strip_trailing_bubble_comma": False})
        self.assertFalse(disabled.strip_trailing_bubble_comma)


class ZeroMsCrossTurnTimelineLockTests(unittest.IsolatedAsyncioTestCase):
    async def test_fixed_0ms_concurrent_group_turns_serialize_strictly_with_zero_sleep(self):
        umo = "qq:GroupMessage:zero-ms-lock-test"
        in_flight = 0
        max_concurrent = 0
        events_log: list[tuple[str, str, str]] = []
        a_in_bubble2 = asyncio.Event()
        b_started_bubble2 = asyncio.Event()

        def _make_turn(event_id: str, label: str, *, hold_bubble2: bool = False):
            ev = FakeEvent()
            ev.unified_msg_origin = umo
            ev.get_platform_name = lambda: "aiocqhttp"
            ev.get_result = lambda: NS(result_content_type=NS(name="LLM_RESULT"))
            orig_send = ev.send
            send_count = 0

            async def tracked_send(part, *args, **kwargs):
                nonlocal in_flight, max_concurrent, send_count
                send_count += 1
                text = part.get_plain_text() if hasattr(part, "get_plain_text") else str(part)
                if send_count == 1:
                    return await orig_send(part, *args, **kwargs)
                # 2nd+ bubble MUST NEVER overlap concurrently across turns on the same group timeline!
                in_flight += 1
                max_concurrent = max(max_concurrent, in_flight)
                events_log.append(("enter", label, text))
                try:
                    if hold_bubble2 and send_count == 2:
                        a_in_bubble2.set()
                        # Give turn B time to finish bubble 1 and contend on receipt.timeline.lock.
                        await asyncio.sleep(0.06)
                    else:
                        await asyncio.sleep(0.015)
                    res = await orig_send(part, *args, **kwargs)
                    events_log.append(("exit", label, text))
                    return res
                finally:
                    in_flight -= 1

            ev.send = tracked_send
            prepared = {
                "channel": "group",
                "event_id": event_id,
                "prompt_instruction": "背景",
                "segmentation_settings": {
                    **asdict(SegmentationPolicy(min_segment_chars=2, max_segments=4)),
                    "streaming": False,
                    "part_gap_mode": "fixed",
                    "part_gap_ms": 0,
                },
            }

            async def allow(_):
                if label == "B" and send_count == 1:
                    b_started_bubble2.set()
                return Outcome.success(True)

            prepare_core_reply_event(ev, prepared, authorize=allow)
            prepare_core_reply_segmentation(ev)
            prepare_core_reply_streaming_boundary(ev)
            activate_core_reply_delivery_guard(ev)
            return ev

        ev_a = _make_turn("ev-a", "A", hold_bubble2=True)
        ev_b = _make_turn("ev-b", "B", hold_bubble2=False)

        # Patch _GroupPartTimeline.wait_gap to prove ZERO pacing sleep occurs at 0ms
        # without clobbering the global asyncio.sleep used by tracked_send below.
        from astrbot_host.core_reply_segmentation import _group_part_timeline

        with patch(
            "astrbot_host.core_reply_segmentation._GroupPartTimeline.wait_gap",
            new_callable=AsyncMock,
        ) as wait_gap_mock:
            task_a = asyncio.create_task(ev_a.send(MessageChain(chain=[Plain("甲第一条。甲第二条。甲第三条。")])))
            await asyncio.wait_for(a_in_bubble2.wait(), timeout=2.0)

            # While turn A is actively inside bubble 2 holding timeline.lock, launch turn B!
            task_b = asyncio.create_task(ev_b.send(MessageChain(chain=[Plain("乙第一条。乙第二条。乙第三条。")])))
            await asyncio.wait_for(asyncio.gather(task_a, task_b), timeout=5.0)
            wait_gap_mock.assert_not_awaited()

        timeline_a = _group_part_timeline(ev_a)
        timeline_b = _group_part_timeline(ev_b)
        self.assertIsNotNone(timeline_a)
        self.assertIs(timeline_a, timeline_b)
        self.assertEqual(max_concurrent, 1, f"0ms cross-turn bubbles overlapped! events={events_log}")
        self.assertEqual(len(events_log), 8)
        # Every enter must be immediately paired with its own exit before another turn enters
        for idx in range(0, len(events_log), 2):
            self.assertEqual(events_log[idx][0], "enter")
            self.assertEqual(events_log[idx + 1][0], "exit")
            self.assertEqual(events_log[idx][1], events_log[idx + 1][1])
        # Each turn preserved its own bubble order 100%
        self.assertEqual([args[0].get_plain_text() for args, _ in ev_a.sent], ["甲第一条。", "甲第二条。", "甲第三条。"])
        self.assertEqual([args[0].get_plain_text() for args, _ in ev_b.sent], ["乙第一条。", "乙第二条。", "乙第三条。"])


class PostReplyStickerSocialUpgradeTests(unittest.TestCase):
    """Post-reply sticker cooldown widening, natural placement, and ephemeral context borrow."""

    @staticmethod
    def _unit_vec(angle: float) -> tuple[float, float, float, float]:
        import math
        return (math.cos(angle), math.sin(angle), 0.0, 0.0)

    def test_cooldown_adaptive_margin_widens_010_to_018_and_blocks_consecutive_repeat(self):
        import math
        from companion_v2.expression.post_reply_sticker import PostReplyStickerMatcher

        # Query along axis 0: (1, 0, 0, 0)
        q = (1.0, 0.0, 0.0, 0.0)
        # cos(acos(s)) == s
        def _sim_vec(sim: float):
            return (sim, math.sqrt(max(0.0, 1.0 - sim * sim)), 0.0, 0.0)

        catalog = [
            {"id": "stk-top1", "emotion_vector": _sim_vec(0.84), "content_vector": _sim_vec(0.84), "path": "/a.png"},
            # Gap from top1 = 0.14 (> 0.10 normal margin, <= 0.18 widened margin, >= 0.66 emotion floor)
            {"id": "stk-wide", "emotion_vector": _sim_vec(0.70), "content_vector": _sim_vec(0.70), "path": "/b.png"},
            # Too low (< emotion floor 0.66) -> must NEVER be selected even when widened!
            {"id": "stk-bad", "emotion_vector": _sim_vec(0.42), "content_vector": _sim_vec(0.42), "path": "/c.png"},
        ]

        matcher = PostReplyStickerMatcher(min_score=0.74, send_probability=1.0, recent_window=3)

        # Turn 1: Top-1 is fresh -> normal selection, no widening.
        d1 = matcher.match(
            scope_key="group:wide-1",
            reply_text="太好笑了吧哈哈！",
            candidates=catalog,
            query_emotion_vector=q,
            query_content_vector=q,
            now=1000.0,
            seed="w1",
        )
        self.assertTrue(d1.selected)
        self.assertEqual(d1.item_id, "stk-top1")
        self.assertFalse(d1.widened_cooldown)

        # Turn 2: Top-1 is in cooldown -> widens margin from 0.10 to 0.18 and picks stk-wide!
        d2 = matcher.match(
            scope_key="group:wide-1",
            reply_text="哈哈绝了！",
            candidates=catalog,
            query_emotion_vector=q,
            query_content_vector=q,
            now=1005.0,
            seed="w2",
        )
        self.assertTrue(d2.selected)
        self.assertEqual(d2.item_id, "stk-wide")
        self.assertTrue(d2.widened_cooldown)
        self.assertEqual(d2.reason, "matched_widened")

        # Low-emotion candidate alone with cooling top1 -> must reject rather than send bad match or consecutive dup!
        matcher_narrow = PostReplyStickerMatcher(min_score=0.74, send_probability=1.0, recent_window=3)
        narrow_cat = [catalog[0], catalog[2]]
        first = matcher_narrow.match(
            scope_key="group:narrow",
            reply_text="笑死",
            candidates=narrow_cat,
            query_emotion_vector=q,
            query_content_vector=q,
            now=2000.0,
            seed="n1",
        )
        self.assertTrue(first.selected)
        self.assertEqual(first.item_id, "stk-top1")
        second = matcher_narrow.match(
            scope_key="group:narrow",
            reply_text="笑死",
            candidates=narrow_cat,
            query_emotion_vector=q,
            query_content_vector=q,
            now=2005.0,
            seed="n2",
        )
        self.assertFalse(second.selected)
        self.assertEqual(second.reason, "cooldown_no_alternative")

    def test_context_borrow_ring_buffer_cap_8_ttl_10min_and_inbound_observation(self):
        from astrbot.core.message.components import Image, Plain
        from astrbot_host.core_reply_outbound import (
            attach_post_reply_sticker_to_message,
            group_sticker_borrow_buffer,
            observe_group_arrival,
        )
        from companion_v2.expression.post_reply_sticker import GroupStickerBorrowBuffer, PostReplyStickerMatcher

        buf = GroupStickerBorrowBuffer(max_items=8, ttl_seconds=600.0)
        for idx in range(10):
            buf.observe("g:ring", url=f"https://cdn.example/meme-{idx}.gif", sender_id=f"u{idx}", sub_type=1, now=100.0 + idx)
        items = buf.recent("g:ring", now=120.0)
        self.assertEqual(len(items), 8)
        # Oldest 2 (0 and 1) evicted by ring buffer maxlen=8
        self.assertEqual([it.url for it in items], [f"https://cdn.example/meme-{i}.gif" for i in range(2, 10)])
        # After 10 minutes (600s) TTL, all expired automatically
        self.assertEqual(buf.recent("g:ring", now=710.0), ())

        # Live inbound observe_group_arrival records group-member sticker (not bot's own, not multi-photo long text)
        shared_buf = group_sticker_borrow_buffer()
        shared_buf.clear()
        ctx = NS(
            key="group-ctx-borrow-live",
            scope=NS(
                installation_id="inst",
                platform="aiocqhttp",
                bot_id="bot1",
                account_id="999999",
                native_scope_id="grp1",
            ),
            role_binding=NS(role=NS(subject_id="role1"), revision=1),
        )
        img_sticker = Image.fromURL("https://cdn.example/group-friend-meme.webp")
        object.__setattr__(img_sticker, "sub_type", 1)
        friend_ev = NS(
            unified_msg_origin="qq:GroupMessage:grp1",
            get_sender_id=lambda: "12345",
            get_messages=lambda: [img_sticker],
            set_extra=lambda k, v: None,
        )
        observe_group_arrival(friend_ev, ctx, "msg-friend-1", 5000.0)

        # Bot's own sticker is NEVER captured into borrow buffer
        bot_img = Image.fromURL("https://cdn.example/bot-own.webp")
        bot_ev = NS(
            unified_msg_origin="qq:GroupMessage:grp1",
            get_sender_id=lambda: "999999",
            get_messages=lambda: [bot_img],
            set_extra=lambda k, v: None,
        )
        observe_group_arrival(bot_ev, ctx, "msg-bot-1", 5001.0)

        # Multi-photo + long text album is ignored
        album_ev = NS(
            unified_msg_origin="qq:GroupMessage:grp1",
            get_sender_id=lambda: "12346",
            get_messages=lambda: [
                Plain("今天去外面拍了好多风景照片给大家看看"),
                Image.fromURL("https://cdn.example/photo1.jpg"),
                Image.fromURL("https://cdn.example/photo2.jpg"),
            ],
            set_extra=lambda k, v: None,
        )
        observe_group_arrival(album_ev, ctx, "msg-album-1", 5002.0)

        captured = shared_buf.recent("group-ctx-borrow-live", now=5010.0)
        self.assertEqual(len(captured), 1)
        self.assertEqual(captured[0].url, "https://cdn.example/group-friend-meme.webp")

        # Outbound attach works even with EMPTY permanent catalog when borrow is enabled,
        # and NEVER marks borrowed group image with _companion_v2_reaction_attachment (preserves image review gate!)
        local_matcher = PostReplyStickerMatcher(send_probability=1.0)
        reply_ev = FakeEvent()
        reply_ev.unified_msg_origin = "qq:GroupMessage:grp1"
        prepared = {
            "channel": "group",
            "context": ctx,
            "post_reply_sticker_candidates": [],
            "turn_posture": "playful",
        }
        # Repeat meme observation so meme-wave makes borrow high-probability; pick deterministic seed
        observe_group_arrival(friend_ev, ctx, "msg-friend-2", 5005.0)
        attached = None
        for idx in range(20):
            m = PostReplyStickerMatcher(send_probability=1.0)
            ev_try = FakeEvent()
            ev_try.unified_msg_origin = "qq:GroupMessage:grp1"
            out = attach_post_reply_sticker_to_message(
                ev_try,
                prepared,
                MessageChain(chain=[Plain("哈哈哈笑死！")]),
                settings={
                    "post_reply_sticker_enabled": True,
                    "post_reply_sticker_probability": 1.0,
                    "post_reply_sticker_context_borrow_enabled": True,
                    "post_reply_sticker_placement_mode": "after_text",
                },
                matcher=m,
                now=5020.0,
                seed=f"borrow-live-{idx}",
            )
            if any(isinstance(p, Image) for p in out.chain):
                attached = out
                break
        self.assertIsNotNone(attached)
        imgs = [p for p in attached.chain if isinstance(p, Image)]
        self.assertEqual(len(imgs), 1)
        self.assertIsNone(getattr(imgs[0], "_companion_v2_reaction_attachment", None))
        shared_buf.clear()

    def test_natural_mixed_placement_safety_and_outbound_chain_layout(self):
        from astrbot.core.message.components import Image, Plain, Reply
        from astrbot_host.core_reply_media_delivery import native_reply_messages
        from astrbot_host.core_reply_outbound import attach_post_reply_sticker_to_message
        from companion_v2.expression.post_reply_sticker import (
            PostReplyStickerMatcher,
            choose_post_reply_sticker_placement,
        )
        import random

        # Guard: questions, digits, URLs, code, long replies, and multi-bubble turns NEVER become standalone!
        for text, allow_st in (
            ("真的吗？", True),
            ("3点见！", True),
            ("https://a.cn", True),
            ("`x=1`", True),
            ("这是一段比较长一点的正常聊天文字回复", True),
            ("哈哈绝了！", False),
        ):
            for idx in range(50):
                p = choose_post_reply_sticker_placement(
                    placement_mode="natural_mixed",
                    reply_text=text,
                    raw_score=0.95,
                    emotion_score=0.95,
                    turn_posture="playful",
                    allow_standalone=allow_st,
                    rng=random.Random(idx),
                )
                self.assertNotEqual(p, "standalone", f"Unexpected standalone for {text!r} (allow={allow_st})")

        # Verify attach_post_reply_sticker_to_message renders before_text / after_text / standalone cleanly!
        catalog = [
            {"id": f"stk-p-{i}", "emotion_vector": (1.0, 0.0, 0.0, 0.0), "content_vector": (1.0, 0.0, 0.0, 0.0), "path": f"/s{i}.png"}
            for i in range(6)
        ]
        seen_layouts = set()
        before_split_verified = False
        standalone_verified = False
        for idx in range(60):
            matcher = PostReplyStickerMatcher(send_probability=1.0)
            ev = FakeEvent()
            ev.unified_msg_origin = "qq:GroupMessage:place-test"
            ev.get_platform_name = lambda: "aiocqhttp"
            prepared = {
                "channel": "group",
                "post_reply_sticker_candidates": catalog,
                "post_reply_sticker_emotion_vector": (1.0, 0.0, 0.0, 0.0),
                "post_reply_sticker_content_vector": (1.0, 0.0, 0.0, 0.0),
                "turn_posture": "playful",
            }
            msg = MessageChain(chain=[Reply(id="1001"), Plain("哈哈绝了！")])
            out = attach_post_reply_sticker_to_message(
                ev,
                prepared,
                msg,
                segment_index=0,
                segment_count=1,
                settings={
                    "post_reply_sticker_enabled": True,
                    "post_reply_sticker_probability": 1.0,
                    "post_reply_sticker_placement_mode": "natural_mixed",
                },
                matcher=matcher,
                now=1000.0 + idx * 5.0,
                seed=f"layout-{idx}",
            )
            types = [type(c).__name__ for c in out.chain]
            if types == ["Reply", "Image", "Plain"]:
                seen_layouts.add("before_text")
                # Owned catalog before_text splits naturally via native_reply_messages: sticker bubble FIRST, [Reply, Plain] SECOND!
                split = native_reply_messages(ev, out)
                self.assertEqual(len(split), 2)
                self.assertEqual([type(c).__name__ for c in split[0].chain], ["Image"])
                self.assertEqual([type(c).__name__ for c in split[1].chain], ["Reply", "Plain"])
                before_split_verified = True
            elif types == ["Reply", "Plain", "Image"]:
                seen_layouts.add("after_text")
            elif types == ["Reply", "Image"]:
                seen_layouts.add("standalone")
                split = native_reply_messages(ev, out)
                self.assertEqual(len(split), 1)
                self.assertEqual([type(c).__name__ for c in split[0].chain], ["Reply", "Image"])
                standalone_verified = True
        self.assertEqual(seen_layouts, {"before_text", "after_text", "standalone"})
        self.assertTrue(before_split_verified)
        self.assertTrue(standalone_verified)

    def test_50_turn_consecutive_sticker_benchmark_under_15ms_no_repeat_all_modes(self):
        import math
        from companion_v2.expression.post_reply_sticker import (
            GroupStickerBorrowBuffer,
            PostReplyStickerMatcher,
        )

        def _sim_vec(sim: float):
            return (sim, math.sqrt(max(0.0, 1.0 - sim * sim)), 0.0, 0.0)

        catalog = [
            {
                "id": f"stk-cat-{i}",
                "emotion_vector": _sim_vec(0.95 - (i % 8) * 0.025),
                "content_vector": _sim_vec(0.94 - (i % 8) * 0.02),
                "path": f"/stickers/cat_{i}.png",
            }
            for i in range(30)
        ]
        buf = GroupStickerBorrowBuffer(max_items=8, ttl_seconds=600.0)
        matcher = PostReplyStickerMatcher(
            min_score=0.74,
            send_probability=1.0,
            recent_window=3,
            context_borrow_cooldown_turns=4,
        )
        q = (1.0, 0.0, 0.0, 0.0)
        prev_id = ""
        placements = set()
        sources = set()
        max_ms = 0.0
        selected_count = 0

        for step in range(50):
            ts = 10000.0 + step * 10.0
            if step % 5 == 0:
                buf.observe(
                    "group:bench50",
                    url=f"https://cdn.example/group-meme-{step // 5}.webp",
                    sender_id=f"member-{step % 4}",
                    sub_type=1,
                    now=ts - 1.0,
                )
            dec = matcher.match(
                scope_key="group:bench50",
                reply_text="笑死哈哈！" if step % 2 == 0 else "这也太离谱了吧！",
                candidates=catalog,
                query_emotion_vector=q,
                query_content_vector=q,
                turn_posture="playful",
                placement_mode="natural_mixed",
                allow_standalone=(step % 2 == 0),
                context_borrow_enabled=True,
                context_borrowed_stickers=buf.recent("group:bench50", now=ts),
                now=ts,
                seed=f"bench-50-{step}",
            )
            max_ms = max(max_ms, dec.elapsed_ms)
            self.assertLess(dec.elapsed_ms, 15.0, f"turn {step} exceeded 15ms: {dec.elapsed_ms}")
            if dec.selected:
                selected_count += 1
                self.assertNotEqual(dec.item_id, prev_id, f"consecutive duplicate at turn {step}: {dec.item_id}")
                prev_id = dec.item_id
                placements.add(dec.placement)
                sources.add(dec.source)

        self.assertGreaterEqual(selected_count, 45)
        self.assertEqual(placements, {"before_text", "after_text", "standalone"})
        self.assertEqual(sources, {"catalog", "context_borrow"})

    def test_schema_registers_new_sticker_keys_with_chinese_metadata(self):
        schema_path = Path(__file__).resolve().parents[1] / "_conf_schema.json"
        schema = json.loads(schema_path.read_text(encoding="utf-8"))
        runtime_items = schema["runtime"]["items"]
        placement = runtime_items["post_reply_sticker_placement_mode"]
        self.assertEqual(placement["description"], "表情包位置自然编排")
        self.assertEqual(placement["default"], "after_text")
        self.assertEqual(placement["options"], ["after_text", "natural_mixed"])
        self.assertTrue(placement.get("search_aliases"))

        borrow = runtime_items["post_reply_sticker_context_borrow_enabled"]
        self.assertEqual(borrow["description"], "群聊顺手「偷图」接梗")
        self.assertIs(borrow["default"], False)
        self.assertTrue(borrow.get("search_aliases"))


class ClarityQuoteDualVoiceAndHighwayRetryTests(unittest.IsolatedAsyncioTestCase):
    """Clarity-fallback quote, dual-voice guard, and Highway 1-retry tests."""

    @staticmethod
    def _group_event(first_text_segment: int = 0, route: dict | None = None, behavior_plan=None):
        ev = FakeEvent()
        ev.unified_msg_origin = "qq:GroupMessage:clarity-quote-test"
        ev.get_platform_name = lambda: "aiocqhttp"
        core = {"outbound_first_text_segment": first_text_segment}
        if route is not None:
            core["_multitarget_active_route"] = route
        if behavior_plan is not None:
            core["_behavior_plan"] = behavior_plan
        ev.set_extra(CORE_REPLY_CONTEXT_EXTRA, core)
        return ev

    @staticmethod
    def _prepared(*, event_id: str = "81001", speaker: str = "20001", settings=None, **extra):
        from companion_v2.adapters.astrbot.native import NativeConversationInput
        captured = NativeConversationInput(
            event_id, NS(native_account_id=speaker), None, None, "trigger", None, None, "",
        )
        return {
            "channel": "group",
            "event_id": event_id,
            "native_input": captured,
            "outbound_settings": settings if settings is not None else {},
            **extra,
        }

    def test_high_intervening_and_high_delay_force_first_bubble_quote_under_probabilistic(self):
        from astrbot.core.message.components import Reply
        from astrbot_host.core_reply_outbound import (
            group_scroll_distance_tracker,
            prepare_core_reply_outbound_message,
        )

        group_scroll_distance_tracker().clear()
        msg = MessageChain(chain=[Plain("那题我刚看完，选第二个就行")])

        # 1. High intervening (>= 8 msgs) forces Reply(id) on bubble 0 even when coin toss misses!
        req_high_dist = self._prepared(
            settings={"reply_quote_enabled": True, "reply_quote_policy": "probabilistic",
                      "group_auto_quote_policy": "probabilistic"},
            scrolled_count=8,
            elapsed_seconds=5.0,
        )
        with patch("companion_v2.conversation.group_view_rhythm.should_attach_probabilistic_quote",
                   return_value=(False, 0.1)):
            out0 = prepare_core_reply_outbound_message(self._group_event(), req_high_dist, msg, segment_index=0)
            out1 = prepare_core_reply_outbound_message(self._group_event(), req_high_dist, msg, segment_index=1)
        self.assertEqual([c.id for c in out0.chain if isinstance(c, Reply)], ["81001"])
        self.assertEqual([c.id for c in out1.chain if isinstance(c, Reply)], [])

        # 2. High response delay (>= 60s) forces Reply(id) even when latest group gap is small!
        req_high_delay = self._prepared(
            settings={"reply_quote_enabled": True, "reply_quote_policy": "probabilistic",
                      "group_auto_quote_policy": "probabilistic"},
            scrolled_count=1,
            elapsed_seconds=65.0,
        )
        with patch("companion_v2.conversation.group_view_rhythm.should_attach_probabilistic_quote",
                   return_value=(False, 0.1)):
            out_delay = prepare_core_reply_outbound_message(self._group_event(), req_high_delay, msg, segment_index=0)
        self.assertEqual([c.id for c in out_delay.chain if isinstance(c, Reply)], ["81001"])

        # 3. prev_was_self penalty lifted when target_distance >= 3 (still preserved at distance == 1).
        req_dist3 = self._prepared(
            settings={"group_auto_quote_policy": "probabilistic"},
            scrolled_count=3,
            elapsed_seconds=12.0,
            prev_group_message_was_self=True,
        )
        with patch("astrbot_host.core_reply_outbound.should_attach_probabilistic_quote",
                   return_value=(False, 0.2)) as draw:
            prepare_core_reply_outbound_message(self._group_event(), req_dist3, msg, segment_index=0)
        draw.assert_called_once()
        self.assertFalse(draw.call_args.kwargs["prev_was_self"])

        # 4. Opt-out policies are strictly honored even at distance=12 / elapsed=90s!
        for opt_out_settings in (
            {"group_auto_quote_policy": "never"},
            {"reply_quote_enabled": False, "group_auto_quote_policy": "probabilistic"},
            {"reply_quote_enabled": True, "reply_quote_group_enabled": False, "group_auto_quote_policy": "probabilistic"},
        ):
            req_opt_out = self._prepared(settings=opt_out_settings, scrolled_count=12, elapsed_seconds=90.0)
            out_opt = prepare_core_reply_outbound_message(self._group_event(), req_opt_out, msg, segment_index=0)
            self.assertEqual([c for c in out_opt.chain if isinstance(c, Reply)], [], opt_out_settings)

    def test_dual_speaker_merged_turn_forces_first_bubble_quote_per_slot(self):
        from astrbot.core.message.components import Reply
        from astrbot_host.core_reply_outbound import prepare_core_reply_outbound_message

        settings = {"reply_quote_enabled": True, "reply_quote_policy": "probabilistic",
                    "group_auto_quote_policy": "probabilistic"}
        req = self._prepared(settings=settings, scrolled_count=0, elapsed_seconds=1.0)
        route_s1_first = {"valid": True, "slot": "1", "sender_id": "20001", "quote_msg_id": "82001", "first_for_slot": True}
        route_s1_second = {"valid": True, "slot": "1", "sender_id": "20001", "quote_msg_id": "82001", "first_for_slot": False}
        route_s2_first = {"valid": True, "slot": "2", "sender_id": "20002", "quote_msg_id": "82002", "first_for_slot": True}
        route_forged = {"valid": False, "slot": "99", "sender_id": "", "quote_msg_id": ""}

        with patch("companion_v2.conversation.group_view_rhythm.should_attach_probabilistic_quote",
                   return_value=(False, 0.1)):
            out_s1_b1 = prepare_core_reply_outbound_message(
                self._group_event(route=route_s1_first), req, MessageChain(chain=[Plain("先回A第一句")]),
            )
            out_s1_b2 = prepare_core_reply_outbound_message(
                self._group_event(route=route_s1_second), req, MessageChain(chain=[Plain("补充A第二句")]),
            )
            out_s2_b1 = prepare_core_reply_outbound_message(
                self._group_event(route=route_s2_first), req, MessageChain(chain=[Plain("再回B第一句")]),
            )
            out_forged = prepare_core_reply_outbound_message(
                self._group_event(route=route_forged), req, MessageChain(chain=[Plain("伪造槽位")]),
            )

        self.assertEqual([c.id for c in out_s1_b1.chain if isinstance(c, Reply)], ["82001"])
        self.assertEqual([c.id for c in out_s1_b2.chain if isinstance(c, Reply)], [])
        self.assertEqual([c.id for c in out_s2_b1.chain if isinstance(c, Reply)], ["82002"])
        self.assertEqual([c.id for c in out_forged.chain if isinstance(c, Reply)], [])

    async def test_merged_dual_speaker_voice_prevents_two_unquoted_voices_on_qq(self):
        from astrbot.core.message.components import Record, Reply
        from astrbot_host.core_reply import restore_core_reply_event
        from astrbot_host.core_reply_followup_guard import GROUP_MULTITARGET_EXTRA
        from astrbot_host.core_reply_outbound import (
            prepare_core_reply_outbound_message,
            reconcile_multitarget_voice_specs,
        )
        from astrbot_host.core_reply_segmentation import send_managed_core_stream
        from companion_v2.conversation.voice_reply import VoiceReplyPolicy

        # 1. Unit check: reconcile_multitarget_voice_specs collapses on QQ (supports_voice_quote=False)
        specs = [
            {"slot": "1", "sender_id": "u1", "quote_msg_id": "901", "visible_text": "给A说一句", "spans": ((0, "给A说一句"),), "singing": False},
            {"slot": "2", "sender_id": "u2", "quote_msg_id": "902", "visible_text": "给B说一句", "spans": ((10, "给B说一句"),), "singing": False},
        ]
        ev_qq = NS(supports_voice_quote=False)
        rec_qq = reconcile_multitarget_voice_specs(ev_qq, specs)
        self.assertFalse(rec_qq["drop_voice"])
        self.assertEqual(rec_qq["slot_specs"], ())
        self.assertIn("给A说一句", rec_qq["visible_text"])
        self.assertIn("给B说一句", rec_qq["visible_text"])
        self.assertEqual(len(rec_qq["spans"]), 2)

        # If ONLY slot 2 explicitly asked for voice on QQ -> emit only slot 2's single voice!
        specs_one_explicit = [
            {**specs[0], "slot_voice_explicit_request": False},
            {**specs[1], "slot_voice_explicit_request": True},
        ]
        rec_explicit = reconcile_multitarget_voice_specs(ev_qq, specs_one_explicit)
        self.assertEqual(rec_explicit["slot_specs"], ())
        self.assertEqual(rec_explicit["visible_text"], "给B说一句")
        self.assertEqual(rec_explicit["quote_msg_id"], "902")

        # When platform supports voice quote (supports_voice_quote=True) -> keep per-slot specs!
        ev_quoted = NS(supports_voice_quote=True)
        rec_quoted = reconcile_multitarget_voice_specs(ev_quoted, specs)
        self.assertEqual(len(rec_quoted["slot_specs"]), 2)

        # 2. End-to-end send_managed_core_stream on QQ (supports_voice_quote=False): emits ONLY 1 voice!
        ev = FakeEvent()
        ev.unified_msg_origin = "qq:GroupMessage:mt-voice-qq"
        ev.get_platform_name = lambda: "aiocqhttp"
        ev.supports_voice_quote = False
        ev.get_result = lambda: NS(result_content_type=NS(name="LLM_RESULT"))
        ev.set_extra(
            GROUP_MULTITARGET_EXTRA,
            {
                "slots": [
                    {"slot": "1", "sender_id": "u1", "quote_msg_id": "95001", "display_name": "甲"},
                    {"slot": "2", "sender_id": "u2", "quote_msg_id": "95002", "display_name": "乙"},
                ],
                "slot_map": {
                    "1": {"slot": "1", "sender_id": "u1", "quote_msg_id": "95001", "display_name": "甲"},
                    "2": {"slot": "2", "sender_id": "u2", "quote_msg_id": "95002", "display_name": "乙"},
                },
            },
        )
        voice_policy = VoiceReplyPolicy(
            delivery_mode="voice_and_text",
            segment_mode="whole",
            trigger_mode="adaptive",
        )
        prepared = {
            "channel": "group",
            "event_id": "95001",
            "prompt_instruction": "背景",
            "voice_reply_policy": voice_policy,
            "outbound_settings": {"reply_quote_enabled": True, "reply_quote_policy": "probabilistic"},
            "segmentation_settings": {**asdict(SegmentationPolicy(min_segment_chars=2)), "part_gap_ms": 0},
            "post_delivery_sync": True,
        }

        async def _allow(_):
            return Outcome.success(True)

        prepare_core_reply_event(
            ev,
            prepared,
            authorize=_allow,
            prepare_send=lambda prep, msg, _auth, idx=0, cnt=1: prepare_core_reply_outbound_message(
                ev, prep, msg, segment_index=idx,
            ),
        )
        prepare_core_reply_segmentation(ev)
        core = ev.get_extra(CORE_REPLY_CONTEXT_EXTRA)
        rendered_texts = []

        async def _fake_render(*args, **kwargs):
            text_arg = kwargs.get("text") or next((a for a in args if isinstance(a, str)), "")
            rendered_texts.append(text_arg)
            return {"type": "record", "data": {"file": "base64://YQ=="}}

        core["_voice_async_runtime"] = {"renderer": _fake_render, "delivery": None}

        async def dual_gen():
            yield MessageChain(chain=[Plain(
                '<pc_reply slot="1"><pc_tts>先回甲这边</pc_tts></pc_reply>'
                '<pc_reply slot="2"><pc_tts>再回乙这边</pc_tts></pc_reply>'
            )])

        await send_managed_core_stream(ev, dual_gen())
        pending_media = core.get("_async_post_text_task")
        if pending_media is not None:
            await asyncio.wait_for(pending_media, timeout=3.0)

        voice_msgs = [args[0] for args, _ in ev.sent if any(isinstance(c, Record) for c in args[0].chain)]
        text_msgs = [args[0] for args, _ in ev.sent if any(isinstance(c, Plain) for c in args[0].chain)]
        # Strictly 1 unified voice bubble instead of 2 back-to-back unquoted voices!
        self.assertEqual(len(rendered_texts), 1)
        self.assertIn("先回甲这边", rendered_texts[0])
        self.assertIn("再回乙这边", rendered_texts[0])
        self.assertEqual(len(voice_msgs), 1)
        self.assertEqual(len(text_msgs), 2)
        self.assertEqual([str(c.id) for c in text_msgs[0].chain if isinstance(c, Reply)], ["95001"])
        self.assertEqual([str(c.id) for c in text_msgs[1].chain if isinstance(c, Reply)], ["95002"])
        restore_core_reply_event(ev)

    async def test_voice_highway_transient_timeout_retries_once_600ms_and_is_idempotent(self):
        from astrbot.core.message.components import Record
        from astrbot_host.core_reply_voice import (
            VOICE_HIGHWAY_RETRY_DELAY_SECONDS,
            is_transient_voice_highway_error,
            send_voice_part_with_highway_retry,
        )

        class ActionFailed(Exception):
            def __init__(self, message="", retcode=None):
                super().__init__(message)
                self.retcode = retcode

        # Classifier precision checks:
        self.assertTrue(is_transient_voice_highway_error(ActionFailed("Highway TCP upload timeout", retcode=1200)))
        self.assertTrue(is_transient_voice_highway_error(ActionFailed("", retcode=1200)))
        self.assertTrue(is_transient_voice_highway_error(TimeoutError("QQ highway upload timed out")))
        self.assertFalse(is_transient_voice_highway_error(ActionFailed()))  # bare ActionFailed -> no retry
        self.assertFalse(is_transient_voice_highway_error(TimeoutError()))  # bare ambiguous TimeoutError -> no retry
        self.assertFalse(is_transient_voice_highway_error(ActionFailed("group muted 禁言", retcode=1200)))
        self.assertFalse(is_transient_voice_highway_error(ActionFailed("forbidden", retcode=100)))

        # 1. Transient Highway failure recovers on 1 retry after 600ms backoff!
        calls = []

        async def _flaky_send():
            calls.append("attempt")
            if len(calls) == 1:
                raise ActionFailed("send_group_msg failed: Highway TCP upload timeout", retcode=1200)
            return {"message_id": "ok-1"}

        with patch("astrbot_host.core_reply_voice.asyncio.sleep", new_callable=AsyncMock) as sleep_mock:
            res = await send_voice_part_with_highway_retry(_flaky_send, event_ref="ev-hw-1")
        self.assertEqual(res, {"message_id": "ok-1"})
        self.assertEqual(len(calls), 2)
        sleep_mock.assert_awaited_once_with(VOICE_HIGHWAY_RETRY_DELAY_SECONDS)
        self.assertAlmostEqual(VOICE_HIGHWAY_RETRY_DELAY_SECONDS, 0.6)

        # 2. Idempotency: succeeded voice is NEVER sent twice!
        ok_calls = []

        async def _ok_send():
            ok_calls.append("sent")
            return True

        with patch("astrbot_host.core_reply_voice.asyncio.sleep", new_callable=AsyncMock) as sleep_mock:
            self.assertTrue(await send_voice_part_with_highway_retry(_ok_send))
        self.assertEqual(len(ok_calls), 1)
        sleep_mock.assert_not_awaited()

        # 3. Persistent Highway failure stops strictly after 1 retry (2 total attempts)!
        always_calls = []

        async def _always_fail():
            always_calls.append("fail")
            raise ActionFailed("Highway upload timeout", retcode=1200)

        with patch("astrbot_host.core_reply_voice.asyncio.sleep", new_callable=AsyncMock) as sleep_mock:
            with self.assertRaises(ActionFailed):
                await send_voice_part_with_highway_retry(_always_fail)
        self.assertEqual(len(always_calls), 2)
        sleep_mock.assert_awaited_once_with(0.6)

        # 4. Cancelled / discarded during 600ms backoff aborts without executing retry!
        aborted = [False]
        abort_calls = []

        async def _abort_send():
            abort_calls.append("try")
            raise ActionFailed("Highway upload timeout", retcode=1200)

        async def _flip_abort(_delay):
            aborted[0] = True

        with patch("astrbot_host.core_reply_voice.asyncio.sleep", side_effect=_flip_abort):
            with self.assertRaises(ActionFailed):
                await send_voice_part_with_highway_retry(
                    _abort_send,
                    can_retry=lambda: not aborted[0],
                )
        self.assertEqual(len(abort_calls), 1)

        # 5. Live guarded_send integration: Record retries once on Highway ActionFailed and succeeds without re-synthesis!
        ev = FakeEvent()
        ev.get_platform_name = lambda: "aiocqhttp"
        wire_attempts = []

        async def _transport_send(part, *args, **kwargs):
            wire_attempts.append(part)
            if any(isinstance(c, Record) for c in getattr(part, "chain", ())) and len(wire_attempts) == 1:
                raise ActionFailed("QQ Highway TCP timeout", retcode=1200)
            ev.sent.append(((part,), {}))
            return True

        ev.send = _transport_send
        prepared = {"channel": "group", "event_id": "hw-live-1"}

        async def _allow(_):
            return Outcome.success(True)

        prepare_core_reply_event(ev, prepared, authorize=_allow)
        activate_core_reply_delivery_guard(ev)
        with patch("astrbot_host.core_reply_voice.asyncio.sleep", new_callable=AsyncMock) as sleep_mock:
            await ev.send(MessageChain(chain=[Record(file="base64://YQ==")]))
        self.assertEqual(len(wire_attempts), 2)
        self.assertEqual(len(ev.sent), 1)
        sleep_mock.assert_awaited_once_with(0.6)

        # 6. Live deferred async group voice integration (_send_deferred_media_chain):
        #    transient Highway timeout retries once with the exact pre-synthesized audio (0 extra TTS)!
        from astrbot_host.core_reply import restore_core_reply_event
        from astrbot_host.core_reply_segmentation import send_managed_core_stream
        from companion_v2.conversation.voice_reply import VoiceReplyPolicy

        ev_def = FakeEvent()
        ev_def.unified_msg_origin = "qq:GroupMessage:hw-deferred-1"
        ev_def.get_platform_name = lambda: "aiocqhttp"
        ev_def.get_result = lambda: NS(result_content_type=NS(name="LLM_RESULT"))
        def_record_attempts = 0
        orig_def_send = ev_def.send

        async def _flaky_deferred_send(part, *args, **kwargs):
            nonlocal def_record_attempts
            if any(isinstance(c, Record) for c in getattr(part, "chain", ())):
                def_record_attempts += 1
                if def_record_attempts == 1:
                    raise ActionFailed("Highway upload timeout", retcode=1200)
            return await orig_def_send(part, *args, **kwargs)

        ev_def.send = _flaky_deferred_send
        tts_calls = 0

        async def _count_render(*args, **kwargs):
            nonlocal tts_calls
            tts_calls += 1
            return {"type": "record", "data": {"file": "base64://YQ=="}}

        prep_def = {
            "channel": "group",
            "event_id": "hw-def-1",
            "prompt_instruction": "背景",
            "voice_reply_policy": VoiceReplyPolicy(
                delivery_mode="voice_and_text", segment_mode="whole", trigger_mode="adaptive",
            ),
            "segmentation_settings": {**asdict(SegmentationPolicy(min_segment_chars=2)), "part_gap_ms": 0},
            "post_delivery_sync": True,
        }
        prepare_core_reply_event(ev_def, prep_def, authorize=_allow)
        prepare_core_reply_segmentation(ev_def)
        ev_def.get_extra(CORE_REPLY_CONTEXT_EXTRA)["_voice_async_runtime"] = {
            "renderer": _count_render,
            "delivery": None,
        }

        async def _one_gen():
            yield MessageChain(chain=[Plain("<pc_tts>语音重试测试</pc_tts>")])

        with patch("astrbot_host.core_reply_voice.asyncio.sleep", new_callable=AsyncMock) as sleep_mock:
            await send_managed_core_stream(ev_def, _one_gen())
        self.assertEqual(tts_calls, 1)  # Zero TTS re-synthesis!
        self.assertEqual(def_record_attempts, 2)  # Retried once on Highway timeout!
        self.assertEqual(
            sum(1 for args, _ in ev_def.sent if any(isinstance(c, Record) for c in args[0].chain)),
            1,
        )
        self.assertEqual(
            [call.args[0] for call in sleep_mock.await_args_list].count(0.6),
            1,
            sleep_mock.await_args_list,
        )
        restore_core_reply_event(ev_def)


if __name__ == "__main__":
    unittest.main()
