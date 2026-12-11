"""End-to-end verification for balanced agenda planning, slim proactive outreach,
optional true-sleep silent hold, embodied state projection, and unidirectional
emotion event bridging.
"""

from __future__ import annotations

from datetime import datetime, time, timedelta, timezone
import hashlib
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from zoneinfo import ZoneInfo

from astrbot_host.integration_registry import IntegrationRegistry
from companion_v2.agenda.models import Frequency, Schedule
from companion_v2.agenda.planning import CalendarPlanning, planning_profile
from companion_v2.agenda.planning_config import (
    DEFAULTS as PLANNING_DEFAULTS,
    PLANNING_DENSITY_BALANCED,
    PLANNING_DENSITY_FULL_DAY,
    PLANNING_DENSITY_SPARSE,
)
from companion_v2.agenda.planning_inputs import _role_continuity_summary, _role_state_summary, capture
from companion_v2.agenda.planning_output import evaluate_daily_plan_quality, themes_similar
from companion_v2.configuration.models import ConfigLayer, ConfigTarget, ConfigurationError
from companion_v2.configuration.registry import FieldRegistry
from companion_v2.conversation.foreground import (
    BackgroundPromptTrigger,
    PromptMaterial,
    PromptRequest,
    SealedForegroundContext,
)
from companion_v2.conversation.state_context import ConversationStateContext
from companion_v2.decision.turn_intent_bundle import TurnIntentBundle
from companion_v2.execution.models import TaskError, encode, stamp
from companion_v2.expression.configuration import (
    DEFAULTS as EXPRESSION_DEFAULTS,
    ExpressionConfigurationOwner,
    GROUP as EXPRESSION_GROUP,
    configuration_fields as expression_configuration_fields,
    read_settings as read_expression_settings,
)
from companion_v2.foundation.refs import (
    AudienceRef,
    RoleOwnerRef,
    ScopeKind,
    ScopeRef,
    SourceRef,
    SubjectKind,
    SubjectRef,
    VersionRef,
)
from companion_v2.identity_policy.models import AuthenticatedHostPrincipal, AuthorizationTier
from companion_v2.model_gateway.routing import configuration_fields as routing_configuration_fields
from companion_v2.proactive import calendar_events, persona_judge, prompts as proactive_prompts
from companion_v2.proactive.cache_sharing import apply_cache_sharing
from companion_v2.proactive.cadence import LONG_MESSAGE_THRESHOLD_CHARS, analyze_recent_cadence
from companion_v2.proactive.configuration import GROUP as PROACTIVE_GROUP
from companion_v2.proactive.service import persona_judge_profile
from companion_v2.proactive.wake_events import WakeContactEvents
from companion_v2.relationships.affect_dynamics import AffectDynamicsStore, InteractionSignal
from companion_v2.relationships.emotion_event_bridge import (
    EMOTION_EVENT_CONTRACT_FIELDS,
    EMOTION_EVENT_CONTRACT_FINGERPRINT,
    EMOTION_EVENT_SCHEMA_VERSION,
    PC_PRODUCER_PLUGIN,
    shared_emotion_event_bridge,
)
from companion_v2.role_work.growth.models import GrowthKind, GrowthState, RoleGrowthRecord
from companion_v2.role_work.growth.progress import growth_progress_profile
from companion_v2.role_work.journal.models import (
    DreamRecall,
    JournalContext,
    JournalDerivatives,
    JournalDraft,
    JournalKey,
    JournalKind,
    JournalRef,
)
from companion_v2.role_work.life import rest_gate
from companion_v2.role_work.life.configuration import (
    GROUP as LIFE_GROUP,
    LifeConfigurationOwner,
    configuration_fields as life_configuration_fields,
    target_for as life_target_for,
)
from companion_v2.role_work.life.rest_actions import (
    DEFAULT_REST_SLEEP_ACTION,
    PRIVATE_SLEEP_HOLD_REASON,
    REST_SLEEP_ACTION_DEFER,
    REST_SLEEP_ACTION_HOLD,
    REST_SLEEP_ACTION_REGISTRY,
    private_sleep_hold_decision,
    resolve_rest_sleep_action,
)
from companion_v2.role_work.state.configuration import (
    DEFAULTS as STATE_DEFAULTS,
    DEFAULT_STATE_PROJECTION_STYLE,
    GROUP as STATE_GROUP,
    StateConfigurationOwner,
    configuration_fields as state_configuration_fields,
)
from companion_v2.role_work.state.projection_policy import (
    EMBODIED_PROSE_MAX_CHARS,
    EMBODIED_PROSE_STATE_INSTRUCTION,
    STATE_PROJECTION_REGISTRY,
    STATE_PROJECTION_STYLE_EMBODIED_PROSE,
    render_embodied_prose,
)
from companion_v2.sources.models import SourceRecord
from companion_v2.storage.runtime import StorageRuntime
from tests.test_proactive_appointments_and_judge import JudgeFixture
from tests.test_management_access import NOW
from tests.test_role_state import StateFixture, calendar_data, state_data
from tests.test_role_tool_loop import answered


SHANGHAI = ZoneInfo("Asia/Shanghai")


def _plan_item(title: str, start: datetime, minutes: int = 45, detail: str = "按当下节奏慢慢来") -> dict:
    return {"title": title, "start": start.isoformat(), "minutes": minutes, "detail": detail}


