"""Comprehensive tests for V2 LLM-native life continuity, schedule dedup/windowing,
SQLite query-plan indexes + maintenance, shared background prefix, and pre-LLM concurrency.
"""

from __future__ import annotations

import ast
import asyncio
from dataclasses import replace
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sqlite3
import tempfile
import time
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch

from tests import astrbot_data_root  # Isolate SDK paths before importing host modules.

from astrbot_host.core_reply import CORE_REPLY_CONTEXT_EXTRA
from astrbot_host.core_reply_context import build_core_reply_prompt
from astrbot_host.core_reply_extra_slimmer import window_role_state_schedule
from astrbot_host.core_reply_perception import (
    inject_core_reply_perception_context,
    inject_core_reply_perception_policy,
    prefetch_core_reply_perception_io,
)
from astrbot_host.integration_registry import IntegrationRegistry
from companion_v2.adapters.astrbot.model_wire import build_wire
from companion_v2.agenda.models import Frequency, Schedule
from companion_v2.agenda.planning import CalendarPlanning, KIND as PLANNING_KIND, planning_profile
from companion_v2.agenda.planning_config import resolve_planning_timezone
from companion_v2.conversation.native_turns import (
    NativeConversationTurns,
    begin_inflight_turn,
    end_inflight_turn,
    foreground_busy,
)
from companion_v2.conversation.state_context import ConversationStateContext
from companion_v2.conversation.trailing_meta import (
    TRAILING_META_STATIC_INSTRUCTION,
    extract_trailing_meta,
)
from companion_v2.execution.models import TaskContext, TaskError, digest, encode, stamp
from companion_v2.foundation.refs import AudienceRef, ScopeKind, ScopeRef, SubjectKind, SubjectRef
from companion_v2.host.application import CompanionApplication
from companion_v2.identity_policy.models import AuthenticatedHostPrincipal, ResolvedIdentity, RoleBinding
from companion_v2.model_gateway.cache_diagnostics import signature_for_payload
from companion_v2.model_gateway.core_observations import slim_observation_record
from companion_v2.role_work.background_prefix import (
    BACKGROUND_ROLE_WORK_SYSTEM_INSTRUCTION,
    BACKGROUND_ROLE_WORK_TASK_PROMPT,
)
from companion_v2.role_work.state import continuity
from companion_v2.role_work.state.continuity import (
    LIFE_LEASE_MAX_MINUTES,
    LIFE_LEASE_MIN_MINUTES,
    apply_life_lease,
    life_lease_guards_external_override,
    read_active_life_lease,
)
from companion_v2.role_work.state.maintenance import (
    CALENDAR_BOUNDARY_CUSHION_SECONDS,
    StateMaintenance,
    _next_calendar_boundary,
    state_profile,
)
from companion_v2.role_work.state.ownership import role_schedule_key
from companion_v2.storage.core_reply_telemetry_schema import (
    TABLE as CORE_OBS_TABLE,
    ensure_core_reply_telemetry_schema,
)
from companion_v2.storage.runtime import StorageRuntime
from companion_v2.storage.telemetry_archive import slim_live_core_observations
from companion_v2.configuration.registry import FieldRegistry
from companion_v2.model_gateway.routing import configuration_fields
from companion_v2.role_work.growth.progress import growth_progress_profile
from tests.test_management_access import INSTALLATION, NOW, ROLE, SCOPE
from tests.test_role_state import StateFixture, calendar_data, state_data
from tests.test_role_tool_loop import answered


ROOT = Path(__file__).resolve().parents[1]


def _make_context(scope_kind: ScopeKind = ScopeKind.PRIVATE, native_scope_id: str = "u-1") -> TaskContext:
    scope = ScopeRef(
        INSTALLATION,
        "onebot",
        scope_kind,
        native_scope_id,
        SCOPE.bot_id,
        SCOPE.account_id,
        f"conv-{scope_kind.value}-{native_scope_id}",
        f"sess-{scope_kind.value}-{native_scope_id}",
    )
    subject = SubjectRef(INSTALLATION, SubjectKind.HUMAN, f"sub-{native_scope_id}")
    principal = AuthenticatedHostPrincipal(
        INSTALLATION, "host-a", "onebot", f"native-{native_scope_id}",
        bot_id=SCOPE.bot_id, account_id=SCOPE.account_id,
    )
    resolved = ResolvedIdentity(principal, subject, f"binding-{native_scope_id}", 1, 1)
    return TaskContext(resolved, RoleBinding(scope, ROLE, 1), AudienceRef(scope, (subject,)))


def _explain(db_path: Path, sql: str, params=()) -> str:
    conn = sqlite3.connect(db_path)
    try:
        rows = conn.execute("EXPLAIN QUERY PLAN " + sql, params).fetchall()
        return " | ".join(str(tuple(r)) for r in rows)
    finally:
        conn.close()


