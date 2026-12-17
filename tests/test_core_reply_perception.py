import json
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, Mock, patch

from astrbot.core.agent.message import AudioURLPart, ImageURLPart, Message, TextPart
try:
    from astrbot.core.agent.message import dump_messages_with_checkpoints
except ImportError:
    from astrbot.core.agent.message import dump_messages as dump_messages_with_checkpoints
from astrbot.core.provider.entities import ProviderRequest
from astrbot.core.provider.sources.fishaudio_tts_api_source import ProviderFishAudioTTSAPI
from astrbot.core.provider.sources.openai_source import ProviderOpenAIOfficial
from astrbot_host.core_reply import CORE_REPLY_CONTEXT_EXTRA, inject_core_reply_prompt
from astrbot_host.core_reply_perception import (
    inject_core_reply_perception_context,
    inject_core_reply_perception_policy,
    rewrite_core_reply_video_state,
    video_placeholder_paths,
    video_request_state,
)
from astrbot_host.native_extensions.request_context import clear_turn_contexts, set_turn_context
from companion_v2.conversation.live_injection_inspector import get_live_injection_inspector
from companion_v2.conversation.voice_reply import VoiceReplyPolicy


class Event:
    def __init__(self):
        self.extra = {}
        self.unified_msg_origin = "qq-main:FriendMessage:200"

    def get_extra(self, key, default=None):
        return self.extra.get(key, default)


def prepared(*, options=(True, True, True), route="chat-route", guidance="", diagnostics=False):
    return {
        "context": NS(scope=NS(platform="qq-main")),
        "perception_options": options,
        "diagnostic_route_enabled": diagnostics,
        "perception_context": json.dumps({"current_local_time": {"period": "晚上"}},
                                          ensure_ascii=False),
        "perception_instructions": ("时间只在相关时自然使用。",),
        "perception_guidance": guidance,
        "prompt_instruction": "【相处背景】今天刚聊过星星。",
        "route": route,
    }


def perception_payload(request):
    value = request.extra_user_content_parts[-1].text
    return json.loads(value.removeprefix("<companion_v2_context>\n")
                      .removesuffix("\n</companion_v2_context>"))


def context_part(request):
    """本插件写的那段感知 JSON（按前缀找：注入的视频块会排在它后面）。"""
    for part in request.extra_user_content_parts:
        text = getattr(part, "text", None)
        if isinstance(text, str) and text.startswith("<companion_v2_context>\n"):
            return part
    raise AssertionError("request carries no companion_v2_context part")


def context_payload(request):
    text = context_part(request).text
    return json.loads(text.removeprefix("<companion_v2_context>\n")
                      .removesuffix("\n</companion_v2_context>"))


def video_state(request):
    return context_payload(request)["environment"]["request_contents"]["video"]


