"""Regression tests for Issue #1240: calendar source deadlock, pagination starvation, and presence fallback."""

from __future__ import annotations

from dataclasses import replace
from datetime import timedelta
import json
from types import SimpleNamespace
import unittest

from astrbot_host.core_reply_observations import CoreReplyObservations
from companion_v2.agenda.models import Frequency, Schedule
from companion_v2.agenda.planning import planning_profile
from companion_v2.configuration.registry import FieldRegistry
from companion_v2.conversation.models import InboundConversationEvent
from companion_v2.execution.models import TaskContext, TaskError, encode
from companion_v2.foundation.refs import AudienceRef
from companion_v2.identity_policy.interventions import CALENDAR_INTERVENTION
from companion_v2.identity_policy.personas import ConversationRoute
from companion_v2.model_gateway.routing import configuration_fields
from companion_v2.role_work.growth.progress import growth_progress_profile
from tests.test_management_access import NOW
from tests.test_role_presence import FakePresence
from tests.test_role_state import StateFixture, calendar_data, state_data
from tests.test_role_tool_loop import answered


class CalendarSourceDeadlockAndPresenceFallbackTests(StateFixture, unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        super().setUp()
        self.profiles += (
            planning_profile("primary", max_output_tokens=200),
            growth_progress_profile("primary", max_output_tokens=100),
        )
        self.registry = FieldRegistry(version="deadlock-tests", fields=configuration_fields(self.profiles))

    async def test_manual_planning_decouples_role_plan_sources_so_chat_recall_never_bricks_day(self):
        host, app, context, manager = self.setup_state()
        self.configure(manager, calendar_enabled=True, planning_enabled=True)
        await self.start(host)
        app.state_maintenance.bind(context, "喜欢安静读书与散步的角色。")
        app.calendar_planning.next_checks[context.key] = NOW + timedelta(days=1)

        # Complete a chat turn so conversation_inputs holds a recent private message source.
        async def _reply_once(_env):
            return answered("好的，待会见。")

        self.model_behavior = _reply_once
        batch = host.receive(self.event("recent-chat-msg")).unwrap()
        self.advance(app)
        self.assertEqual((await self.done(app, batch))["state"], "complete")
        chat_row = app.runtime.read_one(
            "SELECT event_json FROM conversation_inputs WHERE batch_id = ? LIMIT 1",
            (batch,),
        )
        from companion_v2.conversation.messages import event_from_document
        chat_source = event_from_document(json.loads(chat_row["event_json"]), context).source

        # Manual daily planning produces 8 shared role_plans while referencing recent chat.
        items_payload = [
            {
                "title": f"日程片段 {idx + 1}",
                "start": (self.clock.now() + timedelta(minutes=30 * (idx + 1))).isoformat(),
                "minutes": 20,
                "detail": f"按计划做第 {idx + 1} 件事",
                "presence": f"状态{idx + 1}",
            }
            for idx in range(8)
        ]

        async def _plan_eight(_env):
            return answered(json.dumps({"items": items_payload}, ensure_ascii=False))

        self.model_behavior = _plan_eight
        bound_context, bound_instruction = app.state_maintenance.bindings[context.key][:2]
        report = await app.calendar_planning.run(
            bound_context,
            bound_instruction,
            mode="daily",
            slot="manual-eight",
            manual=True,
        )
        self.assertEqual((report["state"], report["saved"]), ("succeeded", 8), report)

        # Also create a private commitment explicitly bound to the same chat_source.
        app.calendar.command(
            context,
            identifier="explicit-commitment",
            action="create",
            expected_revision=0,
            operation_key="explicit-commitment",
            data=calendar_data(kind="commitment", title="明天一起喝咖啡"),
            sources=(chat_source,),
        )

        # Verify role_plans have sources=[] and carry non-blocking planning.reference_hints.
        before = app.calendar.inventory(context, limit=20)
        plans = [item for item in before["items"] if item["kind"] == "role_plan"]
        self.assertEqual(len(plans), 8)
        for plan in plans:
            self.assertEqual(plan["sources"], [])
            hints = plan["planning"].get("reference_hints") or []
            self.assertTrue(any(hint["source_id"] == chat_source.source_id for hint in hints))

        # Revoke the chat message source: all 8 role_plans survive intact, only the commitment is gated.
        self.revoke_source(app, chat_source)
        after = app.calendar.inventory(context, limit=20)
        self.assertEqual(len(after["items"]), 8)
        self.assertEqual(after["skipped"], 1)

        # Another private window of the same role can read all 8 role_plans with zero audience errors.
        other_scope = replace(
            context.scope,
            native_scope_id="other-private",
            conversation_id="conversation-other",
            session_id="session-other",
        )
        self.personas.register_route(ConversationRoute(other_scope, user=self.important.subject), observed_at=NOW)
        self.grant(self.important, other_scope, "conversation.reply")
        other_context = TaskContext(
            self.important,
            self.identity.resolve_role(other_scope, observed_at=NOW).unwrap(),
            AudienceRef(other_scope, (self.important.subject,)),
        )
        other_inv = app.calendar.inventory(other_context, limit=20)
        self.assertEqual(len(other_inv["items"]), 8)
        self.assertEqual(other_inv["skipped"], 0)

    async def test_cancel_exempts_revoked_sources_and_daily_refresh_replaces_stale_plans(self):
        host, app, context, manager = self.setup_state()
        self.configure(manager, calendar_enabled=True, planning_enabled=True)
        await self.start(host)
        app.state_maintenance.bind(context, "按时整理生活的角色。")
        app.calendar_planning.next_checks[context.key] = NOW + timedelta(days=1)

        legacy_source = self.source(app, context, "legacy-plan-source")
        plan_data = calendar_data(
            title="旧版绑定来源的日程",
            schedule=json.loads(encode(Schedule(NOW + timedelta(hours=2), "Asia/Shanghai"))),
            duration_minutes=30,
        )
        app.calendar.command(
            context,
            identifier="legacy-broken-plan",
            action="create",
            expected_revision=0,
            operation_key="legacy-broken-plan",
            data=plan_data,
            sources=(legacy_source,),
            planning={"mode": "daily", "slot": "daily:old"},
        )
        app.calendar.command(
            context,
            identifier="legacy-manual-cancel",
            action="create",
            expected_revision=0,
            operation_key="legacy-manual-cancel",
            data=calendar_data(kind="commitment", title="带失效来源的约定"),
            sources=(legacy_source,),
        )
        self.revoke_source(app, legacy_source)

        # Non-cancel mutations still fail when old sources are revoked.
        with self.assertRaises(TaskError):
            app.calendar.command(
                context,
                identifier="legacy-broken-plan",
                action="presence",
                expected_revision=1,
                operation_key="try-presence-revoked",
                data={"presence": "散步中"},
            )
        # Cancel with stale revision still fails with record_revision_conflict.
        with self.assertRaises(TaskError) as conflict:
            app.calendar.command(
                context,
                identifier="legacy-manual-cancel",
                action="cancel",
                expected_revision=0,
                operation_key="stale-cancel",
            )
        self.assertEqual(conflict.exception.code, "record_revision_conflict")

        # Cancel with exact expected_revision succeeds despite revoked old sources.
        cancelled_receipt = app.calendar.command(
            context,
            identifier="legacy-manual-cancel",
            action="cancel",
            expected_revision=1,
            operation_key="force-cancel-revoked",
            operator=self.core,
        )
        self.assertEqual(cancelled_receipt["state"], "cancelled")

        # Daily refresh includes the broken legacy daily plan in _daily_replacements and cancels it.
        fresh_item = {
            "title": "全新的今日安排",
            "start": (NOW + timedelta(hours=3)).isoformat(),
            "minutes": 45,
            "detail": "顺利替代旧安排",
        }

        async def _plan_fresh(_env):
            return answered(json.dumps({"items": [fresh_item]}, ensure_ascii=False))

        self.model_behavior = _plan_fresh
        refreshed = await app.calendar_planning.run(
            context,
            app.state_maintenance.bindings[context.key][1],
            mode="daily",
            slot="daily-heal-refresh",
            manual=True,
            refresh=True,
        )
        self.assertEqual((refreshed["state"], refreshed["saved"], refreshed["replaced"]), ("succeeded", 1, 1), refreshed)
        self.assertEqual(app.calendar.records.get(context, "legacy-broken-plan")["state"], "cancelled")
        inv = app.calendar.inventory(context)
        self.assertEqual([item["title"] for item in inv["items"]], ["全新的今日安排"])
        self.assertEqual(inv["skipped"], 0)

    async def test_inventory_filters_cancelled_skips_evidence_on_cancelled_and_orders_chronologically(self):
        host, app, context, manager = self.setup_state()
        self.configure(manager, calendar_enabled=True)
        await self.start(host)

        # Create 35 cancelled records (including one whose source is revoked!) and 10 old past records (>24h ago).
        revoked_src = self.source(app, context, "revoked-cancelled-src")
        for idx in range(35):
            ident = f"000-cancelled-{idx:03d}"
            app.calendar.command(
                context,
                identifier=ident,
                action="create",
                expected_revision=0,
                operation_key="create-" + ident,
                data=calendar_data(
                    title=f"已取消 {idx}",
                    schedule=json.loads(encode(Schedule(NOW + timedelta(hours=1), "Asia/Shanghai"))),
                ),
                sources=(revoked_src,) if idx == 0 else (),
            )
            app.calendar.command(
                context,
                identifier=ident,
                action="cancel",
                expected_revision=1,
                operation_key="cancel-" + ident,
            )
        self.revoke_source(app, revoked_src)

        for idx in range(10):
            ident = f"000-past-{idx:03d}"
            app.calendar.command(
                context,
                identifier=ident,
                action="create",
                expected_revision=0,
                operation_key="create-" + ident,
                data=calendar_data(
                    title=f"旧日程 {idx}",
                    schedule=json.loads(encode(Schedule(NOW - timedelta(days=5, hours=idx), "Asia/Shanghai"))),
                ),
            )

        # Create 3 active today plans with IDs that would sort AFTER the cancelled/past IDs by record_id.
        for ident, offset_hours, title in (
            ("zzz-third", 5, "傍晚散步"),
            ("zzz-first", 1, "上午整理"),
            ("zzz-second", 3, "午后读书"),
        ):
            app.calendar.command(
                context,
                identifier=ident,
                action="create",
                expected_revision=0,
                operation_key="create-" + ident,
                data=calendar_data(
                    title=title,
                    schedule=json.loads(encode(Schedule(NOW + timedelta(hours=offset_hours), "Asia/Shanghai"))),
                ),
            )

        # include_cancelled=True NEVER calls _evidence() on cancelled rows (skipped remains 0).
        with_cancelled = app.calendar.inventory(context, limit=100, include_cancelled=True)
        self.assertEqual(with_cancelled["skipped"], 0)
        self.assertTrue(any(item["id"] == "000-cancelled-000" and item["state"] == "cancelled" for item in with_cancelled["items"]))

        # management.status(), calendar_tools, and core_reply_observations see today's 3 active items in schedule order.
        status_cal = manager.status(self.core).unwrap()["calendar"]
        self.assertEqual([item["title"] for item in status_cal["items"]], ["上午整理", "午后读书", "傍晚散步"])
        self.assertIsNone(status_cal["next_cursor"])
        self.assertEqual(status_cal["skipped"], 0)

        obs = CoreReplyObservations(SimpleNamespace(application=app))
        material = obs._intervention_material(context, {CALENDAR_INTERVENTION}, NOW)
        self.assertEqual([item["title"] for item in material["role_plans"]], ["上午整理", "午后读书", "傍晚散步"])
        self.assertFalse(material["partial"])

        # 215 future horizon plans do not cause scanned<200 truncation for today's occurrences window.
        for idx in range(215):
            ident = f"future-horizon-{idx:03d}"
            app.calendar.command(
                context,
                identifier=ident,
                action="create",
                expected_revision=0,
                operation_key="create-" + ident,
                data=calendar_data(
                    title=f"远期节点 {idx}",
                    schedule=json.loads(encode(Schedule(NOW + timedelta(days=5 + idx // 10, hours=idx % 10), "Asia/Shanghai"))),
                ),
            )
        today_occ = app.calendar.occurrences(context, start=NOW, end=NOW + timedelta(hours=12), diagnostics=True)
        self.assertEqual([item["title"] for item in today_occ["items"]], ["上午整理", "午后读书", "傍晚散步"])
        self.assertFalse(today_occ["partial"])
        self.assertFalse(today_occ["scan_truncated"])

    async def test_out_of_window_revoked_record_never_sets_partial_and_presence_degrades_gracefully(self):
        port = FakePresence()
        host, app, context, manager = self.setup_state(presence_port=port)
        self.configure(manager, enabled=True, calendar_enabled=True, presence_enabled=True)
        app.role_state.write(
            context,
            data=state_data(presence="听雨发呆"),
            expected_revision=0,
            operation_key="seed-role-presence",
        )
        await self.start(host)
        app.presence.bind(context)

        # 1) Revoked record OUTSIDE [NOW, NOW + 1s): tomorrow's plan.
        tomorrow_src = self.source(app, context, "tomorrow-revoked-src")
        app.calendar.command(
            context,
            identifier="tomorrow-plan",
            action="create",
            expected_revision=0,
            operation_key="tomorrow-plan",
            data=calendar_data(
                title="明天的安排",
                presence="明天外出",
                schedule=json.loads(encode(Schedule(NOW + timedelta(days=1), "Asia/Shanghai"))),
            ),
            sources=(tomorrow_src,),
        )
        self.revoke_source(app, tomorrow_src)

        window = app.calendar.occurrences(context, start=NOW, end=NOW + timedelta(seconds=1), diagnostics=True)
        self.assertFalse(window["partial"])
        self.assertEqual(window["skipped"], 0)
        self.assertEqual(window["out_of_window_skipped"], 1)

        # Presence is completely unaffected and publishes role_state.values.presence cleanly.
        status_clean = app.presence.desired_status(context)
        self.assertEqual(status_clean["desired"]["wording"], "听雨发呆")
        self.assertIsNone(status_clean["reason"])

        # 2) Revoked record INSIDE [NOW, NOW + 1s): partial=True, yet presence gracefully falls back to role_state!
        now_src = self.source(app, context, "now-revoked-src")
        app.calendar.command(
            context,
            identifier="broken-now-plan",
            action="create",
            expected_revision=0,
            operation_key="broken-now-plan",
            data=calendar_data(
                title="此刻失效的安排",
                presence="已失效态",
                schedule=json.loads(encode(Schedule(NOW, "Asia/Shanghai"))),
                duration_minutes=30,
            ),
            sources=(now_src,),
        )
        self.revoke_source(app, now_src)

        window_partial = app.calendar.occurrences(context, start=NOW, end=NOW + timedelta(seconds=1), diagnostics=True)
        self.assertTrue(window_partial["partial"])
        self.assertEqual(window_partial["skipped"], 1)
        self.assertEqual(window_partial["out_of_window_skipped"], 1)

        degraded = app.presence.desired_status(context)
        self.assertIsNotNone(degraded["desired"])
        self.assertEqual(degraded["desired"]["wording"], "听雨发呆")
        self.assertEqual(degraded["desired"]["basis"], "role_simulation")
        self.assertEqual(degraded["reason"], "calendar_degraded")

        await app.presence._sync_status()
        self.assertEqual([wording for _, wording in port.statuses], ["听雨发呆"])

        # 3) If a valid overlapping role_plan also exists while partial=True, adopt the valid plan's wording.
        app.calendar.command(
            context,
            identifier="valid-now-plan",
            action="create",
            expected_revision=0,
            operation_key="valid-now-plan",
            data=calendar_data(
                title="此刻有效的安排",
                presence="安静看书",
                schedule=json.loads(encode(Schedule(NOW, "Asia/Shanghai"))),
                duration_minutes=30,
            ),
            sources=(),
        )
        with_valid = app.presence.desired_status(context)
        self.assertEqual(with_valid["desired"]["wording"], "安静看书")
        self.assertEqual(with_valid["desired"]["basis"], "calendar_plan")
        self.assertEqual(with_valid["reason"], "calendar_degraded")

        # 4) When partial=True and neither valid plan nor role_state presence exists, return presence_calendar_partial.
        app.calendar.command(
            context,
            identifier="valid-now-plan",
            action="cancel",
            expected_revision=1,
            operation_key="cancel-valid-now-plan",
        )
        app.role_state.write(
            context,
            data=state_data(presence=""),
            expected_revision=1,
            operation_key="clear-role-presence",
        )
        no_fallback = app.presence.desired_status(context)
        self.assertIsNone(no_fallback["desired"])
        self.assertEqual(no_fallback["reason"], "presence_calendar_partial")


if __name__ == "__main__":
    unittest.main()
