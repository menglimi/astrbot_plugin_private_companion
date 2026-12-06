"""Regression tests for proactive external memory wiring, judge timing/memory alignment, and work-assumption guards."""

import asyncio
from dataclasses import replace
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, patch

from companion_v2.capabilities.ownership import (
    MemoryOwnership,
    REASON_EXTERNAL_ACTIVE,
    RENDER_EXTERNAL,
)
from companion_v2.conversation.flow import ConversationPolicy
from companion_v2.conversation.foreground import ContextContribution, ContributionState
from companion_v2.conversation.models import InboundConversationEvent
from companion_v2.execution.models import digest
from companion_v2.foundation.isolation import scan_source_tree
from companion_v2.foundation.refs import AudienceRef, SourceRef, SubjectKind, SubjectRef, VersionRef
from companion_v2.memory import codec
from companion_v2.memory.models import Proposal
from companion_v2.proactive import persona_judge, prompts
from companion_v2.proactive.service import (
    EXTERNAL_MEMORY_QUERY_MAX_CHARS,
    ProactiveContacts,
    _proactive_memory_query,
    plan_profile,
)
from companion_v2.sources.models import SourceRecord
from companion_v2.system_prompts import background_rules
from companion_v2.system_prompts.catalog import FIELD_DEFAULTS
from companion_v2.system_prompts.configuration import MAX_PROMPT_CHARS, validate_values
from tests.test_management_access import NOW, SCOPE
from tests.test_proactive_appointments_and_judge import JudgeFixture
from tests.test_role_tool_loop import answered


class _DelegatedMemoryOwner:
    def state(self) -> MemoryOwnership:
        return MemoryOwnership(
            owner=RENDER_EXTERNAL,
            reason=REASON_EXTERNAL_ACTIVE,
            module="external_memory_demo.main",
            provider="external_memory_demo",
            display_name="外部记忆示例",
        )


