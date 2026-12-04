"""Comprehensive tests for the 2-tier background state maintenance & journal selection pre-gate."""

from __future__ import annotations

import asyncio
from dataclasses import replace
from datetime import timedelta
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from astrbot_host.laya_client import LayaDecisionClient
from companion_v2.configuration.models import ConfigLayer, ConfigTarget, ConfigurationError
from companion_v2.conversation.native_observations import NativeConversationObservations
from companion_v2.decision.client import LayaClientError
from companion_v2.decision.prompt import (
    STATE_DELTA_CHOICES,
    render_state_delta_state,
    state_delta_question,
)
from companion_v2.decision.service import LayaDecisionService
from companion_v2.decision.store import LayaSettingsStore
from companion_v2.execution.models import digest, encode, stamp
from companion_v2.foundation.refs import AudienceRef, SourceRef, SubjectKind, SubjectRef, VersionRef
from companion_v2.role_work.background_gate import (
    BACKGROUND_GATE_ENGINES,
    BACKGROUND_GATE_ENGINE_AUTO_JEV,
    BACKGROUND_GATE_ENGINE_LLM,
    BACKGROUND_GATE_ENGINE_RULES_ONLY,
    DEFAULT_BACKGROUND_GATE_ENGINE,
    has_explicit_state_transition,
    is_trivial_phatic_dialogue,
    normalize_gate_engine,
    prefilter_journal_materials,
    validate_gate_engine,
)
from companion_v2.role_work.journal.materials import JournalMaterial, MaterialKind
from companion_v2.role_work.journal.selection import (
    SELECTION_INPUT_BYTES,
    material_size,
    needs_selection,
    prefilter_materials,
    raw_needs_selection,
)
from companion_v2.role_work.state.configuration import (
    DEFAULTS as STATE_DEFAULTS,
    GROUP as STATE_GROUP,
    StateConfigurationOwner,
    configuration_fields,
)
from companion_v2.role_work.state.maintenance import (
    DIALOGUE_REFRESH_DEBOUNCE_SECONDS,
    DIALOGUE_STALE_FALLBACK_MINUTES,
    _maintenance_settings,
)
from companion_v2.role_work.state.ownership import role_schedule_key
from companion_v2.role_work.state.settings_scope import ROLE_ONLY_FIELDS
from companion_v2.sources.models import SourceRecord
from companion_v2.storage.runtime import StorageRuntime
from tests.test_management_access import NOW, ROLE, SCOPE
from tests.test_role_journal_triggers import JournalTriggerFixture
from tests.test_role_state import StateFixture, state_data
from tests.test_role_tool_loop import answered


