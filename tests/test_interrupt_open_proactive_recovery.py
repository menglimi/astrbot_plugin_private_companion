"""Regression tests for completing sent in-flight native turns on interrupt_open."""

from datetime import timedelta
import unittest
from unittest.mock import patch

from companion_v2.conversation.native_turns import NativeConversationTurns, foreground_busy, latest
from companion_v2.conversation.reset import ConversationWindow, reset_window
from companion_v2.execution.models import TaskError, stamp
from companion_v2.identity_policy.models import AuthorizationTier
from tests.multi_host_support import MultiFixture


class InterruptOpenProactiveRecoveryTests(MultiFixture, unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.app = await self.start_host()
        self.observer = self.controller.session.core_reply_observations

    async def prepared(self, *, target="first", identifier="recovery-input", text="今晚早点休息"):
        prepared = (await self.controller.prepare_core_reply(
            self.event(target=target, identifier=identifier, text=text))).unwrap()
        await prepared["native_source_future"]
        context, identity = prepared["context"], self.controller.session.authority.identities
        if not identity.authorize(
            context.actor, scope=context.scope, capability="proactive.contact", observed_at=self.clock.now()
        ).is_success:
            identity.issue_grant(
                grant_id="recovery-proactive-" + context.key,
                subject=context.actor.subject,
                scope=context.scope,
                capability="proactive.contact",
                tier=AuthorizationTier.STANDARD,
                valid_from=self.clock.now(),
                expected_revision=identity.revision,
            )
        return prepared

    async def test_sent_running_private_turn_completes_on_interrupt_open_and_unblocks_proactive(self):
        prepared = await self.prepared(target="first", identifier="sent-running", text="今晚早点休息")
        context, turn_id = prepared["context"], prepared["turn_id"]
        await self.observer.phase(prepared, "running")
        self.clock.advance(timedelta(seconds=2))
        sent_at = self.clock.now()
        await self.observer.output(prepared, "好的，晚安呀", state="send_returned")

        before = latest(self.app.runtime, context.key)
        self.assertEqual(before["generation_state"], "running")
        self.assertEqual(before["last_sent_at"], stamp(sent_at))

        schedule = self.app.contact_schedule
        self.assertEqual(schedule._native_rows(0), ())
        with self.assertRaises(TaskError):
            schedule._origin(context, turn_id, self.clock.now())

        self.clock.advance(timedelta(seconds=5))
        interrupted_at = self.clock.now()
        turns = NativeConversationTurns(self.app.runtime)
        self.assertEqual(turns.interrupt_open(at=interrupted_at), 1)
        self.assertEqual(turns.interrupt_open(at=interrupted_at), 0)

        after = latest(self.app.runtime, context.key)
        self.assertEqual(after["generation_state"], "completed")
        self.assertEqual(after["phase_at"], stamp(interrupted_at))
        self.assertEqual(after["last_sent_at"], stamp(sent_at))

        native_rows = schedule._native_rows(0)
        self.assertEqual([row["turn_id"] for row in native_rows], [turn_id])

        latest_conv = schedule.latest_conversation(context)
        self.assertIsNotNone(latest_conv)
        self.assertEqual(latest_conv["turn_id"], turn_id)
        self.assertEqual(latest_conv["generation_state"], "completed")

        origin, row, event = schedule._origin(context, turn_id, self.clock.now())
        self.assertEqual(origin["batch_id"], turn_id)
        self.assertEqual(row["turn_id"], turn_id)
        self.assertEqual(row["generation_state"], "completed")
        self.assertEqual(event.event_id, prepared["event_id"])

    async def test_unsent_open_turns_with_none_or_empty_last_sent_at_remain_failed(self):
        prepared_none = await self.prepared(target="first", identifier="unsent-none", text="第一条未发送")
        running_empty = await self.prepared(target="second", identifier="unsent-empty", text="第二条未发送")
        await self.observer.phase(running_empty, "running")
        with self.app.runtime.transaction() as connection:
            connection.execute(
                "UPDATE conversation_native_turns SET last_sent_at = '' WHERE turn_id = ?",
                (running_empty["turn_id"],),
            )

        before_none = latest(self.app.runtime, prepared_none["context"].key)
        before_empty = latest(self.app.runtime, running_empty["context"].key)
        self.assertEqual(before_none["generation_state"], "prepared")
        self.assertIsNone(before_none["last_sent_at"])
        self.assertEqual(before_empty["generation_state"], "running")
        self.assertEqual(before_empty["last_sent_at"], "")

        self.clock.advance(timedelta(seconds=3))
        interrupted_at = self.clock.now()
        turns = NativeConversationTurns(self.app.runtime)
        self.assertEqual(turns.interrupt_open(at=interrupted_at), 2)

        after_none = latest(self.app.runtime, prepared_none["context"].key)
        after_empty = latest(self.app.runtime, running_empty["context"].key)
        self.assertEqual(after_none["generation_state"], "failed")
        self.assertEqual(after_none["phase_at"], stamp(interrupted_at))
        self.assertEqual(after_empty["generation_state"], "failed")
        self.assertEqual(after_empty["phase_at"], stamp(interrupted_at))
        self.assertEqual({row["turn_id"] for row in self.app.contact_schedule._native_rows(0)},
                         {prepared_none["turn_id"], running_empty["turn_id"]})

    async def test_incomplete_turn_only_blocks_contact_until_its_foreground_lease_expires(self):
        prepared = await self.prepared(identifier="stale-runner")
        context, turn_id = prepared["context"], prepared["turn_id"]
        await self.observer.phase(prepared, "running")
        schedule = self.app.contact_schedule
        self.assertTrue(foreground_busy(self.app.runtime, context, at=self.clock.now()))
        self.assertEqual(schedule._native_rows(0), ())
        self.clock.advance(timedelta(minutes=11))
        with patch("companion_v2.conversation.native_turns.time") as timer:
            timer.monotonic.return_value = float("inf")
            self.assertFalse(foreground_busy(self.app.runtime, context, at=self.clock.now()))
            self.assertEqual([row["turn_id"] for row in schedule._native_rows(0)], [turn_id])
            origin, row, event = schedule._origin(context, turn_id, self.clock.now())
        self.assertEqual(origin["batch_id"], turn_id)
        self.assertEqual(event.event_id, prepared["event_id"])
        self.assertIsNone(row["last_sent_at"])

    async def test_mixed_batch_returns_total_closed_count(self):
        sent_turn = await self.prepared(target="first", identifier="mixed-sent", text="已发送的对话")
        await self.observer.phase(sent_turn, "running")
        self.clock.advance(timedelta(seconds=1))
        await self.observer.output(sent_turn, "已经回复啦", state="send_returned")

        unsent_turn = await self.prepared(target="second", identifier="mixed-unsent", text="未发送的对话")
        await self.observer.phase(unsent_turn, "running")

        self.clock.advance(timedelta(seconds=2))
        interrupted_at = self.clock.now()
        turns = NativeConversationTurns(self.app.runtime)
        self.assertEqual(turns.interrupt_open(at=interrupted_at), 2)
        self.assertEqual(turns.interrupt_open(at=interrupted_at), 0)

        self.assertEqual(latest(self.app.runtime, sent_turn["context"].key)["generation_state"], "completed")
        self.assertEqual(latest(self.app.runtime, unsent_turn["context"].key)["generation_state"], "failed")

    async def test_reset_window_still_marks_sent_running_turn_as_failed(self):
        prepared = await self.prepared(target="first", identifier="reset-sent-running", text="重置前的对话")
        context = prepared["context"]
        await self.observer.phase(prepared, "running")
        self.clock.advance(timedelta(seconds=1))
        sent_at = self.clock.now()
        await self.observer.output(prepared, "重置前的回复", state="send_returned")

        before = latest(self.app.runtime, context.key)
        self.assertEqual(before["generation_state"], "running")
        self.assertEqual(before["last_sent_at"], stamp(sent_at))

        self.clock.advance(timedelta(seconds=2))
        reset_at = self.clock.now()
        reset_window(
            self.app.runtime,
            ConversationWindow.from_scope(context.scope),
            reset_id="reset-sent-running-id",
            at=reset_at,
        )

        after = latest(self.app.runtime, context.key)
        self.assertEqual(after["generation_state"], "failed")
        self.assertEqual(after["phase_at"], stamp(reset_at))
        self.assertEqual(after["last_sent_at"], stamp(sent_at))


if __name__ == "__main__":
    unittest.main()
