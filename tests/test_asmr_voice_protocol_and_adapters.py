"""Tests for zero-wordlist ASMR voice markup protocol and engine-agnostic adapters."""

from dataclasses import asdict, FrozenInstanceError, replace
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch
import wave

from companion_v2.conversation.asmr_adapters import (
    DEFAULT_ASMR_ADAPTER_REGISTRY,
    AsmrRuntimeConfig,
    AsmrSynthesisContext,
    BreezeAsmrAdapter,
    CosyVoiceAsmrAdapter,
    FishAudioAsmrAdapter,
    IndexTTS2AsmrAdapter,
    Qwen3AsmrAdapter,
    resolve_effective_voice_cue,
)
from companion_v2.conversation.reply_settings import (
    CONFIGURATION_LAYERS,
    configuration_fields,
    validate,
    voice_policy,
    voice_settings,
)
from companion_v2.conversation.segmentation import SegmentationPolicy
from companion_v2.conversation.text_processing import InternalExpressionProtocolFilter
from companion_v2.conversation.voice_markup import (
    DEFAULT_VOICE_DELIVERY_CUE,
    VoiceDeliveryCue,
    extract_voice_delivery_cue,
    merge_voice_delivery_cues,
    visible_speech,
)
from companion_v2.conversation.voice_reply import (
    AuthoredSpeech,
    VoiceReplyPolicy,
    authored_singing,
    estimate_speech_seconds,
    separate_spoken,
    speech_candidates,
    speech_chunks,
    speech_delivery_cue,
    strip_voice_markup,
)
from companion_v2.foundation.refs import ScopeKind


def _tiny_wav_bytes(rate=24000, frames=2400):
    buf = BytesIO()
    with wave.open(buf, "wb") as stream:
        stream.setparams((1, 2, rate, 0, "NONE", "not compressed"))
        stream.writeframes(b"\x00\x00" * frames)
    return buf.getvalue()