class CoreReplyPerceptionTests(unittest.IsolatedAsyncioTestCase):
    async def test_structured_background_preserves_later_turn_guidance(self):
        event = Event()
        turn = prepared(options=(False, False, False))
        turn["prompt_context_instruction"] = "\n\n【相处背景】\n原始材料"
        turn["prompt_context_blocks"] = ({"title": "相处背景", "instruction": "参考",
                                          "materials": [{"kind": "memory", "content": {"text": "原始材料"}}]},)
        turn["prompt_instruction"] = turn["prompt_context_instruction"] + "\n\n【对话收尾】\n自然结束"
        event.extra[CORE_REPLY_CONTEXT_EXTRA] = {"prepared": turn}
        request = NS(extra_user_content_parts=[])
        await inject_core_reply_perception_context(event, request)
        background = perception_payload(request)["companion_background"]
        self.assertEqual(background["sections"][0]["materials"][0]["content"]["text"], "原始材料")
        self.assertIn("自然结束", background["additional_guidance"])

    async def test_group_without_mentions_retains_wake_name_restoration(self):
        event = Event()
        event.is_at_or_wake_command = True
        turn = prepared(options=(False, False, False))
        turn["native_input"] = NS(text="星缘黑先吧", group_message_text="星缘黑先吧")
        event.extra[CORE_REPLY_CONTEXT_EXTRA] = {"prepared": turn}
        context = NS(get_config=lambda **_: {"wake_prefix": ["星缘"]})
        request = NS(prompt="黑先吧", extra_user_content_parts=[])
        await inject_core_reply_perception_context(event, request, native_context=context)
        self.assertEqual(request.prompt, "星缘黑先吧")

    async def test_configured_wake_name_restores_primary_provider_prompt(self):
        event = Event()
        event.is_at_or_wake_command = True
        turn = prepared(options=(False, False, False))
        turn["native_input"] = NS(text="星缘黑先吧，开五子棋房间给我")
        event.extra[CORE_REPLY_CONTEXT_EXTRA] = {"prepared": turn}
        native_context = NS(get_config=lambda **_: {"wake_prefix": ["/", "星缘"]})
        request = NS(prompt="黑先吧，开五子棋房间给我", extra_user_content_parts=[],
                     system_prompt="你是星缘。")
        await inject_core_reply_perception_context(event, request, native_context=native_context)
        provider = object.__new__(ProviderOpenAIOfficial)
        assembled = await provider.assemble_context(request.prompt,
            extra_user_content_parts=request.extra_user_content_parts)
        self.assertEqual(assembled["content"][0]["text"], turn["native_input"].text)
        await inject_core_reply_perception_context(event, request, native_context=native_context)
        self.assertEqual(request.prompt, turn["native_input"].text)
        self.assertEqual(len(request.extra_user_content_parts), 1)
        request.prompt = "开五子棋房间给我"
        await inject_core_reply_perception_context(event, request, native_context=native_context)
        self.assertEqual(request.prompt, "开五子棋房间给我")

    async def test_removed_wake_name_remains_in_actual_provider_input(self):
        event = Event()
        turn = prepared(options=(False, False, False))
        turn["native_input"] = NS(text="星缘黑先吧")
        event.extra[CORE_REPLY_CONTEXT_EXTRA] = {"prepared": turn}
        request = NS(prompt="黑先吧", extra_user_content_parts=[], system_prompt="你是星缘。")
        inject_core_reply_perception_policy(event, request)
        await inject_core_reply_perception_context(event, request)
        self.assertEqual(perception_payload(request)["original_current_message"]["text"], "星缘黑先吧")
        provider = object.__new__(ProviderOpenAIOfficial)
        assembled = await provider.assemble_context(request.prompt,
            extra_user_content_parts=request.extra_user_content_parts)
        self.assertIn("星缘黑先吧", json.dumps(assembled, ensure_ascii=False))
        self.assertEqual(request.prompt, "黑先吧")
        request.prompt = "另一个插件提供的完整请求"
        await inject_core_reply_perception_context(event, request)
        self.assertNotIn("original_current_message", perception_payload(request))

    async def test_dynamic_facts_are_user_context_and_configured_route_is_explicit(self):
        event = Event()
        event.extra["selected_provider"] = "chat-route"
        provider = NS(
            provider_config={"id": "chat-route", "modalities": ["text", "image", "audio"]},
            meta=lambda: NS(id="chat-route"),
            get_model=lambda: "qwen-chat-alias",
        )
        native_context = NS(get_provider_by_id=Mock(return_value=provider),
                            get_using_provider_async=AsyncMock())
        event.extra[CORE_REPLY_CONTEXT_EXTRA] = {
            "prepared": prepared(guidance="只在自然时顺带提起时间。", diagnostics=True),
        }
        request = NS(system_prompt="AstrBot 人格", model=None, image_urls=["image"], audio_urls=[],
                     func_tool=NS(tools=[object()]), extra_user_content_parts=[])

        inject_core_reply_perception_policy(event, request)
        await inject_core_reply_perception_context(event, request, native_context=native_context)
        payload = perception_payload(request)

        self.assertIn("把此刻心情与精力自然化进语气里", request.system_prompt)
        self.assertNotIn("只在自然时顺带提起时间", request.system_prompt)
        self.assertNotIn("chat-route", request.system_prompt)
        self.assertNotIn("qwen-chat-alias", request.system_prompt)
        self.assertEqual(payload["conversation"]["current_local_time"]["period"], "晚上")
        self.assertEqual(payload["companion_background"], "【相处背景】今天刚聊过星星。")
        self.assertIn("只在自然时顺带提起时间", payload["expression_guidance"])
        self.assertEqual(payload["environment"]["platform"], "qq-main")
        self.assertEqual(payload["environment"]["chat_route"]["provider_id"], "chat-route")
        self.assertEqual(payload["environment"]["chat_route"]["model"], "qwen-chat-alias")
        self.assertFalse(payload["environment"]["chat_route"]["verified_server_model"])
        self.assertEqual(payload["environment"]["configured_input_modalities"]["values"],
                         ["text", "image", "audio"])
        self.assertTrue(payload["environment"]["request_contents"]["image"])
        self.assertTrue(payload["environment"]["request_contents"]["structured_tools"])
        self.assertIsInstance(request.extra_user_content_parts[-1], TextPart)
        self.assertTrue(request.extra_user_content_parts[-1]._no_save)

        provider = object.__new__(ProviderOpenAIOfficial)
        assembled = await provider.assemble_context(
            "星缘现在用的是什么模型？", extra_user_content_parts=request.extra_user_content_parts)
        assembled_text = [part["text"] for part in assembled["content"] if part["type"] == "text"]
        self.assertIn(request.extra_user_content_parts[-1].text, assembled_text)

        user_message = Message.model_validate({"role": "user", "content": request.extra_user_content_parts})
        self.assertTrue(user_message.content[-1]._no_save)
        self.assertEqual(dump_messages_with_checkpoints([user_message])[0]["content"], [])
        native_context.get_using_provider_async.assert_not_awaited()

    async def test_dynamic_changes_do_not_change_system_prompt_and_injection_is_idempotent(self):
        provider_a = NS(provider_config={"id": "route-a", "modalities": ["text"]},
                        meta=lambda: NS(id="route-a"), get_model=lambda: "model-a")
        provider_b = NS(provider_config={"id": "route-b", "modalities": ["text"]},
                        meta=lambda: NS(id="route-b"), get_model=lambda: "model-b")
        prompts, payloads = [], []

        for route, provider in (("route-a", provider_a), ("route-b", provider_b)):
            event = Event()
            event.extra["selected_provider"] = route
            turn = prepared(route=route, guidance="只在适合时提到" + route, diagnostics=True)
            turn["stable_prompt_instruction"] = "固定角色档案与表达规则"
            turn["perception_instructions"] = ("按本轮时区接话：" + route,)
            turn["perception_context"] = json.dumps({"current_local_time": {"period": route}},
                                                    ensure_ascii=False)
            turn["prompt_instruction"] = "本轮背景：" + route
            event.extra[CORE_REPLY_CONTEXT_EXTRA] = {"prepared": turn}
            request = NS(system_prompt="AstrBot 人格", model=None, image_urls=[], audio_urls=[],
                         func_tool=NS(tools=[]), extra_user_content_parts=[])
            native_context = NS(get_provider_by_id=Mock(return_value=provider),
                                get_using_provider_async=AsyncMock())

            inject_core_reply_perception_policy(event, request)
            inject_core_reply_perception_policy(event, request)
            inject_core_reply_prompt(event, request)
            await inject_core_reply_perception_context(event, request, native_context=native_context)
            await inject_core_reply_perception_context(event, request, native_context=native_context)
            prompts.append(request.system_prompt)
            payloads.append(perception_payload(request))
            self.assertEqual(len(request.extra_user_content_parts), 1)
            self.assertTrue(request.extra_user_content_parts[0]._no_save)
            self.assertEqual(request.system_prompt.count("【陪伴感知与自然表达】"), 1)

        self.assertEqual(prompts[0], prompts[1])
        self.assertIn("固定角色档案与表达规则", prompts[0])
        self.assertNotEqual(payloads[0]["environment"]["chat_route"],
                            payloads[1]["environment"]["chat_route"])
        self.assertNotEqual(payloads[0]["conversation"], payloads[1]["conversation"])
        self.assertNotEqual(payloads[0]["expression_guidance"], payloads[1]["expression_guidance"])
        self.assertNotEqual(payloads[0]["companion_background"], payloads[1]["companion_background"])

    async def test_temporary_snapshot_retries_preserve_history_and_measure_only_perception(self):
        event = Event()
        turn = prepared()
        setattr(turn["context"], "key", "window-1457")
        turn["turn_id"] = "turn-1457"
        event.extra[CORE_REPLY_CONTEXT_EXTRA] = {"prepared": turn}
        app = NS()
        prompt = "今天呢？🌙"
        reminder = TextPart(text="<system_reminder>日历</system_reminder>")
        quoted = TextPart(text="<companion_v2_context>\n引用原文\n</companion_v2_context>")
        native_quote = TextPart(text="<companion_v2_native_voice>\n引用\n</companion_v2_native_voice>")
        memory = TextPart(text="<MemoryCompanion-Context>外部记忆</MemoryCompanion-Context>").mark_as_temp()
        kept = [reminder, quoted, native_quote]
        req = ProviderRequest(prompt=prompt, extra_user_content_parts=[*kept, memory])
        set_turn_context(req, "voice", "旧语音提示")
        clear_turn_contexts(req)
        set_turn_context(req, "voice", "本轮语音提示")
        set_turn_context(req, "voice", "更新后的语音提示")
        prefetched = {
            "private_bundle": {
                "now": None, "contacts": (), "eligible_parts": (), "reply_budget": {"before_turns": 0},
                "private_context": {"before_input": [], "after_input": [], "current_inputs": [{"text": prompt}]},
            },
            "companion_scene": {"location": "临时场景"},
        }
        hint = "【本轮情绪底色】轻松"
        for fmt, expected in (("json", ["context", "external_scene", "temperature"]),
                              ("scene", ["scene", "external_scene"])):
            turn["zone_c_format"] = fmt
            with patch("astrbot_host.core_reply_perception._compute_reply_temperature_hint", return_value=hint):
                await inject_core_reply_perception_context(event, req, application=app, prefetched=prefetched)
            parts = req.extra_user_content_parts
            self.assertEqual(parts[:4], [*kept, memory])
            self.assertIn("更新后的语音提示", parts[4].text)
            self.assertTrue(all(part._no_save for part in parts[3:]))
            self.assertEqual(len(parts[5:]), len(expected))
            inspector = get_live_injection_inspector(app)
            snapshot, = inspector.recent_turns(turn["context"].key)
            self.assertEqual(snapshot["perception_parts"], {
                name: {"chars": len(part.text), "utf8_bytes": len(part.text.encode("utf-8"))}
                for name, part in zip(expected, parts[5:])
            })
            self.assertEqual(snapshot["dynamic_context_chars"], len(parts[5].text) + len(parts[6].text))
            blocks = {block["block_id"]: block for block in snapshot["blocks"]}
            self.assertEqual(blocks["private_reply_context"]["jump_target"]["field"], "private_reply_before_turns")
            snapshot["perception_parts"][expected[0]]["chars"] = 0
            stored, = inspector.recent_turns(turn["context"].key)
            self.assertGreater(stored["perception_parts"][expected[0]]["chars"], 0)
            for private_text in (prompt, "临时场景", "外部记忆", hint):
                self.assertNotIn(private_text, json.dumps(stored, ensure_ascii=False))

            user = Message.model_validate(await req.assemble_context())
            history = dump_messages_with_checkpoints([user])
            self.assertEqual([part["text"] for part in history[0]["content"]],
                             [prompt, *(part.text for part in kept)])

    def test_role_style_replaces_default_and_can_be_disabled(self):
        event = Event()
        turn = prepared()
        event.extra[CORE_REPLY_CONTEXT_EXTRA] = {"prepared": turn}
        request = NS(system_prompt="AstrBot 人格")
        inject_core_reply_perception_policy(event, request)
        self.assertIn("日常闲聊长短随兴致呼吸", request.system_prompt)

        turn["perception_style"] = "自己的表达风格"
        inject_core_reply_perception_policy(event, request)
        self.assertIn("自己的表达风格", request.system_prompt)
        self.assertNotIn("日常闲聊长短随兴致呼吸", request.system_prompt)

        turn["perception_style"] = ""
        inject_core_reply_perception_policy(event, request)
        self.assertNotIn("自己的表达风格", request.system_prompt)
        self.assertIn("角色状态材料说的是你自己", request.system_prompt)
        self.assertEqual(request.system_prompt.count("【陪伴感知与自然表达】"), 1)

    async def test_language_voice_route_reaches_provider_input_and_tracks_live_drama_model(self):
        event = Event()
        event.extra["selected_provider"] = "chat-route"
        chat = NS(provider_config={"id": "chat-route", "model": "chat-config"})
        voice = ProviderFishAudioTTSAPI({
            "id": "fish-ja", "name": "FishAudio", "type": "fishaudio_tts_api",
            "api_key": "synthetic-voice-secret", "api_base": "https://tts.example.invalid/v1",
            "model": "s2.1-pro-free", "fishaudio-tts-reference-id": "synthetic-reference",
        }, {})
        voice.set_model("drama-3")
        voice.get_audio = AsyncMock()
        policy = VoiceReplyPolicy(generation_mode="model_tag", language="ja",
                                  provider_id="default-voice", ja_provider_id="fish-ja",
                                  foreign_text_mode="translation")
        turn = prepared(diagnostics=True)
        turn.update(voice_reply_policy=policy, configured_voice_reply_policy=policy, zone_c_format="scene")
        event.extra[CORE_REPLY_CONTEXT_EXTRA] = {"prepared": turn}
        native = NS(get_provider_by_id=Mock(side_effect=lambda key: voice if key == "fish-ja" else chat),
                    get_all_tts_providers=lambda: [voice], get_using_tts_provider_async=AsyncMock(),
                    get_config=lambda **_: {"provider_tts_settings": {"enable": False}})
        request = NS(system_prompt="AstrBot 人格", model="gpt-4.1", extra_user_content_parts=[])

        inject_core_reply_perception_policy(event, request)
        await inject_core_reply_perception_context(event, request, native_context=native)
        route = perception_payload(request)["environment"]["tts_route"]
        self.assertEqual(route["status"], "available")
        self.assertEqual(route["provider_id"], "fish-ja")
        self.assertEqual(route["provider_name"], "FishAudio")
        self.assertEqual(route["model"], "drama-3")
        self.assertEqual(route["language"], "ja")
        self.assertEqual(route["generation_mode"], "model_tag")
        self.assertEqual(route["delivery_mode"], "voice_and_text")
        self.assertEqual(route["foreign_text_mode"], "translation")
        self.assertTrue(route["companion_voice_active_this_turn"])
        self.assertTrue(route["drama_3_directions"])
        self.assertFalse(route["verified_server_model"])
        self.assertFalse(route["host_tts_enabled"])
        environment = perception_payload(request)["environment"]
        self.assertEqual(environment["chat_route"]["model"], "gpt-4.1")
        self.assertIn("实际合成和投递状态", environment["route_guidance"])
        self.assertNotIn("chat_route", request.system_prompt)

        assembled = await object.__new__(ProviderOpenAIOfficial).assemble_context(
            "现在用哪些聊天和朗读模型？", extra_user_content_parts=request.extra_user_content_parts)
        wire = json.dumps(assembled, ensure_ascii=False)
        self.assertIn("drama-3", wire)
        for sensitive in ("synthetic-voice-secret", "tts.example.invalid", "synthetic-reference", "api_key"):
            self.assertNotIn(sensitive, wire)
        stable_prompt = request.system_prompt
        for dynamic in ("fish-ja", "drama-3", "gpt-4.1"):
            self.assertNotIn(dynamic, stable_prompt)

        voice.set_model("s2.1-pro-free")
        inject_core_reply_perception_policy(event, request)
        await inject_core_reply_perception_context(event, request, native_context=native)
        self.assertEqual(request.system_prompt, stable_prompt)
        self.assertEqual(len(request.extra_user_content_parts), 1)
        route = perception_payload(request)["environment"]["tts_route"]
        self.assertEqual(route["model"], "s2.1-pro-free")
        self.assertFalse(route["drama_3_directions"])
        self.assertTrue(request.extra_user_content_parts[0]._no_save)
        native.get_using_tts_provider_async.assert_not_awaited()
        voice.get_audio.assert_not_awaited()

    async def test_host_voice_route_uses_session_selection_in_private_and_group(self):
        for kind in ("FriendMessage", "GroupMessage"):
            with self.subTest(kind=kind):
                event = Event()
                event.unified_msg_origin = f"qq-main:{kind}:200"
                turn = prepared(diagnostics=True)
                turn["configured_voice_reply_policy"] = None
                event.extra[CORE_REPLY_CONTEXT_EXTRA] = {"prepared": turn}
                voice = NS(provider_config={"id": "session-voice", "model": "host-speech-model"})
                native = NS(get_using_tts_provider_async=AsyncMock(return_value=voice),
                            get_config=Mock(return_value={"provider_tts_settings": {
                                "enable": True, "provider_id": "global-voice", "dual_output": False}}))
                request = NS(extra_user_content_parts=[])
                await inject_core_reply_perception_context(event, request, native_context=native)
                route = perception_payload(request)["environment"]["tts_route"]
                self.assertEqual(route["provider_id"], "session-voice")
                self.assertEqual(route["configured_provider_id"], "global-voice")
                self.assertEqual(route["model"], "host-speech-model")
                self.assertEqual(route["delivery_mode"], "voice_only")
                self.assertTrue(route["host_tts_enabled"])
                self.assertFalse(route["companion_voice_enabled"])
                self.assertFalse(route["companion_voice_active_this_turn"])
                native.get_using_tts_provider_async.assert_awaited_once_with(umo=event.unified_msg_origin)
                native.get_config.assert_called_once_with(umo=event.unified_msg_origin)

    async def test_unavailable_voice_reports_disabled_missing_and_wrong_provider_without_guessing(self):
        for case in ("disabled", "not_selected", "provider_not_loaded", "lookup_unavailable"):
            with self.subTest(case=case):
                event = Event()
                turn = prepared(diagnostics=True)
                turn["configured_voice_reply_policy"] = None
                native = NS(get_using_tts_provider_async=AsyncMock(return_value=None),
                            get_using_tts_provider=Mock(),
                            get_config=lambda **_: {"provider_tts_settings": {"enable": case != "disabled"}})
                if case == "provider_not_loaded":
                    turn["configured_voice_reply_policy"] = VoiceReplyPolicy(provider_id="chat-not-tts")
                    native.get_provider_by_id = Mock(return_value=NS(provider_config={"model": "chat-only"}))
                    native.get_all_tts_providers = lambda: []
                elif case == "lookup_unavailable":
                    native.get_using_tts_provider_async.side_effect = RuntimeError("synthetic-lookup-error")
                event.extra[CORE_REPLY_CONTEXT_EXTRA] = {"prepared": turn}
                request = NS(extra_user_content_parts=[])
                await inject_core_reply_perception_context(event, request, native_context=native)
                route = perception_payload(request)["environment"]["tts_route"]
                self.assertEqual(route["status"], "unavailable")
                self.assertEqual(route["reason"], case)
                self.assertNotIn("model", route)
                self.assertFalse(route["drama_3_directions"])
                native.get_using_tts_provider.assert_not_called()
                if case in ("disabled", "provider_not_loaded"):
                    native.get_using_tts_provider_async.assert_not_awaited()

    async def test_older_host_voice_resolver_remains_supported(self):
        event = Event()
        event.extra[CORE_REPLY_CONTEXT_EXTRA] = {"prepared": prepared(diagnostics=True)}
        voice = NS(provider_config={"id": "legacy-host-voice", "model": "legacy-speech"})
        native = NS(get_using_tts_provider=Mock(return_value=voice))
        request = NS(extra_user_content_parts=[])
        await inject_core_reply_perception_context(event, request, native_context=native)
        self.assertEqual(perception_payload(request)["environment"]["tts_route"]["model"], "legacy-speech")
        native.get_using_tts_provider.assert_called_once_with(umo=event.unified_msg_origin)

    async def test_tts_failover_chain_resolves_first_loaded_provider_without_comma_id_lookup(self):
        from astrbot_host.core_reply_perception import _selected_tts_provider, _tts_route

        def _make_tts(pid, model="drama-3", ptype="fishaudio_tts_api"):
            return NS(
                id=pid,
                provider_config={"id": pid, "name": pid, "type": ptype, "model": model},
                get_model=lambda m=model: m,
            )

        primary = _make_tts("tts_primary", model="drama-3")
        backup_a = _make_tts("tts_backup_a", model="s2.1-pro")
        backup_b = _make_tts("tts_backup_b", model="drama-3")
        policy = VoiceReplyPolicy(
            generation_mode="model_tag",
            language="ja",
            ja_provider_id="tts_primary",
            ja_fallback_provider_ids="tts_backup_a,tts_backup_b",
        )
        self.assertEqual(policy.provider_for_language("private"), "tts_primary,tts_backup_a,tts_backup_b")

        def _forbid_comma_lookup(pid):
            if "," in str(pid):
                raise AssertionError(f"comma-joined chain passed to get_provider_by_id: {pid!r}")
            return None

        # Case 1: primary loaded -> selects 1st candidate, _tts_route available, never calls get_provider_by_id
        getter = Mock(side_effect=_forbid_comma_lookup)
        native = NS(
            get_provider_by_id=getter,
            get_all_tts_providers=lambda: [backup_b, backup_a, primary],
            get_using_tts_provider_async=AsyncMock(),
            get_config=lambda **_: {"provider_tts_settings": {"enable": False}},
        )
        event = Event()
        provider, selected, reason = await _selected_tts_provider(
            native, event, policy=policy, host_enabled=False, channel="private",
        )
        self.assertIs(provider, primary)
        self.assertEqual(selected, "tts_primary")
        self.assertEqual(reason, "")
        route = await _tts_route(
            native,
            event,
            {"voice_reply_policy": policy, "configured_voice_reply_policy": policy, "channel": "private"},
        )
        self.assertEqual(route["status"], "available")
        self.assertEqual(route["provider_id"], "tts_primary")
        self.assertTrue(route["drama_3_directions"])
        getter.assert_not_called()

        # Case 2: primary absent -> selects 2nd candidate in chain order, still available & 0 comma lookups
        getter_fallback = Mock(side_effect=_forbid_comma_lookup)
        native_fallback = NS(
            get_provider_by_id=getter_fallback,
            get_all_tts_providers=lambda: [backup_b, backup_a],
            get_using_tts_provider_async=AsyncMock(),
            get_config=lambda **_: {"provider_tts_settings": {"enable": False}},
        )
        route_fallback = await _tts_route(
            native_fallback,
            event,
            {"voice_reply_policy": policy, "configured_voice_reply_policy": policy, "channel": "private"},
        )
        self.assertEqual(route_fallback["status"], "available")
        self.assertEqual(route_fallback["provider_id"], "tts_backup_a")
        self.assertEqual(route_fallback["model"], "s2.1-pro")
        self.assertFalse(route_fallback["drama_3_directions"])
        getter_fallback.assert_not_called()

        # Case 3: none in chain loaded -> unavailable (provider_not_loaded), still 0 comma lookups
        getter_missing = Mock(side_effect=_forbid_comma_lookup)
        native_missing = NS(
            get_provider_by_id=getter_missing,
            get_all_tts_providers=lambda: [_make_tts("OtherTTS")],
            get_using_tts_provider_async=AsyncMock(),
            get_config=lambda **_: {"provider_tts_settings": {"enable": False}},
        )
        route_missing = await _tts_route(
            native_missing,
            event,
            {"voice_reply_policy": policy, "configured_voice_reply_policy": policy, "channel": "private"},
        )
        self.assertEqual(route_missing["status"], "unavailable")
        self.assertEqual(route_missing["reason"], "provider_not_loaded")
        getter_missing.assert_not_called()

    async def test_disabled_fields_keep_the_stable_policy_without_dynamic_context(self):
        event = Event()
        event.extra[CORE_REPLY_CONTEXT_EXTRA] = {"prepared": {
            "context": NS(scope=NS(platform="qq-main")),
            "perception_options": (False, False, False),
            "perception_context": "", "perception_instructions": (), "perception_guidance": "",
        }}
        native_context = NS(get_provider_by_id=Mock(), get_using_provider_async=AsyncMock())
        request = NS(system_prompt="AstrBot 人格", model=None, image_urls=[], audio_urls=[], func_tool=None,
                     extra_user_content_parts=[])

        inject_core_reply_perception_policy(event, request)
        await inject_core_reply_perception_context(event, request, native_context=native_context)

        self.assertIn("【陪伴感知与自然表达】", request.system_prompt)
        self.assertIn("承接中的短话保留原请求的对象与进度", request.system_prompt)
        self.assertIn("别每轮都用反问句收尾", request.system_prompt)
        self.assertTrue(request.system_prompt.startswith("AstrBot 人格"))
        self.assertEqual(request.extra_user_content_parts, [])
        native_context.get_provider_by_id.assert_not_called()
        native_context.get_using_provider_async.assert_not_awaited()

    async def test_context_only_perception_still_gets_stable_interpretation_policy(self):
        event = Event()
        event.extra[CORE_REPLY_CONTEXT_EXTRA] = {"prepared": {
            "context": NS(scope=NS(platform="qq-main")),
            "perception_options": (False, False, False),
            "perception_context": json.dumps({"current_local_time": {"period": "晚上"}},
                                              ensure_ascii=False),
            "perception_instructions": (), "perception_guidance": "", "prompt_instruction": "",
        }}
        request = NS(system_prompt="AstrBot 人格", model=None, image_urls=[], audio_urls=[], func_tool=None,
                     extra_user_content_parts=[])

        inject_core_reply_perception_policy(event, request)
        await inject_core_reply_perception_context(event, request)

        self.assertIn("背景资料按原来源、时间和不确定性理解", request.system_prompt)
        self.assertEqual(perception_payload(request)["conversation"]["current_local_time"]["period"], "晚上")

    async def test_ordinary_turn_skips_provider_route_diagnostics(self):
        event = Event()
        event.extra[CORE_REPLY_CONTEXT_EXTRA] = {"prepared": prepared()}
        native = NS(get_provider_by_id=Mock(), get_using_provider_async=AsyncMock())
        request = NS(model="chat-route", extra_user_content_parts=[])

        inject_core_reply_perception_policy(event, request)
        await inject_core_reply_perception_context(event, request, native_context=native)

        self.assertNotIn("environment", perception_payload(request))
        self.assertNotIn("chat_route", request.system_prompt)
        native.get_provider_by_id.assert_not_called()
        native.get_using_provider_async.assert_not_awaited()

    async def test_unavailable_route_and_undeclared_modalities_are_not_guessed(self):
        event = Event()
        event.extra[CORE_REPLY_CONTEXT_EXTRA] = {"prepared": prepared(diagnostics=True)}
        native_context = NS(get_provider_by_id=Mock(return_value=None),
                            get_using_provider_async=AsyncMock(return_value=None))
        request = NS(system_prompt="AstrBot 人格", model=None, image_urls=[], audio_urls=[], func_tool=None,
                     extra_user_content_parts=[])

        await inject_core_reply_perception_context(event, request, native_context=native_context)
        payload = perception_payload(request)

        self.assertEqual(payload["environment"]["chat_route"]["status"], "unavailable")
        self.assertEqual(payload["environment"]["configured_input_modalities"]["status"],
                         "not_explicitly_declared")