class Pillar1LifeContinuityUnitTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="b2-continuity-")
        self.addCleanup(self._tmp.cleanup)
        self.runtime = StorageRuntime.open(data_root=Path(self._tmp.name) / "v2", installation_id=INSTALLATION)
        self.addCleanup(self.runtime.close)
        self.priv_ctx = _make_context(ScopeKind.PRIVATE, "u-priv")
        self.grp_ctx = _make_context(ScopeKind.GROUP, "g-1001")

    def test_pc_meta_life_lease_parse_clamp_and_release(self):
        raw = '我这边正等热乎晚饭呢。<pc_meta>{"life_lease":{"activity":"等晚饭","minutes":25}}</pc_meta>'
        clean, meta = extract_trailing_meta(raw)
        self.assertEqual(clean, "我这边正等热乎晚饭呢。")
        self.assertTrue(meta.present)
        self.assertEqual(meta.life_lease, {"activity": "等晚饭", "minutes": 25})
        self.assertEqual(meta.to_dict()["life_lease"], {"activity": "等晚饭", "minutes": 25})

        # Bounds clamp strictly to [5, 240] with zero activity-type duration lookup tables.
        _, meta_low = extract_trailing_meta('啃个面包<pc_meta>{"life_lease":{"activity":"吃面包","minutes":1}}</pc_meta>')
        self.assertEqual(meta_low.life_lease, {"activity": "吃面包", "minutes": LIFE_LEASE_MIN_MINUTES})

        _, meta_high = extract_trailing_meta('听音乐会<pc_meta>{"life_lease":{"activity":"音乐会","minutes":999}}</pc_meta>')
        self.assertEqual(meta_high.life_lease, {"activity": "音乐会", "minutes": LIFE_LEASE_MAX_MINUTES})

        # Explicit release via {"done": true}.
        _, meta_done = extract_trailing_meta('吃完啦！<pc_meta>{"life_lease":{"done":true}}</pc_meta>')
        self.assertEqual(meta_done.life_lease, {"done": True})

        # Invalid/bool/negative payloads ignored safely; normal chat omits life_lease completely.
        for bad in (
            '普通闲聊。<pc_meta>{"life_lease":{"activity":"等饭","minutes":true}}</pc_meta>',
            '普通闲聊。<pc_meta>{"life_lease":{"activity":"等饭","minutes":-10}}</pc_meta>',
            '普通闲聊。<pc_meta>{"life_lease":{"activity":"","minutes":20}}</pc_meta>',
            '普通闲聊，没有任何标签。',
        ):
            _, m = extract_trailing_meta(bad)
            self.assertIsNone(m.life_lease)

    def test_life_lease_storage_shared_across_channels_and_guards_external_override(self):
        # The role's timing applies to both windows.
        stored = apply_life_lease(
            self.runtime, self.grp_ctx, {"activity": "边听黑胶边等晚饭", "minutes": 30}, at=NOW,
        )
        self.assertEqual(set(stored), {"updated_at", "locked_until"})

        active = read_active_life_lease(self.runtime, self.priv_ctx, now=NOW + timedelta(minutes=10))
        self.assertIsNotNone(active)
        self.assertNotIn("边听黑胶边等晚饭", encode(active))
        self.assertEqual(active["elapsed_minutes"], 10)
        self.assertEqual(active["remaining_minutes"], 20)
        self.assertTrue(life_lease_guards_external_override(self.runtime, self.priv_ctx, now=NOW + timedelta(minutes=10)))

        # Expired after 30 minutes.
        self.assertIsNone(read_active_life_lease(self.runtime, self.priv_ctx, now=NOW + timedelta(minutes=30)))
        self.assertFalse(life_lease_guards_external_override(self.runtime, self.priv_ctx, now=NOW + timedelta(minutes=30)))

        # A release remains authoritative if an earlier send settles afterward.
        apply_life_lease(self.runtime, self.grp_ctx, {"activity": "洗澡", "minutes": 20}, at=NOW)
        self.assertIsNotNone(read_active_life_lease(self.runtime, self.priv_ctx, now=NOW + timedelta(minutes=5)))
        apply_life_lease(self.runtime, self.priv_ctx, {"done": True}, at=NOW + timedelta(minutes=6))
        self.assertIsNone(apply_life_lease(
            self.runtime, self.grp_ctx, {"activity": "洗澡", "minutes": 20}, at=NOW + timedelta(minutes=4),
        ))
        self.assertIsNone(read_active_life_lease(self.runtime, self.priv_ctx, now=NOW + timedelta(minutes=7)))

    def test_legacy_role_metadata_only_projects_timing_and_rejects_stale_release(self):
        legacy = {"activity": "旧群的活动", "source_scope": "group", "updated_at": stamp(NOW),
                  "locked_until": stamp(NOW + timedelta(minutes=15))}
        with self.runtime.transaction() as conn:
            conn.executemany("INSERT INTO runtime_metadata(key, value) VALUES (?, ?)", [
                (continuity.life_lease_key(self.grp_ctx), encode(legacy)),
                ("role.state.recent_self_utterances.v1:" + role_schedule_key(self.grp_ctx),
                 encode([{"scope_kind": "group", "at": stamp(NOW), "text": "旧群的回复"}])),
            ])
        self.assertIsNone(apply_life_lease(
            self.runtime, self.priv_ctx, {"done": True}, at=NOW - timedelta(seconds=1)))
        snap = continuity.continuity_snapshot(self.runtime, self.priv_ctx, now=NOW + timedelta(minutes=3))
        self.assertEqual(snap["life_lease"]["remaining_minutes"], 12)
        self.assertEqual(snap["recent_self_utterances"], [])
        self.assertNotIn("旧群", encode(snap))

    def test_cross_channel_foreground_busy_blocks_mid_group_turn(self):
        NativeConversationTurns(self.runtime)
        self.assertFalse(foreground_busy(self.runtime, self.priv_ctx, role_wide=True))

        # 1. In-memory in-flight GROUP turn blocks PRIVATE anchor foreground_busy(role_wide=True).
        begin_inflight_turn(self.runtime, self.grp_ctx.key, "grp-turn-1", role_owner=self.grp_ctx)
        self.assertTrue(foreground_busy(self.runtime, self.priv_ctx, role_wide=True))
        end_inflight_turn(self.runtime, self.grp_ctx.key, "grp-turn-1", role_owner=self.grp_ctx)
        self.assertFalse(foreground_busy(self.runtime, self.priv_ctx, role_wide=True))

        # 2. Persisted open DB row in GROUP scope also blocks PRIVATE anchor foreground_busy(role_wide=True).
        with self.runtime.transaction() as conn:
            conn.execute(
                """INSERT INTO conversation_native_turns
                   (turn_id, context_key, context_json, role_instruction, input_observation_id,
                    observed_at, generation_state, phase_at, last_sent_at, scope_kind, role_binding_key, context_hash)
                   VALUES (?, ?, ?, ?, ?, ?, 'running', ?, NULL, 'group', ?, '')""",
                ("grp-turn-db", self.grp_ctx.key, encode(self.grp_ctx), "role", None,
                 stamp(NOW), stamp(NOW), encode(self.grp_ctx.role_binding)),
            )
        self.assertTrue(foreground_busy(self.runtime, self.priv_ctx, role_wide=True))

    def test_resolve_planning_timezone_respects_timezone_mode_first(self):
        # follow_user MUST NOT be overridden by a distant city's world_snapshot.timezone!
        self.assertEqual(
            resolve_planning_timezone(
                {"planning_timezone": "Asia/Shanghai", "timezone_mode": "follow_user"},
                world_snapshot={"timezone": "Europe/Vienna"},
            ),
            "Asia/Shanghai",
        )
        # Only role_city applies world_snapshot.timezone.
        self.assertEqual(
            resolve_planning_timezone(
                {"planning_timezone": "Asia/Shanghai", "timezone_mode": "role_city"},
                world_snapshot={"timezone": "Europe/Vienna"},
            ),
            "Europe/Vienna",
        )
        # Invalid world timezone safely falls back to planning_timezone.
        self.assertEqual(
            resolve_planning_timezone(
                {"planning_timezone": "Asia/Shanghai", "timezone_mode": "role_city"},
                world_snapshot={"timezone": "Not/A_Zone"},
            ),
            "Asia/Shanghai",
        )

    def test_next_calendar_boundary_pins_wakeup_right_after_slot_end(self):
        now = datetime(2026, 12, 5, 11, 38, 55, tzinfo=timezone.utc)  # 19:38:55 CST
        window_end = now + timedelta(minutes=30)                      # 20:08:55 CST
        dinner_end = datetime(2026, 12, 5, 11, 45, 0, tzinfo=timezone.utc)  # 19:45:00 CST
        cal = {"items": [{"title": "晚餐", "start": "2026-12-05T10:30:00+00:00", "end": dinner_end.isoformat()}]}
        due = _next_calendar_boundary(cal, now=now, window_end=window_end)
        self.assertEqual(due, dinner_end + timedelta(seconds=CALENDAR_BOUNDARY_CUSHION_SECONDS))
        self.assertLess(due, window_end)


