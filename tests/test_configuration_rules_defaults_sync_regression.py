"""Guard: the shipped legacy plugin defaults must stay in lockstep with _conf_schema.json.

``plugin_configuration_defaults()`` is the single "what does the schema say an
untouched field is" snapshot used by the migration planner and review screens.
It is assembled from ``configuration_rules.json`` (``plugin_rules[*].contract``
plus ``plugin_defaults``).  The generator
(``tools/generate_legacy_config_rules.py``) defines ``plugin_defaults`` as the
defaults of the *entire* current schema, so any schema edit that is not
followed by a regeneration shows up here as a missing key, a stale key, or a
changed value.

This test recomputes the expected defaults straight from ``_conf_schema.json``
instead of rerunning the generator, so forgetting to regenerate fails loudly.
"""

from __future__ import annotations

import json
from pathlib import Path
import unittest

from companion_v2.legacy.configuration_migration import plugin_configuration_defaults


ROOT = Path(__file__).resolve().parents[1]


def schema_defaults() -> dict[str, object]:
    """Same comprehension as tools/generate_legacy_config_rules.py:267-271."""
    schema = json.loads((ROOT / "_conf_schema.json").read_text(encoding="utf-8"))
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
            "rerun tools/generate_legacy_config_rules.py",
        )

    def test_plugin_defaults_values_match_the_current_schema(self):
        expected = schema_defaults()
        actual = plugin_configuration_defaults()
        mismatched = [
            (key, actual.get(key), value)
            for key, value in expected.items()
            if key not in actual
            or type(actual[key]) is not type(value)  # bool/int are equal by value in Python
            or actual[key] != value
        ]
        self.assertEqual(mismatched[:10], [],
                         "configuration_rules.json plugin_defaults values drifted from _conf_schema.json")

    def test_removed_schema_fields_do_not_stay_in_plugin_defaults(self):
        # staging.delivery_mode was dropped from the schema; only the legacy
        # compatibility reader in astrbot_host/settings.py still understands it.
        actual = plugin_configuration_defaults()
        self.assertNotIn("staging.delivery_mode", actual)
        self.assertEqual(actual["voice_reply.timeout_seconds"],
                         schema_defaults()["voice_reply.timeout_seconds"])


if __name__ == "__main__":
    unittest.main()
