"""Comprehensive tests for Issue #730 Batch 13:
1. Unified 12-module ContextBudgetConfig separating user policy vs hard caps.
2. Role-level customizable MODEL_FAILURE_NOTICE & FRAMEWORK_GUARD_REPLACEMENT (anti-OOC).
3. In-memory last-3-turns live injection chunk inspector (0 SQLite writes, 0 KV-Cache byte change).
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
import hashlib
import json
import sqlite3
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import pytest

from astrbot_host.core_reply import CORE_REPLY_CONTEXT_EXTRA
from astrbot_host.core_reply_perception import (
    inject_core_reply_perception_context,
    inject_core_reply_perception_policy,
)
from astrbot_host.core_reply_presentation import present_text_parts
from companion_v2.configuration.models import ConfigLayer, ConfigTarget, ConfigurationError
from companion_v2.conversation.context_budgets import (
    ContextBudgetConfig,
    HARD_CAP_AWARENESS_CHARS,
    HARD_CAP_GROWTH_CHARS,
    HARD_CAP_HUMANIZED_CHARS,
    HARD_CAP_HUMANIZED_FACETS,
    HARD_CAP_INSPIRATIONS_ITEMS,
    HARD_CAP_LIFE_JOURNALS_PER_KIND,
    HARD_CAP_LIFE_MAX_CHARS,
    HARD_CAP_OPEN_ITEMS,
    HARD_CAP_PRIVATE_REPLY_BEFORE_TURNS,
    HARD_CAP_PROACTIVE_PLAN_ITEMS,
    HARD_CAP_RELATIONSHIP_ITEMS,
    HARD_CAP_SELF_REVIEW_ITEMS,
    HARD_CAP_SENT_HISTORY_ROUNDS,
    HARD_CAP_STATE_DIALOGUE_ITEMS,
    MODULE_ORDER,
    resolve_budget_value,
)
from companion_v2.conversation.generation import MODEL_FAILURE_NOTICE, model_failure_notice
from companion_v2.conversation.live_injection_inspector import (
    LiveInjectionInspector,
    MAX_TURNS_PER_WINDOW,
    MAX_WINDOWS,
    get_live_injection_inspector,
    record_core_reply_live_injection,
    window_key_for,
)
from companion_v2.conversation.reply_preparation import prepare_reply
from companion_v2.conversation import reply_settings
from companion_v2.conversation.segmentation import SegmentationPolicy
from companion_v2.conversation.text_processing import (
    FRAMEWORK_GUARD_REPLACEMENT,
    MAX_FALLBACK_NOTICE_CHARS,
    ReplyTextPolicy,
    text_policy,
)
from companion_v2.execution.models import TaskError
from companion_v2.foundation.refs import OperationRef, ScopeKind, ScopeRef, SubjectKind, SubjectRef, VersionRef
from companion_v2.role_work.state import humanized
from companion_v2.conversation.flow import ConversationPolicy
from tests.multi_host_support import MultiFixture, multi_config
from tests.test_host_application import HostFixture


NOW = datetime(2026, 12, 5, 14, 30, tzinfo=timezone.utc)


class _Query(dict):
    def getlist(self, key):
        return [self[key]] if key in self else []


async def _call_api(handler, *, username="config-admin", query=None):
    async def read():
        return b"{}"

    with patch(
        "astrbot_host.configuration_api.request",
        SimpleNamespace(username=username, query=_Query(query or {}), body=read),
    ):
        return await handler()


# ---------------------------------------------------------------------------
# 1. Unified 12-module ContextBudgetConfig (policy vs hard cap separation)
# ---------------------------------------------------------------------------


def test_context_budget_config_exposes_all_twelve_modules_and_clamps_hard_caps():
    config = ContextBudgetConfig.from_settings(
        perception={
            "sent_history_round_limit": 999,
            "life_max_chars": 99999,
            "life_diary_limit": 99,
            "private_reply_before_turns": 100,
            "relationship_context_limit": 50,
            "growth_context_max_chars": 50000,
            "self_review_context_limit": 20,
            "open_items_context_limit": 10,
            "awareness_context_max_chars": 9999,
            "inspirations_context_limit": 99,
        },
        proactive={
            "generation_history_limit": 8,
            "history_max_chars": 1800,
            "planning_history_material_limit": 99,
            "writing_history_material_limit": 8,
        },
        state={
            "maintenance_dialogue_limit": 200,
            "humanized_state_max_facets": 99,
            "humanized_state_max_chars": 9999,
        },
        memory={
            "context_items": 8,
            "context_chars": 6000,
            "core_items": 8,
            "core_chars": 2400,
        },
    )
    payload = config.to_payload()
    assert payload["module_count"] == 12
    assert tuple(m["module_id"] for m in payload["modules"]) == MODULE_ORDER

    by_key = {entry["key"]: entry for mod in payload["modules"] for entry in mod["entries"]}
    assert by_key["sent_history_round_limit"]["configured"] == 999
    assert by_key["sent_history_round_limit"]["hard_cap"] == HARD_CAP_SENT_HISTORY_ROUNDS
    assert by_key["sent_history_round_limit"]["effective"] == HARD_CAP_SENT_HISTORY_ROUNDS
    assert by_key["sent_history_round_limit"]["clamped"] is True
    assert by_key["sent_history_round_limit"]["clamp_reason"] == "hard_cap"

    assert by_key["life_max_chars"]["effective"] == HARD_CAP_LIFE_MAX_CHARS
    assert by_key["life_diary_limit"]["effective"] == HARD_CAP_LIFE_JOURNALS_PER_KIND
    assert by_key["private_reply_before_turns"]["effective"] == HARD_CAP_PRIVATE_REPLY_BEFORE_TURNS
    assert by_key["relationship_context_limit"]["effective"] == HARD_CAP_RELATIONSHIP_ITEMS
    assert by_key["growth_context_max_chars"]["effective"] == HARD_CAP_GROWTH_CHARS
    assert by_key["self_review_context_limit"]["effective"] == HARD_CAP_SELF_REVIEW_ITEMS
    assert by_key["open_items_context_limit"]["effective"] == HARD_CAP_OPEN_ITEMS
    assert by_key["awareness_context_max_chars"]["effective"] == HARD_CAP_AWARENESS_CHARS
    assert by_key["inspirations_context_limit"]["effective"] == HARD_CAP_INSPIRATIONS_ITEMS
    assert by_key["planning_history_material_limit"]["effective"] == HARD_CAP_PROACTIVE_PLAN_ITEMS
    assert by_key["maintenance_dialogue_limit"]["effective"] == HARD_CAP_STATE_DIALOGUE_ITEMS
    assert by_key["humanized_state_max_facets"]["effective"] == HARD_CAP_HUMANIZED_FACETS
    assert by_key["humanized_state_max_chars"]["effective"] == HARD_CAP_HUMANIZED_CHARS
    assert payload["clamped_count"] >= 13


def test_context_budget_config_flags_cross_field_parent_budget_clamping():
    config = ContextBudgetConfig.from_settings(
        perception={
            "life_max_chars": 1200,
            "life_diary_max_chars": 4000,
            "life_journal_limit": 2,
            "life_diary_limit": 4,
        },
        proactive={
            "generation_history_limit": 0,
            "history_max_chars": 1800,
            "planning_history_material_limit": 6,
            "writing_history_material_limit": 8,
        },
    )
    by_key = {entry["key"]: entry for mod in config.to_payload()["modules"] for entry in mod["entries"]}
    assert by_key["life_diary_max_chars"]["effective"] == 1200
    assert by_key["life_diary_max_chars"]["clamped"] is True
    assert by_key["life_diary_max_chars"]["clamp_reason"] == "parent_budget"

    assert by_key["life_diary_limit"]["effective"] == 2
    assert by_key["life_diary_limit"]["clamped"] is True
    assert by_key["life_diary_limit"]["clamp_reason"] == "parent_budget"

    assert by_key["planning_history_material_limit"]["effective"] == 0
    assert by_key["planning_history_material_limit"]["clamped"] is True
    assert by_key["planning_history_material_limit"]["clamp_reason"] == "parent_budget"
    assert by_key["writing_history_material_limit"]["effective"] == 0
    assert by_key["writing_history_material_limit"]["clamp_reason"] == "parent_budget"


def test_humanized_state_custom_facet_and_char_budgets_respect_hard_caps():
    simulation = {
        "state": "saved",
        "values": {
            "energy": 18,
            "mood": "平稳",
            "sleep": "睡得浅",
            "health": "有点乏力",
            "hunger": "有点饿",
            "conditions": [
                {"kind": "mood", "text": "余韵还在"},
                {"kind": "other", "text": "刚洗完澡"},
                {"kind": "other", "text": "手边的书读了一半"},
            ],
        },
    }
    # 0 preserves exact band defaults
    assert humanized.budget("standard", max_facets=0, max_chars=0) == humanized.budget("standard")
    # Explicit user policy overrides within hard caps
    assert humanized.budget("strong", max_facets=1, max_chars=260) == (1, 260)
    # Over-cap values clamp safely to hard caps
    assert humanized.budget("strong", max_facets=99, max_chars=99999) == (
        HARD_CAP_HUMANIZED_FACETS,
        HARD_CAP_HUMANIZED_CHARS,
    )
    narrowed = humanized.facets(simulation, intensity=80, max_facets=1)
    assert len(narrowed) == 1
    rendered = humanized.instruction(simulation, intensity=80, max_facets=2, max_chars=240)
    assert rendered
    assert len(rendered) <= 240

    # Validation enforces integer bounds
    validated = humanized.validate_settings({
        **humanized.DEFAULTS,
        "humanized_state_max_facets": 3,
        "humanized_state_max_chars": 500,
    })
    assert validated["humanized_state_max_facets"] == 3
    assert validated["humanized_state_max_chars"] == 500
    with pytest.raises(ValueError):
        humanized.validate_settings({**humanized.DEFAULTS, "humanized_state_max_facets": 9})
    with pytest.raises(ValueError):
        humanized.validate_settings({**humanized.DEFAULTS, "humanized_state_max_chars": 1201})


# ---------------------------------------------------------------------------
# 2. Role-level customizable fallback & guard copy (anti-OOC)
# ---------------------------------------------------------------------------


def test_custom_fallback_and_guard_copy_with_backward_compatible_defaults():
    # Blank templates keep exact historical defaults
    default_policy = text_policy({})
    assert default_policy.effective_framework_guard_replacement == FRAMEWORK_GUARD_REPLACEMENT
    assert model_failure_notice("model_timeout") == MODEL_FAILURE_NOTICE + "（模型响应超时了）"
    assert model_failure_notice("model_usage_unknown", custom_notice="   ") == MODEL_FAILURE_NOTICE

    # Custom model failure notice: plain (anti-OOC) and with {reason}
    custom_ooc_free = "信号刚刚卡了一下，等我缓两秒再跟你说呀。"
    assert model_failure_notice("model_timeout", custom_notice=custom_ooc_free) == custom_ooc_free
    with_reason = "信号断了一下（{reason}），晚点我再找你。"
    assert "超时" in model_failure_notice("model_timeout", custom_notice=with_reason)
    assert "{reason}" not in model_failure_notice("model_usage_unknown", custom_notice=with_reason)

    # Custom framework guard replacement across framework_guard, prepare_reply & present_text_parts
    custom_guard = "唔，刚刚走神说乱了，我重新整理一下再回你。"
    policy = text_policy({
        "framework_guard_replacement": custom_guard,
        "model_failure_notice": custom_ooc_free,
    })
    tb = 'Traceback (most recent call last):\n  File "app.py", line 10, in run\nRuntimeError: boom'
    cleaned, leaked = policy.framework_guard(tb)
    assert leaked is True
    assert cleaned == custom_guard

    prepared = prepare_reply(tb, SegmentationPolicy(), policy)
    assert prepared.parts == (custom_guard,)

    presented_guard = present_text_parts(tb, policy)
    assert presented_guard == (custom_guard,)

    # Host provider failure dump is rewritten ONLY when custom model_failure_notice is set
    host_dump = "AstrBot 请求失败。错误类型: RateLimitError，错误信息: 429 too many requests"
    assert present_text_parts(host_dump, default_policy) == (host_dump,)
    assert present_text_parts(host_dump, policy) == (custom_ooc_free,)

    # Safety & length validation rejects abusive templates
    with pytest.raises(ValueError):
        ReplyTextPolicy(model_failure_notice="字" * (MAX_FALLBACK_NOTICE_CHARS + 1))
    with pytest.raises(ValueError):
        ReplyTextPolicy(framework_guard_replacement="带有控制字符\x00文案")
    with pytest.raises(ValueError):
        ReplyTextPolicy(framework_guard_replacement=tb)

    # Backward compatibility: legacy snapshots omitting the 2 new fields validate cleanly
    legacy_payload = {
        field.field_id.removeprefix(reply_settings.GROUP + "."): field.default
        for field in reply_settings.configuration_fields(SegmentationPolicy(), False, 0)
        if field.field_id.removeprefix(reply_settings.GROUP + ".")
        not in ("model_failure_notice", "framework_guard_replacement")
    }
    validated = reply_settings.validate(legacy_payload)
    assert isinstance(validated, SegmentationPolicy)
    legacy_text_policy = text_policy(legacy_payload)
    assert legacy_text_policy.model_failure_notice == ""
    assert legacy_text_policy.framework_guard_replacement == ""


class CustomFailureNoticeHostTests(HostFixture, unittest.IsolatedAsyncioTestCase):
    async def test_v2_reply_failure_delivers_role_custom_model_failure_notice(self):
        custom_notice = "呜，我这边刚刚断网了一下，稍微等我一下下哦。"

        async def timed_out(_envelope):
            raise TaskError("model_timeout", "provider timed out")

        self.model_behavior = timed_out
        host = await self.start(self.host(policy=ConversationPolicy(0, 0, 180, 0)))
        app = host.application
        from tests.test_management_access import SCOPE
        binding = app.tasks.identity.resolve_role(SCOPE, observed_at=self.clock.now()).unwrap()
        target = ConfigTarget(
            SCOPE.installation_id,
            ConfigLayer.ROLE,
            binding.role,
            bot_id=SCOPE.bot_id,
        )
        snap = app.configuration.read(
            self.core,
            target=target,
            group_id=reply_settings.GROUP,
            observed_at=self.clock.now(),
        ).unwrap()
        saved = app.configuration.patch(
            self.core,
            target=target,
            group_id=reply_settings.GROUP,
            operation=OperationRef(
                "set-custom-failure-notice",
                reply_settings.OWNER,
                target.authorization_scope,
                VersionRef("config", 1),
                "set-custom-failure-notice",
            ),
            expected_edit_token=snap.edit_token,
            changes={reply_settings.GROUP + ".model_failure_notice": custom_notice},
            observed_at=self.clock.now(),
        )
        self.assertTrue(saved.is_success, saved)

        batch = host.receive(self.event("custom-notice-turn")).unwrap()
        self.advance(app, 0)
        self.assertEqual((await self.done(app, batch))["state"], "complete")
        self.assertEqual([m.text for m in self.sent], [custom_notice])


# ---------------------------------------------------------------------------
# 3. In-memory last-3-turns live injection inspector (0 write, 0 KV-Cache diff)
# ---------------------------------------------------------------------------


def test_live_injection_inspector_ring_buffer_lru_isolation_and_metadata():
    inspector = LiveInjectionInspector()
    # Record 5 consecutive turns in win-a -> only latest 3 retained (newest-first)
    for idx in range(1, 6):
        inspector.record_turn(
            "win-a",
            turn_id=f"turn-{idx}",
            recorded_at=NOW,
            channel="private",
            scope_kind="private",
            system_prompt="FIXED_SYSTEM_PROMPT",
            blocks=[
                {
                    "block_id": "host_persona_prefix",
                    "zone": "system_static",
                    "chars": 19,
                    "snippet": "FIXED_SYSTEM_PROMPT",
                },
                {
                    "block_id": "memory",
                    "zone": "user_dynamic",
                    "chars": 120 + idx,
                    "truncated": idx == 5,
                    "truncation_reason": "触发预算字符截断" if idx == 5 else "",
                    "snippet": f"turn-{idx} secret sk-abcdefgh1234567890 Bearer tok_1234567890 ?api_key=MYSECRET",
                },
            ],
        )

    turns_a = inspector.recent_turns("win-a")
    assert len(turns_a) == MAX_TURNS_PER_WINDOW == 3
    assert [t["turn_id"] for t in turns_a] == ["turn-5", "turn-4", "turn-3"]
    mem_block = next(b for b in turns_a[0]["blocks"] if b["block_id"] == "memory")
    assert all("snippet" not in block for turn in turns_a for block in turn["blocks"])
    assert "MYSECRET" not in json.dumps(turns_a)
    assert "FIXED_SYSTEM_PROMPT" not in json.dumps(turns_a)
    assert mem_block["truncated"] is True
    assert mem_block["jump_target"]["group"] == "memory"

    # Per-window isolation: win-b cannot see win-a
    assert inspector.recent_turns("win-b") == ()

    # LRU eviction caps total tracked windows at MAX_WINDOWS (128)
    for w in range(MAX_WINDOWS + 10):
        inspector.record_turn(f"lru-win-{w}", turn_id="t1", system_prompt="sys", blocks=[])
    assert inspector.window_count() == MAX_WINDOWS
    assert inspector.recent_turns("win-a") == ()
    assert len(inspector.recent_turns(f"lru-win-{MAX_WINDOWS + 9}")) == 1

    # Window key isolates roles & windows while keeping same group window unified across speakers
    scope_g = ScopeRef("inst", "qq", ScopeKind.GROUP, "g-1", "b-1", "acc-1", "c-1", "s-1")
    role_1 = SubjectRef("inst", SubjectKind.BOT, "role-1")
    role_2 = SubjectRef("inst", SubjectKind.BOT, "role-2")
    ctx_g1_speaker_a = SimpleNamespace(
        scope=scope_g,
        role_binding=SimpleNamespace(scope=scope_g, role=role_1, revision=1),
        key="speaker-a-key",
    )
    ctx_g1_speaker_b = SimpleNamespace(
        scope=scope_g,
        role_binding=SimpleNamespace(scope=scope_g, role=role_1, revision=1),
        key="speaker-b-key",
    )
    ctx_g1_role_2 = SimpleNamespace(
        scope=scope_g,
        role_binding=SimpleNamespace(scope=scope_g, role=role_2, revision=1),
        key="role-2-key",
    )
    assert window_key_for(ctx_g1_speaker_a) == window_key_for(ctx_g1_speaker_b)
    assert window_key_for(ctx_g1_speaker_a) != window_key_for(ctx_g1_role_2)


def test_live_injection_inspector_causes_zero_system_prompt_byte_change():
    async def inject(event, request, application):
        inject_core_reply_perception_policy(event, request)
        await inject_core_reply_perception_context(event, request, application=application)

    scope = ScopeRef("inst", "qq", ScopeKind.PRIVATE, "u-1", "b-1", "acc-1", "c-1", "s-1")
    role = SubjectRef("inst", SubjectKind.BOT, "role-1")
    context = SimpleNamespace(
        scope=scope,
        role_binding=SimpleNamespace(scope=scope, role=role, revision=1),
        key="ctx-kv-test",
    )

    def make_turn():
        prepared = {
            "context": context,
            "channel": "private",
            "turn_id": "kv-turn-1",
            "prompt_instruction": "【角色生活】\n今天喝了热拿铁",
            "prompt_context_instruction": "【角色生活】\n今天喝了热拿铁",
            "prompt_context_blocks": (
                {"title": "角色生活", "materials": [{"kind": "role_life_activity", "content": {"note": "喝热拿铁"}}]},
            ),
            "context_section_snapshots": (
                {"section": "expression_preferences", "title": "表达偏好", "stable": True, "chars": 12, "item_count": None},
                {"section": "life", "title": "角色生活", "stable": False, "chars": 28, "item_count": 1},
            ),
            "perception_context": json.dumps({"current_local_time": {"timezone": "Asia/Shanghai", "local_time": "14:30"}}),
            "perception_options": (True, False, False),
            "native_input": SimpleNamespace(text="今天在干嘛", at=NOW, event_id="ev-1"),
        }
        state = {"prepared": prepared}
        event = SimpleNamespace(get_extra=lambda key, default=None: state if key == CORE_REPLY_CONTEXT_EXTRA else default)
        request = SimpleNamespace(
            system_prompt="你是陪伴助手小星。",
            prompt="今天在干嘛",
            extra_user_content_parts=[],
            contexts=[],
        )
        return event, request

    # Turn A: without application (inspector inactive)
    ev_off, req_off = make_turn()
    asyncio.run(inject(ev_off, req_off, None))
    sha_off = hashlib.sha256(req_off.system_prompt.encode("utf-8")).hexdigest()

    # Turn B: with application (inspector active)
    app = SimpleNamespace(tasks=SimpleNamespace(now=lambda: NOW))
    ev_on, req_on = make_turn()
    asyncio.run(inject(ev_on, req_on, app))
    sha_on = hashlib.sha256(req_on.system_prompt.encode("utf-8")).hexdigest()

    # 100% byte-identical system_prompt & identical SHA-256!
    assert req_on.system_prompt == req_off.system_prompt
    assert sha_on == sha_off

    turns = get_live_injection_inspector(app).recent_turns(window_key_for(context))
    assert len(turns) == 1
    assert turns[0]["system_prompt_sha256"] == sha_off
    block_ids = [b["block_id"] for b in turns[0]["blocks"]]
    assert "host_persona_prefix" in block_ids
    assert "system_perception_policy" in block_ids
    assert "life" in block_ids
    assert "conversation_perception" in block_ids


class LiveInjectionWebAPITests(MultiFixture, unittest.IsolatedAsyncioTestCase):
    async def _setup_routes(self):
        self.controller = self.make_controller(multi_config(delivery_mode="onebot_private"))
        # The authorizer covers the whole connection, including unrelated scheduled writes.
        with patch("companion_v2.host.application.CompanionApplication._drive", return_value=None):
            await self.start_host()
        (await self.controller.authorize_delivery("first")).unwrap()
        self.controller.register_routes()
        handlers = {route: handler for route, handler, _, _ in self.native.registered_web_apis}
        first_cfg = [
            route
            for route in handlers
            if route.split("/")[-1] == "config"
            and "/model/" not in route
            and "/targets/first/" in route
        ][0]
        return handlers, first_cfg

    async def test_live_injection_endpoint_auth_scope_and_zero_sqlite_writes(self):
        handlers, first_cfg = await self._setup_routes()
        live_route = first_cfg + "/live-injection"
        self.assertIn(live_route, handlers)
        handler = handlers[live_route]
        try:
            # First bind the dashboard operator via normal config GET (one-time binding)
            init_resp = await _call_api(handlers[first_cfg], query={"sections": "system.prompts"})
            self.assertEqual(init_resp["status"], "ok", init_resp)
            # SystemPromptManagement also returns unified 12-module context_budgets!
            sp_section = init_resp["data"]["sections"]["system.prompts"]
            self.assertEqual(sp_section["context_budgets"]["module_count"], 12)

            # Record 4 turns in memory for first window; verify zero writes & ring cap = 3
            app = self.controller.session.application
            first_ctx = handlers[first_cfg].__self__.controller.session.profile.target
            req = SimpleNamespace(system_prompt="STABLE_ROLE_SYSTEM_PROMPT")
            before_sha = hashlib.sha256(req.system_prompt.encode("utf-8")).hexdigest()

            # Install a strict SQLite authorizer blocking any write statement on main & config DBs!
            write_actions = {
                sqlite3.SQLITE_INSERT,
                sqlite3.SQLITE_UPDATE,
                sqlite3.SQLITE_DELETE,
                sqlite3.SQLITE_CREATE_TABLE,
                sqlite3.SQLITE_DROP_TABLE,
                sqlite3.SQLITE_ALTER_TABLE,
            }
            denied_writes = []

            def deny_writes(action, arg1, arg2, dbname, source):
                if action in write_actions:
                    denied_writes.append((action, arg1))
                    return sqlite3.SQLITE_DENY
                return sqlite3.SQLITE_OK

            conns = []
            for store in (app.runtime, getattr(app.configuration, "runtime", None)):
                conn = getattr(store, "_connection", None)
                if conn is not None and conn not in conns:
                    conns.append(conn)
            self.assertTrue(conns)
            before_changes = [conn.total_changes for conn in conns]
            for conn in conns:
                conn.set_authorizer(deny_writes)
            try:
                for idx in range(1, 5):
                    prepared = {
                        "context": first_ctx,
                        "channel": "private",
                        "turn_id": f"api-turn-{idx}",
                        "context_section_snapshots": (
                            {"section": "life", "title": "角色生活", "stable": False, "chars": 30 + idx, "item_count": 1},
                        ),
                    }
                    record_core_reply_live_injection(
                        app,
                        req,
                        prepared,
                        {"companion_background": {"sections": [{"title": "角色生活", "materials": [{"kind": "life", "content": f"片段 {idx}"}]}]}},
                        perception_parts={"context": f"本轮感知 {idx}"},
                        now=NOW,
                    )

                # Reject api_key:, empty user, bad query, bad limit, and mismatched target_id
                self.assertEqual((await _call_api(handler, username="api_key:bot"))["message"], "dashboard_identity_required")
                self.assertEqual((await _call_api(handler, username=""))["message"], "dashboard_identity_required")
                self.assertEqual((await _call_api(handler, query={"evil": "1"}))["message"], "configuration_request_invalid")
                self.assertEqual((await _call_api(handler, query={"limit": "9"}))["message"], "configuration_request_invalid")
                self.assertEqual((await _call_api(handler, query={"target_id": "second"}))["message"], "configuration_target_changed")

                unbound = await _call_api(handler, username="first-time-dashboard-admin")
                self.assertEqual(unbound["message"], "unbound_identity", unbound)

                # Configuration may use a shared role source. This route resolves its own window.
                with patch.object(handlers[first_cfg].__self__.controller, "_context_target_id", "second"):
                    ok = await _call_api(handler)
                self.assertEqual(ok["status"], "ok", ok)
                data = ok["data"]
                self.assertEqual(data["storage_mode"], "memory_only")
                self.assertEqual(data["sqlite_writes"], 0)
                self.assertEqual(data["max_turns"], 3)
                self.assertEqual([t["turn_id"] for t in data["turns"]], ["api-turn-4", "api-turn-3", "api-turn-2"])
                self.assertEqual(data["turns"][0]["system_prompt_sha256"], before_sha)
                self.assertEqual(data["turns"][0]["perception_parts"]["context"], {"chars": 6, "utf8_bytes": 14})
                self.assertNotIn("本轮感知", json.dumps(data, ensure_ascii=False))
                self.assertNotIn("片段", json.dumps(data, ensure_ascii=False))
                self.assertEqual(hashlib.sha256(req.system_prompt.encode("utf-8")).hexdigest(), before_sha)
            finally:
                for conn in conns:
                    conn.set_authorizer(None)

            after_changes = [conn.total_changes for conn in conns]
            self.assertEqual(denied_writes, [])
            self.assertEqual(after_changes, before_changes)
        finally:
            self.controller.unregister_routes()
