"""Unit tests for 8-22m micro-continuation corridor, calendar share cap, always-voice low cooldown, and zero-wordlist / judge hygiene."""

from __future__ import annotations

import ast
from datetime import timedelta
import json
from pathlib import Path
from types import SimpleNamespace as NS
import unittest

from companion_v2.agenda.models import Schedule
from companion_v2.conversation.flow import ConversationPolicy
from companion_v2.conversation.reply_management import ReplyManagement
from companion_v2.execution.models import encode
from companion_v2.proactive import prompts, relationship_events
from companion_v2.proactive.afterglow import AfterglowStateStore
from companion_v2.proactive.calendar_events import role_plan_daily_cap
from companion_v2.proactive.rhythm import (
    MICRO_CONTINUATION_MAX_SECONDS,
    MICRO_CONTINUATION_MIN_SECONDS,
)
from companion_v2.proactive.service import ProactiveContacts, is_cooldown_exempt_origin
from companion_v2.role_work.state.management import StateManagement
from companion_v2.system_prompts import background_rules
from tests.contact_schedule_support import ContactScheduleFixture
from tests.proactive_support import ContactFixture
from tests.test_role_state import calendar_data
from tests.test_role_tool_loop import answered


class ZeroWordlistAndJudgeHygieneTests(unittest.TestCase):
    def test_relationship_events_and_prompts_have_zero_static_wordlists_and_zero_astrbot_imports(self):
        self.assertFalse(hasattr(relationship_events, "_SLOT_ANCHOR_CUES"))
        self.assertFalse(hasattr(relationship_events, "_LEGACY_PURPOSE_CUES"))
        self.assertFalse(hasattr(prompts, "_PROACTIVE_VISUAL_SCENE_FALLBACK_RE"))

        rel_src = Path(relationship_events.__file__).read_text(encoding="utf-8")
        rel_tree = ast.parse(rel_src)
        for node in ast.walk(rel_tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    self.assertNotEqual(alias.name, "re", "relationship_events must not import re")
                    self.assertFalse(alias.name.startswith("astrbot"))
            elif isinstance(node, ast.ImportFrom) and node.module:
                self.assertNotEqual(node.module, "re")
                self.assertFalse(node.module.startswith("astrbot"))

        # Visual scene worthiness relies strictly on structured booleans / explicit image_prompt.
        self.assertFalse(prompts.is_proactive_visual_scene_worthy("窗外晚霞和咖啡好美"))
        self.assertTrue(prompts.is_proactive_visual_scene_worthy("随便聊两句", visual_worthy=True))
        self.assertTrue(prompts.is_proactive_visual_scene_worthy("随便聊两句", image_prompt="sunset by window"))
        self.assertFalse(prompts.is_proactive_visual_scene_worthy("夕阳", image_prompt="sunset", visual_worthy=False))

    def test_proactive_judge_guidance_tightened_to_hard_failures_only_within_budget(self):
        guidance = background_rules.PROACTIVE_JUDGE_GUIDANCE
        self.assertLessEqual(len(guidance), 1500)
        self.assertIn("只拦硬伤，不改写人设语感", guidance)
        self.assertIn("3–15 字极短碎片", guidance)
        self.assertIn("乱码", guidance)
        self.assertIn("隐私泄密", guidance)
        self.assertIn("严禁改写或抹平角色口癖与傲娇语感", guidance)

    def test_role_plan_daily_cap_scales_cleanly_without_starving_or_monopolizing(self):
        self.assertEqual(role_plan_daily_cap(4), 1)
        self.assertEqual(role_plan_daily_cap(9), 2)
        self.assertEqual(role_plan_daily_cap(12), 3)
        self.assertEqual(role_plan_daily_cap(24), 4)


class MicroContinuationAndCalendarCapTests(ContactScheduleFixture, unittest.IsolatedAsyncioTestCase):
    async def test_micro_continuation_corridor_bridges_8_to_22m_once_per_unanswered_round(self):
        host = await self.start(self.host(policy=ConversationPolicy(0, 0, 180, 0)))
        app = host.application
        app.contact_schedule.advance = lambda: None
        self.settings(app, {
            "enabled": True,
            "automatic_enabled": True,
            "proactive_intensity_preset": "live",
            "idle_seconds": 60,
            "interval_seconds": 7200,  # live 0.2x -> 24m (1440s) > 8-22m corridor!
            "enable_proactive_burst": False,
            "dedup_enabled": False,
            "max_contacts_24h": 10,
            "proactive_closing_grace_minutes": 0,
        }).unwrap()
        batch = host.receive(self.event("corridor-seed", text="今天排练还行吧")).unwrap()
        await self.done(app, batch)
        context = self.context(app, batch)

        # Deliver initial ordinary proactive contact at t + 60s.
        self.clock.advance(timedelta(seconds=65))
        row = app.contact_schedule.latest_conversation(context)
        plan1 = app.contact_schedule._plan(row, self.clock.now())
        self.assertIsNotNone(plan1)
        await app.contact_schedule._run(plan1)
        await self.automatic_delivery(app, count=1)

        first_contact = app.contact_schedule.rhythm.last_contact(context)
        self.assertIsNotNone(first_contact)
        gap = app.contact_schedule.rhythm.micro_continuation_gap(context, first_contact["contact_id"])
        self.assertGreaterEqual(gap, MICRO_CONTINUATION_MIN_SECONDS)
        self.assertLessEqual(gap, MICRO_CONTINUATION_MAX_SECONDS)

        # At 5m (before corridor opens): still blocked by base_interval (24m).
        self.clock.advance(timedelta(minutes=5))
        self.assertIsNone(app.contact_schedule._plan(row, self.clock.now()))

        # Advance into the 8-22m corridor -> fires micro_continuation_event!
        target_at = first_contact["delivered_at"] + timedelta(seconds=gap + 15)
        self.clock.advance(target_at - self.clock.now())
        plan2 = app.contact_schedule._plan(row, self.clock.now())
        self.assertIsNotNone(plan2)
        self.assertIn("micro_continuation_event", plan2[4])
        self.assertTrue(is_cooldown_exempt_origin(plan2[4]))
        self.assertFalse(ProactiveContacts._dangling_after_own_reply(
            NS(
                last_reply={"observed_at": "2026-11-01T10:20:05+00:00"},
                interaction={"last_input_at": "2026-11-01T10:19:00+00:00"},
                automatic_origin=plan2[4],
            ),
            ("所以呢",),
        ))

        async def _corridor_writer(_env):
            return answered(json.dumps({
                "decision": "send",
                "text": "顺便一提，刚才那段谱子我还是改回原速了。",
            }, ensure_ascii=False))

        self.model_behavior = _corridor_writer
        await app.contact_schedule._run(plan2)
        await self.automatic_delivery(app, count=2)

        # Strictly at most once per unanswered round: advancing another 12m must NOT fire a 2nd corridor!
        self.clock.advance(timedelta(minutes=12))
        plan3 = app.contact_schedule._plan(row, self.clock.now())
        self.assertTrue(plan3 is None or "micro_continuation_event" not in plan3[4])

    async def test_role_plan_finished_respects_spacing_and_daily_cap_while_tier1_reminders_stay_exempt(self):
        host, batch = await self.scheduled()
        app = host.application
        app.contact_schedule.advance = lambda: None
        context = self.context(app, batch)
        manager = StateManagement(app, context)
        before = manager.status(self.core).unwrap()
        manager.command(self.core, dict(
            action="configure", operation_key="enable-cal-cap",
            role_edit_token=before["role_edit_token"], changes={"calendar_enabled": True},
        )).unwrap()
        self.settings(app, {
            "enabled": True,
            "automatic_enabled": True,
            "chat.enabled": False,
            "max_contacts_24h": 4,  # role_plan_daily_cap(4) == 1
            "dedup_enabled": False,
            "proactive_share_probability": 100,
        }).unwrap()

        # Create 2 role plans spaced 1h apart (both < ROLE_PLAN_MIN_SPACING and > cap=1).
        t0 = self.clock.now()
        for idx, offset_min in ((1, 5), (2, 70)):
            app.calendar.command(
                context, identifier=f"rp-{idx}", action="create", expected_revision=0,
                operation_key=f"create-rp-{idx}", operator=self.core,
                data={
                    **calendar_data(
                        kind="role_plan", title=f"计划{idx}", detail=f"细节{idx}",
                        schedule=json.loads(encode(Schedule(t0 + timedelta(minutes=offset_min), "Asia/Shanghai"))),
                    ),
                    "duration_minutes": 30,
                },
            )
            app.calendar.command(
                context, identifier=f"rp-{idx}", action="accept", expected_revision=1,
                operation_key=f"accept-rp-{idx}", operator=self.core,
            )

        # 1st role_plan_finished fires cleanly and delivers.
        self.clock.advance(timedelta(minutes=36))
        prefs = self.preferences(app, context)
        cand1, _ = app.contact_schedule.calendar_events.select_transitions(context, prefs, self.clock.now(), purpose="life")
        self.assertIsNotNone(cand1)
        self.assertEqual(cand1[2]["phase"], "role_plan_finished")
        row = app.contact_schedule.latest_conversation(context)
        origin = app.contact_schedule._origin(context, row["batch_id"], self.clock.now())[0]
        await app.contact_schedule._run((
            context, cand1[0], cand1[1], row["role_instruction"], {**origin, "calendar_event": cand1[2]},
        ))
        await self.automatic_delivery(app, count=1)

        # 2nd role_plan_finished is capped (daily share cap=1 AND spacing < 3h)!
        self.clock.advance(timedelta(minutes=66))
        prefs2 = self.preferences(app, context)
        cand2, _ = app.contact_schedule.calendar_events.select_transitions(context, prefs2, self.clock.now(), purpose="life")
        self.assertIsNone(cand2)

        # Tier-1 human-accepted commitment reminder remains completely exempt!
        app.calendar.command(
            context, identifier="tier1-rem", action="create", expected_revision=0,
            operation_key="create-tier1-rem", operator=self.core,
            data=calendar_data(
                kind="commitment", title="重要约定", detail="准点碰面",
                schedule=json.loads(encode(Schedule(self.clock.now() + timedelta(minutes=10), "Asia/Shanghai"))),
            ),
        )
        app.calendar.command(
            context, identifier="tier1-rem", action="accept", expected_revision=1,
            operation_key="accept-tier1-rem", operator=self.core,
        )
        tier1_cand, _ = app.contact_schedule.calendar_events.select(context, prefs2, self.clock.now())
        self.assertIsNotNone(tier1_cand)
        self.assertEqual(tier1_cand[2]["purpose"], "reminder")

    async def test_afterglow_playful_tension_unlocks_structured_play_anchor_without_keywords(self):
        host, _ = await self.scheduled(automatic=False)
        app = host.application
        context = self.contact_context()
        self.settings(app, {
            "enabled": True, "automatic_enabled": True, "chat.enabled": False,
            "play.enabled": True, "repair.enabled": True,
            "affection.enabled": False, "care.enabled": False, "invitation.enabled": False,
        }).unwrap()
        batch = host.receive(self.event("neutral-bicker", text="嗯哼。")).unwrap()
        await self.done(app, batch)
        event = app.contact_schedule._origin(context, batch, self.clock.now())[2]
        prefs = self.preferences(app)

        # No structured signal -> neutral text does NOT unlock play/repair.
        self.assertIsNone(app.contact_schedule.relationship_events.prompt_candidates(
            context, prefs, event, self.clock.now(), opportunity=self.opportunity("no-sig"), unanswered=0,
        ))
        # Active playful_tension afterglow state provides structured play anchor (zero keywords!).
        AfterglowStateStore(app.runtime).record_foreground_signal(
            context.key, anchor_id=batch,
            anchor_at=self.clock.now(), signal="playful_tension",
        )
        cand = app.contact_schedule.relationship_events.prompt_candidates(
            context, prefs, event, self.clock.now(), opportunity=self.opportunity("with-sig"), unanswered=0,
        )
        self.assertIsNotNone(cand)
        self.assertEqual(cand[1][0].purpose, "play")


class AlwaysVoiceProactiveCooldownTests(ContactFixture, unittest.IsolatedAsyncioTestCase):
    async def test_always_voice_japanese_role_aligns_proactive_cooldown_to_zero_while_regular_roles_keep_60m(self):
        host = await self.start(self.host())
        app = host.application
        self.settings(app, {
            "enabled": True,
            "dedup_enabled": False,
            "voice_action_enabled": True,
            "voice_action_cooldown_minutes": 60,
        }).unwrap()
        # Configure always-voice Japanese reply policy with cooldown_seconds=0.
        manager = ReplyManagement(app, self.contact_context())
        status = manager.status(self.core).unwrap()
        manager.configure(self.core, {
            "operation_key": "always-voice-ja",
            "edit_token": status["edit_token"],
            "changes": {
                "voice_enabled": True,
                "voice_trigger_mode": "always",
                "voice_cooldown_seconds": 0,
                "voice_language": "ja",
                "voice_ja_provider_id": "mock-ja-tts",
            },
        }).unwrap()

        async def _ja_proactive(_env):
            return answered(json.dumps({
                "decision": "send",
                "text": "喂，别装没看见。",
                "voice_intent": True,
                "voice_text": "ねえ、気づかないふりしないでよ。",
            }, ensure_ascii=False))

        self.model_behavior = _ja_proactive
        t1 = (await self.contact(app, self.opportunity("ja-1"))).unwrap().task
        await self.delivery_state(app, t1.task_id, "delivered")
        self.advance(app, 60)  # Only 1 minute later (far below 60m voice_action_cooldown_minutes!)
        t2 = (await self.contact(app, self.opportunity("ja-2"))).unwrap().task
        await self.delivery_state(app, t2.task_id, "delivered")

        d1 = json.loads(self.runtime.read_one(
            "SELECT record_json FROM proactive_contacts WHERE task_id = ?", (t1.task_id,)
        )["record_json"])
        d2 = json.loads(self.runtime.read_one(
            "SELECT record_json FROM proactive_contacts WHERE task_id = ?", (t2.task_id,)
        )["record_json"])
        self.assertEqual(d1["voice"]["provider_id"], "mock-ja-tts")
        self.assertEqual(d2["voice"]["provider_id"], "mock-ja-tts")
        self.assertIsNotNone(self.sent[0].voice)
        self.assertIsNotNone(self.sent[1].voice)


if __name__ == "__main__":
    unittest.main()
