"""Optional expression-rule auto-adoption settings (default off)."""

import unittest

from companion_v2.configuration.models import ConfigurationError
from companion_v2.expression.configuration import (
    DEFAULTS, LIMITS, PROBABILITY_LIMITS, ExpressionLearningSettings,
)


class ExpressionAutoAdoptSettingsTests(unittest.TestCase):
    def test_defaults_keep_auto_adopt_off(self):
        self.assertIs(DEFAULTS["auto_adopt_enabled"], False)
        self.assertEqual(DEFAULTS["auto_adopt_min_confidence"], 0.85)
        self.assertEqual(DEFAULTS["demoted_release_hours"], 120)

    def test_settings_accept_auto_adopt_fields(self):
        settings = ExpressionLearningSettings.from_values({
            **DEFAULTS,
            "auto_adopt_enabled": True,
            "auto_adopt_min_confidence": 0.9,
            "demoted_release_hours": 7,
        })
        self.assertTrue(settings.auto_adopt_enabled)
        self.assertEqual(settings.auto_adopt_min_confidence, 0.9)
        self.assertEqual(settings.demoted_release_hours, 7)

    def test_probability_bounds_enforced(self):
        with self.assertRaises(ConfigurationError):
            ExpressionLearningSettings.from_values({
                **DEFAULTS, "auto_adopt_min_confidence": 1.5,
            })

    def test_demoted_release_hours_registered(self):
        self.assertIn("auto_adopt_min_confidence", PROBABILITY_LIMITS)
        self.assertIn("demoted_release_hours", LIMITS)
        with self.assertRaises(ConfigurationError):
            ExpressionLearningSettings.from_values({
                **DEFAULTS, "demoted_release_hours": 0,
            })


if __name__ == "__main__":
    unittest.main()
