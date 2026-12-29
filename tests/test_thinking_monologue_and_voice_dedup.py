# -*- coding: utf-8 -*-
"""Regression suite for Zone-A first-person thinking monologue and minimal-mode voice prompt deduplication:
- Zone-A static first-person inner thinking monologue guidance
  (``conversation.presentation.first_person_thinking_monologue_enabled`` +
  ``system.prompts.first_person_thinking_monologue``, 0 persona intrusion, 0 system_hash drift).
- Pure deduplication voice prompt slimming strictly under
  ``prompt_minimal_persona_mode=True`` when uncustomized (~41-44% total cut /
  ~51-56% protocol rules cut while preserving full natural-language Drama 3 &
  S3 Pro voice acting directions and all 6 anti-error guardrails).
"""

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock

from astrbot_host.core_reply import CORE_REPLY_CONTEXT_EXTRA
from astrbot_host.core_reply_context import (
    GROUP_INSTRUCTION,
    _window_static_contract_features,
    build_core_reply_prompt,
)
from astrbot_host.core_reply_media_prompt import _resolve_media_presentation_block
from astrbot_host.core_reply_perception import (
    inject_core_reply_perception_context,
    inject_core_reply_perception_policy,
)
from astrbot_host.core_reply_reaction_delivery import _reaction_turn_note
from astrbot_host.core_reply_voice import (
    static_voice_provider_instruction,
    static_voice_reply_policy,
    voice_prompt_instruction,
)
from astrbot_host.kv_prefix_drift_guard import KVPrefixDriftGuard
from companion_v2.configuration.models import ConfigLayer, ConfigurationError
from companion_v2.conversation.reply_settings import (
    GROUP as REPLY_GROUP,
    ROLE_SHARED_FIELDS,
    THINKING_MONOLOGUE_DEFAULTS,
    ReplyConfigurationOwner,
    configuration_fields,
    target_for,
    thinking_monologue_settings,
)
from companion_v2.conversation.segmentation import SegmentationPolicy
from companion_v2.conversation.voice_reply import (
    VoiceReplyPolicy,
    capability_instruction,
    compact_provider_direction,
    with_minimal_persona_mode,
    with_voice_override,
)
from companion_v2.foundation.outcome import Outcome
from companion_v2.foundation.refs import ScopeKind, ScopeRef, SubjectKind, SubjectRef
from companion_v2.model_gateway.cache_diagnostics import signature_for_payload
from companion_v2.storage.runtime import StorageRuntime
from companion_v2.system_prompts import catalog

_PROHIBITION_RE = re.compile(r"禁止|不得|不证明|拿不准|不要|不能|绝不|严禁|不许|不可")
_HARDCODED_INTIMACY_WORDS = ("宝贝", "亲爱的", "老公", "老婆", "宝宝")


