"""Regression tests for hot-path SQLite indexing, async offload, and life/proactive state machines."""

from __future__ import annotations

import asyncio
from datetime import datetime, time, timedelta, timezone
import json
import re
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch
from pathlib import Path
from zoneinfo import ZoneInfo

from companion_v2.agenda.models import AgendaTarget, Memo, open_item_expiry
from companion_v2.agenda.service import AgendaService
from companion_v2.decision.client import LayaClientError
from companion_v2.decision.contract import LayaDecision
from companion_v2.decision.service import LayaDecisionService, flush_laya_ledger
from companion_v2.delivery.history import UNRESOLVED_LOOKBACK
from companion_v2.execution.models import TaskContext, digest, encode, stamp
from companion_v2.foundation.outcome import Outcome
from companion_v2.foundation.refs import (
    AudienceRef,
    OperationRef,
    RoleOwnerRef,
    ScopeKind,
    ScopeRef,
    SourceRef,
    SubjectKind,
    SubjectRef,
    VersionRef,
)
from companion_v2.identity_policy.models import AuthenticatedHostPrincipal, ResolvedIdentity, RoleBinding
from companion_v2.conversation.native_observations import NativeConversationObservations
from companion_v2.storage.repositories import OperationRepository
from companion_v2.proactive import persona_judge, prompts as proactive_prompts
from companion_v2.proactive.budget import ContactBudget
from companion_v2.proactive.care.engine import appraise
from companion_v2.proactive.care.models import DeviceObservation
from companion_v2.proactive.greetings import GreetingContactEvents
from companion_v2.proactive.preferences import ContactPreferences
from companion_v2.proactive.wake_events import WakeContactEvents
from companion_v2.role_work.journal.scheduling import (
    CROSS_MIDNIGHT_GRACE,
    DailyJournalSchedule,
    resolve_due_run_day,
)
from companion_v2.role_work.journal.self_review_service import SelfReviewService
from companion_v2.role_work.life import rest_gate
from companion_v2.role_work.life.body_clock import RoleBodyClock
from companion_v2.role_work.life.coordinator import RoleLifeCoordinator
from companion_v2.role_work.life.runtime import RoleLifeRuntime
from companion_v2.role_work.life.scheduling import bedtime_at
from companion_v2.role_work.models import (
    RoleActivity,
    RoleActivityState,
    RoleSleepReceipt,
)
from companion_v2.role_work.work_models import RoleWorkSpec
from companion_v2.role_work.state import humanized
from companion_v2.role_work.state.mood import prompts as mood_prompts
from companion_v2.role_work.timeline import query as timeline_query
from companion_v2.sources.models import SourceRecord
from companion_v2.storage.runtime import StorageRuntime
from companion_v2.system_prompts import background_rules


def _make_context(user_id: str = "u-100", role_id: str = "role-alpha") -> TaskContext:
    scope = ScopeRef(
        "inst-1",
        "onebot",
        ScopeKind.PRIVATE,
        user_id,
        "bot-1",
        "login-1",
        f"private:{user_id}",
        f"session:{user_id}",
    )
    user_ref = SubjectRef("inst-1", SubjectKind.HUMAN, user_id)
    role_ref = SubjectRef("inst-1", SubjectKind.BOT, role_id)
    binding = RoleBinding(scope=scope, role=role_ref, revision=1)
    principal = AuthenticatedHostPrincipal(
        "inst-1", "host-1", "onebot", user_id, bot_id="bot-1", account_id="login-1",
    )
    actor = ResolvedIdentity(principal, user_ref, "bind-1", 1, 1)
    audience = AudienceRef(scope, (user_ref,))
    return TaskContext(actor=actor, role_binding=binding, audience=audience)


def _make_source_ref(ctx: TaskContext, owner: str, source_id: str, at: datetime) -> SourceRef:
    return SourceRef(source_id, owner, ctx.scope, VersionRef(source_id, 1), at)


def _seed_operation(runtime: StorageRuntime, ctx: TaskContext, op_id: str, at: datetime) -> str:
    repo = OperationRepository(runtime)
    op = OperationRef(op_id, "proactive.contact", ctx.scope, VersionRef(op_id, 1), op_id)
    repo.reserve(op, parameter_hash=digest(op_id), observed_at=at).unwrap()
    return op_id


def _rest_settings(
    *,
    enable_rest_reply_simulation: bool = False,
    sleep_enabled: bool = True,
    sleep_timezone: str = "Asia/Shanghai",
    rest_reply_active_windows: str = "23:00-07:00",
    rest_reply_awake_grace_minutes: int = 30,
) -> rest_gate.Settings:
    return rest_gate.Settings(
        enable_rest_reply_simulation=enable_rest_reply_simulation,
        rest_reply_mode="probability",
        rest_reply_probability=0,
        rest_reply_llm_threshold=60,
        rest_reply_active_windows=rest_reply_active_windows,
        rest_reply_awake_grace_minutes=rest_reply_awake_grace_minutes,
        enable_rest_backlog_reply=True,
        rest_backlog_max_messages=6,
        sleep_timezone=sleep_timezone,
        sleep_enabled=sleep_enabled,
    )


class _DummyPreferences:
    def __init__(self, values: dict, observed_at: datetime):
        self.values = values
        self.observed_at = observed_at
        self.snapshot = SimpleNamespace(resolution_token="tok-1")

    def reason(self, _purpose):
        return None

    def dedup_applies(self, _purpose, _origin):
        return True