class ProactiveExternalMemoryAndJudgeTests(JudgeFixture, unittest.IsolatedAsyncioTestCase):
    def _compose_calls(self):
        return [
            item for item in self.contact_calls()
            if item.original.output_format == "proactive_contact"
            and not any(m.purpose == persona_judge.DRAFT_PURPOSE for m in item.original.context.materials)
        ]

    async def _judged_host_with_options(self, *, host_options=None, start_time=None, **settings):
        if start_time is not None and start_time > self.clock.now():
            self.clock.advance(start_time - self.clock.now())
        host = await self.start(self.host(policy=ConversationPolicy(0, 0, 180, 0), **(host_options or {})))
        app = host.application
        self.settings(app, {
            "enabled": True,
            "automatic_enabled": True,
            "interval_seconds": 60,
            "idle_seconds": 60,
            "max_contacts_24h": 5,
            "enable_llm_proactive_persona_judge": True,
            **{purpose + ".enabled": False for purpose in ("affection", "care", "play", "repair", "invitation")},
            **settings,
        }).unwrap()
        batch = host.receive(self.event("user-nap", text="好啦，我去补觉啦")).unwrap()
        await self.done(app, batch)
        return host, batch

    async def test_delegated_external_memory_reaches_compose_and_judge_with_local_date_query(self):
        # 2026-12-03 15:57:45 +08:00 (07:57:45 UTC) -> last real private dialogue.
        dialogue_time = datetime(2026, 12, 3, 7, 57, 45, tzinfo=timezone.utc)
        host, _ = await self._judged_host_with_options(
            host_options={"memory_owner": _DelegatedMemoryOwner()},
            start_time=dialogue_time,
        )
        app = host.application
        self.assertTrue(app.memory.context.delegated())

        queries = []

        async def fake_external_reader(context, *, query="", purpose="recall", limit=8, max_chars=2400):
            queries.append({
                "context_key": context.key,
                "query": query,
                "purpose": purpose,
                "limit": limit,
                "max_chars": max_chars,
            })
            return {
                "provider_id": "external_memory_demo",
                "items": [{
                    "id": "rest-day-1",
                    "content": "2026-12-04 休息一天，不上班",
                    "occurred_at": "2026-12-03T04:07:00+08:00",
                    "source": "用户自述",
                }],
            }

        app.proactive.attach_external_memory(fake_external_reader)

        # Advance to 2026-12-04 00:12:58 +08:00 (2026-12-03 16:12:58 UTC), 495 minutes later.
        self.advance(app, 495 * 60 + 13)
        record = await self.judged(app)
        self.assertEqual(record["decision"], "send")

        # Both compose and judge queried external memory with local date 2026-12-04.
        self.assertGreaterEqual(len(queries), 2)
        for call in queries:
            self.assertEqual(call["purpose"], "recall")
            self.assertIn("2026-12-04", call["query"])
            self.assertIn("星期五", call["query"])
            self.assertIn("凌晨", call["query"])
            self.assertIn("去补觉啦", call["query"])

        compose_req = self._compose_calls()[-1].original
        compose_memory = [m for m in compose_req.context.materials if m.owner == "memory" and m.purpose == "external_memory"]
        self.assertEqual(len(compose_memory), 1)
        compose_payload = json.loads(compose_memory[0].payload)
        self.assertEqual(compose_payload["provider_id"], "external_memory_demo")
        self.assertEqual(compose_payload["meaning"], "external_memory_reference_data")
        self.assertIn("2026-12-04 休息一天，不上班", compose_memory[0].payload)
        # Prompt cache boundary: MEMORY_INSTRUCTION rides in user_instruction, not system instruction.
        self.assertIn("owner 为 memory 的材料", compose_req.user_instruction)
        self.assertNotIn("owner 为 memory 的材料", compose_req.instruction)

        self.assertEqual(len(self.judge_calls), 1)
        judge_req = self.judge_calls[-1].original
        judge_memory = [m for m in judge_req.context.materials if m.owner == "memory" and m.purpose == "external_memory"]
        self.assertEqual(len(judge_memory), 1)
        self.assertIn("2026-12-04 休息一天，不上班", judge_memory[0].payload)
        self.assertEqual(compose_req.instruction, judge_req.instruction)
        self.assertIn("owner 为 memory 的材料", judge_req.user_instruction)
        self.assertIn("minutes_since_latest_dialogue", judge_req.user_instruction)

        draft = json.loads(next(
            m.payload for m in judge_req.context.materials if m.purpose == persona_judge.DRAFT_PURPOSE
        ))
        self.assertTrue(draft["contact_now"].endswith("+00:00"))
        self.assertTrue(draft["local_now"].endswith("+08:00"))
        self.assertIn("recent_timing", draft)
        timing = draft["recent_timing"]
        # 495 minutes (~8h15m), never misread as 16h!
        self.assertGreaterEqual(timing["minutes_since_latest_dialogue"], 494)
        self.assertLessEqual(timing["minutes_since_latest_dialogue"], 497)
        self.assertTrue(timing["latest_dialogue_local_at"].endswith("+08:00"))
        self.assertIn("2026-12-03T15:57:", timing["latest_dialogue_local_at"])
        self.assertTrue(timing["latest_user_message_local_at"].endswith("+08:00"))

    async def test_delegated_external_memory_reaches_plan_stage_in_two_stage_mode(self):
        self.profiles += (plan_profile("primary", max_output_tokens=200),)
        from companion_v2.configuration.registry import FieldRegistry
        from companion_v2.model_gateway.routing import configuration_fields as model_fields

        self.registry = FieldRegistry(version="contact-plan-test.v1", fields=model_fields(self.profiles))
        plan_calls = []

        async def route_model(envelope):
            if envelope.original.output_format == "proactive_plan":
                plan_calls.append(envelope)
                return answered(json.dumps({
                    "decision": "send",
                    "decision_confidence": 0.85,
                    "angle": "轻巧问候",
                    "facts": ["用户今天休息"],
                    "avoid": ["上班话题"],
                }, ensure_ascii=False))
            if envelope.original.output_format == "proactive_contact":
                return answered('{"text":"今天难得休息，醒了可以慢慢晃呀。"}')
            return answered("记住了。")

        host, _ = await self._judged_host_with_options(
            host_options={"memory_owner": _DelegatedMemoryOwner()},
            start_time=datetime(2026, 12, 3, 7, 57, 45, tzinfo=timezone.utc),
            generation_mode="two_stage",
        )
        app = host.application
        app.proactive.attach_external_memory(AsyncMock(return_value={
            "provider_id": "external_memory_demo",
            "items": [{"id": "rest-day-2", "content": "2026-12-04 休息一天"}],
        }))
        self.model_behavior = route_model
        self.advance(app, 495 * 60 + 13)
        record = await self.judged(app)
        self.assertEqual(record["decision"], "send")
        self.assertEqual(len(plan_calls), 1)
        plan_memory = [
            m for m in plan_calls[0].original.context.materials
            if m.owner == "memory" and m.purpose == "external_memory"
        ]
        self.assertEqual(len(plan_memory), 1)
        self.assertIn("2026-12-04 休息一天", plan_memory[0].payload)

    async def test_non_delegated_internal_memory_reaches_both_compose_and_judge(self):
        host, batch = await self._judged_host_with_options(
            start_time=datetime(2026, 12, 3, 7, 57, 45, tzinfo=timezone.utc),
        )
        app = host.application
        self.assertFalse(app.memory.context.delegated())
        self.assertIsNone(app.proactive.external_memory_reader)

        context = self.context(app, batch)
        row = app.runtime.read_one(
            "SELECT event_json FROM conversation_inputs WHERE batch_id = ? ORDER BY event_key LIMIT 1",
            (batch,),
        )
        source_ref = codec.source(json.loads(row["event_json"])["source"])
        evidence = app.memory.writer.access.capture(context, source_ref)
        saved = app.memory.writer.submit(
            context,
            Proposal(
                "add",
                predicate="近期休息安排",
                object="2026-12-04 休息一天",
                representation="测试用户说 2026-12-04 休息一天。",
                evidence=(evidence,),
                context_mode="pinned",
                single_value=True,
            ),
            operation_key="pin-rest-day",
        ).unwrap()
        self.assertEqual(saved["state"], "persisted")

        self.advance(app, 60 * 60)
        record = await self.judged(app)
        self.assertEqual(record["decision"], "send")

        compose_memory = [
            json.loads(m.payload) for m in self._compose_calls()[-1].original.context.materials if m.owner == "memory"
        ]
        judge_memory = [
            json.loads(m.payload) for m in self.judge_calls[-1].original.context.materials if m.owner == "memory"
        ]
        self.assertTrue(any("2026-12-04 休息一天" in item.get("representation", "") for item in compose_memory))
        self.assertTrue(any("2026-12-04 休息一天" in item.get("representation", "") for item in judge_memory))
        self.assertIn("owner 为 memory 的材料", self.judge_calls[-1].original.user_instruction)

    async def test_external_memory_failure_and_timeout_fail_open_for_compose_and_judge(self):
        host, _ = await self._judged_host_with_options(
            host_options={"memory_owner": _DelegatedMemoryOwner()},
            start_time=datetime(2026, 12, 3, 7, 57, 45, tzinfo=timezone.utc),
            dedup_enabled=False,
            proactive_closing_contacts_threshold=9,
        )
        app = host.application
        app.proactive.attach_external_memory(AsyncMock(side_effect=RuntimeError("external provider down")))

        self.advance(app, 120)
        record = await self.judged(app)
        self.assertEqual(record["decision"], "send")
        self.assertEqual(
            [m for m in self._compose_calls()[-1].original.context.materials if m.owner == "memory"],
            [],
        )
        self.assertEqual(
            [m for m in self.judge_calls[-1].original.context.materials if m.owner == "memory"],
            [],
        )

        # Timeout also fails open cleanly without blocking compose or judge.
        async def slow_reader(*_args, **_kwargs):
            await asyncio.sleep(2.0)
            return {"provider_id": "slow", "items": [{"content": "late"}]}

        app.proactive.attach_external_memory(slow_reader)
        await self.delivery_state(app, self.contacts(app)[0]["task_id"], "delivered")
        with patch("companion_v2.proactive.service.EXTERNAL_MEMORY_TIMEOUT_SECONDS", 0.05):
            self.advance(app, 180 * 60)
            await self.until(lambda: len(self.contacts(app)) == 2)
            for _ in range(6):
                await self.until(lambda: not app.proactive.active_handles)
                self.advance(app, 5)
                app.contact_schedule.advance()
                await self.until(lambda: not app.contact_schedule.active_handles, seconds=5)
                if self.records(app)[1]["decision"] != "judge_pending":
                    break
        self.assertEqual(self.records(app)[1]["decision"], "send")

    async def test_administrator_test_skips_external_memory_reader(self):
        app = await self.enabled()
        reader = AsyncMock(return_value={
            "provider_id": "external_memory_demo",
            "items": [{"content": "不应进入管理员测试"}],
        })
        app.proactive.attach_external_memory(reader)
        result = await self.contact(app, self.opportunity("admin-diag"), administrator_test=True)
        self.assertEqual(result.unwrap().task.state, "succeeded")
        reader.assert_not_awaited()
        self.assertEqual(
            [m for m in self._compose_calls()[-1].original.context.materials if m.owner == "memory"],
            [],
        )

    async def test_judge_cache_signature_invalidates_when_memory_changes(self):
        host, _ = await self._judged_host_with_options(
            host_options={"memory_owner": _DelegatedMemoryOwner()},
            start_time=datetime(2026, 12, 3, 7, 57, 45, tzinfo=timezone.utc),
            dedup_enabled=False,
            proactive_closing_contacts_threshold=9,
        )
        app = host.application
        current_items = [{"id": "m1", "content": "2026-12-04 正常排班"}]

        async def dynamic_reader(*_args, **_kwargs):
            return {"provider_id": "external_memory_demo", "items": list(current_items)}

        app.proactive.attach_external_memory(dynamic_reader)
        self.advance(app, 120)
        first = await self.judged(app)
        self.assertEqual(first["decision"], "send")
        self.assertEqual(len(self.judge_calls), 1)

        # Direct _judge_plan signature check: same job/body with changed memory must yield a different signature.
        context = self.contact_context()
        preferences = self.preferences(app, context)
        job = NS(
            context=context,
            intent=NS(
                purpose="chat",
                thought=NS(
                    summary="打个招呼",
                    evidence=NS(sources=()),
                    opportunity=NS(expires_at=self.clock.now() + timedelta(minutes=30)),
                ),
            ),
            role_instruction="原角色人格提示",
            preference_token="tok-1",
            source_hashes=(),
            dialogue_history=None,
            history=None,
            last_reply=None,
            request_hash="req-1",
        )
        mem_a = (ContextContribution("memory:external:a", "memory", "external_memory", ContributionState.READY, '{"items":[{"content":"正常排班"}]}'),)
        mem_b = (ContextContribution("memory:external:b", "memory", "external_memory", ContributionState.READY, '{"items":[{"content":"2026-12-04 休息一天"}]}'),)
        verdict_none, _ = app.proactive._judge_plan(job, "到公司了没呀", preferences, self.clock.now(), memory_materials=())
        verdict_a1, _ = app.proactive._judge_plan(job, "到公司了没呀", preferences, self.clock.now(), memory_materials=mem_a)
        verdict_a2, _ = app.proactive._judge_plan(job, "到公司了没呀", preferences, self.clock.now(), memory_materials=mem_a)
        verdict_b, _ = app.proactive._judge_plan(job, "到公司了没呀", preferences, self.clock.now(), memory_materials=mem_b)
        self.assertEqual(verdict_a1.signature, verdict_a2.signature)
        self.assertNotEqual(verdict_none.signature, verdict_a1.signature)
        self.assertNotEqual(verdict_a1.signature, verdict_b.signature)


