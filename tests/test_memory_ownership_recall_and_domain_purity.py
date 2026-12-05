"""Regression tests for memory ownership propagation, recall SQL & host_tool_hint, and domain purity."""

from __future__ import annotations

import ast
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock

from tests import astrbot_data_root  # noqa: F401 - isolate SDK before host imports
from astrbot.core.provider.entities import DecisionChoiceQuestion

from astrbot_host.core_reply_context import _memory_materials
from astrbot_host.core_reply_perception import _asks_recalled_messages
from astrbot_host.decision_provider_adapter import wrap_host_decision_provider
from astrbot_host.relay_pending_events import resolve_relay_permission_intent
from astrbot_host.turn_intent_router import _detect_pending_host_signals
from companion_v2.conversation.tool_loop import LocalRoleTools
from companion_v2.decision.turn_intent_bundle import (
    compose_turn_intent_questions,
    parse_turn_intent_bundle,
)
from companion_v2.execution.models import TaskError, encode
from companion_v2.foundation.refs import ScopeKind
from companion_v2.memory.context import DELEGATED_STATE, MemoryContext
from companion_v2.memory.scheduling import MemorySchedule
from companion_v2.proactive.cadence import _ask_astrbot_decision_provider
from companion_v2.qzone.hybrid_gate import resolve_routed_light_provider
from companion_v2.storage.native_conversation_schema import ensure_native_conversation_schema
from companion_v2.storage.runtime import StorageRuntime
from tests.test_management_access import NOW


class _StubSettings:
    def __init__(self, values: dict):
        self.values = dict(values)

    def read(self, _context):
        return dict(self.values), "tok-1"


