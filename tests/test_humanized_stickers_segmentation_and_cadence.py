"""Regression tests for non-blocking delayed post-reply stickers, turn-epoch ordering,
short lead & dual-mode segmentation, adaptive group quoting, eavesdrop framing,
echo-opener cadence detection, and live post-tool oral retelling cue injection.
"""

from __future__ import annotations

import asyncio
from dataclasses import asdict
import json
from pathlib import Path
import time
from types import SimpleNamespace as NS
import unittest

from tests import astrbot_data_root  # noqa: F401
from astrbot.core.agent.message import Message, ToolCall
from astrbot.core.message.components import At, Image, Plain, Reply
from astrbot.core.message.message_event_result import MessageChain

from astrbot_host.core_reply import (
    CORE_REPLY_CONTEXT_EXTRA,
    activate_core_reply_delivery_guard,
    await_core_reply_post_delivery,
    cancel_deferred_sticker_tasks,
    flush_deferred_sticker_tasks,
    is_bot_self_sent_message_id,
    prepare_core_reply_event,
)
from astrbot_host.core_reply_media_delivery import native_reply_messages
from astrbot_host.core_reply_outbound import (
    GROUP_AUTO_QUOTE_POLICIES,
    RECOMMENDED_GROUP_AUTO_QUOTE_POLICY,
    attach_post_reply_sticker_to_message,
    prepare_core_reply_outbound_message,
)
from astrbot_host.core_reply_reaction_delivery import (
    clear_reaction_group_turn_epochs,
    is_deferred_bubble_superseded,
    record_session_turn_epoch,
)
from astrbot_host.core_reply_tool_guard import mark_managed_turn
from astrbot_host.core_reply_wire_projection import project_wire_messages
from companion_v2.conversation.group_context import (
    GROUP_EAVESDROP_NON_RECIPIENT_HEADER,
    build_group_eavesdrop_non_recipient_framing,
)
from companion_v2.conversation.humanized_expression import (
    CANDID_UNCERTAINTY_GUIDANCE,
    DEFAULT_PROMPT as HUMANIZED_DEFAULT_PROMPT,
    candid_uncertainty_hint,
)
from companion_v2.conversation.passive_cadence import (
    TOOL_ORAL_RETELLING_HEADER,
    build_tool_oral_retelling_cue,
    compose_cadence_cue,
    detect_passive_cadence_streaks,
    detect_user_echo_opener,
)
from companion_v2.conversation.reply_settings import validate as validate_reply_settings
from companion_v2.conversation.segmentation import (
    SegmentationPolicy,
    verify_segmentation_zero_tampering,
)
from companion_v2.conversation.stream_segments import TextSegmentStream
from companion_v2.conversation.voice_reply import VoiceReplyPolicy, separate_spoken
from companion_v2.expression.post_reply_sticker import (
    DEFAULT_POST_REPLY_STICKER_DELAY_MAX_SECONDS,
    DEFAULT_POST_REPLY_STICKER_DELAY_MIN_SECONDS,
    PostReplyStickerMatcher,
    compute_post_reply_sticker_delay_seconds,
)
from companion_v2.foundation.outcome import Outcome
from tests.test_astrbot_core_reply import FakeEvent


class DelayedStickerAndTurnEpochTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        clear_reaction_group_turn_epochs()

    def tearDown(self):
        clear_reaction_group_turn_epochs()

    def test_after_text_sticker_computes_deterministic_2_to_5_5s_delay_and_separates_pure_image_bubble(self):
        d1 = compute_post_reply_sticker_delay_seconds(seed="grp:item1:1")
        d2 = compute_post_reply_sticker_delay_seconds(seed="grp:item1:1")
        self.assertEqual(d1, d2)
        self.assertGreaterEqual(d1, DEFAULT_POST_REPLY_STICKER_DELAY_MIN_SECONDS)
        self.assertLessEqual(d1, DEFAULT_POST_REPLY_STICKER_DELAY_MAX_SECONDS)

        matcher = PostReplyStickerMatcher(min_score=0.5, send_probability=1.0)
        cand = {"id": "stk-1", "url": "https://example.com/stk.png", "score": 0.92}
        decision = matcher.match(
            scope_key="grp-1",
            reply_text="哈哈太离谱了",
            candidates=(cand,),
            placement_mode="after_text",
            seed="seed-a",
        )
        self.assertTrue(decision.selected)
        self.assertEqual(decision.placement, "after_text")
        self.assertEqual(decision.delivery_mode, "separate_message")
        self.assertGreaterEqual(decision.delay_seconds, 2.0)
        self.assertLessEqual(decision.delay_seconds, 5.5)

        ev = FakeEvent()
        ev.unified_msg_origin = "aiocqhttp:GroupMessage:g100"
        ev.get_platform_name = lambda: "aiocqhttp"
        record_session_turn_epoch(ev, "turn-1")
        prepared = {
            "channel": "group",
            "turn_id": "turn-1",
            "event_id": "ev-1",
            "post_reply_sticker_settings": {
                "post_reply_sticker_enabled": True,
                "post_reply_sticker_min_score": 0.5,
                "post_reply_sticker_probability": 1.0,
                "post_reply_sticker_placement_mode": "after_text",
            },
            "post_reply_sticker_candidates": (cand,),
        }
        base_msg = MessageChain(chain=[Reply(id="1001"), Plain("哈哈太离谱了")])
        attached = attach_post_reply_sticker_to_message(
            ev, prepared, base_msg, matcher=PostReplyStickerMatcher(min_score=0.5, send_probability=1.0), seed="seed-a"
        )
        parts = native_reply_messages(ev, attached)
        self.assertEqual(len(parts), 2)
        self.assertTrue(any(isinstance(c, Reply) for c in parts[0].chain))
        self.assertTrue(any(isinstance(c, Plain) for c in parts[0].chain))
        self.assertEqual(len(parts[1].chain), 1)
        self.assertIsInstance(parts[1].chain[0], Image)

    async def test_delayed_sticker_is_non_blocking_and_drops_on_newer_turn_epoch(self):
        ev_old = FakeEvent()
        ev_old.unified_msg_origin = "aiocqhttp:GroupMessage:g200"
        ev_old.get_platform_name = lambda: "aiocqhttp"
        ev_old.get_result = lambda: NS(result_content_type=NS(name="LLM_RESULT"))
        cand = {"id": "stk-2", "url": "https://example.com/stk2.png", "score": 0.95}
        # Deliberately omit turn_id & event_id to verify fallback epoch token is generated!
        prepared_old = {
            "channel": "group",
            "post_reply_sticker_delay_override": 0.25,
            "post_reply_sticker_settings": {
                "post_reply_sticker_enabled": True,
                "post_reply_sticker_min_score": 0.5,
                "post_reply_sticker_probability": 1.0,
                "post_reply_sticker_placement_mode": "after_text",
            },
            "post_reply_sticker_candidates": (cand,),
        }

        async def allow(_):
            return Outcome.success(True)

        prepare_core_reply_event(ev_old, prepared_old, authorize=allow)
        activate_core_reply_delivery_guard(ev_old)
        state_old = ev_old.get_extra(CORE_REPLY_CONTEXT_EXTRA)
        self.assertGreater(int(state_old.get("_session_turn_epoch") or 0), 0)

        msg = MessageChain(chain=[Plain("晚安啦")])
        attached = attach_post_reply_sticker_to_message(
            ev_old,
            prepared_old,
            msg,
            matcher=PostReplyStickerMatcher(min_score=0.5, send_probability=1.0),
            seed="seed-nonblock",
        )
        state_old["_post_reply_sticker_attempted"] = True

        # event.send() MUST return immediately (non-blocking) without holding session lock across delay!
        t0 = time.monotonic()
        await ev_old.send(attached)
        elapsed_send = time.monotonic() - t0
        self.assertLess(elapsed_send, 0.15)
        self.assertEqual(len(ev_old.sent), 1)
        self.assertEqual(ev_old.sent[0][0][0].get_plain_text(), "晚安啦")

        # Newer turn arrives while background sticker task is sleeping -> supersedes sticker!
        ev_morning = FakeEvent()
        ev_morning.unified_msg_origin = ev_old.unified_msg_origin
        record_session_turn_epoch(ev_morning, "turn-morning")
        await flush_deferred_sticker_tasks(ev_old, timeout=2.0)
        self.assertEqual(len(ev_old.sent), 1)

        # When NO newer turn arrives, background task delivers the delayed pure-image sticker!
        ev_ok = FakeEvent()
        ev_ok.unified_msg_origin = "aiocqhttp:GroupMessage:g201"
        ev_ok.get_platform_name = lambda: "aiocqhttp"
        ev_ok.get_result = lambda: NS(result_content_type=NS(name="LLM_RESULT"))
        base_wire_send = ev_ok.send

        async def _wire_with_mid(msg, *a, **kw):
            await base_wire_send(msg, *a, **kw)
            return {"message_id": f"stk-mid-{len(ev_ok.sent)}"}

        ev_ok.send = _wire_with_mid
        prepared_ok = {
            **prepared_old,
            "turn_id": "turn-ok",
            "post_reply_sticker_delay_override": 0.05,
        }
        prepare_core_reply_event(ev_ok, prepared_ok, authorize=allow)
        activate_core_reply_delivery_guard(ev_ok)
        attached_ok = attach_post_reply_sticker_to_message(
            ev_ok,
            prepared_ok,
            MessageChain(chain=[Plain("好耶")]),
            matcher=PostReplyStickerMatcher(min_score=0.5, send_probability=1.0),
            seed="seed-ok",
        )
        ev_ok.get_extra(CORE_REPLY_CONTEXT_EXTRA)["_post_reply_sticker_attempted"] = True
        await ev_ok.send(attached_ok)
        await flush_deferred_sticker_tasks(ev_ok, timeout=2.0)
        self.assertEqual(len(ev_ok.sent), 2)
        self.assertEqual(ev_ok.sent[0][0][0].get_plain_text(), "好耶")
        self.assertTrue(any(isinstance(c, Image) for c in ev_ok.sent[1][0][0].chain))
        self.assertTrue(is_bot_self_sent_message_id(ev_ok, "stk-mid-2"))
        # Delayed sticker delivery also records on _GROUP_SCROLL_TRACKER for accurate quote distance
        from astrbot_host.core_reply_outbound import _GROUP_SCROLL_TRACKER
        self.assertIsNotNone(_GROUP_SCROLL_TRACKER.message(ev_ok.unified_msg_origin, "stk-mid-2"))

        # cancel_deferred_sticker_tasks cancels pending sleeping sticker tasks cleanly
        ev_cancel = FakeEvent()
        ev_cancel.unified_msg_origin = "aiocqhttp:GroupMessage:g202"
        ev_cancel.get_platform_name = lambda: "aiocqhttp"
        ev_cancel.get_result = lambda: NS(result_content_type=NS(name="LLM_RESULT"))
        prepared_cancel = {**prepared_old, "turn_id": "turn-cancel", "post_reply_sticker_delay_override": 5.0}
        prepare_core_reply_event(ev_cancel, prepared_cancel, authorize=allow)
        activate_core_reply_delivery_guard(ev_cancel)
        attached_cancel = attach_post_reply_sticker_to_message(
            ev_cancel,
            prepared_cancel,
            MessageChain(chain=[Plain("待取消")]),
            matcher=PostReplyStickerMatcher(min_score=0.5, send_probability=1.0),
            seed="seed-cancel",
        )
        state_cancel = ev_cancel.get_extra(CORE_REPLY_CONTEXT_EXTRA)
        state_cancel["_post_reply_sticker_attempted"] = True
        await ev_cancel.send(attached_cancel)
        self.assertEqual(cancel_deferred_sticker_tasks(state_cancel), 1)
        await flush_deferred_sticker_tasks(ev_cancel, timeout=1.0)
        self.assertEqual(len(ev_cancel.sent), 1)

        # await_core_reply_post_delivery preserves original RuntimeError even when remaining budget hits 0
        # AND shields sleeping sticker tasks from premature cancellation!
        ev_shared = FakeEvent()
        sticker_cancelled = False

        async def _fail_post():
            await asyncio.sleep(0.01)
            raise RuntimeError("boom")

        async def _slow_sticker():
            nonlocal sticker_cancelled
            try:
                await asyncio.sleep(0.5)
            except asyncio.CancelledError:
                sticker_cancelled = True
                raise

        t_post = asyncio.create_task(_fail_post())
        t_stk = asyncio.create_task(_slow_sticker())
        ev_shared.set_extra(
            CORE_REPLY_CONTEXT_EXTRA,
            {"_post_delivery_task": t_post, "_deferred_sticker_tasks": {t_stk}},
        )
        with self.assertRaisesRegex(RuntimeError, "boom"):
            await await_core_reply_post_delivery(ev_shared, timeout=0.12)
        self.assertFalse(sticker_cancelled)
        t_stk.cancel()
        await asyncio.gather(t_stk, return_exceptions=True)

        # Private-session cross-turn check via is_deferred_bubble_superseded
        priv_ev = FakeEvent()
        priv_ev.unified_msg_origin = "aiocqhttp:FriendMessage:u888"
        ep1 = record_session_turn_epoch(priv_ev, "priv-turn-1")
        record_session_turn_epoch(priv_ev, "priv-turn-2")
        stale_part = MessageChain(chain=[Plain("旧轮次晚安尾泡")])
        self.assertTrue(
            is_deferred_bubble_superseded(
                priv_ev,
                {"turn_id": "priv-turn-1", "_session_turn_epoch": ep1},
                stale_part,
            )
        )


