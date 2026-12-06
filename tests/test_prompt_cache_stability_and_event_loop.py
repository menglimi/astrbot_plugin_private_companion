"""Regression tests for prompt cache stability, lossless tail slimming, SQLite thread offloading, and fast tool/telemetry paths."""

from __future__ import annotations

import asyncio
from dataclasses import replace
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sqlite3
import tempfile
import threading
import time
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch

from astrbot.core.agent.tool import FunctionTool, ToolSet
try:
    from astrbot.core.astr_agent_runtime.tools.message_tools import SendMessageToUserTool
except ModuleNotFoundError:
    from astrbot.core.tools.message_tools import SendMessageToUserTool

from astrbot_host.core_reply import CORE_REPLY_CONTEXT_EXTRA, inject_core_reply_prompt
from astrbot_host.core_reply_context import (
    _compact_life_payload,
    _compact_role_state_payload,
    build_core_reply_prompt,
)
from astrbot_host.core_reply_native_send import CurrentReplySendTool, inject_core_reply_send_tool
from astrbot_host.core_reply_perception import (
    inject_core_reply_perception_context,
    inject_core_reply_perception_policy,
)
from astrbot_host.core_reply_telemetry import (
    prepare_core_reply_telemetry,
    _snapshot,
)
from astrbot_host.core_reply_tools import (
    CoreReplyFunctionTool,
    CoreReplyToolSession,
    _OfferedTool,
    build_fast_toolset,
    clear_core_reply_tool_caches,
    inject_core_reply_tools,
    inject_core_reply_tools_async,
    native_tool_name,
)
from astrbot_host.image_access import (
    IMAGE_CAPABILITIES,
    ensure_image_access,
)
from astrbot_host.mobile_together import MobileTogetherBridge
from astrbot_host.native_extensions.together.activity_methods import TogetherActivityMethods
from companion_v2.adapters.astrbot.model_wire import build_wire
from companion_v2.agenda.planning import CalendarPlanning, KIND as PLANNING_KIND
from companion_v2.capabilities.models import CapabilityPackageDescriptor
from companion_v2.capabilities.repositories import CapabilityRepository
from companion_v2.conversation.foreground import ContextContribution, ContributionState
from companion_v2.conversation.native_participation import native_participation_turn
from companion_v2.conversation.reply_settings import GROUP as REPLY_GROUP
from companion_v2.conversation.style_context import ConversationExpressionStyleContext, _minute_bucket_iso
from companion_v2.execution.models import TaskContext, digest, encode, stamp
from companion_v2.expression.configuration import ExpressionLearningSettings
from companion_v2.foundation.refs import (
    AudienceRef,
    ScopeKind,
    ScopeRef,
    SubjectKind,
    SubjectRef,
)
from companion_v2.identity_policy.models import (
    AuthenticatedHostPrincipal,
    AuthorizationTier,
    ResolvedIdentity,
    RoleBinding,
)
from companion_v2.model_gateway.cache_diagnostics import signature_for_payload
from companion_v2.model_gateway.core_observations import observations_for_role
from companion_v2.model_gateway.models import ToolSpec
from companion_v2.proactive.configuration import GROUP as PROACTIVE_GROUP, configuration_fields as proactive_config_fields
from companion_v2.proactive.persona_judge import judge_request
from companion_v2.proactive.preferences import ContactPreferences
from companion_v2.proactive.prompts import (
    PROACTIVE_SHARED_SYSTEM_INSTRUCTION,
    PROACTIVE_SHARED_TASK_PROMPT,
    request_for as proactive_request_for,
    split_proactive_role_instruction,
)
from companion_v2.proactive.scheduling import ContactSchedule
from companion_v2.proactive.service import contact_profile, persona_judge_profile
from companion_v2.storage.runtime import StorageRuntime


NOW = datetime(2026, 12, 5, 10, 30, 42, 654321, tzinfo=timezone.utc)


def _make_task_context(kind: ScopeKind = ScopeKind.PRIVATE, native_scope_id: str = "u-1") -> TaskContext:
    scope = ScopeRef(
        "inst-1",
        "qq-main",
        kind,
        native_scope_id,
        "bot-1",
        "acc-1",
        f"conv-{native_scope_id}",
        f"sess-{native_scope_id}",
    )
    subject = SubjectRef("inst-1", SubjectKind.HUMAN, f"sub-{native_scope_id}")
    principal = AuthenticatedHostPrincipal("inst-1", "host-1", "qq-main", native_scope_id, "bot-1", "acc-1")
    actor = ResolvedIdentity(principal, subject, f"bind-{native_scope_id}", 1, 1)
    role = SubjectRef("inst-1", SubjectKind.BOT, "role-1")
    binding = RoleBinding(scope, role, revision=1)
    audience = AudienceRef(scope, (subject,))
    return TaskContext(actor, binding, audience)


class _DummyHostTool(FunctionTool):
    def __init__(self, name: str):
        super().__init__(
            name=name,
            description=f"host tool {name}",
            parameters={"type": "object", "properties": {"q": {"type": "string"}}},
        )

    async def call(self, context, **kwargs):
        return "{}"


