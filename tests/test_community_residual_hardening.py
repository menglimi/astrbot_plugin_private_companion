"""Regression tests for residual edge-case hardening on top of v7.5.4."""

from __future__ import annotations

from datetime import datetime, timezone
import sys
import tempfile
import types
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from zoneinfo import ZoneInfo

from companion_v2.conversation.native_turns import (
    NativeConversationTurns,
    begin_inflight_turn,
    foreground_busy,
    has_inflight_turn,
)
from companion_v2.execution.models import TaskContext, TaskError, stamp
from companion_v2.foundation.refs import AudienceRef, ScopeKind, ScopeRef, SubjectKind, SubjectRef
from companion_v2.identity_policy.models import AuthenticatedHostPrincipal, ResolvedIdentity, RoleBinding
from companion_v2.memory.reflection_output import OutputProblem, normalize_proposal, validate_output
from companion_v2.memory.reflection_recovery import repair_material
from companion_v2.proactive.service import ProactiveContacts
from companion_v2.role_work.state.maintenance import _schedule_at
from companion_v2.storage.runtime import StorageRuntime


def _make_context(user_id: str = "u-1") -> TaskContext:
    scope = ScopeRef(
        "inst-1",
        "qq",
        ScopeKind.PRIVATE,
        user_id,
        bot_id="bot-1",
        account_id="acc-1",
        conversation_id=f"conv-{user_id}",
        session_id=f"sess-{user_id}",
    )
    principal = AuthenticatedHostPrincipal("inst-1", "host-1", "qq", user_id, bot_id="bot-1", account_id="acc-1")
    subject = SubjectRef("inst-1", SubjectKind.HUMAN, f"sub-{user_id}")
    actor = ResolvedIdentity(principal, subject, binding_id=f"bind-{user_id}", binding_revision=1, policy_revision=1)
    role = SubjectRef("inst-1", SubjectKind.BOT, "role-1")
    binding = RoleBinding(scope, role, revision=1)
    return TaskContext(actor, binding, AudienceRef(scope, (subject,)))


class ConfigurationApiHardeningTests(unittest.IsolatedAsyncioTestCase):
    async def test_oversized_payload_returns_distinct_code_and_invalid_json_logs_warning(self):
        from astrbot_host.configuration_api import ConfigurationWebAPI

        class _FakeQuery:
            def keys(self):
                return ()

            def getlist(self, key):
                return []

            def get(self, key, default=None):
                return default

        controller = SimpleNamespace(_terminated=False)
        api = ConfigurationWebAPI(controller, allowed_sections={"system.prompts"})

        oversized = SimpleNamespace(
            username="admin",
            query=_FakeQuery(),
            body=self._async_bytes(b"{" + b"x" * 33000 + b"}"),
        )
        with patch("astrbot_host.configuration_api.request", oversized):
            res = await api._run("configure")
        self.assertEqual(res["status"], "error")
        self.assertEqual(res["data"]["code"], "configuration_payload_too_large")

        malformed = SimpleNamespace(
            username="admin",
            query=_FakeQuery(),
            body=self._async_bytes(b"\xff\xfe"),
        )
        with patch("astrbot_host.configuration_api.request", malformed), \
                self.assertLogs("astrbot_host.configuration_api", level="WARNING") as logs:
            res_bad = await api._run("configure")
        self.assertEqual(res_bad["status"], "error")
        self.assertEqual(res_bad["data"]["code"], "configuration_request_invalid")
        self.assertTrue(any("配置接口请求无效" in line and "action=configure" in line for line in logs.output))

    @staticmethod
    def _async_bytes(payload: bytes):
        async def _reader():
            return payload

        return _reader


class CoreToolDispatchFallbackExceptionTests(unittest.IsolatedAsyncioTestCase):
    async def test_direct_exception_from_fallback_iterator_triggers_on_failure(self):
        from astrbot_host.core_reply import CORE_REPLY_CONTEXT_EXTRA
        from astrbot_host.core_reply_tool_dispatch import (
            observe_core_tool_dispatch_begin,
            restore_core_tool_dispatch,
        )

        umo = "default:PrivateMessage:hardening-1"
        extras = {CORE_REPLY_CONTEXT_EXTRA: {"prepared": {}}}
        event = SimpleNamespace(
            unified_msg_origin=umo,
            get_extra=lambda key, default=None: extras.get(key, default),
            set_extra=lambda key, value: extras.__setitem__(key, value),
        )
        run_context = SimpleNamespace(context=SimpleNamespace(event=event, _runtime=None), messages=[])

        class _ExplodingRunner:
            def __init__(self):
                self.run_context = run_context

            async def _handle_function_tools(self, *args, **kwargs):
                if False:
                    yield None

            async def step(self, *args, **kwargs):
                if False:
                    yield None

            async def _iter_llm_responses_with_fallback(self, *args, **kwargs):
                raise RuntimeError("persistence failure")
                yield None  # pragma: no cover

            def done(self):
                return False

        runner = _ExplodingRunner()
        run_context.context._output_turn = SimpleNamespace(session=SimpleNamespace(_runner=runner))
        failures = []

        follow_up_mod = types.ModuleType("astrbot.core.pipeline.process_stage.follow_up")
        with patch.dict(sys.modules, {"astrbot.core.pipeline.process_stage.follow_up": follow_up_mod}), \
                patch("astrbot_host.core_reply.watch_core_reply_connection"):
            state = observe_core_tool_dispatch_begin(event, run_context, on_failure=lambda: failures.append("failed"))
            self.assertIsNotNone(state)
            with self.assertRaisesRegex(RuntimeError, "persistence failure"):
                async for _ in runner._iter_llm_responses_with_fallback():
                    pass
        self.assertEqual(failures, ["failed"])
        restore_core_tool_dispatch(event, run_context)


