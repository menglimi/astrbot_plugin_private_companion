import unittest
from types import SimpleNamespace

from astrbot_host.fish_audio import (
    DRAMA_DIRECTION, INDEXTTS_DIRECTION, S1_DIRECTION, S2_DIRECTION, S3_PRO_DIRECTION, provider_direction,
)
from companion_v2.conversation.voice_reply import VoiceReplyPolicy


def provider(provider_type, model, identifier="p1"):
    return SimpleNamespace(id=identifier, provider_config={"type": provider_type, "model": model},
                           get_model=lambda: model)


def context(target):
    return SimpleNamespace(
        get_provider_by_id=lambda identifier: target if identifier == target.id else None,
        get_all_tts_providers=lambda: [target],
        get_using_tts_provider_async=None,
        get_using_tts_provider=None,
    )


class VoiceDirectionModeTests(unittest.IsolatedAsyncioTestCase):
    async def direction(self, policy, target):
        return await provider_direction(context(target), policy, "umo")

    async def test_off_never_adds_directions(self):
        policy = VoiceReplyPolicy(generation_mode="model_tag", provider_id="p1", direction_mode="off")
        self.assertEqual(await self.direction(policy, provider("fishaudio_tts_api", "drama-3")), "")

    async def test_auto_only_speaks_for_engines_that_support_directions(self):
        policy = VoiceReplyPolicy(generation_mode="model_tag", provider_id="p1")
        self.assertEqual(await self.direction(policy, provider("fishaudio_tts_api", "drama-3")), DRAMA_DIRECTION)
        self.assertEqual(await self.direction(policy, provider("fishaudio_tts_api", "s2.1-pro")), S2_DIRECTION)
        self.assertEqual(await self.direction(policy, provider("fishaudio_tts_api", "s2.1-pro-free")), S2_DIRECTION)
        self.assertEqual(await self.direction(policy, provider("fishaudio_tts_api", "s2-pro")), S2_DIRECTION)
        self.assertEqual(await self.direction(policy, provider("fishaudio_tts_api", "s1")), S1_DIRECTION)
        self.assertEqual(await self.direction(policy, provider("fishaudio_tts_api", "s3-pro")), S3_PRO_DIRECTION)
        self.assertEqual(await self.direction(policy, provider("fishaudio_tts_api", "unknown-legacy")), "")
        self.assertEqual(await self.direction(policy, provider("indextts2_tts_api", "indextts2")), INDEXTTS_DIRECTION)

    async def test_forced_fishaudio_dispatches_by_model_family_with_drama_fallback(self):
        policy = VoiceReplyPolicy(generation_mode="model_tag", provider_id="p1", direction_mode="fishaudio")
        self.assertEqual(await self.direction(policy, provider("fishaudio_tts_api", "s2.1-pro")), S2_DIRECTION)
        self.assertEqual(await self.direction(policy, provider("fishaudio_tts_api", "s2.1-pro-free")), S2_DIRECTION)
        self.assertEqual(await self.direction(policy, provider("fishaudio_tts_api", "s2-pro")), S2_DIRECTION)
        self.assertEqual(await self.direction(policy, provider("fishaudio_tts_api", "s1")), S1_DIRECTION)
        self.assertEqual(await self.direction(policy, provider("fishaudio_tts_api", "s3-pro")), S3_PRO_DIRECTION)
        self.assertEqual(await self.direction(policy, provider("fishaudio_tts_api", "drama-3")), DRAMA_DIRECTION)
        self.assertEqual(await self.direction(policy, provider("fishaudio_tts_api", "custom-legacy")), DRAMA_DIRECTION)
        self.assertEqual(await self.direction(policy, provider("indextts2_tts_api", "indextts2")), "")

    async def test_forced_indextts2_only_targets_index_providers(self):
        policy = VoiceReplyPolicy(generation_mode="model_tag", provider_id="p1", direction_mode="indextts2")
        self.assertEqual(await self.direction(policy, provider("indextts2_tts_api", "indextts2")), INDEXTTS_DIRECTION)
        self.assertEqual(await self.direction(policy, provider("IndexTTS-2", "v2")), INDEXTTS_DIRECTION)
        self.assertEqual(await self.direction(policy, provider("fishaudio_tts_api", "drama-3")), "")

    def test_drama_direction_mentions_the_experimental_singing_cue(self):
        self.assertIn("[singing]", DRAMA_DIRECTION)
        self.assertIn("[哼唱]", DRAMA_DIRECTION)
        self.assertIn("官方标签表", DRAMA_DIRECTION)
        self.assertIn("普通对话", DRAMA_DIRECTION)

    async def test_direction_mode_requires_a_supported_value(self):
        with self.assertRaises(ValueError):
            VoiceReplyPolicy(direction_mode="network")


if __name__ == "__main__":
    unittest.main()
