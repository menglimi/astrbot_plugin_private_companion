"""后台流式策略默认继承与提示词静态键序优先回归测试。"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from types import SimpleNamespace
import unittest

from astrbot_host.model_settings import (
    background_streaming_policy_resolver,
    normalize_background_streaming_policy,
)
from astrbot_host.settings import HostSettings
from companion_v2.execution.models import Lane, TaskResult, TaskSpec, encode, encode_prompt_ordered
from companion_v2.execution.runner import TaskRun
from companion_v2.expression.style_service import ExpressionStyleService
from companion_v2.model_gateway.models import (
    BACKGROUND_STREAMING_POLICIES,
    DEFAULT_BACKGROUND_STREAMING_POLICY,
    ModelTaskProfile,
)
from tests.test_model_gateway import ModelFixture
from tests.test_role_state import StateFixture, state_data
from tests.test_role_tool_loop import answered


REPO_ROOT = Path(__file__).resolve().parents[1]


class BackgroundNonStreamingDefaultTests(ModelFixture, unittest.IsolatedAsyncioTestCase):
    def _claim_background_run(self, task_id: str) -> TaskRun:
        now = self.clock.now()
        spec = TaskSpec(
            task_id, self.context, "fixture.background", "ref-" + task_id, "key-" + task_id,
            now, now + timedelta(seconds=120),
        )
        self.tasks.submit(spec).unwrap()
        claim = self.tasks.claim(Lane.BACKGROUND).unwrap().claim
        self.assertIsNotNone(claim)
        self.tasks.begin(claim).unwrap()
        task = self.tasks.read(self.context, task_id).unwrap()
        return TaskRun(self.tasks, claim, task)

    def test_schema_settings_and_resolver_default_to_inherit_while_keeping_on_and_off(self):
        self.assertEqual(DEFAULT_BACKGROUND_STREAMING_POLICY, "inherit")
        self.assertEqual(BACKGROUND_STREAMING_POLICIES, ("inherit", "on", "off"))

        schema = json.loads((REPO_ROOT / "_conf_schema.json").read_text(encoding="utf-8"))
        field_meta = schema["model"]["items"]["background_streaming_policy"]
        self.assertEqual(field_meta["default"], "inherit")
        self.assertEqual(field_meta["options"], ["inherit", "on", "off"])
        self.assertIn("inherit", field_meta["hint"])
        self.assertIn("on", field_meta["hint"])
        self.assertIn("off", field_meta["hint"])

        self.assertEqual(HostSettings.parse({}).background_streaming_policy, "inherit")
        self.assertEqual(
            HostSettings.parse({"model": {"background_streaming_policy": "off"}}).background_streaming_policy,
            "off",
        )
        self.assertEqual(
            HostSettings.parse({"model": {"background_streaming_policy": "on"}}).background_streaming_policy,
            "on",
        )
        self.assertEqual(normalize_background_streaming_policy(None), "inherit")
        self.assertEqual(normalize_background_streaming_policy("off"), "off")
        self.assertEqual(normalize_background_streaming_policy("on"), "on")

        fg = ModelTaskProfile("conversation.reply", Lane.FOREGROUND, "p1", "reply")
        bg_state = ModelTaskProfile("role.state.maintain", Lane.BACKGROUND, "p1", "state")
        bg_expr = ModelTaskProfile("role.expression.learn", Lane.BACKGROUND, "p1", "expr")

        empty_resolver = background_streaming_policy_resolver(lambda: {})
        self.assertIsNone(empty_resolver(None, fg))
        self.assertEqual(empty_resolver(None, bg_state), "inherit")
        self.assertEqual(empty_resolver(None, bg_expr), "inherit")

        override_resolver = background_streaming_policy_resolver(lambda: {
            "model": {
                "background_streaming_policy": "inherit",
                "streaming_policies": {
                    "role.state.maintain": "off",
                    "role.expression.learn": "on",
                },
            }
        })
        self.assertIsNone(override_resolver(None, fg))
        self.assertEqual(override_resolver(None, bg_state), "off")
        self.assertEqual(override_resolver(None, bg_expr), "on")

    async def test_gateway_follows_inherit_streaming_by_default_and_honors_explicit_off_and_on(self):
        observed = []

        async def record_provider(envelope):
            observed.append(envelope.keepalive_streaming)
            return answered('{"ok": true}')

        self.responses["primary"] = record_provider

        # Default policy ("inherit") -> background task keeps streaming enabled.
        run_default = self._claim_background_run("bg-default-inherit")
        await self.gateway.generate(run_default, self.request())
        self.tasks.finish(run_default.claim, TaskResult("succeeded")).unwrap()
        self.assertEqual(observed[-1], True)

        # Explicit "off" switches to non-streaming; explicit "on" keeps streaming enabled.
        for policy_value, expected_keepalive, task_id in (
            ("off", False, "bg-explicit-off"),
            ("on", True, "bg-explicit-on"),
        ):
            with self.runtime.transaction() as conn:
                conn.execute("DELETE FROM model_call_accounts")
                conn.execute("DELETE FROM model_budget_accounts")
            self.router.streaming_policy_resolver = background_streaming_policy_resolver(
                lambda pv=policy_value: {"model": {"background_streaming_policy": pv}}
            )
            run_custom = self._claim_background_run(task_id)
            await self.gateway.generate(run_custom, self.request())
            self.tasks.finish(run_custom.claim, TaskResult("succeeded")).unwrap()
            self.assertEqual(observed[-1], expected_keepalive, f"policy={policy_value}")


class MaintenanceBasisAndExpressionPrefixOrderTests(StateFixture, unittest.IsolatedAsyncioTestCase):
    def test_encode_prompt_ordered_preserves_top_level_order_and_canonicalizes_nested_values(self):
        doc_a = {
            "today": "2026-12-17",
            "settings": {"z_flag": True, "a_flag": False},
            "at": datetime(2026, 12, 17, 8, 0, tzinfo=timezone.utc),
        }
        doc_b = {
            "today": "2026-12-17",
            "settings": {"a_flag": False, "z_flag": True},
            "at": datetime(2026, 12, 17, 9, 0, tzinfo=timezone.utc),
        }
        raw_a = encode_prompt_ordered(doc_a)
        raw_b = encode_prompt_ordered(doc_b)
        self.assertEqual(list(json.loads(raw_a).keys()), ["today", "settings", "at"])
        self.assertEqual(list(json.loads(raw_b).keys()), ["today", "settings", "at"])
        # Nested static block is byte-identical regardless of dict insertion order.
        prefix_a = raw_a.split(',"at":')[0]
        prefix_b = raw_b.split(',"at":')[0]
        self.assertEqual(prefix_a, prefix_b)
        self.assertIn('"settings":{"a_flag":false,"z_flag":true}', prefix_a)

    async def test_maintenance_basis_places_static_keys_first_and_volatile_tail_last(self):
        host, app, context, manager = self.setup_state()
        self.configure(manager, enabled=True, mood_enabled=False, cycle_enabled=False)
        app.state_maintenance.bind(context, "原角色人格提示")
        with self.runtime.transaction() as connection:
            connection.execute("UPDATE role_state_schedules SET next_at = ?", ((self.clock.now() + timedelta(days=1)).isoformat(),))
        await self.start(host)
        self.model_behavior = lambda _env: asyncio.sleep(
            0, result=answered(encode(state_data(presence="在家看书")))
        )

        # Round 1
        r1 = await app.state_maintenance.run(context, "原角色人格提示", "kv-order-r1")
        self.assertEqual(r1["state"], "succeeded", r1)
        basis_raw_1 = next(
            m.payload for m in self.called[-1].original.context.materials if m.purpose == "maintenance_basis"
        )
        keys_1 = list(json.loads(basis_raw_1).keys())

        # First key MUST be static "today" (never volatile "at").
        self.assertEqual(keys_1[0], "today")
        static_keys = (
            "today",
            "timezone_mode",
            "settings",
            "sleep_profile",
            "sleep_schedule",
            "cycle_timeline",
            "calendar_plans",
        )
        volatile_keys = (
            "at",
            "now_schedule",
            "previous_simulation",
            "mood_settlement",
            "recent_dialogue",
            "recent_assistant_replies",
        )
        for key in static_keys + volatile_keys:
            self.assertIn(key, keys_1)
        max_static_idx = max(keys_1.index(k) for k in static_keys)
        min_volatile_idx = min(keys_1.index(k) for k in volatile_keys)
        self.assertLess(
            max_static_idx,
            min_volatile_idx,
            f"static keys must precede volatile keys; got order={keys_1}",
        )
        self.assertEqual(keys_1[-2:], ["recent_dialogue", "recent_assistant_replies"])

        # Round 2 (15 minutes later -> different at, now_schedule, previous_simulation, mood_settlement)
        self.clock.advance(timedelta(minutes=15))
        r2 = await app.state_maintenance.run(context, "原角色人格提示", "kv-order-r2")
        self.assertEqual(r2["state"], "succeeded", r2)
        basis_raw_2 = next(
            m.payload for m in self.called[-1].original.context.materials if m.purpose == "maintenance_basis"
        )

        # Entire static/daily-stable JSON prefix up to intraday records is byte-identical across rounds!
        static_prefix_1 = basis_raw_1.split(',"actual_activity_records":')[0]
        static_prefix_2 = basis_raw_2.split(',"actual_activity_records":')[0]
        self.assertEqual(static_prefix_1, static_prefix_2)
        self.assertGreater(len(static_prefix_1), 100)
        # Volatile minute-level clock lives in now_schedule at the tail, not inside static today.
        parsed_1 = json.loads(basis_raw_1)
        parsed_2 = json.loads(basis_raw_2)
        self.assertNotIn("local_time", parsed_1["today"])
        self.assertIn("local_time", parsed_1["now_schedule"])
        self.assertNotEqual(parsed_1["now_schedule"]["local_time"], parsed_2["now_schedule"]["local_time"])

    def test_expression_learn_request_places_static_fields_before_volatile_samples(self):
        _, _, context, _ = self.setup_state()
        policy = SimpleNamespace(learning_mode="balanced")
        rules = [{"rule_id": "r1", "pattern": "先看下"}]
        pattern_index = [{"handle": "p1", "summary": "温柔收尾"}]

        job_1 = {
            "context": context,
            "request_key": "expr-kv-1",
            "at": datetime(2026, 12, 17, 8, 0, tzinfo=timezone.utc),
            "instruction": "原角色人格提示",
            "policy": policy,
            "sample_document": {"from": "08:00", "count": 2},
            "catalogue": [{"id": "s1", "text": "早呀"}],
            "existing_pattern_index": pattern_index,
        }
        job_2 = {
            **job_1,
            "request_key": "expr-kv-2",
            "at": datetime(2026, 12, 17, 10, 0, tzinfo=timezone.utc),
            "sample_document": {"from": "10:00", "count": 3},
            "catalogue": [{"id": "s2", "text": "刚忙完午饭"}],
        }

        svc = ExpressionStyleService.__new__(ExpressionStyleService)
        req_1 = svc._request(job_1, rules, limit=4)
        req_2 = svc._request(job_2, rules, limit=4)
        raw_1 = next(m.payload for m in req_1.context.materials if m.purpose == "role_expression_samples")
        raw_2 = next(m.payload for m in req_2.context.materials if m.purpose == "role_expression_samples")
        keys_1 = list(json.loads(raw_1).keys())

        self.assertEqual(
            keys_1,
            ["source_channel", "output_schema", "existing_rules", "existing_pattern_index", "sample_window", "samples"],
        )
        # Static prefix (source_channel + output_schema + existing_rules + existing_pattern_index) is byte-identical!
        self.assertEqual(raw_1.split(',"sample_window":')[0], raw_2.split(',"sample_window":')[0])


if __name__ == "__main__":
    unittest.main()