class VoiceDeliveryCueProtocolTests(unittest.TestCase):
    def test_extract_cue_supports_all_attributes_and_backward_compatibility(self):
        self.assertEqual(extract_voice_delivery_cue(""), DEFAULT_VOICE_DELIVERY_CUE)
        self.assertEqual(extract_voice_delivery_cue('style="sing"'), DEFAULT_VOICE_DELIVERY_CUE)

        lang_only = extract_voice_delivery_cue('lang="ja"')
        self.assertEqual(lang_only, VoiceDeliveryCue(lang="ja"))
        self.assertFalse(lang_only.is_asmr)
        self.assertFalse(lang_only.is_default)

        full = extract_voice_delivery_cue('lang="ja" mode="asmr" ear="pan_lr" closeness="whisper" pace="slow"')
        self.assertEqual(full.lang, "ja")
        self.assertEqual(full.mode, "asmr")
        self.assertEqual(full.ear, "pan_lr")
        self.assertEqual(full.closeness, "whisper")
        self.assertEqual(full.pace, "slow")
        self.assertTrue(full.is_asmr)

        # Single quotes, unquoted tokens, and mixed case normalize cleanly; invalid values fall back safely.
        mixed = extract_voice_delivery_cue("mode='ASMR' ear=RIGHT closeness=invalid pace=SLOW")
        self.assertEqual(mixed, VoiceDeliveryCue(mode="asmr", ear="right", closeness="normal", pace="slow"))

        with self.assertRaises(FrozenInstanceError):
            full.ear = "left"

    def test_separate_spoken_attaches_cue_and_strips_all_attributes_from_visible_text(self):
        policy = VoiceReplyPolicy(generation_mode="model_tag", trigger_mode="always", asmr_enabled=True)
        raw = '<pc_tts mode="asmr" ear="left" closeness="whisper" pace="slow" lang="zh"><whisper>早点休息吧。</whisper></pc_tts>'
        visible, spans = separate_spoken(raw, policy)

        self.assertEqual(visible, "早点休息吧。")
        self.assertNotIn("mode=", visible)
        self.assertNotIn("ear=", visible)
        self.assertNotIn("closeness=", visible)
        self.assertNotIn("pace=", visible)
        self.assertNotIn("whisper", visible)
        self.assertEqual(strip_voice_markup(raw), "早点休息吧。")

        self.assertEqual(len(spans), 1)
        speech = spans[0][1]
        self.assertIsInstance(speech, AuthoredSpeech)
        self.assertEqual(speech.lang, "zh")
        self.assertEqual(
            speech.cue,
            VoiceDeliveryCue(lang="zh", mode="asmr", ear="left", closeness="whisper", pace="slow"),
        )
        self.assertEqual(visible_speech(speech), "早点休息吧。")

    def test_backward_compatibility_for_plain_and_singing_tags(self):
        policy = VoiceReplyPolicy(generation_mode="model_tag", trigger_mode="always")
        visible, spans = separate_spoken("<pc_tts>普通回复。</pc_tts>", policy)
        self.assertEqual(visible, "普通回复。")
        self.assertEqual(len(spans), 1)
        self.assertEqual(speech_delivery_cue(spans[0][1]), DEFAULT_VOICE_DELIVERY_CUE)

        sing_raw = '<pc_tts style="sing">la la la</pc_tts>'
        self.assertTrue(authored_singing(sing_raw))

    def test_cue_survives_candidate_joining_chunking_and_streaming_filter(self):
        policy = VoiceReplyPolicy(generation_mode="model_tag", trigger_mode="always", asmr_enabled=True)
        raw = (
            '<pc_tts mode="asmr" ear="left" closeness="close" pace="slow">第一句慢慢说。</pc_tts>'
            '<pc_tts mode="asmr" ear="right" closeness="whisper">第二句再轻一点。</pc_tts>'
        )
        visible, spans = separate_spoken(raw, policy)
        candidates = speech_candidates(visible, (visible,), spans, policy)
        joined = candidates[0]
        self.assertIsInstance(joined, AuthoredSpeech)
        self.assertEqual(joined.cue.mode, "asmr")
        self.assertEqual(joined.cue.ear, "left")
        self.assertEqual(joined.cue.closeness, "whisper")
        self.assertEqual(joined.cue.pace, "slow")

        chunks = speech_chunks(joined, 8)
        self.assertGreaterEqual(len(chunks), 2)
        for chunk in chunks:
            self.assertEqual(speech_delivery_cue(chunk), joined.cue)

        # ASMR cue lengthens estimated duration just like explicit slow cues.
        normal_secs = estimate_speech_seconds("慢慢闭上眼睛休息一下吧。")
        asmr_secs = estimate_speech_seconds(AuthoredSpeech("慢慢闭上眼睛休息一下吧。", cue=VoiceDeliveryCue(mode="asmr")))
        self.assertGreater(asmr_secs, normal_secs)

        # Streaming protocol filter preserves cue across arbitrary chunk cuts without leaking attrs.
        flt = InternalExpressionProtocolFilter()
        out = ""
        for ch in '<pc_tts mode="asmr" ear="pan_rl" closeness="whisper">轻轻靠过来。</pc_tts>':
            out += flt.feed(ch)
        out += flt.finish()
        self.assertEqual(out, "轻轻靠过来。")
        stream_spans = flt.voice_spans()
        self.assertEqual(len(stream_spans), 1)
        self.assertEqual(
            speech_delivery_cue(stream_spans[0][1]),
            VoiceDeliveryCue(mode="asmr", ear="pan_rl", closeness="whisper"),
        )


