"""Regression tests for epistemic memory guardrails, stratified recall, and habit noise filtering."""

from dataclasses import replace
from datetime import timedelta
import json
import unittest

from companion_v2.configuration.registry import FieldRegistry
from companion_v2.execution.models import encode, stamp
from companion_v2.memory.codec import source as decode_source
from companion_v2.memory.fact_index import FactIndex
from companion_v2.memory.habits import classify_message, message_is_noise
from companion_v2.memory.models import (AtomRef, MIN_DURABLE_CONFIDENCE, Proposal,
                                        TEMPORARY_STATE_TTL_DAYS)
from companion_v2.memory.reflection import reflection_profile
from companion_v2.memory.reflection_output import REFLECTION_SCHEMA, normalize_proposal
from companion_v2.memory.reflection_selection import _stratified_intents
from companion_v2.model_gateway.routing import configuration_fields
from tests.memory_support import MemoryFixture
from tests.test_host_application import HostFixture
from tests.test_management_access import NOW
from tests.test_role_tool_loop import answered


class EpistemicReflectionTests(HostFixture, unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        super().setUp()
        self.profiles += (reflection_profile("primary", max_output_tokens=100),)
        self.registry = FieldRegistry(
            version="pc36-reflection-test.v1",
            fields=configuration_fields(self.profiles),
        )

    async def _prepare_with_messages(self, texts):
        async def reply(_envelope):
            return answered("嗯，知道了。")
        self.model_behavior = reply
        host = await self.start()
        last_batch = None
        for idx, text in enumerate(texts):
            self.clock.advance(timedelta(minutes=5))
            last_batch = host.receive(self.event(f"msg-{idx}", text=text, at=self.clock.now())).unwrap()
            self.advance(host.application)
            await self.done(host.application, last_batch)
        context = self.context(host.application, last_batch)
        self.clock.advance(timedelta(minutes=1))
        return host, context

    async def test_non_durable_discourse_and_low_confidence_skip_without_retry_storm(self):
        host, context = await self._prepare_with_messages([
            "我一天能喝十杯美式哈哈，再写这个报错我就不当人了",
        ])
        app = host.application
        prepared = app.memory_reflection.prepare(
            context, request_id="epistemic-skip",
            start=self.clock.now() - timedelta(hours=1),
            end=self.clock.now(),
            role_instruction="原角色人格提示",
        ).unwrap()

        calls = []
        async def reflect(envelope):
            if envelope.original.output_format != "memory_reflection":
                return answered("知道了。")
            calls.append(envelope)
            source = json.loads(next(m.payload for m in envelope.original.context.materials
                                     if m.purpose == "reflection_source"))
            handle = source["handle"]
            return answered(encode({
                "summary": "只是开玩笑和发泄，不落长期事实。",
                "proposals": [
                    {
                        "item_id": "joke-item",
                        "operation": "add",
                        "evidence_handles": [handle],
                        "predicate": "饮用偏好",
                        "object": "每天十杯美式",
                        "representation": "用户开玩笑说一天能喝十杯美式。",
                        "target": None,
                        "discourse_basis": "joke_or_banter",
                        "confidence": 0.9,
                        "predicate_domain": "preference",
                        "supersedes_targets": [],
                        "details": [],
                    },
                    {
                        "item_id": "vent-item",
                        "operation": "add",
                        "evidence_handles": [handle],
                        "predicate": "职业意向",
                        "object": "再也不写代码",
                        "representation": "用户发泄说再报错不当人了。",
                        "target": None,
                        "discourse_basis": "venting",
                        "confidence": 0.85,
                        "predicate_domain": "work_study",
                        "supersedes_targets": [],
                        "details": [],
                    },
                    {
                        "item_id": "low-conf-item",
                        "operation": "add",
                        "evidence_handles": [handle],
                        "predicate": "饮用习惯",
                        "object": "可能喜欢美式",
                        "representation": "用户或许喜欢喝美式。",
                        "target": None,
                        "discourse_basis": "direct_fact",
                        "confidence": 0.42,
                        "predicate_domain": "habit",
                        "supersedes_targets": [],
                        "details": [],
                    },
                ],
                "pending_decisions": [],
                "anniversaries": [],
            }))

        self.model_behavior = reflect
        result = (await app.memory_reflection.run(context, prepared["batch_id"])).unwrap()
        self.assertEqual(result["state"], "complete", result)
        self.assertEqual(len(calls), 1, "epistemic skips must not trigger auto-repair retries")
        self.assertEqual(app.runtime.read_all("SELECT * FROM memory_atoms", ()), ())
        self.assertEqual(result["receipts"]["joke-item"]["state"], "skipped")
        self.assertEqual(result["receipts"]["joke-item"]["reason"], "epistemic_non_durable")
        self.assertEqual(result["receipts"]["vent-item"]["reason"], "epistemic_non_durable")
        self.assertEqual(result["receipts"]["low-conf-item"]["reason"], "epistemic_low_confidence")

    async def test_temporary_state_is_downgraded_to_short_with_bounded_expiry(self):
        host, context = await self._prepare_with_messages(["这两天胃不舒服不吃辣"])
        app = host.application
        prepared = app.memory_reflection.prepare(
            context, request_id="temp-state",
            start=self.clock.now() - timedelta(hours=1),
            end=self.clock.now(),
            role_instruction="原角色人格提示",
        ).unwrap()

        async def reflect(envelope):
            if envelope.original.output_format != "memory_reflection":
                return answered("知道了。")
            source = json.loads(next(m.payload for m in envelope.original.context.materials
                                     if m.purpose == "reflection_source"))
            return answered(encode({
                "summary": "记录近期的临时饮食忌口。",
                "proposals": [{
                    "item_id": "stomach-temp",
                    "operation": "add",
                    "evidence_handles": [source["handle"]],
                    "predicate": "近期忌口",
                    "object": "暂时不吃辣",
                    "representation": "用户这两天胃不舒服，暂时不吃辣。",
                    "target": None,
                    "discourse_basis": "temporary_state",
                    "confidence": 0.88,
                    "predicate_domain": "health",
                    "supersedes_targets": [],
                    "details": [
                        {"field": "retention", "value": "durable"},
                        {"field": "valid_to", "value": stamp(self.clock.now() + timedelta(days=90))},
                    ],
                }],
                "pending_decisions": [],
                "anniversaries": [],
            }))

        self.model_behavior = reflect
        result = (await app.memory_reflection.run(context, prepared["batch_id"])).unwrap()
        self.assertEqual(result["state"], "complete", result)
        receipt = result["receipts"]["stomach-temp"]
        self.assertEqual(receipt["state"], "persisted")
        fact = app.memory.writer.read(context, AtomRef(receipt["atom_id"], receipt["revision"])).unwrap()
        self.assertEqual(fact["retention"], "short")
        self.assertIsNotNone(fact["valid_to"])
        self.assertLessEqual(
            fact["valid_to"],
            stamp(self.clock.now() + timedelta(days=TEMPORARY_STATE_TTL_DAYS, seconds=5)),
        )

    async def test_stratified_recall_and_cross_predicate_supersedes_targets(self):
        host, context = await self._prepare_with_messages([
            "我目前住在北京，做后端开发，而且对花生严重过敏，记住别忘啦",
        ])
        app = host.application

        # Seed existing active facts (two normal + one pinned) from the first message.
        first_row = app.runtime.read_one(
            "SELECT event_json FROM conversation_inputs ORDER BY rowid ASC LIMIT 1", (),
        )
        old_source = decode_source(json.loads(first_row["event_json"])["source"])
        old_ev = app.memory.writer.access.capture(context, old_source)
        city_receipt = app.memory.writer.submit(
            context,
            Proposal("add", predicate="居住地", object="北京", representation="用户目前住在北京。",
                     evidence=(old_ev,), single_value=True, predicate_domain="identity"),
            operation_key="seed-city",
        ).unwrap()
        job_receipt = app.memory.writer.submit(
            context,
            Proposal("add", predicate="职业", object="后端开发", representation="用户做后端开发。",
                     evidence=(old_ev,), single_value=True, predicate_domain="work_study"),
            operation_key="seed-job",
        ).unwrap()
        pinned_receipt = app.memory.writer.submit(
            context,
            Proposal("add", predicate="过敏原", object="花生", representation="用户对花生严重过敏。",
                     evidence=(old_ev,), context_mode="pinned", predicate_domain="health"),
            operation_key="seed-allergy",
        ).unwrap()

        # Mark first message window closed; now start a new day's window with morning facts + noisy evening tail.
        self.clock.advance(timedelta(hours=1))
        day_start = self.clock.now()
        messages = [
            "告诉你个大消息，我换工作搬去上海做前端了，不在北京了",
            "下午一直在整理行李和交接文档，好忙好忙，顺便看了两集纪录片放松一下",
            "晚饭随便吃了点清淡的粥，外面还下了点小雨，感觉降温了不少，明天得多穿件外套出门才行",
            "今天真的跑断腿了，先去洗个澡收拾一下，等会儿回来可能就准备躺平了，明天还要早起赶地铁",
            "好累啊，眼睛都快睁不开了",
            "早点睡吧，晚安啦",
        ]
        for idx, text in enumerate(messages):
            self.clock.advance(timedelta(minutes=15))
            batch = host.receive(self.event(f"day2-{idx}", text=text, at=self.clock.now())).unwrap()
            self.advance(app)
            await self.done(app, batch)
        context = self.context(app, batch)
        self.clock.advance(timedelta(minutes=1))

        prepared = app.memory_reflection.prepare(
            context, request_id="day2-stratified",
            start=day_start, end=self.clock.now(),
            role_instruction="原角色人格提示",
        ).unwrap()
        manifest = json.loads(app.memory_reflection._row(context, prepared["batch_id"])["manifest_json"])
        recalled_ids = {ref["atom_id"] for ref in manifest["facts"]}
        # Morning-relevant facts (居住地/职业) AND pinned fact (过敏原) must ALL be recalled despite evening tail!
        self.assertIn(city_receipt["atom_id"], recalled_ids)
        self.assertIn(job_receipt["atom_id"], recalled_ids)
        self.assertIn(pinned_receipt["atom_id"], recalled_ids)

        # Now run reflection emitting a renamed predicate ("现居城市") that supersedes old "居住地" via supersedes_targets,
        # plus an implicit mismatched `correct` on "职业" -> "岗位方向".
        async def reflect(envelope):
            if envelope.original.output_format != "memory_reflection":
                return answered("知道了。")
            facts = [json.loads(m.payload) for m in envelope.original.context.materials
                     if m.purpose == "existing_fact"]
            city_handle = next(f["handle"] for f in facts if f["atom_id"] == city_receipt["atom_id"])
            job_handle = next(f["handle"] for f in facts if f["atom_id"] == job_receipt["atom_id"])
            sources = [json.loads(m.payload) for m in envelope.original.context.materials
                       if m.purpose == "reflection_source"]
            morning_handle = next(s["handle"] for s in sources if "上海" in s["text"])
            return answered(encode({
                "summary": "更新了用户的城市与岗位变化。",
                "proposals": [
                    {
                        "item_id": "new-city",
                        "operation": "add",
                        "evidence_handles": [morning_handle],
                        "predicate": "现居城市",
                        "object": "上海",
                        "representation": "用户已搬去上海工作生活。",
                        "target": None,
                        "discourse_basis": "direct_fact",
                        "confidence": 0.95,
                        "predicate_domain": "identity",
                        "supersedes_targets": [city_handle],
                        "details": [{"field": "single_value", "value": True}],
                    },
                    {
                        "item_id": "new-job",
                        "operation": "correct",
                        "evidence_handles": [morning_handle],
                        "predicate": "岗位方向",
                        "object": "前端开发",
                        "representation": "用户现在改做前端开发。",
                        "target": job_handle,
                        "discourse_basis": "direct_fact",
                        "confidence": 0.93,
                        "predicate_domain": "work_study",
                        "supersedes_targets": [],
                        "details": [{"field": "single_value", "value": True}],
                    },
                ],
                "pending_decisions": [],
                "anniversaries": [],
            }))

        self.model_behavior = reflect
        result = (await app.memory_reflection.run(context, prepared["batch_id"])).unwrap()
        self.assertEqual(result["state"], "complete", result)
        self.assertEqual(result["receipts"]["new-city"]["state"], "persisted")
        self.assertEqual(result["receipts"]["new-job"]["state"], "persisted")

        # Old facts must be invalidated so contradictory pairs do not coexist!
        self.assertFalse(app.memory.writer.read(
            context, AtomRef(city_receipt["atom_id"], city_receipt["revision"])).is_success)
        self.assertFalse(app.memory.writer.read(
            context, AtomRef(job_receipt["atom_id"], job_receipt["revision"])).is_success)
        # Anti-resurrection guard must block re-inserting old "居住地=北京" using only old evidence!
        resurrect = app.memory.writer.submit(
            context,
            Proposal("add", predicate="居住地", object="北京", representation="用户目前住在北京。",
                     evidence=(old_ev,), single_value=True),
            operation_key="resurrect-city",
        )
        self.assertFalse(resurrect.is_success)
        self.assertEqual(resurrect.failure.code, "memory_corrected_evidence")


class EpistemicWriterAndHelperTests(MemoryFixture, unittest.TestCase):
    def test_writer_hard_guardrails_block_non_durable_and_low_confidence_durable(self):
        ev = (self.evidence("我每天能喝十杯美式哈哈"),)
        joke = Proposal("add", predicate="饮用偏好", object="十杯美式", representation="开玩笑。",
                        evidence=ev, discourse_basis="joke_or_banter", confidence=0.95)
        self.assertEqual(self.memory.submit(self.context, joke, operation_key="joke").failure.code,
                         "memory_epistemic_non_durable")
        low = Proposal("add", predicate="饮用偏好", object="可能喝美式", representation="不确定。",
                       evidence=ev, discourse_basis="direct_fact", confidence=MIN_DURABLE_CONFIDENCE - 0.1)
        self.assertEqual(self.memory.submit(self.context, low, operation_key="low").failure.code,
                         "memory_epistemic_low_confidence")
        # Short retention with lower confidence remains allowed.
        short = Proposal("add", predicate="近期状态", object="有点困", representation="用户目前有点困。",
                         evidence=ev, retention="short", valid_to=NOW + timedelta(days=2),
                         discourse_basis="temporary_state", confidence=0.5)
        self.assertTrue(self.memory.submit(self.context, short, operation_key="short-ok").is_success)


class EpistemicHelperTests(unittest.TestCase):
    def test_soft_aliases_and_reflection_schema_fields(self):
        props = REFLECTION_SCHEMA["properties"]["proposals"]["items"]["properties"]
        for field in ("discourse_basis", "confidence", "predicate_domain", "supersedes_targets"):
            self.assertIn(field, props)
        data = normalize_proposal({
            "operation": "add",
            "evidence_handles": ["s1"],
            "predicate": "饮用习惯",
            "object": "早起喝温水",
            "representation": "用户习惯早起喝温水。",
            "discourse_basis": "稳定偏好",
            "predicate_domain": "习惯",
            "confidence": 0.9,
            "supersedes_targets": ["f1"],
        }, {"fact_handles": {"f1": {"atom_id": "atom-1", "revision": 2}}})
        self.assertEqual(data["discourse_basis"], "stable_preference")
        self.assertEqual(data["predicate_domain"], "habit")
        self.assertEqual(data["supersedes_targets"], [{"atom_id": "atom-1", "revision": 2}])

        # Dual-writing promoted fields at both top-level and details keeps top-level without invalid_details.
        dual = normalize_proposal({
            "operation": "add",
            "evidence_handles": ["s1"],
            "predicate": "饮用习惯",
            "object": "早起喝温水",
            "representation": "用户习惯早起喝温水。",
            "discourse_basis": "stable_preference",
            "predicate_domain": "habit",
            "confidence": 0.9,
            "details": [
                {"field": "confidence", "value": 0.7},
                {"field": "discourse_basis", "value": "direct_fact"},
                {"field": "predicate_domain", "value": "preference"},
                {"field": "single_value", "value": True},
            ],
        }, {"fact_handles": {}})
        self.assertEqual(dual["confidence"], 0.9)
        self.assertEqual(dual["discourse_basis"], "stable_preference")
        self.assertEqual(dual["predicate_domain"], "habit")
        self.assertTrue(dual["single_value"])

        # Legacy details-only confidence still works when top-level is omitted.
        legacy = normalize_proposal({
            "operation": "add",
            "evidence_handles": ["s1"],
            "predicate": "饮用习惯",
            "object": "早起喝温水",
            "representation": "用户习惯早起喝温水。",
            "details": [{"field": "confidence", "value": 0.85}],
        }, {"fact_handles": {}})
        self.assertEqual(legacy["confidence"], 0.85)

        from companion_v2.memory.prompts import REFLECTION_INSTRUCTION
        self.assertNotIn("valid_to、confidence", REFLECTION_INSTRUCTION)

    def test_stratified_intents_never_exceed_fact_index_token_limit(self):
        entries = [("human_message", "".join(chr(0x4E00 + ((i * 23 + j) % 2000)) for j in range(400)))
                   for i in range(6)]
        intents = _stratified_intents(entries)
        self.assertGreaterEqual(len(intents), 3)
        for intent in intents:
            # Must never raise memory_query_terms_exceeded (>512 tokens)
            expr = FactIndex.expression(intent)
            self.assertTrue(expr)

    def test_habit_noise_filter_drops_pure_closings_and_laughter_only(self):
        for noise in ("晚安", "晚安啦", "早安", "拜拜", "嗯嗯", "好的", "哈哈哈", "hhhh", "2333", "。。。"):
            with self.subTest(noise=noise):
                self.assertTrue(message_is_noise(noise))
                self.assertEqual(classify_message(noise), ("", "", ""))
        for keep in ("我准备睡了，晚安", "晚上又想吃面条", "每天七点起床跑步"):
            with self.subTest(keep=keep):
                self.assertFalse(message_is_noise(keep))
                self.assertEqual(classify_message(keep)[0], "原话线索")


if __name__ == "__main__":
    unittest.main()