class Pillar1MaintenanceIntegrationTests(StateFixture, unittest.IsolatedAsyncioTestCase):
    async def ready(self, **changes):
        host, app, context, manager = self.setup_state()
        self.configure(manager, enabled=True, **changes)
        app.state_maintenance.bind(context, "原角色人格提示")
        with self.runtime.transaction() as connection:
            connection.execute(
                "UPDATE role_state_schedules SET next_at = ?",
                ((NOW + timedelta(days=1)).isoformat(),),
            )
        await self.start(host)
        return host, app, context, manager

    async def test_maintenance_defers_during_active_lease_with_only_timing_in_shared_state(self):
        _, app, context, _ = await self.ready()
        grp_ctx = _make_context(ScopeKind.GROUP, "g-shared-role")
        grp_ctx = replace(grp_ctx, role_binding=RoleBinding(grp_ctx.scope, context.role_binding.role, 1))

        # This activity label belongs to the group window.
        apply_life_lease(self.runtime, grp_ctx, {"activity": "听唱片等晚饭", "minutes": 30}, at=self.clock.now())

        # Trigger periodic advance: MUST defer to locked_until + 1m (0 LLM calls wasted!).
        with self.runtime.transaction() as conn:
            conn.execute("UPDATE role_state_schedules SET next_at = ?", (stamp(self.clock.now()),))
        app.state_maintenance.advance()
        self.assertEqual(len(self.called), 0)
        row = self.runtime.read_one("SELECT next_at FROM role_state_schedules", ())
        self.assertEqual(row["next_at"], stamp(self.clock.now() + timedelta(minutes=31)))

        # RoleStateService.read() exposes active life_lease & active_episode.
        snap = app.role_state.read(context)
        self.assertEqual(snap["life_lease"]["remaining_minutes"], 30)
        self.assertEqual(snap["active_episode"], snap["life_lease"])
        self.assertNotIn("听唱片等晚饭", encode(snap))

        # The private maintenance job receives the timing for the shared role.
        self.model_behavior = lambda env: asyncio.sleep(0, result=answered(encode(state_data(hunger="还饿着等晚饭"))))
        res = await app.state_maintenance.run(context, "原角色人格提示", "see-lease-timing")
        self.assertEqual(res["state"], "succeeded", res)
        basis_raw = next(m.payload for m in self.called[-1].original.context.materials if m.purpose == "maintenance_basis")
        basis = json.loads(basis_raw)
        self.assertEqual(basis["active_life_lease"]["remaining_minutes"], 30)
        self.assertNotIn("听唱片等晚饭", basis_raw)
        self.assertNotIn("recent_self_utterances", basis)

    async def test_maintenance_blocks_commit_when_group_turn_inflight(self):
        _, app, context, _ = await self.ready()
        grp_ctx = _make_context(ScopeKind.GROUP, "g-race")
        grp_ctx = replace(grp_ctx, role_binding=RoleBinding(grp_ctx.scope, context.role_binding.role, 1))

        async def _model_during_group_turn(env):
            # Simulate a group reply starting while background maintenance LLM is in flight!
            begin_inflight_turn(self.runtime, grp_ctx.key, "grp-mid-turn", role_owner=grp_ctx)
            return answered(encode(state_data(hunger="已经吃饱了")))

        self.model_behavior = _model_during_group_turn
        try:
            res = await app.state_maintenance.run(context, "原角色人格提示", "mid-group-race")
            self.assertNotEqual(res["state"], "succeeded")
            self.assertEqual(app.role_state.read(context)["revision"], 0)
        finally:
            end_inflight_turn(self.runtime, grp_ctx.key, "grp-mid-turn", role_owner=grp_ctx)

    async def test_optional_laya_semantic_wakeup_runs_only_when_pc_meta_disabled(self):
        _, app, context, _ = await self.ready()
        calls = []

        class FakeLaya:
            def set_trace(self, **_kw):
                pass

            async def classify_state_delta(self, facts, timeout_seconds=3.0):
                calls.append(facts)
                return {"status": "ok", "state_delta_present": "yes"}

        app.laya_decision_resolver = lambda _ctx: FakeLaya()
        # With <pc_meta> enabled (default): 0 Laya calls.
        woke_enabled = await app.state_maintenance.maybe_laya_semantic_wakeup(
            context, text="我刚吃完晚饭准备去散步", at=self.clock.now(), trailing_meta_enabled=True,
        )
        self.assertFalse(woke_enabled)
        self.assertEqual(len(calls), 0)

        # With <pc_meta> disabled: invokes Laya JEV, offloads SQLite off the event loop, and pulls next_at forward.
        import threading
        loop_tid = threading.get_ident()
        sql_tids = []
        real_read = app.state_maintenance.service.read
        real_mark = app.state_maintenance.mark_continuity_changed

        def _spy_read(*a, **kw):
            sql_tids.append(("read", threading.get_ident()))
            return real_read(*a, **kw)

        def _spy_mark(*a, **kw):
            sql_tids.append(("mark", threading.get_ident()))
            return real_mark(*a, **kw)

        before_row = self.runtime.read_one("SELECT next_at FROM role_state_schedules", ())
        with patch.object(app.state_maintenance.service, "read", side_effect=_spy_read), \
             patch.object(app.state_maintenance, "mark_continuity_changed", side_effect=_spy_mark):
            woke_disabled = await app.state_maintenance.maybe_laya_semantic_wakeup(
                context, text="我刚吃完晚饭准备去散步", at=self.clock.now(), trailing_meta_enabled=False,
            )
        self.assertTrue(woke_disabled)
        self.assertEqual(len(calls), 1)
        self.assertEqual([tag for tag, _ in sql_tids], ["read", "mark"])
        self.assertTrue(all(tid != loop_tid for _, tid in sql_tids))
        after_row = self.runtime.read_one("SELECT next_at FROM role_state_schedules", ())
        self.assertLess(after_row["next_at"], before_row["next_at"])

    async def test_mark_calendar_changed_honors_imminent_minutes_horizon(self):
        _, app, context, _ = await self.ready()
        now = self.clock.now()
        far_future = {
            "items": [{
                "title": "六小时后的晚课",
                "start": (now + timedelta(hours=6)).isoformat(),
                "end": (now + timedelta(hours=7)).isoformat(),
            }],
        }
        imminent = {
            "items": [{
                "title": "二十分钟后散步",
                "start": (now + timedelta(minutes=20)).isoformat(),
                "end": (now + timedelta(minutes=50)).isoformat(),
            }],
        }
        before = self.runtime.read_one("SELECT next_at FROM role_state_schedules", ())["next_at"]
        with patch.object(app.state_maintenance, "_calendar", return_value=far_future):
            pulled_far = app.state_maintenance.mark_calendar_changed(context, at=now, imminent_minutes=45)
        self.assertFalse(pulled_far)
        self.assertEqual(self.runtime.read_one("SELECT next_at FROM role_state_schedules", ())["next_at"], before)

        with patch.object(app.state_maintenance, "_calendar", return_value=imminent):
            pulled_near = app.state_maintenance.mark_calendar_changed(context, at=now, imminent_minutes=45)
        self.assertTrue(pulled_near)
        self.assertLess(self.runtime.read_one("SELECT next_at FROM role_state_schedules", ())["next_at"], before)