class BackgroundGateConfigurationTests(unittest.TestCase):
    def test_defaults_registration_validation_and_prompt_hygiene(self):
        self.assertEqual(DEFAULT_BACKGROUND_GATE_ENGINE, BACKGROUND_GATE_ENGINE_AUTO_JEV)
        self.assertEqual(STATE_DEFAULTS["background_gate_engine"], "auto_jev")
        self.assertIn("background_gate_engine", ROLE_ONLY_FIELDS)
        fields = {field.field_id: field for field in configuration_fields()}
        self.assertIn("role.state.background_gate_engine", fields)
        self.assertEqual(fields["role.state.background_gate_engine"].default, "auto_jev")

        for engine in BACKGROUND_GATE_ENGINES:
            validate_gate_engine({"background_gate_engine": engine})
            self.assertEqual(normalize_gate_engine(engine), engine)
        self.assertEqual(normalize_gate_engine("unknown"), "auto_jev")
        self.assertEqual(normalize_gate_engine(None), "auto_jev")

        for bad in ("", "jev", "auto", "disabled", None, True, 123):
            with self.assertRaises(ConfigurationError) as error:
                validate_gate_engine({"background_gate_engine": bad})
            self.assertEqual(error.exception.code, "state_background_gate_engine_invalid")

        # Internal gate setting must never leak into maintenance_basis["settings"].
        pruned = _maintenance_settings({**STATE_DEFAULTS, "background_gate_engine": "llm"})
        self.assertNotIn("background_gate_engine", pruned)

    def test_role_configuration_owner_persists_background_gate_engine_at_role_layer(self):
        with tempfile.TemporaryDirectory(prefix="companion-v2-bg-gate-") as tmp:
            runtime = StorageRuntime.open(data_root=Path(tmp), installation_id="inst-bg-gate")
            try:
                owner = StateConfigurationOwner(runtime)
                fields = configuration_fields()
                role = SubjectRef("inst-bg-gate", SubjectKind.BOT, "role-gate")
                role_target = ConfigTarget("inst-bg-gate", ConfigLayer.ROLE, role, bot_id="bot-1")
                snap = owner.read(role_target, fields)
                self.assertEqual(snap.fields[f"{STATE_GROUP}.background_gate_engine"].value, "auto_jev")

                owner.write(
                    role_target,
                    fields,
                    changes={f"{STATE_GROUP}.background_gate_engine": "llm"},
                    reset=(),
                    expected_revision=snap.revision,
                    observed_at=NOW,
                )
                reread = owner.read(role_target, fields)
                self.assertEqual(reread.fields[f"{STATE_GROUP}.background_gate_engine"].value, "llm")

                with self.assertRaises(ConfigurationError) as bad_err:
                    owner.write(
                        role_target,
                        fields,
                        changes={f"{STATE_GROUP}.background_gate_engine": "bad_mode"},
                        reset=(),
                        expected_revision=reread.revision,
                        observed_at=NOW,
                    )
                self.assertEqual(bad_err.exception.code, "state_background_gate_engine_invalid")
            finally:
                runtime.close()


class Tier1PhaticAndTransitionFilterTests(unittest.TestCase):
    def test_trivial_phatic_smalltalk_is_filtered_at_zero_ms(self):
        phatic_samples = (
            "",
            "   ",
            "嗯",
            "嗯嗯",
            "嗯嗯好呀",
            "好的",
            "好的呀～",
            "哈哈",
            "哈哈哈哈！",
            "早安",
            "早安！",
            "早上好",
            "收到",
            "ok",
            "OKK",
            "thanks",
            "👍",
            "😂",
            "[表情]",
            "[动画表情]",
            "[CQ:face,id=178]",
            "嗯，好的",
            "哈哈哈 收到",
        )
        for sample in phatic_samples:
            self.assertTrue(is_trivial_phatic_dialogue(sample), f"Expected phatic: {sample!r}")
            self.assertFalse(has_explicit_state_transition(sample), f"Unexpected transition: {sample!r}")

    def test_explicit_state_transitions_and_clues_are_never_filtered(self):
        explicit_transitions = (
            "刚起床喝水",
            "准备睡了，晚安",
            "昨晚失眠了今天好困",
            "今天累瘫了精力耗尽",
            "突然发烧有点不舒服",
            "感冒了刚吃完药",
            "好饿啊还没吃晚饭",
            "刚到家把衣服晾完了",
            "准备出门去超市",
            "今天下班路上堵车",
            "下午的会取消了改期到明天",
            "临时有事现在很忙",
            "刚吵架气死了心情不好",
            "早安，刚起床有点头疼",
            "好的，我去洗澡准备睡了",
        )
        for sample in explicit_transitions:
            self.assertFalse(is_trivial_phatic_dialogue(sample), f"Must NOT filter transition: {sample!r}")
            self.assertTrue(has_explicit_state_transition(sample), f"Must detect explicit transition: {sample!r}")

        non_phatic_substantive = (
            "今天聊得挺开心的",
            "晚安",
            "外面下雨了有点冷",
            "帮我看看这段 Python 代码为什么会死锁",
            "你觉得红楼梦里最打动你的是哪一段？",
        )
        for sample in non_phatic_substantive:
            self.assertFalse(is_trivial_phatic_dialogue(sample), f"Must NOT filter substantive text: {sample!r}")