class HotPathQueryPlanTests(unittest.TestCase):
    """Verify every hot-path query uses an index with zero full table scans."""

    def test_all_hot_queries_avoid_scan_table(self):
        with tempfile.TemporaryDirectory() as tmp:
            runtime = StorageRuntime.open(data_root=Path(tmp), installation_id="inst-1")
            try:
                now = datetime(2026, 9, 21, 8, 0, tzinfo=timezone.utc)
                NativeConversationObservations(SimpleNamespace(runtime=runtime, tasks=SimpleNamespace(now=lambda: now)))
                ctx = _make_context()
                cutoff = stamp(now - timedelta(hours=12))
                unresolved_cutoff = stamp(now - UNRESOLVED_LOOKBACK)
                role_key = f"{ctx.scope.installation_id}:{ctx.scope.bot_id}:{ctx.role_binding.role.subject_id}"

                queries = [
                    (
                        "skip_cooldown_thought",
                        """SELECT created_at, json_extract(record_json, '$.decision') AS decision
                           FROM proactive_contacts
                           WHERE origin_key = ? AND created_at >= ?
                             AND json_extract(record_json, '$.thought_id') = ?
                           ORDER BY created_at DESC, contact_id DESC LIMIT 2""",
                        (ctx.key, cutoff, "thought-1"),
                    ),
                    (
                        "skip_cooldown_purpose",
                        """SELECT created_at, json_extract(record_json, '$.decision') AS decision
                           FROM proactive_contacts
                           WHERE origin_key = ? AND json_extract(record_json, '$.purpose') = ?
                             AND created_at >= ?
                           ORDER BY created_at DESC, contact_id DESC LIMIT 16""",
                        (ctx.key, "chat", cutoff),
                    ),
                    (
                        "wake_morning_contacts",
                        """SELECT created_at, record_json FROM proactive_contacts
                           WHERE origin_key = ? AND created_at >= ?
                             AND json_extract(record_json, '$.automatic_origin.morning_event.kind') = 'morning'
                           ORDER BY created_at DESC, contact_id DESC""",
                        (ctx.key, cutoff),
                    ),
                    (
                        "body_clock_workload_batches",
                        """SELECT COUNT(*) FROM conversation_batches
                           WHERE json_extract(context_json, '$.role_binding.scope.kind') = 'private'
                             AND json_extract(context_json, '$.role_binding.role.subject_id') = ?
                             AND json_extract(context_json, '$.role_binding.scope.bot_id') = ?
                             AND json_extract(context_json, '$.role_binding.scope.installation_id') = ?
                             AND created_at >= ?""",
                        ("role-alpha", "bot-1", "inst-1", cutoff),
                    ),
                    (
                        "body_clock_workload_native_obs",
                        """SELECT COUNT(*) FROM conversation_native_observations
                           WHERE kind = 'input' AND delivery_state = 'input_observed'
                             AND scope_kind = 'private' AND role_binding_key <> ''
                             AND json_extract(role_binding_key, '$.role.subject_id') = ?
                             AND json_extract(role_binding_key, '$.scope.bot_id') = ?
                             AND json_extract(role_binding_key, '$.scope.installation_id') = ?
                             AND observed_at >= ?""",
                        ("role-alpha", "bot-1", "inst-1", cutoff),
                    ),
                    (
                        "wake_events_native_obs",
                        """SELECT observed_at FROM conversation_native_observations
                           WHERE context_key = ? AND kind = 'input'
                             AND delivery_state = 'input_observed'
                             AND observed_at >= ? AND observed_at <= ?
                           ORDER BY observed_at DESC LIMIT 600""",
                        (ctx.key, cutoff, stamp(now)),
                    ),
                    (
                        "role_activities_recent",
                        """SELECT record_json FROM role_activities
                           WHERE owner_key = ? AND state = ? AND updated_at >= ?
                           ORDER BY updated_at DESC, activity_id DESC LIMIT 32""",
                        ("owner-1", "completed", cutoff),
                    ),
                    (
                        "delivery_history_unanswered",
                        """SELECT COUNT(*) FROM background_deliveries
                           WHERE origin_key = ? AND owner = 'proactive.contact'
                             AND state = 'delivered' AND delivered_at >= ?""",
                        (ctx.key, cutoff),
                    ),
                    (
                        "delivery_history_unresolved",
                        """SELECT COUNT(*) FROM background_deliveries
                           WHERE origin_key = ? AND owner = 'proactive.contact'
                             AND state IN ('dispatched', 'accepted', 'unknown')
                             AND dispatched_at >= ?""",
                        (ctx.key, unresolved_cutoff),
                    ),
                    (
                        "advance_deliveries_multipart",
                        """SELECT d.* FROM background_deliveries d
                           WHERE d.owner = 'proactive.contact'
                             AND d.state = 'delivered'
                             AND COALESCE(json_extract(d.request_json, '$.part_count'), 1) > 1
                             AND COALESCE(json_extract(d.request_json, '$.sequence'), 0)
                                 < COALESCE(json_extract(d.request_json, '$.part_count'), 1) - 1
                             AND d.delivered_at >= ?
                           ORDER BY d.delivered_at, d.delivery_id LIMIT 16""",
                        (cutoff,),
                    ),
                    (
                        "screen_events_latest",
                        """SELECT created_at FROM proactive_contacts
                           WHERE origin_key = ? AND json_extract(record_json, '$.purpose') = 'screen'
                             AND created_at >= ?
                           ORDER BY created_at DESC, contact_id DESC LIMIT 1""",
                        (ctx.key, cutoff),
                    ),
                    (
                        "screen_events_followup",
                        """SELECT d.delivered_at, c.record_json
                           FROM background_deliveries d
                           JOIN proactive_contacts c
                             ON c.contact_id = json_extract(d.request_json, '$.source_ref')
                           WHERE d.origin_key = ? AND d.owner = 'proactive.contact'
                             AND d.state = 'delivered' AND d.delivered_at >= ?
                           ORDER BY d.delivered_at DESC, d.delivery_id DESC LIMIT 8""",
                        (ctx.key, cutoff),
                    ),
                    (
                        "budget_routed_account_link",
                        """SELECT COUNT(DISTINCT json_extract(value, '$.logical_key'))
                           FROM runtime_metadata
                           WHERE key >= 'account-link-delivery:' AND key < 'account-link-delivery;'
                             AND json_valid(value)
                             AND json_extract(value, '$.target_key') = ?
                             AND json_extract(value, '$.at') >= ?""",
                        (ctx.key, cutoff),
                    ),
                ]
                for name, (table, _, _, _, _, scope_sql, condition) in timeline_query.STREAMS.items():
                    queries.append((
                        f"timeline_ceilings_{name}",
                        f"SELECT COALESCE(MAX(r.rowid), 0) AS ceiling FROM {table} "
                        f"WHERE r.owner_key = ? AND {scope_sql} = json(?) AND {condition}",
                        ("owner-1", '{"kind":"private"}'),
                    ))

                for label, sql, params in queries:
                    plan_rows = runtime.read_all("EXPLAIN QUERY PLAN " + sql, params)
                    details = [row["detail"] for row in plan_rows]
                    joined = " | ".join(details)
                    self.assertNotIn("SCAN ", joined, f"Unexpected table scan in {label}: {joined}")
            finally:
                runtime.close()


