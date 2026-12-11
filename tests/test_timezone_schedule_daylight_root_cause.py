"""End-to-end regression suite for timezone policy, schedule invariants, daylight separation, and mode-switch cleanup (T1-T8)."""

from __future__ import annotations

from datetime import datetime, time, timedelta, timezone
import json
from pathlib import Path
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch
from zoneinfo import ZoneInfo

from astrbot_host.core_reply_context import build_core_reply_prompt
from astrbot_host.integration_registry import UnifiedCompanionExtensionAPI
from astrbot_host.memory_page_api import MemoryPageAPI
from astrbot_host.native_extensions.scheduled_authoring import ScheduledAuthoring
from companion_v2.agenda.models import Schedule
from companion_v2.agenda.planning import planning_profile
from companion_v2.agenda.planning_inputs import capture as capture_planning
from companion_v2.agenda.planning_output import parse_intervention, parse_output
from companion_v2.agenda.weather_material import (
    FOLLOW_USER_NIGHT_WEATHER_NOTE,
    planning_weather_material,
)
from companion_v2.configuration.management import DiaryAndRestManagement
from companion_v2.configuration.models import ConfigLayer, ConfigTarget
from companion_v2.configuration.registry import FieldRegistry
from companion_v2.conversation.media.quota import ImageQuotaGate
from companion_v2.conversation.perception_settings import (
    GROUP as PERCEPTION_GROUP,
    PerceptionConfigurationOwner,
    configuration_fields as perception_fields,
)
from companion_v2.conversation.recall_management import RecallManagement
from companion_v2.execution.models import TaskError, encode, require, stamp
from companion_v2.model_gateway.routing import configuration_fields as routing_fields
from companion_v2.proactive.calendar_events import CalendarContactEvents
from companion_v2.proactive.configuration import (
    GROUP as CONTACT_GROUP,
    ContactConfigurationOwner,
    configuration_fields as contact_fields,
)
from companion_v2.proactive.contact_models import ContactIntent
from companion_v2.agenda.planning_config import WeatherLocation
from companion_v2.proactive.external_materials import WeatherSnapshot
from companion_v2.proactive.models import EvidenceSnapshot, Opportunity, Thought, ThoughtKind
from companion_v2.proactive.persona_judge import (
    CROSS_TIMEZONE_JUDGE_INSTRUCTION,
    FOLLOW_USER_JUDGE_INSTRUCTION,
    judge_request,
)
from companion_v2.proactive.prompts import (
    CROSS_TIMEZONE_INSTRUCTION,
    FOLLOW_USER_TIMEZONE_INSTRUCTION,
    request_for as proactive_request_for,
)
from companion_v2.proactive.staged_prompts import plan_request_for, write_request_for
from companion_v2.proactive.weather_change_events import WeatherChangeContactEvents
from companion_v2.proactive.weather_events import WeatherContactEvents
from companion_v2.role_work.growth.progress import growth_progress_profile
from companion_v2.role_work.life.configuration import (
    GROUP as LIFE_GROUP,
    LifeConfigurationOwner,
    ROLE_SHARED_LIFE_FIELDS,
    configuration_fields as life_fields,
    migrate_life_timezone_to_role,
)
from companion_v2.role_work.life.timezone_policy import resolve_role_timezone_policy
from companion_v2.role_work.state.configuration import (
    GROUP as STATE_GROUP,
    StateConfigurationOwner,
    configuration_fields as state_fields,
)
from tests.test_management_access import NOW
from tests.test_role_state import StateFixture, calendar_data, state_data
from tests.test_role_tool_loop import answered


SHANGHAI = ZoneInfo("Asia/Shanghai")
VIENNA = ZoneInfo("Europe/Vienna")


def _write_cfg(owner, target, fields, changes, *, at):
    snap = owner.read(target, fields)
    owner.write(
        target,
        fields,
        changes=changes,
        reset=(),
        expected_revision=snap.revision,
        observed_at=at,
    )


def _plant_legacy_window_life_timezone(runtime, context, tz_name: str, *, at: datetime):
    """Plant a pre-migration window-layer role.life.timezone override directly into SQLite."""
    store = getattr(runtime, "configuration_store", runtime)
    window_target = ConfigTarget(
        context.scope.installation_id,
        ConfigLayer.WINDOW,
        context.role_binding.role,
        context.scope,
    )
    ts = stamp(at)
    with store.transaction() as conn:
        row = conn.execute(
            "SELECT revision FROM configuration_targets WHERE target_key = ?",
            (window_target.key,),
        ).fetchone()
        rev = (row["revision"] if row else 0) + 1
        conn.execute(
            "INSERT OR IGNORE INTO configuration_targets VALUES (?, ?, 0, ?)",
            (window_target.key, encode(window_target.document()), ts),
        )
        conn.execute(
            "INSERT OR REPLACE INTO configuration_values VALUES (?, ?, ?, ?)",
            (window_target.key, LIFE_GROUP + ".timezone", json.dumps(tz_name), rev),
        )
        conn.execute(
            "UPDATE configuration_targets SET revision = ?, updated_at = ? WHERE target_key = ?",
            (rev, ts, window_target.key),
        )
    return window_target