class FirstPersonThinkingMonologueTests(unittest.IsolatedAsyncioTestCase):
    def test_first_person_thinking_monologue_copy_is_concise_restraint_first_and_catalog_registered(self):
        text = catalog.FIRST_PERSON_THINKING_MONOLOGUE
        self.assertGreaterEqual(len(text), 65)
        self.assertLessEqual(len(text), 85)
        self.assertEqual(_PROHIBITION_RE.findall(text), [])
        for word in _HARDCODED_INTIMACY_WORDS:
            self.assertNotIn(word, text)
        self.assertIn("第一人称", text)
        self.assertIn("第三人称", text)

        entry = catalog.ENTRY_BY_KEY["first_person_thinking_monologue"]
        self.assertEqual(entry.label, "思考过程第一人称内心独白引导")
        self.assertEqual(entry.group, "普通聊天")
        self.assertTrue(entry.can_disable)
        self.assertEqual(entry.default, text)

    def test_reply_settings_and_window_static_features_support_one_click_toggle_at_role_and_window_layers(self):
        self.assertIs(THINKING_MONOLOGUE_DEFAULTS["first_person_thinking_monologue_enabled"], True)
        self.assertIn("first_person_thinking_monologue_enabled", ROLE_SHARED_FIELDS)
        self.assertEqual(
            thinking_monologue_settings({}),
            {"first_person_thinking_monologue_enabled": True},
        )
        with self.assertRaises(ConfigurationError):
            thinking_monologue_settings({"first_person_thinking_monologue_enabled": "yes"})

        fields = configuration_fields(SegmentationPolicy(), True, 1.5)
        by_id = {f.field_id: f for f in fields}
        field_id = REPLY_GROUP + ".first_person_thinking_monologue_enabled"
        self.assertIn(field_id, by_id)
        self.assertIs(by_id[field_id].default, True)

        tmp = TemporaryDirectory(prefix="companion-v2-4h-monologue-")
        self.addCleanup(tmp.cleanup)
        runtime = StorageRuntime.open(data_root=Path(tmp.name) / "data", installation_id="4h-inst")
        self.addCleanup(runtime.close)
        role = SubjectRef("4h-inst", SubjectKind.BOT, "kazusa")
        scope = ScopeRef(
            "4h-inst", "aiocqhttp", ScopeKind.GROUP, "900200",
            "bot-1", "10001", "grp-900200", "grp-900200",
        )
        ctx = NS(
            scope=scope,
            role_binding=NS(role=role),
            actor=NS(subject=SubjectRef("4h-inst", SubjectKind.HUMAN, "admin")),
        )
        app = NS(runtime=runtime, messages=NS(role_state_context=None))
        at = datetime(2026, 12, 17, 4, 0, tzinfo=timezone.utc)

        default_features = _window_static_contract_features(app, ctx, {}, at)
        self.assertTrue(default_features["first_person_thinking_monologue"])
        self.assertFalse(default_features["minimal_persona_mode"])

        owner = ReplyConfigurationOwner(runtime)
        role_target = target_for(ctx, layer=ConfigLayer.ROLE)
        snap = owner.read(role_target, fields)
        owner.write(
            role_target,
            fields,
            changes={field_id: False},
            reset=(),
            expected_revision=snap.revision,
            observed_at=at,
        )
        disabled_features = _window_static_contract_features(app, ctx, {}, at)
        self.assertFalse(disabled_features["first_person_thinking_monologue"])

    async def test_zone_a_injection_zero_persona_intrusion_custom_override_and_zero_system_hash_drift(self):
        original_user_persona = "你是冬马和纱，孤高而内敛的钢琴少女。\n示例对话：……"

        def run_policy(features, material_rules=None, direct_override=None):
            prepared = {
                "channel": "group",
                "static_contract_features": features,
                "static_material_rules": material_rules or {},
            }
            if direct_override is not None:
                prepared["perception_thinking_monologue"] = direct_override
            state = {"prepared": prepared}
            event = NS(get_extra=lambda key, default=None: state if key == CORE_REPLY_CONTEXT_EXTRA else default)
            req = NS(system_prompt=original_user_persona)
            inject_core_reply_perception_policy(event, req)
            return req.system_prompt

        # 1. Default enabled: appended in Zone A without mutating the user's persona prefix.
        enabled_prompt = run_policy({"first_person_thinking_monologue": True})
        self.assertTrue(enabled_prompt.startswith(original_user_persona))
        self.assertIn(catalog.FIRST_PERSON_THINKING_MONOLOGUE, enabled_prompt)

        # 2. 1-click toggle disabled: 0 bytes of thinking guidance injected.
        toggled_off = run_policy({"first_person_thinking_monologue": False})
        self.assertTrue(toggled_off.startswith(original_user_persona))
        self.assertNotIn(catalog.FIRST_PERSON_THINKING_MONOLOGUE, toggled_off)

        # 3. SystemPromptContext custom text override & can_disable="" empty disable.
        custom_prompt = run_policy(
            {"first_person_thinking_monologue": True},
            material_rules={"first_person_thinking_monologue": "以和纱自己的心绪静静感受眼前的琴声与话语。"},
        )
        self.assertIn("以和纱自己的心绪静静感受眼前的琴声与话语。", custom_prompt)
        self.assertNotIn(catalog.FIRST_PERSON_THINKING_MONOLOGUE, custom_prompt)

        disabled_via_catalog = run_policy(
            {"first_person_thinking_monologue": True},
            material_rules={"first_person_thinking_monologue": ""},
        )
        self.assertNotIn(catalog.FIRST_PERSON_THINKING_MONOLOGUE, disabled_via_catalog)

        # 4. 10 consecutive group turns across distinct speakers -> 0 system_hash drift in both on & off states.
        for toggle in (True, False):
            with self.subTest(first_person_thinking_monologue=toggle):
                guard = KVPrefixDriftGuard()
                hashes: list[str] = []
                features = {
                    "minimal_persona_mode": True,
                    "first_person_thinking_monologue": toggle,
                    "group_core": True,
                    "group_admission_pre_settled": True,
                }
                for turn_idx in range(1, 11):
                    prepared = {
                        "channel": "group",
                        "static_contract_features": features,
                        "context_blocks": (
                            {
                                "title": "群聊当前发言者",
                                "instruction": GROUP_INSTRUCTION,
                                "items": ({"purpose": "group_speaker", "payload": {"speaker_id": f"u_{turn_idx}"}},),
                            },
                        ),
                    }
                    state = {"prepared": prepared}
                    event = NS(get_extra=lambda key, s=state: s if key == CORE_REPLY_CONTEXT_EXTRA else None)
                    req = NS(
                        prompt=f"群友_{turn_idx}: 第 {turn_idx} 句发言",
                        system_prompt=original_user_persona,
                        extra_user_content_parts=[],
                        contexts=[],
                    )
                    inject_core_reply_perception_policy(event, req)
                    await inject_core_reply_perception_context(event, req)
                    sig = signature_for_payload(
                        "gemini-4-carbon",
                        [{"role": "system", "content": req.system_prompt}, {"role": "user", "content": req.prompt}],
                        [],
                    )
                    hashes.append(sig.system_hash)
                    verdict = guard.observe(
                        window_key=f"group:889900:kazusa:{toggle}",
                        scope_kind="group",
                        calendar_day="2026-12-17",
                        expected_revision_signature=f"rev-{toggle}",
                        system_prompt=req.system_prompt,
                        toolset=["qq_emoji_react"],
                    )
                    self.assertFalse(verdict.system_drifted, f"turn {turn_idx} drifted: {verdict}")
                    self.assertFalse(verdict.tools_drifted)
                    if turn_idx > 1:
                        self.assertEqual(verdict.status, "stable")
                self.assertEqual(len(set(hashes)), 1)
                self.assertEqual(guard.stats()["drift"], 0)


