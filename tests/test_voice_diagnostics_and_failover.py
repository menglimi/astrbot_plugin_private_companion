"""Regression tests for voice cooldown observability, honest TTS perception & diagnostics,
partial-scope authoring repair restraint, explicit-tier gate alignment, and TTS failover/deadline hardening.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
import json
import logging
from pathlib import Path
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, patch

from tests import astrbot_data_root  # noqa: F401
from astrbot.core.message.components import Plain, Record
from astrbot.core.message.message_event_result import MessageChain
from astrbot.core.provider.entities import LLMResponse

from astrbot_host import core_reply_voice as voice_reply_mod
from astrbot_host import core_reply_voice_authoring as authoring_mod
from astrbot_host import fish_audio
from astrbot_host import voice as voice_mod
from astrbot_host.core_reply import CORE_REPLY_CONTEXT_EXTRA, prepare_core_reply_event
from astrbot_host.core_reply_diagnostics import build_voice_capability_probe, execute_core_diagnostic
from astrbot_host.core_reply_perception import _tts_route
from astrbot_host.core_reply_voice import (
    compute_deferred_repair_timeout,
    get_recent_voice_runtime_events,
    prepare_core_reply_voice_message,
    prepare_deferred_whole_voice_stream,
    reset_voice_runtime_events,
    stream_deferred_whole_voice,
    synthesize_deferred_whole_voice,
)
from astrbot_host.core_reply_voice_authoring import (
    _should_repair,
    run_deferred_voice_authoring_repair,
)
from astrbot_host.fish_audio import (
    FishAudioHTTPError,
    S3ProHTTPError,
    TTSUnexpectedContentError,
    synthesize_fishaudio_stream,
    synthesize_s3_pro,
)
from astrbot_host.model_route_material import build_summary
from astrbot_host.voice import (
    NativeVoiceReply,
    _can_failover_provider,
    _is_tts_quota_exhaustion,
    _mark_tts_provider_cooldown,
    reset_tts_provider_cooldowns,
)
from companion_v2.configuration.models import ConfigLayer, ConfigTarget
from companion_v2.conversation import multimodal_gate
from companion_v2.conversation.reply_settings import GROUP as REPLY_GROUP, ReplySettings
from companion_v2.conversation.voice_reply import VoiceReplyDelivery, VoiceReplyPolicy
from companion_v2.decision.turn_intent_bundle import parse_turn_intent_bundle
from companion_v2.diagnostics.models import CheckStatus, DiagnosticContext, DiagnosticQuery
from companion_v2.diagnostics.service import DiagnosticService
from companion_v2.foundation.clock import DeterministicClock
from companion_v2.foundation.outcome import Outcome
from companion_v2.foundation.refs import OperationRef, ScopeKind, ScopeRef, SubjectKind, SubjectRef, VersionRef
from companion_v2.identity_policy.models import AuthorizationTier
from tests.multi_host_support import MultiFixture
from tests.test_core_reply_owner_tools import NativeOwnerCalls
from tests.test_core_reply_voice import FakeEvent
from tests.test_execution import ExecutionFixture


RECORD_OK = {"type": "record", "data": {"file": "base64://SUQzAwAAAAA="}}


async def _allow(*_args, **_kwargs):
    return Outcome.success(True)


def _make_tts_provider(pid: str, *, model: str = "drama-3", ptype: str = "fishaudio_tts_api", api_key: str | None = None):
    resolved_key = api_key if api_key is not None else ("sk" + "-test-key-" + "1234567890abcdef")
    return NS(
        id=pid,
        provider_config={"id": pid, "name": pid, "type": ptype, "model": model, "api_key": resolved_key},
        meta=lambda: NS(id=pid, model=model, type=ptype),
        get_model=lambda: model,
    )


class CooldownObservabilityAndExplicitGateTests(MultiFixture, unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        reset_voice_runtime_events()
        reset_tts_provider_cooldowns()
        self.app = await self.start_host()

    async def asyncTearDown(self):
        reset_voice_runtime_events()
        reset_tts_provider_cooldowns()
        await super().asyncTearDown()

    async def test_cooldown_drop_logs_remaining_and_records_last_voice_skip_across_all_three_entrypoints(self):
        event = self.event(identifier="cd-turn-1", text="晚安")
        prepared = (await self.controller.prepare_core_reply(event)).unwrap()
        context = prepared["context"]
        delivery = VoiceReplyDelivery(self.app.runtime, self.clock.now)
        policy = VoiceReplyPolicy(
            trigger_mode="always",
            generation_mode="model_tag",
            conversion_scope="full",
            segment_mode="whole",
            cooldown_seconds=180,
            language="zh",
        )
        # Turn 1 claims the 180s window cooldown.
        first_claim = delivery.claim_core_route(context, "ev-1", 180)
        self.assertIsNotNone(first_claim)
        self.clock.advance(timedelta(seconds=23))

        async def render(*_a, **_kw):
            raise AssertionError("renderer must not run while window cooldown blocks delivery")

        # Entrypoint 1: prepare_deferred_whole_voice_stream
        ev1 = FakeEvent()
        p1 = {
            "context": context,
            "event_id": "ev-2",
            "event_ref": "ref-stream-cd",
            "channel": "private",
            "voice_reply_policy": policy,
            "native_input": NS(text="嗯嗯"),
        }
        prepare_core_reply_event(ev1, p1, authorize=_allow)
        with self.assertLogs(voice_reply_mod.logger.name, level="INFO") as logs1:
            plan = await prepare_deferred_whole_voice_stream(
                ev1,
                p1,
                visible_text="好，我先去忙一下。",
                spans=((0, "好，我先去忙一下。"),),
                renderer=render,
                delivery=delivery,
                authorize=_allow,
            )
        self.assertIsNone(plan)
        core1 = ev1.get_extra(CORE_REPLY_CONTEXT_EXTRA)
        self.assertEqual(core1["last_voice_skip"]["reason"], "cooldown")
        self.assertEqual(core1["last_voice_skip"]["cooldown_seconds"], 180)
        self.assertEqual(core1["last_voice_skip"]["remaining_seconds"], 157.0)
        self.assertTrue(any("state=cooldown" in line and "remaining_seconds=157.0" in line for line in logs1.output))

        # Entrypoint 2: prepare_core_reply_voice_message
        ev2 = FakeEvent()
        p2 = {
            "context": context,
            "event_id": "ev-3",
            "event_ref": "ref-sync-cd",
            "channel": "private",
            "voice_reply_policy": VoiceReplyPolicy(
                trigger_mode="always",
                generation_mode="model_tag",
                conversion_scope="full",
                segment_mode="each",
                cooldown_seconds=180,
                language="zh",
            ),
            "native_input": NS(text="嗯嗯"),
        }
        prepare_core_reply_event(ev2, p2, authorize=_allow)
        with self.assertLogs(voice_reply_mod.logger.name, level="INFO") as logs2:
            msg = await prepare_core_reply_voice_message(
                ev2,
                p2,
                MessageChain(chain=[Plain("<pc_tts>知道了，等会聊。</pc_tts>")]),
                renderer=render,
                delivery=delivery,
                authorize=_allow,
                segment_index=0,
                segment_count=1,
            )
        self.assertEqual([type(part) for part in msg.chain], [Plain])
        core2 = ev2.get_extra(CORE_REPLY_CONTEXT_EXTRA)
        self.assertEqual(core2["last_voice_skip"]["reason"], "cooldown")
        self.assertEqual(core2["last_voice_skip"]["remaining_seconds"], 157.0)
        self.assertTrue(any("state=cooldown" in line and "cooldown_seconds=180" in line for line in logs2.output))

        # Entrypoint 3: synthesize_deferred_whole_voice
        ev3 = FakeEvent()
        p3 = {
            "context": context,
            "event_id": "ev-4",
            "event_ref": "ref-legacy-cd",
            "channel": "private",
            "voice_reply_policy": policy,
            "native_input": NS(text="嗯嗯"),
        }
        prepare_core_reply_event(ev3, p3, authorize=_allow)
        with self.assertLogs(voice_reply_mod.logger.name, level="INFO") as logs3:
            res3 = await synthesize_deferred_whole_voice(
                ev3,
                p3,
                visible_text="快去睡吧。",
                spans=((0, "快去睡吧。"),),
                renderer=render,
                delivery=delivery,
                authorize=_allow,
            )
        self.assertIsNone(res3)
        core3 = ev3.get_extra(CORE_REPLY_CONTEXT_EXTRA)
        self.assertEqual(core3["last_voice_skip"]["reason"], "cooldown")
        self.assertEqual(core3["last_voice_skip"]["remaining_seconds"], 157.0)
        self.assertTrue(any("state=cooldown" in line and "remaining_seconds=157.0" in line for line in logs3.output))

        recent = get_recent_voice_runtime_events(context)
        self.assertEqual(len(recent), 3)
        self.assertTrue(all(item["state"] == "cooldown" and item["remaining_seconds"] == 157.0 for item in recent))

    async def test_explicit_tier_gate_exemption_aligned_across_all_three_voice_entrypoints(self):
        code_reply = "这里有一段示例：\n```python\nprint('hello')\n```\n念给你听。"
        policy_whole = VoiceReplyPolicy(
            trigger_mode="always",
            generation_mode="model_tag",
            conversion_scope="full",
            segment_mode="whole",
            language="zh",
        )
        policy_each = VoiceReplyPolicy(
            trigger_mode="always",
            generation_mode="model_tag",
            conversion_scope="full",
            segment_mode="each",
            language="zh",
        )
        rendered: list[str] = []

        async def renderer(_ctx, text, **_kw):
            rendered.append(text)
            return RECORD_OK

        # Explicit voice request bypasses Tier-1 code_block suppressor on ALL 3 entrypoints.
        ev_stream = FakeEvent()
        p_stream = {
            "context": NS(scope=NS(kind=NS(value="private"))),
            "event_id": "exp-1",
            "event_ref": "exp-1",
            "channel": "private",
            "voice_reply_policy": policy_whole,
            "voice_explicit_request": True,
            "native_input": NS(text="用语音念给我听"),
        }
        prepare_core_reply_event(ev_stream, p_stream, authorize=_allow)
        plan = await prepare_deferred_whole_voice_stream(
            ev_stream, p_stream, visible_text=code_reply, spans=((0, "念给你听。"),),
            renderer=renderer, delivery=None, authorize=_allow,
        )
        self.assertIsNotNone(plan)

        ev_sync = FakeEvent()
        p_sync = {
            "context": NS(scope=NS(kind=NS(value="private"))),
            "event_id": "exp-2",
            "event_ref": "exp-2",
            "channel": "private",
            "voice_reply_policy": policy_each,
            "voice_explicit_request": True,
            "native_input": NS(text="用语音念给我听"),
        }
        prepare_core_reply_event(ev_sync, p_sync, authorize=_allow)
        out_sync = await prepare_core_reply_voice_message(
            ev_sync, p_sync,
            MessageChain(chain=[Plain(f"{code_reply}<pc_tts>念给你听。</pc_tts>")]),
            renderer=renderer, delivery=None, authorize=_allow,
            segment_index=0, segment_count=1,
        )
        self.assertIn(Record, [type(part) for part in out_sync.chain])

        ev_legacy = FakeEvent()
        p_legacy = {
            "context": NS(scope=NS(kind=NS(value="private"))),
            "event_id": "exp-3",
            "event_ref": "exp-3",
            "channel": "private",
            "voice_reply_policy": policy_whole,
            "voice_explicit_request": True,
            "native_input": NS(text="用语音念给我听"),
        }
        prepare_core_reply_event(ev_legacy, p_legacy, authorize=_allow)
        out_legacy = await synthesize_deferred_whole_voice(
            ev_legacy, p_legacy, visible_text=code_reply, spans=((0, "念给你听。"),),
            renderer=renderer, delivery=None, authorize=_allow,
        )
        self.assertIsNotNone(out_legacy)

        # Explicit text_only STILL overrides even when voice_explicit_request=True on ALL 3 entrypoints.
        text_only_bundle = parse_turn_intent_bundle({"media_request": "text_only"})
        for p_dict in (p_stream, p_sync, p_legacy):
            p_dict["laya_turn_bundle"] = text_only_bundle
        self.assertIsNone(
            await prepare_deferred_whole_voice_stream(
                ev_stream, p_stream, visible_text="好的", spans=((0, "好的"),),
                renderer=renderer, delivery=None, authorize=_allow,
            )
        )
        out_sync_txt = await prepare_core_reply_voice_message(
            ev_sync, p_sync, MessageChain(chain=[Plain("<pc_tts>好的</pc_tts>")]),
            renderer=renderer, delivery=None, authorize=_allow,
            segment_index=0, segment_count=1,
        )
        self.assertNotIn(Record, [type(part) for part in out_sync_txt.chain])
        self.assertIsNone(
            await synthesize_deferred_whole_voice(
                ev_legacy, p_legacy, visible_text="好的", spans=((0, "好的"),),
                renderer=renderer, delivery=None, authorize=_allow,
            )
        )


class HonestTtsPerceptionTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        reset_tts_provider_cooldowns()

    def tearDown(self):
        reset_tts_provider_cooldowns()

    async def test_model_route_material_resolves_companion_tts_chain_and_cooldowns_when_host_tts_disabled(self):
        now = datetime(2026, 12, 25, 1, 15, tzinfo=timezone.utc)
        scope = ScopeRef("inst", "aiocqhttp", ScopeKind.PRIVATE, "u-1", "b-1", "a-1", "c-1", "s-1")
        role = SubjectRef("inst", SubjectKind.BOT, "role-1")
        ctx = NS(scope=scope, role_binding=NS(role=role), actor=object())

        p1 = _make_tts_provider("AlmoonDrama3", model="drama-3")
        p2 = _make_tts_provider("SyuanDrama3", model="drama-3")
        policy = VoiceReplyPolicy(
            trigger_mode="always",
            generation_mode="model_tag",
            language="ja",
            provider_id="AlmoonDrama3",
            fallback_provider_ids="SyuanDrama3",
            cooldown_seconds=180,
        )
        app = NS(
            router=None,
            configuration=None,
            now=lambda: now,
            generator=NS(voice_policy=policy),
        )
        # Host TTS is disabled (`get_using_tts_provider` returns None), yet companion providers ARE loaded!
        host = NS(
            get_using_provider=lambda umo=None: None,
            get_using_tts_provider=lambda umo=None: None,
            get_all_tts_providers=lambda: [p1, p2],
            get_config=lambda umo=None: {"provider_tts_settings": {"enable": False}},
        )

        summary = build_summary(app, host, "aiocqhttp:FriendMessage:u-1", ctx, now)
        self.assertEqual(summary["语音合成"]["provider"], "AlmoonDrama3")
        self.assertEqual(summary["语音合成"]["model"], "drama-3")
        self.assertEqual(summary["语音合成"]["providers"], ["AlmoonDrama3", "SyuanDrama3"])
        self.assertNotIn("state", summary["语音合成"])

        # Put primary in quota cooldown -> both model_route_material and _tts_route switch honestly to SyuanDrama3.
        _mark_tts_provider_cooldown("AlmoonDrama3", p1, http_status=402, detail="HTTP 402")
        summary_cd = build_summary(app, host, "aiocqhttp:FriendMessage:u-1", ctx, now)
        self.assertEqual(summary_cd["语音合成"]["provider"], "SyuanDrama3")
        self.assertEqual(len(summary_cd["语音合成"]["cooldown_skipped"]), 1)
        self.assertEqual(summary_cd["语音合成"]["cooldown_skipped"][0]["provider"], "AlmoonDrama3")

        ev = NS(unified_msg_origin="aiocqhttp:FriendMessage:u-1")
        route_cd = await _tts_route(
            host,
            ev,
            {"voice_reply_policy": policy, "configured_voice_reply_policy": policy, "channel": "private"},
        )
        self.assertEqual(route_cd["status"], "available")
        self.assertEqual(route_cd["provider_id"], "SyuanDrama3")
        self.assertEqual(route_cd["voice_cooldown_seconds"], 180)
        self.assertEqual(len(route_cd["cooled_providers"]), 1)

        # Put backup in quota cooldown too -> both report honest cooldown instead of "not selected".
        _mark_tts_provider_cooldown("SyuanDrama3", p2, http_status=429, detail="insufficient_quota")
        summary_all_cd = build_summary(app, host, "aiocqhttp:FriendMessage:u-1", ctx, now)
        self.assertEqual(summary_all_cd["语音合成"]["state"], "cooldown")
        self.assertEqual(summary_all_cd["语音合成"]["provider"], "AlmoonDrama3")
        self.assertGreater(summary_all_cd["语音合成"]["cooldown_remaining_seconds"], 0)

        route_all_cd = await _tts_route(
            host,
            ev,
            {"voice_reply_policy": policy, "configured_voice_reply_policy": policy, "channel": "private"},
        )
        self.assertEqual(route_all_cd["status"], "unavailable")
        self.assertEqual(route_all_cd["reason"], "provider_in_cooldown")
        self.assertTrue(route_all_cd["cooldown_active"])
        self.assertGreater(route_all_cd["cooldown_remaining_seconds"], 0)


class HonestDiagnosticsInspectionTests(NativeOwnerCalls, MultiFixture, unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        reset_voice_runtime_events()
        reset_tts_provider_cooldowns()
        self.app = await self.start_host()

    async def asyncTearDown(self):
        reset_voice_runtime_events()
        reset_tts_provider_cooldowns()
        await super().asyncTearDown()

    def _grant_config(self, context):
        identity = self.app.tools.diagnostics.identity
        role_target = ConfigTarget(
            context.scope.installation_id, ConfigLayer.ROLE,
            context.role_binding.role, bot_id=context.scope.bot_id,
        )
        window_target = ConfigTarget(
            context.scope.installation_id, ConfigLayer.WINDOW,
            context.role_binding.role, context.scope, bot_id=context.scope.bot_id,
        )
        for idx, (scope, cap) in enumerate((
            (role_target.authorization_scope, "configuration.read"),
            (role_target.authorization_scope, "configuration.write"),
            (window_target.authorization_scope, "configuration.read"),
            (window_target.authorization_scope, "configuration.write"),
            (context.scope, "capability.view"),
        ), start=1):
            identity.issue_grant(
                grant_id=f"diag-voice-{idx}",
                subject=context.actor.subject,
                scope=scope,
                capability=cap,
                tier=AuthorizationTier.STANDARD,
                valid_from=self.clock.now(),
                expected_revision=identity.revision,
            )
        return role_target, window_target

    async def test_configuration_inspect_reveals_window_override_and_execution_overview_is_honest(self):
        event = self.event(identifier="diag-cfg-window", text="看看语音配置")
        prepared, request = await self.bind(event)
        context = prepared["context"]
        _, window_target = self._grant_config(context)

        # Write voice_cooldown_seconds=180 strictly at ConfigLayer.WINDOW (leaving ROLE at default 0).
        cfg = self.app.tools.diagnostics.configuration
        snap = cfg.read(context.actor, target=window_target, group_id=REPLY_GROUP, observed_at=self.clock.now()).unwrap()
        cfg.patch(
            context.actor,
            target=window_target,
            group_id=REPLY_GROUP,
            operation=OperationRef(
                "op-window-cd-180",
                REPLY_GROUP,
                window_target.authorization_scope,
                VersionRef("op-window-cd-180", 1),
                "op-window-cd-180",
            ),
            expected_edit_token=snap.edit_token,
            changes={REPLY_GROUP + ".voice_cooldown_seconds": 180},
            observed_at=self.clock.now(),
        ).unwrap()

        # Default configuration_target="role" MUST surface the effective window override 180!
        inspected = await self.call(
            event, request, "diagnostics.inspect",
            {"check": "configuration", "group_id": REPLY_GROUP, "field_ids": ["voice_cooldown_seconds"]},
            "inspect-role-with-window-override",
        )
        self.assertEqual(inspected["state"], "succeeded", inspected)
        details = json.loads(inspected["report"]["results"][0]["details_json"])
        cd_field = details["fields"][REPLY_GROUP + ".voice_cooldown_seconds"]
        self.assertEqual(cd_field["value"], 180)
        self.assertEqual(cd_field["source"], "window")
        self.assertTrue(cd_field["explicit"])
        self.assertEqual(cd_field["target_layer"], "role")
        self.assertEqual(cd_field["target_source"], "default")
        self.assertEqual(cd_field["target_value"], 0)
        self.assertEqual(details["effective_layer"], "window")
        self.assertIn(REPLY_GROUP + ".voice_cooldown_seconds", details["effective_overrides"])

        # Execution inspect without task_id must NEVER emit misleading provider/sender="not_connected".
        exec_res = await self.call(
            event, request, "diagnostics.inspect",
            {"check": "execution"},
            "inspect-exec-overview",
        )
        self.assertEqual(exec_res["state"], "succeeded", exec_res)
        exec_details = json.loads(exec_res["report"]["results"][0]["details_json"])
        self.assertEqual(exec_details["worker"], "local_supervisor_registered")
        self.assertEqual(exec_details["provider"], "not_inspected_without_task_id")
        self.assertEqual(exec_details["sender"], "not_inspected_without_task_id")
        self.assertEqual(exec_details["detail"], "route_overview_only")

    async def test_capability_inspect_voice_exposes_runtime_chain_cooldowns_and_redacted_skips(self):
        event = self.event(identifier="diag-cap-voice", text="查一下语音状态")
        prepared, request = await self.bind(event)
        context = prepared["context"]
        _, window_target = self._grant_config(context)

        cfg = self.app.tools.diagnostics.configuration
        snap = cfg.read(context.actor, target=window_target, group_id=REPLY_GROUP, observed_at=self.clock.now()).unwrap()
        cfg.patch(
            context.actor,
            target=window_target,
            group_id=REPLY_GROUP,
            operation=OperationRef(
                "op-voice-probe-setup",
                REPLY_GROUP,
                window_target.authorization_scope,
                VersionRef("op-voice-probe-setup", 1),
                "op-voice-probe-setup",
            ),
            expected_edit_token=snap.edit_token,
            changes={
                REPLY_GROUP + ".voice_enabled": True,
                REPLY_GROUP + ".voice_provider_id": "AlmoonDrama3",
                REPLY_GROUP + ".voice_fallback_provider_ids": "SyuanDrama3,MissingTTS",
                REPLY_GROUP + ".voice_cooldown_seconds": 180,
                REPLY_GROUP + ".voice_conversion_scope": "partial",
            },
            observed_at=self.clock.now(),
        ).unwrap()

        secret_prefix = "sk" + "-must-never-leak-"
        p1 = _make_tts_provider("AlmoonDrama3", model="drama-3", api_key=secret_prefix + "almoon-1234567890")
        p2 = _make_tts_provider("SyuanDrama3", model="drama-3", api_key=secret_prefix + "syuan-1234567890")
        _mark_tts_provider_cooldown("SyuanDrama3", p2, http_status=402, detail="HTTP 402 insufficient_quota")
        self.app.host_context = NS(
            get_all_tts_providers=lambda: [p1, p2],
            get_using_tts_provider=lambda umo=None: None,
        )

        # Claim active window cooldown + record a cooldown skip event.
        delivery = VoiceReplyDelivery(self.app.runtime, self.clock.now)
        self.assertIsNotNone(delivery.claim_core_route(context, "ev-prev-1", 180))
        self.clock.advance(timedelta(seconds=30))
        voice_reply_mod.record_voice_runtime_event(
            context,
            state="cooldown",
            reason="cooldown",
            event_ref="ev-prev-2",
            cooldown_seconds=180,
            remaining_seconds=150.0,
        )

        inspected = await self.call(
            event, request, "diagnostics.inspect",
            {"check": "capability", "extension_id": "voice"},
            "inspect-voice-cap",
        )
        self.assertEqual(inspected["state"], "succeeded", inspected)
        raw_json = json.dumps(inspected, ensure_ascii=False)
        self.assertNotIn(secret_prefix, raw_json)
        res = inspected["report"]["results"][0]
        self.assertEqual((res["status"], res["code"]), ("warn", "voice_window_cooldown_active"))
        details = json.loads(res["details_json"])
        self.assertEqual(details["package_selection"], "builtin")
        self.assertTrue(details["runtime_ready"])
        self.assertEqual(details["effective_provider_chain"], ["AlmoonDrama3", "SyuanDrama3", "MissingTTS"])
        self.assertEqual(details["loaded_provider_ids"], ["AlmoonDrama3", "SyuanDrama3"])
        self.assertEqual(details["missing_provider_ids"], ["MissingTTS"])
        self.assertTrue(details["window_voice_cooldown"]["active"])
        self.assertEqual(details["window_voice_cooldown"]["configured_seconds"], 180)
        self.assertEqual(details["window_voice_cooldown"]["source"], "window")
        self.assertEqual(details["window_voice_cooldown"]["remaining_seconds"], 150.0)
        self.assertIn("SyuanDrama3", details["active_tts_cooldowns"])
        self.assertEqual(details["active_tts_cooldowns"]["SyuanDrama3"]["http_status"], 402)
        self.assertEqual(details["last_voice_skip"]["reason"], "cooldown")
        self.assertEqual(details["last_voice_skip"]["remaining_seconds"], 150.0)

        # Advancing clock by 5s within the same active cooldown must still validate cleanly (countdown-stable digest).
        self.clock.advance(timedelta(seconds=5))
        replayed = await self.call(
            event, request, "diagnostics.inspect",
            {"check": "capability", "extension_id": "voice"},
            "inspect-voice-cap",
        )
        self.assertTrue(replayed["replayed"])
        self.assertEqual(replayed["report"]["report_id"], inspected["report"]["report_id"])

        # Once window cooldown expires, a fresh check reports PASS / voice_runtime_ready.
        self.clock.advance(timedelta(seconds=200))
        ready = await self.call(
            event, request, "diagnostics.inspect",
            {"check": "capability", "extension_id": "voice"},
            "inspect-voice-cap-ready",
        )
        self.assertEqual(ready["state"], "succeeded", ready)
        res_ready = ready["report"]["results"][0]
        self.assertEqual((res_ready["status"], res_ready["code"]), ("pass", "voice_runtime_ready"))


class PartialRepairDeduplicationAndDeadlineTests(unittest.IsolatedAsyncioTestCase):
    def test_partial_ambient_zero_tags_skips_repair_while_explicit_wrong_lang_and_full_still_repair(self):
        partial_ja = VoiceReplyPolicy(
            trigger_mode="always",
            generation_mode="model_tag",
            conversion_scope="partial",
            language="ja",
            foreign_text_mode="translation",
        )
        full_ja = VoiceReplyPolicy(
            trigger_mode="always",
            generation_mode="model_tag",
            conversion_scope="full",
            language="ja",
            foreign_text_mode="translation",
        )
        plain_resp = LLMResponse(role="assistant", completion_text="哈啊……语音功能，现在好像动不了。")
        wrong_lang_resp = LLMResponse(role="assistant", completion_text="<pc_tts>哈啊，语音现在好像动不了</pc_tts>哈啊。")

        # 1. partial + AMBIENT + 0 spans -> DO NOT force repair!
        self.assertFalse(_should_repair({"prepared": {"voice_reply_policy": partial_ja}}, plain_resp))
        # 2. partial + EXPLICIT (flag or Laya bundle or trigger_mode="request") -> STILL repairs!
        self.assertTrue(_should_repair({"prepared": {"voice_reply_policy": partial_ja, "voice_explicit_request": True}}, plain_resp))
        self.assertTrue(
            _should_repair(
                {
                    "prepared": {
                        "voice_reply_policy": partial_ja,
                        "laya_turn_bundle": parse_turn_intent_bundle({"media_request": "voice"}),
                    }
                },
                plain_resp,
            )
        )
        request_partial = VoiceReplyPolicy(
            trigger_mode="request", generation_mode="model_tag", conversion_scope="partial", language="ja"
        )
        self.assertTrue(_should_repair({"prepared": {"voice_reply_policy": request_partial}}, plain_resp))
        # 3. partial + AMBIENT + wrong-language span -> STILL repairs!
        self.assertTrue(_should_repair({"prepared": {"voice_reply_policy": partial_ja}}, wrong_lang_resp))
        # 4. full + AMBIENT + 0 spans -> STILL repairs!
        self.assertTrue(_should_repair({"prepared": {"voice_reply_policy": full_ja}}, plain_resp))

    def test_is_text_only_request_reuses_multimodal_gate_single_source_of_truth(self):
        self.assertIs(authoring_mod.is_text_only_request, multimodal_gate.is_text_only_request)
        self.assertFalse(authoring_mod.is_text_only_request("我朋友说他只看文字不听语音哈哈"))
        self.assertTrue(
            authoring_mod.is_text_only_request(
                "这次打字吧",
                turn_intent_bundle=parse_turn_intent_bundle({"media_request": "text_only"}),
            )
        )

    async def test_shared_wall_clock_deadline_caps_repair_at_min_20s_40pct_and_bounds_tts(self):
        self.assertAlmostEqual(compute_deferred_repair_timeout(60.0), 20.0)
        self.assertAlmostEqual(compute_deferred_repair_timeout(30.0), 12.0)
        self.assertAlmostEqual(compute_deferred_repair_timeout(120.0), 20.0)
        self.assertAlmostEqual(compute_deferred_repair_timeout(10.0), 4.0)

        # End-to-end: policy.timeout_seconds=1.0 -> repair capped at 0.4s, TTS gets remaining (< 0.85s),
        # never stacking 1.0 + 1.0 = 2.0s!
        policy = VoiceReplyPolicy(
            trigger_mode="always",
            generation_mode="model_tag",
            conversion_scope="full",
            segment_mode="whole",
            language="zh",
            timeout_seconds=1,
        )
        event = FakeEvent()
        prepared = {
            "context": NS(scope=NS(kind=NS(value="private"))),
            "event_id": "deadline-1",
            "event_ref": "deadline-1",
            "channel": "private",
            "voice_reply_policy": policy,
            "native_input": NS(text="你好"),
        }
        prepare_core_reply_event(event, prepared, authorize=_allow)

        seen_repair_overrides: list[float] = []

        async def slow_repair():
            core = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
            seen_repair_overrides.append(core.get("_voice_repair_timeout_override"))
            await asyncio.sleep(0.25)
            return ((0, "你好呀"),)

        observed_tts_timeouts: list[float] = []

        async def fast_renderer(_ctx, _text, *, timeout_seconds, **_kw):
            observed_tts_timeouts.append(timeout_seconds)
            return RECORD_OK

        plan = await prepare_deferred_whole_voice_stream(
            event,
            prepared,
            visible_text="你好呀",
            spans=(),
            renderer=fast_renderer,
            delivery=None,
            authorize=_allow,
            repair_fn=slow_repair,
        )
        self.assertIsNotNone(plan)
        self.assertEqual(len(seen_repair_overrides), 1)
        self.assertLessEqual(seen_repair_overrides[0], 0.41)
        items = [item async for item in stream_deferred_whole_voice(event, prepared, plan)]
        self.assertEqual(len(items), 1)
        self.assertEqual(len(observed_tts_timeouts), 1)
        self.assertLess(observed_tts_timeouts[0], 0.85)

        # Hanging repair is timed out at ~0.4s instead of waiting the full 1.0s.
        event_hang = FakeEvent()
        prepare_core_reply_event(event_hang, dict(prepared), authorize=_allow)

        async def hanging_repair():
            await asyncio.sleep(5.0)
            return ((0, "too late"),)

        started = asyncio.get_running_loop().time()
        plan_hang = await prepare_deferred_whole_voice_stream(
            event_hang,
            dict(prepared),
            visible_text="你好呀",
            spans=(),
            renderer=fast_renderer,
            delivery=None,
            authorize=_allow,
            repair_fn=hanging_repair,
        )
        elapsed = asyncio.get_running_loop().time() - started
        self.assertIsNone(plan_hang)
        self.assertLess(elapsed, 0.85)
        diag = event_hang.get_extra(CORE_REPLY_CONTEXT_EXTRA)["_voice_reply_diagnostics"][-1]
        self.assertEqual(diag["repair_error_type"], "TimeoutError")

        # Standalone run_deferred_voice_authoring_repair also caps _repair_stateless at min(20s, 0.4*timeout).
        event_sa = FakeEvent()
        prepare_core_reply_event(event_sa, dict(prepared), authorize=_allow)

        async def slow_chat(**_kw):
            await asyncio.sleep(5.0)
            return LLMResponse(role="assistant", completion_text='{"segments":[{"index":1,"speech":"hi"}]}')

        started_sa = asyncio.get_running_loop().time()
        sa_plan = await run_deferred_voice_authoring_repair(
            event_sa,
            {"provider": NS(text_chat=slow_chat), "raw_draft": "你好呀"},
        )
        elapsed_sa = asyncio.get_running_loop().time() - started_sa
        self.assertIsNone(sa_plan)
        self.assertLess(elapsed_sa, 0.85)


class TtsFailoverAndErrorSnippetTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        reset_tts_provider_cooldowns()

    def tearDown(self):
        reset_tts_provider_cooldowns()

    async def test_fishaudio_stream_and_s3_pro_attach_bounded_redacted_snippet_and_raise_unexpected_content(self):
        secret_token = "sk" + "-live-token-" + ("9" * 24)
        json_err_body = (
            f'{{"error":"insufficient_quota","api_key":"{secret_token}","detail":"'
            + ("x" * 2000)
            + '"}'
        ).encode("utf-8")

        class _StreamResp:
            def __init__(self, status_code: int, content_type: str, payload: bytes):
                self.status_code = status_code
                self.headers = {"content-type": content_type}
                self._payload = payload

            async def aiter_bytes(self):
                for idx in range(0, len(self._payload), 128):
                    yield self._payload[idx : idx + 128]

        def _make_client_cls(resp):
            class _Ctx:
                async def __aenter__(self):
                    return resp

                async def __aexit__(self, *_a):
                    return False

            class _Client:
                def __init__(self, **_kw):
                    self.is_closed = False

                async def __aenter__(self):
                    return self

                async def __aexit__(self, *_a):
                    return False

                async def aclose(self):
                    self.is_closed = True

                def stream(self, *_a, **_kw):
                    return _Ctx()

            return _Client

        provider = NS(
            api_base="https://tts.example.test/v1",
            headers={"Authorization": f"Bearer {secret_token}"},
            timeout=30,
            proxy="",
            _generate_request=AsyncMock(return_value=NS(model_dump=lambda **_kw: {"text": "hi"})),
        )

        # 1. HTTP 200 non-audio JSON relay error -> TTSUnexpectedContentError (failover-eligible, bounded & redacted!)
        with (
            patch("httpx.AsyncClient", _make_client_cls(_StreamResp(200, "application/json", json_err_body))),
            patch("ormsgpack.packb", return_value=b"packed"),
        ):
            with self.assertRaises(TTSUnexpectedContentError) as ctx_200:
                await synthesize_fishaudio_stream(provider, "hello", max_bytes=1024 * 1024)
        err_200 = ctx_200.exception
        self.assertEqual(err_200.status_code, 200)
        self.assertTrue(_can_failover_provider(err_200))
        self.assertTrue(_is_tts_quota_exhaustion(err_200, http_status=200))
        self.assertNotIn(secret_token, err_200.body_snippet)
        self.assertNotIn(secret_token, str(err_200))
        self.assertLessEqual(len(err_200.body_snippet.encode("utf-8")), 512)

        # 2. HTTP 403 with insufficient_quota in body -> FishAudioHTTPError attaches redacted snippet & trips quota detector!
        with (
            patch("httpx.AsyncClient", _make_client_cls(_StreamResp(403, "application/json", json_err_body))),
            patch("ormsgpack.packb", return_value=b"packed"),
        ):
            with self.assertRaises(FishAudioHTTPError) as ctx_403:
                await synthesize_fishaudio_stream(provider, "hello", max_bytes=1024 * 1024)
        err_403 = ctx_403.exception
        self.assertEqual(err_403.status_code, 403)
        self.assertIn("insufficient_quota", err_403.body_snippet)
        self.assertNotIn(secret_token, err_403.body_snippet)
        self.assertTrue(_is_tts_quota_exhaustion(err_403, http_status=403))

        # 3. synthesize_s3_pro: HTTP 200 JSON error -> TTSUnexpectedContentError; HTTP 429 quota -> S3ProHTTPError with snippet
        provider._s3_pro_client_entry = None
        with (
            patch("httpx.AsyncClient", _make_client_cls(_StreamResp(200, "application/json", json_err_body))),
            patch("ormsgpack.packb", return_value=b"packed"),
        ):
            with self.assertRaises(TTSUnexpectedContentError) as s3_200:
                await synthesize_s3_pro(provider, "hello", model="s3-pro", language="ja", max_bytes=1024 * 1024)
        self.assertNotIn(secret_token, s3_200.exception.body_snippet)
        self.assertTrue(_can_failover_provider(s3_200.exception))

        provider._s3_pro_client_entry = None
        with (
            patch("httpx.AsyncClient", _make_client_cls(_StreamResp(429, "application/json", json_err_body))),
            patch("ormsgpack.packb", return_value=b"packed"),
            patch("astrbot_host.fish_audio.asyncio.sleep", new_callable=AsyncMock),
        ):
            with self.assertRaises(S3ProHTTPError) as s3_429:
                await synthesize_s3_pro(provider, "hello", model="s3-pro", language="ja", max_bytes=1024 * 1024)
        self.assertEqual(s3_429.exception.status_code, 429)
        self.assertIn("insufficient_quota", s3_429.exception.body_snippet)
        self.assertNotIn(secret_token, s3_429.exception.body_snippet)
        self.assertTrue(_is_tts_quota_exhaustion(s3_429.exception, http_status=429))

    async def test_cloudflare_520_522_524_unexpected_200_and_empty_none_audio_fail_over_cleanly(self):
        scope = ScopeRef("inst", "aiocqhttp", ScopeKind.PRIVATE, "u-cf", "b1", "a1", "c1", "s1")
        task = NS(scope=scope)
        p1 = _make_tts_provider("tts_primary", model="drama-3")
        p2 = _make_tts_provider("tts_backup", model="drama-3")
        ctx = NS(get_all_tts_providers=lambda: [p1, p2])
        voice_reply = NativeVoiceReply(ctx)

        for label, failure in (
            ("cf_520", FishAudioHTTPError(520)),
            ("cf_522", FishAudioHTTPError(522)),
            ("cf_524", FishAudioHTTPError(524)),
            ("http_200_json", TTSUnexpectedContentError(200, "application/json", body_snippet="relay error")),
            ("empty_none", None),
        ):
            with self.subTest(label=label):
                reset_tts_provider_cooldowns()
                seen: list[str] = []

                async def _synth(provider, _text, _timeout, extra_params=None, _failure=failure, _seen=seen):
                    _ = extra_params
                    pid = provider.meta().id
                    _seen.append(pid)
                    if pid == "tts_primary":
                        if isinstance(_failure, BaseException):
                            raise _failure
                        return None
                    return b"ID3ok-backup-audio"

                with patch.object(NativeVoiceReply, "_synthesize", new_callable=AsyncMock, side_effect=_synth):
                    result = await voice_reply.render(
                        task,
                        "おはよう",
                        provider_id="tts_primary,tts_backup",
                        retry_backoff_seconds=0.0,
                    )
                self.assertIsNotNone(result)
                self.assertEqual(result["type"], "record")
                self.assertEqual(seen, ["tts_primary", "tts_backup"])

        # Single provider returning None does NOT double-call/re-bill itself.
        single_calls: list[str] = []

        async def _single_none(provider, _text, _timeout, extra_params=None):
            _ = extra_params
            single_calls.append(provider.meta().id)
            return None

        single_ctx = NS(get_all_tts_providers=lambda: [p1], get_using_tts_provider=lambda _u=None: p1)
        report: dict = {}
        with patch.object(NativeVoiceReply, "_synthesize", new_callable=AsyncMock, side_effect=_single_none):
            res_none = await NativeVoiceReply(single_ctx).render(
                task, "单源空音频", provider_id="tts_primary", retry_backoff_seconds=0.0, failure_report=report
            )
        self.assertIsNone(res_none)
        self.assertEqual(single_calls, ["tts_primary"])
        self.assertEqual(report.get("error_type"), "EmptyAudioPayload")


if __name__ == "__main__":
    unittest.main()