class ProactiveExternalMemoryBridgeContractTests(JudgeFixture, unittest.IsolatedAsyncioTestCase):
    async def test_background_external_memory_reader_reaches_model_owner_while_foreground_defers(self):
        from astrbot_host.external_memory import (
            background_external_memory_reader,
            external_memory_section,
            prepare_external_memory,
        )
        from companion_v2.adapters.astrbot.memory_providers import ExternalMemoryProviderRegistry

        dialogue_time = datetime(2026, 12, 3, 7, 57, 45, tzinfo=timezone.utc)
        self.clock.advance(dialogue_time - self.clock.now())
        host = await self.start(self.host(policy=ConversationPolicy(0, 0, 180, 0), memory_owner=_DelegatedMemoryOwner()))
        app = host.application
        batch = host.receive(self.event("bg-wire-1", text="晚安我去补觉啦")).unwrap()
        await self.done(app, batch)
        context = self.context(app, batch)

        plugin = object()
        star = NS(star_cls=plugin, activated=True)
        native = NS(get_all_stars=lambda: [star])
        registry = ExternalMemoryProviderRegistry(native)
        self.addCleanup(registry.close)

        seen_requests = []

        async def provider_read(request):
            seen_requests.append(request)
            return {
                "items": [{
                    "id": "rest-1",
                    "content": "2026-12-04 休息一天",
                    "source": "用户自述",
                }],
            }

        registry.register(
            "memory_companion_demo",
            plugin=plugin,
            read=provider_read,
            handles_model_memory=True,
            priority=10,
        )

        # Foreground core reply still defers completely when handles_model_memory=True.
        fg = await prepare_external_memory(native, app, context, NS(text="晚安"))
        self.assertIsNone(fg)
        self.assertEqual(seen_requests, [])

        # Background external memory reader reaches the handles_model_memory=True provider
        # and keeps the leading local date when query_chars is tight!
        reader = background_external_memory_reader(native, app)
        app.proactive.attach_external_memory(reader)
        access = app.memory.writer.access
        tight_policy = replace(access.policy_for(context), query_chars=256)
        long_query = "2026-12-04 星期五 凌晨 环境变化 示例区 " + ("无关尾缀" * 80)
        with patch.object(access, "policy_for", return_value=tight_policy):
            result = await app.proactive.external_memory_reader(context, query=long_query, purpose="recall")
        self.assertIsNotNone(result)
        self.assertEqual(result["provider_id"], "memory_companion_demo")
        self.assertEqual(result["items"][0]["content"], "2026-12-04 休息一天")
        self.assertEqual(len(seen_requests), 1)
        self.assertEqual(len(seen_requests[0]["query"]), 256)
        self.assertTrue(seen_requests[0]["query"].startswith("2026-12-04"))

        # Foreground section builder still refuses injection when handles_model_memory=True is active.
        stale_material = {
            "provider_id": "memory_companion_demo",
            "items": [{"content": "不应由前台注入"}],
            "_context_key": context.key,
            "_registry": registry,
            "_registration": registry.select("read"),
            "_request": {},
        }
        self.assertEqual(external_memory_section(stale_material, app, context), "")

        # End-to-end through ProactiveContacts with the real background_external_memory_reader:
        self.settings(app, {
            "enabled": True,
            "automatic_enabled": True,
            "interval_seconds": 60,
            "idle_seconds": 60,
            "max_contacts_24h": 5,
            "enable_llm_proactive_persona_judge": True,
            **{purpose + ".enabled": False for purpose in ("affection", "care", "play", "repair", "invitation")},
        }).unwrap()
        target_time = datetime(2026, 12, 3, 16, 12, 58, tzinfo=timezone.utc)
        self.advance(app, int((target_time - self.clock.now()).total_seconds()))
        record = await self.judged(app)
        self.assertEqual(record["decision"], "send")
        self.assertGreaterEqual(len(seen_requests), 3)
        self.assertTrue(any("2026-12-04" in req["query"] for req in seen_requests[1:]))
        compose_calls = [
            item for item in self.contact_calls()
            if item.original.output_format == "proactive_contact"
            and not any(m.purpose == persona_judge.DRAFT_PURPOSE for m in item.original.context.materials)
        ]
        compose_mem = [m for m in compose_calls[-1].original.context.materials if m.purpose == "external_memory"]
        judge_mem = [m for m in self.judge_calls[-1].original.context.materials if m.purpose == "external_memory"]
        self.assertTrue(compose_mem and "2026-12-04 休息一天" in compose_mem[0].payload)
        self.assertTrue(judge_mem and "2026-12-04 休息一天" in judge_mem[0].payload)


