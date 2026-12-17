"""Legacy policy keys must not block saving account mappings."""

from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path
import unittest

from astrbot_host.model_settings import requested_fallback_ids
from astrbot_host.settings import (
    HostSettings,
    normalize_legacy_model_fallback_ids,
    repair_host_policy_sections,
)
from companion_v2.conversation.pokes import PokePolicy

REPO_ROOT = Path(__file__).resolve().parents[1]


class LegacyHostSettingsTests(unittest.TestCase):
    def test_poke_repair_preserves_valid_fields_and_pacing_pair(self):
        original = {"enabled": True, "replies": ["我在", "", 3, "嗯？"], "back_times": 3,
                    "super_poke_back_only_enabled": True, "trigger_probability": 10**400,
                    "poke_pacing_min_ms": 1000, "poke_pacing_max_ms": 1500,
                    "poke_response_mode": "obsolete", "removed": False}
        config = {"poke": original}
        repaired = repair_host_policy_sections(config)
        self.assertCountEqual(repaired["poke"], ["replies", "trigger_probability", "poke_response_mode", "removed"])
        policy = PokePolicy.parse(config["poke"])
        self.assertTrue(policy.enabled)
        self.assertTrue(policy.super_poke_back_only_enabled)
        self.assertEqual(policy.back_times, 3)
        self.assertEqual(policy.replies, ("我在", "嗯？"))
        self.assertEqual((policy.poke_pacing_min_ms, policy.poke_pacing_max_ms), (1000, 1500))
        self.assertEqual(original["replies"], ["我在", "", 3, "嗯？"])
        self.assertEqual(repair_host_policy_sections(config), {})

    def test_unknown_legacy_policy_keys_are_ignored(self):
        parsed = HostSettings.parse({
            "segmentation": {"removed_legacy_key": 1, "max_segments": 3},
            "voice_reply": {"removed_legacy_key": 2, "probability": 0.5},
        })
        self.assertEqual(parsed.segmentation.max_segments, 3)
        self.assertEqual(parsed.voice_reply_policy.probability, 0.5)

    def test_known_but_invalid_values_still_fail(self):
        with self.assertRaises(Exception) as raised:
            HostSettings.parse({"segmentation": {"max_segments": "not-an-int"}})
        self.assertEqual(getattr(raised.exception, "code", ""), "staging_settings_invalid")

    def test_mapping_save_can_repair_invalid_legacy_policy_values(self):
        config = {
            "segmentation": {"enabled": False, "max_segments": "not-an-int"},
            "voice_reply": {"probability": 0.5, "trigger_mode": "retired-mode"},
        }
        repaired = repair_host_policy_sections(config)
        self.assertEqual(repaired, {"segmentation": ["max_segments"],
                                    "voice_reply": ["trigger_mode"]})
        parsed = HostSettings.parse(config)
        self.assertFalse(parsed.segmentation.enabled)
        self.assertEqual(parsed.segmentation.max_segments, 5)
        self.assertEqual(parsed.voice_reply_policy.probability, 0.5)
        self.assertEqual(parsed.voice_reply_policy.trigger_mode, "always")

    def test_legacy_string_model_fallback_provider_ids_migrates_idempotently_and_passes_dashboard_schema(self):
        # 1. Empty string "" -> [] (7.6.1 -> 7.6.4 legacy upgrade) while preserving voice_reply string field.
        cfg_empty = {
            "model": {
                "provider_id": "primary-a",
                "fallback_provider_id": "legacy-backup",
                "fallback_provider_ids": "",
            },
            "voice_reply": {
                "fallback_provider_ids": "",
                "ja_fallback_provider_ids": "tts-a,tts-b",
            },
        }
        schema = json.loads((REPO_ROOT / "_conf_schema.json").read_text(encoding="utf-8-sig"))
        from astrbot.dashboard.services.config_service import validate_config

        # Before migration: AstrBot Dashboard rejects model.fallback_provider_ids="" (HTTP 400).
        pre_errors, _ = validate_config(deepcopy(cfg_empty), schema, is_core=False)
        self.assertTrue(
            any("fallback_provider_ids" in err for err in pre_errors),
            f"Expected schema validation error before migration, got: {pre_errors}",
        )

        # First repair migrates model.fallback_provider_ids -> [] without touching voice_reply strings.
        repaired = repair_host_policy_sections(cfg_empty)
        self.assertEqual(repaired, {"model": ["fallback_provider_ids"]})
        self.assertEqual(cfg_empty["model"]["fallback_provider_ids"], [])
        self.assertEqual(cfg_empty["voice_reply"]["fallback_provider_ids"], "")
        self.assertEqual(cfg_empty["voice_reply"]["ja_fallback_provider_ids"], "tts-a,tts-b")

        # After migration: AstrBot Dashboard schema validation passes with 0 errors (HTTP 200 OK).
        post_errors, _ = validate_config(deepcopy(cfg_empty), schema, is_core=False)
        self.assertEqual(post_errors, [])
        # Legacy single fallback_provider_id still takes effect when list is empty.
        self.assertEqual(HostSettings.parse(cfg_empty).fallback_provider_id, "legacy-backup")

        # Idempotent on second call: no further mutations reported.
        self.assertEqual(repair_host_policy_sections(cfg_empty), {})
        self.assertFalse(normalize_legacy_model_fallback_ids(cfg_empty))

        # 2. Comma/newline-separated string -> deduplicated list[str], preserving order.
        cfg_csv = {
            "model": {
                "provider_id": "primary-a",
                "fallback_provider_ids": " backup-1 , backup-2，backup-1\nbackup-3 ",
            }
        }
        self.assertTrue(normalize_legacy_model_fallback_ids(cfg_csv))
        self.assertEqual(
            cfg_csv["model"]["fallback_provider_ids"],
            ["backup-1", "backup-2", "backup-3"],
        )
        self.assertFalse(normalize_legacy_model_fallback_ids(cfg_csv))
        self.assertEqual(
            HostSettings.parse(cfg_csv).fallback_provider_id,
            "backup-1\nbackup-2\nbackup-3",
        )
        csv_errors, _ = validate_config(deepcopy(cfg_csv), schema, is_core=False)
        self.assertEqual(csv_errors, [])

        # 3. API payload helper tolerates legacy string while rejecting invalid types or dual keys.
        self.assertEqual(requested_fallback_ids({"fallback_provider_ids": ""}, {}), ())
        self.assertEqual(
            requested_fallback_ids({"fallback_provider_ids": "b1, b2, b1"}, {}),
            ("b1", "b2"),
        )
        with self.assertRaises(ValueError):
            requested_fallback_ids({"fallback_provider_ids": 123}, {})
        with self.assertRaises(ValueError):
            requested_fallback_ids({"fallback_provider_ids": ["b1"], "fallback_provider_id": "b1"}, {})


if __name__ == "__main__":
    unittest.main()