class SystemPromptAndProactivePrefixTests(unittest.TestCase):
    def test_system_prompt_hash_invariant_with_and_without_presealed_style_and_minute_bucketed(self):
        rules = (
            ContextContribution(
                "expression-style:sig-comfort", "role.expression", "expression_style_rule",
                ContributionState.READY,
                json.dumps({
                    "signal_id": "sig-comfort", "dimension": "diction",
                    "proposal": "温柔安抚", "applicability": {"channels": ["private"], "intent": "comfort"},
                }, ensure_ascii=False, sort_keys=True, separators=(",", ":")),
            ),
            ContextContribution(
                "expression-style:sig-question", "role.expression", "expression_style_rule",
                ContributionState.READY,
                json.dumps({
                    "signal_id": "sig-question", "dimension": "diction",
                    "proposal": "直接给结论", "applicability": {"channels": ["private"], "intent": "question"},
                }, ensure_ascii=False, sort_keys=True, separators=(",", ":")),
            ),
        )

        class _StubStyleOwner:
            def capture(self, _ctx, at, *, policy=None):
                return {
                    "state": "ready",
                    "captured_at": stamp(at),
                    "references": [{"signal_id": "sig-comfort", "run_id": "r1"},
                                   {"signal_id": "sig-question", "run_id": "r1"}],
                    "rules_per_turn": 2,
                }

            def contributions(self, snap, _ctx, _at, *, policy=None, on_injection=None, candidate_pool=False):
                summary = ContextContribution(
                    "expression-style-context", "role.expression", "expression_style_context",
                    ContributionState.READY,
                    json.dumps({
                        "context_at": _minute_bucket_iso(snap["captured_at"]),
                        "rules_available": 2,
                        "rules_injected": 0 if candidate_pool else 2,
                        "selection_partial": False,
                        "learning_mode": "balanced",
                    }, ensure_ascii=False, sort_keys=True, separators=(",", ":")),
                )
                if candidate_pool:
                    return (summary, *rules)
                if on_injection is not None:
                    on_injection(("sig-comfort", "sig-question"))
                return (summary, *rules)

        messages = NS(
            role_profile_context=None,
            acquaintance=NS(card_contribution=lambda *_a, **_kw: None),
            knowledge=None, proactive_inspirations=None, relationship_profile_context=None,
            memory_context=None, relationship_context=None, life_context=None,
            role_growth_context=None, role_self_review_context=None, open_items_context=None,
            role_state_context=None, expression_style_context=_StubStyleOwner(),
            cross_window_context=None, sent_messages=None,
        )
        app = NS(
            messages=messages, runtime=None, tools=NS(group_participation=None),
            router=NS(profiles={}), background_history=None, memory=None,
            reply_settings=NS(snapshot=lambda *_a, **_kw: NS(values={
                REPLY_GROUP + ".style_prompt": "口吻自然简短，避免客套开场。",
                REPLY_GROUP + ".prompt_style_mode": "guided",
                REPLY_GROUP + ".enable_humanized_expression": True,
                REPLY_GROUP + ".humanized_expression_prompt": "像熟悉的朋友随手发消息。",
            })),
            perception_settings=NS(capture=lambda *_a: {"settings": {
                "guidance": "", "calendar_timezone": "Asia/Shanghai", "calendar_enabled": False,
                "current_time_enabled": True, "health_enabled": False,
                "platform_enabled": False, "model_route_enabled": False, "configured_modalities_enabled": False,
            }}),
        )
        ctx = _make_task_context(ScopeKind.PRIVATE)
        policy = ExpressionLearningSettings.from_values({
            "private_application_enabled": True, "group_application_enabled": True, "rules_per_turn": 2,
        })

        turns = (
            (None, datetime(2026, 12, 5, 10, 30, 11, 111111, tzinfo=timezone.utc)),
            ({"reply_intent": "answer", "reply_style": "normal"}, datetime(2026, 12, 5, 10, 30, 44, 999999, tzinfo=timezone.utc)),
            ({"reply_intent": "summarize", "reply_style": "serious"}, datetime(2026, 12, 5, 10, 30, 58, 500000, tzinfo=timezone.utc)),
        )
        sys_hashes = set()
        seen_context_ats = []
        with patch("companion_v2.expression.configuration.read_settings", return_value=policy):
            for idx, (decision, ts) in enumerate(turns):
                prompt = build_core_reply_prompt(
                    app, ctx, NS(text=f"turn-{idx}", event_id=f"ev-{idx}", at=ts),
                    at=ts, laya_decision=decision,
                )
                # Static expression_preferences hoisted to Layer-2 stable_instruction.
                self.assertIn("口吻自然简短", prompt.stable_instruction)
                self.assertNotIn("口吻自然简短", prompt.context_instruction)
                # Dynamic expression_style NEVER enters stable_instruction.
                self.assertNotIn("表达习惯参考", prompt.stable_instruction)
                self.assertNotIn("sig-comfort", prompt.stable_instruction)
                self.assertNotIn("sig-question", prompt.stable_instruction)
                sig = signature_for_payload(
                    "test-model",
                    [{"role": "system", "content": "角色基础人设。\n\n" + prompt.stable_instruction}],
                    [],
                )
                sys_hashes.add(sig.system_hash)
                for block in prompt.context_blocks:
                    if block.get("title") == "表达习惯参考":
                        ctx_mat = next(m["content"] for m in block["materials"] if m["kind"] == "expression_style_context")
                        seen_context_ats.append(ctx_mat["context_at"])

        self.assertEqual(len(sys_hashes), 1, "system_prompt hash must never change with/without presealed_style_decision")
        self.assertEqual(seen_context_ats, ["2026-12-05T10:30:00+00:00", "2026-12-05T10:30:00+00:00"])

    def test_proactive_compose_and_judge_share_identical_system_prompt_hash(self):
        ctx = _make_task_context(ScopeKind.PRIVATE)
        base_role = "你是角色A。\n\n【角色稳定档案】\n- 姓名：角色A\n- 性格：沉稳温柔"
        role_with_expr = base_role + "\n\n【回复表达】\n多用自然短句，不写客套收尾。"

        cleaned, suffix = split_proactive_role_instruction(role_with_expr)
        self.assertEqual(cleaned, base_role)
        self.assertIn("【回复表达】", suffix)

        thought = NS(summary="窗外起风了，随手问候", opportunity=NS(opportunity_id="opp-1", opened_at=NOW))
        job = NS(
            intent=NS(purpose="chat", thought=thought),
            context=ctx,
            role_instruction=role_with_expr,
            automatic_origin=None,
            interaction=None,
            administrator_test=False,
        )
        proactive_defaults = {
            field.field_id.removeprefix(PROACTIVE_GROUP + "."): field.default
            for field in proactive_config_fields()
        }
        prefs = ContactPreferences(None, dict(proactive_defaults, style_prompt="带一点轻松调侃"), NOW)
        compose_req = proactive_request_for(job, (), prefs, reactions_available=True, poke_available=True)

        judge_job_base = {
            "context": ctx,
            "purpose": "chat",
            "body": "外面起风了，记得添件外套。",
            "at": stamp(NOW),
            "local": {"local_date": "2026-12-05", "local_time": "18:30", "weekday": "星期六", "period": "晚上"},
            "confidence": 0.85,
            "note": "",
            "role_instruction": base_role,
            "observed_at": NOW,
            "cause_id": "judge-1",
            "records": (),
            "history": (),
            "dialogue": (),
            "last_reply": None,
        }
        judge_req_plain = judge_request(judge_job_base)
        judge_req_rich = judge_request({
            **judge_job_base,
            "role_instruction": role_with_expr,
            "expression_rules": ('{"signal_id":"s1","proposal":"简短自然"}',),
            "dedup_instruction": "注意去重。",
            "memory": (ContextContribution("m1", "memory", "pinned_fact", ContributionState.READY, '{"text":"喜欢热茶"}'),),
        })

        c_prof = contact_profile("primary")
        j_prof = persona_judge_profile("primary")
        self.assertEqual(c_prof.default_prompt, PROACTIVE_SHARED_TASK_PROMPT)
        self.assertEqual(j_prof.default_prompt, PROACTIVE_SHARED_TASK_PROMPT)

        def _wire_sig(req, task_prompt):
            wire = build_wire(
                NS(original=req, tools=(), tool_history=(), max_output_tokens=256,
                   task_prompt=task_prompt, record_prompt_snapshot=None),
                model_name="test-model",
            )
            sig = signature_for_payload("test-model", wire.messages, [])
            return sig.system_hash, wire.messages[0]["content"], wire.messages[1]["content"]

        c_hash, c_sys, c_usr = _wire_sig(compose_req, c_prof.default_prompt)
        j1_hash, j1_sys, j1_usr = _wire_sig(judge_req_plain, j_prof.default_prompt)
        j2_hash, j2_sys, j2_usr = _wire_sig(judge_req_rich, j_prof.default_prompt)

        self.assertEqual(c_hash, j1_hash, "proactive.compose and proactive.judge must share identical system_hash")
        self.assertEqual(j1_hash, j2_hash, "proactive.judge system_hash must stay invariant across optional materials")
        self.assertEqual(c_sys, j1_sys)
        self.assertIn("【角色稳定档案】", c_sys)
        self.assertIn(PROACTIVE_SHARED_SYSTEM_INSTRUCTION, c_sys)
        self.assertNotIn("【回复表达】", c_sys)
        self.assertIn("【回复表达】", c_usr)
        self.assertIn("【回复表达】", j2_usr)
        self.assertIn("主动表达风格补充", c_usr)
        self.assertIn("expression_style_rule", j2_usr)