class JournalSelectionPrefilterUnitTests(unittest.TestCase):
    def _source(self, name: str) -> SourceRef:
        return SourceRef(name, "fixture", SCOPE, VersionRef(name, 1), NOW)

    def _conv(self, idx: int, text: str, *, day: str = "2026-09-21") -> JournalMaterial:
        return JournalMaterial(
            f"conv-{idx:03d}",
            MaterialKind.CONVERSATION,
            f"对方当时表达：{text}",
            f"conv-origin-{idx:03d}",
            day,
            self._source(f"src-{idx:03d}"),
        )

    def test_prefilter_prunes_fillers_dedupes_near_identical_and_keeps_distinct_evidence(self):
        act_a = JournalMaterial(
            "act-1", MaterialKind.ACTION, "活动状态：已完成；整理书架", "act-origin-1",
            "2026-09-21", activity=VersionRef("act-1", 1),
        )
        act_b = JournalMaterial(
            "act-2", MaterialKind.ACTION, "活动状态：已完成；整理书架", "act-origin-2",
            "2026-09-21", activity=VersionRef("act-2", 1),
        )
        reading = JournalMaterial(
            "read-1", MaterialKind.READING, "本次已读原文：嗯", "read-origin-1",
            "2026-09-21", source=self._source("read-src"), activity=VersionRef("read-act", 1),
        )
        items = (
            self._conv(1, "嗯"),
            self._conv(2, "好的"),
            self._conv(3, "哈哈哈哈"),
            self._conv(4, "[表情]"),
            self._conv(5, "收到了一条没有可读取文本的消息。"),
            self._conv(6, "今天在河边散步看到了特别漂亮的晚霞"),
            self._conv(7, "今天在河边散步看到了特别漂亮的晚霞！"),
            self._conv(8, "今天花了 30 元买了一杯手冲咖啡"),
            self._conv(9, "今天花了 50 元买了一杯手冲咖啡"),
            act_a,
            act_b,
            reading,
        )
        filtered = prefilter_journal_materials(items)
        ids = [item.material_id for item in filtered]
        # Fillers 1-5 pruned; near-duplicate 6/7 keeps richer item 7; distinct digits 8/9 both kept;
        # distinct activities & reading kept intact.
        self.assertEqual(ids, ["conv-007", "conv-008", "conv-009", "act-1", "act-2", "read-1"])

    def test_needs_selection_bypasses_llm_when_prefilter_brings_inventory_within_budget(self):
        fillers = tuple(self._conv(i, ("嗯", "好的", "哈哈", "早安", "[表情]")[i % 5]) for i in range(60))
        near_dups = tuple(
            self._conv(100 + i, "今天下午在阳台给绿植浇水换土，顺便修剪了枯叶" + ("！" if i % 2 else ""))
            for i in range(15)
        )
        distinct = tuple(
            self._conv(200 + i, f"今天记录的第 {i} 件独立小事：去了不同的街角书店翻看画册。")
            for i in range(10)
        )
        inventory = fillers + near_dups + distinct
        self.assertGreater(len(inventory), 64)
        self.assertTrue(raw_needs_selection(inventory))
        self.assertFalse(needs_selection(inventory))
        filtered = prefilter_materials(inventory)
        self.assertEqual(len(filtered), 11)  # 1 kept from near_dups + 10 distinct


