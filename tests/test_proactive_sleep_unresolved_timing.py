"""Tests for aligned proactive sleep gating, bounded unresolved_contacts, and split recent_timing."""

from datetime import datetime, timedelta, timezone
import unittest

from companion_v2.conversation.reset import ConversationWindow
from companion_v2.delivery.history import RESET_UNRESOLVED_GRACE, UNRESOLVED_LOOKBACK
from companion_v2.proactive.prompts import _recent_timing
from companion_v2.role_work.life import configuration as life_configuration
from companion_v2.role_work.life import rest_gate
from companion_v2.role_work.life.configuration import LifeConfigurationOwner
from tests.contact_schedule_support import ContactScheduleFixture


class RecentTimingSplitTests(unittest.TestCase):
    def test_separates_real_dialogue_recency_from_proactive_send_recency(self):
        now = datetime(2026, 11, 28, 11, 48, tzinfo=timezone.utc)
        dialogue = (
            {"role": "user", "received_at": "2026-11-28T09:40:00+00:00", "text": "吃完早饭啦"},
            {"role": "assistant", "delivered_at": "2026-11-28T09:45:00+00:00", "text": "那我去晒被子啦"},
        )
        history = (
            {"owner": "proactive.contact", "delivered_at": "2026-11-28T11:46:00+00:00", "text": "准备晾第二趟"},
        )
        timing = _recent_timing(dialogue, history, None, now)
        self.assertIsNotNone(timing)
        # Combined backward-compatible fields still reflect the most recent message overall.
        self.assertEqual(timing["latest_message_role"], "assistant")
        self.assertEqual(timing["minutes_since_latest_message"], 2)
        # Real dialogue vs proactive send are now cleanly separated.
        self.assertEqual(timing["latest_dialogue_role"], "assistant")
        self.assertEqual(timing["latest_dialogue_at"], "2026-11-28T09:45:00+00:00")
        self.assertEqual(timing["minutes_since_latest_dialogue"], 123)
        self.assertEqual(timing["latest_user_message_at"], "2026-11-28T09:40:00+00:00")
        self.assertEqual(timing["minutes_since_latest_user_message"], 128)
        self.assertEqual(timing["latest_proactive_at"], "2026-11-28T11:46:00+00:00")
        self.assertEqual(timing["minutes_since_latest_proactive"], 2)

    def test_last_reply_updates_dialogue_recency_without_polluting_proactive_recency(self):
        now = datetime(2026, 11, 28, 10, 0, tzinfo=timezone.utc)
        timing = _recent_timing(
            (),
            (),
            {"delivered_at": "2026-11-28T09:50:00+00:00", "text": "刚刚聊过"},
            now,
        )
        self.assertEqual(timing["latest_dialogue_at"], "2026-11-28T09:50:00+00:00")
        self.assertEqual(timing["minutes_since_latest_dialogue"], 10)
        self.assertIsNone(timing["latest_user_message_at"])
        self.assertIsNone(timing["latest_proactive_at"])
        self.assertIsNone(timing["minutes_since_latest_proactive"])


class SleepHoldAndUnresolvedContactTests(ContactScheduleFixture, unittest.IsolatedAsyncioTestCase):
    async def test_sleep_hold_defers_proactive_during_active_sleep_even_when_rest_reply_simulation_is_off(self):
        host, _ = await self.scheduled()
        app = host.application
        context = self.contact_context()
        owner = LifeConfigurationOwner(app.runtime)
        target = life_configuration.target_for(context)
        fields = life_configuration.configuration_fields()
        snapshot = owner.read(target, fields)
        owner.write(target, fields, changes={
            life_configuration.GROUP + ".enable_rest_reply_simulation": False,
            life_configuration.GROUP + ".rest_reply_awake_grace_minutes": 30,
        }, reset=(), expected_revision=snapshot.revision, observed_at=self.clock.now())
        self.grant(context.actor, context.scope, "role.life.run")
        self.grant(context.actor, context.scope, "role.life.read")
        routine = app.life_runtime.bind(context, "原角色人格提示")
        sleep = routine.start_sleep("active-sleep-without-rest-sim", 30)
        now = self.clock.now()
        wake_at = now + timedelta(minutes=30)

        # Discretionary proactive contact defers until wake_at while actively sleeping.
        self.assertEqual(app.contact_schedule._sleep_hold(context, {}, now), wake_at)
        for marker in ("reality_location_event", "weather_event", "news_event", "meal_event"):
            self.assertEqual(app.contact_schedule._sleep_hold(context, {marker: {}}, now), wake_at)
        self.assertIsNone(app.contact_schedule._sleep_hold(context, {"official_alert_event": {}}, now))
        # Commitments and explicit insomnia greetings stay exempt.
        self.assertIsNone(app.contact_schedule._sleep_hold(
            context, {"calendar_event": {"kind": "commitment"}}, now))
        self.assertIsNone(app.contact_schedule._sleep_hold(
            context, {"greeting_event": {"kind": "insomnia_night"}}, now))
        # Once the sleep receipt expires, proactive immediately resumes.
        self.assertIsNone(app.contact_schedule._sleep_hold(context, {}, wake_at))
        # User awake-grace also clears the hold for this sleep episode.
        settings = rest_gate.read_settings(app.runtime, context)
        rest_gate.save(app.runtime, context, rest_gate.mark_awake(
            rest_gate.document(app.runtime, context), now=now, settings=settings, sleep=sleep.activity_id))
        self.assertIsNone(app.contact_schedule._sleep_hold(context, {}, now))

    async def test_stale_unknown_delivery_expires_and_window_reset_clears_old_unknowns(self):
        app = await self.enabled()
        self.settings(app, {"dedup_enabled": False}).unwrap()

        async def unknown(envelope):
            return self.receipt(envelope, "unknown")

        self.send_behavior = unknown
        task = (await self.contact(app, self.opportunity("zombie-unknown"))).unwrap().task
        await self.delivery_state(app, task.task_id, "unknown")
        context = self.contact_context()

        # Freshly dispatched unknown delivery still reports unresolved_contacts = 1.
        self.assertEqual(app.background_history.interaction(context, self.clock.now())["unresolved_contacts"], 1)

        # After a window reset, the just-dispatched send stays visible during wire drain,
        # then drops to 0 once RESET_UNRESOLVED_GRACE has elapsed.
        app.reset_conversation_window(ConversationWindow.from_scope(context.scope), reset_id="reset-grace").unwrap()
        self.assertEqual(app.background_history.interaction(context, self.clock.now())["unresolved_contacts"], 1)
        self.clock.advance(RESET_UNRESOLVED_GRACE + timedelta(seconds=1))
        self.assertEqual(app.background_history.interaction(context, self.clock.now())["unresolved_contacts"], 0)

        # Even without any window reset, an unknown delivery older than UNRESOLVED_LOOKBACK expires cleanly.
        task2 = (await self.contact(app, self.opportunity("zombie-unknown-ttl"))).unwrap().task
        await self.delivery_state(app, task2.task_id, "unknown")
        self.assertEqual(app.background_history.interaction(context, self.clock.now())["unresolved_contacts"], 1)
        self.clock.advance(UNRESOLVED_LOOKBACK + timedelta(seconds=1))
        self.assertEqual(app.background_history.interaction(context, self.clock.now())["unresolved_contacts"], 0)


if __name__ == "__main__":
    unittest.main()
