"""Deferred preset staging and atomic replay on core-window binding confirmation."""

from __future__ import annotations

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, patch
from urllib.parse import urlencode

from astrbot.api.web import PluginRequest, bind_request_context
from starlette.requests import Request

from astrbot_host.binding_store import PendingBinding, write_binding
from astrbot_host.controller import AstrBotStagingController
from astrbot_host.setup_api import SetupWebAPI
from astrbot_host.setup_state import (
    InvalidDeferredPreset,
    InvalidSetupProgress,
    MAX_PENDING_PRESET_PATCHES,
    SCHEMA_VERSION,
    SetupStateStore,
)
from companion_v2.adapters.astrbot.staging import NativeAdapterTypes
from companion_v2.execution.models import TaskError
from companion_v2.foundation.outcome import Outcome
from tests.native_adapter_support import FakeEvent, FakeProvider, FakeReverseApi
from tests.test_astrbot_staging_host import WebContext, host_config
from tests.test_management_access import NOW


class DeferredPresetStoreTests(unittest.TestCase):
    def setUp(self):
        self.temporary = TemporaryDirectory(prefix="companion-v2-deferred-preset-store-")
        self.store = SetupStateStore(self.temporary.name)

    def tearDown(self):
        self.temporary.cleanup()

    def test_stages_allowlisted_patches_with_idempotent_dedup_and_replay_clear(self):
        first = self.store.stage_pending_preset_patches(
            [{"section": "group_participation", "changes": {
                "enable_group_social_context": True,
                "enable_group_interjection": True,
            }}],
            preset_id="group_spark",
            queued_at="2026-12-06T12:00:00+00:00",
        )
        self.assertEqual(len(first["pending_preset_patches"]), 1)
        self.assertEqual(first["pending_preset_patches"][0]["preset_id"], "group_spark")

        # Re-staging identical patch is a true idempotent no-op (keeps original queued_at).
        duplicate = self.store.stage_pending_preset_patches(
            [{"section": "group_participation", "changes": {
                "enable_group_social_context": True,
                "enable_group_interjection": True,
            }}],
            preset_id="group_spark",
            queued_at="2026-12-06T12:05:00+00:00",
        )
        self.assertEqual(len(duplicate["pending_preset_patches"]), 1)
        self.assertEqual(duplicate["pending_preset_patches"][0]["queued_at"], "2026-12-06T12:00:00+00:00")

        # Updating the same section replaces in-place; adding another allowed section keeps both.
        updated = self.store.stage_pending_preset_patches(
            [
                {"section": "group_participation", "changes": {
                    "enable_group_social_context": True,
                    "enable_group_interjection": False,
                }},
                {"section": "proactive.contact", "changes": {
                    "enabled": True,
                    "automatic_enabled": True,
                    "proactive_intensity_preset": "balanced",
                    "max_contacts_24h": 4,
                    "quiet_enabled": True,
                    "quiet_start": "23:00",
                    "quiet_end": "08:00",
                }},
            ],
            preset_id="gentle_daily",
            queued_at="2026-12-06T12:10:00+00:00",
        )
        self.assertEqual(
            [item["section"] for item in updated["pending_preset_patches"]],
            ["group_participation", "proactive.contact"],
        )
        self.assertFalse(updated["pending_preset_patches"][0]["changes"]["enable_group_interjection"])

        replayed = self.store.mark_pending_preset_patches_replayed(["group_participation", "proactive.contact"])
        self.assertEqual(replayed["pending_preset_patches"], [])
        self.assertEqual(replayed["replayed_preset_sections"], ["group_participation", "proactive.contact"])
        reloaded = self.store.read()
        self.assertEqual(reloaded["pending_preset_patches"], [])
        self.assertEqual(reloaded["replayed_preset_sections"], ["group_participation", "proactive.contact"])

    def test_new_preset_replaces_previous_sections_and_old_receipt_keeps_it(self):
        group = {"section": "group_participation", "changes": {"enable_group_interjection": True}}
        proactive = {"section": "proactive.contact", "changes": {"automatic_enabled": False}}
        older = self.store.stage_pending_preset_patches(
            [group, proactive], preset_id="group_spark", queued_at="2026-12-07T11:00:00Z",
        )["pending_preset_patches"]
        latest = self.store.stage_pending_preset_patches(
            [proactive], preset_id="quiet_saver", queued_at="2026-12-07T11:01:00Z", replace=True,
        )["pending_preset_patches"]
        self.assertEqual([patch["section"] for patch in latest], ["proactive.contact"])
        self.store.mark_pending_preset_patches_replayed(
            ["group_participation", "proactive.contact"], expected=older,
        )
        self.assertEqual(self.store.read()["pending_preset_patches"], latest)
        self.assertEqual(self.store.clear_pending_preset_patches()["pending_preset_patches"], [])

    def test_rejects_disallowed_sections_fields_types_and_limits(self):
        disallowed_sections = ("private_access", "role_profile", "relay", "device.phone", "life", "unknown")
        for section in disallowed_sections:
            with self.subTest(section=section):
                with self.assertRaises(InvalidDeferredPreset) as ctx:
                    self.store.stage_pending_preset_patches(
                        [{"section": section, "changes": {"enabled": True}}],
                        queued_at="2026-12-06T12:00:00+00:00",
                    )
                self.assertEqual(ctx.exception.code, "setup_preset_section_not_allowed")

        # Disallowed field inside an allowed section (file path / arbitrary text).
        with self.assertRaises(InvalidDeferredPreset) as bad_field:
            self.store.stage_pending_preset_patches(
                [{"section": "group_participation", "changes": {"group_repeat_interrupt_image_path": "C:/evil.png"}}],
                queued_at="2026-12-06T12:00:00+00:00",
            )
        self.assertEqual(bad_field.exception.code, "setup_preset_field_not_allowed")

        # Strict type & range checks (bool rejected for int, int rejected for bool, bad clock/enum).
        bad_values = [
            ("group_participation", {"enable_group_interjection": 1}),
            ("proactive.contact", {"max_contacts_24h": True}),
            ("proactive.contact", {"max_contacts_24h": 101}),
            ("proactive.contact", {"max_contacts_24h": -1}),
            ("proactive.contact", {"proactive_intensity_preset": "turbo_invalid"}),
            ("proactive.contact", {"quiet_start": "25:99"}),
        ]
        for section, changes in bad_values:
            with self.subTest(section=section, changes=changes):
                with self.assertRaises(InvalidDeferredPreset) as ctx:
                    self.store.stage_pending_preset_patches(
                        [{"section": section, "changes": changes}],
                        queued_at="2026-12-06T12:00:00+00:00",
                    )
                self.assertEqual(ctx.exception.code, "setup_preset_value_invalid")

        # Empty list, oversize list, and invalid preset_id.
        with self.assertRaises(InvalidDeferredPreset) as empty_err:
            self.store.stage_pending_preset_patches([], queued_at="2026-12-06T12:00:00+00:00")
        self.assertEqual(empty_err.exception.code, "setup_preset_patch_invalid")

        too_many = [
            {"section": "group_participation", "changes": {"enable_group_interjection": True}}
            for _ in range(MAX_PENDING_PRESET_PATCHES + 1)
        ]
        with self.assertRaises(InvalidDeferredPreset) as cap_err:
            self.store.stage_pending_preset_patches(too_many, queued_at="2026-12-06T12:00:00+00:00")
        self.assertEqual(cap_err.exception.code, "setup_preset_patch_invalid")

        with self.assertRaises(InvalidDeferredPreset) as id_err:
            self.store.stage_pending_preset_patches(
                [{"section": "group_participation", "changes": {"enable_group_interjection": True}}],
                preset_id="../bad!",
                queued_at="2026-12-06T12:00:00+00:00",
            )
        self.assertEqual(id_err.exception.code, "setup_preset_patch_invalid")

    def test_corrupted_pending_preset_entries_in_progress_file_are_rejected(self):
        self.store.root.mkdir(parents=True, exist_ok=True)
        for bad_payload in (
            {"pending_preset_patches": None},
            {"pending_preset_patches": [{"section": "private_access", "changes": {"dialogue_default": True}, "preset_id": "", "queued_at": "2026-12-06T00:00:00+00:00"}]},
            {"replayed_preset_sections": ["private_access"]},
        ):
            doc = {
                "schema_version": SCHEMA_VERSION,
                "completed": [],
                "skipped": [],
                "proactive_test": None,
                "ready": False,
                "finished_at": None,
                "finished_by": None,
                **bad_payload,
            }
            self.store.path.write_text(json.dumps(doc), encoding="utf-8")
            with self.assertRaises(InvalidSetupProgress) as ctx:
                self.store.read()
            self.assertEqual(ctx.exception.code, "setup_progress_invalid_presets")


class DeferredPresetSetupApiTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.temporary = TemporaryDirectory(prefix="companion-v2-deferred-preset-api-")
        self.root = Path(self.temporary.name)
        self.native = WebContext()
        self.types = NativeAdapterTypes("4.27.2", FakeEvent, FakeProvider, NS, NS, FakeReverseApi)
        self.config = host_config(staging={"profile_id": "deferred-preset", "delivery_mode": "onebot_private"})
        self.controller = AstrBotStagingController(
            self.native, self.config, self.root, native_types=self.types, now=lambda: NOW,
        )
        self.api = SetupWebAPI(self.controller)
        self.native.get_all_providers = lambda: [self.native.provider]
        self.native.provider.meta = lambda: NS(id="native-model", name="Fixture model")

    async def asyncTearDown(self):
        await self.controller.terminate()
        self.temporary.cleanup()

    async def call(self, name, body=None, *, username="administrator", query=None):
        payload = json.dumps(body if body is not None else {}, ensure_ascii=False).encode("utf-8")
        request = NS(username=username, query=query or {}, body=AsyncMock(return_value=payload))
        with patch("astrbot_host.setup_api.request", request):
            return await getattr(self.api, name)()

    async def config_get(self, sections: str, *, username="administrator"):
        request = Request({
            "type": "http",
            "method": "GET",
            "path": "/astrbot_plugin_private_companion/setup/config",
            "headers": [(b"content-type", b"application/json")],
            "query_string": urlencode({"sections": sections}).encode("utf-8"),
        }, receive=AsyncMock(return_value={"type": "http.request", "more_body": False, "body": b""}))
        with bind_request_context(PluginRequest(request, username=username)):
            return await self.api.config_status()

    async def test_defer_preset_enforces_admin_and_allowlist_and_does_not_bypass_binding(self):
        # API key identity cannot defer presets.
        denied_auth = await self.call(
            "defer_preset",
            {"preset_id": "group_spark", "patches": [
                {"section": "group_participation", "changes": {"enable_group_interjection": True}},
            ]},
            username="api_key:secret",
        )
        self.assertEqual(denied_auth["data"]["code"], "dashboard_identity_required")

        # Disallowed section is rejected without touching setup state.
        denied_section = await self.call(
            "defer_preset",
            {"preset_id": "group_spark", "patches": [
                {"section": "private_access", "changes": {"dialogue_default": True}},
            ]},
        )
        self.assertEqual(denied_section["data"]["code"], "setup_preset_section_not_allowed")
        self.assertEqual(self.api.progress.read()["pending_preset_patches"], [])

        # Before binding, direct config read still enforces setup_binding_confirmation_required.
        direct_read = await self.config_get("group_participation")
        self.assertEqual(direct_read["data"]["code"], "setup_binding_confirmation_required")

        # Staging whitelisted group_participation patch succeeds cleanly.
        staged = await self.call(
            "defer_preset",
            {"preset_id": "group_spark", "patches": [
                {"section": "group_participation", "changes": {
                    "enable_group_social_context": True,
                    "enable_group_interjection": True,
                }},
            ]},
        )
        self.assertEqual(staged["status"], "ok", staged)
        self.assertTrue(staged["data"]["deferred"])
        self.assertEqual(staged["data"]["pending_preset_count"], 1)
        self.assertEqual(staged["data"]["pending_preset_sections"], ["group_participation"])

        # Status reflects pending count while binding is still required (zero permission bypass).
        status = await self.call("status")
        self.assertEqual(status["status"], "ok", status)
        self.assertFalse(status["data"]["binding_confirmed"])
        self.assertEqual(status["data"]["pending_preset_count"], 1)
        self.assertEqual(status["data"]["pending_preset_sections"], ["group_participation"])
        self.assertEqual(status["data"]["replayed_preset_sections"], [])
        self.assertIsNone(self.controller.runtime)

    async def test_confirm_binding_atomically_replays_and_clears_pending_preset_queue(self):
        staged = await self.call(
            "defer_preset",
            {"preset_id": "group_spark", "patches": [
                {"section": "proactive.contact", "changes": {
                    "enabled": True,
                    "automatic_enabled": True,
                    "max_contacts_24h": 4,
                    "quiet_enabled": True,
                }},
                {"section": "group_participation", "changes": {
                    "enable_group_social_context": True,
                    "enable_group_interjection": True,
                }},
            ]},
        )
        self.assertEqual(staged["status"], "ok", staged)
        self.assertEqual(staged["data"]["pending_preset_count"], 2)

        # User completes first core-window binding confirmation.
        write_binding(self.controller.binding_root, PendingBinding("qq-main", "100", "200", "original"))
        confirmed = await self.call("confirm_binding")
        self.assertEqual(confirmed["status"], "ok", confirmed)
        self.assertTrue(confirmed["data"]["confirmed"])
        self.assertEqual(confirmed["data"]["pending_preset_count"], 0)
        self.assertEqual(
            confirmed["data"]["replayed_preset_sections"],
            ["proactive.contact", "group_participation"],
        )

        # Queue is cleared in progress.json and reflected in status.
        persisted = self.api.progress.read()
        self.assertEqual(persisted["pending_preset_patches"], [])
        self.assertEqual(persisted["replayed_preset_sections"], ["proactive.contact", "group_participation"])
        status = await self.call("status")
        self.assertEqual(status["data"]["pending_preset_count"], 0)
        self.assertEqual(status["data"]["replayed_preset_sections"], ["proactive.contact", "group_participation"])

        # Replayed values are genuinely persisted in SQLite configuration storage.
        live = await self.config_get("proactive.contact,group_participation")
        self.assertEqual(live["status"], "ok", live)
        p_settings = live["data"]["sections"]["proactive.contact"]["settings"]
        g_settings = live["data"]["sections"]["group_participation"]["settings"]
        self.assertTrue(p_settings["enabled"])
        self.assertTrue(p_settings["automatic_enabled"])
        self.assertEqual(p_settings["max_contacts_24h"], 4)
        self.assertTrue(g_settings["enable_group_social_context"])
        self.assertTrue(g_settings["enable_group_interjection"])

        # Post-binding defer_preset refuses so queue cannot bypass normal edit_token flow.
        post_defer = await self.call(
            "defer_preset",
            {"preset_id": "group_spark", "patches": [
                {"section": "group_participation", "changes": {"enable_group_interjection": False}},
            ]},
        )
        self.assertEqual(post_defer["data"]["code"], "setup_preset_defer_not_needed")

    async def test_replay_rolls_back_atomically_and_preserves_queue_on_partial_failure(self):
        await self.call(
            "defer_preset",
            {"preset_id": "group_spark", "patches": [
                {"section": "proactive.contact", "changes": {
                    "enabled": True,
                    "max_contacts_24h": 7,
                }},
                {"section": "group_participation", "changes": {
                    "enable_group_social_context": True,
                    "enable_group_interjection": True,
                }},
            ]},
        )
        write_binding(self.controller.binding_root, PendingBinding("qq-main", "100", "200", "original"))

        from companion_v2.configuration.management import GroupParticipationManagement

        def boom(*_args, **_kwargs):
            return Outcome.failed("group_participation_configuration_invalid", "simulated write failure")

        with patch.object(GroupParticipationManagement, "configure", boom):
            confirmed = await self.call("confirm_binding")

        # Binding confirmation still succeeds, but replay rolled back and kept queue intact.
        self.assertEqual(confirmed["status"], "ok", confirmed)
        self.assertTrue(confirmed["data"]["confirmed"])
        self.assertEqual(confirmed["data"]["pending_preset_count"], 2)
        self.assertEqual(confirmed["data"]["replayed_preset_sections"], [])
        self.assertEqual(len(self.api.progress.read()["pending_preset_patches"]), 2)

        # Verify first patch (proactive.contact max_contacts_24h=7) was rolled back atomically!
        live = await self.config_get("proactive.contact,group_participation")
        self.assertEqual(live["status"], "ok", live)
        self.assertNotEqual(live["data"]["sections"]["proactive.contact"]["settings"]["max_contacts_24h"], 7)
        self.assertFalse(live["data"]["sections"]["group_participation"]["settings"]["enable_group_interjection"])

    async def test_select_binding_replays_pending_presets_and_updates_returned_status(self):
        await self.call(
            "defer_preset",
            {"preset_id": "group_spark", "patches": [
                {"section": "group_participation", "changes": {
                    "enable_group_social_context": True,
                    "enable_group_interjection": True,
                }},
            ]},
        )

        def fake_select(*, platform_id, account_id, participant_id, persona_id=""):
            write_binding(
                self.controller.binding_root,
                PendingBinding(platform_id, account_id, participant_id, persona_id or "original", confirmed=True),
            )
            return {"confirmed": True, "binding": self.controller.binding_state()}

        self.controller.select_core_binding = fake_select
        with patch("astrbot_host.setup_api.refresh_persona_mapping_cache", AsyncMock()):
            selected = await self.call(
                "select_binding",
                {"platform_id": "qq-main", "account_id": "100", "participant_id": "200", "persona_id": "original"},
            )
        self.assertEqual(selected["status"], "ok", selected)
        self.assertEqual(selected["data"]["pending_preset_count"], 0)
        self.assertEqual(selected["data"]["replayed_preset_sections"], ["group_participation"])
        self.assertEqual(selected["data"]["status"]["pending_preset_count"], 0)
        self.assertEqual(selected["data"]["status"]["replayed_preset_sections"], ["group_participation"])

        live = await self.config_get("group_participation")
        self.assertTrue(live["data"]["sections"]["group_participation"]["settings"]["enable_group_social_context"])
        self.assertTrue(live["data"]["sections"]["group_participation"]["settings"]["enable_group_interjection"])

    async def test_pending_presets_survive_uninitialized_binding_and_replay_on_model_init(self):
        # Simulate fresh install where binding is confirmed before a valid model provider is configured.
        self.config["model"]["provider_id"] = "missing-unloaded-provider"
        self.controller.refresh_settings()

        def save(candidate):
            self.config.clear()
            self.config.update(candidate)
            self.controller.refresh_settings()

        self.controller.save_plugin_config = save

        staged = await self.call(
            "defer_preset",
            {"preset_id": "group_spark", "patches": [
                {"section": "group_participation", "changes": {
                    "enable_group_social_context": True,
                    "enable_group_interjection": True,
                }},
            ]},
        )
        self.assertEqual(staged["status"], "ok", staged)

        write_binding(self.controller.binding_root, PendingBinding("qq-main", "100", "200", "original"))
        confirmed = await self.call("confirm_binding")
        self.assertEqual(confirmed["status"], "ok", confirmed)
        # Profile could not initialize yet because model is unloaded -> queue stays safely preserved!
        self.assertEqual(confirmed["data"]["pending_preset_count"], 1)
        self.assertEqual(confirmed["data"]["replayed_preset_sections"], [])

        # Once the user picks a valid model provider, model() initializes the session and replays automatically!
        applied_model = await self.call("model", {"provider_id": "native-model"})
        self.assertEqual(applied_model["status"], "ok", applied_model)
        self.assertEqual(applied_model["data"]["status"]["pending_preset_count"], 0)
        self.assertEqual(applied_model["data"]["status"]["replayed_preset_sections"], ["group_participation"])

        live = await self.config_get("group_participation")
        self.assertTrue(live["data"]["sections"]["group_participation"]["settings"]["enable_group_social_context"])
        self.assertTrue(live["data"]["sections"]["group_participation"]["settings"]["enable_group_interjection"])


if __name__ == "__main__":
    unittest.main()