class ProactiveQueryAndPromptGuardTests(unittest.TestCase):
    def test_proactive_memory_query_anchors_local_date_and_cross_midnight_date(self):
        record_ref = SourceRef("src-loc-1", "reality.location", SCOPE, VersionRef("v1", 1), NOW)
        loc_payload = json.dumps({
            "event": "authorized_mobile_place_changed",
            "place": "示例区",
            "previous_place": "家",
            "meaning": "行政区级兜底定位线索",
        }, ensure_ascii=False)
        record = SourceRecord(
            record_ref,
            AudienceRef(SCOPE, (SubjectRef(SCOPE.installation_id, SubjectKind.HUMAN, "user-demo"),)),
            digest(loc_payload),
            loc_payload,
        )
        dialogue = (
            {"role": "assistant", "text": "晚安呀"},
            {"role": "user", "text": "好啦，我去补觉啦"},
        )

        # Just after midnight (00:12 CST): anchors 2026-12-04 + weekday + period + location + recent user text.
        after_midnight = prompts.local_time_fields(
            datetime(2026, 12, 3, 16, 12, tzinfo=timezone.utc), "Asia/Shanghai",
        )
        query = _proactive_memory_query(
            after_midnight, "environment", "地点线索变化", (record,), dialogue,
        )
        self.assertTrue(query.startswith("2026-12-04"))
        self.assertIn("星期五", query)
        self.assertIn("凌晨", query)
        self.assertIn("示例区", query)
        self.assertIn("家", query)
        self.assertIn("我去补觉啦", query)
        self.assertLessEqual(len(query), EXTERNAL_MEMORY_QUERY_MAX_CHARS)

        # Late evening (23:50 CST, minutes_until_midnight=10): includes both today and tomorrow for cross-midnight shifts.
        late_evening = prompts.local_time_fields(
            datetime(2026, 12, 3, 15, 50, tzinfo=timezone.utc), "Asia/Shanghai",
        )
        late_query = _proactive_memory_query(
            late_evening, "life", "日记回顾", (), dialogue,
        )
        self.assertIn("2026-12-03", late_query)
        self.assertIn("2026-12-04", late_query)

    def test_static_schedule_vs_live_evidence_guards_and_prompt_bounds(self):
        # Prompt lengths stay safely within MAX_PROMPT_CHARS and pass system prompt validation.
        self.assertLessEqual(len(background_rules.CONTACT_GUIDANCE), MAX_PROMPT_CHARS)
        self.assertLessEqual(len(background_rules.PROACTIVE_JUDGE_GUIDANCE), MAX_PROMPT_CHARS)
        validate_values(dict(FIELD_DEFAULTS))

        # New static-schedule vs live-evidence guards in compose and judge.
        for phrase in ("is_workday=true", "常规班次", "外部记忆", "跨零点"):
            self.assertIn(phrase, background_rules.CONTACT_GUIDANCE)
            self.assertIn(phrase, background_rules.PROACTIVE_JUDGE_GUIDANCE)
        self.assertIn('category="facts"', background_rules.PROACTIVE_JUDGE_GUIDANCE)
        self.assertIn("proactive_draft.recent_timing", background_rules.PROACTIVE_JUDGE_GUIDANCE)

        # Pinned existing guard phrases survive untouched.
        for phrase in (
            "不用急着回", "看到再回", "rewrite", "疑问句同样携带事实预设",
            "必须有材料直接支持，否则 drop", "contact_now 是 UTC 机器时间",
            "period 只说明一天中的时段", "你又/总是/老是",
        ):
            self.assertIn(phrase, persona_judge.INSTRUCTION)
        for phrase in (
            "period 只说明一天中的时段", "应理解为快下班，而不是去上班",
            "角色自己先前发出的主动消息只是当时那样表达", "人格中的「关心健康/监督饮食」本身不是证据",
        ):
            self.assertIn(phrase, prompts.INSTRUCTION)

    def test_touched_companion_v2_files_have_zero_isolation_violations(self):
        root = Path(__file__).resolve().parents[1] / "companion_v2"
        report = scan_source_tree(root, package_name="companion_v2")
        touched = {
            "proactive/service.py",
            "proactive/persona_judge.py",
            "proactive/prompts.py",
            "system_prompts/background_rules.py",
            "host/application.py",
            "adapters/astrbot/application.py",
            "adapters/astrbot/staging.py",
        }
        hits = [v for v in report.violations if v.relative_path.replace("\\", "/") in touched]
        self.assertEqual(hits, [])


if __name__ == "__main__":
    unittest.main()