class CoreReplyVideoStateTests(unittest.IsolatedAsyncioTestCase):
    """本轮视频三态：absent / placeholder_only / injected，以及迟到的重写。"""

    PLACEHOLDER = "[Video Attachment: name clip.mp4, path C:\\tmp\\clip.mp4]"

    def classify(self, *parts):
        return video_request_state(NS(extra_user_content_parts=list(parts)))

    async def perceived_request(self, *parts):
        event = Event()
        event.extra[CORE_REPLY_CONTEXT_EXTRA] = {"prepared": prepared()}
        request = NS(system_prompt="AstrBot 人格", model=None, image_urls=[], audio_urls=[],
                     func_tool=None, extra_user_content_parts=list(parts))
        await inject_core_reply_perception_context(event, request)
        return request

    def test_a_turn_without_any_video_is_absent(self):
        self.assertEqual(self.classify(TextPart(text="今晚想吃什么")), "absent")
        self.assertEqual(self.classify(), "absent")

    def test_only_the_core_path_placeholder_is_placeholder_only(self):
        self.assertEqual(self.classify(TextPart(text=self.PLACEHOLDER)), "placeholder_only")
        # QQ/NapCat 把视频当 File 组件投递时，核心写的是 [File Attachment: ...]。
        self.assertEqual(
            self.classify(TextPart(text="[File Attachment: name seg.mp4, path C:\\tmp\\seg.mp4]")),
            "placeholder_only")
        # 引用消息里的视频只有 ref（可能不是本地路径），同样是占位。
        self.assertEqual(
            self.classify(TextPart(text="[Video Attachment in quoted message: "
                                        "name clip.mp4, ref https://example.invalid/clip.mp4]")),
            "placeholder_only")
        # 普通文件不是视频，不能因为都是附件就说本轮有视频。
        self.assertEqual(
            self.classify(TextPart(text="[File Attachment: name notes.pdf, path C:\\tmp\\notes.pdf]")),
            "absent")

    def test_a_video_block_borrowing_audio_url_is_injected(self):
        video = AudioURLPart(audio_url=AudioURLPart.AudioURL(url="data:video/mp4;base64,AAAA"))
        self.assertEqual(self.classify(video), "injected")
        # 外部插件成功后占位文本仍在（被改写成别的措辞）也不影响结论。
        self.assertEqual(self.classify(TextPart(text=self.PLACEHOLDER), video), "injected")
        # 真的语音不是视频。
        self.assertEqual(
            self.classify(AudioURLPart(audio_url=AudioURLPart.AudioURL(
                url="data:audio/aac;base64,AAAA"))), "absent")

    def test_ordered_video_frames_are_distinct_from_a_path_placeholder(self):
        frame = ImageURLPart(image_url=ImageURLPart.ImageURL(
            url="data:image/png;base64,AAAA", id="companion-video-frame:0:0"))
        self.assertEqual(self.classify(TextPart(text=self.PLACEHOLDER), frame), "sampled_frames")
        request = NS(extra_user_content_parts=[TextPart(text=self.PLACEHOLDER)])
        self.assertEqual(video_placeholder_paths(request), ("C:\\tmp\\clip.mp4",))
        self.assertEqual(video_placeholder_paths(NS(extra_user_content_parts=[TextPart(text=(
            "[Video Attachment in quoted message: name clip.mp4, ref https://example.invalid/clip.mp4]"))])), ())

    async def test_a_late_video_block_turns_the_payload_from_placeholder_to_injected(self):
        # 250000：外部视频插件还没跑，请求里只有核心写的占位文本，所以这里只能写
        # placeholder_only —— 这正是需要在 -1000000 重写的原因。
        request = await self.perceived_request(TextPart(text=self.PLACEHOLDER))
        self.assertEqual(video_state(request), "placeholder_only")
        video = AudioURLPart(audio_url=AudioURLPart.AudioURL(url="data:video/mp4;base64,AAAA"))

        request.extra_user_content_parts.append(video)
        self.assertTrue(rewrite_core_reply_video_state(request))

        self.assertEqual(video_state(request), "injected")
        self.assertEqual(len(request.extra_user_content_parts), 3)
        self.assertIs(request.extra_user_content_parts[-1], video)

    async def test_late_video_update_ignores_quoted_context_and_extra_scene(self):
        request = await self.perceived_request(TextPart(text=self.PLACEHOLDER))
        snapshot = context_part(request)
        quoted = TextPart(text=snapshot.text)
        external = {"type": "text", "text": '<companion_scene>\n{"location":"家"}\n</companion_scene>',
                    "_no_save": True}
        request.extra_user_content_parts = [quoted, snapshot, external]

        self.assertTrue(rewrite_core_reply_video_state(request))
        self.assertIn('"video":"absent"', snapshot.text)
        self.assertIn('"video":"placeholder_only"', quoted.text)
        self.assertFalse(rewrite_core_reply_video_state(request))

    async def test_rewriting_twice_writes_the_same_text_and_adds_no_part(self):
        request = await self.perceived_request(TextPart(text=self.PLACEHOLDER))
        before = context_payload(request)
        request.extra_user_content_parts.append(
            AudioURLPart(audio_url=AudioURLPart.AudioURL(url="data:video/mp4;base64,AAAA")))

        self.assertTrue(rewrite_core_reply_video_state(request))
        rewritten = context_part(request).text
        self.assertFalse(rewrite_core_reply_video_state(request))
        self.assertEqual(context_part(request).text, rewritten)

        self.assertEqual(len(request.extra_user_content_parts), 3)
        part = context_part(request)
        self.assertTrue(part._no_save, "重写不能弄丢 mark_as_temp")
        after = context_payload(request)
        self.assertEqual(after["environment"]["request_contents"]["video"], "injected")
        # 只改 video 一个字段，其余感知内容逐字保留。
        self.assertEqual({key: value for key, value in after.items() if key != "environment"},
                         {key: value for key, value in before.items() if key != "environment"})
        self.assertEqual(
            {key: value for key, value in after["environment"].items() if key != "request_contents"},
            {key: value for key, value in before["environment"].items() if key != "request_contents"})

    async def test_a_request_without_the_perception_payload_is_left_alone(self):
        parts = [TextPart(text="今晚想吃什么")]
        request = NS(extra_user_content_parts=parts)

        self.assertFalse(rewrite_core_reply_video_state(request))
        self.assertEqual(len(parts), 1)
        self.assertEqual(parts[0].text, "今晚想吃什么")


