"""Tests for natural persona-voiced reminders and bounded unreplied follow-ups."""

from __future__ import annotations

import asyncio
from dataclasses import replace
from datetime import timedelta
import json
import unittest

from companion_v2.agenda.models import AgendaTarget, Schedule
from companion_v2.capabilities.memory_push import PUSH_PROACTIVE_MESSAGE
from companion_v2.configuration.models import ConfigLayer, ConfigTarget, ConfigurationError
from companion_v2.configuration.registry import ValueKind
from companion_v2.conversation.agenda_tools import (
    AGENDA_REMINDER_ACTION,
    REMINDER_NEGOTIATION_SCHEMA_HINT,
    TOOL_FIELDS,
)
from companion_v2.conversation.native_turns import NativeConversationTurns, note_private_window_input
from companion_v2.conversation.tool_loop import consolidated_agenda_specs
from companion_v2.delivery.plan import DeliveryContent, VoicePlan
from companion_v2.execution.models import TaskContext, TaskError, digest, encode
from companion_v2.foundation.refs import AudienceRef, ScopeKind, SourceRef, VersionRef
from companion_v2.identity_policy.models import AuthorizationTier
from companion_v2.identity_policy.personas import ConversationRoute
from companion_v2.proactive.configuration import GROUP, configuration_fields
from companion_v2.proactive.reminder_events import (
    FOLLOWUP_TABLE,
    SOURCE_OWNER as REMINDER_SOURCE_OWNER,
    followup_expiry,
)
from companion_v2.sources.dependencies import revoke_dependants
from companion_v2.sources.models import SourceRecord
from companion_v2.storage.runtime import table_exists
from tests.contact_schedule_support import ContactScheduleFixture
from tests.test_management_access import NOW, ROLE, SCOPE
from tests.test_role_tool_loop import answered


class _RecordingMemoryPush:
    """In-memory push sink to verify reminder deliveries enter memory ingestion."""

    def __init__(self):
        self.records = []

    async def push(self, record):
        self.records.append(record)


class _SimpleNativeInput:
    def __init__(self, at, instruction="原角色人格提示"):
        self.at = at
        self.instruction = instruction


