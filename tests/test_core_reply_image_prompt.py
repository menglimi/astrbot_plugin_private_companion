"""Natural image instructions and role references reach the native SDK request."""

from datetime import datetime, timezone
import json
from types import SimpleNamespace as NS
import unittest
from unittest.mock import Mock, patch

from tests import astrbot_data_root
try:
    from astrbot.core.agent.message import Message, TextPart, dump_messages_with_checkpoints
except ImportError:
    from astrbot.core.agent.message import Message, TextPart, dump_messages as dump_messages_with_checkpoints
from astrbot.core.provider.entities import ProviderRequest

from astrbot_host.core_reply import CORE_REPLY_CONTEXT_EXTRA
from astrbot_host.core_reply_image_prompt import (core_image_tool_contract, core_image_tools,
                                                  inject_core_image_prompt)
from astrbot_host.core_reply_image_prompt import (append_image_scene_context,
                                                  image_scene_context_requested,
                                                  prepare_image_scene_context,
                                                  scene_weather_constraint,
                                                  should_attach_image_scene_context)
from astrbot_host.core_reply_perception import inject_core_reply_perception_context
from astrbot_host.core_reply_tools import native_tool_name
from astrbot_host.native_extensions.host_events import prepare_native_host_request
from companion_v2.conversation.media.output_settings import DEFAULTS
from companion_v2.execution.models import TaskError
from companion_v2.foundation.outcome import Outcome
from companion_v2.foundation.refs import ScopeKind, SubjectKind


class CoreReplyImagePromptTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.references = Mock()
        self.references.prompt_material.return_value = {
            "references": [{"id": "role-face", "label": "角色脸部", "roles": ["identity"],
                            "usage": {"base_identity": True}}],
            "wardrobe": {"tendency": "居家", "items": []},
            "daily_outfit": {"name": "米色家居服"},
        }
        self.prepared = {
            "context": NS(scope=NS(platform="qq-main")),
            "native_input": NS(text="来张自拍看看", at=datetime(2026, 10, 20, 16, 5, tzinfo=timezone.utc)),
            "perception_context": json.dumps({"current_local_time": {"timezone": "America/Los_Angeles"}}),
        }
        self.state = {"prepared": self.prepared}
        self.application = NS(runtime=object(), tasks=NS(now=Mock()), messages=NS(
            reference_materials=self.references, timezone_name="Asia/Shanghai"))
        self.session = NS(application=self.application, context=self.prepared["context"],
                          prepared=self.prepared, state=self.state)
        self.offered = tuple(NS(spec=NS(action=action)) for action in ("memory.query", "image.generate", "image.edit"))
        self.request = ProviderRequest(prompt="来张自拍看看", system_prompt="当前 AstrBot 人格。",
            extra_user_content_parts=[TextPart(text="其他插件的材料")])
        self.event = NS(get_extra=lambda key, default=None:
            self.state if key == CORE_REPLY_CONTEXT_EXTRA else default)

    def inject(self, offered=None, values=None):
        inject_core_image_prompt(self.session, self.request, offered or self.offered,
                                 values if values is not None else DEFAULTS)

    def payload(self):
        part = next(part for part in self.request.extra_user_content_parts
                    if part.text.startswith("<companion_v2_context>"))
        return json.loads(part.text.removeprefix("<companion_v2_context>\n")
                          .removesuffix("\n</companion_v2_context>"))

    def test_disabled_modes_hide_only_image_tools_in_the_request(self):
        for values in ({**DEFAULTS, "allow_user_requests": False}, {**DEFAULTS, "trigger_mode": "off"}):
            with patch("astrbot_host.core_reply_image_prompt.effective_settings", return_value=values):
                offered, preferences = core_image_tools(self.session, self.offered)
            self.assertEqual([item.spec.action for item in offered], ["memory.query"])
            self.assertIsNone(preferences)
        self.assertEqual(len(self.offered), 3)

    def test_without_image_tools_reads_diagnostic_settings_but_no_references(self):
        with patch("astrbot_host.core_reply_image_prompt.effective_settings", return_value=DEFAULTS) as settings:
            offered, values = core_image_tools(self.session, self.offered[:1])
        self.assertEqual(offered, self.offered[:1])
        self.assertIsNone(values)
        settings.assert_called_once_with(self.application.runtime, self.session.context)
        self.references.prompt_material.assert_not_called()

    def test_nai_prompt_mode_follows_the_selected_plugin_instead_of_companion_preferences(self):
        self.application.native_tool_port = NS(image_extension_api=lambda: NS(
            output_configuration=lambda: {"settings": {
                "enabled": True, "operation_routes": {"generate": ["nai"], "edit": []}},
                "nai": {"available": True, "prompt_format": "nai"}}))
        values = {**DEFAULTS, "prompt_format": "natural", "style": "realistic"}
        with patch("astrbot_host.core_reply_image_prompt.effective_settings", return_value=values), \
                patch("astrbot_host.model_route_material._image_configuration", create=True,
                      return_value=self.application.native_tool_port.image_extension_api().output_configuration()):
            offered, preferences = core_image_tools(self.session, self.offered)
        self.inject(offered=offered, values=preferences)
        self.assertIn("英文 NAI 标签", self.request.system_prompt)
        self.assertIn("不要自行追加写实照片风格", self.request.system_prompt)
        self.assertIn("发型发色、瞳色", self.request.system_prompt)
        self.assertEqual(values["prompt_format"], "natural")

    def test_missing_nai_configuration_reader_preserves_existing_image_tools(self):
        values = {**DEFAULTS, "prompt_format": "natural"}
        with patch("astrbot_host.core_reply_image_prompt.effective_settings", return_value=values), \
                patch("astrbot_host.model_route_material._image_configuration", None, create=True):
            offered, preferences = core_image_tools(self.session, self.offered)
        self.assertEqual(offered, self.offered)
        self.assertEqual(preferences, values)

    def test_group_switch_and_core_only_permission_hide_image_tools_at_request_time(self):
        group_context = NS(scope=NS(kind=ScopeKind.GROUP, platform="qq-main"),
                           actor=NS(subject=NS(kind=SubjectKind.HUMAN, subject_id="standard")))
        session = NS(application=self.application, context=group_context,
                     prepared=self.prepared, state=self.state)

        group_off = {**DEFAULTS, "group_enabled": False}
        with patch("astrbot_host.core_reply_image_prompt.effective_settings", return_value=group_off):
            offered, preferences = core_image_tools(session, self.offered)
        self.assertEqual([item.spec.action for item in offered], ["memory.query"])
        self.assertIsNone(preferences)

        self.application.runtime = Mock()
        self.application.runtime.read_one.return_value = None
        core_only = {**DEFAULTS, "request_permission": "core_only"}
        with patch("astrbot_host.core_reply_image_prompt.effective_settings", return_value=core_only):
            offered, preferences = core_image_tools(session, self.offered)
        self.assertEqual([item.spec.action for item in offered], ["memory.query"])
        self.assertIsNone(preferences)

        self.application.runtime.read_one.return_value = {"tier": "core"}
        with patch("astrbot_host.core_reply_image_prompt.effective_settings", return_value=core_only):
            offered, preferences = core_image_tools(session, self.offered)
        self.assertEqual([item.spec.action for item in offered],
                         ["memory.query", "image.generate", "image.edit"])
        self.assertEqual(preferences, core_only)

    def test_rules_mode_keeps_image_tools_and_only_hints_matching_turns(self):
        values = {**DEFAULTS, "trigger_mode": "rules"}
        self.prepared["native_input"] = NS(text="今天天气不错",
                                           at=self.prepared["native_input"].at)
        with patch("astrbot_host.core_reply_image_prompt.effective_settings", return_value=values):
            offered, preferences = core_image_tools(self.session, self.offered)
        self.assertEqual([item.spec.action for item in offered],
                         ["memory.query", "image.generate", "image.edit"])
        self.assertEqual(preferences, values)
        self.inject(offered=offered, values=preferences)
        self.assertNotIn("已命中图片请求规则", self.request.system_prompt)
        self.assertNotIn("已命中图片请求规则", self.state["_turn_notes"]["image"])
        stable_system = self.request.system_prompt

        self.prepared["native_input"] = NS(text="帮我改一下", at=self.prepared["native_input"].at,
                                           images=(object(),))
        with patch("astrbot_host.core_reply_image_prompt.effective_settings", return_value=values):
            offered, preferences = core_image_tools(self.session, self.offered)
        self.assertEqual([item.spec.action for item in offered],
                         ["memory.query", "image.generate", "image.edit"])
        self.assertEqual(preferences, values)
        self.inject(offered=offered, values=preferences)
        self.assertIn("已命中图片请求规则", self.state["_turn_notes"]["image"])
        # The per-turn hint rides the user message; the cached system prefix
        # must stay byte-identical between an ordinary and an image turn.
        self.assertEqual(self.request.system_prompt, stable_system)

    def test_tool_mode_keeps_image_tools_available_on_non_image_turns(self):
        values = {**DEFAULTS, "trigger_mode": "tool"}
        self.prepared["native_input"] = NS(text="今天天气不错",
                                           at=self.prepared["native_input"].at)
        with patch("astrbot_host.core_reply_image_prompt.effective_settings", return_value=values):
            offered, preferences = core_image_tools(self.session, self.offered)
        self.assertEqual([item.spec.action for item in offered],
                         ["memory.query", "image.generate", "image.edit"])
        self.assertEqual(preferences, values)

    def test_rules_mode_allows_an_explicit_image_functional_command(self):
        values = {**DEFAULTS, "trigger_mode": "rules"}
        self.state["functional_command"] = NS(intent="image_generate")
        self.prepared["native_input"] = NS(text="今天天气不错",
                                           at=self.prepared["native_input"].at)
        with patch("astrbot_host.core_reply_image_prompt.effective_settings", return_value=values), \
                patch("astrbot_host.core_reply_image_prompt.is_rule_image_request",
                      return_value=False) as detector:
            offered, preferences = core_image_tools(self.session, self.offered)
        self.assertEqual([item.spec.action for item in offered],
                         ["memory.query", "image.generate", "image.edit"])
        self.assertEqual(preferences, values)
        detector.assert_not_called()

    def test_rules_mode_keeps_image_tools_for_a_clear_request(self):
        values = {**DEFAULTS, "trigger_mode": "rules"}
        with patch("astrbot_host.core_reply_image_prompt.effective_settings", return_value=values):
            offered, preferences = core_image_tools(self.session, self.offered)
        self.assertEqual([item.spec.action for item in offered],
                         ["memory.query", "image.generate", "image.edit"])
        self.assertEqual(preferences, values)
        self.inject(values=values)
        self.assertIn("已命中图片请求规则", self.state["_turn_notes"]["image"])
        self.assertNotIn("已命中图片请求规则", self.request.system_prompt)

    def test_unavailable_image_preferences_preserve_other_tools(self):
        with patch("astrbot_host.core_reply_image_prompt.effective_settings", side_effect=TaskError("unavailable", "settings unavailable")):
            offered, values = core_image_tools(self.session, self.offered)
        self.assertEqual([item.spec.action for item in offered], ["memory.query"])
        self.assertIsNone(values)

    def test_native_tool_names_and_actual_delivery_step_are_explained(self):
        self.inject(values={**DEFAULTS, "prompt_format": "natural", "image_delivery_mode": "model_review"})
        prompt = self.request.system_prompt
        self.assertIn(native_tool_name("image.generate"), prompt)
        self.assertIn(native_tool_name("image.edit"), prompt)
        self.assertNotIn(native_tool_name("image.mask_edit"), prompt)
        self.assertIn("来张自拍看看", prompt)
        self.assertIn("连贯的自然语言", prompt)
        self.assertIn("send_message_to_user", prompt)
        self.assertIn("messages 仅含图片项", prompt)
        self.assertIn("session 留空", prompt)
        self.assertIn('reference_indices=[]', prompt)
        self.assertIn("host_image_limit", prompt)
        self.assertIn("不是服务商日额度错误", prompt)
        self.assertNotIn("role-face", prompt)

    def test_identity_reference_guidance_prefers_edit_and_avoids_fixed_appearance_repetition(self):
        self.inject()
        prompt = self.request.system_prompt
        self.assertIn("优先调用 image.edit", prompt)
        self.assertIn("不要用 reference_indices=[] 把本轮附图排除", prompt)
        self.assertIn("再按顺序追加 reference_ids 的 identity", prompt)
        self.assertIn("不要重复发色、眼睛、脸型、发饰", prompt)

    def test_turn_attachment_hint_keeps_reference_indices_and_identity_together(self):
        from companion_v2.adapters.astrbot.native import NativeImageLocator
        self.session.image_locators = (NativeImageLocator(0, "https://multimedia.nt.qq.com.cn/image"),)
        self.prepared["native_input"] = NS(text="我要看这个，你的版本",
                                           at=self.prepared["native_input"].at)
        self.inject()
        note = self.state["_turn_notes"]["image"]
        self.assertIn("本轮用户随消息附了 1 张图", note)
        self.assertIn("reference_indices 选中对应序号", note)
        self.assertIn("不要用 reference_indices=[] 把本轮附图排除", note)
        self.assertIn("必须实际上传该图并赋予 pose", note)
        self.assertIn("图一姿势、图二身份", note)
        # The per-turn attachment count must not enter the cached system prefix.
        self.assertNotIn("本轮用户随消息附了 1 张图", self.request.system_prompt)

    def test_without_identity_reference_does_not_add_identity_route_guidance(self):
        self.references.prompt_material.return_value = {
            "references": [{"id": "outfit", "roles": ["wardrobe"]}],
            "wardrobe": {"tendency": "居家", "items": []},
        }
        self.inject()
        self.assertNotIn("当前参考材料有可用的 identity 身份参考", self.request.system_prompt)

    def test_tool_prompt_schema_requires_actual_pose_image_and_ordered_roles(self):
        _description, parameters = core_image_tool_contract("image.edit", "", {
            "properties": {"prompt": {"description": "画面要求"}}}, reference_limit=2)
        description = parameters["properties"]["prompt"]["description"]
        self.assertIn("图一、图二", description)
        self.assertIn("实际选择该图并赋予 pose", description)
        self.assertIn("不能只转述姿势后省略图片", description)

    def test_active_reference_limit_is_explained_in_prompt_and_request_tool_schema(self):
        settings = {
            "enabled": True,
            "operation_routes": {"edit": ["online:primary"]},
            "endpoints": [{"id": "primary", "enabled": True,
                "base_url": "https://image.example", "platform": "openai",
                "max_reference_images": 1}],
        }
        api = NS(output_configuration=lambda: {"settings": settings})
        self.application.native_tool_port = NS(image_extension_api=lambda: api)

        self.inject()

        self.assertIn("最多接收 1 张参考图", self.request.system_prompt)
        self.assertIn("只有一张额度时：用户指向本轮附图时", self.request.system_prompt)
        self.assertIn("把角色固定外貌写进 prompt", self.request.system_prompt)
        description, parameters = core_image_tool_contract("image.edit", "", {
            "properties": {"reference_ids": {"description": "已保存参考素材 ID"}},
        }, reference_limit=1)
        self.assertIn("最多接收 1 张参考图", description)
        self.assertIn("优先用户指向的附图", parameters["properties"]["reference_ids"]["description"])

    def test_reference_guidance_omits_artifact_id(self):
        self.inject()
        self.assertIn("省略 artifact_id", self.request.system_prompt)
        _description, parameters = core_image_tool_contract("image.edit", "", {
            "properties": {"artifact_id": {"type": "string"}},
        })
        self.assertIn("不要传空字符串", parameters["properties"]["artifact_id"]["description"])

    async def test_reference_changes_only_update_temporary_user_context(self):
        self.inject()
        first_system = self.request.system_prompt
        self.references.prompt_material.assert_called_once_with(self.session.context, local_date="2026-10-20")
        prepare_native_host_request(NS(), self.event, self.request)
        await inject_core_reply_perception_context(self.event, self.request)
        self.assertEqual(self.payload()["image_reference_material"]["daily_outfit"]["name"], "米色家居服")
        self.references.prompt_material.return_value = {
            "references": [{"id": "new-face", "roles": ["identity"]}],
            "wardrobe": None, "daily_outfit": {"name": "蓝色衬衫"},
        }
        self.inject()
        await inject_core_reply_perception_context(self.event, self.request)
        self.assertEqual(self.request.system_prompt, first_system)
        self.assertEqual(self.payload()["image_reference_material"]["daily_outfit"]["name"], "蓝色衬衫")
        self.assertNotIn("new-face", self.request.system_prompt)
        self.assertEqual(len(self.request.extra_user_content_parts), 2)
        self.assertEqual(self.request.extra_user_content_parts[0].text, "其他插件的材料")
        self.assertTrue(self.state["_perception_material_injected"])
        content = [TextPart(text="来张自拍看看"), *self.request.extra_user_content_parts]
        saved = dump_messages_with_checkpoints([Message(role="user", content=content)])
        self.assertNotIn("new-face", json.dumps(saved, ensure_ascii=False))
        self.assertIn("来张自拍看看", json.dumps(saved, ensure_ascii=False))

    def test_generate_only_provider_does_not_offer_unavailable_edit_or_reference_tools(self):
        self.inject(offered=self.offered[:2])
        self.assertIn(native_tool_name("image.generate"), self.request.system_prompt)
        self.assertNotIn(native_tool_name("image.edit"), self.request.system_prompt)
        self.assertNotIn("reference_ids", self.request.system_prompt)
        # Generate-only routes still receive text wardrobe/daily outfit without image reference IDs.
        self.references.prompt_material.assert_called_once_with(self.session.context, local_date="2026-10-20")
        material = self.state["_image_reference_material"]
        self.assertEqual(material["references"], ())
        self.assertEqual(material["wardrobe"]["tendency"], "居家")
        self.assertEqual(material["daily_outfit"]["name"], "米色家居服")

    def test_optional_reference_failure_keeps_natural_image_generation(self):
        self.references.prompt_material.side_effect = TaskError("unavailable", "reference unavailable")
        self.inject()
        self.assertIn(native_tool_name("image.generate"), self.request.system_prompt)
        self.assertNotIn("_image_reference_material", self.state)

    async def test_scene_guidance_uses_one_verified_weather_snapshot_and_user_overrides(self):
        at = datetime(2026, 10, 20, 16, 5, 12, 456789, tzinfo=timezone.utc)
        weather = {"basis": "external_current_observation", "role_location": "杭州",
                   "condition": "小雨", "temperature_c": 10,
                   "observed_at": "2026-10-20T16:00:00Z",
                   "valid_until": "2026-10-20T17:05:00Z"}
        async def read_weather(*_args, **_kwargs):
            return {"state": "succeeded", "payload": weather}
        tasks = NS(now=Mock(return_value=at), check_context_access=Mock(return_value=Outcome.success(True)))
        application = NS(tasks=tasks, messages=NS(timezone_name="Asia/Shanghai"),
                         perception_settings=None, tools=NS(weather=NS(execute=read_weather)))
        state = {}
        session = NS(application=application, context=self.session.context, state=state,
                     assert_current=lambda: None)
        guidance = await prepare_image_scene_context(session)
        self.assertIn("当前拍摄时段", guidance)
        self.assertIn("2026-10-21T00:05:12+08:00", guidance)
        self.assertNotIn("456789", guidance)
        self.assertIn("小雨", guidance)
        self.assertIn("temperature_c", guidance)
        self.assertIn("约10°C", guidance)
        self.assertIn("不要因室外低温强制穿厚外套", guidance)
        self.assertIn("指定服装优先于温度建议", guidance)
        self.assertIs(state["_image_scene_weather"], weather)

        # Diffusion prompt must never receive Chinese meta-instructions or raw weather JSON.
        arguments = {"prompt": "在窗边看书"}
        append_image_scene_context(session, "image.generate", arguments)
        self.assertIn("在窗边看书", arguments["prompt"])
        self.assertIn("nighttime, ambient evening lighting", arguments["prompt"])
        self.assertIn("soft rainy atmosphere", arguments["prompt"])
        for forbidden in ("当前拍摄时段", "不得为了表现时间", "用户指定拍摄时间优先", "不要为展示天气", "observed_at", "valid_until", "{"):
            self.assertNotIn(forbidden, arguments["prompt"])

        # Explicit user time cue stays respected without conflicting lighting.
        explicit_args = {"prompt": "白天海滩自拍，明确穿短袖"}
        append_image_scene_context(session, "image.generate", explicit_args)
        self.assertNotIn("nighttime", explicit_args["prompt"])
        self.assertIn("明确穿短袖", explicit_args["prompt"])

        # Once the chat LLM already received the full Chinese guidance in its turn note,
        # append_image_scene_context leaves the model-authored visual prompt untouched.
        self.state["_image_scene_context"] = guidance
        self.state["_image_scene_clock"] = state["_image_scene_clock"]
        self.state["_image_scene_weather"] = weather
        self.inject()
        self.assertIn("当前拍摄时段", self.state["_turn_notes"]["image"])
        self.assertTrue(self.state["_image_scene_turn_note_delivered"])
        authored_args = {"prompt": "cozy desk portrait"}
        append_image_scene_context(self.session, "image.generate", authored_args)
        self.assertEqual(authored_args["prompt"], "cozy desk portrait")

    def test_scene_context_prefetch_requires_a_clear_permitted_image_request(self):
        with patch("astrbot_host.core_reply_image_prompt.effective_settings", return_value=DEFAULTS):
            with patch("astrbot_host.core_reply_image_prompt.image_request_denial", return_value=None):
                self.assertTrue(image_scene_context_requested(self.session))
                self.prepared["native_input"].text = "晚上好"
                self.assertFalse(image_scene_context_requested(self.session))
                self.prepared["native_input"].text = "给我画一张穿搭照"
                with patch("astrbot_host.core_reply_image_prompt.image_request_denial",
                           return_value=("image_requests_disabled", "disabled")):
                    self.assertFalse(image_scene_context_requested(self.session))

    async def test_scene_guidance_survives_weather_failure(self):
        at = datetime(2026, 10, 20, 16, 5, tzinfo=timezone.utc)
        async def unavailable(*_args, **_kwargs):
            raise RuntimeError("offline")
        application = NS(tasks=NS(now=Mock(return_value=at)), messages=NS(timezone_name="Asia/Shanghai"),
                         perception_settings=None, tools=NS(weather=NS(execute=unavailable)))
        session = NS(application=application, context=self.session.context, state={}, assert_current=lambda: None)
        guidance = await prepare_image_scene_context(session)
        self.assertIn("当前拍摄时段", guidance)
        self.assertNotIn("当前角色地点天气", guidance)
        arguments = {"prompt": "书桌前的自拍"}
        append_image_scene_context(session, "image.generate", arguments)
        self.assertIn("nighttime, ambient evening lighting", arguments["prompt"])
        self.assertNotIn("当前拍摄时段", arguments["prompt"])

    async def test_actual_artifact_edit_and_mask_edit_skip_scene_preparation_and_hints(self):
        self.assertFalse(should_attach_image_scene_context("image.mask_edit", {"prompt": "局部微调"}))
        self.assertFalse(should_attach_image_scene_context("image.edit", {"prompt": "保留原图", "artifact_id": "imgart_existing"}))
        self.assertTrue(should_attach_image_scene_context("image.edit", {"prompt": "角色自拍"}))
        self.assertTrue(should_attach_image_scene_context("image.generate", {"prompt": "角色自拍"}))

        self.session.state["_image_scene_clock"] = {"period": "夜间", "night": True}
        arguments = {"prompt": "保留原图仅微调", "artifact_id": "imgart_existing"}
        append_image_scene_context(self.session, "image.edit", arguments)
        self.assertEqual(arguments["prompt"], "保留原图仅微调")
        mask_args = {"prompt": "只修背景"}
        append_image_scene_context(self.session, "image.mask_edit", mask_args)
        self.assertEqual(mask_args["prompt"], "只修背景")

    def test_scene_weather_constraint_accepts_z_suffix_and_rejects_naive_timestamps(self):
        at = datetime(2026, 10, 20, 16, 5, tzinfo=timezone.utc)
        valid = {
            "basis": "external_current_observation",
            "role_location": "Tokyo",
            "condition": "clear",
            "observed_at": "2026-10-20T16:00:00Z",
            "valid_until": "2026-10-20T17:00:00Z",
        }
        self.assertIn("Tokyo", scene_weather_constraint(valid, at))
        naive = {**valid, "observed_at": "2026-10-20T16:00:00"}
        self.assertEqual(scene_weather_constraint(naive, at), "")

    async def test_disabling_images_removes_only_owned_instruction_and_reference_suffix(self):
        self.inject()
        await inject_core_reply_perception_context(self.event, self.request)
        inject_core_image_prompt(self.session, self.request, self.offered[:1], None)
        await inject_core_reply_perception_context(self.event, self.request)
        self.assertEqual(self.request.system_prompt, "当前 AstrBot 人格。")
        self.assertNotIn("image_reference_material", self.payload())
        self.assertEqual(self.request.extra_user_content_parts[0].text, "其他插件的材料")

    def test_reference_driven_cosplay_edit_never_appends_room_brief_or_conflicting_lighting(self):
        # Reference-driven image.edit (user attachment indices / pose / style / edit_source / edit_preserve)
        # must skip ambient scene context completely.
        self.assertFalse(should_attach_image_scene_context(
            "image.edit",
            {"prompt": "1girl, knight armor, castle", "reference_indices": [0], "reference_roles": ["pose", "identity"]},
        ))
        self.assertFalse(should_attach_image_scene_context(
            "image.edit",
            {"prompt": "1girl, cosplay outfit", "reference_roles": ["style", "identity"]},
        ))
        self.assertFalse(should_attach_image_scene_context(
            "image.edit",
            {"prompt": "keep background", "subject_mode": "edit_preserve"},
        ))
        # Saved identity + daily outfit selfie (no inbound reference_indices, no pose/edit roles) still attaches.
        self.assertTrue(should_attach_image_scene_context(
            "image.edit",
            {"prompt": "角色自拍", "reference_indices": [], "reference_ids": ["base", "outfit"],
             "reference_roles": ["identity", "outfit"]},
        ))

        self.session.state["_image_scene_clock"] = {"period": "傍晚", "night": False}
        self.session.state["_image_scene_weather"] = {"condition": "多云"}
        self.session.state["_image_scene_extension_visual_brief"] = (
            "公寓客厅 / 暖桌角，有亚麻沙发、暖木矮桌、橄榄盆栽、编织地毯，未开灯·月光静谧，多云"
        )

        # Case 1: Cosplay pose transfer with user reference image
        cosplay_args = {
            "prompt": "1girl, black suit, heavy pouring rain, raindrops, dramatic stormy blue-grey cloudy sky, dramatic backlighting, outdoor",
            "reference_indices": [0],
            "reference_roles": ["pose", "identity"],
        }
        append_image_scene_context(self.session, "image.edit", cosplay_args)
        self.assertNotIn("公寓客厅", cosplay_args["prompt"])
        self.assertNotIn("亚麻沙发", cosplay_args["prompt"])
        self.assertNotIn("golden hour", cosplay_args["prompt"])
        self.assertNotIn("月光", cosplay_args["prompt"])

        # Case 2: Prompt-only implicit attachment edit when session carries inbound image locators
        from companion_v2.adapters.astrbot.native import NativeImageLocator
        self.session.image_locators = (NativeImageLocator(0, "https://example.invalid/ref.jpg"),)
        implicit_edit_args = {"prompt": "1girl, stone castle battlement, outdoor"}
        append_image_scene_context(self.session, "image.edit", implicit_edit_args)
        self.assertEqual(implicit_edit_args["prompt"], "1girl, stone castle battlement, outdoor")
        self.session.image_locators = ()

        # Case 3: Even image.generate never splices raw room/apartment ext_brief onto backend prompt,
        # and skips conflicting golden-hour/overcast cues when an explicit outdoor/studio/lighting scene is set.
        outdoor_gen = {
            "prompt": "1girl, stone castle battlement, stone tower, dramatic cloudy sky, outdoor",
        }
        append_image_scene_context(self.session, "image.generate", outdoor_gen)
        self.assertEqual(
            outdoor_gen["prompt"],
            "1girl, stone castle battlement, stone tower, dramatic cloudy sky, outdoor",
        )

        studio_gen = {"prompt": "1girl, standing portrait, simple white background"}
        append_image_scene_context(self.session, "image.generate", studio_gen)
        self.assertEqual(studio_gen["prompt"], "1girl, standing portrait, simple white background")

        # Ordinary selfie prompt without explicit scene/lighting still receives clean time/weather cues
        # while keeping raw Chinese apartment ext_brief out of the backend diffusion prompt.
        selfie_gen = {"prompt": "书桌前的自拍"}
        append_image_scene_context(self.session, "image.generate", selfie_gen)
        self.assertIn("late afternoon, golden hour lighting", selfie_gen["prompt"])
        self.assertNotIn("公寓客厅", selfie_gen["prompt"])
        self.assertNotIn("亚麻沙发", selfie_gen["prompt"])

    async def test_prepare_image_scene_context_avoids_contradictory_lighting_in_visual_hint(self):
        at = datetime(2026, 10, 20, 10, 0, 0, tzinfo=timezone.utc)  # 18:00 Asia/Shanghai -> 傍晚 (golden hour)
        ext_bus = NS(
            context_providers=NS(
                has_providers=lambda: True,
                collect_visual_brief=lambda *_a, **_kw: _async_val("公寓客厅，未开灯·月光静谧，多云"),
            )
        )
        application = NS(
            tasks=NS(now=Mock(return_value=at)),
            messages=NS(timezone_name="Asia/Shanghai"),
            perception_settings=None,
            tools=NS(weather=None),
            _companion_extension_bus=ext_bus,
        )
        state = {}
        session = NS(
            application=application,
            context=NS(scope=NS(kind=ScopeKind.PRIVATE, platform="qq"), role_binding=NS(role=NS(subject_id="role-1"))),
            native_context=None,
            state=state,
            assert_current=lambda: None,
        )
        with patch("astrbot_host.extension_bus.extension_bus_for", return_value=ext_bus):
            guidance = await prepare_image_scene_context(session)
        self.assertIn("公寓客厅，未开灯·月光静谧", guidance)
        self.assertIn("不要套用", guidance)
        # Visual hint must not combine golden hour lighting with moonlight room brief.
        self.assertNotIn("golden hour", state["_image_scene_visual_hint"])
        self.assertIn("公寓客厅，未开灯·月光静谧", state["_image_scene_visual_hint"])


async def _async_val(value):
    return value


if __name__ == "__main__":
    unittest.main()
