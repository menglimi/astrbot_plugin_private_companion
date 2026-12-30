"""Unit tests for two-stage emotional afterglow state machine, JEV classification, priority elevation, and SoulProfile/SoulCardCache bridge."""

from __future__ import annotations

import ast
from datetime import datetime, timedelta
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from companion_v2.agenda.models import Schedule
from companion_v2.conversation.flow import ConversationPolicy
from companion_v2.delivery.plan import PokePlan
from companion_v2.execution.models import encode
from companion_v2.proactive.afterglow import (
    AFTERGLOW_SLOT_WINDOW,
    AfterglowStateStore,
    STAGE1_DELAY_MAX_MINUTES,
    STAGE1_DELAY_MIN_MINUTES,
    STAGE2_DELAY_MAX_MINUTES,
    STAGE2_DELAY_MIN_MINUTES,
    analyze_persona_proactive_profile,
    detect_foreground_afterglow_jev,
)
from companion_v2.proactive.configuration import GROUP
from companion_v2.role_work.soul_compiled_card import SoulCardCache, persona_fingerprint
from companion_v2.role_work.soul_profile import PersonaSoulProfile, soul_owner_key
from tests.contact_schedule_support import ContactScheduleFixture
from tests.test_role_state import calendar_data
from tests.test_role_tool_loop import answered


class _FakeAfterglowLaya:
    def __init__(self, choice: str):
        self.choice = choice
        self.calls = []

    async def classify_choice(self, head, question, state, *, allowed_choices, timeout_seconds=None, logical_source=None):
        assert question.get("type") == "choice" and str(question.get("instructions") or "").strip(), question
        self.calls.append((head, json.loads(state), allowed_choices, logical_source))
        return {
            "status": "ok",
            "choice": self.choice,
            "mode": "local",
            "elapsed_ms": 1,
        }


class AfterglowPureDomainTests(unittest.IsolatedAsyncioTestCase):
    def test_zero_astrbot_imports_and_zero_static_wordlists_in_afterglow(self):
        path = Path(__file__).resolve().parents[1] / "companion_v2" / "proactive" / "afterglow.py"
        src = path.read_text(encoding="utf-8")
        tree = ast.parse(src)
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    self.assertFalse(alias.name.startswith(("astrbot", "astrbot_host")))
            elif isinstance(node, ast.ImportFrom) and node.module:
                self.assertFalse(node.module.startswith(("astrbot", "astrbot_host")))
        self.assertNotIn("re.compile", src)

    async def test_jev_classifier_detects_playful_tension_without_keywords_and_fails_open(self):
        laya = _FakeAfterglowLaya("playful_tension")
        sig = await detect_foreground_afterglow_jev(
            user_text="哼，隔着手机聊天没意思，不理你了",
            assistant_text="哼，少自作多情了。",
            laya_service=laya,
        )
        self.assertEqual(sig, "playful_tension")
        self.assertEqual(len(laya.calls), 1)
        # Offline / no provider gracefully returns "none" (zero keyword fallback).
        self.assertEqual(
            await detect_foreground_afterglow_jev(user_text="生气了", assistant_text="哼"),
            "none",
        )

    def test_soul_profile_fallback_restores_expressive_pre_poke_when_soul_card_missing(self):
        expressive_soul = PersonaSoulProfile(
            role_id="role-sample",
            clinginess=0.72,
            tsundere=0.82,
            humor_edge=0.55,
            poke_affinity=0.68,
            source="manual",
        )
        profile = analyze_persona_proactive_profile(soul_card=None, soul_profile=expressive_soul)
        self.assertEqual(profile.style, "expressive")
        self.assertTrue(profile.tsundere)
        self.assertTrue(profile.clingy)
        self.assertTrue(profile.prefers_pre_poke)
        self.assertGreater(profile.afterglow_pre_poke_chance, 0.45)

        reserved_soul = PersonaSoulProfile(
            role_id="stoic",
            clinginess=0.10,
            tsundere=0.10,
            humor_edge=0.20,
            poke_affinity=0.10,
            source="manual",
        )
        r_profile = analyze_persona_proactive_profile(soul_card=None, soul_profile=reserved_soul)
        self.assertEqual(r_profile.style, "reserved")
        self.assertFalse(r_profile.allows_unanswered_afterglow)
        self.assertFalse(r_profile.prefers_pre_poke)


