"""Wave 2 Req #8 regression tests: deduplication & structured-first wordlist hygiene."""

from __future__ import annotations

from types import SimpleNamespace as NS
import unittest

from astrbot_host.group_courtesy import (
    EXTRA as COURTESY_EXTRA,
    QUIET,
    GroupCourtesy,
    _Turn,
    _Room,
    parse_courtesy_directive,
)
from companion_v2.conversation.media import output_settings
from companion_v2.decision.turn_intent_bundle import TurnIntentBundle
from companion_v2.persona_craft import long_standardizer
from companion_v2.references import photo_wardrobe_resolver as wardrobe_resolver
from companion_v2.references import prompt_authoring
from companion_v2.references.models import WardrobeItem, WardrobeSlot


class WordlistHygieneTests(unittest.TestCase):
    def test_output_settings_and_prompt_authoring_share_single_source_patterns_and_no_typo(self):
        # Single-source regex objects shared directly between modules
        self.assertIs(prompt_authoring._NON_CHARACTER_SCENE_RE, output_settings.NON_CHARACTER_PROMPT_RE)
        self.assertIs(prompt_authoring._SELFIE_SCENE_RE, output_settings.SELFIE_OR_ROLE_RE)
        # Duplicate typo "翼|翼" eliminated
        self.assertNotIn("翼|翼", prompt_authoring._PERSONA_VISUAL_CUE_RE.pattern)
        self.assertIn("翼", prompt_authoring._PERSONA_VISUAL_CUE_RE.pattern)
        # Explicit structured subject_mode overrides text heuristics
        self.assertFalse(prompt_authoring.infer_scene_includes_character("来张自拍", subject_mode="scene_only"))
        self.assertFalse(prompt_authoring.infer_scene_includes_character("selfie", subject_mode="edit_preserve"))
        self.assertTrue(prompt_authoring.infer_scene_includes_character("纯风景无人物", subject_mode="character"))

    def test_group_courtesy_structural_parser_and_laya_playful_override(self):
        for phrase in ("退下", "先安静一会儿", "麻烦你暂时别再插话了", "消停会", "不要说话吧", "别出声"):
            self.assertEqual(parse_courtesy_directive(phrase), "pause", phrase)
        for phrase in ("回来吧", "可以说话了", "你出来吧", "恢复聊天", "可以回来"):
            self.assertEqual(parse_courtesy_directive(phrase), "resume", phrase)
        for normal in ("今天安静地看书", "我一会儿回来", "别说这个了，吃饭去吧"):
            self.assertEqual(parse_courtesy_directive(normal), "", normal)

        # Playful Laya TurnIntentBundle cancels accidental pause from joking tease
        courtesy = GroupCourtesy(clock=lambda: 100.0)
        room = _Room()
        turn = _Turn(
            room=room,
            epoch=0,
            sender="u-1",
            at=100.0,
            text="退下吧",
            facts={"mentions_others": False, "mentions_all": False, "reply_ids": ()},
            direct=True,
        )
        courtesy._apply_command(turn)
        self.assertTrue(turn.command_handled)
        self.assertGreater(room.until, 100.0)

        ev = NS(get_extra=lambda k, d=None: turn if k == COURTESY_EXTRA else d)
        playful_bundle = TurnIntentBundle(
            source="laya_bundle",
            evaluated_heads=("turn_posture",),
            turn_posture="playful",
        )
        self.assertTrue(courtesy.apply_turn_intent(ev, playful_bundle))
        self.assertEqual(room.until, 0)
        self.assertFalse(turn.command_handled)

        # Explicit structured directive pauses cleanly without text regex
        turn2 = _Turn(
            room=room,
            epoch=room.epoch,
            sender="u-1",
            at=105.0,
            text="算了先休息会",
            facts={"mentions_others": False, "mentions_all": False, "reply_ids": ()},
            direct=True,
        )
        ev2 = NS(get_extra=lambda k, d=None: turn2 if k == COURTESY_EXTRA else d)
        self.assertTrue(courtesy.apply_turn_intent(ev2, directive="pause"))
        self.assertEqual(turn2.reason, QUIET)
        self.assertGreater(room.until, 105.0)

    def test_wardrobe_resolver_prioritizes_structured_thermal_tier_over_description(self):
        # Structured thermal_tier="warm" (light summer garment) must NOT be misclassified
        # as winter-warm even if description mentions "coat" ("lightweight coat-style dress")
        summer_item = WardrobeItem(
            item_id="sum-1",
            name="轻薄风衣式连衣裙",
            description="summer lightweight coat style dress",
            slot=WardrobeSlot.WHOLE,
            thermal_tier="warm",
            season_tags=("summer",),
        )
        blob = wardrobe_resolver._item_blob(summer_item)
        self.assertFalse(wardrobe_resolver._item_is_warm(summer_item, blob))
        self.assertTrue(wardrobe_resolver._item_is_light(summer_item, blob))

        # Legacy item without thermal_tier still falls back cleanly to structured tags
        legacy_winter = WardrobeItem(
            item_id="win-1",
            name="深灰大衣",
            description="冬日保暖外套",
            slot=WardrobeSlot.OUTER,
            garment_tags_en=("wool coat",),
        )
        blob2 = wardrobe_resolver._item_blob(legacy_winter)
        self.assertTrue(wardrobe_resolver._item_is_warm(legacy_winter, blob2))

    def test_long_standardizer_uses_canonical_titles_and_xml_tags_without_bloated_regexes(self):
        # No bloated legacy _*_HINT_RE globals left behind
        for legacy in ("_APPEARANCE_HINT_RE", "_WORLD_HINT_RE", "_IDENTITY_HINT_RE", "_BOUNDARIES_HINT_RE"):
            self.assertFalse(hasattr(long_standardizer, legacy), f"Legacy bloated regex still present: {legacy}")

        # Exact canonical headings & aliases route directly
        self.assertEqual(long_standardizer.infer_target_section("## 基本信息"), "identity")
        self.assertEqual(long_standardizer.infer_target_section("### 外貌特征"), "appearance")
        self.assertEqual(long_standardizer.infer_target_section("## 表达习惯与日常"), "habits")
        # Structured XML tags route directly
        self.assertEqual(long_standardizer.infer_target_section("<Role_Profile>"), "identity")
        self.assertEqual(long_standardizer.infer_target_section("<Output_Constraints>"), "boundaries")
        # Fallback stems still cover natural headings
        self.assertEqual(long_standardizer.infer_target_section("## NAI 穿搭标签表"), "appearance")
        self.assertEqual(long_standardizer.infer_target_section("## 说话语气与口头禅"), "habits")
        self.assertEqual(long_standardizer.infer_target_section("## 世界背景与阵营"), "world")


if __name__ == "__main__":
    unittest.main()
