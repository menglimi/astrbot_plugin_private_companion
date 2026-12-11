"""Regression tests for single-timeline non-overlapping agenda planning and active_since inventory."""

from __future__ import annotations

import ast
from datetime import datetime, time, timedelta, timezone
import json
from pathlib import Path
import unittest
from unittest.mock import patch
from zoneinfo import ZoneInfo

from companion_v2.agenda.models import Schedule
from companion_v2.agenda.planning import planning_profile
from companion_v2.agenda.planning_inputs import capture
from companion_v2.agenda.planning_output import intervals_overlap, parse_intervention, parse_output
from companion_v2.configuration.registry import FieldRegistry
from companion_v2.execution.models import encode
from companion_v2.model_gateway.routing import configuration_fields
from companion_v2.role_work.growth.progress import growth_progress_profile
from tests.test_management_access import NOW
from tests.test_role_state import StateFixture
from tests.test_role_tool_loop import answered


REPO_ROOT = Path(__file__).resolve().parent.parent


class SingleTimelineAgendaNoOverlapTests(StateFixture, unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        super().setUp()
        self.profiles += (
            planning_profile("primary", max_output_tokens=100),
            growth_progress_profile("primary", max_output_tokens=100),
        )
        self.registry = FieldRegistry(version="planning-tests", fields=configuration_fields(self.profiles))
        self.instruction = "这是原角色，喜欢练琴也愿意阅读和休息。"

    async def ready(self, *, at_local: datetime):
        host, app, context, manager = self.setup_state()
        self.configure(
            manager,
            calendar_enabled=True,
            planning_enabled=True,
            planning_timezone="Asia/Shanghai",
        )
        await self.start(host)
        app.state_maintenance.bind(context, self.instruction)
        at_utc = at_local.astimezone(timezone.utc)
        self.clock.set(at_utc)
        app.calendar_planning.next_checks[context.key] = at_utc + timedelta(days=1)
        return app, context, manager

    def _create_role_plan(
        self,
        app,
        context,
        *,
        identifier,
        title,
        start_dt,
        minutes,
        mode="daily",
        tz="Asia/Shanghai",
        changed_by=None,
        reminder_id=None,
    ):
        schedule = json.loads(encode(Schedule(start_dt, tz)))
        event = {
            "kind": "role_plan",
            "title": title,
            "detail": f"{title} 详情",
            "schedule": schedule,
            "duration_minutes": minutes,
            "presence": title[:8],
        }
        planning_meta = {
            "mode": mode,
            "slot": f"{mode}:{tz}:{start_dt.astimezone(ZoneInfo(tz)).date().isoformat()}",
        }
        app.calendar.command(
            context,
            identifier=identifier,
            action="create",
            expected_revision=0,
            operation_key=f"seed:{identifier}",
            data=event,
            sources=(),
            planning=planning_meta,
        )
        if changed_by is not None or reminder_id is not None:
            role_key = app.calendar.records.role_key(context)
            row = self.runtime.read_one(
                "SELECT record_json FROM calendar_records WHERE owner_key = ? AND record_id = ?",
                (role_key, identifier),
            )
            doc = json.loads(row["record_json"])
            if changed_by is not None:
                doc["changed_by"] = changed_by
            if reminder_id is not None:
                doc["reminder_id"] = reminder_id
            with self.runtime.transaction() as conn:
                conn.execute(
                    "UPDATE calendar_records SET record_json = ? WHERE owner_key = ? AND record_id = ?",
                    (encode(doc), role_key, identifier),
                )

    async def test_active_since_prevents_old_history_from_crowding_out_today_and_computes_free_from(self):
        tz = ZoneInfo("Asia/Shanghai")
        # 2 days after fixture NOW at 09:57 CST (guaranteed strictly >= clock.now())
        base_day = (NOW.astimezone(tz) + timedelta(days=2)).date()
        now_local = datetime.combine(base_day, time(9, 57), tzinfo=tz)
        app, context, _manager = await self.ready(at_local=now_local)

        # Seed 120 historical role_plan rows from 45+ days ago with IDs sorting BEFORE today's IDs!
        hist_base = now_local - timedelta(days=60)
        for idx in range(120):
            self._create_role_plan(
                app,
                context,
                identifier=f"planned-0000-hist-{idx:04d}",
                title=f"历史旧日程-{idx:03d}-" + ("充字" * 20),
                start_dt=hist_base + timedelta(hours=idx * 6),
                minutes=60,
                mode="daily",
            )

        # Seed today's elapsed breakfast (08:45-09:30) and in-progress practice (09:45-12:00)
        # with lexicographically late IDs (would be truncated past limit=100 without active_since!)
        self._create_role_plan(
            app,
            context,
            identifier="planned-zzzz-breakfast",
            title="起床洗漱与暖胃早餐",
            start_dt=datetime.combine(base_day, time(8, 45), tzinfo=tz),
            minutes=45,
        )
        self._create_role_plan(
            app,
            context,
            identifier="planned-zzzz-practice",
            title="上午开手热身与主曲目慢练",
            start_dt=datetime.combine(base_day, time(9, 45), tzinfo=tz),
            minutes=135,
        )
        # Seed a future auto-daily item that WILL be in refresh_plans (14:00-15:00)
        self._create_role_plan(
            app,
            context,
            identifier="planned-zzzz-afternoon",
            title="旧下午待替换计划",
            start_dt=datetime.combine(base_day, time(14, 0), tzinfo=tz),
            minutes=60,
        )

        job = capture(
            app.calendar_planning,
            context,
            self.instruction,
            "daily",
            f"daily:Asia/Shanghai:{base_day.isoformat()}:settings:test",
            role_global=True,
        )

        # 1. Both today's morning items MUST be visible at the top of material["calendar"]
        cal_titles = [item["title"] for item in job["material"]["calendar"]]
        self.assertIn("起床洗漱与暖胃早餐", cal_titles)
        self.assertIn("上午开手热身与主曲目慢练", cal_titles)
        self.assertEqual(cal_titles[:2], ["起床洗漱与暖胃早餐", "上午开手热身与主曲目慢练"])
        # Old history from 30-60 days ago must be filtered out by active_since
        self.assertFalse(any(t.startswith("历史旧日程-") for t in cal_titles))

        # 2. occupied_intervals includes both kept morning items (excludes refresh_plans 14:00-15:00)
        self.assertEqual(len(job["occupied_intervals"]), 2)
        expected_free_from = datetime.combine(base_day, time(12, 0), tzinfo=tz).astimezone(timezone.utc)
        self.assertEqual(job["free_from"], expected_free_from)
        self.assertEqual(
            datetime.fromisoformat(job["material"]["free_from"]).astimezone(timezone.utc),
            expected_free_from,
        )
        today_sched = job["material"]["today_already_scheduled"]
        self.assertEqual([item["title"] for item in today_sched], ["起床洗漱与暖胃早餐", "上午开手热身与主曲目慢练"])
        self.assertEqual([item["status"] for item in today_sched], ["elapsed", "in_progress"])

    def test_parse_output_rejects_overlapping_existing_and_intra_batch_items(self):
        tz = ZoneInfo("Asia/Shanghai")
        at = datetime(2026, 4, 15, 9, 57, tzinfo=tz).astimezone(timezone.utc)
        end = datetime(2026, 4, 16, 0, 0, tzinfo=tz).astimezone(timezone.utc)
        occ_start = datetime(2026, 4, 15, 9, 45, tzinfo=tz).astimezone(timezone.utc)
        occ_end = datetime(2026, 4, 15, 12, 0, tzinfo=tz).astimezone(timezone.utc)
        job = {
            "mode": "daily",
            "slot": "daily:Asia/Shanghai:2026-04-15",
            "at": at,
            "end": end,
            "settings": {"planning_timezone": "Asia/Shanghai", "planning_max_items": 10},
            "goal_refs": {},
            "calendar_refs": {},
            "existing": [],
            "occupied_intervals": ((occ_start, occ_end),),
        }
        llm_payload = {
            "items": [
                # Overlaps occupied 09:45-12:00
                {"title": "起床洗漱与甜味早餐", "start": "2026-04-15T10:05:00+08:00", "minutes": 35, "detail": "重复早餐"},
                # Overlaps occupied 09:45-12:00
                {"title": "上午开手与独奏曲目慢练", "start": "2026-04-15T10:50:00+08:00", "minutes": 80, "detail": "重复练琴"},
                # Back-to-back at 12:00-13:00 -> ALLOWED!
                {"title": "午餐与午间小憩", "start": "2026-04-15T12:00:00+08:00", "minutes": 60, "detail": "午饭"},
                # Overlaps same-run item 12:00-13:00 -> REJECTED!
                {"title": "重叠的午间活动", "start": "2026-04-15T12:30:00+08:00", "minutes": 45, "detail": "冲突"},
                # Free afternoon slot 14:00-16:00 -> ALLOWED!
                {"title": "下午深度练琴", "start": "2026-04-15T14:00:00+08:00", "minutes": 120, "detail": "练琴"},
            ]
        }

        accepted, rejected = parse_output(json.dumps(llm_payload, ensure_ascii=False), job)

        self.assertEqual([ev["title"] for ev, _ in accepted], ["午餐与午间小憩", "下午深度练琴"])
        self.assertEqual(
            list(rejected),
            [
                {"index": 0, "code": "overlapping_plan"},
                {"index": 1, "code": "overlapping_plan"},
                {"index": 3, "code": "overlapping_plan"},
            ],
        )
        # Back-to-back check helper sanity
        self.assertFalse(intervals_overlap(occ_start, occ_end, occ_end, occ_end + timedelta(hours=1)))
        self.assertTrue(
            intervals_overlap(occ_start, occ_end, occ_start + timedelta(minutes=20), occ_end + timedelta(minutes=10))
        )

    def test_intervention_creation_cannot_persist_or_project_a_private_share_seed(self):
        at = datetime(2026, 4, 15, 10, tzinfo=ZoneInfo("Asia/Shanghai"))
        job = {"at": at, "end": at + timedelta(days=1),
               "settings": {"planning_timezone": "Asia/Shanghai", "planning_max_items": 4},
               "material": {"calendar": []}, "calendar_refs": {}, "allow_share_seed": True}
        result, rejected = parse_intervention({"changes": [{
            "action": "create", "title": "留出午休", "detail": "休息一会",
            "start": (at + timedelta(hours=2)).isoformat(), "minutes": 25,
            "share_seed": "本窗口私聊里的内容",
        }]}, job)
        self.assertEqual(rejected, ())
        self.assertEqual(len(result), 1)
        self.assertNotIn("share_seed", json.dumps(result[0], ensure_ascii=False))
        self.assertNotIn("本窗口私聊里的内容", json.dumps(result[0], ensure_ascii=False))

    async def test_commit_time_cancels_stale_unstarted_overlap_and_drops_immutable_overlap(self):
        tz = ZoneInfo("Asia/Shanghai")
        base_day = (NOW.astimezone(tz) + timedelta(days=2)).date()
        day_iso = base_day.isoformat()
        now_local = datetime.combine(base_day, time(9, 57), tzinfo=tz)
        app, context, _manager = await self.ready(at_local=now_local)

        # 1. In-progress immutable item (09:45-12:00)
        self._create_role_plan(
            app,
            context,
            identifier="planned-in-progress",
            title="上午开手热身与主曲目慢练",
            start_dt=datetime.combine(base_day, time(9, 45), tzinfo=tz),
            minutes=135,
            mode="daily",
        )
        # 2. Human-edited immutable item (15:00-16:00)
        self._create_role_plan(
            app,
            context,
            identifier="planned-human-pinned",
            title="主人约定的下午茶",
            start_dt=datetime.combine(base_day, time(15, 0), tzinfo=tz),
            minutes=60,
            mode="daily",
            changed_by={"kind": "human", "id": "owner"},
        )
        # 3. Stale unstarted auto-daily item (13:00-14:30)
        self._create_role_plan(
            app,
            context,
            identifier="planned-stale-auto",
            title="旧自动午后计划",
            start_dt=datetime.combine(base_day, time(13, 0), tzinfo=tz),
            minutes=90,
            mode="daily",
        )

        # First test with refresh=True (replan): refresh_plans clears stale-auto, parser blocks 10:05 and 15:30.
        payload_1 = json.dumps(
            {
                "items": [
                    {"title": "重复早餐", "start": f"{day_iso}T10:05:00+08:00", "minutes": 35, "detail": "应被拦截"},
                    {"title": "新午后阅读", "start": f"{day_iso}T13:15:00+08:00", "minutes": 60, "detail": "替代旧自动计划"},
                    {"title": "冲突下午茶", "start": f"{day_iso}T15:30:00+08:00", "minutes": 45, "detail": "不可覆盖人工计划"},
                    {"title": "傍晚散步", "start": f"{day_iso}T17:00:00+08:00", "minutes": 60, "detail": "自由时段"},
                ]
            },
            ensure_ascii=False,
        )

        async def respond_1(_envelope):
            return answered(payload_1)

        self.model_behavior = respond_1
        report_1 = await app.calendar_planning.run(
            context,
            self.instruction,
            mode="daily",
            slot=f"daily:Asia/Shanghai:{day_iso}:manual:1",
            manual=True,
            refresh=True,
        )
        self.assertEqual(report_1["state"], "succeeded", report_1)

        day_start = datetime.combine(base_day, time(0, 0), tzinfo=tz)
        day_end = day_start + timedelta(days=1)
        occs = [
            item
            for item in app.calendar.occurrences(context, start=day_start, end=day_end)["items"]
            if item["kind"] == "role_plan" and item["state"] == "accepted"
        ]
        titles = [item["title"] for item in occs]
        self.assertIn("上午开手热身与主曲目慢练", titles)
        self.assertIn("主人约定的下午茶", titles)
        self.assertIn("新午后阅读", titles)
        self.assertIn("傍晚散步", titles)
        self.assertNotIn("重复早餐", titles)
        self.assertNotIn("冲突下午茶", titles)
        self.assertNotIn("旧自动午后计划", titles)

        # Verify strict single-timeline non-overlapping invariant across ALL accepted role_plans!
        windows = sorted(
            (datetime.fromisoformat(item["start"]), datetime.fromisoformat(item["end"]), item["title"])
            for item in occs
        )
        for idx in range(len(windows) - 1):
            self.assertLessEqual(
                windows[idx][1],
                windows[idx + 1][0],
                f"Overlapping accepted role plans found: {windows[idx]} vs {windows[idx + 1]}",
            )

        # Second test: direct commit-time stale overlap cancellation (a stale unstarted auto-daily plan
        # and a human plan inserted concurrently AFTER capture so commit-time guard handles both atomically!)
        self._create_role_plan(
            app,
            context,
            identifier="planned-concurrent-stale",
            title="并发旧自动晚间计划",
            start_dt=datetime.combine(base_day, time(19, 0), tzinfo=tz),
            minutes=60,
            mode="daily",
        )
        self._create_role_plan(
            app,
            context,
            identifier="planned-concurrent-human",
            title="并发人工晚间计划",
            start_dt=datetime.combine(base_day, time(20, 30), tzinfo=tz),
            minutes=60,
            mode="daily",
            changed_by={"kind": "human", "id": "owner"},
        )
        orig_capture = capture

        def capture_stale_snapshot(*args, **kwargs):
            job = orig_capture(*args, **kwargs)
            job["occupied_intervals"] = ()
            job["refresh_plans"] = []
            return job

        payload_2 = json.dumps(
            {
                "items": [
                    {"title": "新晚间读谱", "start": f"{day_iso}T19:15:00+08:00", "minutes": 45, "detail": "原子取消旧自动计划"},
                    {"title": "企图覆盖人工晚间", "start": f"{day_iso}T20:45:00+08:00", "minutes": 30, "detail": "事务内应丢弃"},
                ]
            },
            ensure_ascii=False,
        )

        async def respond_2(_envelope):
            return answered(payload_2)

        self.model_behavior = respond_2
        with patch("companion_v2.agenda.planning.capture", side_effect=capture_stale_snapshot):
            report_2 = await app.calendar_planning.run(
                context,
                self.instruction,
                mode="daily",
                slot=f"daily:Asia/Shanghai:{day_iso}:manual:2",
                manual=True,
                refresh=False,
            )
        self.assertEqual(report_2["state"], "succeeded", report_2)

        occs2 = [
            item
            for item in app.calendar.occurrences(context, start=day_start, end=day_end)["items"]
            if item["kind"] == "role_plan" and item["state"] == "accepted"
        ]
        titles2 = [item["title"] for item in occs2]
        self.assertIn("新晚间读谱", titles2)
        self.assertNotIn("并发旧自动晚间计划", titles2, "stale unstarted auto-daily overlap must be atomically cancelled")
        self.assertIn("并发人工晚间计划", titles2)
        self.assertNotIn("企图覆盖人工晚间", titles2, "candidate overlapping immutable human plan must be dropped at commit")

        windows2 = sorted(
            (datetime.fromisoformat(item["start"]), datetime.fromisoformat(item["end"]), item["title"])
            for item in occs2
        )
        for idx in range(len(windows2) - 1):
            self.assertLessEqual(windows2[idx][1], windows2[idx + 1][0])

    def test_companion_v2_ast_purity_allows_required_lazy_host_adapters(self):
        checked_dirs = (
            "role_work",
            "conversation",
            "agenda",
            "references",
            "host",
            "proactive",
            "model_gateway",
            "capabilities",
            "execution",
            "screen",
            "together",
            "decision",
            "delivery",
        )
        allowed_lazy_adapters = {
            "astrbot_host.core_reply_perception",
            "astrbot_host.native_extensions.image_native.types",
        }
        violations = []
        for sub in checked_dirs:
            sub_dir = REPO_ROOT / "companion_v2" / sub
            if not sub_dir.exists():
                continue
            for py_file in sorted(sub_dir.rglob("*.py")):
                tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
                for node in ast.walk(tree):
                    if isinstance(node, ast.Import):
                        for alias in node.names:
                            if (alias.name.split(".")[0] in ("astrbot", "astrbot_host")
                                    and alias.name not in allowed_lazy_adapters):
                                violations.append(f"{py_file.relative_to(REPO_ROOT)}:{node.lineno}")
                    elif isinstance(node, ast.ImportFrom) and node.module:
                        if (node.module.split(".")[0] in ("astrbot", "astrbot_host")
                                and node.module not in allowed_lazy_adapters):
                            violations.append(f"{py_file.relative_to(REPO_ROOT)}:{node.lineno}")
        self.assertEqual(violations, [])


if __name__ == "__main__":
    unittest.main()