class EventLoopOffloadAndLedgerTests(unittest.IsolatedAsyncioTestCase):
    """Verify Laya ledger coalescing/offload and self-review job reuse / read-only cursor."""

    async def test_laya_decision_service_offloads_sqlite_and_coalesces_application(self):
        with tempfile.TemporaryDirectory() as tmp:
            runtime = StorageRuntime.open(data_root=Path(tmp), installation_id="inst-1")
            try:
                main_tid = threading.get_ident()
                main_thread_db_ops: list[str] = []
                orig_tx = runtime.transaction

                def guarded_tx(*args, **kwargs):
                    if threading.get_ident() == main_tid:
                        main_thread_db_ops.append("transaction")
                    return orig_tx(*args, **kwargs)

                runtime.transaction = guarded_tx

                store = SimpleNamespace(raw=lambda: {
                    "enabled": True,
                    "mode": "remote",
                    "endpoint": "https://example.invalid/laya",
                    "local_model_path": "",
                    "api_key": "",
                    "proxy": "",
                    "timeout_seconds": 3.0,
                    "request_format": "native",
                    "remote_model": "laya-test",
                    "followup_confidence_threshold": 0,
                    "decision_fields": {"action": True},
                })

                class _FakeClient:
                    last_trace = {"request": {"model": "laya-test"}, "response": {"format": "json"}, "processing": {}}

                    async def decide(self, _facts, *, enabled_fields):
                        return LayaDecision(
                            action="reply",
                            turn_state="complete",
                            reply_intent="direct",
                            reply_style="casual",
                            reply_form="text",
                            segment_mode="single",
                            tool_need="none",
                            reason_codes=(),
                            action_confidence=0.92,
                        )

                svc = LayaDecisionService(
                    store,
                    runtime=runtime,
                    origin_key="ctx-offload-1",
                    client_factory=lambda **_kw: _FakeClient(),
                )
                result = await svc.decide({"scope_kind": "private"})
                self.assertEqual(result["status"], "ok")
                await svc.record_application_async({"applied": "reply"})
                self.assertEqual(main_thread_db_ops, [], "Laya async path must not run SQLite tx on event loop")

                runtime.transaction = orig_tx
                events = svc.recent(limit=5)["events"]
                self.assertEqual(len(events), 1)
                self.assertEqual(events[0]["processing"]["application"], {"applied": "reply"})
            finally:
                runtime.close()

    async def test_self_review_cursor_is_read_only_and_run_reuses_prepared_job(self):
        with tempfile.TemporaryDirectory() as tmp:
            runtime = StorageRuntime.open(data_root=Path(tmp), installation_id="inst-1")
            try:
                tx_calls = 0
                orig_tx = runtime.transaction

                def counting_tx(*args, **kwargs):
                    nonlocal tx_calls
                    tx_calls += 1
                    return orig_tx(*args, **kwargs)

                runtime.transaction = counting_tx
                from companion_v2.role_work.journal.self_review_service import KIND as SR_KIND
                now_sr = datetime(2026, 9, 21, 8, 0, tzinfo=timezone.utc)
                svc = SelfReviewService.__new__(SelfReviewService)
                svc.runtime = runtime
                svc.closed = False
                svc.evidence = SimpleNamespace(
                    receipts=SimpleNamespace(life=SimpleNamespace(owner=lambda _c: RoleOwnerRef("inst-1", "bot-1", "role-alpha")))
                )
                svc.gateway = SimpleNamespace(router=SimpleNamespace(profiles={SR_KIND: True}))
                svc.guard = AsyncMock(return_value=None)
                svc.tasks = SimpleNamespace(now=lambda: now_sr)
                svc.operations = SimpleNamespace(get=lambda _id: Outcome.success(True))
                ctx_sr = _make_context()
                _key, cursor_val = svc._cursor(ctx_sr)
                self.assertIsNone(cursor_val)
                self.assertEqual(tx_calls, 0, "_cursor must be read-only and never open a write transaction")

                runtime.transaction = orig_tx
                prepare_calls = 0

                def fake_prepare(*_a, **_kw):
                    nonlocal prepare_calls
                    prepare_calls += 1
                    return None

                svc.prepare = fake_prepare
                fake_job = {"material_hash": "mh-1", "window_document": {"id": 1}, "at": now_sr}
                out = await svc.run(ctx_sr, "人设", prepared_job=fake_job)
                self.assertEqual(prepare_calls, 0, "run(prepared_job=...) must reuse precomputed job")
                self.assertEqual(out["state"], "already_attempted")
            finally:
                runtime.close()


class SleepWakeDreamAndNapStateMachineTests(unittest.IsolatedAsyncioTestCase):
    """Verify wake retry backoff, 24h dream bound + idempotency, and daytime nap wake."""

    def test_wake_backoff_retries_after_timeout_and_clears_on_success(self):
        rt = RoleLifeRuntime.__new__(RoleLifeRuntime)
        rt._workers = {}
        rt.results = {}
        rt._wake_retry_after = {}
        rt._wake_retry_attempts = {}
        now = datetime(2026, 9, 21, 7, 0, tzinfo=timezone.utc)
        rt.app = SimpleNamespace(now=lambda: now)

        wake_key = "wake:sleep-1:2"
        self.assertTrue(rt.should_attempt_wake(wake_key, now))

        # 1st attempt fails (timeout) -> 15s backoff, NOT permanently stuck!
        rt._record_worker_result(wake_key, Outcome.failed("life_wake_timeout", "timeout"))
        self.assertFalse(rt.should_attempt_wake(wake_key, now + timedelta(seconds=10)))
        self.assertTrue(rt.should_attempt_wake(wake_key, now + timedelta(seconds=15)))

        # Prepare retry clears old failed result; 2nd failure backs off to 60s.
        rt.prepare_wake_retry(wake_key)
        self.assertNotIn(wake_key, rt.results)
        now2 = now + timedelta(seconds=15)
        rt.app = SimpleNamespace(now=lambda: now2)
        rt._record_worker_result(wake_key, Outcome.failed("life_wake_timeout", "timeout2"))
        self.assertFalse(rt.should_attempt_wake(wake_key, now2 + timedelta(seconds=59)))
        self.assertTrue(rt.should_attempt_wake(wake_key, now2 + timedelta(seconds=60)))

        # Success stops future retries permanently.
        rt.prepare_wake_retry(wake_key)
        rt._record_worker_result(wake_key, Outcome.success({"ok": True}))
        self.assertFalse(rt.should_attempt_wake(wake_key, now2 + timedelta(hours=2)))

    def test_old_completed_sleeps_and_naps_never_trigger_dream_storm_or_pollute_sources(self):
        with tempfile.TemporaryDirectory() as tmp:
            runtime = StorageRuntime.open(data_root=Path(tmp), installation_id="inst-1")
            try:
                ctx = _make_context()
                now = datetime(2026, 9, 21, 8, 0, tzinfo=timezone.utc)
                owner = RoleOwnerRef("inst-1", "bot-1", "role-alpha")
                owner_key = digest(owner)

                # Seed 30 old (>24h) completed night sleeps + 1 recent daytime nap.
                with runtime.transaction() as conn:
                    for i in range(30):
                        started = now - timedelta(days=2 + i, hours=8)
                        ended = now - timedelta(days=2 + i)
                        act = RoleActivity(
                            activity_id=f"old-sleep-{i}",
                            role_id="role-alpha",
                            scope=ctx.scope,
                            started_at=started,
                            state=RoleActivityState.COMPLETED,
                            revision=2,
                            description="夜间睡眠",
                            checkpoint="醒来",
                            updated_at=ended,
                            work=RoleWorkSpec("sleep", ctx.key, f"daily-sleep-{i}", due_at=ended),
                            sleep=RoleSleepReceipt("night", 480, 480, slept_seconds=28800),
                        )
                        conn.execute(
                            "INSERT INTO role_activities VALUES (?, ?, ?, ?, ?, ?, ?)",
                            (owner_key, act.activity_id, encode(owner), act.revision,
                             act.state.value, stamp(ended), encode(act)),
                        )
                    nap_start = now - timedelta(hours=2)
                    nap_end = now - timedelta(hours=1, minutes=30)
                    nap_act = RoleActivity(
                        activity_id="recent-nap-1",
                        role_id="role-alpha",
                        scope=ctx.scope,
                        started_at=nap_start,
                        state=RoleActivityState.COMPLETED,
                        revision=2,
                        description="午休",
                        checkpoint="醒来",
                        updated_at=nap_end,
                        work=RoleWorkSpec("sleep", ctx.key, "daily-nap-2026-09-21", due_at=nap_end),
                        sleep=RoleSleepReceipt("nap", 25, 25, slept_seconds=1500),
                    )
                    conn.execute(
                        "INSERT INTO role_activities VALUES (?, ?, ?, ?, ?, ?, ?)",
                        (owner_key, nap_act.activity_id, encode(owner), nap_act.revision,
                         nap_act.state.value, stamp(nap_end), encode(nap_act)),
                    )

                from companion_v2.role_work.ledger import PersistentRoleLifeLedger
                ledger = PersistentRoleLifeLedger(runtime)
                rt = RoleLifeRuntime.__new__(RoleLifeRuntime)
                rt.context = ctx
                rt.app = SimpleNamespace(runtime=runtime, role_life=ledger, now=lambda: now)

                candidates = rt.recent_completed_sleeps(now=now)
                self.assertEqual(candidates, (), "30 old sleeps and recent nap must yield 0 dream candidates")
                source_count = runtime.read_one("SELECT COUNT(*) AS n FROM sources", ())["n"]
                self.assertEqual(source_count, 0)
            finally:
                runtime.close()

    def test_daytime_nap_wakes_immediately_when_rest_reply_simulation_disabled(self):
        with tempfile.TemporaryDirectory() as tmp:
            runtime = StorageRuntime.open(data_root=Path(tmp), installation_id="inst-1")
            try:
                from companion_v2.role_work.ledger import PersistentRoleLifeLedger
                from companion_v2.role_work.state.ownership import role_owner

                ctx = _make_context()
                owner = role_owner(ctx)
                # 14:10 Asia/Shanghai (06:10 UTC) — outside nighttime 23:00-07:00 rest window.
                now = datetime(2026, 9, 21, 6, 10, tzinfo=timezone.utc)
                nap_start = now - timedelta(minutes=10)
                nap_due = now + timedelta(minutes=15)
                ledger = PersistentRoleLifeLedger(runtime)
                nap_act = ledger.add_activity(
                    RoleActivity(
                        activity_id="nap-day-1",
                        role_id=ctx.role_binding.role.subject_id,
                        scope=ctx.scope,
                        started_at=nap_start,
                        state=RoleActivityState.ACTIVE,
                        revision=1,
                        description="角色短暂午休",
                        checkpoint="正在午休",
                        updated_at=nap_start,
                        work=RoleWorkSpec("sleep", ctx.key, "daily-nap-2026-09-21", due_at=nap_due),
                        sleep=RoleSleepReceipt("nap", 25, 25, slept_seconds=0),
                    )
                )
                body_clock = RoleBodyClock(SimpleNamespace(runtime=runtime, now=lambda: now), ledger)
                self.assertEqual(len(body_clock.active(ctx, "sleep")), 1)

                settings = _rest_settings(
                    enable_rest_reply_simulation=False,
                    sleep_enabled=True,
                    sleep_timezone="Asia/Shanghai",
                    rest_reply_active_windows="23:00-07:00",
                    rest_reply_awake_grace_minutes=30,
                )
                delay = rest_gate.deferral(
                    runtime,
                    ctx,
                    text="下午有空吗",
                    now=now,
                    settings=settings,
                    body_clock=body_clock,
                )
                self.assertEqual(delay, 0.0)
                self.assertEqual(body_clock.active(ctx, "sleep"), ())
                after = ledger.activity(nap_act.activity_id, owner=owner)
                self.assertEqual(after.state, RoleActivityState.PAUSED)
            finally:
                runtime.close()


