"""Regression tests for PR-10 (#730): cycle preference dedup, history separation & editable hooks."""

from __future__ import annotations

import asyncio
from datetime import timedelta
import json
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch

from companion_v2.execution.models import encode
from companion_v2.role_work.journal.models import JournalKind
from companion_v2.role_work.journal.selection import (
    COMMON as JOURNAL_COMMON,
    SELECT_FORMAT,
    selection_request,
)
from companion_v2.role_work.state import cycle
from companion_v2.role_work.state.cycle_prompts import (
    MAINTENANCE as CYCLE_MAINTENANCE,
    PHASE_HINTS,
)
from companion_v2.role_work.state.maintenance import (
    _compact_current_cycle_timeline,
    _compact_previous_simulation,
    _maintenance_settings,
)
from companion_v2.system_prompts import catalog, dual_zone
from companion_v2.system_prompts.background_rules import (
    JOURNAL_EVIDENCE,
    STATE_CYCLE_GUIDANCE,
    STATE_MAINTENANCE_FORMAT,
)
from tests.test_management_access import NOW
from tests.test_role_cycle import assertion as cycle_assertion
from tests.test_role_state import StateFixture, state_data
from tests.test_role_tool_loop import answered


class CycleDedupAndDualZoneUnitTests(unittest.TestCase):
    def test_previous_and_current_cycle_compaction_eliminates_3x_duplicates(self):
        custom_prompt = "经前想安静独处，也愿意轻声聊聊天。"
        full_settings = dict(
            cycle.DEFAULTS,
            enabled=True,
            cycle_enabled=True,
            cycle_mode="six_phase",
            cycle_discomfort_enabled=True,
            cycle_expression_prompt=custom_prompt,
        )
        timeline = {
            "basis": "role_simulation",
            "applicability": "applicable",
            "mode": "six_phase",
            "timezone": "Asia/Shanghai",
            "phase": "follicular",
            "cycle_day": 7,
            "cycle_number": 1,
            "phase_day": 2,
            "expression_prompt": custom_prompt,
            "discomfort_enabled": True,
            "discomfort_guidance": {"reference_probability": 55, "types": ["痛经", "乏力"]},
            "phase_expression": {"energy_tendency": 0, "mood_tone": "轻快", "prompt": "处于卵泡期"},
            "next_phase": "pre_ovulation",
            "next_phase_date": "2026-10-25",
        }
        previous = {
            "state": "saved",
            "revision": 3,
            "updated_at": "2026-10-16T08:00:00+00:00",
            "values": {"energy": 55, "cycle": "经期略有乏力"},
            "mood_dynamics": {"neutral": True, "reference": {"joy": 5}},
            "cycle_timeline": dict(timeline, phase="menstrual", cycle_day=1, phase_day=1),
        }

        pruned_settings = _maintenance_settings(full_settings, has_cycle_timeline=True)
        compacted_prev = _compact_previous_simulation(previous)
        compacted_cur = _compact_current_cycle_timeline(timeline, settings=pruned_settings)

        # Settings retains authoritative cycle_enabled + cycle_expression_prompt, strips schedule duplicates.
        self.assertEqual(pruned_settings["cycle_expression_prompt"], custom_prompt)
        for key in (
            "cycle_menstrual_days", "cycle_follicular_days", "cycle_luteal_days",
            "cycle_mode", "cycle_timezone", "cycle_discomfort_chance", "cycle_discomfort_types",
        ):
            self.assertNotIn(key, pruned_settings)

        # Previous simulation is explicitly tagged as historical and stripped of duplicated preference/mood payloads.
        self.assertEqual(compacted_prev["basis"], "previous_simulation")
        self.assertNotIn("mood_dynamics", compacted_prev)
        self.assertEqual(
            compacted_prev["cycle_timeline"],
            {"applicability": "applicable", "phase": "menstrual", "cycle_day": 1, "cycle_number": 1, "phase_day": 1},
        )

        # Current cycle_timeline keeps active phase_expression & discomfort_guidance without duplicating expression_prompt.
        self.assertNotIn("expression_prompt", compacted_cur)
        self.assertEqual(compacted_cur["phase_expression"], timeline["phase_expression"])

        # Serialized bundle contains custom_prompt EXACTLY ONCE (not 3x).
        bundle = json.dumps(
            {"settings": pruned_settings, "previous_simulation": compacted_prev, "cycle_timeline": compacted_cur},
            ensure_ascii=False,
        )
        self.assertEqual(bundle.count(custom_prompt), 1)

        # not_applicable drops cycle preference fields cleanly.
        na_timeline = _compact_current_cycle_timeline(
            {"basis": "role_simulation", "applicability": "not_applicable", "expression_prompt": custom_prompt},
            settings=pruned_settings,
        )
        self.assertNotIn("expression_prompt", na_timeline)
        self.assertNotIn("phase_expression", na_timeline)

    def test_state_cycle_is_dual_zone_and_preserves_locked_protocol(self):
        entry = catalog.ENTRY_BY_KEY["state_cycle"]
        self.assertTrue(entry.is_dual_zone)
        self.assertEqual(entry.locked_protocol, CYCLE_MAINTENANCE.strip())
        self.assertEqual(dual_zone.locked_protocol_for("state_cycle"), CYCLE_MAINTENANCE.strip())

        custom = dual_zone.compose_dual_zone_prompt("state_cycle", "只按真实体感用一句话自然带过")
        self.assertIn("只按真实体感用一句话自然带过", custom)
        self.assertTrue(dual_zone.verify_protocol_integrity(custom, "state_cycle"))

        disabled = dual_zone.compose_dual_zone_prompt("state_cycle", "", disabled=True)
        self.assertTrue(dual_zone.verify_protocol_integrity(disabled, "state_cycle"))

    def test_journal_selection_honors_editable_journal_common_while_keeping_json_contract(self):
        scope = NS(kind=NS(value="private"))
        job = NS(
            event=NS(source="evt-1", scope=scope, runtime_scope=None),
            role_instruction="原角色人格",
            context=NS(role_binding=NS(role=NS(subject_id="role-1"), scope=scope)),
            target=NS(key=NS(local_date="2026-12-12", kind=JournalKind.DIARY), timezone="Asia/Shanghai"),
            materials=(),
            selection_limit=12,
        )

        default_req = selection_request(job)
        self.assertIn(JOURNAL_COMMON.strip(), default_req.instruction)
        self.assertIn(SELECT_FORMAT.strip(), default_req.instruction)

        custom_req = selection_request(job, prompt_overrides={"journal_common": "只挑今天最有画面感的小事。"})
        self.assertIn("只挑今天最有画面感的小事。", custom_req.instruction)
        self.assertNotIn("梦中视角变化在文内交代", custom_req.instruction)
        self.assertIn(JOURNAL_EVIDENCE, custom_req.instruction)
        self.assertIn(SELECT_FORMAT.strip(), custom_req.instruction)

        disabled_req = selection_request(job, prompt_overrides={"journal_common": ""})
        self.assertNotIn("梦中视角变化在文内交代", disabled_req.instruction)
        self.assertIn(JOURNAL_EVIDENCE, disabled_req.instruction)
        self.assertIn(SELECT_FORMAT.strip(), disabled_req.instruction)


