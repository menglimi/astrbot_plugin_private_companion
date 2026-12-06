"""Regression tests for P0-C1 (proactive.judge + contact-review) and P0-C2 (journal inline derivatives)."""

from __future__ import annotations

from datetime import timedelta
import json
import unittest
from unittest.mock import patch

from companion_v2.configuration.registry import FieldRegistry
from companion_v2.expression.review import CONTACT_KIND as REVIEW_CONTACT_KIND, expression_review_profile
from companion_v2.expression.style_management import ExpressionStyleManagement
from companion_v2.expression.sharing import build_pack
from companion_v2.model_gateway.routing import configuration_fields
from companion_v2.proactive.persona_judge import DRAFT_PURPOSE, EXPRESSION_REVIEW_INSTRUCTION
from companion_v2.proactive.service import persona_judge_profile
from companion_v2.role_work.journal.models import JournalKind
from companion_v2.role_work.journal.prompts import INLINE_DERIVATIVES_CONTRACT, INLINE_DERIVATIVES_FORMAT
from companion_v2.role_work.models import RoleActivity, RoleActivityState
from tests.contact_schedule_support import ContactScheduleFixture
from tests.test_management_access import ROLE, SCOPE
from tests.test_role_life_runtime import LifeFixture
from tests.test_role_tool_loop import answered