class AntiSpamOpenLoopAndBudgetTests(unittest.IsolatedAsyncioTestCase):
    """Verify two-tier event gating, open-loop lease rollback, and unresolved budget TTL."""

    def test_two_tier_gating_blocks_soft_events_on_unanswered_pause_but_allows_tier1(self):
        from companion_v2.proactive.scheduling import ContactSchedule
        from companion_v2.proactive.models import EvidenceSnapshot, Opportunity, Thought, ThoughtKind
        from companion_v2.proactive.contact_models import ContactIntent

        now = datetime(2026, 9, 21, 12, 0, tzinfo=timezone.utc)
        ctx = _make_context()
        opp_soft = Opportunity("meal-1", ctx.scope, now, now + timedelta(minutes=10))
        intent_soft = ContactIntent(
            "care",
            Thought("t-meal", opp_soft, ThoughtKind.CONVERSATION, "午饭", EvidenceSnapshot(ctx.scope, now, ()), 1.0),
        )
        opp_alert = Opportunity("alert-1", ctx.scope, now, now + timedelta(minutes=10))

        notes: list[tuple] = []

        def build_sched(*, with_alert: bool):
            sched = ContactSchedule.__new__(ContactSchedule)
            sched.runtime = SimpleNamespace(read_one=lambda *_a, **_kw: None)
            sched.rhythm = SimpleNamespace(
                burst_slot=lambda *_a, **_kw: None,
                base_interval_seconds=lambda _p: 3600,
                interval_seconds=lambda _p, **_kw: 3600,
                hour_allows=lambda *_a, **_kw: True,
                closing_hold=lambda *_a, **_kw: None,
            )
            sched.wake_events = None
            sched.calendar_events = None
            sched.official_alert_events = (
                SimpleNamespace(select=lambda *_a, **_kw: (opp_alert, {"id": "alert-1"}))
                if with_alert else None
            )
            sched._appointment_silence = lambda *_a, **_kw: False
            sched._recent_attempt_blocking = lambda *_a, **_kw: False
            sched._note_window = lambda _ctx, _row, _at, stage, status, reason, **_kw: notes.append((stage, status, reason))
            sched.greeting_events = SimpleNamespace(select=lambda *_a, **_kw: (opp_soft, (intent_soft,), {"kind": "day_anchor"}))
            sched.health_events = SimpleNamespace(select=lambda *_a, **_kw: None)
            sched.events = None
            sched.journal_events = None
            sched.growth_events = None
            sched.screen_events = SimpleNamespace(select=lambda *_a, **_kw: None)
            sched.date_events = SimpleNamespace(select=lambda *_a, **_kw: None)
            sched.meal_events = SimpleNamespace(select=lambda *_a, **_kw: (opp_soft, (intent_soft,), {"kind": "lunch"}))
            sched.balance_events = SimpleNamespace(select=lambda *_a, **_kw: None)
            sched.news_events = SimpleNamespace(select=lambda *_a, **_kw: (opp_soft, {"id": "news-1"}))
            sched.weather_events = None
            sched.weather_change_events = None
            sched._followup_candidate = lambda *_a, **_kw: None
            sched._open_loop_candidate = lambda *_a, **_kw: None
            sched.reminiscence_events = None
            sched.health_source = None
            return sched

        prefs = SimpleNamespace(
            values={
                "proactive_hour_activity_curve": "balanced",
                "unanswered_pause_after": 2,
            },
            automatic_reason=lambda: None,
            master_disabled=lambda: False,
            unanswered_paused=lambda count: count >= 2,
            reason=lambda _p: None,
        )
        event = SimpleNamespace(source=_make_source_ref(ctx, "conversation", "evt-1", now - timedelta(hours=2)), received_at=now - timedelta(hours=2))
        batch = {"role_instruction": "角色人设", "created_at": stamp(now - timedelta(hours=2))}
        interaction = {"contacts_since_last_input": 2, "last_input_at": stamp(now - timedelta(hours=2))}

        def wire_plan(sched):
            sched._planning_preferences = lambda *_a, **_kw: Outcome.success(prefs)
            sched.contacts = SimpleNamespace(
                _adopt=lambda *_a, **_kw: None,
                history=SimpleNamespace(interaction=lambda *_a, **_kw: interaction),
                budget=SimpleNamespace(contacts=lambda *_a, **_kw: None),
            )
            sched._origin = lambda *_a, **_kw: ({"batch_id": "b1"}, batch, event)
            sched._first_opening = lambda *_a, **_kw: now - timedelta(hours=1)
            sched.rhythm.last_contact = lambda *_a, **_kw: None
            return sched

        # Soft events (greeting/meal/news) MUST all be blocked by unanswered_pause.
        with patch("companion_v2.conversation.native_turns.foreground_busy", return_value=False):
            sched_soft = wire_plan(build_sched(with_alert=False))
            res_soft = sched_soft._plan({"origin_key": ctx.key, "batch_id": "b1"}, now, context=ctx)
            self.assertIsNone(res_soft)
            self.assertEqual(notes[-1], ("rhythm", "skipped", "unanswered_pause"))

            # Tier 1 official_alert MUST bypass unanswered_pause.
            sched_tier1 = wire_plan(build_sched(with_alert=True))
            res_tier1 = sched_tier1._plan({"origin_key": ctx.key, "batch_id": "b1"}, now, context=ctx)
            self.assertIsNotNone(res_tier1)
            self.assertIn("official_alert_pending", res_tier1[4])

    async def test_open_loop_cancelled_worker_releases_lease_and_preserves_followup_count_zero(self):
        from companion_v2.proactive.scheduling import ContactSchedule

        with tempfile.TemporaryDirectory() as tmp:
            runtime = StorageRuntime.open(data_root=Path(tmp), installation_id="inst-1")
            try:
                ctx = _make_context()
                now = datetime(2026, 9, 21, 10, 0, tzinfo=timezone.utc)
                agenda = AgendaService(runtime)
                target = AgendaTarget(ctx.scope, ctx.role_binding.role, ctx.actor.subject)
                memo = Memo(
                    memo_id="ol-cancel-1",
                    target=target,
                    revision=1,
                    state="active",
                    title="下午看牙医",
                    body="检查一下",
                    pinned=False,
                    schedule=None,
                    sequence=0,
                    completion_count=0,
                    creator=ctx.actor,
                    content_revision=1,
                    purpose="open_loop",
                    expires_at=open_item_expiry(now, None, 0),
                    created_at=now,
                )
                agenda.repository.save_memo(memo, expected_revision=0, now=now)

                # Claim short lease -> followup_count remains 0 while leased.
                self.assertTrue(agenda.repository.claim_open_loop_followup("ol-cancel-1", at=now))
                self.assertTrue(agenda.repository.open_loop_followup_leased("ol-cancel-1", at=now))
                self.assertEqual(agenda.repository.memo("ol-cancel-1").followup_count, 0)
                # Duplicate claim while lease active is rejected.
                self.assertFalse(agenda.repository.claim_open_loop_followup("ol-cancel-1", at=now + timedelta(seconds=30)))

                # Simulate worker cancelled mid-generation (asyncio.CancelledError is BaseException).
                started = asyncio.Event()

                async def slow_contact(*_a, **_kw):
                    started.set()
                    await asyncio.sleep(60)

                sched = ContactSchedule.__new__(ContactSchedule)
                sched.runtime = runtime
                sched.tasks = SimpleNamespace(now=lambda: now)
                sched.contacts = SimpleNamespace(contact=slow_contact)
                sched.reminder_events = None
                sched._kill_switch_reason = lambda *_a, **_kw: None
                sched._note_window = lambda *_a, **_kw: None
                plan = (
                    ctx,
                    SimpleNamespace(opportunity_id="opp-ol-1"),
                    (SimpleNamespace(purpose="followup"),),
                    "人设",
                    {"batch_id": "b1", "open_loop_event": {"memo_id": "ol-cancel-1"}},
                )
                task = asyncio.create_task(sched._run(plan))
                await started.wait()
                task.cancel()
                with self.assertRaises(asyncio.CancelledError):
                    await task

                # Lease must be rolled back immediately and followup_count stays 0 -> re-claimable!
                self.assertFalse(agenda.repository.open_loop_followup_leased("ol-cancel-1", at=now))
                self.assertEqual(agenda.repository.memo("ol-cancel-1").followup_count, 0)
                self.assertTrue(agenda.repository.claim_open_loop_followup("ol-cancel-1", at=now + timedelta(minutes=1)))

                # Only confirmed delivery finalizes followup_count = 1.
                self.assertTrue(agenda.repository.record_open_loop_followup_delivery("ol-cancel-1", at=now + timedelta(minutes=2)))
                final_memo = agenda.repository.memo("ol-cancel-1")
                self.assertEqual(final_memo.followup_count, 1)
                self.assertFalse(agenda.repository.open_loop_followup_leased("ol-cancel-1", at=now + timedelta(minutes=2)))
            finally:
                runtime.close()

    def test_stale_unknown_deliveries_do_not_exhaust_daily_quota_and_counts_are_unified(self):
        with tempfile.TemporaryDirectory() as tmp:
            runtime = StorageRuntime.open(data_root=Path(tmp), installation_id="inst-1")
            try:
                ctx = _make_context()
                now = datetime(2026, 9, 21, 10, 0, tzinfo=timezone.utc)
                stale_at = stamp(now - timedelta(hours=48))
                recent_at = stamp(now - timedelta(minutes=30))

                for i in range(5):
                    _seed_operation(runtime, ctx, f"op-stale-{i}", now - timedelta(hours=48))
                with runtime.transaction() as conn:
                    # 5 stale 48h-old unknown direct deliveries.
                    for i in range(5):
                        cid = f"stale-contact-{i}"
                        conn.execute(
                            "INSERT INTO proactive_contacts VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                            (cid, f"task-stale-{i}", ctx.key,
                             json.dumps({"purpose": "chat", "administrator_test": False}),
                             "hi", "h", f"op-stale-{i}", stale_at),
                        )
                        conn.execute(
                            """INSERT INTO background_deliveries
                               (delivery_id, owner, origin_key, request_json, payload_hash, sender_json,
                                task_id, state, operation_id, dispatched_at, receipt_ref, platform_ref,
                                delivered_at, reason)
                               VALUES (?, 'proactive.contact', ?, ?, 'ph', '{}', ?, 'unknown', ?, ?, NULL, NULL, NULL, 'timeout')""",
                            (f"del-stale-{i}", ctx.key,
                             json.dumps({"source_ref": cid, "sequence": 0, "part_count": 1}),
                             f"task-stale-{i}", f"op-stale-{i}", stale_at),
                        )
                    # 2 stale 48h-old unknown routed deliveries.
                    for i in range(2):
                        conn.execute(
                            "INSERT INTO runtime_metadata (key, value) VALUES (?, ?)",
                            (
                                f"account-link-delivery:stale-{i}",
                                json.dumps({
                                    "target_key": ctx.key,
                                    "source_key": "other-ctx",
                                    "logical_key": f"routed-stale-{i}",
                                    "state": "unknown",
                                    "at": stale_at,
                                }),
                            ),
                        )

                prefs = _DummyPreferences({"quiet_timezone": "Asia/Shanghai", "max_contacts_24h": 2}, now)
                budget = ContactBudget(runtime)
                usage = budget.delivery_usage(ctx, prefs, now)["session"]
                self.assertEqual(usage["used"], 0)
                self.assertEqual(usage["unresolved"], 0)
                # Must not raise contact_delivery_budget!
                budget.contacts(ctx, prefs, now)

                # Add 1 today routed delivered message -> contacts(), delivery_usage(), rhythm_snapshot() ALL agree (1).
                with runtime.transaction() as conn:
                    conn.execute(
                        "INSERT INTO runtime_metadata (key, value) VALUES (?, ?)",
                        (
                            "account-link-delivery:today-1",
                            json.dumps({
                                "target_key": ctx.key,
                                "source_key": "other-ctx",
                                "logical_key": "routed-today-1",
                                "state": "delivered",
                                "at": recent_at,
                            }),
                        ),
                    )
                usage2 = budget.delivery_usage(ctx, prefs, now)["session"]
                rhythm = budget.rhythm_snapshot(ctx, prefs, now)
                self.assertEqual(usage2["used"], 1)
                self.assertEqual(usage2["delivered"], 1)
                self.assertEqual(rhythm["delivered_today"], 1)
                self.assertEqual(rhythm["delivered_last_4_hours"], 1)
                self.assertEqual(rhythm["minutes_since_last_delivery"], 30)
            finally:
                runtime.close()


