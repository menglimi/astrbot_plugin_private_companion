"""Real-contract, indexing, reset-boundary, and multi-account guard tests for proactive scheduling and vitality."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta
import json
import threading
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch

from starlette.requests import Request

from astrbot_host.decision_provider_adapter import _to_choice_question, wrap_host_decision_provider
from astrbot_host.laya_client import _GeminiDecisionTransport
from astrbot_host.multi_settings import GroupTarget, PrivateTarget
from astrbot_host.page_api import PREFIX, PageWebAPI
from astrbot_host.proactive_vitality_api import (
    _private_target_id_for_scope,
    _resolve_multi_host_authority_context,
)
from astrbot.api.web import PluginRequest, bind_request_context
from companion_v2.conversation.flow import ConversationPolicy
from companion_v2.conversation.reset import ConversationWindow
from companion_v2.decision.port import LayaDecisionPort
from companion_v2.execution.models import TaskError, digest, stamp
from companion_v2.storage.runtime import StorageReaderBusyError, StorageWriterBusyError
from companion_v2.proactive.afterglow import (
    AFTERGLOW_JEV_HEAD,
    AfterglowStateStore,
    RELATIONSHIP_JEV_HEAD,
    _resolve_afterglow_wait_budget,
    afterglow_jev_question,
    classify_foreground_turn_signals,
    relationship_signal_jev_question,
)
from companion_v2.proactive.configuration import GROUP
from companion_v2.proactive.linked_group import LinkedProactiveCoordinator
from companion_v2.proactive.relationship_events import (
    RELATIONSHIP_SIGNAL_TTL,
    RelationshipSignalStore,
    record_relationship_signal,
)
from companion_v2.proactive.vitality import (
    PROACTIVE_VITALITY_SCHEMA,
    _afterglow_stage_terminated,
    _batch_delivery_states,
    build_proactive_vitality_snapshot,
)
from companion_v2.role_work.soul_compiled_card import SoulCardCache, persona_fingerprint
from companion_v2.role_work.soul_profile import soul_owner_key
from tests.contact_schedule_support import ContactScheduleFixture
from tests.test_role_tool_loop import answered


class _RecordingDecisionProvider:
    """Real AstrBot DecisionProvider contract stub verifying dict state & DecisionChoiceQuestion."""

    def __init__(self, answers: dict):
        self.answers = answers
        self.calls = []

    async def ask(self, questions, *, state):
        assert isinstance(state, dict), f"DecisionProvider.ask requires dict state, got {type(state)}"
        for head, q in questions.items():
            assert str(getattr(q, "instructions", "") or "").strip(), f"missing instructions on {head}"
            assert isinstance(getattr(q, "criteria", None), dict), f"missing criteria on {head}"
        self.calls.append((dict(questions), dict(state)))
        return {head: self.answers[head] for head in questions if head in self.answers}


class _DisabledLayaService:
    def __init__(self):
        self.calls = 0

    async def classify_questions(self, state, questions, *, logical_source=None, timeout_seconds=None):
        self.calls += 1
        return {"status": "skipped", "reason": "laya_disabled"}


class ProactiveContractsAndGuardsTests(ContactScheduleFixture, unittest.IsolatedAsyncioTestCase):
    async def test_real_laya_and_decision_provider_contracts_fallback_and_no_poison_cache(self):
        """Questions pass real LayaClient normalizer & HostDecisionProviderAdapter; fallback & backoff work."""
        ag_q = afterglow_jev_question()
        rel_q = relationship_signal_jev_question()

        # 1. Real LayaClient transport normalizer must accept both questions without laya_contract_invalid!
        norm_ag = _GeminiDecisionTransport._normalize_question(AFTERGLOW_JEV_HEAD, ag_q)
        norm_rel = _GeminiDecisionTransport._normalize_question(RELATIONSHIP_JEV_HEAD, rel_q)
        self.assertEqual(norm_ag["type"], "choice")
        self.assertTrue(norm_ag["instructions"])
        self.assertEqual(norm_rel["type"], "choice")
        self.assertTrue(norm_rel["instructions"])

        # 2. Real HostDecisionProviderAdapter converts both questions to typed DecisionChoiceQuestion (not raw dict)!
        converted_ag = _to_choice_question(ag_q)
        converted_rel = _to_choice_question(rel_q)
        self.assertNotIsInstance(converted_ag, dict)
        self.assertNotIsInstance(converted_rel, dict)
        self.assertTrue(getattr(converted_ag, "instructions", ""))
        self.assertTrue(getattr(converted_rel, "instructions", ""))

        # 3. Disabled Laya falls back seamlessly to wrapped DecisionProvider with dict state!
        disabled_laya = _DisabledLayaService()
        raw_dp = _RecordingDecisionProvider({
            AFTERGLOW_JEV_HEAD: {"choice": "playful_tension", "probabilities": {"playful_tension": 0.9999998}},
            RELATIONSHIP_JEV_HEAD: {"choice": "repair", "probabilities": {"repair": 1.0}},
        })
        wrapped_dp = wrap_host_decision_provider(raw_dp)
        sig = await classify_foreground_turn_signals(
            user_text="你刚才说话太冲了",
            assistant_text="哼，我又不是故意的。",
            laya_service=disabled_laya,
            decision_provider=wrapped_dp,
        )
        self.assertTrue(sig.classified)
        self.assertEqual(disabled_laya.calls, 1)
        self.assertEqual(len(raw_dp.calls), 2)
        self.assertEqual(sig.afterglow, "playful_tension")
        self.assertEqual(sig.relationship_signals, ("play", "repair"))

        # 4. Degraded classification (classified=False) must NOT poison cache or erase existing signals!
        host = await self.start(self.host(policy=ConversationPolicy(0, 0, 180, 0)))
        app = host.application
        app.contact_schedule.advance = lambda: None
        batch = host.receive(self.event("turn-fail-seed", text="算了")).unwrap()
        await self.done(app, batch)
        ctx = self.context(app, batch)
        record_relationship_signal(app.runtime, ctx.key, signals=("repair",), source="piggyback", at=self.clock.now())
        app.attach_laya_decision(lambda _c: _DisabledLayaService())
        degraded = await app.proactive.observe_foreground_turn(
            ctx,
            turn_id=batch,
            user_text="算了",
            assistant_text="嗯。",
            completed_at=self.clock.now(),
        )
        self.assertFalse(degraded.classified)
        self.assertIsNone(AfterglowStateStore(app.runtime).last_classified_turn(ctx.key))
        self.assertEqual(
            RelationshipSignalStore(app.runtime).active_signals(ctx.key, at=self.clock.now()),
            frozenset({"repair"}),
            "degraded classifier must never wipe existing piggyback relationship signals",
        )

    async def test_ordinary_gentle_call_never_escalates_to_stage2_or_kills_burst(self):
        """Ordinary chat with cadence.posture='gentle_call' must NOT write Stage-2 or block burst/micro-cont."""
        host = await self.start(self.host(policy=ConversationPolicy(0, 0, 180, 0)))
        app = host.application
        app.contact_schedule.advance = lambda: None
        self.settings(app, {
            "enabled": True,
            "automatic_enabled": True,
            "proactive_intensity_preset": "live",
            "interval_seconds": 3600,
            "idle_seconds": 60,
            "enable_proactive_burst": True,
            "proactive_burst_max_messages": 2,
            "proactive_burst_gap_min_seconds": 60,
            "proactive_burst_gap_max_seconds": 60,
            "max_contacts_24h": 6,
            "dedup_enabled": False,
        }).unwrap()
        batch = host.receive(self.event("ordinary-chat-seed", text="今天天气不错")).unwrap()
        await self.done(app, batch)
        ctx = self.context(app, batch)

        # Even if an ordinary chat contact carries cadence.posture == "gentle_call",
        # advance_after_delivery must NOT escalate it to Stage-2!
        store = AfterglowStateStore(app.runtime)
        result = store.advance_after_delivery(
            ctx.key,
            contact_id="ordinary-chat-1",
            delivered_at=self.clock.now(),
            origin={"automatic_turn": batch},
            body_excerpt="在干嘛呢",
        )
        self.assertIsNone(result)
        self.assertIsNone(store.get(ctx.key))

        # Deliver an actual ordinary chat contact after 15m idle (where cadence unlocks gentle_call)
        # and confirm AfterglowStateStore stays empty and burst_slot still opens!
        self.clock.advance(timedelta(minutes=15))
        self.model_behavior = lambda _e: asyncio.sleep(0, result=answered(
            json.dumps({"decision": "send", "text": "喂，在忙吗？"}, ensure_ascii=False)
        ))
        row = app.contact_schedule.latest_conversation(ctx)
        plan = app.contact_schedule._plan(row, self.clock.now())
        self.assertIsNotNone(plan)
        await app.contact_schedule._run(plan)
        await self.automatic_delivery(app, count=1)
        self.assertIsNone(store.get(ctx.key), "ordinary proactive delivery must never seed Stage-2 afterglow")
        self.clock.advance(timedelta(seconds=65))
        inter = app.background_history.interaction(ctx, self.clock.now(), action="proactive.contact")
        last_c = app.contact_schedule.rhythm.last_contact(ctx)
        self.assertIsNotNone(
            app.contact_schedule.rhythm.burst_slot(ctx, self.preferences(app, ctx), self.clock.now(),
                                                   interaction=inter, last_contact=last_c),
            "ordinary gentle_call delivery must NOT kill burst_slot",
        )

    async def test_vitality_api_target_id_aligns_with_page_targets_single_and_multi_host(self):
        """GET /page/proactive-vitality matches single-host profile_id and multi-host private-<20hex> non-core targets."""
        host = await self.start(self.host(policy=ConversationPolicy(0, 0, 180, 0)))
        app = host.application
        app.contact_schedule.advance = lambda: None
        self.settings(app, {"enabled": True, "automatic_enabled": True, "max_contacts_24h": 6}).unwrap()
        batch = host.receive(self.event("vit-api-seed", text="hello")).unwrap()
        await self.done(app, batch)
        ctx = self.context(app, batch)
        role_id = ctx.role_binding.role.subject_id

        async def _call(api: PageWebAPI, query: str):
            async def _recv():
                return {"type": "http.request", "body": b""}
            raw_req = Request(
                {"type": "http", "scheme": "http", "server": ("testserver", 80),
                 "path": PREFIX + "/page/proactive-vitality", "method": "GET",
                 "query_string": query.encode("ascii"), "headers": []},
                _recv,
            )
            req = PluginRequest(raw_req, username="administrator", plugin_name="astrbot_plugin_private_companion")
            with bind_request_context(req):
                resp = await api.proactive_vitality()
            return json.loads(resp.body) if not isinstance(resp, dict) else resp

        # 1. Single-host: target_id = settings.profile_id ("main") from /page/targets MUST hit!
        single_settings = NS(profile_id="main", role_id=role_id, canonical_role_id=lambda r: r)
        single_ctrl = NS(
            _terminated=False, _multi_host=False, runtime=app.runtime,
            settings=single_settings, resolved_settings=lambda: single_settings,
            session=NS(application=app, profile=NS(target=ctx)), last_session=None, now=self.clock.now,
        )
        single_resp = await _call(PageWebAPI(single_ctrl), f"target_id=main&role_id={role_id}")
        self.assertEqual(single_resp["status"], "ok")
        self.assertTrue(single_resp["data"]["connected"], single_resp)
        self.assertEqual(single_resp["data"]["schema"], PROACTIVE_VITALITY_SCHEMA)

        # 2. Multi-host: target_id = "private-<24hex>" aligned with MultiSettings.private_target!
        non_core_tid = "private-" + digest(["onebot", "acc-2", "peer-noncore"])[:24]
        group_tid = "group-" + digest(["onebot", "acc-2", "grp-1"])[:24]
        self.assertEqual(
            _private_target_id_for_scope(NS(platform="onebot", account_id="acc-2", native_scope_id="peer-noncore")),
            non_core_tid,
        )
        non_core_target = PrivateTarget(non_core_tid, "onebot", "acc-2", "bot-2", "peer-noncore")
        group_target = GroupTarget(group_tid, "onebot", "acc-2", "bot-2", "grp-1")
        authority_calls = []

        class _FakeAuthority:
            def target(self, tid):
                if tid == non_core_tid:
                    return non_core_target
                if tid == group_tid:
                    return group_target
                raise TaskError("host_target_missing", "missing")

            def context(self, tid, rid, *, read_only=False):
                authority_calls.append((tid, rid, read_only))
                if tid == non_core_tid and rid == role_id:
                    return ctx
                raise TaskError("host_context_unavailable", "missing")

        multi_settings = NS(
            personas=(NS(bot_id="bot-2", role_id=role_id),),
            canonical_role_id=lambda r: r,
            private_target=lambda p, a, n: non_core_target if n == "peer-noncore" else None,
        )
        # Empty bindings_snapshot proves resolution came from authority.context(..., read_only=True)!
        app.contact_schedule.role_bindings = lambda: {}
        multi_ctrl = NS(
            _terminated=False, _multi_host=True, runtime=app.runtime,
            settings=multi_settings, authority=_FakeAuthority(),
            session=NS(application=app, profile=NS(target=None)), last_session=None, now=self.clock.now,
        )
        multi_resp = await _call(PageWebAPI(multi_ctrl), f"target_id={non_core_tid}&role_id={role_id}")
        self.assertEqual(multi_resp["status"], "ok")
        self.assertTrue(multi_resp["data"]["connected"], multi_resp)
        self.assertEqual(authority_calls, [(non_core_tid, role_id, True)])

        # GroupTarget must cleanly return target_not_found!
        grp_resp = await _call(PageWebAPI(multi_ctrl), f"target_id={group_tid}")
        self.assertEqual(grp_resp["status"], "ok")
        self.assertFalse(grp_resp["data"]["connected"])
        self.assertEqual(grp_resp["data"]["reason"], "target_not_found")

    async def test_guards_reservoir_vitality_cooldown_and_reset_boundaries(self):
        """observe guards & close; _plan_role_event obeys reservoir; vitality separates skip/quiet/pause; /reset clears afterglow."""
        host = await self.start(self.host(policy=ConversationPolicy(0, 0, 180, 0)))
        app = host.application
        app.contact_schedule.advance = lambda: None
        self.settings(app, {
            "enabled": False,
            "automatic_enabled": False,
            "max_contacts_24h": 4,
            "interval_seconds": 3600,
            "quiet_timezone": "Asia/Shanghai",
        }).unwrap()
        batch = host.receive(self.event("guards-seed", text="不理你了")).unwrap()
        await self.done(app, batch)
        ctx = self.context(app, batch)
        row = app.contact_schedule.latest_conversation(ctx)

        # Disabled proactive -> observe_completed_turns_async makes ZERO JEV calls!
        laya = _DisabledLayaService()
        app.attach_laya_decision(lambda _c: laya)
        await app.contact_schedule.observe_completed_turns_async([row], self.clock.now(), wait=True)
        self.assertEqual(laya.calls, 0, "disabled proactive must never invoke JEV classifier")

        # Stale turn (> 6h old) -> observe_completed_turns_async makes ZERO JEV calls even when enabled!
        self.settings(app, {"enabled": True, "automatic_enabled": True}).unwrap()
        await app.contact_schedule.observe_completed_turns_async(
            [row], self.clock.now() + RELATIONSHIP_SIGNAL_TTL + timedelta(minutes=10), wait=True,
        )
        self.assertEqual(laya.calls, 0, "turns older than 6h TTL must never be classified")

        # close() awaits & clears pending _afterglow_classifiers cleanly!
        blocker = asyncio.Event()
        async def _slow_cls():
            await blocker.wait()
        app.contact_schedule._afterglow_classifiers = {ctx.key: asyncio.create_task(_slow_cls())}
        # Run close() on a throwaway sub-check or verify cancellation+cleanup directly:
        dummy_sched = NS(
            _closed=False, _planning=None, _workers={}, _judges={},
            _afterglow_classifiers={ctx.key: app.contact_schedule._afterglow_classifiers[ctx.key]},
            news_events=NS(), exploration=None,
            cancel_running=lambda *, close_sources=True: [
                w.cancel() for w in dummy_sched._afterglow_classifiers.values()
            ],
            _close_sources=lambda: None,
        )
        await type(app.contact_schedule).close(dummy_sched)
        self.assertEqual(dummy_sched._afterglow_classifiers, {})

        # _plan_role_event obeys three-window reservoir when morning pool is full!
        # Clock starts at 00:00 UTC = 08:00 Asia/Shanghai; max_contacts_24h=4 -> morning alloc=1.
        self.settings(app, {
            "enabled": True, "automatic_enabled": True, "idle_seconds": 60,
            "interval_seconds": 3600, "max_contacts_24h": 4, "quiet_timezone": "Asia/Shanghai",
            "dedup_enabled": False,
        }).unwrap()
        t_morning = (await self.contact(app, self.opportunity("morning-fill"))).unwrap().task
        await self.delivery_state(app, t_morning.task_id, "delivered")
        # Move past base interval (still 09:30 Asia/Shanghai morning) -> reservoir full!
        self.clock.advance(timedelta(minutes=90))
        stub_selected = []
        with patch.object(app.contact_schedule, "bound_role", return_value=("林雾", None)):
            with patch.object(app.contact_schedule, "events", NS(select=lambda *a, **kw: (stub_selected.append(1), (None, False))[1])):
                plan_re = app.contact_schedule._plan_role_event(ctx, self.clock.now())
        self.assertIsNone(plan_re)
        self.assertEqual(stub_selected, [], "_plan_role_event must stop at reservoir BEFORE ROLE_EVENT_PRODUCERS")

        # Real clean skip reports skip_cooldown (<=10m), NOT 60m post_contact_cooldown;
        # real transient_model_failure reports zero cooldown; intervening skip does NOT shadow delivered chat in last_contact;
        # quiet_hours explicitly surfaces with next_eligible_at!
        self.clock.advance(timedelta(hours=12))  # Next evening window (reservoir allowed)
        self.settings(app, {"max_contacts_24h": 10, "interval_seconds": 3600, "dedup_enabled": False}).unwrap()
        b2 = host.receive(self.event("reply-clear-seed", text="回来啦")).unwrap()
        await self.done(app, b2)
        self.clock.advance(timedelta(minutes=5))
        # Produce a real clean skip via the real contact pipeline!
        self.model_behavior = lambda _e: asyncio.sleep(0, result=answered(
            json.dumps({"decision": "skip", "text": "", "skip_reason": "no_natural_opening"})
        ))
        skip_task = (await self.contact(app, self.opportunity("clean-skip-opp"))).unwrap().task
        self.assertIsNotNone(skip_task)
        self.clock.advance(timedelta(minutes=2))
        snap_skip = build_proactive_vitality_snapshot(
            app.runtime, ctx, self.preferences(app, ctx), at=self.clock.now(),
            budget=app.proactive.budget, rhythm=app.contact_schedule.rhythm,
            history=app.background_history, schedule=app.contact_schedule,
        )
        self.assertTrue(snap_skip["cooldown"]["active"])
        self.assertEqual(snap_skip["cooldown"]["reason"], "skip_cooldown")
        self.assertLessEqual(snap_skip["cooldown"]["remaining_seconds"], 600)
        # Clean skip must NOT overwrite rhythm.last_contact() (which still points to earlier real delivery t_morning)!
        last_after_skip = app.contact_schedule.rhythm.last_contact(ctx)
        self.assertIsNotNone(last_after_skip)
        self.assertIsNotNone(last_after_skip["delivered_at"])

        # Real transient model failure (after skip cooldown expires) must report ZERO cooldown!
        self.clock.advance(timedelta(minutes=12))
        from unittest.mock import AsyncMock
        with patch.object(
            app.proactive.gateway,
            "generate",
            new=AsyncMock(side_effect=TaskError("model_usage_unknown", "transient unknown")),
        ):
            opp_t = self.opportunity("transient-skip-opp")
            await app.proactive.contact(
                ctx, opp_t, (self.intent(opp_t),),
                role_instruction="林雾", selection_seed="seed-transient-skip",
                automatic_origin={"automatic_turn": b2},
            )
        self.clock.advance(timedelta(minutes=1))
        snap_trans = build_proactive_vitality_snapshot(
            app.runtime, ctx, self.preferences(app, ctx), at=self.clock.now(),
            budget=app.proactive.budget, rhythm=app.contact_schedule.rhythm,
            history=app.background_history, schedule=app.contact_schedule,
        )
        self.assertFalse(snap_trans["cooldown"]["active"])
        self.assertEqual(snap_trans["cooldown"]["reason"], "none")
        self.model_behavior = None

        # Quiet hours explicitly surfaced with next_eligible_at!
        self.settings(app, {"quiet_enabled": True, "quiet_start": "00:00", "quiet_end": "23:59"}).unwrap()
        snap_quiet = build_proactive_vitality_snapshot(
            app.runtime, ctx, self.preferences(app, ctx), at=self.clock.now(),
            budget=app.proactive.budget, rhythm=app.contact_schedule.rhythm,
            history=app.background_history, schedule=app.contact_schedule,
        )
        self.assertTrue(snap_quiet["cooldown"]["active"])
        self.assertEqual(snap_quiet["cooldown"]["reason"], "proactive_quiet_hours")
        self.assertIsNotNone(snap_quiet["cooldown"]["next_eligible_at"])

        # /reset boundary immediately clears active afterglow in store.live(), vitality, and _validate_followup!
        self.settings(app, {"quiet_enabled": False}).unwrap()
        ag_store = AfterglowStateStore(app.runtime)
        s1 = ag_store.record_foreground_signal(
            ctx.key, anchor_id=b2, anchor_at=self.clock.now(), signal="playful_tension",
        )
        self.assertIsNotNone(s1)
        s1_open = datetime.fromisoformat(s1.opened_at)
        self.clock.advance(s1_open - self.clock.now() + timedelta(seconds=10))
        # Write conversation /reset boundary at now!
        reset_doc = {"version": 1, "batch_sequence": 999, "background_sequence": 999, "reset_at": stamp(self.clock.now())}
        with app.runtime.transaction() as conn:
            conn.execute(
                "INSERT INTO runtime_metadata(key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (ConversationWindow.from_scope(ctx.scope).key, json.dumps(reset_doc)),
            )
        self.assertIsNone(ag_store.live(ctx, at=self.clock.now(), clear_dead=False))
        snap_reset = build_proactive_vitality_snapshot(
            app.runtime, ctx, self.preferences(app, ctx), at=self.clock.now(),
            budget=app.proactive.budget, rhythm=app.contact_schedule.rhythm,
            history=app.background_history, schedule=app.contact_schedule,
        )
        self.assertFalse(snap_reset["afterglow"]["active"])
        self.assertEqual(snap_reset["afterglow"]["stage"], 0)
        marker = {
            "mode": "two_stage_afterglow", "afterglow": True, "afterglow_stage": 1,
            "afterglow_signal": "playful_tension", "anchor_kind": "foreground_reply",
            "anchor_id": b2, "anchor_at": s1.anchor_at, "opened_at": s1.opened_at, "expires_at": s1.expires_at,
        }
        with self.assertRaises(TaskError) as err_ctx:
            app.contact_schedule._validate_followup(
                ctx, None, marker, self.preferences(app, ctx), self.clock.now(), {"last_input_at": None},
            )
        self.assertEqual(err_ctx.exception.code, "contact_followup_superseded")

    async def test_final_round_burst_contact_kind_soul_card_and_chunked_batch_states(self):
        """Final round of max_contacts_24h=1 finishes its burst bubble; SoulCard falls back to CONTACT_KIND & retries; >450 IDs chunk safely."""
        host = await self.start(self.host(policy=ConversationPolicy(0, 0, 180, 0)))
        app = host.application
        app.contact_schedule.advance = lambda: None
        self.settings(app, {
            "enabled": True,
            "automatic_enabled": True,
            "idle_seconds": 60,
            "interval_seconds": 3600,
            "max_contacts_24h": 1,
            "enable_proactive_burst": True,
            "proactive_burst_max_messages": 2,
            "proactive_burst_gap_min_seconds": 60,
            "proactive_burst_gap_max_seconds": 60,
            "dedup_enabled": False,
        }).unwrap()
        long_persona = "林雾：外冷内热、嘴硬心软的乐手角色，沉默时容易轻轻唤一声。"
        batch = host.receive(self.event("final-burst-seed", text="忙着呢", prompt=long_persona)).unwrap()
        await self.done(app, batch)
        ctx = self.context(app, batch)

        # Removing JUDGE_KIND / PLAN_KIND from router profiles falls back to CONTACT_KIND to compile SoulCard,
        # and after transient failure it retries after 30m backoff!
        app.proactive.gateway.router.profiles = {
            k: v for k, v in app.proactive.gateway.router.profiles.items()
            if k == "proactive.compose"
        }
        calls = {"n": 0}

        async def _flaky_soul_router(envelope):
            if any(m.purpose == "soul_card_input" for m in envelope.original.context.materials):
                calls["n"] += 1
                if calls["n"] == 1:
                    return answered("not-valid-json")
                return answered(json.dumps({
                    "proactive_style": "expressive", "clingy_score": 0.85, "tsundere_score": 0.85,
                    "playful_score": 0.4, "reserved_score": 0.1,
                }))
            return answered(json.dumps({"decision": "send", "text": f"气泡{len(self.called)}。"}, ensure_ascii=False))

        self.model_behavior = _flaky_soul_router
        self.assertIsNone(await app.proactive.ensure_soul_card_compiled(ctx, long_persona))
        self.assertEqual(calls["n"], 1)
        # Immediate retry within 30m backoff is suppressed.
        self.assertIsNone(await app.proactive.ensure_soul_card_compiled(ctx, long_persona))
        self.assertEqual(calls["n"], 1)
        # After 31m backoff, retry succeeds via CONTACT_KIND and persists to SoulCardCache!
        self.clock.advance(timedelta(minutes=31))
        card = await app.proactive.ensure_soul_card_compiled(ctx, long_persona)
        self.assertIsNotNone(card)
        self.assertEqual(card.proactive_style, "expressive")
        self.assertEqual(calls["n"], 2)
        self.assertIsNotNone(SoulCardCache(app.runtime).get(
            persona_fingerprint(long_persona), owner_key=ctx.role_binding.role.subject_id,
        ))
        # PersonaSoulProfileStore must genuinely upgrade to source="compiled_card" (no TypeError)!
        synced_profile = app.proactive.soul_profiles.get(soul_owner_key(context=ctx))
        self.assertIsNotNone(synced_profile)
        self.assertEqual(synced_profile.source, "compiled_card")

        # Deliver round #1 (hits max_contacts_24h=1), then +65s burst bubble #2 MUST STILL succeed!
        # Earlier SoulCard retry moved clock +31m; advance +30m05s to align on the next 60m slot boundary (t0+61m05s).
        self.clock.advance(timedelta(minutes=30, seconds=5))
        row = app.contact_schedule.latest_conversation(ctx)
        plan1 = app.contact_schedule._plan(row, self.clock.now())
        self.assertIsNotNone(plan1)
        await app.contact_schedule._run(plan1)
        await self.automatic_delivery(app, count=1)

        self.clock.advance(timedelta(seconds=65))
        plan2 = app.contact_schedule._plan(row, self.clock.now())
        self.assertIsNotNone(plan2, "final round of max_contacts_24h=1 must still admit its 2nd burst bubble")
        self.assertIn("burst_event", plan2[4])
        res2 = await app.contact_schedule._run(plan2)
        self.assertTrue(res2.is_success, getattr(res2, "failure", None))
        await self.automatic_delivery(app, count=2)
        self.assertEqual(len(self.contacts(app)), 2)

        # Direct + routed ledger sharing the same burst_round_origin_id must count as 1, never 2!
        c2_id = self.contacts(app)[-1]["contact_id"]
        with app.runtime.transaction() as conn:
            conn.execute(
                "INSERT INTO runtime_metadata(key, value) VALUES (?, ?)",
                (
                    f"account-link-delivery:{c2_id}",
                    json.dumps({
                        "logical_key": c2_id,
                        "source_key": "peer-source-other",
                        "target_key": ctx.key,
                        "state": "delivered",
                        "at": stamp(self.clock.now()),
                    }),
                ),
            )
        occ, deliv, _ = app.proactive.budget._session_delivery_counts(ctx, self.preferences(app, ctx), self.clock.now())
        self.assertEqual(occ, 1, "direct + routed sharing burst_round_origin_id must count as 1 round")
        self.assertEqual(deliv, 1)

        # After burst limit reached, next attempt MUST raise contact_delivery_budget!
        self.clock.advance(timedelta(hours=2))
        with self.assertRaises(TaskError) as budget_err:
            app.contact_schedule._plan(row, self.clock.now())
        self.assertEqual(budget_err.exception.code, "contact_delivery_budget")

        # _batch_delivery_states handles >450 contact IDs smoothly across 400-ID chunks!
        many_ids = [f"cid-{i}" for i in range(460)]
        batched = _batch_delivery_states(app.runtime, ctx.key, many_ids)
        self.assertIsInstance(batched, dict)

    async def test_remote_laya_timeout_budget_allows_slow_gemini_decision_above_2s(self):
        """Remote gemini_decision backend taking >2.0s succeeds via resolve_effective_timeout (>=5.0s)."""
        class _SlowRemoteLaya:
            store = NS(raw=lambda: {"mode": "gemini_decision", "timeout_seconds": 8.0})

            async def classify_questions(self, state, questions, *, logical_source=None, timeout_seconds=None):
                await asyncio.sleep(2.1)
                return {
                    "status": "ok",
                    "answers": {
                        AFTERGLOW_JEV_HEAD: {"choice": "playful_tension", "probabilities": {"playful_tension": 1.0}},
                        RELATIONSHIP_JEV_HEAD: {"choice": "play", "probabilities": {"play": 1.0}},
                    },
                }

        sig = await classify_foreground_turn_signals(
            user_text="哼，你去找别人排练吧",
            assistant_text="少胡说八道了。",
            laya_service=_SlowRemoteLaya(),
        )
        self.assertTrue(sig.classified)
        self.assertEqual(sig.afterglow, "playful_tension")
        self.assertEqual(sig.relationship_signals, ("play",))

    async def test_linked_delivery_router_allows_final_round_burst_and_group_queries_use_indexes(self):
        """PrivateAccountDelivery._eligible passes exclude_round_id; group budget & interaction avoid full table scans."""
        from companion_v2.proactive.linked_group import LinkedProactiveCoordinator
        from companion_v2.relationships.account_link_delivery import PrivateAccountDelivery, member_for

        host = await self.start(self.host(policy=ConversationPolicy(0, 0, 180, 0)))
        app = host.application
        app.contact_schedule.advance = lambda: None
        self.settings(app, {
            "enabled": True,
            "automatic_enabled": True,
            "idle_seconds": 60,
            "interval_seconds": 3600,
            "max_contacts_24h": 1,
            "enable_proactive_burst": True,
            "proactive_burst_max_messages": 2,
            "proactive_burst_gap_min_seconds": 60,
            "proactive_burst_gap_max_seconds": 60,
            "dedup_enabled": False,
        }).unwrap()
        batch = host.receive(self.event("linked-burst-seed", text="忙一会儿")).unwrap()
        await self.done(app, batch)
        ctx = self.context(app, batch)

        self.clock.advance(timedelta(seconds=65))
        row = app.contact_schedule.latest_conversation(ctx)
        plan1 = app.contact_schedule._plan(row, self.clock.now())
        await app.contact_schedule._run(plan1)
        await self.automatic_delivery(app, count=1)

        self.clock.advance(timedelta(seconds=65))
        plan2 = app.contact_schedule._plan(row, self.clock.now())
        await app.contact_schedule._run(plan2)
        await self.automatic_delivery(app, count=2)
        c2_id = self.contacts(app)[-1]["contact_id"]

        # Verify PrivateAccountDelivery._eligible admits final-round burst bubble c2 cleanly!
        member = member_for(ctx)
        group = {
            "id": "grp-final-burst",
            "persona_id": "persona-1",
            "proactive": {"mode": "specified", "target": member},
            "members": [member],
        }
        app.private_account_link_persona = lambda _m: "persona-1"
        router = PrivateAccountDelivery(app, resolve=lambda _m: ctx, available=lambda _c: True)
        with patch.object(router, "_group", return_value=group):
            admitted_ctx = router._eligible(ctx, ctx, group, "chat", c2_id)
        self.assertEqual(admitted_ctx.key, ctx.key)

        # Verify EXPLAIN QUERY PLAN for budget._group_delivery_counts and linked_group.group_interaction
        # on 1,500+ rows after ANALYZE: ZERO full table SCAN background_deliveries & ZERO ANY(origin_key)!
        now = self.clock.now()
        with app.runtime.transaction() as conn:
            tpl_task = dict(conn.execute(
                "SELECT * FROM execution_tasks WHERE kind = 'proactive.compose' LIMIT 1"
            ).fetchone())
            tpl_op_id = conn.execute(
                "SELECT operation_id FROM proactive_contacts LIMIT 1"
            ).fetchone()["operation_id"]
            tpl_op_row = dict(conn.execute(
                "SELECT * FROM operations WHERE operation_id = ?", (tpl_op_id,)
            ).fetchone())
            task_cols = list(tpl_task.keys())
            task_col_sql = ",".join(task_cols)
            task_marks = ",".join("?" for _ in task_cols)
            op_cols = list(tpl_op_row.keys())
            op_col_sql = ",".join(op_cols)
            op_marks = ",".join("?" for _ in op_cols)
            for i in range(1500):
                ok = f"bulk-origin-{i % 30}"
                cid = f"bulk-cid-{i}"
                tid = f"bt-{i}"
                oid = f"bop-{i}"
                ts = stamp(now - timedelta(hours=(i % 72)))
                row_task = {**tpl_task, "task_id": tid, "origin_key": ok, "dedupe_key": f"dk-{i}"}
                conn.execute(
                    f"INSERT INTO execution_tasks({task_col_sql}) VALUES ({task_marks})",
                    tuple(row_task[col] for col in task_cols),
                )
                row_op = {**tpl_op_row, "operation_id": oid, "idempotency_key": f"bik-{i}"}
                conn.execute(
                    f"INSERT INTO operations({op_col_sql}) VALUES ({op_marks})",
                    tuple(row_op[col] for col in op_cols),
                )
                conn.execute(
                    "INSERT INTO proactive_contacts VALUES (?, ?, ?, ?, '', 'ph', ?, ?)",
                    (cid, tid, ok, json.dumps({"purpose": "chat", "decision": "send"}), oid, ts),
                )
                conn.execute(
                    "INSERT INTO background_deliveries(delivery_id, owner, origin_key, request_json, "
                    "payload_hash, sender_json, task_id, state, dispatched_at, delivered_at) "
                    "VALUES (?, 'proactive.contact', ?, ?, 'ph', '{}', ?, 'delivered', ?, ?)",
                    (f"bd-{i}", ok, json.dumps({"source_ref": cid}), tid, ts, ts),
                )
            conn.execute("ANALYZE")

        captured_group_sql: list[tuple[str, tuple]] = []
        orig_read_one = app.runtime.read_one

        def _spy_read_one(sql, params=()):
            if "background_deliveries" in sql and "IN(?,?)" in sql.replace(" ", ""):
                captured_group_sql.append((sql, params))
            return orig_read_one(sql, params)

        ctx_a = ctx
        ctx_b = self.other_window_context("peer-b")
        with patch.object(app.runtime, "read_one", side_effect=_spy_read_one):
            app.proactive.budget._group_delivery_counts((ctx_a, ctx_b), self.preferences(app, ctx), now)
            coord = LinkedProactiveCoordinator(app.runtime)
            coord.group_interaction(ctx_a, (ctx_a, ctx_b), at=now, history=app.background_history, action="proactive.contact")

        self.assertGreaterEqual(len(captured_group_sql), 2)
        with app.runtime.read_snapshot() as conn:
            for sql, params in captured_group_sql:
                plan_lines = "\n".join(str(r[3]) for r in conn.execute("EXPLAIN QUERY PLAN " + sql, params))
                self.assertIn("idx_background_deliveries_origin_owner_state_delivered", plan_lines, plan_lines)
                self.assertNotIn("SCAN background_deliveries", plan_lines, plan_lines)
                self.assertNotIn("SCAN proactive_contacts", plan_lines, plan_lines)
                self.assertNotIn("ANY(origin_key)", plan_lines, plan_lines)
                if "WITH recent_d AS" not in sql:
                    self.assertNotIn("SCAN d", plan_lines, plan_lines)

    async def test_reset_clears_vitality_cooldown_async_turn_race_and_stage1_laya_screen(self):
        """Real /reset clears vitality cooldown; stale async turn cannot overwrite newer state; Stage-1 passes laya_service."""
        host = await self.start(self.host(policy=ConversationPolicy(0, 0, 180, 0)))
        app = host.application
        app.contact_schedule.advance = lambda: None
        self.settings(app, {
            "enabled": True, "automatic_enabled": True, "idle_seconds": 60,
            "interval_seconds": 3600, "max_contacts_24h": 10, "dedup_enabled": False,
        }).unwrap()
        batch = host.receive(self.event("reset-vit-seed", text="先聊一下")).unwrap()
        await self.done(app, batch)
        ctx = self.context(app, batch)
        t1 = (await self.contact(app, self.opportunity("pre-reset-del"))).unwrap().task
        await self.delivery_state(app, t1.task_id, "delivered")
        self.clock.advance(timedelta(minutes=5))

        # Before /reset -> post_contact_cooldown is active!
        snap_before = build_proactive_vitality_snapshot(
            app.runtime, ctx, self.preferences(app, ctx), at=self.clock.now(),
            budget=app.proactive.budget, rhythm=app.contact_schedule.rhythm,
            history=app.background_history, schedule=app.contact_schedule,
        )
        self.assertTrue(snap_before["cooldown"]["active"])
        self.assertEqual(snap_before["cooldown"]["reason"], "post_contact_cooldown")

        # Real conversation /reset immediately clears post_contact_cooldown in vitality!
        win = ConversationWindow.from_scope(ctx.scope)
        app.reset_conversation_window(win, reset_id="vit-reset-check")
        snap_after = build_proactive_vitality_snapshot(
            app.runtime, ctx, self.preferences(app, ctx), at=self.clock.now(),
            budget=app.proactive.budget, rhythm=app.contact_schedule.rhythm,
            history=app.background_history, schedule=app.contact_schedule,
        )
        self.assertFalse(snap_after["cooldown"]["active"])
        self.assertEqual(snap_after["cooldown"]["reason"], "none")

        # Stale observe_foreground_turn (older completed_at than newer afterglow & relationship signal)
        # must NOT overwrite or clear the newer turn's signals!
        newer_at = self.clock.now() + timedelta(minutes=2)
        older_at = self.clock.now() + timedelta(minutes=1)
        ag_store = AfterglowStateStore(app.runtime)
        ag_store.record_foreground_signal(ctx.key, anchor_id="turn-new", anchor_at=newer_at, signal="warm_linger")
        record_relationship_signal(app.runtime, ctx.key, signals=("repair",), source="piggyback", at=newer_at)

        class _NoneLaya:
            async def classify_questions(self, state, questions, *, logical_source=None, timeout_seconds=None):
                return {
                    "status": "ok",
                    "answers": {
                        AFTERGLOW_JEV_HEAD: {"choice": "none", "probabilities": {"none": 1.0}},
                        RELATIONSHIP_JEV_HEAD: {"choice": "none", "probabilities": {"none": 1.0}},
                    },
                }

        app.attach_laya_decision(lambda _c: _NoneLaya())
        await app.proactive.observe_foreground_turn(
            ctx, turn_id="turn-old", user_text="哦", assistant_text="嗯", completed_at=older_at,
        )
        self.assertEqual(ag_store.get(ctx.key).anchor_id, "turn-new")
        self.assertEqual(
            RelationshipSignalStore(app.runtime).active_signals(ctx.key, at=newer_at + timedelta(minutes=5)),
            frozenset({"repair"}),
        )

        # Stage-1 afterglow _generate() still resolves laya_service and passes it into screen_and_polish_draft!
        screen_laya_seen = []
        orig_screen = app.proactive.cadence_assistant.screen_and_polish_draft

        async def _spy_screen(*args, **kwargs):
            screen_laya_seen.append(kwargs.get("laya_service"))
            return await orig_screen(*args, **kwargs)

        self.clock.advance(timedelta(seconds=5))
        b_new = host.receive(self.event("stage1-screen", text="那你去忙吧")).unwrap()
        await self.done(app, b_new)
        s1 = ag_store.record_foreground_signal(
            ctx.key, anchor_id=b_new, anchor_at=self.clock.now(), signal="playful_tension",
        )
        s1_open = datetime.fromisoformat(s1.opened_at)
        self.clock.advance(s1_open - self.clock.now() + timedelta(seconds=10))
        self.model_behavior = lambda _e: asyncio.sleep(0, result=answered(
            json.dumps({"decision": "send", "text": "喂……"}, ensure_ascii=False)
        ))
        row = app.contact_schedule.latest_conversation(ctx)
        plan_s1 = app.contact_schedule._plan(row, self.clock.now())
        self.assertIsNotNone(plan_s1)
        with patch.object(app.proactive.cadence_assistant, "screen_and_polish_draft", side_effect=_spy_screen):
            await app.contact_schedule._run(plan_s1)
        self.assertTrue(screen_laya_seen and screen_laya_seen[-1] is not None,
                        "Stage-1 afterglow must pass resolved laya_service into screen_and_polish_draft")

    @staticmethod
    def _seed_operation_and_task(conn, *, task_id: str, origin_key: str, op_id: str,
                                 created_at: str, task_state: str = "succeeded") -> None:
        tpl_task = conn.execute("SELECT * FROM execution_tasks LIMIT 1").fetchone()
        if tpl_task is not None:
            row_task = {
                **dict(tpl_task),
                "task_id": task_id,
                "origin_key": origin_key,
                "kind": "proactive.compose",
                "lane": "background",
                "dedupe_key": f"dk-{task_id}",
                "state": task_state,
                "created_at": created_at,
                "updated_at": created_at,
            }
            cols = list(row_task.keys())
            conn.execute(
                f"INSERT OR IGNORE INTO execution_tasks({','.join(cols)}) VALUES ({','.join('?' for _ in cols)})",
                tuple(row_task[c] for c in cols),
            )
        tpl_op = conn.execute("SELECT * FROM operations LIMIT 1").fetchone()
        if tpl_op is not None:
            row_op = {**dict(tpl_op), "operation_id": op_id, "idempotency_key": f"ik-{op_id}"}
            cols = list(row_op.keys())
            conn.execute(
                f"INSERT OR IGNORE INTO operations({','.join(cols)}) VALUES ({','.join('?' for _ in cols)})",
                tuple(row_op[c] for c in cols),
            )

    @classmethod
    def _seed_contact_row(cls, conn, *, contact_id: str, task_id: str, origin_key: str,
                          created_at: str, body: str, record: dict, op_id: str | None = None) -> None:
        oid = op_id or f"op-{contact_id}"
        cls._seed_operation_and_task(conn, task_id=task_id, origin_key=origin_key, op_id=oid, created_at=created_at)
        conn.execute(
            """INSERT INTO proactive_contacts
               (contact_id, task_id, origin_key, record_json, body, payload_hash, operation_id, created_at)
               VALUES (?, ?, ?, ?, ?, 'ph', ?, ?)""",
            (contact_id, task_id, origin_key, json.dumps(record, ensure_ascii=False), body, oid, created_at),
        )

    async def test_reset_full_chain_clears_cooldowns_linked_group_rhythm_and_vitality_metrics(self):
        """Real /reset clears cooldown queries, other_contact_sent_since, skip_cooldown_state, linked_group, rhythm, and vitality metrics."""
        host = await self.start(self.host(policy=ConversationPolicy(0, 0, 180, 0)))
        app = host.application
        app.contact_schedule.advance = lambda: None
        self.settings(app, {
            "enabled": True, "automatic_enabled": True, "idle_seconds": 60,
            "interval_seconds": 3600, "max_contacts_24h": 10, "dedup_enabled": False,
        }).unwrap()
        batch = host.receive(self.event("reset-chain-seed", text="先聊一下")).unwrap()
        await self.done(app, batch)
        ctx = self.context(app, batch)
        self.clock.advance(timedelta(minutes=2))
        t1 = (await self.contact(app, self.opportunity("pre-reset-del"))).unwrap().task
        await self.delivery_state(app, t1.task_id, "delivered")

        # Insert a pre-reset defer skip contact too.
        defer_created = stamp(self.clock.now() + timedelta(seconds=10))
        defer_until = stamp(self.clock.now() + timedelta(minutes=90))
        with app.runtime.transaction() as conn:
            self._seed_contact_row(
                conn,
                contact_id="defer-skip-1",
                task_id="task-defer-skip-1",
                origin_key=ctx.key,
                created_at=defer_created,
                body="",
                record={
                    "purpose": "chat", "decision": "skip", "skip_reason": "model_deferred",
                    "defer_until": defer_until, "automatic_origin": {"batch_id": batch},
                },
            )
        self.clock.advance(timedelta(minutes=5))
        now = self.clock.now()
        coord = LinkedProactiveCoordinator(app.runtime)

        # Pre-reset: every gate sees the delivered contact and defer skip.
        self.assertTrue(app.proactive.recent_contact_cooldown_blocking(ctx, now, timedelta(hours=1)))
        self.assertTrue(app.proactive.other_contact_sent_since(
            ctx, stamp(now), now, exclude_contact_id="other-cid", cooldown=timedelta(hours=1),
        ))
        self.assertIsNotNone(app.proactive.skip_cooldown_state(
            ctx, purpose="chat", automatic_origin={"batch_id": batch}, at=now,
        ))
        pre_grp = coord.group_interaction(ctx, (ctx,), at=now, history=app.background_history, action=GROUP)
        self.assertEqual(pre_grp["contacts_since_last_input"], 1)
        self.assertIsNotNone(app.contact_schedule.rhythm.last_contact(ctx))
        pre_vit = build_proactive_vitality_snapshot(
            app.runtime, ctx, self.preferences(app, ctx), at=now,
            budget=app.proactive.budget, rhythm=app.contact_schedule.rhythm,
            history=app.background_history, schedule=app.contact_schedule,
        )
        self.assertGreaterEqual(pre_vit["health_metrics"]["total_attempts"], 2)
        self.assertGreaterEqual(len(pre_vit["recent_events"]), 2)

        # Execute real /reset -> EVERY chain clears pre-reset history cleanly!
        win = ConversationWindow.from_scope(ctx.scope)
        app.reset_conversation_window(win, reset_id="full-window-reset")
        self.clock.advance(timedelta(seconds=5))
        after = self.clock.now()

        self.assertFalse(app.proactive.recent_contact_cooldown_blocking(ctx, after, timedelta(hours=1), include_skips=True))
        self.assertFalse(app.proactive.other_contact_sent_since(
            ctx, stamp(after), after, exclude_contact_id="other-cid", cooldown=timedelta(hours=1),
        ))
        self.assertIsNone(app.proactive.skip_cooldown_state(
            ctx, purpose="chat", automatic_origin={"batch_id": batch}, at=after,
        ))
        post_grp = coord.group_interaction(ctx, (ctx,), at=after, history=app.background_history, action=GROUP)
        self.assertEqual(post_grp["contacts_since_last_input"], 0)
        self.assertEqual(post_grp["unanswered_rounds_since_last_input"], 0)
        self.assertIsNone(app.contact_schedule.rhythm.last_contact(ctx))
        post_vit = build_proactive_vitality_snapshot(
            app.runtime, ctx, self.preferences(app, ctx), at=after,
            budget=app.proactive.budget, rhythm=app.contact_schedule.rhythm,
            history=app.background_history, schedule=app.contact_schedule,
        )
        self.assertEqual(post_vit["health_metrics"]["total_attempts"], 0)
        self.assertEqual(post_vit["recent_events"], [])

    async def test_linked_group_aggregates_sibling_afterglow_relationship_signals_and_skip_resets(self):
        """Non-leader sibling B's afterglow & relationship signals aggregate to Leader A, update B on delivery, and B replies clear A's skip gates."""
        host = await self.start(self.host(policy=ConversationPolicy(0, 0, 180, 0)))
        app = host.application
        app.contact_schedule.advance = lambda: None
        self.settings(app, {
            "enabled": True, "automatic_enabled": True, "idle_seconds": 60,
            "interval_seconds": 3600, "max_contacts_24h": 10, "dedup_enabled": False,
        }).unwrap()
        batch_a = host.receive(self.event("grp-seed-a", text="主端你好")).unwrap()
        await self.done(app, batch_a)
        ctx_a = self.context(app, batch_a)

        ctx_b = self.other_window_context("peer-b")
        self.grant(self.important, ctx_b.scope, "text")
        batch_b = host.receive(self.event(
            "grp-seed-b", text="副端拌嘴", scope=ctx_b.scope,
        )).unwrap()
        await self.done(app, batch_b)
        self.assertNotEqual(ctx_a.key, ctx_b.key)

        now = self.clock.now()
        ag_store = AfterglowStateStore(app.runtime)
        s1_b = ag_store.record_foreground_signal(
            ctx_b.key, anchor_id=batch_b, anchor_at=now, signal="playful_tension", anchor_excerpt="嘴硬什么呢",
        )
        record_relationship_signal(app.runtime, ctx_b.key, signals=("repair",), source="jev", at=now)

        # Advance into Stage-1 window of sibling B's afterglow.
        s1_open = datetime.fromisoformat(s1_b.opened_at)
        self.clock.advance(s1_open - now + timedelta(seconds=15))
        t_open = self.clock.now()
        ev_a = app.contact_schedule._origin(ctx_a, batch_a, t_open)[2]
        prefs_a = self.preferences(app, ctx_a)
        interaction = {"last_input_at": stamp(now)}

        # Leader A sees sibling B's active afterglow & relationship signals via group_contexts=(A, B).
        cand = app.contact_schedule._afterglow_stage_candidate(
            ctx_a, ev_a, interaction, prefs_a, t_open, group_contexts=(ctx_a, ctx_b),
        )
        self.assertIsNotNone(cand)
        marker = cand[2]
        self.assertEqual(marker["afterglow_stage"], 1)
        self.assertEqual(marker["afterglow_owner_key"], ctx_b.key)
        self.assertNotIn("prefer_voice_knock", marker)

        # Rhythm corridor yields to sibling B's active afterglow!
        self.assertTrue(app.contact_schedule.rhythm._has_active_afterglow(
            ctx_a, t_open, interaction, group_contexts=(ctx_a, ctx_b),
        ))
        # Relationship anchor signals aggregate sibling B's repair + playful_tension -> {"play", "repair"}!
        rel_signals = app.contact_schedule.relationship_events._structured_anchor_signals(
            ctx_a, ev_a, t_open, last_input_at=stamp(now), group_contexts=(ctx_a, ctx_b),
        )
        self.assertEqual(rel_signals, frozenset({"play", "repair"}))

        # A newer user input on Leader A supersedes sibling B's stale RelationshipSignalStore anchor immediately!
        stale_rel_signals = app.contact_schedule.relationship_events._structured_anchor_signals(
            ctx_a, ev_a, t_open, last_input_at=stamp(now + timedelta(minutes=2)), group_contexts=(ctx_a, ctx_b),
        )
        self.assertEqual(stale_rel_signals, frozenset())

        # Validation passes against sibling B's owner key while linked...
        app.contact_schedule._validate_followup(
            ctx_a, ev_a, marker, prefs_a, t_open, interaction, group_contexts=(ctx_a, ctx_b),
        )
        # ...and MUST reject immediately once sibling B is unlinked from group_contexts!
        with self.assertRaises(TaskError) as unlink_err:
            app.contact_schedule._validate_followup(
                ctx_a, ev_a, marker, prefs_a, t_open, interaction, group_contexts=(ctx_a,),
            )
        self.assertEqual(unlink_err.exception.code, "contact_followup_changed")

        # Simulated Stage-1 delivery emitted by Leader A advances SIBLING B's state to Stage 2 (NOT A's)!
        s1_cid = "linked-s1-contact"
        with app.runtime.transaction() as conn:
            self._seed_contact_row(
                conn,
                contact_id=s1_cid,
                task_id="task-linked-s1",
                origin_key=ctx_a.key,
                created_at=stamp(t_open),
                body="喂……",
                record={"purpose": "followup", "decision": "send", "automatic_origin": {"followup_event": marker}},
            )
        req_stub = NS(context=ctx_a, source_ref=s1_cid, sequence=0, part_count=1)
        app.proactive._advance_afterglow_on_delivery(req_stub, t_open)
        self.assertIsNone(ag_store.get(ctx_a.key))
        s2_b = ag_store.get(ctx_b.key)
        self.assertIsNotNone(s2_b)
        self.assertEqual(s2_b.stage, 2)

        # Stage-2 delivery clears sibling B's state cleanly!
        s2_cid = "linked-s2-contact"
        s2_marker = {**marker, "afterglow_stage": 2, "anchor_id": s2_b.anchor_id, "anchor_at": s2_b.anchor_at}
        with app.runtime.transaction() as conn:
            self._seed_contact_row(
                conn,
                contact_id=s2_cid,
                task_id="task-linked-s2",
                origin_key=ctx_a.key,
                created_at=stamp(t_open + timedelta(minutes=30)),
                body="真不理我了？",
                record={"purpose": "followup", "decision": "send", "automatic_origin": {"followup_event": s2_marker}},
            )
        app.proactive._advance_afterglow_on_delivery(
            NS(context=ctx_a, source_ref=s2_cid, sequence=0, part_count=1), t_open + timedelta(minutes=30),
        )
        self.assertIsNone(ag_store.get(ctx_b.key))

        # Linked role_plan_finished budget cap aggregates across both accounts!
        role_plan_ts = stamp(t_open + timedelta(minutes=35))
        with app.runtime.transaction() as conn:
            for idx, okey in enumerate((ctx_a.key, ctx_b.key)):
                self._seed_contact_row(
                    conn,
                    contact_id=f"linked-rp-{idx}",
                    task_id=f"task-linked-rp-{idx}",
                    origin_key=okey,
                    created_at=role_plan_ts,
                    body="日程完啦",
                    record={
                        "purpose": "life", "decision": "send",
                        "automatic_origin": {"calendar_event": {"phase": "role_plan_finished"}},
                    },
                )
        if app.contact_schedule.calendar_events is not None:
            self.assertFalse(app.contact_schedule.calendar_events._role_plan_finished_budget_allows(
                ctx_a, prefs_a, t_open + timedelta(minutes=36), origin_keys=(ctx_a.key, ctx_b.key),
            ))

        # Sibling B user reply clears ALL skip_cooldown_state gates on Leader A!
        app.proactive.hourly_window_cap = 20
        t_skip = self.clock.now() + timedelta(minutes=40)
        with app.runtime.transaction() as conn:
            for idx in range(2):
                ts = stamp(t_skip + timedelta(seconds=idx * 10))
                self._seed_contact_row(
                    conn,
                    contact_id=f"linked-rev-skip-{idx}",
                    task_id=f"task-linked-rev-{idx}",
                    origin_key=ctx_a.key,
                    created_at=ts,
                    body="",
                    record={
                        "purpose": "chat", "thought_id": "t-shared", "decision": "skip",
                        "skip_reason": "persona_review", "automatic_origin": {"batch_id": batch_a},
                    },
                )
                self._seed_contact_row(
                    conn,
                    contact_id=f"linked-evt-skip-{idx}",
                    task_id=f"task-linked-evt-{idx}",
                    origin_key=ctx_a.key,
                    created_at=stamp(t_skip + timedelta(seconds=20 + idx * 10)),
                    body="",
                    record={
                        "purpose": "environment", "decision": "skip",
                        "skip_reason": "persona_review",
                        "automatic_origin": {"batch_id": batch_a, "weather_event": {"k": "v"}},
                    },
                )
        with patch.object(
            app.proactive, "_suppression_contexts",
            return_value=(LinkedProactiveCoordinator(app.runtime), None, (ctx_a, ctx_b)),
        ):
            self.assertEqual(
                app.proactive.skip_cooldown_state(
                    ctx_a, purpose="chat", thought_id="t-shared",
                    automatic_origin={"batch_id": batch_a}, at=t_skip + timedelta(minutes=1),
                )["gate"],
                "persona_review_skip_cooldown",
            )
            self.assertEqual(
                app.proactive.skip_cooldown_state(
                    ctx_a, purpose="chat", thought_id=None,
                    automatic_origin={"batch_id": batch_a}, at=t_skip + timedelta(minutes=1),
                )["gate"],
                "recent_skip_cooldown",
            )
            self.assertEqual(
                app.proactive.skip_cooldown_state(
                    ctx_a, purpose="environment", thought_id=None,
                    automatic_origin={"batch_id": batch_a, "weather_event": {"k": "v"}},
                    at=t_skip + timedelta(minutes=1),
                )["gate"],
                "weather_event_skip_cooldown",
            )
            # User replies on sibling B -> clears ALL skip cooldown gates on Leader A!
            self.clock.advance((t_skip + timedelta(minutes=2)) - self.clock.now())
            reply_b = host.receive(self.event(
                "grp-reply-b", text="我回来啦", scope=ctx_b.scope,
            )).unwrap()
            await self.done(app, reply_b)
            t_after_reply = self.clock.now() + timedelta(seconds=5)
            self.assertIsNone(app.proactive.skip_cooldown_state(
                ctx_a, purpose="chat", thought_id="t-shared",
                automatic_origin={"batch_id": batch_a}, at=t_after_reply,
            ))
            self.assertIsNone(app.proactive.skip_cooldown_state(
                ctx_a, purpose="chat", thought_id=None,
                automatic_origin={"batch_id": batch_a}, at=t_after_reply,
            ))
            self.assertIsNone(app.proactive.skip_cooldown_state(
                ctx_a, purpose="environment", thought_id=None,
                automatic_origin={"batch_id": batch_a, "weather_event": {"k": "v"}},
                at=t_after_reply,
            ))

    async def test_afterglow_wait_budget_unwraps_laya_decision_port_and_includes_fallback_timeout(self):
        """LayaDecisionPort + local->remote fallback taking 2.2s succeeds without 2.0s timeout & reads config off-loop."""
        main_tid = threading.get_ident()
        store_tids = []

        class _FakeStore:
            def raw_fast(self):
                store_tids.append(threading.get_ident())
                return {
                    "enabled": True,
                    "mode": "local",
                    "timeout_seconds": 12.0,
                    "fallback_mode": "gemini_decision",
                }

        class _SlowFallbackService:
            store = _FakeStore()

            async def classify_questions(self, state, questions, *, logical_source=None, timeout_seconds=None):
                await asyncio.sleep(2.2)
                return {
                    "status": "ok",
                    "answers": {
                        AFTERGLOW_JEV_HEAD: {
                            "choice": "playful_tension",
                            "probabilities": {"playful_tension": 0.9, "none": 0.1},
                        },
                        RELATIONSHIP_JEV_HEAD: {
                            "choice": "play",
                            "probabilities": {"play": 0.88, "none": 0.12},
                        },
                    },
                }

        port = LayaDecisionPort(lambda: _SlowFallbackService())
        budget = await _resolve_afterglow_wait_budget(port, 1.6)
        # primary local (1.6s) + fallback remote floor (5.0s) + 0.5s margin = 7.1s!
        self.assertGreaterEqual(budget, 7.0)
        self.assertTrue(store_tids and store_tids[-1] != main_tid, "settings read must run off the event loop")

        # Full end-to-end call through LayaDecisionPort with slow 2.2s local->remote fallback succeeds!
        svc = _SlowFallbackService()
        port_with_batch = LayaDecisionPort(lambda: svc)
        port_with_batch.classify_questions = svc.classify_questions
        signals = await classify_foreground_turn_signals(
            user_text="哼，不理你了", assistant_text="那你别后悔哦",
            laya_service=port_with_batch, timeout_seconds=1.6,
        )
        self.assertTrue(signals.classified)
        self.assertEqual(signals.afterglow, "playful_tension")
        self.assertEqual(signals.relationship_signals, ("play",))

    async def test_sql_query_plans_for_rhythm_snapshot_cooldown_linked_group_and_vitality_have_zero_scans(self):
        """With 1,500 rows + ANALYZE, rhythm_snapshot / cooldown / other_contact / linked_group / vitality hit indexes cleanly."""
        host = await self.start(self.host(policy=ConversationPolicy(0, 0, 180, 0)))
        app = host.application
        app.contact_schedule.advance = lambda: None
        batch = host.receive(self.event("eqp-plan-seed", text="索引验证")).unwrap()
        await self.done(app, batch)
        ctx = self.context(app, batch)
        now = self.clock.now()

        with app.runtime.transaction() as conn:
            tpl_task = dict(conn.execute("SELECT * FROM execution_tasks LIMIT 1").fetchone())
            tpl_op = dict(conn.execute("SELECT * FROM operations LIMIT 1").fetchone())
            t_cols = list(tpl_task.keys())
            o_cols = list(tpl_op.keys())
            t_sql = f"INSERT INTO execution_tasks({','.join(t_cols)}) VALUES ({','.join('?' for _ in t_cols)})"
            o_sql = f"INSERT INTO operations({','.join(o_cols)}) VALUES ({','.join('?' for _ in o_cols)})"
            for i in range(1500):
                ok = ctx.key if i % 15 == 0 else f"other-origin-{i % 50}"
                cid = f"eqp-c-{i}"
                tid = f"eqp-t-{i}"
                oid = f"eqp-op-{i}"
                ts = stamp(now - timedelta(minutes=i + 1))
                rt = {**tpl_task, "task_id": tid, "origin_key": ok, "kind": "proactive.compose",
                      "lane": "background", "dedupe_key": f"eqp-dk-{i}", "created_at": ts, "updated_at": ts}
                ro = {**tpl_op, "operation_id": oid, "idempotency_key": f"eqp-ik-{i}"}
                conn.execute(t_sql, tuple(rt[c] for c in t_cols))
                conn.execute(o_sql, tuple(ro[c] for c in o_cols))
                conn.execute(
                    """INSERT INTO proactive_contacts
                       (contact_id, task_id, origin_key, record_json, body, payload_hash, operation_id, created_at)
                       VALUES (?, ?, ?, '{"decision":"send","purpose":"chat","administrator_test":0}', 'hi', 'ph', ?, ?)""",
                    (cid, tid, ok, oid, ts),
                )
                conn.execute(
                    """INSERT INTO background_deliveries
                       (delivery_id, owner, origin_key, request_json, payload_hash, sender_json, task_id,
                        state, dispatched_at, delivered_at)
                       VALUES (?, 'proactive.contact', ?, ?, 'ph', '{}', ?, 'delivered', ?, ?)""",
                    (f"eqp-d-{i}", ok, json.dumps({"source_ref": cid, "deadline_at": stamp(now + timedelta(hours=1))}),
                     tid, ts, ts),
                )
            conn.execute("ANALYZE")

        def _plan(sql: str, params: tuple) -> list[str]:
            return [str(r["detail"]) for r in app.runtime.read_all("EXPLAIN QUERY PLAN " + sql, params)]

        day_start = stamp(now - timedelta(hours=12))
        now_s = stamp(now)

        # 1. budget.rhythm_snapshot, cooldown, other_contact_sent_since (zero SCAN, zero TEMP B-TREE)
        for q_sql, q_params in (
            (
                """SELECT COUNT(DISTINCT c.contact_id) FROM proactive_contacts c
                   JOIN background_deliveries d ON json_extract(d.request_json, '$.source_ref') = c.contact_id
                   WHERE d.origin_key = ? AND c.origin_key = ? AND d.owner = 'proactive.contact' AND d.state = 'delivered'
                     AND d.delivered_at <= ? AND d.delivered_at >= ?""",
                (ctx.key, ctx.key, now_s, day_start),
            ),
            (
                """SELECT d.delivered_at FROM proactive_contacts c
                   JOIN background_deliveries d ON json_extract(d.request_json, '$.source_ref') = c.contact_id
                   WHERE d.origin_key = ? AND c.origin_key = ? AND d.owner = 'proactive.contact' AND d.state = 'delivered'
                     AND d.delivered_at <= ? ORDER BY d.delivered_at DESC LIMIT 1""",
                (ctx.key, ctx.key, now_s),
            ),
            (
                """SELECT d.delivered_at AS at FROM background_deliveries d
                   JOIN proactive_contacts c ON c.contact_id = json_extract(d.request_json, '$.source_ref')
                   WHERE d.origin_key = ? AND c.origin_key = ? AND d.owner = 'proactive.contact' AND d.state = 'delivered'
                     AND d.rowid > ? AND d.delivered_at > ? ORDER BY d.delivered_at DESC LIMIT 1""",
                (ctx.key, ctx.key, 0, ""),
            ),
            (
                """SELECT d.delivered_at FROM background_deliveries d
                   JOIN proactive_contacts c ON c.contact_id = json_extract(d.request_json, '$.source_ref')
                   WHERE d.origin_key = ? AND c.origin_key = ? AND d.owner = 'proactive.contact'
                     AND d.state = 'delivered' AND d.delivered_at > ? AND d.delivered_at <= ?
                     AND d.rowid > ? AND c.contact_id != ?
                   ORDER BY d.delivered_at DESC LIMIT 1""",
                (ctx.key, ctx.key, day_start, now_s, 0, "none"),
            ),
        ):
            details = _plan(q_sql, q_params)
            joined = " | ".join(details)
            self.assertNotIn("SCAN background_deliveries", joined, joined)
            self.assertNotIn("SCAN d", joined, joined)
            self.assertNotIn("ANY(origin_key)", joined, joined)
            self.assertNotIn("TEMP B-TREE FOR ORDER BY", joined, joined)

        # 2. vitality post-reset lower-bound query binds created_at > ? in B-Tree without TEMP B-TREE
        vit_details = _plan(
            """SELECT created_at FROM proactive_contacts
               WHERE origin_key = ? AND created_at > ? AND created_at <= ?
                 AND COALESCE(json_extract(record_json, '$.administrator_test'), 0) = 0
               ORDER BY created_at DESC, contact_id DESC LIMIT 10""",
            (ctx.key, day_start, now_s),
        )
        vit_joined = " | ".join(vit_details)
        self.assertNotIn("SCAN proactive_contacts", vit_joined, vit_joined)
        self.assertNotIn("TEMP B-TREE", vit_joined, vit_joined)
        self.assertIn("created_at>", vit_joined.replace(" ", ""), vit_joined)

        # 3. budget routed NOT EXISTS binds state='delivered' and delivered_at>=?
        routed_details = _plan(
            """SELECT 1 FROM background_deliveries d2
               JOIN proactive_contacts c2 ON c2.contact_id = json_extract(d2.request_json, '$.source_ref')
               WHERE d2.origin_key = ? AND c2.origin_key = ? AND d2.owner = 'proactive.contact'
                 AND d2.state = 'delivered' AND d2.delivered_at >= ? AND c2.contact_id != ?""",
            (ctx.key, ctx.key, day_start, "none"),
        )
        routed_joined = " | ".join(routed_details)
        self.assertIn("state=?", routed_joined.replace(" ", ""), routed_joined)
        self.assertIn("delivered_at>?", routed_joined.replace(" ", ""), routed_joined)

    async def test_vitality_terminated_task_invalid_timezone_and_reservoir_mutually_exclusive_counts(self):
        """Failed/cancelled execution_tasks terminates vitality afterglow; invalid timezone falls back to UTC; reservoir & delivery_usage mutually exclusive."""
        host = await self.start(self.host(policy=ConversationPolicy(0, 0, 180, 0)))
        app = host.application
        app.contact_schedule.advance = lambda: None
        self.settings(app, {
            "enabled": True, "automatic_enabled": True, "max_contacts_24h": 6,
            "interval_seconds": 3600, "quiet_timezone": "Asia/Shanghai",
        }).unwrap()
        batch = host.receive(self.event("vitality-guards-seed", text="测试边界")).unwrap()
        await self.done(app, batch)
        ctx = self.context(app, batch)
        now = self.clock.now()

        # 1. Stage-1 afterglow whose execution_task failed (no proactive_contacts row) -> terminated in vitality!
        ag_store = AfterglowStateStore(app.runtime)
        s1 = ag_store.record_foreground_signal(ctx.key, anchor_id=batch, anchor_at=now, signal="warm_linger")
        opp_id = f"afterglow-s{s1.stage}-" + digest([ctx.key, s1.anchor_id, s1.stage])
        task_id = "contact-task-" + digest([ctx.scope.key, opp_id])
        with app.runtime.transaction() as conn:
            self._seed_operation_and_task(
                conn, task_id=task_id, origin_key=ctx.key, op_id="op-failed-ag",
                created_at=stamp(now), task_state="failed",
            )
        self.assertTrue(_afterglow_stage_terminated(app.runtime, ctx, s1))
        valid_prefs = self.preferences(app, ctx)
        bad_tz_prefs = NS(
            values={**valid_prefs.values, "quiet_timezone": "Invalid/NoSuchZone"},
            master_disabled=valid_prefs.master_disabled,
            automatic_reason=valid_prefs.automatic_reason,
            unanswered_paused=valid_prefs.unanswered_paused,
            contact_interval_seconds=valid_prefs.contact_interval_seconds,
        )
        # Invalid timezone falls back safely to UTC without raising ZoneInfoNotFoundError!
        snap = build_proactive_vitality_snapshot(
            app.runtime, ctx, bad_tz_prefs, at=now,
            budget=app.proactive.budget, rhythm=app.contact_schedule.rhythm,
            history=app.background_history, schedule=app.contact_schedule,
        )
        self.assertFalse(snap["afterglow"]["active"])

        # 2. Half-delivered + half-pending burst round -> BOTH reservoir and delivery_usage are mutually exclusive!
        with app.runtime.transaction() as conn:
            for cid, d_state, del_at in (
                ("burst-root-mixed", "delivered", stamp(now)),
                ("burst-bub2-mixed", "pending", None),
            ):
                tid = f"t-{cid}"
                self._seed_contact_row(
                    conn, contact_id=cid, task_id=tid, origin_key=ctx.key,
                    created_at=stamp(now), body="b",
                    record={"decision": "send", "purpose": "chat", "burst_round_origin_id": "burst-root-mixed"},
                )
                conn.execute(
                    """INSERT INTO background_deliveries
                       (delivery_id, owner, origin_key, request_json, payload_hash, sender_json, task_id,
                        state, dispatched_at, delivered_at)
                       VALUES (?, 'proactive.contact', ?, ?, 'ph', '{}', ?, ?, ?, ?)""",
                    (f"d-{cid}", ctx.key, json.dumps({"source_ref": cid}), tid, d_state, stamp(now), del_at),
                )
        res_snap = app.proactive.budget.reservoir_snapshot(ctx, valid_prefs, now)
        self.assertEqual(res_snap.daily_used, 1)
        self.assertEqual(res_snap.daily_delivered, 1)
        self.assertEqual(res_snap.daily_unresolved, 0)
        self.assertEqual(res_snap.daily_delivered + res_snap.daily_unresolved, res_snap.daily_used)
        usage = app.proactive.budget.delivery_usage(ctx, valid_prefs, now)["session"]
        self.assertEqual((usage["occupied"], usage["delivered"], usage["unresolved"]), (1, 1, 0))

    async def test_other_contact_sent_since_not_truncated_and_fail_closed_storage_and_offloop_soul_route(self):
        """other_contact_sent_since detects latest unreplied delivery past >=8 earlier replied contacts; storage errors fail-closed; soul route runs off-loop."""
        host = await self.start(self.host(policy=ConversationPolicy(0, 0, 180, 0)))
        app = host.application
        app.contact_schedule.advance = lambda: None
        self.settings(app, {
            "enabled": True, "automatic_enabled": True, "idle_seconds": 60,
            "interval_seconds": 3600, "max_contacts_24h": 20, "dedup_enabled": False,
        }).unwrap()
        batch = host.receive(self.event("cooldown-trunc-seed", text="初始聊")).unwrap()
        await self.done(app, batch)
        ctx = self.context(app, batch)

        # 1. Insert 8 earlier delivered contacts (T+5m..T+40m), then user replies at T+45m,
        # then a 9th delivered contact at T+50m with NO user reply afterwards!
        base = self.clock.now()
        with app.runtime.transaction() as conn:
            for idx in range(8):
                ts = stamp(base + timedelta(minutes=5 + idx * 4))
                cid = f"replied-c-{idx}"
                tid = f"replied-t-{idx}"
                self._seed_contact_row(
                    conn, contact_id=cid, task_id=tid, origin_key=ctx.key,
                    created_at=ts, body="旧主动",
                    record={"decision": "send", "purpose": "chat"},
                )
                conn.execute(
                    """INSERT INTO background_deliveries
                       (delivery_id, owner, origin_key, request_json, payload_hash, sender_json, task_id,
                        state, dispatched_at, delivered_at)
                       VALUES (?, 'proactive.contact', ?, ?, 'ph', '{}', ?, 'delivered', ?, ?)""",
                    (f"replied-d-{idx}", ctx.key, json.dumps({"source_ref": cid}), tid, ts, ts),
                )
        self.clock.advance(timedelta(minutes=45))
        reply_mid = host.receive(self.event("user-mid-reply", text="回你啦")).unwrap()
        await self.done(app, reply_mid)
        t_latest = self.clock.now() + timedelta(minutes=5)
        with app.runtime.transaction() as conn:
            self._seed_contact_row(
                conn, contact_id="unreplied-c-9", task_id="unreplied-t-9", origin_key=ctx.key,
                created_at=stamp(t_latest), body="最新未回",
                record={"decision": "send", "purpose": "chat"},
            )
            conn.execute(
                """INSERT INTO background_deliveries
                   (delivery_id, owner, origin_key, request_json, payload_hash, sender_json, task_id,
                    state, dispatched_at, delivered_at)
                   VALUES (?, 'proactive.contact', ?, ?, 'ph', '{}', ?, 'delivered', ?, ?)""",
                ("unreplied-d-9", ctx.key, json.dumps({"source_ref": "unreplied-c-9"}),
                 "unreplied-t-9", stamp(t_latest), stamp(t_latest)),
            )
        t_check = t_latest + timedelta(minutes=5)
        self.assertTrue(
            app.proactive.other_contact_sent_since(
                ctx, stamp(t_check), t_check, exclude_contact_id="c-candidate", cooldown=timedelta(minutes=60),
            ),
            "9th unreplied delivery must NEVER be truncated behind >=8 earlier replied contacts",
        )

        # 2. Storage errors propagate fail-closed (never silently swallowed).
        class _BusyAuth:
            def target(self, _tid):
                return PrivateTarget("private-busy", "onebot", "acc-1", "bot-1", "u1")

            def context(self, _tid, _rid, *, read_only=False):
                raise StorageReaderBusyError("reader pool busy")

        with self.assertRaises(StorageReaderBusyError):
            _resolve_multi_host_authority_context(
                _BusyAuth(),
                NS(personas=(NS(bot_id="bot-1", role_id="r1"),), canonical_role_id=lambda r: r),
                {},
                target_id="private-busy",
                role_id="r1",
            )

        class _BusyWriterRuntime:
            def transaction(self):
                raise StorageWriterBusyError("writer busy")

        with self.assertRaises(StorageWriterBusyError):
            AfterglowStateStore(_BusyWriterRuntime()).clear(ctx.key)

        with patch("companion_v2.conversation.reset.boundary", side_effect=StorageReaderBusyError("busy")):
            with self.assertRaises(StorageReaderBusyError):
                app.proactive._window_reset_watermark(ctx)

        # 3. _call_routed_soul_card_llm calls router.selected_route off the event loop!
        main_tid = threading.get_ident()
        route_tids: list[int] = []
        orig_selected = app.proactive.gateway.router.selected_route

        def _spy_selected(*args, **kwargs):
            route_tids.append(threading.get_ident())
            return orig_selected(*args, **kwargs)

        async def _card_ok(_env):
            return answered(json.dumps({
                "proactive_style": "warm", "clingy_score": 0.3, "tsundere_score": 0.2,
                "playful_score": 0.4, "reserved_score": 0.2,
            }))

        self.model_behavior = _card_ok
        with patch.object(app.proactive.gateway.router, "selected_route", side_effect=_spy_selected):
            await app.proactive.ensure_soul_card_compiled(
                ctx, "温和细腻的陪伴型角色设定，平时语气温柔体贴，关心对方的生活日常与情绪波动。",
            )
        self.assertTrue(route_tids and route_tids[-1] != main_tid, "router.selected_route must run off the event loop")

        # 4. Same-timestamp piggyback RelationshipSignalStore is preserved when JEV returns none!
        ts_same = self.clock.now() + timedelta(minutes=10)
        record_relationship_signal(app.runtime, ctx.key, signals=("repair",), source="piggyback", at=ts_same)

        class _NoneLaya:
            async def classify_questions(self, state, questions, *, logical_source=None, timeout_seconds=None):
                return {
                    "status": "ok",
                    "answers": {
                        AFTERGLOW_JEV_HEAD: {"choice": "none", "probabilities": {"none": 1.0}},
                        RELATIONSHIP_JEV_HEAD: {"choice": "none", "probabilities": {"none": 1.0}},
                    },
                }

        app.attach_laya_decision(lambda _c: _NoneLaya())
        await app.proactive.observe_foreground_turn(
            ctx, turn_id="same-ts-turn", user_text="嗯", assistant_text="好", completed_at=ts_same,
        )
        self.assertEqual(
            RelationshipSignalStore(app.runtime).active_signals(ctx.key, at=ts_same + timedelta(minutes=1)),
            frozenset({"repair"}),
        )

    async def test_afterglow_pending_quarantine_failover_delivery_race_and_storage_fail_closed(self):
        """Pending afterglow quarantines ordinary slots; ready afterglow checks cooldown; failover & delivery-race stay clean; storage fails closed."""
        host = await self.start(self.host(policy=ConversationPolicy(0, 0, 180, 0)))
        app = host.application
        app.contact_schedule.advance = lambda: None
        self.settings(app, {
            "enabled": True,
            "automatic_enabled": True,
            "proactive_intensity_preset": "high_private",
            "idle_seconds": 600,
            "interval_seconds": 2400,
            "max_contacts_24h": 10,
            "dedup_enabled": False,
            "proactive_closing_grace_minutes": 0,
        }).unwrap()
        batch = host.receive(self.event("ag-quarantine-seed", text="算了不说了")).unwrap()
        await self.done(app, batch)
        ctx = self.context(app, batch)
        row = app.contact_schedule.latest_conversation(ctx)

        # 1. Under high_private (idle=10m) while Stage 1 opens at +12..20m, ordinary chat slot MUST NOT steal silence!
        ag_store = AfterglowStateStore(app.runtime)
        s1 = ag_store.record_foreground_signal(
            ctx.key, anchor_id=batch, anchor_at=self.clock.now(), signal="playful_tension",
        )
        self.assertIsNotNone(s1)
        s1_open = datetime.fromisoformat(s1.opened_at)
        # Advance to +11m (past 10m idle_seconds, strictly BEFORE Stage 1 opens).
        self.clock.advance(timedelta(minutes=11))
        self.assertLess(self.clock.now(), s1_open)
        plan_pending = app.contact_schedule._plan(row, self.clock.now())
        self.assertIsNone(plan_pending, "ordinary slot must NOT hijack pending afterglow window")
        diag = app.contact_schedule.diagnostic_for(ctx, at=self.clock.now())
        self.assertEqual(diag["evaluation"]["reason_code"], "afterglow_stage_pending")

        # 2. When Stage 1 opens while another recent contact is within cross_trigger_cooldown, _plan blocks before dispatch!
        self.clock.advance(s1_open - self.clock.now() + timedelta(seconds=10))
        with app.runtime.transaction() as conn:
            ts_recent = stamp(self.clock.now() - timedelta(minutes=2))
            self._seed_contact_row(
                conn, contact_id="recent-xtrig-c", task_id="recent-xtrig-t", origin_key=ctx.key,
                created_at=ts_recent, body="刚发过",
                record={"decision": "send", "purpose": "reminder"},
            )
            conn.execute(
                """INSERT INTO background_deliveries
                   (delivery_id, owner, origin_key, request_json, payload_hash, sender_json, task_id,
                    state, dispatched_at, delivered_at)
                   VALUES ('recent-xtrig-d', 'proactive.contact', ?, ?, 'ph', '{}',
                           'recent-xtrig-t', 'delivered', ?, ?)""",
                (ctx.key, json.dumps({"source_ref": "recent-xtrig-c"}), ts_recent, ts_recent),
            )
        plan_blocked_cd = app.contact_schedule._plan(row, self.clock.now())
        self.assertIsNone(plan_blocked_cd, "ready afterglow must honor cross_trigger_cooldown in _plan")
        diag_cd = app.contact_schedule.diagnostic_for(ctx, at=self.clock.now())
        self.assertEqual(diag_cd["evaluation"]["reason_code"], "recent_attempt_cooldown")

        # 3. Linked failover — if peer_a already created the execution_task for owner_key's Stage 1,
        # peer_b taking over MUST NOT re-fire Stage 1!
        peer_a = self.other_window_context("failover-peer-a")
        peer_b = self.other_window_context("failover-peer-b")
        owner_k = peer_b.key
        ag_peer = ag_store.record_foreground_signal(
            owner_k, anchor_id="peer-anchor", anchor_at=self.clock.now() - timedelta(minutes=16),
            signal="playful_tension",
        )
        opp_id = f"afterglow-s{ag_peer.stage}-" + digest([owner_k, ag_peer.anchor_id, ag_peer.stage])
        task_on_a = "contact-task-" + digest([peer_a.scope.key, opp_id])
        with app.runtime.transaction() as conn:
            self._seed_operation_and_task(
                conn, task_id=task_on_a, origin_key=peer_a.key, op_id="op-failover-a",
                created_at=stamp(self.clock.now()), task_state="succeeded",
            )
        with patch.object(
            app.contact_schedule,
            "resolve_linked_group_contexts",
            return_value=(None, (peer_a, peer_b)),
        ):
            status, _ = app.contact_schedule._inspect_afterglow_stage(
                peer_b, None, {}, self.preferences(app, peer_b), self.clock.now(),
            )
        self.assertEqual(status, "none", "linked failover must detect Stage-1 task across all member contexts")

        # 4. Delivery-race — user replies AFTER Stage-1 anchor but BEFORE Stage-1 delivery receipt arrives:
        # _advance_afterglow_on_delivery MUST clear owner_key instead of scheduling a stale Stage 2!
        self.clock.advance(timedelta(minutes=5))
        reply_race = host.receive(self.event("reply-during-s1-flight", text="好啦我回来了")).unwrap()
        await self.done(app, reply_race)
        with app.runtime.transaction() as conn:
            self._seed_contact_row(
                conn, contact_id="s1-race-c", task_id="s1-race-t", origin_key=ctx.key,
                created_at=stamp(s1_open), body="喂……",
                record={
                    "decision": "send",
                    "purpose": "followup",
                    "automatic_origin": {
                        "followup_event": {
                            "afterglow_stage": 1,
                            "afterglow_owner_key": ctx.key,
                            "anchor_at": s1.anchor_at,
                        }
                    },
                },
            )
        fake_req = NS(context=ctx, source_ref="s1-race-c", sequence=0, part_count=1)
        app.proactive._advance_afterglow_on_delivery(fake_req, delivered_at=self.clock.now())
        self.assertIsNone(ag_store.get(ctx.key), "user reply before Stage-1 receipt must clear afterglow, not schedule Stage 2")

        # 5. Public resolve_linked_group_contexts works cleanly.
        coord, members = app.contact_schedule.resolve_linked_group_contexts(ctx)
        self.assertIsNone(coord)
        self.assertEqual(members, (ctx,))

        # 6. StorageReaderBusyError propagates fail-closed from AfterglowStateStore.get, vitality, and persona resolver!
        class _BusyReaderRuntime:
            def read_connection(self):
                raise StorageReaderBusyError("reader busy")

            def read(self, _fn):
                raise StorageReaderBusyError("reader busy")

            def read_one(self, *_args, **_kwargs):
                raise StorageReaderBusyError("reader busy")

            def read_all(self, *_args, **_kwargs):
                raise StorageReaderBusyError("reader busy")

        with self.assertRaises(StorageReaderBusyError):
            AfterglowStateStore(_BusyReaderRuntime()).get(ctx.key)
        with self.assertRaises(StorageReaderBusyError):
            build_proactive_vitality_snapshot(
                _BusyReaderRuntime(), ctx, self.preferences(app, ctx), at=self.clock.now(),
                budget=app.proactive.budget, rhythm=app.contact_schedule.rhythm,
                history=app.background_history, schedule=app.contact_schedule,
            )
        with patch("companion_v2.role_work.soul_compiled_card.SoulCardCache.get", side_effect=StorageReaderBusyError("reader busy")):
            with self.assertRaises(StorageReaderBusyError):
                app.proactive.resolve_proactive_persona_profile(ctx, "足够长度的角色人设描述用于测试存储错误透传。")


if __name__ == "__main__":
    unittest.main()
