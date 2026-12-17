"""Exercise Fish Audio through AstrBot's TTS adapter, without network IO."""

from io import BytesIO
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, patch
import wave

from tests import test_astrbot_staging_host as _host_import
import httpx
import ormsgpack
from astrbot.core.provider.sources.fishaudio_tts_api_source import ProviderFishAudioTTSAPI
from astrbot_host.fish_audio import DRAMA_DIRECTION, S1_DIRECTION, S2_DIRECTION, provider_direction
from astrbot_host.voice import NativeVoiceReply
from companion_v2.conversation.voice_reply import AuthoredSpeech, VoiceReplyPolicy
from companion_v2.foundation.refs import ScopeKind
from companion_v2.system_prompts.catalog import S3_PRO_DIRECTION


class FishAudioTests(unittest.IsolatedAsyncioTestCase):
    def provider(self, model="drama-3"):
        return ProviderFishAudioTTSAPI({"id": "fish-test", "type": "fishaudio_tts_api",
            "provider_type": "text_to_speech", "api_key": "synthetic-key",
            "api_base": "https://api.fish.audio/v1", "model": model,
            "fishaudio-tts-reference-id": "f3a2b90078d54a65af4b95f63bc7798e"}, {})

    async def test_native_adapter_sends_exact_model_header_and_verbatim_directions(self):
        for model in ("drama-3", "s2.1-pro-free"):
            with self.subTest(model=model), TemporaryDirectory(prefix="companion-fish-wire-") as root:
                sent = []

                def handle(request):
                    sent.append(request)
                    return httpx.Response(200, headers={"content-type": "audio/wav"},
                                          content=b"RIFFsynthetic-audio")

                provider = self.provider(model)
                context = NS(get_provider_by_id=lambda _: provider, get_all_tts_providers=lambda: [provider])
                task = NS(scope=NS(kind=ScopeKind.PRIVATE, platform="test", session_id="private"))
                speech = "[像在轻声安慰]大丈夫。<soft>ゆっくり休んでね。</soft>"
                def _make_client(*_args, **_kwargs):
                    return httpx.AsyncClient(
                        base_url=provider.api_base,
                        transport=httpx.MockTransport(handle),
                    )

                with patch("astrbot.core.provider.sources.fishaudio_tts_api_source.AsyncClient", side_effect=_make_client), \
                        patch("astrbot.core.provider.sources.fishaudio_tts_api_source.get_astrbot_temp_path", return_value=root), \
                        patch("astrbot_host.voice.get_astrbot_temp_path", return_value=root):
                    result = await NativeVoiceReply(context).render(task, speech, provider_id="fish-test")
                self.assertEqual(result["type"], "record")
                self.assertEqual(str(sent[0].url), "https://api.fish.audio/v1/tts")
                self.assertEqual(sent[0].headers["model"], model)
                self.assertEqual(sent[0].headers["content-type"], "application/msgpack")
                body = ormsgpack.unpackb(sent[0].content)
                self.assertEqual(body["text"], speech)
                self.assertEqual(body["reference_id"], provider.reference_id)
                self.assertEqual(body["format"], "wav")
                self.assertNotIn("model", body)

    async def test_direction_follows_selected_language_and_live_model_only(self):
        provider = self.provider()
        provider.provider_config["id"] = "ja-voice"
        context = NS(get_provider_by_id=lambda identifier: provider if identifier == "ja-voice" else None,
                     get_all_tts_providers=lambda: [provider])
        policy = VoiceReplyPolicy(generation_mode="model_tag", language="ja", ja_provider_id="ja-voice")
        self.assertEqual(await provider_direction(context, policy, "qq:FriendMessage:1"), DRAMA_DIRECTION)
        provider.set_model("s2.1-pro-free")
        self.assertEqual(await provider_direction(context, policy, "qq:FriendMessage:1"), S2_DIRECTION)
        provider.set_model("s1")
        self.assertEqual(await provider_direction(context, policy, "qq:FriendMessage:1"), S1_DIRECTION)
        provider.set_model("unknown-fish-v0")
        self.assertEqual(await provider_direction(context, policy, "qq:FriendMessage:1"), "")
        provider.set_model("s3-pro-free")
        self.assertEqual(await provider_direction(context, policy, "qq:FriendMessage:1"), S3_PRO_DIRECTION)
        provider.provider_config["type"] = "other_tts"
        provider.set_model("drama-3")
        self.assertEqual(await provider_direction(context, policy, "qq:FriendMessage:1"), "")
        self.assertNotIn("synthetic-key", DRAMA_DIRECTION)

    async def test_s3_sends_selected_variant_and_balanced_scoped_tags_with_language(self):
        buffer = BytesIO()
        with wave.open(buffer, "wb") as stream:
            stream.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
            stream.writeframes(b"\x00\x00" * 1600)
        audio = buffer.getvalue()
        speech = AuthoredSpeech("［小声］<soft>大丈夫<breath/>午後3時。[轻笑]", lang="ja")
        task = NS(scope=NS(kind=ScopeKind.PRIVATE, platform="test", session_id="private"))
        for model, statuses in (("s3-pro", [200]), ("s3-pro-free", [429, 200]), ("s3-pro", [402])):
            with self.subTest(model=model, statuses=statuses):
                provider = self.provider(model)
                context = NS(get_provider_by_id=lambda _: provider, get_all_tts_providers=lambda: [provider])
                sent = []

                def handle(request):
                    status = statuses[len(sent)]
                    sent.append(request)
                    return httpx.Response(status, headers={"content-type": "audio/wav"}, content=audio)

                client = httpx.AsyncClient(base_url=provider.api_base, transport=httpx.MockTransport(handle))
                with patch("httpx.AsyncClient", return_value=client), \
                        patch("astrbot_host.fish_audio.asyncio.sleep", new_callable=AsyncMock):
                    result = await NativeVoiceReply(context).render(task, speech, provider_id="fish-test")
                self.assertEqual(len(sent), len(statuses))
                if statuses[-1] == 200:
                    self.assertEqual(result["type"], "record")
                else:
                    self.assertIsNone(result)
                for request in sent:
                    self.assertEqual(request.headers["model"], model)
                    body = ormsgpack.unpackb(request.content)
                    self.assertEqual(body, {
                        "text": "[小声]<soft>大丈夫[breath]午後3時。[轻笑]</soft>",
                        "language": "ja", "reference_id": provider.reference_id,
                        "format": "wav", "latency": "balanced",
                    })

    async def test_default_provider_lookup_is_async_and_optional(self):
        provider = self.provider()
        getter = AsyncMock(return_value=provider)
        context = NS(get_using_tts_provider_async=getter)
        policy = VoiceReplyPolicy(generation_mode="model_tag")
        self.assertEqual(await provider_direction(context, policy, "qq:FriendMessage:2"), DRAMA_DIRECTION)
        getter.assert_awaited_once_with("qq:FriendMessage:2")
        self.assertEqual(await provider_direction(context, VoiceReplyPolicy(), "qq:FriendMessage:2"), "")
        getter.side_effect = RuntimeError("provider unavailable")
        self.assertEqual(await provider_direction(context, policy, "qq:FriendMessage:2"), "")

    async def test_direction_and_breeze_resolve_failover_chain_without_comma_get_provider_by_id(self):
        from astrbot_host.breeze_audio import BREEZE_PROVIDER_TYPE
        from astrbot_host.fish_audio import provider_is_breeze

        drama = self.provider("drama-3")
        drama.provider_config["id"] = "tts_primary"
        breeze = NS(
            id="tts_backup_a",
            provider_config={"id": "tts_backup_a", "type": BREEZE_PROVIDER_TYPE, "model": "breeze-tts-2"},
            get_model=lambda: "breeze-tts-2",
        )
        called = []

        def _get_provider_by_id(pid):
            called.append(pid)
            raise AssertionError(f"unexpected get_provider_by_id({pid!r})")

        policy = VoiceReplyPolicy(
            generation_mode="model_tag",
            language="ja",
            ja_provider_id="tts_primary",
            ja_fallback_provider_ids="tts_backup_a,tts_backup_b",
        )
        context = NS(
            get_provider_by_id=_get_provider_by_id,
            get_all_tts_providers=lambda: [breeze, drama],
        )
        self.assertEqual(await provider_direction(context, policy, "qq:FriendMessage:1"), DRAMA_DIRECTION)
        self.assertFalse(await provider_is_breeze(context, policy, "qq:FriendMessage:1"))
        self.assertEqual(called, [])

        # When primary is absent, candidate order falls back to BreezeBackup without calling get_provider_by_id.
        context_fallback = NS(
            get_provider_by_id=_get_provider_by_id,
            get_all_tts_providers=lambda: [breeze],
        )
        self.assertTrue(await provider_is_breeze(context_fallback, policy, "qq:FriendMessage:1"))
        self.assertEqual(called, [])