class TimezoneCrossMidnightAndNativeWakeTests(unittest.TestCase):
    """Verify 4 timezone/cross-midnight fixes and native wake observation merging."""

    def test_humanized_planned_wake_formats_in_local_timezone_not_utc_slice(self):
        sim = {
            "values": {"energy": 60},
            "sleep_execution": {
                "state": "sleeping",
                "planned_wake_at": "2026-09-21T23:00:00+00:00",
                "timezone": "Asia/Shanghai",
            },
        }
        texts = humanized.facets(sim, intensity=100)
        self.assertIn("正在休息，计划 07:00 醒来", texts)
        self.assertNotIn("23:00", " ".join(texts))

    def test_care_engine_uses_logical_night_date_across_midnight(self):
        light = DeviceObservation(alias="卧室灯", category="light", online=True, state={"on": True})
        ac = DeviceObservation(alias="卧室空调", category="air_conditioner", online=True, state={"on": True, "target_temperature": 21})
        cfg = {"enable": True, "concerns": {"sleep_light": {"enabled": True}, "ac_temperature": {"enabled": True}}}
        tz = ZoneInfo("Asia/Shanghai")
        before_mid = datetime(2026, 9, 21, 23, 30, tzinfo=tz)
        after_mid = datetime(2026, 9, 22, 0, 5, tzinfo=tz)

        imp_before = {item["concern_id"]: item["marker"] for item in appraise(cfg, [light, ac], before_mid)}
        imp_after = {item["concern_id"]: item["marker"] for item in appraise(cfg, [light, ac], after_mid)}
        self.assertEqual(imp_before["sleep_light"], "sleep_light:卧室灯:2026-09-21")
        self.assertEqual(imp_after["sleep_light"], "sleep_light:卧室灯:2026-09-21")
        self.assertEqual(imp_before["ac_temperature"], "ac_temperature:卧室空调:2026-09-21")
        self.assertEqual(imp_after["ac_temperature"], "ac_temperature:卧室空调:2026-09-21")

    def test_journal_schedule_cross_midnight_grace_recovers_yesterday_within_2h_only(self):
        tz = ZoneInfo("Asia/Shanghai")
        due_utc = datetime(2026, 9, 21, 23, 50, tzinfo=tz).astimezone(timezone.utc)
        schedule = DailyJournalSchedule(
            schedule_id="s1",
            context=_make_context(),
            event=SimpleNamespace(),
            role_instruction="人设",
            timezone="Asia/Shanghai",
            local_time=time(23, 50),
            next_at=due_utc,
        )
        # 00:05 (+15m <= 2h grace) -> catches up yesterday's 2026-09-21 entry!
        at_0005 = datetime(2026, 9, 22, 0, 5, tzinfo=tz).astimezone(timezone.utc)
        self.assertEqual(resolve_due_run_day(schedule, at_0005), "2026-09-21")
        # 02:30 (+2h40m > 2h grace) -> does NOT backfill yesterday!
        at_0230 = datetime(2026, 9, 22, 2, 30, tzinfo=tz).astimezone(timezone.utc)
        self.assertIsNone(resolve_due_run_day(schedule, at_0230))

    def test_dst_wall_clock_precision_across_greetings_bedtime_and_rest_gate(self):
        ny = ZoneInfo("America/New_York")
        # Spring-forward day 2026-03-08 (clocks jump 02:00 -> 03:00; 08:00 local is 12:00 UTC, not 13:00 UTC!).
        spring_at = datetime(2026, 3, 8, 8, 15, tzinfo=ny).astimezone(timezone.utc)
        prefs = _DummyPreferences({
            "quiet_timezone": "America/New_York",
            "enable_daily_greetings": True,
            "greeting_morning_window": "08:00-10:00",
            "greeting_noon_window": "12:00-14:00",
            "greeting_evening_window": "19:00-21:00",
            "insomnia_night_daily_limit": 2,
            "insomnia_night_start": "23:00",
            "insomnia_night_end": "04:00",
        }, spring_at)
        greetings = GreetingContactEvents(SimpleNamespace(runtime=None))
        opp, _marker = greetings._anchor_slot(_make_context(), prefs, spring_at)
        self.assertEqual(opp.opened_at.astimezone(ny).strftime("%H:%M"), "08:00")
        self.assertEqual(opp.expires_at.astimezone(ny).strftime("%H:%M"), "10:00")

        # Fall-back night 2026-11-01 (23:30 on 10-31 to 04:00 on 11-01 spans 5h30m real time).
        fall_at = datetime(2026, 11, 1, 3, 30, tzinfo=ny).astimezone(timezone.utc)
        night = greetings._night(prefs, fall_at)
        self.assertEqual(night["opened"].astimezone(ny).strftime("%H:%M"), "01:00")
        self.assertEqual(night["expires"].astimezone(ny).strftime("%H:%M"), "04:00")

        # bedtime_at with 0 variation lands on exact 23:00 local on DST spring-forward day.
        owner = SimpleNamespace(installation_id="i", bot_id="b", persona_id="r")
        bed = bedtime_at(owner, datetime(2026, 3, 8).date(), "America/New_York", time(23, 0), 0)
        self.assertEqual(bed.astimezone(ny).strftime("%H:%M"), "23:00")

        # rest_gate._active_window_instance zeroes seconds & microseconds and respects DST wall clock.
        settings = _rest_settings(
            enable_rest_reply_simulation=True,
            sleep_timezone="America/New_York",
            rest_reply_active_windows="23:00-07:00",
        )
        at_with_secs = datetime(2026, 3, 8, 1, 15, 47, 654321, tzinfo=ny).astimezone(timezone.utc)
        wake_at, _wkey = rest_gate._active_window_instance(settings, now=at_with_secs)
        self.assertEqual(wake_at.second, 0)
        self.assertEqual(wake_at.microsecond, 0)
        self.assertEqual(wake_at.astimezone(ny).strftime("%H:%M"), "07:00")

    def test_wake_events_merges_native_observations_when_conversation_batches_empty(self):
        with tempfile.TemporaryDirectory() as tmp:
            runtime = StorageRuntime.open(data_root=Path(tmp), installation_id="inst-1")
            try:
                ctx = _make_context()
                tz = ZoneInfo("Asia/Shanghai")
                now = datetime(2026, 9, 21, 9, 0, tzinfo=tz).astimezone(timezone.utc)
                NativeConversationObservations(SimpleNamespace(runtime=runtime, tasks=SimpleNamespace(now=lambda: now)))
                with runtime.transaction() as conn:
                    for day_offset in range(1, 8):
                        obs_at = datetime(2026, 9, 21 - day_offset, 7, 30, tzinfo=tz).astimezone(timezone.utc)
                        conn.execute(
                            """INSERT INTO conversation_native_observations
                               (observation_id, context_key, memory_owner, conversation_owner,
                                turn_id, event_id, kind, delivery_state, context_json, source_json,
                                content_hash, observed_at, effective_at, scope_kind, role_binding_key, context_hash)
                               VALUES (?, ?, 'mem-1', 'conv-1', ?, ?, 'input', 'input_observed', '{}', '{}',
                                       'ch', ?, ?, 'private', '{}', '')""",
                            (f"obs-{day_offset}", ctx.key, f"turn-{day_offset}", f"evt-{day_offset}",
                             stamp(obs_at), stamp(obs_at)),
                        )
                wake = WakeContactEvents(SimpleNamespace(runtime=runtime))
                samples = wake._routine_samples(ctx, now, zone=tz, window_days=14)
                self.assertEqual(len(samples), 7)
            finally:
                runtime.close()


