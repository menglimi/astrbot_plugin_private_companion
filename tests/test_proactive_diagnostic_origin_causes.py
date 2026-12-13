"""Regression tests for proactive diagnostic origin classification, retries, and open-turn TTL."""

import asyncio
from datetime import datetime, timedelta, timezone
import json
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, patch

from astrbot_host.setup_api import (
    PROACTIVE_TEST_FAILURE_LABELS,
    PROACTIVE_TEST_STAGE_BY_CODE,
    PROACTIVE_TEST_SUGGESTIONS,
    SetupWebAPI,
)
from companion_v2.configuration.registry import FieldRegistry
from companion_v2.conversation.native_observations import NativeConversationObservations
from companion_v2.conversation.native_turns import (
    NativeConversationTurns,
    _INFLIGHT_TTL_SECONDS,
    _PREPARED_TURN_TTL_SECONDS,
    begin_inflight_turn,
    end_inflight_turn,
    foreground_busy,
    has_inflight_turn,
    open_turn_cutoff,
)
from companion_v2.execution.models import Outcome, TaskError, digest
from companion_v2.foundation.refs import ScopeKind
from companion_v2.model_gateway.routing import configuration_fields as model_fields
from companion_v2.proactive.service import persona_judge_profile
from tests.contact_schedule_support import ContactScheduleFixture
from tests.test_proactive_post_reply_cooldown import _native_input


NOW = datetime(2026, 6, 1, 10, 0, tzinfo=timezone.utc)


