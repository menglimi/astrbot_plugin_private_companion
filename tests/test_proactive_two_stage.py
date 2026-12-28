"""The optional planning call finishes before the writing call claims its slot."""

import json
import unittest
from unittest.mock import patch

from companion_v2.configuration.registry import FieldRegistry
from companion_v2.conversation.foreground import PromptMaterial, SealedForegroundContext
from companion_v2.execution.models import TERMINAL
from companion_v2.model_gateway.routing import configuration_fields
from companion_v2.proactive.prompts import (PROACTIVE_IMAGE_SUBJECT_MODES, SELF_CHECK_DECISIONS,
                                            SELF_CHECK_RISKS, contact_schema, extract_proactive_self_check)
from companion_v2.proactive.service import persona_judge_profile, plan_profile
from companion_v2.proactive.staged_prompts import _compact_materials
from tests.contact_schedule_support import ContactScheduleFixture
from tests.proactive_support import ContactFixture
from tests.test_role_tool_loop import answered


class TwoStageContactTests(ContactFixture, unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        super().setUp()
        self.profiles += (plan_profile("primary", max_output_tokens=100),
                          persona_judge_profile("primary", max_output_tokens=100))
        self.registry = FieldRegistry(version="contact-two-stage.v1", fields=configuration_fields(self.profiles))

    def test_small_history_budget_keeps_the_users_latest_exchange(self):
        from types import SimpleNamespace

        dialogue = PromptMaterial("conversation.private_history", "recent_private_dialogue",
            '{"messages":[{"role":"user","text":"最近发现一首歌。"},{"role":"assistant","text":"什么风格的？"}]}')
        contacts = tuple(PromptMaterial("delivery.history", "confirmed_background_message",
            json.dumps({"text": text}, ensure_ascii=False)) for text in ("刚煮好茶。", "出门前看了眼云。"))
        base = SimpleNamespace(context=SealedForegroundContext((dialogue, *contacts), (), ()))
        self.assertEqual(_compact_materials(base, history_count=2), (dialogue, contacts[-1]))
        self.assertEqual(_compact_materials(base, history_count=0), ())

    async def test_plan_then_write_and_switch_back_to_single_call(self):
        app = await self.enabled()
        self.settings(app, {"generation_mode": "two_stage"}).unwrap()

        async def staged(envelope):
            if envelope.original.output_format == "proactive_plan":
                return answered(json.dumps({"decision": "send", "decision_confidence": 0.85,
                    "angle": "分享一个新的读书念头", "facts": [], "avoid": ["不接自己上一句"]},
                    ensure_ascii=False))
            return answered('{"text":"刚想起一个有趣的读书问题，想听听你的看法。"}')

        self.model_behavior = staged
        task = (await self.contact(app, self.opportunity("two-stage-send"))).unwrap().task
        first_delivery = await self.delivery_state(app, task.task_id, "delivered")
        await self.until(lambda: app.runtime.read_one(
            "SELECT state FROM execution_tasks WHERE task_id = ?", (first_delivery["task_id"],))[0] in TERMINAL)
        self.assertEqual([call.original.output_format for call in self.called],
                         ["proactive_plan", "proactive_contact"])
        for call in self.called:
            self.assertEqual(call.original.response_format, "json_object")
            schema = json.loads(call.original.response_schema_json)
            self.assertEqual(schema["type"], "object")
            self.assertNotIn("oneOf", schema)
            self.assertNotIn("anyOf", schema)
        self.assertEqual(json.loads(self.called[0].original.response_schema_json)["properties"]["facts"]["type"], "array")
        write_schema = json.loads(self.called[1].original.response_schema_json)
        self.assertEqual(write_schema["properties"]["text"]["type"], "string")
        self.assertNotIn("coverage", write_schema["properties"])
        self.assertNotIn("coverage_quote", write_schema["properties"])
        self.assertEqual(write_schema["properties"]["image_subject_mode"]["enum"], list(PROACTIVE_IMAGE_SUBJECT_MODES))
        self.assertEqual(set(write_schema["properties"]["self_check"]["required"]),
                         {"in_character", "intrusive_risk", "send_decision", "reason"})
        self.assertIn("contact_brief", [item.purpose for item in self.called[1].original.context.materials])
        self.assertEqual(self.called[0].original.instruction, self.called[1].original.instruction)
        self.assertIn("新回合", self.called[1].original.user_instruction)
        self.assertEqual([message.text for message in self.sent], ["刚想起一个有趣的读书问题，想听听你的看法。"])
        observation = app.proactive.observe(self.contact_context(), task.task_id).unwrap()
        self.assertEqual((observation["generation_mode"], observation["plan_decision"]),
                         ("two_stage", "send"))
        self.assertEqual(observation["stage_metrics"]["model"]["provider_calls"], 2)
        self.assertEqual(set(observation["stage_metrics"]["model"]["stages"]), {"plan", "write"})
        usage = app.proactive.budget.usage_summary(self.contact_context(), self.preferences(app), self.clock.now())
        self.assertEqual(usage["decisions"]["session"]["used"], 1)
        self.assertEqual(usage["model"]["session"]["calls"], 2)

        self.settings(app, {"generation_mode": "single"}).unwrap()
        self.model_behavior = lambda _: self._single_reply()
        second = (await self.contact(app, self.opportunity("switch-back"))).unwrap().task
        self.assertEqual(len(self.called), 3)
        self.assertEqual(app.proactive.observe(self.contact_context(), second.task_id).unwrap()["generation_mode"],
                         "single")

    @staticmethod
    async def _single_reply():
        return answered('{"decision":"send","text":"换个轻松的话题，今天有个小发现。"}')

    async def test_plan_skip_does_not_call_writer(self):
        app = await self.enabled()
        self.settings(app, {"generation_mode": "two_stage"}).unwrap()

        async def skip(_):
            return answered('{"decision":"skip","decision_confidence":0.93,"skip_reason":"repetitive"}')

        self.model_behavior = skip
        task = (await self.contact(app, self.opportunity("two-stage-skip"))).unwrap().task
        observation = app.proactive.observe(self.contact_context(), task.task_id).unwrap()
        self.assertEqual(len(self.called), 1)
        self.assertEqual(self.sent, [])
        self.assertEqual((observation["skipped"], observation["model_skip_reason"]), (True, "repetitive"))
        self.assertEqual(observation["stage_metrics"]["model"]["provider_calls"], 1)
        self.assertEqual(set(observation["stage_metrics"]["model"]["stages"]), {"plan"})
        usage = app.proactive.budget.usage_summary(self.contact_context(), self.preferences(app), self.clock.now())
        self.assertEqual((usage["decisions"]["session"]["used"], usage["model"]["session"]["calls"]),
                         (1, 1))

    async def test_writer_keeps_voice_and_poke_intents(self):
        app = await self.enabled()
        self.settings(app, {"generation_mode": "two_stage", "voice_action_enabled": True,
                            "poke_action_enabled": True}).unwrap()

        async def staged(envelope):
            if envelope.original.output_format == "proactive_plan":
                self.assertNotIn("voice_intent", envelope.original.instruction)
                return answered('{"decision":"send","decision_confidence":0.9,'
                                '"angle":"轻松聊书","facts":[],"avoid":[]}')
            self.assertIn("voice_intent", envelope.original.user_instruction)
            self.assertIn("poke_intent", envelope.original.user_instruction)
            return answered('{"text":"想听听你最近读的书。","voice_intent":true,'
                            '"voice_text":"想听听你最近读的书。","poke_intent":true}')

        self.model_behavior = staged
        task = (await self.contact(app, self.opportunity("two-stage-voice-poke"))).unwrap().task
        await self.delivery_state(app, task.task_id, "delivered")
        saved = json.loads(self.runtime.read_one(
            "SELECT record_json FROM proactive_contacts WHERE task_id = ?", (task.task_id,))["record_json"])
        self.assertEqual(saved["voice"]["speech"], "想听听你最近读的书。")
        self.assertEqual(saved["poke"], {"count": 1})

    async def test_invalid_plan_stops_before_writing(self):
        app = await self.enabled()
        self.settings(app, {"generation_mode": "two_stage"}).unwrap()

        async def invalid(_):
            return answered('{"decision":"send","text":"已经写好的半句话"}')

        self.model_behavior = invalid
        result = await self.contact(app, self.opportunity("invalid-plan"))
        self.assertEqual(result.failure.code, "contact_plan_invalid")
        self.assertEqual(len(self.called), 1)
        self.assertEqual(self.sent, [])

    async def test_synthetic_diagnostic_keeps_its_premise_and_hides_test_language(self):
        app = await self.enabled()
        self.settings(app, {"generation_mode": "two_stage"}).unwrap()
        opportunity = self.opportunity("synthetic-two-stage")
        intent = self.intent(opportunity, summary="演练前提：角色刚画完一张画，想分享颜色选择")
        diagnostic = {"_diagnostic": {"route_id": "synthetic_event", "purpose": "chat"}}

        async def staged(envelope):
            guidance = envelope.original.user_instruction
            self.assertIn("合成情境演练", guidance)
            self.assertNotIn("合成情境演练", envelope.original.instruction)
            if envelope.original.output_format == "proactive_plan":
                return answered('{"decision":"send","decision_confidence":0.9,'
                                '"angle":"聊颜色选择","facts":[],"avoid":[]}')
            self.assertIn("QQ 的 text", guidance)
            return answered('{"text":"刚画完这张画，我还在想用哪种颜色更好。"}')

        self.model_behavior = staged
        with patch.object(app.contact_schedule, "validate_diagnostic_origin"):
            result = await app.proactive.contact(self.contact_context(), opportunity, (intent,),
                role_instruction="这是原角色人格，保持自然。", selection_seed="synthetic-two-stage",
                administrator_test=True, diagnostic_origin=diagnostic)
            self.assertIsNone(result.failure, result.failure)
            task = result.unwrap().task
            await self.delivery_state(app, task.task_id, "delivered")
        self.assertEqual(len(self.called), 2)
        self.assertIn("刚画完这张画", self.sent[0].text)


class TwoStageJudgedContactTests(ContactScheduleFixture, unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        super().setUp()
        self.profiles += (plan_profile("primary", max_output_tokens=100),
                          persona_judge_profile("primary", max_output_tokens=100))
        self.registry = FieldRegistry(version="contact-two-stage-judge.v1",
                                      fields=configuration_fields(self.profiles))

    async def test_planning_keeps_speakers_across_an_intervening_topic(self):
        host, _ = await self.scheduled(automatic=False)
        app = host.application
        self.settings(app, {"generation_mode": "two_stage", "cache_sharing_proactive": False,
                            "history_max_chars": 6000, "planning_history_material_limit": 3,
                            "dedup_last_message_enabled": False}).unwrap()
        exchanges = (
            ("忙什么呢？", "我刚归完一箱资料，还有一摞文件留在桌上。"),
            ("看了部纪录片。" + "片中沿途的山水都很美。" * 160, "我也喜欢这部。"),
            ("整理东西确实费神。", "我这边那摞文件还没收。"),
        )
        replies = iter(reply for _, reply in exchanges)

        async def staged(envelope):
            if envelope.original.output_format == "proactive_plan":
                return answered('{"decision":"send","decision_confidence":0.9,'
                                '"angle":"角色分享自己的整理进度","facts":[],"avoid":[]}')
            if envelope.original.output_format == "proactive_contact":
                return answered('{"text":"我打算一会儿再整理桌上的文件。"}')
            return answered(next(replies))

        self.model_behavior = staged
        for index, (text, _) in enumerate(exchanges):
            self.advance(app, 1)
            batch = host.receive(self.event(f"topic-{index}", text=text)).unwrap()
            await self.done(app, batch)
        task = (await self.contact(app)).unwrap().task
        await self.delivery_state(app, task.task_id, "delivered")
        plan, write = (call.original for call in self.contact_calls())
        rounds = [json.loads(item.payload) for item in plan.context.materials
                  if item.purpose == "recent_private_dialogue"]
        self.assertEqual([message["text"] for turn in rounds for message in turn["messages"]
                          if message["role"] == "assistant"], [reply for _, reply in exchanges])
        self.assertIn("谁做了什么", plan.user_instruction)
        self.assertIn("以可核验的原话为准", write.user_instruction)

    async def test_persona_review_still_runs_after_two_stage_writing(self):
        host, _ = await self.scheduled()
        app = host.application
        self.settings(app, {"generation_mode": "two_stage",
                            "enable_llm_proactive_persona_judge": True}).unwrap()

        async def staged(envelope):
            if envelope.original.output_format == "proactive_plan":
                return answered('{"decision":"send","decision_confidence":0.9,'
                                '"angle":"分享一个小念头","facts":[],"avoid":[]}')
            if any(item.purpose == "proactive_draft" for item in envelope.original.context.materials):
                return answered('{"decision":"send","score":90,"reason":"符合当前人格"}')
            return answered('{"text":"刚想起一件有趣的小事，想和你说说。"}')

        self.model_behavior = staged
        self.advance(app, 60)
        app.contact_schedule.advance()
        await self.automatic_delivery(app)
        task_id = self.contacts(app)[-1]["task_id"]
        observation = app.proactive.observe(self.contact_context(), task_id).unwrap()
        self.assertEqual(observation["stage_metrics"]["model"]["provider_calls"], 3)
        self.assertEqual(set(observation["stage_metrics"]["model"]["stages"]),
                         {"plan", "write", "judge"})
        self.assertTrue(observation["judge_allowed"])
        for call in self.contact_calls():
            evidence = [json.loads(item.payload) for item in call.original.context.materials
                        if item.purpose == "contact_evidence"]
            self.assertIn({"role": "user", "text": "输入 event-1"}, evidence)
        self.assertIn("说话人和指代", self.contact_calls()[-1].original.user_instruction)


class ContactSchemaContractTests(unittest.TestCase):
    def test_contact_schema_self_check_and_alert_fields_match_parser_contract(self):
        normal_staged = contact_schema(staged_write=True, official_alert=False)
        alert_staged = contact_schema(staged_write=True, official_alert=True)
        normal_single = contact_schema(staged_write=False, official_alert=False)
        alert_single = contact_schema(staged_write=False, official_alert=True)

        for schema in (normal_staged, normal_single):
            self.assertNotIn("coverage", schema["properties"])
            self.assertNotIn("coverage_quote", schema["properties"])
        for schema in (alert_staged, alert_single):
            self.assertIn("coverage", schema["properties"])
            self.assertIn("coverage_quote", schema["properties"])

        for schema in (normal_staged, alert_staged, normal_single, alert_single):
            self.assertEqual(schema["properties"]["image_subject_mode"], {
                "type": "string",
                "enum": list(PROACTIVE_IMAGE_SUBJECT_MODES),
            })
            self_check = schema["properties"]["self_check"]
            self.assertEqual(self_check["type"], "object")
            self.assertFalse(self_check["additionalProperties"])
            self.assertEqual(set(self_check["required"]),
                             {"in_character", "intrusive_risk", "send_decision", "reason"})
            self.assertEqual(self_check["properties"]["in_character"], {"type": "boolean"})
            self.assertEqual(set(self_check["properties"]["intrusive_risk"]["enum"]), SELF_CHECK_RISKS)
            self.assertEqual(set(self_check["properties"]["send_decision"]["enum"]), SELF_CHECK_DECISIONS)
            self.assertEqual(self_check["properties"]["reason"]["type"], "string")
            sample = {
                "self_check": {
                    "in_character": True,
                    "intrusive_risk": "low",
                    "send_decision": "send",
                    "reason": "ok",
                }
            }
            self.assertIsNotNone(extract_proactive_self_check(sample))


if __name__ == "__main__":
    unittest.main()