class NativeTurnSentAndBusyStreakTests(unittest.TestCase):
    def test_sent_closes_prepared_turn_and_inflight_lock_without_closing_running_turn(self):
        with tempfile.TemporaryDirectory() as tmp:
            runtime = StorageRuntime.open(data_root=tmp, installation_id="inst-1")
            try:
                turns = NativeConversationTurns(runtime)
                ctx = _make_context("u-sent")
                t0 = datetime(2026, 12, 6, 10, 0, 0, tzinfo=timezone.utc)
                t1 = datetime(2026, 12, 6, 10, 0, 5, tzinfo=timezone.utc)

                # Case 1: prepared -> sent() transitions to completed, updates phase_at, and ends inflight lock
                turns.mark({"context": ctx, "turn_id": "turn-prep", "instruction": "role"}, "prepared", at=t0)
                begin_inflight_turn(runtime, ctx.key, "turn-prep")
                self.assertTrue(has_inflight_turn(runtime, ctx.key))
                self.assertTrue(foreground_busy(runtime, ctx, at=t1))

                turns.sent("turn-prep", t1, observation_id="obs-1")
                row = turns.latest(ctx.key)
                self.assertEqual(row["generation_state"], "completed")
                self.assertEqual(row["phase_at"], stamp(t1))
                self.assertFalse(has_inflight_turn(runtime, ctx.key))
                self.assertFalse(foreground_busy(runtime, ctx, at=t1))

                # Case 2: running -> sent() keeps generation_state='running' & inflight lock for streaming multi-part
                turns.mark({"context": ctx, "turn_id": "turn-run", "instruction": "role"}, "running", at=t0)
                begin_inflight_turn(runtime, ctx.key, "turn-run")
                turns.sent("turn-run", t1, observation_id="obs-2")
                row_run = turns.latest(ctx.key)
                self.assertEqual(row_run["generation_state"], "running")
                self.assertTrue(has_inflight_turn(runtime, ctx.key))
                self.assertTrue(foreground_busy(runtime, ctx, at=t1))
            finally:
                runtime.close()

    def test_proactive_foreground_busy_escalates_warning_after_three_consecutive_hits(self):
        with tempfile.TemporaryDirectory() as tmp:
            runtime = StorageRuntime.open(data_root=tmp, installation_id="inst-1")
            try:
                turns = NativeConversationTurns(runtime)
                ctx = _make_context("u-streak")
                t0 = datetime(2026, 12, 6, 10, 0, 0, tzinfo=timezone.utc)
                t1 = datetime(2026, 12, 6, 10, 2, 0, tzinfo=timezone.utc)
                turns.mark({"context": ctx, "turn_id": "turn-stuck", "instruction": "role"}, "running", at=t0)

                contacts = object.__new__(ProactiveContacts)
                contacts.runtime = runtime

                with self.assertNoLogs("companion_v2.proactive.service", level="WARNING"):
                    contacts._note_foreground_busy(ctx, at=t1)
                    contacts._note_foreground_busy(ctx, at=t1)

                with self.assertLogs("companion_v2.proactive.service", level="WARNING") as logs:
                    contacts._note_foreground_busy(ctx, at=t1)
                self.assertTrue(any(
                    "foreground_busy" in line and "streak=3" in line and "turn_id=turn-stuck" in line
                    for line in logs.output
                ))

                contacts._clear_foreground_busy_streak(ctx)
                with self.assertNoLogs("companion_v2.proactive.service", level="WARNING"):
                    contacts._note_foreground_busy(ctx, at=t1)
            finally:
                runtime.close()


