"""Regression tests for pr/pc-32 KV-cache prefix stability (KV-1, KV-2, KV-3, KV-7)."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timezone
import json
from types import SimpleNamespace as NS
import unittest
from unittest.mock import Mock, patch

from astrbot.core.agent.message import Message, TextPart
from astrbot.core.agent.tool import FunctionTool, ToolSet
from astrbot.core.message.components import Plain
from astrbot.core.message.message_event_result import MessageChain
from astrbot.core.provider.entities import ProviderRequest

from astrbot_host.core_reply import CORE_REPLY_CONTEXT_EXTRA, inject_core_reply_prompt
from astrbot_host.core_reply_history_guard import canonicalize_request_tools, repair_request_history
from astrbot_host.core_reply_image_prompt import inject_core_image_prompt
from astrbot_host.core_reply_media_prompt import core_media_request_diagnostics, finalize_core_reply_media_prompt
from astrbot_host.core_reply_telemetry import _request_signature, _signature
from astrbot_host.core_reply_tools import inject_core_turn_notes
from astrbot_host.core_reply_voice import capture_core_voice_message, voice_turn_note
from astrbot_host.fish_audio import DRAMA_DIRECTION
from astrbot_host.functional_commands import inject_functional_command_instruction
from companion_v2.conversation.media.output_settings import DEFAULTS as IMAGE_DEFAULTS
from companion_v2.conversation.voice_reply import VoiceReplyPolicy
from companion_v2.execution.models import TaskError
from companion_v2.foundation.refs import ScopeKind
from companion_v2.references.prompts import DAILY_OUTFIT_REFERENCE_INSTRUCTION, TEXT_WARDROBE_INSTRUCTION
from tests.test_core_reply_voice import FakeEvent


class _DummyTool(FunctionTool):
    def __init__(self, name: str):
        super().__init__(
            name=name,
            description=f"tool {name}",
            parameters={"type": "object", "properties": {}, "additionalProperties": False},
        )

    async def call(self, context, **kwargs):
        return "{}"


class VoicePrefixStabilityTests(unittest.TestCase):
    def _run_voice_turn(self, configured_policy, active_policy, *,
                        configured_direction=DRAMA_DIRECTION, active_direction="",
                        configured_singsing=True, active_singsing=False,
                        primary_mention=False, native_tools=("send_message_to_user",)):
        event = FakeEvent()
        prepared = {
            "event_ref": "voice-kv-turn",
            "context": NS(scope=NS(kind=ScopeKind.PRIVATE)),
            "configured_voice_reply_policy": configured_policy,
            "voice_reply_policy": active_policy,
            "configured_voice_provider_instruction": configured_direction,
            "voice_provider_instruction": active_direction,
            "configured_voice_singsing_enabled": configured_singsing,
            "voice_singsing_enabled": active_singsing,
            "voice_primary_mention": primary_mention,
        }
        event.set_extra(CORE_REPLY_CONTEXT_EXTRA, {
            "prepared": prepared,
            "_native_tool_names": native_tools,
            "_reaction_reply": {"capable": True, "enabled": False},
        })
        req = NS(system_prompt="固定角色人格。", prompt="晚安", extra_user_content_parts=[])
        inject_core_reply_prompt(event, req)
        inject_core_turn_notes(event, req)
        run_context = NS(messages=[
            Message(role="system", content=req.system_prompt),
            Message(role="user", content="晚安"),
        ])
        finalize_core_reply_media_prompt(event, run_context)
        final_system = run_context.messages[0].content
        sig = _signature("test-model", [{"role": "system", "content": final_system}], None)
        notes = "\n".join(getattr(part, "text", "") for part in req.extra_user_content_parts)
        diag = core_media_request_diagnostics(event, run_context)
        return final_system, sig["system_hash"], notes, diag

    def test_voice_sys_hash_stays_byte_identical_across_cooldown_mention_lang_and_singsing_turns(self):
        configured = VoiceReplyPolicy(
            trigger_mode="adaptive", generation_mode="model_tag", language="ja",
            foreign_text_mode="translation", primary_mention_prompt="语气更温柔亲近。",
        )
        mention_active = replace(
            configured, trigger_mode="adaptive", cooldown_seconds=0,
            extra_prompt="主要用户的已认证账号在本轮原生消息中被提及，且正文命中定向语音词。\n语气更温柔亲近。",
        )
        en_override = replace(configured, language="en")

        cases = (
            ("cooldown_off", None, "", False, False),
            ("normal_on", configured, DRAMA_DIRECTION, True, False),
            ("singsing_off", configured, DRAMA_DIRECTION, False, False),
            ("primary_mention", mention_active, DRAMA_DIRECTION, False, True),
            ("language_override", en_override, DRAMA_DIRECTION, False, False),
        )
        systems, hashes, notes_by_case, diags = {}, {}, {}, {}
        for label, active, active_dir, active_sing, mention in cases:
            sys_text, sys_hash, notes, diag = self._run_voice_turn(
                configured, active, active_direction=active_dir,
                active_singsing=active_sing, primary_mention=mention,
            )
            systems[label] = sys_text
            hashes[label] = sys_hash
            notes_by_case[label] = notes
            diags[label] = diag

        self.assertEqual(len(set(systems.values())), 1)
        self.assertEqual(len(set(hashes.values())), 1)
        # Per-turn voice directives ride in _turn_notes["voice"] (extra_user_content_parts).
        self.assertIn("本轮不使用语音回复", notes_by_case["cooldown_off"])
        self.assertIn("本轮语音可用", notes_by_case["normal_on"])
        self.assertIn('style="sing"', notes_by_case["normal_on"])
        self.assertIn("不使用唱歌样式", notes_by_case["singsing_off"])
        self.assertIn("主要用户的已认证账号", notes_by_case["primary_mention"])
        self.assertIn("语气更温柔亲近。", notes_by_case["primary_mention"])
        self.assertNotIn("主要用户的已认证账号", systems["primary_mention"])
        self.assertIn("英语", notes_by_case["language_override"])
        # Diagnostics keep reporting accurate per-turn voice_mode & prompt presence.
        self.assertEqual(diags["cooldown_off"]["voice_mode"], "disabled")
        self.assertTrue(diags["cooldown_off"]["voice_prompt_present"])
        self.assertEqual(diags["normal_on"]["voice_mode"], "adaptive")
        self.assertTrue(diags["normal_on"]["voice_prompt_present"])

    def test_untriggered_turn_strips_stray_voice_tags_in_send_tool_message(self):
        configured = VoiceReplyPolicy(generation_mode="model_tag", language="zh")
        event = FakeEvent()
        event.set_extra(CORE_REPLY_CONTEXT_EXTRA, {
            "prepared": {
                "event_ref": "untriggered-send-cleanup",
                "configured_voice_reply_policy": configured,
                "voice_reply_policy": None,
            },
        })
        cleaned = capture_core_voice_message(event, MessageChain(chain=[Plain("<pc_tts>晚安啦</pc_tts>")]))
        self.assertEqual(cleaned.get_plain_text(), "晚安啦")
        self.assertNotIn("_voice_authored", event.get_extra(CORE_REPLY_CONTEXT_EXTRA))

    def test_voice_turn_note_is_empty_when_window_has_no_voice_policy(self):
        self.assertEqual(voice_turn_note({"configured_voice_reply_policy": None, "voice_reply_policy": None}), "")


class FunctionalCommandPrefixStabilityTests(unittest.TestCase):
    def test_command_and_receipt_turns_preserve_system_prompt_and_mark_temp(self):
        from companion_v2.foundation.outcome import Outcome

        class _FakeMemoryMgmt:
            def __init__(self, *_args, **_kwargs):
                pass

            @staticmethod
            def confirmation_code(_token):
                return "4F2A1C"

            def preview_clear(self, _ctx):
                return Outcome.success({"counts": {"active": 1, "already_inactive": 0}, "revision_token": "tok"})

        ctx = NS(key="ctx-1", scope=NS(kind=ScopeKind.PRIVATE))
        app = NS(memory=object())
        hashes = []
        for text in ("今天吃什么", "陪伴 状态", "陪伴 清空记忆", "晚安"):
            event = FakeEvent()
            event.text = text
            req = NS(system_prompt="稳定系统提示词", extra_user_content_parts=[])
            with patch("astrbot_host.event_routing.competing_command_handler", return_value=None), \
                    patch("companion_v2.memory.management.MemoryManagement", _FakeMemoryMgmt):
                inject_functional_command_instruction(
                    event, req, channel="private", application=app, context=ctx,
                )
            self.assertEqual(req.system_prompt, "稳定系统提示词")
            sig = _signature("test-model", [{"role": "system", "content": req.system_prompt}], None)
            hashes.append(sig["system_hash"])
            texts = "\n".join(getattr(part, "text", "") for part in req.extra_user_content_parts)
            if text == "陪伴 清空记忆":
                self.assertIn("<companion_v2_native_functional_command>", texts)
                self.assertIn("<companion_v2_native_functional_command_receipt>", texts)
                self.assertTrue(all(getattr(part, "_no_save", False) for part in req.extra_user_content_parts))
            elif text == "陪伴 状态":
                self.assertIn("<companion_v2_native_functional_command>", texts)
                self.assertNotIn("<companion_v2_native_functional_command_receipt>", texts)
            else:
                self.assertEqual(req.extra_user_content_parts, [])
        self.assertEqual(len(set(hashes)), 1)


class CanonicalToolSortTests(unittest.TestCase):
    def test_repair_request_history_canonicalizes_unsorted_tools_by_name(self):
        event_a, event_b = FakeEvent(), FakeEvent()
        for ev in (event_a, event_b):
            ev.set_extra(CORE_REPLY_CONTEXT_EXTRA, {"prepared": {"event_ref": "sort-check"}})
        req_a = NS(
            model="test-model", system_prompt="sys", prompt="hi", contexts=[],
            func_tool=ToolSet(tools=[_DummyTool("zeta"), _DummyTool("alpha"), _DummyTool("mid")]),
        )
        req_b = NS(
            model="test-model", system_prompt="sys", prompt="hi", contexts=[],
            func_tool=ToolSet(tools=[_DummyTool("mid"), _DummyTool("zeta"), _DummyTool("alpha")]),
        )
        repair_request_history(event_a, req_a)
        repair_request_history(event_b, req_b)
        self.assertEqual([t.name for t in req_a.func_tool.tools], ["alpha", "mid", "zeta"])
        self.assertEqual([t.name for t in req_b.func_tool.tools], ["alpha", "mid", "zeta"])
        self.assertEqual(_request_signature(req_a)["tools_hash"], _request_signature(req_b)["tools_hash"])
        # Already-sorted list is a no-op.
        self.assertFalse(canonicalize_request_tools(req_a))


class ImagePromptStaticHoistingTests(unittest.TestCase):
    def _build_session(self, material_result, *, side_effect=None):
        references = Mock()
        if side_effect is not None:
            references.prompt_material.side_effect = side_effect
        else:
            references.prompt_material.return_value = material_result
        prepared = {
            "context": NS(scope=NS(platform="qq-main")),
            "native_input": NS(text="来张自拍", at=datetime(2026, 10, 20, 16, 5, tzinfo=timezone.utc)),
            "perception_context": json.dumps({"current_local_time": {"timezone": "Asia/Shanghai"}}),
        }
        state = {"prepared": prepared}
        application = NS(runtime=object(), tasks=NS(now=Mock()), messages=NS(
            reference_materials=references, timezone_name="Asia/Shanghai"))
        return NS(application=application, context=prepared["context"], prepared=prepared, state=state)

    def test_image_edit_system_prompt_stays_identical_across_reference_and_outfit_changes(self):
        offered = tuple(NS(spec=NS(action=action)) for action in ("image.generate", "image.edit"))
        variants = (
            {"references": [{"id": "face-1", "roles": ["identity"], "usage": {"base_identity": True}}],
             "daily_outfit": {"name": "白衬衫"}, "daily_outfit_photo": {"id": "outfit-1"}},
            {"references": [{"id": "face-1", "roles": ["identity"]}],
             "daily_outfit": {"name": "白衬衫"}},
            {"references": [{"id": "outfit-only", "roles": ["wardrobe"]}]},
            None,
        )
        prompts = []
        for variant in variants:
            session = self._build_session(
                variant,
                side_effect=TaskError("unavailable", "transient") if variant is None else None,
            )
            req = ProviderRequest(prompt="来张自拍", system_prompt="固定角色人格。", extra_user_content_parts=[])
            inject_core_image_prompt(session, req, offered, IMAGE_DEFAULTS)
            prompts.append(req.system_prompt)
            self.assertIn(DAILY_OUTFIT_REFERENCE_INSTRUCTION, req.system_prompt)
            self.assertIn("优先调用 image.edit", req.system_prompt)
        self.assertEqual(len(set(prompts)), 1)

    def test_generate_only_system_prompt_stays_identical_when_wardrobe_appears_or_fails(self):
        offered = (NS(spec=NS(action="image.generate")),)
        prompts = []
        for variant, err in (
            ({"wardrobe": {"tendency": "居家", "items": []}, "daily_outfit": {"name": "卫衣"}}, None),
            ({}, None),
            (None, TaskError("unavailable", "transient")),
        ):
            session = self._build_session(variant, side_effect=err)
            req = ProviderRequest(prompt="画个风景", system_prompt="固定角色人格。", extra_user_content_parts=[])
            inject_core_image_prompt(session, req, offered, IMAGE_DEFAULTS)
            prompts.append(req.system_prompt)
            self.assertIn(TEXT_WARDROBE_INSTRUCTION, req.system_prompt)
        self.assertEqual(len(set(prompts)), 1)


if __name__ == "__main__":
    unittest.main()