class HumanizedSegmentationTests(unittest.TestCase):
    def test_short_lead_bubble_default_on_opt_out_and_schema_exposure(self):
        schema_path = Path(__file__).resolve().parents[1] / "_conf_schema.json"
        schema = json.loads(schema_path.read_text(encoding="utf-8"))
        seg_items = schema["segmentation"]["items"]
        self.assertIn("allow_short_lead_bubble", seg_items)
        self.assertTrue(seg_items["allow_short_lead_bubble"]["default"])
        self.assertIn("strip_trailing_bubble_period", seg_items)
        self.assertFalse(seg_items["strip_trailing_bubble_period"]["default"])

        source = "哈哈！你这都能想出来啊，我也真服了你了。"
        legacy_off = SegmentationPolicy(
            enabled=True,
            min_segment_chars=5,
            max_segments=5,
            allow_short_lead_bubble=False,
        )
        self.assertEqual(legacy_off.parts(source), (source,))

        default_on = SegmentationPolicy(
            enabled=True,
            min_segment_chars=5,
            max_segments=5,
        )
        parts = default_on.parts(source)
        self.assertEqual(parts, ("哈哈！", "你这都能想出来啊，我也真服了你了。"))
        self.assertTrue(verify_segmentation_zero_tampering(source, parts))
        # Neutral declarative / ellipsis clauses under min_segment_chars=5 MUST stay merged!
        self.assertEqual(default_on.parts("上课呢…偷偷瞄一眼。怎么啦，这个点找我？"), ("上课呢…偷偷瞄一眼。", "怎么啦，这个点找我？"))
        self.assertEqual(default_on.parts("第一段。第一段正文。"), ("第一段。第一段正文。",))
        # Monotonicity: lowering min_segment_chars from 5 to 4 MUST NOT disable 3-char short lead!
        min4 = SegmentationPolicy(enabled=True, min_segment_chars=4, max_segments=5)
        self.assertEqual(
            min4.parts("哈哈！我刚买完奶茶回来路上还下大雨了。"),
            ("哈哈！", "我刚买完奶茶回来路上还下大雨了。"),
        )

    def test_strip_trailing_bubble_period_opt_in_and_tts_untouched(self):
        raw_voice_reply = '<pc_tts>おはよう。</pc_tts>今天天气真好。我们去散步吧！'
        visible_text, spoken_spans = separate_spoken(
            raw_voice_reply,
            VoiceReplyPolicy(generation_mode="model_tag", language="ja", foreign_text_mode="translation"),
        )
        self.assertTrue(any("おはよう。" in str(s) for s in spoken_spans), spoken_spans)

        policy = SegmentationPolicy(
            enabled=True,
            min_segment_chars=4,
            max_segments=5,
            strip_trailing_bubble_period=True,
        )
        parts = policy.parts(visible_text)
        self.assertEqual(parts, ("今天天气真好", "我们去散步吧！"))
        self.assertTrue(verify_segmentation_zero_tampering(visible_text, parts, allow_trailing_period=True))
        emo = policy.parts("真的吗？太棒啦！好耶~呜呜…")
        self.assertEqual("".join(emo), "真的吗？太棒啦！好耶~呜呜…")
        long_line = "这是一段故意写得很长很长超过三十五个可见字符而且不该剥离句号的正式说明句子。"
        self.assertEqual(policy.parts(long_line), (long_line,))

        stream = TextSegmentStream(policy)
        emitted = list(stream.feed("今天天气真好。")) + list(stream.feed("我们去散步吧！")) + list(stream.finish())
        self.assertEqual(emitted, ["今天天气真好", "我们去散步吧！"])

        legacy_payload = {**asdict(SegmentationPolicy()), "streaming": False, "part_gap_ms": 0}
        legacy_payload.pop("allow_short_lead_bubble")
        legacy_payload.pop("strip_trailing_bubble_period")
        parsed = validate_reply_settings(legacy_payload)
        self.assertTrue(parsed.allow_short_lead_bubble)
        self.assertFalse(parsed.strip_trailing_bubble_period)

    def test_dual_mode_short_and_normal_lead_before_structured_list_zero_comma_seams(self):
        policy = SegmentationPolicy(enabled=True, min_segment_chars=5, max_segments=5)

        source_long_lead = "给你整理好了三步：\n1. 先打开配置文件。\n2. 修改对应参数。\n3. 保存并重启服务。"
        parts_long = policy.parts(source_long_lead)
        self.assertEqual(len(parts_long), 2)
        self.assertEqual(parts_long[0].strip(), "给你整理好了三步：")
        self.assertEqual(parts_long[1], "1. 先打开配置文件。\n2. 修改对应参数。\n3. 保存并重启服务。")
        self.assertTrue(verify_segmentation_zero_tampering(source_long_lead, parts_long))

        # Short 3-char colon lead (< min_segment_chars=5) before structured list MUST still split cleanly!
        source_short_lead = "看下：\n1. 第一步\n2. 第二步"
        parts_short = policy.parts(source_short_lead)
        self.assertEqual(parts_short, ("看下：\n", "1. 第一步\n2. 第二步"))
        self.assertTrue(verify_segmentation_zero_tampering(source_short_lead, parts_short))

        # llm_controlled=True respects explicit model grouping around fenced code blocks!
        from companion_v2.conversation.segment_control import LLM_SEGMENT_MARKER
        llm_policy = SegmentationPolicy(enabled=True, llm_controlled=True)
        llm_source = f"我在这里 👩‍💻。\n{LLM_SEGMENT_MARKER}\n慢慢说。\n\n```python\nprint('hello。')\n```"
        self.assertEqual(
            tuple(p.strip() for p in llm_policy.parts(llm_source)),
            ("我在这里 👩‍💻。", "慢慢说。\n\n```python\nprint('hello。')\n```"),
        )


