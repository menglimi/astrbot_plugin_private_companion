"""Regression tests for PC #730 End-to-End Dry-Run Request Assembly Inspector."""

from __future__ import annotations

from datetime import datetime, timezone
from types import SimpleNamespace as NS
import unittest

from astrbot_host.core_reply import CORE_REPLY_CONTEXT_EXTRA
from astrbot_host.core_reply_perception import SLIM_PRIVATE_REPLY_INSTRUCTION, inject_core_reply_perception_policy
from companion_v2.conversation.request_assembly_inspector import (
    SCENARIOS,
    VALID_SLOTS,
    inspect_request_assembly,
)
from companion_v2.conversation.reply_settings import PROMPT_DIET_DEFAULTS
from companion_v2.foundation.refs import ScopeKind
from companion_v2.system_prompts import background_rules, catalog, configuration
from companion_v2.system_prompts.context import DISABLED_SENTINEL, SystemPromptContext
from companion_v2.system_prompts.preview import build_role_preview
from tests.test_management_access import ManagementFixture, NOW, ROLE, SCOPE


class RequestAssemblyInspectorTests(unittest.TestCase):
    def test_all_five_scenarios_dry_run_schema_latency_and_zero_side_effects(self):
        self.assertEqual(
            SCENARIOS,
            ("private", "group", "proactive_single", "proactive_staged", "state_maintenance"),
        )
        now = datetime(2026, 12, 7, 11, 30, 0, tzinfo=timezone.utc)
        writes = []
        llm_calls = []

        fake_runtime = NS(
            transaction=lambda: (_ for _ in ()).throw(AssertionError("Inspector must perform 0 SQLite writes")),
        )
        fake_gateway = NS(
            generate=lambda *_a, **_kw: llm_calls.append(1),
        )
        fake_app = NS(
            runtime=fake_runtime,
            gateway=fake_gateway,
            role_state=NS(records=NS(get=lambda _c, _k: {"summary": "温柔耐心的日常伙伴。"})),
        )
        fake_ctx = NS(
            key="win-inspect-1",
            scope=NS(kind=ScopeKind.PRIVATE, platform="qq", native_scope_id="u1"),
        )

        for scenario in SCENARIOS:
            with self.subTest(scenario=scenario):
                result = inspect_request_assembly(fake_app, fake_ctx, scenario=scenario, now=now)
                self.assertEqual(result["scenario"], scenario)
                self.assertTrue(result["dry_run"])
                self.assertEqual(result["llm_calls"], 0)
                self.assertEqual(result["sqlite_writes"], 0)
                self.assertLessEqual(result["elapsed_ms"], 100.0, f"{scenario} exceeded 100ms budget")
                self.assertGreater(result["total_chars"], 0)
                self.assertGreater(result["total_est_tokens"], 0)

                segments = result["segments"]
                self.assertGreaterEqual(len(segments), 3)
                slots_seen = set()
                for seg in segments:
                    self.assertIn(seg["slot"], VALID_SLOTS)
                    slots_seen.add(seg["slot"])
                    self.assertTrue(seg["source_module"])
                    self.assertIn("editable_key", seg)
                    self.assertTrue(seg["trigger_reason"])
                    self.assertIsInstance(seg["chars"], int)
                    self.assertIsInstance(seg["est_tokens"], int)
                    self.assertGreaterEqual(seg["pct"], 0.0)
                    self.assertLessEqual(seg["pct"], 100.0)
                # Every scenario must populate all three slots (system, context_block, round_guidance).
                self.assertEqual(slots_seen, VALID_SLOTS)
                pct_sum = sum(seg["pct"] for seg in segments)
                self.assertAlmostEqual(pct_sum, 100.0, delta=0.5)

        self.assertEqual(writes, [])
        self.assertEqual(llm_calls, [])

    def test_invalid_scenario_raises_value_error(self):
        with self.assertRaises(ValueError):
            inspect_request_assembly(None, None, scenario="invalid_mode")

    def test_safe_read_minimal_persona_mode_defaults_false_without_context(self):
        from companion_v2.conversation.request_assembly_inspector import _safe_read_minimal_persona_mode

        self.assertFalse(_safe_read_minimal_persona_mode(None, None, NOW))