class AsmrConfigAndPromptTests(unittest.TestCase):
    def test_default_asmr_disabled_has_zero_prompt_diff_and_matches_schema(self):
        base_policy = VoiceReplyPolicy(generation_mode="model_tag", trigger_mode="always")
        self.assertFalse(base_policy.asmr_enabled)
        self.assertEqual(base_policy.asmr_mode, "auto")
        self.assertEqual(base_policy.asmr_reference_id, "")
        self.assertEqual(base_policy.asmr_dsp_profile, "close_whisper")
        self.assertEqual(base_policy.asmr_ear_motion, "auto")
        self.assertEqual(base_policy.asmr_qq_stereo_mode, "voice_bubble_mono_safe")
        self.assertEqual(base_policy.asmr_room_tone, "off")
        self.assertNotIn('mode="asmr"', base_policy.instruction)

        schema = json.loads((Path(__file__).resolve().parents[1] / "_conf_schema.json").read_text(encoding="utf-8"))
        schema_defaults = {
            name: item["default"]
            for name, item in schema["voice_reply"]["items"].items()
            if name not in {"enabled", "singsing_enabled"}
        }
        self.assertEqual(schema_defaults, asdict(VoiceReplyPolicy()))

    def test_static_prompt_is_minimal_invariant_and_zero_wordlist(self):
        enabled_auto = VoiceReplyPolicy(generation_mode="model_tag", asmr_enabled=True, asmr_mode="auto")
        enabled_always = VoiceReplyPolicy(generation_mode="model_tag", asmr_enabled=True, asmr_mode="always")
        enabled_manual = VoiceReplyPolicy(generation_mode="model_tag", asmr_enabled=True, asmr_mode="manual")

        self.assertIn('mode="asmr"', enabled_auto.instruction)
        # Auto & always share the exact same static system prompt (per-turn always reminder goes to uncached tail).
        self.assertEqual(enabled_auto.instruction, enabled_always.instruction)
        self.assertIn('mode="asmr"', enabled_manual.instruction)
        # Concise: adding ASMR guidance adds <= 160 chars to the static system prompt.
        disabled = VoiceReplyPolicy(generation_mode="model_tag", asmr_enabled=False)
        self.assertLessEqual(len(enabled_auto.instruction) - len(disabled.instruction), 160)

    def test_reply_settings_registers_all_7_keys_and_preserves_legacy_validation(self):
        fields = {
            field.field_id.removeprefix("conversation.presentation."): field
            for field in configuration_fields(SegmentationPolicy(), False, 0.5)
        }
        expected = {
            "voice_asmr_enabled": False,
            "voice_asmr_mode": "auto",
            "voice_asmr_reference_id": "",
            "voice_asmr_dsp_profile": "close_whisper",
            "voice_asmr_ear_motion": "auto",
            "voice_asmr_qq_stereo_mode": "voice_bubble_mono_safe",
            "voice_asmr_room_tone": "off",
        }
        for key, default in expected.items():
            self.assertIn(key, fields)
            self.assertEqual(fields[key].default, default)
            self.assertEqual(fields[key].layers, CONFIGURATION_LAYERS)

        # Legacy dict omitting the 7 new optional voice_asmr_* keys still validates cleanly.
        legacy_voice = voice_settings(VoiceReplyPolicy())
        for key in expected:
            legacy_voice.pop(key)
        payload = {**asdict(SegmentationPolicy()), "streaming": False, "part_gap_ms": 0, **legacy_voice}
        validate(payload)
        parsed = voice_policy(payload)
        self.assertFalse(parsed.asmr_enabled)

        # Invalid ASMR config values are rejected.
        with self.assertRaises(ValueError):
            VoiceReplyPolicy(asmr_enabled="yes")
        with self.assertRaises(ValueError):
            VoiceReplyPolicy(asmr_mode="keyword_regex")
        with self.assertRaises(ValueError):
            VoiceReplyPolicy(asmr_dsp_profile="stereo_magic")
        with self.assertRaises(ValueError):
            VoiceReplyPolicy(asmr_ear_motion="spin")
        with self.assertRaises(ValueError):
            VoiceReplyPolicy(asmr_qq_stereo_mode="silk_stereo")
        with self.assertRaises(ValueError):
            VoiceReplyPolicy(asmr_room_tone="rainstorm")

    def test_effective_cue_resolution_obeys_enabled_mode_and_ear_motion(self):
        asmr_speech = AuthoredSpeech("轻一点。", cue=VoiceDeliveryCue(mode="asmr", ear="left", closeness="whisper"))
        plain_speech = "普通说话。"

        # Disabled => always forced back to normal even if model emitted mode="asmr".
        off_cfg = AsmrRuntimeConfig(enabled=False)
        self.assertFalse(resolve_effective_voice_cue(asmr_speech, off_cfg).is_asmr)

        # Auto => only activates when model authored mode="asmr".
        auto_cfg = AsmrRuntimeConfig(enabled=True, mode="auto")
        self.assertTrue(resolve_effective_voice_cue(asmr_speech, auto_cfg).is_asmr)
        self.assertFalse(resolve_effective_voice_cue(plain_speech, auto_cfg).is_asmr)

        # Always => upgrades plain speech to ASMR; gentle_sway turns default center into pan_lr.
        always_sway = AsmrRuntimeConfig(enabled=True, mode="always", ear_motion="gentle_sway")
        eff = resolve_effective_voice_cue(plain_speech, always_sway)
        self.assertTrue(eff.is_asmr)
        self.assertEqual(eff.ear, "pan_lr")

        # center_close overrides explicit left ear to center.
        center_cfg = AsmrRuntimeConfig(enabled=True, mode="auto", ear_motion="center_close")
        self.assertEqual(resolve_effective_voice_cue(asmr_speech, center_cfg).ear, "center")


