"""Regression tests for P0-B1 (proactive.compose zero uncaught ValueError) and P1-B5 (delivery-only cross-plugin cooldown)."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
import json
import unittest

from companion_v2.configuration.registry import FieldRegistry
from companion_v2.execution.models import stamp
from companion_v2.model_gateway.routing import configuration_fields as model_routing_fields
from companion_v2.proactive.contact_models import ContactIntent
from companion_v2.proactive.models import EvidenceSnapshot, Opportunity, Thought, ThoughtKind
from companion_v2.proactive.prompts import coerce_contact_decision_data, contact_output
from companion_v2.proactive.service import CONTACT_KIND, plan_profile
from companion_v2.proactive.staged_prompts import write_output
from tests.contact_schedule_support import ContactScheduleFixture
from tests.test_role_tool_loop import answered


class ProactiveComposeLenientAndStructuredErrorTests(ContactScheduleFixture, unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        super().setUp()
        self.profiles += (plan_profile("primary", max_output_tokens=120),)
        self.registry = FieldRegistry(
            version="contact-resilience-test.v1",
            fields=model_routing_fields(self.profiles),
        )

    def test_lenient_contact_and_write_output_clean_extra_keys_empty_placeholders_and_self_check(self):
        # Single-stage send with extra keys, empty optional strings, string confidence, malformed self_check,
        # and orphan voice_text must cleanly succeed in tolerate_minor=True mode.
        messy_send = {
            "decision": "Send",
            "text": "刚练完琴手有点酸，你那边忙完了吗？",
            "decision_confidence": "0.86",
            "skip_reason": "",
            "voice_intent": False,
            "voice_text": "",
            "image_subject_mode": "",
            "reaction_intent": "  ",
            "self_check": {"in_character": True, "intrusive_risk": "unknown_risk", "send_decision": "send"},
            "extra_thought": "model added extra commentary field",
            "mood_hint": "calm",
        }
        body, reaction = contact_output(json.dumps(messy_send, ensure_ascii=False), tolerate_minor=True)
        self.assertEqual(body, "刚练完琴手有点酸，你那边忙完了吗？")
        self.assertIsNone(reaction)

        coerced = coerce_contact_decision_data(messy_send)
        self.assertNotIn("extra_thought", coerced)
        self.assertNotIn("skip_reason", coerced)
        self.assertNotIn("voice_text", coerced)
        self.assertNotIn("self_check", coerced)
        self.assertAlmostEqual(coerced["decision_confidence"], 0.86)

        # Explicit skip with model explanation inside text & unknown skip_reason degrades cleanly to skip.
        messy_skip = {
            "decision": "skip",
            "text": "刚才才聊过，现在打扰太频繁了",
            "skip_reason": "too_recent_chat",
            "voice_intent": False,
            "extra_note": "ok",
        }
        self.assertEqual(contact_output(json.dumps(messy_skip, ensure_ascii=False), tolerate_minor=True), (None, None))

        # Two-stage write_output with extra keys including stray "decision": "send" succeeds smoothly.
        messy_write = {
            "decision": "send",
            "text": "窗外天色暗下来了，记得开灯。",
            "voice_intent": "false",
            "voice_text": "",
            "self_check": {"in_character": True, "intrusive_risk": "LOW", "send_decision": "SEND", "reason": "自然"},
            "tone_note": "soft",
        }
        staged = write_output(json.dumps(messy_write, ensure_ascii=False), 0.9, tolerate_minor=True)
        self.assertEqual(staged["decision"], "send")
        self.assertEqual(staged["text"], "窗外天色暗下来了，记得开灯。")
        self.assertNotIn("tone_note", staged)
        self.assertEqual(staged["self_check"]["intrusive_risk"], "low")
        self.assertEqual(staged["self_check"]["send_decision"], "send")

    async def test_proactive_compose_accepts_extra_keys_and_never_raises_unhandled_value_error(self):
        host, _ = await self.scheduled(automatic=False)
        app = host.application
        self.settings(app, {
            "automatic_enabled": True,
            "enable_llm_proactive_persona_judge": False,
            "interval_seconds": 600,
            "idle_seconds": 60,
            "dedup_enabled": False,
            "max_contacts_24h": 8,
            "proactive_closing_grace_minutes": 0,
        }).unwrap()
        self.clock.advance(timedelta(seconds=90))

        # 1. Model outputs valid message with unknown extra keys & empty schema placeholders -> succeeds!
        async def compose_with_extra_keys(_env):
            return answered(json.dumps({
                "decision": "send",
                "text": "刚才听到一首挺舒服的曲子，顺手发你听听。",
                "decision_confidence": 0.9,
                "skip_reason": "",
                "voice_intent": False,
                "voice_text": "",
                "image_subject_mode": "",
                "unexpected_reasoning": "extra field emitted by model",
            }, ensure_ascii=False))

        self.model_behavior = compose_with_extra_keys
        outcome1 = await self.contact(app, self.opportunity("opp-extra-keys"))
        self.assertTrue(outcome1.is_success, outcome1.failure)
        res1 = outcome1.unwrap()
        self.assertEqual(res1.task.state, "succeeded")
        rec1 = app.runtime.read_one("SELECT body, record_json FROM proactive_contacts WHERE task_id = ?", (res1.task.task_id,))
        self.assertIsNotNone(rec1)
        self.assertIn("顺手发你听听", rec1["body"])
        await self.delivery_state(app, res1.task.task_id, "delivered")

        # 2. Truly broken contract (send with empty text) -> fails with structured contact_output_invalid,
        # NEVER bare uncaught ValueError / unhandled_exception!
        async def compose_empty_send(_env):
            return answered(json.dumps({"decision": "send", "text": "   "}, ensure_ascii=False))

        self.model_behavior = compose_empty_send
        outcome2 = await self.contact(app, self.opportunity("opp-empty-send"))
        self.assertTrue(outcome2.is_success, outcome2.failure)
        res2 = outcome2.unwrap()
        self.assertEqual(res2.task.state, "failed")
        self.assertEqual(res2.failure_code, "contact_output_invalid")
        self.assertNotEqual(res2.failure_code, "unhandled_exception")

        # 3. Missing completion.draft -> structured contact_output_invalid (not bare ValueError).
        from unittest.mock import AsyncMock, patch
        from companion_v2.model_gateway.models import ModelCompletion

        with patch.object(
            app.proactive.gateway,
            "generate",
            new=AsyncMock(return_value=ModelCompletion("call-no-draft", None, True)),
        ), patch.object(app.proactive.gateway.ledger, "discard", return_value=None):
            outcome3 = await self.contact(app, self.opportunity("opp-no-draft"))
        self.assertTrue(outcome3.is_success, outcome3.failure)
        res3 = outcome3.unwrap()
        self.assertEqual(res3.task.state, "failed")
        self.assertEqual(res3.failure_code, "contact_output_invalid")
        self.assertNotEqual(res3.failure_code, "unhandled_exception")

        # 4. Two-stage compose (plan + write): Stage 2 extra keys succeed; Stage 2 empty text fails structured.
        stage_calls = {"count": 0}

        async def staged_compose_extra(_env):
            stage_calls["count"] += 1
            if _env.original.output_format == "proactive_plan":
                return answered(json.dumps({
                    "decision": "send",
                    "decision_confidence": 0.9,
                    "angle": "聊聊天气和近况",
                    "facts": ["刚聊过天"],
                    "avoid": ["催促"],
                }, ensure_ascii=False))
            return answered(json.dumps({
                "decision": "send",
                "text": "今晚风挺凉的，出门记得带外套。",
                "voice_intent": False,
                "voice_text": "",
                "extra_writer_note": "should be ignored leniently",
            }, ensure_ascii=False))

        self.settings(app, {"generation_mode": "two_stage"}).unwrap()
        self.model_behavior = staged_compose_extra
        outcome4 = await self.contact(app, self.opportunity("opp-staged-extra"))
        self.assertTrue(outcome4.is_success, outcome4.failure)
        res4 = outcome4.unwrap()
        self.assertEqual(res4.task.state, "succeeded")
        await self.delivery_state(app, res4.task.task_id, "delivered")

        async def staged_compose_bad_write(_env):
            if _env.original.output_format == "proactive_plan":
                return answered(json.dumps({
                    "decision": "send",
                    "decision_confidence": 0.9,
                    "angle": "聊聊天气",
                    "facts": ["天气变凉"],
                    "avoid": ["生硬"],
                }, ensure_ascii=False))
            return answered(json.dumps({"text": "   "}, ensure_ascii=False))

        self.model_behavior = staged_compose_bad_write
        outcome5 = await self.contact(app, self.opportunity("opp-staged-bad-write"))
        self.assertTrue(outcome5.is_success, outcome5.failure)
        res5 = outcome5.unwrap()
        self.assertEqual(res5.task.state, "failed")
        self.assertEqual(res5.failure_code, "contact_output_invalid")
        self.assertNotEqual(res5.failure_code, "unhandled_exception")


class ProactiveDeliveryOnlyCooldownTests(ContactScheduleFixture, unittest.IsolatedAsyncioTestCase):
    async def test_failed_cancelled_skipped_and_undelivered_contacts_never_block_external_share_cooldown(self):
        host, _ = await self.scheduled(automatic=False)
        app = host.application
        context = self.contact_context()
        self.settings(app, {
            "automatic_enabled": True,
            "enable_llm_proactive_persona_judge": False,
            "interval_seconds": 3600,
            "idle_seconds": 60,
            "dedup_enabled": False,
            "max_contacts_24h": 8,
            "proactive_closing_grace_minutes": 0,
        }).unwrap()
        self.clock.advance(timedelta(seconds=90))
        row = app.contact_schedule.latest_conversation(context)
        origin, _batch, event = app.contact_schedule._origin(context, row["batch_id"], self.clock.now())

        def _make_video_share_args(tag: str):
            now = self.clock.now()
            opp = Opportunity(f"video-share-{tag}", context.scope, now, now + timedelta(minutes=5))
            intent = ContactIntent(
                "chat",
                Thought(
                    f"video-thought-{tag}",
                    opp,
                    ThoughtKind.CONVERSATION,
                    "刷到一个有趣视频想顺手分享",
                    EvidenceSnapshot(context.scope, now, (event.source,)),
                    1.0,
                ),
            )
            return opp, (intent,), dict(origin), row["role_instruction"]

        # Case A: Previous proactive.compose FAILED (crashed / contract error) 2 minutes ago.
        async def compose_fail(_env):
            return answered(json.dumps({"decision": "send", "text": ""}, ensure_ascii=False))

        self.model_behavior = compose_fail
        failed_res = (await self.contact(app, self.opportunity("opp-crashed"))).unwrap()
        self.assertEqual(failed_res.task.state, "failed")
        self.assertEqual(failed_res.failure_code, "contact_output_invalid")

        # Also seed cancelled and expired tasks in execution_tasks inside the cooldown window.
        now_ts = stamp(self.clock.now())
        with app.runtime.transaction() as conn:
            for state_name in ("cancelled", "expired", "dead_letter"):
                conn.execute(
                    """INSERT INTO execution_tasks(
                           task_id, origin_key, kind, lane, dedupe_key, request_hash, revision,
                           state, generation, attempt_no, attempt_id, next_run_at, deadline_at,
                           created_at, updated_at, record_json
                       ) VALUES (?, ?, ?, 'background', ?, 'h', 1, ?, 1, 1, NULL, ?, ?, ?, ?, '{}')""",
                    (f"task-{state_name}", context.key, CONTACT_KIND, f"d-{state_name}",
                     state_name, now_ts, now_ts, now_ts, now_ts),
                )

        # Advance 2 minutes (well inside 3600s cooldown) -> cooldown MUST NOT block!
        self.clock.advance(timedelta(minutes=2))
        self.assertFalse(app.proactive.recent_contact_cooldown_blocking(context, self.clock.now(), timedelta(hours=1)))
        self.assertFalse(app.proactive.recent_contact_cooldown_blocking(
            context, self.clock.now(), timedelta(hours=1), include_skips=True,
        ))

        # Case B: Previous compose succeeded as "send", but its background delivery FAILED -> MUST NOT block!
        async def compose_ok(_env):
            return answered(json.dumps({"decision": "send", "text": "刚刷到一个钢琴改编视频。"}, ensure_ascii=False))

        async def fail_send(envelope):
            return self.receipt(envelope, "not_sent")

        self.model_behavior = compose_ok
        self.send_behavior = fail_send
        undelivered_res = (await self.contact(app, self.opportunity("opp-delivery-failed"))).unwrap()
        self.assertEqual(undelivered_res.task.state, "succeeded")
        await self.delivery_state(app, undelivered_res.task.task_id, "failed")
        self.send_behavior = None

        self.clock.advance(timedelta(minutes=2))
        self.assertFalse(app.proactive.recent_contact_cooldown_blocking(context, self.clock.now(), timedelta(hours=1)))

        # External video_watch-style proactive.contact call MUST SUCCEED (NOT contact_recent_cooldown)!
        opp_share, intents_share, share_origin, share_role = _make_video_share_args("after-failures")
        share_out = await app.proactive.contact(
            context,
            opp_share,
            intents_share,
            role_instruction=share_role,
            selection_seed="video-share-seed-1",
            automatic_origin=share_origin,
        )
        self.assertTrue(share_out.is_success, share_out.failure)
        share_task = share_out.unwrap().task
        self.assertEqual(share_task.state, "succeeded")

        # Case C: Once that contact IS ACTUALLY CONFIRMED DELIVERED, cooldown activates immediately!
        await self.delivery_state(app, share_task.task_id, "delivered")
        self.clock.advance(timedelta(minutes=2))
        self.assertTrue(app.proactive.recent_contact_cooldown_blocking(context, self.clock.now(), timedelta(hours=1)))

        opp_blocked, intents_blocked, blocked_origin, blocked_role = _make_video_share_args("after-delivered")
        blocked_out = await app.proactive.contact(
            context,
            opp_blocked,
            intents_blocked,
            role_instruction=blocked_role,
            selection_seed="video-share-seed-2",
            automatic_origin=blocked_origin,
        )
        self.assertFalse(blocked_out.is_success)
        self.assertEqual(blocked_out.failure.code, "contact_recent_cooldown")

        # Once the cooldown window elapses after delivered_at, sharing is unblocked again.
        self.clock.advance(timedelta(hours=1))
        self.assertFalse(app.proactive.recent_contact_cooldown_blocking(context, self.clock.now(), timedelta(hours=1)))


if __name__ == "__main__":
    unittest.main()