class Pillar1BalancedAgendaTests(StateFixture, unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        super().setUp()
        self.profiles += (
            planning_profile("primary"),
            growth_progress_profile("primary", max_output_tokens=100),
        )
        self.registry = FieldRegistry(
            version="agenda-proactive-sleep-tests",
            fields=routing_configuration_fields(self.profiles),
        )

    async def test_balanced_default_and_legacy_sparse_preservation(self):
        self.assertEqual(PLANNING_DEFAULTS["planning_density"], PLANNING_DENSITY_BALANCED)
        self.assertEqual(STATE_DEFAULTS["planning_density"], PLANNING_DENSITY_BALANCED)

        host, app, context, manager = self.setup_state()
        await self.start(host)
        self.assertEqual(app.role_state.settings(context)[0]["planning_density"], PLANNING_DENSITY_BALANCED)

        # Explicitly persisted legacy "sparse" setting stays preserved.
        self.configure(manager, planning_density=PLANNING_DENSITY_SPARSE)
        self.assertEqual(app.role_state.settings(context)[0]["planning_density"], PLANNING_DENSITY_SPARSE)
        await app.close()

    async def test_quality_gate_retries_once_on_sparse_plan_and_zero_extra_calls_on_healthy_plan(self):
        host, app, context, manager = self.setup_state()
        self.configure(manager, calendar_enabled=True, planning_enabled=True, planning_timezone="Asia/Shanghai")
        await self.start(host)
        app.state_maintenance.bind(context, "原角色设定")
        app.calendar_planning.next_checks[context.key] = NOW + timedelta(days=1)

        day = NOW.astimezone(SHANGHAI).date()
        healthy_items = [
            _plan_item("晨间泡茶看书", datetime.combine(day, time(9, 0), SHANGHAI), 60),
            _plan_item("午间做饭与小憩", datetime.combine(day, time(12, 0), SHANGHAI), 75),
            _plan_item("下午画水彩草稿", datetime.combine(day, time(15, 30), SHANGHAI), 90),
            _plan_item("晚间散步听歌", datetime.combine(day, time(19, 30), SHANGHAI), 50),
        ]

        # Healthy balanced plan -> 0 extra retry calls (single LLM call).
        async def healthy_reply(_env):
            return answered(json.dumps({"items": healthy_items}, ensure_ascii=False))

        self.model_behavior = healthy_reply
        res_ok = await app.calendar_planning.run(
            context, "原角色设定", mode="daily", slot="daily:healthy-1", manual=True,
        )
        self.assertEqual(res_ok["state"], "succeeded", res_ok)
        self.assertEqual(len(self.called), 1)

        # Sparse 1-item plan for full daytime window -> triggers exactly 1 feedback retry!
        self.called.clear()
        attempts = []

        async def sparse_then_rich(env):
            attempts.append(env.original.user_instruction or "")
            if len(attempts) == 1:
                return answered(json.dumps({
                    "items": [_plan_item("早上泡咖啡", datetime.combine(day, time(9, 0), SHANGHAI), 20)],
                }, ensure_ascii=False))
            return answered(json.dumps({"items": healthy_items}, ensure_ascii=False))

        self.model_behavior = sparse_then_rich
        res_retry = await app.calendar_planning.run(
            context, "原角色设定", mode="daily", slot="daily:retry-gap", manual=True, refresh=True,
        )
        self.assertEqual(res_retry["state"], "succeeded", res_retry)
        self.assertEqual(len(attempts), 2)
        self.assertIn("空档", attempts[1])
        self.assertEqual(res_retry["saved"], 4)
        await app.close()

    def test_role_global_planning_keeps_only_structural_values_from_sourced_state(self):
        role_state = SimpleNamespace(
            records=SimpleNamespace(storage=lambda context: "role"),
            read=lambda context, at: {
                "state": "saved",
                "updated_at": at.isoformat(),
                "sources": ["validated source"],
                "values": {
                    "energy": 45, "hunger_level": "hungry", "sleep_level": "sleepy",
                    "busy_level": "free", "busy": "来自私聊的细节",
                    "health_level": "strained", "health": "私密身体感受",
                },
            },
        )
        summary = _role_state_summary(SimpleNamespace(role_state=role_state), object(), NOW, role_global=True)
        self.assertEqual(summary["energy"], 45)
        self.assertEqual(summary["hunger_level"], "hungry")
        self.assertEqual(summary["sleep_level"], "sleepy")
        self.assertNotIn("busy", summary)
        self.assertNotIn("health_level", summary)
        self.assertNotIn("health", summary)

    def test_role_global_sleep_residue_uses_last_nights_real_receipt(self):
        context = SimpleNamespace(
            scope=SimpleNamespace(installation_id="install", bot_id="bot"),
            role_binding=SimpleNamespace(role=SimpleNamespace(subject_id="role")),
        )
        schedule = {"enabled": True, "sleep_time": "23:30", "timezone": "Asia/Shanghai"}
        noon = datetime(2026, 12, 11, 12, 0, tzinfo=SHANGHAI)
        execution = {"sleep_kind": "night", "started_at": "2026-12-11T00:50:00+08:00", "debt_minutes": 95}
        actual = _role_continuity_summary(
            SimpleNamespace(), context, noon, SHANGHAI, sleep_schedule=schedule, sleep_execution=execution,
        )
        self.assertEqual(actual["yesterday_rhythm_residue"], {"late_sleep_minutes": 80, "debt_minutes": 95})
        old_execution = {**execution, "started_at": "2026-12-08T00:50:00+08:00", "debt_minutes": 0}
        self.assertIsNone(_role_continuity_summary(
            SimpleNamespace(), context, noon, SHANGHAI, sleep_schedule=schedule, sleep_execution=old_execution,
        ))

    async def test_role_global_continuity_horizon_dedup_and_refine_neighbors(self):
        host, app, context, manager = self.setup_state()
        self.configure(manager, calendar_enabled=True, planning_enabled=True, planning_timezone="Asia/Shanghai")
        await self.start(host)
        app.state_maintenance.bind(context, "原角色设定")
        app.calendar_planning.next_checks[context.key] = NOW + timedelta(days=1)

        owner = RoleOwnerRef(context.scope.installation_id, context.scope.bot_id, context.role_binding.role.subject_id)
        day = NOW.astimezone(SHANGHAI).date()

        # Publish role-owned (empty sources) diary afterglow & private-sourced diary (must be excluded!).
        app.role_journal.save(
            JournalDraft(
                context=JournalContext(
                    JournalKey(owner, JournalKind.DREAM, (day - timedelta(days=1)).isoformat()),
                    context.scope,
                    "Asia/Shanghai",
                ),
                body="梦见在海边看灯塔。",
                summary="海边灯塔的静谧梦境",
                afterglow="醒来还带着海风的咸意和一点安静的念想。",
                recall=DreamRecall.FULL,
                sources=(),
            ),
            expected_revision=0,
            operation_id="public-role-dream",
            observed_at=NOW - timedelta(hours=2),
        )
        priv_source = SourceRef("priv-chat-1", "test", context.scope, VersionRef("priv-chat-1", 1), NOW - timedelta(hours=3))
        app.messages.sources.publish(
            SourceRecord(priv_source, context.audience, "h1", "秘密私聊原文绝不能跨窗口"),
            observed_at=NOW - timedelta(hours=3),
        ).unwrap()
        app.role_journal.save(
            JournalDraft(
                context=JournalContext(
                    JournalKey(owner, JournalKind.DIARY, (day - timedelta(days=1)).isoformat()),
                    context.scope,
                    "Asia/Shanghai",
                ),
                body="和用户聊了秘密。",
                summary="包含私聊来源的日记",
                afterglow="",
                sources=(priv_source,),
            ),
            expected_revision=0,
            operation_id="private-sourced-diary",
            observed_at=NOW - timedelta(hours=1),
        )
        diary_key = JournalKey(owner, JournalKind.DIARY, (day - timedelta(days=2)).isoformat())
        diary = app.role_journal.save(
            JournalDraft(context=JournalContext(diary_key, context.scope, "Asia/Shanghai"), body="写了几页速写札记。"),
            expected_revision=0,
            operation_id="role-only-diary",
            observed_at=NOW - timedelta(days=1),
        )
        app.role_journal.save_derivatives(
            JournalDerivatives(JournalRef(diary_key, diary.head.revision), continuity="给街角的画留了一个空白"),
            operation_id="role-only-derivative",
            observed_at=NOW - timedelta(hours=5),
        )
        # Active role-owned goal vs private-chat-sourced goal (private-chat goal must be excluded!).
        role_goal_src = SourceRef("role-journal-src-1", "role.journal", context.scope, VersionRef("role-journal-src-1", 1), NOW - timedelta(hours=4))
        app.messages.sources.publish(
            SourceRecord(role_goal_src, context.audience, "h-role-g1", "角色自发想法"),
            observed_at=NOW - timedelta(hours=4),
        ).unwrap()
        app.role_growth.propose(
            RoleGrowthRecord(
                owner=owner, growth_id="goal-role-sketch", scope=context.scope,
                kind=GrowthKind.GOAL, state=GrowthState.PROPOSED, revision=1,
                title="完成一本手绘速写集", description="记录日常风景",
                progress_note="画完第三页街角咖啡馆", sources=(role_goal_src,),
                proposed_by=self.core.subject, confirmed_by=None,
                changed_by=self.core.subject, created_at=NOW - timedelta(hours=4),
                updated_at=NOW - timedelta(hours=4),
            ),
            operation_id="prop-role-goal",
        )
        app.role_growth.confirm(
            "goal-role-sketch", owner=owner, scope=context.scope, expected_revision=1,
            operation_id="conf-role-goal", actor=self.core.subject, observed_at=NOW - timedelta(hours=3),
        )
        seed = SourceRef("growth-seed", "dashboard.growth.seed", context.scope, VersionRef("growth-seed", 1), NOW - timedelta(hours=4))
        app.messages.sources.publish(
            SourceRecord(seed, context.audience, "hs", "管理员配置的角色技能"),
            observed_at=NOW - timedelta(hours=4),
        ).unwrap()
        app.role_growth.propose(
            RoleGrowthRecord(
                owner=owner, growth_id="skill-role-sketch", scope=context.scope,
                kind=GrowthKind.SKILL, state=GrowthState.PROPOSED, revision=1,
                title="街景速写", description="练习观察与构图", progress_note="",
                sources=(seed,), proposed_by=self.core.subject, confirmed_by=None,
                changed_by=self.core.subject, created_at=NOW - timedelta(hours=4),
                updated_at=NOW - timedelta(hours=4),
            ),
            operation_id="propose-skill-sketch",
        )
        app.role_growth.confirm(
            "skill-role-sketch", owner=owner, scope=context.scope, expected_revision=1,
            operation_id="confirm-skill-sketch", actor=self.core.subject, observed_at=NOW - timedelta(hours=3),
        )
        app.role_growth.propose(
            RoleGrowthRecord(
                owner=owner, growth_id="goal-private-secret", scope=context.scope,
                kind=GrowthKind.GOAL, state=GrowthState.PROPOSED, revision=1,
                title="绝不能跨窗口泄漏的私聊目标", description="私聊触发",
                progress_note="仅限本窗口", sources=(priv_source,),
                proposed_by=self.core.subject, confirmed_by=None,
                changed_by=self.core.subject, created_at=NOW - timedelta(hours=3),
                updated_at=NOW - timedelta(hours=3),
            ),
            operation_id="prop-priv-goal",
        )
        app.role_growth.confirm(
            "goal-private-secret", owner=owner, scope=context.scope, expected_revision=1,
            operation_id="conf-priv-goal", actor=self.core.subject, observed_at=NOW - timedelta(hours=2),
        )

        job = capture(app.calendar_planning, context, "原角色设定", "daily", "role-cont-slot", role_global=True)
        self.assertEqual(job["sources"], ())
        self.assertEqual(job["material"]["current_reports"], [])
        self.assertEqual(job["material"]["confirmed_goals_and_skills"], [])
        self.assertEqual(job["material"]["memories"], [])
        continuity = job["material"].get("role_continuity")
        self.assertIsNotNone(continuity)
        serialized_cont = json.dumps(continuity, ensure_ascii=False)
        self.assertIn("海风的咸意", serialized_cont)
        self.assertIn("给街角的画留了一个空白", serialized_cont)
        self.assertIn("手绘速写集", serialized_cont)
        self.assertIn({"kind": "skill", "title": "街景速写"}, continuity["active_role_goals"])
        self.assertNotIn("秘密私聊原文绝不能跨窗口", serialized_cont)
        self.assertNotIn("绝不能跨窗口泄漏的私聊目标", serialized_cont)

        # Horizon same-day theme deduplication replaces older unstarted horizon plan instead of stacking.
        target_day = day + timedelta(days=5)
        app.calendar.command(
            context, identifier="old-horizon-camp", action="create", expected_revision=0,
            operation_key="old-horizon-camp",
            data=calendar_data(
                title="准备周末露营清单",
                detail="列一下装备",
                schedule=json.loads(encode(Schedule(datetime.combine(target_day, time(10, 0), SHANGHAI), "Asia/Shanghai"))),
                duration_minutes=60,
            ),
            planning={"mode": "horizon", "slot": "horizon:prev"},
        )

        async def dup_horizon(_env):
            return answered(json.dumps({"items": [
                _plan_item("周末露营清单准备", datetime.combine(target_day, time(14, 0), SHANGHAI), 60, "整理帐篷和保温杯")
                | {"share_seed": "这段来自手动规划，不能进入共享日程备注。"},
                _plan_item("周末露营清单准备整理", datetime.combine(target_day, time(16, 0), SHANGHAI), 45, "整理帐篷、保温杯与手电筒"),
            ]}, ensure_ascii=False))

        self.model_behavior = dup_horizon
        h_res = await app.calendar_planning.run(
            context, "原角色设定", mode="horizon", slot="horizon:dedup-test", manual=True,
        )
        self.assertEqual(h_res["state"], "succeeded", h_res)
        self.assertEqual(h_res["saved"], 1)
        self.assertEqual(h_res["replaced"], 1)
        self.assertEqual(app.calendar.read(context, "old-horizon-camp")["state"], "cancelled")
        self.assertFalse(any(record.get("planning", {}).get("share_seed") for record in app.calendar.records.list(context)))

        async def role_horizon(_env):
            start = datetime.combine(target_day + timedelta(days=1), time(14, 0), SHANGHAI)
            item = _plan_item("整理手绘札记", start, 35, "给街角留一页速写。")
            item["share_seed"] = "想留一页街角，\n把速写发到 drawer@example.com"
            return answered(json.dumps({"items": [item]}, ensure_ascii=False))

        self.model_behavior = role_horizon
        automatic = await app.calendar_planning.run(
            context, "原角色设定", mode="horizon", slot="horizon:share-seed-test", automatic=True,
        )
        self.assertEqual(automatic["state"], "succeeded", automatic)
        record = next(item for item in app.calendar.records.list(context) if item["title"] == "整理手绘札记")
        self.assertEqual(record["planning"]["share_seed_scope"], "role")
        self.assertEqual(record["planning"]["share_seed"], "想留一页街角， 把速写发到 [REDACTED]")
        self.assertEqual(record["sources"], [])

        app.calendar.command(
            context, identifier="legacy-window-plan", action="create", expected_revision=0,
            operation_key="legacy-window-plan",
            data=calendar_data(
                title="以前的聊天安排",
                detail="来自单一窗口的日程背景",
                schedule=json.loads(encode(Schedule(datetime.combine(target_day, time(10, 0), SHANGHAI), "Asia/Shanghai"))),
            ),
            planning={"mode": "horizon", "reference_hints": [{"kind": "native_input"}]},
        )
        sourced_job = capture(
            app.calendar_planning, context, "原角色设定", "horizon", "horizon:legacy-input-test", role_global=True,
        )
        self.assertFalse(sourced_job["allow_share_seed"])
        self.assertIn("legacy-window-plan", {item["id"] for item in sourced_job["material"]["calendar"]})

        # Refine injects adjacent occurrences (previous tail + next timing) and wakes on prior slot.
        for cid, title, hh, mm, detail in (
            ("slot-prev", "上午逛旧书店", 9, 0, "挑了两本旧散文集"),
            ("slot-mid", "午后整理笔记", 11, 0, "把上午的摘抄和想法好好归类整理成一小页清晰的随笔记录"),
            ("slot-next", "傍晚公园慢跑", 17, 0, "绕湖跑三公里放松"),
        ):
            app.calendar.command(
                context, identifier=cid, action="create", expected_revision=0, operation_key=cid,
                data=calendar_data(
                    title=title, detail=detail,
                    schedule=json.loads(encode(Schedule(datetime.combine(day, time(hh, mm), SHANGHAI), "Asia/Shanghai"))),
                    duration_minutes=60,
                ),
            )
        check_at = datetime.combine(day, time(10, 50), SHANGHAI).astimezone(timezone.utc)
        self.clock.advance(check_at - self.clock.now())
        occ_mid = next(
            i for i in app.calendar.occurrences(context, start=check_at, end=check_at + timedelta(minutes=20))["items"]
            if i["id"] == "slot-mid"
        )
        series_mid = app.calendar.read(context, "slot-mid")
        self.assertTrue(app.calendar_planning._should_auto_refine(context, occ_mid, series_mid, check_at))
        refine_job = capture(
            app.calendar_planning, context, "原角色设定", "refine", "refine:mid",
            occurrence=occ_mid, role_global=True,
        )
        adj = refine_job["material"].get("adjacent_occurrences")
        self.assertIsNotNone(adj)
        self.assertEqual(adj["previous"]["title"], "上午逛旧书店")
        self.assertEqual(adj["next"]["title"], "傍晚公园慢跑")
        self.assertNotIn("preview", adj["next"])
        await app.close()


class Pillar2SlimProactiveTests(JudgeFixture, unittest.IsolatedAsyncioTestCase):
    def test_cadence_threshold_65_and_natural_calendar_transition_and_cache_sharing_dedup(self):
        self.assertEqual(LONG_MESSAGE_THRESHOLD_CHARS, 65)
        # 45-char natural messages do NOT trigger telegraph clamping anymore!
        mid_a = "今天下午顺路经过街角那家老面包店，闻到刚出炉的黄油香味心情一下变好了。"
        mid_b = "窗外云层慢慢散开了，晚风吹进来凉丝丝的，感觉整个人都跟着轻快起来。"
        telemetry = analyze_recent_cadence((
            {"owner": PROACTIVE_GROUP, "delivered_at": "2026-10-01T09:00:00+00:00", "text": mid_a},
            {"owner": PROACTIVE_GROUP, "delivered_at": "2026-10-01T10:00:00+00:00", "text": mid_b},
        ), purpose="chat")
        self.assertEqual(telemetry.consecutive_long_count, 0)
        self.assertIsNone(telemetry.soft_target_chars)

        # Cache sharing with multi_turn_history removes duplicate recent_private_dialogue materials.
        scope = ScopeRef(
            "inst-p2", "onebot", ScopeKind.PRIVATE, "u-1",
            bot_id="bot-1", account_id="acc-1", conversation_id="conv-1", session_id="sess-1",
        )
        principal = AuthenticatedHostPrincipal("inst-p2", "host-1", "onebot", "u-1", "bot-1", "acc-1")
        role_ref = SubjectRef("inst-p2", SubjectKind.BOT, "role-1")
        trigger = BackgroundPromptTrigger("opp-1", principal, scope, NOW)
        req = PromptRequest(
            trigger,
            "你是温柔的同伴。",
            SealedForegroundContext((
                PromptMaterial(PROACTIVE_GROUP, "contact_intent", '{"purpose":"chat"}'),
                PromptMaterial("conversation.private_history", "recent_private_dialogue", '{"role":"user","text":"早安"}'),
                PromptMaterial("proactive.calendar", "contact_evidence", '{"title":"看展"}'),
            ), (), ()),
            "sys",
            SimpleNamespace(role=role_ref, scope=scope),
            output_format="proactive_contact",
            user_instruction="写一句自然问候",
        )
        shared = apply_cache_sharing(
            req,
            shared_system_prefix="你是温柔的同伴。",
            multi_turn_history=(("user", "早安"), ("assistant", "早呀！")),
        )
        purposes = [m.purpose for m in shared.context.materials]
        self.assertNotIn("recent_private_dialogue", purposes)
        self.assertIn("contact_intent", purposes)
        self.assertIn("contact_evidence", purposes)

        # Calendar transition material uses natural life-transition wording (no skeptical skip push).
        sample_record = {
            "id": "rp-1", "revision": 1, "title": "去公园散步", "detail": "看看银杏",
            "duration_minutes": 45, "presence": "散步中",
            "schedule": json.loads(encode(Schedule(NOW, "Asia/Shanghai"))),
        }
        mat = calendar_events.CalendarContactEvents._material(sample_record, 0, NOW, phase="role_plan_finished")
        self.assertNotIn("通常留白", mat["meaning"])
        self.assertIn("自然的生活切口", mat["meaning"])

    def test_style_review_defaults_false_and_preserves_explicit_legacy_true(self):
        self.assertFalse(EXPRESSION_DEFAULTS["style_review_enabled"])
        with tempfile.TemporaryDirectory(prefix="companion-v2-style-") as tmp:
            runtime = StorageRuntime.open(data_root=Path(tmp), installation_id="inst-style")
            try:
                role = SubjectRef("inst-style", SubjectKind.BOT, "role-s")
                human = SubjectRef("inst-style", SubjectKind.HUMAN, "u-s")
                scope = ScopeRef(
                    "inst-style", "onebot", ScopeKind.PRIVATE, "u-s",
                    bot_id="b-1", account_id="a-1", conversation_id="c-1", session_id="s-1",
                )
                ctx = SimpleNamespace(
                    scope=scope,
                    actor=SimpleNamespace(subject=human),
                    audience=AudienceRef(scope, (human,)),
                    role_binding=SimpleNamespace(role=role),
                )
                self.assertFalse(read_expression_settings(runtime, ctx).style_review_enabled)

                owner = ExpressionConfigurationOwner(runtime.configuration_store)
                fields = expression_configuration_fields()
                role_target = ConfigTarget("inst-style", ConfigLayer.ROLE, role, bot_id="b-1")
                snap = owner.read(role_target, fields)
                owner.write(
                    role_target, fields,
                    changes={f"{EXPRESSION_GROUP}.style_review_enabled": True},
                    reset=(), expected_revision=snap.revision, observed_at=NOW,
                )
                self.assertTrue(read_expression_settings(runtime, ctx).style_review_enabled)
            finally:
                runtime.close()

    async def test_daily_schedule_for_seven_purposes_and_judge_passthrough_vs_explicit_drop(self):
        host = await self.judged_host()
        app = host.application
        ctx = self.contact_context()
        # Add 3 accepted role plans today: previous, current, next.
        now_local = self.clock.now().astimezone(SHANGHAI)
        for cid, offset_h, title in (
            ("p-prev", -2, "吃早饭"),
            ("p-curr", 0, "整理桌角"),
            ("p-next", 2, "下午茶阅读"),
        ):
            app.calendar.command(
                ctx, identifier=cid, action="create", expected_revision=0, operation_key=cid,
                data=calendar_data(
                    title=title, detail="自然节奏",
                    schedule=json.loads(encode(Schedule(now_local + timedelta(hours=offset_h), "Asia/Shanghai"))),
                    duration_minutes=60,
                ),
            )
        daily_sched = app.proactive._daily_schedule_context(ctx, self.clock.now(), "Asia/Shanghai")
        self.assertIsNotNone(daily_sched)
        self.assertEqual([item["slot"] for item in daily_sched["items"]], ["previous", "current", "next"])
        self.assertEqual([item["title"] for item in daily_sched["items"]], ["吃早饭", "整理桌角", "下午茶阅读"])
        for purpose in ("life", "greeting", "chat", "care", "meal", "affection", "news"):
            self.assertIn(purpose, app.proactive._DAILY_SCHEDULE_PURPOSES)

        # Judge timeout gracefully passes through normal draft!
        async def judge_timeout(_env):
            raise TaskError("provider_wait_timed_out", "judge timed out")

        self.judge_behavior = judge_timeout
        rec = await self.judged(app)
        self.assertEqual(rec["decision"], "send")
        self.assertTrue(rec["judge"]["allowed"])
        self.assertTrue(rec["judge"].get("passthrough"))
        self.assertEqual(rec["judge"]["failure"], "provider_wait_timed_out")

    async def test_explicit_judge_drop_blocks_delivery(self):
        host = await self.judged_host()
        app = host.application

        async def judge_drop(_env):
            return answered('{"decision":"drop","score":15,"category":"timing","reason":"时机不合适"}')

        self.judge_behavior = judge_drop
        dropped_rec = await self.judged(app)
        self.assertEqual(dropped_rec["decision"], "skip")
        self.assertEqual(dropped_rec["judge"]["decision"], "drop")
        self.assertFalse(dropped_rec["judge"]["allowed"])
        self.assertEqual(self.deliveries(app), ())


class Pillar3TrueSleepHoldTests(JudgeFixture, unittest.IsolatedAsyncioTestCase):
    async def test_policy_registry_true_sleep_hold_crisis_wake_and_wake_backlog_closed_loop(self):
        self.assertEqual(DEFAULT_REST_SLEEP_ACTION, REST_SLEEP_ACTION_DEFER)
        self.assertEqual(rest_gate.MAX_DEFER_SECONDS, 900)
        self.assertIn(REST_SLEEP_ACTION_DEFER, REST_SLEEP_ACTION_REGISTRY)
        self.assertIn(REST_SLEEP_ACTION_HOLD, REST_SLEEP_ACTION_REGISTRY)
        self.assertIs(resolve_rest_sleep_action("unknown").name, REST_SLEEP_ACTION_DEFER)

        host, _ = await self.scheduled()
        app = host.application
        ctx = self.contact_context()

        # Validate config registration & rejection of invalid values.
        life_owner = LifeConfigurationOwner(self.runtime.configuration_store)
        life_fields = life_configuration_fields()
        life_target = life_target_for(ctx)
        snap = life_owner.read(life_target, life_fields)
        self.assertEqual(snap.fields[f"{LIFE_GROUP}.rest_sleep_action"].value, REST_SLEEP_ACTION_DEFER)

        with self.assertRaises(ConfigurationError) as bad_err:
            life_owner.write(
                life_target, life_fields,
                changes={f"{LIFE_GROUP}.rest_sleep_action": "invalid_mode"},
                reset=(), expected_revision=snap.revision, observed_at=self.clock.now(),
            )
        self.assertEqual(bad_err.exception.code, "rest_gate_settings_invalid")

        # Write hold_until_wake while master switch enable_rest_reply_simulation stays False (default).
        snap_hold = life_owner.write(
            life_target, life_fields,
            changes={f"{LIFE_GROUP}.rest_sleep_action": REST_SLEEP_ACTION_HOLD},
            reset=(), expected_revision=snap.revision, observed_at=self.clock.now(),
        )
        self.identity.issue_grant(
            grant_id="grant-life-run-p3",
            subject=ctx.actor.subject,
            scope=ctx.scope,
            capability="role.life.run",
            tier=AuthorizationTier.STANDARD,
            valid_from=self.clock.now() - timedelta(minutes=1),
            expected_revision=self.identity.revision,
        )
        routine = app.life_runtime.bind(ctx, "原角色设定")
        sleep_act = routine.start_sleep("night-hold-test", 480, sleep_kind="night")
        during_sleep = self.clock.now() + timedelta(minutes=30)

        # Master switch OFF -> hold_until_wake MUST NOT silently swallow private messages!
        decision_master_off = private_sleep_hold_decision(
            self.runtime, ctx, now=during_sleep, text="睡了吗，明天一起吃午饭吧", event_id="ev-sleep-master-off",
        )
        self.assertFalse(decision_master_off["held"])
        self.assertEqual(decision_master_off["reason"], "rest_reply_simulation_disabled")
        self.assertEqual(rest_gate.pending(self.runtime, ctx), ())

        # Explicitly enable master switch enable_rest_reply_simulation=True to activate true-sleep hold.
        life_owner.write(
            life_target, life_fields,
            changes={f"{LIFE_GROUP}.enable_rest_reply_simulation": True},
            reset=(), expected_revision=snap_hold.revision, observed_at=self.clock.now(),
        )

        # Normal message while sleeping -> held in rest_backlog, zero watchdog increment!
        before_wd = sum(len(q) for q in app.state_maintenance._watchdog._chat_events.values())
        decision_normal = private_sleep_hold_decision(
            self.runtime, ctx, now=during_sleep, text="睡了吗，明天一起吃午饭吧", event_id="ev-sleep-1",
        )
        self.assertTrue(decision_normal["held"])
        self.assertTrue(decision_normal["recorded_backlog"])
        self.assertEqual(decision_normal["reason"], PRIVATE_SLEEP_HOLD_REASON)
        self.assertEqual(len(rest_gate.pending(self.runtime, ctx)), 1)
        after_wd = sum(len(q) for q in app.state_maintenance._watchdog._chat_events.values())
        self.assertEqual(after_wd, before_wd)

        # Laya urgent bundle immediately wakes (zero new hardcoded wordlists)!
        laya_urgent = TurnIntentBundle(
            source="laya_bundle",
            evaluated_heads=frozenset({"wake_urgency"}),
            wake_urgency="urgent",
        )
        decision_urgent = private_sleep_hold_decision(
            self.runtime, ctx, now=during_sleep + timedelta(minutes=2),
            text="出了点急事需要你看看", event_id="ev-sleep-urgent",
            turn_intent_bundle=laya_urgent,
        )
        self.assertFalse(decision_urgent["held"])
        self.assertEqual(decision_urgent["outcome"], "wake_now")
        self.assertEqual(decision_urgent["reason"], "laya_wake_urgent")

        # Hard crisis signal wakes even without Laya bundle.
        hold_policy = resolve_rest_sleep_action(REST_SLEEP_ACTION_HOLD)
        crisis_out = hold_policy.decide(
            now=during_sleep,
            sleep={"resting": True, "wake_at": during_sleep + timedelta(hours=6)},
            inbound_text="我真的不想活了想自杀",
        )
        self.assertEqual(crisis_out.kind, "wake_now")
        self.assertEqual(crisis_out.reason, "hard_safety_crisis")

        # Wake up -> wake_events surfaces rest_backlog and push_delivered_contact consumes it!
        wake_at = during_sleep + timedelta(hours=7)
        self.clock.advance(wake_at - self.clock.now())
        routine.wake(sleep_act.activity_id, expected_revision=sleep_act.revision, operation_id="wake-hold-test")
        prefs = app.proactive.preferences.read(ctx, observed_at=wake_at).unwrap()
        wake_events = app.contact_schedule.wake_events or WakeContactEvents(app.proactive, app.role_state)
        candidate = wake_events.select(ctx, prefs, wake_at)
        self.assertIsNotNone(candidate)
        _opp, intents, marker = candidate
        self.assertIn(marker["action"], ("role_morning", "wake_backlog"))
        self.assertIn("明天一起吃午饭吧", intents[0].thought.summary)
        self.assertTrue(wake_events.validate(ctx, marker, wake_at))

        # Rest backlog remains unconsumed before confirmed delivery, then clears upon consumption.
        self.assertEqual(len(rest_gate.pending(self.runtime, ctx)), 1)
        consumed = rest_gate.consume(self.runtime, ctx, now=wake_at)
        self.assertEqual(len(consumed), 1)
        self.assertEqual(rest_gate.pending(self.runtime, ctx), ())

        # Afternoon nap hold -> wake_backlog surfaces even when morning_chain_enabled is False!
        self.settings(app, {"morning_chain_enabled": False}).unwrap()
        nap_act = routine.start_sleep("nap-hold-test", 60, sleep_kind="nap")
        during_nap = wake_at + timedelta(minutes=15)
        nap_decision = private_sleep_hold_decision(
            self.runtime, ctx, now=during_nap, text="午休醒了告诉我一声", event_id="ev-nap-1",
        )
        self.assertTrue(nap_decision["held"])
        after_nap = wake_at + timedelta(minutes=70)
        self.clock.advance(after_nap - self.clock.now())
        routine.wake(nap_act.activity_id, expected_revision=nap_act.revision, operation_id="wake-nap-test")
        prefs_no_chain = app.proactive.preferences.read(ctx, observed_at=after_nap).unwrap()
        nap_candidate = wake_events.select(ctx, prefs_no_chain, after_nap)
        self.assertIsNotNone(nap_candidate)
        _nap_opp, nap_intents, nap_marker = nap_candidate
        self.assertEqual(nap_marker["action"], "wake_backlog")
        self.assertIn("午休醒了告诉我一声", nap_intents[0].thought.summary)
        self.assertTrue(wake_events.validate(ctx, nap_marker, after_nap))
        await app.close()


class Pillar4EmbodiedStateAndEmotionEventBridgeTests(StateFixture, unittest.IsolatedAsyncioTestCase):
    async def test_state_projection_style_registry_and_embodied_prose_bounds(self):
        self.assertEqual(DEFAULT_STATE_PROJECTION_STYLE, "structured")
        self.assertEqual(STATE_DEFAULTS["state_projection_style"], "structured")
        self.assertIn("structured", STATE_PROJECTION_REGISTRY)
        self.assertIn(STATE_PROJECTION_STYLE_EMBODIED_PROSE, STATE_PROJECTION_REGISTRY)

        host, app, context, manager = self.setup_state()
        self.configure(manager, enabled=True)
        await self.start(host)
        app.role_state.write(
            context,
            data=state_data(energy=35, mood="有点犯困但挺安稳", hunger="略微有点饿", sleep="昨晚睡得不太沉"),
            expected_revision=0,
            operation_key="embodied-seed",
        )

        # Default structured mode preserves numeric energy and full fields.
        state_ctx = app.messages.role_state_context
        snap_struct = state_ctx.capture(context, self.clock.now())
        contrib_struct = state_ctx.contributions(snap_struct, context, self.clock.now())
        payload_struct = json.loads(contrib_struct[0].payload)
        self.assertEqual(payload_struct["simulation"]["values"]["energy"], 35)

        # Switch to embodied_prose -> bounded first-person somatic prose, zero numeric energy leakage!
        self.configure(manager, state_projection_style=STATE_PROJECTION_STYLE_EMBODIED_PROSE)
        snap_prose = state_ctx.capture(context, self.clock.now())
        contrib_prose = state_ctx.contributions(snap_prose, context, self.clock.now())
        payload_prose = json.loads(contrib_prose[0].payload)
        sim_prose = payload_prose["simulation"]
        self.assertEqual(sim_prose["projection_style"], STATE_PROJECTION_STYLE_EMBODIED_PROSE)
        prose_text = sim_prose["embodied_prose"]
        self.assertTrue(prose_text.startswith("此刻我感觉"))
        self.assertLessEqual(len(prose_text), EMBODIED_PROSE_MAX_CHARS)
        self.assertNotIn("35", prose_text)
        self.assertNotIn("values", sim_prose)
        self.assertEqual(
            ConversationStateContext.base_instruction(
                (PromptMaterial("role.state", "role_state", contrib_prose[0].payload),)
            ),
            EMBODIED_PROSE_STATE_INSTRUCTION,
        )

        # Group scope strips private cycle/health from embodied prose.
        group_prose = render_embodied_prose(
            {"values": {"energy": 40, "health": "私密头痛", "cycle": "经期第一天", "mood": "轻松"}},
            scope_kind=ScopeKind.GROUP,
        )
        self.assertNotIn("私密头痛", group_prose)
        self.assertNotIn("经期", group_prose)

        # Invalid projection style is rejected by configuration validation.
        owner = StateConfigurationOwner(self.runtime)
        fields = state_configuration_fields()
        role_target = ConfigTarget(
            context.scope.installation_id, ConfigLayer.ROLE, context.role_binding.role,
            bot_id=context.scope.bot_id,
        )
        cur = owner.read(role_target, fields)
        with self.assertRaises(ConfigurationError) as err:
            owner.write(
                role_target, fields,
                changes={f"{STATE_GROUP}.state_projection_style": "invalid_style"},
                reset=(), expected_revision=cur.revision, observed_at=self.clock.now(),
            )
        self.assertEqual(err.exception.code, "state_projection_style_invalid")
        await app.close()

    def test_embodied_prose_keeps_salient_complete_clauses_and_private_details_in_scope(self):
        simulation = {"values": {
            "energy": 78,
            "hunger": "还没吃早饭，胃里有点空，准备继续写下去之前想先去厨房找一点简单又热乎的东西",
            "hunger_level": "hungry",
            "location": "公寓里的琴房",
            "sleep": "早上的那点困倦已经过去了",
            "sleep_level": "awake",
            "health": "手腕有一点酸",
            "health_level": "strained",
            "cycle": "恢复期第八天",
        }}
        private = render_embodied_prose(simulation)
        self.assertLessEqual(len(private), EMBODIED_PROSE_MAX_CHARS)
        self.assertIn("胃里有点空", private)
        self.assertIn("公寓里的琴房", private)
        self.assertNotIn("早上的那点困倦", private)
        self.assertNotIn("78", private)
        short = render_embodied_prose(simulation, max_chars=48)
        self.assertLessEqual(len(short), 48)
        self.assertIn("胃里有点空", short)
        self.assertTrue(short.endswith("。"))
        group = render_embodied_prose(simulation, scope_kind=ScopeKind.GROUP)
        self.assertIn("胃里有点空", group)
        for private_detail in ("公寓里的琴房", "手腕有一点酸", "恢复期第八天"):
            self.assertNotIn(private_detail, group)

    def test_unidirectional_companion_emotion_event_v1_bridge_contract_parity(self):
        expected_fp = hashlib.sha256("|".join(EMOTION_EVENT_CONTRACT_FIELDS).encode("ascii")).hexdigest()[:20]
        self.assertEqual(EMOTION_EVENT_SCHEMA_VERSION, "companion_emotion_event.v1")
        self.assertEqual(len(EMOTION_EVENT_CONTRACT_FIELDS), 30)
        self.assertEqual(EMOTION_EVENT_CONTRACT_FINGERPRINT, expected_fp)

        bridge = shared_emotion_event_bridge()
        bridge.clear_for_tests()
        received = []

        def flaky_subscriber(_ev):
            raise RuntimeError("downstream boom must not break PC affect store")

        unsub_bad = bridge.subscribe(flaky_subscriber)
        unsub_ok = bridge.subscribe(lambda ev: received.append(ev))
        try:
            with tempfile.TemporaryDirectory(prefix="companion-v2-emo-") as tmp:
                runtime = StorageRuntime.open(data_root=Path(tmp), installation_id="inst-emo")
                try:
                    store = AffectDynamicsStore(runtime)
                    secret_raw_text = "今天真的很谢谢你一直陪着我_SECRET_RAW_QUOTE"
                    updated, sig = store.record_turn(
                        "role-alpha", "user-42",
                        signal=InteractionSignal(kind="warm", intensity=0.8),
                        at=NOW, bot_id="bot-1", platform="onebot", session_id="sess-42",
                    )
                    self.assertEqual(sig.kind, "warm")
                    self.assertGreater(updated.positive_level, 0.0)
                    self.assertEqual(len(received), 1)
                    ev = received[0]
                    self.assertEqual(set(ev.keys()), set(EMOTION_EVENT_CONTRACT_FIELDS))
                    self.assertEqual(ev["schema_version"], "companion_emotion_event.v1")
                    self.assertEqual(ev["producer_plugin"], PC_PRODUCER_PLUGIN)
                    self.assertEqual(ev["event_type"], "praise")
                    self.assertEqual(ev["privacy_level"], "redacted")
                    self.assertEqual(ev["session_id"], "sess-42")
                    self.assertNotIn(secret_raw_text, json.dumps(ev, ensure_ascii=False))

                    # IntegrationRegistry exposes read-only contract metadata.
                    reg = IntegrationRegistry(SimpleNamespace(get_all_stars=lambda: ()))
                    snap = reg.snapshot()
                    self.assertEqual(snap["emotion_event_bridge"]["schema_version"], "companion_emotion_event.v1")
                    self.assertEqual(snap["emotion_event_bridge"]["contract_fingerprint"], EMOTION_EVENT_CONTRACT_FINGERPRINT)
                    self.assertEqual(snap["emotion_event_bridge"]["direction"], "unidirectional_outbound")
                finally:
                    runtime.close()
        finally:
            unsub_bad()
            unsub_ok()
            bridge.clear_for_tests()


if __name__ == "__main__":
    unittest.main()