class TimezoneScheduleDaylightRootCauseTests(StateFixture, unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        super().setUp()
        self.profiles += (
            planning_profile("primary", max_output_tokens=200),
            growth_progress_profile("primary", max_output_tokens=100),
        )
        self.registry = FieldRegistry(version="tz-root-cause-tests", fields=routing_fields(self.profiles))
        self.instruction = "这是社区通用测试角色，喜欢在合理作息内练琴、阅读和散步。"

    async def _boot(self, *, at_utc: datetime):
        host, app, context, manager = self.setup_state()
        self.configure(
            manager,
            enabled=True,
            calendar_enabled=True,
            planning_enabled=True,
            planning_timezone="Europe/Vienna",
            planning_refine_minutes=30,
        )
        await self.start(host)
        self.grant(context.actor, context.scope, "role.life.run")
        self.grant(context.actor, context.scope, "role.life.read")
        self.grant(context.actor, context.scope, "role.state.maintain")
        self.grant(context.actor, context.scope, "calendar.read")
        self.grant(context.actor, context.scope, "calendar.write")
        self.clock.set(at_utc)
        app.state_maintenance.bind(context, self.instruction)
        app.calendar_planning.next_checks[context.key] = at_utc + timedelta(days=1)
        return app, context, manager

    def _seed_stale_vienna_everywhere(self, app, context, *, mode: str, at: datetime, sleep_enabled: bool = True):
        inst = context.scope.installation_id
        role = context.role_binding.role
        bot_id = context.scope.bot_id

        _write_cfg(
            ContactConfigurationOwner(app.runtime),
            ConfigTarget(inst, ConfigLayer.INSTALLATION),
            contact_fields(),
            {CONTACT_GROUP + ".quiet_timezone": "Asia/Shanghai"},
            at=at,
        )
        _write_cfg(
            LifeConfigurationOwner(app.runtime),
            ConfigTarget(inst, ConfigLayer.ROLE, role, bot_id=bot_id),
            life_fields(),
            {
                LIFE_GROUP + ".timezone_mode": mode,
                LIFE_GROUP + ".timezone": "Europe/Vienna",
                LIFE_GROUP + ".sleep_timezone": "Europe/Vienna",
                LIFE_GROUP + ".sleep_enabled": sleep_enabled,
                LIFE_GROUP + ".sleep_time": "00:30",
                LIFE_GROUP + ".sleep_minutes": 480,
                LIFE_GROUP + ".sleep_variation_minutes": 0,
            },
            at=at,
        )
        _plant_legacy_window_life_timezone(app.runtime, context, "Europe/Vienna", at=at)
        _write_cfg(
            StateConfigurationOwner(app.runtime),
            ConfigTarget(inst, ConfigLayer.ROLE, role, bot_id=bot_id),
            state_fields(),
            {STATE_GROUP + ".planning_timezone": "Europe/Vienna"},
            at=at,
        )
        _write_cfg(
            PerceptionConfigurationOwner(app.runtime),
            ConfigTarget(inst, ConfigLayer.ROLE, role, bot_id=bot_id),
            perception_fields(),
            {PERCEPTION_GROUP + ".calendar_timezone": "Europe/Vienna"},
            at=at,
        )

    async def test_t1_follow_user_overrides_stale_city_tz_in_all_four_fields_across_all_subsystems(self):
        # 2026-12-11 21:31 CST == 2026-12-11 13:31 UTC == 2026-12-11 14:31 CET (Vienna)
        boot_utc = datetime(2026, 12, 11, 13, 30, tzinfo=timezone.utc)
        at_utc = datetime(2026, 12, 11, 13, 31, tzinfo=timezone.utc)
        app, context, _manager = await self._boot(at_utc=boot_utc)
        self._seed_stale_vienna_everywhere(app, context, mode="follow_user", at=boot_utc)

        # 1. RoleBodyClock.sleep_settings() & read()
        sleep_cfg = app.role_state.body_clock.sleep_settings(context)
        self.assertEqual(sleep_cfg["sleep_timezone"], "Asia/Shanghai")
        self.assertEqual(sleep_cfg["timezone"], "Asia/Shanghai")
        self.assertEqual(sleep_cfg["timezone_mode"], "follow_user")

        routine = app.life_runtime.bind(context, self.instruction)
        sleep_act = routine.start_sleep("daily-sleep-2026-12-11", 480, sleep_kind="night")
        body_doc = app.role_state.body_clock.read(context, now=boot_utc)
        self.assertEqual(body_doc["timezone"], "Asia/Shanghai")
        self.clock.set(at_utc)
        routine.wake(sleep_act.activity_id, expected_revision=sleep_act.revision, operation_id="t1-wake")

        # 2. ScheduledAuthoring.plan_continuation() reserves writing slot in Asia/Shanghai
        authoring = ScheduledAuthoring(NS(application=app, access=None))
        authoring.ready = lambda _ctx, _window=None: True
        authoring.admit = lambda _ctx, _action: NS(service=NS(repository=NS(path=Path("."))))
        with patch("astrbot_host.native_extensions.scheduled_authoring.catalogue", return_value=[]):
            booked = authoring.plan_continuation(
                context,
                datetime(2026, 12, 11, 0, 5, tzinfo=SHANGHAI).astimezone(timezone.utc),
                app.role_state.settings(context)[0],
                {"items": [], "scan_truncated": False, "occurrences_truncated": False},
                sleep_plan=None,
            )
        self.assertIsNotNone(booked)
        writing_records = [
            item for item in app.calendar.inventory(context)["items"]
            if (item.get("planning") or {}).get("routine") == "writing"
        ]
        self.assertEqual(len(writing_records), 1)
        self.assertEqual(writing_records[0]["schedule"]["timezone_name"], "Asia/Shanghai")

        # 3. planning_inputs.capture() formats now/end in Asia/Shanghai (+08:00), never UTC or +01:00
        job = capture_planning(
            app.calendar_planning,
            context,
            self.instruction,
            "daily",
            "daily:Asia/Shanghai:2026-12-11:settings:t1",
            role_global=True,
        )
        mat = job["material"]
        self.assertTrue(mat["now"].endswith("+08:00"), mat["now"])
        self.assertTrue(mat["end"].endswith("+08:00"), mat["end"])
        self.assertEqual(mat["timezone"], "Asia/Shanghai")
        self.assertEqual(mat["timezone_mode"], "follow_user")
        self.assertEqual(mat["user_timezone"], "Asia/Shanghai")
        self.assertEqual(mat["sleep_schedule"]["timezone"], "Asia/Shanghai")
        self.assertNotIn("Europe/Vienna", json.dumps(mat, ensure_ascii=False))
        self.assertNotIn("+01:00", json.dumps(mat, ensure_ascii=False))

        # 4. StateMaintenance.generate() uses effective_role_timezone (Asia/Shanghai) in now_schedule & rule
        captured_prompts = []

        async def fake_state_model(envelope):
            captured_prompts.append(envelope.original)
            return answered(encode(state_data(
                energy=65,
                sleep="晚上精神还好",
                busy="在屋里休息",
                hunger="吃过晚饭了",
                health="状态正常",
                location="客厅",
                mood="夜里安静放松",
            )))

        self.model_behavior = fake_state_model
        res = await app.state_maintenance.run(context, self.instruction, "t1-state-run")
        self.assertEqual(res["state"], "succeeded", res)
        self.assertTrue(captured_prompts)
        basis_mat = next(m for m in captured_prompts[-1].context.materials if m.purpose == "maintenance_basis")
        basis_doc = json.loads(basis_mat.payload)
        self.assertEqual(basis_doc["timezone_mode"], "follow_user")
        self.assertEqual(basis_doc["effective_timezone"], "Asia/Shanghai")
        self.assertFalse(basis_doc["is_cross_timezone"])
        self.assertTrue(basis_doc["now_schedule"]["now_local"].endswith("+08:00"))
        self.assertEqual(basis_doc["now_schedule"]["timezone"], "Asia/Shanghai")
        self.assertEqual(basis_doc["sleep_schedule"]["timezone"], "Asia/Shanghai")
        self.assertIn("同频陪伴模式", captured_prompts[-1].user_instruction)

        # 5. Proactive CalendarContactEvents projects a legacy Europe/Vienna record into Asia/Shanghai (+08:00)
        stale_vienna_start = datetime(2026, 12, 11, 14, 0, tzinfo=VIENNA)  # == 21:00+08:00
        app.calendar.command(
            context,
            identifier="legacy-vienna-plan",
            action="create",
            expected_revision=0,
            operation_key="seed-legacy-vienna-plan",
            data=calendar_data(
                title="旧时区日程",
                detail="测试投影",
                schedule=json.loads(encode(Schedule(stale_vienna_start, "Europe/Vienna"))),
                duration_minutes=30,
            ),
            sources=(),
            planning={"mode": "routine", "routine": "writing"},
        )
        stale_record = app.calendar.read(context, "legacy-vienna-plan")
        cal_events = CalendarContactEvents(app.proactive, app.calendar)
        try:
            ref = cal_events._project(
                context, stale_record, 0, stale_vienna_start.astimezone(timezone.utc), at_utc,
                phase="role_plan_finished",
            )
            row = app.runtime.read_one(
                "SELECT payload_json FROM sources WHERE source_id = ?",
                (ref.source_id,),
            )
            self.assertIsNotNone(row)
            ev_payload = json.loads(json.loads(row["payload_json"]))
            self.assertEqual(ev_payload["timezone"], "Asia/Shanghai")
            self.assertEqual(ev_payload["local_start"], "2026-12-11T21:00:00+08:00")
            self.assertEqual(ev_payload["local_end"], "2026-12-11T21:30:00+08:00")
            validated = app.proactive.sources.validate_reference_for_audience(
                ref, recipient=context.actor.subject, observed_at=at_utc,
            )
            self.assertTrue(validated.is_success, validated)
        finally:
            cal_events.close()

        # 6. Proactive prompts, staged prompts & judge always emit timezone_mode="follow_user" + night guardrail
        tz_policy = resolve_role_timezone_policy(app.runtime, context)
        opp = Opportunity("opp-t1", context.scope, at_utc, at_utc + timedelta(minutes=30))
        thought = Thought("th-t1", opp, ThoughtKind.CONVERSATION, "随口聊聊", EvidenceSnapshot(context.scope, at_utc, ()), 0.9)
        proactive_job = NS(
            intent=ContactIntent("chat", thought),
            context=context,
            role_instruction=self.instruction,
            administrator_test=False,
            automatic_origin={},
            diagnostic_origin={},
            interaction=None,
            plan={"decision": "send", "angle": "聊夜里休息", "facts": ["晚上"], "avoid": []},
        )
        prefs = require(app.proactive.preferences.read(context, observed_at=at_utc))
        req = proactive_request_for(proactive_job, (), prefs, role_timezone_policy=tz_policy)
        intent_doc = json.loads(req.context.materials[0].payload)
        self.assertEqual(intent_doc["timezone_mode"], "follow_user")
        self.assertIn(FOLLOW_USER_TIMEZONE_INSTRUCTION, req.user_instruction)
        self.assertNotIn(CROSS_TIMEZONE_INSTRUCTION, req.user_instruction)

        plan_req = plan_request_for(req, proactive_job, (), preferences=prefs)
        write_req = write_request_for(
            req, proactive_job, (), prefs,
            reactions_available=False, voice_available=False, poke_available=False, extra_instruction="",
        )
        self.assertIn(FOLLOW_USER_TIMEZONE_INSTRUCTION, plan_req.user_instruction)
        self.assertIn(FOLLOW_USER_TIMEZONE_INSTRUCTION, write_req.user_instruction)

        judge_req = judge_request({
            "context": context,
            "purpose": "chat",
            "body": "晚风好凉",
            "at": stamp(at_utc),
            "note": "",
            "confidence": 0.9,
            "role_instruction": self.instruction,
            "observed_at": at_utc,
            "local": {"timezone": "Asia/Shanghai", "local_time": "21:31", "period": "晚上"},
            "cause_id": "cause-t1",
            "timezone_mode": "follow_user",
        })
        judge_draft = json.loads(judge_req.context.materials[0].payload)
        self.assertEqual(judge_draft["timezone_mode"], "follow_user")
        self.assertIn(FOLLOW_USER_JUDGE_INSTRUCTION, judge_req.user_instruction)

        # 7. Secondary bypasses: core_reply_context pin_day, memory_page_api, RecallManagement, ImageQuotaGate, integration_registry
        # At 2026-12-12 00:30 CST (== 2026-12-11 17:30 CET), Asia/Shanghai is Dec 12 while Vienna is still Dec 11!
        midnight_cst_utc = datetime(2026, 12, 11, 16, 30, tzinfo=timezone.utc)
        self.clock.set(midnight_cst_utc)
        quota_gate = ImageQuotaGate(app.messages)
        self.assertEqual(
            quota_gate._day_start(midnight_cst_utc, context),
            datetime(2026, 12, 11, 16, 0, tzinfo=timezone.utc),  # 2026-12-12 00:00 +08:00
        )

        recall_mgr = RecallManagement(app, context)
        self.assertEqual(recall_mgr._settings()["timezone"], "Asia/Shanghai")

        mem_api = MemoryPageAPI(NS(
            session=NS(application=app, profile=NS(target=context)),
            last_session=None,
            timezone_name="Europe/Vienna",
        ))
        self.assertEqual(mem_api._resolve_timezone(app.runtime).key, "Asia/Shanghai")
        # Even without active session (DB fallback path), memory_page_api honors follow_user quiet_timezone
        mem_api_fallback = MemoryPageAPI(NS(session=None, last_session=None, timezone_name="Europe/Vienna"))
        self.assertEqual(mem_api_fallback._resolve_timezone(app.runtime).key, "Asia/Shanghai")

        fallback_policy = UnifiedCompanionExtensionAPI._fallback_timezone_policy_document(app.runtime, context)
        self.assertEqual(fallback_policy["timezone_mode"], "follow_user")
        self.assertEqual(fallback_policy["effective_role_timezone"], "Asia/Shanghai")
        self.assertFalse(fallback_policy["is_cross_timezone"])

        # core_reply_context pin_day uses Asia/Shanghai (2026-12-12), NOT Vienna (2026-12-11)
        pin_calls = []

        class _SpyPinCache:
            def has_non_empty_pin(self, *, local_day, **_k):
                pin_calls.append(local_day)
                return False

            def pin_empty_sentinel(self, *, local_day, **_k):
                pin_calls.append(local_day)

            def get_or_pin(self, *, local_day, loader, **_k):
                pin_calls.append(local_day)
                return loader()

            def evict(self, *_a, **_k):
                pass

        old_pin_cache = getattr(app, "_daily_pin_cache", None)
        app._daily_pin_cache = _SpyPinCache()
        try:
            build_core_reply_prompt(app, context, NS(text="你好", event_id="ev-midnight"), at=midnight_cst_utc)
        finally:
            app._daily_pin_cache = old_pin_cache
        self.assertTrue(pin_calls)
        self.assertTrue(all(day == "2026-12-12" for day in pin_calls), pin_calls)

    async def test_t2_daily_planner_and_intervention_reject_foreign_timezone_offset(self):
        at_utc = datetime(2026, 12, 11, 2, 0, tzinfo=timezone.utc)  # 10:00+08:00
        end_utc = datetime(2026, 12, 11, 16, 0, tzinfo=timezone.utc)  # 24:00+08:00
        job = {
            "mode": "daily",
            "slot": "daily:Asia/Shanghai:2026-12-11",
            "at": at_utc,
            "end": end_utc,
            "settings": {"planning_timezone": "Asia/Shanghai", "planning_max_items": 8},
            "goal_refs": {},
            "calendar_refs": {},
            "existing": [],
            "occupied_intervals": (),
        }
        # Mixed batch: +01:00 rejected with wrong_timezone_offset, +08:00 accepted
        mixed = json.dumps({
            "items": [
                {"title": "异地偏移项", "start": "2026-12-11T14:00:00+01:00", "minutes": 45, "detail": "错偏移"},
                {"title": "本地练琴", "start": "2026-12-11T15:00:00+08:00", "minutes": 60, "detail": "正确偏移"},
            ]
        }, ensure_ascii=False)
        accepted, rejected = parse_output(mixed, job)
        self.assertEqual([ev["title"] for ev, _ in accepted], ["本地练琴"])
        self.assertEqual(len(rejected), 1)
        self.assertEqual(rejected[0]["code"], "wrong_timezone_offset")
        self.assertEqual(rejected[0]["expected_timezone"], "Asia/Shanghai")
        self.assertEqual(rejected[0]["expected_offset"], "+08:00")

        # All-foreign batch raises planning_output_invalid with +08:00 feedback for retry
        all_foreign = json.dumps({
            "items": [
                {"title": "异地偏移项", "start": "2026-12-11T14:00:00+01:00", "minutes": 45, "detail": "错偏移"},
            ]
        }, ensure_ascii=False)
        with self.assertRaises(TaskError) as err_ctx:
            parse_output(all_foreign, job)
        self.assertEqual(err_ctx.exception.code, "planning_output_invalid")
        self.assertIn("wrong_timezone_offset", str(err_ctx.exception))
        self.assertIn("+08:00", str(err_ctx.exception))

        # End-to-end validation retry surfaces +08:00 feedback and recovers on attempt 2
        app, context, _manager = await self._boot(at_utc=at_utc)
        self._seed_stale_vienna_everywhere(app, context, mode="follow_user", at=at_utc, sleep_enabled=False)
        seen_prompts = []

        async def retry_model(envelope):
            seen_prompts.append(envelope.original.user_instruction)
            if len(seen_prompts) == 1:
                return answered(all_foreign)
            return answered(json.dumps({
                "items": [
                    {"title": "午后阅读", "start": "2026-12-11T15:00:00+08:00", "minutes": 45, "detail": "在窗边看书"},
                ]
            }, ensure_ascii=False))

        self.model_behavior = retry_model
        report = await app.calendar_planning.run(
            context, self.instruction, mode="daily", slot="daily:Asia/Shanghai:2026-12-11:t2", manual=True,
        )
        self.assertEqual(report["state"], "succeeded", report)
        self.assertEqual(len(seen_prompts), 2)
        self.assertIn("+08:00", seen_prompts[1])
        self.assertIn("wrong_timezone_offset", seen_prompts[1])

    async def test_t3_midnight_daily_planner_blocks_scheduled_sleep_overlap_when_awake(self):
        # 2026-12-11 00:02 CST (before 00:30 bedtime -> state is still awake, active_sleep_window is None)
        at_utc = datetime(2026, 12, 10, 16, 2, tzinfo=timezone.utc)
        app, context, _manager = await self._boot(at_utc=at_utc)
        self._seed_stale_vienna_everywhere(app, context, mode="follow_user", at=at_utc, sleep_enabled=True)

        job = capture_planning(
            app.calendar_planning,
            context,
            self.instruction,
            "daily",
            "daily:Asia/Shanghai:2026-12-11:t3",
            role_global=True,
        )
        self.assertIsNone(job["active_sleep_window"])
        self.assertEqual(len(job["scheduled_sleep_windows"]), 1)
        s_start, s_end = job["scheduled_sleep_windows"][0]
        self.assertEqual(s_start.astimezone(SHANGHAI), datetime(2026, 12, 11, 0, 30, tzinfo=SHANGHAI))
        self.assertEqual(s_end.astimezone(SHANGHAI), datetime(2026, 12, 11, 8, 30, tzinfo=SHANGHAI))
        self.assertEqual(job["material"]["sleep_schedule"]["next_sleep_start"], "2026-12-11T00:30:00+08:00")
        self.assertEqual(job["material"]["sleep_schedule"]["next_sleep_end"], "2026-12-11T08:30:00+08:00")

        payload = json.dumps({
            "items": [
                {"title": "跨入睡眠前段", "start": "2026-12-11T00:10:00+08:00", "minutes": 40, "detail": "应被拦截"},
                {"title": "凌晨冲突项", "start": "2026-12-11T01:00:00+08:00", "minutes": 60, "detail": "应被拦截"},
                {"title": "清晨冲突项", "start": "2026-12-11T07:20:00+08:00", "minutes": 250, "detail": "应被拦截"},
                {"title": "醒后早餐练琴", "start": "2026-12-11T09:00:00+08:00", "minutes": 90, "detail": "正常安排"},
            ]
        }, ensure_ascii=False)
        accepted, rejected = parse_output(payload, job)
        self.assertEqual([ev["title"] for ev, _ in accepted], ["醒后早餐练琴"])
        self.assertEqual(
            list(rejected),
            [
                {"index": 0, "code": "overlaps_sleep"},
                {"index": 1, "code": "overlaps_sleep"},
                {"index": 2, "code": "overlaps_sleep"},
            ],
        )

        # Edge case: after early wake (sleep already completed 00:25-07:40), 08:00 breakfast MUST be allowed
        routine = app.life_runtime.bind(context, self.instruction)
        self.clock.set(datetime(2026, 12, 11, 0, 25, tzinfo=SHANGHAI).astimezone(timezone.utc))
        sleep_act = routine.start_sleep("daily-sleep-2026-12-11", 480, sleep_kind="night")
        self.clock.set(datetime(2026, 12, 11, 7, 40, tzinfo=SHANGHAI).astimezone(timezone.utc))
        routine.wake(sleep_act.activity_id, expected_revision=sleep_act.revision, operation_id="early-wake")
        self.clock.set(datetime(2026, 12, 11, 7, 50, tzinfo=SHANGHAI).astimezone(timezone.utc))
        morning_job = capture_planning(
            app.calendar_planning, context, self.instruction, "daily", "daily:Asia/Shanghai:2026-12-11:t3-after-wake",
            role_global=True,
        )
        self.assertEqual(morning_job["scheduled_sleep_windows"], ())
        ok_items, ok_rej = parse_output(json.dumps({
            "items": [{"title": "早起早餐", "start": "2026-12-11T08:00:00+08:00", "minutes": 30, "detail": "热豆浆"}]
        }, ensure_ascii=False), morning_job)
        self.assertEqual(len(ok_items), 1)
        self.assertEqual(ok_rej, ())

    def test_t4_intervention_rejects_overlapping_create_and_move_unless_conflict_freed(self):
        at = datetime(2026, 12, 11, 10, 29, tzinfo=SHANGHAI)
        end = datetime(2026, 12, 12, 10, 29, tzinfo=SHANGHAI)
        plan_start = datetime(2026, 12, 11, 16, 45, tzinfo=SHANGHAI)
        plan_end = datetime(2026, 12, 11, 19, 15, tzinfo=SHANGHAI)
        existing_plan = {
            "id": "plan-piano",
            "revision": 1,
            "kind": "role_plan",
            "state": "accepted",
            "title": "活动指尖慢抠弱音",
            "schedule": json.loads(encode(Schedule(plan_start, "Asia/Shanghai"))),
            "duration_minutes": 150,
            "exceptions": {},
        }
        job = {
            "mode": "intervention",
            "slot": "intervention:t4",
            "at": at.astimezone(timezone.utc),
            "end": end.astimezone(timezone.utc),
            "settings": {"planning_timezone": "Asia/Shanghai", "planning_max_items": 8},
            "material": {"calendar": [existing_plan]},
            "calendar_refs": {"plan-piano": {"id": "plan-piano", "revision": 1}},
            "occupied_intervals": ((plan_start.astimezone(timezone.utc), plan_end.astimezone(timezone.utc)),),
            "occupied_occurrences": ({
                "id": "plan-piano",
                "sequence": 0,
                "title": "活动指尖慢抠弱音",
                "start": plan_start.astimezone(timezone.utc),
                "end": plan_end.astimezone(timezone.utc),
            },),
            "scheduled_sleep_windows": ((
                datetime(2026, 12, 12, 0, 30, tzinfo=SHANGHAI).astimezone(timezone.utc),
                datetime(2026, 12, 12, 8, 30, tzinfo=SHANGHAI).astimezone(timezone.utc),
            ),),
        }

        # 1. Overlapping create alone is rejected with overlapping_plan
        with self.assertRaises(TaskError) as err_ctx:
            parse_intervention({
                "changes": [{
                    "action": "create",
                    "title": "下午收琴后听音乐",
                    "start": "2026-12-11T17:45:00+08:00",
                    "minutes": 50,
                    "detail": "泡杯茶听唱片",
                }]
            }, job)
        self.assertIn("overlapping_plan", str(err_ctx.exception))

        # 2. Foreign offset create is rejected with wrong_timezone_offset (+08:00)
        with self.assertRaises(TaskError) as tz_err:
            parse_intervention({
                "changes": [{
                    "action": "create",
                    "title": "异地偏移安排",
                    "start": "2026-12-11T14:00:00+01:00",
                    "minutes": 30,
                    "detail": "测试",
                }]
            }, job)
        self.assertIn("wrong_timezone_offset", str(tz_err.exception))
        self.assertIn("+08:00", str(tz_err.exception))

        # 3. Create overlapping scheduled sleep is rejected with overlaps_sleep
        with self.assertRaises(TaskError) as sleep_err:
            parse_intervention({
                "changes": [{
                    "action": "create",
                    "title": "深夜加练",
                    "start": "2026-12-12T02:00:00+08:00",
                    "minutes": 45,
                    "detail": "熬夜",
                }]
            }, job)
        self.assertIn("overlaps_sleep", str(sleep_err.exception))

        # 4. Same batch cancels the conflicting plan (even listed AFTER create) -> SUCCEEDS!
        accepted_cancel, rej_cancel = parse_intervention({
            "changes": [
                {
                    "action": "create",
                    "title": "下午收琴后听音乐",
                    "start": "2026-12-11T17:45:00+08:00",
                    "minutes": 50,
                    "detail": "泡杯茶听唱片",
                },
                {"action": "cancel", "id": "plan-piano", "revision": 1},
            ]
        }, job)
        self.assertEqual(rej_cancel, ())
        self.assertEqual(len(accepted_cancel), 2)

        # 5. Same batch moves conflicting plan to 13:00-15:30 and creates 17:45-18:35 -> SUCCEEDS!
        accepted_move, rej_move = parse_intervention({
            "changes": [
                {
                    "action": "move",
                    "id": "plan-piano",
                    "revision": 1,
                    "sequence": 0,
                    "start": "2026-12-11T13:00:00+08:00",
                },
                {
                    "action": "create",
                    "title": "下午收琴后听音乐",
                    "start": "2026-12-11T17:45:00+08:00",
                    "minutes": 50,
                    "detail": "泡杯茶听唱片",
                },
            ]
        }, job)
        self.assertEqual(rej_move, ())
        self.assertEqual(len(accepted_move), 2)

        # A rejected move still occupies its original slot.
        with self.assertRaisesRegex(TaskError, "overlapping_plan"):
            parse_intervention({"changes": [
                {"action": "move", "id": "plan-piano", "revision": 1,
                 "sequence": 0, "start": "2026-12-12T02:00:00+08:00"},
                {"action": "create", "title": "泡茶", "start": "2026-12-11T17:45:00+08:00",
                 "minutes": 30, "detail": "泡一壶茶"},
            ]}, job)

    async def test_t5_remote_sunny_weather_at_night_in_follow_user_separates_meteorology_and_solar_daylight(self):
        location = WeatherLocation("维也纳", 48.20849, 16.37208)
        obs_vienna = datetime(2026, 12, 11, 14, 16, tzinfo=VIENNA)  # 21:16+08:00
        snapshot = WeatherSnapshot("qweather", "维也纳", obs_vienna, 5.0, "晴", 62, 14.0, (), weather_code=0)
        at_night = datetime(2026, 12, 11, 21, 30, tzinfo=SHANGHAI)

        # Nighttime in follow_user: converted to +08:00 + local_daylight=night + 晴夜 + guardrail note
        night_mat = planning_weather_material(
            snapshot, location, at_night, effective_tz="Asia/Shanghai", timezone_mode="follow_user",
        )
        self.assertIsNotNone(night_mat)
        self.assertEqual(night_mat["observed_at"], "2026-12-11T21:16:00+08:00")
        self.assertTrue(night_mat["valid_until"].endswith("+08:00"))
        self.assertEqual(night_mat["local_daylight"], "night")
        self.assertEqual(night_mat["sky_at_local_time"], "晴夜")
        self.assertEqual(night_mat["weather_scope_note"], FOLLOW_USER_NIGHT_WEATHER_NOTE)

        # Daytime in follow_user: converted to +08:00, NO night guardrail
        obs_day = datetime(2026, 12, 11, 7, 16, tzinfo=VIENNA)  # 14:16+08:00
        day_snap = WeatherSnapshot("qweather", "维也纳", obs_day, 5.0, "晴", 62, 14.0, (), weather_code=0)
        day_mat = planning_weather_material(
            day_snap, location, datetime(2026, 12, 11, 14, 30, tzinfo=SHANGHAI),
            effective_tz="Asia/Shanghai", timezone_mode="follow_user",
        )
        self.assertEqual(day_mat["observed_at"], "2026-12-11T14:16:00+08:00")
        self.assertNotIn("local_daylight", day_mat)
        self.assertNotIn("weather_scope_note", day_mat)

        # role_city mode keeps +01:00 and NO night guardrail during Vienna afternoon
        city_mat = planning_weather_material(
            snapshot, location, at_night, effective_tz="Europe/Vienna", timezone_mode="role_city",
        )
        self.assertEqual(city_mat["observed_at"], "2026-12-11T14:16:00+01:00")
        self.assertNotIn("local_daylight", city_mat)

        # WeatherContactEvents.prepare() + _validate_source() round-trip with follow_user night weather
        at_utc = at_night.astimezone(timezone.utc)
        app, context, manager = await self._boot(at_utc=at_utc)
        self._seed_stale_vienna_everywhere(app, context, mode="follow_user", at=at_utc)
        self.configure(
            manager,
            planning_weather_enabled=True,
            planning_weather_location=json.dumps({"name": "维也纳", "latitude": 48.20849, "longitude": 16.37208}, ensure_ascii=False),
        )
        _write_cfg(
            ContactConfigurationOwner(app.runtime),
            ConfigTarget(context.scope.installation_id, ConfigLayer.INSTALLATION),
            contact_fields(),
            {
                CONTACT_GROUP + ".enabled": True,
                CONTACT_GROUP + ".automatic_enabled": True,
                CONTACT_GROUP + ".weather_checkin_enabled": True,
                CONTACT_GROUP + ".weather_checkin_time": "21:15",
                CONTACT_GROUP + ".quiet_timezone": "Asia/Shanghai",
            },
            at=at_utc,
        )

        class _FakeWeatherPort:
            provider = "qweather"

            async def fetch(self, _loc):
                return snapshot

        weather_events = WeatherContactEvents(app.proactive, app.role_state, _FakeWeatherPort())
        try:
            prefs = require(app.proactive.preferences.read(context, observed_at=at_utc))
            selected = weather_events.select(context, prefs, at_utc)
            self.assertIsNotNone(selected)
            prepared = await weather_events.prepare(context, selected[1])
            self.assertIsNotNone(prepared)
            source_ref_obj = prepared[1][0].thought.evidence.sources[0]
            row = app.runtime.read_one(
                "SELECT payload_json FROM sources WHERE source_id = ?",
                (source_ref_obj.source_id,),
            )
            self.assertIsNotNone(row)
            body = json.loads(json.loads(row["payload_json"]))
            self.assertEqual(body["observed_at"], "2026-12-11T21:16:00+08:00")
            self.assertEqual(body["local_daylight"], "night")
            self.assertEqual(body["sky_at_local_time"], "晴夜")
            # Source validation passes cleanly with the same follow_user policy
            validated = app.proactive.sources.validate_reference_for_audience(
                source_ref_obj, recipient=context.actor.subject, observed_at=at_utc,
            )
            self.assertTrue(validated.is_success, validated)
        finally:
            weather_events.close()

    async def test_t6_role_city_mode_regression_preserves_city_timezone_and_cross_tz_framing(self):
        at_utc = datetime(2026, 12, 11, 13, 31, tzinfo=timezone.utc)  # 21:31 CST / 14:31 CET
        app, context, _manager = await self._boot(at_utc=at_utc)
        self._seed_stale_vienna_everywhere(app, context, mode="role_city", at=at_utc)

        tz_policy = resolve_role_timezone_policy(app.runtime, context)
        self.assertEqual(tz_policy.effective_mode, "role_city")
        self.assertEqual(tz_policy.effective_role_timezone, "Europe/Vienna")
        self.assertTrue(tz_policy.is_cross_timezone)

        sleep_cfg = app.role_state.body_clock.sleep_settings(context)
        self.assertEqual(sleep_cfg["sleep_timezone"], "Europe/Vienna")

        job = capture_planning(
            app.calendar_planning, context, self.instruction, "daily",
            "daily:Europe/Vienna:2026-12-11:t6", role_global=True,
        )
        self.assertTrue(job["material"]["now"].endswith("+01:00"))
        self.assertEqual(job["material"]["timezone"], "Europe/Vienna")
        self.assertEqual(job["material"]["timezone_mode"], "role_city")

        opp = Opportunity("opp-t6", context.scope, at_utc, at_utc + timedelta(minutes=30))
        thought = Thought("th-t6", opp, ThoughtKind.CONVERSATION, "下午好", EvidenceSnapshot(context.scope, at_utc, ()), 0.9)
        proactive_job = NS(
            intent=ContactIntent("chat", thought),
            context=context,
            role_instruction=self.instruction,
            administrator_test=False,
            automatic_origin={},
            diagnostic_origin={},
            interaction=None,
        )
        prefs = require(app.proactive.preferences.read(context, observed_at=at_utc))
        req = proactive_request_for(proactive_job, (), prefs, role_timezone_policy=tz_policy)
        intent_doc = json.loads(req.context.materials[0].payload)
        self.assertEqual(intent_doc["timezone_mode"], "role_city")
        self.assertEqual(intent_doc["role_timezone"], "Europe/Vienna")
        self.assertIn(CROSS_TIMEZONE_INSTRUCTION, req.user_instruction)
        self.assertNotIn(FOLLOW_USER_TIMEZONE_INSTRUCTION, req.user_instruction)

        judge_req = judge_request({
            "context": context,
            "purpose": "chat",
            "body": "维也纳下午晴朗",
            "at": stamp(at_utc),
            "note": "",
            "confidence": 0.9,
            "role_instruction": self.instruction,
            "observed_at": at_utc,
            "local": {"timezone": "Asia/Shanghai", "local_time": "21:31", "period": "晚上"},
            "role_local": {
                "timezone": "Europe/Vienna",
                "local_now": "2026-12-11T14:31:00+01:00",
                "local_date": "2026-12-11",
                "local_time": "14:31",
                "weekday": "星期五",
                "period": "下午",
            },
            "cause_id": "cause-t6",
            "timezone_mode": "role_city",
        })
        self.assertIn(CROSS_TIMEZONE_JUDGE_INSTRUCTION, judge_req.user_instruction)

        fallback_policy = UnifiedCompanionExtensionAPI._fallback_timezone_policy_document(app.runtime, context)
        self.assertEqual(fallback_policy["timezone_mode"], "role_city")
        self.assertEqual(fallback_policy["effective_role_timezone"], "Europe/Vienna")
        self.assertTrue(fallback_policy["is_cross_timezone"])

    async def test_t7_life_timezone_role_scoped_and_idempotent_window_override_migration(self):
        at_utc = datetime(2026, 12, 11, 13, 31, tzinfo=timezone.utc)
        app, context, _manager = await self._boot(at_utc=at_utc)
        self.assertIn("timezone", ROLE_SHARED_LIFE_FIELDS)

        # Plant ONLY a legacy window override (no role-layer role.life.timezone yet)
        _plant_legacy_window_life_timezone(app.runtime, context, "Europe/Vienna", at=at_utc)
        _write_cfg(
            LifeConfigurationOwner(app.runtime),
            ConfigTarget(context.scope.installation_id, ConfigLayer.ROLE, context.role_binding.role, bot_id=context.scope.bot_id),
            life_fields(),
            {LIFE_GROUP + ".timezone_mode": "follow_user"},
            at=at_utc,
        )

        self.assertEqual(migrate_life_timezone_to_role(app.runtime), 1)
        self.assertEqual(migrate_life_timezone_to_role(app.runtime), 0)
        self.assertIsNotNone(app.runtime.configuration_store.read_one(
            "SELECT 1 FROM configuration_values WHERE target_key = ? AND field_id = ?",
            (ConfigTarget(context.scope.installation_id, ConfigLayer.WINDOW,
                          context.role_binding.role, context.scope).key, LIFE_GROUP + ".timezone"),
        ))

        # Dashboard status exposes timezone as role-writable, zero window override, and includes timezone_policy
        editor = DiaryAndRestManagement(app, context)
        status = editor.status(self.core).unwrap()
        self.assertEqual(status["fields"]["timezone"]["write_layer"], "role")
        self.assertNotIn("timezone", status["window_override_fields"])
        self.assertEqual(status["settings"]["timezone"], "Europe/Vienna")
        self.assertEqual(status["timezone_policy"]["timezone_mode"], "follow_user")
        self.assertEqual(status["timezone_policy"]["effective_role_timezone"], "Asia/Shanghai")

    async def test_t8_mode_switch_cancels_foreign_daily_and_routine_plans_marks_state_stale_and_refreshes_runtime(self):
        at_utc = datetime(2026, 12, 11, 6, 0, tzinfo=timezone.utc)  # 14:00+08:00 / 07:00+01:00
        app, context, _manager = await self._boot(at_utc=at_utc)
        self._seed_stale_vienna_everywhere(app, context, mode="role_city", at=at_utc, sleep_enabled=True)

        # Bind & refresh RoleLifeRuntime under role_city (Europe/Vienna)
        routine = app.life_runtime.bind(context, self.instruction)
        routine.refresh()
        self.assertEqual(routine._effective_tz_key, ("role_city", "Europe/Vienna"))

        # Seed: (1) in-progress Vienna daily plan, (2) upcoming Vienna daily plan,
        # (3) upcoming Vienna routine (writing) slot, (4) human-edited plan (must survive!)
        app.calendar.command(
            context,
            identifier="vienna-in-progress",
            action="create",
            expected_revision=0,
            operation_key="seed-vienna-1",
            data=calendar_data(
                title="维也纳进行中日程",
                detail="旧时区",
                schedule=json.loads(encode(Schedule(datetime(2026, 12, 11, 6, 30, tzinfo=VIENNA), "Europe/Vienna"))),
                duration_minutes=90,
            ),
            sources=(),
            planning={"mode": "daily", "slot": "daily:Europe/Vienna:2026-12-11"},
        )
        app.calendar.command(
            context,
            identifier="vienna-upcoming-daily",
            action="create",
            expected_revision=0,
            operation_key="seed-vienna-2",
            data=calendar_data(
                title="维也纳稍后日程",
                detail="旧时区",
                schedule=json.loads(encode(Schedule(datetime(2026, 12, 11, 10, 0, tzinfo=VIENNA), "Europe/Vienna"))),
                duration_minutes=60,
            ),
            sources=(),
            planning={"mode": "daily", "slot": "daily:Europe/Vienna:2026-12-11"},
        )
        app.calendar.command(
            context,
            identifier="vienna-upcoming-routine",
            action="create",
            expected_revision=0,
            operation_key="seed-vienna-3",
            data=calendar_data(
                title="文学创作",
                detail="旧时区创作槽",
                schedule=json.loads(encode(Schedule(datetime(2026, 12, 11, 14, 0, tzinfo=VIENNA), "Europe/Vienna"))),
                duration_minutes=30,
            ),
            sources=(),
            planning={"mode": "routine", "routine": "writing"},
        )
        app.calendar.command(
            context,
            identifier="human-pinned",
            action="create",
            expected_revision=0,
            operation_key="seed-human-1",
            data=calendar_data(
                title="人工固定安排",
                detail="不要取消",
                schedule=json.loads(encode(Schedule(datetime(2026, 12, 11, 12, 0, tzinfo=VIENNA), "Europe/Vienna"))),
                duration_minutes=60,
            ),
            sources=(),
            planning={"mode": "daily", "slot": "daily:Europe/Vienna:2026-12-11"},
        )
        role_key = app.calendar.records.role_key(context)
        row = app.runtime.read_one(
            "SELECT record_json FROM calendar_records WHERE owner_key = ? AND record_id = ?",
            (role_key, "human-pinned"),
        )
        doc = json.loads(row["record_json"])
        doc["changed_by"] = {"kind": "human", "id": "owner"}
        with app.runtime.transaction() as conn:
            conn.execute(
                "UPDATE calendar_records SET record_json = ? WHERE owner_key = ? AND record_id = ?",
                (encode(doc), role_key, "human-pinned"),
            )

        # Switch timezone_mode from role_city -> follow_user through DiaryAndRestManagement!
        editor = DiaryAndRestManagement(app, context)
        before = editor.status(self.core).unwrap()
        saved = editor.configure(self.core, {
            "operation_key": "switch-to-follow-user",
            "edit_token": before["edit_token"],
            "changes": {"timezone_mode": "follow_user"},
        })
        self.assertTrue(saved.is_success, saved)

        # All 3 foreign-TZ auto daily/routine plans are cancelled; human plan stays accepted!
        self.assertEqual(app.calendar.read(context, "vienna-in-progress")["state"], "cancelled")
        self.assertEqual(app.calendar.read(context, "vienna-upcoming-daily")["state"], "cancelled")
        self.assertEqual(app.calendar.read(context, "vienna-upcoming-routine")["state"], "cancelled")
        self.assertEqual(app.calendar.read(context, "human-pinned")["state"], "accepted")

        # Role state is marked stale and RoleLifeRuntime is refreshed immediately!
        stale_marker = app.state_maintenance._read_state_stale(context)
        self.assertIsNotNone(stale_marker)
        self.assertEqual(stale_marker["reason"], "timezone_changed")
        self.assertEqual(routine._effective_tz_key, ("follow_user", "Asia/Shanghai"))


if __name__ == "__main__":
    unittest.main()