class Pillar2ScheduleDedupAndSlimmerTests(StateFixture, unittest.IsolatedAsyncioTestCase):
    async def test_chat_seals_elapsed_time_and_rechecks_release_before_reuse(self):
        _, app, context, manager = self.setup_state()
        self.configure(manager, enabled=True)
        apply_life_lease(self.runtime, context, {"activity": "喝茶", "minutes": 20}, at=NOW)
        consumer = ConversationStateContext(app.role_state, app.calendar)
        snapshot = consumer.capture(context, NOW + timedelta(minutes=3))
        materials = consumer.contributions(snapshot, context, NOW + timedelta(minutes=4))
        payload = next(json.loads(item.payload) for item in materials if item.purpose == "role_state")
        self.assertEqual(payload["simulation"]["life_lease"]["elapsed_minutes"], 3)
        self.assertEqual(payload["simulation"]["life_lease"]["remaining_minutes"], 17)
        self.assertNotIn("喝茶", encode(payload))
        apply_life_lease(self.runtime, context, {"done": True}, at=NOW + timedelta(minutes=5))
        later = NOW + timedelta(minutes=6)
        with self.assertRaises(TaskError) as failed:
            consumer.contributions(snapshot, context, later)
        self.assertEqual(failed.exception.code, "role_state_changed")
        self.assertEqual(consumer.contributions(snapshot, context, later, historical=True), materials)

    async def test_role_schedule_single_injection_and_nested_windowing(self):
        _, app, context, manager = self.setup_state()
        self.configure(manager, enabled=True, calendar_enabled=True, schedule_simulation_mode="continuous")
        app.calendar.command(
            context, identifier="sched-single-1", action="create", expected_revision=0,
            operation_key="sched-single-1", data=calendar_data(title="维也纳晚饭与黑胶"),
        )
        consumer = ConversationStateContext(app.role_state, app.calendar)
        snapshot = consumer.capture(context, NOW)
        materials = consumer.contributions(snapshot, context, NOW)
        instruction = consumer.instruction(materials)
        # Rules appear in instruction, NOT the duplicated schedule JSON items!
        self.assertIn("连续日程（HDSI）", instruction)
        self.assertNotIn("维也纳晚饭与黑胶", instruction)
        schedule_mats = [m for m in materials if m.purpose == "role_schedule"]
        self.assertEqual(len(schedule_mats), 1)
        decoded_sched = json.loads(schedule_mats[0].payload)
        self.assertEqual(decoded_sched["calendar"]["items"][0]["title"], "维也纳晚饭与黑胶")

        # window_role_state_schedule handles nested payload["calendar"]["items"] with start/end!
        base = datetime(2026, 12, 5, 10, 0, tzinfo=timezone.utc)
        nested_payload = {
            "schedule_simulation_mode": "continuous",
            "calendar": {
                "items": [
                    {
                        "title": f"活动{i}",
                        "start": (base + timedelta(hours=i)).isoformat(),
                        "end": (base + timedelta(hours=i + 1)).isoformat(),
                        "detail": f"详细说明{i}",
                    }
                    for i in range(8)
                ],
                "partial": False,
            },
        }
        windowed = window_role_state_schedule(nested_payload, now=base + timedelta(hours=3, minutes=30))
        kept_titles = [item["title"] for item in windowed["calendar"]["items"]]
        self.assertEqual(kept_titles, ["活动2", "活动3", "活动4", "活动5"])
        self.assertIn("其余 4 项日程", windowed["schedule_summary"])

        # Boundary: prev_count=0 must keep ZERO past items (guards against Python past[-0:] trap).
        windowed_no_past = window_role_state_schedule(
            nested_payload, now=base + timedelta(hours=3, minutes=30), prev_count=0, next_count=1,
        )
        self.assertEqual(
            [item["title"] for item in windowed_no_past["calendar"]["items"]],
            ["活动3", "活动4"],
        )

    def test_extension_capabilities_work_with_older_host_facades_without_termination_state(self):
        from astrbot_host.integration_registry import UnifiedCompanionExtensionAPI

        registry = object.__new__(UnifiedCompanionExtensionAPI)
        registry.controller = NS()
        result = registry.capabilities()

        self.assertEqual(result["lifecycle_state"], "ready")
        self.assertEqual(result["api_version"], registry.api_version)

    def test_get_companion_snapshot_refuses_blind_fallback_on_multi_role_host(self):
        from astrbot_host.integration_registry import UnifiedCompanionExtensionAPI

        priv_a = _make_context(ScopeKind.PRIVATE, "u-role-a")
        base_b = _make_context(ScopeKind.PRIVATE, "u-role-b")
        role_b = SubjectRef(base_b.scope.installation_id, SubjectKind.BOT, "role-2")
        priv_b = replace(
            base_b,
            role_binding=RoleBinding(base_b.scope, role_b, 1),
        )
        apply_life_lease(self.runtime, priv_a, {"activity": "角色A刚泡了一杯茶", "minutes": 12},
                         at=NOW - timedelta(minutes=2))
        app = NS(
            runtime=self.runtime,
            tasks=NS(now=lambda: NOW),
            state_maintenance=NS(bindings={priv_a.key: (priv_a, "A"), priv_b.key: (priv_b, "B")}),
        )
        registry = object.__new__(UnifiedCompanionExtensionAPI)
        registry.controller = NS(session=NS(application=app), last_session=None, runtime=self.runtime)

        # Multi-role hosts require the caller to select the role.
        empty_snap = registry.get_companion_snapshot(context=None, now=NOW)
        self.assertIsNone(empty_snap["life_lease"])
        self.assertIsNone(registry.get_companion_snapshot(context=priv_b, now=NOW)["life_lease"])

        # Explicit context returns role A's snapshot accurately.
        explicit_snap = registry.get_companion_snapshot(context=priv_a, now=NOW)
        self.assertEqual(explicit_snap["life_lease"]["remaining_minutes"], 10)
        self.assertNotIn("泡了一杯茶", encode(explicit_snap))

        # Single-binding host still permits context=None fallback.
        app.state_maintenance.bindings = {priv_a.key: (priv_a, "A")}
        single_snap = registry.get_companion_snapshot(context=None, now=NOW)
        self.assertEqual(single_snap, explicit_snap)


