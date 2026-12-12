"""Regression tests for sleep natural-variation overlap prevention, SQLite lock hygiene,
async event-loop offloading, and sandboxed iframe autofocus polish."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import re
import threading
import unittest
from unittest.mock import patch
from zoneinfo import ZoneInfo

from companion_v2.agenda.models import Frequency, Schedule
from companion_v2.agenda.planning_inputs import capture
from companion_v2.agenda.planning_output import parse_output
from companion_v2.configuration.registry import FieldRegistry
from companion_v2.conversation.state_context import ConversationStateContext
from companion_v2.execution.models import TaskContext, encode
from companion_v2.foundation.refs import AudienceRef
from companion_v2.model_gateway.routing import configuration_fields
from companion_v2.role_work.growth.management import RoleGrowthManagement
from companion_v2.role_work.growth.progress import growth_progress_profile
from companion_v2.role_work.life.scheduling import sleep_schedule_summary
from companion_v2.role_work.models import RoleActivity, RoleActivityState
from tests.test_host_application import HostFixture
from tests.test_management_access import NOW, SCOPE
from tests.test_role_life_runtime import LifeFixture
from tests.test_role_state import StateFixture, calendar_data, state_data


SHANGHAI = ZoneInfo("Asia/Shanghai")
REPO_ROOT = Path(__file__).resolve().parent.parent


def _schedule_doc(start: datetime, *, frequency: Frequency = Frequency.ONCE):
    return json.loads(encode(Schedule(start, "Asia/Shanghai", frequency)))


class SleepVariationSummaryAndPlanningTests(LifeFixture, unittest.IsolatedAsyncioTestCase):
    def test_sleep_schedule_summary_exposes_variation_margin_and_keeps_legacy_contract(self):
        legacy = sleep_schedule_summary({
            "sleep_enabled": True,
            "sleep_time": "00:30",
            "sleep_timezone": "Asia/Shanghai",
            "sleep_minutes": 480,
        })
        self.assertEqual(legacy, {
            "enabled": True,
            "sleep_time": "00:30",
            "timezone": "Asia/Shanghai",
            "duration_minutes": 480,
            "expected_wake_time": "08:30",
        })

        with_margin = sleep_schedule_summary({
            "sleep_enabled": True,
            "sleep_time": "00:30",
            "sleep_timezone": "Asia/Shanghai",
            "sleep_minutes": 480,
            "sleep_variation_minutes": 20,
        })
        self.assertEqual(with_margin["expected_wake_time"], "08:30")
        self.assertEqual(with_margin["variation_minutes"], 20)
        self.assertEqual(with_margin["latest_expected_wake_time"], "08:50")

    async def _enable_calendar(self):
        self.grant(self.important, self.task_context.scope, "calendar.read")
        self.grant(self.important, self.task_context.scope, "calendar.write")
        self.app.state_maintenance.bind(self.task_context, "原角色人格")
        from companion_v2.role_work.state.management import StateManagement
        mgr = StateManagement(self.app, self.task_context)
        st = mgr.status(self.core).unwrap()
        res = mgr.command(self.core, {
            "action": "configure",
            "operation_key": "enable-cal-sleep-margin",
            "edit_token": st["edit_token"],
            "role_edit_token": st["role_edit_token"],
            "changes": {"calendar_enabled": True, "planning_enabled": True, "planning_timezone": "Asia/Shanghai"},
        })
        self.assertTrue(res.is_success, res)

    async def test_daily_planning_projects_sleep_variation_buffer_and_blocks_overlap(self):
        await self.setup_life()
        await self._enable_calendar()
        await self.configure(
            sleep_enabled=True,
            sleep_time="00:30",
            sleep_minutes=480,
            sleep_variation_minutes=20,
            sleep_timezone="Asia/Shanghai",
        )
        # Daily plan generated at 00:05 CST BEFORE bedtime (active_sleep_window is None).
        target_now = datetime(2026, 12, 12, 0, 5, tzinfo=SHANGHAI).astimezone(timezone.utc)
        self.clock.advance(target_now - self.clock.now())
        instruction = self.app.state_maintenance.bindings[self.task_context.key][1]
        job = capture(self.app.calendar_planning, self.task_context, instruction, "daily", "daily:2026-12-12", role_global=True)

        self.assertIsNone(job["active_sleep_window"])
        self.assertTrue(job["projected_sleep_windows"], "projected sleep window must be populated before bedtime")
        _proj_start, proj_end = job["projected_sleep_windows"][0]
        self.assertGreaterEqual(
            proj_end.astimezone(SHANGHAI),
            datetime(2026, 12, 12, 8, 50, tzinfo=SHANGHAI),
            "projected sleep end must include the configured sleep_variation_minutes margin",
        )
        self.assertEqual(job["material"]["sleep_schedule"]["latest_expected_wake_time"], "08:50")
        self.assertIn("projected_sleep_windows", job["material"]["sleep_schedule"])

        payload = json.dumps({"items": [
            {"title": "晨起洗漱", "start": datetime(2026, 12, 12, 8, 30, tzinfo=SHANGHAI).isoformat(), "minutes": 45, "detail": "早起"},
            {"title": "上午练琴", "start": datetime(2026, 12, 12, 9, 0, tzinfo=SHANGHAI).isoformat(), "minutes": 60, "detail": "热身"},
        ]}, ensure_ascii=False)
        accepted, rejected = parse_output(payload, job)
        self.assertEqual([item[0]["title"] for item in accepted], ["上午练琴"])
        self.assertEqual(rejected, ({"index": 0, "code": "overlaps_projected_sleep"},))
        await self.app.close()

    async def test_another_tick_advancing_the_sleep_schedule_does_not_skip_tomorrow(self):
        await self.setup_life()
        self.addAsyncCleanup(self.app.close)
        await self.configure(sleep_enabled=True, sleep_time="02:00", sleep_timezone="UTC",
                             sleep_minutes=420, sleep_variation_minutes=0)
        routine = self.app.life_runtime.for_context(self.task_context)
        routine.refresh()
        due = routine._next_sleep
        tomorrow = due + timedelta(days=1)

        def advance_during_owner_selection(candidate):
            candidate._next_sleep_day = tomorrow.date()
            candidate._next_sleep = tomorrow
            return True

        with patch.object(self.app.life_runtime, "owns_sleep_schedule", side_effect=advance_during_owner_selection):
            self.assertFalse(routine._start_due_night_sleep(due))
        self.assertEqual((routine._next_sleep_day, routine._next_sleep), (tomorrow.date(), tomorrow))

    async def test_start_sleep_nudges_auto_planned_morning_block_and_preserves_human_edited_plans(self):
        await self.setup_life()
        await self._enable_calendar()
        await self.configure(
            sleep_enabled=True,
            sleep_time="00:30",
            sleep_minutes=480,
            sleep_variation_minutes=20,
            sleep_timezone="Asia/Shanghai",
        )
        t_seed = datetime(2026, 12, 12, 0, 10, tzinfo=SHANGHAI).astimezone(timezone.utc)
        self.clock.advance(t_seed - self.clock.now())

        # 1) Auto-planned morning wake-up block 08:30-09:15 (role-owned, daily mode)
        self.app.calendar.command(
            self.task_context,
            identifier="auto-morning-wakeup",
            action="create",
            expected_revision=0,
            operation_key="seed-auto-morning",
            data=calendar_data(
                title="赖床醒神吃早饭",
                schedule=_schedule_doc(datetime(2026, 12, 12, 8, 30, tzinfo=SHANGHAI)),
                duration_minutes=45,
            ),
            planning={"mode": "daily", "slot": "daily:2026-12-12"},
        )
        # 2) Following morning block 09:30-11:00
        self.app.calendar.command(
            self.task_context,
            identifier="auto-morning-next",
            action="create",
            expected_revision=0,
            operation_key="seed-auto-next",
            data=calendar_data(
                title="上午专注练琴",
                schedule=_schedule_doc(datetime(2026, 12, 12, 9, 30, tzinfo=SHANGHAI)),
                duration_minutes=90,
            ),
            planning={"mode": "daily", "slot": "daily:2026-12-12"},
        )
        # 3) Human-edited morning block 08:32-09:00 (must NEVER be touched!)
        self.app.calendar.command(
            self.task_context,
            identifier="human-morning-plan",
            action="create",
            expected_revision=0,
            operation_key="seed-human-morning",
            data=calendar_data(
                title="用户手调早晨安排",
                schedule=_schedule_doc(datetime(2026, 12, 12, 8, 32, tzinfo=SHANGHAI)),
                duration_minutes=28,
            ),
            planning={"mode": "daily", "slot": "daily:2026-12-12"},
            operator=self.core,
        )
        # 4) Fixed weekly schedule item 08:33-09:20 (must NEVER be touched by auto-nudge!)
        self.app.calendar.command(
            self.task_context,
            identifier="fixed-weekly-morning",
            action="create",
            expected_revision=0,
            operation_key="seed-fixed-weekly",
            data=calendar_data(
                title="固定早间安排",
                schedule=_schedule_doc(datetime(2026, 12, 12, 8, 33, tzinfo=SHANGHAI)),
                duration_minutes=47,
            ),
            planning={"mode": "daily", "fixed": True, "source": "weekly_schedule"},
        )

        # Physical night sleep begins at 00:35 CST -> 480m -> planned wake 08:35 CST (5m overlap with 08:30!).
        # Note: bypass calendar_wake_alarm cap here only to verify the nudge guard itself never mutates fixed plans.
        t_sleep = datetime(2026, 12, 12, 0, 35, tzinfo=SHANGHAI).astimezone(timezone.utc)
        self.clock.advance(t_sleep - self.clock.now())
        with patch.object(self.manager.life, "calendar_wake_alarm", return_value=None):
            saved = self.manager.life.start_sleep("daily-sleep-2026-12-12", 480, sleep_kind="night")
        self.assertEqual(saved.work.due_at.astimezone(SHANGHAI), datetime(2026, 12, 12, 8, 35, tzinfo=SHANGHAI))

        nudged = self.app.calendar.records.get(self.task_context, "auto-morning-wakeup")
        self.assertEqual(
            datetime.fromisoformat(nudged["schedule"]["anchor"]).astimezone(SHANGHAI),
            datetime(2026, 12, 12, 8, 35, tzinfo=SHANGHAI),
        )
        self.assertEqual(nudged["duration_minutes"], 40, "08:30-09:15 must trim cleanly to 08:35-09:15")
        self.assertNotEqual((nudged.get("changed_by") or {}).get("kind"), "human")

        # Following block untouched
        later = self.app.calendar.records.get(self.task_context, "auto-morning-next")
        self.assertEqual(
            datetime.fromisoformat(later["schedule"]["anchor"]).astimezone(SHANGHAI),
            datetime(2026, 12, 12, 9, 30, tzinfo=SHANGHAI),
        )

        # Human-edited block 100% untouched!
        human = self.app.calendar.records.get(self.task_context, "human-morning-plan")
        self.assertEqual(human["revision"], 1)
        self.assertEqual(
            datetime.fromisoformat(human["schedule"]["anchor"]).astimezone(SHANGHAI),
            datetime(2026, 12, 12, 8, 32, tzinfo=SHANGHAI),
        )
        self.assertEqual(human["duration_minutes"], 28)

        # Fixed weekly schedule item 100% untouched!
        fixed = self.app.calendar.records.get(self.task_context, "fixed-weekly-morning")
        self.assertEqual(fixed["revision"], 1)
        self.assertEqual(
            datetime.fromisoformat(fixed["schedule"]["anchor"]).astimezone(SHANGHAI),
            datetime(2026, 12, 12, 8, 33, tzinfo=SHANGHAI),
        )
        self.assertEqual(fixed["duration_minutes"], 47)
        await self.app.close()


class GrowthProgressLockHygieneTests(HostFixture, unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        super().setUp()
        self.profiles += (growth_progress_profile("primary", max_output_tokens=64),)
        self.registry = FieldRegistry(
            version="growth-progress-lock.v1",
            fields=configuration_fields(self.profiles),
        )

    async def test_next_receipts_scans_and_prepares_outside_write_transaction(self):
        host = await self.start()
        try:
            app = host.application
            source = host.inbound.ingest(self.event("growth-source-lock"), capability="text").unwrap().source
            context = TaskContext(
                self.important,
                self.identity.resolve_role(SCOPE, observed_at=NOW).unwrap(),
                AudienceRef(SCOPE, (self.important.subject,)),
            )
            app.state_maintenance.bind(context, "原角色人格提示")
            manager = RoleGrowthManagement(app.role_growth)
            token = manager.list(operator=self.core, context=context).unwrap()["create_token"]
            proposed = manager.create(
                operator=self.core, context=context, view_token=token,
                operation_key="growth-proposal-lock", kind="goal", title="练习水彩",
                description="记录练习过程。", sources=(source,),
            ).unwrap()["item"]
            manager.command(
                operator=self.core, context=context, growth_id=proposed["growth_id"],
                expected_revision=proposed["revision"], view_token=proposed["view_token"],
                operation_key="growth-confirm-lock", action="confirm",
            ).unwrap()

            activity = app.role_life.add_activity(RoleActivity(
                "sketch-walk-lock",
                context.role_binding.role.subject_id,
                context.scope,
                app.now(),
                RoleActivityState.ACTIVE,
                description="到河边写生",
            ))
            app.role_life.transition_activity(
                activity.activity_id, owner=activity.owner, expected_revision=activity.revision,
                state=RoleActivityState.COMPLETED, operation_id="complete-sketch-walk-lock",
                observed_at=app.now(), checkpoint="记录了桥边的颜色。",
            )

            depths_during_prepare = []
            orig_prepare = app.growth_progress.prepare

            def spy_prepare(*args, **kwargs):
                depths_during_prepare.append(app.runtime._write_depth)
                return orig_prepare(*args, **kwargs)

            with patch.object(app.growth_progress, "prepare", side_effect=spy_prepare):
                selected = app.growth_progress._next_receipts(context, limit=1)

            self.assertEqual(len(selected), 1)
            self.assertTrue(depths_during_prepare, "prepare() should have been invoked")
            self.assertEqual(
                depths_during_prepare,
                [0] * len(depths_during_prepare),
                "_next_receipts() must never hold a SQLite write transaction while scanning/preparing receipts",
            )

            # Second scan with no cursor advancement must not even open a write transaction.
            tx_calls = 0
            orig_tx = app.runtime.transaction

            def spy_tx(*args, **kwargs):
                nonlocal tx_calls
                tx_calls += 1
                return orig_tx(*args, **kwargs)

            with patch.object(app.runtime, "transaction", side_effect=spy_tx):
                second = app.growth_progress._next_receipts(context, limit=1)

            self.assertEqual(second, selected)
            self.assertEqual(tx_calls, 0, "unchanged cursor must not acquire a SQLite write transaction")
        finally:
            await host.application.close()


class StateContextAndAsyncOffloadTests(StateFixture, unittest.IsolatedAsyncioTestCase):
    async def test_state_context_capture_reads_and_calendar_run_outside_write_transaction(self):
        _host, app, context, manager = self.setup_state()
        try:
            self.grant(context.actor, context.scope, "calendar.read")
            self.grant(context.actor, context.scope, "calendar.write")
            self.configure(manager, enabled=True, calendar_enabled=True)
            app.role_state.write(
                context,
                data=state_data(mood="平稳"),
                expected_revision=0,
                operation_key="seed-state-lock",
            )
            app.calendar.command(
                context,
                identifier="cal-lock",
                action="create",
                expected_revision=0,
                operation_key="seed-cal-lock",
                data=calendar_data(
                    title="下午看书",
                    schedule=_schedule_doc(self.clock.now() + timedelta(minutes=30)),
                    duration_minutes=45,
                ),
            )

            state_ctx = ConversationStateContext(app.role_state, calendar=app.calendar)
            occ_depths = []
            read_depths = []
            orig_occ = app.calendar.occurrences
            orig_read = app.role_state.read

            def spy_occ(*args, **kwargs):
                occ_depths.append(app.runtime._write_depth)
                return orig_occ(*args, **kwargs)

            def spy_read(*args, **kwargs):
                read_depths.append(app.runtime._write_depth)
                return orig_read(*args, **kwargs)

            with (
                patch.object(app.calendar, "occurrences", side_effect=spy_occ),
                patch.object(app.role_state, "read", side_effect=spy_read),
            ):
                snap = state_ctx.capture(context, self.clock.now())

            self.assertIsNotNone(snap)
            self.assertEqual(snap["projection_version"], 3)
            self.assertIn("source", snap)
            self.assertIn("schedule_source", snap)
            self.assertEqual(occ_depths, [0], "calendar.occurrences must run outside SQLite write lock")
            self.assertEqual(read_depths, [0], "role_state.read must run outside SQLite write lock")

            # Calling capture() inside an existing outer transaction (e.g. messages.py) still works cleanly.
            with app.runtime.transaction():
                nested_snap = state_ctx.capture(context, self.clock.now())
            self.assertIsNotNone(nested_snap)
            self.assertEqual(nested_snap["projection_version"], 3)

            # Async calendar.occurrences_async offloads off the event loop thread.
            loop_tid = threading.get_ident()
            occ_threads = []

            def track_thread(*args, **kwargs):
                occ_threads.append(threading.get_ident())
                return orig_occ(*args, **kwargs)

            with patch.object(app.calendar, "occurrences", side_effect=track_thread):
                async_page = await app.calendar.occurrences_async(
                    context,
                    start=self.clock.now(),
                    end=self.clock.now() + timedelta(hours=3),
                )
            self.assertEqual(len(async_page["items"]), 1)
            self.assertEqual(len(occ_threads), 1)
            self.assertNotEqual(occ_threads[0], loop_tid, "occurrences_async must run on a worker thread")
        finally:
            await app.close()

    async def test_presence_sync_status_offloads_desired_off_event_loop(self):
        from companion_v2.delivery.presence import PresenceCoordinator
        from types import SimpleNamespace as NS

        _host, app, context, manager = self.setup_state()
        try:
            self.grant(context.actor, context.scope, "calendar.read")
            self.configure(manager, enabled=True, calendar_enabled=True)
            loop_tid = threading.get_ident()
            seen_threads = []

            def fake_desired(_ctx):
                seen_threads.append(threading.get_ident())
                return None

            presence = PresenceCoordinator(app, NS())
            presence.contexts[context.key] = context
            with (
                patch.object(presence, "_candidates", return_value={"acc-1": (context,)}),
                patch.object(presence, "desired", side_effect=fake_desired),
            ):
                await presence._sync_status()

            self.assertEqual(len(seen_threads), 1)
            self.assertNotEqual(seen_threads[0], loop_tid, "_sync_status must run desired() off the event loop")
        finally:
            await app.close()


class NativePerceptionSnapshotScopeTests(unittest.TestCase):
    def test_runtime_bundle_releases_read_snapshot_before_independent_projections(self):
        import ast

        src = (REPO_ROOT / "astrbot_host" / "native_perception_api.py").read_text(encoding="utf-8")
        tree = ast.parse(src)
        read_bundle = None
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef) and node.name == "_read_bundle":
                read_bundle = node
                break
        self.assertIsNotNone(read_bundle)
        with_stmts = [stmt for stmt in read_bundle.body if isinstance(stmt, ast.With)]
        self.assertEqual(len(with_stmts), 1, "_read_bundle should use one tightly scoped ExitStack snapshot")
        snapshot_attrs = {
            sub.attr
            for sub in ast.walk(with_stmts[0])
            if isinstance(sub, ast.Attribute)
        }
        outside_attrs = {
            sub.attr
            for stmt in read_bundle.body
            if stmt is not with_stmts[0]
            for sub in ast.walk(stmt)
            if isinstance(sub, ast.Attribute)
        }
        for decoupled in ("read_overview_projection", "_load_materials_payload", "transcribe"):
            self.assertNotIn(decoupled, snapshot_attrs, f"{decoupled} must run after releasing core read_snapshot")
            self.assertIn(decoupled, outside_attrs, f"{decoupled} must remain inside _read_bundle off-loop")


class WebUIAutofocusPolishTests(unittest.TestCase):
    def test_cottage_webui_has_no_static_autofocus_and_guards_reading_dialog_focus(self):
        cottage_dir = REPO_ROOT / "pages" / "陪伴小屋"
        hits = []
        for path in sorted(cottage_dir.rglob("*")):
            if path.is_file() and path.suffix in (".html", ".js", ".mjs", ".cjs"):
                text = path.read_text(encoding="utf-8")
                if re.search(r"\bautofocus\b", text, re.IGNORECASE):
                    hits.append(path.relative_to(cottage_dir).as_posix())
        self.assertEqual(hits, [], f"Static autofocus found in Cottage WebUI: {hits}")

        product_js = (cottage_dir / "product-page.js").read_text(encoding="utf-8")
        self.assertIn("window.top === window || document.hasFocus?.()", product_js)


if __name__ == "__main__":
    unittest.main()
