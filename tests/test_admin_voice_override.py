import unittest

from astrbot_host.voice import _provider_with_overrides, admin_voice_override, tts_provider_catalog
from companion_v2.conversation.voice_reply import VoiceReplyPolicy, with_voice_override


CATALOG = {"state": "ready", "providers": [
    {"id": "fixture_tts_s21", "model": "s2.1-pro-free", "voice": "示例音色甲",
     "provider_type": "fishaudio_tts_api"},
    {"id": "fixture_tts_drama3", "model": "drama-3", "voice": "示例音色乙",
     "provider_type": "fishaudio_tts_api"},
]}


class AdminVoiceOverrideTests(unittest.TestCase):
    def test_model_request_selects_matching_loaded_provider_and_forces_one_turn_voice(self):
        policy = VoiceReplyPolicy(provider_id="fallback", language="zh", probability=0.1,
                                  group_probability=0.1)
        result = admin_voice_override(policy, "这次用 drama3 模型语音回复", CATALOG)
        self.assertIsNotNone(result)
        self.assertEqual(result.provider_for_language(), "fixture_tts_drama3")
        self.assertEqual(result.trigger_mode, "always")
        self.assertEqual((result.probability, result.group_probability), (1.0, -1.0))

    def test_short_model_alias_and_language_are_applied(self):
        result = admin_voice_override(
            VoiceReplyPolicy(), "请用日语，2.1free 模型语音回复", CATALOG)
        self.assertIsNotNone(result)
        self.assertEqual(result.provider_for_language(), "fixture_tts_s21")
        self.assertEqual(result.language, "ja")

    def test_unknown_model_hint_keeps_saved_provider_and_sets_turn_override(self):
        result = admin_voice_override(
            VoiceReplyPolicy(provider_id="saved-provider"), "用 drama4 模型语音回复", CATALOG)
        self.assertIsNotNone(result)
        self.assertEqual(result.provider_for_language(), "saved-provider")
        self.assertEqual(getattr(result, "_model_override", ""), "drama4")

    def test_ordinary_discussion_does_not_override_voice(self):
        self.assertIsNone(admin_voice_override(
            VoiceReplyPolicy(), "这个模型的语音效果怎么样？", CATALOG))

    def test_transient_provider_override_precedes_saved_binding(self):
        policy = with_voice_override(VoiceReplyPolicy(provider_id="saved", zh_provider_id="zh-saved"),
                                     provider_id="temporary")
        self.assertEqual(policy.provider_for_language(), "temporary")

    def test_provider_clone_applies_model_and_voice_without_touching_original(self):
        class FishProvider:
            def __init__(self, config, settings):
                self.provider_config = config
                self.provider_settings = settings

        original = FishProvider({"model": "s2.1-pro-free", "fishaudio-tts-character": "示例音色甲",
                                 "api_key": "secret"}, {"timeout": 20})
        cloned = _provider_with_overrides(original, "drama-3", "示例音色乙")
        self.assertEqual(cloned.provider_config["model"], "drama-3")
        self.assertEqual(cloned.provider_config["fishaudio-tts-character"], "示例音色乙")
        self.assertEqual(original.provider_config["model"], "s2.1-pro-free")

    def test_catalog_does_not_expose_secrets(self):
        class Meta:
            id = "fixture_tts_s21"
            model = "s2.1-pro-free"

        class Provider:
            provider_config = {"api_key": "secret", "model": "s2.1-pro-free",
                               "fishaudio-tts-character": "示例音色甲"}

            def meta(self):
                return Meta()

        class Context:
            def get_all_tts_providers(self):
                return [Provider()]

        catalog = tts_provider_catalog(Context())
        self.assertEqual(catalog["state"], "ready")
        self.assertEqual(catalog["providers"][0]["id"], "fixture_tts_s21")
        self.assertEqual(catalog["providers"][0]["voice"], "示例音色甲")
        self.assertNotIn("secret", str(catalog))

    def test_casual_natural_language_never_triggers_admin_voice_override(self):
        policy = VoiceReplyPolicy(provider_id="fixture_tts_drama3", language="ja")
        for casual in (
            "都过零点了还没睡，夜里好安静。能不能随口跟我讲一段稍微长一点的睡前小故事？分两三段慢慢说就行，想听听你的声音放松一下。",
            "你的声音好好听，再多说点",
            "想听你用温柔的声音跟我说说今天发生了什么",
            "能把声音放轻一点说晚安吗",
            "这个角色说得真好",
            "这个 gpt-4 模型说得怎么样",
            '```json\n{"voice": "klee", "model": "drama-3"}\n```',
            "不要发语音，音色：可莉",
        ):
            with self.subTest(casual=casual):
                self.assertIsNone(admin_voice_override(policy, casual, CATALOG))

    def test_explicit_key_delimiter_directives_apply_cleanly(self):
        policy = VoiceReplyPolicy(provider_id="fixture_tts_drama3", language="ja")

        r1 = admin_voice_override(policy, "音色：可莉，用语音朗读", CATALOG)
        self.assertIsNotNone(r1)
        self.assertEqual(getattr(r1, "_voice_override", ""), "可莉")
        self.assertTrue(getattr(r1, "_voice_override_explicit", False))

        r2 = admin_voice_override(policy, "音色=可莉", CATALOG)
        self.assertIsNotNone(r2)
        self.assertEqual(getattr(r2, "_voice_override", ""), "可莉")

        r3 = admin_voice_override(policy, "voice: klee", CATALOG)
        self.assertIsNotNone(r3)
        self.assertEqual(getattr(r3, "_voice_override", ""), "klee")

        ref_hex = "abcdef0123456789abcdef0123456789"
        r4 = admin_voice_override(policy, f"voice={ref_hex}", CATALOG)
        self.assertIsNotNone(r4)
        self.assertEqual(getattr(r4, "_voice_override", ""), ref_hex)

        r5 = admin_voice_override(policy, "model=drama-4", CATALOG)
        self.assertIsNotNone(r5)
        self.assertEqual(getattr(r5, "_model_override", ""), "drama-4")

        r6 = admin_voice_override(policy, "用 fixture_tts_drama3 朗读", CATALOG)
        self.assertIsNotNone(r6)
        self.assertEqual(r6.provider_for_language(), "fixture_tts_drama3")

    def test_provider_with_overrides_protects_configured_fishaudio_reference_id(self):
        class FishProvider:
            def __init__(self, config, settings):
                self.provider_config = config
                self.provider_settings = settings

        ref_id = "abcdef0123456789abcdef0123456789"
        original = FishProvider(
            {
                "type": "fishaudio_tts_api",
                "model": "drama-3",
                "fishaudio-tts-character": "默认角色",
                "fishaudio-tts-reference-id": ref_id,
            },
            {"timeout": 180},
        )

        # Non-explicit non-hex voice override NEVER wipes a configured valid 32-hex reference_id.
        protected = _provider_with_overrides(original, voice="放松一下")
        self.assertIs(protected, original)
        self.assertEqual(original.provider_config["fishaudio-tts-reference-id"], ref_id)

        # Invalid prose/whitespace token is always rejected even when explicit_voice=True.
        invalid = _provider_with_overrides(original, voice="想听听 你的声音。", explicit_voice=True)
        self.assertIs(invalid, original)
        self.assertEqual(original.provider_config["fishaudio-tts-reference-id"], ref_id)

        # Valid 32-hex reference_id cleanly replaces reference_id on clone.
        new_ref = "0123456789abcdef0123456789abcdef"
        cloned_ref = _provider_with_overrides(original, voice=new_ref)
        self.assertIsNot(cloned_ref, original)
        self.assertEqual(cloned_ref.provider_config["fishaudio-tts-reference-id"], new_ref)
        self.assertEqual(original.provider_config["fishaudio-tts-reference-id"], ref_id)

        # Explicit valid character token overrides character cleanly when caller marks explicit_voice=True.
        cloned_explicit = _provider_with_overrides(original, voice="可莉", explicit_voice=True)
        self.assertIsNot(cloned_explicit, original)
        self.assertEqual(cloned_explicit.provider_config["fishaudio-tts-character"], "可莉")
        self.assertEqual(cloned_explicit.provider_config["fishaudio-tts-reference-id"], "")


if __name__ == "__main__":
    unittest.main()
