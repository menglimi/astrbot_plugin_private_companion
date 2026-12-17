"""Regression tests for unified follow_user timezone policy and sleep state framing."""

from __future__ import annotations

import ast
from datetime import datetime, timezone
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace as NS
import unittest

from astrbot_host.core_reply_context import CURRENT_TIME_MEANING, build_core_reply_prompt
from companion_v2.agenda.planning import CalendarPlanning
from companion_v2.agenda.planning_config import SCHEDULE_MODE_ORCHESTRATED
from companion_v2.configuration.models import ConfigLayer, ConfigTarget
from companion_v2.conversation.foreground import ContextContribution, ContributionState
from companion_v2.conversation.state_context import ConversationStateContext
from companion_v2.execution.models import TaskContext
from companion_v2.foundation.refs import (
    AudienceRef,
    ScopeKind,
    ScopeRef,
    SubjectKind,
    SubjectRef,
)
from companion_v2.identity_policy.models import (
    AuthenticatedHostPrincipal,
    ResolvedIdentity,
    RoleBinding,
)
from companion_v2.proactive.configuration import (
    GROUP as CONTACT_GROUP,
    ContactConfigurationOwner,
    configuration_fields as contact_fields,
)
from companion_v2.references.daily_outfit import DailyOutfitPhotos
from companion_v2.references.management import ReferenceMaterialManagement
from companion_v2.role_work.life.configuration import (
    GROUP as LIFE_GROUP,
    LifeConfigurationOwner,
    configuration_fields as life_fields,
)
from companion_v2.role_work.life.timezone_policy import (
    RoleTimezonePolicy,
    effective_conversation_timezone,
    effective_planning_timezone,
)
from companion_v2.role_work.state import humanized
from companion_v2.role_work.state.configuration import (
    GROUP as STATE_GROUP,
    StateConfigurationOwner,
    configuration_fields as state_fields,
)
from companion_v2.role_work.state.service import frame_active_sleep_state
from companion_v2.storage.runtime import StorageRuntime


def _make_runtime_and_contexts(tmp_path: Path, *, register_runtime=None):
    installation = "inst-1"
    runtime = StorageRuntime.open(data_root=tmp_path / "data", installation_id=installation)
    if register_runtime is not None:
        register_runtime(runtime)
    now = datetime(2026, 12, 4, 0, 1, tzinfo=timezone.utc)  # 08:01 Asia/Shanghai / 01:01 Europe/Berlin

    bot_id = "bot-1"
    role = SubjectRef(installation, SubjectKind.BOT, "role-1")
    user = SubjectRef(installation, SubjectKind.HUMAN, "user-1")
    group_member = SubjectRef(installation, SubjectKind.HUMAN, "user-2")

    private_scope = ScopeRef(
        installation, "qq", ScopeKind.PRIVATE, "private-1", bot_id, "acc-1", "conv-p1", "sess-p1"
    )
    group_scope = ScopeRef(
        installation, "qq", ScopeKind.GROUP, "group-100", bot_id, "acc-1", "conv-g1", "sess-g1"
    )

    private_actor = ResolvedIdentity(
        AuthenticatedHostPrincipal(installation, "host-1", "qq", "user-1", bot_id, "acc-1"),
        user,
        "bind-p1",
        1,
        1,
    )
    group_actor = ResolvedIdentity(
        AuthenticatedHostPrincipal(installation, "host-1", "qq", "user-2", bot_id, "acc-1"),
        group_member,
        "bind-g1",
        1,
        1,
    )

    private_ctx = TaskContext(
        private_actor,
        RoleBinding(private_scope, role, 1),
        AudienceRef(private_scope, (user,)),
    )
    group_ctx = TaskContext(
        group_actor,
        RoleBinding(group_scope, role, 1),
        AudienceRef(group_scope, (group_member,)),
    )
    return runtime, private_ctx, group_ctx, now