class LosslessTailSlimmingAndGroupMemoryTests(unittest.IsolatedAsyncioTestCase):
    def test_native_participation_skips_duplicate_speaker_history_on_core_reply(self):
        ctx = _make_task_context(ScopeKind.GROUP, native_scope_id="grp-1")
        recent_rows = tuple(
            {"kind": "member", "speaker_id": f"member-{i}", "received_at": stamp(NOW - timedelta(seconds=60 - i * 5)),
             "text": f"这是一条较长的群聊历史原文消息内容编号{i}，" + ("细节" * 40), "event_id": f"hist-{i}"}
            for i in range(8)
        )
        participation = NS(
            runtime=None,
            admission=NS(native_participation_history=lambda *_a, **_kw: (recent_rows, ())),
            records=None,
            messages=NS(timezone_name="Asia/Shanghai"),
            _interjection_policy=lambda *_a: NS(feedback_enabled=False, address_words=()),
            behavior=NS(instruction=lambda *_a: ""),
        )
        native_input = NS(
            at=NOW, instruction="role", event_id="curr-1", text="大家今晚吃什么？",
            group_message_text="大家今晚吃什么？", images=(), merged_event_ids=(),
        )
        with patch("companion_v2.conversation.native_participation.group_participation_settings",
                   return_value={"group_context_max_age_hours": 48, "enable_group_repeat_follow": False}), \
             patch("companion_v2.conversation.native_participation.owner_key", return_value="grp-owner"), \
             patch("companion_v2.conversation.native_participation.group_hints", return_value=""), \
             patch("companion_v2.conversation.native_participation.observe", return_value={"facts": {"mood": {}}}), \
             patch("companion_v2.conversation.native_participation.observation_instruction", return_value=""), \
             patch("companion_v2.conversation.native_participation._speech_record", return_value={}), \
             patch("companion_v2.conversation.native_participation.interjection_state",
                   return_value={"enabled": False, "initiative": False}), \
             patch("companion_v2.conversation.native_participation.interjection_instruction", return_value=""), \
             patch("companion_v2.conversation.native_participation.compact_group_hints_facts",
                   side_effect=lambda *_a, **_kw: {"mentioned": False}), \
             patch("companion_v2.conversation.native_participation.compact_observation_facts", return_value={}), \
             patch("companion_v2.conversation.native_participation.compact_interjection_facts", return_value={}):
            legacy_turn = native_participation_turn(participation, ctx, native_input, {}, include_speaker_history=True)
            slim_turn = native_participation_turn(participation, ctx, native_input, {}, include_speaker_history=False)

        self.assertIn("[speaker_id=member-0]", legacy_turn["instruction"])
        self.assertIn("recent_speakers", legacy_turn["compact_facts"])
        self.assertNotIn("[speaker_id=member-0]", slim_turn["instruction"])
        self.assertNotIn("recent_speakers", slim_turn["compact_facts"])
        self.assertEqual(slim_turn["compact_facts"]["recent_speakers_count"], 8)
        self.assertEqual(slim_turn["compact_facts"]["current_speaker"], "grp-1")
        self.assertLess(len(slim_turn["instruction"]), len(legacy_turn["instruction"]) - 500)

    async def test_compacted_role_state_life_and_deduplicated_reminder_and_world_overlap(self):
        raw_state = {
            "simulation": {
                "state": "saved",
                "revision": 12,
                "updated_at": "2026-12-05T10:30:42.654321+00:00",
                "values": {
                    "energy": 72,
                    "hunger": "刚吃过午饭",
                    "health": None,
                    "sleep": None,
                    "busy": "",
                    "mood": "心情舒缓",
                    "location": "海港书屋",
                    "weather": "多云微风",
                    "cycle": None,
                    "conditions": [],
                },
            },
            "activities": {"items": [], "partial": False, "skipped": 0},
        }
        compact_state = _compact_role_state_payload(raw_state, now=NOW)
        self.assertEqual(compact_state["simulation"]["values"]["energy"], 72)
        self.assertEqual(compact_state["simulation"]["values"]["hunger"], "刚吃过午饭")
        self.assertEqual(compact_state["simulation"]["values"]["mood"], "心情舒缓")
        self.assertEqual(compact_state["simulation"]["updated_at"], "2026-12-05T10:30:00+00:00")
        self.assertNotIn("health", compact_state["simulation"]["values"])
        self.assertNotIn("conditions", compact_state["simulation"]["values"])
        self.assertNotIn("activities", compact_state)
        self.assertLess(len(encode(compact_state)), len(encode(raw_state)))

        raw_life = {
            "version": "conversation.life-context.v1",
            "context_key": "priv-1",
            "context_at": "2026-12-05T10:30:42.654321+00:00",
            "truncated": False,
            "skipped": 0,
            "reason": None,
            "items": [
                {"kind": "reading", "title": "银河铁道之夜", "status": "in_progress",
                 "revision": 3, "derivative_revision": 1, "notes": "", "empty_list": []},
            ],
        }
        compact_life = _compact_life_payload(raw_life)
        self.assertEqual(compact_life["items"][0]["title"], "银河铁道之夜")
        self.assertEqual(compact_life["context_at"], "2026-12-05T10:30:00+00:00")
        self.assertNotIn("version", compact_life)
        self.assertNotIn("truncated", compact_life)
        self.assertNotIn("skipped", compact_life)
        self.assertNotIn("notes", compact_life["items"][0])

        from astrbot.core.agent.message import TextPart
        event = NS(extra={}, unified_msg_origin="qq-main:FriendMessage:u-1")
        event.get_extra = lambda k, d=None: event.extra.get(k, d)
        prepared = {
            "context": _make_task_context(ScopeKind.PRIVATE),
            "perception_options": (False, False, False),
            "perception_context": json.dumps({
                "local_calendar_context": {
                    "local_date": "2026-12-05",
                    "local_time": "18:30",
                    "weekday": "星期六",
                    "period": "晚上",
                    "timezone": "Asia/Shanghai",
                    "holiday": {"status": "available", "label": "周末"},
                },
            }, ensure_ascii=False),
            "prompt_context_instruction": "\n\n【角色当前状态】\n原始",
            "prompt_context_blocks": (
                {"title": "角色当前状态", "materials": [{"kind": "role_state", "content": compact_state}]},
            ),
            "prompt_instruction": "\n\n【角色当前状态】\n原始",
        }
        event.extra[CORE_REPLY_CONTEXT_EXTRA] = {"prepared": prepared}
        req = NS(
            system_prompt="base",
            prompt="你好",
            extra_user_content_parts=[
                TextPart(text="<system_reminder>Current datetime: 2026-12-05 18:30 (星期六)</system_reminder>"),
                TextPart(text="<world_location>当前位置：海港书屋，天气：多云微风</world_location>"),
            ],
        )
        inject_core_reply_perception_policy(event, req)
        await inject_core_reply_perception_context(event, req)
        ctx_part = next(p for p in req.extra_user_content_parts if getattr(p, "text", "").startswith("<companion_v2_context>"))
        payload = json.loads(ctx_part.text.removeprefix("<companion_v2_context>\n").removesuffix("\n</companion_v2_context>"))
        cal = payload["conversation"]["local_calendar_context"]
        # Redundant date/time/weekday stripped when present verbatim in <system_reminder>; unique cues kept!
        self.assertNotIn("local_date", cal)
        self.assertNotIn("local_time", cal)
        self.assertNotIn("weekday", cal)
        self.assertEqual(cal["period"], "晚上")
        self.assertEqual(cal["timezone"], "Asia/Shanghai")
        # Duplicate role location/weather stripped from role_state; unique state cues kept & prepared unmutated!
        rs_vals = payload["companion_background"]["sections"][0]["materials"][0]["content"]["simulation"]["values"]
        self.assertNotIn("location", rs_vals)
        self.assertNotIn("weather", rs_vals)
        self.assertEqual(rs_vals["energy"], 72)
        self.assertEqual(rs_vals["hunger"], "刚吃过午饭")
        self.assertEqual(compact_state["simulation"]["values"]["location"], "海港书屋")

    def test_group_memory_tools_suppressed_when_prefer_memory_companion_active(self):
        clear_core_reply_tool_caches()
        ctx = _make_task_context(ScopeKind.GROUP, native_scope_id="grp-mc")
        gm_specs = tuple(
            ToolSpec(f"group.memory.{name}", f"gm {name}", encode({"type": "object", "properties": {}}))
            for name in ("query", "remember", "forget", "legacy.query", "operation")
        )

        def _make_session(prefer_mc: bool, delegated: bool, owner_module: str):
            mem_ctx = NS(
                delegated=lambda _c=None: delegated,
                ownership=lambda: {"owner": "external" if delegated else "self", "module": owner_module, "provider": owner_module},
            )
            tools = NS(
                group_participation=None,
                group_memory=NS(catalog_for=lambda _c: gm_specs),
                _group_memory_is_external=lambda _c=None: False,
                _memory_is_external=lambda _c=None: delegated,
                acquaintance=None, weather=None, semantic=None, external=None,
            )
            app = NS(
                runtime=None, tools=tools, messages=NS(memory_context=mem_ctx),
                require_running=lambda: None,
                config={"prefer_memory_companion_memory": prefer_mc},
            )
            event = NS(platform_meta=NS(name="onebot"), get_extra=lambda *_a: None)
            state = {"prepared": {"context": ctx, "event_id": "e1", "group_tool_profile": "full"}, "authorize": lambda _: None}
            return CoreReplyToolSession(event, state, app)

        s_delegated = _make_session(True, True, "astrbot_plugin_memory_companion")
        actions_delegated = {item.spec.action for item in s_delegated.catalog()}
        self.assertFalse(any(a.startswith("group.memory.") for a in actions_delegated))

        s_self = _make_session(False, False, "")
        actions_self = {item.spec.action for item in s_self.catalog()}
        self.assertTrue({s.action for s in gm_specs}.issubset(actions_self))


