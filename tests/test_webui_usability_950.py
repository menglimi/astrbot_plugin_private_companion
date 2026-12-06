"""Regression tests for Issue #950 WebUI usability overhaul.

Covers:
1. Tolerant partial role profile (3 fields) & relationship profile (2 fields) save.
2. Structured field_errors & field_error_list on invalid role/relationship submissions.
3. Setup wizard anti-fake-completion on empty role_profile & relationship_profile.
4. ModelManagement routing_truth live China workday / peak-hour calculation & layer provenance.
5. Capability health matrix strictly zero SQLite writes & 4-state route accuracy.
6. Browser preference view_mode round-trip & clean cookie deletion when reset.
"""

from __future__ import annotations

import json
import unittest
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, patch

from astrbot_host.binding_store import PendingBinding, write_binding
from astrbot_host.browser_preferences import (
    CORE_BROWSER_PREFERENCE_KEYS,
    encode_browser_preferences,
    normalize_browser_preferences,
    read_browser_preferences,
    valid_browser_preference,
)
from astrbot_host.capability_health import STATE_LABELS, build_capability_health_matrix
from companion_v2.configuration.models import ConfigurationError
from companion_v2.model_gateway.management import ModelManagement
from companion_v2.relationships.profile import (
    FIELD_DEFAULTS as REL_FIELD_DEFAULTS,
    FIELD_LIMITS as REL_FIELD_LIMITS,
    validate_values as validate_relationship_values,
)
from companion_v2.role_profile.configuration import (
    FIELD_DEFAULTS as ROLE_FIELD_DEFAULTS,
    FIELD_LIMITS as ROLE_FIELD_LIMITS,
    GROUP as ROLE_GROUP,
    RoleProfileConfigurationOwner,
    configuration_fields as role_configuration_fields,
    target_for as role_target_for,
    validate_values as validate_role_values,
)
from dataclasses import replace
from astrbot_host.controller import AstrBotStagingController
from astrbot_host.setup_api import SetupWebAPI
from companion_v2.adapters.astrbot.staging import NativeAdapterTypes
from companion_v2.configuration.registry import FieldRegistry
from companion_v2.conversation.media.context_caption import context_caption_profile
from companion_v2.conversation.media.image_narration import image_narration_profile
from companion_v2.model_gateway.routing import configuration_fields as model_configuration_fields
from tests.native_adapter_support import FakeEvent, FakeProvider, FakeReverseApi
from tests.test_astrbot_staging_host import WebContext, host_config
from tests.test_conversation_messages import MessageFixture
from tests.test_host_application import HostFixture
from tests.test_management_access import NOW


class TolerantProfileValidationTests(unittest.TestCase):
    def test_role_profile_partial_three_fields_succeeds_and_fills_defaults(self):
        cleaned = validate_role_values({
            "name": "林小满",
            "personality": "温和直爽、偶尔俏皮吐槽",
            "speech_style": "自然短句，不用官腔",
        })
        self.assertEqual(cleaned["name"], "林小满")
        self.assertEqual(cleaned["personality"], "温和直爽、偶尔俏皮吐槽")
        self.assertEqual(cleaned["speech_style"], "自然短句，不用官腔")
        self.assertEqual(set(cleaned.keys()), set(ROLE_FIELD_LIMITS.keys()))
        self.assertEqual(cleaned["species"], "")
        self.assertEqual(cleaned["expression_private_source_mode"], "owner")
        self.assertEqual(cleaned["expression_private_application_mode"], "all")

    def test_relationship_profile_partial_two_fields_succeeds_and_fills_defaults(self):
        cleaned = validate_relationship_values({
            "default_nickname": "小舟",
            "role_relation": "搭档",
        })
        self.assertEqual(cleaned["default_nickname"], "小舟")
        self.assertEqual(cleaned["role_relation"], "搭档")
        self.assertEqual(set(cleaned.keys()), set(REL_FIELD_DEFAULTS.keys()))
        self.assertEqual(cleaned["user_gender"], "")
        self.assertEqual(cleaned["interaction"], "")

    def test_role_profile_invalid_fields_return_structured_field_errors(self):
        with self.assertRaises(ConfigurationError) as ctx:
            validate_role_values({
                "name": "名" * (ROLE_FIELD_LIMITS["name"] + 5),
                "avatar_data_url": "https://example.com/not-a-data-url.png",
                "expression_private_source_mode": "invalid_mode",
            })
        err = ctx.exception
        self.assertEqual(err.code, "role_profile_configuration_invalid")
        self.assertIsInstance(err.details, dict)
        field_errors = err.details["field_errors"]
        self.assertIn("name", field_errors)
        self.assertIn("avatar_data_url", field_errors)
        self.assertIn("expression_private_source_mode", field_errors)
        self.assertIn("上限", field_errors["name"])
        self.assertIn("头像", field_errors["avatar_data_url"])
        self.assertEqual(len(err.details["field_error_list"]), 3)

    def test_relationship_profile_invalid_fields_return_structured_field_errors(self):
        with self.assertRaises(ConfigurationError) as ctx:
            validate_relationship_values({
                "default_nickname": "称" * (REL_FIELD_LIMITS["default_nickname"] + 3),
                "interaction": "相" * (REL_FIELD_LIMITS["interaction"] + 10),
            })
        err = ctx.exception
        self.assertEqual(err.code, "relationship_profile_configuration_invalid")
        self.assertIn("no longer than", str(err))
        field_errors = err.details["field_errors"]
        self.assertIn("default_nickname", field_errors)
        self.assertIn("interaction", field_errors)
        self.assertIn("上限", field_errors["default_nickname"])

        with self.assertRaises(ConfigurationError) as unk_ctx:
            validate_relationship_values({"unknown_field": "x"})
        self.assertIn("unknown_field", unk_ctx.exception.details["field_errors"])


