"""Offline behavior checks for the optional pre-backend image planner."""
import asyncio
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, Mock, patch

from tests import test_astrbot_staging_host as _host_import  # noqa: F401
from astrbot_host.native_extensions import image_enrichment as module


class ImageEnrichmentTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.directory = TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.at = datetime.now(timezone.utc)
        self.context = NS(key="role-window-a", scope=NS(), role_binding=NS())
        self.guard = Mock()
        self.provider = NS(text_chat=AsyncMock(return_value=NS(completion_text="柔和灯光，保持半身裁切。")),
                           meta=lambda: NS(id="planner"))
        self.weather = NS(execute=AsyncMock(return_value={"state": "succeeded", "payload": {
            "basis": "external_current_observation", "condition": "晴", "temperature_c": 10,
            "role_location": "家", "observed_at": (self.at - timedelta(minutes=1)).isoformat(),
            "valid_until": (self.at + timedelta(minutes=10)).isoformat()}}))
        self.messages = NS(timezone_name="Asia/Shanghai", role_profile_context=NS(
            capture=Mock(return_value={"fields": {"name": "小夜", "hair": "黑发", "private_secret": "excluded"}})),
            role_state_context=None)
        self.app = NS(messages=self.messages, tasks=NS(now=lambda: self.at,
            check_context_access=Mock(return_value=NS(failure=None, unwrap=lambda: None))), tools=NS(weather=self.weather),
            references=NS(prompt_material=Mock(return_value={"daily_outfit": "羊毛衫", "wardrobe": ["外套"]})))
        self.registry = NS(application=self.app, runtime=NS(data_root=Path(self.directory.name)),
            now=lambda: self.at, context=NS(get_provider_by_id=Mock(return_value=self.provider)),
            persona_guard=AsyncMock(return_value={"prompt": "角色设定"}))
        self.invocation = NS(context=self.context, invocation_id="inv-1", tool_call_id="call-1",
            descriptor=NS(tool=NS(action="image.generate")), deadline_at=self.at + timedelta(minutes=5))
        self.request = {"arguments": {"prompt": "半身穿红衣", "negative_prompt": "bad"},
            "image_prompt": {"positive": "半身穿红衣 style", "negative": "bad style"},
            "nai_prompt": {"positive": "半身穿红衣", "negative": "bad"},
            "image_intent": {"subject_mode": "character"}}
        self.settings = {**module.DEFAULTS, "enrichment_enabled": True, "enrichment_provider_id": "planner"}
        self.settings_patch = patch.object(module, "effective_settings", side_effect=lambda *_: self.settings.copy())
        self.settings_patch.start()
        self.addCleanup(self.settings_patch.stop)
        # Keep receipt behavior real, but avoid persistence tasks in these unit tests.
        self.tracker = Mock()
        self.registry._image_enrichment_usage = NS(token_usage=self.tracker, _model_usage_tasks={object()})

    async def enrich(self, request=None, lease=None, guard=None):
        await module.enrich_image_prompts(self.registry, self.invocation,
            self.request if request is None else request, lease, guard=guard or self.guard)

    def fields(self):
        return json.loads(self.provider.text_chat.call_args.kwargs["prompt"])

    async def test_disabled_never_resolves_provider_but_backend_has_current_scene(self):
        self.settings["enrichment_enabled"] = False
        await self.enrich()
        self.registry.context.get_provider_by_id.assert_not_called()
        self.registry.persona_guard.assert_not_awaited()
        self.assertIn("当前拍摄时段", self.request["image_prompt"]["positive"])
        self.assertIn("temperature_c", self.request["nai_prompt"]["positive"])

    async def test_foreground_original_and_authorized_material_reach_model_and_backend(self):
        original = "请保持半身裁切、红色衣服和两个主体"
        before = deepcopy(self.request["arguments"])
        prepared = {"native_input": NS(text=original), "perception_context": {"health": "never include"}}
        with module.image_enrichment_context(prepared, self.context):
            await self.enrich()
        fields = self.fields()
        self.assertEqual(fields["user_request"], original)
        self.assertEqual(fields["character_text"], "角色设定")
        self.assertEqual(fields["current_outfit"], "羊毛衫")
        self.assertEqual(fields["role_profile"]["hair"], "黑发")
        self.assertNotIn("private_secret", fields["role_profile"])
        self.assertNotIn("health", fields)
        for key in ("image_prompt", "nai_prompt"):
            self.assertIn(original, self.request[key]["positive"])
            self.assertIn("柔和灯光", self.request[key]["positive"])
            self.assertIn(fields["scene_context"], self.request[key]["positive"])
        self.assertEqual(self.request["arguments"], before)
        self.assertEqual(self.request["image_prompt"]["negative"], "bad style")
        self.assertEqual(self.request["nai_prompt"]["negative"], "bad")
        self.tracker.record.assert_called_once()
        self.assertEqual(self.tracker.record.call_args.kwargs["task"], "photo_prompt")

    async def test_background_uses_fresh_weather_and_current_role(self):
        await self.enrich()
        self.weather.execute.assert_awaited_once()
        read = self.weather.execute.call_args.args[0]
        read.validate()
        self.guard.assert_called()
        self.app.tasks.check_context_access.assert_called()
        self.registry.persona_guard.assert_awaited_once_with(self.context.scope, self.context.role_binding)
        self.app.references.prompt_material.assert_called_once()

    async def test_prepared_context_does_not_cross_role_scope_and_resets(self):
        with module.image_enrichment_context({"text": "other role secret"}, NS(key="other")):
            await self.enrich()
        self.assertEqual(self.fields()["user_request"], "半身穿红衣")
        self.assertEqual(module._prepared(self.context), {})

    async def test_scene_only_never_reads_persona_profile_state_or_wardrobe(self):
        self.request["image_intent"]["subject_mode"] = "scene_only"
        await self.enrich()
        self.registry.persona_guard.assert_not_awaited()
        self.messages.role_profile_context.capture.assert_not_called()
        self.app.references.prompt_material.assert_not_called()
        self.assertNotIn("character_text", self.fields())
        self.assertEqual(self.fields()["subject_mode"], "scene_only")

    async def test_edit_preserve_mask_and_existing_artifact_are_untouched(self):
        for action, mode, artifact, roles in (
                ("image.mask_edit", "character", None, ("identity",)),
                ("image.edit", "edit_preserve", None, ("identity",)),
                ("image.edit", "character", "old-artifact", ("identity",)),
                ("image.edit", "character", None, ("edit_source",)),
                ("image.edit", "character", None, ("continuity",)),
                ("image.edit", "character", None, ())):
            with self.subTest(action=action, mode=mode, artifact=artifact, roles=roles):
                self.invocation.descriptor.tool.action = action
                request = deepcopy(self.request)
                request["image_intent"]["subject_mode"] = mode
                if artifact:
                    request["arguments"]["artifact_id"] = artifact
                expected = deepcopy(request)
                await self.enrich(request, NS(selected_roles=lambda: roles, recheck=Mock()))
                self.assertEqual(request, expected)
        self.provider.text_chat.assert_not_awaited()
        self.weather.execute.assert_not_awaited()

    async def test_identity_reference_new_picture_is_allowed_and_rechecked(self):
        self.invocation.descriptor.tool.action = "image.edit"
        lease = NS(selected_roles=lambda: ("identity", "outfit"), recheck=Mock())
        await self.enrich(lease=lease)
        self.provider.text_chat.assert_awaited_once()
        self.assertGreaterEqual(lease.recheck.call_count, 4)

    async def test_provider_error_keeps_original_and_weather_and_is_not_replayed(self):
        self.provider.text_chat.side_effect = RuntimeError("secret error content")
        first = deepcopy(self.request)
        await self.enrich()
        second = deepcopy(first)
        await self.enrich(second)
        self.provider.text_chat.assert_awaited_once()
        self.assertEqual(self.request, second)
        self.assertTrue(second["image_prompt"]["positive"].startswith(first["image_prompt"]["positive"]))
        self.assertIn("temperature_c", second["image_prompt"]["positive"])
        self.assertNotIn("secret error", str(second))

    async def test_timeout_is_bounded_and_failure_cached(self):
        self.settings["enrichment_timeout_seconds"] = 0.02
        blocker = asyncio.Event()
        async def slow(**kwargs):
            await blocker.wait()
        self.provider.text_chat.side_effect = slow
        await asyncio.wait_for(self.enrich(), timeout=0.5)
        await self.enrich(deepcopy(self.request))
        self.provider.text_chat.assert_awaited_once()
        self.assertNotIn("可选画面细节", self.request["image_prompt"]["positive"])
        self.assertIn("当前拍摄时段", self.request["image_prompt"]["positive"])

    async def test_truncation_and_empty_response_preserve_prompt(self):
        for index, response in enumerate((NS(completion_text="cut", finish_reason="length"),
                NS(completion_text="cut", raw_completion={"choices": [{"finish_reason": "max_tokens"}]}),
                NS(completion_text=""), NS(completion_text="无需补充。"))):
            self.invocation.invocation_id = str(index)
            self.provider.text_chat.return_value = response
            request = deepcopy(self.request)
            await self.enrich(request)
            self.assertNotIn("可选画面细节", request["image_prompt"]["positive"])
            self.assertTrue(request["image_prompt"]["positive"].startswith("半身穿红衣 style"))

    async def test_concurrent_and_sequential_replay_make_one_paid_call(self):
        started, finish = asyncio.Event(), asyncio.Event()
        async def completion(**kwargs):
            started.set()
            await finish.wait()
            return NS(completion_text="单次细节")
        self.provider.text_chat.side_effect = completion
        other = deepcopy(self.request)
        first = asyncio.create_task(self.enrich())
        await started.wait()
        second = asyncio.create_task(self.enrich(other))
        finish.set()
        await asyncio.gather(first, second)
        self.assertEqual(other, self.request)
        await self.enrich(other)
        self.assertEqual(other, self.request)
        self.provider.text_chat.assert_awaited_once()
        self.weather.execute.assert_awaited_once()

    async def test_guard_revocation_after_model_propagates_and_does_not_apply_details(self):
        active = True
        def guard():
            if not active:
                raise PermissionError("revoked")
        async def completion(**kwargs):
            nonlocal active
            active = False
            return NS(completion_text="must not apply")
        self.provider.text_chat.side_effect = completion
        before = deepcopy(self.request)
        with self.assertRaises(PermissionError):
            await self.enrich(guard=guard)
        self.assertEqual(self.request, before)

    async def test_cancellation_propagates_and_attempt_is_not_replayed(self):
        self.provider.text_chat.side_effect = asyncio.CancelledError()
        with self.assertRaises(asyncio.CancelledError):
            await self.enrich()
        await self.enrich()
        self.provider.text_chat.assert_awaited_once()
        self.assertEqual(self.tracker.record.call_args.kwargs["error"], "cancelled")

    async def test_tokens_timeout_and_deadline_are_limited(self):
        self.settings.update(enrichment_max_tokens=999999, enrichment_timeout_seconds=999999)
        await self.enrich()
        self.assertEqual(self.provider.text_chat.call_args.kwargs["max_tokens"], 4096)
        self.invocation.invocation_id = "expired"
        self.invocation.deadline_at = datetime.now(timezone.utc) - timedelta(seconds=1)
        await self.enrich()
        self.provider.text_chat.assert_awaited_once()

    async def test_cache_is_bounded_without_evicting_inflight(self):
        self.settings["enrichment_enabled"] = False
        with patch.object(module, "_CACHE_LIMIT", 2):
            for index in range(4):
                self.invocation.invocation_id = str(index)
                await self.enrich(deepcopy(self.request))
            self.assertEqual(len(self.registry._image_enrichment_cache), 2)
            self.assertEqual({key[1] for key in self.registry._image_enrichment_cache}, {"2", "3"})

    async def test_weather_expiring_during_model_discards_details(self):
        async def completion(**kwargs):
            self.at += timedelta(minutes=11)
            return NS(completion_text="过期天气衍生细节")
        self.provider.text_chat.side_effect = completion
        await self.enrich()
        self.provider.text_chat.assert_awaited_once()
        self.assertNotIn("过期天气衍生细节", str(self.request))
        self.assertNotIn("temperature_c", self.request["image_prompt"]["positive"])
        self.assertIn("当前拍摄时段", self.request["image_prompt"]["positive"])

    async def test_expired_weather_is_never_sent_to_model_or_backend(self):
        self.weather.execute.return_value["payload"]["valid_until"] = (self.at - timedelta(seconds=1)).isoformat()
        await self.enrich()
        self.assertNotIn("temperature_c", self.fields()["scene_context"])
        self.assertNotIn("temperature_c", self.request["image_prompt"]["positive"])


if __name__ == "__main__":
    unittest.main()