def _write_config(owner, target, fields, changes, *, at):
    snapshot = owner.read(target, fields)
    owner.write(
        target,
        fields,
        changes=changes,
        reset=(),
        expected_revision=snapshot.revision,
        observed_at=at,
    )


class FollowUserTimezoneAndSleepFramingTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self._tmp.name)
        self._runtimes = []

    def tearDown(self):
        for rt in self._runtimes:
            rt.close()
        self._tmp.cleanup()

    def _open_env(self):
        return _make_runtime_and_contexts(self.tmp_path, register_runtime=self._runtimes.append)

    def _seed_timezone_policy(self, runtime, private_ctx, now, *, mode="follow_user"):
        installation = private_ctx.scope.installation_id
        role = private_ctx.role_binding.role

        contact_owner = ContactConfigurationOwner(runtime)
        _write_config(
            contact_owner,
            ConfigTarget(installation, ConfigLayer.INSTALLATION),
            contact_fields(),
            {CONTACT_GROUP + ".quiet_timezone": "Asia/Shanghai"},
            at=now,
        )

        life_owner = LifeConfigurationOwner(runtime)
        _write_config(
            life_owner,
            ConfigTarget(installation, ConfigLayer.WINDOW, role, private_ctx.scope),
            life_fields(),
            {
                LIFE_GROUP + ".timezone_mode": mode,
                LIFE_GROUP + ".sleep_timezone": "Europe/Berlin",
                LIFE_GROUP + ".timezone": "Europe/Berlin",
            },
            at=now,
        )

        state_owner = StateConfigurationOwner(runtime)
        _write_config(
            state_owner,
            ConfigTarget(installation, ConfigLayer.ROLE, role),
            state_fields(),
            {STATE_GROUP + ".planning_timezone": "Europe/Berlin"},
            at=now,
        )

    def test_helpers_resolve_follow_user_identically_in_private_and_group(self):
        runtime, private_ctx, group_ctx, now = self._open_env()
        self._seed_timezone_policy(runtime, private_ctx, now, mode="follow_user")

        for ctx in (private_ctx, group_ctx):
            conv_tz, conv_policy = effective_conversation_timezone(
                runtime, "Europe/Berlin", context=ctx, return_policy=True
            )
            plan_tz, plan_policy = effective_planning_timezone(
                runtime, "Europe/Berlin", context=ctx, return_policy=True
            )
            self.assertEqual(conv_tz, "Asia/Shanghai", ctx.scope.kind)
            self.assertEqual(plan_tz, "Asia/Shanghai", ctx.scope.kind)
            self.assertEqual(conv_policy.effective_mode, "follow_user")
            self.assertEqual(plan_policy.effective_mode, "follow_user")
            self.assertTrue(conv_policy.mode_explicit)

    def test_helpers_respect_role_city_and_legacy_explicit_calendar_timezone(self):
        runtime, private_ctx, group_ctx, now = self._open_env()

        # Legacy installation: timezone_mode never explicitly written -> preserve explicit foreign timezone
        self.assertEqual(
            effective_conversation_timezone(runtime, "America/New_York", context=private_ctx),
            "America/New_York",
        )
        self.assertEqual(
            effective_planning_timezone(runtime, "America/New_York", context=private_ctx),
            "America/New_York",
        )

        # Explicit role_city mode -> preserve Europe/Berlin in both private and group
        self._seed_timezone_policy(runtime, private_ctx, now, mode="role_city")
        for ctx in (private_ctx, group_ctx):
            self.assertEqual(
                effective_conversation_timezone(runtime, "Europe/Berlin", context=ctx),
                "Europe/Berlin",
            )
            self.assertEqual(
                effective_planning_timezone(runtime, "Europe/Berlin", context=ctx),
                "Europe/Berlin",
            )

        # Direct RoleTimezonePolicy input works without runtime
        policy = RoleTimezonePolicy(
            configured_mode="follow_user",
            effective_mode="follow_user",
            mode_explicit=True,
            user_timezone="Asia/Shanghai",
            configured_role_timezone="Europe/Berlin",
            effective_role_timezone="Asia/Shanghai",
            is_cross_timezone=False,
        )
        self.assertEqual(effective_conversation_timezone(policy, "Europe/Berlin"), "Asia/Shanghai")
        self.assertEqual(effective_planning_timezone(policy, "Europe/Berlin"), "Asia/Shanghai")

    def test_foreground_core_reply_uses_follow_user_timezone_for_group_and_private(self):
        runtime, private_ctx, group_ctx, now = self._open_env()
        self._seed_timezone_policy(runtime, private_ctx, now, mode="follow_user")

        settings = {
            "guidance": "",
            "calendar_timezone": "Europe/Berlin",
            "calendar_enabled": True,
            "current_time_enabled": True,
            "holiday_enabled": False,
            "holiday_country": "CN",
            "lunar_enabled": False,
            "almanac_enabled": False,
            "automatic_solar_terms_enabled": False,
            "platform_enabled": True,
            "model_route_enabled": True,
            "configured_modalities_enabled": True,
        }
        messages = NS(
            role_profile_context=None,
            acquaintance=NS(card_contribution=lambda *_a, **_k: None),
            knowledge=None,
            proactive_inspirations=None,
            relationship_profile_context=None,
            memory_context=None,
            relationship_context=None,
            life_context=None,
            role_growth_context=None,
            role_self_review_context=None,
            open_items_context=None,
            role_state_context=None,
            expression_style_context=None,
            group_context=NS(authorize=lambda *_a: None),
            group_network=NS(contribution=lambda *_a, **_k: None),
            group_memory=NS(context=NS(capture=lambda *_a: None, contributions=lambda *_a: ())),
        )
        application = NS(
            runtime=runtime,
            messages=messages,
            perception_settings=NS(capture=lambda *_a: {"settings": settings}),
            reply_settings=NS(snapshot=lambda *_a: NS(values={})),
            tools=NS(group_participation=None),
        )
        native_input = NS(text="早上好，你刚起床吗？", event_id="msg-0801")

        # 2026-12-04T00:01:00Z = 08:01 Asia/Shanghai (vs 01:01 Europe/Berlin)
        for ctx in (private_ctx, group_ctx):
            prompt = build_core_reply_prompt(application, ctx, native_input, at=now)
            perception = json.loads(prompt.perception_context)
            cal = perception["local_calendar_context"]
            self.assertEqual(cal["timezone"], "Asia/Shanghai", ctx.scope.kind)
            self.assertEqual(cal["local_time"], "08:01", ctx.scope.kind)
            self.assertEqual(cal["timezone_mode"], "follow_user", ctx.scope.kind)
            self.assertNotEqual(cal["period"], "凌晨")
            self.assertIn('timezone_mode="follow_user"', "\n".join(prompt.perception_instructions))

        # Static rule explicitly forbids converting follow_user back to a foreign city's UTC offset
        self.assertIn('timezone_mode="follow_user"', CURRENT_TIME_MEANING)
        self.assertIn("同频陪伴", CURRENT_TIME_MEANING)
        self.assertIn("UTC", CURRENT_TIME_MEANING)

        # Calendar disabled -> current_local_time still honors follow_user
        settings["calendar_enabled"] = False
        prompt_clock = build_core_reply_prompt(application, group_ctx, native_input, at=now)
        clock_doc = json.loads(prompt_clock.perception_context)["current_local_time"]
        self.assertEqual(clock_doc["timezone"], "Asia/Shanghai")
        self.assertEqual(clock_doc["local_time"], "08:01")
        self.assertEqual(clock_doc["timezone_mode"], "follow_user")

        # Switching policy to role_city restores Europe/Berlin 01:01 without follow_user tag
        self._seed_timezone_policy(runtime, private_ctx, now, mode="role_city")
        settings["calendar_enabled"] = True
        prompt_city = build_core_reply_prompt(application, group_ctx, native_input, at=now)
        city_cal = json.loads(prompt_city.perception_context)["local_calendar_context"]
        self.assertEqual(city_cal["timezone"], "Europe/Berlin")
        self.assertEqual(city_cal["local_time"], "01:01")
        self.assertNotIn("timezone_mode", city_cal)

    def test_planning_slots_references_daily_outfit_and_patrol_honor_follow_user(self):
        runtime, private_ctx, _group_ctx, now = self._open_env()
        self._seed_timezone_policy(runtime, private_ctx, now, mode="follow_user")

        # 2026-12-03T18:30:00Z = 2026-12-04 02:30 Asia/Shanghai vs 2026-12-03 19:30 Europe/Berlin
        boundary_utc = datetime(2026, 12, 3, 18, 30, tzinfo=timezone.utc)

        # CalendarPlanning.opportunity produces Asia/Shanghai daily slot (not Europe/Berlin!)
        planner = CalendarPlanning.__new__(CalendarPlanning)
        planner.runtime = runtime
        planner.app = NS(role_state=NS(planning_settings_token=lambda _ctx: "tok123"))
        planner.attempted = lambda _ctx, _slot, automatic=False: False
        mode, slot, occ = planner.opportunity(
            private_ctx,
            {"schedule_simulation_mode": SCHEDULE_MODE_ORCHESTRATED, "planning_timezone": "Europe/Berlin"},
            boundary_utc,
        )
        self.assertEqual(mode, "daily")
        self.assertEqual(slot, "daily:Asia/Shanghai:2026-12-04:settings:tok123")
        self.assertIsNone(occ)

        # ReferenceManagement._local_date
        app = NS(
            runtime=runtime,
            messages=NS(timezone_name="Europe/Berlin"),
            perception_settings=NS(capture=lambda *_a: {"settings": {"calendar_timezone": "Europe/Berlin"}}),
            role_state=NS(settings=lambda *_a: ({"planning_timezone": "Europe/Berlin"}, "tok")),
        )
        self.assertEqual(ReferenceMaterialManagement._local_date(app, private_ctx, boundary_utc), "2026-12-04")

        # DailyOutfitPhotos._day
        outfit = DailyOutfitPhotos(runtime, weather_port=None)
        outfit.app = app
        day, zone, eff_settings = outfit._day(private_ctx, boundary_utc)
        self.assertEqual(day.isoformat(), "2026-12-04")
        self.assertEqual(zone.key, "Asia/Shanghai")
        self.assertEqual(eff_settings["planning_timezone"], "Asia/Shanghai")

        # humanized.patrol_due & patrol use Asia/Shanghai (02:30 < 04:00 -> False; 04:30 CST = 20:30Z -> True)
        patrol_settings = {
            "planning_timezone": "Europe/Berlin",
            "daily_state_patrol_enabled": True,
            "daily_state_patrol_time": "04:00",
            "daily_state_patrol_retention_days": 30,
        }
        self.assertFalse(humanized.patrol_due(runtime, private_ctx, settings=patrol_settings, now=boundary_utc))
        after_four_cst = datetime(2026, 12, 3, 20, 30, tzinfo=timezone.utc)  # 04:30 CST / 21:30 CET
        self.assertTrue(humanized.patrol_due(runtime, private_ctx, settings=patrol_settings, now=after_four_cst))
        fake_service = NS(
            runtime=runtime,
            read=lambda _ctx: {"state": "ready", "revision": 3, "values": {"conditions": []}, "expired_conditions": 0},
        )
        patrol_res = humanized.patrol(fake_service, private_ctx, settings=patrol_settings, now=after_four_cst)
        self.assertEqual(patrol_res["day"], "2026-12-04")
        self.assertEqual(patrol_res["entry"]["role_timezone"], "Asia/Shanghai")

    def test_planning_inputs_validate_honors_follow_user_timezone_override(self):
        from companion_v2.agenda.planning_config import DEFAULTS as PLANNING_DEFAULTS
        from companion_v2.agenda.planning_inputs import validate as validate_planning
        from companion_v2.execution.models import TaskError

        runtime, private_ctx, _group_ctx, now = self._open_env()
        self._seed_timezone_policy(runtime, private_ctx, now, mode="follow_user")

        raw_settings = {**PLANNING_DEFAULTS, "calendar_enabled": True, "planning_timezone": "Europe/Berlin"}
        effective_settings = {**raw_settings, "planning_timezone": "Asia/Shanghai"}
        instruction = "test-role-instruction"
        planner = NS(
            app=NS(
                runtime=runtime,
                calendar=NS(access=NS(check=lambda *_a, **_k: None, evidence=lambda *_a, **_k: None)),
                role_state=NS(settings=lambda _ctx: (raw_settings, "tok")),
                state_maintenance=NS(bindings={private_ctx.key: (private_ctx, instruction)}),
            ),
        )
        job = {
            "context": private_ctx,
            "instruction": instruction,
            "mode": "daily",
            "at": now,
            "end": now.replace(hour=23, minute=59),
            "settings": effective_settings,
            "sources": (),
        }
        # Must not falsely raise planning_settings_changed when follow_user overrides Europe/Berlin -> Asia/Shanghai
        validate_planning(planner, job, now, committed=True)

        # Switching timezone_mode to role_city mid-flight MUST trigger planning_settings_changed
        self._seed_timezone_policy(runtime, private_ctx, now, mode="role_city")
        with self.assertRaises(TaskError) as ctx_err:
            validate_planning(planner, job, now, committed=True)
        self.assertEqual(ctx_err.exception.code, "planning_settings_changed")

    def test_stale_pre_bedtime_state_suppressed_and_objective_sleep_progress_framed(self):
        # 08:01 CST after sleeping 00:23–08:23 CST with role_state frozen at 00:15:47 CST
        started_at = "2026-12-03T16:23:00+00:00"       # 00:23 CST
        planned_wake_at = "2026-12-04T00:23:00+00:00"  # 08:23 CST
        state_updated_at = "2026-12-03T16:15:47+00:00" # 00:15:47 CST (before bedtime!)
        observed_at = datetime(2026, 12, 4, 0, 1, tzinfo=timezone.utc)  # 08:01 CST

        raw_state = {
            "state": "ready",
            "revision": 12,
            "updated_at": state_updated_at,
            "values": {
                "energy": 42,
                "sleep": "醒着快十六个小时了，眼看就到平时睡觉的点，眼皮越来越沉，正犯着困",
                "sleep_level": "sleepy",
                "busy": "这会儿正窝在屋里放空，准备睡觉",
                "busy_level": "free",
                "presence": "准备休息中",
                "location": "公寓卧室",
                "mood": {"description": "安静放松", "baseline": 6, "joy": 6},
                "conditions": [],
            },
        }
        raw_sleep = {
            "state": "sleeping",
            "kind": "night",
            "started_at": started_at,
            "planned_wake_at": planned_wake_at,
            "interruptions": 0,
        }

        framed_state, framed_sleep = frame_active_sleep_state(raw_state, raw_sleep, at=observed_at)
        self.assertEqual(framed_sleep["slept_minutes"], 458)
        self.assertEqual(framed_sleep["minutes_until_wake"], 22)
        self.assertTrue(framed_sleep["pre_bedtime_state_stale"])
        self.assertIn("7小时38分钟", framed_sleep["sleep_progress_note"])
        self.assertIn("22分钟", framed_sleep["sleep_progress_note"])
        self.assertIn("绝非刚准备睡觉", framed_sleep["sleep_progress_note"])

        # Stale pre-bedtime prose (including stale mood.description) is suppressed while location & numeric mood axes stay intact
        self.assertIsNone(framed_state["values"]["sleep"])
        self.assertEqual(framed_state["values"]["sleep_level"], "rest")
        self.assertIsNone(framed_state["values"]["busy"])
        self.assertNotIn("busy_level", framed_state["values"])
        self.assertEqual(framed_state["values"]["presence"], "睡眠中")
        self.assertEqual(framed_state["values"]["location"], "公寓卧室")
        self.assertIsNone(framed_state["values"]["mood"]["description"])
        self.assertEqual(framed_state["values"]["mood"]["joy"], 6)

        # ConversationStateContext.instruction() + humanized.facets() frame waking-soon state cleanly
        simulation = {**framed_state, "sleep_execution": framed_sleep}
        materials = (
            ContextContribution(
                "role-state",
                "role.state",
                "role_state",
                ContributionState.READY,
                json.dumps({"simulation": simulation, "activities": {"items": []}, "observed_at": observed_at.isoformat()}),
            ),
            ContextContribution(
                "role-state-humanized",
                "role.state",
                "role_state_intensity",
                ContributionState.READY,
                json.dumps({"intensity": 80}),
            ),
        )
        rendered_instruction = ConversationStateContext.instruction(materials)
        self.assertIn("【当前睡眠进度】", rendered_instruction)
        self.assertIn("7小时38分钟", rendered_instruction)
        self.assertIn("22分钟", rendered_instruction)
        self.assertIn("切勿复述入睡前", rendered_instruction)
        self.assertNotIn("眼皮越来越沉", rendered_instruction)
        self.assertNotIn("正犯着困", rendered_instruction)

        facets = " ".join(humanized.facets(simulation, intensity=100))
        self.assertIn("正在休息", facets)
        self.assertIn("7小时38分钟", facets)
        self.assertIn("22分钟", facets)
        self.assertNotIn("正犯着困", facets)

    def test_fresh_during_sleep_state_preserves_prose_while_computing_progress(self):
        started_at = "2026-12-03T16:23:00+00:00"
        planned_wake_at = "2026-12-04T00:23:00+00:00"
        updated_after_sleep = "2026-12-03T20:00:00+00:00"
        observed_at = datetime(2026, 12, 3, 22, 23, tzinfo=timezone.utc)  # 6h slept, 2h left

        raw_state = {
            "state": "ready",
            "revision": 13,
            "updated_at": updated_after_sleep,
            "values": {
                "energy": 70,
                "sleep": "睡得很沉",
                "busy": "在梦里",
                "presence": "睡眠中",
                "conditions": [],
            },
        }
        raw_sleep = {
            "state": "sleeping",
            "started_at": started_at,
            "planned_wake_at": planned_wake_at,
        }
        framed_state, framed_sleep = frame_active_sleep_state(raw_state, raw_sleep, at=observed_at)
        self.assertEqual(framed_sleep["slept_minutes"], 360)
        self.assertEqual(framed_sleep["minutes_until_wake"], 120)
        self.assertNotIn("pre_bedtime_state_stale", framed_sleep)
        self.assertEqual(framed_state["values"]["sleep"], "睡得很沉")
        self.assertEqual(framed_state["values"]["busy"], "在梦里")

    def test_companion_v2_ast_purity_allows_required_lazy_host_adapters(self):
        root = Path(__file__).resolve().parent.parent / "companion_v2"
        checked_dirs = ("role_work", "conversation", "agenda", "references", "host", "proactive")
        allowed_lazy_adapters = {
            "astrbot_host.core_reply_perception",
            "astrbot_host.native_extensions.image_native.types",
        }
        violations = []
        for sub in checked_dirs:
            for path in sorted((root / sub).rglob("*.py")):
                tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
                for node in ast.walk(tree):
                    if isinstance(node, ast.Import):
                        for alias in node.names:
                            top = alias.name.split(".", 1)[0]
                            if top in ("astrbot", "astrbot_host") and alias.name not in allowed_lazy_adapters:
                                violations.append(f"{path}:{node.lineno}: import {alias.name}")
                    elif isinstance(node, ast.ImportFrom) and node.module:
                        top = node.module.split(".", 1)[0]
                        if top in ("astrbot", "astrbot_host") and node.module not in allowed_lazy_adapters:
                            violations.append(f"{path}:{node.lineno}: from {node.module}")
        self.assertEqual(violations, [], "companion_v2/ imports must stay within known lazy host adapters")

    def test_sleep_occurrence_lookback_aligns_with_grace_window_360m(self):
        from datetime import date
        from types import SimpleNamespace
        from companion_v2.role_work.life.scheduling import (
            project_sleep_occurrence,
            sleep_due_grace_minutes,
        )

        # Bedtime 00:30 +08, window=120m, sleep=480m => grace=360m (until 06:30 +08).
        # Restart / timezone switch back at 02:42 +08 (132m past 00:30) MUST catch up
        # tonight's sleep rather than skipping 39 hours to the next day.
        self.assertEqual(sleep_due_grace_minutes(window_minutes=120, sleep_minutes=480), 360)
        settings = {
            "sleep_timezone": "Asia/Shanghai",
            "sleep_time": "00:30",
            "sleep_variation_minutes": 0,
            "sleep_window_minutes": 120,
            "sleep_minutes": 480,
        }
        body_clock = SimpleNamespace(night_sleep_covered=lambda *a, **kw: False)
        now_utc = datetime(2026, 12, 7, 18, 42, tzinfo=timezone.utc)  # 2026-12-08 02:42 +08
        schedule_day, due = project_sleep_occurrence(body_clock, None, "role-owner-1", settings, now_utc)
        self.assertEqual(schedule_day, date(2026, 12, 8))
        self.assertEqual(due, datetime(2026, 12, 7, 16, 30, tzinfo=timezone.utc))

    def test_weekly_alarm_starts_uses_single_source_timezone_policy(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        from companion_v2.role_work.life.runtime import RoleLifeRuntime
        from companion_v2.role_work.life.timezone_policy import RoleTimezonePolicy

        routine = object.__new__(RoleLifeRuntime)
        routine.runtime = SimpleNamespace()
        weekly_json = '{"schema": "companion.weekly-schedule.v1", "entries": [{"weekday": 2, "start": "09:00", "end": "11:00", "title": "Piano Practice"}]}'
        raw_settings = {
            "calendar_enabled": True,
            "schedule_simulation_mode": "orchestrated",
            "planning_timezone": "Europe/Vienna",
            "planning_weekly_schedule": weekly_json,
            "planning_annual_calendars": "",
        }
        routine.app = SimpleNamespace(
            role_state=SimpleNamespace(settings=lambda _ctx: (raw_settings, None)),
        )
        policy = RoleTimezonePolicy(
            configured_mode="follow_user",
            effective_mode="follow_user",
            mode_explicit=True,
            user_timezone="Asia/Shanghai",
            configured_role_timezone="Europe/Vienna",
            effective_role_timezone="Asia/Shanghai",
            is_cross_timezone=False,
        )
        # Tuesday 2026-12-08 in Asia/Shanghai: 09:00 +08 == 01:00 UTC (NOT 08:00 UTC Vienna!)
        start = datetime(2026, 12, 7, 23, 0, tzinfo=timezone.utc)
        end = datetime(2026, 12, 8, 12, 0, tzinfo=timezone.utc)
        with patch(
            "companion_v2.role_work.life.timezone_policy.resolve_role_timezone_policy",
            return_value=policy,
        ), patch(
            "companion_v2.role_work.life.runtime.read_perception_values",
            return_value={"holiday_enabled": False, "holiday_country": "CN"},
        ):
            alarms = list(routine._weekly_alarm_starts(SimpleNamespace(), start, end))
        self.assertEqual(len(alarms), 1)
        self.assertEqual(alarms[0].astimezone(timezone.utc), datetime(2026, 12, 8, 1, 0, tzinfo=timezone.utc))

    def test_foreign_timezone_in_progress_plan_detected_and_state_stale_blocks_idle_skip(self):
        import json
        import tempfile
        from companion_v2.agenda.records import CalendarRecords
        from companion_v2.role_work.state.maintenance import StateMaintenance
        from companion_v2.storage.runtime import StorageRuntime

        with tempfile.TemporaryDirectory() as tmp:
            rt, ctx, _group_ctx, _now = _make_runtime_and_contexts(Path(tmp))
            try:
                records = CalendarRecords(rt, None)
                role_key = records.role_key(ctx)
                # Simulate an in-progress Vienna dinner plan: 02:00-02:50 +08 (18:00-18:50 UTC)
                plan_doc = {
                    "id": "planned-vienna-dinner",
                    "revision": 1,
                    "kind": "role_plan",
                    "state": "accepted",
                    "title": "冬夜热食晚餐",
                    "duration_minutes": 50,
                    "schedule": {
                        "frequency": "once",
                        "anchor": "2026-12-07T18:00:00+00:00",
                    },
                    "exceptions": [],
                    "sources": [],
                    "planning": {
                        "mode": "daily",
                        "slot": "daily:Europe/Vienna:2026-12-07:settings:abc",
                    },
                }
                with rt.transaction() as conn:
                    conn.execute(
                        "INSERT INTO calendar_records(owner_key, record_id, revision, record_json, updated_at) VALUES (?, ?, ?, ?, ?)",
                        (role_key, plan_doc["id"], 1, json.dumps(plan_doc, ensure_ascii=False), "2026-12-07T18:00:00Z"),
                    )
                now = datetime(2026, 12, 7, 18, 43, tzinfo=timezone.utc)  # 02:43 +08 (in progress!)
                foreign = records.in_progress_foreign_timezone_daily_plans(
                    ctx, at=now, effective_tz="Asia/Shanghai",
                )
                self.assertEqual([item["id"] for item in foreign], ["planned-vienna-dinner"])
                # Under Europe/Vienna itself, it is NOT foreign.
                same_tz = records.in_progress_foreign_timezone_daily_plans(
                    ctx, at=now, effective_tz="Europe/Vienna",
                )
                self.assertEqual(same_tz, ())

                plan_doc["schedule"]["timezone_name"] = "Asia/Shanghai"
                with rt.transaction() as conn:
                    conn.execute("UPDATE calendar_records SET record_json = ? WHERE owner_key = ? AND record_id = ?",
                                 (json.dumps(plan_doc, ensure_ascii=False), role_key, plan_doc["id"]))
                self.assertEqual(records.in_progress_foreign_timezone_daily_plans(
                    ctx, at=now, effective_tz="Asia/Shanghai",
                ), ())

                # Marking state_stale must prevent _idle_skip_reason from returning idle_no_change.
                maint = object.__new__(StateMaintenance)
                maint.closed = False
                maint.runtime = rt
                maint.app = None
                maint.tasks = NS(now=lambda: now)
                self.assertTrue(maint.mark_state_stale(ctx, reason="timezone_changed", at=now))
                self.assertIsNotNone(maint._read_state_stale(ctx))
                self.assertIsNone(maint._idle_skip_reason(ctx, {}, "tok", now))
                with rt.transaction() as conn:
                    maint._clear_state_stale(conn, ctx, through=now)
                self.assertIsNone(maint._read_state_stale(ctx))
            finally:
                rt.close()


if __name__ == "__main__":
    unittest.main()