class AsmrAdapterRegistryTests(unittest.TestCase):
    def test_registry_contains_all_five_adapters_and_passthrough_on_normal_speech(self):
        self.assertEqual(
            DEFAULT_ASMR_ADAPTER_REGISTRY.adapter_names,
            ("fish_audio", "cosyvoice", "qwen3_tts", "indextts2", "breeze"),
        )
        normal = DEFAULT_ASMR_ADAPTER_REGISTRY.adapt(
            "你好呀！",
            AsmrSynthesisContext(
                cue=DEFAULT_VOICE_DELIVERY_CUE,
                provider_type="fishaudio_tts_api",
                model="drama-3",
                asmr_reference_id="11112222333344445555666677778888",
            ),
        )
        self.assertFalse(normal.applied)
        self.assertEqual(normal.text, "你好呀！")
        self.assertEqual(normal.voice_override, "")

    def test_fish_audio_adapter_families_and_optional_reference_id(self):
        cue = VoiceDeliveryCue(lang="ja", mode="asmr", closeness="whisper", pace="slow")
        # With reference_id -> swaps voice_override and wraps <whisper> on drama-3 / s3-pro.
        req_drama = FishAudioAsmrAdapter().adapt(
            "ゆっくり休んでね！",
            AsmrSynthesisContext(
                cue=cue,
                provider_type="fishaudio_tts_api",
                model="drama-3",
                asmr_reference_id="aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
            ),
        )
        self.assertTrue(req_drama.applied)
        self.assertEqual(req_drama.voice_override, "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa")
        self.assertEqual(req_drama.text, "<whisper>ゆっくり休んでね……</whisper>")

        # Without reference_id -> leaves voice_override empty (reuses primary voice) and normalizes inline markup.
        req_blank = FishAudioAsmrAdapter().adapt(
            "慢慢呼吸吧！",
            AsmrSynthesisContext(
                cue=VoiceDeliveryCue(lang="zh", mode="asmr", closeness="close"),
                provider_type="fishaudio_tts_api",
                model="s3-pro",
                asmr_reference_id="",
            ),
        )
        self.assertEqual(req_blank.voice_override, "")
        self.assertEqual(req_blank.text, "<soft>慢慢呼吸吧……</soft>")

        # Already marked text is not double-wrapped.
        req_existing = FishAudioAsmrAdapter().adapt(
            "<whisper>别出声。</whisper>",
            AsmrSynthesisContext(cue=cue, provider_type="fishaudio_tts_api", model="drama-3"),
        )
        self.assertEqual(req_existing.text, "<whisper>别出声。</whisper>")

        # S2 uses [whisper], S1 uses (whispering).
        req_s2 = FishAudioAsmrAdapter().adapt(
            "晚安。",
            AsmrSynthesisContext(cue=cue, provider_type="fishaudio_tts_api", model="s2.1-pro"),
        )
        self.assertEqual(req_s2.text, "[whisper]晚安。")

        req_s1 = FishAudioAsmrAdapter().adapt(
            "Good night!",
            AsmrSynthesisContext(cue=cue, provider_type="fishaudio_tts_api", model="s1"),
        )
        self.assertEqual(req_s1.text, "(whispering) Good night...")

    def test_cosyvoice_and_qwen3_adapters_emit_clean_instruct_text(self):
        cue_zh = VoiceDeliveryCue(lang="zh", mode="asmr", closeness="whisper", pace="slow")
        cosy = DEFAULT_ASMR_ADAPTER_REGISTRY.adapt(
            "<whisper>闭上眼睛休息吧！</whisper>",
            AsmrSynthesisContext(cue=cue_zh, provider_type="cosyvoice_tts", model="FunAudioLLM/CosyVoice2-0.5B"),
        )
        self.assertEqual(cosy.adapter_name, "cosyvoice")
        self.assertEqual(cosy.text, "闭上眼睛休息吧……")
        self.assertIn("instruct_text", cosy.extra_params_dict())
        self.assertIn("气声", cosy.extra_params_dict()["instruct_text"])
        self.assertIn("放慢", cosy.extra_params_dict()["instruct_text"])

        cue_ja = VoiceDeliveryCue(lang="ja", mode="asmr", closeness="whisper", pace="slow")
        qwen = DEFAULT_ASMR_ADAPTER_REGISTRY.adapt(
            "[whisper]おやすみなさい！",
            AsmrSynthesisContext(cue=cue_ja, provider_type="dashscope_tts_api", model="qwen3-tts-flash"),
        )
        self.assertEqual(qwen.adapter_name, "qwen3_tts")
        self.assertEqual(qwen.text, "おやすみなさい……")
        self.assertIn("instruct_text", qwen.extra_params_dict())
        self.assertIn("耳元", qwen.extra_params_dict()["instruct_text"])

    def test_indextts2_adapter_prefixes_emotion_and_attaches_emo_audio_prompt(self):
        cue = VoiceDeliveryCue(lang="zh", mode="asmr", closeness="whisper", pace="slow")
        res = DEFAULT_ASMR_ADAPTER_REGISTRY.adapt(
            "<whisper>别担心，我就在这里！</whisper>",
            AsmrSynthesisContext(
                cue=cue,
                provider_type="indextts2_tts_api",
                model="indextts2",
                asmr_emo_audio="/samples/soft_whisper.wav",
            ),
        )
        self.assertEqual(res.adapter_name, "indextts2")
        self.assertTrue(res.text.startswith("[情绪："))
        self.assertIn("气声", res.text)
        self.assertIn("别担心，我就在这里……", res.text)
        self.assertEqual(res.extra_params_dict().get("emo_audio_prompt"), "/samples/soft_whisper.wav")

        # Existing [情绪：…] prefix is preserved without double-prefixing.
        res_existing = IndexTTS2AsmrAdapter().adapt(
            "[情绪：轻声安抚]好好睡吧。",
            AsmrSynthesisContext(cue=cue, provider_type="indextts2_tts_api", model="indextts2"),
        )
        self.assertEqual(res_existing.text, "[情绪：轻声安抚]好好睡吧。")

    def test_breeze_adapter_respects_sensory_instruction_rules_and_merges_pc_instr(self):
        cue = VoiceDeliveryCue(lang="zh", mode="asmr", closeness="whisper", pace="slow")
        res = DEFAULT_ASMR_ADAPTER_REGISTRY.adapt(
            "<whisper>[叹气]今天辛苦了！</whisper>",
            AsmrSynthesisContext(
                cue=cue,
                provider_type="breezeblue_tts_api",
                model="breeze-tts-2",
                existing_instructions="语气温柔陪伴，句尾带一点放松。",
            ),
        )
        self.assertEqual(res.adapter_name, "breeze")
        self.assertTrue(res.text.startswith("[耳语]"))
        self.assertIn("[叹气]", res.text)
        self.assertNotIn("<whisper>", res.text)
        self.assertIn("语气温柔陪伴", res.instructions)
        self.assertIn("耳语音量", res.instructions)
        # Must NOT violate Breeze rules with pitch-direction words or numeric percentages.
        for forbidden in ("低沉", "往下落", "声音沉", "%"):
            self.assertNotIn(forbidden, res.instructions)