class MemoryOwnershipPropagationTests(unittest.IsolatedAsyncioTestCase):
    def _context(self, kind=ScopeKind.PRIVATE):
        return NS(
            key="ctx-mem-owner-1",
            scope=NS(kind=kind, installation_id="inst-1", platform="onebot", native_scope_id="u1"),
            actor=NS(principal=NS(native_account_id="u1"), subject=NS(subject_id="u1")),
            role_binding=NS(role="role-1"),
        )

    def test_ownership_mode_self_and_external_passthrough_across_all_sites(self):
        ctx = self._context()

        # 1. External provider is active (memory.delegated() == True), but ownership_mode == "self"
        settings_self = _StubSettings({"memory.ownership_mode": "self"})
        fake_mem = NS(
            delegated=lambda: True,
            settings=settings_self,
            owner=None,
            writer=NS(access=NS(check=lambda *_a, **_kw: None, policy_for=lambda *_a: NS(automatic_context=False, context_items=0))),
        )
        mem_ctx = MemoryContext(fake_mem)
        self.assertFalse(mem_ctx.delegated(ctx))
        # _self_contributions is called (not skipped) when ownership_mode == "self"
        sentinel = ("self-material",)
        mem_ctx._self_contributions = lambda _snap, _ctx: sentinel
        snap = {"version": 1, "context_key": ctx.key, "state": DELEGATED_STATE, "references": []}
        self.assertEqual(mem_ctx.contributions(snap, ctx), sentinel)

        # Tool loop respects context-aware ownership_mode="self"
        tool_loop = object.__new__(LocalRoleTools)
        tool_loop.memory = NS(actions=frozenset({"memory.query"}))
        tool_loop.messages = NS(memory_context=mem_ctx)
        self.assertFalse(tool_loop._memory_is_external(ctx))

        # 2. No external provider (memory.delegated() == False), but ownership_mode == "external_passthrough"
        settings_ext = _StubSettings({"memory.ownership_mode": "external_passthrough"})
        fake_mem_ext = NS(
            delegated=lambda: False,
            settings=settings_ext,
            owner=None,
            writer=NS(access=NS(check=lambda *_a, **_kw: (_ for _ in ()).throw(AssertionError("must not read")))),
        )
        mem_ctx_ext = MemoryContext(fake_mem_ext)
        self.assertTrue(mem_ctx_ext.delegated(ctx))
        # Both DELEGATED_STATE and ready snapshots yield empty contributions under external_passthrough
        self.assertEqual(mem_ctx_ext.contributions({"version": 1, "context_key": ctx.key, "state": "ready"}, ctx), ())
        # _memory_materials short-circuits without touching writer.access.check
        self.assertEqual(_memory_materials(mem_ctx_ext, ctx, NS(text="hi", event_id="e1"), NOW, "Asia/Shanghai"), ())
        # enrich_semantic short-circuits before querying when ownership_mode == "external_passthrough"
        query_called = []
        fake_mem_ext.query = NS(
            _session=lambda *_a: None,
            query=lambda *_a, **_kw: query_called.append(True),
        )
        fake_mem_ext.writer = NS(
            access=NS(
                check=lambda *_a: None,
                policy_for=lambda *_a: NS(automatic_context=True, context_items=4),
            )
        )
        fake_mem_ext.runtime = NS(
            read_one=lambda *_a: {
                "origin_key": ctx.key,
                "state": "sealed",
                "revision": 1,
                "contributions_json": json.dumps({
                    "memory_context": {
                        "state": "ready",
                        "context_key": ctx.key,
                        "session_id": "memory:b1",
                    }
                }),
            }
        )
        self.assertFalse(mem_ctx_ext.enrich_semantic(ctx, "b1", "hello", (0.1, 0.2), "emb-1"))
        self.assertEqual(query_called, [])

        # Tool loop hides memory.* tools under external_passthrough
        tool_loop_ext = object.__new__(LocalRoleTools)
        tool_loop_ext.memory = NS(actions=frozenset({"memory.query"}))
        tool_loop_ext.messages = NS(memory_context=mem_ctx_ext)
        self.assertTrue(tool_loop_ext._memory_is_external(ctx))

    def test_delegate_group_memory_and_pause_background_reflection_flags(self):
        group_ctx = self._context(ScopeKind.GROUP)
        base_mem = NS(
            delegated=lambda: True,
            settings=_StubSettings({
                "memory.ownership_mode": "auto",
                "memory.delegate_group_memory": False,
                "memory.pause_background_reflection_when_delegated": False,
            }),
        )
        mem_ctx = MemoryContext(base_mem)
        self.assertFalse(mem_ctx.group_delegated(group_ctx))
        self.assertFalse(mem_ctx.pause_background_reflection(group_ctx))

        # Enable both flags while delegated -> both activate!
        base_mem.settings.values["memory.delegate_group_memory"] = True
        base_mem.settings.values["memory.pause_background_reflection_when_delegated"] = True
        self.assertTrue(mem_ctx.group_delegated(group_ctx))
        self.assertTrue(mem_ctx.pause_background_reflection(group_ctx))

        tool_loop = object.__new__(LocalRoleTools)
        tool_loop.memory = NS(actions=frozenset())
        tool_loop.messages = NS(memory_context=mem_ctx)
        self.assertTrue(tool_loop._group_memory_is_external(group_ctx))

        # Switching ownership_mode to "self" disables both delegation effects!
        base_mem.settings.values["memory.ownership_mode"] = "self"
        self.assertFalse(mem_ctx.group_delegated(group_ctx))
        self.assertFalse(mem_ctx.pause_background_reflection(group_ctx))
        self.assertFalse(tool_loop._group_memory_is_external(group_ctx))

    async def test_memory_schedule_pauses_when_delegated_and_configured(self):
        ctx = self._context()
        fake_mem = NS(
            delegated=lambda: True,
            settings=_StubSettings({
                "memory.enabled": True,
                "memory.reflection_enabled": True,
                "memory.reflection_response_format": "text",
                "memory.reflection_timezone": "Asia/Shanghai",
                "memory.reflection_time": "23:50",
                "memory.ownership_mode": "auto",
                "memory.pause_background_reflection_when_delegated": True,
            }),
            writer=NS(access=NS(check=lambda *_a, **_kw: None)),
        )
        fake_mem.context = MemoryContext(fake_mem)
        schedule = object.__new__(MemorySchedule)
        schedule.reflection = NS(memory=fake_mem)
        schedule.runtime = None

        self.assertTrue(schedule._paused_for_delegation(ctx))
        # Direct _run skips cleanly without calling prepare()
        fake_prepare = AsyncMock(side_effect=AssertionError("must not prepare while paused"))
        schedule.reflection.prepare = fake_prepare
        with unittest.mock.patch(
            "companion_v2.memory.scheduling.TaskContext.restore",
            return_value=ctx,
        ):
            res = await schedule._run({"context_json": "{}", "settings_json": "{}"}, NOW)
        self.assertEqual(res, {"state": "skipped", "code": "memory_reflection_paused_when_delegated"})


