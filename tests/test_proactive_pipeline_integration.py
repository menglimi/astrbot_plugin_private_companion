"""End-to-end proactive pipeline integration tests (cooldown reset, JEV/SoulCard wiring, reservoir, isolation)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch

from companion_v2.configuration.registry import FieldRegistry
from companion_v2.conversation.flow import ConversationPolicy
from companion_v2.execution.models import stamp
from companion_v2.model_gateway.routing import configuration_fields as model_fields
from companion_v2.proactive.afterglow import AfterglowStateStore
from companion_v2.proactive.budget_reservoir import evaluate_reservoir, next_local_day_start_utc
from companion_v2.proactive.relationship_events import (
    RELATIONSHIP_SIGNAL_TTL,
    RelationshipSignalStore,
    record_relationship_signal,
)
from companion_v2.proactive.service import persona_judge_profile
from companion_v2.proactive.vitality import build_proactive_vitality_snapshot
from companion_v2.role_work.soul_compiled_card import SoulCardCache, persona_fingerprint
from tests.contact_schedule_support import ContactScheduleFixture
from tests.test_role_tool_loop import answered


class _FakeTurnLaya:
    def __init__(self, *, afterglow_choice="playful_tension", rel_choice="play"):
        self.afterglow_choice = afterglow_choice
        self.rel_choice = rel_choice
        self.calls = []

    async def classify_questions(self, state, questions, *, logical_source=None, timeout_seconds=None):
        for head, spec in questions.items():
            assert spec.get("type") == "choice" and str(spec.get("instructions") or "").strip(), (head, spec)
        self.calls.append((tuple(sorted(questions)), logical_source))
        return {
            "status": "ok",
            "answers": {
                "conversational_afterglow": {"choice": self.afterglow_choice, "probabilities": {self.afterglow_choice: 1.0}},
                "relationship_anchor": {"choice": self.rel_choice, "probabilities": {self.rel_choice: 1.0}},
            },
        }


class ProactivePipelineIntegrationTests(ContactScheduleFixture, unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        super().setUp()
        self.profiles += (persona_judge_profile("primary", max_output_tokens=200),)
        self.registry = FieldRegistry(version="proactive-pipeline-test.v1", fields=model_fields(self.profiles))

    async def test_user_reply_clears_cooldown_end_to_end_through_judge_and_delivery(self):
        """C1 delivers -> +5m user replies -> +2m C2 runs through _plan, compose, judge & delivery_text."""
        host = await self.start(self.host(policy=ConversationPolicy(0, 0, 180, 0)))
        app = host.application
        app.contact_schedule.advance = lambda: None
        self.settings(app, {
            "enabled": True,
            "automatic_enabled": True,
            "interval_seconds": 3600,
            "idle_seconds": 60,
            "max_contacts_24h": 10,
            "dedup_enabled": False,
            "proactive_closing_grace_minutes": 0,
            "enable_llm_proactive_persona_judge": True,
        }).unwrap()
        batch1 = host.receive(self.event("cooldown-init", text="先聊两句")).unwrap()
        await self.done(app, batch1)
        context = self.context(app, batch1)

        async def _router(envelope):
            if envelope.original.output_format == "proactive_judge":
                return answered(json.dumps({"decision": "send", "score": 92, "reason": "自然贴合"}, ensure_ascii=False))
            return answered(json.dumps({"decision": "send", "text": f"主动消息第{len(self.called)}条。"}, ensure_ascii=False))

        self.model_behavior = _router
        self.clock.advance(timedelta(seconds=65))
        row1 = app.contact_schedule.latest_conversation(context)
        plan1 = app.contact_schedule._plan(row1, self.clock.now())
        self.assertIsNotNone(plan1)
        await app.contact_schedule._run(plan1)
        # Drain judge + delivery for C1.
        await self.until(lambda: len(self.contacts(app)) >= 1)
        app.contact_schedule.advance = lambda: None
        await app.contact_schedule._run_pending_judges() if hasattr(app.contact_schedule, "_run_pending_judges") else None
        # Trigger judge worker via schedule's normal judge path if pending.
        pending_j = app.contact_schedule._prepare_judges(self.clock.now(), 4, 0, frozenset())
        if pending_j:
            app.contact_schedule._spawn_judges(pending_j)
        await self.automatic_delivery(app, count=1)

        # +5m later (still far inside 60m interval_seconds): user sends a new reply!
        self.clock.advance(timedelta(minutes=5))
        self.model_behavior = None
        batch2 = host.receive(self.event("cooldown-reply", text="刚回来，怎么了")).unwrap()
        await self.done(app, batch2)

        # +2m after user reply -> C2 MUST pass _plan, _run, judge, AND delivery_text with ZERO contact_recent_cooldown!
        self.clock.advance(timedelta(minutes=2))
        self.model_behavior = _router
        row2 = app.contact_schedule.latest_conversation(context)
        plan2 = app.contact_schedule._plan(row2, self.clock.now())
        self.assertIsNotNone(plan2)
        res2 = await app.contact_schedule._run(plan2)
        self.assertTrue(res2.is_success, getattr(res2, "failure", None))
        await self.until(lambda: len(self.contacts(app)) >= 2)
        pending_j2 = app.contact_schedule._prepare_judges(self.clock.now(), 4, 0, frozenset())
        if pending_j2:
            app.contact_schedule._spawn_judges(pending_j2)
        await self.automatic_delivery(app, count=2)
        self.assertEqual(len(self.contacts(app)), 2)

    async def test_foreground_classifier_and_default_routed_soul_card_compiler_work_without_monkeypatch(self):
        """Production ContactSchedule.observe_completed_turns_async + routed SoulCardCache compile work end-to-end."""
        host = await self.start(self.host(policy=ConversationPolicy(0, 0, 180, 0)))
        app = host.application
        app.contact_schedule.advance = lambda: None
        self.settings(app, {
            "enabled": True,
            "automatic_enabled": True,
            "idle_seconds": 60,
            "interval_seconds": 3600,
            "max_contacts_24h": 10,
            "chat.enabled": False,
            "play.enabled": True,
            "repair.enabled": True,
            "affection.enabled": False,
            "care.enabled": False,
            "invitation.enabled": False,
            "poke_action_enabled": True,
            "poke_action_cooldown_minutes": 0,
            "poke_action_daily_limit": 5,
        }).unwrap()
        fake_laya = _FakeTurnLaya(afterglow_choice="playful_tension", rel_choice="play")
        app.attach_laya_decision(lambda _ctx: fake_laya)

        long_tsundere_persona = (
            "林雾：外冷内热、嘴硬心软的乐手角色，在熟人面前别扭、傲娇又黏人，"
            "被晾着时会轻轻唤一声再嘴硬戳回来。"
        )
        batch = host.receive(self.event(
            "bicker-turn", text="那你去找别人排练呗", prompt=long_tsundere_persona,
        )).unwrap()
        await self.done(app, batch)
        context = self.context(app, batch)

        # 1. Production scheduler observation classifies the completed turn ONCE in 1 shared-prefix batch!
        row = app.contact_schedule.latest_conversation(context)
        await app.contact_schedule.observe_completed_turns_async([row], self.clock.now(), wait=True)
        await app.contact_schedule.observe_completed_turns_async([row], self.clock.now(), wait=True)
        self.assertEqual(len(fake_laya.calls), 1, "must classify once per turn_id via single classify_questions batch")

        ag_state = AfterglowStateStore(app.runtime).get(context.key)
        self.assertIsNotNone(ag_state)
        self.assertEqual(ag_state.stage, 1)
        self.assertEqual(ag_state.signal, "playful_tension")

        event = app.contact_schedule._origin(context, batch, self.clock.now())[2]
        rel_signals = RelationshipSignalStore(app.runtime).active_signals(
            context.key, event_key=event.scoped_key, at=self.clock.now(),
        )
        self.assertIn("play", rel_signals)
        # Relationship slot is now genuinely live without any static wordlist or manual seeding!
        rel_cand = app.contact_schedule.relationship_events.prompt_candidates(
            context, self.preferences(app, context), event, self.clock.now(),
            opportunity=self.opportunity("rel-live"), unanswered=0,
        )
        self.assertIsNotNone(rel_cand)
        self.assertEqual(rel_cand[1][0].purpose, "play")

        # 2. Default governed Task Model Router compiles SoulCardCache with ZERO soul_card_llm_caller monkey-patch!
        self.assertIsNone(getattr(app.proactive, "soul_card_llm_caller", None))

        async def _soul_router(envelope):
            if any(m.purpose == "soul_card_input" for m in envelope.original.context.materials):
                return answered(json.dumps({
                    "proactive_style": "expressive",
                    "clingy_score": 0.80,
                    "tsundere_score": 0.90,
                    "playful_score": 0.55,
                    "reserved_score": 0.05,
                    "worldview_era": "modern",
                    "allowance_metaphor": "allowance",
                    "budget_style": "balanced",
                    "appearance_tags_en": ["long black hair"],
                    "world_archetype_hint": "modern_urban",
                }))
            return answered(json.dumps({"decision": "send", "text": "喂。"}, ensure_ascii=False))

        self.model_behavior = _soul_router
        card = await app.proactive.ensure_soul_card_compiled(context, long_tsundere_persona)
        self.assertIsNotNone(card)
        self.assertEqual(card.proactive_style, "expressive")
        role_id = context.role_binding.role.subject_id
        self.assertIsNotNone(SoulCardCache(app.runtime).get(
            persona_fingerprint(long_tsundere_persona), owner_key=role_id,
        ))
        profile, _ = app.proactive.resolve_proactive_persona_profile(context, long_tsundere_persona)
        self.assertTrue(profile.prefers_pre_poke)

    async def test_burst_micro_continuation_and_afterglow_never_crosstalk_or_hijack_stage2(self):
        """Stage-1/2 afterglows never spawn burst/micro-cont; micro-cont never spawns burst; 2-bubble burst caps micro-cont."""
        host = await self.start(self.host(policy=ConversationPolicy(0, 0, 180, 0)))
        app = host.application
        app.contact_schedule.advance = lambda: None
        self.settings(app, {
            "enabled": True,
            "automatic_enabled": True,
            "proactive_intensity_preset": "live",
            "interval_seconds": 7200,
            "idle_seconds": 60,
            "enable_proactive_burst": True,
            "proactive_burst_max_messages": 3,
            "proactive_burst_gap_min_seconds": 60,
            "proactive_burst_gap_max_seconds": 60,
            "max_contacts_24h": 10,
            "dedup_enabled": False,
            "proactive_closing_grace_minutes": 0,
        }).unwrap()
        batch = host.receive(self.event("iso-seed", text="先忙一下")).unwrap()
        await self.done(app, batch)
        context = self.context(app, batch)
        prefs = self.preferences(app, context)
        rhythm = app.contact_schedule.rhythm
        now = self.clock.now()

        # 1. Stage-1 afterglow delivered (purpose=followup, is_afterglow=True) -> burst AND micro-cont MUST be None!
        ag_last = {
            "contact_id": "ag-s1",
            "created_at": now - timedelta(seconds=70),
            "delivered_at": now - timedelta(seconds=65),
            "purpose": "followup",
            "is_micro_continuation": False,
            "is_burst": False,
            "is_afterglow": True,
        }
        inter1 = {"contacts_since_last_input": 1, "unanswered_rounds_since_last_input": 1, "unresolved_contacts": 0}
        self.assertIsNone(rhythm.burst_slot(context, prefs, now, interaction=inter1, last_contact=ag_last))
        gap_ag = rhythm.micro_continuation_gap(context, "ag-s1")
        self.assertIsNone(rhythm.micro_continuation_slot(
            context, prefs, ag_last["delivered_at"] + timedelta(seconds=gap_ag + 5),
            interaction=inter1, last_contact=ag_last,
        ))

        # 2. Micro-continuation delivered (purpose=chat, is_micro_continuation=True) -> burst MUST be None!
        mc_last = {
            "contact_id": "mc-1",
            "created_at": now - timedelta(seconds=70),
            "delivered_at": now - timedelta(seconds=65),
            "purpose": "chat",
            "is_micro_continuation": True,
            "is_burst": False,
            "is_afterglow": False,
        }
        self.assertIsNone(rhythm.burst_slot(context, prefs, now, interaction=inter1, last_contact=mc_last))

        # 3. 2-bubble burst delivered (contacts_since_last_input=2, unanswered_rounds=1) -> micro-cont MUST be None!
        burst_last = {
            "contact_id": "b-2",
            "created_at": now - timedelta(minutes=15),
            "delivered_at": now - timedelta(minutes=15),
            "purpose": "chat",
            "is_micro_continuation": False,
            "is_burst": True,
            "is_afterglow": False,
        }
        inter_burst = {"contacts_since_last_input": 2, "unanswered_rounds_since_last_input": 1, "unresolved_contacts": 0}
        gap_b = rhythm.micro_continuation_gap(context, "b-2")
        self.assertIsNone(rhythm.micro_continuation_slot(
            context, prefs, burst_last["delivered_at"] + timedelta(seconds=gap_b + 5),
            interaction=inter_burst, last_contact=burst_last,
        ))

        # 4. Active Stage-2 pending in AfterglowStateStore blocks burst AND micro-cont even on ordinary chat contact!
        AfterglowStateStore(app.runtime).record_foreground_signal(
            context.key, anchor_id=batch, anchor_at=now - timedelta(minutes=1), signal="playful_tension",
        )
        chat_last = {
            "contact_id": "c-1",
            "created_at": now - timedelta(seconds=70),
            "delivered_at": now - timedelta(seconds=65),
            "purpose": "chat",
            "is_micro_continuation": False,
            "is_burst": False,
            "is_afterglow": False,
        }
        self.assertIsNone(rhythm.burst_slot(context, prefs, now, interaction=inter1, last_contact=chat_last))
        gap_c = rhythm.micro_continuation_gap(context, "c-1")
        self.assertIsNone(rhythm.micro_continuation_slot(
            context, prefs, chat_last["delivered_at"] + timedelta(seconds=gap_c + 5),
            interaction=inter1, last_contact=chat_last,
        ))

    async def test_cross_midnight_unresolved_bucketing_next_day_at_group_reservoir_and_overspend_math(self):
        """Carryover unresolved stays out of evening; exhausted morning has next_window_at; linked groups share reservoir."""
        # 1. Exhausted daily quota in morning STILL reports next local day 00:00 UTC!
        morning_at = datetime(2026, 9, 21, 1, 30, tzinfo=timezone.utc)  # 09:30 Asia/Shanghai
        snap_exhausted = evaluate_reservoir(
            4, {"morning": 4, "afternoon": 0, "evening": 0},
            at=morning_at, timezone_name="Asia/Shanghai",
        )
        self.assertFalse(snap_exhausted.allowed)
        self.assertEqual(snap_exhausted.reason, "daily_limit_exhausted")
        self.assertEqual(snap_exhausted.next_window_at, next_local_day_start_utc(morning_at, "Asia/Shanghai"))

        # 2. Prior exempt overspend preserves effective_cap - used == remaining!
        afternoon_at = datetime(2026, 9, 21, 6, 0, tzinfo=timezone.utc)  # 14:00 Asia/Shanghai
        # daily_limit=6 -> alloc=(2, 2, 2); morning overspent to 3 (+1 exempt) -> afternoon cum_cap=4 -> effective_cap=1!
        snap_over = evaluate_reservoir(
            6, {"morning": 3, "afternoon": 0, "evening": 0},
            at=afternoon_at, timezone_name="Asia/Shanghai",
        )
        aft = snap_over.window("afternoon")
        self.assertEqual(aft.prior_overspend, 1)
        self.assertEqual(aft.effective_cap, 1)
        self.assertEqual(aft.remaining, 1)
        self.assertEqual(aft.effective_cap - aft.used, aft.remaining)

        # 3. Cross-midnight unresolved delivery at yesterday 22:00 Asia/Shanghai observed at 01:30 Asia/Shanghai
        # MUST bucket into morning (NEVER polluting today's evening golden pool!).
        host, _ = await self.scheduled(automatic=False)
        app = host.application
        context = self.contact_context()
        self.settings(app, {"max_contacts_24h": 6, "quiet_timezone": "Asia/Shanghai"}).unwrap()
        # Advance clock to 2026-09-21 14:00 UTC == 22:00 Asia/Shanghai and leave a dispatched (unresolved) delivery.
        late_night = datetime(2026, 9, 21, 14, 0, tzinfo=timezone.utc)
        self.clock.advance(late_night - self.clock.now())
        with patch.object(app.background, "advance", return_value=False):
            (await self.contact(app, self.opportunity("overnight-unres"))).unwrap()
        with app.runtime.transaction() as conn:
            conn.execute(
                "UPDATE background_deliveries SET state = 'unknown', dispatched_at = ? WHERE task_id != '' AND owner = 'proactive.contact'",
                (stamp(late_night),),
            )
        # Advance to next day 01:30 Asia/Shanghai (2026-09-21 17:30 UTC — 3.5h later, within 6h UNRESOLVED_LOOKBACK).
        next_0130 = datetime(2026, 9, 21, 17, 30, tzinfo=timezone.utc)
        self.clock.advance(next_0130 - self.clock.now())
        prefs = self.preferences(app, context)
        snap = app.proactive.budget.reservoir_snapshot(context, prefs, self.clock.now())
        self.assertEqual(snap.window("evening").used, 0, "cross-midnight unresolved must NEVER pollute today's evening pool")
        self.assertEqual(snap.window("morning").used, 1)

        # 4. Linked group reservoir shares morning usage across multiple member contexts!
        other_ctx = self.other_window_context("peer-b")
        group_snap = app.proactive.budget.group_reservoir_snapshot((context, other_ctx), prefs, self.clock.now())
        self.assertEqual(group_snap.window("morning").used, 1)
        self.assertEqual(group_snap.daily_used, 1)

    async def test_signal_ttl_reset_role_none_vitality_and_delivery_only_schema(self):
        """RelationshipSignalStore enforces TTL/reset; poke_intent=False blocks pre-poke; delivery-only DB works."""
        host, _ = await self.scheduled(automatic=False)
        app = host.application
        context = self.contact_context()
        t0 = self.clock.now()

        # TTL enforcement on RelationshipSignalStore.
        record_relationship_signal(app.runtime, context.key, signals=("repair",), event_key="", at=t0)
        store = RelationshipSignalStore(app.runtime)
        self.assertEqual(store.active_signals(context.key, at=t0 + timedelta(hours=1)), frozenset({"repair"}))
        self.assertEqual(
            store.active_signals(context.key, at=t0 + RELATIONSHIP_SIGNAL_TTL + timedelta(minutes=1)),
            frozenset(),
        )
        # Conversation reset clears historical signal via reset_at boundary.
        self.assertEqual(
            store.active_signals(context.key, at=t0 + timedelta(minutes=10), reset_at=t0 + timedelta(minutes=5)),
            frozenset(),
        )

        # Vitality cooldown surfaces latest blocker (reservoir > shorter delivery cooldown) and safe on role=None.
        self.settings(app, {
            "automatic_enabled": True, "max_contacts_24h": 4, "interval_seconds": 3600, "quiet_timezone": "Asia/Shanghai",
        }).unwrap()
        t1 = (await self.contact(app, self.opportunity("morning-1"))).unwrap().task
        await self.delivery_state(app, t1.task_id, "delivered")
        # 5m after 08:00 delivery: delivery cooldown ends at ~09:21, morning reservoir ends at 12:00 -> 12:00 MUST win!
        self.clock.advance(timedelta(minutes=5))
        snap = build_proactive_vitality_snapshot(
            app.runtime, context, self.preferences(app, context), at=self.clock.now(),
            budget=app.proactive.budget, rhythm=app.contact_schedule.rhythm,
            history=app.background_history, schedule=app.contact_schedule,
        )
        self.assertTrue(snap["cooldown"]["active"])
        self.assertEqual(snap["cooldown"]["reason"], "window_reservoir_held_for_later")
        self.assertGreater(snap["cooldown"]["remaining_seconds"], 3600)

        # BackgroundHistory.interaction() survives gracefully when proactive_contacts table is absent!
        with patch.object(app.background_history, "_has_proactive_contacts_table", return_value=False):
            inter = app.background_history.interaction(context, self.clock.now())
        self.assertIn("unanswered_rounds_since_last_input", inter)
        self.assertEqual(inter["unanswered_rounds_since_last_input"], inter["contacts_since_last_input"])

        # build_proactive_vitality_snapshot handles role_binding.role = None cleanly without AttributeError!
        null_role_ctx = NS(
            key=context.key,
            scope=context.scope,
            actor=context.actor,
            role_binding=NS(role=None, prompt_reference=None),
        )
        snap_null_role = build_proactive_vitality_snapshot(
            app.runtime, null_role_ctx, self.preferences(app, context), at=self.clock.now(),
            budget=app.proactive.budget, rhythm=app.contact_schedule.rhythm,
            history=app.background_history, schedule=app.contact_schedule,
        )
        self.assertEqual(snap_null_role["role_id"], "")

    async def test_poke_intent_false_suppresses_decoupled_pre_poke_in_stage2(self):
        """Explicit poke_intent=False from model suppresses decoupled Stage-2 pre-poke."""
        host = await self.start(self.host(policy=ConversationPolicy(0, 0, 180, 0)))
        app = host.application
        app.contact_schedule.advance = lambda: None
        self.settings(app, {
            "enabled": True,
            "automatic_enabled": True,
            "idle_seconds": 60,
            "interval_seconds": 3600,
            "max_contacts_24h": 10,
            "dedup_enabled": False,
            "poke_action_enabled": True,
            "poke_action_cooldown_minutes": 0,
            "poke_action_daily_limit": 5,
            "proactive_closing_grace_minutes": 0,
        }).unwrap()
        role_prompt = "林雾：外冷内热、嘴硬心软的乐手角色，被晾着时会轻轻戳一下。"
        batch = host.receive(self.event("poke-false-seed", text="算了不想聊了", prompt=role_prompt)).unwrap()
        await self.done(app, batch)
        context = self.context(app, batch)
        # Seed expressive SoulCard so prefers_pre_poke=True, and advance Afterglow directly to Stage 2 open.
        role_id = context.role_binding.role.subject_id
        from companion_v2.role_work.soul_compiled_card import SoulCompiledCard
        SoulCardCache(app.runtime).put(
            SoulCompiledCard(
                persona_sha256=persona_fingerprint(role_prompt),
                proactive_style="expressive",
                clingy_score=0.85,
                tsundere_score=0.90,
                playful_score=0.50,
                reserved_score=0.05,
            ),
            owner_key=role_id,
        )
        ag_store = AfterglowStateStore(app.runtime)
        s1 = ag_store.record_foreground_signal(
            context.key, anchor_id=batch, anchor_at=self.clock.now(), signal="playful_tension",
        )
        s2 = ag_store.advance_after_delivery(
            context.key,
            contact_id="ag-s1-seed",
            delivered_at=datetime.fromisoformat(s1.opened_at) + timedelta(seconds=5),
            origin={"followup_event": {"afterglow_stage": 1, "signal": "playful_tension"}},
        )
        s2_open = datetime.fromisoformat(s2.opened_at)
        self.clock.advance(s2_open - self.clock.now() + timedelta(seconds=10))

        async def _no_poke_model(_env):
            return answered(json.dumps({
                "decision": "send",
                "text": "算了，这次不戳你了，早点睡吧。",
                "poke_intent": False,
            }, ensure_ascii=False))

        self.model_behavior = _no_poke_model
        row = app.contact_schedule.latest_conversation(context)
        plan = app.contact_schedule._plan(row, self.clock.now())
        self.assertIsNotNone(plan)
        self.assertEqual(plan[4]["followup_event"]["afterglow_stage"], 2)
        with patch("companion_v2.proactive.afterglow.sample", return_value=0.05):
            res = await app.contact_schedule._run(plan)
        self.assertTrue(res.is_success, getattr(res, "failure", None))
        doc = json.loads(self.contacts(app)[-1]["record_json"])
        self.assertIsNone(doc.get("poke"), "explicit poke_intent=False must suppress decoupled Stage-2 pre-poke")


if __name__ == "__main__":
    unittest.main()
