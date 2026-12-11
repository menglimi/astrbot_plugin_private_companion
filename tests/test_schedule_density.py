"""Tests for role.state.planning_density and raised planning max_output_tokens."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import tempfile
import unittest

from companion_v2.agenda.planning import CalendarPlanning, planning_profile
from companion_v2.agenda.planning_config import (
    DEFAULTS as PLANNING_DEFAULTS,
    PLANNING_DENSITIES,
    PLANNING_DENSITY_BALANCED,
    PLANNING_DENSITY_FULL_DAY,
    PLANNING_DENSITY_SPARSE,
    planning_values,
    validate_settings,
)
from companion_v2.agenda.planning_output import (
    DAILY_DENSITY_INSTRUCTIONS,
    DAILY_HISTORY_INSTRUCTION,
    MODE_INSTRUCTIONS,
    mode_instruction,
)
from companion_v2.configuration.models import ConfigLayer, ConfigTarget, ConfigurationError
from companion_v2.configuration.registry import FieldRegistry
from companion_v2.foundation.refs import ScopeKind, ScopeRef, SubjectKind, SubjectRef
from companion_v2.model_gateway.routing import configuration_fields as routing_configuration_fields
from companion_v2.role_work.growth.progress import growth_progress_profile
from companion_v2.role_work.state.configuration import (
    DEFAULTS as STATE_DEFAULTS,
    GROUP,
    StateConfigurationOwner,
    configuration_fields,
)
from companion_v2.role_work.state.settings_scope import ROLE_ONLY_FIELDS
from companion_v2.storage.runtime import StorageRuntime
from tests.test_management_access import NOW
from tests.test_role_state import StateFixture
from tests.test_role_tool_loop import answered


class ScheduleDensityContractTests(unittest.TestCase):
    def test_defaults_and_role_state_registration_preserve_backwards_compatibility(self):
        self.assertEqual(PLANNING_DEFAULTS["planning_density"], PLANNING_DENSITY_BALANCED)
        self.assertEqual(STATE_DEFAULTS["planning_density"], PLANNING_DENSITY_BALANCED)
        self.assertIn("planning_density", ROLE_ONLY_FIELDS)
        fields = {field.field_id: field for field in configuration_fields()}
        self.assertIn("role.state.planning_density", fields)
        self.assertEqual(fields["role.state.planning_density"].default, PLANNING_DENSITY_BALANCED)

        # Snapshots omitting planning_density resolve cleanly to balanced default.
        legacy = {k: v for k, v in PLANNING_DEFAULTS.items() if k != "planning_density"}
        legacy["calendar_enabled"] = True
        self.assertEqual(planning_values(legacy)["planning_density"], PLANNING_DENSITY_BALANCED)

    def test_validate_settings_accepts_three_densities_and_rejects_invalid(self):
        for density in PLANNING_DENSITIES:
            values = {**PLANNING_DEFAULTS, "planning_density": density}
            validate_settings(values)
        for bad in ("", "dense", "packed", 3, None, True):
            with self.assertRaises(ConfigurationError) as error:
                validate_settings({**PLANNING_DEFAULTS, "planning_density": bad})
            self.assertEqual(error.exception.code, "planning_density_invalid")

    def test_mode_instruction_selects_density_for_daily_and_keeps_sparse_identical(self):
        self.assertEqual(
            mode_instruction("daily", density=PLANNING_DENSITY_SPARSE),
            MODE_INSTRUCTIONS["daily"] + "\n" + DAILY_HISTORY_INSTRUCTION,
        )
        self.assertEqual(
            mode_instruction("daily", density="unknown-density"),
            MODE_INSTRUCTIONS["daily"] + "\n" + DAILY_HISTORY_INSTRUCTION,
        )
        balanced = mode_instruction("daily", density=PLANNING_DENSITY_BALANCED)
        full_day = mode_instruction("daily", density=PLANNING_DENSITY_FULL_DAY)
        self.assertEqual(balanced, DAILY_DENSITY_INSTRUCTIONS[PLANNING_DENSITY_BALANCED] + "\n" + DAILY_HISTORY_INSTRUCTION)
        self.assertEqual(full_day, DAILY_DENSITY_INSTRUCTIONS[PLANNING_DENSITY_FULL_DAY] + "\n" + DAILY_HISTORY_INSTRUCTION)
        self.assertIn("4–6", balanced)
        self.assertIn("6–10", full_day)
        self.assertIn("sleep_schedule", full_day)
        # Non-daily modes stay unchanged regardless of density.
        self.assertEqual(mode_instruction("horizon", density=PLANNING_DENSITY_FULL_DAY), MODE_INSTRUCTIONS["horizon"])
        self.assertEqual(mode_instruction("refine", density=PLANNING_DENSITY_FULL_DAY), MODE_INSTRUCTIONS["refine"])

    def test_planning_profile_default_max_output_tokens_raised_to_4096(self):
        profile = planning_profile("primary")
        self.assertEqual(profile.max_output_tokens, 4096)
        custom = planning_profile("primary", max_output_tokens=8192)
        self.assertEqual(custom.max_output_tokens, 8192)

    def test_role_configuration_owner_persists_planning_density_at_role_layer_only(self):
        with tempfile.TemporaryDirectory(prefix="companion-v2-density-") as tmp:
            runtime = StorageRuntime.open(data_root=Path(tmp), installation_id="inst-density")
            try:
                at = datetime(2026, 11, 29, 8, 0, tzinfo=timezone.utc)
                owner = StateConfigurationOwner(runtime)
                fields = configuration_fields()
                role = SubjectRef("inst-density", SubjectKind.BOT, "role-alpha")
                role_target = ConfigTarget("inst-density", ConfigLayer.ROLE, role, bot_id="bot-1")
                snap = owner.read(role_target, fields)
                self.assertEqual(snap.fields[f"{GROUP}.planning_density"].value, PLANNING_DENSITY_BALANCED)

                saved = owner.write(
                    role_target,
                    fields,
                    changes={f"{GROUP}.planning_density": PLANNING_DENSITY_FULL_DAY},
                    reset=(),
                    expected_revision=snap.revision,
                    observed_at=at,
                )
                reread = owner.read(role_target, fields)
                self.assertEqual(reread.fields[f"{GROUP}.planning_density"].value, PLANNING_DENSITY_FULL_DAY)

                with self.assertRaises(ConfigurationError) as bad_err:
                    owner.write(
                        role_target,
                        fields,
                        changes={f"{GROUP}.planning_density": "invalid_density"},
                        reset=(),
                        expected_revision=saved.revision,
                        observed_at=at,
                    )
                self.assertEqual(bad_err.exception.code, "planning_density_invalid")

                # Window read inherits role-layer full_day value, and window_fields excludes role-only planning_density.
                win_scope = ScopeRef(
                    "inst-density", "onebot", ScopeKind.PRIVATE, "peer-1",
                    bot_id="bot-1", account_id="acc-1", conversation_id="conv-1", session_id="sess-1",
                )
                win_target = ConfigTarget("inst-density", ConfigLayer.WINDOW, role, win_scope)
                win_snap = owner.read(win_target, fields)
                self.assertEqual(win_snap.fields[f"{GROUP}.planning_density"].value, PLANNING_DENSITY_FULL_DAY)
                self.assertNotIn(
                    f"{GROUP}.planning_density",
                    {field.field_id for field in owner.window_fields(fields)},
                )
            finally:
                runtime.close()


class ScheduleDensityPromptWiringTests(StateFixture, unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        super().setUp()
        self.profiles += (
            planning_profile("primary"),
            growth_progress_profile("primary", max_output_tokens=100),
        )
        self.registry = FieldRegistry(
            version="planning-density-tests",
            fields=routing_configuration_fields(self.profiles),
        )

    async def test_calendar_planning_generate_injects_density_instruction_and_material(self):
        host, app, context, manager = self.setup_state()
        self.configure(manager, calendar_enabled=True, planning_enabled=True)
        await self.start(host)
        app.state_maintenance.bind(context, "角色设定")
        app.calendar_planning.next_checks[context.key] = NOW + timedelta(days=1)

        async def empty_plan(_envelope):
            return answered(json.dumps({"items": []}, ensure_ascii=False))

        self.model_behavior = empty_plan

        # Changing planning_density must rotate planning_settings_token & daily slot.
        balanced_settings, _ = app.role_state.settings(context)
        balanced_slot = app.calendar_planning.opportunity(context, balanced_settings, NOW)[1]
        self.assertEqual(app.calendar_planning.status(context)["planning_density"], PLANNING_DENSITY_BALANCED)

        self.configure(manager, planning_density=PLANNING_DENSITY_SPARSE)
        sparse_settings, _ = app.role_state.settings(context)
        sparse_slot = app.calendar_planning.opportunity(context, sparse_settings, NOW)[1]
        self.assertNotEqual(balanced_slot, sparse_slot)
        self.assertEqual(app.calendar_planning.status(context)["planning_density"], PLANNING_DENSITY_SPARSE)

        self.configure(manager, planning_density=PLANNING_DENSITY_BALANCED)
        self.assertEqual(app.calendar_planning.status(context)["planning_density"], PLANNING_DENSITY_BALANCED)

        res_balanced = await app.calendar_planning.run(
            context, "角色设定", mode="daily", slot="daily:density-balanced", manual=True,
        )
        self.assertEqual(res_balanced["state"], "succeeded", res_balanced)
        balanced_req = self.called[-1].original
        self.assertIn("均衡日常", balanced_req.user_instruction)
        self.assertIn("4–6", balanced_req.user_instruction)
        balanced_material = json.loads(balanced_req.context.materials[0].payload)
        self.assertEqual(balanced_material["planning_density"], PLANNING_DENSITY_BALANCED)

        self.configure(manager, planning_density=PLANNING_DENSITY_FULL_DAY)
        self.assertEqual(app.calendar_planning.status(context)["planning_density"], PLANNING_DENSITY_FULL_DAY)
        # Writing role-only planning_density directly to a bound window target is rejected.
        owner = StateConfigurationOwner(self.runtime)
        fields = configuration_fields()
        win_target = ConfigTarget(
            context.scope.installation_id,
            ConfigLayer.WINDOW,
            context.role_binding.role,
            context.scope,
        )
        win_snap = owner.read(win_target, fields)
        with self.assertRaises(ConfigurationError) as scope_err:
            owner.write(
                win_target,
                fields,
                changes={f"{GROUP}.planning_density": PLANNING_DENSITY_SPARSE},
                reset=(),
                expected_revision=win_snap.revision,
                observed_at=self.clock.now(),
            )
        self.assertEqual(scope_err.exception.code, "configuration_scope_not_supported")

        res_full = await app.calendar_planning.run(
            context, "角色设定", mode="daily", slot="daily:density-full-day", manual=True,
        )
        self.assertEqual(res_full["state"], "succeeded", res_full)
        full_req = self.called[-1].original
        self.assertIn("充实全天", full_req.user_instruction)
        self.assertIn("6–10", full_req.user_instruction)
        full_material = json.loads(full_req.context.materials[0].payload)
        self.assertEqual(full_material["planning_density"], PLANNING_DENSITY_FULL_DAY)


if __name__ == "__main__":
    unittest.main()
