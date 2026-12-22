"""Regression tests for compact_chat reply length, voice min_speech_chars, short foreign voice, and style learning guard."""

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock

from astrbot.core.message.components import Plain
from astrbot.core.message.message_event_result import MessageChain
from astrbot_host.core_reply import CORE_REPLY_CONTEXT_EXTRA
from astrbot_host.core_reply_voice import (
    _evaluate_core_voice_gate,
    prepare_core_reply_voice_message,
    prepare_deferred_whole_voice_stream,
    synthesize_deferred_whole_voice,
)
from astrbot_host.settings import HostSettings
from companion_v2.configuration.models import ConfigLayer, ConfigTarget, ConfigurationError
from companion_v2.conversation import humanized_expression, reply_settings
from companion_v2.conversation.humanized_expression import (
    DEFAULT_REPLY_LENGTH_PREFERENCE,
    REPLY_LENGTH_POLICY_REGISTRY,
    REPLY_LENGTH_PREFERENCES,
    reply_length_instruction,
    resolve_reply_length_policy,
)
from companion_v2.conversation.multimodal_gate import evaluate_voice_delivery_gate
from companion_v2.conversation.passive_cadence import (
    PassiveCadenceSettings,
    detect_passive_cadence_streaks,
)
from companion_v2.conversation.segmentation import SegmentationPolicy
from companion_v2.conversation.text_processing import ReplyTextPolicy, text_policy
from companion_v2.conversation.voice_reply import (
    AuthoredSpeech,
    VoiceDeliveryCue,
    VoiceReplyPolicy,
    separate_spoken,
    speech_chunks,
    with_minimal_persona_mode,
)
from companion_v2.decision.turn_intent_bundle import TurnIntentBundle
from companion_v2.expression import learning as expr_learning
from companion_v2.expression import style_service
from companion_v2.foundation.refs import ScopeKind, ScopeRef, SubjectKind, SubjectRef
from companion_v2.storage.runtime import StorageRuntime
from companion_v2.system_prompts import catalog


ROOT = Path(__file__).resolve().parents[1]


class _FakeEvent:
    def __init__(self, core: dict | None = None):
        self._extra = {CORE_REPLY_CONTEXT_EXTRA: core if core is not None else {}}

    def get_extra(self, key, default=None):
        return self._extra.get(key, default)

    def set_extra(self, key, value):
        self._extra[key] = value


