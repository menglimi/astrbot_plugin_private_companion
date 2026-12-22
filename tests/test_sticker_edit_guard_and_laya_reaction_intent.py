"""Regression tests for QQ protocol sticker edit guard and Laya pure-reaction intent."""

from __future__ import annotations

from datetime import datetime, timezone
from types import SimpleNamespace as NS
import unittest
from unittest.mock import Mock

from astrbot.core.message.components import Image, Plain, Reply

from astrbot_host.core_reply_image_prompt import (
    _attachment_guidance,
    inject_core_image_prompt,
)
from astrbot_host.core_reply_media import (
    _QuotedImages,
    _extract_onebot_raw_image_segments,
    frozen_image_locators,
    is_qq_sticker_segment as media_is_qq_sticker_segment,
    recent_bare_image_locators,
)
from astrbot_host.group_debounce import (
    GroupBurstPartition,
    RECENT_BARE_IMAGE_EXTRA,
    RecentBareImageCache,
    apply_group_debounced_merge,
    extract_bare_image_locators,
    group_bare_image_attachments,
    is_qq_sticker_segment as debounce_is_qq_sticker_segment,
)
from companion_v2.adapters.astrbot.native import NativeImageLocator
from companion_v2.adapters.astrbot.quotes import (
    align_raw_image_segments,
    image_locator,
    is_qq_sticker_segment,
)
from companion_v2.conversation.media.output_settings import (
    DEFAULTS as IMAGE_DEFAULTS,
    is_rule_image_request,
)
from companion_v2.decision.turn_intent_bundle import (
    CORE_HEADS,
    TurnIntentBundle,
    compose_turn_intent_questions,
)


def _group_event(
    *,
    components,
    raw_message=None,
    text="",
    sender_id="20001",
    message_id="msg-1",
    group_id="g-100",
    platform_name="aiocqhttp",
):
    extras = {}
    return NS(
        message_str=text,
        is_at_or_wake_command=False,
        platform_meta=NS(name=platform_name, id="onebot-1"),
        message_obj=NS(
            type=NS(value="GroupMessage"),
            message=list(components),
            message_str=text,
            message_id=message_id,
            group_id=group_id,
            sender=NS(user_id=sender_id),
            raw_message=raw_message,
        ),
        get_extra=lambda k, d=None: extras.get(k, d),
        set_extra=lambda k, v: extras.__setitem__(k, v),
        get_sender_id=lambda: sender_id,
        bot=NS(api=NS(call_action=None)),
    )


def _laya_bundle(*, media_request: str) -> TurnIntentBundle:
    return TurnIntentBundle(
        source="laya_bundle",
        scope_kind="group",
        evaluated_heads=CORE_HEADS,
        media_request=media_request,
    )


