"""Expression applicability tolerates the model's natural ``any`` listing."""

from __future__ import annotations

import unittest

from companion_v2.expression.learning import (
    ExpressionOutputParseError,
    normalize_applicability,
    parse_output,
)


class ApplicabilityTests(unittest.TestCase):
    def test_any_collapses_with_specific_values(self):
        for field, specific in (("relationship_stages", "close"), ("emotion_gates", "normal")):
            with self.subTest(field=field):
                checked = normalize_applicability({"channels": ["private"], field: ["any", specific]})
                self.assertEqual(checked[field], ["any"])

    def test_any_alone_stays_any(self):
        checked = normalize_applicability({"channels": ["private"], "relationship_stages": ["any"]})
        self.assertEqual(checked["relationship_stages"], ["any"])

    def test_unknown_and_duplicate_values_are_still_rejected(self):
        for value in (["close", "unknown"], ["close", "close"]):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    normalize_applicability({"channels": ["private"], "relationship_stages": value})

    def test_empty_values_fall_back_to_any(self):
        for value in ([], None):
            with self.subTest(value=value):
                checked = normalize_applicability({"channels": ["private"], "relationship_stages": value})
                self.assertEqual(checked["relationship_stages"], ["any"])

    def test_intent_normalization_handles_null_lists_synonyms_and_safe_fallback(self):
        cases = (
            (None, "any"),
            ("", "any"),
            ("   ", "any"),
            ([], "any"),
            ([None, ""], "any"),
            (["casual"], "casual"),
            (["Play"], "play"),
            (["any", "casual"], "any"),
            (["casual", "any"], "any"),
            (["banter", "question"], "tease"),
            (["unrecognized_label", "comfort"], "comfort"),
            (["unrecognized_a", "unrecognized_b"], "any"),
            ("Casual", "casual"),
            ("banter", "tease"),
            ("small talk", "casual"),
            ("reassurance", "comfort"),
            ("ack", "acknowledgement"),
            ("refusal", "boundary"),
            ("venting", "emotion"),
            ("follow-up", "proactive"),
            ("general", "any"),
            ("吐槽", "tease"),
            ("闲聊", "casual"),
            ("安慰", "comfort"),
            ("撒娇", "intimacy"),
            ("回应", "acknowledgement"),
            ("提问", "question"),
            ("拒绝", "boundary"),
            ("表达情绪", "emotion"),
            ("主动联系", "proactive"),
            ("不限", "any"),
            ("casual, tease", "casual"),
            ("play/any", "any"),
            ("celebration", "any"),
        )
        for raw_intent, expected in cases:
            with self.subTest(raw_intent=raw_intent):
                checked = normalize_applicability({"channels": ["private"], "intent": raw_intent})
                self.assertEqual(checked["intent"], expected)

    def test_intent_rejects_non_string_and_non_list_types(self):
        for bad_intent in (123, True, {"intent": "casual"}, [123], ["casual", True]):
            with self.subTest(bad_intent=bad_intent):
                with self.assertRaises(ExpressionOutputParseError) as raised:
                    normalize_applicability({"channels": ["private"], "intent": bad_intent})
                self.assertEqual(raised.exception.reason, "invalid_applicability")
                self.assertEqual(raised.exception.field_path, "applicability.intent")

    def test_null_keywords_and_extra_applicability_or_signal_keys_are_safely_stripped(self):
        checked = normalize_applicability({
            "channels": ["private"],
            "intent": ["banter"],
            "keywords": None,
            "extra_note": "harmless",
        })
        self.assertEqual(checked["intent"], "tease")
        self.assertEqual(checked["keywords"], [])
        self.assertNotIn("extra_note", checked)

        payload = {
            "summary": "含冗余字段与数组意图的正常批次",
            "signals": [{
                "dimension": "diction",
                "observation": "群友互怼时常用短促反问",
                "proposal": "轻松吐槽时偶尔用短反问接话",
                "confidence": 0.8,
                "severity": "low",
                "dimension_note": "auxiliary model field",
                "applicability": {
                    "channels": ["group"],
                    "relationship_stages": ["any"],
                    "emotion_gates": ["any"],
                    "intent": ["吐槽"],
                    "keywords": ["吐槽"],
                    "priority": 1,
                },
                "expression": {
                    "kind": "style",
                    "situation": "轻松互怼时",
                    "pattern": "你认真的？",
                    "avoid": "对方真的难过时",
                },
                "evidence_handles": ["sample:1"],
            }],
        }
        parsed = parse_output(payload, allowed_evidence={"sample:1"}, default_channels=("group",))
        self.assertEqual(len(parsed.signals), 1)
        self.assertEqual(parsed.signals[0].applicability["intent"], "tease")
        self.assertNotIn("priority", parsed.signals[0].applicability)


if __name__ == "__main__":
    unittest.main()