class CompactChatLengthPreferenceTests(unittest.TestCase):
    def test_compact_chat_zone_a_instruction_and_cadence_thresholds_preserve_existing_tiers(self):
        self.assertEqual(DEFAULT_REPLY_LENGTH_PREFERENCE, "balanced")
        self.assertIn("compact_chat", REPLY_LENGTH_PREFERENCES)
        self.assertIn("compact_chat", REPLY_LENGTH_POLICY_REGISTRY)

        # Existing tiers remain untouched.
        self.assertEqual(reply_length_instruction("balanced"), "")
        self.assertEqual(reply_length_instruction("custom"), "")
        self.assertEqual(ReplyTextPolicy().instruction, "")
        self.assertEqual(resolve_reply_length_policy("concise").spec().essay_assistant_min_chars, 90)
        self.assertEqual(resolve_reply_length_policy("balanced").spec().essay_assistant_min_chars, 180)
        self.assertEqual(resolve_reply_length_policy("detailed").spec().essay_assistant_min_chars, 360)

        # compact_chat spec and Zone A guidance.
        spec = resolve_reply_length_policy("compact_chat").spec()
        self.assertEqual(spec.essay_assistant_min_chars, 55)
        self.assertEqual(spec.essay_assistant_latest_min_chars, 55)
        self.assertEqual(spec.essay_comfort_extreme_chars, 180)
        self.assertTrue(spec.single_turn_casual_trigger)

        guidance = text_policy({"reply_length_preference": "compact_chat"}).instruction
        self.assertIn("碎片短聊", guidance)
        self.assertIn("无字数下限", guidance)
        self.assertIn("1 个字", guidance)
        self.assertIn("贴合自身口吻的极短反应", guidance)
        self.assertIn("少用逗号", guidance)
        self.assertIn("不先复述对方原话", guidance)
        self.assertIn("角色真正上心想多说几句", guidance)
        self.assertNotIn("2–12", guidance)
        self.assertNotIn("6–25", guidance)

        # Single-char and standalone-punctuation replies survive segmentation, cleanup, foreign voice, and cadence cleanly.
        seg = SegmentationPolicy(enabled=True, rules_enabled=True, min_segment_chars=5)
        tp = ReplyTextPolicy(reply_length_preference="compact_chat")
        pol_ja = VoiceReplyPolicy(
            trigger_mode="always", generation_mode="model_tag", language="ja", foreign_text_mode="translation",
        )
        for raw, tagged, expected_spoken in (
            ("嗯", "<pc_tts>ん</pc_tts>嗯", "ん"),
            ("行", "<pc_tts>いいよ</pc_tts>行", "いいよ"),
            ("困", "<pc_tts>ねむ</pc_tts>困", "ねむ"),
            ("？", "<pc_tts>は？</pc_tts>？", "は？"),
            ("切", "<pc_tts>ちっ</pc_tts>切", "ちっ"),
            ("……", "<pc_tts>うーん</pc_tts>……", "うーん"),
        ):
            parts = seg.parts(raw)
            self.assertEqual(tp.clean_parts(parts), (raw,))
            vis, spans = separate_spoken(tagged, pol_ja)
            self.assertEqual(vis, raw)
            self.assertEqual(spans, ((0, expected_spoken),))
            self.assertEqual(speech_chunks(expected_spoken, pol_ja.max_speech_chars), (expected_spoken,))
            cad = detect_passive_cadence_streaks([raw], current_user_text="哈哈", reply_length_preference="compact_chat")
            self.assertFalse(cad.essay_drift_triggered)

        # Passive cadence triggers at >55 chars in compact_chat, but NOT in concise (90) or balanced (180),
        # and NEVER shortens practical requests.
        reply_68 = "今天下班路上吹到一阵凉风感觉还挺舒服的，顺手去街角买了一杯热茶带回家慢慢喝，等会儿准备把桌上的书和笔记都整理一下再早点休息。"
        self.assertGreater(len(reply_68), 55)
        self.assertLess(len(reply_68), 90)

        sig_compact = detect_passive_cadence_streaks(
            [reply_68], current_user_text="哈哈挺好", reply_length_preference="compact_chat",
        )
        sig_concise = detect_passive_cadence_streaks(
            [reply_68], current_user_text="哈哈挺好", reply_length_preference="concise",
        )
        sig_balanced = detect_passive_cadence_streaks(
            [reply_68], current_user_text="哈哈挺好", reply_length_preference="balanced",
        )
        sig_practical = detect_passive_cadence_streaks(
            [reply_68], current_user_text="怎么配置 python 环境变量？", reply_length_preference="compact_chat",
        )
        self.assertTrue(sig_compact.essay_drift_triggered)
        self.assertFalse(sig_concise.essay_drift_triggered)
        self.assertFalse(sig_balanced.essay_drift_triggered)
        self.assertFalse(sig_practical.essay_drift_triggered)

        # PassiveCadenceSettings validates compact_chat cleanly and rejects unknown values.
        self.assertEqual(
            PassiveCadenceSettings.from_values({"reply_length_preference": "compact_chat"}).reply_length_preference,
            "compact_chat",
        )
        with self.assertRaises(ValueError):
            PassiveCadenceSettings(reply_length_preference="ultra_short")


