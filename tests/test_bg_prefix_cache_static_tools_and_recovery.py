"""Comprehensive regression tests for PR-CacheBG:
1. Production wiring of RoleSystemPrefixBuilder Zone A/B across all 6 background channel families
   (role.state.maintain, role.expression.learn, calendar.plan, proactive.judge, proactive.compose,
   role.journal.*) with byte-identical Zone A system_hash.
2. model_wire.py preserving shared_system_prefix on ALL structured-output channels (including
   proactive_persona_judge / role_state / calendar_planning / expression / journal).
3. Static phone/screen tool registration in core_reply_tools.py regardless of live phone.available()
   flips, returning a clean unavailable response when invoked offline.
4. KVPrefixDriftGuard flagging real mid-day presentation/feature/reaction prefix drift instead of
   silently masking it as rollover_revision, while recording observable rollover counters.
5. Least-surprise defaults (background_reasoning_policy == 'inherit', background_streaming_policy ==
   'inherit'), per-channel opt-in propagation, and pure single-call non-stream retry recovery ONLY
   after an actual EmptyModelOutputError.
"""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import logging
from pathlib import Path
from types import SimpleNamespace as NS
import unittest

from astrbot_host.core_reply_tools import (
    CoreReplyToolSession,
    PHONE_SCREEN_ACTION,
    native_tool_name,
)
from astrbot_host.kv_prefix_drift_guard import (
    KVPrefixDriftGuard,
    extract_expected_revision_signature,
    observe_core_request_kv_prefix_drift,
)
from astrbot_host.model_settings import (
    background_reasoning_policy_resolver,
    background_streaming_policy_resolver,
    normalize_background_streaming_policy,
)
from astrbot_host.settings import HostSettings
from companion_v2.adapters.astrbot.model_wire import build_wire
from companion_v2.adapters.astrbot.provider import AstrBotTextProvider, UsageTariff
from companion_v2.conversation.foreground import (
    BackgroundPromptTrigger,
    PromptMaterial,
    PromptRequest,
    SealedForegroundContext,
)
from companion_v2.conversation.role_system_prefix import PrefixChannel
from companion_v2.execution.models import Lane, ProviderBinding, TaskContext
from companion_v2.foundation.refs import (
    AudienceRef,
    RoleOwnerRef,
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
from companion_v2.model_gateway.cache_diagnostics import signature_for_payload
from companion_v2.model_gateway.failures import ModelFailure
from companion_v2.model_gateway.models import (
    DEFAULT_BACKGROUND_REASONING_POLICY,
    DEFAULT_BACKGROUND_STREAMING_POLICY,
    ModelEnvelope,
    ModelTaskProfile,
)
from companion_v2.proactive.persona_judge import judge_request
from companion_v2.proactive.service import ProactiveContacts
from companion_v2.role_work.background_prefix import (
    apply_background_zone_prefix,
    build_background_zone_a,
    get_background_prefix_builder,
)
from companion_v2.role_work.journal.models import JournalContext, JournalKey, JournalKind
from companion_v2.role_work.journal.prompts import request_for as journal_request_for
from companion_v2.role_work.journal.selection import selection_request as journal_selection_request


REPO_ROOT = Path(__file__).resolve().parents[1]
AT = datetime(2026, 12, 12, 10, 0, tzinfo=timezone.utc)


class EmptyModelOutputError(RuntimeError):
    """Test double matching AstrBot's EmptyModelOutputError class name."""


def _make_context(role_id: str = "role-kazusa", revision: int = 1, scope_kind: ScopeKind = ScopeKind.PRIVATE):
    scope = ScopeRef("inst-1", "onebot", scope_kind, "chat-1", "bot-1", "acc-1", "conv-1", "sess-1")
    principal = AuthenticatedHostPrincipal("inst-1", "host-1", "onebot", "user-1", bot_id="bot-1", account_id="acc-1")
    subject = SubjectRef("inst-1", SubjectKind.HUMAN, "human-1")
    actor = ResolvedIdentity(principal, subject, "bind-1", 1, 1)
    role = SubjectRef("inst-1", SubjectKind.BOT, role_id)
    role_binding = RoleBinding(scope, role, revision)
    audience = AudienceRef(scope, (subject,))
    return TaskContext(actor, role_binding, audience)


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class BackgroundZonePrefixAndWireTests(unittest.IsolatedAsyncioTestCase):
    async def test_all_six_background_channels_share_byte_identical_zone_a_prefix(self):
        ctx = _make_context(role_id="role-shared-zone-a", revision=3)
        persona_base = "你是冬马和纱，钢琴天才，外冷内热。\n\n【角色稳定档案】\n- 职业：钢琴演奏家\n- 所在地：维也纳"
        role_instruction = persona_base + "\n\n【回复表达】\n短句自然口语。"
        trigger = BackgroundPromptTrigger("req-1", ctx.actor.principal, ctx.scope, AT)
        mat = PromptMaterial("test", "sample_data", '{"ok":true}')

        # 1. role.state.maintain
        state_req = apply_background_zone_prefix(
            PromptRequest(
                trigger,
                persona_base,
                SealedForegroundContext((mat,), (), ()),
                "状态维护系统说明",
                ctx.role_binding,
                output_format="role_state",
                response_format="json_object",
                user_instruction="状态维护本轮规则",
                role_guard_instruction=role_instruction,
            ),
            channel=PrefixChannel.STATE_MAINTENANCE,
            role_instruction=role_instruction,
        )

        # 2. calendar.plan
        plan_req = apply_background_zone_prefix(
            PromptRequest(
                trigger,
                persona_base,
                SealedForegroundContext((mat,), (), ()),
                "日程规划系统说明",
                ctx.role_binding,
                output_format="calendar_planning",
                response_format="json_object",
                user_instruction="日程规划本轮规则",
                role_guard_instruction=role_instruction,
            ),
            channel=PrefixChannel.AGENDA,
            role_instruction=role_instruction,
        )

        # 3. role.expression.learn
        expr_req = apply_background_zone_prefix(
            PromptRequest(
                trigger,
                role_instruction,
                SealedForegroundContext((mat,), (), ()),
                "表达学习任务规则",
                ctx.role_binding,
                output_format="role_expression_learning",
            ),
            channel=PrefixChannel.STATE_MAINTENANCE,
            role_instruction=role_instruction,
        )

        # 4. proactive.compose & 5. proactive.judge (via ProactiveContacts._foreground_prefix_for_async Zone A fallback)
        proactive_stub = ProactiveContacts.__new__(ProactiveContacts)
        proactive_stub.foreground_prefix_cache = None
        shared_prefix = await proactive_stub._foreground_prefix_for_async(ctx, role_instruction=role_instruction)
        self.assertIsNotNone(shared_prefix)

        compose_req = PromptRequest(
            trigger,
            persona_base,
            SealedForegroundContext((mat,), (), ()),
            "主动消息撰写指令",
            ctx.role_binding,
            output_format="proactive_contact",
            shared_system_prefix=shared_prefix,
            user_instruction="本轮主动联系指引",
        )
        judge_req = judge_request(
            {
                "cause_id": "judge-1",
                "context": ctx,
                "observed_at": AT,
                "at": AT.isoformat(),
                "role_instruction": role_instruction,
                "purpose": "chat",
                "body": "练完琴了，你今天忙不忙？",
                "confidence": 0.85,
                "note": "",
                "records": (),
                "history": (),
                "dialogue": (),
            },
            shared_system_prefix=shared_prefix,
        )

        # 6. role.journal.* (diary + dream + selection)
        owner = RoleOwnerRef("inst-1", "bot-1", "role-shared-zone-a")
        diary_ctx = JournalContext(JournalKey(owner, JournalKind.DIARY, "2026-12-12"), ctx.scope, "Asia/Shanghai")
        dream_ctx = JournalContext(JournalKey(owner, JournalKind.DREAM, "2026-12-12"), ctx.scope, "Asia/Shanghai")
        journal_job_diary = NS(
            event=trigger,
            context=ctx,
            target=diary_ctx,
            role_instruction=role_instruction,
            materials=(),
        )
        journal_job_dream = NS(
            event=trigger,
            context=ctx,
            target=dream_ctx,
            role_instruction=role_instruction,
            materials=(),
        )
        diary_req = journal_request_for(journal_job_diary, ())
        dream_req = journal_request_for(journal_job_dream, ())
        select_req = journal_selection_request(journal_job_diary)

        wires = {}
        for name, req in (
            ("role.state.maintain", state_req),
            ("calendar.plan", plan_req),
            ("role.expression.learn", expr_req),
            ("proactive.compose", compose_req),
            ("proactive.judge", judge_req),
            ("role.journal.diary", diary_req),
            ("role.journal.dream", dream_req),
            ("role.journal.select", select_req),
        ):
            env = ModelEnvelope(req, f"task-{name}", 512, "cfg-1")
            wires[name] = build_wire(env)

        expected_zone_a, _ = build_background_zone_a(ctx.role_binding, role_instruction)
        self.assertIsNotNone(expected_zone_a)
        expected_sha = _sha256(expected_zone_a.rendered_system_text)

        hashes = {}
        for name, wire in wires.items():
            self.assertEqual(wire.messages[0]["role"], "system", name)
            self.assertEqual(wire.messages[0]["content"], expected_zone_a.rendered_system_text, name)
            self.assertNotIn("【回复表达】", wire.messages[0]["content"], name)
            self.assertIn("【角色稳定档案】", wire.messages[0]["content"], name)
            # Channel-specific guidance moved into Zone B user tail (no contract loss!).
            self.assertIn(f"task-{name}", wire.messages[-1]["content"], name)
            hashes[name] = signature_for_payload("bg-model", wire.messages, wire.tools).system_hash
            self.assertEqual(_sha256(wire.messages[0]["content"]), expected_sha, name)

        self.assertEqual(len(set(hashes.values())), 1, f"All 6 channel families must share one system_hash: {hashes}")
        # Confirm RoleSystemPrefixBuilder cache actually recorded hits across channels.
        self.assertGreater(get_background_prefix_builder().cache_stats().hits, 0)

    def test_model_wire_preserves_shared_system_prefix_for_all_structured_output_formats(self):
        ctx = _make_context(role_id="role-wire-formats", revision=1)
        trigger = BackgroundPromptTrigger("req-wire", ctx.actor.principal, ctx.scope, AT)
        shared = "你是共享 Zone A 纯人设前缀。"
        mat = PromptMaterial("owner", "custom_material", '{"k":"v"}')

        for fmt in (
            "proactive_contact",
            "proactive_plan",
            "role_state",
            "calendar_planning",
            "role_expression_learning",
            "role_expression_review",
            "journal",
            "journal_derivatives",
            "journal_selection",
            "role_self_review",
            "memory_reflection",
        ):
            with self.subTest(output_format=fmt):
                req = PromptRequest(
                    trigger,
                    "fallback persona",
                    SealedForegroundContext((mat,), (), ()),
                    f"channel instruction for {fmt}",
                    ctx.role_binding,
                    output_format=fmt,
                    shared_system_prefix=shared,
                    multi_turn_history=(("assistant", "先前的回复"), ("user", "刚聊了一句")),
                    user_instruction=f"round rule for {fmt}",
                )
                wire = build_wire(ModelEnvelope(req, f"task prompt {fmt}", 256, "cfg"))
                self.assertEqual(wire.messages[0], {"role": "system", "content": shared})
                # Strict user/assistant alternation preserved (anchor inserted before leading assistant).
                roles = [m["role"] for m in wire.messages]
                self.assertEqual(roles[0], "system")
                self.assertEqual(roles[1], "user")
                self.assertEqual(roles[-1], "user")
                for idx in range(2, len(roles)):
                    self.assertNotEqual(roles[idx - 1], roles[idx])
                tail = wire.messages[-1]["content"]
                self.assertIn(f"channel instruction for {fmt}", tail)
                self.assertIn(f"task prompt {fmt}", tail)
                self.assertIn(f"round rule for {fmt}", tail)
                self.assertIn("custom_material", tail)


class StaticPhoneAndScreenToolRegistrationTests(unittest.TestCase):
    def test_phone_and_screen_tools_stay_statically_registered_across_live_availability_flips(self):
        ctx = _make_context(role_id="role-phone-static", revision=1, scope_kind=ScopeKind.PRIVATE)
        live_online = {"flag": True}

        class _FlappingPhoneService:
            def settings(self, _ctx):
                return NS(enabled=True, permits=lambda _c: True)

            def available(self, _ctx):
                return live_online["flag"]

            def create_screen_read(self, _ctx, question, *, request_id):
                return {"state": "active", "question": question, "request_id": request_id}

        phone = _FlappingPhoneService()
        screen_spec = NS(
            action="screen.capture",
            description="capture desktop screen",
            parameters_json='{"type":"object","properties":{},"additionalProperties":false}',
        )
        external = NS(
            providers={"screen.capture": object()},
            catalog_for=lambda _ctx: (screen_spec,),
        )
        tools = NS(
            catalog=(),
            diagnostics=None,
            agenda=False,
            memory=None,
            calendar=None,
            acquaintance=None,
            weather=None,
            semantic=None,
            external=external,
            authoring=None,
        )
        app = NS(
            runtime=None,
            require_running=lambda: None,
            tools=tools,
            phone_actions=phone,
            state_maintenance=None,
            life_runtime=None,
            relay_settings=None,
            tasks=NS(now=lambda: AT),
        )
        event = NS(platform_meta=NS(name="aiocqhttp"), unified_msg_origin="onebot:FriendMessage:u1")

        # Turn 1: device online
        live_online["flag"] = True
        state_online = {
            "prepared": {"channel": "private", "context": ctx, "event_id": "ev-turn-1"},
            "authorize": lambda *_a, **_kw: None,
        }
        sess_online = CoreReplyToolSession(event, state_online, app)
        cat_online = [native_tool_name(item.spec.action) for item in sess_online.catalog()]
        self.assertIn("companion_v2_screen_capture", cat_online)
        self.assertIn(native_tool_name(PHONE_SCREEN_ACTION), cat_online)
        self.assertIn("companion_v2_phone_task_start", cat_online)

        # Turn 2: device locks / goes offline (phone.available() -> False)
        live_online["flag"] = False
        state_offline = {
            "prepared": {"channel": "private", "context": ctx, "event_id": "ev-turn-2"},
            "authorize": lambda *_a, **_kw: None,
        }
        sess_offline = CoreReplyToolSession(event, state_offline, app)
        cat_offline = [native_tool_name(item.spec.action) for item in sess_offline.catalog()]
        # Tool list is 100% INVARIANT (zero KV-cache busts!).
        self.assertEqual(cat_online, cat_offline)

        # Invoking phone screen tool offline returns clean structured unavailable response (no crash!).
        offline_resp = sess_offline._phone_task(PHONE_SCREEN_ACTION, {"question": "现在开着什么应用"})
        self.assertEqual(offline_resp["state"], "unavailable")
        self.assertIs(offline_resp["available"], False)
        self.assertEqual(offline_resp["code"], "phone_screen_unavailable")
        self.assertEqual(offline_resp["effect"], "none")


class KVPrefixDriftGuardHonestyTests(unittest.TestCase):
    def test_presentation_and_feature_flips_are_caught_as_drift_not_masked_as_rollover_revision(self):
        logger_name = f"test.drift.honesty.{id(self)}"
        guard_logger = logging.getLogger(logger_name)
        guard_logger.propagate = False
        guard_logger.setLevel(logging.DEBUG)
        records: list[logging.LogRecord] = []

        class _Capture(logging.Handler):
            def emit(self, record):
                records.append(record)

        handler = _Capture()
        guard_logger.addHandler(handler)
        self.addCleanup(guard_logger.removeHandler, handler)

        guard = KVPrefixDriftGuard(max_windows=16, alert_cooldown_seconds=1800.0, guard_logger=guard_logger)

        def _ev(presentation_prompt: str, feature_flag: bool, reaction_capable: bool, binding_rev: int = 1):
            prepared = {
                "target_id": "win-1",
                "channel": "private",
                "instruction": "稳定的人格定义。",
                "context": NS(
                    key="ctx:win-1",
                    role_binding=NS(role=NS(subject_id="role-a"), revision=binding_rev),
                    scope=NS(kind=NS(value="private")),
                ),
                "group_tool_profile": "full",
                "private_tool_profile": "full",
                "private_tool_groups": ("memory",),
                "static_contract_features": {"voice": feature_flag},
                "presentation_settings": {
                    "style_prompt": presentation_prompt,
                    "prompt_style_mode": "append",
                    "enable_humanized_expression": feature_flag,
                },
            }
            state = {"prepared": prepared, "_reaction_reply": {"capable": reaction_capable}}
            return NS(get_extra=lambda _k, _d=None: state, unified_msg_origin="onebot:FriendMessage:u1")

        # 1. Baseline
        ev1 = _ev("原始风格", False, True, binding_rev=1)
        sig1 = extract_expected_revision_signature(ev1, ev1.get_extra("x")["prepared"], state=ev1.get_extra("x"))
        obs1 = observe_core_request_kv_prefix_drift(
            guard, ev1, NS(system_prompt="稳定的人格定义。\n\n【表达偏好】\n原始风格\n", func_tool=None), now=AT,
        )
        self.assertEqual(obs1.status, "baseline")

        # 2. Same persona & binding_rev, but presentation_settings / static_contract_features / reaction flip!
        ev2 = _ev("中途漂移风格", True, False, binding_rev=1)
        sig2 = extract_expected_revision_signature(ev2, ev2.get_extra("x")["prepared"], state=ev2.get_extra("x"))
        self.assertEqual(sig1, sig2, "Runtime presentation/feature/reaction toggles must NOT change expected_revision_signature")

        obs2 = observe_core_request_kv_prefix_drift(
            guard, ev2, NS(system_prompt="稳定的人格定义。\n\n【表达偏好】\n中途漂移风格\n", func_tool=None), now=AT,
        )
        self.assertEqual(obs2.status, "drift")
        self.assertTrue(obs2.system_drifted)
        self.assertTrue(obs2.alert_emitted)
        self.assertTrue(any(r.levelno == logging.WARNING for r in records))

        # 3. Genuine binding_revision upgrade still yields rollover_revision (no WARNING),
        #    AND records observable counters + INFO log + changed_blocks!
        ev3 = _ev("中途漂移风格", True, False, binding_rev=2)
        obs3 = observe_core_request_kv_prefix_drift(
            guard, ev3, NS(system_prompt="稳定的人格定义。\n\n【表达偏好】\n新版本风格\n", func_tool=None), now=AT,
        )
        self.assertEqual(obs3.status, "rollover_revision")
        self.assertFalse(obs3.alert_emitted)
        self.assertTrue(obs3.system_drifted)
        self.assertTrue(obs3.changed_blocks)
        stats = guard.stats()
        self.assertEqual(stats["drift"], 1)
        self.assertEqual(stats["same_day_revision_rollovers"], 1)
        self.assertEqual(stats["revision_rollovers_with_prefix_change"], 1)
        self.assertTrue(any(r.levelno == logging.INFO and "同日版本切换" in r.getMessage() for r in records))


class LeastSurpriseReasoningStreamingAndEmptyRetryTests(unittest.IsolatedAsyncioTestCase):
    def test_defaults_remain_inherit_and_per_channel_streaming_opt_in_propagates(self):
        schema = json.loads((REPO_ROOT / "_conf_schema.json").read_text(encoding="utf-8"))
        self.assertEqual(DEFAULT_BACKGROUND_REASONING_POLICY, "inherit")
        self.assertEqual(DEFAULT_BACKGROUND_STREAMING_POLICY, "inherit")
        self.assertEqual(schema["model"]["items"]["background_reasoning_policy"]["default"], "inherit")
        self.assertEqual(schema["model"]["items"]["background_streaming_policy"]["default"], "inherit")

        parsed_default = HostSettings.parse({})
        self.assertEqual(parsed_default.background_reasoning_policy, "inherit")
        self.assertEqual(parsed_default.background_streaming_policy, "inherit")

        self.assertEqual(normalize_background_streaming_policy(None), "inherit")
        self.assertEqual(normalize_background_streaming_policy(False), "off")
        self.assertEqual(normalize_background_streaming_policy(True), "on")
        self.assertEqual(normalize_background_streaming_policy("off"), "off")

        cfg = {
            "model": {
                "background_reasoning_policy": "low",
                "background_streaming_policy": "inherit",
                "streaming_policies": {
                    "role.state.maintain": "off",
                    "calendar.plan": "on",
                },
            }
        }
        stream_resolver = background_streaming_policy_resolver(lambda: cfg)
        reason_resolver = background_reasoning_policy_resolver(lambda: cfg)

        fg_prof = ModelTaskProfile("conversation.reply", Lane.FOREGROUND, "p1", "reply")
        state_prof = ModelTaskProfile("role.state.maintain", Lane.BACKGROUND, "p1", "state", reasoning_policy="off")
        plan_prof = ModelTaskProfile("calendar.plan", Lane.BACKGROUND, "p1", "plan", reasoning_policy="off")
        diary_prof = ModelTaskProfile("role.journal.diary", Lane.BACKGROUND, "p1", "diary", reasoning_policy="inherit")

        self.assertIsNone(stream_resolver(None, fg_prof))
        self.assertEqual(stream_resolver(None, state_prof), "off")
        self.assertEqual(stream_resolver(None, plan_prof), "on")
        self.assertEqual(stream_resolver(None, diary_prof), "inherit")

        self.assertIsNone(reason_resolver(None, fg_prof))
        self.assertEqual(reason_resolver(None, state_prof), "low")
        self.assertEqual(reason_resolver(None, diary_prof), "inherit")

    async def test_single_call_non_stream_retry_triggers_only_after_actual_empty_model_output_error(self):
        ctx = _make_context(role_id="role-empty-retry", revision=1)
        trigger = BackgroundPromptTrigger("req-empty-1", ctx.actor.principal, ctx.scope, AT)
        req = PromptRequest(
            trigger,
            "你是和纱。",
            SealedForegroundContext((PromptMaterial("role.state", "basis", '{"ok":true}'),), (), ()),
            "状态维护规则",
            ctx.role_binding,
            output_format="role_state",
            response_format="json_object",
        )
        env = ModelEnvelope(
            req,
            "task",
            256,
            "cfg",
            before_dispatch=lambda: None,
            keepalive_streaming=True,
            reasoning_policy="inherit",
        )

        class _FakeGeminiProvider:
            def __init__(self, *, stream_behavior, sync_behavior):
                self.provider_config = {"id": "gem-1", "type": "googlegenai_chat_completion", "model": "gemini-4-hydrogen"}
                self.default_params = {"model", "messages"}
                self._stream_behavior = stream_behavior
                self._sync_behavior = sync_behavior
                self.counts = {"stream": 0, "sync": 0}

            @property
            def stream_calls(self):
                return self.counts["stream"]

            @property
            def sync_calls(self):
                return self.counts["sync"]

            def get_model(self):
                return "gemini-4-hydrogen"

            async def _query_stream(self, payloads, tools, request_max_retries=1):
                self.counts["stream"] += 1
                async for item in self._stream_behavior(payloads, tools):
                    yield item

            async def _query(self, payloads, tools, request_max_retries=1):
                self.counts["sync"] += 1
                return await self._sync_behavior(payloads, tools)

        def _make_adapter(native):
            host_ctx = NS(get_provider_by_id=lambda pid: native if pid == "gem-1" else None)

            async def _verify_role(*_args):
                return None

            bridge = NS(verify_role=_verify_role)
            binding = ProviderBinding("model.text", "gem-1", "1", "fp-1")
            return AstrBotTextProvider(
                host_ctx,
                bridge=bridge,
                binding=binding,
                provider_id="gem-1",
                version="1",
                provider_type=(_FakeGeminiProvider,),
                function_tool_type=NS,
                tool_set_type=NS,
                tariff=UsageTariff(0, 0, 0),
                streaming=True,
            )

        # Case 1: Stream emits reasoning-only chunk then raises EmptyModelOutputError ->
        # executes EXACTLY ONE pure non-streaming retry and succeeds!
        async def _empty_stream(_payloads, _tools):
            yield NS(is_chunk=True, completion_text="", reasoning_content="thinking...", raw_completion=None, usage=None)
            raise EmptyModelOutputError("empty stream candidates")

        async def _sync_ok(_payloads, _tools):
            return NS(
                id="gem-sync-1",
                completion_text='{"energy":75}',
                tools_call_ids=[],
                tools_call_name=[],
                tools_call_args=[],
                usage=NS(input_other=100, input_cached=50, output=15),
                raw_completion=None,
            )

        native_recover = _FakeGeminiProvider(stream_behavior=_empty_stream, sync_behavior=_sync_ok)
        adapter_recover = _make_adapter(native_recover)
        res_recover = await adapter_recover.generate(env)
        self.assertEqual(res_recover.status, "generated")
        self.assertEqual(res_recover.draft.text, '{"energy":75}')
        self.assertEqual(native_recover.stream_calls, 1)
        self.assertEqual(native_recover.sync_calls, 1)

        # Case 2: Normal successful stream NEVER calls non-streaming fallback (Principle of Least Surprise!).
        async def _healthy_stream(_payloads, _tools):
            yield NS(
                is_chunk=False,
                id="gem-stream-ok",
                completion_text='{"energy":80}',
                tools_call_ids=[],
                tools_call_name=[],
                tools_call_args=[],
                usage=NS(input_other=100, input_cached=80, output=12),
                raw_completion=None,
            )

        native_healthy = _FakeGeminiProvider(stream_behavior=_healthy_stream, sync_behavior=_sync_ok)
        adapter_healthy = _make_adapter(native_healthy)
        res_healthy = await adapter_healthy.generate(env)
        self.assertEqual(res_healthy.status, "generated")
        self.assertEqual(native_healthy.stream_calls, 1)
        self.assertEqual(native_healthy.sync_calls, 0)

        # Case 3: If single non-stream retry ALSO raises EmptyModelOutputError -> stops after 1 retry (no loop!)
        # and classifies ModelFailure.NATIVE_PARSE.
        async def _sync_also_empty(_payloads, _tools):
            raise EmptyModelOutputError("still empty")

        native_double = _FakeGeminiProvider(stream_behavior=_empty_stream, sync_behavior=_sync_also_empty)
        adapter_double = _make_adapter(native_double)
        res_double = await adapter_double.generate(env)
        self.assertNotEqual(res_double.status, "generated")
        self.assertEqual(native_double.stream_calls, 1)
        self.assertEqual(native_double.sync_calls, 1)
        self.assertIs(res_double.failure, ModelFailure.NATIVE_PARSE)


        # Case 4: Explicit opt-in background_streaming_policy="off" (keepalive_streaming=False)
        # bypasses streaming cleanly even when adapter.streaming=True!
        native_opt_off = _FakeGeminiProvider(stream_behavior=_empty_stream, sync_behavior=_sync_ok)
        adapter_opt_off = _make_adapter(native_opt_off)
        env_opt_off = ModelEnvelope(
            req,
            "task",
            256,
            "cfg",
            before_dispatch=lambda: None,
            keepalive_streaming=False,
            reasoning_policy="inherit",
        )
        res_opt_off = await adapter_opt_off.generate(env_opt_off)
        self.assertEqual(res_opt_off.status, "generated")
        self.assertEqual(native_opt_off.stream_calls, 0)
        self.assertEqual(native_opt_off.sync_calls, 1)


if __name__ == "__main__":
    unittest.main()
