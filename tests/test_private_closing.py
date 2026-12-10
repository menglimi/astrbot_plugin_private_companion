"""The deterministic private closing guard is conservative and has no side effects."""

from datetime import datetime, timedelta, timezone
import unittest

from companion_v2.configuration.models import ConfigurationError
from companion_v2.conversation import private_closing as closing
from companion_v2.decision.prototype_router import (
    OFFLINE_PRIVATE_CLOSING_ROUTES,
    SemanticPrototypeRouter,
)
from companion_v2.decision.turn_intent_bundle import TurnIntentBundle


NOW = datetime(2026, 10, 20, 23, 0, tzinfo=timezone.utc)


def dialogue(*items, assistant_closing_tag=False, prior_user_closing_tag=False):
    out = []
    for index, text in enumerate(items):
        if index == 0:
            entry = {"speaker": "user", "text": text, "at": (NOW - timedelta(seconds=60)).isoformat()}
            if prior_user_closing_tag:
                entry["closing_tag"] = True
            out.append(entry)
        else:
            entry = {"speaker": "assistant", "text": text, "at": (NOW - timedelta(seconds=30)).isoformat()}
            if assistant_closing_tag:
                entry["closing_tag"] = True
            out.append(entry)
    return out


def _closing_bundle(intent="closing", *, source="laya_bundle"):
    return TurnIntentBundle(
        source=source,
        scope_kind="private",
        evaluated_heads=("private_closing_intent",),
        private_closing_intent=intent,
    )


def _closing_router():
    return SemanticPrototypeRouter(
        routes=OFFLINE_PRIVATE_CLOSING_ROUTES,
        centroids={
            "closing": [1.0, 0.0, 0.0],
            "playful_goodnight": [0.0, 1.0, 0.0],
            "continue": [0.0, 0.0, 1.0],
        },
        threshold=0.62,
    )


class PrivateClosingDetectionTests(unittest.TestCase):
    def test_pure_closings_use_prototype_router_and_fail_open_without_vectors(self):
        router = _closing_router()
        self.assertEqual(
            closing.closing_categories("晚安", prototype_router=router, query_vector=[0.98, 0.0, 0.0]),
            ("prototype_closing",),
        )
        self.assertEqual(
            closing.closing_categories("晚安玛卡巴卡", prototype_router=router, query_vector=[0.0, 0.98, 0.0]),
            ("playful_goodnight",),
        )
        # Without prototype_router/vector, legacy Chinese token tables are gone -> Fail Open
        for text in ("晚安", "拜拜", "早点休息", "嗯嗯", "好的"):
            with self.subTest(text=text):
                self.assertEqual(closing.closing_categories(text), ())
                self.assertFalse(closing.is_closing(text))

    def test_questions_requests_media_and_new_content_are_not_closings(self):
        router = _closing_router()
        for text in ("晚安？", "明天几点?", ""):
            with self.subTest(text=text):
                self.assertEqual(
                    closing.closing_categories(text, prototype_router=router, query_vector=[1.0, 0.0, 0.0]),
                    (),
                )
                self.assertFalse(closing.is_closing(text, prototype_router=router, query_vector=[1.0, 0.0, 0.0]))
        self.assertTrue(closing.question_or_request("晚安？"))
        self.assertFalse(closing.question_or_request("晚安"))

    def test_role_message_closes_via_protocol_tags_or_prototype_without_question(self):
        router = _closing_router()
        self.assertTrue(closing.role_closed("晚安，好好休息 <pc_closing/>"))
        self.assertTrue(closing.role_closed('晚安 <pc_meta>{"closing":true}</pc_meta>'))
        self.assertTrue(closing.role_closed("晚安啦", explicit_closing=True))
        self.assertTrue(
            closing.role_closed("晚安啦", prototype_router=router, query_vector=[0.99, 0.0, 0.0])
        )
        for text in ("晚安，明天要我提醒你吗？ <pc_closing/>", "好的", "今天怎么样", ""):
            with self.subTest(text=text):
                self.assertFalse(closing.role_closed(text))