class JournalSelectionTriggerIntegrationTests(JournalTriggerFixture, unittest.IsolatedAsyncioTestCase):
    def _ingest_chat(self, idx: int, text: str):
        self.host_instance.receive(self.event(f"msg-{idx:03d}", text=text)).unwrap()

    async def test_daily_trigger_skips_selection_llm_when_prefilter_removes_filler_and_duplicates(self):
        await self.setup_triggers()
        # 70 total conversation materials: 55 phatic fillers + 10 near-duplicate pings + 5 real items.
        for i in range(55):
            self._ingest_chat(i, ("嗯", "好的", "哈哈", "早安", "[表情]")[i % 5])
        for i in range(10):
            self._ingest_chat(100 + i, "今天傍晚沿着湖边慢跑了一圈感觉很轻松" + ("！" if i % 2 else ""))
        for i in range(5):
            self._ingest_chat(200 + i, f"今天完成第 {i + 1} 项独立小计划，顺便写下几行笔记。")

        gathered = self.app.journal_material_collector.for_day(self.task_context, self.target())
        self.assertGreater(len(gathered.materials), 64)
        self.assertTrue(raw_needs_selection(gathered.materials))
        self.assertFalse(gathered.requires_selection)

        receipt = (await self.daily()).unwrap()
        self.assertEqual(receipt.state, "written", receipt)
        self.assertIsNone(receipt.selection_task_id)
        # Only 1 LLM call (journal diary write) — ZERO `role.journal.select` LLM calls!
        self.assertEqual([env.original.output_format for env in self.called], ["journal"])
        saved = self.app.role_journal.get(self.target().key)
        self.assertEqual(len(saved.draft.materials), 6)

    async def test_writer_select_prefilters_before_multi_batch_48kb_llm_calls(self):
        await self.setup_triggers()
        # Real long activities (~35KB total) + repeated large duplicate conversation blobs (~45KB)
        # -> raw exceeds 48KB (multi-batch), prefiltered drops back under 48KB (single selection/write).
        for idx in range(6):
            self.app.role_life.add_activity(
                replace(
                    self._make_activity(f"real-{idx:02d}", f"独立真实活动记录{idx}。" * 200),
                )
            )
        repeated_blob = "这是一段被不小心重复发送了很多次的超长闲聊记录。" * 100
        for idx in range(10):
            self._ingest_chat(300 + idx, repeated_blob + ("！" if idx % 2 else ""))

        gathered = self.app.journal_material_collector.for_day(self.task_context, self.target())
        self.assertGreater(sum(map(material_size, gathered.materials)), SELECTION_INPUT_BYTES)
        filtered = prefilter_materials(gathered.materials)
        self.assertLess(sum(map(material_size, filtered)), SELECTION_INPUT_BYTES)
        self.assertFalse(gathered.requires_selection)

        receipt = (await self.daily()).unwrap()
        self.assertEqual(receipt.state, "written", receipt)
        # Skipped multi-batch `role.journal.select` completely!
        self.assertEqual([env.original.output_format for env in self.called], ["journal"])

    def _make_activity(self, activity_id: str, description: str):
        from companion_v2.role_work import RoleActivity, RoleActivityState
        return RoleActivity(activity_id, ROLE.subject_id, SCOPE, NOW, RoleActivityState.ACTIVE,
                            description=description)


