"""Unit tests for post-reply cooldown reset, live tier slowdown, burst quota fairness, and model_usage_unknown resilience."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
import unittest
from unittest.mock import AsyncMock, patch

from companion_v2.execution.models import TaskError
from companion_v2.proactive import rhythm
from companion_v2.proactive.configuration import DEFAULT_HOUR_CURVE, GROUP
from companion_v2.proactive.preferences import ContactPreferences
from tests.contact_schedule_support import ContactScheduleFixture
from tests.test_role_tool_loop import answered


def _prefs(**overrides) -> ContactPreferences:
    values = {
        "proactive_hour_activity_enabled": False,
        "proactive_hour_activity_curve": DEFAULT_HOUR_CURVE,
        "quiet_timezone": "Asia/Shanghai",
        "proactive_intensity_preset": "custom",
        "interval_seconds": 7200,
        "idle_seconds": 600,
        "enable_proactive_burst": True,
        "proactive_burst_max_messages": 2,
        "proactive_intensity_body_chars": 0,
        "proactive_burst_gap_min_seconds": 45,
        "proactive_burst_gap_max_seconds": 180,
        "unanswered_slowdown_start": 1,
        "unanswered_max_interval_multiplier": 2.2,
        "proactive_closing_contacts_threshold": 3,
        "proactive_closing_grace_minutes": 45,
        "contact_followup_after_minutes": 45,
        "contact_followup_cooldown_minutes": 180,
    }
    values.update(overrides)
    return ContactPreferences(None, values, datetime(2026, 12, 29, 12, 0, tzinfo=timezone.utc))


class ProactiveLivePresetAndSkipCapTests(unittest.TestCase):
    def test_live_preset_preserves_flat_unanswered_curve_and_higher_closing_threshold(self):
        live = _prefs(proactive_intensity_preset="live")
        # 7200 * 0.2 = 1440s; live ignores unanswered slowdown for 1..5 rounds and caps at 1.15x.
        self.assertEqual(rhythm.base_interval_seconds(live), 1440)
        self.assertEqual(rhythm.interval_seconds(live, unanswered=0), 1440)
        self.assertEqual(rhythm.interval_seconds(live, unanswered=1), 1440)
        self.assertEqual(rhythm.interval_seconds(live, unanswered=5), 1440)
        self.assertLessEqual(rhythm.interval_seconds(live, unanswered=8), int(7200 * 1.15 * 0.2) + 1)
        # Skip cooldown is capped at 10m (600s) instead of locking out the full 24m base interval.
        self.assertEqual(rhythm.skip_cooldown_seconds(live), 600)

        # Closing hold waits until live preset's closing_threshold=6 rather than freezing at 3.
        now = datetime(2026, 12, 29, 12, 10, tzinfo=timezone.utc)
        last_contact = {"created_at": now - timedelta(minutes=5)}
        held_3 = rhythm.ContactRhythm(None).closing_hold(
            live, now, interaction={"contacts_since_last_input": 3}, last_contact=last_contact,
        )
        self.assertIsNone(held_3)
        held_6 = rhythm.ContactRhythm(None).closing_hold(
            live, now, interaction={"contacts_since_last_input": 6}, last_contact=last_contact,
        )
        self.assertIsNotNone(held_6)

    def test_high_private_scales_followup_windows_and_slowdown_gracefully(self):
        hp = _prefs(proactive_intensity_preset="high_private", interval_seconds=2400)
        # Base = 1200s (20m); unanswered=1..2 does not slow down yet.
        self.assertEqual(rhythm.interval_seconds(hp, unanswered=1), 1200)
        self.assertEqual(rhythm.interval_seconds(hp, unanswered=2), 1200)
        self.assertLessEqual(rhythm.interval_seconds(hp, unanswered=6), int(2400 * 1.45 * 0.5) + 1)
        self.assertEqual(rhythm.followup_after_minutes(hp), 20)
        self.assertEqual(rhythm.followup_cooldown_minutes(hp), 63)


class ProactiveCooldownResetBurstQuotaAndModelResilienceTests(
    ContactScheduleFixture, unittest.IsolatedAsyncioTestCase
):
    async def test_user_reply_immediately_clears_proactive_cooldown_and_skip_caps_at_10m(self):
        host, _ = await self.scheduled(automatic=False)
        app = host.application
        context = self.contact_context()
        self.settings(app, {
            "automatic_enabled": True,
            "interval_seconds": 3600,
            "idle_seconds": 60,
            "dedup_enabled": False,
            "max_contacts_24h": 10,
            "proactive_closing_grace_minutes": 0,
        }).unwrap()
        self.clock.advance(timedelta(seconds=90))

        # 1. Deliver a proactive contact -> inside 60m cooldown it blocks.
        t1 = (await self.contact(app, self.opportunity("cd-send-1"))).unwrap().task
        await self.delivery_state(app, t1.task_id, "delivered")
        self.clock.advance(timedelta(minutes=5))
        self.assertTrue(
            app.proactive.recent_contact_cooldown_blocking(context, self.clock.now(), timedelta(hours=1))
        )

        # 2. User sends a new reply -> stale proactive cooldown clears IMMEDIATELY!
        reply_batch = host.receive(self.event("user-bicker-reply", text="不理你了，懒得说了")).unwrap()
        await self.done(app, reply_batch)
        self.clock.advance(timedelta(minutes=2))
        self.assertFalse(
            app.proactive.recent_contact_cooldown_blocking(context, self.clock.now(), timedelta(hours=1))
        )

        # 3. A clean model skip cools for <= 10m (skip_cooldown), not the full 60m base interval!
        async def _skip(_env):
            return answered(json.dumps({"decision": "skip", "text": "", "skip_reason": "no_natural_opening"}))

        self.model_behavior = _skip
        skip_task = (await self.contact(app, self.opportunity("cd-clean-skip"))).unwrap().task
        self.assertEqual(skip_task.state, "succeeded")

        self.clock.advance(timedelta(minutes=5))
        self.assertTrue(
            app.proactive.recent_contact_cooldown_blocking(
                context, self.clock.now(), timedelta(hours=1),
                include_skips=True, skip_cooldown=timedelta(minutes=10),
            )
        )
        # At +11m (> 10m cap, still << 60m base interval) skip cooldown is gone!
        self.clock.advance(timedelta(minutes=6))
        self.assertFalse(
            app.proactive.recent_contact_cooldown_blocking(
                context, self.clock.now(), timedelta(hours=1),
                include_skips=True, skip_cooldown=timedelta(minutes=10),
            )
        )

    async def test_burst_continuation_does_not_double_charge_24h_quota_or_unanswered_rounds(self):
        host, _ = await self.scheduled()
        app = host.application
        context = self.contact_context()
        self.settings(app, {
            "enable_proactive_burst": True,
            "proactive_burst_max_messages": 2,
            "proactive_burst_gap_min_seconds": 60,
            "proactive_burst_gap_max_seconds": 60,
            "proactive_closing_contacts_threshold": 5,
            "proactive_closing_grace_minutes": 0,
            "max_contacts_24h": 2,
            "dedup_enabled": False,
            **{p + ".enabled": False for p in ("affection", "care", "play", "repair", "invitation")},
        }).unwrap()
        self.advance(app, 60)
        await self.automatic_delivery(app, count=1)
        self.advance(app, 70)
        await self.automatic_delivery(app, count=2)

        contacts = self.contacts(app)
        self.assertEqual(len(contacts), 2)
        second_doc = json.loads(contacts[1]["record_json"])
        self.assertEqual(second_doc["burst_round_origin_id"], contacts[0]["contact_id"])

        prefs = self.preferences(app)
        usage = app.proactive.budget.delivery_usage(context, prefs, self.clock.now())["session"]
        self.assertEqual(usage["delivered"], 1)
        self.assertEqual(usage["used"], 1)

        interaction = app.background_history.interaction(context, self.clock.now(), action=GROUP)
        self.assertEqual(interaction["contacts_since_last_input"], 2)
        self.assertEqual(interaction["unanswered_rounds_since_last_input"], 1)

    async def test_automatic_compose_model_usage_unknown_degrades_cleanly_without_worker_error_or_cooldown(self):
        host, batch_id = await self.scheduled(automatic=False)
        app = host.application
        context = self.contact_context()
        self.settings(app, {
            "automatic_enabled": True,
            "interval_seconds": 600,
            "idle_seconds": 60,
            "dedup_enabled": False,
            "max_contacts_24h": 8,
            "proactive_closing_grace_minutes": 0,
        }).unwrap()
        self.clock.advance(timedelta(seconds=90))
        origin, batch, event = app.contact_schedule._origin(context, batch_id, self.clock.now())
        opp = self.opportunity("opp-usage-unknown")
        intent = self.intent(opp, purpose="chat", sources=(event.source,))

        with patch.object(
            app.proactive.gateway,
            "generate",
            new=AsyncMock(side_effect=TaskError(
                "model_usage_unknown",
                "provider processing is unknown; no fallback was dispatched",
                details={"provider": "mock-oai/chat-model", "upstream_error_type": "TypeError"},
            )),
        ):
            outcome = await app.proactive.contact(
                context, opp, (intent,),
                role_instruction=batch["role_instruction"],
                selection_seed="seed-usage-unknown",
                automatic_origin=origin,
            )

        self.assertTrue(outcome.is_success, outcome.failure)
        run_res = outcome.unwrap()
        self.assertEqual(run_res.task.state, "succeeded")
        self.assertIsNone(run_res.failure_code)

        saved = app.runtime.read_one(
            "SELECT record_json FROM proactive_contacts WHERE task_id = ?", (run_res.task.task_id,),
        )
        self.assertIsNotNone(saved)
        doc = json.loads(saved["record_json"])
        self.assertEqual(doc["decision"], "skip")
        self.assertEqual(doc["skip_reason"], "model_usage_unknown")
        self.assertTrue(doc["transient_model_failure"])

        # Transient model skip MUST NOT put the window into skip cooldown!
        self.clock.advance(timedelta(minutes=1))
        self.assertFalse(
            app.proactive.recent_contact_cooldown_blocking(
                context, self.clock.now(), timedelta(hours=1),
                include_skips=True, skip_cooldown=timedelta(minutes=10),
            )
        )


if __name__ == "__main__":
    unittest.main()
