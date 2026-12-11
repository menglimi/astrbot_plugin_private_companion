"""Focused checks for the #1292 journal-material loop."""

from datetime import datetime, timezone
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from companion_v2.execution.models import digest
from companion_v2.role_work.journal.material_producer import RoleCalendarJournalMaterialProducer
from companion_v2.role_work.journal.materials import MaterialKind
from companion_v2.role_work.journal.prompts import DIARY
from companion_v2.system_prompts.catalog import ENTRY_BY_KEY


class JournalContinuityMaterialTests(unittest.TestCase):
    def test_window_owned_source_less_plan_is_not_admitted(self):
        role_key = digest(["calendar-role.v1", "owner"])
        window_key = "window-storage"
        rows = [
            {"owner_key": role_key, "record_json": '{"id":"role-plan","kind":"role_plan","state":"accepted","sources":[],"title":"角色计划","schedule":{},"details":{}}'},
            {"owner_key": window_key, "record_json": '{"id":"window-plan","kind":"role_plan","state":"accepted","sources":[],"title":"窗口计划","schedule":{},"details":{}}'},
            {"owner_key": window_key, "record_json": '{"id":"window-with-source","kind":"role_plan","state":"accepted","sources":[{"owner":"role.calendar"}],"title":"有来源计划","schedule":{},"details":{}}'},
        ]
        runtime = SimpleNamespace(read_all=lambda *_args: rows)
        producer = RoleCalendarJournalMaterialProducer(runtime)
        target = SimpleNamespace(
            key=SimpleNamespace(owner="owner", local_date="2026-12-10"),
            scope=SimpleNamespace(installation_id="i", bot_id="b"),
            timezone="Asia/Shanghai",
        )
        context = SimpleNamespace()

        def occurrences(record, _start, _end):
            return [(0, datetime(2026, 12, 10, 1, 0, tzinfo=timezone.utc), __import__("datetime").timedelta(minutes=30))]

        with patch("companion_v2.role_work.journal.material_producer.table_exists", return_value=True), \
             patch("companion_v2.role_work.journal.material_producer.conversation_owner_key", return_value=window_key), \
             patch("companion_v2.role_work.journal.material_producer.CalendarService._window_occurrences", side_effect=occurrences):
            materials = producer._day_occurrences(context, target, at=datetime(2026, 12, 10, 2, 0, tzinfo=timezone.utc))

        self.assertEqual([item.kind for _, item in materials], [MaterialKind.PLAN, MaterialKind.PLAN])
        self.assertTrue(any("角色计划" in item.text for _, item in materials))
        self.assertTrue(any("有来源计划" in item.text for _, item in materials))
        self.assertFalse(any("窗口计划" in item.text for _, item in materials))

    def test_living_diary_guidance_is_explicit(self):
        diary_guidance = ENTRY_BY_KEY["journal_diary"].default
        self.assertIn(diary_guidance, DIARY)
        self.assertIn("不写成逐条盘点对方发言的聊天记录汇报", diary_guidance)
        self.assertIn("生活轨迹", diary_guidance)


if __name__ == "__main__":
    unittest.main()