class ProactiveJudgeConsolidationTests(ContactScheduleFixture, unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        super().setUp()
        self.profiles = (
            self.profiles
            + (persona_judge_profile("primary", max_output_tokens=200),)
            + (expression_review_profile("primary", max_output_tokens=200, contact=True),)
        )
        self.registry = FieldRegistry(
            version="host.consolidate.c1.v1",
            fields=configuration_fields(self.profiles),
        )

    def _seed_adopted_expression_rule(self, app, context):
        manager = ExpressionStyleManagement(app)
        rule = {
            "dimension": "sentence_rhythm",
            "observation": "主动开场保持简短自然。",
            "proposal": "不要机械复述用户原话。",
            "confidence": 0.9,
            "expression": {
                "kind": "grammar",
                "situation": "主动开启话题时",
                "pattern": "先自然切入小细节",
                "avoid": "机械复述用户原话",
            },
        }
        pack = build_pack([rule], title="自然短句")
        preview = manager.preview_import(operator=self.core, context=context, raw_pack=pack).unwrap()
        manager.import_pack(
            operator=self.core,
            context=context,
            raw_pack=pack,
            preview_token=preview["preview_token"],
            operation_key="c1-import-rule",
        ).unwrap()
        row = manager.list(operator=self.core, context=context, state="pending").unwrap()["items"][0]
        manager.command(
            operator=self.core,
            context=context,
            signal_id=row["signal_id"],
            action="adopt",
            view_token=row["view_token"],
            operation_key="c1-adopt-rule",
        ).unwrap()

    async def test_judge_absorbs_expression_rules_and_skips_third_contact_review_call(self):
        host, _ = await self.scheduled()
        app = host.application
        self.sent.clear()
        self.settings(app, {"enable_llm_proactive_persona_judge": True}).unwrap()
        self._seed_adopted_expression_rule(app, self.contact_context())

        calls = []
        judge_envelopes = []

        async def model_fn(envelope):
            if any(item.purpose == DRAFT_PURPOSE for item in envelope.original.context.materials):
                calls.append("judge")
                judge_envelopes.append(envelope)
                return answered('{"decision":"send","score":91,"reason":"表达自然且符合人设"}')
            if envelope.original.output_format == "role_expression_review":
                raise AssertionError("standalone contact_review must not run when persona_judge is enabled")
            calls.append("compose")
            return answered('{"decision":"send","text":"今天天气不错，顺路买了一杯热茶。"}')

        self.model_behavior = model_fn
        self.advance(app, 60)
        app.contact_schedule.advance()
        await self.automatic_delivery(app)

        self.assertEqual(calls, ["compose", "judge"])
        self.assertEqual([msg.text for msg in self.sent], ["今天天气不错，顺路买了一杯热茶。"])
        self.assertEqual(len(judge_envelopes), 1)
        judge_req = judge_envelopes[0].original
        self.assertIn(EXPRESSION_REVIEW_INSTRUCTION, judge_req.user_instruction)
        rule_materials = [m for m in judge_req.context.materials if m.purpose == "expression_style_rule"]
        self.assertEqual(len(rule_materials), 1)
        self.assertIn("不要机械复述用户原话", rule_materials[0].payload)
        self.assertEqual(
            app.runtime.read_all("SELECT 1 FROM execution_tasks WHERE kind = ?", (REVIEW_CONTACT_KIND,)),
            (),
        )

    async def test_judge_rewrite_polishes_in_single_call_without_contact_review(self):
        host, _ = await self.scheduled()
        app = host.application
        self.sent.clear()
        self.settings(app, {"enable_llm_proactive_persona_judge": True}).unwrap()
        self._seed_adopted_expression_rule(app, self.contact_context())

        calls = []

        async def model_fn(envelope):
            if any(item.purpose == DRAFT_PURPOSE for item in envelope.original.context.materials):
                calls.append("judge")
                return answered(json.dumps({
                    "decision": "rewrite",
                    "score": 93,
                    "category": "wording",
                    "reason": "收掉生硬措辞",
                    "text": "刚泡好一杯热茶，顺便问问你今天忙完没有。",
                }, ensure_ascii=False))
            if envelope.original.output_format == "role_expression_review":
                raise AssertionError("standalone contact_review must not run when persona_judge rewrites")
            calls.append("compose")
            return answered('{"decision":"send","text":"通知你一下我泡好茶了，请问你今天忙完了吗。"}')

        self.model_behavior = model_fn
        self.advance(app, 60)
        app.contact_schedule.advance()
        await self.automatic_delivery(app)

        self.assertEqual(calls, ["compose", "judge"])
        self.assertEqual([msg.text for msg in self.sent], ["刚泡好一杯热茶，顺便问问你今天忙完没有。"])
        record = json.loads(self.contacts(app)[-1]["record_json"])
        self.assertTrue(record["judge"]["rewritten"])

    async def test_judge_rewrite_dropping_protected_statement_preserves_original_body_verbatim(self):
        host, _ = await self.scheduled()
        app = host.application
        self.sent.clear()
        self.settings(app, {"enable_llm_proactive_persona_judge": True}).unwrap()
        self._seed_adopted_expression_rule(app, self.contact_context())

        original_body = "刚确认了，约定时间是明天下午三点半，到时候在书店门口见。"
        protected_token = "明天下午三点半"
        judge_payloads = []

        async def model_fn(envelope):
            if any(item.purpose == DRAFT_PURPOSE for item in envelope.original.context.materials):
                draft_doc = json.loads(
                    next(m.payload for m in envelope.original.context.materials if m.purpose == DRAFT_PURPOSE)
                )
                judge_payloads.append(draft_doc)
                # Drop the protected statement on purpose: reviewed_text() guard must reject the rewrite
                # and preserve the already-approved sealed original body verbatim.
                return answered(json.dumps({
                    "decision": "rewrite",
                    "score": 90,
                    "category": "wording",
                    "reason": "精简句子",
                    "text": "到时候在书店门口见呀。",
                }, ensure_ascii=False))
            if envelope.original.output_format == "role_expression_review":
                raise AssertionError("standalone contact_review must not run when persona_judge is enabled")
            return answered(json.dumps({"decision": "send", "text": original_body}, ensure_ascii=False))

        self.model_behavior = model_fn
        with patch("companion_v2.proactive.service.observed_statements", return_value=(protected_token,)):
            self.advance(app, 60)
            app.contact_schedule.advance()
            await self.automatic_delivery(app)

        self.assertEqual(len(judge_payloads), 1)
        self.assertIn(protected_token, judge_payloads[0].get("protected_statements", []))
        self.assertEqual([msg.text for msg in self.sent], [original_body])
        saved = json.loads(self.contacts(app)[-1]["record_json"])
        self.assertEqual(saved["decision"], "send")
        self.assertFalse(saved["judge"]["rewritten"])

    async def test_exempt_purpose_keeps_standalone_contact_review_active(self):
        host, _ = await self.scheduled()
        app = host.application
        self.sent.clear()
        self.settings(app, {
            "enable_llm_proactive_persona_judge": True,
            "proactive_persona_judge_exempt_purposes": "chat",
        }).unwrap()
        self._seed_adopted_expression_rule(app, self.contact_context())

        calls = []

        async def model_fn(envelope):
            if any(item.purpose == DRAFT_PURPOSE for item in envelope.original.context.materials):
                raise AssertionError("exempt purpose must skip persona_judge")
            if envelope.original.output_format == "role_expression_review":
                calls.append("review")
                return answered('{"decision":"rewrite","text":"豁免场景下的独立润色正文。"}')
            calls.append("compose")
            return answered('{"decision":"send","text":"豁免场景下的原始草稿。"}')

        self.model_behavior = model_fn
        self.advance(app, 60)
        app.contact_schedule.advance()
        await self.automatic_delivery(app)

        self.assertEqual(calls, ["compose", "review"])
        self.assertEqual([msg.text for msg in self.sent], ["豁免场景下的独立润色正文。"])


class JournalInlineDerivativesConsolidationTests(LifeFixture, unittest.IsolatedAsyncioTestCase):
    async def test_diary_with_valid_inline_derivatives_skips_separate_derive_call(self):
        await self.setup_life()
        await self.configure(derive_enabled=True)

        formats_called = []
        journal_instructions = []

        async def model(envelope):
            fmt = envelope.original.output_format
            formats_called.append(fmt)
            if fmt == "journal":
                journal_instructions.append(envelope.original.instruction)
                return answered(json.dumps({
                    "body": "傍晚散步时吹了会儿风，记下一个安静的小念头。",
                    "form": "随记",
                    "recall": None,
                    "afterglow": "",
                    "derivatives": {
                        "summary": "傍晚写到散步吹风时的安静心绪。",
                        "dream_fragments": [{"text": "吹风时想到的一点余温", "material_ids": []}],
                        "continuity": "想再找一天去河边走走。",
                    },
                }, ensure_ascii=False))
            if fmt == "journal_derivatives":
                raise AssertionError("DERIVE_KIND must not run when valid inline derivatives succeeded")
            return await self.model(envelope)

        self.model_behavior = model
        guidance = "先写日记正文留住的一个具体念头。"
        with patch.object(self.app.journal_writer.system_prompts, "overrides",
                          return_value={"journal_derivatives": guidance}):
            result = await self.manager.life.diary(local_date="2026-09-21")
        self.assertTrue(result.is_success, result)
        self.assertEqual(result.unwrap().state, "written")

        self.assertEqual(formats_called, ["journal"])
        self.assertIn(INLINE_DERIVATIVES_CONTRACT, journal_instructions[0])
        self.assertNotIn("摘要保留“写到/读到/想到/梦见”等限定", journal_instructions[0])
        self.assertIn(guidance, journal_instructions[0])
        target = self.app.journal_triggers.target(self.task_context, JournalKind.DIARY, "2026-09-21", "Asia/Shanghai")
        entry = self.app.role_journal.get(target.key)
        self.assertEqual(entry.draft.body, "傍晚散步时吹了会儿风，记下一个安静的小念头。")
        derived = self.app.role_journal.derivatives(target.key)
        self.assertIsNotNone(derived)
        self.assertEqual(derived.material.summary, "傍晚写到散步吹风时的安静心绪。")
        self.assertEqual(derived.material.dream_fragments, ("吹风时想到的一点余温",))
        self.assertEqual(derived.material.fragment_origins, ((),))
        self.assertEqual(derived.material.continuity, "想再找一天去河边走走。")

    async def test_dream_with_valid_inline_derivatives_verifies_material_ids_in_single_call(self):
        await self.setup_life()
        await self.configure(derive_enabled=True)

        sleep = RoleActivity(
            "sleep-c2-inline",
            ROLE.subject_id,
            SCOPE,
            self.clock.now() - timedelta(hours=7),
            RoleActivityState.COMPLETED,
            updated_at=self.clock.now(),
        )
        formats_called = []

        async def model(envelope):
            fmt = envelope.original.output_format
            formats_called.append(fmt)
            if fmt == "journal":
                mats = json.loads(
                    next(m.payload for m in envelope.original.context.materials if m.purpose == "writing_materials")
                )
                first_id = mats[0]["id"]
                return answered(json.dumps({
                    "body": "梦到一条通向灯塔的长廊。",
                    "form": "断片",
                    "recall": "fragments",
                    "afterglow": "醒来时心里有点轻快。",
                    "derivatives": {
                        "summary": "醒来记下梦见通向灯塔长廊的片段。",
                        "dream_fragments": [{"text": "梦里通向灯塔的长廊", "material_ids": [first_id]}],
                        "continuity": "醒后的轻快感还留着一点。",
                    },
                }, ensure_ascii=False))
            if fmt == "journal_derivatives":
                raise AssertionError("DERIVE_KIND must not run when dream inline derivatives succeeded")
            return await self.model(envelope)

        self.model_behavior = model
        result = await self.manager.life.dream(sleep)
        self.assertTrue(result.is_success, result)
        self.assertEqual(result.unwrap().state, "written")
        self.assertEqual(formats_called, ["journal"])

        target = self.app.journal_triggers.target(self.task_context, JournalKind.DREAM, "2026-09-21", "Asia/Shanghai")
        derived = self.app.role_journal.derivatives(target.key)
        self.assertIsNotNone(derived)
        self.assertEqual(derived.material.summary, "醒来记下梦见通向灯塔长廊的片段。")
        self.assertEqual(len(derived.material.fragment_origins[0]), 1)

    async def test_invalid_inline_derivatives_keeps_diary_body_and_falls_back_to_derive_kind(self):
        await self.setup_life()
        await self.configure(derive_enabled=True)

        formats_called = []

        async def model(envelope):
            fmt = envelope.original.output_format
            formats_called.append(fmt)
            if fmt == "journal":
                # Invented material_id violates strict provenance -> inline save must fail safely
                # without rolling back the diary body, allowing DERIVE_KIND fallback to succeed.
                return answered(json.dumps({
                    "body": "今天翻了一页旧笔记，心情很平稳。",
                    "form": "随记",
                    "recall": None,
                    "afterglow": "",
                    "derivatives": {
                        "summary": "编造引用的内联摘要",
                        "dream_fragments": [{"text": "坏碎片", "material_ids": ["fabricated-material-id"]}],
                        "continuity": "",
                    },
                }, ensure_ascii=False))
            if fmt == "journal_derivatives":
                return answered(json.dumps({
                    "summary": "补提的合法日记摘要。",
                    "dream_fragments": [],
                    "continuity": "心情平稳。",
                }, ensure_ascii=False))
            return await self.model(envelope)

        self.model_behavior = model
        result = await self.manager.life.diary(local_date="2026-09-21")
        self.assertTrue(result.is_success, result)
        self.assertEqual(result.unwrap().state, "written")

        self.assertEqual(formats_called, ["journal", "journal_derivatives"])
        target = self.app.journal_triggers.target(self.task_context, JournalKind.DIARY, "2026-09-21", "Asia/Shanghai")
        entry = self.app.role_journal.get(target.key)
        self.assertEqual(entry.draft.body, "今天翻了一页旧笔记，心情很平稳。")
        derived = self.app.role_journal.derivatives(target.key)
        self.assertIsNotNone(derived)
        self.assertEqual(derived.material.summary, "补提的合法日记摘要。")

    async def test_omitted_inline_derivatives_falls_back_cleanly_to_derive_kind(self):
        await self.setup_life()
        await self.configure(derive_enabled=True)

        formats_called = []

        async def model(envelope):
            fmt = envelope.original.output_format
            formats_called.append(fmt)
            if fmt == "journal":
                return answered(json.dumps({
                    "body": "雨停以后去阳台上站了一会儿。",
                    "form": "随记",
                    "recall": None,
                    "afterglow": "",
                }, ensure_ascii=False))
            if fmt == "journal_derivatives":
                return answered(json.dumps({
                    "summary": "记下雨停后在阳台站了一会儿。",
                    "dream_fragments": [],
                    "continuity": "",
                }, ensure_ascii=False))
            return await self.model(envelope)

        self.model_behavior = model
        result = await self.manager.life.diary(local_date="2026-09-21")
        self.assertTrue(result.is_success, result)
        self.assertEqual(result.unwrap().state, "written")
        self.assertEqual(formats_called, ["journal", "journal_derivatives"])
        target = self.app.journal_triggers.target(self.task_context, JournalKind.DIARY, "2026-09-21", "Asia/Shanghai")
        self.assertEqual(self.app.role_journal.derivatives(target.key).material.summary, "记下雨停后在阳台站了一会儿。")

    async def test_derive_disabled_neither_requests_nor_persists_inline_derivatives(self):
        await self.setup_life()
        await self.configure(derive_enabled=False)

        seen_instructions = []

        async def model(envelope):
            if envelope.original.output_format == "journal":
                seen_instructions.append(envelope.original.instruction)
                return answered(json.dumps({
                    "body": "关掉衍生提取时的安静日记。",
                    "form": "随记",
                    "recall": None,
                    "afterglow": "",
                    "derivatives": {
                        "summary": "不应被保存的摘要",
                        "dream_fragments": [],
                        "continuity": "",
                    },
                }, ensure_ascii=False))
            raise AssertionError(f"unexpected format {envelope.original.output_format}")

        self.model_behavior = model
        result = await self.manager.life.diary(local_date="2026-09-21")
        self.assertTrue(result.is_success, result)
        self.assertEqual(result.unwrap().state, "written")
        self.assertNotIn(INLINE_DERIVATIVES_FORMAT, seen_instructions[0])
        target = self.app.journal_triggers.target(self.task_context, JournalKind.DIARY, "2026-09-21", "Asia/Shanghai")
        self.assertIsNone(self.app.role_journal.derivatives(target.key))


if __name__ == "__main__":
    unittest.main()
