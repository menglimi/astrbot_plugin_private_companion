"""Regression & adversarial tests for R2 PR-07 PC (SoulCompiledCard + media/expression JSON)."""

from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import AsyncMock

from companion_v2.expression.learning import INTENTS, normalize_applicability
from companion_v2.proactive.afterglow import analyze_persona_proactive_profile
from companion_v2.references.models import WardrobeItem, WardrobeSlot
from companion_v2.references.photo_wardrobe_resolver import (
    resolve_outfit_for_context,
    strip_conflicting_garment_phrases,
)
from companion_v2.references.prompt_authoring import (
    build_deterministic_daily_outfit_tags,
    extract_appearance_tags,
)
from companion_v2.role_work.soul_compiled_card import (
    SoulCardCache,
    SoulCompiledCard,
    coerce_soul_compiled_card,
    compile_soul_card,
    persona_fingerprint,
)
from companion_v2.role_work.worldview import (
    detect_worldview_from_profile,
    resolve_worldview,
    worldview_era_for_profile,
)
from companion_v2.storage.runtime import StorageRuntime


class PR07SoulCompiledCardAndMediaTests(unittest.IsolatedAsyncioTestCase):
    async def test_soul_card_sha256_cache_compiles_once_and_invalidates_on_change(self):
        with TemporaryDirectory(prefix="companion-soul-card-") as tmp:
            runtime = StorageRuntime.open(data_root=Path(tmp) / "v2", installation_id="inst-soul")
            try:
                cache = SoulCardCache(runtime)
                persona_v1 = "性格高冷克制，绝不傲娇，从不撒娇，话很少。"
                llm_spy = AsyncMock(return_value={
                    "proactive_style": "reserved",
                    "clingy_score": 0.0,
                    "tsundere_score": 0.0,
                    "playful_score": 0.05,
                    "reserved_score": 0.95,
                    "worldview_era": "modern",
                    "allowance_metaphor": "allowance",
                    "budget_style": "balanced",
                    "appearance_tags_en": ["silver hair", "amber eyes", "slender"],
                    "world_archetype_hint": "modern_urban",
                })
                card1 = await compile_soul_card(persona_v1, llm_caller=llm_spy, cache=cache, owner_key="role-1")
                self.assertEqual(llm_spy.await_count, 1)
                self.assertEqual(card1.proactive_style, "reserved")
                self.assertEqual(card1.persona_sha256, persona_fingerprint(persona_v1))

                # Second call with identical persona -> 0ms cache hit, 0 LLM calls!
                card2 = await compile_soul_card(persona_v1, llm_caller=llm_spy, cache=cache, owner_key="role-1")
                self.assertEqual(llm_spy.await_count, 1)
                self.assertEqual(card2, card1)

                # Fresh cache instance reloads persisted card from SQLite runtime_metadata (still 0 LLM calls).
                cold_cache = SoulCardCache(runtime)
                card3 = await compile_soul_card(persona_v1, llm_caller=llm_spy, cache=cold_cache, owner_key="role-1")
                self.assertEqual(llm_spy.await_count, 1)
                self.assertEqual(card3, card1)

                # Edited persona changes SHA-256 -> recompiles once.
                persona_v2 = persona_v1 + " 最近养了一只猫。"
                await compile_soul_card(persona_v2, llm_caller=llm_spy, cache=cold_cache, owner_key="role-1")
                self.assertEqual(llm_spy.await_count, 2)
            finally:
                runtime.close()

    def test_negated_reserved_persona_never_triggers_clingy_afterglow(self):
        # Golden adversarial #3: "性格高冷克制，绝不傲娇，从不撒娇" MUST be reserved (0% pre-poke)!
        negated_persona = "性格高冷克制，绝不傲娇，从不撒娇，平时寡言少语。"
        compiled_reserved = SoulCompiledCard(
            proactive_style="reserved",
            clingy_score=0.0,
            tsundere_score=0.0,
            playful_score=0.0,
            reserved_score=0.95,
        )
        profile = analyze_persona_proactive_profile(negated_persona, soul_card=compiled_reserved)
        self.assertEqual(profile.style, "reserved")
        self.assertFalse(profile.clingy)
        self.assertFalse(profile.tsundere)
        self.assertFalse(profile.allows_unanswered_afterglow)
        self.assertEqual(profile.afterglow_pre_poke_chance, 0.0)

        # Even without a compiled card (offline), negated text must NEVER trigger clingy/pre-poke.
        offline_profile = analyze_persona_proactive_profile(negated_persona)
        self.assertEqual(offline_profile.style, "warm")
        self.assertFalse(offline_profile.prefers_pre_poke)
        self.assertEqual(offline_profile.afterglow_pre_poke_chance, 0.0)

    def test_modern_hanfu_hobby_never_misclassifies_as_ancient_worldview(self):
        # Golden adversarial: "现代女孩喜欢看古风汉服展" MUST remain modern!
        profile = {"worldview_adaptation": "auto", "scenes": "现代女孩周末喜欢去看古风汉服展和茶肆打卡"}
        modern_card = SoulCompiledCard(worldview_era="modern", world_archetype_hint="modern_urban")
        self.assertIsNone(detect_worldview_from_profile(profile, soul_card=modern_card))
        self.assertEqual(worldview_era_for_profile(profile, soul_card=modern_card), "modern")
        resolved = resolve_worldview(profile, soul_card=modern_card)
        self.assertEqual(resolved.resolved_mode, "modern")
        self.assertEqual(resolved.note, "")

        # Offline without compiled card also stays modern (zero ancient regex trap).
        self.assertIsNone(detect_worldview_from_profile(profile))
        self.assertEqual(resolve_worldview(profile).resolved_mode, "modern")

        # Compiled ancient SoulCompiledCard resolves ancient cleanly.
        ancient_card = SoulCompiledCard(worldview_era="ancient", world_archetype_hint="ancient_chinese")
        self.assertEqual(detect_worldview_from_profile(profile, soul_card=ancient_card), "ancient")
        self.assertEqual(resolve_worldview(profile, soul_card=ancient_card).resolved_mode, "ancient")

    def test_wardrobe_structured_fields_and_prompt_authoring_consume_compiled_tags(self):
        coat = WardrobeItem(
            item_id="w-coat",
            name="深驼色羊毛大衣",
            slot=WardrobeSlot.OUTER,
            season_tags=("winter",),
            garment_tags_en=("camel wool coat", "winter outerwear"),
            thermal_tier="cold",
            rain_friendly=True,
        )
        tee = WardrobeItem(
            item_id="w-tee",
            name="白色亚麻短袖",
            slot=WardrobeSlot.UPPER,
            season_tags=("summer",),
            garment_tags_en=("white linen shirt",),
            thermal_tier="hot",
        )
        skirt = WardrobeItem(
            item_id="w-skirt",
            name="深蓝百褶裙",
            slot=WardrobeSlot.LOWER,
            season_tags=("autumn", "winter"),
            garment_tags_en=("navy pleated skirt",),
            thermal_tier="cool",
            bottom_kind="skirt",
        )
        resolved = resolve_outfit_for_context(
            (coat, tee, skirt),
            local_date="2026-12-10",
            weather={"temperature_c": 4.0, "condition": "小雨"},
        )
        self.assertIn(WardrobeSlot.OUTER.value, resolved.slots)
        self.assertEqual(resolved.slots[WardrobeSlot.OUTER.value].item_id, "w-coat")

        # Conflicting English garment phrases stripped using structured bottom_kind="skirt".
        cleaned = strip_conflicting_garment_phrases(
            "navy pleated skirt, blue jeans, floral sundress",
            {WardrobeSlot.LOWER.value: skirt},
        )
        self.assertIn("navy pleated skirt", cleaned)
        self.assertNotIn("jeans", cleaned)
        self.assertNotIn("sundress", cleaned)

        # Prompt authoring consumes SoulCompiledCard appearance_tags_en + structured garment_tags_en.
        card = SoulCompiledCard(appearance_tags_en=("shoulder-length hair", "black hair", "blue eyes", "round eyewear"))
        tags = extract_appearance_tags("中文纯文本人设无英文标签", soul_card=card)
        self.assertIn("shoulder-length hair", tags)
        self.assertIn("round eyewear", tags)

        prompt = build_deterministic_daily_outfit_tags({
            "character": {"soul_compiled_card": card.to_dict()},
            "wardrobe": {"garment_tags_en": ["khaki trench coat", "navy pleated skirt"]},
            "agenda": [{"room_category": "cafe", "outing_kind": "cafe"}],
            "weather": {"temperature_c": 12.0, "condition": "rain"},
        })
        self.assertIn("khaki trench coat", prompt)
        self.assertIn("cozy cafe interior", prompt)
        self.assertIn("shoulder-length hair", prompt)

    def test_expression_learning_strict_13_enum_without_synonym_table(self):
        self.assertEqual(len(INTENTS), 13)
        for canonical in INTENTS:
            checked = normalize_applicability({"channels": ["private"], "intent": canonical.upper()})
            self.assertEqual(checked["intent"], canonical)
        # Non-canonical Chinese / English slang safely falls back to "any" instead of maintaining 239 synonyms.
        for non_canonical in ("吐槽", "撒娇", "banter", "small talk", "celebration"):
            checked = normalize_applicability({"channels": ["private"], "intent": non_canonical})
            self.assertEqual(checked["intent"], "any")

        # Coercion rejects CJK inside SoulCompiledCard.appearance_tags_en.
        coerced = coerce_soul_compiled_card({
            "proactive_style": "warm",
            "appearance_tags_en": ["silver hair", "非法中文标签", "amber eyes"],
        })
        self.assertIsNotNone(coerced)
        self.assertEqual(coerced.appearance_tags_en, ("silver hair", "amber eyes"))


if __name__ == "__main__":
    unittest.main()
