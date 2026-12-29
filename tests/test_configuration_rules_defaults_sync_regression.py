"""Guard: shipped legacy plugin defaults stay in lockstep with _conf_schema.json."""

from __future__ import annotations

import json
from pathlib import Path
import unittest

from companion_v2.conversation.pokes import DEFAULT_REPLIES, PokePolicy
from companion_v2.legacy.configuration_migration import (
    plugin_configuration_defaults,
    plugin_configuration_rules,
)


ROOT = Path(__file__).resolve().parents[1]


def schema_defaults() -> dict[str, object]:
    """Same comprehension as tools/generate_legacy_config_rules.py."""
    schema = json.loads((ROOT / "_conf_schema.json").read_text(encoding="utf-8-sig"))
    return {
        f"{section}.{name}": field["default"]
        for section, group in schema.items()
        if isinstance(group, dict) and group.get("type") == "object"
        for name, field in group.get("items", {}).items()
        if isinstance(field, dict) and "default" in field
    }


class ConfigurationRulesDefaultsSyncTests(unittest.TestCase):
    def test_plugin_defaults_cover_exactly_the_current_schema_defaults(self):
        expected = schema_defaults()
        actual = plugin_configuration_defaults()

        missing = sorted(set(expected) - set(actual))
        stale = sorted(set(actual) - set(expected))
        self.assertEqual(
            (missing[:10], len(missing), stale[:10], len(stale)),
            ([], 0, [], 0),
            "configuration_rules.json plugin_defaults drifted from _conf_schema.json; "
            "rerun tools/generate_legacy_config_rules.py --plugin-defaults-only",
        )

    def test_plugin_defaults_values_and_types_match_the_current_schema(self):
        expected = schema_defaults()
        actual = plugin_configuration_defaults()
        mismatched = [
            (key, actual.get(key), value)
            for key, value in expected.items()
            if key not in actual
            or type(actual[key]) is not type(value)
            or actual[key] != value
        ]
        self.assertEqual(
            mismatched[:10],
            [],
            "configuration_rules.json plugin_defaults values drifted from _conf_schema.json; "
            "rerun tools/generate_legacy_config_rules.py --plugin-defaults-only",
        )

    def test_7612_fields_and_poke_replies_alignment(self):
        actual = plugin_configuration_defaults()
        self.assertNotIn("staging.delivery_mode", actual)
        self.assertIn("voice_reply.qq_voice_normalize", actual)
        self.assertIs(actual["voice_reply.qq_voice_normalize"], False)
        self.assertEqual(actual["voice_reply.timeout_seconds"], schema_defaults()["voice_reply.timeout_seconds"])

        schema = json.loads((ROOT / "_conf_schema.json").read_text(encoding="utf-8-sig"))
        self.assertEqual(schema["poke"]["items"]["replies"]["default"], list(DEFAULT_REPLIES))
        self.assertEqual(PokePolicy.parse(None).replies, DEFAULT_REPLIES)
        rule = next(item for item in plugin_configuration_rules() if item["target"] == "poke.replies")
        self.assertEqual(rule["contract"]["default"], list(DEFAULT_REPLIES))
        self.assertEqual(actual["poke.replies"], list(DEFAULT_REPLIES))


if __name__ == "__main__":
    unittest.main()