class StateMaintenanceHybridGateTests(StateFixture, unittest.IsolatedAsyncioTestCase):
    async def _ready(self, *, engine: str = "auto_jev"):
        host, app, context, manager = self.setup_state()
        self.configure(manager, enabled=True, background_gate_engine=engine)
        app.state_maintenance.bind(context, "原角色人格提示")
        with self.runtime.transaction() as connection:
            connection.execute(
                "UPDATE role_state_schedules SET next_at = ?",
                (stamp(NOW + timedelta(minutes=30)),),
            )
        await self.start(host)
        return host, app, context, manager

    def _capture_dialogue(self, app, context, obs_id: str, text: str, *, kind: str = "input"):
        observations = NativeConversationObservations(app.messages)
        observations.capture_together(
            context, observation_id=obs_id, event_id=obs_id,
            text=text, at=self.clock.now(), kind=kind,
        )

    def _is_gate_llm_call(self, env) -> bool:
        return any(m.purpose == "state_delta_dialogue_slice" for m in env.original.context.materials)

    def _state_calls(self) -> int:
        return sum(
            1 for item in self.called
            if item.original.output_format == "role_state" and not self._is_gate_llm_call(item)
        )

    async def test_tier1_phatic_turns_never_schedule_stale_even_after_15_minutes_while_transitions_do(self):
        _, app, context, _ = await self._ready(engine="rules_only")
        self.model_behavior = lambda env: asyncio.sleep(0, result=answered(encode(state_data(energy=80))))
        first = await app.state_maintenance.run(context, "原角色人格提示", "seed-tier1")
        self.assertEqual(first["state"], "succeeded", first)

        # Advance past 15-min fallback window.
        self.clock.advance(timedelta(minutes=DIALOGUE_STALE_FALLBACK_MINUTES + 2))
        schedule_key = role_schedule_key(context)
        far_next = stamp(self.clock.now() + timedelta(minutes=25))
        with self.runtime.transaction() as connection:
            connection.execute(
                "UPDATE role_state_schedules SET next_at = ? WHERE context_key = ?",
                (far_next, schedule_key),
            )

        # Pure phatic messages must be ignored even after >= 15 min!
        for phatic in ("嗯", "好的", "哈哈", "早安", "👍", "[表情]"):
            self.assertFalse(
                app.state_maintenance.mark_dialogue_stale(context, text=phatic, source="dialogue"),
                f"Phatic turn should not mark stale: {phatic!r}",
            )
        self.assertIsNone(app.state_maintenance._read_dialogue_stale(context))

        # Even if phatic turns were captured into native observations, idle check still skips!
        self._capture_dialogue(app, context, "phatic-1", "嗯")
        self.clock.advance(timedelta(seconds=5))
        self._capture_dialogue(app, context, "phatic-2", "哈哈")
        with self.runtime.transaction() as connection:
            connection.execute(
                "UPDATE role_state_schedules SET next_at = ? WHERE context_key = ?",
                (stamp(self.clock.now()), schedule_key),
            )
        app.state_maintenance.advance()
        await asyncio.sleep(0.05)
        self.assertEqual(self._state_calls(), 1)

        # Explicit illness/fatigue/sleep/schedule/location/mood transitions ALWAYS mark stale immediately!
        self.assertTrue(app.state_maintenance.mark_dialogue_stale(context, text="突然有点发烧好难受", source="dialogue"))
        marker = app.state_maintenance._read_dialogue_stale(context)
        self.assertTrue(marker["transition"])

    async def test_tier2_auto_jev_skips_when_no_delta_runs_when_yes_and_falls_back_when_unconfigured(self):
        _, app, context, _ = await self._ready(engine="auto_jev")
        self.model_behavior = lambda env: asyncio.sleep(0, result=answered(encode(state_data(energy=78))))
        first = await app.state_maintenance.run(context, "原角色人格提示", "seed-jev")
        self.assertEqual(first["state"], "succeeded", first)
        self.assertEqual(self._state_calls(), 1)

        # 1) Configure fake JEV returning state_delta_present="no" for non-state tech discussion.
        jev_calls = []

        class FakeJevService:
            def __init__(self, choice: str):
                self.choice = choice
                self.traces = []

            def set_trace(self, event_ref=None, source="conversation"):
                self.traces.append((event_ref, source))

            async def classify_state_delta(self, facts, *, timeout_seconds=None):
                jev_calls.append(facts)
                return {"status": "ok", "state_delta_present": self.choice, "mode": "jev", "elapsed_ms": 28}

        app.attach_laya_decision(lambda _ctx: FakeJevService("no"))
        self.clock.advance(timedelta(minutes=DIALOGUE_STALE_FALLBACK_MINUTES + 1))
        self._capture_dialogue(app, context, "tech-1", "你觉得快速排序和归并排序在链表上哪个表现更好？")
        self.assertTrue(app.state_maintenance.mark_dialogue_stale(
            context, text="你觉得快速排序和归并排序在链表上哪个表现更好？", source="dialogue",
        ))
        self.clock.advance(timedelta(seconds=DIALOGUE_REFRESH_DEBOUNCE_SECONDS))
        res_skip = await app.state_maintenance.run(context, "原角色人格提示", "jev-skip-round")
        self.assertEqual(res_skip["state"], "skipped")
        self.assertEqual(res_skip["reason"], "background_gate_no_state_delta")
        self.assertEqual(res_skip["engine"], "auto_jev")
        self.assertEqual(len(jev_calls), 1)
        self.assertEqual(self._state_calls(), 1)  # Full 3k-6k token LLM call SAVED!
        self.assertIsNone(app.state_maintenance._read_dialogue_stale(context))

        # 2) Explicit state transition MUST bypass JEV even if JEV would say "no"!
        self.clock.advance(timedelta(minutes=2))
        self._capture_dialogue(app, context, "trans-1", "我突然有点发烧头疼，准备躺下睡一会儿")
        self.assertTrue(app.state_maintenance.mark_dialogue_stale(
            context, text="我突然有点发烧头疼，准备躺下睡一会儿", source="dialogue",
        ))
        self.clock.advance(timedelta(seconds=DIALOGUE_REFRESH_DEBOUNCE_SECONDS))
        res_trans = await app.state_maintenance.run(context, "原角色人格提示", "jev-bypass-transition")
        self.assertEqual(res_trans["state"], "succeeded", res_trans)
        self.assertEqual(len(jev_calls), 1)  # JEV was NOT called; bypassed directly!
        self.assertEqual(self._state_calls(), 2)

        # 3) JEV returning "yes" proceeds to full state maintenance.
        app.attach_laya_decision(lambda _ctx: FakeJevService("yes"))
        self.clock.advance(timedelta(minutes=DIALOGUE_STALE_FALLBACK_MINUTES + 1))
        self._capture_dialogue(app, context, "subtle-1", "折腾了一整天总算把展板全搭好了，感觉肩膀都快抬不起来")
        self.assertTrue(app.state_maintenance.mark_dialogue_stale(
            context, text="折腾了一整天总算把展板全搭好了，感觉肩膀都快抬不起来", source="dialogue",
        ))
        self.clock.advance(timedelta(seconds=DIALOGUE_REFRESH_DEBOUNCE_SECONDS))
        res_yes = await app.state_maintenance.run(context, "原角色人格提示", "jev-yes-round")
        self.assertEqual(res_yes["state"], "succeeded", res_yes)
        self.assertEqual(len(jev_calls), 2)
        self.assertEqual(self._state_calls(), 3)

        # 4) Unconfigured JEV (resolver=None) silently falls back to Tier 1 without errors.
        app.laya_decision_resolver = None
        self.clock.advance(timedelta(minutes=DIALOGUE_STALE_FALLBACK_MINUTES + 1))
        self._capture_dialogue(app, context, "fallback-1", "我们来讨论一下这周读的那本科幻小说的结构吧")
        self.assertTrue(app.state_maintenance.mark_dialogue_stale(
            context, text="我们来讨论一下这周读的那本科幻小说的结构吧", source="dialogue",
        ))
        self.clock.advance(timedelta(seconds=DIALOGUE_REFRESH_DEBOUNCE_SECONDS))
        res_fallback = await app.state_maintenance.run(context, "原角色人格提示", "jev-fallback-round")
        self.assertEqual(res_fallback["state"], "succeeded", res_fallback)
        self.assertEqual(self._state_calls(), 4)

    async def test_tier2_llm_mode_reuses_task_model_router_and_skips_or_runs(self):
        _, app, context, _ = await self._ready(engine="llm")
        gate_decision = {"answer": '{"state_delta_present":"no"}'}

        async def _model(env):
            if self._is_gate_llm_call(env):
                self.assertLessEqual(env.max_output_tokens, 64)
                return answered(gate_decision["answer"])
            return answered(encode(state_data(energy=74)))

        self.model_behavior = _model
        first = await app.state_maintenance.run(context, "原角色人格提示", "seed-llm")
        self.assertEqual(first["state"], "succeeded", first)
        self.assertEqual(self._state_calls(), 1)

        # 1) Routed light LLM returns "no" -> full role.state.maintain skipped!
        self.clock.advance(timedelta(minutes=DIALOGUE_STALE_FALLBACK_MINUTES + 1))
        self._capture_dialogue(app, context, "llm-no-1", "顺便问一下 SQLite 的 WAL 模式和回滚日志有什么区别？")
        self.assertTrue(app.state_maintenance.mark_dialogue_stale(
            context, text="顺便问一下 SQLite 的 WAL 模式和回滚日志有什么区别？", source="dialogue",
        ))
        self.clock.advance(timedelta(seconds=DIALOGUE_REFRESH_DEBOUNCE_SECONDS))
        res_skip = await app.state_maintenance.run(context, "原角色人格提示", "llm-skip-round")
        self.assertEqual(res_skip["state"], "skipped")
        self.assertEqual(res_skip["engine"], "llm")
        self.assertEqual(res_skip["reason"], "background_gate_no_state_delta")
        self.assertEqual(self._state_calls(), 1)
        gate_calls = [env for env in self.called if self._is_gate_llm_call(env)]
        self.assertEqual(len(gate_calls), 1)

        # 2) Routed light LLM returns "yes" -> full role.state.maintain executes!
        gate_decision["answer"] = '{"state_delta_present":"yes"}'
        self.clock.advance(timedelta(minutes=DIALOGUE_STALE_FALLBACK_MINUTES + 1))
        self._capture_dialogue(app, context, "llm-yes-1", "今天在外面跑了一整天采访，感觉整个人都有点飘")
        self.assertTrue(app.state_maintenance.mark_dialogue_stale(
            context, text="今天在外面跑了一整天采访，感觉整个人都有点飘", source="dialogue",
        ))
        self.clock.advance(timedelta(seconds=DIALOGUE_REFRESH_DEBOUNCE_SECONDS))
        res_yes = await app.state_maintenance.run(context, "原角色人格提示", "llm-yes-round")
        self.assertEqual(res_yes["state"], "succeeded", res_yes)
        self.assertEqual(self._state_calls(), 2)

        # 3) Routed light LLM returning malformed output fails open (never drops updates).
        gate_decision["answer"] = "not-json"
        self.clock.advance(timedelta(minutes=DIALOGUE_STALE_FALLBACK_MINUTES + 1))
        self._capture_dialogue(app, context, "llm-bad-1", "最近这几天作息总是颠倒过来，白天提不起精神")
        self.assertTrue(app.state_maintenance.mark_dialogue_stale(
            context, text="最近这几天作息总是颠倒过来，白天提不起精神", source="dialogue",
        ))
        self.clock.advance(timedelta(seconds=DIALOGUE_REFRESH_DEBOUNCE_SECONDS))
        res_failopen = await app.state_maintenance.run(context, "原角色人格提示", "llm-failopen-round")
        self.assertEqual(res_failopen["state"], "succeeded", res_failopen)
        self.assertEqual(self._state_calls(), 3)

    async def test_tier2_rules_only_mode_never_calls_jev_or_light_llm(self):
        _, app, context, _ = await self._ready(engine="rules_only")
        self.model_behavior = lambda env: asyncio.sleep(0, result=answered(encode(state_data(energy=79))))
        first = await app.state_maintenance.run(context, "原角色人格提示", "seed-rules")
        self.assertEqual(first["state"], "succeeded", first)

        jev_called = []

        class MustNotCallJev:
            async def classify_state_delta(self, facts, *, timeout_seconds=None):
                jev_called.append(facts)
                return {"status": "ok", "state_delta_present": "no"}

        app.attach_laya_decision(lambda _ctx: MustNotCallJev())
        self.clock.advance(timedelta(minutes=DIALOGUE_STALE_FALLBACK_MINUTES + 1))
        self._capture_dialogue(app, context, "rules-1", "我们来聊一聊昨天提到的那部纪录片吧")
        self.assertTrue(app.state_maintenance.mark_dialogue_stale(
            context, text="我们来聊一聊昨天提到的那部纪录片吧", source="dialogue",
        ))
        self.clock.advance(timedelta(seconds=DIALOGUE_REFRESH_DEBOUNCE_SECONDS))
        res = await app.state_maintenance.run(context, "原角色人格提示", "rules-only-round")
        self.assertEqual(res["state"], "succeeded", res)
        self.assertEqual(jev_called, [])
        self.assertEqual([env for env in self.called if self._is_gate_llm_call(env)], [])
        self.assertEqual(self._state_calls(), 2)


