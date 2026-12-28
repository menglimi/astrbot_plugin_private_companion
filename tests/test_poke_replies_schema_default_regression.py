"""Regression: poke.replies schema default stays aligned with DEFAULT_REPLIES."""

import json
from pathlib import Path
import unittest

from companion_v2.conversation.pokes import DEFAULT_REPLIES, PokePolicy
from companion_v2.legacy.configuration_migration import (
    plugin_configuration_defaults,
    plugin_configuration_rules,
)


ROOT = Path(__file__).resolve().parents[1]


class PokeRepliesSchemaDefaultRegressionTests(unittest.TestCase):
    def test_schema_default_matches_runtime_default_replies(self):
        schema = json.loads((ROOT / "_conf_schema.json").read_text(encoding="utf-8"))
        replies = schema["poke"]["items"]["replies"]
        self.assertEqual(replies["default"], list(DEFAULT_REPLIES))
        self.assertEqual(PokePolicy.parse(None).replies, DEFAULT_REPLIES)
        # The anti-repetition guard requires a diverse pool of 10..12 short replies.
        self.assertGreaterEqual(len(replies["default"]), 10)
        self.assertLessEqual(len(replies["default"]), 12)
        self.assertEqual(len(set(replies["default"])), len(replies["default"]))

    def test_legacy_rule_contract_and_plugin_defaults_match_runtime_default_replies(self):
        rule = next(rule for rule in plugin_configuration_rules() if rule["target"] == "poke.replies")
        self.assertEqual(rule["contract"]["default"], list(DEFAULT_REPLIES))
        self.assertEqual(plugin_configuration_defaults()["poke.replies"], list(DEFAULT_REPLIES))


if __name__ == "__main__":
    unittest.main()
