"""Fault-tolerant partial save for role & relationship profiles plus ready-state empty warnings."""

from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace as NS
import tempfile
import unittest

from companion_v2.configuration.models import ConfigurationError
from companion_v2.relationships.profile import (
    FIELD_LIMITS as REL_LIMITS,
    partition_profile_changes as partition_rel_changes,
    validate_values as validate_rel_values,
)
from companion_v2.role_profile.configuration import (
    FIELD_DEFAULTS as ROLE_DEFAULTS,
    FIELD_LIMITS as ROLE_LIMITS,
    partition_profile_changes as partition_role_changes,
    validate_values as validate_role_values,
)
from astrbot_host.setup_api import SetupWebAPI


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
        codes = [item["code"] for item in doc["data_warnings"]]
        self.assertEqual(codes, ["role_profile_empty", "relationship_profile_empty"])


if __name__ == "__main__":
    unittest.main()