class ProactiveDiagnosticOriginCausesTests(ContactScheduleFixture, unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        super().setUp()
        self.profiles += (persona_judge_profile("primary", max_output_tokens=100),)
        self.registry = FieldRegistry(version="proactive-diag-origin-test.v1", fields=model_fields(self.profiles))

    async def _setup_native_app(self, **contact_settings):
        host = await self.start(self.host())
        app = host.application
        defaults = {
            "enabled": True,
            "automatic_enabled": True,
            "interval_seconds": 3600,
            "idle_seconds": 900,
            "proactive_intensity_preset": "live",
            "proactive_closing_grace_minutes": 0,
            "dedup_enabled": True,
            "dedup_last_message_enabled": True,
        }
        defaults.update(contact_settings)
        self.settings(app, defaults).unwrap()
        context = self.contact_context()
        return host, app, context
    async def test_diagnostic_receipt_distinguishes_stale_context_inflight_and_empty_role(self):
        _host, app, context = await self._setup_native_app(
            idle_seconds=60, proactive_intensity_preset="custom",
        )
        observations = NativeConversationObservations(app.messages)
        turns = NativeConversationTurns(app.runtime)
        t0 = self.clock.now()

        in1 = _native_input(context, "ev-diag-1", "最近怎么样", t0)
        observations.capture_input(context, in1, turn_id="turn-diag-1")
        prep1 = {"context": context, "turn_id": "turn-diag-1", "instruction": in1.instruction, "native_input": in1}
        turns.mark(prep1, "running", at=t0 + timedelta(seconds=1))

        # 1. Active foreground turn -> contact_foreground_reply_in_flight in diagnostic mode,
        #    while automatic _origin(diagnostic=False) preserves contact_conversation_changed.
        with self.assertRaises(TaskError) as diag_busy:
            app.contact_schedule.diagnostic_receipt(context, "affection", "conversation_scheduler", self.clock.now())
        self.assertEqual(diag_busy.exception.code, "contact_foreground_reply_in_flight")

        with self.assertRaises(TaskError) as auto_busy:
            app.contact_schedule._origin(context, "turn-diag-1", self.clock.now())
        self.assertEqual(auto_busy.exception.code, "contact_conversation_changed")

        # Complete the turn so it becomes a valid settled baseline.
        observations.capture_output(
            context, turn_id="turn-diag-1", event_id="ev-diag-1",
            text="挺好的。", at=t0 + timedelta(seconds=2), state="send_returned",
        )
        turns.mark(prep1, "completed", at=t0 + timedelta(seconds=2))
        self.advance(app, 5)

        latest_row, batch, event, receipt = app.contact_schedule.diagnostic_receipt(
            context, "affection", "conversation_scheduler", self.clock.now(),
        )
        self.assertEqual(latest_row["turn_id"], "turn-diag-1")
        self.assertEqual(receipt["_diagnostic"]["batch_id"], "turn-diag-1")

        # 2. Context changed (e.g. /reset, persona switch, or binding revision bump) without a new turn.
        new_scope = NS(**{**context.scope.__dict__, "conversation_id": "conv-after-reset"})
        stale_context = NS(
            scope=new_scope,
            actor=context.actor,
            role_binding=context.role_binding,
            audience=context.audience,
            key="context-key-after-reset",
        )
        with self.assertRaises(TaskError) as stale_err:
            app.contact_schedule.diagnostic_receipt(
                stale_context, "affection", "conversation_scheduler", self.clock.now(),
            )
        self.assertEqual(stale_err.exception.code, "contact_diagnostic_turn_stale_after_context_change")

        # 3. Empty role_instruction -> contact_role_instruction_empty.
        with app.runtime.transaction() as connection:
            connection.execute(
                "UPDATE conversation_native_turns SET role_instruction = '   ' WHERE turn_id = ?",
                ("turn-diag-1",),
            )
        app.runtime.invalidate_read_cache()
        with self.assertRaises(TaskError) as empty_role_err:
            app.contact_schedule.diagnostic_receipt(
                context, "affection", "conversation_scheduler", self.clock.now(),
            )
        self.assertEqual(empty_role_err.exception.code, "contact_role_instruction_empty")

        # 4. Mid-test validation still reports genuine contact_conversation_changed.
        with app.runtime.transaction() as connection:
            connection.execute(
                "UPDATE conversation_native_turns SET role_instruction = ? WHERE turn_id = ?",
                (in1.instruction, "turn-diag-1"),
            )
        app.runtime.invalidate_read_cache()
        tampered_receipt = {
            "_diagnostic": {
                **receipt["_diagnostic"],
                "route_id": "conversation_scheduler",
                "purpose": "chat",
                "role_hash": digest("other-persona-instruction"),
            }
        }
        with self.assertRaises(TaskError) as mid_change:
            app.contact_schedule.validate_diagnostic_origin(
                context, tampered_receipt, self.clock.now(), purpose="chat",
            )
        self.assertEqual(mid_change.exception.code, "contact_conversation_changed")

    async def test_open_turn_ttl_and_terminal_inflight_reconciliation(self):
        _host, app, context = await self._setup_native_app(
            idle_seconds=60, proactive_intensity_preset="custom",
        )
        observations = NativeConversationObservations(app.messages)
        turns = NativeConversationTurns(app.runtime)
        t0 = self.clock.now()

        self.assertLess(_INFLIGHT_TTL_SECONDS, 600.0)
        self.assertLess(_PREPARED_TURN_TTL_SECONDS, _INFLIGHT_TTL_SECONDS)

        # Prepared turn expires after _PREPARED_TURN_TTL_SECONDS (90s), not 600s.
        in1 = _native_input(context, "ev-prep-1", "你好", t0)
        src1 = observations.capture_input(context, in1, turn_id="turn-prep-1")
        turns.admit(context, in1, "turn-prep-1", src1)
        self.assertTrue(foreground_busy(app.runtime, context, at=t0 + timedelta(seconds=30)))
        self.assertFalse(
            foreground_busy(app.runtime, context, at=t0 + timedelta(seconds=_PREPARED_TURN_TTL_SECONDS + 5))
        )

        # Running turn stays busy at 120s and clears after _INFLIGHT_TTL_SECONDS (240s).
        prep1 = {"context": context, "turn_id": "turn-prep-1", "instruction": in1.instruction, "native_input": in1}
        turns.mark(prep1, "running", at=t0)
        self.assertTrue(foreground_busy(app.runtime, context, at=t0 + timedelta(seconds=120)))
        self.assertFalse(
            foreground_busy(app.runtime, context, at=t0 + timedelta(seconds=_INFLIGHT_TTL_SECONDS + 5))
        )
        self.assertGreater(open_turn_cutoff(t0, state="prepared"), open_turn_cutoff(t0, state="running"))

        # Stale in-memory inflight entry whose DB turn already became terminal is pruned cleanly.
        turns.mark(prep1, "failed", at=t0 + timedelta(seconds=5))
        begin_inflight_turn(app.runtime, context.key, "turn-prep-1", role_owner=context)
        self.assertTrue(has_inflight_turn(app.runtime, context.key))
        self.assertFalse(foreground_busy(app.runtime, context, at=t0 + timedelta(seconds=6)))
        self.assertFalse(has_inflight_turn(app.runtime, context.key))

        # Early in-memory inflight entry with no DB row yet still blocks cleanly.
        begin_inflight_turn(app.runtime, context.key, "turn-early-unpersisted", role_owner=context)
        try:
            self.assertTrue(foreground_busy(app.runtime, context, at=t0 + timedelta(seconds=6)))
        finally:
            end_inflight_turn(app.runtime, context.key, "turn-early-unpersisted", role_owner=context)


class ProactiveDiagnosticRetryAndSuggestionsTests(unittest.IsolatedAsyncioTestCase):
    def _build_api(self, producer):
        context = NS(
            scope=NS(kind=ScopeKind.PRIVATE, native_scope_id="user-1"),
            role_binding=NS(role=NS(subject_id="core-role")),
        )
        task = NS(task_id="diagnostic-task", state="succeeded", reason=None)
        app = NS(state="running", now=lambda: NOW)
        app.proactive = NS(
            contact=AsyncMock(return_value=Outcome.success(NS(task=task))),
            observe=lambda _context, _task_id: Outcome.success({
                "skipped": False,
                "delivery": "delivered",
                "judge": "allowed",
                "judge_allowed": True,
                "judge_reason": None,
                "receipt_ref": "receipt-1",
            }),
        )
        app.tasks = NS(read=lambda _context, _task_id: Outcome.success(task))
        app.contact_schedule = NS(diagnostic_candidate=producer)
        session = NS(application=app)
        controller = NS(
            session=session,
            last_session=None,
            runtime=object(),
            now=lambda: NOW,
            start=AsyncMock(return_value=Outcome.success({})),
        )
        api = SetupWebAPI.__new__(SetupWebAPI)
        api.controller = controller
        api._test_lock = asyncio.Lock()
        api._proactive_diagnostic_target = AsyncMock(return_value=None)
        api._proactive_diagnostic_context = AsyncMock(return_value=(session, context, "role instructions"))
        api._binding = lambda: {"bound": True, "pending": False}
        return api

    def test_all_origin_failure_codes_have_labels_stages_and_suggestions(self):
        required_codes = (
            "contact_foreground_reply_in_flight",
            "contact_diagnostic_turn_stale_after_context_change",
            "contact_role_instruction_empty",
            "contact_conversation_changed",
            "conversation_context_reset",
            "native_turn_input_unavailable",
            "native_turn_input_changed",
            "contact_input_changed",
            "contact_input_unavailable",
            "contact_context_mismatch",
        )
        for code in required_codes:
            with self.subTest(code=code):
                self.assertEqual(PROACTIVE_TEST_STAGE_BY_CODE[code], "trusted_candidate")
                self.assertEqual(PROACTIVE_TEST_FAILURE_LABELS[code][0], "trusted_candidate")
                self.assertTrue(PROACTIVE_TEST_SUGGESTIONS[code].strip())
                failure = SetupWebAPI._diagnostic_failure("affection", None, "trusted_candidate", code, code)
                self.assertEqual(failure["failure_title"], PROACTIVE_TEST_FAILURE_LABELS[code][1])
                self.assertEqual(failure["suggestion"], PROACTIVE_TEST_SUGGESTIONS[code])

    async def test_proactive_diagnostic_retries_transient_foreground_and_fails_fast_on_stale_context(self):
        route = {"id": "relationship_event", "label": "关系语境候选", "variant": "affection"}
        candidate = {
            "opportunity": object(),
            "intents": (NS(purpose="affection", thought=NS(summary="想发一句问候。")),),
            "role_instruction": "role instructions",
            "route": route,
            "diagnostic_origin": {
                "_diagnostic": {
                    "route_id": "relationship_event",
                    "batch_id": "batch-1",
                    "purpose": "affection",
                    "event_key": "event-1",
                    "event_hash": "hash-1",
                    "role_hash": "role-1",
                },
                "relationship_event": {"purpose": "affection"},
            },
        }
        producer = AsyncMock(side_effect=[
            TaskError("contact_foreground_reply_in_flight", "still generating"),
            TaskError("contact_foreground_reply_in_flight", "still settling"),
            candidate,
        ])
        api = self._build_api(producer)

        class ContactManager:
            def __init__(self, _app, _context):
                pass

            def status(self, _operator):
                return Outcome.success({
                    "settings": {"enabled": True, "affection.enabled": True},
                    "purposes": {"affection": {"allowed": True, "reason": None}},
                })

        payload = json.dumps({"purpose": "affection", "confirm_delivery": True}).encode("utf-8")
        request = NS(username="administrator", query={}, body=AsyncMock(return_value=payload))
        sleep_mock = AsyncMock()
        with patch("astrbot_host.setup_api.request", request), \
                patch("astrbot_host.setup_api.ContactManagement", ContactManager), \
                patch("astrbot_host.setup_api.dashboard_operator", return_value=object()), \
                patch("astrbot_host.setup_api.asyncio.sleep", sleep_mock):
            response = await api.proactive_diagnostic()

        self.assertEqual(response["data"]["state"], "passed", response)
        self.assertEqual(producer.await_count, 3)
        self.assertEqual(sleep_mock.await_count, 2)

        # Permanent stale context after /reset or persona switch must fail fast without sleeping.
        stale_producer = AsyncMock(side_effect=TaskError(
            "contact_diagnostic_turn_stale_after_context_change",
            "latest private conversation belongs to a previous session, persona, or binding revision",
        ))
        stale_api = self._build_api(stale_producer)
        stale_sleep = AsyncMock()
        with patch("astrbot_host.setup_api.request", request), \
                patch("astrbot_host.setup_api.ContactManagement", ContactManager), \
                patch("astrbot_host.setup_api.dashboard_operator", return_value=object()), \
                patch("astrbot_host.setup_api.asyncio.sleep", stale_sleep):
            stale_response = await stale_api.proactive_diagnostic()

        data = stale_response["data"]
        self.assertEqual(data["state"], "failed")
        self.assertEqual(data["code"], "contact_diagnostic_turn_stale_after_context_change")
        self.assertEqual(data["failure_title"], PROACTIVE_TEST_FAILURE_LABELS[data["code"]][1])
        self.assertEqual(data["suggestion"], PROACTIVE_TEST_SUGGESTIONS[data["code"]])
        self.assertEqual(stale_producer.await_count, 1)
        self.assertEqual(stale_sleep.await_count, 0)


if __name__ == "__main__":
    unittest.main()
