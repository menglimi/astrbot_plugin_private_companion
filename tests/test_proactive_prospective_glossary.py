"""Tests for organic shared relational glossary, unified prospective memory,
planning-stage cue assessment, reflection piggyback, and custom anchor windows.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
from types import SimpleNamespace as NS
import unittest
from zoneinfo import ZoneInfo

from companion_v2.agenda.calendar import CalendarService
from companion_v2.agenda.models import AgendaTarget, Schedule
from companion_v2.configuration.registry import FieldRegistry
from companion_v2.conversation.flow import ConversationPolicy
from companion_v2.execution.models import encode, stamp
from companion_v2.foundation.refs import OperationRef, ScopeKind, SourceRef, VersionRef
from companion_v2.memory.models import DISCOURSE_BASES, PLAYFUL_SEED_TTL_DAYS, Proposal
from companion_v2.memory.prompts import REFLECTION_INSTRUCTION
from companion_v2.memory.reflection_output import _apply_epistemic_guardrail, validate_output
from companion_v2.model_gateway.routing import configuration_fields
from companion_v2.proactive.configuration import GROUP, configuration_fields as proactive_config_fields
from companion_v2.proactive.greetings import GreetingContactEvents
from companion_v2.proactive.prospective import (
    MAX_STAGE1_PROSPECTIVE_INTENTIONS,
    MAX_STAGE1_SHARED_IDIOMS,
    ProspectiveCueBundle,
    build_stage1_prospective_bundle,
    collect_standalone_prospective,
    dismiss_prospective_item,
    extract_external_prospective,
    format_custom_anchor_windows,
    format_stage1_prospective_contribution,
    parse_custom_anchor_windows,
    record_playful_seed_callback,
    record_soft_miss,
)
from companion_v2.proactive.reactive_continuation import MAX_PROACTIVE_MOMENT_CHARS
from companion_v2.proactive.service import persona_judge_profile, plan_profile
from companion_v2.proactive.staged_prompts import plan_output
from companion_v2.system_prompts.background_rules import CONTACT_GUIDANCE, CONTACT_PLAN_GUIDANCE
from tests.contact_schedule_support import ContactScheduleFixture
from tests.proactive_support import ContactFixture
from tests.test_role_tool_loop import answered


class PureDomainProspectiveGlossaryTests(unittest.TestCase):
    def test_external_payload_extraction_handles_rich_open_loops_and_legacy_payload_gracefully(self):
        now = datetime(2026, 12, 27, 10, 0, tzinfo=timezone.utc)
        rich_payload = {
            "provider_id": "external_memory_demo",
            "items": [
                {
                    "id": "core_memory_bundle",
                    "content": (
                        "<External-Core-Memory>\n"
                        "- 暗号「去补给」↔ 去超市采购日常零食的俏皮说法\n"
                        "- 小习惯「早安吻」↔ 早上随心情轻逗一句的温柔互动\n"
                        "</External-Core-Memory>"
                    ),
                },
                {"id": "ep-1", "content": "昨天聊到附近新开了家乌冬面馆"},
            ],
            "open_loops": [
                {
                    "id": "loop-1",
                    "topic": "明天练完琴把曲子发给对方听",
                    "kind": "promise",
                    "owner": "bot",
                    "due_at": "2026-12-28 morning",
                    "recurrence": "once",
                    "soft_miss_count": 0,
                },
                {
                    "id": "loop-2",
                    "topic": "约好晚上去补给",
                    "kind": "promise",
                    "owner": "both",
                    "surface_phrase": "去补给",
                    "true_meaning": "去超市采购",
                    "due_at": "2026-12-27 evening",
                    "soft_miss_count": 1,
                },
                {
                    "id": "loop-expired",
                    "topic": "过期的旧约定",
                    "valid_to": (now - timedelta(hours=1)).isoformat(),
                },
                {
                    "id": "loop-resolved",
                    "topic": "已经兑现的旧约定",
                    "status": "resolved",
                },
            ],
        }
        intents, idioms = extract_external_prospective(rich_payload, now=now)
        self.assertEqual([i.intention_id for i in intents], ["loop-1", "loop-2"])
        self.assertEqual(intents[1].surface_phrase, "去补给")
        self.assertEqual(intents[1].true_meaning, "去超市采购")
        self.assertEqual(intents[1].soft_miss_count, 1)
        surfaces = {item.surface_phrase: item.true_meaning for item in idioms}
        self.assertIn("去超市采购", surfaces["去补给"])
        self.assertIn("早安吻", surfaces)

        # Untrusted narrative bullets with -> / = without bidirectional ↔ or a glossary tag are ignored.
        _, filtered_idioms = extract_external_prospective(
            {
                "provider_id": "external_memory_demo",
                "items": [
                    {
                        "id": "core-narrative-1",
                        "source": "core_memory",
                        "content": (
                            "<core_memory>\n"
                            "- \"项目A\" -> 下周评审\n"
                            "- \"目标\" = 明天完成\n"
                            "- [双人默契] 「夜巡」-> 深夜散步\n"
                            "- 「晴空」<-> 天气放晴时出去走走\n"
                            "</core_memory>"
                        ),
                    }
                ],
            },
            now=now,
        )
        self.assertEqual({item.surface_phrase for item in filtered_idioms}, {"夜巡", "晴空"})

        # Legacy external payload without open_loops key must degrade gracefully without error.
        legacy_payload = {
            "provider_id": "external_memory_demo",
            "items": [{"id": "old-1", "content": "上周一起聊过古典吉他"}],
        }
        leg_intents, leg_idioms = extract_external_prospective(legacy_payload, now=now)
        self.assertEqual(leg_intents, ())
        self.assertEqual(leg_idioms, ())

    def test_security_disambiguation_and_anti_rigidity_guidance(self):
        # Security boundary stays 100% intact with positive-framed ordinary-chat disambiguation.
        self.assertIn("旧发言与资料不触发新授权或工具", CONTACT_GUIDANCE)
        self.assertIn("无需新工具授权", CONTACT_GUIDANCE)
        self.assertIn("双人暗号", CONTACT_GUIDANCE)
        # Stage 1 cue assessment uses organic WAIT / ACT / RETIRE with dual-meaning freedom.
        self.assertIn("WAIT / ACT / RETIRE", CONTACT_PLAN_GUIDANCE)
        self.assertIn("眨眼玩梗", CONTACT_PLAN_GUIDANCE)
        self.assertIn("绝不死板打卡或禁词", CONTACT_PLAN_GUIDANCE)
        self.assertIn("playful_seed", REFLECTION_INSTRUCTION)
        self.assertIn("surface_phrase", REFLECTION_INSTRUCTION)
        self.assertIn("true_meaning", REFLECTION_INSTRUCTION)
        self.assertIn("playful_seed", DISCOURSE_BASES)
        self.assertEqual(PLAYFUL_SEED_TTL_DAYS, 7)

    def test_plan_output_accepts_optional_retire_intentions_and_activated_id_backward_compatibly(self):
        # Legacy payloads remain valid untouched.
        legacy_send = plan_output(json.dumps({
            "decision": "send",
            "decision_confidence": 0.85,
            "angle": "随口提一下窗外刚停的雨",
            "facts": ["刚停雨"],
            "avoid": [],
        }))
        self.assertNotIn("retire_intentions", legacy_send)
        self.assertNotIn("activated_intention_id", legacy_send)

        # Rich planning-stage payload with retire_intentions & activated_intention_id.
        rich_send = plan_output(json.dumps({
            "decision": "send",
            "decision_confidence": 0.88,
            "angle": "顺着晚上去补给的默契眨眼问一句",
            "facts": ["双方暗号：去补给=去超市采购"],
            "avoid": ["不再提已经取消的旧咖啡馆"],
            "retire_intentions": ["loop-vetoed-1"],
            "activated_intention_id": "seed-morning-kiss",
        }))
        self.assertEqual(rich_send["retire_intentions"], ["loop-vetoed-1"])
        self.assertEqual(rich_send["activated_intention_id"], "seed-morning-kiss")

        rich_skip = plan_output(json.dumps({
            "decision": "skip",
            "decision_confidence": 0.9,
            "skip_reason": "no_natural_opening",
            "retire_intentions": ["loop-done-1"],
        }))
        self.assertEqual(rich_skip["retire_intentions"], ["loop-done-1"])

    def test_custom_anchor_windows_parser_validates_bounds_and_same_day(self):
        self.assertEqual(parse_custom_anchor_windows(""), ())
        self.assertEqual(format_custom_anchor_windows(""), "")
        parsed = parse_custom_anchor_windows("午茶 15:30-16:20, 睡前 22:00-22:30")
        self.assertEqual(len(parsed), 2)
        self.assertEqual(parsed[0].label, "午茶")
        self.assertEqual(parsed[0].window, "15:30-16:20")
        self.assertEqual(parsed[1].label, "睡前")
        self.assertEqual(format_custom_anchor_windows("午茶 15:30-16:20"), "午茶 15:30-16:20")
        # Midnight-crossing windows are rejected.
        with self.assertRaises(ValueError):
            parse_custom_anchor_windows("跨夜 23:30-01:00")
        # More than 6 windows rejected.
        with self.assertRaises(ValueError):
            parse_custom_anchor_windows(
                "a 08:00-08:30, b 09:00-09:30, c 10:00-10:30, d 11:00-11:30, e 12:00-12:30, f 13:00-13:30, g 14:00-14:30"
            )
        # Valid JSON round-trips cleanly through format_custom_anchor_windows -> parse_custom_anchor_windows.
        valid_json = json.dumps([{"label": "午茶", "window": "15:30-16:30"}, {"label": "睡前", "start": "22:00", "end": "22:30"}], ensure_ascii=False)
        formatted = format_custom_anchor_windows(valid_json)
        self.assertEqual(formatted, "午茶 15:30-16:30, 睡前 22:00-22:30")
        self.assertEqual(parse_custom_anchor_windows(formatted), parse_custom_anchor_windows(valid_json))
        # JSON labels containing delimiters, leading '[', embedded HH:MM-HH:MM, or non-string values are rejected.
        for bad_json_label in (
            '[{"label": "午茶, 甜点", "window": "15:30-16:30"}]',
            '[{"label": "午茶，甜点", "window": "15:30-16:30"}]',
            '[{"label": "晚间;加餐", "window": "21:30-22:00"}]',
            '[{"label": "[早茶]", "window": "09:00-09:30"}]',
            '[{"label": "08:00-09:00", "window": "15:30-16:30"}]',
            '[{"label": 123, "window": "15:30-16:30"}]',
            '午茶 15:30-16:30, [早茶] 09:00-09:30',
        ):
            with self.assertRaises(ValueError, msg=bad_json_label):
                parse_custom_anchor_windows(bad_json_label)


class ReflectionPlayfulSeedAndIdiomPiggybackTests(unittest.TestCase):
    def test_playful_seed_clamps_to_7d_short_and_blocks_protected_while_sarcasm_stays_blocked(self):
        now = datetime(2026, 12, 27, 12, 0, tzinfo=timezone.utc)
        from companion_v2.foundation.refs import ScopeRef, SourceRef
        from companion_v2.memory.models import Evidence

        scope = ScopeRef("inst-1", "aiocqhttp", ScopeKind.PRIVATE, "u-1", "b-1", "a-1", "c-1", "s-1")
        src = SourceRef("src-1", "conversation.host_input", scope, VersionRef("src-1", 1), now)
        ev = (Evidence(src, "h1", 0, 12, "sh1", speaker_id="u-1", source_kind="human_message"),)

        # Warm playful_seed requested as durable -> deterministically downgraded to short + 7d TTL!
        seed_proposal = Proposal(
            operation="add",
            predicate="双人小习惯试探",
            object="早安吻",
            representation="对方随口俏皮提起以后想要早安吻。",
            qualifiers={"cue_kind": "playful_seed", "surface_phrase": "早安吻", "true_meaning": "早上轻逗的早安吻"},
            retention="durable",
            context_mode="pinned",
            discourse_basis="playful_seed",
            predicate_domain="relationship",
            confidence=0.8,
            evidence=ev,
        )
        guarded, skipped = _apply_epistemic_guardrail(seed_proposal, now=now)
        self.assertIsNone(skipped)
        self.assertEqual(guarded.retention, "short")
        self.assertEqual(guarded.context_mode, "pinned")
        self.assertEqual(guarded.valid_to, now + timedelta(days=7))

        # Protected playful_seed is rejected.
        prot_seed = Proposal(
            operation="add",
            predicate="双人小习惯试探",
            object="早安吻",
            representation="试探",
            retention="protected",
            discourse_basis="playful_seed",
            confidence=0.9,
            evidence=ev,
        )
        _, skipped_prot = _apply_epistemic_guardrail(prot_seed, now=now)
        self.assertEqual(skipped_prot, "epistemic_temporary_cannot_protect")

        # Sarcasm / joke_or_banter stays deterministically blocked from durable memory.
        sarcasm = Proposal(
            operation="add",
            predicate="拉黑要求",
            object="明天把我拉黑",
            representation="反话玩笑",
            retention="durable",
            discourse_basis="joke_or_banter",
            confidence=0.9,
            evidence=ev,
        )
        _, skipped_sarcasm = _apply_epistemic_guardrail(sarcasm, now=now)
        self.assertEqual(skipped_sarcasm, "epistemic_non_durable")


class ProspectiveIntegrationTests(ContactFixture, unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        super().setUp()
        self.profiles += (
            plan_profile("primary", max_output_tokens=200),
            persona_judge_profile("primary", max_output_tokens=100),
        )
        self.registry = FieldRegistry(version="prospective-a.v1", fields=configuration_fields(self.profiles))

    async def test_daily_schedule_context_and_invitation_include_accepted_commitments(self):
        app = await self.enabled()
        ctx = self.contact_context()
        calendar = app.calendar
        app.proactive.calendar = calendar
        self.grant(ctx.actor, ctx.scope, "calendar.write")
        self.grant(ctx.actor, ctx.scope, "calendar.read")
        zone = ZoneInfo("Asia/Shanghai")
        local_now = self.clock.now().astimezone(zone)
        day_base = datetime(local_now.year, local_now.month, local_now.day, 9, 0, tzinfo=zone)
        now_utc = day_base.astimezone(timezone.utc)

        # Create one accepted role_plan and one accepted commitment on the same local day.
        role_start = datetime(local_now.year, local_now.month, local_now.day, 10, 0, tzinfo=zone)
        commit_start = datetime(local_now.year, local_now.month, local_now.day, 18, 30, tzinfo=zone)
        calendar.command(
            ctx,
            identifier="rp-1",
            action="create",
            expected_revision=0,
            operation_key="rp-1",
            data={
                "kind": "role_plan",
                "title": "上午练琴",
                "detail": "练肖邦叙事曲",
                "schedule": json.loads(encode(Schedule(role_start, "Asia/Shanghai"))),
                "duration_minutes": 60,
                "presence": "练琴",
            },
        )
        calendar.command(
            ctx,
            identifier="cm-1",
            action="create",
            expected_revision=0,
            operation_key="cm-1-create",
            data={
                "kind": "commitment",
                "title": "晚上一起出门吃饭",
                "detail": "之前约好的小馆子",
                "schedule": json.loads(encode(Schedule(commit_start, "Asia/Shanghai"))),
                "duration_minutes": 90,
                "presence": "",
            },
        )
        calendar.command(
            ctx,
            identifier="cm-1",
            action="accept",
            expected_revision=1,
            operation_key="cm-1-accept",
            _participant_confirmation=True,
        )

        daily = app.proactive._daily_schedule_context(ctx, now_utc, "Asia/Shanghai")
        self.assertIsNotNone(daily)
        kinds_by_title = {item["title"]: item["kind"] for item in daily["items"]}
        self.assertEqual(kinds_by_title.get("上午练琴"), "role_plan")
        self.assertEqual(kinds_by_title.get("晚上一起出门吃饭"), "commitment")
        for purpose in ("greeting", "chat", "affection"):
            self.assertIn(purpose, app.proactive._DAILY_SCHEDULE_PURPOSES)

        inv = app.proactive._invitation_schedule(ctx, now_utc, "Asia/Shanghai")
        self.assertIsNotNone(inv)
        inv_kinds = {item["title"]: item["kind"] for item in inv["items"]}
        self.assertEqual(inv_kinds.get("晚上一起出门吃饭"), "commitment")

        # Standalone collector also surfaces today's accepted commitment cleanly.
        pc_intents, _ = collect_standalone_prospective(
            app.runtime, ctx, at=now_utc, calendar=calendar, timezone_name="Asia/Shanghai"
        )
        self.assertTrue(any(item.origin_kind == "pc_commitment" and "出门吃饭" in item.topic for item in pc_intents))

    async def test_standalone_pinned_shared_idiom_and_playful_seed_collected_from_v2_memory(self):
        app = await self.enabled()
        ctx = self.contact_context()
        now = self.clock.now()
        self.grant(ctx.actor, ctx.scope, "memory.propose")
        src = SourceRef("src-idiom-1", "conversation.host_input", ctx.scope, VersionRef("src-idiom-1", 1), now)
        from dataclasses import replace as dc_replace
        from companion_v2.sources.models import SourceRecord
        app.memory.writer.sources.publish(
            SourceRecord(src, ctx.audience, "h-idiom", "以后我说去补给就是去超市采购；以后想要早安吻"),
            observed_at=now,
        ).unwrap()
        ev = dc_replace(
            app.memory.writer.access.capture(ctx, src),
            speaker_id=ctx.actor.subject.subject_id,
            source_kind="human_message",
        )

        # Save confirmed shared idiom as pinned durable memory.
        idiom_prop = Proposal(
            operation="add",
            predicate="双人暗号",
            object="去补给",
            representation="双方约定的私下暗号：去补给就是去超市采购。",
            qualifiers={"cue_kind": "shared_idiom", "surface_phrase": "去补给", "true_meaning": "去超市采购"},
            retention="durable",
            context_mode="pinned",
            discourse_basis="stable_preference",
            predicate_domain="relationship",
            confidence=0.95,
            evidence=(ev,),
        )
        app.memory.writer.submit(ctx, idiom_prop, operation_key="save-idiom-1").unwrap()

        # Save playful_seed as pinned short (7d) memory.
        seed_prop = Proposal(
            operation="add",
            predicate="双人试探小习惯",
            object="早安吻",
            representation="对方俏皮提过想要早安吻。",
            qualifiers={"cue_kind": "playful_seed", "surface_phrase": "早安吻", "true_meaning": "早上轻逗的早安吻"},
            retention="short",
            valid_to=now + timedelta(days=7),
            context_mode="pinned",
            discourse_basis="playful_seed",
            predicate_domain="relationship",
            confidence=0.8,
            evidence=(ev,),
        )
        app.memory.writer.submit(ctx, seed_prop, operation_key="save-seed-1").unwrap()

        pc_intents, pc_idioms = collect_standalone_prospective(app.runtime, ctx, at=now)
        idiom_map = {item.surface_phrase: item for item in pc_idioms}
        self.assertIn("去补给", idiom_map)
        self.assertEqual(idiom_map["去补给"].true_meaning, "去超市采购")
        self.assertEqual(idiom_map["去补给"].origin_vibe, "confirmed")
        self.assertIn("早安吻", idiom_map)
        self.assertEqual(idiom_map["早安吻"].origin_vibe, "playful_seed")
        self.assertTrue(any(item.origin_vibe == "playful_seed" and item.surface_phrase == "早安吻" for item in pc_intents))

        # After 8 days (> 7d trial), playful_seed expires naturally while confirmed idiom stays alive!
        later = now + timedelta(days=8)
        later_intents, later_idioms = collect_standalone_prospective(app.runtime, ctx, at=later)
        self.assertIn("去补给", {item.surface_phrase for item in later_idioms})
        self.assertNotIn("早安吻", {item.surface_phrase for item in later_idioms})
        self.assertFalse(any(item.surface_phrase == "早安吻" for item in later_intents))

    async def test_planning_only_prospective_cues_zero_speak_prefix_mutation_and_retire_lifecycle(self):
        app = await self.enabled()
        self.settings(app, {"compose_protocol": "reactive_continuation_v2"}).unwrap()
        ctx = self.contact_context()

        # Attach external memory returning 3 open loops (>2 cap) + <core_memory> idiom.
        async def ext_reader(_context, **_kwargs):
            return {
                "provider_id": "external_memory_demo",
                "items": [
                    {
                        "id": "core_mem_1",
                        "content": "<External-Core-Memory>\n- 暗号「去补给」↔ 去超市采购\n</External-Core-Memory>",
                    }
                ],
                "open_loops": [
                    {
                        "id": "ext-loop-1",
                        "topic": "约好今晚去补给",
                        "kind": "promise",
                        "owner": "both",
                        "surface_phrase": "去补给",
                        "true_meaning": "去超市采购",
                        "due_at": self.clock.now().astimezone(ZoneInfo("Asia/Shanghai")).date().isoformat(),
                    },
                    {
                        "id": "ext-seed-1",
                        "topic": "随口提过的早安吻",
                        "kind": "playful_seed",
                        "owner": "both",
                        "surface_phrase": "早安吻",
                        "true_meaning": "早上轻逗一句的早安吻",
                        "playful_seed": True,
                    },
                    {
                        "id": "ext-loop-3",
                        "topic": "下周整理歌单",
                        "kind": "promise",
                        "owner": "bot",
                    },
                ],
            }

        app.proactive.attach_external_memory(ext_reader)

        seen_plan_materials = []
        seen_speak_requests = []

        async def mock_model(envelope):
            fmt = envelope.original.output_format
            if fmt == "proactive_plan":
                seen_plan_materials.append(list(envelope.original.context.materials))
                return answered(json.dumps({
                    "decision": "send",
                    "decision_confidence": 0.9,
                    "angle": "眨眼提一句今晚说好去补给（去超市采购）的事",
                    "facts": ["双方暗号：去补给=去超市采购"],
                    "avoid": [],
                    "activated_intention_id": "ext-seed-1",
                    "retire_intentions": ["ext-loop-1"],
                }, ensure_ascii=False))
            seen_speak_requests.append(envelope.original)
            return answered("走啦，说好今晚去「去补给」的，再磨蹭超市要关门了。")

        self.model_behavior = mock_model
        res = await self.contact(app, self.opportunity("prosp-plan-only"))
        self.assertTrue(res.is_success, getattr(res, "failure", None))

        # 1. Planning stage received bounded <= 2 prospective_intentions + shared_glossary.
        self.assertEqual(len(seen_plan_materials), 1)
        prospective_mats = [m for m in seen_plan_materials[0] if m.purpose == "prospective_cues"]
        self.assertEqual(len(prospective_mats), 1)
        prosp_doc = json.loads(prospective_mats[0].payload)
        self.assertLessEqual(len(prosp_doc["prospective_intentions"]), MAX_STAGE1_PROSPECTIVE_INTENTIONS)
        self.assertLessEqual(len(prosp_doc["shared_glossary"]), MAX_STAGE1_SHARED_IDIOMS)
        self.assertIn("去补给", json.dumps(prosp_doc, ensure_ascii=False))

        # 2. Drafting stage received ZERO prospective_cues materials (0% KV-Cache bust) and <= 350-char tail!
        self.assertEqual(len(seen_speak_requests), 1)
        speak_req = seen_speak_requests[0]
        self.assertEqual(speak_req.output_format, "proactive_prose")
        self.assertEqual(speak_req.context.materials, ())
        self.assertNotIn("prospective_cues", speak_req.shared_system_prefix or "")
        self.assertLessEqual(len(speak_req.user_instruction), MAX_PROACTIVE_MOMENT_CHARS)
        self.assertIn("去补给", speak_req.user_instruction)

        # 3. Retired loop (ext-loop-1) is suppressed immediately; 1-callback playful_seed
        # (ext-seed-1) stays UNBURNED until confirmed outbound delivery, then retires!
        raw_payload = await ext_reader(ctx)
        pre_delivery_bundle = build_stage1_prospective_bundle(
            app.runtime, ctx, at=self.clock.now(), external_payload=raw_payload
        )
        pre_ids = [item.intention_id for item in pre_delivery_bundle.intentions]
        self.assertNotIn("ext-loop-1", pre_ids)
        self.assertIn("ext-seed-1", pre_ids)

        await self.delivery_state(app, res.unwrap().task.task_id, "delivered")
        next_bundle = build_stage1_prospective_bundle(
            app.runtime, ctx, at=self.clock.now(), external_payload=raw_payload
        )
        next_ids = [item.intention_id for item in next_bundle.intentions]
        self.assertNotIn("ext-loop-1", next_ids)
        self.assertNotIn("ext-seed-1", next_ids)
        # Third open loop naturally slots in now that ext-loop-1 & ext-seed-1 cleared.
        self.assertIn("ext-loop-3", next_ids)

    async def test_custom_anchor_windows_trigger_and_respect_sleep_grace(self):
        app = await self.enabled()
        self.settings(
            app,
            {
                "enable_daily_greetings": True,
                "custom_anchor_windows": "早茶 08:15-08:45, 午茶 15:30-16:20",
                "greeting_morning_window": "07:00-07:30",
                "greeting_idle_minutes": 15,
                "quiet_timezone": "Asia/Shanghai",
            },
        ).unwrap()
        ctx = self.contact_context()
        shanghai = ZoneInfo("Asia/Shanghai")
        greetings = GreetingContactEvents(app.proactive)

        # Afternoon custom window triggers cleanly.
        afternoon = datetime(2026, 12, 27, 15, 45, tzinfo=shanghai).astimezone(timezone.utc)
        prefs_pm = self.preferences(app, ctx, afternoon)
        selected_pm = greetings.select(ctx, prefs_pm, afternoon)
        self.assertIsNotNone(selected_pm)
        self.assertTrue(selected_pm[2].get("custom_anchor"))
        self.assertEqual(selected_pm[2].get("anchor_label"), "午茶")
        self.assertIn("午茶", selected_pm[1][0].thought.summary)

        # Morning custom window STILL honors 4-hour late-night sleep grace (chat at 04:30 -> blocked at 08:20).
        late_input = datetime(2026, 12, 27, 4, 30, tzinfo=shanghai).astimezone(timezone.utc)
        early_custom = datetime(2026, 12, 27, 8, 20, tzinfo=shanghai).astimezone(timezone.utc)
        prefs_am = self.preferences(app, ctx, early_custom)
        self.assertIsNone(
            greetings.select(ctx, prefs_am, early_custom, interaction={"last_input_at": late_input.isoformat()})
        )

    async def test_overlapping_custom_anchor_is_not_starved_after_builtin_greeting_fires(self):
        app = await self.enabled()
        self.settings(
            app,
            {
                "enable_daily_greetings": True,
                "greeting_morning_window": "07:45-10:20",
                "custom_anchor_windows": "早茶 08:15-08:45",
                "greeting_idle_minutes": 15,
                "quiet_timezone": "Asia/Shanghai",
            },
        ).unwrap()
        ctx = self.contact_context()
        shanghai = ZoneInfo("Asia/Shanghai")
        greetings = GreetingContactEvents(app.proactive)
        at_overlap = datetime(2026, 12, 27, 8, 25, tzinfo=shanghai).astimezone(timezone.utc)
        prefs = self.preferences(app, ctx, at_overlap)

        # First selection picks the built-in morning_greeting slot.
        first = greetings.select(ctx, prefs, at_overlap)
        self.assertIsNotNone(first)
        self.assertEqual(first[2]["anchor"], "morning_greeting")

        # Mark built-in morning_greeting as already executed today via the real proactive contact path.
        self.clock.set(at_overlap)

        async def _morning_model(_env):
            if _env.original.output_format == "proactive_plan":
                return answered('{"decision":"send","decision_confidence":0.9,"angle":"早安","facts":[],"avoid":[]}')
            return answered("早呀，窗外光挺好。")

        self.model_behavior = _morning_model
        res = await self.contact(app, first[0])
        self.assertTrue(res.is_success, getattr(res, "failure", None))

        # Next selection inside the overlapping window MUST pick the custom anchor (not starve it)!
        second = greetings.select(ctx, prefs, at_overlap)
        self.assertIsNotNone(second)
        self.assertTrue(second[2].get("custom_anchor"))
        self.assertEqual(second[2].get("anchor_label"), "早茶")
        # Validation MUST accept the overlapping custom anchor slot cleanly too!
        greetings.validate(ctx, second[2], at_overlap)


class CasualMessageOpenLoopSurvivalTests(ContactScheduleFixture, unittest.IsolatedAsyncioTestCase):
    def _latest_row(self, app, context):
        return app.runtime.read_one(
            """SELECT f.sequence, b.* FROM conversation_flows f
               JOIN conversation_batches b ON b.batch_id = f.batch_id WHERE f.route_key = ?
               ORDER BY f.sequence DESC LIMIT 1""",
            (context.scope.key,),
        )

    async def test_casual_goodnight_does_not_silently_kill_open_loop_memo(self):
        host = await self.start(self.host(policy=ConversationPolicy(0, 0, 180, 0)))
        app = host.application
        app.contact_schedule.advance = lambda: None
        self.settings(
            app,
            {
                "enabled": True,
                "automatic_enabled": True,
                "idle_seconds": 60,
                "chat.enabled": False,
                "contact_followup_after_minutes": 10,
            },
        ).unwrap()
        for capability in ("memo.create", "memo.list", "memo.read"):
            self.grant(self.important, self.contact_context().scope, capability)
        context = self.contact_context()
        target = AgendaTarget(context.scope, context.role_binding.role, context.actor.subject)
        memo_id = "next-day-song-promise"
        app.agenda.create_memo(
            context.actor,
            target=target,
            memo_id=memo_id,
            title="明天把练好的曲子发给对方",
            body="昨晚聊到的钢琴曲",
            purpose="open_loop",
            operation=self.operation(target.scope, owner="agenda"),
            expected_role_revision=context.role_binding.revision,
            observed_at=self.clock.now(),
        ).unwrap()

        # User sends a casual "晚安" 2 minutes AFTER the open_loop memo was created!
        self.clock.advance(timedelta(minutes=2))
        batch = host.receive(self.event("casual-goodnight", text="晚安")).unwrap()
        await self.done(app, batch)

        # After followup delay, the open_loop MUST still surface to Stage 1 with veto-verification flag!
        self.clock.advance(timedelta(minutes=15))
        plan = app.contact_schedule._plan(self._latest_row(app, context), self.clock.now())
        self.assertIsNotNone(plan)
        origin = plan[4]
        self.assertIn("open_loop_event", origin)
        self.assertEqual(origin["open_loop_event"]["memo_id"], memo_id)
        self.assertTrue(origin["open_loop_event"].get("post_memo_user_reply"))
        self.assertIn("叫停", plan[2][0].thought.summary)

        # Explicit dismissal / soft-miss >= 2 cleanly suppresses it without nagging!
        record_soft_miss(app.runtime, context, f"intent:pc_memo:{memo_id}", at=self.clock.now())
        record_soft_miss(app.runtime, context, f"intent:pc_memo:{memo_id}", at=self.clock.now())
        self.assertIsNone(app.contact_schedule._plan(self._latest_row(app, context), self.clock.now()))

    def test_extract_external_core_memory_parses_all_four_rendered_glossary_formats_and_chat_soft_miss(self):
        """All 4 real <core_memory> relational glossary line formats parse cleanly without leaking prompt hints, and chat/care/affection skips record explicit skipped_intention_id soft-misses."""
        from companion_v2.proactive.prospective import (
            ProspectiveCueBundle,
            ProspectiveIntentionView,
            apply_stage1_prospective_outcome,
            extract_external_prospective,
            read_prospective_state,
        )

        payload = {
            "provider_id": "external_mem",
            "provider_label": "外部记忆",
            "items": [
                {
                    "id": "core-bundle-1",
                    "content": "\n".join((
                        "<core_memory>",
                        "[双人默契] 暗号「去补给」↔「去超市采购」（可直说也可顺口玩梗）",
                        '[双人默契](updated="2026-04-06") 暗号（试探中）「夜巡」↔「深夜散步」（可直说也可顺口玩梗）',
                        "小念头（试探中）：「早安吻」↔「早上轻逗一句」（随心情自然互动）",
                        "小习惯：「晚安曲」↔「睡前分享一首歌」（随心情自然互动，不打卡）",
                        "小习惯：「睡前听一首歌」（随心情自然互动，不打卡）",
                        "</core_memory>",
                    )),
                }
            ],
        }
        now = self.clock.now()
        _intents, idioms = extract_external_prospective(payload, now=now)
        by_surface = {item.surface_phrase: item for item in idioms}
        self.assertEqual(
            set(by_surface.keys()),
            {"去补给", "夜巡", "早安吻", "晚安曲", "睡前听一首歌"},
        )
        self.assertEqual(by_surface["去补给"].true_meaning, "去超市采购")
        self.assertEqual(by_surface["去补给"].kind, "shared_idiom")
        self.assertEqual(by_surface["去补给"].origin_vibe, "confirmed")

        self.assertEqual(by_surface["夜巡"].true_meaning, "深夜散步")
        self.assertEqual(by_surface["夜巡"].kind, "playful_seed")
        self.assertEqual(by_surface["夜巡"].origin_vibe, "playful_seed")

        self.assertEqual(by_surface["早安吻"].true_meaning, "早上轻逗一句")
        self.assertEqual(by_surface["早安吻"].kind, "playful_seed")
        self.assertEqual(by_surface["早安吻"].origin_vibe, "playful_seed")

        self.assertEqual(by_surface["晚安曲"].true_meaning, "睡前分享一首歌")
        self.assertEqual(by_surface["晚安曲"].kind, "ritual")
        self.assertEqual(by_surface["晚安曲"].origin_vibe, "confirmed")

        self.assertEqual(by_surface["睡前听一首歌"].true_meaning, "睡前听一首歌")
        self.assertEqual(by_surface["睡前听一首歌"].kind, "ritual")
        self.assertEqual(by_surface["睡前听一首歌"].origin_vibe, "confirmed")

        for item in idioms:
            self.assertNotIn("顺口玩梗", item.true_meaning)
            self.assertNotIn("自然互动", item.true_meaning)
            self.assertNotIn("不打卡", item.true_meaning)

        # Stage-1 skip with explicit skipped_intention_id records soft_miss on chat/care/affection purposes too.
        ctx = self.contact_context()
        ritual_intent = ProspectiveIntentionView(
            intention_id="ritual-chat-1",
            source="external_memory",
            origin_kind="external_open_loop",
            kind="ritual",
            owner="both",
            topic="睡前晚安曲",
            trigger_mode="soft_recurring",
            recurrence="daily",
        )
        bundle = ProspectiveCueBundle(intentions=(ritual_intent,), idioms=())
        res = apply_stage1_prospective_outcome(
            self.runtime,
            ctx,
            bundle,
            brief={
                "decision": "skip",
                "skip_reason": "no_natural_opening",
                "skipped_intention_id": "ritual-chat-1",
            },
            purpose="chat",
            at=now,
        )
        self.assertEqual(len(res["soft_missed"]), 1)
        state = read_prospective_state(self.runtime, ctx)
        self.assertEqual(state["soft_misses"][ritual_intent.item_key]["count"], 1)

        # Stage-1 skip on an explicit local pc_memo candidate (recurrence="", trigger_mode="time_or_cue")
        # accumulates soft-misses across windows and fades cleanly instead of re-triggering endlessly.
        memo_intent = ProspectiveIntentionView(
            intention_id="memo-local-fade-1",
            source="pc_local",
            origin_kind="pc_memo",
            kind="unfinished_topic",
            owner="user",
            topic="明天想买手冲滤纸",
            trigger_mode="time_or_cue",
            recurrence="",
            memo_id="memo-local-fade-1",
        )
        memo_bundle = ProspectiveCueBundle(intentions=(memo_intent,), idioms=())
        r1 = apply_stage1_prospective_outcome(
            self.runtime,
            ctx,
            memo_bundle,
            brief={"decision": "skip", "skip_reason": "no_natural_opening"},
            purpose="followup",
            candidate_intention_id="memo-local-fade-1",
            at=now,
        )
        self.assertEqual(len(r1["soft_missed"]), 1)
        self.assertEqual(r1["soft_missed"][0]["soft_miss_count"], 1)
        r2 = apply_stage1_prospective_outcome(
            self.runtime,
            ctx,
            memo_bundle,
            brief={"decision": "skip", "skip_reason": "no_natural_opening"},
            purpose="followup",
            candidate_intention_id="memo-local-fade-1",
            at=now + timedelta(hours=13),
        )
        self.assertEqual(len(r2["soft_missed"]), 1)
        self.assertEqual(r2["soft_missed"][0]["soft_miss_count"], 2)
        self.assertTrue(r2["soft_missed"][0]["faded"])

        # plan_output cleanly accepts skip + avoid + retire_intentions together.
        from companion_v2.proactive.staged_prompts import plan_output
        parsed_retire_skip = plan_output(json.dumps({
            "decision": "skip",
            "decision_confidence": 0.91,
            "skip_reason": "respect_user_boundary",
            "avoid": ["去生煎店"],
            "retire_intentions": ["memo-local-fade-1"],
        }, ensure_ascii=False))
        self.assertEqual(parsed_retire_skip["avoid"], ["去生煎店"])
        self.assertEqual(parsed_retire_skip["retire_intentions"], ["memo-local-fade-1"])

        # Multi-window chunk without comma separator must fail validation cleanly.
        with self.assertRaises(ValueError):
            parse_custom_anchor_windows("午茶 15:30-16:20 17:00-18:00")

    def test_new_activity_lease_supersedes_paused_slot_and_prevents_zombie_resurrection(self):
        """Starting Activity B after pausing Activity A clears A's paused slot so A never
        resurrects when B naturally expires; defense-in-depth also blocks legacy stale paused rows."""
        from companion_v2.role_work.state.continuity import (
            apply_life_lease,
            pause_active_life_lease,
            paused_life_lease_key,
            read_active_life_lease,
            read_paused_life_lease,
            read_paused_private_activity_label,
            resume_paused_life_lease,
        )

        ctx = self.contact_context()
        t0 = datetime(2026, 12, 10, 10, 0, tzinfo=timezone.utc)
        # 1. Start Activity A (40m) -> pause A at t0+10m -> start Activity B (20m) at t0+15m.
        self.assertIsNotNone(apply_life_lease(self.runtime, ctx, {"activity": "去洗澡", "minutes": 40}, at=t0))
        paused_a = pause_active_life_lease(self.runtime, ctx, at=t0 + timedelta(minutes=10))
        self.assertIsNotNone(paused_a)
        self.assertEqual(
            read_paused_private_activity_label(self.runtime, ctx, paused_a),
            "去洗澡",
        )
        self.assertIsNotNone(
            apply_life_lease(self.runtime, ctx, {"activity": "出门买咖啡", "minutes": 20}, at=t0 + timedelta(minutes=15))
        )
        # 2. At t0+40m Activity B has naturally expired -> Activity A MUST NOT resurrect!
        t_after_b = t0 + timedelta(minutes=40)
        self.assertIsNone(read_active_life_lease(self.runtime, ctx, now=t_after_b))
        self.assertIsNone(read_paused_life_lease(self.runtime, ctx, now=t_after_b))
        self.assertEqual(read_paused_private_activity_label(self.runtime, ctx, paused_a), "")
        self.assertIsNone(resume_paused_life_lease(self.runtime, ctx, at=t_after_b))

        # 3. Defense-in-depth: even if an older paused record remained on disk predating B's updated_at,
        # read_paused_life_lease and resume_paused_life_lease both treat B as superseding it.
        stale_paused = json.dumps({
            "paused_at": (t0 + timedelta(minutes=10)).isoformat(),
            "expires_at": (t0 + timedelta(minutes=190)).isoformat(),
            "remaining_minutes": 30,
            "reason": "mid_activity_chat",
            "window_key": ctx.scope.key,
        })
        with self.runtime.transaction() as connection:
            connection.execute(
                """INSERT INTO runtime_metadata(key, value) VALUES (?, ?)
                   ON CONFLICT(key) DO UPDATE SET value = excluded.value""",
                (paused_life_lease_key(ctx), stale_paused),
            )
        self.assertIsNone(read_paused_life_lease(self.runtime, ctx, now=t_after_b))
        self.assertIsNone(resume_paused_life_lease(self.runtime, ctx, at=t_after_b))


if __name__ == "__main__":
    unittest.main()
