"""Regression tests for Issue #1287: reminder dispatch reliability, recovery, and visibility."""

from __future__ import annotations

import asyncio
from dataclasses import replace
from datetime import datetime, timedelta, timezone
import json
import logging
import unittest
from unittest.mock import patch

from astrbot_host.core_reply_context import build_core_reply_prompt
from astrbot_host.core_reply_telemetry import _signature
from astrbot_host.core_reply_tools import CoreReplyToolSession
from companion_v2.agenda.background import AgendaDispatchPolicy, OWNER as AGENDA_OWNER
from companion_v2.agenda.models import AgendaTarget, Frequency, Schedule
from companion_v2.agenda.recovery import (
    ATTEMPTS_TABLE,
    NOTICES_TABLE,
    ensure_agenda_recovery_schema,
    list_pending_notices,
)
from companion_v2.conversation.agenda_tools import AgendaRoleSession
from companion_v2.conversation.foreground import EvidencePromptCompiler, ForegroundContextAssembler
from companion_v2.conversation.models import InboundConversationEvent
from companion_v2.delivery.service import DeliveryRequest
from companion_v2.execution.models import TaskContext
from companion_v2.foundation.outcome import Outcome
from companion_v2.foundation.refs import AudienceRef, SourceRef, SubjectKind, SubjectRef, VersionRef
from companion_v2.identity_policy.personas import ConversationRoute, PersonaBinding, SelectorKind
from companion_v2.proactive.reminder_events import FOLLOWUP_TABLE
from companion_v2.proactive.service import is_cooldown_exempt_origin
from companion_v2.sources.models import SourceRecord
from companion_v2.storage.runtime import table_exists
from tests.contact_schedule_support import ContactScheduleFixture
from tests.test_agenda_background import AgendaBackgroundFixture
from tests.test_management_access import INSTALLATION, ROLE, SCOPE
from tests.test_role_tool_loop import answered


class _SimpleNativeInput:
    def __init__(self, at, text="你好", instruction="原角色人格提示"):
        self.at = at
        self.received_at = at
        self.text = text
        self.instruction = instruction
        self.event_id = "native-event-" + str(int(at.timestamp()))


class _CaptureLogs(logging.Handler):
    def __init__(self):
        super().__init__(level=logging.WARNING)
        self.messages: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.messages.append(self.format(record))


class _RouterStub:
    def __init__(self, ready_sequence):
        self._seq = list(ready_sequence)
        self.ready_calls = 0

    def ready(self, request, *, delivery_id):
        self.ready_calls += 1
        if self._seq:
            return self._seq.pop(0)
        return False

    async def send(self, envelope, request, sender):
        return await sender.send(envelope)

    def normalize_receipt(self, receipt):
        return receipt

    def actual_context(self, delivery_id):
        return None