class LayaStateDeltaContractTests(unittest.IsolatedAsyncioTestCase):
    async def test_prompt_client_and_service_state_delta_contract(self):
        questions = state_delta_question()
        self.assertEqual(set(questions), {"state_delta_present"})
        self.assertEqual(set(questions["state_delta_present"]["criteria"]), set(STATE_DELTA_CHOICES))

        rendered = json.loads(render_state_delta_state({
            "scope_kind": "private",
            "dialogue": [{"speaker": "user", "at": "2026-09-21T10:00:00Z", "text": "讨论下算法复杂度"}],
            "previous_state": {"energy": 80, "sleep": "清醒"},
        }))
        self.assertEqual(rendered["decision_fields"], ["state_delta_present"])
        self.assertEqual(len(rendered["facts"]["dialogue"]), 1)

        client = LayaDecisionClient(mode="remote", endpoint="https://laya.example.test/v1/systemone")
        with patch.object(
            client,
            "_post",
            return_value=json.dumps({"answers": {"state_delta_present": {"type": "choice", "choice": "no"}}}),
        ):
            choice = await client.classify_state_delta({
                "scope_kind": "private",
                "dialogue": [{"speaker": "user", "at": "2026-09-21T10:00:00Z", "text": "讨论下算法复杂度"}],
            }, timeout_seconds=2.0)
        self.assertEqual(choice, "no")

        # Verify OpenAI-compatible JEV transport envelope as well.
        jev_client = LayaDecisionClient(mode="jev", endpoint="https://jev.example.test/v1")
        jev_body = json.dumps({
            "choices": [{
                "message": {
                    "content": json.dumps({
                        "answers": {"state_delta_present": {"type": "choice", "choice": "yes"}},
                    }),
                },
            }],
        })
        with patch.object(jev_client, "_post", return_value=jev_body):
            jev_choice = await jev_client.classify_state_delta({
                "scope_kind": "private",
                "dialogue": [{"speaker": "user", "at": "2026-09-21T10:00:00Z", "text": "刚忙完项目感觉精疲力竭"}],
            }, timeout_seconds=2.0)
        self.assertEqual(jev_choice, "yes")

        with patch.object(
            client,
            "_post",
            return_value=json.dumps({"answers": {"state_delta_present": {"type": "choice", "choice": "maybe"}}}),
        ):
            with self.assertRaises(LayaClientError) as invalid:
                await client.classify_state_delta({
                    "scope_kind": "private",
                    "dialogue": [{"speaker": "user", "at": "2026-09-21T10:00:00Z", "text": "测试"}],
                })
            self.assertEqual(invalid.exception.code, "laya_contract_invalid")

        with tempfile.TemporaryDirectory(prefix="companion-v2-laya-delta-") as tmp:
            root = Path(tmp)
            runtime = StorageRuntime.open(data_root=root, installation_id="inst-laya")
            try:
                store = LayaSettingsStore(root)
                service = LayaDecisionService(store, runtime=runtime, origin_key="origin-1",
                                              client_factory=LayaDecisionClient)
                # Disabled by default -> silent skip without error.
                skipped = await service.classify_state_delta({
                    "scope_kind": "private",
                    "dialogue": [{"speaker": "user", "text": "测试"}],
                })
                self.assertEqual(skipped, {"status": "skipped", "reason": "laya_disabled"})

                # Enable remote/jev mode and verify ledger recording with logical_source.
                current = store.read()
                store.update(current["revision"], {
                    "enabled": True,
                    "mode": "remote",
                    "endpoint": "https://laya.example.test/v1/systemone",
                })

                class StubClient:
                    def __init__(self, **_kwargs):
                        self.last_trace = {"request": {"model": "stub", "sent": True}, "response": {"format": "json"}}

                    async def classify_state_delta(self, facts, *, timeout_seconds=None):
                        return "no"

                service_on = LayaDecisionService(store, runtime=runtime, origin_key="origin-1",
                                                 client_factory=StubClient)
                service_on.set_trace(event_ref="req-gate-1", source="state_background_gate")
                ok = await service_on.classify_state_delta({
                    "scope_kind": "private",
                    "dialogue": [{"speaker": "user", "text": "闲聊一下架构"}],
                })
                self.assertEqual(ok["status"], "ok")
                self.assertEqual(ok["state_delta_present"], "no")
                recent = service_on.recent(limit=5)["events"]
                self.assertEqual(recent[0]["source"], "state_background_gate")
                self.assertEqual(recent[0]["scope_info"].get("kind"), "private")
            finally:
                runtime.close()


if __name__ == "__main__":
    unittest.main()