class SqliteThreadOffloadAndCacheTests(unittest.IsolatedAsyncioTestCase):
    async def test_scheduling_retained_limit_uses_bounded_offset_and_cache_and_offloads_tick(self):
        with tempfile.TemporaryDirectory() as tmp:
            runtime = StorageRuntime.open(data_root=Path(tmp), installation_id="sched-opt")
            try:
                sched = object.__new__(ContactSchedule)
                sched.runtime = runtime
                sched.tasks = NS(limits=NS(retained_tasks=3))
                self.assertFalse(sched._retained_tasks_at_limit(3))
                # Insert 3 rows -> write_epoch bumps -> cache invalidates -> limit reached.
                with runtime.transaction() as conn:
                    for i in range(3):
                        conn.execute(
                            "INSERT INTO execution_tasks "
                            "(task_id, origin_key, kind, lane, dedupe_key, request_hash, revision, state, generation, attempt_no, next_run_at, deadline_at, created_at, updated_at, record_json) "
                            "VALUES (?, 'k', 'test', 'background', ?, ?, 1, 'succeeded', 1, 0, ?, ?, ?, ?, '{}')",
                            (f"t-{i}", f"dedupe-{i}", f"hash-{i}", stamp(NOW), stamp(NOW + timedelta(minutes=5)), stamp(NOW), stamp(NOW)),
                        )
                self.assertTrue(sched._retained_tasks_at_limit(3))
                # Second call with unchanged write_epoch hits cached_read without querying SQLite!
                with patch.object(runtime, "read_one", side_effect=AssertionError("must hit epoch cache")):
                    self.assertTrue(sched._retained_tasks_at_limit(3))

                # advance_async runs _begin_tick_offload off the event loop thread.
                loop_tid = threading.get_ident()
                seen_tid = {}
                sched._closed = False
                sched._advancing = False
                sched._planning = None
                sched._workers = {}
                sched._judges = {}
                sched._maintenance_contexts = {}
                sched._cursor = 0
                sched._native_cursor = 0
                sched._reap_completed_workers = lambda: None
                sched._dispatch_maintenance_sources = lambda _p: None

                def _offload(*_args):
                    seen_tid["offload"] = threading.get_ident()
                    return ("ready", None, ())

                sched._begin_tick_offload = _offload
                await sched.advance_async()
                self.assertNotEqual(seen_tid["offload"], loop_tid)
            finally:
                runtime.close()

    async def test_mobile_together_uses_indexed_range_scan_epoch_cache_and_async_offload(self):
        with tempfile.TemporaryDirectory() as tmp:
            runtime = StorageRuntime.open(data_root=Path(tmp), installation_id="mt-opt")
            try:
                scope = _make_task_context(ScopeKind.PRIVATE, native_scope_id="777").scope
                with runtime.transaction() as conn:
                    conn.execute(
                        "INSERT INTO runtime_metadata(key, value) VALUES (?, ?)",
                        ("host.multi.active:t1", encode(scope)),
                    )
                seen_queries = []
                real_read_all = runtime.read_all

                def _spy_read_all(sql, params=()):
                    seen_queries.append((sql, params))
                    return real_read_all(sql, params)

                runtime.read_all = _spy_read_all
                app = NS(state="running", runtime=runtime)
                session = NS(application=app, profile=NS(target=None))
                controller = NS(
                    _multi_host=True, _terminated=False, runtime=runtime, session=session,
                    settings=NS(targets=()), authority=None, now=lambda: NOW,
                )
                bridge = MobileTogetherBridge(controller)
                bridge._target_context = lambda uid: (session, app, _make_task_context(ScopeKind.PRIVATE, uid))

                first = bridge.pairing_candidates()
                self.assertEqual(first, ("777",))
                self.assertTrue(seen_queries)
                self.assertNotIn("LIKE", seen_queries[0][0].upper())
                self.assertIn("key >= ? AND key < ?", seen_queries[0][0])

                # Repeat call hits write-epoch TTL cache with zero SQLite reads!
                before_count = len(seen_queries)
                self.assertEqual(bridge.pairing_candidates(), ("777",))
                self.assertEqual(len(seen_queries), before_count)

                # DB write increments _write_epoch -> instant invalidation!
                scope2 = _make_task_context(ScopeKind.PRIVATE, native_scope_id="888").scope
                with runtime.transaction() as conn:
                    conn.execute(
                        "INSERT INTO runtime_metadata(key, value) VALUES (?, ?)",
                        ("host.multi.active:t2", encode(scope2)),
                    )
                self.assertEqual(bridge.pairing_candidates(), ("777", "888"))
                self.assertGreater(len(seen_queries), before_count)

                # Async wrapper runs off the event loop thread.
                loop_tid = threading.get_ident()
                tids = {}
                real_pc = bridge.pairing_candidates
                bridge.pairing_candidates = lambda: (tids.setdefault("t", threading.get_ident()), real_pc())[1]
                res = await bridge.pairing_candidates_async()
                self.assertEqual(res, ("777", "888"))
                self.assertNotEqual(tids["t"], loop_tid)
            finally:
                runtime.close()

    async def test_image_access_together_bridge_tools_async_and_planning_offload(self):
        loop_tid = threading.get_ident()
        seen = {}

        # 1. image_access caches verified state per write_epoch without redundant SQLite reads.
        with tempfile.TemporaryDirectory() as tmp:
            runtime = StorageRuntime.open(data_root=Path(tmp), installation_id="img-opt")
            try:
                ctx = _make_task_context(ScopeKind.PRIVATE)
                repo = CapabilityRepository(runtime)
                pkg = CapabilityPackageDescriptor("image", "native-image", "companion", "1", "h", IMAGE_CAPABILITIES)
                repo.register_descriptor(pkg, registered_at=NOW).unwrap()
                repo.acquire(extension_id="image", package_id=pkg.package_id, package_version="1", expected_revision=0, observed_at=NOW).unwrap()
                ensure_image_access(runtime, ctx, observed_at=NOW)
                ensure_image_access(runtime, ctx, observed_at=NOW)
                with patch("astrbot_host.image_access._needs_image_access_write", side_effect=AssertionError("must hit verified cache")):
                    ensure_image_access(runtime, ctx, observed_at=NOW)
            finally:
                runtime.close()

        # 2. TogetherActivityMethods reuses one long-lived MobileTogetherBridge and offloads async lookup.
        with tempfile.TemporaryDirectory() as tmp:
            runtime = StorageRuntime.open(data_root=Path(tmp), installation_id="tog-reuse")
            try:
                scope = _make_task_context(ScopeKind.PRIVATE, native_scope_id="777").scope
                with runtime.transaction() as conn:
                    conn.execute(
                        "INSERT INTO runtime_metadata(key, value) VALUES (?, ?)",
                        ("host.multi.active:t1", encode(scope)),
                    )
                app = NS(state="running", runtime=runtime)
                session = NS(application=app, profile=NS(target=None))
                controller = NS(
                    _multi_host=True, _terminated=False, runtime=runtime, session=session,
                    settings=NS(targets=()), authority=None, now=lambda: NOW,
                )

                class _StubTogether(TogetherActivityMethods):
                    def __init__(self, ctrl):
                        self.controller = ctrl
                        self.primary_user_id = ""

                tog = _StubTogether(controller)
                b1 = tog._mobile_together_bridge()
                b2 = tog._mobile_together_bridge()
                self.assertIs(b1, b2)
                b1._target_context = lambda uid: (session, app, _make_task_context(ScopeKind.PRIVATE, uid))
                real_core = b1.core_pairing_candidates
                call_tids = []

                def _spy_core():
                    call_tids.append(threading.get_ident())
                    return real_core()

                b1.core_pairing_candidates = _spy_core
                resolved_uid = await tog._resolve_primary_user_id_async()
                self.assertEqual(resolved_uid, "777")
                self.assertTrue(call_tids)
                self.assertNotEqual(call_tids[0], loop_tid)
                # Second call reuses the same bridge cache without re-scanning runtime_metadata.
                with patch.object(runtime, "read_all", side_effect=AssertionError("must hit bridge pairing cache")):
                    self.assertEqual(b1.pairing_candidates(), ("777",))
            finally:
                runtime.close()

        # 3. inject_core_reply_tools_async runs core_image_tools & reference material prefetch off loop.
        ctx = _make_task_context(ScopeKind.PRIVATE, "u-img")
        ev = NS(unified_msg_origin="qq-main:FriendMessage:u-img", extra={})
        ev.get_extra = lambda k, d=None: ev.extra.get(k, d)
        ev.set_extra = lambda k, v: ev.extra.__setitem__(k, v)
        ev.extra[CORE_REPLY_CONTEXT_EXTRA] = {
            "prepared": {
                "context": ctx,
                "event_id": "evt-img-async",
                "channel": "private",
                "private_tool_profile": "full",
                "native_input": NS(at=NOW, event_id="evt-img-async", text="你好", images=()),
            },
            "authorize": lambda *_a, **_kw: True,
        }
        img_spec = _OfferedTool(
            ToolSpec("image.generate", "gen", encode({"type": "object", "properties": {"prompt": {"type": "string"}}})),
            "image",
        )
        req = NS(func_tool=None, system_prompt="")

        class _RefOwner:
            def prompt_material(self, _ctx, local_date=None):
                seen["ref_tid"] = threading.get_ident()
                return {"wardrobe": [{"name": "风衣"}]}

        fake_app = NS(
            runtime=NS(),
            tasks=NS(now=lambda: NOW),
            tools=NS(semantic=None, catalog=(), external=None, agenda=False),
            messages=NS(reference_materials=_RefOwner(), timezone_name="Asia/Shanghai"),
            native_tool_port=None,
            phone_actions=None,
        )

        from companion_v2.conversation.media.output_settings import DEFAULTS as IMAGE_OUTPUT_DEFAULTS

        def _spy_core_image_tools(sess, catalog):
            seen["img_tools_tid"] = threading.get_ident()
            return (img_spec,), {**IMAGE_OUTPUT_DEFAULTS, "trigger_mode": "auto", "image_delivery_mode": "auto_send"}

        with patch("astrbot_host.content_access.ensure_content_access"), \
                patch("astrbot_host.game_access.ensure_game_access"), \
                patch("astrbot_host.image_access.ensure_image_access"), \
                patch.object(CoreReplyToolSession, "catalog", return_value=(img_spec,)), \
                patch("astrbot_host.core_reply_image_prompt.core_image_tools", side_effect=_spy_core_image_tools), \
                patch("astrbot_host.core_reply_image_prompt.image_scene_context_requested", return_value=False):
            mounted = await inject_core_reply_tools_async(ev, req, application=fake_app)
        self.assertIn("image.generate", mounted)
        self.assertNotEqual(seen["img_tools_tid"], loop_tid)
        self.assertNotEqual(seen["ref_tid"], loop_tid)

        # 4. CalendarPlanning.advance_async offloads _probe_role_opportunity and safely reaps failed workers.
        planner = object.__new__(CalendarPlanning)
        planner.closed = False
        planner.workers = {}
        planner.results = {}
        planner.cursor = 0
        planner.gateway = NS(router=NS(profiles={PLANNING_KIND: object()}))
        planner.tasks = NS(now=lambda: NOW)
        planner._role_bindings = lambda: {"role-1": ()}

        async def _boom():
            raise RuntimeError("boom")

        failed_worker = asyncio.create_task(_boom())
        with self.assertRaises(RuntimeError):
            await failed_worker
        planner.workers["role-1"] = failed_worker

        def _spy_probe(rk, rb, at):
            seen["plan_probe"] = threading.get_ident()
            return ("checked", None)

        planner._probe_role_opportunity = _spy_probe
        await planner.advance_async()
        # Failed worker must be popped before exception inspection and never kill scheduling.
        self.assertNotIn("role-1", planner.workers)
        self.assertEqual(planner.results["role-1"]["state"], "failed")
        self.assertNotEqual(seen["plan_probe"], loop_tid)

        # Fencing errors still propagate after popping the worker slot.
        from companion_v2.execution.models import TaskError

        async def _fenced():
            raise TaskError("supervisor_fenced", "fenced")

        fenced_worker = asyncio.create_task(_fenced())
        with self.assertRaises(TaskError):
            await fenced_worker
        planner.workers["role-1"] = fenced_worker
        with self.assertRaises(TaskError):
            await planner.advance_async()
        self.assertNotIn("role-1", planner.workers)

    def test_growth_and_self_review_pinned_prefix_byte_identical_across_microseconds(self):
        ctx = _make_task_context(ScopeKind.PRIVATE, "u-pin")

        class _GrowthOwner:
            def capture(self, _ctx, at, **_kw):
                return {"state": "ready", "captured_at": stamp(at)}

            def contributions(self, snap, _ctx, _at):
                return (
                    ContextContribution(
                        "role-growth-context", "role.growth", "role_growth_context",
                        ContributionState.READY,
                        json.dumps({"context_at": snap["captured_at"], "selection_partial": False}),
                    ),
                    ContextContribution(
                        "growth:1", "role.growth", "role_growth_goal",
                        ContributionState.READY,
                        json.dumps({"summary": "练习水彩画"}),
                    ),
                )

        class _SelfReviewOwner:
            def capture(self, _ctx, at, **_kw):
                return {"state": "ready", "captured_at": stamp(at)}

            def contributions(self, snap, _ctx, _at):
                return (
                    ContextContribution(
                        "self-review-context", "role.self_review", "self_review_context",
                        ContributionState.READY,
                        json.dumps({"context_at": snap["captured_at"], "selection_partial": False}),
                    ),
                    ContextContribution(
                        "self-review:1", "role.self_review", "self_review_guidance",
                        ContributionState.READY,
                        json.dumps({"observation": "少说客套话", "next_action": "直接接话"}),
                    ),
                )

        messages = NS(
            role_profile_context=None,
            acquaintance=NS(card_contribution=lambda *_a, **_kw: None),
            knowledge=None, proactive_inspirations=None, relationship_profile_context=None,
            memory_context=None, relationship_context=None, life_context=None,
            role_growth_context=_GrowthOwner(), role_self_review_context=_SelfReviewOwner(),
            open_items_context=None, role_state_context=None, expression_style_context=None,
            cross_window_context=None, sent_messages=None,
        )
        app = NS(
            messages=messages, runtime=None, tools=NS(group_participation=None),
            router=NS(profiles={}), background_history=None, memory=None,
            reply_settings=NS(snapshot=lambda *_a, **_kw: NS(values={
                REPLY_GROUP + ".style_prompt": "",
                REPLY_GROUP + ".prompt_style_mode": "off",
                REPLY_GROUP + ".enable_humanized_expression": False,
                REPLY_GROUP + ".humanized_expression_prompt": "",
            })),
            perception_settings=NS(capture=lambda *_a: {"settings": {
                "guidance": "", "calendar_timezone": "Asia/Shanghai", "calendar_enabled": False,
                "current_time_enabled": False, "health_enabled": False, "life_activity_limit": 0,
            }}),
        )
        t1 = datetime(2026, 12, 5, 10, 30, 10, 123456, tzinfo=timezone.utc)
        t2 = datetime(2026, 12, 5, 10, 30, 12, 987654, tzinfo=timezone.utc)
        p1 = build_core_reply_prompt(app, ctx, NS(text="第一句", event_id="e1", at=t1), at=t1)
        pin_cache = getattr(app, "_daily_pin_cache", None)
        self.assertIsNotNone(pin_cache)
        entries_after_t1 = len(pin_cache._entries)
        p2 = build_core_reply_prompt(app, ctx, NS(text="第二句", event_id="e2", at=t2), at=t2)
        self.assertEqual(len(pin_cache._entries), entries_after_t1)
        self.assertEqual(p1.stable_instruction, p2.stable_instruction)
        self.assertEqual(digest(p1.stable_instruction), digest(p2.stable_instruction))
        self.assertIn("练习水彩画", p1.stable_instruction)
        self.assertIn("少说客套话", p1.stable_instruction)
        self.assertNotIn("context_at", p1.stable_instruction)
        self.assertNotIn("123456", p1.stable_instruction)
        self.assertNotIn("987654", p2.stable_instruction)