class ProtocolStickerDetectionTests(unittest.TestCase):
    def test_is_qq_sticker_segment_covers_static_animated_and_mface_without_false_positives(self):
        self.assertIs(media_is_qq_sticker_segment, is_qq_sticker_segment)
        self.assertIs(debounce_is_qq_sticker_segment, is_qq_sticker_segment)

        # Static QQ sticker (sub_type=1 with empty or generic summary - previously missed!)
        img = Image(file="https://example.invalid/static_emoji.jpg")
        self.assertTrue(is_qq_sticker_segment(img, {"type": "image", "data": {"sub_type": 1, "summary": ""}}))
        self.assertTrue(is_qq_sticker_segment(img, {"type": "image", "data": {"sub_type": "1", "summary": "[图片]"}}))
        # Animated QQ sticker
        self.assertTrue(is_qq_sticker_segment(img, {"type": "image", "data": {"sub_type": 1, "summary": "[动画表情]"}}))
        # Market / mall sticker via emoji_package_id / emoji_id / Mface
        self.assertTrue(is_qq_sticker_segment(img, {"type": "image", "data": {"emoji_package_id": 12345}}))
        self.assertTrue(is_qq_sticker_segment(img, {"type": "image", "data": {"emoji_id": "abc999"}}))
        self.assertTrue(is_qq_sticker_segment(img, {"type": "mface", "data": {"url": "https://example.invalid/m.gif"}}))
        self.assertTrue(is_qq_sticker_segment(NS(type="Mface", id="1"), None))
        self.assertTrue(is_qq_sticker_segment(NS(type=NS(value="Mface")), None))
        self.assertTrue(is_qq_sticker_segment(NS(type="Image", subType="1"), None))
        self.assertTrue(is_qq_sticker_segment(NS(type="Image", emoji_package_id="88"), None))

        # Ordinary photos, NTQQ screenshots (sub_type=13), and empty/zero sentinel fields must stay False.
        self.assertFalse(is_qq_sticker_segment(img, {"type": "image", "data": {"sub_type": 0, "emoji_package_id": 0, "emoji_id": ""}}))
        self.assertFalse(is_qq_sticker_segment(img, {"type": "image", "data": {"sub_type": 13}}))
        self.assertFalse(is_qq_sticker_segment(img, {"type": "image", "data": {"sub_type": True, "emoji_id": "0"}}))
        self.assertFalse(is_qq_sticker_segment(img, {"type": "image", "data": {"emoji_package_id": "none", "emoji_id": "null"}}))
        self.assertFalse(is_qq_sticker_segment(img, None))

        # Backward compatibility of NativeImageLocator and image_locator defaults.
        default_loc = NativeImageLocator(0, "https://example.invalid/photo.jpg")
        self.assertFalse(default_loc.is_sticker)
        helper_loc = image_locator(0, "", "https://example.invalid/photo.jpg")
        self.assertFalse(helper_loc.is_sticker)
        sticker_loc = image_locator(0, "", "https://example.invalid/s.gif", is_sticker=True)
        self.assertTrue(sticker_loc.is_sticker)

    def test_align_raw_image_segments_prevents_mface_index_shift_onto_real_photo(self):
        # Vanilla aiocqhttp drops mface from message_obj.message, leaving only 1 Image component (the real photo).
        raw_message = {
            "message": [
                {"type": "mface", "data": {"emoji_id": "99", "url": "https://example.invalid/m.gif"}},
                {"type": "image", "data": {"sub_type": 0, "url": "https://example.invalid/photo.jpg"}},
            ]
        }
        aligned = align_raw_image_segments(raw_message, 1)
        self.assertEqual(len(aligned), 1)
        self.assertEqual(aligned[0]["type"], "image")
        self.assertFalse(is_qq_sticker_segment(None, aligned[0]))

        # Patched adapter converts mface into an Image component -> 2 Image components align 1:1.
        aligned_both = align_raw_image_segments(raw_message, 2)
        self.assertEqual(len(aligned_both), 2)
        self.assertTrue(is_qq_sticker_segment(None, aligned_both[0]))
        self.assertFalse(is_qq_sticker_segment(None, aligned_both[1]))


