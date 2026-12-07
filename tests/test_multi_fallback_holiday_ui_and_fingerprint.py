"""Tests for fingerprint fallback_provider_ids exclusion, active_rule projection, and calendar_context."""

from __future__ import annotations

from datetime import datetime, timezone
import json
import unittest
from unittest.mock import patch

from astrbot_host.multi_settings import MultiHostSettings
from companion_v2.model_gateway.management import ModelManagement


class FakeChineseCalendar:
    @staticmethod
    def is_holiday(day):
        return (day.year, day.month, day.day) in {(2026, 10, 1), (2026, 10, 11)}

    @staticmethod
    def is_workday(day):
        return (day.year, day.month, day.day) in {(2026, 10, 10), (2026, 10, 12)}

    @staticmethod
    def get_holiday_detail(day):
        return (True, "国庆节") if (day.month, day.day) == (10, 1) else (False, None)


class FingerprintFallbackIdsExclusionTests(unittest.TestCase):
    def test_fingerprint_excludes_fallback_provider_ids_field(self):
        from dataclasses import dataclass, field
        from companion_v2.conversation.forwards.models import ForwardIntakePolicy
        from companion_v2.conversation.segmentation import SegmentationPolicy

        @dataclass
        class StubBudgetSoft:
            enabled: bool = False

        @dataclass
        class StubCommon:
            provider_id: str = "primary"
            fallback_provider_id: str = ""
            fallback_provider_ids: list[str] = field(default_factory=list)
            additional_providers: tuple = ()
            replacement_rules: str = "[]"
            fallback_on_refusal: bool = False
            streaming: bool = False
            segmentation: SegmentationPolicy = field(default_factory=SegmentationPolicy)
            forward_intake: ForwardIntakePolicy = field(default_factory=ForwardIntakePolicy)
            budget_soft: StubBudgetSoft = field(default_factory=StubBudgetSoft)
            voice_reply_enabled: bool = False
            voice_reply_policy: str = ""
            voice_singsing_enabled: bool = False

        @dataclass
        class StubSettings:
            common: StubCommon
            accounts: tuple = ()
            targets: tuple = ()
            group_targets: tuple = ()
            personas: tuple = ()
            _role_aliases: dict = field(default_factory=dict)
            _legacy_group_delivery_shape: bool = False
            _storage_installation_id: str = ""
            group_delivery_mode: str = "direct"

        s1 = StubSettings(common=StubCommon(fallback_provider_id="", fallback_provider_ids=[]))
        s2 = StubSettings(common=StubCommon(fallback_provider_id="fb1", fallback_provider_ids=["fb1", "fb2"]))
        fp1 = MultiHostSettings.fingerprint.fget(s1)
        fp2 = MultiHostSettings.fingerprint.fget(s2)
        self.assertEqual(fp1, fp2)