class NaturalVoicedRemindersAndFollowupsTests(ContactScheduleFixture, unittest.IsolatedAsyncioTestCase):
    async def setup_conversation(self, **contact_settings):
        self.memory_sink = _RecordingMemoryPush()
        host, batch = await self.scheduled(automatic=False, memory_push=self.memory_sink)
        app = host.application
        origin = self.context(app, batch)
        # Keep general proactive switches OFF unless explicitly overridden, proving
        # explicit user reminders honor reminder_persona_voice_enabled independently.
        base = {"enabled": False, "automatic_enabled": False}
        base.update(contact_settings)
        self.settings(app, base).unwrap()
        return host, app, origin

    def create_reminder(
        self,
        app,
        *,
        reminder_id="rem-1",
        message="出门一起散步",
        due=None,
        scope=SCOPE,
        actor=None,
    ):
        actor = actor or self.important
        binding = self.identity.resolve_role(scope, observed_at=self.clock.now()).unwrap()
        target = AgendaTarget(scope, binding.role, actor.subject)
        schedule = Schedule(due or self.clock.now(), "Asia/Shanghai")
        receipt = app.agenda.create_reminder(
            actor,
            target=target,
            reminder_id=reminder_id,
            message=message,
            schedule=schedule,
            operation=self.operation(scope, owner="agenda"),
            expected_role_revision=binding.revision,
            observed_at=self.clock.now(),
        ).unwrap()
        row = self.runtime.read_one(
            "SELECT occurrence_id FROM agenda_occurrences WHERE reminder_id = ? AND state != 'cancelled'",
            (reminder_id,),
        )
        return receipt, row["occurrence_id"], target

    def followup_row(self, occurrence_id):
        if not table_exists(self.runtime, FOLLOWUP_TABLE):
            return None
        return self.runtime.read_one(
            f"SELECT * FROM {FOLLOWUP_TABLE} WHERE occurrence_id = ?",
            (occurrence_id,),
        )

    async def tick_and_settle_agenda(self, app):
        app.agenda_background.advance().unwrap()
        app.notify()
        await asyncio.sleep(0.02)

    async def tick_and_wait_contacts(self, app, expected_contacts: int):
        app.contact_schedule.advance()
        app.notify()
        await self.until(lambda: len(self.contacts(app)) >= expected_contacts or app.state == "faulted")
        self.assertEqual(app.state, "running", app.failure_code)
        task_id = self.contacts(app)[expected_contacts - 1]["task_id"]
        row = await self.delivery_state(app, task_id, "delivered")
        await self.until(lambda: not app.contact_schedule.active_handles)
        return row

    # 1. Default-OFF behavior: 0 prompt/tool delta, 100% legacy static reminder, 0 follow-ups
    async def test_default_off_preserves_legacy_static_reminder_and_zero_schema_delta(self):
        fields = {field.field_id: field for field in configuration_fields()}
        self.assertIs(fields[GROUP + ".reminder_persona_voice_enabled"].default, False)
        self.assertIs(fields[GROUP + ".reminder_followup_enabled"].default, False)
        self.assertEqual(fields[GROUP + ".reminder_followup_interval_minutes"].default, 10)
        self.assertEqual(fields[GROUP + ".reminder_followup_max_count"].default, 2)

        off_specs = {spec.action: spec for spec in consolidated_agenda_specs(TOOL_FIELDS)}
        explicit_off_specs = {
            spec.action: spec
            for spec in consolidated_agenda_specs(TOOL_FIELDS, reminder_persona_voice_enabled=False)
        }
        on_specs = {
            spec.action: spec
            for spec in consolidated_agenda_specs(TOOL_FIELDS, reminder_persona_voice_enabled=True)
        }
        self.assertEqual(off_specs[AGENDA_REMINDER_ACTION], explicit_off_specs[AGENDA_REMINDER_ACTION])
        self.assertNotIn(REMINDER_NEGOTIATION_SCHEMA_HINT, off_specs[AGENDA_REMINDER_ACTION].description)
        self.assertIn(REMINDER_NEGOTIATION_SCHEMA_HINT, on_specs[AGENDA_REMINDER_ACTION].description)

        host, app, origin = await self.setup_conversation()
        # LocalRoleTools catalog has 0 schema delta when OFF, and includes 1-sentence hint when ON.
        catalog_off = {spec.action: spec for spec in app.tools.catalog_for(origin)}
        self.assertNotIn(REMINDER_NEGOTIATION_SCHEMA_HINT, catalog_off[AGENDA_REMINDER_ACTION].description)

        sent_before = len(self.sent)
        contact_calls_before = len(self.contact_calls())
        _, occ_id, target = self.create_reminder(app, message="该喝水啦。")
        await self.tick_and_settle_agenda(app)
        await self.until(lambda: len(self.sent) == sent_before + 1)

        self.assertEqual(self.sent[-1].text, "该喝水啦。")
        self.assertEqual(len(self.contact_calls()), contact_calls_before)
        self.assertEqual(self.contacts(app), ())
        self.assertFalse(table_exists(self.runtime, FOLLOWUP_TABLE))
        dispatch = self.runtime.read_one(
            "SELECT * FROM agenda_dispatches WHERE occurrence_id = ?", (occ_id,)
        )
        self.assertEqual(dispatch["reason"], "task_registered")

        # Advance well past default interval: still 0 follow-ups, 0 LLM calls.
        self.advance(app, 30 * 60)
        app.contact_schedule.advance()
        await asyncio.sleep(0.03)
        self.assertEqual(len(self.sent), sent_before + 1)
        self.assertEqual(len(self.contact_calls()), contact_calls_before)
        report = app.agenda_background.observe(
            self.important, target=target, occurrence_id=occ_id, observed_at=self.clock.now()
        ).unwrap()
        self.assertEqual((report["scheduling"], report["delivery"]), ("queued", "delivered"))

    # 2. Strict configuration validation (reject bool/float/str/out-of-range)
    async def test_configuration_strict_validation_rejects_bool_float_and_out_of_range(self):
        fields = {field.field_id: field for field in configuration_fields()}
        interval_field = fields[GROUP + ".reminder_followup_interval_minutes"]
        max_field = fields[GROUP + ".reminder_followup_max_count"]
        voice_field = fields[GROUP + ".reminder_persona_voice_enabled"]
        followup_field = fields[GROUP + ".reminder_followup_enabled"]

        self.assertIs(interval_field.kind, ValueKind.INTEGER)
        self.assertEqual((interval_field.minimum, interval_field.maximum), (3, 120))
        self.assertIs(max_field.kind, ValueKind.INTEGER)
        self.assertEqual((max_field.minimum, max_field.maximum), (1, 5))
        self.assertIs(voice_field.kind, ValueKind.BOOLEAN)
        self.assertIs(followup_field.kind, ValueKind.BOOLEAN)

        # Boundary acceptance
        for valid_interval in (3, 10, 120):
            self.assertEqual(interval_field.validate(valid_interval), valid_interval)
        for valid_max in (1, 2, 5):
            self.assertEqual(max_field.validate(valid_max), valid_max)

        app = self.host().application
        invalid_cases = (
            {"reminder_followup_interval_minutes": True},
            {"reminder_followup_interval_minutes": False},
            {"reminder_followup_interval_minutes": 10.0},
            {"reminder_followup_interval_minutes": 10.5},
            {"reminder_followup_interval_minutes": "10"},
            {"reminder_followup_interval_minutes": 2},
            {"reminder_followup_interval_minutes": 121},
            {"reminder_followup_max_count": True},
            {"reminder_followup_max_count": False},
            {"reminder_followup_max_count": 2.0},
            {"reminder_followup_max_count": "2"},
            {"reminder_followup_max_count": 0},
            {"reminder_followup_max_count": 6},
            {"reminder_persona_voice_enabled": 1},
            {"reminder_persona_voice_enabled": "true"},
            {"reminder_followup_enabled": 0},
            {"reminder_followup_enabled": "false"},
        )
        for changes in invalid_cases:
            with self.subTest(changes=changes):
                result = self.settings(app, changes)
                self.assertFalse(result.is_success)
                with self.assertRaises(ConfigurationError):
                    key, value = next(iter(changes.items()))
                    fields[GROUP + "." + key].validate(value)
        self.assertEqual(self.runtime.read_one("SELECT COUNT(*) FROM configuration_changes", ())[0], 0)

    # 3. Create + reschedule -> native persona reminder_due -> context + memory + native TTS routing
    async def test_rescheduled_reminder_fires_via_persona_channel_with_context_memory_and_voice_policy(self):
        host, app, origin = await self.setup_conversation(
            reminder_persona_voice_enabled=True,
            reminder_followup_enabled=False,
            voice_action_enabled=True,
            voice_action_cooldown_minutes=0,
            quiet_enabled=True,
            quiet_start="00:00",
            quiet_end="00:00",  # Full-day quiet hours must NOT block an explicit user reminder!
        )
        # Verify 1-sentence negotiation hint is present on agenda.reminder when ON.
        catalog_on = {spec.action: spec for spec in app.tools.catalog_for(origin)}
        self.assertIn(REMINDER_NEGOTIATION_SCHEMA_HINT, catalog_on[AGENDA_REMINDER_ACTION].description)

        # User negotiates time: initial 30 min -> adjusts to 60 min ("好好打扮一个小时吧") via reschedule!
        initial_due = self.clock.now() + timedelta(minutes=30)
        receipt, old_occ, target = self.create_reminder(
            app, reminder_id="outing-rem", message="一起出去转转", due=initial_due,
        )
        adjusted_due = self.clock.now() + timedelta(minutes=60)
        binding = self.identity.resolve_role(SCOPE, observed_at=self.clock.now()).unwrap()
        app.agenda.change_reminder(
            self.important,
            target=target,
            reminder_id="outing-rem",
            action="reschedule",
            expected_revision=receipt.revision,
            expected_role_revision=binding.revision,
            operation=self.operation(SCOPE, owner="agenda"),
            schedule=Schedule(adjusted_due, "Asia/Shanghai"),
            observed_at=self.clock.now(),
        ).unwrap()
        new_occ = self.runtime.read_one(
            "SELECT occurrence_id FROM agenda_occurrences WHERE reminder_id = 'outing-rem' AND state = 'scheduled'",
            (),
        )["occurrence_id"]
        self.assertNotEqual(old_occ, new_occ)

        # At t+30m (old time): NOTHING fires!
        self.advance(app, 30 * 60)
        await self.tick_and_settle_agenda(app)
        app.contact_schedule.advance()
        await asyncio.sleep(0.03)
        self.assertEqual(self.contact_calls(), [])

        # At t+60m (rescheduled time): persona channel fires with voice_intent!
        async def persona_respond(_envelope):
            return answered(json.dumps({
                "decision": "send",
                "text": "一个小时差不多到啦，收拾好了就一起出门转转吧。",
                "voice_intent": True,
            }, ensure_ascii=False))

        self.model_behavior = persona_respond
        self.advance(app, 30 * 60)
        await self.tick_and_settle_agenda(app)
        delivered = await self.tick_and_wait_contacts(app, expected_contacts=1)
        self.assertEqual(delivered["state"], "delivered")

        # 1) Prompt carried clean reminder_due evidence without _receipt + live recent dialogue
        call_req = self.contact_calls()[0].original
        evidence = [json.loads(m.payload) for m in call_req.context.materials if m.owner == REMINDER_SOURCE_OWNER]
        self.assertEqual(len(evidence), 1)
        self.assertEqual(evidence[0]["event"], "reminder_due")
        self.assertEqual(evidence[0]["reminder_id"], "outing-rem")
        self.assertEqual(evidence[0]["occurrence_id"], new_occ)
        self.assertEqual(evidence[0]["reason"], "一起出去转转")
        self.assertNotIn("_receipt", evidence[0])
        dialogue_materials = [m for m in call_req.context.materials if m.purpose == "recent_private_dialogue"]
        self.assertGreaterEqual(len(dialogue_materials), 1)

        # 2) Delivered text & native TTS VoicePlan routed through OutboundDelivery
        last_env = self.sent[-1]
        self.assertEqual(last_env.text, "一个小时差不多到啦，收拾好了就一起出门转转吧。")
        self.assertIsInstance(last_env.voice, VoicePlan)
        self.assertEqual(last_env.voice.speech, last_env.text)

        # 3) Enters conversation context (BackgroundHistory)
        history = app.background_history.recent(origin).unwrap()
        self.assertTrue(any(
            item["owner"] == GROUP and item["text"] == last_env.text
            for item in history
        ))

        # 4) Enters memory ingestion pipeline (_push_contact)
        self.assertEqual(len(self.memory_sink.records), 1)
        self.assertEqual(self.memory_sink.records[0].kind, PUSH_PROACTIVE_MESSAGE)
        self.assertIn(last_env.text, self.memory_sink.records[0].content)

        # 5) Agenda observe reports queued + delivered with receipt_ref, and follow-up state completed
        report = app.agenda_background.observe(
            self.important, target=target, occurrence_id=new_occ, observed_at=self.clock.now()
        ).unwrap()
        self.assertEqual((report["scheduling"], report["delivery"]), ("queued", "delivered"))
        self.assertEqual(self.followup_row(new_occ)["state"], "completed")

    # 3b. Graceful fallback when persona model fails transiently (0 dropped, 0 duplicated)
    async def test_graceful_fallback_to_static_when_persona_model_fails(self):
        host, app, origin = await self.setup_conversation(
            reminder_persona_voice_enabled=True,
            reminder_followup_enabled=True,
        )
        sent_before = len(self.sent)

        async def broken_model(_envelope):
            raise RuntimeError("upstream model transient outage")

        self.model_behavior = broken_model
        _, occ_id, target = self.create_reminder(app, reminder_id="fallback-rem", message="记得关火。")
        await self.tick_and_settle_agenda(app)
        app.contact_schedule.advance()
        await self.until(lambda: len(self.sent) == sent_before + 1 or app.state == "faulted")
        await self.until(lambda: not app.contact_schedule.active_handles)

        self.assertEqual(self.sent[-1].text, "记得关火。")
        dispatch = self.runtime.read_one(
            "SELECT * FROM agenda_dispatches WHERE occurrence_id = ?", (occ_id,)
        )
        self.assertEqual(dispatch["state"], "queued")
        self.assertEqual(dispatch["reason"], "persona_voice_fallback")
        # Never duplicates on subsequent ticks!
        app.agenda_background.advance().unwrap()
        app.contact_schedule.advance()
        await asyncio.sleep(0.03)
        self.assertEqual(len(self.sent), sent_before + 1)

    # 4. Unreplied follow-up progression: nudge 1 -> nudge 2 -> stops at max_followups
    async def test_unreplied_followup_progression_and_bounded_cap(self):
        host, app, origin = await self.setup_conversation(
            reminder_persona_voice_enabled=True,
            reminder_followup_enabled=True,
            reminder_followup_interval_minutes=10,
            reminder_followup_max_count=2,
            voice_action_enabled=False,
        )
        replies = [
            "到点啦，准备出发去散步吧。",
            "还在收拾吗？差不多可以准备出门咯。",
            "再最后轻声提醒一次，忙完记得去散步呀，我先不打扰你啦。",
        ]
        reply_iter = iter(replies)

        async def sequenced_model(_envelope):
            return answered(json.dumps({"decision": "send", "text": next(reply_iter)}, ensure_ascii=False))

        self.model_behavior = sequenced_model
        _, occ_id, _ = self.create_reminder(app, reminder_id="walk-rem", message="去散步")

        # t = 0: initial reminder_due fires
        await self.tick_and_settle_agenda(app)
        await self.tick_and_wait_contacts(app, expected_contacts=1)
        self.assertEqual(self.sent[-1].text, replies[0])
        self.assertIsNone(self.sent[-1].voice)
        state0 = self.followup_row(occ_id)
        self.assertEqual(state0["state"], "active")
        self.assertEqual(state0["followup_sent_count"], 0)
        self.assertEqual(state0["max_followups"], 2)

        # t + 5 min: NOT due yet -> 0 extra LLM calls!
        self.advance(app, 5 * 60)
        app.contact_schedule.advance()
        await asyncio.sleep(0.03)
        self.assertEqual(len(self.contact_calls()), 1)

        # t + 10 min: follow-up nudge #1 fires with fresh history including initial reminder
        self.advance(app, 5 * 60)
        await self.tick_and_wait_contacts(app, expected_contacts=2)
        self.assertEqual(self.sent[-1].text, replies[1])
        call1 = self.contact_calls()[1].original
        ev1 = [json.loads(m.payload) for m in call1.context.materials if m.owner == REMINDER_SOURCE_OWNER][0]
        self.assertEqual(ev1["event"], "reminder_followup")
        self.assertEqual((ev1["followup_index"], ev1["max_followups"], ev1["is_final_followup"]), (1, 2, False))
        bg1 = [m.payload for m in call1.context.materials if m.owner == "delivery.history"]
        self.assertTrue(any(replies[0] in payload for payload in bg1))
        state1 = self.followup_row(occ_id)
        self.assertEqual((state1["state"], state1["followup_sent_count"]), ("active", 1))

        # t + 20 min: final follow-up nudge #2 fires with is_final_followup=True and both prior messages
        self.advance(app, 10 * 60)
        await self.tick_and_wait_contacts(app, expected_contacts=3)
        self.assertEqual(self.sent[-1].text, replies[2])
        call2 = self.contact_calls()[2].original
        ev2 = [json.loads(m.payload) for m in call2.context.materials if m.owner == REMINDER_SOURCE_OWNER][0]
        self.assertEqual((ev2["followup_index"], ev2["max_followups"], ev2["is_final_followup"]), (2, 2, True))
        bg2 = [m.payload for m in call2.context.materials if m.owner == "delivery.history"]
        self.assertTrue(any(replies[1] in payload for payload in bg2))
        state2 = self.followup_row(occ_id)
        self.assertEqual((state2["state"], state2["followup_sent_count"], state2["next_followup_at"]),
                         ("completed", 2, None))

        # t + 40 min: strictly bounded — 0 additional nudges or LLM calls!
        self.advance(app, 20 * 60)
        app.contact_schedule.advance()
        await asyncio.sleep(0.03)
        self.assertEqual(len(self.contact_calls()), 3)
        self.assertEqual(len(self.contacts(app)), 3)

    # 5. Instant cancel on user reply (V2 intake, native turn admit, and in-memory private input)
    async def test_user_reply_instantly_cancels_active_followups(self):
        host, app, origin = await self.setup_conversation(
            reminder_persona_voice_enabled=True,
            reminder_followup_enabled=True,
            reminder_followup_interval_minutes=10,
            reminder_followup_max_count=3,
        )

        async def respond(envelope):
            from companion_v2.conversation.foreground import BackgroundPromptTrigger
            if isinstance(envelope.original.event, BackgroundPromptTrigger):
                return answered(json.dumps({"decision": "send", "text": "到点提醒你啦。"}, ensure_ascii=False))
            return answered("好嘞，那我们出发吧。")

        self.model_behavior = respond
        _, occ_id, _ = self.create_reminder(app, reminder_id="reply-cancel-rem", message="出发啦")
        await self.tick_and_settle_agenda(app)
        await self.tick_and_wait_contacts(app, expected_contacts=1)
        self.assertEqual(self.followup_row(occ_id)["state"], "active")

        # User replies at t + 4 min (between t0 and t0 + 10m): instant cancel!
        self.advance(app, 4 * 60)
        reply_batch = host.receive(self.event("user-replied", text="收到，马上就来！")).unwrap()
        row_after_reply = self.followup_row(occ_id)
        self.assertEqual(row_after_reply["state"], "cancelled_by_reply")
        self.assertIsNone(row_after_reply["next_followup_at"])
        await self.done(app, reply_batch)

        # Advance past several intervals: 0 follow-up nudges fired!
        self.advance(app, 30 * 60)
        app.contact_schedule.advance()
        await asyncio.sleep(0.03)
        self.assertEqual(len(self.contact_calls()), 1)
        self.assertEqual(len(self.contacts(app)), 1)

        # Also verify native AstrBot turn admission cancels active follow-ups immediately.
        _, occ_native, _ = self.create_reminder(app, reminder_id="native-cancel-rem", message="记得拿伞")
        await self.tick_and_settle_agenda(app)
        await self.tick_and_wait_contacts(app, expected_contacts=2)
        self.assertEqual(self.followup_row(occ_native)["state"], "active")

        self.advance(app, 3 * 60)
        turns = NativeConversationTurns(self.runtime)
        native_in = _SimpleNativeInput(self.clock.now())
        turns.admit(origin, native_in, "native-turn-1", None)
        self.assertEqual(self.followup_row(occ_native)["state"], "cancelled_by_reply")
        # Close the simulated native turn cleanly so subsequent reminders run on an idle foreground.
        turns.mark(
            {"context": origin, "turn_id": "native-turn-1", "instruction": native_in.instruction, "native_input": native_in},
            "absorbed",
            at=self.clock.now(),
        )

        # Also verify defense-in-depth scan check via private_window_input_after cancels with 0 LLM calls.
        _, occ_mem, _ = self.create_reminder(app, reminder_id="mem-cancel-rem", message="吃维生素")
        await self.tick_and_settle_agenda(app)
        await self.tick_and_wait_contacts(app, expected_contacts=3)
        self.assertEqual(self.followup_row(occ_mem)["state"], "active")

        self.advance(app, 2 * 60)
        note_private_window_input(
            self.runtime,
            (SCOPE.platform, SCOPE.account_id, SCOPE.bot_id, SCOPE.session_id),
            self.clock.now(),
        )
        self.advance(app, 10 * 60)
        app.contact_schedule.advance()
        await asyncio.sleep(0.03)
        self.assertEqual(self.followup_row(occ_mem)["state"], "cancelled_by_reply")
        self.assertEqual(len(self.contact_calls()), 3)

    # 6. Cancel on reminder cancel/reschedule, config toggle off, and offline expiry guard
    async def test_cancel_on_reminder_mutation_and_offline_expiry_guard(self):
        host, app, origin = await self.setup_conversation(
            reminder_persona_voice_enabled=True,
            reminder_followup_enabled=True,
            reminder_followup_interval_minutes=10,
            reminder_followup_max_count=2,
        )

        async def respond(_envelope):
            return answered(json.dumps({"decision": "send", "text": "提醒时间到啦。"}, ensure_ascii=False))

        self.model_behavior = respond

        # 6a. Cancel reminder while follow-up is active -> cancelled_by_user immediately
        receipt_a, occ_a, target = self.create_reminder(app, reminder_id="cancel-me", message="任务A")
        await self.tick_and_settle_agenda(app)
        await self.tick_and_wait_contacts(app, expected_contacts=1)
        self.assertEqual(self.followup_row(occ_a)["state"], "active")

        binding = self.identity.resolve_role(SCOPE, observed_at=self.clock.now()).unwrap()
        app.agenda.change_reminder(
            self.important, target=target, reminder_id="cancel-me", action="cancel",
            expected_revision=receipt_a.revision, expected_role_revision=binding.revision,
            operation=self.operation(SCOPE, owner="agenda"), observed_at=self.clock.now(),
        ).unwrap()
        self.assertEqual(self.followup_row(occ_a)["state"], "cancelled_by_user")
        self.advance(app, 15 * 60)
        app.contact_schedule.advance()
        await asyncio.sleep(0.03)
        self.assertEqual(len(self.contact_calls()), 1)

        # 6b. Offline expiry guard: after 5-hour outage, expired follow-up is dropped with 0 LLM calls
        _, occ_b, _ = self.create_reminder(app, reminder_id="expire-me", message="任务B")
        await self.tick_and_settle_agenda(app)
        await self.tick_and_wait_contacts(app, expected_contacts=2)
        active_b = self.followup_row(occ_b)
        self.assertEqual(active_b["state"], "active")
        expected_exp = followup_expiry(
            self.clock.now(), max_followups=2, interval_minutes=10
        )
        self.assertLessEqual(expected_exp - self.clock.now(), timedelta(hours=4))

        # Jump 5 hours forward (long offline outage)
        self.advance(app, 5 * 60 * 60)
        app.contact_schedule.advance()
        await asyncio.sleep(0.03)
        self.assertEqual(self.followup_row(occ_b)["state"], "expired")
        self.assertEqual(len(self.contact_calls()), 2)

        # 6c. Turning reminder_followup_enabled OFF cancels active follow-ups cleanly
        _, occ_c, _ = self.create_reminder(app, reminder_id="disable-me", message="任务C")
        await self.tick_and_settle_agenda(app)
        await self.tick_and_wait_contacts(app, expected_contacts=3)
        self.assertEqual(self.followup_row(occ_c)["state"], "active")

        self.settings(app, {"reminder_followup_enabled": False}).unwrap()
        self.advance(app, 12 * 60)
        app.contact_schedule.advance()
        await asyncio.sleep(0.03)
        self.assertEqual(self.followup_row(occ_c)["state"], "cancelled_by_user")
        self.assertEqual(len(self.contact_calls()), 3)

    # 7. Unauthorized / non-private scope strictly blocked
    async def test_unauthorized_and_non_private_scopes_strictly_blocked(self):
        host, app, _ = await self.setup_conversation(
            reminder_persona_voice_enabled=True,
            reminder_followup_enabled=True,
            reminder_followup_interval_minutes=5,
            reminder_followup_max_count=2,
        )

        # 7a. Non-private (group) scope strictly rejected by AgendaBackground & ReminderVoiceEvents
        group_scope = replace(
            SCOPE, kind=ScopeKind.GROUP, native_scope_id="group-1",
            conversation_id="group-conv-1", session_id="group-sess-1",
        )
        self.personas.register_route(
            ConversationRoute(group_scope, group_id=group_scope.native_scope_id),
            observed_at=self.clock.now(),
        )
        self.grant(self.important, group_scope, "reminder.create")
        self.grant(self.important, group_scope, "reminder.deliver")
        _, group_occ, _ = self.create_reminder(
            app, reminder_id="group-rem", message="群里提醒", scope=group_scope,
        )
        await self.tick_and_settle_agenda(app)
        group_dispatch = self.runtime.read_one(
            "SELECT * FROM agenda_dispatches WHERE occurrence_id = ?", (group_occ,)
        )
        self.assertEqual(group_dispatch["state"], "blocked")
        self.assertEqual(group_dispatch["reason"], "reminder_private_route_required")
        self.assertIsNone(self.followup_row(group_occ))
        self.assertEqual(self.contact_calls(), [])

        # 7b. Standard user with revoked reminder.deliver before fire -> blocked, 0 persona calls
        std_scope = replace(
            SCOPE, native_scope_id="std-user", conversation_id="std-conv", session_id="std-sess",
        )
        self.personas.register_route(
            ConversationRoute(std_scope, user=self.standard.subject), observed_at=self.clock.now(),
        )
        self.grant(self.standard, std_scope, "reminder.create")
        deliver_grant = self.grant(self.standard, std_scope, "reminder.deliver")
        self.grant(self.standard, std_scope, "proactive.contact")
        _, std_occ, _ = self.create_reminder(
            app, reminder_id="revoked-rem", message="私有提醒", scope=std_scope, actor=self.standard,
        )
        self.identity.revoke_grant(
            deliver_grant.grant_id, revoked_at=self.clock.now(), expected_revision=self.identity.revision,
        )
        await self.tick_and_settle_agenda(app)
        std_dispatch = self.runtime.read_one(
            "SELECT * FROM agenda_dispatches WHERE occurrence_id = ?", (std_occ,)
        )
        self.assertEqual(std_dispatch["state"], "blocked")
        self.assertIsNone(self.followup_row(std_occ))
        self.assertEqual(self.contact_calls(), [])

        # 7c. Revoking reminder.deliver AFTER initial fire blocks subsequent follow-up
        deliver_grant_2 = self.grant(self.standard, std_scope, "reminder.deliver")
        std_ctx = TaskContext(
            self.standard,
            self.identity.resolve_role(std_scope, observed_at=self.clock.now()).unwrap(),
            AudienceRef(std_scope, (self.standard.subject,)),
        )
        self.grant(self.standard, std_scope, "conversation.reply")
        self.grant(self.standard, std_scope, "configuration.read")
        self.grant(self.standard, std_scope, "text")
        std_batch = host.receive(self.event("std-hi", scope=std_scope, actor=self.standard)).unwrap()
        await self.done(app, std_batch)
        inst_target = ConfigTarget(SCOPE.installation_id, ConfigLayer.INSTALLATION)
        self.grant(self.important, inst_target.authorization_scope, "configuration.read")
        self.grant(self.important, inst_target.authorization_scope, "configuration.write")
        self.settings(
            app,
            {
                "reminder_persona_voice_enabled": True,
                "reminder_followup_enabled": True,
                "reminder_followup_interval_minutes": 5,
                "reminder_followup_max_count": 2,
            },
            target=inst_target,
        ).unwrap()

        async def respond(_envelope):
            return answered(json.dumps({"decision": "send", "text": "提醒你一下哦。"}, ensure_ascii=False))

        self.model_behavior = respond
        _, std_occ_2, _ = self.create_reminder(
            app, reminder_id="revoked-midway", message="吃药", scope=std_scope, actor=self.standard,
        )
        await self.tick_and_settle_agenda(app)
        await self.tick_and_wait_contacts(app, expected_contacts=1)
        self.assertEqual(self.followup_row(std_occ_2)["state"], "active")

        self.identity.revoke_grant(
            deliver_grant_2.grant_id, revoked_at=self.clock.now(), expected_revision=self.identity.revision,
        )
        self.advance(app, 6 * 60)
        app.contact_schedule.advance()
        await asyncio.sleep(0.03)
        self.assertEqual(self.followup_row(std_occ_2)["state"], "cancelled_by_user")
        self.assertEqual(len(self.contact_calls()), 1)

    # 8. Memo completion / deletion / edit immediately stops voiced reminders & follow-ups
    async def test_memo_completion_deletion_and_edit_stop_voiced_reminder_and_followups(self):
        host, app, origin = await self.setup_conversation(
            reminder_persona_voice_enabled=True,
            reminder_followup_enabled=True,
            reminder_followup_interval_minutes=10,
            reminder_followup_max_count=3,
        )

        async def respond(_envelope):
            return answered(json.dumps({"decision": "send", "text": "记得看看那份读书备忘呀。"}, ensure_ascii=False))

        self.model_behavior = respond
        binding = self.identity.resolve_role(SCOPE, observed_at=self.clock.now()).unwrap()
        target = AgendaTarget(SCOPE, binding.role, self.important.subject)

        def create_memo_reminder(memo_id: str, reminder_id: str, title: str):
            now = self.clock.now()
            schedule = Schedule(now, "Asia/Shanghai")
            app.agenda.create_memo(
                self.important, target=target, memo_id=memo_id, title=title, body="原内容",
                operation=self.operation(SCOPE, owner="agenda"), expected_role_revision=binding.revision,
                schedule=schedule, observed_at=now,
            ).unwrap()
            app.agenda.create_reminder(
                self.important, target=target, reminder_id=reminder_id, message="",
                schedule=None, memo_id=memo_id, expected_memo_revision=1,
                operation=self.operation(SCOPE, owner="agenda"), expected_role_revision=binding.revision,
                observed_at=now,
            ).unwrap()
            occ = self.runtime.read_one(
                "SELECT occurrence_id FROM agenda_occurrences WHERE reminder_id = ? AND state != 'cancelled'",
                (reminder_id,),
            )["occurrence_id"]
            return occ

        # 8a. Editing linked memo before reminder_due fires -> cancelled_by_user, 0 LLM calls, 0 fallback
        occ_edit = create_memo_reminder("memo-edit", "rem-memo-edit", "读第二章")
        app.agenda_background.advance().unwrap()
        self.assertEqual(self.followup_row(occ_edit)["state"], "pending_initial")
        app.agenda.change_memo(
            self.important, target=target, memo_id="memo-edit", action="edit",
            expected_revision=1, expected_role_revision=binding.revision,
            changes={"body": "改为第三章"},
            operation=self.operation(SCOPE, owner="agenda"), observed_at=self.clock.now(),
        ).unwrap()
        app.contact_schedule.advance()
        await asyncio.sleep(0.03)
        self.assertEqual(self.followup_row(occ_edit)["state"], "cancelled_by_user")
        self.assertEqual(len(self.contact_calls()), 0)
        self.assertIsNone(self.runtime.read_one(
            "SELECT * FROM agenda_dispatches WHERE occurrence_id = ?", (occ_edit,)
        ))

        # 8b. Deleting linked memo while pending_initial -> validate() rejects & cancels without static fallback
        occ_del = create_memo_reminder("memo-del", "rem-memo-del", "买咖啡豆")
        app.agenda_background.advance().unwrap()
        row_del = self.followup_row(occ_del)
        self.assertEqual(row_del["state"], "pending_initial")
        app.agenda.change_memo(
            self.important, target=target, memo_id="memo-del", action="delete",
            expected_revision=1, expected_role_revision=binding.revision,
            operation=self.operation(SCOPE, owner="agenda"), observed_at=self.clock.now(),
        ).unwrap()
        del_marker = {
            "kind": "reminder_due",
            "occurrence_id": occ_del,
            "occurrence_revision": row_del["occurrence_revision"],
            "reminder_id": row_del["reminder_id"],
            "reminder_revision": row_del["reminder_revision"],
            "followup_index": 0,
            "max_followups": row_del["max_followups"],
        }
        with self.assertRaises(TaskError):
            app.reminder_events.validate(origin, del_marker, self.clock.now())
        self.assertEqual(self.followup_row(occ_del)["state"], "cancelled_by_user")
        app.reminder_events.handle_attempt_finished(del_marker, None, at=self.clock.now())
        self.assertEqual(self.followup_row(occ_del)["state"], "cancelled_by_user")
        self.assertIsNone(self.runtime.read_one(
            "SELECT * FROM agenda_dispatches WHERE occurrence_id = ?", (occ_del,)
        ))

        # 8c. Completing linked memo AFTER initial reminder_due fires -> stops follow-up, preserves history read
        occ_done = create_memo_reminder("memo-done", "rem-memo-done", "寄快递")
        await self.tick_and_settle_agenda(app)
        await self.tick_and_wait_contacts(app, expected_contacts=1)
        self.assertEqual(self.followup_row(occ_done)["state"], "active")

        app.agenda.change_memo(
            self.important, target=target, memo_id="memo-done", action="complete",
            expected_revision=1, expected_role_revision=binding.revision,
            operation=self.operation(SCOPE, owner="agenda"), observed_at=self.clock.now(),
        ).unwrap()
        self.advance(app, 12 * 60)
        app.contact_schedule.advance()
        await asyncio.sleep(0.03)
        self.assertEqual(self.followup_row(occ_done)["state"], "cancelled_by_user")
        self.assertEqual(len(self.contact_calls()), 1)

        # Historical BackgroundHistory read must remain valid even after the linked memo completes.
        history_snapshot = app.proactive.history.capture(origin, self.clock.now(), action=GROUP)
        history_items = app.proactive.history.read(history_snapshot, origin, self.clock.now(), action=GROUP)
        self.assertTrue(any("读书备忘" in item["text"] for item in history_items))

    # 9. Calendar reminder revocation, source withdrawal, and state change block voice & follow-ups
    async def test_calendar_reminder_revocation_withdrawal_and_state_change_block_voice_and_followups(self):
        host, app, origin = await self.setup_conversation(
            reminder_persona_voice_enabled=True,
            reminder_followup_enabled=True,
            reminder_followup_interval_minutes=10,
            reminder_followup_max_count=2,
        )

        async def respond(_envelope):
            return answered(json.dumps({"decision": "send", "text": "约好的日程快到点啦。"}, ensure_ascii=False))

        self.model_behavior = respond

        def create_calendar_reminder(event_id: str, src_id: str, title: str):
            now = self.clock.now()
            src = SourceRef(src_id, "test", origin.scope, VersionRef(src_id, 1), now)
            app.messages.sources.publish(
                SourceRecord(src, origin.audience, src_id, f"约定材料 {title}"),
                observed_at=now,
            ).unwrap()
            data = {
                "kind": "role_plan",
                "title": title,
                "detail": title,
                "schedule": json.loads(encode(Schedule(now + timedelta(minutes=10), "Asia/Shanghai"))),
                "duration_minutes": 30,
                "presence": "安排中",
            }
            app.calendar.command(
                origin, identifier=event_id, expected_revision=0, action="create",
                operation_key=f"cal-create-{event_id}", data=data, sources=(src,),
            )
            app.calendar.remind(
                origin, identifier=event_id, expected_revision=1,
                operation_key=f"cal-remind-{event_id}",
            )
            reminder_id = app.calendar.read(origin, event_id)["reminder_id"]
            self.assertTrue(reminder_id.startswith("calendar-reminder-"))
            occ = self.runtime.read_one(
                "SELECT occurrence_id FROM agenda_occurrences WHERE reminder_id = ? AND state != 'cancelled'",
                (reminder_id,),
            )["occurrence_id"]
            self.advance(app, 10 * 60)
            return reminder_id, occ, src

        # 9a. Withdrawing source BEFORE due -> AgendaBackground blocks immediately in agenda_dispatches
        _, occ_pre, src_pre = create_calendar_reminder("cal-pre", "cal-src-pre", "早茶约定")
        with self.runtime.transaction() as connection:
            connection.execute("UPDATE sources SET state = 'revoked' WHERE source_id = ?", (src_pre.source_id,))
            revoke_dependants(self.runtime, src_pre, self.clock.now())
        await self.tick_and_settle_agenda(app)
        pre_dispatch = self.runtime.read_one(
            "SELECT * FROM agenda_dispatches WHERE occurrence_id = ?", (occ_pre,)
        )
        self.assertIsNotNone(pre_dispatch)
        self.assertEqual(pre_dispatch["state"], "blocked")
        self.assertIsNone(self.followup_row(occ_pre))
        self.assertEqual(len(self.contact_calls()), 0)

        # 9b. Withdrawing source AFTER initial reminder_due fires -> blocks follow-up cleanly (0 extra LLM calls)
        _, occ_mid, src_mid = create_calendar_reminder("cal-mid", "cal-src-mid", "午后散步")
        await self.tick_and_settle_agenda(app)
        await self.tick_and_wait_contacts(app, expected_contacts=1)
        self.assertEqual(self.followup_row(occ_mid)["state"], "active")

        with self.runtime.transaction() as connection:
            connection.execute("UPDATE sources SET state = 'revoked' WHERE source_id = ?", (src_mid.source_id,))
            revoke_dependants(self.runtime, src_mid, self.clock.now())
        self.advance(app, 12 * 60)
        app.contact_schedule.advance()
        await asyncio.sleep(0.03)
        self.assertEqual(self.followup_row(occ_mid)["state"], "cancelled_by_user")
        self.assertEqual(len(self.contact_calls()), 1)

        # 9c. Revoking calendar access (calendar_enabled=False) while pending_initial -> validate() rejects without fallback
        _, occ_rev, _ = create_calendar_reminder("cal-rev", "cal-src-rev", "晚间听歌")
        app.agenda_background.advance().unwrap()
        row_rev = self.followup_row(occ_rev)
        self.assertEqual(row_rev["state"], "pending_initial")

        # Disable calendar access in role.state settings so calendar.read fails.
        from companion_v2.role_work.state.management import StateManagement
        state_mgr = StateManagement(app, origin)
        before_state = state_mgr.status(self.core).unwrap()
        state_mgr.command(
            self.core,
            {
                "action": "configure",
                "operation_key": "disable-calendar-for-test",
                "edit_token": before_state["edit_token"],
                "role_edit_token": before_state["role_edit_token"],
                "changes": {"calendar_enabled": False},
            },
        ).unwrap()

        rev_marker = {
            "kind": "reminder_due",
            "occurrence_id": occ_rev,
            "occurrence_revision": row_rev["occurrence_revision"],
            "reminder_id": row_rev["reminder_id"],
            "reminder_revision": row_rev["reminder_revision"],
            "followup_index": 0,
            "max_followups": row_rev["max_followups"],
        }
        with self.assertRaises(TaskError) as err:
            app.reminder_events.validate(origin, rev_marker, self.clock.now())
        self.assertEqual(err.exception.code, "calendar_disabled")
        self.assertEqual(self.followup_row(occ_rev)["state"], "cancelled_by_user")
        app.reminder_events.handle_attempt_finished(rev_marker, None, at=self.clock.now())
        self.assertIsNone(self.runtime.read_one(
            "SELECT * FROM agenda_dispatches WHERE occurrence_id = ?", (occ_rev,)
        ))


if __name__ == "__main__":
    unittest.main()