class RecallSignalSqlAndHostToolHintTests(unittest.TestCase):
    def test_detect_pending_host_signals_queries_batch_and_native_revoked_recalls(self):
        with tempfile.TemporaryDirectory() as tmp:
            runtime = StorageRuntime.open(data_root=Path(tmp), installation_id="inst-recall-sql")
            try:
                ensure_native_conversation_schema(runtime)
                app = NS(runtime=runtime)
                ctx_batch = NS(key="origin::batch-window", scope=NS(kind=ScopeKind.GROUP))
                ctx_native = NS(key="origin::native-window", scope=NS(kind=ScopeKind.GROUP))
                ctx_clean = NS(key="origin::clean-window", scope=NS(kind=ScopeKind.GROUP))

                # 1. Clean window -> no recall_query
                self.assertEqual(_detect_pending_host_signals(app, ctx_clean), ())

                # 2. V2 batch recalled input (conversation_inputs JOIN conversation_batches on origin_key)
                with runtime.transaction() as conn:
                    conn.execute(
                        """INSERT INTO conversation_batches
                           (batch_id, origin_key, context_json, role_instruction, state, revision,
                            created_at, contributions_json, part_count)
                           VALUES (?, ?, '{}', '', 'sealed', 1, ?, '{}', 0)""",
                        ("batch-1", ctx_batch.key, NOW.isoformat()),
                    )
                    conn.execute(
                        """INSERT INTO conversation_inputs
                           (event_key, batch_id, position, event_json, event_hash, withdrawn)
                           VALUES (?, ?, 1, '{}', 'h1', 1)""",
                        ("ev-1", "batch-1"),
                    )
                self.assertIn("recall_query", _detect_pending_host_signals(app, ctx_batch))

                # 3. Native observation recalled input (conversation_native_observations JOIN sources state='revoked')
                src_json = json.dumps({
                    "source_id": "src-rev-1",
                    "version": {"lineage_id": "lin-1", "revision": 1},
                })
                with runtime.transaction() as conn:
                    conn.execute(
                        """INSERT INTO sources
                           (source_id, lineage_id, source_revision, owner, installation_id, platform,
                            scope_kind, native_scope_id, issued_at, recipients_json, content_hash,
                            payload_json, state, governance_revision, created_at, updated_at)
                           VALUES (?, ?, 1, 'conversation.host_input', 'inst-recall-sql', 'onebot',
                                   'group', 'g1', ?, '[]', 'ch1', '{}', 'revoked', 1, ?, ?)""",
                        ("src-rev-1", "lin-1", NOW.isoformat(), NOW.isoformat(), NOW.isoformat()),
                    )
                    conn.execute(
                        """INSERT INTO conversation_native_observations
                           (observation_id, context_key, memory_owner, conversation_owner, turn_id,
                            event_id, kind, delivery_state, context_json, source_json, content_hash, observed_at)
                           VALUES (?, ?, 'mo1', 'co1', 't1', 'e-rev-1', 'input', 'input_observed',
                                   '{}', ?, 'ch1', ?)""",
                        ("obs-1", ctx_native.key, src_json, NOW.isoformat()),
                    )
                self.assertIn("recall_query", _detect_pending_host_signals(app, ctx_native))
                self.assertEqual(_detect_pending_host_signals(app, ctx_clean), ())
            finally:
                runtime.close()

    def test_host_tool_hint_only_authoritative_for_queried_signal(self):
        # Case A: Laya was ONLY asked relay_confirm/relay_reject (NOT recall_query), answered "none"
        relay_questions = compose_turn_intent_questions(
            scope_kind="private",
            pending_host_signals=("relay_confirm", "relay_reject"),
        )
        relay_bundle = parse_turn_intent_bundle(
            {
                "turn_posture": "direct",
                "media_request": "none",
                "turn_tone": "neutral",
                "memory_recall_need": "none",
                "host_tool_hint": "none",
            },
            asked_questions=relay_questions,
            scope_kind="private",
        )
        self.assertTrue(relay_bundle.has_head("host_tool_hint"))
        self.assertFalse(relay_bundle.evaluated_host_tool("recall_query"))
        self.assertTrue(relay_bundle.evaluated_host_tool("relay_confirm"))
        # Must NOT suppress recall query fallback!
        self.assertTrue(_asks_recalled_messages("刚才谁撤回了什么消息？", turn_intent_bundle=relay_bundle))
        # Must still authoritatively judge relay_confirm/relay_reject!
        self.assertEqual(resolve_relay_permission_intent("可以啊", turn_intent_bundle=relay_bundle), (False, False))

        # Case B: Laya WAS asked recall_query (NOT relay), answered "none"
        recall_questions = compose_turn_intent_questions(
            scope_kind="private",
            pending_host_signals=("recall_query",),
        )
        recall_bundle = parse_turn_intent_bundle(
            {
                "turn_posture": "direct",
                "media_request": "none",
                "turn_tone": "neutral",
                "memory_recall_need": "none",
                "host_tool_hint": "none",
            },
            asked_questions=recall_questions,
            scope_kind="private",
        )
        self.assertTrue(recall_bundle.evaluated_host_tool("recall_query"))
        self.assertFalse(recall_bundle.evaluated_host_tool("relay_confirm"))
        # Authoritatively suppresses false-positive recall mention!
        self.assertFalse(_asks_recalled_messages("刚才谁把代码撤回了", turn_intent_bundle=recall_bundle))
        # Must NOT suppress pending relay fallback!
        self.assertEqual(resolve_relay_permission_intent("可以", turn_intent_bundle=recall_bundle), (True, False))