class RoleProfilePersistenceToleranceTests(MessageFixture, unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        super().setUp()
        self.profile_owner = RoleProfileConfigurationOwner(self.runtime)
        self.profile_fields = role_configuration_fields()

    def save_profile(self, name, value):
        target = role_target_for(self.context)
        current = self.profile_owner.read(target, self.profile_fields)
        return self.profile_owner.write(
            target, self.profile_fields, changes={f"{ROLE_GROUP}.{name}": value}, reset=(),
            expected_revision=current.revision, observed_at=NOW,
        )

    async def test_partial_three_field_write_preserves_unspecified_persisted_fields(self):
        self.save_profile("world_name", "星海旧港")
        target = role_target_for(self.context)
        current = self.profile_owner.read(target, self.profile_fields)
        self.profile_owner.write(
            target,
            self.profile_fields,
            changes={
                f"{ROLE_GROUP}.name": "沈清弦",
                f"{ROLE_GROUP}.occupation": "深夜电台主播",
                f"{ROLE_GROUP}.speech_style": "语气温柔、短句自然",
            },
            reset=(),
            expected_revision=current.revision,
            observed_at=NOW,
        )
        updated = self.profile_owner.read(target, self.profile_fields)
        self.assertEqual(updated.fields[f"{ROLE_GROUP}.name"].value, "沈清弦")
        self.assertEqual(updated.fields[f"{ROLE_GROUP}.occupation"].value, "深夜电台主播")
        self.assertEqual(updated.fields[f"{ROLE_GROUP}.speech_style"].value, "语气温柔、短句自然")
        self.assertEqual(updated.fields[f"{ROLE_GROUP}.world_name"].value, "星海旧港")


class SetupAntiFakeCompletionTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.temporary = TemporaryDirectory(prefix="companion-v2-setup-950-")
        self.root = Path(self.temporary.name)
        self.native = WebContext()
        self.types = NativeAdapterTypes("4.27.2", FakeEvent, FakeProvider, NS, NS, FakeReverseApi)
        self.config = host_config(staging={"profile_id": "setup-950", "delivery_mode": "onebot_private"})
        self.controller = AstrBotStagingController(
            self.native, self.config, self.root, native_types=self.types, now=lambda: NOW,
        )
        self.api = SetupWebAPI(self.controller)
        self.native.get_all_providers = lambda: [self.native.provider]
        self.native.provider.meta = lambda: NS(id="native-model", name="Fixture model")

    def attach_config_writer(self):
        def save(candidate):
            self.config.clear()
            self.config.update(candidate)
            self.controller.refresh_settings()
        self.controller.save_plugin_config = save

    async def asyncTearDown(self):
        await self.controller.terminate()
        self.temporary.cleanup()

    async def call(self, name, body=None, *, username="administrator"):
        payload = (
            b"" if name in {"model_tasks", "profile"}
            else json.dumps(body if body is not None else {}, ensure_ascii=False).encode("utf-8")
        )
        req = NS(username=username, query={}, body=AsyncMock(return_value=payload))
        with patch("astrbot_host.setup_api.request", req):
            return await getattr(self.api, name)()

    async def _prepare_for_profile_steps(self):
        self.attach_config_writer()
        write_binding(
            self.controller.binding_root,
            PendingBinding("qq-main", "100", "200", "original"),
        )
        res_bind = await self.call("confirm_binding", {})
        self.assertEqual(res_bind["status"], "ok", res_bind)
        res_model = await self.call("model", {"provider_id": "native-model"})
        self.assertEqual(res_model["status"], "ok", res_model)

    async def test_empty_role_and_relationship_complete_rejected_then_accepted_after_save(self):
        await self._prepare_for_profile_steps()

        # 1. Empty role profile must NOT be falsely marked complete.
        empty_role = await self.call("complete", {"step": "knowledge", "skipped": False})
        self.assertEqual(empty_role["status"], "error", empty_role)
        self.assertEqual(empty_role["data"]["code"], "setup_profile_empty")
        self.assertEqual(empty_role["data"]["step"], "knowledge")
        self.assertTrue(empty_role["data"]["missing"])
        status_after = (await self.call("status"))["data"]
        self.assertNotIn("knowledge", status_after["completed"])

        # 2. Empty relationship profile must NOT be falsely marked complete.
        empty_rel = await self.call("complete", {"step": "relationships", "skipped": False})
        self.assertEqual(empty_rel["status"], "error", empty_rel)
        self.assertEqual(empty_rel["data"]["code"], "setup_relationship_empty")
        self.assertEqual(empty_rel["data"]["step"], "relationships")
        self.assertTrue(empty_rel["data"]["missing"])
        status_after_rel = (await self.call("status"))["data"]
        self.assertNotIn("relationships", status_after_rel["completed"])

        # 3. Honest skip still works cleanly.
        skipped_rel = await self.call("complete", {"step": "relationships", "skipped": True})
        self.assertEqual(skipped_rel["status"], "ok", skipped_rel)
        self.assertIn("relationships", skipped_rel["data"]["skipped"])
        self.assertNotIn("relationships", skipped_rel["data"]["completed"])

        # 4. After saving 3 role profile fields, complete(skipped=False) succeeds.
        profile_read = (await self.call("profile"))["data"]["role_profile"]
        saved = await self.call("save_profile", {
            "target": "role_profile",
            "operation_key": "setup-save-three-fields",
            "edit_token": profile_read["edit_token"],
            "changes": {
                "name": "林小满",
                "personality": "温暖直爽",
                "speech_style": "自然短句",
            },
        })
        self.assertEqual(saved["status"], "ok", saved)
        done_role = await self.call("complete", {"step": "knowledge", "skipped": False})
        self.assertEqual(done_role["status"], "ok", done_role)
        self.assertIn("knowledge", done_role["data"]["completed"])

    async def test_capability_health_matrix_zero_sqlite_writes_and_valid_routes(self):
        await self._prepare_for_profile_steps()
        session = self.controller.session
        self.assertIsNotNone(session)
        runtime = session.application.runtime

        from astrbot_host.management_identity import dashboard_operator
        operator = dashboard_operator(runtime, "administrator", at=NOW)

        conn = runtime._require_connection()
        changes_before = conn.total_changes
        data_version_before = conn.execute("PRAGMA data_version").fetchone()[0]

        with patch.object(runtime, "transaction", side_effect=AssertionError("must not start write transaction")):
            matrix = build_capability_health_matrix(self.controller, session=session, operator=operator)

        changes_after = conn.total_changes
        data_version_after = conn.execute("PRAGMA data_version").fetchone()[0]
        self.assertEqual(changes_before, changes_after, "capability_health must perform 0 SQLite writes")
        self.assertEqual(data_version_before, data_version_after, "PRAGMA data_version must not change")

        self.assertEqual(matrix["total"], 7)
        self.assertEqual(sum(matrix["counts"].values()), 7)
        ids = {item["id"] for item in matrix["items"]}
        self.assertEqual(
            ids,
            {"platform", "text_model", "vision", "laya", "memory_companion", "voice", "image"},
        )
        for item in matrix["items"]:
            self.assertIn(item["state"], STATE_LABELS)
            self.assertEqual(item["state_label"], STATE_LABELS[item["state"]])
            self.assertTrue(item["route"]["section"])
            self.assertTrue(item["summary"])


class RoutingTruthCalculationTests(HostFixture, unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        super().setUp()
        self.profiles = (
            *self.profiles,
            context_caption_profile("primary", max_output_tokens=100),
            image_narration_profile("primary", max_output_tokens=100),
        )
        self.registry = FieldRegistry(version=self.registry.version, fields=model_configuration_fields(self.profiles))
        self.providers = tuple(
            replace(provider, capabilities=(*provider.capabilities, "image"))
            for provider in self.providers
        )

    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.host_instance = await self.start()
        self.app = self.host_instance.application
        batch = self.host_instance.receive(self.event("routing-truth-context")).unwrap()
        self.advance(self.app)
        await self.done(self.app, batch)
        self.role_context = self.context(self.app, batch)
        self.manager = ModelManagement(self.app, self.role_context)

    async def test_routing_truth_detects_active_peak_window_and_pause_transition(self):
        # 2026-12-09 (Wednesday, CN workday) 10:30 Asia/Shanghai == 02:30 UTC (after HostFixture NOW)
        workday_peak = datetime(2026, 12, 9, 2, 30, tzinfo=timezone.utc)
        self.app.now = lambda: workday_peak

        before = self.manager.status(self.core, layer="role").unwrap()
        task_kind = before["tasks"][0]["kind"]
        alt_provider = before["providers"][-1]["id"]
        peak_rules = [{
            "id": "peak-0900-1200",
            "enabled": True,
            "keywords": [],
            "match_mode": "contains",
            "keyword_logic": "any",
            "priority": 10,
            "provider_id": alt_provider,
            "model": "",
            "time_window": {
                "timezone": "Asia/Shanghai",
                "start": "09:00",
                "end": "12:00",
                "weekdays": [0, 1, 2, 3, 4, 5, 6],
                "workdays_only": True,
            },
        }]
        self.manager.configure(self.core, {
            "kind": task_kind,
            "layer": "role",
            "operation_key": "truth-peak-on",
            "edit_token": before["tasks"][0]["edit_token"],
            "changes": {"replacement_rules": json.dumps(peak_rules, ensure_ascii=False)},
            "reset": [],
        }).unwrap()

        with patch(
            "companion_v2.conversation.date_context.holiday_projection",
            return_value={"kind": "workday", "label": "中国工作日", "source": "chinese_calendar"},
        ):
            active_status = self.manager.status(self.core, layer="role").unwrap()
        truth = active_status["routing_truth"]
        self.assertEqual(truth["local_time"], "10:30")
        self.assertEqual(truth["time_rules_total"], 1)
        self.assertEqual(truth["time_rules_enabled"], 1)
        self.assertEqual(truth["time_rules_paused"], 0)
        self.assertEqual(len(truth["active_time_hits"]), 1)
        hit = truth["active_time_hits"][0]
        self.assertEqual(hit["kind"], task_kind)
        self.assertEqual(hit["provider_id"], alt_provider)
        self.assertEqual(hit["source_layer"], "role")
        self.assertEqual(hit["window"], "09:00-12:00")
        self.assertIn("中国工作日高峰时段命中", hit["reason"])
        self.assertTrue(any(item["layer"] == "role" for item in truth["layers_with_rules"]))

        # Pause the pure-time rule and verify active hits clear immediately.
        peak_rules[0]["enabled"] = False
        self.manager.configure(self.core, {
            "kind": task_kind,
            "layer": "role",
            "operation_key": "truth-peak-pause",
            "edit_token": active_status["tasks"][0]["edit_token"],
            "changes": {"replacement_rules": json.dumps(peak_rules, ensure_ascii=False)},
            "reset": [],
        }).unwrap()

        with patch(
            "companion_v2.conversation.date_context.holiday_projection",
            return_value={"kind": "workday", "label": "中国工作日", "source": "chinese_calendar"},
        ):
            paused_status = self.manager.status(self.core, layer="role").unwrap()
        paused_truth = paused_status["routing_truth"]
        self.assertEqual(paused_truth["time_rules_enabled"], 0)
        self.assertEqual(paused_truth["time_rules_paused"], 1)
        self.assertEqual(paused_truth["active_time_hits"], [])


class BrowserPreferencesViewModeTests(unittest.TestCase):
    def test_view_mode_roundtrip_and_clean_omission_when_reset(self):
        empty = dict.fromkeys(CORE_BROWSER_PREFERENCE_KEYS)
        self.assertEqual(empty, {"selection": None, "room_card_position": None})
        self.assertTrue(valid_browser_preference("view_mode", {"mode": "simple_private"}))
        self.assertTrue(valid_browser_preference("view_mode", {"mode": "full"}))
        self.assertTrue(valid_browser_preference("view_mode", None))
        self.assertFalse(valid_browser_preference("view_mode", {"mode": "unknown"}))

        merged = normalize_browser_preferences({**empty, "view_mode": {"mode": "simple_private"}})
        self.assertEqual(merged["view_mode"], {"mode": "simple_private"})
        encoded = encode_browser_preferences(merged)
        decoded = read_browser_preferences({"pref": encoded}, "pref")
        self.assertEqual(decoded["view_mode"], {"mode": "simple_private"})

        cleared = normalize_browser_preferences({**decoded, "view_mode": None})
        self.assertEqual(cleared, empty)
        self.assertNotIn("view_mode", cleared)


if __name__ == "__main__":
    unittest.main()
