"""Tests for selective follow-parent model defaults, capability-filtered global fallback cascade,
and live runtime AstrBot default provider cascade without restart."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, patch

from astrbot_host.account_session_api import AccountSessionWebAPI
from astrbot_host.controller import AstrBotStagingController
from astrbot_host.model_api import read_global_model_defaults
from astrbot_host.model_settings import conversation_provider_resolver, live_global_auto_provider
from astrbot_host.setup_api import SetupWebAPI
from companion_v2.adapters.astrbot.provider_catalog import apply_global_fallback_profiles
from companion_v2.adapters.astrbot.staging import NativeAdapterTypes
from companion_v2.configuration.models import ConfigLayer, ConfigTarget
from companion_v2.configuration.registry import FieldRegistry
from companion_v2.configuration.service import ConfigurationService
from companion_v2.execution.models import Lane, Outcome, ProviderBinding
from companion_v2.foundation.refs import ScopeKind
from companion_v2.model_gateway.models import Amount, LocalProvider, ModelTaskProfile, ProviderResponse
from companion_v2.model_gateway.routing import ModelRouter, configuration_fields
from companion_v2.model_gateway.service import LocalModelGateway
from tests.native_adapter_support import FakeEvent, FakeProvider, FakeReverseApi
from tests.test_astrbot_staging_host import WebContext, host_config
from tests.test_management_access import NOW
from tests.test_model_gateway import ModelFixture


def _make_fake_provider(provider_id: str, name: str = "", *, modalities=None):
    prov = FakeProvider()
    prov.meta = lambda: NS(id=provider_id, name=name or provider_id)
    prov.provider_config = {"id": provider_id, "type": "openai_chat_completion", "model": "fixture"}
    if modalities is not None:
        prov.provider_config["modalities"] = list(modalities)
    return prov


class AccountSessionFollowParentTests(unittest.IsolatedAsyncioTestCase):
    def _make_api(self, *, configured_primary="p1", configured_fallback="p2", active_provider_id="p1",
                  providers=None):
        providers = providers if providers is not None else [
            _make_fake_provider("p1", "Primary One"),
            _make_fake_provider("p2", "Backup Two"),
            _make_fake_provider("p3", "Third Three"),
        ]
        by_id = {p.provider_config["id"]: p for p in providers}
        active_box = [by_id.get(active_provider_id)]
        native_types = NativeAdapterTypes("4.27.2", FakeEvent, FakeProvider, NS, NS, FakeReverseApi)
        context = NS(
            get_all_providers=lambda: list(providers),
            get_provider_by_id=lambda pid: by_id.get(pid),
            get_using_provider=lambda _umo=None: active_box[0],
        )
        config = {
            "model": {
                "provider_id": configured_primary,
                "fallback_provider_id": configured_fallback,
                "additional_providers": [{"provider_id": "p2"}],
            },
            "multi_host": {"enabled": False, "accounts": [], "personas": [], "targets": [], "group_targets": []},
        }
        refreshed = []

        def save_config(candidate):
            config.clear()
            config.update(candidate)

        async def init_profile():
            return Outcome.success({"ok": True})

        controller = NS(
            context=context,
            config=config,
            native_types=native_types,
            settings=None,
            settings_error=None,
            save_plugin_config=save_config,
            refresh_settings=lambda: refreshed.append(True),
            initialize_profile=init_profile,
            status=lambda: {"state": "idle", "accepting": False},
        )
        return AccountSessionWebAPI(controller), config, active_box, refreshed

    async def _post(self, api, body, *, username="admin"):
        raw = json.dumps(body, ensure_ascii=False).encode("utf-8")
        req = NS(username=username, query={}, body=AsyncMock(return_value=raw))
        with patch("astrbot_host.account_session_api.request", req):
            return await api.save_model_provider()

    async def test_account_api_allows_empty_provider_to_follow_parent_and_keeps_distinct_fallback(self):
        api, config, _active, refreshed = self._make_api(
            configured_primary="p1", configured_fallback="p2", active_provider_id="p1"
        )
        res = await self._post(api, {"provider_id": "", "fallback_provider_id": "p3"})
        self.assertEqual(res["status"], "ok", res)
        self.assertEqual(config["model"]["provider_id"], "")
        self.assertEqual(config["model"]["fallback_provider_id"], "p3")
        self.assertEqual(res["data"]["provider_id"], "")
        self.assertEqual(res["data"]["fallback_provider_id"], "p3")
        self.assertEqual(res["data"]["model"]["configured_provider_id"], "")
        self.assertEqual(res["data"]["model"]["provider_source"], "auto")
        self.assertEqual(res["data"]["model"]["provider_id"], "p1")
        self.assertTrue(refreshed)

    async def test_account_api_dedups_fallback_against_effective_auto_provider_when_primary_empty(self):
        api, config, _active, _refreshed = self._make_api(
            configured_primary="p2", configured_fallback="p1", active_provider_id="p1"
        )
        # Explicit fallback equals live AstrBot auto provider "p1" -> auto-deduped to ""
        res = await self._post(api, {"provider_id": "", "fallback_provider_id": "p1"})
        self.assertEqual(res["status"], "ok", res)
        self.assertEqual(config["model"]["provider_id"], "")
        self.assertEqual(config["model"]["fallback_provider_id"], "")
        self.assertEqual(res["data"]["fallback_provider_id"], "")

        # Existing saved fallback equals live AstrBot auto provider when fallback not in payload -> cleared
        config["model"]["provider_id"] = "p2"
        config["model"]["fallback_provider_id"] = "p1"
        res2 = await self._post(api, {"provider_id": ""})
        self.assertEqual(res2["status"], "ok", res2)
        self.assertEqual(config["model"]["provider_id"], "")
        self.assertEqual(config["model"]["fallback_provider_id"], "")

    async def test_account_api_still_rejects_explicit_duplicate_and_overlong_id(self):
        api, _config, _active, _refreshed = self._make_api()
        dup = await self._post(api, {"provider_id": "p1", "fallback_provider_id": "p1"})
        self.assertEqual(dup["status"], "error")
        self.assertEqual(dup["data"]["code"], "model_fallback_duplicate")

        long_id = await self._post(api, {"provider_id": "x" * 513})
        self.assertEqual(long_id["status"], "error")
        self.assertEqual(long_id["data"]["code"], "account_model_provider_invalid")


class SetupApiFollowParentTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.temporary = TemporaryDirectory(prefix="companion-v2-setup-follow-")
        self.root = Path(self.temporary.name)
        self.native = WebContext()
        self.backup = _make_fake_provider("backup-model", "Backup Model")
        self.native.provider.meta = lambda: NS(id="native-model", name="Fixture model")
        self.native.provider.provider_config = {"id": "native-model"}
        self.providers = {"native-model": self.native.provider, "backup-model": self.backup}
        self.native.get_all_providers = lambda: list(self.providers.values())
        self.native.get_provider_by_id = lambda pid: self.providers.get(pid)
        self.native.get_using_provider = lambda _umo=None: self.providers.get("native-model")
        self.types = NativeAdapterTypes("4.27.2", FakeEvent, FakeProvider, NS, NS, FakeReverseApi)
        self.config = host_config(staging={"profile_id": "setup-follow", "delivery_mode": "onebot_private"})
        self.controller = AstrBotStagingController(
            self.native, self.config, self.root, native_types=self.types, now=lambda: NOW
        )

        def save(candidate):
            self.config.clear()
            self.config.update(candidate)
            self.controller.refresh_settings()

        self.controller.save_plugin_config = save
        self.api = SetupWebAPI(self.controller)

    async def asyncTearDown(self):
        await self.controller.terminate()
        self.temporary.cleanup()

    async def _call(self, method_name, body=None, *, username="administrator"):
        payload = json.dumps(body if body is not None else {}, ensure_ascii=False).encode("utf-8")
        req = NS(username=username, query={}, body=AsyncMock(return_value=payload))
        with patch("astrbot_host.setup_api.request", req):
            return await getattr(self.api, method_name)()

    async def test_setup_api_accepts_empty_provider_when_astrbot_has_default_and_exposes_configured_id(self):
        with patch.object(self.api, "_binding", return_value={"bound": True, "pending": False}):
            with patch.object(self.controller, "initialize_profile", AsyncMock(return_value=Outcome.success({"ok": True}))):
                res = await self._call("model", {"provider_id": "", "fallback_provider_id": "backup-model"})
        self.assertEqual(res["status"], "ok", res)
        self.assertEqual(self.config["model"]["provider_id"], "")
        self.assertEqual(self.config["model"]["fallback_provider_id"], "backup-model")
        self.assertEqual(res["data"]["provider_id"], "")
        self.assertEqual(res["data"]["status"]["model"]["configured_provider_id"], "")
        self.assertEqual(res["data"]["status"]["model"]["provider_id"], "native-model")
        self.assertEqual(res["data"]["status"]["model"]["provider_source"], "auto")

    async def test_setup_api_dedups_fallback_against_auto_provider_and_rejects_empty_when_no_provider(self):
        with patch.object(self.api, "_binding", return_value={"bound": True, "pending": False}):
            with patch.object(self.controller, "initialize_profile", AsyncMock(return_value=Outcome.success({"ok": True}))):
                res = await self._call("model", {"provider_id": "", "fallback_provider_id": "native-model"})
        self.assertEqual(res["status"], "ok", res)
        self.assertEqual(self.config["model"]["provider_id"], "")
        self.assertEqual(self.config["model"]["fallback_provider_id"], "")

        # When AstrBot has no loaded text providers, saving "" is refused cleanly
        self.native.get_all_providers = lambda: []
        self.native.get_using_provider = lambda _umo=None: None
        with patch.object(self.api, "_binding", return_value={"bound": True, "pending": False}):
            denied = await self._call("model", {"provider_id": ""})
        self.assertEqual(denied["status"], "error")
        self.assertEqual(denied["data"]["code"], "host_provider_unavailable")

    async def test_setup_probe_model_still_requires_non_empty_provider_id(self):
        res = await self._call("probe_model", {"provider_id": ""})
        self.assertEqual(res["status"], "error")
        self.assertEqual(res["data"]["code"], "setup_model_invalid")


class GlobalFallbackCascadeTests(ModelFixture, unittest.IsolatedAsyncioTestCase):
    def _local(self, provider_id: str, capabilities=("text",), *, supports_video_relay=False):
        async def generate(_envelope):
            return ProviderResponse("generated", draft=None)

        return LocalProvider(
            binding=ProviderBinding("model.text", provider_id, "1.0", "fp-" + provider_id),
            capabilities=tuple(capabilities),
            maximum_output_tokens=8192,
            reserve=lambda _env: Amount(10, 0),
            generate=generate,
            supports_video_relay=supports_video_relay,
        )

    def test_capability_filtered_global_fallback_cascades_to_background_tasks_without_breaking_vision_or_video(self):
        text_only_fb = self._local("fb-text", ("text",))
        vision_primary = self._local("vision-main", ("text", "image"))
        video_primary = self._local("video-main", ("text", "video"))
        local_providers = (
            ("primary", self._local("primary", ("text",))),
            ("fb-text", text_only_fb),
            ("vision-main", vision_primary),
            ("video-main", video_primary),
        )
        profiles = (
            ModelTaskProfile("conversation.reply", Lane.FOREGROUND, "primary", "p", default_fallback="fb-text"),
            ModelTaskProfile("memory.reflect", Lane.BACKGROUND, "primary", "p"),
            ModelTaskProfile("calendar.plan", Lane.BACKGROUND, "primary", "p"),
            ModelTaskProfile("role.self_review", Lane.BACKGROUND, "fb-text", "p"),  # default == fallback -> skip
            ModelTaskProfile("conversation.image_narration", Lane.BACKGROUND, "vision-main", "p",
                             capabilities=("text", "image")),
            ModelTaskProfile("conversation.video_narration", Lane.BACKGROUND, "video-main", "p",
                             capabilities=("text", "video")),
            ModelTaskProfile("custom.existing", Lane.BACKGROUND, "primary", "p", default_fallback="vision-main"),
        )
        cascaded = {p.kind: p for p in apply_global_fallback_profiles(profiles, "fb-text", local_providers)}

        self.assertEqual(cascaded["memory.reflect"].default_fallback, "fb-text")
        self.assertEqual(cascaded["calendar.plan"].default_fallback, "fb-text")
        self.assertEqual(cascaded["role.self_review"].default_fallback, "")
        self.assertEqual(cascaded["conversation.image_narration"].default_fallback, "")
        self.assertEqual(cascaded["conversation.video_narration"].default_fallback, "")
        self.assertEqual(cascaded["custom.existing"].default_fallback, "vision-main")

        # When fallback supports image & video_relay, image and video narration also inherit it cleanly!
        relay_fb = self._local("fb-vision-relay", ("text", "image"), supports_video_relay=True)
        cascaded_mm = {
            p.kind: p
            for p in apply_global_fallback_profiles(
                profiles, "fb-vision-relay", (*local_providers, ("fb-vision-relay", relay_fb))
            )
        }
        self.assertEqual(cascaded_mm["conversation.image_narration"].default_fallback, "fb-vision-relay")
        self.assertEqual(cascaded_mm["conversation.video_narration"].default_fallback, "fb-vision-relay")

    async def test_background_task_dispatches_to_cascaded_global_fallback_on_primary_failure(self):
        bg_profile = replace(self.profiles[1], default_fallback="")
        local_providers = tuple((p.binding.provider, p) for p in self.providers)
        profiles = apply_global_fallback_profiles((self.profiles[0], bg_profile), "fallback", local_providers)
        self.assertEqual(profiles[1].default_fallback, "fallback")
        fields = tuple(field for field in self.registry.fields.values()
                       if not field.field_id.startswith("model.fixture."))
        registry = FieldRegistry(version="fallback-cascade.v1", fields=fields + configuration_fields(profiles))
        configuration = ConfigurationService(self.runtime, registry)
        router = ModelRouter(configuration, profiles, self.providers)
        router.start(expected_generation=1)
        gateway = LocalModelGateway(router, self.ledger, self.tasks)

        self.responses["primary"] = ProviderResponse("not_started", usage=Amount(0, 0), receipt_ref="not-started")
        bg_run = self.model_run("bg-fallback-1", kind="fixture.background")
        completion = await gateway.generate(bg_run, self.request())
        self.assertEqual([name for name, _ in self.called], ["primary", "fallback"])
        self.assertEqual(completion.draft.text, "private draft")


class LiveGlobalAutoProviderCascadeTests(ModelFixture, unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        super().setUp()
        self.p_boot = _make_fake_provider("primary", "Boot Primary")
        self.p_live = _make_fake_provider("fallback", "Live Switched")
        self.p_new = _make_fake_provider("new-live", "Hot Added Live")
        self.native_by_id = {
            "primary": self.p_boot,
            "fallback": self.p_live,
            "new-live": self.p_new,
        }
        self.active_native = [self.p_boot]
        self.native_context = NS(
            get_all_providers=lambda: list(self.native_by_id.values()),
            get_provider_by_id=lambda pid: self.native_by_id.get(pid),
            get_using_provider=lambda _umo=None: self.active_native[0],
        )
        self.config = {"model": {"provider_id": "", "fallback_provider_id": ""}}
        self.types = NativeAdapterTypes("4.27.2", FakeEvent, FakeProvider, NS, NS, FakeReverseApi)

        bg_text = ModelTaskProfile("fixture.background", Lane.BACKGROUND, "primary", "bg prompt")
        bg_vision = ModelTaskProfile("fixture.vision", Lane.BACKGROUND, "vision-only", "vision prompt",
                                     capabilities=("text", "image"))
        self.vision_provider = replace(self.provider("vision-only"), capabilities=("text", "image"))
        self.all_providers = (*self.providers, self.vision_provider)
        self.test_profiles = (replace(self.profiles[0], default_fallback=""), bg_text, bg_vision)
        fields = tuple(field for field in self.registry.fields.values()
                       if not field.field_id.startswith("model.fixture."))
        self.registry = FieldRegistry(version="live-auto-cascade.v1",
                                      fields=fields + configuration_fields(self.test_profiles))
        self.configuration = ConfigurationService(self.runtime, self.registry)
        self.router = None
        auto_provider = live_global_auto_provider(
            self.native_context,
            config_reader=lambda: self.config,
            native_types=self.types,
            provider_resolver=lambda pid: self.router.provider_for(pid) if self.router is not None else None,
        )
        self.router = ModelRouter(
            self.configuration,
            self.test_profiles,
            self.all_providers,
            default_provider_resolver=conversation_provider_resolver(
                self.native_context, global_auto_provider=auto_provider
            ),
            provider_lookup=lambda pid: self.provider(pid) if pid == "new-live" else None,
        )
        self.router.start(expected_generation=1)

    def test_live_astrbot_switch_cascades_to_following_background_tasks_without_restart(self):
        # Initially AstrBot uses "primary"
        provider, _, _ = self.router.selected_route(
            self.context, "fixture.background", self.request(), at=self.clock.now()
        )
        self.assertEqual(provider, "primary")

        # User switches AstrBot's default model to "fallback" at runtime -> immediate cascade!
        self.active_native[0] = self.p_live
        provider, _, _ = self.router.selected_route(
            self.context, "fixture.background", self.request(), at=self.clock.now()
        )
        self.assertEqual(provider, "fallback")

        # User switches AstrBot's default model to a newly added provider "new-live" -> loaded on demand!
        self.active_native[0] = self.p_new
        provider, _, _ = self.router.selected_route(
            self.context, "fixture.background", self.request(), at=self.clock.now()
        )
        self.assertEqual(provider, "new-live")

    def test_live_cascade_respects_pinned_global_config_explicit_task_override_and_vision_capability(self):
        # Switch AstrBot live model to text-only "fallback"
        self.active_native[0] = self.p_live

        # 1. Vision task stays on "vision-only" because text-only "fallback" lacks image capability
        vision_prov, _, _ = self.router.selected_route(
            self.context, "fixture.vision", self.request(), at=self.clock.now()
        )
        self.assertEqual(vision_prov, "vision-only")

        # 2. Pin global model.provider_id = "primary" -> background task stops following AstrBot live switch
        self.config["model"]["provider_id"] = "primary"
        pinned_prov, _, _ = self.router.selected_route(
            self.context, "fixture.background", self.request(), at=self.clock.now()
        )
        self.assertEqual(pinned_prov, "primary")

        # 3. Switch global back to "" (follow AstrBot), but explicitly pin background task to "primary"
        self.config["model"]["provider_id"] = ""
        self.configuration.patch(
            self.context.actor,
            target=self.window,
            group_id="model.fixture.background",
            operation=self._op("pin-bg-task"),
            expected_edit_token=self.configuration.read(
                self.context.actor, target=self.window, group_id="model.fixture.background",
                observed_at=self.clock.now(),
            ).unwrap().edit_token,
            changes={"model.fixture.background.provider": "primary"},
            reset_to_inherit=(),
            observed_at=self.clock.now(),
        ).unwrap()
        override_prov, _, _ = self.router.selected_route(
            self.context, "fixture.background", self.request(), at=self.clock.now()
        )
        self.assertEqual(override_prov, "primary")

    def test_read_global_model_defaults_reflects_live_astrbot_model_when_blank(self):
        fake_ctrl = NS(
            config=self.config,
            context=self.native_context,
            native_types=self.types,
            settings=NS(common=NS(provider_id="primary", fallback_provider_id="")),
            save_plugin_config=lambda _c: None,
        )
        self.active_native[0] = self.p_live
        defaults = read_global_model_defaults(fake_ctrl)
        self.assertEqual(defaults["provider_id"], "")
        self.assertEqual(defaults["effective_provider_id"], "fallback")

    def _op(self, name: str):
        from companion_v2.foundation.refs import OperationRef, VersionRef
        return OperationRef(name, "configuration", self.window.authorization_scope, VersionRef(name, 1), name)


if __name__ == "__main__":
    unittest.main()