class DomainPurityAndHostAdapterTests(unittest.IsolatedAsyncioTestCase):
    def test_zero_host_imports_in_companion_v2_touched_modules(self):
        root = Path(__file__).resolve().parents[1]
        domain_files = (
            "companion_v2/proactive/cadence.py",
            "companion_v2/qzone/hybrid_gate.py",
            "companion_v2/memory/context.py",
            "companion_v2/memory/scheduling.py",
            "companion_v2/conversation/tool_loop.py",
            "companion_v2/decision/turn_intent_bundle.py",
        )
        violations = []
        for rel in domain_files:
            tree = ast.parse((root / rel).read_text(encoding="utf-8"), filename=rel)
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        top = alias.name.split(".")[0]
                        if top in {"astrbot", "astrbot_host"}:
                            violations.append((rel, node.lineno, alias.name))
                elif isinstance(node, ast.ImportFrom):
                    top = (node.module or "").split(".")[0]
                    if top in {"astrbot", "astrbot_host"}:
                        violations.append((rel, node.lineno, node.module))
        self.assertEqual(violations, [], f"Forbidden host imports in domain modules: {violations}")

    async def test_host_decision_provider_adapter_delivers_real_astrbot_choice_question(self):
        seen_questions = {}

        class _FakeRealAstrBotProvider:
            model = "decision-1"

            async def ask(self, questions, *, state):
                seen_questions.update(questions)
                self.last_state = state
                return {"proactive_posture": NS(choice="casual_share")}

        raw = _FakeRealAstrBotProvider()
        adapted = wrap_host_decision_provider(raw)
        choice = await _ask_astrbot_decision_provider(
            adapted,
            "proactive_posture",
            {
                "instructions": "Select posture",
                "criteria": {"casual_share": "Share casually", "warm_check": "Warm check"},
            },
            {"task": "proactive_posture"},
            allowed_choices=("casual_share", "warm_check"),
        )
        self.assertEqual(choice, "casual_share")
        self.assertIsInstance(seen_questions["proactive_posture"], DecisionChoiceQuestion)

    def test_resolve_routed_light_provider_works_purely_and_with_injected_resolver(self):
        provider_a = NS(text_chat=lambda **_kw: None)
        provider_b = NS(text_chat=lambda **_kw: None)
        providers = {"prov-a": provider_a, "prov-b": provider_b}
        controller = NS(context=NS(get_provider_by_id=providers.get))
        session = NS(settings=NS(common=NS(provider_id="prov-a")))

        # Pure default fallback (zero astrbot_host import!)
        resolved_default = resolve_routed_light_provider(controller, session, None, None)
        self.assertIs(resolved_default, provider_a)

        # Custom injected resolver (as passed by astrbot_host/qzone_api & qzone_life_publish)
        resolved_injected = resolve_routed_light_provider(
            controller,
            session,
            None,
            None,
            session_provider_id_resolver=lambda _src: "prov-b",
        )
        self.assertIs(resolved_injected, provider_b)


if __name__ == "__main__":
    unittest.main()