class TwoStageEmotionalAfterglowE2ETests(ContactScheduleFixture, unittest.IsolatedAsyncioTestCase):
    async def test_foreground_bicker_silence_drives_stage1_knock_then_stage2_callback_with_pre_poke_above_calendar(self):
        host = await self.start(self.host(policy=ConversationPolicy(0, 0, 180, 0)))
        app = host.application
        app.contact_schedule.advance = lambda: None
        self.settings(app, {
            "enabled": True,
            "automatic_enabled": True,
            "idle_seconds": 60,
            "interval_seconds": 3600,
            "dedup_enabled": False,
            "max_contacts_24h": 10,
            "poke_action_enabled": True,
            "poke_action_cooldown_minutes": 0,
            "poke_action_daily_limit": 5,
            "voice_action_enabled": True,
            "voice_action_cooldown_minutes": 0,
            "proactive_closing_grace_minutes": 0,
        }).unwrap()
        batch = host.receive(self.event("bicker-1", text="哼，隔着手机聊天没意思，不理你了")).unwrap()
        await self.done(app, batch)
        context = self.context(app, batch)

        # Persist an expressive PersonaSoulProfile (with SoulCardCache intentionally EMPTY!)
        owner_key = soul_owner_key(context=context)
        app.proactive.soul_profiles.save(
            owner_key,
            PersonaSoulProfile(
                role_id=context.role_binding.role.subject_id,
                clinginess=0.75,
                tsundere=0.85,
                humor_edge=0.60,
                poke_affinity=0.72,
                source="manual",
            ),
        )

        # Record structured JEV / piggyback playful_tension signal on foreground reply completion.
        anchor_at = self.clock.now()
        s1_state = app.proactive.record_foreground_afterglow(
            context,
            anchor_id=batch,
            anchor_at=anchor_at,
            signal="playful_tension",
            anchor_excerpt="刚才话还没说完呢，就不能多陪我聊会儿吗",
        )
        self.assertIsNotNone(s1_state)
        self.assertEqual(s1_state.stage, 1)
        s1_open = datetime.fromisoformat(s1_state.opened_at)
        s1_exp = datetime.fromisoformat(s1_state.expires_at)
        self.assertGreaterEqual(s1_open, anchor_at + timedelta(minutes=STAGE1_DELAY_MIN_MINUTES))
        self.assertLessEqual(s1_open, anchor_at + timedelta(minutes=STAGE1_DELAY_MAX_MINUTES))
        self.assertEqual(s1_exp - s1_open, AFTERGLOW_SLOT_WINDOW)

        # Seed a competing concluded role_plan calendar_event right at s1_open to verify priority elevation!
        plan_start = s1_open - timedelta(minutes=30)
        app.calendar.command(
            context,
            identifier="competing-plan",
            action="create",
            expected_revision=0,
            operation_key="create-competing-plan",
            operator=self.core,
            data={
                **calendar_data(
                    title="练琴安排",
                    detail="常规练琴",
                    schedule=json.loads(encode(Schedule(plan_start, "Asia/Shanghai"))),
                ),
                "kind": "role_plan",
                "duration_minutes": 30,
            },
        )

        # Advance to Stage 1 opening -> Stage 1 gentle_call wins OVER calendar_event!
        self.clock.advance(s1_open - self.clock.now() + timedelta(seconds=10))
        row = app.contact_schedule.latest_conversation(context)
        plan1 = app.contact_schedule._plan(row, self.clock.now())
        self.assertIsNotNone(plan1)
        self.assertIn("followup_event", plan1[4])
        self.assertNotIn("calendar_event", plan1[4])
        self.assertEqual(plan1[4]["followup_event"]["afterglow_stage"], 1)
        self.assertEqual(plan1[4]["followup_event"]["afterglow_owner_key"], context.key)
        self.assertNotIn("prefer_voice_knock", plan1[4]["followup_event"])

        async def _s1_writer(_env):
            return answered(json.dumps({
                "decision": "send",
                "text": "阿明……",
                "voice_intent": True,
            }, ensure_ascii=False))

        self.model_behavior = _s1_writer
        await app.contact_schedule._run(plan1)
        await self.automatic_delivery(app, count=1)

        c1_doc = json.loads(self.contacts(app)[-1]["record_json"])
        self.assertEqual(c1_doc["cadence"]["posture"], "gentle_call")

        # Delivering Stage 1 automatically schedules Stage 2 (+25..45m)!
        store = AfterglowStateStore(app.runtime)
        s2_state = store.get(context.key)
        self.assertIsNotNone(s2_state)
        self.assertEqual(s2_state.stage, 2)
        self.assertIn("刚才话还没说完", s2_state.anchor_excerpt)
        s2_open = datetime.fromisoformat(s2_state.opened_at)
        s1_del = datetime.fromisoformat(s2_state.stage1_delivered_at)
        self.assertGreaterEqual(s2_open, s1_del + timedelta(minutes=STAGE2_DELAY_MIN_MINUTES))
        self.assertLessEqual(s2_open, s1_del + timedelta(minutes=STAGE2_DELAY_MAX_MINUTES))

        # Advance to Stage 2 opening -> fires softened callback + decoupled Pre-Poke (even without LLM poke_intent!)
        self.clock.advance(s2_open - self.clock.now() + timedelta(seconds=10))
        plan2 = app.contact_schedule._plan(row, self.clock.now())
        self.assertIsNotNone(plan2)
        self.assertEqual(plan2[4]["followup_event"]["afterglow_stage"], 2)
        self.assertTrue(plan2[4]["followup_event"]["suggest_pre_poke"])

        async def _s2_writer(_env):
            return answered(json.dumps({
                "decision": "send",
                "text": "真不理我了？刚才话还没说完呢，就不能多陪我聊会儿吗？",
            }, ensure_ascii=False))

        self.model_behavior = _s2_writer
        with patch("companion_v2.proactive.afterglow.sample", return_value=0.05):
            await app.contact_schedule._run(plan2)
            await self.automatic_delivery(app, count=2)

        c2_doc = json.loads(self.contacts(app)[-1]["record_json"])
        self.assertEqual(c2_doc["cadence"]["posture"], "afterglow_rejoin")
        self.assertIsNotNone(c2_doc.get("poke"))
        self.assertEqual(self.sent[-1].poke, PokePlan(count=1))

        # After Stage 2 delivers, state clears cleanly (strictly max 2 stages, never a 3rd nag!).
        self.assertIsNone(store.get(context.key))

    async def test_user_reply_cancels_pending_afterglow_and_soul_card_auto_compiles_on_miss(self):
        host = await self.start(self.host(policy=ConversationPolicy(0, 0, 180, 0)))
        app = host.application
        app.contact_schedule.advance = lambda: None
        self.settings(app, {"enabled": True, "automatic_enabled": True, "idle_seconds": 60}).unwrap()
        batch = host.receive(self.event("bicker-cancel", text="不理你了")).unwrap()
        await self.done(app, batch)
        context = self.context(app, batch)

        s1 = app.proactive.record_foreground_afterglow(
            context, anchor_id=batch, anchor_at=self.clock.now(), signal="playful_tension",
        )
        self.assertIsNotNone(s1)

        # User sends a new message before Stage 1 opens -> cancels immediately!
        self.clock.advance(timedelta(minutes=5))
        reply2 = host.receive(self.event("user-returns", text="好啦逗你的")).unwrap()
        await self.done(app, reply2)
        self.clock.advance(timedelta(minutes=15))
        self.assertIsNone(
            app.contact_schedule._afterglow_stage_candidate(
                context,
                app.contact_schedule._origin(context, reply2, self.clock.now())[2],
                app.background_history.interaction(context, self.clock.now(), action=GROUP),
                self.preferences(app),
                self.clock.now(),
            )
        )
        self.assertIsNone(AfterglowStateStore(app.runtime).get(context.key))

        # Auto-compile SoulCardCache on miss (1x per SHA-256) and hit cache on 2nd call!
        compile_calls = []

        async def _fake_compile(_sys, _usr):
            compile_calls.append(1)
            return json.dumps({
                "proactive_style": "expressive",
                "clingy_score": 0.78,
                "tsundere_score": 0.88,
                "playful_score": 0.50,
                "reserved_score": 0.05,
                "worldview_era": "modern",
                "allowance_metaphor": "allowance",
                "budget_style": "balanced",
                "appearance_tags_en": ["long black hair", "piano"],
                "world_archetype_hint": "modern_urban",
            })

        app.proactive.soul_card_llm_caller = _fake_compile
        role_text = "林雾：外冷内热、嘴硬心软的乐手角色，在熟人面前别扭又黏人。"
        card1 = await app.proactive.ensure_soul_card_compiled(context, role_text)
        card2 = await app.proactive.ensure_soul_card_compiled(context, role_text)
        self.assertIsNotNone(card1)
        self.assertEqual(card1.proactive_style, "expressive")
        self.assertEqual(card1, card2)
        self.assertEqual(len(compile_calls), 1)
        # Cached persistently in SoulCardCache!
        role_id = context.role_binding.role.subject_id
        self.assertIsNotNone(SoulCardCache(app.runtime).get(persona_fingerprint(role_text), owner_key=role_id))
        profile, _ = app.proactive.resolve_proactive_persona_profile(context, role_text)
        self.assertTrue(profile.prefers_pre_poke)


if __name__ == "__main__":
    unittest.main()
