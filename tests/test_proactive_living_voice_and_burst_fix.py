"""Comprehensive regression suite for proactive living soul cadence, prompt slimming,
Burst #2 self-blocking deadlock fix, judge interruption attribution, 3-stage context
symmetry, shared multi-turn KV-cache on judge, and unanswered proactive timeline splitting.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import json
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from zoneinfo import ZoneInfo

from companion_v2.adapters.astrbot.model_wire import build_wire
from companion_v2.agenda.models import Schedule
from companion_v2.configuration.models import ConfigLayer, ConfigTarget
from companion_v2.configuration.registry import FieldRegistry
from companion_v2.conversation.foreground import (
    BackgroundPromptTrigger,
    PromptMaterial,
    PromptRequest,
    SealedForegroundContext,
)
from companion_v2.conversation.private_history import INSTRUCTION as DIALOGUE_INSTRUCTION
from companion_v2.conversation.reply_settings import GROUP as PRESENTATION_GROUP
from companion_v2.conversation.text_processing import TEXT_DEFAULTS
from companion_v2.conversation.voice_reply import VoiceReplyPolicy
from companion_v2.delivery.plan import PokePlan
from companion_v2.execution.models import TaskError, digest, encode, stamp
from companion_v2.foundation.refs import ScopeKind, ScopeRef, SubjectKind, SubjectRef
from companion_v2.identity_policy.models import AuthenticatedHostPrincipal, AuthorizationTier
from companion_v2.model_gateway.cache_diagnostics import signature_for_payload
from companion_v2.proactive import persona_judge, prompts
from companion_v2.proactive.afterglow import UNANSWERED_AFTERGLOW_INSTRUCTION
from companion_v2.proactive.cache_sharing import (
    apply_cache_sharing,
    extract_multi_turn_history,
    foreground_system_hash,
)
from companion_v2.proactive.cadence import (
    ProactiveCadenceAssistant,
    ai_flavor_question,
    analyze_recent_cadence,
)
from companion_v2.proactive.configuration import GROUP
from companion_v2.proactive.greetings import GreetingContactEvents
from companion_v2.proactive.persona_judge import PersonaJudge, prescreen_proactive_draft
from companion_v2.proactive.service import (
    PRE_COMPOSE_SKIP_COOLDOWN_MINUTES,
    persona_judge_profile,
    plan_profile,
)
from companion_v2.model_gateway.routing import configuration_fields as model_config_fields
from companion_v2.role_work.state.management import StateManagement
from companion_v2.system_prompts import background_rules
from tests.contact_schedule_support import ContactScheduleFixture
from tests.test_role_state import calendar_data
from tests.test_role_tool_loop import answered


SHANGHAI = ZoneInfo("Asia/Shanghai")


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _extract_user_document(wire_messages: list[dict]) -> dict:
    tail_text = wire_messages[-1]["content"]
    if isinstance(tail_text, list):
        tail_text = tail_text[0]["text"]
    for candidate in (tail_text, tail_text.rsplit("\n\n", 1)[-1]):
        try:
            parsed = json.loads(candidate)
            if isinstance(parsed, dict) and "materials" in parsed:
                return parsed
        except (TypeError, ValueError):
            continue
    raise AssertionError(f"Could not decode trailing user_document: {tail_text[:240]}")


def _assert_strict_alternation(testcase: unittest.TestCase, messages: list[dict]) -> None:
    testcase.assertGreaterEqual(len(messages), 2)
    testcase.assertEqual(messages[0]["role"], "system")
    non_system = messages[1:]
    testcase.assertEqual(non_system[0]["role"], "user")
    testcase.assertEqual(non_system[-1]["role"], "user")
    for idx in range(1, len(non_system)):
        testcase.assertNotEqual(non_system[idx - 1]["role"], non_system[idx]["role"])


class _MockLayaPrescreen:
    def __init__(self, choice: str, confidence: float):
        self.choice = choice
        self.confidence = confidence
        self.calls = 0

    async def classify_questions(self, state, questions, *, logical_source="", timeout_seconds=1.5):
        self.calls += 1
        return {
            "status": "ok",
            "mode": "laya",
            "answers": {
                "proactive_judge_triage": {
                    "choice": self.choice,
                    "answer_confidence": self.confidence,
                }
            },
        }


class ProactiveLivingVoiceAndBurstFixTests(ContactScheduleFixture, unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        super().setUp()
        self.profiles += (
            plan_profile("primary", max_output_tokens=150),
            persona_judge_profile("primary", max_output_tokens=150),
        )
        self.registry = FieldRegistry(
            version="proactive-living-soul.v1",
            fields=model_config_fields(self.profiles),
        )

    def _records(self, app):
        return [json.loads(row["record_json"]) for row in self.contacts(app)]

    def _presentation_settings(self, app, ctx, changes):
        target = ConfigTarget(
            ctx.scope.installation_id,
            ConfigLayer.WINDOW,
            ctx.role_binding.role,
            ctx.scope,
        )
        snapshot = app.configuration.read(
            self.important, target=target, group_id=PRESENTATION_GROUP, observed_at=self.clock.now(),
        ).unwrap()
        return app.configuration.patch(
            self.important,
            target=target,
            group_id=PRESENTATION_GROUP,
            expected_edit_token=snapshot.edit_token,
            changes={PRESENTATION_GROUP + "." + k: v for k, v in changes.items()},
            operation=self.operation(ctx.scope, owner=PRESENTATION_GROUP),
            observed_at=self.clock.now(),
        )

    async def test_1_burst_second_message_single_and_multipart_succeed_under_live_before_dispatch(self):
        """Defect #1: Burst #2 must never self-deadlock on its own ``dispatched`` row (single or multi-bubble)."""
        host, batch = await self.scheduled()
        app = host.application
        ctx = self.context(app, batch)
        dispatch_fences: list[tuple[str, int]] = []

        # Mimic OneBotTextSender._send: DeliveryService marks background_deliveries.state='dispatched'
        # right before calling sender, and sender invokes envelope.before_dispatch()!
        async def onebot_like_send(envelope):
            envelope.before_dispatch()
            dispatch_fences.append((envelope.text, len(self.sent) + 1))
            self.sent.append(envelope)
            return self.receipt(envelope, "delivered")

        self.send_behavior = onebot_like_send
        # Enable 2-part split on Burst #2 so sequence=0 ('delivered') + sequence=1 ('dispatched')
        # also proves multi-bubble burst contacts never self-block on their own earlier segment!
        self._presentation_settings(app, ctx, {
            "enabled": True,
            "llm_controlled": True,
            "rules_enabled": False,
            "part_gap_ms": 0,
            **TEXT_DEFAULTS,
            "content_cleanup_enabled": True,
            "content_cleanup_words": json.dumps(["\n"], ensure_ascii=False),
        }).unwrap()
        self.settings(app, {
            "enable_proactive_burst": True,
            "proactive_burst_max_messages": 2,
            "proactive_burst_gap_min_seconds": 60,
            "proactive_burst_gap_max_seconds": 60,
            "proactive_closing_contacts_threshold": 3,
            "proactive_closing_grace_minutes": 60,
            "max_contacts_24h": 8,
            "dedup_enabled": False,
            **{p + ".enabled": False for p in ("affection", "care", "play", "repair", "invitation")},
        }).unwrap()

        marker = "<<PRIVATE_COMPANION_SPLIT>>"
        call_no = 0

        async def burst_writer(envelope):
            nonlocal call_no
            if not isinstance(envelope.original.event, BackgroundPromptTrigger):
                return answered("记住了。")
            call_no += 1
            if call_no == 1:
                return answered('{"decision":"send","text":"手腕有点酸，先歇口气"}')
            # Burst #2 returns 2 segmented bubbles!
            return answered(json.dumps({
                "decision": "send",
                "text": f"冰箱里最后那盒焦糖甜点。\n{marker}\n今天可就归我一个人了。",
            }, ensure_ascii=False))

        self.model_behavior = burst_writer

        # Beat 1: initial proactive message delivers cleanly through before_dispatch.
        self.advance(app, 60)
        await self.automatic_delivery(app, count=1)
        first_cid = self.contacts(app)[0]["contact_id"]

        # Beat 2: 60s burst window opens -> Burst #2 with 2 bubbles dispatches both parts cleanly!
        self.advance(app, 65)
        await self.until(lambda: len(dispatch_fences) >= 3 or app.state == "faulted")
        self.assertEqual(app.state, "running", app.failure_code)
        second_row = self.contacts(app)[1]
        second_cid = second_row["contact_id"]
        await self.until(lambda: len(
            app.runtime.read_all(
                "SELECT state FROM background_deliveries WHERE json_extract(request_json, '$.source_ref') = ? AND state = 'delivered'",
                (second_cid,),
            )
        ) == 2)

        delivered_for_burst2 = app.runtime.read_all(
            "SELECT state FROM background_deliveries WHERE json_extract(request_json, '$.source_ref') = ?",
            (second_cid,),
        )
        self.assertEqual(len(delivered_for_burst2), 2)
        self.assertTrue(all(r["state"] == "delivered" for r in delivered_for_burst2))
        self.assertEqual(self._records(app)[1]["automatic_origin"]["burst_event"]["origin_contact_id"], first_cid)
        self.assertIn("冰箱里最后那盒焦糖甜点。", [t for t, _ in dispatch_fences])
        self.assertIn("今天可就归我一个人了。", [t for t, _ in dispatch_fences])

        # Verify safety: if a DIFFERENT contact is unresolved ('dispatched'), interaction(exclude_contact_id=second_cid)
        # still sees unresolved_contacts == 1 and blocks another burst!
        now_at = self.clock.now()
        with app.runtime.transaction() as conn:
            conn.execute(
                "UPDATE background_deliveries SET state = 'dispatched', delivered_at = NULL WHERE json_extract(request_json, '$.source_ref') = ?",
                (first_cid,),
            )
        inter_self_excluded = app.proactive.history.interaction(
            ctx, now_at, action=GROUP, exclude_contact_id=second_cid,
        )
        self.assertEqual(inter_self_excluded["unresolved_contacts"], 1)
        inter_other_excluded = app.proactive.history.interaction(
            ctx, now_at, action=GROUP, exclude_contact_id=first_cid,
        )
        self.assertEqual(inter_other_excluded["unresolved_contacts"], 0)

    async def test_2_judge_policy_revision_refresh_passthrough_vs_user_input_truthful_attribution(self):
        """Defect #2: Unrelated policy_revision bump rescues innocent draft; user input records superseded_by_user_input (score=None, 0 cooldown)."""
        self.assertEqual(PRE_COMPOSE_SKIP_COOLDOWN_MINUTES, 45)
        host, batch = await self.scheduled()
        app = host.application
        ctx = self.context(app, batch)
        self.settings(app, {
            "enable_llm_proactive_persona_judge": True,
            "max_contacts_24h": 10,
            "dedup_enabled": False,
            **{p + ".enabled": False for p in ("affection", "care", "play", "repair", "invitation")},
        }).unwrap()

        async def compose_and_judge(envelope):
            if not isinstance(envelope.original.event, BackgroundPromptTrigger):
                return answered("好呀，我在听。")
            if any(m.purpose == persona_judge.DRAFT_PURPOSE for m in envelope.original.context.materials):
                return answered('{"decision":"send","score":88,"reason":"自然贴合"}')
            return answered('{"decision":"send","text":"刚醒，今天热饮多放点糖好了"}')

        self.model_behavior = compose_and_judge

        # Case A: Draft sealed as judge_pending, then an unrelated grant bumps policy_revision
        # AND judge task fails with permission_changed (no user message in this window!).
        self.advance(app, 60)
        await self.until(lambda: len(self.contacts(app)) == 1)
        first_row = self.contacts(app)[0]
        first_doc = json.loads(first_row["record_json"])
        self.assertEqual(first_doc["decision"], "judge_pending")
        judge_tid = first_doc["judge"]["task_id"]

        # Bump installation policy_revision via an unrelated capability grant & simulate interrupted judge task.
        self.identity.issue_grant(
            grant_id="unrelated-grant-bump-rev",
            subject=ctx.actor.subject,
            scope=ctx.scope,
            capability="role.life.read",
            tier=AuthorizationTier.STANDARD,
            valid_from=self.clock.now() - timedelta(minutes=1),
            expected_revision=self.identity.revision,
        )
        with app.runtime.transaction() as conn:
            jrow = conn.execute("SELECT record_json FROM execution_tasks WHERE task_id = ?", (judge_tid,)).fetchone()
            jdoc = json.loads(jrow["record_json"])
            jdoc["reason"] = "permission_changed"
            conn.execute(
                "UPDATE execution_tasks SET state = 'failed', record_json = ? WHERE task_id = ?",
                (encode(jdoc), judge_tid),
            )

        self.advance(app, 5)
        app.contact_schedule.advance()
        await self.delivery_state(app, first_row["task_id"], "delivered")
        rescued_doc = self._records(app)[0]
        self.assertEqual(rescued_doc["decision"], "send")
        self.assertTrue(rescued_doc["judge"]["allowed"])
        self.assertTrue(rescued_doc["judge"]["passthrough"])
        self.assertEqual(rescued_doc["judge"]["failure"], "permission_changed")
        self.assertEqual(self.sent[-1].text, "刚醒，今天热饮多放点糖好了")

        # Case B: Draft sealed as judge_pending, then USER sends a message 0.4s later!
        # Must NOT talk over user, must record skip_reason='superseded_by_user_input', score=None (never persona_review / score=0)!
        self.advance(app, 120)
        await self.until(lambda: len(self.contacts(app)) == 2)
        second_row = self.contacts(app)[1]
        second_doc = json.loads(second_row["record_json"])
        self.assertEqual(second_doc["decision"], "judge_pending")

        user_batch = host.receive(self.event("user-spoke-during-judge", text="早呀，我刚醒")).unwrap()
        await self.done(app, user_batch)
        self.advance(app, 5)
        app.contact_schedule.advance()

        superseded_doc = self._records(app)[1]
        self.assertEqual(superseded_doc["decision"], "skip")
        self.assertEqual(superseded_doc["skip_reason"], "superseded_by_user_input")
        self.assertNotEqual(superseded_doc["skip_reason"], "persona_review")
        self.assertEqual(superseded_doc["judge"]["decision"], "withheld")
        self.assertIsNone(superseded_doc["judge"]["score"])

        # Even two consecutive system/withheld rows NEVER trigger persona_review_skip_cooldown!
        existing_cids = (first_row["contact_id"], second_row["contact_id"])
        for idx, code in enumerate(("judge_unknown", "permission_changed")):
            cid = existing_cids[idx]
            with app.runtime.transaction() as conn:
                conn.execute(
                    "UPDATE proactive_contacts SET record_json = ?, created_at = ? WHERE contact_id = ?",
                    (
                        encode({
                            "decision": "judge_pending",
                            "purpose": "chat",
                            "thought_id": "same-morning-thought",
                            "administrator_test": False,
                            "judge": {"state": "pending", "task_id": f"jt-{idx}"},
                        }),
                        stamp(self.clock.now() + timedelta(seconds=idx + 1)),
                        cid,
                    ),
                )
            PersonaJudge(app.runtime).withheld(ctx.key, cid, code, reason="系统中断")
        self.assertIsNone(
            app.proactive.skip_cooldown_state(
                ctx,
                purpose="chat",
                thought_id="same-morning-thought",
                automatic_origin={"batch_id": user_batch},
                at=self.clock.now() + timedelta(minutes=2),
            )
        )

    async def test_3_three_stage_schedule_life_symmetry_and_judge_multi_turn_kv_cache(self):
        """Defect #3: plan, compose/write, and judge all see daily_schedule + recent_life and share multi_turn_history KV-cache."""
        stage_wires: dict[str, object] = {}
        stage_docs: dict[str, dict] = {}

        async def capture_three_stages(envelope):
            if not isinstance(envelope.original.event, BackgroundPromptTrigger):
                return answered("嗯嗯，收到啦。")
            wire = build_wire(envelope)
            doc = _extract_user_document(wire.messages)
            purposes = {m["purpose"] for m in doc["materials"]}
            if envelope.original.output_format == "proactive_plan":
                stage_wires["plan"] = wire
                stage_docs["plan"] = doc
                return answered(json.dumps({
                    "decision": "send",
                    "decision_confidence": 0.91,
                    "angle": "顺着当下练琴休息顺嘴聊一句",
                    "facts": ["午后练琴"],
                    "avoid": ["不客套"],
                }, ensure_ascii=False))
            if "proactive_draft" in purposes:
                stage_wires["judge"] = wire
                stage_docs["judge"] = doc
                return answered('{"decision":"send","score":92,"reason":"日程细节完全自洽"}')
            stage_wires["write"] = wire
            stage_docs["write"] = doc
            return answered('{"text":"琴房指尖还有点凉，先慢弹几遍音阶暖暖手"}')

        self.model_behavior = capture_three_stages
        host, batch = await self.scheduled(automatic=True)
        app = host.application
        ctx = self.context(app, batch)
        now = self.clock.now()

        # Enable calendar and add accepted role_plan items for today.
        state_mgr = StateManagement(app, ctx)
        st = state_mgr.status(self.core).unwrap()
        state_mgr.command(
            self.core,
            dict(
                action="configure",
                operation_key="enable-cal-sym",
                edit_token=st["edit_token"],
                role_edit_token=st["role_edit_token"],
                changes={"calendar_enabled": True},
            ),
        ).unwrap()
        now_local = now.astimezone(SHANGHAI)
        for cid, offset_h, title in (
            ("sym-prev", -2, "晨间洗漱与热饮"),
            ("sym-curr", 0, "琴房慢练音阶"),
            ("sym-next", 3, "傍晚试礼服"),
        ):
            app.calendar.command(
                ctx,
                identifier=cid,
                action="create",
                expected_revision=0,
                operation_key=cid,
                data=calendar_data(
                    title=title,
                    detail="日常安排",
                    schedule=json.loads(encode(Schedule(now_local + timedelta(hours=offset_h), "Asia/Shanghai"))),
                    duration_minutes=90,
                ),
            )

        # Verify expanded _DAILY_SCHEDULE_PURPOSES covers creation, followup, and play too.
        for p in ("life", "greeting", "chat", "care", "meal", "affection", "news", "creation", "followup", "play"):
            self.assertIn(p, app.proactive._DAILY_SCHEDULE_PURPOSES)

        # Inject a fake life_context with duplicate bare sleep stubs + 1 real narrative life item!
        app.proactive.life_context = SimpleNamespace(
            candidates=lambda _ctx, _at: SimpleNamespace(
                variants=(
                    (SimpleNamespace(payload=json.dumps({"kind": "sleep", "basis": "executed", "description": "角色开始一段睡眠"}, ensure_ascii=False)),),
                    (SimpleNamespace(payload=json.dumps({"kind": "sleep", "basis": "executed", "description": "角色开始一段睡眠"}, ensure_ascii=False)),),
                    (SimpleNamespace(payload=json.dumps({"kind": "action", "basis": "executed", "description": "整理完肖邦乐谱夹", "summary": "在谱页边记了一行指法"}, ensure_ascii=False)),),
                    (SimpleNamespace(payload=json.dumps({"kind": "action", "basis": "executed", "description": "整理完肖邦乐谱夹", "summary": "在谱页边记了一行指法"}, ensure_ascii=False)),),
                )
            )
        )

        persona_text = app.messages.batch(batch)["role_instruction"]
        app.foreground_prefix_cache.record(ctx, persona_text, role_instruction=persona_text, at=now)
        self.settings(app, {
            "enabled": True,
            "automatic_enabled": True,
            "generation_mode": "two_stage",
            "cache_sharing_proactive": True,
            "enable_llm_proactive_persona_judge": True,
            "proactive_persona_judge_threshold": 62,
            **{p + ".enabled": False for p in ("affection", "care", "play", "repair", "invitation")},
        }).unwrap()

        self.advance(app, 60)
        await self.until(lambda: self.contacts(app) or app.state == "faulted")
        for _ in range(10):
            await self.until(lambda: not app.proactive.active_handles)
            self.advance(app, 5)
            app.contact_schedule.advance()
            await self.until(lambda: not app.contact_schedule.active_handles, seconds=5)
            if "judge" in stage_wires:
                break

        self.assertEqual(set(stage_wires), {"plan", "write", "judge"})
        for stage_name, doc in stage_docs.items():
            primary_purpose = "proactive_draft" if stage_name == "judge" else "contact_intent"
            payload = json.loads(next(m["text"] for m in doc["materials"] if m["purpose"] == primary_purpose))
            self.assertIn("daily_schedule", payload, stage_name)
            titles = [item["title"] for item in payload["daily_schedule"]["items"]]
            self.assertIn("琴房慢练音阶", titles, stage_name)
            self.assertIn("recent_life", payload, stage_name)
            # Duplicate bare "角色开始一段睡眠" filtered out, duplicate action deduplicated to 1!
            self.assertEqual(len(payload["recent_life"]), 1, stage_name)
            self.assertEqual(payload["recent_life"][0]["description"], "整理完肖邦乐谱夹")
            self.assertNotIn("角色开始一段睡眠", json.dumps(payload["recent_life"], ensure_ascii=False))
            # DIALOGUE_INSTRUCTION pruned when multi_turn_history is active!
            self.assertNotIn(DIALOGUE_INSTRUCTION, doc["round_guidance"])

        # Verify plan, write, and judge ALL share byte-identical system prefix AND multi-turn history prefix!
        plan_wire = stage_wires["plan"]
        write_wire = stage_wires["write"]
        judge_wire = stage_wires["judge"]
        for w in (plan_wire, write_wire, judge_wire):
            _assert_strict_alternation(self, w.messages)
            self.assertGreater(len(w.messages), 2)
        self.assertEqual(
            signature_for_payload("demo", write_wire.messages, write_wire.tools).system_hash,
            foreground_system_hash(persona_text),
        )
        self.assertEqual(write_wire.messages[:-1], judge_wire.messages[:-1])
        self.assertEqual(plan_wire.messages[:-1], judge_wire.messages[:-1])

    def test_4_greeting_thought_and_sanitizer_eliminate_stale_role_state_contradiction(self):
        """Defect #4: Greeting thought never freezes stale role_state, and legacy parentheticals are stripped when live role_state exists."""
        shared_rt = SimpleNamespace(read_one=lambda *_a, **_kw: None)
        fake_state = SimpleNamespace(
            runtime=shared_rt,
            read=lambda _ctx, at=None: {"values": {"energy": 38, "sleep": "迷迷糊糊想接着睡"}},
        )
        fake_contacts = SimpleNamespace(
            runtime=shared_rt,
            task_id=lambda _ctx, _opp: "greeting-task-1",
        )
        greeter = GreetingContactEvents(fake_contacts, role_state=fake_state)
        prefs = SimpleNamespace(values={
            "quiet_timezone": "Asia/Shanghai",
            "enable_daily_greetings": True,
            "allow_insomnia_night_message": False,
            "greeting_idle_minutes": 0,
            "greeting_morning_window": "08:00-10:00",
            "greeting_noon_window": "12:00-13:30",
            "greeting_evening_window": "20:00-21:30",
        }, reason=lambda _p: None)
        fake_ctx = SimpleNamespace(key="ctx-greet-1", scope=SimpleNamespace())
        at_morning = datetime(2026, 12, 9, 0, 30, tzinfo=timezone.utc)  # 08:30 CST
        cand = greeter.select(fake_ctx, prefs, at_morning)
        self.assertIsNotNone(cand)
        _opp, intents, _marker = cand
        self.assertNotIn("角色当前自身状态参考", intents[0].thought.summary)

        # Even if an already-persisted thought carried a stale parenthetical, live role_state strips it in both compose and judge!
        stale_thought = "早安窗口机会。（角色当前自身状态参考：精力偏低；正打算接着睡过去）（用户最近睡眠参考：睡足7小时）"
        live_state = {"energy": 76, "sleep": "刚起床洗漱去吃早饭"}
        cleaned = prompts.sanitize_thought_for_live_state(stale_thought, live_state)
        self.assertNotIn("正打算接着睡过去", cleaned)
        self.assertIn("用户最近睡眠参考：睡足7小时", cleaned)

    async def test_5_judge_prescreen_protects_spoken_edges_and_curbs_bland_rewrites(self):
        """Defect #5: Laya moderate-confidence drop escalates instead of killing brief/tsundere lines; judge guidance forbids smoothing."""
        entry = {
            "purpose": "chat",
            "body": "真不理我了？隔着屏幕怎么了，就不能找你待会儿吗？",
            "local": {"local_time": "20:45", "period": "晚上"},
            "awaiting_user_reply": True,
            "unanswered_streak": 1,
            "unanswered_afterglow": True,
        }
        moderate_drop = _MockLayaPrescreen("drop", 0.82)
        verdict_mod = await prescreen_proactive_draft(entry, laya_service=moderate_drop, threshold=65)
        self.assertFalse(verdict_mod.resolved)
        self.assertEqual(verdict_mod.triage, "drop")

        hard_drop = _MockLayaPrescreen("drop", 0.94)
        verdict_hard = await prescreen_proactive_draft(entry, laya_service=hard_drop, threshold=65)
        # Soft-signal policy: Laya never unilaterally drops flagship drafts.
        self.assertFalse(verdict_hard.resolved)
        self.assertEqual(verdict_hard.triage, "drop")

        fast_send = _MockLayaPrescreen("send", 0.83)
        verdict_send = await prescreen_proactive_draft(entry, laya_service=fast_send, threshold=65)
        self.assertTrue(verdict_send.resolved)
        self.assertEqual(verdict_send.triage, "send")

        self.assertIn("绝不把鲜活个性改写成平庸礼貌客服体", background_rules.PROACTIVE_JUDGE_GUIDANCE)
        self.assertIn("熟人轻唤停顿", ai_flavor_question()["criteria"]["natural_human"])

    async def test_6_living_cadence_three_beat_v1_golden_arc_and_foreign_tts_wall_pruning(self):
        """Defect #6: Energy breathing, gentle_call knock, afterglow pre-poke + rhetorical rejoin, and 850-char TTS wall removal."""
        # Beat 1: Quiet lazy evening (energy=38) -> soft_target_chars=(4, 22) + gentle_call unlocked!
        beat1_tel = analyze_recent_cadence(
            (),
            purpose="chat",
            role_energy=38,
            unanswered_streak=0,
            idle_minutes=75,
        )
        self.assertFalse(beat1_tel.forbid_question_ending)
        self.assertEqual(beat1_tel.soft_target_chars, (4, 22))
        self.assertIn("gentle_call", beat1_tel.allowed_postures)
        self.assertIn("tiny_choice_ask", beat1_tel.allowed_postures)
        self.assertTrue(any("4–22字" in d for d in beat1_tel.directives))

        # Beat 2: After 1 question in Beat 1, question endings are STILL allowed (no 1-question-bans-2-turns)!
        beat2_tel = analyze_recent_cadence(
            ({"owner": GROUP, "delivered_at": "2026-12-09T11:30:00+00:00", "text": "屋里静悄悄的，过来陪我待会儿？"},),
            purpose="chat",
            role_energy=40,
            unanswered_streak=1,
            idle_minutes=95,
        )
        self.assertFalse(beat2_tel.forbid_question_ending)
        self.assertIn("gentle_call", beat2_tel.allowed_postures)
        self.assertIn("light_question", beat2_tel.allowed_postures)

        # Beat 3: 39 minutes unanswered afterglow -> afterglow_rejoin unlocked + playful rhetorical retort allowed!
        beat3_tel = analyze_recent_cadence(
            (
                {"owner": GROUP, "delivered_at": "2026-12-09T11:30:00+00:00", "text": "过来陪我待会儿？"},
                {"owner": GROUP, "delivered_at": "2026-12-09T12:00:00+00:00", "text": "喂……"},
            ),
            purpose="followup",
            role_energy=58,
            unanswered_streak=1,
            unanswered_afterglow=True,
            idle_minutes=134,
        )
        self.assertFalse(beat3_tel.forbid_question_ending)
        self.assertEqual(beat3_tel.allowed_postures[0], "afterglow_rejoin")
        self.assertTrue(any("未回余温节奏" in d for d in beat3_tel.directives))
        self.assertIn("轻戳", UNANSWERED_AFTERGLOW_INSTRUCTION)

        # High energy (energy=86) unlocks lively two-beat directive without clamping to 22 chars!
        lively_tel = analyze_recent_cadence(
            ({"owner": GROUP, "delivered_at": "2026-12-09T09:00:00+00:00", "text": "刚把那段高难连音弹顺了，手腕都热起来了。"},),
            purpose="life",
            role_energy=86,
            unanswered_streak=0,
            idle_minutes=50,
        )
        self.assertIsNone(lively_tel.soft_target_chars)
        self.assertTrue(any("精力充沛" in d for d in lively_tel.directives))

        # Foreign TTS 700-char foreground tag wall in voice_policy.extra_prompt MUST be pruned from proactive voice_instruction!
        giant_tts_wall = (
            "【drama-3 超轻气声4条铁律】\n"
            "1. 句首必须插入 [breath] 或 <pc_tts style='whisper'> 标签；\n"
            "2. 每隔 6 个音节插入停顿标记……" + ("超长外语配音标签细则" * 45)
        )
        self.assertGreater(len(giant_tts_wall), 500)
        slim_voice = prompts.voice_instruction(
            VoiceReplyPolicy(language="ja", extra_prompt=giant_tts_wall),
            30,
        )
        self.assertNotIn("drama-3", slim_voice)
        self.assertNotIn("<pc_tts", slim_voice)
        self.assertLess(len(slim_voice), 260)

        # End-to-end unanswered_afterglow with tsundere persona auto-attaches decoupled pre-poke + delivers playful rhetorical rejoin!
        app = await self.enabled()
        ctx = self.contact_context()
        self.settings(app, {
            "enabled": True,
            "automatic_enabled": True,
            "poke_action_enabled": True,
            "poke_action_cooldown_minutes": 0,
            "poke_action_daily_limit": 5,
            "voice_action_enabled": True,
        }).unwrap()
        async def afterglow_writer(_env):
            return answered(json.dumps({
                "decision": "send",
                "text": "真不理我了？隔着屏幕怎么了，就不能找你待会儿吗？",
                "poke_intent": True,
            }, ensure_ascii=False))

        self.model_behavior = afterglow_writer
        opp = self.opportunity("opp-afterglow-rejoin")
        role_text = "性格傲娇嘴硬心软，在熟识的人面前有点黏人爱拌嘴。"
        with patch.object(app.proactive.schedule, "validate_origin", return_value=None):
            res = await app.proactive.contact(
                ctx,
                opp,
                (self.intent(opp, purpose="followup", summary="上一条未回余温"),),
                role_instruction=role_text,
                selection_seed="seed-afterglow-1",
                automatic_origin={"unanswered_afterglow": True, "role_hash": digest(role_text)},
            )
            self.assertTrue(res.is_success, res.failure)
            await self.delivery_state(app, res.unwrap().task.task_id, "delivered")
        self.assertEqual(self.sent[-1].text, "真不理我了？隔着屏幕怎么了，就不能找你待会儿吗？")
        self.assertEqual(self.sent[-1].poke, PokePlan(count=1))

    def test_7_unanswered_multi_hour_timeline_degluing_kv_cache_invariance_and_prompt_slimming(self):
        """Defect #7: 15-hour unanswered proactive sends split cleanly with immutable silence anchors (0% KV-cache churn) + slim round_guidance."""
        dialogue = [
            {"role": "user", "text": "晚安啦，明天见", "received_at": "2026-12-07T21:04:00+00:00"},       # 12-08 05:04 CST
            {"role": "assistant", "text": "干嘛突然这么乖", "delivered_at": "2026-12-07T21:05:01+00:00"},   # 12-08 05:05 CST bubble 1
            {"role": "assistant", "text": "快去睡吧，别又熬夜", "delivered_at": "2026-12-07T21:05:04+00:00"},  # 12-08 05:05 CST bubble 2 (3s gap -> merged!)
        ]
        history_at_noon = [
            {"role": "assistant", "text": "好困啊，冬天就该赖在被窝里", "delivered_at": "2026-12-08T01:31:00+00:00"},  # 09:31 CST (+4h26m -> split!)
            {"role": "assistant", "text": "下午试音还得挑礼服，麻烦死了", "delivered_at": "2026-12-08T05:31:00+00:00"},  # 13:31 CST (+4h -> split!)
        ]
        history_at_night = [
            *history_at_noon,
            {"role": "assistant", "text": "本想写两句随笔，眼皮重得只想发呆", "delivered_at": "2026-12-08T12:11:00+00:00"},  # 20:11 CST (+6h40m -> split!)
        ]

        turns_noon = extract_multi_turn_history(
            dialogue, history_at_noon, max_turns=8, timezone_name="Asia/Shanghai",
        )
        turns_night = extract_multi_turn_history(
            dialogue, history_at_night, max_turns=8, timezone_name="Asia/Shanghai",
        )

        # 1. Short 3-second passive reply bubbles stay merged, while 4h+ unanswered proactive messages are NEVER glued into one bubble!
        self.assertEqual(turns_night[0], ("user", "晚安啦，明天见"))
        self.assertEqual(turns_night[1], ("assistant", "干嘛突然这么乖\n快去睡吧，别又熬夜"))
        self.assertEqual(turns_night[2], ("user", "（静默至 09:31，期间未收到对方新消息）"))
        self.assertEqual(turns_night[3], ("assistant", "好困啊，冬天就该赖在被窝里"))
        self.assertEqual(turns_night[4], ("user", "（静默至 13:31，期间未收到对方新消息）"))
        self.assertEqual(turns_night[5], ("assistant", "下午试音还得挑礼服，麻烦死了"))
        self.assertEqual(turns_night[6], ("user", "（静默至 20:11，期间未收到对方新消息）"))
        self.assertEqual(turns_night[7], ("assistant", "本想写两句随笔，眼皮重得只想发呆"))

        # 2. Strict role alternation & 100% KV-cache prefix byte invariance across hours!
        for idx in range(1, len(turns_night)):
            self.assertNotEqual(turns_night[idx - 1][0], turns_night[idx][0])
        self.assertEqual(turns_night[:len(turns_noon)], turns_noon)

        # 3. apply_cache_sharing strips duplicate recent_private_dialogue, confirmed_background_message, AND dead DIALOGUE_INSTRUCTION!
        scope = ScopeRef(
            "inst-slim", "onebot", ScopeKind.PRIVATE, "u-slim",
            bot_id="bot-slim", account_id="acc-slim", conversation_id="conv-slim", session_id="sess-slim",
        )
        principal = AuthenticatedHostPrincipal("inst-slim", "host-slim", "onebot", "u-slim", "bot-slim", "acc-slim")
        role_ref = SubjectRef("inst-slim", SubjectKind.BOT, "role-slim")
        trigger = BackgroundPromptTrigger("opp-slim", principal, scope, datetime(2026, 12, 9, 0, 30, tzinfo=timezone.utc))
        raw_req = PromptRequest(
            trigger,
            "你是角色设定。",
            SealedForegroundContext((
                PromptMaterial(GROUP, "contact_intent", '{"purpose":"日常问候"}'),
                PromptMaterial("conversation.private_history", "recent_private_dialogue", '{"role":"user","text":"晚安啦"}'),
                PromptMaterial("delivery.history", "confirmed_background_message", '{"role":"assistant","text":"好困啊"}'),
                PromptMaterial("delivery.history", "dedup_candidate", '{"role":"assistant","text":"本想写两句随笔"}'),
            ), (), ()),
            "sys",
            SimpleNamespace(role=role_ref, scope=scope),
            output_format="proactive_contact",
            user_instruction=background_rules.CONTACT_GUIDANCE + "\n" + DIALOGUE_INSTRUCTION + "\n" + prompts.DEDUP_INSTRUCTION,
        )
        shared_req = apply_cache_sharing(
            raw_req,
            shared_system_prefix="你是角色设定。",
            multi_turn_history=turns_night,
        )
        kept_purposes = {m.purpose for m in shared_req.context.materials}
        self.assertNotIn("recent_private_dialogue", kept_purposes)
        self.assertNotIn("confirmed_background_message", kept_purposes)
        self.assertIn("contact_intent", kept_purposes)
        self.assertIn("dedup_candidate", kept_purposes)
        self.assertNotIn(DIALOGUE_INSTRUCTION, shared_req.user_instruction)

        # 4. Director-style slimmed guidance stays compact (well below old 6,180-char wall).
        full_daily_guidance = "\n".join((
            background_rules.CONTACT_GUIDANCE,
            background_rules.CONTACT_EVIDENCE,
            background_rules.CONTACT_FORMAT,
            prompts.PURPOSE_INSTRUCTIONS["greeting"],
            prompts.DEDUP_INSTRUCTION,
            prompts.REACTION_INSTRUCTION,
            prompts.POKE_INSTRUCTION,
            prompts.TIMING_ANCHOR_INSTRUCTION,
        ))
        self.assertLess(len(full_daily_guidance), 2100)


if __name__ == "__main__":
    unittest.main()