class QuoteEavesdropCadenceAndRetellingTests(unittest.TestCase):
    def test_recommended_quote_policy_and_explicit_mK_overrides_prefilled_quote(self):
        self.assertEqual(RECOMMENDED_GROUP_AUTO_QUOTE_POLICY, "smart_pushed")
        self.assertIn("smart_pushed", GROUP_AUTO_QUOTE_POLICIES)

        ev = NS(get_extra=lambda k, d=None: None)
        prepared = {
            "channel": "group",
            "event_id": "1001",
            "native_inputs": [("1001", "2001")],
            "message_alias_map": {"m1": "1001", "m2": "1002"},
            "message_alias_meta": {
                "m1": {"sender_id": "2001", "distance_from_latest": 0},
                "m2": {"sender_id": "2002", "distance_from_latest": 3},
            },
            "quote_alias": "m1",
            "outbound_settings": {
                "reply_quote_enabled": False,
                "reply_quote_group_enabled": True,
                "group_auto_quote_policy": "smart_pushed",
                "reply_mention_speaker_enabled": False,
                "component_order": "[]",
            },
        }
        b1 = prepare_core_reply_outbound_message(
            ev, prepared, MessageChain(chain=[Plain("哈哈笑死")]), segment_index=0
        )
        self.assertFalse(any(isinstance(c, Reply) for c in b1.chain))
        self.assertFalse(any(isinstance(c, At) for c in b1.chain))

        b2 = prepare_core_reply_outbound_message(
            ev, prepared, MessageChain(chain=[Plain("对了晚上吃啥")]), segment_index=1
        )
        self.assertFalse(any(isinstance(c, Reply) for c in b2.chain))

        b3 = prepare_core_reply_outbound_message(
            ev, prepared, MessageChain(chain=[Plain("[m2] 你刚才那个方案我看过觉得行")]), segment_index=2
        )
        replies = [c for c in b3.chain if isinstance(c, Reply)]
        self.assertEqual(len(replies), 1)
        self.assertEqual(str(replies[0].id), "1002")
        self.assertEqual(b3.get_plain_text(), "你刚才那个方案我看过觉得行")

        # Explicit [m2] on segment 0 when default auto-quote pre-filled m1 MUST override to 1002!
        prepared_always = {
            **prepared,
            "outbound_settings": {
                **prepared["outbound_settings"],
                "reply_quote_enabled": True,
                "group_auto_quote_policy": "always",
            },
        }
        b_override = prepare_core_reply_outbound_message(
            ev, prepared_always, MessageChain(chain=[Plain("[m2] 我是回复你的")]), segment_index=0
        )
        replies_ov = [c for c in b_override.chain if isinstance(c, Reply)]
        self.assertEqual(len(replies_ov), 1)
        self.assertEqual(str(replies_ov[0].id), "1002")

    def test_eavesdrop_concise_zone_c_framing(self):
        cue = build_group_eavesdrop_non_recipient_framing(
            channel="group",
            enabled=True,
            is_directly_addressed=False,
            speaker_label="阿明",
            talking_to="阿明 -> 小红",
        )
        self.assertTrue(cue.startswith(GROUP_EAVESDROP_NON_RECIPIENT_HEADER))
        self.assertIn("轻搭一茬", cue)
        self.assertIn("不抢麦", cue)
        self.assertIn("并不是直接@你", cue)

    def test_echo_opener_handles_punctuation_only_replies_and_dialogue_view_alignment(self):
        # Punctuation / ellipsis / wave-only replies MUST return 0.0 without IndexError!
        for punct_reply in ("……", "...", "~~~", "——", "   ", "？！"):
            self.assertEqual(detect_user_echo_opener(punct_reply, "今天好累"), 0.0)

        high_overlap = detect_user_echo_opener("今天下雨好冷啊，记得加件衣服。", "今天下雨好冷啊")
        self.assertGreaterEqual(high_overlap, 0.65)
        low_overlap = detect_user_echo_opener("那待会别出门了，在家喝热茶吧。", "今天下雨好冷啊")
        self.assertLess(low_overlap, 0.4)

        # True (user -> assistant) pairing via dialogue_view handles trailing current user message accurately
        dialogue_view = (
            ("user", "今天下雨好冷啊"),
            ("assistant", "今天下雨好冷啊，你多穿点。"),
            ("user", "明天要早起开会"),
            ("assistant", "明天要早起开会啊，真辛苦。"),
            ("user", "中午吃啥"),
        )
        sig = detect_passive_cadence_streaks(
            recent_assistant_turns=["今天下雨好冷啊，你多穿点。", "明天要早起开会啊，真辛苦。"],
            recent_user_turns=["今天下雨好冷啊", "明天要早起开会", "中午吃啥"],
            dialogue_view=dialogue_view,
            current_user_text="中午吃啥",
        )
        self.assertTrue(sig.user_echo_opener_triggered)
        self.assertIn("user_echo_opener", sig.reasons)
        cue = compose_cadence_cue(sig)
        self.assertIsNotNone(cue)
        self.assertIn("复读对方原话", cue)

    def test_echo_opener_keeps_real_history_matching_current_user_text(self):
        dialogue_view = (
            {"role": "user", "text": "今天下雨好冷啊"},
            {"role": "assistant", "text": "今天下雨好冷啊，记得带伞。"},
            {"role": "user", "text": "明早要开会"},
            {"role": "assistant", "text": "明早要开会，记得定闹钟。"},
        )
        sig = detect_passive_cadence_streaks(
            recent_assistant_turns=[
                "今天下雨好冷啊，记得带伞。",
                "明早要开会，记得定闹钟。",
            ],
            recent_user_turns=["今天下雨好冷啊", "明早要开会"],
            dialogue_view=dialogue_view,
            current_user_text="明早要开会",
        )
        self.assertEqual(sig.user_echo_opener_hits, 2)
        self.assertTrue(sig.user_echo_opener_triggered)
        self.assertIn("user_echo_opener", sig.reasons)

    def test_echo_opener_pairs_dialogue_view_even_when_list_counts_differ(self):
        dialogue_view = (
            ("user", "今天下雨好冷啊"),
            ("assistant", "今天下雨好冷啊，记得带伞。"),
            ("user", "明早要开会"),
            ("assistant", "明早要开会，记得定闹钟。"),
            ("user", "中午吃啥"),
        )
        sig = detect_passive_cadence_streaks(
            recent_assistant_turns=[
                "今天下雨好冷啊，记得带伞。",
                "明早要开会，记得定闹钟。",
                "那待会别出门了，在家喝热茶吧。",
            ],
            recent_user_turns=["今天下雨好冷啊", "明早要开会"],
            dialogue_view=dialogue_view,
            current_user_text="中午吃啥",
        )
        self.assertEqual(sig.user_echo_opener_hits, 2)
        self.assertTrue(sig.user_echo_opener_triggered)

    def test_echo_opener_does_not_guess_pairs_without_ordered_dialogue_view(self):
        sig = detect_passive_cadence_streaks(
            recent_assistant_turns=[
                "今天下雨好冷啊，记得带伞。",
                "明早要开会，记得定闹钟。",
            ],
            recent_user_turns=["今天下雨好冷啊", "明早要开会", "中午吃啥"],
            current_user_text="中午吃啥",
        )
        self.assertEqual(sig.user_echo_opener_hits, 0)
        self.assertFalse(sig.user_echo_opener_triggered)
        self.assertNotIn("user_echo_opener", sig.reasons)

        equal_counts = detect_passive_cadence_streaks(
            recent_assistant_turns=[
                "今天下雨好冷啊，记得带伞。",
                "明早要开会，记得定闹钟。",
            ],
            recent_user_turns=["今天下雨好冷啊", "明早要开会"],
            current_user_text="明早要开会",
        )
        self.assertEqual(equal_counts.user_echo_opener_hits, 0)
        self.assertFalse(equal_counts.user_echo_opener_triggered)

    def test_echo_opener_does_not_bridge_an_empty_media_turn(self):
        sig = detect_passive_cadence_streaks(
            recent_assistant_turns=["今天下雨好冷啊，记得带伞。"],
            recent_user_turns=["今天下雨好冷啊"],
            dialogue_view=(
                ("user", "今天下雨好冷啊"),
                ("user", "[图片]"),
                ("assistant", "今天下雨好冷啊，记得带伞。"),
            ),
        )
        self.assertEqual(sig.user_echo_opener_hits, 0)
        self.assertFalse(sig.user_echo_opener_triggered)

    def test_echo_opener_does_not_bridge_a_non_chat_dialogue_entry(self):
        sig = detect_passive_cadence_streaks(
            recent_assistant_turns=["今天下雨好冷啊，记得带伞。"],
            recent_user_turns=["今天下雨好冷啊"],
            dialogue_view=(
                {"role": "user", "text": "今天下雨好冷啊"},
                {"role": "system", "text": "内部提示"},
                {"role": "assistant", "text": "今天下雨好冷啊，记得带伞。"},
            ),
        )
        self.assertEqual(sig.user_echo_opener_hits, 0)
        self.assertFalse(sig.user_echo_opener_triggered)

    def test_host_projection_keeps_media_barrier_for_echo_pairing(self):
        from astrbot_host.core_reply_cadence import _merge_adjacent_turns, _turns_from_request_contexts

        assistant_turns, user_turns, dialogue_view = _merge_adjacent_turns(
            [
                {"role": "user", "text": "今天下雨好冷啊", "round_key": "r1"},
                {"role": "user", "text": "[图片 1]", "round_key": "r2"},
                {"role": "assistant", "text": "今天下雨好冷啊，记得带伞。", "round_key": "r3"},
            ]
        )
        self.assertEqual(assistant_turns, ("今天下雨好冷啊，记得带伞。",))
        self.assertEqual(user_turns, ("今天下雨好冷啊",))
        self.assertEqual(
            dialogue_view,
            [
                {"role": "user", "text": "今天下雨好冷啊"},
                {"role": "user", "text": ""},
                {"role": "assistant", "text": "今天下雨好冷啊，记得带伞。"},
            ],
        )
        sig = detect_passive_cadence_streaks(
            assistant_turns,
            recent_user_turns=user_turns,
            dialogue_view=dialogue_view,
        )
        self.assertEqual(sig.user_echo_opener_hits, 0)
        self.assertFalse(sig.user_echo_opener_triggered)

        # A media bubble in the same user round is part of that turn, not a barrier.
        same_round_assistant, same_round_user, same_round_view = _merge_adjacent_turns(
            [
                {"role": "user", "text": "今天下雨好冷啊", "round_key": "r1"},
                {"role": "user", "text": "[图片 1]", "round_key": "r1"},
                {"role": "assistant", "text": "今天下雨好冷啊，记得带伞。", "round_key": "r1"},
            ]
        )
        self.assertEqual(same_round_user, ("今天下雨好冷啊",))
        self.assertEqual(
            same_round_view,
            [
                {"role": "user", "text": "今天下雨好冷啊"},
                {"role": "assistant", "text": "今天下雨好冷啊，记得带伞。"},
            ],
        )
        same_round_sig = detect_passive_cadence_streaks(
            same_round_assistant,
            recent_user_turns=same_round_user,
            dialogue_view=same_round_view,
        )
        self.assertEqual(same_round_sig.user_echo_opener_hits, 1)
        self.assertFalse(same_round_sig.user_echo_opener_triggered)

        req = NS(
            contexts=[
                {"role": "user", "content": "今天下雨好冷啊"},
                {"role": "user", "content": [{"type": "image_url", "image_url": {"url": "x"}}]},
                {"role": "assistant", "content": "今天下雨好冷啊，记得带伞。"},
            ]
        )
        ctx_assistant, ctx_user, ctx_view = _turns_from_request_contexts(req)
        self.assertEqual(ctx_assistant, ("今天下雨好冷啊，记得带伞。",))
        self.assertEqual(ctx_user, ("今天下雨好冷啊",))
        self.assertEqual([item["role"] for item in ctx_view], ["user", "user", "assistant"])
        self.assertEqual(ctx_view[1]["text"], "")
        ctx_sig = detect_passive_cadence_streaks(
            ctx_assistant,
            recent_user_turns=ctx_user,
            dialogue_view=ctx_view,
        )
        self.assertEqual(ctx_sig.user_echo_opener_hits, 0)
        self.assertFalse(ctx_sig.user_echo_opener_triggered)

    def test_live_wire_projection_injects_tool_oral_retelling_cue_and_candid_uncertainty(self):
        oral_cue = build_tool_oral_retelling_cue(tool_names=["web_search_tavily"], posture="casual_banter")
        self.assertTrue(oral_cue.startswith(TOOL_ORAL_RETELLING_HEADER))
        self.assertEqual(build_tool_oral_retelling_cue(tool_names=["memory_read"], posture="casual_banter"), "")
        self.assertEqual(build_tool_oral_retelling_cue(tool_names=["web_search"], posture="practical_task"), "")

        # End-to-end production path: project_wire_messages populates prepared["recent_search_tool_names"]
        # and injects Zone C oral-retelling hint onto the active turn's Zone C user message copy-on-write
        # while keeping ALL role=="tool" payloads 100% verbatim untouched!
        extras: dict = {}
        prepared: dict = {"channel": "private", "cadence_posture": "casual_banter"}
        extras[CORE_REPLY_CONTEXT_EXTRA] = {"prepared": prepared}
        ev = NS(
            unified_msg_origin="qq:FriendMessage:u-retell",
            get_extra=extras.get,
            set_extra=extras.__setitem__,
        )
        mark_managed_turn(ev, channel="private", event_ref="ev-retell")
        call = ToolCall(id="tc-1", function=ToolCall.FunctionBody(name="web_search_tavily", arguments='{"q":"天气"}'))
        msgs = [
            Message(role="system", content="sys"),
            Message(role="user", content="明天北京天气怎么样"),
            Message(role="assistant", content=None, tool_calls=[call]),
            Message(role="tool", tool_call_id="tc-1", content='{"forecast": "晴，12度"}'),
        ]
        projected, _ = project_wire_messages(msgs, event=ev, include_orphan_pairing=False)
        self.assertEqual(prepared.get("recent_search_tool_names"), ("web_search_tavily",))
        self.assertIn(TOOL_ORAL_RETELLING_HEADER, str(projected[1].content))
        # Active-turn role=="tool" payload MUST stay 100% verbatim untouched!
        self.assertEqual(projected[3].content, msgs[3].content)
        # Original user message MUST NOT be mutated!
        self.assertNotIn(TOOL_ORAL_RETELLING_HEADER, str(msgs[1].content))

        # Multi-step tool loop: adding a 2nd tool call keeps Zone C user message byte-identical
        # and leaves BOTH tool outputs completely untouched — zero intra-turn prefix churn!
        call2 = ToolCall(id="tc-2", function=ToolCall.FunctionBody(name="memory_read", arguments='{}'))
        msgs_step2 = [
            *msgs,
            Message(role="assistant", content=None, tool_calls=[call2]),
            Message(role="tool", tool_call_id="tc-2", content='{"note":"ok"}'),
        ]
        projected_step2, _ = project_wire_messages(msgs_step2, event=ev, include_orphan_pairing=False)
        self.assertEqual(projected_step2[1].content, projected[1].content)
        self.assertEqual(projected_step2[3].content, msgs[3].content)
        self.assertEqual(projected_step2[5].content, msgs_step2[5].content)

        # Turn without explicit chat posture leaves ALL active-turn messages 100% untouched!
        extras_no_posture = {CORE_REPLY_CONTEXT_EXTRA: {"prepared": {"channel": "private"}}}
        ev_np = NS(
            unified_msg_origin="qq:FriendMessage:u-np",
            get_extra=extras_no_posture.get,
            set_extra=extras_no_posture.__setitem__,
        )
        mark_managed_turn(ev_np, channel="private", event_ref="ev-np")
        proj_np, _ = project_wire_messages(msgs, event=ev_np, include_orphan_pairing=False)
        self.assertEqual(proj_np[1].content, msgs[1].content)
        self.assertEqual(proj_np[3].content, msgs[3].content)

        self.assertIn("不知道", CANDID_UNCERTAINTY_GUIDANCE)
        self.assertEqual(candid_uncertainty_hint(), CANDID_UNCERTAINTY_GUIDANCE)
        self.assertIn("不知道", HUMANIZED_DEFAULT_PROMPT)

    def test_delayed_sticker_silent_denial_history_writeback_and_receipts_wait(self):
        from astrbot_host.core_reply import finish_core_reply_presence
        from astrbot_host.core_reply_outbound import _build_post_reply_sticker_marker
        from companion_v2.expression.post_reply_sticker import PostReplyStickerDecision

        async def _run_case(*, allow_second_auth: bool, supersede: bool = False):
            extras: dict = {}
            sent_wires: list = []
            denied_calls: list = []
            sent_texts: list[str] = []
            receipt_finished: list[bool] = []
            auth_calls = [0]

            class _FakeEvent:
                unified_msg_origin = "qq:GroupMessage:g-delayed-stk"

                def get_extra(self, key, default=None):
                    return extras.get(key, default)

                def set_extra(self, key, val):
                    extras[key] = val

                async def send(self, msg, *a, **kw):
                    sent_wires.append(msg)
                    return {"message_id": f"mid-{len(sent_wires)}"}

            ev = _FakeEvent()

            async def _auth(_prep):
                auth_calls[0] += 1
                if auth_calls[0] >= 2 and not allow_second_auth:
                    raise RuntimeError("late connection switch")
                return NS(is_success=True, value=NS(allowed=True))

            prepared = {
                "channel": "group",
                "event_id": "ev-delayed-stk",
                "event_ref": "ev-delayed-stk",
                "group_scroll_key": "g-delayed-stk",
                "post_reply_sticker_delay_override": 0.03,
            }
            prepare_core_reply_event(
                ev,
                prepared,
                authorize=_auth,
                on_denied=lambda prep, err: denied_calls.append(err),
                on_sent=lambda prep, txt: sent_texts.append(txt),
            )
            state = ev.get_extra(CORE_REPLY_CONTEXT_EXTRA)
            state["_require_authorization_result"] = lambda _r: None
            state["_reply_receipts"] = NS(
                observe=lambda *a, **kw: None,
                finish=lambda *_a: receipt_finished.append(True),
            )
            activate_core_reply_delivery_guard(ev)
            init_sess_epoch = record_session_turn_epoch(ev, "ev-delayed-stk")
            sticker = Image.fromBase64("iVBORw0KGgo=")
            marker = _build_post_reply_sticker_marker(
                PostReplyStickerDecision(
                    selected=True,
                    source="catalog",
                    item_id="stk-1",
                    placement="after_text",
                    delay_seconds=0.03,
                    candidate={"summary": "偷笑猫猫"},
                )
            )
            object.__setattr__(sticker, "_companion_v2_post_reply_sticker_marker", marker)
            object.__setattr__(
                sticker,
                "_companion_v2_reaction_attachment",
                {
                    "delivery_mode": "separate_message",
                    "post_reply_sticker": True,
                    "delay_seconds": 0.03,
                    "turn_epoch": 0,
                    "session_epoch": init_sess_epoch,
                    "turn_id": "ev-delayed-stk",
                },
            )
            state["_sent_post_reply_sticker"] = {
                "source": "catalog",
                "item_id": "stk-1",
                "placement": "after_text",
                "marker": marker,
            }
            await ev.send(MessageChain(chain=[Plain("正文先发出去"), sticker]))
            if supersede:
                record_session_turn_epoch(ev, "ev-next")
            finish_core_reply_presence(ev)
            finished_before_flush = bool(receipt_finished)
            await flush_deferred_sticker_tasks(ev, timeout=1.0)
            return state, sent_wires, denied_calls, sent_texts, finished_before_flush, receipt_finished

        async def _verify():
            # 1. Late auth failure after text sent MUST NOT trigger on_denied / denial_notified!
            st_d, wires_d, denied_d, texts_d, _, fin_d = await _run_case(allow_second_auth=False)
            self.assertEqual(len(wires_d), 1)
            self.assertEqual(denied_d, [])
            self.assertFalse(st_d.get("denial_notified"))
            self.assertNotIn("_sent_post_reply_sticker", st_d)
            self.assertEqual(fin_d, [True])

            # 2. Confirmed delayed sticker writes _sent_post_reply_sticker, calls on_sent(marker),
            #    and receipts.finish() waits until delayed task completes!
            st_ok, wires_ok, denied_ok, texts_ok, fin_early, fin_ok = await _run_case(allow_second_auth=True)
            self.assertEqual(len(wires_ok), 2)
            self.assertEqual(denied_ok, [])
            self.assertEqual(st_ok["_sent_post_reply_sticker"]["marker"], "[表情包: 偷笑猫猫]")
            self.assertIn("[表情包: 偷笑猫猫]", texts_ok)
            self.assertFalse(fin_early)
            self.assertEqual(fin_ok, [True])

            # 3. Superseded delayed sticker MUST NOT leave stale _sent_post_reply_sticker!
            st_sup, wires_sup, _, _, _, fin_sup = await _run_case(allow_second_auth=True, supersede=True)
            self.assertEqual(len(wires_sup), 1)
            self.assertNotIn("_sent_post_reply_sticker", st_sup)
            self.assertEqual(fin_sup, [True])

            # 4. Multi-target route snapshot survives pop after text send AND notify_part receives
            #    started/returned with platform message_id + failed increments send_failed!
            from astrbot_host.core_reply_outbound import (
                MEMORY_OUTGOING_SEGMENTS_EXTRA,
                begin_memory_delivery,
            )

            async def _run_multitarget_and_observer(*, fail_sticker: bool = False):
                extras_mt: dict = {}
                part_events: list[tuple[str, object]] = []
                send_count = [0]

                class _MtEvent:
                    unified_msg_origin = "qq:GroupMessage:g-mt-stk"

                    def get_extra(self, key, default=None):
                        return extras_mt.get(key, default)

                    def set_extra(self, key, val):
                        extras_mt[key] = val

                    def get_sender_id(self):
                        return "alice-111"

                    def get_sender_name(self):
                        return "Alice"

                    async def send(self, msg, *a, **kw):
                        send_count[0] += 1
                        if send_count[0] == 2 and fail_sticker:
                            return False
                        return {"message_id": f"mid-mt-{send_count[0]}"}

                ev_mt = _MtEvent()
                begin_memory_delivery(ev_mt)
                bob_slot = {
                    "valid": True,
                    "slot": "2",
                    "sender_id": "bob-222",
                    "display_name": "Bob",
                    "quote_msg_id": "9002",
                }
                from astrbot_host.core_reply_followup_guard import GROUP_MULTITARGET_EXTRA
                ev_mt.set_extra(GROUP_MULTITARGET_EXTRA, {"slots": [bob_slot], "slot_map": {"2": bob_slot}})
                prep_mt = {
                    "channel": "group",
                    "event_id": "5001",
                    "event_ref": "ev-mt-stk",
                    "group_scroll_key": "g-mt-stk",
                    "post_reply_sticker_delay_override": 0.02,
                }
                prepare_core_reply_event(
                    ev_mt,
                    prep_mt,
                    authorize=lambda _p: asyncio.sleep(0, result=NS(is_success=True, value=NS(allowed=True))),
                )
                st_mt = ev_mt.get_extra(CORE_REPLY_CONTEXT_EXTRA)
                st_mt["_require_authorization_result"] = lambda _r: None
                st_mt["_group_part_observer"] = lambda stage, result=None, part=None: part_events.append((stage, result))
                st_mt["_multitarget_active_route"] = dict(bob_slot)
                activate_core_reply_delivery_guard(ev_mt)
                stk = Image.fromBase64("iVBORw0KGgo=")
                object.__setattr__(stk, "_companion_v2_post_reply_sticker_marker", "[表情包: 猫猫点头]")
                object.__setattr__(
                    stk,
                    "_companion_v2_reaction_attachment",
                    {
                        "delivery_mode": "separate_message",
                        "post_reply_sticker": True,
                        "delay_seconds": 0.02,
                        "turn_epoch": 0,
                        "session_epoch": 0,
                        "turn_id": "ev-mt-stk",
                    },
                )
                await ev_mt.send(MessageChain(chain=[Plain("给 Bob 的回复"), stk]))
                # Segmentation pops active route immediately after event.send() returns
                st_mt.pop("_multitarget_active_route", None)
                finish_core_reply_presence(ev_mt)
                await flush_deferred_sticker_tasks(ev_mt, timeout=1.0)
                return st_mt, extras_mt.get(MEMORY_OUTGOING_SEGMENTS_EXTRA), part_events

            st_mt_ok, mem_segs, obs_ok = await _run_multitarget_and_observer(fail_sticker=False)
            self.assertEqual(len(mem_segs), 2)
            self.assertEqual(mem_segs[1]["target_sender_id"], "bob-222")
            self.assertEqual(mem_segs[1]["quote_msg_id"], "9002")
            self.assertEqual(mem_segs[1]["text"], "[表情包: 猫猫点头]")
            returned_mids = [r.get("message_id") for stg, r in obs_ok if stg == "returned" and isinstance(r, dict)]
            self.assertIn("mid-mt-2", returned_mids)

            st_mt_fail, _, obs_fail = await _run_multitarget_and_observer(fail_sticker=True)
            self.assertEqual(st_mt_fail["send_failed"], 1)
            self.assertIn("failed", [stg for stg, _ in obs_fail])

            # 5. Immediate (delay_s == 0) sticker blocked by image review gate OR failed send
            #    MUST clear state["_sent_post_reply_sticker"] so history never records unsent sticker!
            from unittest.mock import patch
            import astrbot_host.core_reply_image_review_gate as img_gate

            for block_mode in ("gate", "send_false"):
                ex_imm: dict = {}

                class _ImmEvent:
                    unified_msg_origin = f"qq:GroupMessage:g-imm-{block_mode}"

                    def get_extra(self, key, default=None):
                        return ex_imm.get(key, default)

                    def set_extra(self, key, val):
                        ex_imm[key] = val

                    async def send(self, msg, *a, **kw):
                        return False if block_mode == "send_false" else {"message_id": "mid-imm"}

                ev_imm = _ImmEvent()
                prep_imm = {
                    "channel": "group",
                    "event_id": f"ev-imm-{block_mode}",
                    "event_ref": f"ev-imm-{block_mode}",
                    "post_reply_sticker_delay_override": 0.0,
                }
                prepare_core_reply_event(
                    ev_imm,
                    prep_imm,
                    authorize=lambda _p: asyncio.sleep(0, result=NS(is_success=True, value=NS(allowed=True))),
                )
                st_imm = ev_imm.get_extra(CORE_REPLY_CONTEXT_EXTRA)
                st_imm["_require_authorization_result"] = lambda _r: None
                st_imm["_sent_post_reply_sticker"] = {
                    "source": "catalog",
                    "item_id": "stk-imm",
                    "placement": "before_text",
                    "marker": "[表情包: 猫猫]",
                }
                activate_core_reply_delivery_guard(ev_imm)
                imm_stk = Image.fromBase64("iVBORw0KGgo=")
                object.__setattr__(imm_stk, "_companion_v2_post_reply_sticker_marker", "[表情包: 猫猫]")

                async def _block_gate(_ev, _part, **_kw):
                    return NS(blocked_count=1, message=None)

                if block_mode == "gate":
                    with patch.object(img_gate, "enforce_group_image_review_gate", side_effect=_block_gate):
                        await ev_imm.send(MessageChain(chain=[imm_stk]))
                else:
                    from companion_v2.execution.models import TaskError
                    with self.assertRaises(TaskError):
                        await ev_imm.send(MessageChain(chain=[imm_stk]))
                self.assertNotIn("_sent_post_reply_sticker", st_imm)

            # 6. Recall during delayed sticker window AFTER restore_core_reply_event MUST still
            #    cancel the sleeping sticker immediately and unregister once drained!
            from astrbot_host.core_reply import (
                abort_active_core_reply,
                register_active_core_reply,
                restore_core_reply_event,
            )

            ex_rec: dict = {}
            rec_wires: list = []

            class _RecEvent:
                unified_msg_origin = "qq:GroupMessage:g-rec-stk"
                message_obj = NS(message_id="mid-rec-1")

                def get_extra(self, key, default=None):
                    return ex_rec.get(key, default)

                def set_extra(self, key, val):
                    ex_rec[key] = val

                async def send(self, msg, *a, **kw):
                    rec_wires.append(msg)
                    return {"message_id": f"mid-out-{len(rec_wires)}"}

            ev_rec = _RecEvent()
            prep_rec = {
                "channel": "group",
                "scope_key": "qq:GroupMessage:g-rec-stk",
                "event_id": "mid-rec-1",
                "event_ref": "ev-rec-stk",
                "post_reply_sticker_delay_override": 2.0,
            }
            prepare_core_reply_event(
                ev_rec,
                prep_rec,
                authorize=lambda _p: asyncio.sleep(0, result=NS(is_success=True, value=NS(allowed=True))),
            )
            st_rec = ev_rec.get_extra(CORE_REPLY_CONTEXT_EXTRA)
            st_rec["_require_authorization_result"] = lambda _r: None
            register_active_core_reply(ev_rec, prep_rec)
            activate_core_reply_delivery_guard(ev_rec)
            rec_stk = Image.fromBase64("iVBORw0KGgo=")
            object.__setattr__(rec_stk, "_companion_v2_post_reply_sticker_marker", "[表情包: 猫猫]")
            object.__setattr__(
                rec_stk,
                "_companion_v2_reaction_attachment",
                {
                    "delivery_mode": "separate_message",
                    "post_reply_sticker": True,
                    "delay_seconds": 2.0,
                    "turn_epoch": 0,
                    "session_epoch": 0,
                    "turn_id": "ev-rec-stk",
                },
            )
            await ev_rec.send(MessageChain(chain=[Plain("先发正文"), rec_stk]))
            # Host restores event right after send(), while delayed sticker is still sleeping
            restore_core_reply_event(ev_rec)
            aborted_n = abort_active_core_reply("qq:GroupMessage:g-rec-stk", "mid-rec-1")
            self.assertEqual(aborted_n, 1)
            await flush_deferred_sticker_tasks(ev_rec, timeout=1.0)
            self.assertEqual(len(rec_wires), 1)
            self.assertFalse(st_rec.get("_unregister_active_on_sticker_drain"))

        asyncio.run(_verify())

    def test_streaming_segmenter_matches_batch_for_short_reaction_lead_and_hints_aligned(self):
        sample = "哈哈！今天在地铁站竟然碰到了一只超级胖的橘猫！它还一直蹭我裤脚不肯走。"
        policy = SegmentationPolicy()
        batch = list(policy.parts(sample))
        stream = TextSegmentStream(policy)
        emitted: list[str] = []
        for idx in range(0, len(sample), 4):
            emitted.extend(stream.feed(sample[idx : idx + 4]))
        emitted.extend(stream.finish())
        self.assertEqual(emitted, batch)
        self.assertEqual(emitted[0], "哈哈！")

        root = Path(__file__).resolve().parents[1]
        schema = json.loads((root / "_conf_schema.json").read_text(encoding="utf-8"))
        rep = next(
            sec["items"]
            for sec in schema.values()
            if isinstance(sec, dict) and isinstance(sec.get("items"), dict) and "allow_short_lead_bubble" in sec["items"]
        )
        self.assertIn("哈哈！", rep["allow_short_lead_bubble"]["hint"])
        self.assertNotIn("「哈哈，」", rep["allow_short_lead_bubble"]["hint"])
        self.assertIn("短口语单行气泡", rep["strip_trailing_bubble_period"]["hint"])

        # MultiHostSettings.fingerprint stays backward-compatible for custom segmentation at new defaults
        from dataclasses import replace as dc_replace
        from astrbot_host.multi_settings import MultiHostSettings

        base_raw = {
            "multi_host": {
                "installation_id": "main",
                "targets": [{
                    "target_id": "t1",
                    "platform_id": "aiocqhttp",
                    "account_id": "100",
                    "bot_id": "b1",
                    "participant_id": "u1",
                }],
                "personas": [{"bot_id": "b1", "persona_id": "p1", "role_id": "r1"}],
            },
        }
        m_base = MultiHostSettings.parse(base_raw)
        m_custom = dc_replace(
            m_base,
            common=dc_replace(
                m_base.common,
                segmentation=SegmentationPolicy(max_segments=3),
            ),
        )
        # Explicitly toggling non-default allow_short_lead_bubble=False changes fingerprint,
        # while default values (True / False) stay omitted from custom segmentation dict!
        m_toggled = dc_replace(
            m_custom,
            common=dc_replace(
                m_custom.common,
                segmentation=dc_replace(m_custom.common.segmentation, allow_short_lead_bubble=False),
            ),
        )
        self.assertNotEqual(m_custom.fingerprint, m_toggled.fingerprint)
        # Verify default new fields are popped when computing fingerprint on custom segmentation
        from companion_v2.execution.models import digest as _fp_digest
        from dataclasses import asdict as _dc_asdict
        legacy_data = _dc_asdict(m_custom)
        legacy_data["common"]["segmentation"].pop("allow_short_lead_bubble", None)
        legacy_data["common"]["segmentation"].pop("strip_trailing_bubble_period", None)
        for k in ("streaming", "forward_intake", "budget_soft"):
            legacy_data["common"].pop(k, None)
        legacy_data["common"]["compaction"]["tool_result"].pop("epoch_batch_min_chars", None)
        legacy_data["common"]["compaction"]["tool_result"].pop("epoch_batch_min_items", None)
        for k in ("voice_reply_enabled", "voice_reply_policy", "voice_singsing_enabled",
                  "additional_providers", "fallback_provider_id", "fallback_provider_ids",
                  "replacement_rules", "fallback_on_refusal"):
            legacy_data["common"].pop(k, None)
        legacy_data.pop("group_targets", None)
        legacy_data.pop("_role_aliases", None)
        legacy_data.pop("_legacy_group_delivery_shape", None)
        legacy_data.pop("_storage_installation_id", None)
        if m_custom._legacy_group_delivery_shape:
            legacy_data.pop("group_delivery_mode", None)
        self.assertEqual(m_custom.fingerprint, _fp_digest(legacy_data))


if __name__ == "__main__":
    unittest.main()