class CosplayStickerPreservationAndEditGuardTests(unittest.TestCase):
    def test_user_cosplay_sticker_keeps_locator_allows_reference_indices_and_keeps_laya_image_gen(self):
        """Red line #1: User sends a sticker and asks to cos/imitate it -> 100% preserved."""
        sticker_img = Image(file="https://example.invalid/cos_sticker.jpg", url="https://example.invalid/cos_sticker.jpg")
        ev = _group_event(
            components=[sticker_img, Plain("cos一下这个表情包")],
            text="cos一下这个表情包",
            raw_message={
                "message": [
                    {"type": "image", "data": {"sub_type": 1, "summary": ""}},
                    {"type": "text", "data": {"text": "cos一下这个表情包"}},
                ]
            },
        )
        frozen = frozen_image_locators(ev)
        self.assertEqual(len(frozen), 1, "Sticker MUST stay in frozen_image_locators so model can see & cos it")
        self.assertIsInstance(frozen[0], NativeImageLocator)
        self.assertTrue(frozen[0].is_sticker)
        self.assertEqual(frozen[0].locator, "https://example.invalid/cos_sticker.jpg")

        guidance = _attachment_guidance(NS(image_locators=frozen))
        self.assertIn("索引 0 为 [表情包]", guidance)
        self.assertIn("明确要求 cos、模仿", guidance)
        self.assertIn("reference_indices 选中对应序号", guidance)
        self.assertIn("切勿将其当成待编辑底图", guidance)
        self.assertIn("reference_indices=[]", guidance)
        self.assertNotIn("不要用 reference_indices=[] 把本轮附图排除", guidance)

        # Verify inject_core_image_prompt puts sticker guidance ONLY in turn note, never in cached system_prompt.
        state = {}
        request = NS(system_prompt="base-sys")
        references = NS(prompt_material=Mock(return_value={
            "references": [{"id": "base-id", "roles": ["identity"], "usage": {"base_identity": True}}],
        }))
        session = NS(
            state=state,
            prepared={"native_input": NS(text="cos一下这个表情包", at=datetime(2026, 12, 22, 0, 15, tzinfo=timezone.utc), images=())},
            application=NS(
                runtime=None,
                messages=NS(reference_materials=references, timezone_name="Asia/Shanghai"),
                tasks=NS(now=lambda: datetime(2026, 12, 22, 0, 15, tzinfo=timezone.utc)),
                native_tool_port=None,
            ),
            context=NS(),
            image_locators=frozen,
        )
        offered = (NS(spec=NS(action="image.edit")), NS(spec=NS(action="image.generate")))
        inject_core_image_prompt(session, request, offered, dict(IMAGE_DEFAULTS))
        self.assertIn("索引 0 为 [表情包]", state["_turn_notes"]["image"])
        self.assertNotIn("索引 0 为 [表情包]", request.system_prompt)

        # Laya bundle returning image_gen / image_edit for explicit cos sticker request stays honored.
        self.assertTrue(is_rule_image_request("cos一下这个表情包", turn_intent_bundle=_laya_bundle(media_request="image_gen")))
        self.assertTrue(is_rule_image_request("按这个表情包改图", turn_intent_bundle=_laya_bundle(media_request="image_edit")))

    def test_couple_photo_request_with_mixed_photo_and_static_or_animated_sticker_guards_base_image(self):
        """Red line #2: Real photo + static/animated reaction sticker clearly separated in guidance."""
        photo = Image(file="https://example.invalid/couple_ref.jpg", url="https://example.invalid/couple_ref.jpg")
        static_sticker = Image(file="https://example.invalid/pout.jpg", url="https://example.invalid/pout.jpg")
        animated_sticker = Image(file="https://example.invalid/cute.gif", url="https://example.invalid/cute.gif")
        ev = _group_event(
            components=[photo, static_sticker, animated_sticker, Plain("帮我画张合照")],
            text="帮我画张合照",
            raw_message={
                "message": [
                    {"type": "image", "data": {"sub_type": 0}},
                    {"type": "image", "data": {"sub_type": 1, "summary": ""}},
                    {"type": "image", "data": {"sub_type": 1, "summary": "[动画表情]"}},
                    {"type": "text", "data": {"text": "帮我画张合照"}},
                ]
            },
        )
        frozen = frozen_image_locators(ev)
        self.assertEqual([item.is_sticker for item in frozen], [False, True, True])

        guidance = _attachment_guidance(NS(image_locators=frozen))
        self.assertIn("索引 0 为普通图片/照片", guidance)
        self.assertIn("索引 1、2 为 [表情包]", guidance)
        self.assertIn("切勿把 [表情包] 索引当成待编辑底图", guidance)
        self.assertIn("如 [0]", guidance)
        self.assertIn("明确要求 cos、模仿或编辑上述 [表情包]", guidance)

        # Reversed order: sticker at 0, real photo at 1 -> photo example points to [1].
        reversed_guidance = _attachment_guidance(NS(image_locators=(
            NativeImageLocator(0, "https://example.invalid/s.gif", is_sticker=True),
            NativeImageLocator(1, "https://example.invalid/real.jpg", is_sticker=False),
        )))
        self.assertIn("索引 1 为普通图片/照片", reversed_guidance)
        self.assertIn("索引 0 为 [表情包]", reversed_guidance)
        self.assertIn("如 [1]", reversed_guidance)

    def test_quoted_sticker_propagates_is_sticker_flag_and_photo_only_guidance_stays_unchanged(self):
        # Quoted sticker locator in _QuotedImages marks index 0 as [表情包]
        reply_ev = _group_event(
            components=[Reply(id="9001", sender_id="20002", chain=[]), Plain("学这个表情")],
            text="学这个表情",
        )
        quoted_sticker = _QuotedImages(
            position=0,
            message_id="9001",
            sender_id="20002",
            sent_at=None,
            images=(NativeImageLocator(0, "https://example.invalid/quoted_sticker.gif", is_sticker=True),),
            event=reply_ev,
            client=None,
        )
        quoted_guidance = _attachment_guidance(NS(image_locators=(quoted_sticker,)))
        self.assertIn("索引 0 为 [表情包]", quoted_guidance)
        self.assertIn("明确要求 cos、模仿", quoted_guidance)

        # Raw OneBot extraction preserves is_sticker for sub_type=1 and mface, False for normal photo.
        extracted = _extract_onebot_raw_image_segments({
            "message": [
                {"type": "image", "data": {"url": "https://example.invalid/p.jpg", "sub_type": 0}},
                {"type": "image", "data": {"url": "https://example.invalid/s.jpg", "sub_type": 1}},
                {"type": "mface", "data": {"url": "https://example.invalid/m.gif"}},
            ]
        })
        self.assertEqual([seg.is_sticker for seg in extracted], [False, True, True])

        # Pure photo turn retains exact legacy wording.
        photo_guidance = _attachment_guidance(NS(image_locators=(
            NativeImageLocator(0, "https://example.invalid/normal.jpg"),
        )))
        self.assertIn("本轮用户随消息附了 1 张图", photo_guidance)
        self.assertIn("不要用 reference_indices=[] 把本轮附图排除", photo_guidance)
        self.assertNotIn("[表情包]", photo_guidance)