class Pillar3SqliteIndexesAndMaintenanceTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="b2-sql-idx-")
        self.addCleanup(self._tmp.cleanup)
        self.runtime = StorageRuntime.open(data_root=Path(self._tmp.name) / "v2", installation_id="inst-sql")
        self.addCleanup(self.runtime.close)
        ensure_core_reply_telemetry_schema(self.runtime)

    def test_explain_query_plan_uses_all_four_new_indexes(self):
        # 1. idx_core_reply_context_key eliminates 133.5MB scan + temp B-tree in decision/service.py:983
        plan_obs = _explain(
            self.runtime.database_path,
            f"SELECT context_key, context_json FROM {CORE_OBS_TABLE} WHERE context_key IN (?, ?) GROUP BY context_key",
            ("ctx-a", "ctx-b"),
        )
        self.assertIn("idx_core_reply_context_key", plan_obs)
        self.assertNotIn("SCAN " + CORE_OBS_TABLE, plan_obs)
        self.assertNotIn("USE TEMP B-TREE", plan_obs)

        # 2. idx_proactive_judge_pending serves retention.py:318
        plan_judge = _explain(
            self.runtime.database_path,
            """SELECT task_id, json_extract(record_json, '$.judge.task_id')
               FROM proactive_contacts
               WHERE json_valid(record_json)
                 AND json_extract(record_json, '$.decision') = 'judge_pending'""",
        )
        self.assertIn("idx_proactive_judge_pending", plan_judge)

        # 3. idx_execution_events_observed serves maintenance_cache.py:1430
        plan_events = _explain(
            self.runtime.database_path,
            "SELECT task_id FROM execution_events WHERE observed_at >= ? ORDER BY observed_at",
            ("2026-12-01T00:00:00+00:00",),
        )
        self.assertIn("idx_execution_events_observed", plan_events)
        self.assertNotIn("USE TEMP B-TREE", plan_events)

        # 4. scheduling.py _followup_candidate uses indexed seeks for BOTH d (shared #1140 index) and correlated NOT EXISTS p!
        plan_follow = _explain(
            self.runtime.database_path,
            """SELECT d.*, c.contact_id, c.record_json
               FROM background_deliveries d JOIN proactive_contacts c
                 ON json_extract(d.request_json, '$.source_ref') = c.contact_id
               WHERE d.origin_key = ? AND d.owner = 'proactive.contact' AND d.state = 'delivered'
                 AND d.delivered_at IS NOT NULL
                 AND COALESCE(json_extract(d.request_json, '$.sequence'), 0)
                       = COALESCE(json_extract(d.request_json, '$.part_count'), 1) - 1
                 AND NOT EXISTS (SELECT 1 FROM background_deliveries p
                     WHERE json_extract(p.request_json, '$.source_ref') = c.contact_id
                       AND p.owner = 'proactive.contact' AND p.state != 'delivered')
               ORDER BY d.delivered_at DESC, d.delivery_id DESC LIMIT 1""",
            ("orig-1",),
        )
        self.assertIn("idx_background_deliveries_origin_owner_state_delivered", plan_follow)
        self.assertIn("idx_background_deliveries_owner_source_ref", plan_follow)
        self.assertNotIn("USE TEMP B-TREE", plan_follow)

        # 5. delivery/history.py:214 & device/action_service.py:313 hit shared #1140 background_deliveries indexes without temp B-tree!
        plan_hist_rows = _explain(
            self.runtime.database_path,
            """SELECT * FROM background_deliveries
               WHERE origin_key = ? AND state = 'delivered' AND delivered_at <= ? AND rowid > ? AND delivered_at >= ?
                 AND (owner = ? AND json_extract(request_json, '$.logical_key') = ?)
               ORDER BY delivered_at DESC, delivery_id DESC""",
            ("orig-1", "2026-12-06", 0, "", "proactive.contact", "k1"),
        )
        self.assertIn("idx_background_deliveries_origin_owner_state_delivered", plan_hist_rows)
        self.assertNotIn("USE TEMP B-TREE", plan_hist_rows)

        plan_device = _explain(
            self.runtime.database_path,
            """SELECT delivered_at FROM background_deliveries
               WHERE owner = ? AND origin_key = ? AND state = 'delivered'
                 AND json_extract(request_json, '$.logical_key') = ?""",
            ("device.action", "orig-1", "k1"),
        )
        self.assertIn("idx_background_deliveries_origin_owner_state_delivered", plan_device)
        self.assertNotIn("USE TEMP B-TREE", plan_device)

    def test_giant_core_reply_observation_trimming_and_incremental_vacuum_512(self):
        from astrbot_host.core_reply import CORE_REPLY_CONTEXT_EXTRA
        from astrbot_host.core_reply_telemetry import prepare_core_reply_telemetry
        from companion_v2.model_gateway.core_observations import slim_observation_record

        self.assertEqual(CompanionApplication.TELEMETRY_RETENTION_VACUUM_PAGES, 512)
        aged_record = {
            "version": 1,
            "revision": 2,
            "turn_id": "turn-giant-aged",
            "received_at": "2026-11-25T10:00:00+00:00",
            "observed_at": "2026-11-25T10:00:05+00:00",
            "offered_tools": [f"tool_name_{i:03d}" for i in range(180)],
            "materials": [
                {"owner": "private_companion.v2", "purpose": f"sec_{i}", "state": "ready", "chars": 500, "elapsed_ms": 5}
                for i in range(40)
            ],
            "preparation_steps": [{"step": "tools", "state": "returned", "elapsed_ms": 10}],
            "request_hook_signature": {"context_hashes": [f"{i:064x}" for i in range(120)]},
            "requests": [
                {
                    "position": 0,
                    "provider": "p-main",
                    "latency_ms": 1200,
                    "usage": {"input_tokens": 50000, "cached_input_tokens": 45000, "output_tokens": 250},
                    "signature": {"context_hashes": [f"{i:064x}" for i in range(120)]},
                }
            ],
        }
        raw = json.dumps(aged_record)
        self.assertGreater(len(raw), 20000)
        with self.runtime.transaction() as conn:
            conn.execute(
                f"""INSERT INTO {CORE_OBS_TABLE}
                    (turn_id, revision, role_key, context_key, scope_kind,
                     context_json, received_at, observed_at, record_json, context_hash)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                ("turn-giant-aged", 2, "rk-1", "ctx-1", "group", "{}",
                 "2026-11-25T10:00:00+00:00", "2026-11-25T10:00:05+00:00", raw, "h1"),
            )
        stats = slim_live_core_observations(
            self.runtime, now=datetime(2026, 12, 5, 12, 0, tzinfo=timezone.utc),
            detail_trim_days=3, max_record_bytes=8192, vacuum_pages=512,
        )
        self.assertEqual(stats["rows_slimmed"], 1)
        self.assertGreater(stats["bytes_reclaimed"], 15000)
        row = self.runtime.read_one(f"SELECT record_json FROM {CORE_OBS_TABLE} WHERE turn_id = ?", ("turn-giant-aged",))
        slimmed = json.loads(row["record_json"])
        self.assertEqual(slimmed["offered_tools"], [])
        self.assertEqual(slimmed["materials"], [])
        self.assertEqual(slimmed["preparation_steps"], [])
        self.assertEqual(slimmed["requests"][0]["usage"]["cached_input_tokens"], 45000)

        # Verify against a REAL record generated by prepare_core_reply_telemetry!
        ctx = _make_context(ScopeKind.PRIVATE, "u-tele-real")
        ev = NS(extra={})
        ev.get_extra = lambda k, d=None: ev.extra.get(k, d)
        ev.set_extra = lambda k, v: ev.extra.__setitem__(k, v)
        ev.extra[CORE_REPLY_CONTEXT_EXTRA] = {
            "prepared": {
                "context": ctx,
                "event_id": "evt-real-slim",
                "turn_id": "core-reply:real-slim",
                "native_input": NS(at=NOW),
                "context_materials": ({"owner": "private_companion.v2", "purpose": "role_state", "state": "ready", "chars": 300, "elapsed_ms": 4},),
                "preparation_steps": (
                    {"step": "prepare_context", "state": "returned", "elapsed_ms": 15},
                    {"step": "inject_tools", "state": "returned", "elapsed_ms": 8},
                ),
            },
        }
        req = NS(model="m-1", system_prompt="sys", prompt="hi", contexts=[], image_urls=[], audio_urls=[], extra_user_content_parts=[], func_tool=None)
        tele_state = prepare_core_reply_telemetry(ev, req, application=NS(runtime=self.runtime), submit=None, now=lambda: NOW)
        real_rec = tele_state["record"]
        self.assertEqual(len(real_rec["preparation_steps"]), 2)
        real_slim = slim_observation_record(real_rec, trim_aged_details=True)
        self.assertEqual(real_slim["preparation_steps"], [])
        self.assertLess(len(json.dumps(real_slim)), len(json.dumps(real_rec)))


class Pillar4SharedPrefixCoalescingAndConcurrencyTests(StateFixture, unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        super().setUp()
        self.profiles += (planning_profile("primary", max_output_tokens=100),
                          growth_progress_profile("primary", max_output_tokens=100))
        self.registry = FieldRegistry(version="schedule-continuity-tests", fields=configuration_fields(self.profiles))

    async def ready(self):
        host, app, context, manager = self.setup_state()
        self.configure(manager, calendar_enabled=True, planning_enabled=True)
        await self.start(host)
        app.state_maintenance.bind(context, "这是原角色，喜欢阅读也愿意休息。")
        role_key = app.calendar.records.role_key(context)
        app.calendar_planning.next_checks[role_key] = NOW + timedelta(days=1)
        app.calendar_planning.next_checks[context.key] = NOW + timedelta(days=1)
        return app, context, manager

    async def plan(self, app, context, *, mode="daily", slot="slot", manual=False):
        instruction = app.state_maintenance.bindings[context.key][1]
        return await app.calendar_planning.run(context, instruction, mode=mode, slot=slot, manual=manual)
    async def test_state_maintain_and_calendar_plan_share_byte_identical_system_prefix(self):
        app, context, manager = await self.ready()
        self.configure(manager, enabled=True, planning_enabled=False, calendar_enabled=True)
        role_with_expr = "你是冷静克制的音乐家。\n\n【角色稳定档案】\n维也纳音乐学院钢琴手。\n\n【回复表达】\n短句自然回复。"
        app.state_maintenance.bind(context, role_with_expr)

        # 1. Run role.state.maintain
        self.model_behavior = lambda env: asyncio.sleep(0, result=answered(encode(state_data(energy=70))))
        st_res = await app.state_maintenance.run(context, role_with_expr, "prefix-state-1")
        self.assertEqual(st_res["state"], "succeeded", st_res)
        state_wire = build_wire(self.called[-1])

        # 2. Run calendar.plan (daily) & ensure automatic worker does not race manual run
        role_key = app.calendar.records.role_key(context)
        app.calendar_planning.next_checks[role_key] = NOW + timedelta(days=1)
        plan_payload = json.dumps({"items": [{
            "title": "午后练琴", "detail": "慢练肖邦夜曲第二乐章",
            "start": (NOW + timedelta(hours=1)).isoformat(), "minutes": 60,
        }]}, ensure_ascii=False)
        self.model_behavior = lambda env: asyncio.sleep(0, result=answered(plan_payload))
        pl_res = await self.plan(app, context, mode="daily", slot="prefix-plan-daily", manual=True)
        self.assertEqual(pl_res["state"], "succeeded", pl_res)
        plan_wire = build_wire(self.called[-1])

        # 3. Wire-level system message (Zone A) MUST be 100% BYTE-IDENTICAL across background channels!
        self.assertEqual(state_wire.messages[0]["content"], plan_wire.messages[0]["content"])
        self.assertIn("【角色稳定档案】", state_wire.messages[0]["content"])
        self.assertNotIn("【回复表达】", state_wire.messages[0]["content"])
        # Task-specific & role-work contracts ride in Zone B user tail (round_guidance).
        self.assertIn(BACKGROUND_ROLE_WORK_SYSTEM_INSTRUCTION, state_wire.messages[-1]["content"])
        self.assertIn(BACKGROUND_ROLE_WORK_TASK_PROMPT, state_wire.messages[-1]["content"])
        # System hashes match identically!
        st_sig = signature_for_payload("bg-model", state_wire.messages, [])
        pl_sig = signature_for_payload("bg-model", plan_wire.messages, [])
        self.assertEqual(st_sig.system_hash, pl_sig.system_hash)

    async def test_calendar_plan_coalesces_redundant_auto_refine(self):
        app, context, manager = await self.ready()
        self.configure(manager, enabled=True, planning_enabled=True, calendar_enabled=True, planning_refine_minutes=30)
        role_key = app.calendar.records.role_key(context)
        app.calendar_planning.next_checks[role_key] = NOW + timedelta(days=1)
        app.calendar_planning.next_checks[context.key] = NOW + timedelta(days=1)
        # Run daily + horizon once so opportunity() inspects refine candidates directly.
        self.model_behavior = lambda env: asyncio.sleep(0, result=answered(json.dumps({"items": []})))
        settings = app.role_state.settings(context)[0]
        for expected_mode in ("daily", "horizon"):
            opp = app.calendar_planning.opportunity(context, settings, NOW)
            self.assertEqual(opp[0], expected_mode)
            r = await app.calendar_planning.run(
                context, app.state_maintenance.bindings[context.key][1],
                mode=opp[0], slot=opp[1], automatic=True,
            )
            self.assertEqual(r["state"], "succeeded", r)

        # Detailed one-off block with NO subsequent state/continuity change -> coalesced (no redundant refine!).
        app.calendar.command(
            context, identifier="detailed-once", action="create", expected_revision=0,
            operation_key="detailed-once",
            data=calendar_data(
                title="晚间练习",
                detail="先把曲谱重点小节过一遍，再完整弹奏两遍并做简短录音复盘",
                schedule=json.loads(encode(Schedule(NOW + timedelta(minutes=10), "Asia/Shanghai", Frequency.ONCE))),
            ),
        )
        self.assertIsNone(app.calendar_planning.opportunity(context, settings, NOW))

        # After a new life_lease arrives (event-driven!), auto-refine wakes up cleanly!
        apply_life_lease(self.runtime, context, {"activity": "刚从琴房回来歇口气", "minutes": 15}, at=NOW + timedelta(seconds=5))
        opp_after = app.calendar_planning.opportunity(context, settings, NOW + timedelta(seconds=10))
        self.assertIsNotNone(opp_after)
        self.assertEqual(opp_after[0], "refine")

    async def test_pre_llm_perception_io_runs_concurrently_via_asyncio_gather(self):
        class FakeEvent:
            unified_msg_origin = "onebot:private:u1"

            def __init__(self, extra):
                self._extra = extra

            def get_extra(self, key, default=None):
                return self._extra.get(key, default)

        async def slow_acquire(*_a, **_kw):
            await asyncio.sleep(0.06)
            return NS(lease="ok")

        async def slow_provider(*_a, **_kw):
            await asyncio.sleep(0.06)
            return NS(provider_config={"id": "p-fast", "model": "m-fast", "modalities": ["text"]})

        async def slow_tts(*_a, **_kw):
            await asyncio.sleep(0.06)
            return {"status": "available", "identity": "tts"}

        async def slow_world(*_a, **_kw):
            await asyncio.sleep(0.06)
            return {"room": "living_room"}

        ctx = _make_context(ScopeKind.PRIVATE, "u-gather")
        prepared = {
            "context": ctx,
            "turn_id": "turn-gather-1",
            "channel": "private",
            "perception_options": (True, True, True),
            "prompt_context_blocks": (),
        }
        event = FakeEvent({CORE_REPLY_CONTEXT_EXTRA: {"prepared": prepared}})
        req = NS(prompt="你好", extra_user_content_parts=[], model="m-fast")
        app = NS(
            role_attention=NS(acquire=slow_acquire, note=lambda _l: ""),
            world_location_registry=NS(get_live_location=slow_world),
            tasks=NS(now=lambda: NOW),
            messages=None,
        )
        with patch("astrbot_host.core_reply_perception._selected_provider", side_effect=slow_provider), \
             patch("astrbot_host.core_reply_perception._tts_route", side_effect=slow_tts), \
             patch("astrbot_host.core_reply_perception._catchup_confirmed_contacts", side_effect=lambda *a, **k: ((), set())):
            t0 = time.monotonic()
            prefetched = await prefetch_core_reply_perception_io(event, req, native_context=NS(), application=app)
            elapsed = time.monotonic() - t0
        # 4 concurrent 0.06s tasks must finish well under their 0.24s serial sum!
        self.assertLess(elapsed, 0.20)
        self.assertEqual(prefetched["world_location"], {"room": "living_room"})
        self.assertEqual(prefetched["tts_route"]["status"], "available")
        self.assertIsNotNone(prefetched["selected_provider"])
        self.assertIsNotNone(prefetched["attention"])

    def test_foreground_system_hash_invariant_with_life_lease_instruction(self):
        class FakeEvent:
            def __init__(self, extra):
                self._extra = extra

            def get_extra(self, key, default=None):
                return self._extra.get(key, default)

        self.assertIn("life_lease", TRAILING_META_STATIC_INSTRUCTION)
        for scope_kind, chan in ((ScopeKind.PRIVATE, "private"), (ScopeKind.GROUP, "group")):
            hashes = []
            for idx in range(3):
                ctx = _make_context(scope_kind, f"hash-{chan}-{idx}")
                state = {
                    "prepared": {
                        "context": ctx,
                        "channel": chan,
                        "static_contract_features": {"trailing_meta": True},
                        "prompt_context_blocks": (
                            {"title": "动态事实", "instruction": "", "materials": [{"kind": "fact", "content": f"内容-{idx}"}]},
                        ),
                    },
                }
                ev = FakeEvent({CORE_REPLY_CONTEXT_EXTRA: state})
                req = NS(system_prompt="你是固定角色人设。", extra_user_content_parts=[], prompt=f"消息{idx}")
                inject_core_reply_perception_policy(ev, req)
                self.assertIn("life_lease", req.system_prompt)
                sig = signature_for_payload(
                    "test-model",
                    [{"role": "system", "content": req.system_prompt}, {"role": "user", "content": req.prompt}],
                    [],
                )
                hashes.append(sig.system_hash)
            self.assertEqual(len(set(hashes)), 1, f"{chan} system_hash must stay byte-invariant")

    async def test_core_reply_observations_persists_lease_timing_after_delivery(self):
        from astrbot_host.core_reply_observations import CoreReplyObservations

        app, priv_ctx, _ = await self.ready()
        grp_ctx = _make_context(ScopeKind.GROUP, "grp-obs-1")
        captured_outputs = []
        wakeups = []

        async def fake_wakeup(ctx, *, text, at=None, trailing_meta_enabled=True):
            wakeups.append((ctx.scope.kind.value, text, trailing_meta_enabled))
            return False

        app.state_maintenance.maybe_laya_semantic_wakeup = fake_wakeup
        session = NS(
            application=app,
            runtime=self.runtime,
            now=lambda: NOW,
            authorize=lambda _ctx: None,
        )
        owner = NS(
            capture_output=lambda ctx, **kw: (captured_outputs.append((ctx, kw)), "ref-1")[1],
        )
        obs = CoreReplyObservations(session)
        obs.owner = owner
        try:
            prepared_grp = {
                "context": grp_ctx,
                "turn_id": "t-grp-obs-1",
                "event_id": "e-grp-obs-1",
                "trailing_meta_enabled": True,
                "trailing_meta": {
                    "life_lease": {"activity": "去洗个热水澡", "minutes": 25},
                },
            }
            group_text = "我先去洗个澡，等会儿回来"
            pending = obs.output(prepared_grp, group_text)
            if pending is not None:
                await pending
            self.assertIsNone(read_active_life_lease(self.runtime, priv_ctx, now=NOW))
            t1 = obs.output(prepared_grp, group_text, state="send_returned")
            if t1 is not None:
                await t1
            lease = read_active_life_lease(self.runtime, priv_ctx, now=NOW + timedelta(minutes=2))
            self.assertIsNotNone(lease)
            self.assertEqual(lease["remaining_minutes"], 23)
            self.assertTrue(any(ctx == grp_ctx and row["text"] == group_text for ctx, row in captured_outputs))
            metadata = self.runtime.read_all(
                "SELECT value FROM runtime_metadata WHERE key LIKE 'role.state.%'",
                (),
            )
            role_metadata = "".join(row["value"] for row in metadata)
            self.assertNotIn(group_text, role_metadata)
            self.assertNotIn("去洗个热水澡", role_metadata)
            self.assertEqual(wakeups, [])

            # 2. Reply with trailing_meta_enabled=False schedules async Laya fallback wakeup!
            prepared_no_meta = {
                "context": priv_ctx,
                "turn_id": "t-priv-obs-2",
                "event_id": "e-priv-obs-2",
                "trailing_meta_enabled": False,
                "trailing_meta": None,
            }
            t2 = obs.output(prepared_no_meta, "那我去睡一会儿啦", state="send_returned")
            if t2 is not None:
                await t2
            if obs._pending:
                await asyncio.gather(*tuple(obs._pending), return_exceptions=True)
            self.assertEqual(len(wakeups), 1)
            self.assertEqual(wakeups[0][2], False)
            self.assertIn("睡一会儿", wakeups[0][1])
        finally:
            await obs.close()

    def test_companion_v2_ast_host_import_purity(self):
        violations = []
        base = ROOT / "companion_v2"
        for path in base.rglob("*.py"):
            rel = path.relative_to(base)
            if rel.parts and rel.parts[0] == "adapters":
                continue
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        root_mod = alias.name.split(".", 1)[0]
                        if root_mod in ("astrbot", "astrbot_host"):
                            violations.append(f"{rel}:{node.lineno}: import {alias.name}")
                elif isinstance(node, ast.ImportFrom):
                    if node.module:
                        root_mod = node.module.split(".", 1)[0]
                        if root_mod in ("astrbot", "astrbot_host"):
                            violations.append(f"{rel}:{node.lineno}: from {node.module}")
        self.assertEqual(violations, [], f"Host import purity violations: {violations}")


if __name__ == "__main__":
    unittest.main()