class PromptHygieneJudgeToleranceAndCoordinatorTests(unittest.IsolatedAsyncioTestCase):
    """Verify prompt hygiene, defensive _receipt pop, judge empty text, and O(N) coordinator."""

    def test_prompts_have_no_numeric_rpg_or_dedup_threshold_leaks_and_guidance_is_slimmed(self):
        # 1. mood.prompts.reply() must never leak joy=\d+, 基线 \d+, or →\d.
        mood_doc = {"joy": 8, "anger": 2, "sorrow": 5, "fear": 1, "baseline": 5, "intensity": "moderate", "description": "挺开心"}
        dyn = {"reference": {"joy": 6.2, "anger": 1.0, "sorrow": 3.0, "fear": 1.0}, "cross_window": True}
        reply_text = mood_prompts.reply(mood_doc, dyn, neutral=False)
        self.assertIsNone(re.search(r"(?:joy|anger|sorrow|fear)=\d+", reply_text))
        self.assertNotIn("基线", reply_text)
        self.assertNotIn("→", reply_text)
        self.assertIn("当前心绪", reply_text)

        # 2. greetings._state_hint() must never leak 精力=\d+.
        fake_state = SimpleNamespace(
            runtime=None,
            read=lambda _ctx, at=None: {"values": {"energy": 42, "mood": "平和"}},
        )
        greetings = GreetingContactEvents(SimpleNamespace(runtime=None), role_state=fake_state)
        hint = greetings._state_hint(_make_context(), datetime(2026, 9, 21, 8, 0, tzinfo=timezone.utc))
        self.assertIsNone(re.search(r"精力=\d+", hint))
        self.assertIn("精力偏低", hint)

        # 3. dedup_guidance() must never leak algorithm anchor/overlap thresholds.
        prefs = _DummyPreferences({
            "dedup_sent_window_minutes": 180,
            "dedup_weather_window_minutes": 180,
            "dedup_last_message_window_minutes": 60,
            "dedup_min_shared_tokens": 3,
            "dedup_min_overlap_ratio": 0.65,
        }, datetime(2026, 9, 21, 8, 0, tzinfo=timezone.utc))
        guidance, _cutoff = proactive_prompts.dedup_guidance(prefs, "chat", {})
        self.assertNotIn("最少共享锚点", guidance)
        self.assertNotIn("最低重叠比例", guidance)

        # 4. evidence_materials() tolerates payload without _receipt.
        ctx_ev = _make_context()
        at_ev = datetime(2026, 9, 21, 8, 0, tzinfo=timezone.utc)
        rec = SourceRecord(
            reference=_make_source_ref(ctx_ev, "news", "news-1", at_ev),
            audience=ctx_ev.audience,
            content_hash="h",
            payload=json.dumps({"headline": "测试新闻"}, ensure_ascii=False),
        )
        mats = proactive_prompts.evidence_materials((rec,))
        self.assertEqual(len(mats), 1)
        self.assertIn("测试新闻", mats[0].payload)

        # 5. background_rules slimming >= 35% vs original baseline lengths.
        self.assertLessEqual(len(background_rules.CONTACT_GUIDANCE), 2600)
        self.assertLessEqual(len(background_rules.STATE_MAINTENANCE_GUIDANCE), 1100)
        self.assertLessEqual(len(background_rules.PROACTIVE_JUDGE_GUIDANCE), 1500)

    def test_persona_judge_tolerates_empty_or_null_text_on_send_and_drop(self):
        for payload in (
            {"decision": "send", "score": 88, "reason": "自然", "text": ""},
            {"decision": "send", "score": 88, "reason": "自然", "text": None},
            {"decision": "send", "score": 88, "reason": "自然", "text": "   "},
            {"decision": "drop", "score": 25, "category": "timing", "reason": "太晚", "text": ""},
            {"decision": "drop", "score": 25, "category": "timing", "reason": "太晚", "text": None},
        ):
            decision, score, reason, category, revision = persona_judge.judge_output(json.dumps(payload, ensure_ascii=False))
            self.assertEqual(decision, payload["decision"])
            self.assertIsNone(revision)

        # Non-empty text on send/drop is still rejected.
        with self.assertRaises(ValueError):
            persona_judge.judge_output(json.dumps({"decision": "send", "score": 88, "reason": "自然", "text": "私自改写"}))
        # Empty text on rewrite is still rejected.
        with self.assertRaises(ValueError):
            persona_judge.judge_output(json.dumps({"decision": "rewrite", "score": 85, "category": "wording", "reason": "润色", "text": ""}))

    def test_coordinator_multi_window_sleep_election_is_linear_per_tick(self):
        now = datetime(2026, 9, 21, 15, 0, tzinfo=timezone.utc)
        app = SimpleNamespace(now=lambda: now, runtime=None, configuration=None)
        coord = RoleLifeCoordinator(app)
        app.life_runtime = coord
        owner = RoleOwnerRef("inst-1", "bot-1", "role-alpha")

        refresh_counts: dict[str, int] = {}

        class _FakeRoutine:
            def __init__(self, key: str):
                self.context = SimpleNamespace(key=key)
                self.owner = owner
                self._closed = False
                self._retired = False
                self.instruction = "人设"
                self.settings = {"enabled": True, "sleep_enabled": True}
                self._next_sleep = now
                refresh_counts[key] = 0

            def refresh(self):
                refresh_counts[self.context.key] += 1

            def authorize(self):
                return True

            def advance(self):
                coord.refresh_once_in_tick(self)
                coord.owns_sleep_schedule(self)

        for i in range(10):
            key = f"win-{i:02d}"
            coord.routines[key] = _FakeRoutine(key)

        coord.advance()
        for key, count in refresh_counts.items():
            self.assertLessEqual(count, 1, f"Window {key} called refresh() {count} times in 1 tick (expected <= 1)")
        self.assertEqual(sum(refresh_counts.values()), 10)

    async def test_judge_rewrite_passes_rewritten_effective_body_to_reaction_and_image_gen(self):
        """Assert delayed reaction selection & image generation receive rewritten body_text."""
        from companion_v2.proactive.service import ProactiveContacts

        with tempfile.TemporaryDirectory() as tmp:
            runtime = StorageRuntime.open(data_root=Path(tmp), installation_id="inst-1")
            try:
                ctx = _make_context()
                now = datetime(2026, 9, 21, 10, 0, tzinfo=timezone.utc)
                contact_id = "contact-rewrite-media-1"
                judge_task_id = "judge-task-1"
                record_doc = {
                    "decision": "judge_pending",
                    "purpose": "chat",
                    "sources": [],
                    "source_hashes": [],
                    "administrator_test": True,
                    "opened_at": stamp(now - timedelta(minutes=1)),
                    "expires_at": stamp(now + timedelta(minutes=10)),
                    "thought_summary": "日常问候",
                    "request_hash": "req-hash-1",
                    "judge": {"task_id": judge_task_id, "signature": "sig-1"},
                    "diagnostic_origin": {"_diagnostic": {"source_mode": "no_conversation", "route_id": "test", "purpose": "chat"}},
                    "diagnostic_role_instruction": "温柔日常人格",
                    "pending_reaction_intent": "微笑打招呼",
                    "pending_image_prompt": "窗边一杯热拿铁",
                    "image_selection_seed": "seed-1",
                    "parts": [{"text": "旧草稿A", "payload_hash": "ph"}],
                }
                _seed_operation(runtime, ctx, "op-compose-1", now)
                with runtime.transaction() as conn:
                    conn.execute(
                        "INSERT INTO proactive_contacts VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                        (contact_id, "compose-task-1", ctx.key, json.dumps(record_doc, ensure_ascii=False),
                         "旧草稿A", "ph", "op-compose-1", stamp(now)),
                    )

                captured_reaction: list[str] = []
                captured_image: list[str] = []

                async def fake_select_for_contact(_ctx, _intent, *, reply_text, diagnostic=False):
                    captured_reaction.append(reply_text)
                    return None

                async def fake_generate_image(_run, _cid, _prompt, _seed, **kwargs):
                    captured_image.append(kwargs.get("body_text", ""))
                    return {"state": "skipped", "code": "test"}, None

                prefs = _DummyPreferences({
                    "note": "",
                    "quiet_timezone": "Asia/Shanghai",
                    "proactive_persona_judge_threshold": 60,
                }, now)
                prefs.require_contact = lambda *_a, **_kw: None

                svc = ProactiveContacts.__new__(ProactiveContacts)
                svc.runtime = runtime
                svc.tasks = SimpleNamespace(now=lambda: now)
                svc.schedule = SimpleNamespace(validate_diagnostic_origin=lambda *_a, **_kw: None)
                svc._records = lambda *_a, **_kw: ()
                svc.preferences = SimpleNamespace(read=lambda *_a, **_kw: Outcome.success(prefs))
                svc.history = None
                svc._annual_calendars = lambda *_a, **_kw: ()
                svc._role_state_summary = lambda *_a, **_kw: None
                svc._proactive_state_injection_options = lambda *_a, **_kw: ("full", 50)
                svc.expression_review = None
                svc.laya_decision_resolver = None
                svc.system_prompts = SimpleNamespace(overrides=lambda *_a, **_kw: {})
                svc._awaiting_user_reply = lambda *_a, **_kw: False
                svc._dangling_after_own_reply = lambda *_a, **_kw: False
                svc._duplicate_reason = lambda *_a, **_kw: None
                svc._reaction_available = lambda *_a, **_kw: True
                svc.semantics = SimpleNamespace(reactions=SimpleNamespace(select_for_contact=fake_select_for_contact))
                svc.images = SimpleNamespace(generate=fake_generate_image)
                svc._expression_plans = lambda *_a, **_kw: (None, None)
                svc._seal_parts = lambda doc, body, segs, **_kw: (doc.update({"parts": [{"text": body or "", "payload_hash": "p2"}]}) or "p2")
                svc.operations = SimpleNamespace(
                    reserve=lambda *_a, **_kw: Outcome.success(True),
                    transition=lambda *_a, **_kw: Outcome.success(True),
                )
                svc.delivery = SimpleNamespace(queue=lambda *_a, **_kw: Outcome.success(True))
                svc.notify = lambda: None
                svc._push_contact = AsyncMock(return_value=None)
                svc.gateway = SimpleNamespace(
                    generate=AsyncMock(return_value=SimpleNamespace(
                        draft=SimpleNamespace(text=json.dumps({
                            "decision": "rewrite",
                            "score": 90,
                            "category": "wording",
                            "reason": "更自然",
                            "text": "新正文B",
                        }, ensure_ascii=False)),
                        call_id="call-judge-1",
                    )),
                    ledger=SimpleNamespace(discard=lambda *_a: None),
                )

                run = SimpleNamespace(
                    task=SimpleNamespace(
                        task_id=judge_task_id,
                        spec=SimpleNamespace(context=ctx, idempotency_key=contact_id, request_ref="req-ref-1"),
                    ),
                    claim=SimpleNamespace(attempt_id="att-1"),
                    validate=lambda: SimpleNamespace(effect="none"),
                    begin_effect=lambda: None,
                    record_operation=lambda *_a: None,
                )

                await svc._judge_generate(run)
                self.assertEqual(captured_reaction, ["新正文B"])
                self.assertEqual(captured_image, ["新正文B"])
            finally:
                runtime.close()


if __name__ == "__main__":
    unittest.main()
