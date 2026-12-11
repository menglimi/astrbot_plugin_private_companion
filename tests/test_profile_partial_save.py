"""Regression tests for fault-tolerant profile partial save, edit tokens, retry, migration, and setup data_warnings."""

from __future__ import annotations

from datetime import datetime, timezone
import json
from types import SimpleNamespace as NS
import unittest

from astrbot_host.setup_api import SetupWebAPI
from companion_v2.configuration.models import ConfigLayer, ConfigTarget, ConfigurationError
from companion_v2.configuration.role_migration import migrate_role_configuration_aliases
from companion_v2.configuration.store import open_configuration_store
from companion_v2.foundation.refs import SubjectKind, SubjectRef
from companion_v2.relationships.profile import (
    FIELD_LIMITS as REL_LIMITS,
    partition_profile_changes as partition_rel_changes,
    validate_values as validate_rel_values,
)
from companion_v2.role_profile.configuration import (
    FIELD_DEFAULTS as ROLE_DEFAULTS,
    FIELD_LIMITS as ROLE_LIMITS,
    GROUP as ROLE_PROFILE_GROUP,
    partition_profile_changes as partition_role_changes,
    validate_values as validate_role_values,
)
from tests.multi_host_support import MultiFixture, multi_config
from tests.test_configuration_api import call


class ProfilePartialSaveTests(unittest.TestCase):
    def test_role_profile_validate_values_partial_fills_missing_and_reports_field_errors(self):
        # Partial validation fills all missing fields from defaults
        normalized = validate_role_values({"name": "小晴", "occupation": "插画师"}, allow_partial=True)
        self.assertEqual(set(normalized), set(ROLE_LIMITS))
        self.assertEqual(normalized["name"], "小晴")
        self.assertEqual(normalized["worldview_adaptation"], ROLE_DEFAULTS["worldview_adaptation"])

        # Strict mode still rejects missing keys with structured field_errors
        with self.assertRaises(ConfigurationError) as strict_err:
            validate_role_values({"name": "小晴"})
        self.assertEqual(strict_err.exception.code, "role_profile_configuration_invalid")
        self.assertTrue(strict_err.exception.details["field_errors"])

    def test_role_profile_partition_preserves_43_valid_fields_when_one_exceeds_limit(self):
        base = {name: ROLE_DEFAULTS.get(name, "") for name in ROLE_LIMITS}
        changes = {
            name: (ROLE_DEFAULTS[name] if name in ROLE_DEFAULTS else f"val-{name[:8]}")
            for name in ROLE_LIMITS
            if name != "avatar_data_url"
        }
        over_limit_field = "name"
        changes[over_limit_field] = "长" * (ROLE_LIMITS[over_limit_field] + 5)

        valid, errors = partition_role_changes(base, changes)
        self.assertNotIn(over_limit_field, valid)
        self.assertGreaterEqual(len(valid), 43)
        self.assertEqual(len(errors), 1)
        self.assertEqual(errors[0]["field"], over_limit_field)
        self.assertEqual(errors[0]["code"], "max_length_exceeded")
        self.assertEqual(errors[0]["limit"], ROLE_LIMITS[over_limit_field])
        self.assertEqual(errors[0]["actual"], ROLE_LIMITS[over_limit_field] + 5)

    def test_relationship_profile_partial_and_field_errors(self):
        normalized = validate_rel_values({"default_nickname": "阿澈"}, allow_partial=True)
        self.assertEqual(set(normalized), set(REL_LIMITS))
        self.assertEqual(normalized["default_nickname"], "阿澈")

        base = {name: "" for name in REL_LIMITS}
        changes = {
            "default_nickname": "阿澈",
            "user_gender": "女",
            "user_birthday": "05-20",
            "user_occupation": "设计师",
            "role_relation": "挚友",
            "interaction": "轻松自然",
            "extra": "超" * (REL_LIMITS["extra"] + 12),
        }
        valid, errors = partition_rel_changes(base, changes)
        self.assertEqual(len(valid), 6)
        self.assertNotIn("extra", valid)
        self.assertEqual(len(errors), 1)
        self.assertEqual(errors[0]["field"], "extra")
        self.assertEqual(errors[0]["limit"], REL_LIMITS["extra"])
        self.assertEqual(errors[0]["actual"], REL_LIMITS["extra"] + 12)

    def test_setup_status_emits_readonly_data_warnings_when_ready_with_empty_profiles(self):
        api = SetupWebAPI.__new__(SetupWebAPI)
        api.progress = NS(read=lambda: {
            "ready": True,
            "completed": ["binding", "model", "knowledge", "relationships"],
            "skipped": [],
            "proactive_test": None,
            "finished_at": datetime.now(timezone.utc).isoformat(),
            "finished_by": "admin",
        })
        api.controller = NS(
            status=lambda: {"ready": True},
            runtime=object(),
            session=None,
            last_session=None,
            settings_error=None,
        )
        api._binding = lambda: {"bound": True, "pending": False, "participant_id": "u1"}
        api._model_selection = lambda: NS(provider_id="p1", source="configured")
        api._configured_provider_id = lambda: "p1"
        api._model_catalog = lambda: [{"id": "p1", "capabilities": ["text", "image"]}]
        api._configured_fallbacks = lambda: ()
        api._effective_chat_model = lambda: {"provider_id": "p1"}
        api._readonly_health_context = lambda *_a, **_kw: None
        api._capabilities_summary = lambda **_kw: {}
        api._memory_companion_document = lambda **_kw: {}
        api._profile_and_preset_summary = lambda **_kw: (
            {"role_profile_saved": False, "relationship_profile_saved": False},
            {"loaded": False},
        )

        doc = api._status_document(username="admin")
        self.assertTrue(doc["ready"])
        self.assertEqual(doc["step"], "complete")
        # Preserves v7.6.0 #8212daf6d post-onboarding optional profile clearing semantics
        self.assertNotIn("knowledge", doc["completed"])
        self.assertNotIn("relationships", doc["completed"])
        codes = [item["code"] for item in doc["data_warnings"]]
        self.assertEqual(codes, ["role_profile_empty", "relationship_profile_empty"])