class ActiveRuleAndCalendarContextTests(unittest.TestCase):
    def test_active_rule_respects_the_selected_tasks_replacement_scope(self):
        at = datetime(2026, 12, 7, 2, 0, tzinfo=timezone.utc)
        fields = {
            "replacement_rules": {"value": json.dumps([{
                "id": "morning", "provider_id": "alternate",
                "time_window": {"timezone": "Asia/Shanghai", "start": "09:00", "end": "12:00"},
            }])},
            "replacement_scope": {"value": "plugin"},
        }
        self.assertIsNone(ModelManagement._evaluate_active_rule(fields, at, kind="conversation.reply"))
        self.assertEqual(ModelManagement._evaluate_active_rule(fields, at, kind="memory.reflect")["rule_id"], "morning")

        fields["replacement_scope"]["value"] = "conversation"
        self.assertIsNone(ModelManagement._evaluate_active_rule(fields, at, kind="memory.reflect"))
        self.assertEqual(ModelManagement._evaluate_active_rule(fields, at, kind="conversation.reply")["rule_id"], "morning")

    def test_evaluate_active_rule_matches_holiday_and_makeup_workday_scopes(self):
        rules = json.dumps([
            {
                "id": "workday-peak",
                "provider_id": "cheap-work",
                "model": "gpt-mini",
                "priority": 10,
                "time_window": {
                    "timezone": "Asia/Shanghai",
                    "start": "09:00",
                    "end": "18:00",
                    "day_scope": "workdays_only",
                    "holiday_country": "CN",
                },
            },
            {
                "id": "holiday-route",
                "provider_id": "holiday-pro",
                "priority": 5,
                "time_window": {
                    "timezone": "Asia/Shanghai",
                    "start": "09:00",
                    "end": "18:00",
                    "day_scope": "holidays_only",
                    "holiday_country": "CN",
                },
            },
            {
                "id": "keyword-only",
                "provider_id": "code-model",
                "priority": 100,
                "keywords": ["写代码"],
            },
        ])
        fields = {"replacement_rules": {"value": rules}}

        with patch("companion_v2.conversation.date_context._chinese_calendar", FakeChineseCalendar):
            # 2026-10-01 10:00 CST (Thu, National Day) -> holiday-route
            hit_holiday = ModelManagement._evaluate_active_rule(
                fields, datetime(2026, 10, 1, 2, 0, tzinfo=timezone.utc)
            )
            self.assertIsNotNone(hit_holiday)
            self.assertEqual(hit_holiday["rule_id"], "holiday-route")
            self.assertEqual(hit_holiday["provider_id"], "holiday-pro")
            self.assertEqual(hit_holiday["day_scope"], "holidays_only")

            # 2026-10-10 10:00 CST (Sat, CN makeup workday) -> workday-peak
            hit_makeup = ModelManagement._evaluate_active_rule(
                fields, datetime(2026, 10, 10, 2, 0, tzinfo=timezone.utc)
            )
            self.assertIsNotNone(hit_makeup)
            self.assertEqual(hit_makeup["rule_id"], "workday-peak")
            self.assertEqual(hit_makeup["provider_id"], "cheap-work")
            self.assertEqual(hit_makeup["model"], "gpt-mini")
            self.assertEqual(hit_makeup["day_scope"], "workdays_only")

            # 2026-10-10 22:00 CST -> outside 09:00-18:00 -> None (keyword-only ignored)
            hit_night = ModelManagement._evaluate_active_rule(
                fields, datetime(2026, 10, 10, 14, 0, tzinfo=timezone.utc)
            )
            self.assertIsNone(hit_night)

    def test_calendar_context_projects_cn_holidays_and_makeup_workdays(self):
        with patch("companion_v2.conversation.date_context._chinese_calendar", FakeChineseCalendar):
            ctx_nat = ModelManagement._calendar_context(datetime(2026, 10, 1, 2, 0, tzinfo=timezone.utc))
            self.assertIsNotNone(ctx_nat)
            self.assertEqual(ctx_nat["local_date"], "2026-10-01")
            self.assertTrue(ctx_nat["is_cn_holiday"])
            self.assertFalse(ctx_nat["is_cn_workday"])
            self.assertIn("国庆", ctx_nat["holiday_label"])

            ctx_makeup = ModelManagement._calendar_context(datetime(2026, 10, 10, 2, 0, tzinfo=timezone.utc))
            self.assertIsNotNone(ctx_makeup)
            self.assertEqual(ctx_makeup["local_date"], "2026-10-10")
            self.assertTrue(ctx_makeup["is_cn_workday"])
            self.assertFalse(ctx_makeup["is_cn_holiday"])

            ctx_mon = ModelManagement._calendar_context(datetime(2026, 10, 12, 2, 0, tzinfo=timezone.utc))
            self.assertIsNotNone(ctx_mon)
            self.assertTrue(ctx_mon["is_cn_workday"])
            self.assertEqual(ctx_mon["holiday_label"], "工作日")


if __name__ == "__main__":
    unittest.main()