class ToolCachingTelemetryAndHistoryRepairTests(unittest.IsolatedAsyncioTestCase):
    def test_cached_tool_wrappers_and_fast_toolset_speedup_and_isolation(self):
        clear_core_reply_tool_caches()
        host_tools = [_DummyHostTool(f"host_tool_{i:03d}") for i in range(70)]
        send_orig = SendMessageToUserTool()
        host_tools.append(send_orig)
        specs = [
            _OfferedTool(
                ToolSpec(f"custom.action_{i:02d}", f"Action {i} description", encode({
                    "type": "object",
                    "properties": {"arg": {"type": "string", "description": "value"}},
                    "required": ["arg"],
                })),
                "custom",
            )
            for i in range(56)
        ]
        sess_a = NS(application=NS(native_tool_port=None), call=lambda *a: None)
        sess_b = NS(application=NS(native_tool_port=None), call=lambda *a: None)

        # Warm cache once.
        warm_tools = [CoreReplyFunctionTool.bind_cached(sess_a, item) for item in specs]
        ts_slow_start = time.perf_counter()
        slow_ts = ToolSet(tools=sorted([*host_tools, *warm_tools], key=lambda t: t.name))
        slow_ms = (time.perf_counter() - ts_slow_start) * 1000

        # Measure cached bind + fast ToolSet + cached send-tool wrap on a fresh event.
        ev = NS(unified_msg_origin="qq-main:FriendMessage:u-1", extra={})
        ev.get_extra = lambda k, d=None: ev.extra.get(k, d)
        ev.extra[CORE_REPLY_CONTEXT_EXTRA] = {"prepared": {"channel": "private"}}
        req = NS(func_tool=None)

        fast_start = time.perf_counter()
        bound_b = [CoreReplyFunctionTool.bind_cached(sess_b, item) for item in specs]
        req.func_tool = build_fast_toolset(sorted([*host_tools, *bound_b], key=lambda t: t.name))
        self.assertTrue(inject_core_reply_send_tool(ev, req))
        fast_ms = (time.perf_counter() - fast_start) * 1000

        # Exact schema parity and per-session isolation.
        self.assertEqual(len(req.func_tool.tools), len(slow_ts.tools))
        self.assertEqual(req.func_tool.names(), slow_ts.names())
        self.assertIs(bound_b[0]._session, sess_b)
        self.assertIs(warm_tools[0]._session, sess_a)
        wrapped_send = req.func_tool.get_tool("send_message_to_user")
        self.assertIsInstance(wrapped_send, CurrentReplySendTool)
        self.assertIs(wrapped_send._event, ev)
        # Cached rebuild must be dramatically faster than Pydantic ToolSet validation.
        self.assertLess(fast_ms, max(25.0, slow_ms * 0.25), f"fast={fast_ms:.2f}ms slow={slow_ms:.2f}ms")

        # Mutating returned tool.parameters must NOT pollute cached prototypes for later turns.
        bound_b[0].parameters["properties"]["arg"]["description"] = "MUTATED"
        bound_c = CoreReplyFunctionTool.bind_cached(sess_a, specs[0])
        self.assertEqual(bound_c.parameters["properties"]["arg"]["description"], "value")

        wrapped_send.parameters["properties"]["mutated_field"] = {"type": "string"}
        ev2 = NS(unified_msg_origin="qq-main:FriendMessage:u-2", extra={})
        ev2.get_extra = lambda k, d=None: ev2.extra.get(k, d)
        ev2.extra[CORE_REPLY_CONTEXT_EXTRA] = {"prepared": {"channel": "private"}}
        req2 = NS(func_tool=build_fast_toolset([send_orig]))
        self.assertTrue(inject_core_reply_send_tool(ev2, req2))
        wrapped_send_2 = req2.func_tool.get_tool("send_message_to_user")
        self.assertNotIn("mutated_field", wrapped_send_2.parameters.get("properties", {}))

    def test_telemetry_offloads_signature_hashing_from_main_thread_and_survives_reversed_flush(self):
        with tempfile.TemporaryDirectory() as tmp:
            runtime = StorageRuntime.open(data_root=Path(tmp), installation_id="tele-opt")
            try:
                ctx = _make_task_context(ScopeKind.PRIVATE)
                event = NS(extra={})
                event.get_extra = lambda k, d=None: event.extra.get(k, d)
                event.set_extra = lambda k, v: event.extra.__setitem__(k, v)
                event.extra[CORE_REPLY_CONTEXT_EXTRA] = {
                    "prepared": {
                        "context": ctx,
                        "event_id": "evt-tele-1",
                        "turn_id": "core-reply:tele-1",
                        "native_input": NS(at=NOW),
                        "context_materials": (),
                        "preparation_steps": (),
                    },
                }
                req = NS(
                    model="test-model",
                    system_prompt="static sys prompt",
                    prompt="hello",
                    contexts=[{"role": "user", "content": "msg " * 20} for _ in range(20)],
                    image_urls=[],
                    audio_urls=[],
                    extra_user_content_parts=[],
                    func_tool=build_fast_toolset([_DummyHostTool("alpha")]),
                )
                submitted = []
                with patch("astrbot_host.core_reply_telemetry.signature_for_payload",
                           side_effect=AssertionError("must NOT hash synchronously on MainThread")):
                    state = prepare_core_reply_telemetry(
                        event, req, application=NS(runtime=runtime), submit=submitted.append, now=lambda: NOW,
                    )
                self.assertIsNotNone(state)
                self.assertTrue(submitted, "signature job must be submitted to background observer")
                self.assertIsNone(state["record"]["request_hook_signature"])

                # Mutating req.contexts in place after capture must not alter or race with background hashing.
                original_sig = dict(state["record"])
                req.contexts[0]["content"] = "MUTATED ON MAIN THREAD"
                req.contexts.clear()

                # Trigger a snapshot and flush callbacks in REVERSED order:
                # _persist() must still resolve request_hook_signature before recording!
                _snapshot(state)
                for fn in reversed(submitted):
                    fn()
                saved = observations_for_role(runtime, ctx)[0]
                self.assertIsInstance(saved["request_hook_signature"], dict)
                self.assertIn("system_hash", saved["request_hook_signature"])
                self.assertIn("tools_hash", saved["request_hook_signature"])
                self.assertEqual(saved["request_hook_signature"]["context_material_count"], 20)
            finally:
                runtime.close()


if __name__ == "__main__":
    unittest.main()