class ReflectionAndScheduleHardeningTests(unittest.TestCase):
    def test_normalize_validity_accepts_trimmed_date_and_lowercase_z(self):
        raw = {
            "operation": "add",
            "predicate": "计划",
            "object": "复习",
            "representation": "用户本周要复习。",
            "evidence_handles": ["s1"],
            "details": [
                {"field": "valid_from", "value": " 2026-12-06 "},
                {"field": "valid_to", "value": " 2026-12-06T23:59:59z "},
            ],
        }
        data = normalize_proposal(raw, {}, zone=ZoneInfo("Asia/Shanghai"))
        self.assertEqual(data["valid_from"], "2026-12-05T16:00:00.000000+00:00")
        self.assertEqual(data["valid_to"], "2026-12-06T23:59:59.000000+00:00")

        with self.assertRaises(OutputProblem) as raised:
            normalize_proposal(
                {**raw, "details": [{"field": "valid_to", "value": "2026-02-31"}]},
                {},
                zone=ZoneInfo("Asia/Shanghai"),
            )
        self.assertEqual(raised.exception.path, "details.valid_to")

    def test_validate_output_preserves_detail_on_task_error_and_value_error(self):
        now = datetime(2026, 12, 6, 10, 0, 0, tzinfo=timezone.utc)
        ctx = _make_context("u-reflect")
        reflection = SimpleNamespace(
            tasks=SimpleNamespace(now=lambda: now),
            memory=SimpleNamespace(
                settings=None,
                writer=SimpleNamespace(prepare_proposal=lambda p: p),
            ),
        )
        manifest = {"fact_handles": {}, "pending": []}
        output = {
            "summary": "",
            "proposals": [
                {
                    "item_id": "item-1",
                    "operation": "add",
                    "predicate": "偏好",
                    "object": "绿茶",
                    "representation": "喜欢绿茶。",
                    "evidence_handles": ["s1"],
                },
                {
                    "item_id": "item-2",
                    "operation": "add",
                    "predicate": "习惯",
                    "object": "早起",
                    "representation": "每天早起。",
                    "evidence_handles": ["s1"],
                },
            ],
            "anniversaries": [],
            "pending_decisions": [],
        }

        effects = [
            TaskError("memory_schema_mismatch", "predicate exceeds max length"),
            ValueError("confidence must be finite"),
        ]
        with patch("companion_v2.memory.reflection_output.decode_proposal", side_effect=effects):
            validated = validate_output(reflection, ctx, manifest, output)
        rejected = validated["rejected"]

        self.assertEqual(len(rejected), 2)
        self.assertEqual(rejected[0]["problem"]["code"], "memory_schema_mismatch")
        self.assertIn("predicate exceeds max length", rejected[0]["problem"]["detail"])
        self.assertEqual(rejected[1]["problem"]["code"], "invalid_proposal")
        self.assertIn("confidence must be finite", rejected[1]["problem"]["detail"])

        with patch("companion_v2.memory.reflection_output.decode_proposal", side_effect=ValueError()):
            fallback = validate_output(reflection, ctx, manifest, output)
        self.assertIn("evidence_handles", fallback["rejected"][0]["problem"]["detail"])
        manifest["repair_item_ids"] = ["item-0001"]
        output["proposals"] = [{"operation": "add"}, {"item_id": "item-2"}]
        missing = validate_output(reflection, ctx, manifest, output)
        self.assertEqual([(item["item_id"], item["problem"]["code"]) for item in missing["rejected"]],
                         [("item-0001", "missing_repair_item")])
        self.assertEqual(missing["proposals"], [])

        material = repair_material({"result_json": '{"rejected": [{"item_id": "item-1"}], "issues": []}'})
        self.assertIn("problem.code", material["instruction"])
        self.assertIn("problem.detail", material["instruction"])

    def test_schedule_at_handles_trailing_z_timestamps_without_changing_schema(self):
        at = datetime(2026, 12, 4, 2, 24, tzinfo=timezone.utc)
        calendar = {
            "items": [
                {
                    "title": "当前课程",
                    "kind": "role_plan",
                    "state": "accepted",
                    "start": "2026-12-04T02:00:00Z",
                    "end": "2026-12-04T03:40:00z",
                },
                {
                    "title": "待定约会",
                    "kind": "commitment",
                    "state": "proposed",
                    "start": "2026-12-04T02:30:00Z",
                    "end": "2026-12-04T03:00:00Z",
                },
                {
                    "title": "午饭",
                    "kind": "role_plan",
                    "state": "accepted",
                    "start": "2026-12-04T03:40:00Z",
                    "end": "2026-12-04T06:00:00Z",
                },
            ]
        }
        projection = _schedule_at(calendar, at, "Asia/Shanghai")
        self.assertEqual(set(projection.keys()), {"now_local", "partial", "current", "next"})
        self.assertEqual([item["title"] for item in projection["current"]], ["当前课程"])
        self.assertEqual([item["title"] for item in projection["next"]], ["午饭"])


if __name__ == "__main__":
    unittest.main()