class PrivateClosingDecisionTests(unittest.TestCase):
    def test_role_closed_within_window_suppresses_the_second_goodnight(self):
        decision = closing.closing_decision(
            closing.Settings(),
            dialogue("我睡了", "晚安，好梦 <pc_closing/>"),
            current_text="晚安",
            at=NOW,
            turn_intent_bundle=_closing_bundle("closing"),
        )
        self.assertTrue(decision["suppress_reply"])
        self.assertEqual(decision["action"], "silent")
        self.assertEqual(decision["reason"], "laya_bundle_role_already_closed")
        self.assertTrue(decision["last_assistant_closing"])

    def test_repeated_user_closing_suppresses_even_when_role_did_not_close(self):
        decision = closing.closing_decision(
            closing.Settings(),
            dialogue("晚安", "这么早？", prior_user_closing_tag=True),
            current_text="晚安",
            at=NOW,
            turn_intent_bundle=_closing_bundle("closing"),
        )
        self.assertTrue(decision["suppress_reply"])
        self.assertEqual(decision["reason"], "laya_bundle_repeated_user_closing")
        self.assertFalse(decision["last_assistant_closing"])
        self.assertTrue(decision["prior_user_closing"])

    def test_new_content_and_media_are_never_suppressed(self):
        items = dialogue("我睡了", "晚安，好梦 <pc_closing/>")
        for text, media, intent in (
            ("晚安，明天七点叫我", False, "continue"),
            ("晚安", True, "closing"),
            ("晚安玛卡巴卡", False, "playful_goodnight"),
        ):
            with self.subTest(text=text, media=media):
                decision = closing.closing_decision(
                    closing.Settings(),
                    items,
                    current_text=text,
                    at=NOW,
                    has_media=media,
                    turn_intent_bundle=_closing_bundle(intent),
                )
                self.assertFalse(decision["suppress_reply"])

    def test_window_and_missing_history_fail_open(self):
        items = dialogue("我睡了", "晚安，好梦 <pc_closing/>")
        bundle = _closing_bundle("closing")
        late = closing.closing_decision(
            closing.Settings(), items, current_text="晚安", at=NOW + timedelta(hours=1),
            turn_intent_bundle=bundle,
        )
        self.assertFalse(late["suppress_reply"])
        self.assertEqual(late["reason"], "outside_window")
        empty = closing.closing_decision(
            closing.Settings(), (), current_text="晚安", at=NOW,
            turn_intent_bundle=bundle,
        )
        self.assertFalse(empty["suppress_reply"])
        self.assertEqual(empty["reason"], "no_role_reply")
        broken = closing.closing_decision(
            closing.Settings(), [{"speaker": "assistant", "text": "晚安 <pc_closing/>"}],
            current_text="晚安", at=NOW,
            turn_intent_bundle=bundle,
        )
        self.assertFalse(broken["suppress_reply"])
        self.assertEqual(broken["reason"], "history_time_unknown")

    def test_disabled_guard_returns_no_suppression(self):
        decision = closing.closing_decision(
            closing.Settings(enabled=False),
            dialogue("我睡了", "晚安 <pc_closing/>"),
            current_text="晚安",
            at=NOW,
            turn_intent_bundle=_closing_bundle("closing"),
        )
        self.assertFalse(decision["suppress_reply"])
        self.assertEqual(decision["reason"], "disabled")

    def test_instruction_is_only_for_visible_closing_context(self):
        strong = closing.closing_decision(
            closing.Settings(),
            dialogue("我睡了", "晚安，好梦 <pc_closing/>"),
            current_text="晚安，明天七点叫我",
            at=NOW,
            turn_intent_bundle=_closing_bundle("continue"),
        )
        self.assertIn("对话收尾", closing.closing_instruction(closing.Settings(), strong))
        self.assertEqual(closing.closing_instruction(
            closing.Settings(prompt_enabled=False), strong), "")
        quiet = closing.closing_decision(
            closing.Settings(), dialogue("今天好累", "好，那你先忙"), current_text="好", at=NOW)
        self.assertEqual(closing.closing_instruction(closing.Settings(), quiet), "")


class PrivateClosingSettingsTests(unittest.TestCase):
    def test_defaults_validate_and_bounds_are_enforced(self):
        settings = closing.Settings.from_values({})
        self.assertTrue(settings.enabled)
        self.assertEqual(settings.window_seconds, 1800)
        self.assertTrue(settings.prompt_enabled)
        for values in (
            {"private_closing_guard_enabled": 1},
            {"private_closing_guard_prompt_enabled": "yes"},
            {"private_closing_guard_window_seconds": 30},
            {"private_closing_guard_window_seconds": 7201},
            {"private_closing_guard_window_seconds": True},
        ):
            with self.subTest(values=values), self.assertRaises(ConfigurationError):
                closing.Settings.from_values(values)


if __name__ == "__main__":
    unittest.main()