class ProfilePartialSaveV760ContractTests(MultiFixture, unittest.IsolatedAsyncioTestCase):
    """End-to-end verification of profile partial save against v7.6.0 edit tokens, retry, and migration."""

    async def _routes(self):
        self.controller = self.make_controller(multi_config(delivery_mode="onebot_private"))
        await self.start_host()
        (await self.controller.authorize_delivery("first")).unwrap()
        self.controller.register_routes()
        handlers = {route: handler for route, handler, _, _ in self.native.registered_web_apis}
        first = [
            route for route in handlers
            if route.split("/")[-1] == "config"
            and "/model/" not in route
            and "/targets/first/" in route
        ][0]
        return handlers, first

    async def test_role_profile_partial_save_edit_token_cas_retry_and_conflict(self):
        handlers, first = await self._routes()
        try:
            initial = (await call(handlers[first], query={"sections": "role_profile"}))["data"]["sections"]["role_profile"]
            token_1 = initial["edit_token"]
            stale_token = "0" * 64

            # 1. Stale edit_token MUST fail with configuration_revision_conflict even when all fields are invalid
            stale_all_bad = await call(handlers[first + "/configure"], {
                "section": "role_profile",
                "operation_key": "stale-all-bad",
                "edit_token": stale_token,
                "changes": {"name": "超" * (ROLE_LIMITS["name"] + 5)},
                "allow_partial": True,
            })
            self.assertEqual(stale_all_bad["status"], "error", stale_all_bad)
            self.assertEqual(stale_all_bad["data"]["code"], "configuration_revision_conflict")

            # 2. Strict mode (allow_partial=False) atomically rejects mixed changes and persists nothing
            strict_resp = await call(handlers[first + "/configure"], {
                "section": "role_profile",
                "operation_key": "strict-mixed-1",
                "edit_token": token_1,
                "changes": {
                    "name": "沈知夏",
                    "occupation": "超" * (ROLE_LIMITS["occupation"] + 10),
                },
                "allow_partial": False,
            })
            self.assertEqual(strict_resp["status"], "error", strict_resp)
            self.assertEqual(strict_resp["data"]["code"], "role_profile_configuration_invalid")
            self.assertEqual(strict_resp["data"]["field_errors"][0]["field"], "occupation")
            after_strict = (await call(handlers[first], query={"sections": "role_profile"}))["data"]["sections"]["role_profile"]
            self.assertEqual(after_strict["settings"]["name"], "")
            self.assertEqual(after_strict["edit_token"], token_1)

            # 3. Partial save persists valid fields, skips invalid ones, returns structured field_errors & fresh edit_token
            mixed_changes = {
                "name": "沈知夏",
                "identity": "电台编辑",
                "occupation": "超" * (ROLE_LIMITS["occupation"] + 8),
            }
            partial_resp = await call(handlers[first + "/configure"], {
                "section": "role_profile",
                "operation_key": "partial-op-1",
                "edit_token": token_1,
                "changes": mixed_changes,
                "allow_partial": True,
            })
            self.assertEqual(partial_resp["status"], "ok", partial_resp)
            res1 = partial_resp["data"]["result"]
            self.assertFalse(res1["replayed"])
            self.assertTrue(res1["partial"])
            self.assertEqual(res1["saved_fields"], ["identity", "name"])
            self.assertEqual(res1["skipped_fields"], ["occupation"])
            self.assertEqual(res1["field_errors"][0]["field"], "occupation")
            self.assertEqual(res1["field_errors"][0]["code"], "max_length_exceeded")
            token_2 = res1["edit_token"]
            self.assertEqual(len(token_2), 64)
            self.assertNotEqual(token_2, token_1)

            # 4. Another edit advances edit_token to token_3 before client retries partial-op-1
            followup = await call(handlers[first + "/configure"], {
                "section": "role_profile",
                "operation_key": "followup-op-2",
                "edit_token": token_2,
                "changes": {"hobbies": "旧唱片"},
            })
            self.assertEqual(followup["status"], "ok", followup)
            token_3 = followup["data"]["result"]["edit_token"]
            self.assertNotEqual(token_3, token_2)

            # 5. Exact retry of partial-op-1 with OLD token_1 MUST replay faithfully even after token_3!
            replay_resp = await call(handlers[first + "/configure"], {
                "section": "role_profile",
                "operation_key": "partial-op-1",
                "edit_token": token_1,
                "changes": mixed_changes,
                "allow_partial": True,
            })
            self.assertEqual(replay_resp["status"], "ok", replay_resp)
            res_replay = replay_resp["data"]["result"]
            self.assertTrue(res_replay["replayed"])
            self.assertTrue(res_replay["partial"])
            self.assertEqual(res_replay["saved_fields"], ["identity", "name"])
            self.assertEqual(res_replay["skipped_fields"], ["occupation"])
            self.assertEqual(res_replay["edit_token"], token_3)

            # 6. Reusing partial-op-1 with modified payload MUST fail with idempotency_key_conflict
            conflict_resp = await call(handlers[first + "/configure"], {
                "section": "role_profile",
                "operation_key": "partial-op-1",
                "edit_token": token_1,
                "changes": {**mixed_changes, "name": "换一个名字"},
                "allow_partial": True,
            })
            self.assertEqual(conflict_resp["status"], "error", conflict_resp)
            self.assertEqual(conflict_resp["data"]["code"], "idempotency_key_conflict")

            # Verify persisted fields remain intact
            final_settings = (await call(handlers[first], query={"sections": "role_profile"}))[
                "data"]["sections"]["role_profile"]["settings"]
            self.assertEqual(final_settings["name"], "沈知夏")
            self.assertEqual(final_settings["identity"], "电台编辑")
            self.assertEqual(final_settings["hobbies"], "旧唱片")
            self.assertEqual(final_settings["occupation"], "")
        finally:
            self.controller.unregister_routes()

    async def test_relationship_profile_partial_save_retry_and_alias_and_split_store_migration(self):
        handlers, first = await self._routes()
        try:
            app = self.controller.session.application
            runtime = self.controller.runtime
            # Ensure split configuration side-store is active (or open it explicitly)
            store = open_configuration_store(runtime)
            self.assertIsNotNone(store)
            self.assertIs(app.configuration.store, runtime.configuration_store)

            # Seed a legacy alias role target with sparse role_profile fields, then run v7.6.0 alias migration
            context = self.controller.authority.context("first", "role-a")
            legacy_role = SubjectRef(context.scope.installation_id, SubjectKind.BOT, "legacy-role-alias")
            legacy_target = ConfigTarget(
                context.scope.installation_id, ConfigLayer.ROLE, legacy_role,
                bot_id=context.scope.bot_id,
            )
            now_iso = self.clock.now().isoformat()
            with app.configuration.store.transaction() as conn:
                conn.execute(
                    "INSERT OR IGNORE INTO configuration_targets VALUES (?, ?, ?, ?)",
                    (legacy_target.key, json.dumps(legacy_target.document(), sort_keys=True), 1, now_iso),
                )
                conn.execute(
                    "INSERT OR REPLACE INTO configuration_values VALUES (?, ?, ?, ?)",
                    (legacy_target.key, f"{ROLE_PROFILE_GROUP}.personality", json.dumps("温和笃定"), 1),
                )
            migrated = migrate_role_configuration_aliases(
                runtime,
                role_aliases={"legacy-role-alias": context.role_binding.role.subject_id},
                persona_bindings=[(context.scope.bot_id, "legacy-role-alias", context.role_binding.role.subject_id)],
                observed_at=self.clock.now(),
            )
            self.assertGreaterEqual(migrated["fields_copied"], 1)

            # Partial save on migrated role_profile preserves migrated field while skipping over-limit field
            role_sec = (await call(handlers[first], query={"sections": "role_profile"}))["data"]["sections"]["role_profile"]
            self.assertEqual(role_sec["settings"]["personality"], "温和笃定")
            role_saved = await call(handlers[first + "/configure"], {
                "section": "role_profile",
                "operation_key": "migrated-role-partial",
                "edit_token": role_sec["edit_token"],
                "changes": {
                    "name": "澄溪",
                    "world": "超" * (ROLE_LIMITS["world"] + 20),
                },
                "allow_partial": True,
            })
            self.assertEqual(role_saved["status"], "ok", role_saved)
            self.assertEqual(role_saved["data"]["result"]["saved_fields"], ["name"])
            self.assertEqual(role_saved["data"]["result"]["skipped_fields"], ["world"])
            role_after = (await call(handlers[first], query={"sections": "role_profile"}))["data"]["sections"]["role_profile"]
            self.assertEqual(role_after["settings"]["personality"], "温和笃定")
            self.assertEqual(role_after["settings"]["name"], "澄溪")

            # Relationship profile partial save + idempotent replay on split store
            rel_sec = (await call(handlers[first], query={"sections": "relationship_profile"}))[
                "data"]["sections"]["relationship_profile"]
            rel_changes = {
                "default_nickname": "阿澈",
                "extra": "超" * (REL_LIMITS["extra"] + 15),
            }
            rel_resp = await call(handlers[first + "/configure"], {
                "section": "relationship_profile",
                "operation_key": "rel-partial-1",
                "edit_token": rel_sec["edit_token"],
                "changes": rel_changes,
                "allow_partial": True,
            })
            self.assertEqual(rel_resp["status"], "ok", rel_resp)
            self.assertTrue(rel_resp["data"]["result"]["partial"])
            self.assertEqual(rel_resp["data"]["result"]["saved_fields"], ["default_nickname"])
            self.assertEqual(rel_resp["data"]["result"]["skipped_fields"], ["extra"])

            rel_replay = await call(handlers[first + "/configure"], {
                "section": "relationship_profile",
                "operation_key": "rel-partial-1",
                "edit_token": rel_sec["edit_token"],
                "changes": rel_changes,
                "allow_partial": True,
            })
            self.assertEqual(rel_replay["status"], "ok", rel_replay)
            self.assertTrue(rel_replay["data"]["result"]["replayed"])
            self.assertTrue(rel_replay["data"]["result"]["partial"])
            self.assertEqual(rel_replay["data"]["result"]["saved_fields"], ["default_nickname"])
        finally:
            self.controller.unregister_routes()


if __name__ == "__main__":
    unittest.main()