class HostAsmrIntegrationTests(unittest.IsolatedAsyncioTestCase):
    async def test_native_voice_reply_swaps_and_reverts_fish_reference_id_without_mutating_prototype(self):
        from tests import test_astrbot_staging_host as _host_import  # noqa: F401
        import httpx
        import ormsgpack
        from astrbot.core.provider.sources.fishaudio_tts_api_source import ProviderFishAudioTTSAPI
        from astrbot_host.voice import NativeVoiceReply

        primary_ref = "f3a2b90078d54a65af4b95f63bc7798e"
        asmr_ref = "00112233445566778899aabbccddeeff"
        provider = ProviderFishAudioTTSAPI(
            {
                "id": "fish-asmr",
                "type": "fishaudio_tts_api",
                "provider_type": "text_to_speech",
                "api_key": "synthetic-key",
                "api_base": "https://api.fish.audio/v1",
                "model": "drama-3",
                "fishaudio-tts-reference-id": primary_ref,
            },
            {},
        )
        context = NS(get_provider_by_id=lambda _: provider, get_all_tts_providers=lambda: [provider])
        task = NS(scope=NS(kind=ScopeKind.PRIVATE, platform="qq", session_id="u1"))
        wav_payload = _tiny_wav_bytes()

        with TemporaryDirectory(prefix="companion-asmr-fish-") as root:
            sent = []

            def handle(request):
                sent.append(ormsgpack.unpackb(request.content))
                return httpx.Response(200, headers={"content-type": "audio/wav"}, content=wav_payload)

            def _make_client(*_args, **_kwargs):
                return httpx.AsyncClient(base_url=provider.api_base, transport=httpx.MockTransport(handle))

            asmr_cfg = AsmrRuntimeConfig(enabled=True, mode="auto", reference_id=asmr_ref, dsp_profile="off")
            asmr_span = AuthoredSpeech("夜深了，早点睡吧！", lang="zh", cue=VoiceDeliveryCue(lang="zh", mode="asmr", closeness="whisper"))
            normal_span = "明天见！"

            with patch("astrbot.core.provider.sources.fishaudio_tts_api_source.AsyncClient", side_effect=_make_client), \
                    patch("astrbot.core.provider.sources.fishaudio_tts_api_source.get_astrbot_temp_path", return_value=root), \
                    patch("astrbot_host.voice.get_astrbot_temp_path", return_value=root):
                r1 = await NativeVoiceReply(context).render(task, asmr_span, provider_id="fish-asmr", asmr_config=asmr_cfg)
                r2 = await NativeVoiceReply(context).render(task, normal_span, provider_id="fish-asmr", asmr_config=asmr_cfg)
                # Blank reference_id reuses primary_ref while normalizing <whisper> markup.
                blank_cfg = AsmrRuntimeConfig(enabled=True, mode="auto", reference_id="", dsp_profile="off")
                r3 = await NativeVoiceReply(context).render(task, asmr_span, provider_id="fish-asmr", asmr_config=blank_cfg)

        self.assertEqual(r1["type"], "record")
        self.assertEqual(r2["type"], "record")
        self.assertEqual(r3["type"], "record")
        # Prototype provider config was NEVER mutated.
        self.assertEqual(provider.provider_config["fishaudio-tts-reference-id"], primary_ref)
        # Call 1 (ASMR + asmr_ref): swapped reference_id + <whisper> normalized.
        self.assertEqual(sent[0]["reference_id"], asmr_ref)
        self.assertEqual(sent[0]["text"], "<whisper>夜深了，早点睡吧……</whisper>")
        # Call 2 (normal): cleanly reverted to primary_ref + untouched text.
        self.assertEqual(sent[1]["reference_id"], primary_ref)
        self.assertEqual(sent[1]["text"], "明天见！")
        # Call 3 (ASMR + blank ref): seamlessly reused primary_ref + normalized <whisper>.
        self.assertEqual(sent[2]["reference_id"], primary_ref)
        self.assertEqual(sent[2]["text"], "<whisper>夜深了，早点睡吧……</whisper>")

    async def test_voice_turn_note_adds_uncached_reminder_only_for_asmr_always(self):
        from tests import test_astrbot_staging_host as _host_import  # noqa: F401
        from astrbot_host.core_reply_voice import voice_turn_note

        pol_off = VoiceReplyPolicy(generation_mode="model_tag", asmr_enabled=False, asmr_mode="always")
        pol_auto = VoiceReplyPolicy(generation_mode="model_tag", asmr_enabled=True, asmr_mode="auto")
        pol_always = VoiceReplyPolicy(generation_mode="model_tag", asmr_enabled=True, asmr_mode="always")

        note_off = voice_turn_note({"configured_voice_reply_policy": pol_off, "voice_reply_policy": pol_off})
        note_auto = voice_turn_note({"configured_voice_reply_policy": pol_auto, "voice_reply_policy": pol_auto})
        note_always = voice_turn_note({"configured_voice_reply_policy": pol_always, "voice_reply_policy": pol_always})

        self.assertNotIn("ASMR", note_off)
        self.assertNotIn("ASMR", note_auto)
        self.assertIn("沉浸 ASMR 模式", note_always)

    async def test_non_fish_providers_receive_instruct_text_and_emo_audio_via_clone(self):
        from tests import test_astrbot_staging_host as _host_import  # noqa: F401
        from astrbot_host.voice import NativeVoiceReply

        wav_payload = _tiny_wav_bytes()

        with TemporaryDirectory(prefix="companion-asmr-backends-") as root:
            wav_file = Path(root) / "out.wav"
            wav_file.write_bytes(wav_payload)
            recorded = []

            class FakeBackendProvider:
                def __init__(self, provider_config, provider_settings):
                    self.provider_config = dict(provider_config)
                    self.provider_settings = dict(provider_settings)

                def get_model(self):
                    return self.provider_config.get("model", "")

                async def get_audio(self, text, instruct_text="", emo_audio_prompt=""):
                    recorded.append((dict(self.provider_config), text, instruct_text, emo_audio_prompt))
                    return str(wav_file)

            cosy = FakeBackendProvider({"id": "cosy", "type": "cosyvoice_tts", "model": "cosyvoice-v2"}, {})
            index = FakeBackendProvider(
                {"id": "idx", "type": "indextts2_tts_api", "model": "indextts2", "voice_asmr_emo_audio": "/tmp/e.wav"},
                {},
            )
            breeze = FakeBackendProvider({"id": "brz", "type": "breezeblue_tts_api", "model": "breeze-tts-2"}, {})

            providers = {"cosy": cosy, "idx": index, "brz": breeze}
            context = NS(get_provider_by_id=lambda pid: providers.get(pid), get_all_tts_providers=lambda: list(providers.values()))
            task = NS(scope=NS(kind=ScopeKind.PRIVATE, platform="webui", session_id="u1"))
            asmr_span = AuthoredSpeech("慢慢放松。", lang="zh", cue=VoiceDeliveryCue(lang="zh", mode="asmr", closeness="whisper", pace="slow"))
            cfg = AsmrRuntimeConfig(enabled=True, mode="auto", dsp_profile="off")

            with patch("astrbot_host.voice.get_astrbot_temp_path", return_value=root):
                await NativeVoiceReply(context).render(task, asmr_span, provider_id="cosy", asmr_config=cfg)
                await NativeVoiceReply(context).render(task, asmr_span, provider_id="idx", asmr_config=cfg)
                await NativeVoiceReply(context).render(task, asmr_span, provider_id="brz", asmr_config=cfg)

        self.assertEqual(len(recorded), 3)
        # CosyVoice received instruct_text in both cloned config and kwarg; prototype untouched.
        self.assertIn("instruct_text", recorded[0][0])
        self.assertNotIn("instruct_text", cosy.provider_config)
        self.assertIn("气声", recorded[0][2])
        # IndexTTS2 received emo_audio_prompt and [情绪：…] text.
        self.assertEqual(recorded[1][3], "/tmp/e.wav")
        self.assertTrue(recorded[1][1].startswith("[情绪："))
        # Breeze received breezeblue-tts-instructions and [耳语] text.
        self.assertIn("耳语音量", recorded[2][0].get("breezeblue-tts-instructions", ""))
        self.assertTrue(recorded[2][1].startswith("[耳语]"))


if __name__ == "__main__":
    unittest.main()
