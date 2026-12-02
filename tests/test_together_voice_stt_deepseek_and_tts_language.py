"""Tests for Together STT provider resolution, DeepSeek ASR, and switchable call TTS language."""

from __future__ import annotations

import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, Mock, patch
import wave

from tests import astrbot_data_root  # noqa: F401 - isolate AstrBot data dir first
from astrbot_host.native_extensions.settings import ExtensionSettings
from astrbot_host.native_extensions.together.deepseek_asr import (
    DEEPSEEK_ASR_PROVIDER_ID,
    DeepSeekASRProvider,
    resolve_deepseek_asr_credentials,
    validate_deepseek_asr_audio,
)
from astrbot_host.native_extensions.together.runtime import TogetherRuntime
from companion_v2.conversation.voice_reply import VoiceReplyPolicy
from companion_v2.together.models import NativeRoomBinding, RoomSession


def _make_wav_bytes(*, sample_rate: int = 16000, frames: int = 320, channels: int = 1) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(channels)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(b"\x01\x00" * frames * channels)
    return buf.getvalue()


class TogetherVoiceSttDeepSeekAndLanguageTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = TemporaryDirectory(prefix="v2-together-voice-fix-")
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.audio = _make_wav_bytes()

    def _make_room(self, *, mode: str = "call", tts_lang: str = "ja") -> RoomSession:
        room = RoomSession(
            room_id="room-voice-1",
            ticket_token="ticket-1",
            mode=mode,
            user_id="user-1",
            websocket=None,
            native_v2=NativeRoomBinding(
                scope_key="scope-1",
                bot_id="bot-1",
                account_id="acc-1",
                persona_id="persona_slug",
                prompt="You are a calm companion.",
                model_provider_id="chat-1",
                tts_provider_id="",
                tts_language=tts_lang,
                tts_timeout_seconds=60,
                platform="onebot_qq",
                session_id="user-1",
                scope_kind="private",
            ),
        )
        room.call_active = True
        return room

    async def test_stt_lookup_resolves_from_provider_manager_stt_inventory_not_text_providers(self):
        chat_provider = NS(meta=lambda: NS(id="chat-1"), text_chat=AsyncMock())
        stt_provider = NS(meta=lambda: NS(id="stepaudio_asr"), get_text=AsyncMock(return_value="你好世界"))
        pm = NS(
            provider_insts=[chat_provider],
            stt_provider_insts=[stt_provider],
            inst_map={"chat-1": chat_provider, "stepaudio_asr": stt_provider},
        )
        context = NS(
            provider_manager=pm,
            get_all_providers=Mock(return_value=[chat_provider]),
            get_all_stt_providers=Mock(return_value=[stt_provider]),
            get_using_stt_provider=Mock(return_value=None),
            get_using_tts_provider=Mock(return_value=None),
            get_provider_by_id=Mock(side_effect=AssertionError("must not spam Core get_provider_by_id when pm has STT inventory")),
        )
        settings = ExtensionSettings(self.root, "together")
        settings.update_fields({"speech": {"stt_provider_id": "stepaudio_asr"}})
        runtime = TogetherRuntime(context, settings, settings.root, NS(session=None))
        self.addAsyncCleanup(runtime.terminate)
        runtime.send_room_payload = AsyncMock(return_value=True)
        runtime.send_room_error = AsyncMock()
        runtime._correct_stt_and_reply = AsyncMock()
        # Simulate LiveProviderCatalog kind='text'-only _get_provider_by_id
        runtime._get_provider_by_id = Mock(return_value=None)

        room = self._make_room()
        self.assertIs(runtime._room_stt_provider(room), stt_provider)
        await runtime._transcribe_and_reply(room, self.audio, "audio/wav", utterance_id="u-1")
        runtime._correct_stt_and_reply.assert_awaited_once_with(
            room, "你好世界", source="astrbot_stt", image_data_url="", utterance_id="u-1", speaker_label="",
        )
        runtime.send_room_error.assert_not_awaited()

    async def test_deepseek_asr_credentials_reuse_astrbot_provider_source_and_transcribe(self):
        astrbot_cfg = {
            "provider_sources": [
                {
                    "id": "deepseek",
                    "provider": "deepseek",
                    "type": "openai_chat_completion",
                    "api_base": "https://api.deepseek.com/v1",
                    "key": ["sk-deepseek-secret-test"],
                    "enable": True,
                }
            ],
            "provider": [],
        }
        context = NS(
            get_config=lambda: astrbot_cfg,
            get_all_providers=lambda: [],
            get_all_stt_providers=lambda: [],
            get_all_tts_providers=lambda: [],
            get_using_stt_provider=lambda *_a, **_kw: None,
            get_using_tts_provider=lambda *_a, **_kw: None,
        )
        creds = resolve_deepseek_asr_credentials(context)
        self.assertEqual(creds, ("sk-deepseek-secret-test", "https://api.deepseek.com/v1", ""))

        settings = ExtensionSettings(self.root, "together")
        settings.update_fields({"speech": {"stt_provider_id": DEEPSEEK_ASR_PROVIDER_ID}})
        runtime = TogetherRuntime(context, settings, settings.root, NS(session=None))
        self.addAsyncCleanup(runtime.terminate)

        # Page provider options expose deepseek_asr automatically
        opts = await runtime._page_provider_options()
        self.assertIn(DEEPSEEK_ASR_PROVIDER_ID, [item["id"] for item in opts["stt"]])

        provider = runtime._room_stt_provider(self._make_room())
        self.assertIsInstance(provider, DeepSeekASRProvider)

        wav_path = self.root / "sample.wav"
        wav_path.write_bytes(self.audio)
        captured = {}

        class FakeResponse:
            status_code = 200

            def json(self):
                return {"request_id": "req-1", "text": "  晚上好呀  ", "duration_ms": 1200}

        class FakeAsyncClient:
            def __init__(self, **_kwargs):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, *_a):
                return False

            async def post(self, url, *, headers=None, files=None):
                captured["url"] = url
                captured["headers"] = headers
                captured["files"] = files
                return FakeResponse()

        with patch("httpx.AsyncClient", FakeAsyncClient):
            text = await provider.get_text(str(wav_path))
        self.assertEqual(text, "晚上好呀")
        self.assertEqual(captured["url"], "https://api.deepseek.com/v1/tools/asr")
        self.assertEqual(captured["headers"]["Authorization"], "Bearer sk-deepseek-secret-test")
        self.assertEqual(captured["files"]["file"][0], "audio.wav")
        self.assertEqual(captured["files"]["file"][2], "audio/wav")

    def test_deepseek_asr_validation_rejects_bad_audio(self):
        bad_wav = self.root / "bad.wav"
        bad_wav.write_bytes(b"not-a-wav")
        with self.assertRaisesRegex(ValueError, "16-bit PCM WAV"):
            validate_deepseek_asr_audio(bad_wav)
        empty = self.root / "empty.wav"
        empty.write_bytes(b"")
        with self.assertRaisesRegex(ValueError, "为空"):
            validate_deepseek_asr_audio(empty)

    async def test_call_tts_language_follow_plugin_proactive_translation_and_ws_switching(self):
        audio_file = self.root / "out.wav"
        audio_file.write_bytes(self.audio)
        ja_tts = NS(meta=lambda: NS(id="tts-ja"), get_audio=AsyncMock(return_value=str(audio_file)))
        zh_tts = NS(meta=lambda: NS(id="tts-zh"), get_audio=AsyncMock(return_value=str(audio_file)))
        chat_provider = NS(
            meta=lambda: NS(id="chat-1"),
            text_chat=AsyncMock(return_value=NS(completion_text="午前中の練習が終わったよ、お昼ごはん何食べる？")),
        )
        context = NS(
            get_all_providers=lambda: [chat_provider],
            get_all_tts_providers=lambda: [ja_tts, zh_tts],
            get_all_stt_providers=lambda: [],
            get_using_stt_provider=lambda *_a, **_kw: None,
            get_using_tts_provider=lambda *_a, **_kw: zh_tts,
            get_provider_by_id=lambda pid: chat_provider if pid == "chat-1" else None,
        )
        settings = ExtensionSettings(self.root, "together")
        runtime = TogetherRuntime(context, settings, settings.root, NS(session=None))
        self.addAsyncCleanup(runtime.terminate)
        policy = VoiceReplyPolicy(
            language="ja",
            ja_provider_id="tts-ja",
            zh_provider_id="tts-zh",
            extra_prompt="句首带柔和语气词，不要生硬吼叫。",
        )
        runtime._companion_voice_policy = Mock(return_value=policy)
        runtime._room_chat_provider = Mock(return_value=chat_provider)
        sent: list[dict] = []

        async def capture_send(_room, payload, **_kw):
            sent.append(payload)
            return True

        runtime.send_room_payload = capture_send
        room = self._make_room(tts_lang="zh")

        # 1. Default follow_plugin_tts picks plugin's Japanese + injects extra_prompt for BOTH normal & proactive turns
        bootstrap = await runtime.room_bootstrap(room)
        self.assertEqual(bootstrap["call"]["tts_language"], "follow_plugin_tts")
        self.assertEqual(bootstrap["call"]["effective_tts_language"], "ja")
        self.assertEqual(bootstrap["call"]["plugin_tts_language"], "ja")
        self.assertEqual(bootstrap["tts"]["browser_language"], "ja-JP")

        direct_prompt = runtime._call_direct_speech_prompt(room)
        self.assertIn("ja-JP", direct_prompt)
        self.assertIn("句首带柔和语气词", direct_prompt)

        proactive_prompt = runtime._call_proactive_language_prompt(room)
        self.assertIn("spoken_utterance", proactive_prompt)
        self.assertIn("ja-JP", proactive_prompt)

        # 2. If LLM still outputs plain Chinese (e.g. proactive fallback), _synthesize_and_send converts speech to Japanese
        #    while keeping Chinese display_text for captions!
        await runtime._synthesize_and_send(room, "上午那段练完了，我先去吃午饭，你中午吃什么？", display_source="call_proactive")
        ja_tts.get_audio.assert_awaited_once_with("午前中の練習が終わったよ、お昼ごはん何食べる？")
        audio_payload = next(p for p in sent if p.get("type") == "audio")
        self.assertEqual(audio_payload["language"], "ja-JP")
        self.assertEqual(audio_payload["display_text"], "上午那段练完了，我先去吃午饭，你中午吃什么？")

        # 3. Proactive JSON parser extracts spoken_utterance cleanly
        parsed = runtime._parse_call_proactive_decision(json.dumps({
            "speak": True,
            "utterance": "该吃午饭了",
            "spoken_utterance": "そろそろお昼だね",
            "action": "continue",
        }))
        self.assertTrue(parsed["speak"])
        self.assertEqual(parsed["utterance"], "该吃午饭了")
        self.assertEqual(parsed["spoken_utterance"], "そろそろお昼だね")

        # 4. Switching call_tts_language via WebSocket to zh / ko / auto works immediately
        sent.clear()
        await runtime.handle_room_payload(room, {"type": "set_call_tts_language", "language": "zh"})
        self.assertEqual(room.call_tts_language, "zh")
        self.assertEqual(sent[-1], {
            "type": "call_tts_language",
            "language": "zh",
            "effective_language": "zh",
            "plugin_language": "ja",
        })
        zh_tts.get_audio.reset_mock()
        chat_provider.text_chat.reset_mock()
        await runtime._synthesize_and_send(room, "今天天气真不错")
        zh_tts.get_audio.assert_awaited_once_with("今天天气真不错")
        chat_provider.text_chat.assert_not_awaited()

        await runtime.handle_room_payload(room, {"type": "set_call_tts_language", "language": "ko"})
        self.assertEqual(room.call_tts_language, "ko")
        self.assertIn("ko-KR", runtime._call_direct_speech_prompt(room))
        self.assertEqual(sent[-1]["effective_language"], "ko")

        await runtime.handle_room_payload(room, {"type": "set_call_tts_language", "language": "auto"})
        self.assertEqual(room.call_tts_language, "auto")
        self.assertEqual(runtime._effective_room_tts_language(room, policy=policy), "")
        self.assertEqual(sent[-1]["effective_language"], "auto")

    async def test_unified_scene_chat_bridge_syncs_to_exact_private_conversation(self):
        from astrbot_host.native_extensions.together.scene_chat_bridge import handle_unified_scene_chat

        chat_provider = NS(
            meta=lambda: NS(id="chat-1"),
            text_chat=AsyncMock(return_value=NS(completion_text="刚在窗边听了会儿雨，你也早点休息。")),
        )
        added_pairs = []

        class FakeConvManager:
            async def add_message_pair(self, cid, user_msg, bot_msg):
                added_pairs.append((cid, user_msg, bot_msg))

        context = NS(
            get_all_providers=lambda: [chat_provider],
            get_all_tts_providers=lambda: [],
            get_all_stt_providers=lambda: [],
            get_using_stt_provider=lambda *_a, **_kw: None,
            get_using_tts_provider=lambda *_a, **_kw: None,
            get_provider_by_id=lambda pid: chat_provider if pid == "chat-1" else None,
        )
        settings = ExtensionSettings(self.root, "together")
        runtime = TogetherRuntime(context, settings, settings.root, NS(session=None))
        self.addAsyncCleanup(runtime.terminate)
        runtime._room_chat_provider = Mock(return_value=chat_provider)
        runtime._resolve_native_v2_binding = AsyncMock(return_value=None)
        runtime._persona_prompt_cached = AsyncMock(return_value="你是温柔沉静的伙伴。")
        runtime._resolve_astrbot_conversation = AsyncMock(
            return_value=(FakeConvManager(), "onebot_qq:FriendMessage:u-42", "conv-unified-1")
        )
        recorded_obs = []
        fake_reality_api = NS(
            record_reality_touch_output=AsyncMock(side_effect=lambda *a, **kw: recorded_obs.append((a, kw)))
        )

        res = await handle_unified_scene_chat(
            together_service=runtime,
            user_id="u-42",
            text="在书房忙什么呢？",
            scene_snapshot={"place_name": "公寓", "room_name": "书房", "weather": {"condition": "小雨", "temperature_c": 16}},
            reality_api=fake_reality_api,
        )
        self.assertIsNotNone(res)
        self.assertEqual(res["reply_text"], "刚在窗边听了会儿雨，你也早点休息。")
        self.assertTrue(res["synced_conversation"])
        self.assertEqual(res["unified_msg_origin"], "onebot_qq:FriendMessage:u-42")
        self.assertEqual(res["conversation_id"], "conv-unified-1")
        self.assertEqual(len(added_pairs), 1)
        self.assertEqual(added_pairs[0][0], "conv-unified-1")
        self.assertIn("在书房忙什么呢", added_pairs[0][1]["content"])
        self.assertEqual(len(recorded_obs), 1)

        # Also verify low-coupling registration onto map_companion via get_all_stars
        from astrbot_host.native_extensions.together.scene_chat_bridge import (
            register_map_companion_scene_chat_bridge,
            unregister_map_companion_scene_chat_bridge,
        )

        registered = []
        fake_map_api = NS(register_scene_chat_handler=lambda fn: registered.append(fn))
        fake_map_star = NS(
            root_dir_name="astrbot_plugin_map_companion",
            activated=True,
            star_cls=NS(api=fake_map_api),
        )
        runtime.primary_user_id = "u-42"
        runtime.context = NS(get_all_stars=lambda: [fake_map_star])

        self.assertTrue(register_map_companion_scene_chat_bridge(runtime, reality_api=fake_reality_api))
        self.assertEqual(len(registered), 1)
        hook = registered[0]
        hook_out = await hook(
            {"text": "外面雨大吗？"},
            {"place": {"name": "湖畔小屋"}, "presence": {"room_name": "客厅"}, "weather": {"condition": "阵雨", "temperature_c": 18}},
        )
        self.assertEqual(hook_out, {"reply": "刚在窗边听了会儿雨，你也早点休息。"})
        # When reply_text_override is already supplied, hook returns None to prevent duplicate LLM call
        self.assertIsNone(await hook({"text": "重复", "reply_text_override": "已生成"}, {}))

        self.assertTrue(unregister_map_companion_scene_chat_bridge(runtime))
        self.assertIsNone(registered[-1])


if __name__ == "__main__":
    unittest.main()