class BareStickerCacheAndLayaReactionIntentTests(unittest.TestCase):
    def test_bare_static_animated_and_mface_stickers_never_enter_recent_bare_image_cache(self):
        """Red line #3a: Bare QQ stickers never pollute the 45s auto-edit cache."""
        cache = RecentBareImageCache(ttl_seconds=45.0, clock=lambda: 100.0)

        # Static QQ sticker (sub_type=1, NO "[动画表情]" summary)
        static_sticker_ev = _group_event(
            components=[Image(file="https://example.invalid/emoji1.jpg")],
            raw_message={"message": [{"type": "image", "data": {"sub_type": 1, "summary": ""}}]},
            message_id="m-static-sticker",
        )
        self.assertEqual(extract_bare_image_locators(static_sticker_ev), ())
        self.assertIsNone(group_bare_image_attachments(static_sticker_ev, account_id="100"))

        # Animated QQ sticker (sub_type=1, "[动画表情]")
        animated_sticker_ev = _group_event(
            components=[Image(file="https://example.invalid/emoji2.gif")],
            raw_message={"message": [{"type": "image", "data": {"sub_type": 1, "summary": "[动画表情]"}}]},
            message_id="m-anim-sticker",
        )
        self.assertEqual(extract_bare_image_locators(animated_sticker_ev), ())
        self.assertIsNone(group_bare_image_attachments(animated_sticker_ev, account_id="100"))

        # Mall / market sticker via emoji_package_id or mface raw segment
        mall_sticker_ev = _group_event(
            components=[Image(file="https://example.invalid/mall.gif")],
            raw_message={"message": [{"type": "mface", "data": {"emoji_package_id": 2333, "url": "https://example.invalid/mall.gif"}}]},
            message_id="m-mall-sticker",
        )
        self.assertEqual(extract_bare_image_locators(mall_sticker_ev), ())

        # Real bare photo (sub_type=0) and NTQQ screenshot (sub_type=13) STILL cache normally.
        photo_ev = _group_event(
            components=[Image(file="https://example.invalid/photo.jpg")],
            raw_message={"message": [{"type": "image", "data": {"sub_type": 0}}]},
            message_id="m-photo",
        )
        photo_locs = extract_bare_image_locators(photo_ev)
        self.assertEqual(len(photo_locs), 1)
        self.assertFalse(photo_locs[0].is_sticker)
        self.assertTrue(cache.record("g-100", "20001", message_id="m-photo", locators=photo_locs))

        shot_ev = _group_event(
            components=[Image(file="https://example.invalid/shot.png")],
            raw_message={"message": [{"type": "image", "data": {"sub_type": 13}}]},
            message_id="m-shot",
        )
        self.assertEqual(len(extract_bare_image_locators(shot_ev)), 1)

        # Defense-in-depth: recent_bare_image_locators drops any stray is_sticker=True locator.
        followup = _group_event(components=[Plain("画一下")], text="画一下")
        followup.set_extra(RECENT_BARE_IMAGE_EXTRA, {
            "locators": (
                NativeImageLocator(0, "https://example.invalid/stray_sticker.jpg", is_sticker=True),
                NativeImageLocator(1, "https://example.invalid/real.jpg", is_sticker=False),
            ),
            "message_ids": ("m-photo",),
            "age_seconds": 5.0,
        })
        resolved_recent = recent_bare_image_locators(followup)
        self.assertEqual(len(resolved_recent), 1)
        self.assertEqual(resolved_recent[0].locator, "https://example.invalid/real.jpg")
        self.assertEqual(resolved_recent[0].position, 0)

    def test_debounced_merge_skips_prior_static_sticker_when_subtype_only_in_raw_message(self):
        prior_sticker = _group_event(
            components=[Image(file="https://example.invalid/pout.jpg")],
            raw_message={"message": [{"type": "image", "data": {"sub_type": 1, "summary": ""}}]},
            message_id="m-s1",
        )
        owner_text = _group_event(
            components=[Plain("给我画张双人合照")],
            text="给我画张双人合照",
            raw_message={"message": [{"type": "text", "data": {"text": "给我画张双人合照"}}]},
            message_id="m-t1",
        )
        partition = GroupBurstPartition(
            owner_sender_id="20001",
            owner_entries=((prior_sticker, "", None), (owner_text, "给我画张双人合照", None)),
            peer_entries=(),
            owner_text="给我画张双人合照",
            peer_context_records=(),
        )
        self.assertTrue(apply_group_debounced_merge(owner_text, partition, account_id="100"))
        self.assertEqual([c for c in owner_text.message_obj.message if isinstance(c, Image)], [])

    def test_laya_media_request_prompt_blocks_pure_reaction_sticker_image_gen_while_preserving_cos(self):
        """Red line #3b: Laya media_request distinguishes pure reaction stickers from cos/edit requests."""
        questions = compose_turn_intent_questions(scope_kind="group")
        media_q = questions["media_request"]
        instructions = media_q["instructions"]
        criteria = media_q["criteria"]

        # Instructions explicitly forbid classifying pure reaction stickers / bare images as image_gen
        self.assertIn("纯反应表情包", instructions)
        self.assertIn("绝不判 image_gen", instructions)
        # Instructions explicitly preserve image_gen / image_edit when cos / draw / edit is requested
        self.assertIn("cos/按这个画/改图", instructions)
        self.assertIn("image_gen 或 image_edit", instructions)

        # Criteria stay concise within Laya's <= 48 char/token budget and reinforce the distinction
        for option, desc in criteria.items():
            self.assertLessEqual(len(desc), 48, f"media_request.{option} exceeds 48-char budget: {desc!r}")
        self.assertIn("纯反应表情包", criteria["none"])
        self.assertIn("纯反应表情包不选此项", criteria["image_gen"])
        self.assertIn("cos", criteria["image_gen"])
        self.assertIn("表情包", criteria["image_edit"])

        # Downstream image trigger gate respects Laya's none/sticker vs image_gen/image_edit decisions
        self.assertFalse(is_rule_image_request("[图片]", turn_intent_bundle=_laya_bundle(media_request="none")))
        self.assertFalse(is_rule_image_request("[表情包]", turn_intent_bundle=_laya_bundle(media_request="sticker")))
        self.assertTrue(is_rule_image_request("cos一下", turn_intent_bundle=_laya_bundle(media_request="image_gen")))
        self.assertTrue(is_rule_image_request("按这张表情包改一下", turn_intent_bundle=_laya_bundle(media_request="image_edit")))


if __name__ == "__main__":
    unittest.main()
