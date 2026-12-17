"""Targeted regression tests for background research read-only sandbox, scope checks, and wakeup wiring."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, patch

from tests import test_astrbot_staging_host as _host_import  # noqa: F401 - Establish AstrBot SDK path & isolation.

from astrbot.core.message.components import Plain

from astrbot_host.core_reply_background_research import (
    BACKGROUND_RESEARCH_EVENT_TOPIC,
    _ReadOnlyEventProxy,
    _ReadOnlyHostContextProxy,
    _build_session_scope_validator,
    collect_readonly_research_tools,
)
from companion_v2.execution.background_research import (
    BackgroundResearchCompletion,
    BackgroundResearchConfig,
    BackgroundResearchCoordinator,
    ReadOnlyResearchTool,
    ResearchFinding,
    ResearchScopeEnvelope,
    ResearchTaskBrief,
    ResearchToolBlockedError,
    classify_readonly_tool,
)
from companion_v2.execution.models import TaskContext
from companion_v2.foundation.refs import AudienceRef, ScopeKind, ScopeRef, SubjectKind, SubjectRef
from companion_v2.identity_policy.models import AuthenticatedHostPrincipal, ResolvedIdentity, RoleBinding


NOW = datetime(2026, 12, 17, 10, 0, tzinfo=timezone.utc)


def _make_context(
    *,
    role_id: str = "role-alpha",
    scope_kind: ScopeKind = ScopeKind.PRIVATE,
    native_scope_id: str = "u-100",
    user_id: str = "u-100",
    policy_revision: int = 1,
) -> TaskContext:
    scope = ScopeRef(
        "inst-1",
        "aiocqhttp",
        scope_kind,
        native_scope_id,
        "bot-1",
        "bot-acc-1",
        f"conv-{native_scope_id}",
        f"sess-{native_scope_id}",
    )
    subject = SubjectRef("inst-1", SubjectKind.HUMAN, f"human-{user_id}")
    principal = AuthenticatedHostPrincipal("inst-1", "host-1", "aiocqhttp", user_id, "bot-1", "bot-acc-1")
    actor = ResolvedIdentity(principal, subject, f"bind-{user_id}", 1, policy_revision)
    role = SubjectRef("inst-1", SubjectKind.BOT, role_id)
    binding = RoleBinding(scope, role, revision=1)
    audience = AudienceRef(scope, (subject,))
    return TaskContext(actor, binding, audience)


def _make_event(*, text: str = "hello", extras: dict | None = None):
    store = dict(extras or {})
    msg_obj = NS(message=[Plain(text=text)], message_str=text, message_id="mid-1")
    return NS(
        unified_msg_origin="aiocqhttp:GroupMessage:g-1",
        session_id="g-1",
        message_str=text,
        message_obj=msg_obj,
        get_extra=lambda k, default=None: store.get(k, default),
        set_extra=lambda k, v: store.__setitem__(k, v),
        is_stopped=lambda: False,
        _extras=store,
    )


class BackgroundResearchHardeningTests(unittest.IsolatedAsyncioTestCase):
    async def test_private_memory_query_maps_query_to_query_intent(self):
        from companion_v2.memory.tools import ACTIONS

        received_args = []

        class _StrictMemoryOwner:
            def execute(self, ctx, batch_id, call_id, action, arguments, *, prepared=None):
                _ = (ctx, batch_id, call_id, prepared)
                _perm, required, optional = ACTIONS[action]
                if (
                    type(arguments) is not dict
                    or not set(required).issubset(arguments)
                    or set(arguments) - set(required) - set(optional)
                ):
                    raise ValueError("memory tool arguments do not match the registered profile")
                received_args.append(dict(arguments))
                return {"state": "succeeded", "payload": {"items": [{"text": "练琴记录"}]}}, None

        ctx = _make_context(scope_kind=ScopeKind.PRIVATE)
        session = NS(
            context=ctx,
            event=_make_event(),
            turn_id="turn-bg-mem",
            application=NS(tools=NS(memory=_StrictMemoryOwner())),
        )
        allowed, _blocked = collect_readonly_research_tools(session, tool_scope="memory_and_kb")
        mem_tool = next(t for t in allowed if t.name == "companion_v2_memory_query")
        self.assertIn("query_intent", mem_tool.parameters["properties"])
        # Both legacy {"query": ...} and canonical {"query_intent": ...} work cleanly without ValueError.
        out1 = await mem_tool.invoke({"query": "维也纳曲目", "limit": 3, "unexpected_key": "ignored"})
        out2 = await mem_tool.invoke({"query_intent": "昨晚聊天"})
        self.assertEqual(out1["state"], "succeeded")
        self.assertEqual(out2["state"], "succeeded")
        self.assertEqual(received_args, [{"query_intent": "维也纳曲目", "limit": 3}, {"query_intent": "昨晚聊天"}])

    async def test_readonly_sandbox_and_astr_kb_whitelist(self):
        # 1. Event proxy blocks reply, get_extra, set_extra, send_streaming, context
        raw_event = NS(
            unified_msg_origin="qq:GroupMessage:123",
            reply=AsyncMock(),
            get_extra=lambda k, d=None: {"_original_send": "secret"},
            set_extra=lambda k, v: None,
            context=NS(send_message=AsyncMock()),
        )
        ev_proxy = _ReadOnlyEventProxy(raw_event)
        self.assertEqual(ev_proxy.unified_msg_origin, "qq:GroupMessage:123")
        with self.assertRaises(ResearchToolBlockedError):
            await ev_proxy.reply("nope")
        with self.assertRaises(ResearchToolBlockedError):
            ev_proxy.get_extra("_companion_v2_core_reply_context")
        with self.assertRaises(ResearchToolBlockedError):
            ev_proxy.set_extra("x", 1)
        with self.assertRaises(ResearchToolBlockedError):
            _ = ev_proxy.context

        # 2. Host context proxy blocks send_message, platform_manager, conversation_manager, set_*
        raw_ctx = NS(
            kb_manager="readonly-kb",
            send_message=AsyncMock(),
            platform_manager="danger",
            conversation_manager="danger",
            emit_event="danger",
        )
        ctx_proxy = _ReadOnlyHostContextProxy(raw_ctx)
        self.assertEqual(ctx_proxy.kb_manager, "readonly-kb")
        for forbidden in ("send_message", "platform_manager", "conversation_manager", "emit_event"):
            with self.assertRaises(ResearchToolBlockedError):
                getattr(ctx_proxy, forbidden)
        with self.assertRaises(ResearchToolBlockedError):
            ctx_proxy.kb_manager = "tampered"

        # 3. astr_kb_* narrowed to read-only actions only
        for ok_name in ("astr_kb_search", "astr_kb_retrieve", "astr_kb_list", "astr_kb_get", "astr_kb_query"):
            allowed, cat, _ = classify_readonly_tool(ok_name)
            self.assertTrue(allowed, ok_name)
            self.assertEqual(cat, "kb")
        for bad_name in (
            "astr_kb_upload",
            "astr_kb_import",
            "astr_kb_ingest",
            "astr_kb_clear",
            "astr_kb_delete",
            "astr_kb_upsert",
            "astr_kb_create",
            "astr_kb_reindex",
        ):
            allowed, _, _ = classify_readonly_tool(bad_name)
            self.assertFalse(allowed, f"{bad_name} MUST be blocked")

    async def test_scope_validator_catches_role_switch_and_permission_revocation(self):
        ctx_old = _make_context(role_id="role-alpha", scope_kind=ScopeKind.PRIVATE)
        ctx_new = _make_context(role_id="role-beta", scope_kind=ScopeKind.PRIVATE)
        denied_flag = [False]
        bindings = {ctx_old.key: (ctx_old, "instr", None)}
        app = NS(
            closed=False,
            now=lambda: NOW,
            require_running=lambda: None,
            state_maintenance=NS(bindings=bindings),
            private_access_gate=NS(denied=lambda ctx, at=None: denied_flag[0]),
            tasks=NS(check_context_access=lambda ctx, **kw: NS(failure=None)),
        )
        session = NS(application=app, context=ctx_old)
        validator = _build_session_scope_validator(session)
        self.assertIsNotNone(validator)
        env = ResearchScopeEnvelope.from_task_context(ctx_old)
        self.assertTrue(validator(env))

        # Revoke private access -> validator blocks
        denied_flag[0] = True
        self.assertFalse(validator(env))
        denied_flag[0] = False
        self.assertTrue(validator(env))

        # Switch role on same private scope -> validator blocks
        bindings.clear()
        bindings[ctx_new.key] = (ctx_new, "other-instr", None)
        self.assertFalse(validator(env))

    def test_submit_without_running_loop_does_not_leak_role_slot(self):
        coord = BackgroundResearchCoordinator(
            config=BackgroundResearchConfig(enabled=True, max_concurrent_per_role=1)
        )
        scope = ResearchScopeEnvelope.from_task_context(_make_context())
        tool = ReadOnlyResearchTool(
            name="astr_kb_search",
            category="kb",
            description="kb",
            parameters={"type": "object", "properties": {"query": {"type": "string"}}},
            invoke=lambda args: "ok",
        )
        with self.assertRaises(RuntimeError):
            coord.submit(
                brief=ResearchTaskBrief(goal="无事件循环测试", queries=("a",), tool_scope="kb_only", max_steps=2),
                scope=scope,
                candidate_tools=(tool,),
            )
        self.assertEqual(coord.active_count(scope.role_id), 0)
        self.assertEqual(coord.active_count(), 0)

    async def test_cancel_stubborn_task_releases_slot_after_grace_timeout(self):
        coord = BackgroundResearchCoordinator(
            config=BackgroundResearchConfig(enabled=True, max_concurrent_per_role=1)
        )
        self.addAsyncCleanup(coord.close)
        scope = ResearchScopeEnvelope.from_task_context(_make_context())
        entered = asyncio.Event()
        release = asyncio.Event()

        async def _stubborn_tool(_args):
            entered.set()
            try:
                await release.wait()
            except asyncio.CancelledError:
                await asyncio.sleep(0.25)
                raise
            return "never"

        tool = ReadOnlyResearchTool(
            name="astr_kb_search",
            category="kb",
            description="kb",
            parameters={"type": "object", "properties": {"query": {"type": "string"}}},
            invoke=_stubborn_tool,
        )
        sub = coord.submit(
            brief=ResearchTaskBrief(goal="僵死任务释放测试", queries=("x",), tool_scope="kb_only", max_steps=2),
            scope=scope,
            candidate_tools=(tool,),
        )
        self.assertTrue(sub.accepted)
        await asyncio.wait_for(entered.wait(), timeout=2.0)
        cancelled = await coord.cancel(sub.task_id, grace_seconds=0.05)
        self.assertTrue(cancelled)
        self.assertEqual(coord.active_count(scope.role_id), 0, "Slot must be freed even when task exceeds grace")
        comp = coord.get_completion(sub.task_id)
        self.assertIsNotNone(comp)
        self.assertTrue(comp.cancelled)
        release.set()
        await asyncio.sleep(0.3)

    async def test_exact_runner_respects_config_override_and_closes_old_runner(self):
        old_runner = NS(close=AsyncMock())
        coord = BackgroundResearchCoordinator(
            config=BackgroundResearchConfig(enabled=True, max_concurrent_per_role=1, timeout_seconds=30.0),
            supervisor_source=NS(
                runtime=object(),
                generation=1,
                limits=NS(background_slots=8),
                attach=lambda **kw: None,
                now=lambda: NOW,
            ),
        )
        coord._exact_runner = old_runner
        coord._child_supervisor = NS(
            generation=1,
            registrations={
                "research.background": NS(
                    definition=NS(timeout_seconds=180.0, per_scope_concurrency=1)
                )
            },
        )
        created_defs = []

        class _FakeSupervisor:
            def __init__(self, runtime, regs, **kw):
                self.generation = 1
                self.registrations = {r.definition.kind: r for r in regs}
                created_defs.append(regs[0].definition)

            def bind_worker_lifecycle(self, lc):
                pass

            def attach(self, expected_generation=None):
                from companion_v2.foundation.outcome import Outcome
                return Outcome.success(True)

        new_runner = NS(close=AsyncMock())
        with (
            patch("companion_v2.execution.background_research.TaskSupervisor", _FakeSupervisor),
            patch("companion_v2.execution.background_research.ExactTaskRunner", return_value=new_runner),
        ):
            resolved = await coord._ensure_exact_runner(
                required_timeout_seconds=240.0,
                max_concurrent_per_role=3,
            )
        self.assertIs(resolved, new_runner)
        old_runner.close.assert_awaited_once()
        self.assertEqual(created_defs[0].per_scope_concurrency, 3)
        self.assertGreaterEqual(created_defs[0].timeout_seconds, 240.0)

    async def test_multi_session_binds_and_handles_background_research_wakeup(self):
        from astrbot_host.core_reply_background_research import background_research_manager_for
        from astrbot_host.multi_session import MultiHostSession

        cep_subs = {}
        fake_bus = NS(
            subscribe_event=lambda topic, fn, **kw: (cep_subs.__setitem__(topic, fn), f"tok-{topic}")[1],
            unsubscribe_event=lambda tok: None,
        )
        notified = []
        dispatched = []
        app = NS(
            closed=False,
            notify=lambda: notified.append(True),
            config={},
            on_background_research_wakeup=lambda comp: (dispatched.append(comp.task_id), True)[1],
        )
        session = object.__new__(MultiHostSession)
        session.application = app
        session._extension_bus_tokens = []
        session._bg_research_wakeup_token = None
        session.reply_steering = None

        with patch("astrbot_host.extension_bus.extension_bus_for", return_value=fake_bus):
            session._bind_background_research_wakeup_subscriber(NS())

        self.assertIsNotNone(session._bg_research_wakeup_token)
        self.assertIn(BACKGROUND_RESEARCH_EVENT_TOPIC, cep_subs)

        mgr = background_research_manager_for(app, create=False)
        self.assertIsNotNone(mgr)
        scope = ResearchScopeEnvelope.from_task_context(_make_context())
        comp = BackgroundResearchCompletion(
            task_id="res_wake_1",
            parent_tool_use_id="call-1",
            scope=scope,
            goal="查资料",
            finding=ResearchFinding(status="found", facts=("查到了",)),
            elapsed_seconds=1.2,
            steps_used=2,
            wakeup_envelope='<background_research_completed task_id="res_wake_1">ok</background_research_completed>',
            cancelled=False,
        )
        await mgr.wakeup_bus.publish(comp)
        self.assertEqual(dispatched, ["res_wake_1"])
        self.assertTrue(notified)
        # Drained cleanly after confirmed dispatch so Zone C will not duplicate it.
        self.assertEqual(mgr.peek_wakeups(scope), ())


if __name__ == "__main__":
    unittest.main()