class VoiceMinSpeechCharsAndForeignShortGuidanceTests(unittest.IsolatedAsyncioTestCase):
    def test_min_speech_chars_config_schema_validation_and_persistence(self):
        self.assertEqual(VoiceReplyPolicy().min_speech_chars, 0)
        self.assertEqual(VoiceReplyPolicy(min_speech_chars=6).min_speech_chars, 6)
        for bad in (-1, 201, "6", True):
            with self.assertRaises(ValueError):
                VoiceReplyPolicy(min_speech_chars=bad)  # type: ignore[arg-type]

        schema = json.loads((ROOT / "_conf_schema.json").read_text(encoding="utf-8"))
        voice_items = schema["voice_reply"]["items"]
        self.assertIn("min_speech_chars", voice_items)
        self.assertEqual(voice_items["min_speech_chars"]["type"], "int")
        self.assertEqual(voice_items["min_speech_chars"]["default"], 0)

        # HostSettings loads min_speech_chars from plugin config cleanly.
        loaded = HostSettings.parse({"voice_reply": {"enabled": True, "min_speech_chars": 8}})
        self.assertEqual(loaded.voice_reply_policy.min_speech_chars, 8)
        default_loaded = HostSettings.parse({"voice_reply": {"enabled": True}})
        self.assertEqual(default_loaded.voice_reply_policy.min_speech_chars, 0)

        # Reply settings registration, legacy backward compatibility, and persistence round-trip.
        fields = reply_settings.configuration_fields(SegmentationPolicy(), False, 0.5)
        by_id = {f.field_id: f for f in fields}
        min_field = by_id[f"{reply_settings.GROUP}.voice_min_speech_chars"]
        self.assertEqual(min_field.default, 0)
        self.assertEqual(min_field.minimum, 0)
        self.assertEqual(min_field.maximum, 200)

        defaults = {f.field_id.removeprefix(f"{reply_settings.GROUP}."): f.default for f in fields}
        reply_settings.validate(defaults)
        legacy = dict(defaults)
        legacy.pop("voice_min_speech_chars")
        reply_settings.validate(legacy)

        with TemporaryDirectory(prefix="companion-v2-compact-chat-") as tmp:
            runtime = StorageRuntime.open(data_root=Path(tmp) / "data", installation_id="inst-compact")
            try:
                owner = reply_settings.ReplyConfigurationOwner(runtime)
                role = SubjectRef("inst-compact", SubjectKind.BOT, "role-1")
                target = ConfigTarget("inst-compact", ConfigLayer.ROLE, role, bot_id="bot-1")
                cur = owner.read(target, fields)
                owner.write(
                    target,
                    fields,
                    changes={
                        f"{reply_settings.GROUP}.reply_length_preference": "compact_chat",
                        f"{reply_settings.GROUP}.voice_min_speech_chars": 6,
                    },
                    reset=(),
                    expected_revision=cur.revision,
                    observed_at=datetime.now(timezone.utc),
                )
                saved = owner.read(target, fields)
                self.assertEqual(saved.fields[f"{reply_settings.GROUP}.reply_length_preference"].value, "compact_chat")
                self.assertEqual(saved.fields[f"{reply_settings.GROUP}.voice_min_speech_chars"].value, 6)
                with self.assertRaises(ConfigurationError):
                    owner.write(
                        target,
                        fields,
                        changes={f"{reply_settings.GROUP}.voice_min_speech_chars": 999},
                        reset=(),
                        expected_revision=saved.revision,
                        observed_at=datetime.now(timezone.utc),
                    )
            finally:
                runtime.close()

    def test_min_speech_chars_zero_always_speaks_and_positive_threshold_exempts_explicit_and_sleep_aid(self):
        # 1) Default min_speech_chars=0 -> even 1-char casual reply stays allowed (100% unchanged).
        always_zero = VoiceReplyPolicy(trigger_mode="always", min_speech_chars=0)
        d_zero = evaluate_voice_delivery_gate(
            user_text="嗯？", reply_text="嗯", policy=always_zero, engine="rules_only",
        )
        self.assertTrue(d_zero.allow)

        # 2) min_speech_chars=6 -> short casual replies (<6 effective chars) skip TTS cleanly.
        opt_six = VoiceReplyPolicy(trigger_mode="always", min_speech_chars=6)
        for short_reply in ("嗯", "好吧。", "知道了～", "别闹了！", "OK!", "<pc_tts>うん。</pc_tts>嗯。"):
            dec = evaluate_voice_delivery_gate(
                user_text="随便聊聊", reply_text=short_reply, policy=opt_six, engine="rules_only",
            )
            self.assertFalse(dec.allow, f"Expected skip for {short_reply!r}, got {dec}")
            self.assertEqual(dec.reason, "short_reply_below_min_speech_chars")

        # 3) Replies meeting >=6 effective chars still speak normally.
        for normal_reply in ("我等会儿就来", "好的，那我先去忙一下"):
            dec = evaluate_voice_delivery_gate(
                user_text="忙吗", reply_text=normal_reply, policy=opt_six, engine="rules_only",
            )
            self.assertTrue(dec.allow, f"Expected allow for {normal_reply!r}, got {dec}")

        # 4) Explicit voice requests, singing, request mode, and Laya voice routing are NEVER blocked!
        explicit_bundle = TurnIntentBundle(
            media_request="voice", source="laya_bundle", evaluated_heads=("media_request",),
        )
        self.assertTrue(
            evaluate_voice_delivery_gate(
                user_text="发条语音说个好", reply_text="好。", policy=opt_six,
                turn_intent_bundle=explicit_bundle, engine="auto_jev",
            ).allow
        )
        self.assertTrue(
            evaluate_voice_delivery_gate(
                user_text="嗯", reply_text="嗯。", policy=opt_six,
                primary_mention=True, engine="rules_only",
            ).allow
        )
        self.assertTrue(
            evaluate_voice_delivery_gate(
                user_text="唱两句", reply_text="啦啦", policy=opt_six,
                singing=True, engine="rules_only",
            ).allow
        )
        req_only = VoiceReplyPolicy(trigger_mode="request", min_speech_chars=6)
        self.assertTrue(
            evaluate_voice_delivery_gate(
                user_text="念一下", reply_text="嗯", policy=req_only, engine="rules_only",
            ).allow
        )
        self.assertTrue(
            evaluate_voice_delivery_gate(
                user_text="想听声音", reply_text="嗯", policy=opt_six,
                laya_decision={"status": "ok", "applied_decision": {"reply_form": "voice"}},
                engine="auto_jev",
            ).allow
        )

        # 5) Sleep-aid / ASMR / emotional comfort turns are NEVER blocked by min_speech_chars!
        asmr_always = VoiceReplyPolicy(trigger_mode="always", min_speech_chars=6, asmr_enabled=True, asmr_mode="always")
        self.assertTrue(
            evaluate_voice_delivery_gate(
                user_text="睡不着", reply_text="晚安。", policy=asmr_always, engine="rules_only",
            ).allow
        )
        distressed_bundle = TurnIntentBundle(
            turn_posture="distressed", source="laya_bundle", evaluated_heads=("turn_posture",),
        )
        self.assertTrue(
            evaluate_voice_delivery_gate(
                user_text="有点难过", reply_text="我在。", policy=opt_six,
                turn_intent_bundle=distressed_bundle, engine="auto_jev",
            ).allow
        )
        comfort_bundle = TurnIntentBundle(
            reply_intent="comfort", source="laya_bundle", evaluated_heads=("reply_intent",),
        )
        self.assertTrue(
            evaluate_voice_delivery_gate(
                user_text="抱抱", reply_text="乖。", policy=opt_six,
                turn_intent_bundle=comfort_bundle, engine="auto_jev",
            ).allow
        )
        goodnight_bundle = TurnIntentBundle(
            private_closing_intent="playful_goodnight",
            source="laya_bundle",
            evaluated_heads=("private_closing_intent",),
        )
        self.assertTrue(
            evaluate_voice_delivery_gate(
                user_text="晚安啦", reply_text="晚安。", policy=opt_six,
                turn_intent_bundle=goodnight_bundle, engine="auto_jev",
            ).allow
        )
        self.assertTrue(
            evaluate_voice_delivery_gate(
                user_text="哄哄我", reply_text="<whisper>晚安</whisper>", policy=opt_six, engine="rules_only",
            ).allow
        )

    async def test_core_reply_voice_delivery_skips_short_ambient_but_preserves_asmr_and_zero_threshold(self):
        scope = ScopeRef("inst-v", "aiocqhttp", ScopeKind.PRIVATE, "u-1", "bot-1", "acct-1", "c-1", "u-1")
        ctx = NS(key=scope.key, scope=scope)
        renderer = AsyncMock(return_value=[])
        authorize = AsyncMock(return_value=None)
        delivery = NS()

        # 1) Deferred whole voice with min_speech_chars=6 skips ambient 2-char reply.
        policy_six = VoiceReplyPolicy(trigger_mode="always", generation_mode="model_tag", min_speech_chars=6)
        core_ambient: dict = {}
        prepared_ambient = {
            "context": ctx,
            "event_ref": "ev-short-1",
            "voice_reply_policy": policy_six,
            "voice_gate_engine": "rules_only",
            "native_input": NS(text="哈喽"),
        }
        plan_skip = await prepare_deferred_whole_voice_stream(
            _FakeEvent(core_ambient),
            prepared_ambient,
            visible_text="嗯。",
            spans=((0, "うん。"),),
            singing=False,
            renderer=renderer,
            delivery=delivery,
            authorize=authorize,
        )
        self.assertIsNone(plan_skip)
        self.assertEqual(core_ambient["_voice_reply_diagnostics"][-1]["gate_reason"], "short_reply_below_min_speech_chars")

        # 2) Deferred whole voice with min_speech_chars=6 STILL allows ASMR-tagged 2-char reply!
        asmr_speech = AuthoredSpeech("おやすみ。", lang="ja", cue=VoiceDeliveryCue(lang="ja", mode="asmr", closeness="whisper"))
        core_asmr: dict = {}
        plan_asmr = await prepare_deferred_whole_voice_stream(
            _FakeEvent(core_asmr),
            prepared_ambient,
            visible_text="晚安。",
            spans=((0, asmr_speech),),
            singing=False,
            renderer=renderer,
            delivery=delivery,
            authorize=authorize,
        )
        self.assertIsNotNone(plan_asmr)

        # 3) Inline segment delivery with min_speech_chars=6 skips ambient 2-char reply without calling TTS.
        policy_plain_six = VoiceReplyPolicy(trigger_mode="always", generation_mode="plain", min_speech_chars=6)
        prepared_inline = {**prepared_ambient, "voice_reply_policy": policy_plain_six}
        inline_core: dict = {"prepared": prepared_inline}
        inline_ev = _FakeEvent(inline_core)
        chain = MessageChain().message("嗯。")
        result_chain = await prepare_core_reply_voice_message(
            inline_ev,
            prepared_inline,
            chain,
            segment_index=0,
            segment_count=1,
            renderer=renderer,
            delivery=delivery,
            authorize=authorize,
        )
        self.assertIsInstance(result_chain, MessageChain)
        renderer.assert_not_called()
        self.assertEqual(inline_core["_voice_reply_diagnostics"][-1]["gate_reason"], "short_reply_below_min_speech_chars")

        # 3b) Non-progressive deferred whole voice also skips ambient 2-char reply without calling TTS.
        core_sync_whole: dict = {}
        sync_skip = await synthesize_deferred_whole_voice(
            _FakeEvent(core_sync_whole),
            prepared_ambient,
            visible_text="嗯。",
            spans=((0, "うん。"),),
            singing=False,
            renderer=renderer,
            delivery=delivery,
            authorize=authorize,
        )
        self.assertIsNone(sync_skip)
        renderer.assert_not_called()
        self.assertEqual(core_sync_whole["_voice_reply_diagnostics"][-1]["gate_reason"], "short_reply_below_min_speech_chars")

        # 4) _evaluate_core_voice_gate preserves explicit requests on short text.
        prepared_explicit = {**prepared_ambient, "voice_explicit_request": True}
        gate_explicit = _evaluate_core_voice_gate(
            prepared_explicit, reply_text="好。", policy=policy_six, singing=False,
        )
        self.assertTrue(gate_explicit.allow)

    def test_foreign_voice_rules_guide_short_natural_oral_lines(self):
        self.assertIn("1 个字", catalog.VOICE_RULES_FOREIGN_TRANSLATION)
        self.assertIn("「ん」「は？」「別に」「ふーん」", catalog.VOICE_RULES_FOREIGN_TRANSLATION)
        self.assertIn("无需为了凑配音强行补词拉长", catalog.VOICE_RULES_FOREIGN_TRANSLATION)
        self.assertNotIn("2–10", catalog.VOICE_RULES_FOREIGN_TRANSLATION)
        self.assertIn("1 个字", catalog.SLIM_VOICE_RULES_FOREIGN_TRANSLATION)
        self.assertIn("无需为凑配音补词拉长", catalog.SLIM_VOICE_RULES_FOREIGN_TRANSLATION)
        self.assertNotIn("2–10", catalog.SLIM_VOICE_RULES_FOREIGN_TRANSLATION)

        for mode in ("translation", "bilingual", "original"):
            policy = VoiceReplyPolicy(
                trigger_mode="always",
                generation_mode="model_tag",
                language="ja",
                foreign_text_mode=mode,
            )
            full_prompt = policy.instruction_with_rules("", minimal=False)
            minimal_prompt = with_minimal_persona_mode(policy, True).instruction
            self.assertIn("1 个字", full_prompt, f"full prompt missing 1-char guidance for mode={mode}")
            self.assertIn("1 个字", minimal_prompt, f"minimal prompt missing 1-char guidance for mode={mode}")
            self.assertNotIn("2–10", full_prompt)
            self.assertNotIn("2–10", minimal_prompt)


class ExpressionLearningAntiLongSentenceGuardTests(unittest.TestCase):
    def test_style_learning_prompts_guard_against_multi_comma_written_long_sentences(self):
        self.assertIn("优先提炼短促自然的接话节奏", style_service.PROMPT)
        self.assertIn("中文逗号拼接多个分句", style_service.PROMPT)
        self.assertIn("18 字以上", style_service.PROMPT)

        self.assertIn("中文逗号拼接多个分句", expr_learning.FORM_INSTRUCTION)
        self.assertIn("18 字以上", expr_learning.FORM_INSTRUCTION)

        combined = style_service.learning_instruction("balanced", 4)
        self.assertIn("优先提炼短促自然的接话节奏", combined)
        self.assertIn("18 字以上", combined)


if __name__ == "__main__":
    unittest.main()