class CoreReplyAnimatedImageOptimizationTests(unittest.IsolatedAsyncioTestCase):
    async def test_astrbot_montage_skips_duplicate_notice_across_separate_host_parts(self):
        from astrbot_host.core_reply_perception import _astrbot_montage_notice_state

        event = Event()
        turn = prepared()
        turn["astrbot_animated_image_understanding_enabled"] = True
        event.extra[CORE_REPLY_CONTEXT_EXTRA] = {"prepared": turn}
        request = NS(
            system_prompt="AstrBot 人格",
            model=None,
            image_urls=["https://example.invalid/montage.jpg"],
            audio_urls=[],
            func_tool=None,
            extra_user_content_parts=[
                TextPart(
                    text="[Image 1: original path /tmp/demo.gif; animation converted to a 3x3 frame montage]"
                ),
                TextPart(
                    text="<system_notice>\n"
                    "Images labeled as animation montages contain frames in reading order. "
                    "Treat them as animations; do not mention the conversion or frame layout.\n"
                    "</system_notice>"
                ),
            ],
        )
        self.assertEqual(_astrbot_montage_notice_state(request), (True, True))
        await inject_core_reply_perception_context(event, request)
        payload = context_payload(request)
        self.assertNotIn("astrbot_animated_image_understanding", payload)

    async def test_astrbot_montage_injects_notice_when_host_has_no_montage_system_notice(self):
        from astrbot_host.core_reply_perception import _astrbot_montage_notice_state
        from companion_v2.conversation.media.understanding import ASTRBOT_ANIMATED_IMAGE_INSTRUCTION

        event = Event()
        turn = prepared()
        turn["astrbot_animated_image_understanding_enabled"] = True
        event.extra[CORE_REPLY_CONTEXT_EXTRA] = {"prepared": turn}
        request = NS(
            system_prompt="AstrBot 人格",
            model=None,
            image_urls=["https://example.invalid/montage.jpg"],
            audio_urls=[],
            func_tool=None,
            extra_user_content_parts=[
                TextPart(
                    text="[Image 1: original path /tmp/demo.gif; animation converted to a 3x3 frame montage]"
                ),
                # An unrelated oversized-image notice must NOT suppress the montage instruction.
                TextPart(
                    text="<system_notice>\n"
                    "For skipped images, use astrbot_file_read_tool if available, "
                    "or ask the user to resend a smaller image.\n"
                    "</system_notice>"
                ),
            ],
        )
        self.assertEqual(_astrbot_montage_notice_state(request), (True, False))
        await inject_core_reply_perception_context(event, request)
        payload = context_payload(request)
        self.assertEqual(
            payload["astrbot_animated_image_understanding"]["state"],
            "astrbot_montage_detected",
        )
        self.assertEqual(
            payload["astrbot_animated_image_understanding"]["instruction"],
            ASTRBOT_ANIMATED_IMAGE_INSTRUCTION,
        )

    def test_animated_image_file_detects_gif_apng_and_webp_and_ignores_static(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from PIL import Image
        from astrbot_host.core_reply_perception import _animated_gif_file

        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            frame_a = Image.new("RGBA", (8, 8), (255, 0, 0, 255))
            frame_b = Image.new("RGBA", (8, 8), (0, 0, 255, 255))

            anim_gif = root / "anim.gif"
            frame_a.save(anim_gif, save_all=True, append_images=[frame_b], duration=100, loop=0)
            self.assertTrue(_animated_gif_file(anim_gif))

            anim_apng = root / "anim.png"
            frame_a.save(anim_apng, format="PNG", save_all=True, append_images=[frame_b], duration=100, loop=0)
            self.assertTrue(_animated_gif_file(anim_apng))

            static_png = root / "static.png"
            frame_a.save(static_png, format="PNG")
            self.assertFalse(_animated_gif_file(static_png))

            anim_webp = root / "anim.webp"
            frame_a.save(anim_webp, format="WEBP", save_all=True, append_images=[frame_b], duration=100, loop=0)
            self.assertTrue(_animated_gif_file(anim_webp))

            static_webp = root / "static.webp"
            frame_a.save(static_webp, format="WEBP")
            self.assertFalse(_animated_gif_file(static_webp))


if __name__ == "__main__":
    unittest.main()