class SavedPromptInspectionTests(ManagementFixture):
    def test_saved_overrides_match_preview_and_assembly_contracts(self):
        context = NS(scope=SCOPE, role_binding=NS(role=ROLE))
        app = NS(runtime=self.runtime)
        owner = configuration.RoleSystemPromptConfigurationOwner(self.runtime)
        target = configuration.target_for(context)
        fields = configuration.configuration_fields()
        before = owner.read(target, fields)
        owner.write(target, fields, changes={
            "system.prompts.reply_style": DISABLED_SENTINEL,
            "system.prompts.reply_policy": "角色自定义感知规则。",
            "system.prompts.knowledge": DISABLED_SENTINEL,
            "system.prompts.memory": "按本轮话题自然引用角色允许使用的记忆。",
            "system.prompts.contact_compose": "",
            "system.prompts.contact_plan": "角色自定义主动规划。",
            "system.prompts.contact_write": DISABLED_SENTINEL,
            "system.prompts.state_maintenance": "",
        }, reset=(), expected_revision=before.revision, observed_at=NOW)

        reader = SystemPromptContext(self.runtime)
        role_preview = build_role_preview(reader.read(context))
        reply_blocks = {block.get("key"): block for block in role_preview[0]["blocks"]}
        self.assertEqual(reply_blocks["reply_style"]["state"], "disabled")
        self.assertEqual(reply_blocks["reply_style"]["text"], "")
        self.assertEqual(reply_blocks["reply_policy"]["text"], "角色自定义感知规则。")
        self.assertEqual(reply_blocks["knowledge"]["state"], "default")

        overrides = reader.overrides(context)
        state = {"prepared": {
            "context": context,
            "perception_policy": overrides["reply_policy"],
            "perception_style": overrides["reply_style"],
            "static_material_rules": overrides,
            "static_contract_features": {
                "minimal_persona_mode": PROMPT_DIET_DEFAULTS["prompt_minimal_persona_mode"],
            },
        }}
        event = NS(get_extra=lambda key: state if key == CORE_REPLY_CONTEXT_EXTRA else None)
        request = NS(system_prompt="")
        inject_core_reply_perception_policy(event, request)

        def segments(scenario):
            inspection = inspect_request_assembly(app, context, scenario=scenario, now=NOW)
            return {segment["editable_key"]: segment for segment in inspection["segments"]}

        reply = segments("private")["system.prompts.reply_policy"]
        full_policy = request.system_prompt.strip().removeprefix("【陪伴感知与自然表达】\n")
        self.assertIn("角色自定义感知规则。", reply["preview"])
        self.assertIn(SLIM_PRIVATE_REPLY_INSTRUCTION, full_policy)
        self.assertNotIn(catalog.CORE_REPLY_STYLE[:40], full_policy)
        self.assertEqual(reply["preview"], " ".join(full_policy.split())[:179] + "…")
        self.assertEqual(reply["chars"], len(full_policy))
        self.assertEqual(request.system_prompt.count(overrides["memory"]), 1)
        self.assertNotIn(catalog.MEMORY_INSTRUCTION, request.system_prompt)
        self.assertIn(overrides["memory"], state["_hoisted_static_rules"])

        one_stage = segments("proactive_single")
        two_stage = segments("proactive_staged")
        state_maintenance = segments("state_maintenance")
        for segment, evidence, protocol in (
            (one_stage["system.prompts.contact_compose"], background_rules.CONTACT_EVIDENCE,
             background_rules.CONTACT_FORMAT),
            (two_stage["system.prompts.contact_write"], background_rules.CONTACT_EVIDENCE,
             background_rules.CONTACT_WRITE_FORMAT),
            (state_maintenance["system.prompts.state_maintenance"], background_rules.STATE_EVIDENCE,
             background_rules.STATE_MAINTENANCE_FORMAT),
        ):
            self.assertTrue(segment["preview"].startswith(evidence[:50]))
            self.assertEqual(segment["chars"], len(evidence + "\n" + protocol.strip()))
        plan = two_stage["system.prompts.contact_plan"]
        self.assertTrue(plan["preview"].startswith("角色自定义主动规划。"))
        self.assertEqual(plan["chars"], len("\n".join((
            "角色自定义主动规划。", background_rules.CONTACT_EVIDENCE, background_rules.CONTACT_PLAN_FORMAT.strip(),
        ))))


if __name__ == "__main__":
    unittest.main()