class StateMaintenanceCycleDedupHostTests(StateFixture, unittest.IsolatedAsyncioTestCase):
    async def test_maintenance_basis_injects_expression_prompt_once_and_marks_history(self):
        host, app, context, manager = self.setup_state()
        custom_prompt = "经期前后节奏放缓，但保持平实口吻。"
        self.configure(
            manager,
            enabled=True,
            cycle_enabled=True,
            cycle_mode="six_phase",
            cycle_initialization="first_day",
            cycle_discomfort_enabled=True,
            cycle_expression_prompt=custom_prompt,
        )
        app.state_maintenance.bind(context, "原角色人格提示")
        with self.runtime.transaction() as connection:
            connection.execute(
                "UPDATE role_state_schedules SET next_at = ?",
                ((NOW + timedelta(days=100)).isoformat(),),
            )
        await self.start(host)

        self.model_behavior = lambda env: asyncio.sleep(
            0, result=answered(encode(state_data(cycle=cycle_assertion(description="第一天略感疲倦")))),
        )
        first = await app.state_maintenance.run(context, "原角色人格提示", "pr10-init")
        self.assertEqual(first["state"], "succeeded", first)

        # Advance 6 days into follicular phase so previous_simulation (menstrual) and current (follicular) coexist.
        self.clock.advance(timedelta(days=6))
        second = await app.state_maintenance.run(context, "原角色人格提示", "pr10-follicular")
        self.assertEqual(second["state"], "succeeded", second)

        envelope = self.called[-1].original
        basis_raw = next(m.payload for m in envelope.context.materials if m.purpose == "maintenance_basis")
        basis = json.loads(basis_raw)

        # Exactly 1 occurrence of custom_prompt across the entire maintenance_basis payload (was 3x).
        basis_text = json.dumps(basis, ensure_ascii=False)
        self.assertEqual(basis_text.count(custom_prompt), 1)
        self.assertEqual(basis["settings"]["cycle_expression_prompt"], custom_prompt)
        self.assertNotIn("expression_prompt", basis["cycle_timeline"])
        self.assertNotIn("expression_prompt", basis["previous_simulation"]["cycle_timeline"])
        self.assertNotIn("phase_expression", basis["previous_simulation"]["cycle_timeline"])
        self.assertNotIn("discomfort_guidance", basis["previous_simulation"]["cycle_timeline"])
        self.assertEqual(basis["previous_simulation"]["basis"], "previous_simulation")
        self.assertLessEqual(
            set(basis["previous_simulation"]["cycle_timeline"]),
            {"applicability", "phase", "cycle_day", "cycle_number", "phase_day"},
        )
        self.assertEqual(basis["cycle_timeline"]["phase"], "follicular")
        self.assertEqual(basis["cycle_phase_hint"], PHASE_HINTS["follicular"])
        for other_phase, hint in PHASE_HINTS.items():
            if other_phase != "follicular":
                self.assertNotIn(hint, basis_text)

        # Disabling editable state_maintenance + state_cycle still keeps locked JSON protocols intact.
        with patch.object(
            app.state_maintenance.system_prompts,
            "overrides",
            return_value={"state_maintenance": "", "state_cycle": ""},
        ):
            third = await app.state_maintenance.run(context, "原角色人格提示", "pr10-disabled-guidance")
        self.assertEqual(third["state"], "succeeded", third)
        disabled_env = self.called[-1].original
        combined = disabled_env.instruction + "\n" + disabled_env.user_instruction
        self.assertIn(STATE_MAINTENANCE_FORMAT.strip(), combined)
        self.assertIn(CYCLE_MAINTENANCE.strip(), combined)
        self.assertNotIn(STATE_CYCLE_GUIDANCE, combined)


if __name__ == "__main__":
    unittest.main()