class ReminderDispatchReliabilityTests(AgendaBackgroundFixture, unittest.IsolatedAsyncioTestCase):
    def _refresh_same_role(self, scope=SCOPE, *, role=ROLE, count=2):
        route = self.personas.route(scope)
        selector = next(s for s, _ in route.selectors() if s.kind is SelectorKind.SESSION)
        binding_id = self.personas.window_binding_id(scope)
        for idx in range(count):
            existing = self.personas.binding(binding_id)
            expected = existing.revision if existing else 0
            now = self.clock.now()
            binding = PersonaBinding(
                binding_id,
                selector,
                role,
                0,
                now,
                f"session-refresh-{idx}",
                "trusted-control-plane",
                revision=expected + 1,
            )
            self.personas.set_binding(binding, expected_revision=expected, observed_at=now)

    async def test_continuous_same_role_binding_increment_delivers_through_both_doors(self):
        host = await self.start()
        app = host.application
        due = self.clock.now() + timedelta(seconds=60)
        occurrence, _ = self.reminder(app, "same-role-rem", schedule=Schedule(due, "Asia/Shanghai"))
        before_rev = self.identity.resolve_role(SCOPE, observed_at=self.clock.now()).unwrap().revision

        # Two consecutive same-role binding refreshes bump revision by +2 without changing role.
        self._refresh_same_role(SCOPE, role=ROLE, count=2)
        after_binding = self.identity.resolve_role(SCOPE, observed_at=self.clock.now()).unwrap()
        self.assertEqual(after_binding.role, ROLE)
        self.assertEqual(after_binding.revision, before_rev + 2)
        self.assertTrue(
            self.identity.is_continuous_same_role(
                SCOPE, ROLE, since_revision=before_rev, observed_at=self.clock.now(),
            )
        )

        # Advance to due time: passes both Door 1 (AgendaService) and Door 2 (TaskSupervisor).
        self.advance(app, 60)
        delivery = await self.delivered(app, occurrence)
        self.assertEqual(delivery["state"], "delivered")
        self.assertEqual(len(self.sent), 1)
        self.assertEqual(self.sent[0].context.role_binding.revision, after_binding.revision)

        # Historical text read also succeeds with the refreshed revision.
        request = DeliveryRequest.restore(delivery["request_json"])
        historical = app.agenda_background.history_text(request, self.clock.now()).unwrap()
        self.assertEqual(historical.text, "喝点水，休息一下。")

    async def test_role_switch_revoke_and_aba_strictly_blocked_and_isolated(self):
        host = await self.start()
        app = host.application
        other_role = SubjectRef(INSTALLATION, SubjectKind.BOT, "role-b")

        # 1. Active switch A -> B blocks reminder and never leaks notices to role-b.
        occ_switch, _ = self.reminder(
            app, "rem-switch", schedule=Schedule(self.clock.now() + timedelta(seconds=30), "Asia/Shanghai"),
        )
        rev1 = self.identity.resolve_role(SCOPE, observed_at=self.clock.now()).unwrap().revision
        rev2 = self.identity.bind_role(scope=SCOPE, role=other_role, expected_revision=rev1, observed_at=self.clock.now()).revision
        self.assertFalse(
            self.identity.is_continuous_same_role(SCOPE, ROLE, since_revision=rev1, observed_at=self.clock.now())
        )
        self.advance(app, 30)
        app.agenda_background.advance().unwrap()
        self.assertEqual(self.dispatch(occ_switch)["state"], "blocked")
        self.assertEqual(self.dispatch(occ_switch)["reason"], "role_binding_changed")
        self.assertEqual(self.sent, [])
        # Role B cannot see Role A's dispatch notices.
        self.assertEqual(
            list_pending_notices(
                self.runtime, scope_key=SCOPE.key, role_id=other_role.subject_id,
                owner_id=self.important.subject.subject_id, now=self.clock.now(),
            ),
            (),
        )
        # Role A's notice IS recorded strictly under Role A.
        role_a_notices = list_pending_notices(
            self.runtime, scope_key=SCOPE.key, role_id=ROLE.subject_id,
            owner_id=self.important.subject.subject_id, now=self.clock.now(),
        )
        self.assertEqual(len(role_a_notices), 1)
        self.assertEqual(role_a_notices[0]["occurrence_id"], occ_switch)

        # 2. ABA: A -> B -> A must STILL strictly fail is_continuous_same_role and block!
        self.identity.bind_role(scope=SCOPE, role=ROLE, expected_revision=rev2, observed_at=self.clock.now())
        self.assertFalse(
            self.identity.is_continuous_same_role(SCOPE, ROLE, since_revision=rev1, observed_at=self.clock.now())
        )
        occ_aba, _ = self.reminder(
            app, "rem-aba", schedule=Schedule(self.clock.now() + timedelta(seconds=30), "Asia/Shanghai"),
        )
        rev3 = self.identity.resolve_role(SCOPE, observed_at=self.clock.now()).unwrap().revision
        rev4 = self.identity.bind_role(scope=SCOPE, role=other_role, expected_revision=rev3, observed_at=self.clock.now()).revision
        self.identity.bind_role(scope=SCOPE, role=ROLE, expected_revision=rev4, observed_at=self.clock.now())
        self.advance(app, 30)
        app.agenda_background.advance().unwrap()
        self.assertEqual(self.dispatch(occ_aba)["state"], "blocked")
        self.assertEqual(self.dispatch(occ_aba)["reason"], "role_binding_changed")
        self.assertEqual(self.sent, [])

        # 3. Revoke then rebind same role A (without fallback base binding) must ALSO fail continuity!
        self.personas.revoke_binding("base", expected_revision=1, observed_at=self.clock.now())
        occ_rev, _ = self.reminder(
            app, "rem-revoke", schedule=Schedule(self.clock.now() + timedelta(seconds=30), "Asia/Shanghai"),
        )
        rev5 = self.identity.resolve_role(SCOPE, observed_at=self.clock.now()).unwrap().revision
        binding_id = self.personas.window_binding_id(SCOPE)
        cur = self.personas.binding(binding_id)
        revoked = self.personas.revoke_binding(binding_id, expected_revision=cur.revision, observed_at=self.clock.now())
        route = self.personas.route(SCOPE)
        selector = next(s for s, _ in route.selectors() if s.kind is SelectorKind.SESSION)
        self.personas.set_binding(
            PersonaBinding(
                binding_id, selector, ROLE, 0, self.clock.now(), "rebind", "trusted-control-plane",
                revision=revoked.revision + 1,
            ),
            expected_revision=revoked.revision,
            observed_at=self.clock.now(),
        )
        self.assertFalse(
            self.identity.is_continuous_same_role(SCOPE, ROLE, since_revision=rev5, observed_at=self.clock.now())
        )
        self.advance(app, 30)
        app.agenda_background.advance().unwrap()
        self.assertEqual(self.dispatch(occ_rev)["state"], "blocked")
        self.assertEqual(self.dispatch(occ_rev)["reason"], "role_binding_changed")

    async def test_transient_failure_exponential_backoff_recovers_and_exhausts_bounded(self):
        host = self.host()
        app = host.application
        await self.start(host)

        # Part A: 2 transient failures -> exponential backoff (15s, 45s) -> recovers on 3rd attempt.
        occ_ok, _ = self.reminder(app, "transient-ok")
        failures_left = [2]
        real_queue = app.outbound.queue

        def flaky_queue(request):
            if request.logical_key == occ_ok and failures_left[0] > 0:
                failures_left[0] -= 1
                return Outcome.failed("platform_circuit_open", "temporary circuit open")
            return real_queue(request)

        with patch.object(app.outbound, "queue", flaky_queue):
            app.agenda_background.advance().unwrap()
            self.assertIsNone(self.dispatch(occ_ok))
            attempt1 = self.runtime.read_one(f"SELECT * FROM {ATTEMPTS_TABLE} WHERE occurrence_id = ?", (occ_ok,))
            self.assertEqual(attempt1["attempt_count"], 1)
            self.assertEqual(attempt1["last_error_code"], "platform_circuit_open")
            wake1 = app.background.next_wake()
            self.assertEqual(wake1, datetime.fromisoformat(attempt1["next_retry_at"]))
            self.assertEqual(wake1, self.clock.now() + timedelta(seconds=15))

            # Before +15s: skipped cleanly without incrementing attempt_count.
            self.clock.advance(timedelta(seconds=10))
            app.agenda_background.advance().unwrap()
            attempt_mid = self.runtime.read_one(f"SELECT * FROM {ATTEMPTS_TABLE} WHERE occurrence_id = ?", (occ_ok,))
            self.assertEqual(attempt_mid["attempt_count"], 1)

            # At +15s: 2nd failure schedules +45s backoff.
            self.clock.advance(timedelta(seconds=5))
            app.agenda_background.advance().unwrap()
            attempt2 = self.runtime.read_one(f"SELECT * FROM {ATTEMPTS_TABLE} WHERE occurrence_id = ?", (occ_ok,))
            self.assertEqual(attempt2["attempt_count"], 2)
            self.assertEqual(datetime.fromisoformat(attempt2["next_retry_at"]), self.clock.now() + timedelta(seconds=45))

            # At +45s: recovered -> queues, delivers, and clears attempt row!
            self.advance(app, 45)
            await self.delivered(app, occ_ok)
            self.assertIsNone(self.runtime.read_one(f"SELECT * FROM {ATTEMPTS_TABLE} WHERE occurrence_id = ?", (occ_ok,)))

        # Part B: Persistent transient error exhausts at 4th failure -> blocked + WARNING log (no PII) + notice.
        log_cap = _CaptureLogs()
        agenda_logger = logging.getLogger("companion_v2.agenda.background")
        agenda_logger.addHandler(log_cap)
        self.addCleanup(agenda_logger.removeHandler, log_cap)

        occ_fail, _ = self.reminder(app, "transient-exhaust")

        def always_full(request):
            if request.logical_key == occ_fail:
                return Outcome.failed("task_queue_full", "queue saturated")
            return real_queue(request)

        with patch.object(app.outbound, "queue", always_full):
            for step in (0, 15, 45, 120):
                if step:
                    self.clock.advance(timedelta(seconds=step))
                app.agenda_background.advance().unwrap()

        blocked = self.dispatch(occ_fail)
        self.assertEqual(blocked["state"], "blocked")
        self.assertEqual(blocked["reason"], "task_queue_full")
        self.assertIsNone(self.runtime.read_one(f"SELECT * FROM {ATTEMPTS_TABLE} WHERE occurrence_id = ?", (occ_fail,)))
        notices = list_pending_notices(
            self.runtime, scope_key=SCOPE.key, role_id=ROLE.subject_id,
            owner_id=self.important.subject.subject_id, now=self.clock.now(),
        )
        self.assertTrue(any(n["occurrence_id"] == occ_fail and n["kind"] == "blocked" for n in notices))
        self.assertTrue(any("blocked" in msg and "task_queue_full" in msg for msg in log_cap.messages))
        self.assertFalse(any("喝点水" in msg for msg in log_cap.messages))

    async def test_recurring_reminder_never_breaks_chain_on_blocked_or_skipped(self):
        host = self.host()
        app = host.application
        await self.start(host)

        # H-1a: Daily recurring reminder whose seq=0 exhausts retries -> seq=1 MUST still be scheduled!
        schedule = Schedule(self.clock.now(), "Asia/Shanghai", Frequency.DAILY)
        occ0, _ = self.reminder(app, "daily-retry-exhaust", schedule=schedule)
        real_queue = app.outbound.queue

        def fail_occ0(request):
            if request.logical_key == occ0:
                return Outcome.failed("delivery_temporarily_unavailable", "down")
            return real_queue(request)

        with patch.object(app.outbound, "queue", fail_occ0):
            for step in (0, 15, 45, 120):
                if step:
                    self.clock.advance(timedelta(seconds=step))
                app.agenda_background.advance().unwrap()

        dispatch0 = self.dispatch(occ0)
        self.assertEqual(dispatch0["state"], "blocked")
        self.assertEqual(dispatch0["next_sequence"], 1)
        occ1_row = self.runtime.read_one(
            "SELECT * FROM agenda_occurrences WHERE reminder_id = ? AND sequence = 1",
            ("daily-retry-exhaust",),
        )
        self.assertIsNotNone(occ1_row)
        self.assertEqual(occ1_row["state"], "scheduled")

        # Next day: seq=1 fires and delivers cleanly!
        remaining = datetime.fromisoformat(occ1_row["due_at"]) - self.clock.now()
        self.advance(app, remaining.total_seconds())
        await self.delivered(app, occ1_row["occurrence_id"])
        self.assertEqual(len(self.sent), 1)

        # H-1b: Daily recurring reminder blocked by authorization_revoked must NOT continue chain.
        std_scope = replace(SCOPE, native_scope_id="std-rec", conversation_id="std-rec", session_id="std-rec")
        self.personas.register_route(ConversationRoute(std_scope, user=self.standard.subject), observed_at=self.clock.now())
        self.grant(self.standard, std_scope, "reminder.create")
        deliver_grant = self.grant(self.standard, std_scope, "reminder.deliver")
        occ_rev, _ = self.reminder(
            app, "daily-revoked", scope=std_scope, actor=self.standard,
            schedule=Schedule(self.clock.now(), "Asia/Shanghai", Frequency.DAILY),
        )
        self.identity.revoke_grant(deliver_grant.grant_id, revoked_at=self.clock.now(), expected_revision=self.identity.revision)
        app.agenda_background.advance().unwrap()
        self.assertEqual(self.dispatch(occ_rev)["state"], "blocked")
        self.assertIsNone(self.dispatch(occ_rev)["next_sequence"])
        self.assertIsNone(
            self.runtime.read_one(
                "SELECT * FROM agenda_occurrences WHERE reminder_id = ? AND sequence = 1",
                ("daily-revoked",),
            )
        )

    async def test_three_tier_lateness_and_night_quiet_guard(self):
        # Use explicit Asia/Shanghai daytime anchor (14:00 local = 06:00 UTC).
        daytime_utc = datetime(2026, 9, 23, 6, 0, 0, tzinfo=timezone.utc)
        self.clock.set(daytime_utc)
        host = self.host()
        app = host.application
        connected = False
        app.agenda_background.bind_connection_gate(lambda _: connected)
        await self.start(host)

        # Tier 2 daytime late catchup: offline 20 minutes -> comes back at 14:20 -> delivers late static catchup!
        occ_late, _ = self.reminder(app, "day-late", schedule=Schedule(daytime_utc, "Asia/Shanghai"))
        self.clock.advance(timedelta(minutes=20))
        app.agenda_background.advance().unwrap()
        self.assertIsNone(self.dispatch(occ_late))  # still offline, kept pending within 2h catchup window
        connected = True
        app.notify()
        row = await self.delivered(app, occ_late)
        self.assertEqual(len(self.sent), 1)
        self.assertIn("原定 14:00 的提醒（耽搁了约 20 分钟）：喝点水，休息一下。", self.sent[0].text)
        hist = app.agenda_background.history_text(DeliveryRequest.restore(row["request_json"]), self.clock.now()).unwrap()
        self.assertEqual(hist.text, self.sent[0].text)

        # Tier 2 Night Quiet Guard: daytime 22:30 Asia/Shanghai (14:30 UTC) recovers at 00:10 (+100 min) -> blocked quietly!
        evening_utc = datetime(2026, 9, 23, 14, 30, 0, tzinfo=timezone.utc)
        self.clock.set(evening_utc)
        connected = False
        occ_quiet, _ = self.reminder(
            app, "evening-to-midnight", schedule=Schedule(evening_utc, "Asia/Shanghai", Frequency.DAILY),
        )
        self.clock.advance(timedelta(minutes=100))  # 00:10 Asia/Shanghai (inside 23:00-07:00 quiet hours)
        connected = True
        app.agenda_background.advance().unwrap()
        quiet_dispatch = self.dispatch(occ_quiet)
        self.assertEqual(quiet_dispatch["state"], "skipped")
        self.assertEqual(quiet_dispatch["reason"], "missed_quiet_hours")
        self.assertEqual(quiet_dispatch["next_sequence"], 1)  # daily chain preserved!
        self.assertEqual(len(self.sent), 1)  # did NOT wake user at midnight!
        notices = list_pending_notices(
            self.runtime, scope_key=SCOPE.key, role_id=ROLE.subject_id,
            owner_id=self.important.subject.subject_id, now=self.clock.now(),
        )
        self.assertTrue(any(n["occurrence_id"] == occ_quiet and n["kind"] == "missed_quiet_hours" for n in notices))

        # Tier 2 Explicit nighttime reminder (02:00 Asia/Shanghai = 18:00 UTC) recovering at 02:15 -> ALLOWED!
        night_alarm_utc = datetime(2026, 9, 23, 18, 0, 0, tzinfo=timezone.utc)
        self.clock.set(night_alarm_utc)
        connected = False
        occ_night_ok, _ = self.reminder(app, "night-match", schedule=Schedule(night_alarm_utc, "Asia/Shanghai"))
        self.clock.advance(timedelta(minutes=15))  # 02:15 Asia/Shanghai
        connected = True
        app.notify()
        await self.delivered(app, occ_night_ok)
        self.assertEqual(len(self.sent), 2)
        self.assertIn("原定 02:00 的提醒（耽搁了约 15 分钟）", self.sent[1].text)

        # Tier 3 strict mode (late_catchup_seconds=0): expires at 301s.
        await app.close()
        self.clock.set(daytime_utc + timedelta(days=2))
        strict_host = self.host(
            runtime=self.open_runtime(),
            agenda_policy=AgendaDispatchPolicy(lateness_seconds=300, late_catchup_seconds=0),
        )
        strict_app = (await self.start(strict_host, task_generation=1, model_generation=1)).application
        strict_app.agenda_background.bind_connection_gate(lambda _: False)
        occ_strict, _ = self.reminder(strict_app, "strict-300s", schedule=Schedule(self.clock.now(), "Asia/Shanghai"))
        self.clock.advance(timedelta(seconds=301))
        strict_app.agenda_background.advance().unwrap()
        self.assertEqual(self.dispatch(occ_strict)["state"], "skipped")
        self.assertEqual(self.dispatch(occ_strict)["reason"], "missed_deadline")

    async def test_static_delivery_retries_up_to_three_times_and_records_terminal_failure(self):
        # H-2: agenda.reminder delivery registration has max_attempts=3 and recovers after 1st ready()=False!
        host = self.host()
        app = host.application
        reg = next(r for r in app.outbound.registrations if r.definition.kind == "delivery." + AGENDA_OWNER)
        self.assertEqual(reg.definition.max_attempts, 3)

        router = _RouterStub([False, True])
        app.outbound.private_account_router = router
        await self.start(host)
        occ_retry, _ = self.reminder(app, "static-retry-ok")
        app.agenda_background.advance().unwrap()
        row = self.delivery(occ_retry)
        # Wait until attempt 1 has finished and been recorded as retry_scheduled.
        await self.until(
            lambda: self.runtime.read_one(
                "SELECT state FROM execution_tasks WHERE task_id = ?", (row["task_id"],),
            )["state"] == "retry_scheduled"
        )
        self.advance(app, 5)
        delivered = await self.delivered(app, occ_retry)
        self.assertEqual(delivered["state"], "delivered")
        task = app.tasks.read(DeliveryRequest.restore(row["request_json"]).context, row["task_id"]).unwrap()
        self.assertEqual(task.attempt_no, 2)
        self.assertEqual(len(self.sent), 1)

        # H-3a: Receipt not_sent -> on_delivery_terminal_failure updates dispatch reason + writes notice + WARNING log.
        log_cap = _CaptureLogs()
        agenda_logger = logging.getLogger("companion_v2.agenda.background")
        agenda_logger.addHandler(log_cap)
        self.addCleanup(agenda_logger.removeHandler, log_cap)

        app.outbound.private_account_router = None

        async def fail_send(envelope):
            return self.receipt(envelope, "not_sent")

        self.send_behavior = fail_send

        occ_ns, target = self.reminder(app, "static-not-sent")
        app.notify()
        await self.until(lambda: self.delivery(occ_ns) is not None and self.delivery(occ_ns)["state"] == "failed")
        self.assertEqual(self.dispatch(occ_ns)["reason"], "not_sent")
        obs = app.agenda_background.observe(self.important, target=target, occurrence_id=occ_ns, observed_at=self.clock.now()).unwrap()
        self.assertEqual(obs["delivery"], "failed")
        self.assertEqual(obs["reason"], "not_sent")
        notices = list_pending_notices(
            self.runtime, scope_key=SCOPE.key, role_id=ROLE.subject_id,
            owner_id=self.important.subject.subject_id, now=self.clock.now(),
        )
        self.assertTrue(any(n["occurrence_id"] == occ_ns and n["kind"] == "delivery_failed" for n in notices))
        self.assertTrue(any("delivery failed" in msg and "not_sent" in msg for msg in log_cap.messages))
        self.assertFalse(any("喝点水" in msg for msg in log_cap.messages))

        # H-3b: All 3 router attempts fail -> dead_letter -> settle() triggers on_terminal_failure -> notice written!
        app.outbound.private_account_router = _RouterStub([False, False, False])
        occ_dl, _ = self.reminder(app, "static-dead-letter")
        app.agenda_background.advance().unwrap()
        dl_row = self.delivery(occ_dl)
        for attempt_idx in (1, 2):
            await self.until(
                lambda a=attempt_idx: self.runtime.read_one(
                    "SELECT state, attempt_no FROM execution_tasks WHERE task_id = ?", (dl_row["task_id"],),
                )["state"] == "retry_scheduled"
                and self.runtime.read_one(
                    "SELECT attempt_no FROM execution_tasks WHERE task_id = ?", (dl_row["task_id"],),
                )["attempt_no"] == a
            )
            self.advance(app, 5)
        await self.until(lambda: self.delivery(occ_dl)["state"] == "cancelled")
        notices_dl = list_pending_notices(
            self.runtime, scope_key=SCOPE.key, role_id=ROLE.subject_id,
            owner_id=self.important.subject.subject_id, now=self.clock.now(),
        )
        self.assertTrue(any(n["occurrence_id"] == occ_dl and n["kind"] == "delivery_failed" for n in notices_dl))

    async def test_reminder_list_read_visibility_and_oneshot_notice_with_zero_kv_cache_drift(self):
        host = await self.start()
        app = host.application
        app.agenda_background.bind_connection_gate(lambda _: False)
        occ_missed, target = self.reminder(
            app, "vis-missed", schedule=Schedule(self.clock.now(), "Asia/Shanghai", Frequency.DAILY),
        )
        self.clock.advance(timedelta(seconds=app.agenda_background.policy.effective_window_seconds + 10))
        app.agenda_background.advance().unwrap()
        self.assertEqual(self.dispatch(occ_missed)["state"], "skipped")

        # 1. AgendaRoleSession reminder.list & reminder.read carry accurate last_dispatch + next_due_at.
        now = self.clock.now()
        binding = self.identity.resolve_role(SCOPE, observed_at=now).unwrap()
        ctx = TaskContext(self.important, binding, AudienceRef(SCOPE, (self.important.subject,)))
        self.grant(self.important, SCOPE, "conversation.read")
        ref = SourceRef("src-vis-1", "conversation", SCOPE, VersionRef("src-vis-1", 1), now)
        rec = SourceRecord(reference=ref, audience=ctx.audience, content_hash="vis-hash", payload="查一下提醒")
        app.messages.sources.publish(rec, observed_at=now).unwrap()
        inbound = InboundConversationEvent("ev-vis-1", self.important.principal, SCOPE, ref, "conversation.read", "ev-hash", now)
        sealed = ForegroundContextAssembler().seal(primary=rec)
        req = EvidencePromptCompiler().compile(
            event=inbound, role_instruction="角色人格", role_binding=binding, context=sealed,
        )
        role_session = AgendaRoleSession(
            self.runtime, request=req, target=target, audience=ctx.audience,
            now=self.clock.now, sources=app.messages.sources,
        )
        list_res = role_session.execute(call_id="list-1", action="reminder.list", arguments={}).unwrap()
        self.assertEqual(list_res.state, "succeeded")
        listed = json.loads(list_res.payload_json)
        self.assertEqual(len(listed), 1)
        ld = listed[0]["last_dispatch"]
        self.assertEqual(ld["state"], "skipped")
        self.assertEqual(ld["reason"], "missed_deadline")
        self.assertTrue(ld["reason_label"])
        self.assertIsNotNone(ld.get("next_due_at"))
        self.assertTrue(role_session.validate_result(list_res, arguments={}).is_success)

        # 2. CoreReplyToolSession._read also returns enriched last_dispatch.
        core_session = CoreReplyToolSession(
            None,
            {"prepared": {"context": ctx, "event_id": "turn-vis"}, "authorize": lambda: None},
            app,
        )
        core_read = core_session._read("agenda", "reminder.read", {"reminder_id": "vis-missed"})
        self.assertEqual(core_read["payload"]["last_dispatch"]["state"], "skipped")
        self.assertEqual(core_read["payload"]["last_dispatch"]["reason"], "missed_deadline")
        core_list = core_session._read("agenda", "reminder.list", {})
        self.assertEqual(core_list["payload"][0]["last_dispatch"]["state"], "skipped")

        # 3. CoreReplyPrompt dynamic tail consumes notice ONCE with 0 static prefix / KV-Cache drift!
        saved_notices = self.runtime.read_all(f"SELECT * FROM {NOTICES_TABLE}", ())
        self.assertEqual(len(saved_notices), 1)
        with self.runtime.transaction() as conn:
            conn.execute(
                f"UPDATE {NOTICES_TABLE} SET surfaced_at = ? WHERE occurrence_id = ?",
                (self.clock.now().isoformat(), occ_missed),
            )

        native0 = _SimpleNativeInput(self.clock.now(), text="早安")
        prompt0 = build_core_reply_prompt(app, ctx, native0, at=self.clock.now())
        sig0 = _signature("test-model", [{"role": "system", "content": prompt0.stable_instruction}], None)
        self.assertNotIn("reminder_dispatch_notices", prompt0.sections)

        # Re-open notice as unsurfaced -> Turn 1 injects into dynamic tail (context_blocks), NOT stable_instruction!
        with self.runtime.transaction() as conn:
            conn.execute(f"UPDATE {NOTICES_TABLE} SET surfaced_at = NULL WHERE occurrence_id = ?", (occ_missed,))

        native1 = _SimpleNativeInput(self.clock.now() + timedelta(seconds=5), text="刚刚有提醒吗")
        prompt1 = build_core_reply_prompt(app, ctx, native1, at=native1.at)
        sig1 = _signature("test-model", [{"role": "system", "content": prompt1.stable_instruction}], None)
        self.assertEqual(prompt1.stable_instruction, prompt0.stable_instruction)
        self.assertEqual(sig1["system_hash"], sig0["system_hash"])
        self.assertIn("reminder_dispatch_notices", prompt1.sections)
        rendered_blocks = json.dumps(prompt1.context_blocks, ensure_ascii=False)
        self.assertIn("vis-missed", rendered_blocks)
        self.assertIn("喝点水", rendered_blocks)

        # Turn 2: already marked surfaced_at -> NOT injected again, static prefix still byte-identical!
        native2 = _SimpleNativeInput(self.clock.now() + timedelta(seconds=10), text="好的")
        prompt2 = build_core_reply_prompt(app, ctx, native2, at=native2.at)
        sig2 = _signature("test-model", [{"role": "system", "content": prompt2.stable_instruction}], None)
        self.assertEqual(prompt2.stable_instruction, prompt0.stable_instruction)
        self.assertEqual(sig2["system_hash"], sig0["system_hash"])
        self.assertNotIn("reminder_dispatch_notices", prompt2.sections)

    async def test_idempotent_recovery_schema_preserves_frozen_migration_fingerprints(self):
        before = self.runtime.read_all("SELECT migration_id, fingerprint FROM schema_migrations ORDER BY migration_id", ())
        ensure_agenda_recovery_schema(self.runtime)
        ensure_agenda_recovery_schema(self.runtime)
        self.assertTrue(table_exists(self.runtime, ATTEMPTS_TABLE))
        self.assertTrue(table_exists(self.runtime, NOTICES_TABLE))
        after = self.runtime.read_all("SELECT migration_id, fingerprint FROM schema_migrations ORDER BY migration_id", ())
        self.assertEqual(before, after)

    async def test_legacy_exact_role_binding_continuity_and_v2_messages_oneshot_notice(self):
        # 1. Legacy exact role_bindings without a registered route stays strictly exact-revision only.
        legacy_scope = replace(SCOPE, native_scope_id="legacy-only", conversation_id="legacy-only", session_id="legacy-only")
        self.identity.bind_role(scope=legacy_scope, role=ROLE, expected_revision=0, observed_at=self.clock.now())
        self.assertTrue(
            self.identity.is_continuous_same_role(legacy_scope, ROLE, since_revision=1, observed_at=self.clock.now())
        )
        self.identity.bind_role(scope=legacy_scope, role=ROLE, expected_revision=1, observed_at=self.clock.now())
        self.assertFalse(
            self.identity.is_continuous_same_role(legacy_scope, ROLE, since_revision=1, observed_at=self.clock.now())
        )

        # 2. Standalone V2 ConversationMessages surfaces pending notice once in dynamic materials without mutating instruction.
        host = await self.start()
        app = host.application
        app.agenda_background.bind_connection_gate(lambda _: False)
        occ, _ = self.reminder(app, "msg-notice-rem", schedule=Schedule(self.clock.now(), "Asia/Shanghai"))
        self.clock.advance(timedelta(seconds=app.agenda_background.policy.effective_window_seconds + 10))
        app.agenda_background.advance().unwrap()
        self.assertEqual(self.dispatch(occ)["state"], "skipped")

        # Turn 1: notice appears in dynamic materials and is marked surfaced.
        batch1 = host.receive(self.event("ev-msg-1", text="在吗")).unwrap()
        self.advance(app, 2)
        await self.done(app, batch1)
        req1 = self.called[-1].original
        notice_mats_1 = [
            m for m in req1.context.materials
            if m.owner == "agenda.reminder" and m.purpose == "reminder_dispatch_notice"
        ]
        self.assertEqual(len(notice_mats_1), 1)
        self.assertIn("msg-notice-rem", notice_mats_1[0].payload)

        # Turn 2: already consumed -> zero notice materials and identical static instruction!
        batch2 = host.receive(self.event("ev-msg-2", text="好的")).unwrap()
        self.advance(app, 2)
        await self.done(app, batch2)
        req2 = self.called[-1].original
        notice_mats_2 = [
            m for m in req2.context.materials
            if m.owner == "agenda.reminder" and m.purpose == "reminder_dispatch_notice"
        ]
        self.assertEqual(notice_mats_2, [])
        self.assertEqual(req1.instruction, req2.instruction)