class VoicePromptDeduplicationTests(unittest.TestCase):
    def test_default_constants_remain_untouched_when_minimal_mode_is_off(self):
        policy = VoiceReplyPolicy(
            trigger_mode="always",
            generation_mode="model_tag",
            language="ja",
            foreign_text_mode="translation",
            asmr_enabled=True,
        )
        default_full = voice_prompt_instruction(policy, catalog.DRAMA_DIRECTION)
        self.assertIn(catalog.VOICE_RULES_FOREIGN_TRANSLATION, policy.instruction)
        self.assertIn(catalog.DRAMA_DIRECTION, default_full)
        self.assertEqual(
            compact_provider_direction(catalog.DRAMA_DIRECTION, minimal=False),
            catalog.DRAMA_DIRECTION,
        )

    def test_minimal_persona_mode_cuts_repetitive_voice_prose_and_preserves_full_directions_and_guardrails(self):
        for asmr_enabled in (True, False):
            with self.subTest(asmr_enabled=asmr_enabled):
                base_policy = VoiceReplyPolicy(
                    trigger_mode="always",
                    generation_mode="model_tag",
                    language="ja",
                    foreign_text_mode="translation",
                    asmr_enabled=asmr_enabled,
                )
                minimal_policy = with_minimal_persona_mode(base_policy, True)

                baseline_text = voice_prompt_instruction(base_policy, catalog.DRAMA_DIRECTION)
                minimal_text = voice_prompt_instruction(minimal_policy, catalog.DRAMA_DIRECTION)

                reduction_ratio = (len(baseline_text) - len(minimal_text)) / len(baseline_text)
                self.assertGreaterEqual(
                    reduction_ratio, 0.38,
                    f"expected >=38% reduction, got {reduction_ratio:.3f} ({len(baseline_text)} -> {len(minimal_text)})",
                )
                self.assertLessEqual(
                    reduction_ratio, 0.48,
                    f"expected <=48% reduction, got {reduction_ratio:.3f} ({len(baseline_text)} -> {len(minimal_text)})",
                )
                rules_reduction_ratio = (
                    len(base_policy.instruction) - len(minimal_policy.instruction)
                ) / len(base_policy.instruction)
                self.assertGreaterEqual(rules_reduction_ratio, 0.48)

                # Guardrail 1: Complete positive + anti-example anchor (time-of-day neutral).
                self.assertIn("正例：<pc_tts>分かった、あとで確認するよ</pc_tts>知道了，待会儿我看一下", minimal_text)
                self.assertIn(
                    "反例（禁止）：知道了，待会儿我看一下<pc_tts>分かった、あとで確認するよ</pc_tts>知道了，待会儿我看一下",
                    minimal_text,
                )
                self.assertNotIn("晚安", minimal_text)
                self.assertNotIn("晚安", baseline_text)
                self.assertIn("不加括号", minimal_text)
                self.assertIn("「翻译：」", minimal_text)

                # Guardrail 2: Full natural-language Drama 3 acting guidance stays intact & [pause] stays deduplicated.
                self.assertIn(catalog.DRAMA_DIRECTION, minimal_text)
                self.assertIn("[温柔地，像贴近对方说话]", minimal_text)
                self.assertIn("根据角色此刻的情绪和对话，自然地添加", minimal_text)
                self.assertIn("可用中文或朗读语种", minimal_text)
                self.assertIn("[pause]", minimal_text)
                self.assertEqual(minimal_text.count("[pause]"), 1, "duplicate [pause] explanation must be merged")
                self.assertIn("<pause>", minimal_text)
                self.assertIn("[singing]", minimal_text)
                for tag in ("<whisper>", "<soft>", "<emphasis>", "<fast>", "<slow>", "<stress>", "<forceful>"):
                    self.assertIn(tag, minimal_text)
                self.assertIn("中文译文和标签外的正文不写这些控制标记", minimal_text)

                # Guardrail 3: Code, links, tables, and segment markers stay outside <pc_tts>.
                for token in ("分段标记", "代码", "链接", "表格"):
                    self.assertIn(token, minimal_text)

                # Guardrail 4: Temporary language switch & kanji-only Japanese (大丈夫) lang="ja".
                self.assertIn('lang="zh"/"en"/"ja"', minimal_text)
                self.assertIn("要求说中文时标签内直写中文、不附译文", minimal_text)
                self.assertIn("大丈夫", minimal_text)
                self.assertIn('必标 lang="ja"', minimal_text)

                # Guardrail 5: Singing actual lyrics + long story/tutorial/popular-science exemption.
                self.assertIn("写实际歌词", minimal_text)
                self.assertIn("禁假称已唱", minimal_text)
                self.assertIn("长篇故事、多步教程或大段科普", minimal_text)
                self.assertIn("仅挑首尾一两句感言", minimal_text)

                # Guardrail 6: ASMR attribute names when ASMR is enabled.
                if asmr_enabled:
                    self.assertIn('mode="asmr"', minimal_text)
                    self.assertIn('ear="center|left|right|pan_lr|pan_rl"', minimal_text)
                    self.assertIn('closeness="close|whisper"', minimal_text)
                    self.assertIn('pace="slow"', minimal_text)

    def test_custom_user_voice_overrides_strictly_supersede_minimal_mode_and_media_block_stays_stable(self):
        policy = VoiceReplyPolicy(
            trigger_mode="always",
            generation_mode="model_tag",
            language="ja",
            foreign_text_mode="translation",
        )
        # Custom voice_rules override wins over minimal mode.
        prepared_custom_rules = {
            "configured_voice_reply_policy": policy,
            "configured_voice_provider_instruction": catalog.DRAMA_DIRECTION,
            "static_contract_features": {"minimal_persona_mode": True},
            "static_material_rules": {
                "voice_rules": "用户手动自定义的语音标签规则",
                "voice_drama": "用户手动自定义的 Drama 3 表演说明",
            },
        }
        resolved_policy = static_voice_reply_policy(prepared_custom_rules)
        resolved_provider = static_voice_provider_instruction(prepared_custom_rules)
        assembled = voice_prompt_instruction(resolved_policy, resolved_provider)
        self.assertIn("用户手动自定义的语音标签规则", assembled)
        self.assertIn("用户手动自定义的 Drama 3 表演说明", assembled)
        self.assertNotIn(catalog.SLIM_DRAMA_DIRECTION, assembled)

        # Transient provider override preserves minimal flag cleanly.
        overridden = with_voice_override(with_minimal_persona_mode(policy, True), provider_id="fish-1")
        self.assertEqual(overridden.provider_for_language("group"), "fish-1")
        self.assertLess(len(overridden.instruction), len(policy.instruction))

        # Media presentation block & Zone C reaction turn note deduplicate cleanly in minimal mode.
        event_extra = {
            CORE_REPLY_CONTEXT_EXTRA: {
                "prepared": {
                    "configured_voice_reply_policy": policy,
                    "configured_voice_provider_instruction": catalog.S3_PRO_DIRECTION,
                    "static_contract_features": {"minimal_persona_mode": True, "reaction": True},
                },
                "_reaction_reply": {"capable": True, "enabled": True},
            }
        }
        ev = NS(get_extra=lambda key, default=None: event_extra.get(key, default))
        block, _, _ = _resolve_media_presentation_block(ev)
        self.assertIn(catalog.S3_PRO_DIRECTION, block)
        self.assertIn("自然语言方括号指令", block)

        note_default = _reaction_turn_note(True, True, voice_policy=policy, minimal_persona_mode=False)
        note_minimal = _reaction_turn_note(True, True, voice_policy=policy, minimal_persona_mode=True)
        self.assertIn("<pc_tts>分かった、あとで確認するよ</pc_tts>", note_default)
        self.assertNotIn("<pc_tts>分かった、あとで確認するよ</pc_tts>", note_minimal)
        self.assertNotIn("晚安", note_default)
        self.assertLess(len(note_minimal), len(note_default))

    def test_minimal_mode_preserves_full_natural_language_drama3_and_s3_pro_directions(self):
        self.assertEqual(compact_provider_direction(catalog.DRAMA_DIRECTION, minimal=True), catalog.DRAMA_DIRECTION)
        self.assertEqual(compact_provider_direction(catalog.S3_PRO_DIRECTION, minimal=True), catalog.S3_PRO_DIRECTION)
        self.assertEqual(catalog.SLIM_DRAMA_DIRECTION, catalog.DRAMA_DIRECTION)
        self.assertEqual(catalog.SLIM_S3_PRO_DIRECTION, catalog.S3_PRO_DIRECTION)

        policy = VoiceReplyPolicy(
            trigger_mode="always",
            generation_mode="model_tag",
            language="ja",
            foreign_text_mode="translation",
        )
        minimal_policy = with_minimal_persona_mode(policy, True)

        drama_prompt = voice_prompt_instruction(minimal_policy, catalog.DRAMA_DIRECTION)
        self.assertIn(catalog.DRAMA_DIRECTION, drama_prompt)
        self.assertIn("[温柔地，像贴近对方说话]", drama_prompt)
        self.assertIn("根据角色此刻的情绪和对话，自然地添加", drama_prompt)
        self.assertIn("可用中文或朗读语种", drama_prompt)

        s3_prompt = voice_prompt_instruction(minimal_policy, catalog.S3_PRO_DIRECTION)
        self.assertIn(catalog.S3_PRO_DIRECTION, s3_prompt)
        self.assertIn("自然语言方括号指令", s3_prompt)
        self.assertIn("<pc_tts>[忍着笑]你是故意的吧？[语气放轻]好啦，过来坐。</pc_tts>", s3_prompt)

        drama_event_extra = {
            CORE_REPLY_CONTEXT_EXTRA: {
                "prepared": {
                    "configured_voice_reply_policy": policy,
                    "configured_voice_provider_instruction": catalog.DRAMA_DIRECTION,
                    "static_contract_features": {"minimal_persona_mode": True},
                },
            }
        }
        ev = NS(get_extra=lambda key, default=None: drama_event_extra.get(key, default))
        drama_block, _, _ = _resolve_media_presentation_block(ev)
        self.assertIn(catalog.DRAMA_DIRECTION, drama_block)
        self.assertIn("[温柔地，像贴近对方说话]", drama_block)
        self.assertIn("可用中文或朗读语种", drama_block)


if __name__ == "__main__":
    unittest.main()