class ReminderVoiceReliabilityTests(ContactScheduleFixture, unittest.IsolatedAsyncioTestCase):
    async def setup_voice_env(self, **contact_settings):
        # Use daytime anchor (14:00 Asia/Shanghai = 06:00 UTC) so late catchup runs in daytime.
        self.clock.set(datetime(2026, 9, 23, 6, 0, 0, tzinfo=timezone.utc))
        host, batch = await self.scheduled(automatic=False)
        app = host.application
        origin = self.context(app, batch)
        base = {
            "enabled": False,
            "automatic_enabled": False,
            "reminder_persona_voice_enabled": True,
            "reminder_followup_enabled": False,
        }
        base.update(contact_settings)
        self.settings(app, base).unwrap()
        return host, app, origin

    def create_voice_reminder(self, app, *, reminder_id="v-rem", message="记得吃维生素", due=None):
        binding = self.identity.resolve_role(SCOPE, observed_at=self.clock.now()).unwrap()
        target = AgendaTarget(SCOPE, binding.role, self.important.subject)
        schedule = Schedule(due or self.clock.now(), "Asia/Shanghai")
        app.agenda.create_reminder(
            self.important, target=target, reminder_id=reminder_id, message=message, schedule=schedule,
            operation=self.operation(SCOPE, owner="agenda"), expected_role_revision=binding.revision,
            observed_at=self.clock.now(),
        ).unwrap()
        occ = self.runtime.read_one(
            "SELECT occurrence_id FROM agenda_occurrences WHERE reminder_id = ? AND state != 'cancelled'",
            (reminder_id,),
        )["occurrence_id"]
        return occ, target

    async def test_h4_cooldown_exemption_and_tier2_late_voice_material(self):
        self.assertTrue(is_cooldown_exempt_origin({"reminder_voice_event": {"kind": "reminder_due"}}))
        self.assertTrue(is_cooldown_exempt_origin({"official_alert_event": {}}))
        self.assertTrue(is_cooldown_exempt_origin({"burst_event": {}}))
        self.assertFalse(is_cooldown_exempt_origin({"greeting_event": {}}))

        _, app, origin = await self.setup_voice_env(enabled=True, automatic_enabled=True)

        async def ok_voice(_envelope):
            return answered(json.dumps({"decision": "send", "text": "到点啦，记得去拿快递哦。"}, ensure_ascii=False))

        self.model_behavior = ok_voice
        self.assertIsNone(
            app.proactive.skip_cooldown_state(
                origin, purpose="reminder",
                automatic_origin={"reminder_voice_event": {"kind": "reminder_due"}},
                at=self.clock.now(),
            )
        )
        ordinary_task = (await self.contact(app)).unwrap().task
        await self.delivery_state(app, ordinary_task.task_id, "delivered")

        # 30s after an ordinary proactive message, a due persona reminder is NOT blocked by cooldown!
        self.advance(app, 30)
        occ_h4, _ = self.create_voice_reminder(app, reminder_id="h4-rem", message="去拿快递")
        app.agenda_background.advance().unwrap()
        app.contact_schedule.advance()
        await self.until(lambda: len(self.contacts(app)) >= 2)
        await self.delivery_state(app, self.contacts(app)[-1]["task_id"], "delivered")
        await self.until(lambda: not app.contact_schedule.active_handles)
        self.assertEqual(
            self.runtime.read_one("SELECT reason FROM agenda_dispatches WHERE occurrence_id = ?", (occ_h4,))["reason"],
            "persona_voiced",
        )

        # Tier 2 Persona Voice Late Catchup: 20 minutes late -> material includes delivery_mode & late_minutes.
        late_due = self.clock.now() - timedelta(minutes=20)
        occ_late, _ = self.create_voice_reminder(app, reminder_id="voice-late", message="下午茶时间", due=late_due)
        app.agenda_background.advance().unwrap()
        followup_late = self.runtime.read_one(f"SELECT * FROM {FOLLOWUP_TABLE} WHERE occurrence_id = ?", (occ_late,))
        self.assertEqual(followup_late["state"], "pending_initial")
        reminder_late = app.agenda.repository.reminder("voice-late")
        material = app.reminder_events._material(
            followup_late, reminder_late, kind="reminder_due", at=self.clock.now(),
            lateness_seconds=app.agenda_background.policy.lateness_seconds,
        )
        self.assertEqual(material["delivery_mode"], "late_catchup")
        self.assertEqual(material["late_minutes"], 20)
        self.assertIn("scheduled_local_time", material)

    async def test_h5_plan_row_auth_block_records_blocked_dispatch_not_cancelled_by_user(self):
        _, app, _ = await self.setup_voice_env()
        occ_h5, target_h5 = self.create_voice_reminder(app, reminder_id="h5-voice-rem", message="复查资料")
        app.agenda_background.advance().unwrap()
        row_h5 = self.runtime.read_one(f"SELECT * FROM {FOLLOWUP_TABLE} WHERE occurrence_id = ?", (occ_h5,))
        self.assertEqual(row_h5["state"], "pending_initial")

        real_auth = app.tasks.authorize_context
        with patch.object(
            app.tasks, "authorize_context",
            lambda ctx, *, action, observed_at: (
                Outcome.failed("authorization_revoked", "revoked")
                if action == "reminder.deliver"
                else real_auth(ctx, action=action, observed_at=observed_at)
            ),
        ):
            planned = app.reminder_events.plan_row(row_h5, self.clock.now(), schedule=app.contact_schedule)

        self.assertIsNone(planned)
        updated_h5 = self.runtime.read_one(f"SELECT * FROM {FOLLOWUP_TABLE} WHERE occurrence_id = ?", (occ_h5,))
        self.assertEqual(updated_h5["state"], "expired")
        dispatch_h5 = self.runtime.read_one("SELECT * FROM agenda_dispatches WHERE occurrence_id = ?", (occ_h5,))
        self.assertIsNotNone(dispatch_h5)
        self.assertEqual(dispatch_h5["state"], "blocked")
        self.assertEqual(dispatch_h5["reason"], "authorization_revoked")
        obs_h5 = app.agenda_background.observe(
            self.important, target=target_h5, occurrence_id=occ_h5, observed_at=self.clock.now(),
        ).unwrap()
        self.assertEqual(obs_h5["scheduling"], "blocked")

    async def test_h6_model_429_retry_and_delivery_failure_static_fallback(self):
        _, app, _ = await self.setup_voice_env()

        async def ok_voice(_envelope):
            return answered(json.dumps({"decision": "send", "text": "记得带伞哦。"}, ensure_ascii=False))

        self.model_behavior = ok_voice

        # H-6a: 1st model_rate_limited schedules +10s retry; 2nd failure (even at +10min inside 2h window) falls back to static!
        occ_h6a, _ = self.create_voice_reminder(app, reminder_id="h6a-rem", message="记得关火")
        app.agenda_background.advance().unwrap()
        row_h6a = self.runtime.read_one(f"SELECT * FROM {FOLLOWUP_TABLE} WHERE occurrence_id = ?", (occ_h6a,))
        marker_h6a = {
            "kind": "reminder_due",
            "occurrence_id": occ_h6a,
            "occurrence_revision": row_h6a["occurrence_revision"],
            "reminder_id": "h6a-rem",
            "reminder_revision": row_h6a["reminder_revision"],
            "followup_index": 0,
            "max_followups": 0,
        }
        app.reminder_events.handle_attempt_finished(
            marker_h6a, Outcome.failed("model_rate_limited", "429"), at=self.clock.now(),
        )
        row_after_1 = self.runtime.read_one(f"SELECT * FROM {FOLLOWUP_TABLE} WHERE occurrence_id = ?", (occ_h6a,))
        self.assertEqual(row_after_1["state"], "pending_initial")
        self.assertEqual(row_after_1["retry_count"], 1)
        self.assertEqual(
            datetime.fromisoformat(row_after_1["next_followup_at"]),
            self.clock.now() + timedelta(seconds=10),
        )
        # Advance 10 minutes (past 300s on-time window, inside 2h catchup window) and trigger 2nd compose failure.
        self.advance(app, 600)
        app.reminder_events.handle_attempt_finished(
            marker_h6a, Outcome.failed("worker_error", "timeout"), at=self.clock.now(),
        )
        dispatch_h6a = self.runtime.read_one("SELECT * FROM agenda_dispatches WHERE occurrence_id = ?", (occ_h6a,))
        self.assertIsNotNone(dispatch_h6a)
        self.assertEqual(dispatch_h6a["state"], "queued")
        self.assertEqual(dispatch_h6a["reason"], "persona_voice_fallback")
        await self.until(
            lambda: self.runtime.read_one(
                "SELECT state FROM background_deliveries WHERE delivery_id = ?",
                (dispatch_h6a["delivery_id"],),
            )["state"] == "delivered"
        )

        # H-6b: Persona voice queued, then outbound returns not_sent -> on_delivery_failed queues static fallback ONCE!
        occ_h6b, _ = self.create_voice_reminder(app, reminder_id="h6b-rem", message="记得带伞")
        app.agenda_background.advance().unwrap()
        sent_before = len(self.sent)
        failed_once = [False]

        async def fail_voice_then_succeed_static(envelope):
            if not failed_once[0]:
                failed_once[0] = True
                return self.receipt(envelope, "not_sent")
            return self.receipt(envelope)

        self.send_behavior = fail_voice_then_succeed_static
        app.contact_schedule.advance()
        await self.until(
            lambda: (
                self.runtime.read_one("SELECT reason FROM agenda_dispatches WHERE occurrence_id = ?", (occ_h6b,))
                is not None
                and self.runtime.read_one("SELECT reason FROM agenda_dispatches WHERE occurrence_id = ?", (occ_h6b,))["reason"]
                == "persona_voice_fallback"
            )
        )
        fallback_disp = self.runtime.read_one("SELECT * FROM agenda_dispatches WHERE occurrence_id = ?", (occ_h6b,))
        await self.until(
            lambda: self.runtime.read_one(
                "SELECT state FROM background_deliveries WHERE delivery_id = ?",
                (fallback_disp["delivery_id"],),
            )["state"] == "delivered"
        )
        self.assertEqual(len(self.sent), sent_before + 2)
        self.assertEqual(self.sent[-1].text, "记得带伞")


if __name__ == "__main__":
    unittest.main()
