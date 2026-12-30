"""Regression tests for image delivery result=241 isolation, NAI single-ref
fallback prompt adaptation, model_review bounded redraws, wire projection
submitted-image eviction imports, negative prompt merge deduplication, and
redacted 4xx endpoint diagnostics logging.
"""

from __future__ import annotations

import base64
from dataclasses import replace
import json
import logging
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, patch

from astrbot.core.agent.message import ImageURLPart, Message, ToolCall
from astrbot.core.agent.run_context import ContextWrapper
from astrbot.core.agent.tool import ToolSet
from astrbot.core.astr_agent_context import AstrAgentContext
from astrbot.core.message.components import Image, Plain, Record
from astrbot.core.message.message_event_result import (
    MessageChain,
    MessageEventResult,
    ResultContentType,
)
from astrbot.core.provider.entities import ProviderRequest
from astrbot.core.star.context import Context
from mcp.types import CallToolResult, ImageContent

from astrbot_host.core_reply import (
    CORE_REPLY_CONTEXT_EXTRA,
    activate_core_reply_delivery_guard,
    await_core_reply_post_delivery,
    enqueue_session_post_delivery,
    prepare_core_reply_event,
)
from astrbot_host.core_reply_image_delivery import (
    complete_generated_image_delivery,
    observe_generated_image_cache,
    observe_generated_image_publication,
    observe_generated_image_send,
)
from astrbot_host.core_reply_image_prompt import (
    MODEL_REVIEW_MAX_REDRAWS_PER_TURN,
    inject_core_image_prompt,
)
from astrbot_host.core_reply_native_send import (
    SendMessageToUserTool,
    _extract_media_keys,
    clear_core_reply_send_tool_cache,
    inject_core_reply_send_tool,
)
from astrbot_host.core_reply_tool_guard import mark_managed_turn
from astrbot_host.core_reply_tools import close_core_reply_tools, inject_core_reply_tools, native_tool_name
from astrbot_host.core_reply_tracking import (
    CORE_REPLY_TRACKING_EXTRA,
    finish_core_reply_tracking,
    mark_core_reply_inflight,
    prepare_core_reply_tracking,
)
from astrbot_host.core_reply_voice import is_transient_voice_highway_error
from astrbot_host.core_reply_wire_projection import project_wire_messages
from astrbot_host.native_extensions.image_native import output_routing
from astrbot_host.native_extensions.image_native.nai_backend import NAIImageBackend
from astrbot_host.native_extensions.image_native.types import (
    BackendResult,
    ImageInvocation,
    ReferenceImage,
)
from companion_v2.adapters.astrbot.native import NativeConversationInput
from companion_v2.capabilities.models import CapabilityAuthorizationState
from companion_v2.capabilities.repositories import CapabilityRepository
from companion_v2.configuration.models import ConfigLayer, ConfigTarget
from companion_v2.conversation.media.output_settings import (
    DEFAULTS as OUTPUT_DEFAULTS,
    GROUP as OUTPUT_GROUP,
    ImageOutputConfigurationOwner,
    apply_prompts,
    configuration_fields as output_fields,
)
from companion_v2.execution.models import TaskContext, TaskError, require
from companion_v2.foundation.outcome import Outcome
from companion_v2.foundation.refs import AudienceRef
from companion_v2.identity_policy.personas import ConversationRoute
from companion_v2.references.prompt_authoring import (
    adapt_prompt_for_single_reference_fallback,
    detect_multi_reference_prompt,
)
from tests.native_image_support import NativeImageFixture
from tests.test_astrbot_core_reply import FakeEvent
from tests.test_conversation_images import image_bytes
from tests.test_core_reply_pipeline import PipelineEvent
from tests.test_host_application import HostFixture
from tests.test_management_access import NOW, SCOPE


_TINY_PNG_B64 = base64.b64encode(image_bytes("blue")).decode("ascii")
_TINY_PNG_DATA_URL = f"data:image/png;base64,{_TINY_PNG_B64}"


class _ActionFailed(Exception):
    def __init__(self, result):
        self.result = result
        super().__init__(f"<ActionFailed {result!r}>")


_ActionFailed.__name__ = "ActionFailed"


class Result241DeliveryIsolationTests(unittest.IsolatedAsyncioTestCase):
    def _prepare_turn(self, *, channel: str = "group"):
        clear_core_reply_send_tool_cache()
        event = PipelineEvent()
        event.unified_msg_origin = (
            "qq-main:GroupMessage:10001" if channel == "group" else "qq-main:FriendMessage:20002"
        )
        platform = NS(meta=lambda: NS(id="qq-main", name="aiocqhttp"), send_by_session=AsyncMock())
        host = Context.__new__(Context)
        host.platform_manager = NS(platform_insts=[platform])
        host.astrbot_config_mgr = NS(get_conf=lambda _: {})
        authorize = AsyncMock(return_value=Outcome.success(True))
        sent_texts: list[str] = []
        stages: list[str] = []
        presence_ended: list[bool] = []
        prepare_core_reply_event(
            event,
            {"event_id": "900001", "event_ref": "ev-241-iso", "channel": channel, "context": object()},
            authorize=authorize,
            on_sent=lambda _prep, text: sent_texts.append(text),
            on_delivery=stages.append,
            on_reply_end=lambda: presence_ended.append(True),
        )
        original = SendMessageToUserTool()
        request = ProviderRequest(func_tool=ToolSet(tools=[original]))
        assert inject_core_reply_send_tool(event, request)
        wrapper = ContextWrapper(context=AstrAgentContext(context=host, event=event))
        tool = request.func_tool.get_tool(original.name)
        return event, wrapper, tool, platform, sent_texts, stages, presence_ended

    async def test_image_only_result_241_blocks_image_retry_but_delivers_captions_and_post_voice(self):
        with TemporaryDirectory() as tmp:
            img_file = Path(tmp) / "gen_sample.png"
            img_file.write_bytes(image_bytes("blue"))
            img_url = "https://example.invalid/gen_sample.png"

            event, wrapper, tool, platform, _sent, _stages, presence_ended = self._prepare_turn(channel="group")
            state = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)

            platform.send_by_session.side_effect = _ActionFailed(
                {
                    "status": "failed",
                    "retcode": 100,
                    "wording": "send group message rejected: result=241 err=",
                }
            )
            receipt_raw = await tool.call(
                wrapper,
                end_turn=False,
                messages=[{"type": "image", "url": img_url}],
            )
            receipt = json.loads(receipt_raw)
            self.assertEqual(receipt["status"], "accepted_unconfirmed")
            self.assertEqual(receipt["platform_code"], "result=241")
            self.assertFalse(receipt["retry_allowed"])
            self.assertIn("补发配文", receipt["instruction"])
            self.assertNotIn("<pc_turn_done/>", receipt["instruction"])

            # Ambiguous 241 ack must NOT poison global send_unknown or tear down turn presence.
            self.assertEqual(state["send_unknown"], 0)
            self.assertEqual(state["send_ambiguous_ack"], 1)
            self.assertEqual(presence_ended, [])

            # Retrying the same image (both identical args and wrapped with caption) is blocked.
            with self.assertRaises(TaskError) as retry_exact:
                await tool.call(wrapper, messages=[{"type": "image", "url": img_url}])
            self.assertEqual(retry_exact.exception.code, "core_reply_delivery_unknown")
            with self.assertRaises(TaskError) as retry_wrapped:
                await tool.call(
                    wrapper,
                    messages=[
                        {"type": "plain", "text": "重新发一下"},
                        {"type": "image", "url": img_url},
                    ],
                )
            self.assertEqual(retry_wrapped.exception.code, "core_reply_delivery_unknown")
            platform.send_by_session.assert_awaited_once()

            # Follow-up text bubbles succeed cleanly.
            event.set_result(
                MessageEventResult()
                .message("第一句配文")
                .set_result_content_type(ResultContentType.LLM_RESULT)
            )
            activate_core_reply_delivery_guard(event)
            await event.send(MessageChain(chain=[Plain("第一句配文")]))
            await event.send(MessageChain(chain=[Plain("第二句配文")]))
            self.assertEqual(len(event.sent), 2)
            self.assertEqual(state["send_returns"], 2)

            # Enqueued post-delivery voice task runs instead of being short-circuited.
            voice_ran: list[str] = []

            async def _post_voice():
                voice_ran.append("voice_delivered")
                return True

            enqueue_session_post_delivery(event, state, _post_voice)
            await await_core_reply_post_delivery(event)
            self.assertEqual(voice_ran, ["voice_delivered"])

            # complete_generated_image_delivery recognizes ambiguous_ack without appending a false warning.
            delivery = {
                "application": None,
                "context": None,
                "offers": {("companion_v2_image_edit", "call-img-1"): ("imgart_1",)},
                "cached": {},
                "cache_calls": {},
                "cached_artifacts": {},
                "returned_artifacts": set(),
                "pushed_artifacts": set(),
                "fallback_sent_artifacts": set(),
                "fallback_sent_locators": set(),
            }
            state["_generated_image_delivery"] = delivery
            observe_generated_image_cache(
                event,
                NS(tool_name="companion_v2_image_edit", tool_call_id="call-img-1", file_path=str(img_file)),
            )
            observe_generated_image_send(
                delivery,
                MessageChain(chain=[Image.fromFileSystem(str(img_file))]),
                "ambiguous_ack",
            )
            response = NS(
                role="assistant",
                tools_call_name=(),
                completion_text="第一句配文",
                result_chain=MessageChain(chain=[Plain("第一句配文")]),
            )
            await complete_generated_image_delivery(
                event, response, runner=NS(streaming=False, was_aborted=lambda: False)
            )
            self.assertEqual(response.result_chain.get_plain_text(), "第一句配文")
            self.assertTrue(delivery.get("reported"))

    async def test_text_message_result_241_keeps_silent_end_instruction(self):
        event, wrapper, tool, platform, _sent, _stages, _ended = self._prepare_turn(channel="group")
        platform.send_by_session.side_effect = _ActionFailed(
            {"status": "failed", "retcode": 100, "wording": "send group message rejected: result=241 err="}
        )
        receipt = json.loads(
            await tool.call(wrapper, messages=[{"type": "plain", "text": "已经发好啦"}])
        )
        self.assertEqual(receipt["platform_code"], "result=241")
        self.assertIn("<pc_turn_done/>", receipt["instruction"])
        state = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
        self.assertEqual(state["send_unknown"], 0)
        self.assertEqual(state["send_ambiguous_ack"], 1)
        self.assertEqual(state["_reply_receipts"].counts["ambiguous_ack"], 1)

    async def test_streaming_and_post_delivery_still_abort_on_genuine_send_unknown(self):
        event, wrapper, tool, platform, _sent, _stages, _ended = self._prepare_turn(channel="group")
        platform.send_by_session.side_effect = TimeoutError("socket read timeout")
        with self.assertRaises(TimeoutError):
            await tool.call(wrapper, messages=[{"type": "image", "url": "https://example.invalid/pic.png"}])

        state = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
        self.assertEqual(state["send_unknown"], 1)
        self.assertEqual(state["send_ambiguous_ack"], 0)

        post_ran: list[str] = []

        async def _post_voice():
            post_ran.append("should_not_run")

        enqueue_session_post_delivery(event, state, _post_voice)
        await await_core_reply_post_delivery(event)
        self.assertEqual(post_ran, [])

    async def test_group_tracking_and_admission_recover_cleanly_after_result_241(self):
        from datetime import datetime, timezone
        from companion_v2.conversation.group_admission import GroupReplyAdmission
        from companion_v2.foundation.refs import ScopeKind, ScopeRef, SubjectKind, SubjectRef
        from companion_v2.identity_policy.models import (
            AuthenticatedHostPrincipal,
            ResolvedIdentity,
            RoleBinding,
        )
        from companion_v2.storage.runtime import StorageRuntime

        with TemporaryDirectory() as tmp:
            runtime = StorageRuntime.open(data_root=Path(tmp) / "v2", installation_id="inst-grp-241")
            try:
                scope = ScopeRef(
                    "inst-grp-241",
                    "qq-main",
                    ScopeKind.GROUP,
                    "10001",
                    bot_id="bot-1",
                    account_id="acct-1",
                    conversation_id="conv-1",
                    session_id="sess-1",
                )
                principal = AuthenticatedHostPrincipal("inst-grp-241", "host-1", "qq-main", "123456")
                actor = ResolvedIdentity(
                    principal=principal,
                    subject=SubjectRef("inst-grp-241", SubjectKind.HUMAN, "u-1"),
                    binding_id="bind-1",
                    binding_revision=1,
                    policy_revision=1,
                )
                role = RoleBinding(
                    scope=scope,
                    role=SubjectRef("inst-grp-241", SubjectKind.BOT, "role-1"),
                    revision=1,
                )
                ctx = TaskContext(actor, role, AudienceRef(scope, (actor.subject,)))
                admission = GroupReplyAdmission(
                    NS(runtime=runtime, recalls=NS(recalled=lambda *_a, **_kw: False))
                )
                now_dt = datetime(2026, 12, 29, 10, 31, 0, tzinfo=timezone.utc)

                clear_core_reply_send_tool_cache()
                event = PipelineEvent()
                event.unified_msg_origin = "qq-main:GroupMessage:10001"
                platform = NS(meta=lambda: NS(id="qq-main", name="aiocqhttp"), send_by_session=AsyncMock())
                host = Context.__new__(Context)
                host.platform_manager = NS(platform_insts=[platform])
                host.astrbot_config_mgr = NS(get_conf=lambda _: {})
                prepared = {"event_id": "evt-grp-241", "event_ref": "evt-grp-241", "channel": "group", "context": ctx}
                from astrbot_host.core_reply_telemetry import (
                    CORE_REPLY_TELEMETRY_EXTRA,
                    finish_core_reply_telemetry,
                    observe_core_reply_delivery,
                    prepare_core_reply_telemetry,
                )
                prepare_core_reply_event(
                    event,
                    prepared,
                    authorize=AsyncMock(return_value=Outcome.success(True)),
                    on_delivery=lambda stage: observe_core_reply_delivery(event, stage),
                )
                prepare_core_reply_telemetry(
                    event,
                    ProviderRequest(),
                    application=NS(runtime=runtime),
                    now=lambda: now_dt,
                )
                prepare_core_reply_tracking(
                    event, prepared, admission=admission, now=lambda: now_dt, reason="mention", mentioned=True
                )
                mark_core_reply_inflight(event)

                original = SendMessageToUserTool()
                request = ProviderRequest(func_tool=ToolSet(tools=[original]))
                assert inject_core_reply_send_tool(event, request)
                wrapper = ContextWrapper(context=AstrAgentContext(context=host, event=event))
                tool = request.func_tool.get_tool(original.name)

                platform.send_by_session.side_effect = _ActionFailed(
                    {"status": "failed", "retcode": 100, "wording": "send group message rejected: result=241 err="}
                )
                receipt = json.loads(
                    await tool.call(wrapper, end_turn=False, messages=[{"type": "image", "url": "https://example.invalid/g.png"}])
                )
                self.assertEqual(receipt["platform_code"], "result=241")

                tracking = event.get_extra(CORE_REPLY_TRACKING_EXTRA)
                self.assertFalse(tracking["completed"])
                self.assertEqual(tracking["unknown_sends"], 0)
                self.assertEqual(tracking["ambiguous_sends"], 1)
                self.assertNotEqual(tracking["send_state"], "unknown")
                telemetry = event.get_extra(CORE_REPLY_TELEMETRY_EXTRA)["record"]["delivery"]
                self.assertEqual(telemetry["unknown"], 0)
                self.assertNotEqual(telemetry["state"], "unknown")

                # Follow-up caption via event.send transitions group tracking & admission to "returned".
                event.set_result(
                    MessageEventResult().message("刚练完琴拍的").set_result_content_type(ResultContentType.LLM_RESULT)
                )
                activate_core_reply_delivery_guard(event)
                await event.send(MessageChain(chain=[Plain("刚练完琴拍的")]))
                finish_core_reply_tracking(event)
                finish_core_reply_telemetry(event)

                self.assertEqual(tracking["send_state"], "returned")
                self.assertEqual(tracking["send_returns"], 1)
                self.assertEqual(tracking["unknown_sends"], 0)
                self.assertEqual(telemetry["state"], "returned")
                self.assertEqual(telemetry["unknown"], 0)
                saved = admission.recorded_core_reply(ctx, "evt-grp-241")
                self.assertEqual(saved["send_state"], "returned")
                self.assertEqual(saved["unknown_sends"], 0)
                self.assertEqual(saved["ambiguous_sends"], 1)
                self.assertIn("刚练完琴拍的", saved["text"])
                self.assertTrue(admission._within_group_cooldown(ctx, "", now_dt, cooldown_seconds=30))
                self.assertTrue(admission._core_continuation(ctx, saved, now_dt))

                # Mixed sequences must respect monotonic precedence: returned > ambiguous_ack > failed > started.
                # 1) Phase 1 returned -> Phase 2 started -> Phase 2 hits 241: stays "returned" everywhere.
                ev_ret_241 = PipelineEvent()
                ev_ret_241.unified_msg_origin = "qq-main:GroupMessage:10001"
                prep_ret_241 = {
                    "event_id": "evt-ret-then-241",
                    "event_ref": "evt-ret-then-241",
                    "channel": "group",
                    "context": ctx,
                }
                prepare_core_reply_event(
                    ev_ret_241,
                    prep_ret_241,
                    authorize=AsyncMock(return_value=Outcome.success(True)),
                    on_delivery=lambda stage: observe_core_reply_delivery(ev_ret_241, stage),
                )
                prepare_core_reply_telemetry(
                    ev_ret_241, ProviderRequest(), application=NS(runtime=runtime), now=lambda: now_dt
                )
                prepare_core_reply_tracking(
                    ev_ret_241, prep_ret_241, admission=admission, now=lambda: now_dt, reason="mention", mentioned=True
                )
                mark_core_reply_inflight(ev_ret_241)
                core_r241 = ev_ret_241.get_extra(CORE_REPLY_CONTEXT_EXTRA)
                core_r241["_notify_part"]("started", part=MessageChain(chain=[Plain("第一句正文")]))
                core_r241["send_returns"] += 1
                core_r241["_notify_part"]("returned", result={"message_id": "m-1"}, part=MessageChain(chain=[Plain("第一句正文")]))
                core_r241["_notify_part"]("started", part=MessageChain(chain=[Image(file="/tmp/sticker.png")]))
                core_r241["send_ambiguous_ack"] += 1
                core_r241["_notify_part"]("unknown", continuing=True, ambiguous=True)
                fin_r241 = finish_core_reply_tracking(ev_ret_241)
                finish_core_reply_telemetry(ev_ret_241, delivery=core_r241)
                self.assertEqual(fin_r241["send_state"], "returned")
                self.assertEqual(fin_r241["send_returns"], 1)
                self.assertEqual(fin_r241["ambiguous_sends"], 1)
                saved_r241 = admission.recorded_core_reply(ctx, "evt-ret-then-241")
                self.assertEqual(saved_r241["send_state"], "returned")
                self.assertTrue(admission._core_continuation(ctx, saved_r241, now_dt))
                self.assertEqual(
                    ev_ret_241.get_extra(CORE_REPLY_TELEMETRY_EXTRA)["record"]["delivery"]["state"],
                    "returned",
                )

                # 2) Phase 1 hits 241 -> Phase 2 started -> Phase 2 fails: stays "ambiguous_ack" and preserves cooldown.
                ev_241_fail = PipelineEvent()
                ev_241_fail.unified_msg_origin = "qq-main:GroupMessage:10001"
                prep_241_fail = {
                    "event_id": "evt-241-then-fail",
                    "event_ref": "evt-241-then-fail",
                    "channel": "group",
                    "context": ctx,
                }
                prepare_core_reply_event(
                    ev_241_fail,
                    prep_241_fail,
                    authorize=AsyncMock(return_value=Outcome.success(True)),
                    on_delivery=lambda stage: observe_core_reply_delivery(ev_241_fail, stage),
                )
                prepare_core_reply_telemetry(
                    ev_241_fail, ProviderRequest(), application=NS(runtime=runtime), now=lambda: now_dt
                )
                prepare_core_reply_tracking(
                    ev_241_fail, prep_241_fail, admission=admission, now=lambda: now_dt, reason="mention", mentioned=True
                )
                mark_core_reply_inflight(ev_241_fail)
                core_241f = ev_241_fail.get_extra(CORE_REPLY_CONTEXT_EXTRA)
                core_241f["_notify_part"]("started")
                core_241f["send_ambiguous_ack"] += 1
                core_241f["_notify_part"]("unknown", continuing=True, ambiguous=True)
                core_241f["_notify_part"]("started")
                core_241f["send_failed"] += 1
                core_241f["_notify_part"]("failed")
                fin_241f = finish_core_reply_tracking(ev_241_fail)
                finish_core_reply_telemetry(ev_241_fail, delivery=core_241f)
                self.assertEqual(fin_241f["send_state"], "ambiguous_ack")
                self.assertEqual(fin_241f["ambiguous_sends"], 1)
                self.assertEqual(fin_241f["send_failed"], 1)
                saved_241f = admission.recorded_core_reply(ctx, "evt-241-then-fail")
                self.assertEqual(saved_241f["send_state"], "ambiguous_ack")
                self.assertTrue(admission._within_group_cooldown(ctx, "", now_dt, cooldown_seconds=30))
                self.assertEqual(
                    ev_241_fail.get_extra(CORE_REPLY_TELEMETRY_EXTRA)["record"]["delivery"]["state"],
                    "ambiguous_ack",
                )

                # 3) Phase 1 fails -> Phase 2 hits 241: promotes cleanly to "ambiguous_ack".
                ev_fail_241 = PipelineEvent()
                ev_fail_241.unified_msg_origin = "qq-main:GroupMessage:10001"
                prep_fail_241 = {
                    "event_id": "evt-fail-then-241",
                    "event_ref": "evt-fail-then-241",
                    "channel": "group",
                    "context": ctx,
                }
                prepare_core_reply_event(
                    ev_fail_241,
                    prep_fail_241,
                    authorize=AsyncMock(return_value=Outcome.success(True)),
                    on_delivery=lambda stage: observe_core_reply_delivery(ev_fail_241, stage),
                )
                prepare_core_reply_telemetry(
                    ev_fail_241, ProviderRequest(), application=NS(runtime=runtime), now=lambda: now_dt
                )
                prepare_core_reply_tracking(
                    ev_fail_241, prep_fail_241, admission=admission, now=lambda: now_dt, reason="mention", mentioned=True
                )
                mark_core_reply_inflight(ev_fail_241)
                core_f241 = ev_fail_241.get_extra(CORE_REPLY_CONTEXT_EXTRA)
                core_f241["_notify_part"]("started")
                core_f241["send_failed"] += 1
                core_f241["_notify_part"]("failed")
                core_f241["_notify_part"]("started")
                core_f241["send_ambiguous_ack"] += 1
                core_f241["_notify_part"]("unknown", continuing=True, ambiguous=True)
                fin_f241 = finish_core_reply_tracking(ev_fail_241)
                finish_core_reply_telemetry(ev_fail_241, delivery=core_f241)
                self.assertEqual(fin_f241["send_state"], "ambiguous_ack")
                self.assertEqual(
                    ev_fail_241.get_extra(CORE_REPLY_TELEMETRY_EXTRA)["record"]["delivery"]["state"],
                    "ambiguous_ack",
                )
            finally:
                runtime.close()

    async def test_text_send_result_241_prevents_duplicate_final_reply_and_mixed_parts_keep_caption(self):
        # 1) Pure text via send_message_to_user hitting 241 must suppress verbatim final reply duplicate.
        event, wrapper, tool, platform, _sent, _stages, _ended = self._prepare_turn(channel="group")
        platform.send_by_session.side_effect = _ActionFailed(
            {"status": "failed", "retcode": 100, "wording": "send group message rejected: result=241 err="}
        )
        await tool.call(wrapper, messages=[{"type": "plain", "text": "同一句回复"}])
        event.set_result(
            MessageEventResult().message("同一句回复").set_result_content_type(ResultContentType.LLM_RESULT)
        )
        activate_core_reply_delivery_guard(event)
        await event.send(MessageChain(chain=[Plain("同一句回复")]))
        self.assertEqual(event.sent, [])

        # 2) Mixed [Image, Plain] split into [img_part, txt_part]: image 241 continues to send text part.
        event2, wrapper2, tool2, platform2, _sent2, _stages2, _ended2 = self._prepare_turn(channel="group")
        from astrbot_host import core_reply_native_send as ns_mod
        calls: list[list[type]] = []

        async def _send_mixed(_session, wire):
            types = [type(item) for item in getattr(wire, "chain", ())]
            calls.append(types)
            if Image in types:
                raise _ActionFailed(
                    {"status": "failed", "retcode": 100, "wording": "send group message rejected: result=241 err="}
                )
            return {"message_id": "mid-txt"}

        platform2.send_by_session.side_effect = _send_mixed
        img_part = MessageChain(chain=[Image.fromURL("https://example.invalid/mixed.png")])
        txt_part = MessageChain(chain=[Plain("混合配文")])
        with patch.object(ns_mod, "native_reply_messages", return_value=[img_part, txt_part]):
            receipt_mixed = json.loads(
                await tool2.call(
                    wrapper2,
                    messages=[
                        {"type": "image", "url": "https://example.invalid/mixed.png"},
                        {"type": "plain", "text": "混合配文"},
                    ],
                )
            )
        self.assertEqual(len(calls), 2)
        self.assertIn(Image, calls[0])
        self.assertIn(Plain, calls[1])
        self.assertEqual(receipt_mixed["platform_code"], "result=241")

    async def test_private_auto_fallback_result_241_does_not_poison_final_text_reply(self):
        with TemporaryDirectory() as tmp:
            img_file = Path(tmp) / "pending_private.png"
            img_file.write_bytes(image_bytes("blue"))
            event = PipelineEvent()
            event.unified_msg_origin = "qq-main:FriendMessage:20002"
            fallback_attempts = 0
            original_send = event.send

            async def _send_with_241_on_image(msg, *args, **kwargs):
                nonlocal fallback_attempts
                if any(isinstance(c, Image) for c in getattr(msg, "chain", ())):
                    fallback_attempts += 1
                    raise _ActionFailed(
                        {"status": "failed", "retcode": 100, "wording": "send private message rejected: result=241 err="}
                    )
                return await original_send(msg, *args, **kwargs)

            event.send = _send_with_241_on_image
            from companion_v2.foundation.refs import ScopeKind, SubjectKind, SubjectRef
            user = SubjectRef("inst", SubjectKind.HUMAN, "u1")
            ctx = NS(
                scope=NS(kind=ScopeKind.PRIVATE),
                actor=NS(subject=user),
                audience=NS(recipients=(user,)),
            )
            prepare_core_reply_event(
                event,
                {"event_id": "priv-241", "event_ref": "priv-241", "channel": "private", "context": ctx},
                authorize=AsyncMock(return_value=Outcome.success(True)),
            )
            state = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
            delivery = {
                "application": None,
                "context": ctx,
                "offers": {("companion_v2_image_generate", "call-1"): ("imgart_p1",)},
                "cached": {},
                "cache_calls": {},
                "cached_artifacts": {},
                "returned_artifacts": set(),
                "published_artifacts": set(),
                "pushed_artifacts": set(),
                "fallback_sent_artifacts": set(),
                "fallback_sent_locators": set(),
            }
            state["_generated_image_delivery"] = delivery
            observe_generated_image_cache(
                event,
                NS(tool_name="companion_v2_image_generate", tool_call_id="call-1", file_path=str(img_file)),
            )
            response = NS(
                role="assistant",
                tools_call_name=(),
                completion_text="私聊最终正文",
                result_chain=MessageChain(chain=[Plain("私聊最终正文")]),
            )
            with (
                patch(
                    "astrbot_host.core_reply_image_delivery._read_image_output_settings_async",
                    new=AsyncMock(return_value=({"pending_image_auto_fallback": True, "max_calls_per_turn": 3}, None)),
                ),
                patch(
                    "astrbot_host.core_reply_image_delivery._check_image_permission_async",
                    new=AsyncMock(return_value=None),
                ),
            ):
                await complete_generated_image_delivery(
                    event, response, runner=NS(streaming=False, was_aborted=lambda: False)
                )
            self.assertEqual(fallback_attempts, 1)
            self.assertEqual(state["send_unknown"], 0)
            self.assertEqual(state["send_ambiguous_ack"], 1)
            self.assertEqual(response.result_chain.get_plain_text(), "私聊最终正文")
            # Subsequent RespondStage event.send still succeeds without raising core_reply_delivery_unknown.
            event.set_result(
                MessageEventResult().message("私聊最终正文").set_result_content_type(ResultContentType.LLM_RESULT)
            )
            activate_core_reply_delivery_guard(event)
            await event.send(MessageChain(chain=[Plain("私聊最终正文")]))
            self.assertEqual(len(event.sent), 1)

            # complete_generated_image_delivery aligns with ambiguous_ack > failed:
            # outcomes == {"failed", "ambiguous_ack"} must stay silent instead of appending a failure warning.
            ev_mix = PipelineEvent()
            ev_mix.unified_msg_origin = "qq-main:FriendMessage:20002"
            prepare_core_reply_event(
                ev_mix,
                {"event_id": "priv-fail-241", "event_ref": "priv-fail-241", "channel": "private", "context": ctx},
                authorize=AsyncMock(return_value=Outcome.success(True)),
            )
            st_mix = ev_mix.get_extra(CORE_REPLY_CONTEXT_EXTRA)
            st_mix["_generated_image_delivery"] = {
                "application": None,
                "context": ctx,
                "offers": {("companion_v2_image_generate", "c-1"): ("a1",), ("companion_v2_image_generate", "c-2"): ("a2",)},
                "cached": {("loc1",): "failed", ("loc2",): "ambiguous_ack"},
                "cache_calls": {},
                "cached_artifacts": {("loc1",): "a1", ("loc2",): "a2"},
                "returned_artifacts": set(),
                "published_artifacts": set(),
                "pushed_artifacts": set(),
                "fallback_sent_artifacts": set(),
                "fallback_sent_locators": set(),
            }
            resp_mix = NS(
                role="assistant",
                tools_call_name=(),
                completion_text="发给你啦",
                result_chain=MessageChain(chain=[Plain("发给你啦")]),
            )
            await complete_generated_image_delivery(
                ev_mix, resp_mix, runner=NS(streaming=False, was_aborted=lambda: False)
            )
            self.assertEqual(resp_mix.result_chain.get_plain_text(), "发给你啦")
            self.assertTrue(st_mix["_generated_image_delivery"]["reported"])

    async def test_voice_highway_retry_excludes_241_and_cross_platform_media_keys_and_unmanaged_stream(self):
        # retcode=1200 + result=241 must never be retried as a transient Highway timeout.
        err_1200_241 = _ActionFailed(
            {"status": "failed", "retcode": 1200, "wording": "NTQQ send failed: result=241 err="}
        )
        err_1200_241.info = err_1200_241.result
        self.assertFalse(is_transient_voice_highway_error(err_1200_241))

        # Linux file:/// URI matches bare /tmp path; Windows file:/// variants, '#', and >256B paths all normalize identically.
        linux_uri = _extract_media_keys(MessageChain(chain=[Image(file="file:///tmp/photo.png")]))
        linux_path = _extract_media_keys(MessageChain(chain=[Image(file="/tmp/photo.png")]))
        self.assertTrue(linux_uri & linux_path)
        win_base = _extract_media_keys(MessageChain(chain=[Image(file=r"C:\Users\Alice\pic.png")]))
        for variant in (
            "file:///C:/Users/Alice/pic.png",
            r"file:///C:\Users\Alice\pic.png",
            "file://C:/Users/Alice/pic.png",
            "file://localhost/C:/Users/Alice/pic.png",
            r"\\?\C:\Users\Alice\pic.png",
        ):
            with self.subTest(win_variant=variant):
                self.assertEqual(
                    _extract_media_keys(MessageChain(chain=[Image(file=variant)])),
                    win_base,
                )
        from astrbot_host.core_reply_media import normalize_media_locator
        self.assertEqual(normalize_media_locator("C:/"), normalize_media_locator("file:///C:/"))
        self.assertEqual(
            normalize_media_locator(r"\\?\Unc\FILESERVER\share\pic.png"),
            normalize_media_locator("file://fileserver/share/pic.png"),
        )
        self.assertEqual(
            normalize_media_locator(r"\\FILESERVER\share\pic.png"),
            normalize_media_locator("file://fileserver/share/pic.png"),
        )
        hash_plain = _extract_media_keys(MessageChain(chain=[Image(file=r"C:\Users\Alice\my pic#1.png")]))
        hash_uri = _extract_media_keys(MessageChain(chain=[Image(file="file:///C:/Users/Alice/my pic#1.png")]))
        self.assertEqual(hash_plain, hash_uri)
        long_plain = _extract_media_keys(MessageChain(chain=[Image(file="C:/" + ("a" * 245) + ".png")]))
        long_uri = _extract_media_keys(MessageChain(chain=[Image(file="file:///C:/" + ("a" * 245) + ".png")]))
        self.assertEqual(long_plain, long_uri)
        from astrbot_host.core_reply_image_delivery import observe_generated_image_send
        fake_delivery = {
            "cached": {(r"C:\Users\Alice\pic.png",): "pending"},
            "cached_artifacts": {(r"C:\Users\Alice\pic.png",): "art-win"},
            "returned_artifacts": set(),
        }
        self.assertTrue(
            observe_generated_image_send(
                fake_delivery,
                MessageChain(chain=[Image(file=r"file:///C:\Users\Alice\pic.png")]),
                "ambiguous_ack",
            )
        )
        self.assertEqual(fake_delivery["cached"][(r"C:\Users\Alice\pic.png",)], "ambiguous_ack")

        # Unmanaged send_streaming hitting result=241 keeps monotonic group tracking order and skips notify_sent.
        from datetime import datetime, timezone
        from companion_v2.conversation.group_admission import GroupReplyAdmission
        from companion_v2.foundation.refs import ScopeKind, ScopeRef, SubjectKind, SubjectRef
        from companion_v2.identity_policy.models import (
            AuthenticatedHostPrincipal,
            ResolvedIdentity,
            RoleBinding,
        )
        from companion_v2.storage.runtime import StorageRuntime

        with TemporaryDirectory() as tmp_stream:
            rt_s = StorageRuntime.open(data_root=Path(tmp_stream) / "v2", installation_id="inst-stream-241")
            try:
                s_scope = ScopeRef(
                    "inst-stream-241",
                    "qq-main",
                    ScopeKind.GROUP,
                    "10002",
                    bot_id="bot-1",
                    account_id="acct-1",
                    conversation_id="conv-1",
                    session_id="sess-1",
                )
                s_principal = AuthenticatedHostPrincipal("inst-stream-241", "host-1", "qq-main", "123456")
                s_actor = ResolvedIdentity(
                    principal=s_principal,
                    subject=SubjectRef("inst-stream-241", SubjectKind.HUMAN, "u-2"),
                    binding_id="bind-2",
                    binding_revision=1,
                    policy_revision=1,
                )
                s_role = RoleBinding(
                    scope=s_scope,
                    role=SubjectRef("inst-stream-241", SubjectKind.BOT, "role-2"),
                    revision=1,
                )
                s_ctx = TaskContext(s_actor, s_role, AudienceRef(s_scope, (s_actor.subject,)))
                s_adm = GroupReplyAdmission(NS(runtime=rt_s, recalls=NS(recalled=lambda *_a, **_kw: False)))
                s_now = datetime(2026, 12, 29, 10, 40, 0, tzinfo=timezone.utc)
                stage_log: list[str] = []
                orig_mark = s_adm.mark_core_reply

                def _recording_mark(*a, **kw):
                    stage_log.append(str(kw.get("stage", "")))
                    return orig_mark(*a, **kw)

                s_adm.mark_core_reply = _recording_mark
                event = PipelineEvent()
                event.unified_msg_origin = "qq-main:GroupMessage:10002"
                sent_cb_hits: list[str] = []

                async def _stream_241(gen, *_a, **_kw):
                    async for _chunk in gen:
                        pass
                    raise _ActionFailed({"status": "failed", "retcode": 100, "wording": "send group message rejected: result=241 err="})

                event.send_streaming = _stream_241
                s_prepared = {"event_id": "stream-241", "event_ref": "stream-241", "channel": "group", "context": s_ctx}
                prepare_core_reply_event(
                    event,
                    s_prepared,
                    authorize=AsyncMock(return_value=Outcome.success(True)),
                    on_sent=lambda _prep, text: sent_cb_hits.append(text),
                )
                prepare_core_reply_tracking(
                    event, s_prepared, admission=s_adm, now=lambda: s_now, reason="mention", mentioned=True
                )
                mark_core_reply_inflight(event)
                event.set_result(
                    MessageEventResult().message("流式消息").set_result_content_type(ResultContentType.STREAMING_RESULT)
                )
                activate_core_reply_delivery_guard(event)

                async def _gen():
                    yield MessageChain(chain=[Plain("流式消息")])

                res = await event.send_streaming(_gen())
                self.assertIsNone(res)
                state = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
                self.assertEqual(state["send_unknown"], 0)
                self.assertEqual(state["send_ambiguous_ack"], 1)
                self.assertEqual(sent_cb_hits, [])
                self.assertEqual(stage_log, ["inflight", "send_started", "send_ambiguous_ack", "completed"])
                tracked_summary = finish_core_reply_tracking(event)
                self.assertEqual(tracked_summary["send_state"], "ambiguous_ack")
                self.assertEqual(tracked_summary["ambiguous_sends"], 1)
                saved_s = s_adm.recorded_core_reply(s_ctx, "stream-241")
                self.assertEqual(saved_s["send_state"], "ambiguous_ack")
                self.assertEqual(saved_s["ambiguous_sends"], 1)
                self.assertTrue(s_adm._within_group_cooldown(s_ctx, "", s_now, cooldown_seconds=30))
                # Pure 241 turn: telemetry snapshots ambiguous_ack count & state, and main.py avoids core_reply_no_delivery.
                from astrbot_host.core_reply_telemetry import (
                    CORE_REPLY_TELEMETRY_EXTRA,
                    finish_core_reply_telemetry,
                    prepare_core_reply_telemetry,
                )
                prepare_core_reply_telemetry(event, ProviderRequest(), application=NS(runtime=rt_s), now=lambda: s_now)
                finish_core_reply_telemetry(event, delivery=state)
                tel_delivery = event.get_extra(CORE_REPLY_TELEMETRY_EXTRA)["record"]["delivery"]
                self.assertEqual(tel_delivery["state"], "ambiguous_ack")
                self.assertEqual(tel_delivery["ambiguous_ack"], 1)
                self.assertEqual(tel_delivery["unknown"], 0)

                from tests.test_main_no_reply import ENTRY
                plugin = ENTRY.PrivateCompanionV2StagingPlugin.__new__(ENTRY.PrivateCompanionV2StagingPlugin)
                plugin.staging = NS(context=None, session=NS(application=None, reply_steering=None))
                plugin._private_reply_followups = lambda: NS(finish=lambda _e: None)
                plugin._finish_private_turn_lifecycle = lambda _e: None
                plugin._release_ephemeral_turn_when_delivery_done = lambda _e: None
                plugin._skip_group_observation_for_prepared = lambda _p, _e: False
                no_reply_calls: list[tuple] = []
                plugin._record_no_reply = lambda *a, **kw: no_reply_calls.append((a, kw))
                state["delivery_guard_active"] = True
                await plugin.observe_companion_core_reply_sent(event)
                self.assertEqual(no_reply_calls, [])
            finally:
                rt_s.close()

        # Re-preparing a new turn clears _native_send_outcomes and _native_send_ambiguous_media.
        state["_native_send_outcomes"] = {"k": "unknown"}
        state["_native_send_ambiguous_media"] = {"/tmp/photo.png"}
        prepare_core_reply_event(
            event,
            {"event_id": "next-turn-id", "event_ref": "next-turn-id", "channel": "group", "context": object()},
            authorize=AsyncMock(return_value=Outcome.success(True)),
        )
        self.assertNotIn("_native_send_outcomes", state)
        self.assertNotIn("_native_send_ambiguous_media", state)

        # Progressive streamed voice chunks continue cleanly when chunk 1 hits result=241.
        from astrbot_host import core_reply as cr
        from companion_v2.conversation.voice_reply import VoiceIntentTier
        ev_v = PipelineEvent()
        ev_v.unified_msg_origin = "qq-main:GroupMessage:10001"
        sent_voice_calls = 0
        claim_committed_after_chunk1 = False

        async def _voice_send_241(_wire, *_a, **_kw):
            nonlocal sent_voice_calls, claim_committed_after_chunk1
            sent_voice_calls += 1
            if sent_voice_calls == 1:
                raise _ActionFailed({"status": "failed", "retcode": 100, "wording": "send group message rejected: result=241 err="})
            claim_committed_after_chunk1 = "_voice_reply_pending_claim" not in v_state
            return {"message_id": "mid-v2"}

        ev_v.send = _voice_send_241
        prepare_core_reply_event(
            ev_v,
            {"event_id": "v-241", "event_ref": "v-241", "channel": "group", "context": object()},
            authorize=AsyncMock(return_value=Outcome.success(True)),
        )
        v_state = ev_v.get_extra(CORE_REPLY_CONTEXT_EXTRA)
        claim_released: list[bool] = []
        v_state["_voice_reply_pending_claim"] = (
            NS(
                release=lambda _c, _part_id=None: claim_released.append(True),
            ),
            {"part_id": "part-1"},
        )
        rec1 = MessageChain(chain=[Record(file="voice1.amr")])
        rec2 = MessageChain(chain=[Record(file="voice2.amr")])
        fake_plan = NS(
            tier=VoiceIntentTier.AMBIENT,
            claim=None,
            delivery=None,
            note={},
            policy=NS(group_ambient_max_stale_seconds=0),
            chunk_count=2,
            speech="hi",
        )

        async def _fake_stream(_event, _prep, _plan, *, report=None):
            yield (0, 2, rec1, "ja")
            yield (1, 2, rec2, "ja")

        async def _fake_renderer(_event, _prep, _spans, **_kw):
            return [rec1, rec2]

        with (
            patch("astrbot_host.core_reply_media_delivery.native_reply_messages", side_effect=lambda _e, c: [c]),
            patch("astrbot_host.core_reply_media_delivery.native_wire_message", new=AsyncMock(side_effect=lambda _e, p: p)),
            patch.object(cr, "assert_core_reply_connection", return_value=None),
            patch("astrbot_host.core_reply_voice.prepare_deferred_whole_voice_stream", new=AsyncMock(return_value=fake_plan)),
            patch("astrbot_host.core_reply_voice.stream_deferred_whole_voice", side_effect=_fake_stream),
        ):
            await v_state["_dispatch_post_text_delivery"](
                voice_spec={"visible_text": "hi", "spans": ("hi",), "renderer": _fake_renderer, "singing": False},
                deliver_reaction=False,
            )
            await await_core_reply_post_delivery(ev_v)
        self.assertEqual(sent_voice_calls, 2)
        self.assertEqual(v_state["send_unknown"], 0)
        self.assertEqual(v_state["send_ambiguous_ack"], 1)
        self.assertEqual(v_state["send_returns"], 1)
        self.assertEqual(claim_released, [])
        self.assertTrue(claim_committed_after_chunk1)
        self.assertNotIn("_voice_reply_pending_claim", v_state)


class NAISingleReferenceFallbackPromptTests(unittest.IsolatedAsyncioTestCase):
    def test_rewrites_english_and_cjk_multi_reference_pointers_and_adds_single_frame_constraints(self):
        raw_prompt = (
            "spacious Vienna apartment living room, glossy black Steinway grand piano, "
            "A candid selfie photo of the character from the first reference image (图一) "
            "sitting on the piano bench in the Vienna apartment piano room from the second reference image (图二). "
            "Keep her exact outfit from the first reference image. Clean Japanese anime illustration style."
        )
        adapted, adapted_neg, changed = adapt_prompt_for_single_reference_fallback(
            raw_prompt,
            "lowres, bad hands, split screen",
            references_trimmed=True,
        )
        self.assertTrue(changed)
        for forbidden in ("first reference image", "second reference image", "图一", "图二"):
            self.assertNotIn(forbidden, adapted)
        self.assertIn("A candid selfie photo of the character sitting on the piano bench", adapted)
        self.assertIn("Vienna apartment piano room.", adapted)
        self.assertIn("Keep her exact outfit.", adapted)
        self.assertIn("Single continuous scene, full frame.", adapted)
        # Anti-split-panel tags merged cleanly without duplicating existing split screen.
        self.assertEqual(adapted_neg.lower().count("split screen"), 1)
        for tag in ("2koma", "4koma", "multiple panels", "diptych", "collage", "grid"):
            self.assertIn(tag, adapted_neg.lower())

    def test_rewrites_cjk_only_multi_reference_prompt_and_leaves_ordinary_prompts_untouched(self):
        cjk_prompt = "采用图一的人物坐在图二的琴房里，保持第一张参考图中的白衬衫与短裙"
        self.assertTrue(detect_multi_reference_prompt(cjk_prompt))
        adapted, neg, changed = adapt_prompt_for_single_reference_fallback(cjk_prompt, "")
        self.assertTrue(changed)
        self.assertNotIn("图一", adapted)
        self.assertNotIn("图二", adapted)
        self.assertNotIn("第一张参考图", adapted)
        self.assertIn("人物坐在琴房里", adapted)
        self.assertIn("single continuous scene, full frame", adapted)
        self.assertIn("split screen", neg)

        # Longest-first noun alternation: 第一张图片 must never leave a dangling "片".
        card_prompt = "第一张图片中的少女，参照第二张照片的姿势和光照"
        self.assertTrue(detect_multi_reference_prompt(card_prompt))
        card_out, _card_neg, card_changed = adapt_prompt_for_single_reference_fallback(card_prompt, "")
        self.assertTrue(card_changed)
        self.assertFalse(card_out.startswith("片"))
        self.assertIn("少女，姿势和光照", card_out)

        # Symmetric CJK preposition/verb detection & stripping for 图片/照片/图 and orphan cleanup.
        for sym_prompt, forbidden_tokens, required_tokens in (
            ("用图一的人物，用图二的背景", ("用图一", "用图二", "图一", "图二"), ("人物", "背景")),
            ("采用图片2的姿势和图片1的人物", ("采用图片2", "图片2", "图片1"), ("姿势", "人物")),
            ("来自照片2的背景，搭配照片1的女孩", ("来自照片2", "照片2", "照片1"), ("背景", "女孩")),
            ("把图1的人物放到图2的背景里", ("图1", "图2"), ("把人物放到背景里",)),
            ("保留图一中的人物，背景采用图二中的夜景", ("图一", "图二"), ("保留人物", "夜景")),
            ("把第一张图的人物放在第二张图的场景里，保持图二的光照", ("第一张图", "第二张图", "图二"), ("人物", "场景", "光照")),
            ("照片1的人物和照片2的场景", ("照片1", "照片2"), ("人物", "场景")),
            ("参考图1和图2合成一张合照", ("图1", "图2", "和合成"), ("合成一张合照",)),
            ("把图1、图2合并", ("图1", "图2", "把、"), ("合并",)),
            ("从图1提取角色，以图2为背景风格", ("从图1", "以图2", "从提取", "以背景"), ("提取角色", "背景风格")),
        ):
            with self.subTest(sym_prompt=sym_prompt):
                self.assertTrue(detect_multi_reference_prompt(sym_prompt))
                sym_out, sym_neg, sym_changed = adapt_prompt_for_single_reference_fallback(sym_prompt, "")
                self.assertTrue(sym_changed)
                for bad in forbidden_tokens:
                    self.assertNotIn(bad, sym_out)
                for good in required_tokens:
                    self.assertIn(good, sym_out)
                self.assertIn("single continuous scene, full frame", sym_out)
                self.assertIn("split screen", sym_neg)

        # Adversarial prompts must NEVER be falsely detected or damaged (even when references_trimmed=True).
        adversarial_cases = (
            ("日系二次元插画，构图三分法，银发少女站在窗边", "构图三分法"),
            ("电影级光影，构图十分精致，氛围感拉满", "构图十分精致"),
            ("保持人物与原构图一致，换上白色连衣裙", "原构图一致"),
            ("赛博朋克城市地图2077夜景霓虹", "地图2077"),
            ("地图3号区夜景街道", "地图3号区"),
            ("试图二次告白的害羞少女", "试图二次"),
            ("意图2次尝试逃离的侦探", "意图2次"),
            ("企图二次入侵的反派", "企图二次"),
            ("视图3种角度展示的建筑", "视图3种"),
            ("构图2分法的极简海报", "构图2分法"),
            ("生图2张备用素材", "生图2张"),
            ("照片1张随手拍", "照片1张"),
            ("一张图3个女孩站在樱花树下", "一张图3个女孩"),
            ("保持原图2D动漫风格，把背景换成海边", "原图2D"),
            ("把照片3D渲染风格化", "照片3D"),
            ("原图4K高清重绘，提升细节", "原图4K"),
            ("把这张图片2K超清放大", "图片2K"),
            ("保留底图2.5D质感，换一套JK制服", "底图2.5D"),
            ("参考原图3/4侧脸角度", "原图3/4"),
            ("图片3:4竖构图", "图片3:4"),
            ("照片2:3人像比例", "照片2:3"),
            ("Convert image 2.5d style", "image 2.5d"),
            ("图十一季动漫风格", "图十一季"),
            ("图十二集封面插画", "图十二集"),
            ("图二十世纪复古海报", "图二十世纪"),
            ("图二百像素风格", "图二百像素"),
            ("水墨图二幅挂轴", "水墨图二幅"),
            ("华丽的星图十二宫魔法阵背景", "星图十二宫"),
            ("保持原图五官不变，换一件白色连衣裙", "原图五官"),
            ("保持照片五官和发型，把背景换成海边", "照片五官"),
            ("保留底图五官精致细节，调整光线", "底图五官"),
            ("保留原图八字刘海，把发色改成浅棕", "原图八字刘海"),
            ("保留照片二人合照，背景换成海边日落", "照片二人合照"),
            ("原图三人合影，调亮肤色", "原图三人合影"),
            ("原图四肢自然舒展", "原图四肢"),
            ("原图十字架项链保留", "原图十字架"),
            ("原图三角形构图", "原图三角形"),
            ("原图六边形眼镜", "原图六边形"),
            ("照片七夕氛围", "照片七夕"),
            ("照片九尾狐耳朵", "照片九尾狐"),
            ("原图一模一样，只改背景", "原图一模一样"),
            ("日常搞笑表情包图一乐", "图一乐"),
            ("keep img 2-tone hair and soft lighting", "img 2-tone hair"),
            ("candid camera photo 50 mm lens, warm sunset", "photo 50 mm"),
            ("vintage anime picture 2025 calendar cover", "picture 2025"),
            ("1girl, silver hair, green eyes, smiling", "silver hair"),
            ("her first photo on stage during the evening recital", "first photo"),
            ("银发女孩坐在窗边", "银发女孩"),
        )
        for normal_prompt, preserved_token in adversarial_cases:
            with self.subTest(prompt=normal_prompt):
                self.assertFalse(detect_multi_reference_prompt(normal_prompt))
                out_p, out_n, did_change = adapt_prompt_for_single_reference_fallback(
                    normal_prompt, "lowres", references_trimmed=False
                )
                self.assertFalse(did_change)
                self.assertEqual(out_p, normal_prompt)
                self.assertEqual(out_n, "lowres")
                # Even during an actual trim downgrade, the intact token must never be corrupted.
                trimmed_p, _trimmed_n, _trimmed_changed = adapt_prompt_for_single_reference_fallback(
                    normal_prompt, "lowres", references_trimmed=True
                )
                self.assertIn(preserved_token, trimmed_p)

        # Explicit user comic/4koma request must neither be corrupted nor get 4koma/comic/manga negated.
        for comic_prompt, preserved_fragment in (
            ("4koma manga strip showing the second picture of a cat jumping", "second picture"),
            ("画一个四格漫画，图1起床图2吃饭", "图1起床图2吃饭"),
        ):
            with self.subTest(comic_prompt=comic_prompt):
                self.assertFalse(detect_multi_reference_prompt(comic_prompt))
                for trimmed_flag in (False, True):
                    comic_p, comic_n, comic_changed = adapt_prompt_for_single_reference_fallback(
                        comic_prompt, "lowres", references_trimmed=trimmed_flag
                    )
                    self.assertIn(preserved_fragment, comic_p)
                    self.assertNotIn("4koma", comic_n.lower())
                    self.assertNotIn("comic", comic_n.lower())
                    self.assertNotIn("manga", comic_n.lower())
                    self.assertFalse(comic_changed)

    async def test_nai_backend_fallback_trim_adapts_prompt_and_preserves_negative_mode_and_receipt(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            out_file = root / "nai_out.png"
            out_file.write_bytes(image_bytes("blue"))
            captured: list[dict] = []

            class FakeNaiApi:
                def status(self):
                    return {"call_mode": "novelai", "operations": ["generate", "edit", "mask_edit"]}

                def capability_status(self, _owner):
                    return {"available": True, "operations": ["generate", "edit", "mask_edit"]}

                async def generate_for_companion(self, _owner, req):
                    captured.append(dict(req))
                    return {"handled": True, "image_path": str(out_file)}

            fake_api = FakeNaiApi()
            fake_star = NS(activated=True, star_cls=NS(extension_api=fake_api))
            fake_ctx = NS(get_registered_star=lambda _name: fake_star)
            backend = NAIImageBackend(fake_ctx, root / "nai")
            id_ref = ReferenceImage("id-1", image_bytes("red"), "source", "1" * 64, role="identity")
            scene_ref = ReferenceImage("scene-1", image_bytes("green"), "source", "2" * 64, role="scene")
            inv = ImageInvocation(
                scope_key="test:scope",
                request_id="req-1",
                invocation_id="inv-1",
                origin_key="origin-1",
                operation="edit",
                prompt="A selfie of the character from the first reference image (图一) in the room from the second reference image (图二).",
                negative_prompt="",
                parameters={},
                reference_ids=("id-1", "scene-1"),
                envelope={"arguments": {"subject_mode": "character"}},
            )
            res = await backend.execute(inv, (id_ref, scene_ref), lambda: None)
            self.assertEqual(res.receipt["references_trimmed"], {"provided": 2, "kept": 1, "kept_role": "identity"})
            req = captured[-1]
            self.assertEqual(req["reference_roles"], ["identity"])
            self.assertEqual(req["negative_mode"], "merge")
            self.assertNotIn("first reference image", req["prompt_text"])
            self.assertNotIn("second reference image", req["prompt_text"])
            self.assertNotIn("图一", req["prompt_text"])
            self.assertNotIn("图二", req["prompt_text"])
            self.assertIn("Single continuous scene, full frame.", req["prompt_text"])
            self.assertIn("split screen", req["negative"])

            # mask_edit with 2 refs (edit_source + edit_mask) must remain untouched.
            mask_inv = ImageInvocation(
                scope_key="test:scope",
                request_id="req-2",
                invocation_id="inv-2",
                origin_key="origin-1",
                operation="mask_edit",
                prompt="replace image 1 sky using image 2 mask",
                negative_prompt="",
                parameters={},
                reference_ids=("src-1", "mask-1"),
                envelope={},
            )
            src_ref = ReferenceImage("src-1", image_bytes("red"), "source", "3" * 64, role="edit_source")
            mask_ref = ReferenceImage("mask-1", image_bytes("blue"), "source", "4" * 64, role="edit_mask")
            await backend.execute(mask_inv, (src_ref, mask_ref), lambda: None)
            self.assertEqual(captured[-1]["prompt_text"], "replace image 1 sky using image 2 mask")

            # Zero-reference generate must NEVER trigger single-reference fallback rewriting.
            gen_inv = ImageInvocation(
                scope_key="test:scope",
                request_id="req-3",
                invocation_id="inv-3",
                origin_key="origin-1",
                operation="generate",
                prompt="4koma manga strip, image 1 and image 2, 构图三分法",
                negative_prompt="",
                parameters={},
                reference_ids=(),
                envelope={},
            )
            await backend.execute(gen_inv, (), lambda: None)
            self.assertEqual(captured[-1]["prompt_text"], "4koma manga strip, image 1 and image 2, 构图三分法")
            self.assertEqual(captured[-1]["negative"], "")

            # Single-reference edit adapts explicit multi-ref pointers but leaves ordinary edits untouched.
            single_multi_inv = ImageInvocation(
                scope_key="test:scope",
                request_id="req-4",
                invocation_id="inv-4",
                origin_key="origin-1",
                operation="edit",
                prompt="Keep outfit from image 1 in the room from image 2.",
                negative_prompt="",
                parameters={},
                reference_ids=("id-1",),
                envelope={},
            )
            await backend.execute(single_multi_inv, (id_ref,), lambda: None)
            self.assertNotIn("image 2", captured[-1]["prompt_text"])
            self.assertIn("Single continuous scene, full frame.", captured[-1]["prompt_text"])

            single_plain_inv = ImageInvocation(
                scope_key="test:scope",
                request_id="req-5",
                invocation_id="inv-5",
                origin_key="origin-1",
                operation="edit",
                prompt="1girl, warm sunset, 构图三分法",
                negative_prompt="",
                parameters={},
                reference_ids=("id-1",),
                envelope={},
            )
            await backend.execute(single_plain_inv, (id_ref,), lambda: None)
            self.assertEqual(captured[-1]["prompt_text"], "1girl, warm sunset, 构图三分法")
            self.assertEqual(captured[-1]["negative"], "")


class ModelReviewBoundedRedrawTests(NativeImageFixture, HostFixture, unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        super().setUp()
        self.image_directory = self.root.parent / "image-native-v2"
        self.native_registry = self.create_image_port(self.image_directory, self.clock.now)
        self.native_registry._default_handlers = True
        self.providers = tuple(replace(provider, capabilities=("text", "tools", "image")) for provider in self.providers)
        self.sender = replace(self.sender, supports_images=True)
        package = self.native_registry.declarations()[0].descriptor.package
        capabilities = CapabilityRepository(self.runtime)
        require(capabilities.register_descriptor(package, registered_at=NOW))
        require(
            capabilities.acquire(
                extension_id=package.extension_id,
                package_id=package.package_id,
                package_version=package.package_version,
                expected_revision=0,
                observed_at=NOW,
            )
        )
        require(
            capabilities.set_role_enabled(
                extension_id=package.extension_id,
                role=self.window.role,
                bot_id=SCOPE.bot_id,
                enabled=True,
                expected_revision=0,
                observed_at=NOW,
            )
        )
        for capability in package.capabilities:
            require(
                capabilities.set_authorization(
                    extension_id=package.extension_id,
                    capability_id=capability,
                    subject=self.important.subject,
                    scope=SCOPE,
                    state=CapabilityAuthorizationState.ACTIVE,
                    expected_revision=0,
                    observed_at=NOW,
                )
            )

    async def asyncSetUp(self):
        self.app = (await self.start(self.host(tool_port=self.native_registry))).application
        self.addAsyncCleanup(close_core_reply_tools, self.app)
        self.context = TaskContext(
            self.important,
            require(self.identity.resolve_role(SCOPE, observed_at=NOW)),
            AudienceRef(SCOPE, (self.important.subject,)),
        )

    def _prepare_turn(self, event_id: str):
        event = FakeEvent()
        event.message_obj = NS(message=[])
        original = NativeConversationInput(
            event_id,
            self.context.actor.principal,
            ConversationRoute(SCOPE, user=self.context.actor.subject),
            self.context.audience,
            "拍张照看看",
            self.clock.now(),
            self.context.role_binding.role,
            "原人格",
        )
        prepared = {"context": self.context, "event_id": event_id, "native_input": original}

        async def authorize(value):
            return self.app.tasks.check_context_access(
                value["context"], action="conversation.reply", observed_at=self.clock.now()
            )

        prepare_core_reply_event(event, prepared, authorize=authorize)
        request = NS(func_tool=None, system_prompt="原人格")
        inject_core_reply_tools(event, request, application=self.app)
        return event, request

    async def _call_image(self, event, request, action: str, arguments: dict, call_id: str):
        call = ToolCall(
            id=call_id,
            function=ToolCall.FunctionBody(name=native_tool_name(action), arguments=json.dumps(arguments)),
        )
        wrapper = NS(context=NS(event=event), messages=[Message(role="assistant", tool_calls=[call])])
        tool = request.func_tool.get_tool(native_tool_name(action))
        self.assertIsNotNone(tool)
        return await tool.call(wrapper, **arguments)

    def _configure(self, changes: dict):
        owner = ImageOutputConfigurationOwner(self.runtime)
        fields = output_fields()
        target = ConfigTarget(
            SCOPE.installation_id,
            ConfigLayer.ROLE,
            self.context.role_binding.role,
            bot_id=SCOPE.bot_id,
        )
        owner.write(
            target,
            fields,
            changes=changes,
            reset=(),
            expected_revision=owner.read(target, fields).revision,
            observed_at=self.clock.now(),
        )

    def test_model_review_prompt_allows_single_defect_redraw_and_removes_blanket_ban(self):
        request = ProviderRequest(prompt="拍张照看看", system_prompt="")
        session = NS(
            state={},
            prepared={"native_input": NS(text="拍张照看看", images=())},
            application=NS(native_tool_port=None, messages=NS(reference_materials=None)),
            context=NS(),
        )
        offered = (
            NS(spec=NS(action="image.generate")),
            NS(spec=NS(action="image.edit")),
        )
        inject_core_image_prompt(
            session,
            request,
            offered,
            {**OUTPUT_DEFAULTS, "image_delivery_mode": "model_review"},
            precomputed_reference_material=None,
            deferred_guide=False,
        )
        self.assertNotIn("禁止重复调用生图工具再画一遍", request.system_prompt)
        self.assertIn("多格分镜", request.system_prompt)
        self.assertIn(f"单轮最多重画 {MODEL_REVIEW_MAX_REDRAWS_PER_TURN} 次", request.system_prompt)

        # Deferred compact index also matches the bounded redraw rule.
        compact_req = ProviderRequest(prompt="聊聊", system_prompt="")
        compact_session = NS(
            state={},
            prepared={"native_input": NS(text="聊聊", images=())},
            application=NS(native_tool_port=None, messages=NS(reference_materials=None)),
            context=NS(),
        )
        inject_core_image_prompt(
            compact_session,
            compact_req,
            offered,
            {**OUTPUT_DEFAULTS, "image_delivery_mode": "model_review"},
            precomputed_reference_material=None,
            deferred_guide=True,
        )
        self.assertIn(f"单轮最多重画 {MODEL_REVIEW_MAX_REDRAWS_PER_TURN} 次", compact_req.system_prompt)

        # When max_calls_per_turn=1, prompt must NOT contradict the hard 1-call cap.
        req_cap1 = ProviderRequest(prompt="拍张照看看", system_prompt="")
        sess_cap1 = NS(
            state={},
            prepared={"native_input": NS(text="拍张照看看", images=())},
            application=NS(native_tool_port=None, messages=NS(reference_materials=None)),
            context=NS(),
        )
        inject_core_image_prompt(
            sess_cap1,
            req_cap1,
            offered,
            {**OUTPUT_DEFAULTS, "image_delivery_mode": "model_review", "max_calls_per_turn": 1},
            precomputed_reference_material=None,
            deferred_guide=False,
        )
        self.assertIn("单轮生图上限为 1 次", req_cap1.system_prompt)
        self.assertNotIn("单轮最多重画 1 次", req_cap1.system_prompt)

        # When max_calls_per_turn=0, prompt reports 0-call limit instead of claiming 1 call.
        req_cap0 = ProviderRequest(prompt="拍张照看看", system_prompt="")
        sess_cap0 = NS(
            state={},
            prepared={"native_input": NS(text="拍张照看看", images=())},
            application=NS(native_tool_port=None, messages=NS(reference_materials=None)),
            context=NS(),
        )
        inject_core_image_prompt(
            sess_cap0,
            req_cap0,
            offered,
            {**OUTPUT_DEFAULTS, "image_delivery_mode": "model_review", "max_calls_per_turn": 0},
            precomputed_reference_material=None,
            deferred_guide=False,
        )
        self.assertIn("单轮生图上限为 0 次", req_cap0.system_prompt)
        self.assertNotIn("单轮生图上限为 1 次", req_cap0.system_prompt)

    async def test_model_review_allows_one_defect_redraw_and_blocks_second_unsubmitted_redraw(self):
        self._configure(
            {
                OUTPUT_GROUP + ".image_delivery_mode": "model_review",
                OUTPUT_GROUP + ".max_calls_per_turn": 3,
            }
        )
        event, request = self._prepare_turn("model-review-redraw-cap")

        # 1st generation (defective image, not delivered) succeeds.
        first = await self._call_image(event, request, "image.generate", {"prompt": "first attempt"}, "rev-1")
        self.assertIsInstance(first, CallToolResult)

        # 2nd generation (1st redraw after defect inspection) is allowed.
        second = await self._call_image(event, request, "image.generate", {"prompt": "fixed single frame"}, "rev-2")
        self.assertIsInstance(second, CallToolResult)
        self.assertEqual(len(self.image_backend.calls), 2)

        # 3rd generation (2nd unsubmitted redraw in the same turn) is hard-blocked to prevent loops.
        third_raw = await self._call_image(event, request, "image.generate", {"prompt": "loop attempt"}, "rev-3")
        third = json.loads(third_raw)
        self.assertEqual(third["state"], "failed")
        self.assertEqual(third["code"], "image_turn_limit_reached")
        self.assertEqual(len(self.image_backend.calls), 2)

        # Exact replay of earlier succeeded call still returns byte-for-byte identical receipt.
        replay = await self._call_image(event, request, "image.generate", {"prompt": "first attempt"}, "rev-1")
        self.assertEqual(replay.content, first.content)

        # Non-generated media (e.g., voice/sticker with has_generated_image=False) must NOT inflate credit.
        from astrbot_host.core_reply_idempotency import record_turn_delivery
        record_turn_delivery(
            event,
            tool="send_message_to_user",
            target_session="onebot:GroupMessage:10001",
            current_session="onebot:GroupMessage:10001",
            modality="media_only",
            has_text=False,
            has_mention=False,
            has_media=True,
            has_generated_image=False,
            finish_turn=False,
            confirmed=True,
        )
        still_blocked = json.loads(
            await self._call_image(event, request, "image.generate", {"prompt": "still blocked"}, "rev-3b")
        )
        self.assertEqual(still_blocked["code"], "image_turn_limit_reached")

        # Once an earlier generated image is actually delivered (has_generated_image=True),
        # another generation up to max_calls_per_turn is allowed.
        record_turn_delivery(
            event,
            tool="send_message_to_user",
            target_session="onebot:GroupMessage:10001",
            current_session="onebot:GroupMessage:10001",
            modality="media_only",
            has_text=False,
            has_mention=False,
            has_media=True,
            has_generated_image=True,
            finish_turn=False,
            confirmed=True,
        )
        third_after_send = await self._call_image(event, request, "image.generate", {"prompt": "another photo"}, "rev-4")
        self.assertIsInstance(third_after_send, CallToolResult)
        self.assertEqual(len(self.image_backend.calls), 3)

    async def test_model_review_redraw_cap_holds_under_minus_one_concurrency_and_qzone_publish(self):
        from astrbot_host.core_reply_tool_execution import PREFIX, executor_for
        from companion_v2.execution.models import encode

        self._configure(
            {
                OUTPUT_GROUP + ".image_delivery_mode": "model_review",
                OUTPUT_GROUP + ".max_calls_per_turn": -1,
            }
        )
        event, request = self._prepare_turn("model-review-minus1")
        # 1) Even with max_calls_per_turn=-1, 2 unsubmitted calls are allowed and 3rd is blocked.
        first = await self._call_image(event, request, "image.generate", {"prompt": "p1"}, "m1-1")
        self.assertIsInstance(first, CallToolResult)
        second = await self._call_image(event, request, "image.generate", {"prompt": "p2"}, "m1-2")
        self.assertIsInstance(second, CallToolResult)
        blocked = json.loads(await self._call_image(event, request, "image.generate", {"prompt": "p3"}, "m1-3"))
        self.assertEqual(blocked["code"], "image_turn_limit_reached")

        # 2) Publishing ONLY the 1st artifact to QZone credits exactly 1 artifact (not future offers).
        state = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
        first_art = json.loads(first.content[0].text)["artifact_ids"][0]
        fake_session = NS(state=state)
        observe_generated_image_publication(fake_session, {"image_ids": [first_art]})
        third_ok = await self._call_image(event, request, "image.generate", {"prompt": "p3-after-pub"}, "m1-4")
        self.assertIsInstance(third_ok, CallToolResult)
        # Without publishing any more artifacts, a 4th call (2 unsubmitted again) is blocked.
        fourth_blocked = json.loads(
            await self._call_image(event, request, "image.generate", {"prompt": "p4-blocked"}, "m1-5")
        )
        self.assertEqual(fourth_blocked["code"], "image_turn_limit_reached")

        # 3) Concurrent queued/unknown calls in runtime_metadata also count toward unsubmitted limit.
        event_conc, request_conc = self._prepare_turn("model-review-concurrent")
        tool = request_conc.func_tool.get_tool(native_tool_name("image.generate"))
        sess_conc = tool._session
        with self.runtime.transaction() as conn:
            for idx in range(2):
                key = f"{PREFIX}conc-queued-{idx}"
                val = encode(
                    {
                        "invocation_id": f"conc-{idx}",
                        "origin_key": sess_conc.context.key,
                        "turn_id": sess_conc.turn_id,
                        "action": "image.generate",
                        "state": "queued" if idx == 0 else "unknown",
                    }
                )
                conn.execute("INSERT OR REPLACE INTO runtime_metadata (key, value) VALUES (?, ?)", (key, val))
        with self.assertRaises(TaskError) as caught:
            executor_for(self.app)._enforce_turn_image_limit(sess_conc, -1, delivery_mode="model_review")
        self.assertEqual(caught.exception.code, "image_turn_limit_reached")

    async def test_auto_send_result_241_uses_ambiguous_ack_status_and_preserves_inspect_image(self):
        self._configure(
            {
                OUTPUT_GROUP + ".image_delivery_mode": "auto_send",
                OUTPUT_GROUP + ".inspect_generated_image": True,
            }
        )
        event, request = self._prepare_turn("auto-send-241-inspect")
        state = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)

        async def _send_241(_outbound):
            raise _ActionFailed(
                {"status": "failed", "retcode": 100, "wording": "send group message rejected: result=241 err="}
            )

        state["_original_send"] = _send_241
        res = await self._call_image(event, request, "image.generate", {"prompt": "selfie"}, "as-241-1")
        self.assertIsInstance(res, CallToolResult)
        payload = json.loads(res.content[0].text)
        self.assertEqual(payload["delivery_status"], "ambiguous_ack")
        self.assertIsNone(payload["delivered"])
        self.assertTrue(payload["non_fatal_ambiguous_ack"])
        self.assertTrue(any(isinstance(part, ImageContent) for part in res.content[1:]))
        self.assertEqual(state["send_unknown"], 0)
        self.assertEqual(state["send_ambiguous_ack"], 1)
        self.assertEqual(state["_reply_receipts"].counts["ambiguous_ack"], 1)

        # When auto_send includes caption_text and hits 241, instruct not to duplicate caption.
        event_cap, request_cap = self._prepare_turn("auto-send-241-with-caption")
        state_cap = event_cap.get_extra(CORE_REPLY_CONTEXT_EXTRA)
        state_cap["_original_send"] = _send_241
        res_cap = await self._call_image(
            event_cap,
            request_cap,
            "image.generate",
            {"prompt": "selfie", "caption": "刚拍好的照片"},
            "as-241-cap",
        )
        self.assertIsInstance(res_cap, CallToolResult)
        payload_cap = json.loads(res_cap.content[0].text)
        self.assertEqual(payload_cap["delivery_status"], "ambiguous_ack")
        self.assertIn("重复发送相同配文", payload_cap["status_summary"])
        self.assertIn("<pc_turn_done/>", payload_cap["status_summary"])
        self.assertIn(
            "刚拍好的照片",
            event_cap.get_extra("_send_message_to_user_current_session_plain_texts") or (),
        )
        from astrbot_host.core_reply_idempotency import should_drop_native_tool_response
        self.assertTrue(
            should_drop_native_tool_response(event_cap, MessageChain(chain=[Plain("刚拍好的照片")]))
        )

    async def test_group_model_review_real_send_and_qzone_credit_submitted_images_without_private_fallback(self):
        from astrbot_host.core_reply_tool_execution import executor_for
        from companion_v2.conversation.group_context import group_audience
        from companion_v2.foundation.refs import ScopeKind, ScopeRef

        group_scope = ScopeRef(
            SCOPE.installation_id,
            SCOPE.platform,
            ScopeKind.GROUP,
            "grp-review-99",
            bot_id=SCOPE.bot_id,
            account_id=SCOPE.account_id,
            conversation_id="conv-grp-99",
            session_id="sess-grp-99",
        )
        from companion_v2.identity_policy.personas import PersonaDirectory

        group_route = ConversationRoute(group_scope, group_id="grp-review-99")
        PersonaDirectory(self.runtime).register_route(group_route, observed_at=NOW)
        existing_role = self.identity.resolve_role(group_scope, observed_at=NOW)
        self.identity.bind_role(
            scope=group_scope,
            role=self.context.role_binding.role,
            expected_revision=existing_role.value.revision if existing_role.value else 0,
            observed_at=NOW,
        )
        role_binding = require(self.identity.resolve_role(group_scope, observed_at=NOW))
        for action_grant in ("conversation.reply", "text", "image.generate", "image.edit"):
            self.grant(self.important, group_scope, action_grant)
        group_ctx = TaskContext(
            self.important,
            role_binding,
            group_audience(group_scope, self.important.subject),
        )
        # Grant image capabilities on group_scope and configure model_review with unlimited calls.
        package = self.native_registry.declarations()[0].descriptor.package
        capabilities = CapabilityRepository(self.runtime)
        for cap in package.capabilities:
            require(
                capabilities.set_authorization(
                    extension_id=package.extension_id,
                    capability_id=cap,
                    subject=self.important.subject,
                    scope=group_scope,
                    state=CapabilityAuthorizationState.ACTIVE,
                    expected_revision=0,
                    observed_at=NOW,
                )
            )
        self._configure(
            {
                OUTPUT_GROUP + ".image_delivery_mode": "model_review",
                OUTPUT_GROUP + ".max_calls_per_turn": -1,
            }
        )

        event = PipelineEvent()
        event.unified_msg_origin = "onebot:GroupMessage:grp-review-99"
        event.message_obj = NS(message=[])
        original = NativeConversationInput(
            "grp-model-review-e2e",
            group_ctx.actor.principal,
            ConversationRoute(group_scope, group_id="grp-review-99"),
            group_ctx.audience,
            "画三张不同风景给我看",
            self.clock.now(),
            group_ctx.role_binding.role,
            "原人格",
        )
        prepared = {
            "context": group_ctx,
            "event_id": "grp-model-review-e2e",
            "event_ref": "grp-model-review-e2e",
            "channel": "group",
            "native_input": original,
        }
        prepare_core_reply_event(event, prepared, authorize=AsyncMock(return_value=Outcome.success(True)))
        send_original = SendMessageToUserTool()
        request = NS(func_tool=ToolSet(tools=[send_original]), system_prompt="原人格")
        inject_core_reply_tools(event, request, application=self.app)
        assert inject_core_reply_send_tool(event, request)

        platform = NS(
            meta=lambda: NS(id="onebot", name="aiocqhttp"),
            send_by_session=AsyncMock(return_value={"message_id": "mid-g1"}),
        )
        host = Context.__new__(Context)
        host.platform_manager = NS(platform_insts=[platform])
        host.astrbot_config_mgr = NS(get_conf=lambda _: {})
        send_tool = request.func_tool.get_tool(send_original.name)
        send_wrapper = ContextWrapper(context=AstrAgentContext(context=host, event=event))

        with TemporaryDirectory() as tmp_dir:
            # 1) Generate 1st image -> cache -> send via REAL CurrentReplySendTool.call (no synthetic ledger!).
            gen1 = await self._call_image(event, request, "image.generate", {"prompt": "group scene 1"}, "g-rev-1")
            self.assertIsInstance(gen1, CallToolResult)
            state = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
            # Private fallback dict must remain absent in group chat.
            self.assertNotIn("_generated_image_delivery", state)
            img1 = Path(tmp_dir) / "g1.png"
            img1.write_bytes(image_bytes("red"))
            observe_generated_image_cache(
                event,
                NS(tool_name=native_tool_name("image.generate"), tool_call_id="g-rev-1", file_path=str(img1)),
            )
            with patch(
                "astrbot.core.astr_agent_runtime.tools.message_tools._can_send_local_file",
                return_value=True,
            ):
                send1_res = await send_tool.call(
                    send_wrapper,
                    end_turn=False,
                    messages=[{"type": "image", "path": str(img1)}],
                )
                self.assertFalse(str(send1_res).lower().startswith("error:"), send1_res)
                img_tool = request.func_tool.get_tool(native_tool_name("image.generate"))
                self.assertEqual(executor_for(self.app)._submitted_review_image_count(img_tool._session), 1)

                # Re-sending the exact same image via forward-slash path must NOT inflate count to 2.
                send1_dup_res = await send_tool.call(
                    send_wrapper,
                    end_turn=False,
                    messages=[{"type": "image", "path": str(img1).replace("\\", "/")}],
                )
                self.assertFalse(str(send1_dup_res).lower().startswith("error:"), send1_dup_res)
                self.assertEqual(executor_for(self.app)._submitted_review_image_count(img_tool._session), 1)

            # 2) Generate 2nd image -> publish via QZone -> submitted count advances to 2.
            gen2 = await self._call_image(event, request, "image.generate", {"prompt": "group scene 2"}, "g-rev-2")
            self.assertIsInstance(gen2, CallToolResult)
            art2 = json.loads(gen2.content[0].text)["artifact_ids"][0]
            observe_generated_image_publication(img_tool._session, {"image_ids": [art2]})
            self.assertEqual(executor_for(self.app)._submitted_review_image_count(img_tool._session), 2)

            # 3) Generate 3rd image upgraded from image.generate -> image.edit (base_identity):
            # cache event still uses requested tool_name="companion_v2_image_generate" and MUST match!
            img3 = Path(tmp_dir) / "g3.png"
            img3.write_bytes(image_bytes("blue"))
            with patch(
                "astrbot_host.core_reply_image_prompt.resolve_identity_reference_call",
                return_value=("image.edit", {"prompt": "group scene 3"}),
            ):
                gen3 = await self._call_image(event, request, "image.generate", {"prompt": "group scene 3"}, "g-rev-3")
            self.assertIsInstance(gen3, CallToolResult)
            observe_generated_image_cache(
                event,
                NS(tool_name=native_tool_name("image.generate"), tool_call_id="g-rev-3", file_path=str(img3)),
            )
            with patch(
                "astrbot.core.astr_agent_runtime.tools.message_tools._can_send_local_file",
                return_value=True,
            ):
                send3_res = await send_tool.call(
                    send_wrapper,
                    end_turn=False,
                    messages=[{"type": "image", "path": str(img3)}],
                )
            self.assertFalse(str(send3_res).lower().startswith("error:"), send3_res)
            self.assertEqual(executor_for(self.app)._submitted_review_image_count(img_tool._session), 3)

            # 4) Group complete_generated_image_delivery must never trigger private fallback or inject notices.
            resp = NS(
                role="assistant",
                tools_call_name=(),
                completion_text="发完啦",
                result_chain=MessageChain(chain=[Plain("发完啦")]),
            )
            await complete_generated_image_delivery(event, resp, runner=NS(streaming=False, was_aborted=lambda: False))
            self.assertEqual(resp.result_chain.get_plain_text(), "发完啦")
            self.assertEqual(platform.send_by_session.await_count, 3)

    async def test_observe_generated_image_cache_ignores_non_image_payload_and_qzone_failure_gives_no_credit(self):
        from astrbot_host.core_reply_tool_execution import executor_for

        self._configure(
            {
                OUTPUT_GROUP + ".image_delivery_mode": "model_review",
                OUTPUT_GROUP + ".max_calls_per_turn": -1,
            }
        )
        event, request = self._prepare_turn("cache-non-image-and-qzone-fail")
        # Calling observe_generated_image_cache on an arbitrary object without file_path must never raise.
        observe_generated_image_cache(event, NS(tool_name="other_tool", tool_call_id="c0"))

        # Multi-artifact offer from a single call grants at most 1 call credit even if both artifacts are delivered.
        gen_res = await self._call_image(event, request, "image.generate", {"prompt": "batch"}, "batch-1")
        self.assertIsInstance(gen_res, CallToolResult)
        state = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
        img_tool = request.func_tool.get_tool(native_tool_name("image.generate"))
        delivery = state.get("_generated_image_delivery")
        self.assertIsInstance(delivery, dict)
        delivery["offers"][("companion_v2_image_generate", "batch-multi")] = ("art_m1", "art_m2")
        delivery["returned_artifacts"].update(("art_m1", "art_m2"))
        self.assertEqual(executor_for(self.app)._submitted_review_image_count(img_tool._session), 1)

        # Even with offers registered, a non-image cached object lacking file_path returns cleanly.
        observe_generated_image_cache(
            event,
            NS(tool_name="companion_v2_image_generate", tool_call_id="batch-multi"),
        )

        # Failed qzone.post.publish must NOT record published_artifacts credit; succeeded DOES.
        event_qz, request_qz = self._prepare_turn("qzone-failed-no-credit")
        gen_qz = await self._call_image(event_qz, request_qz, "image.generate", {"prompt": "qzone"}, "qz-1")
        self.assertIsInstance(gen_qz, CallToolResult)
        art_qz = json.loads(gen_qz.content[0].text)["artifact_ids"][0]
        state_qz = event_qz.get_extra(CORE_REPLY_CONTEXT_EXTRA)
        img_tool_qz = request_qz.func_tool.get_tool(native_tool_name("image.generate"))
        sess_qz = img_tool_qz._session
        fake_qzone_offer = NS(
            spec=NS(
                action="qzone.post.publish",
                parameters_json=json.dumps(
                    {
                        "type": "object",
                        "properties": {
                            "content": {"type": "string"},
                            "image_ids": {"type": "array", "items": {"type": "string"}},
                        },
                    }
                ),
            ),
            owner="external",
        )
        orig_catalog = sess_qz.catalog
        qzone_call = ToolCall(
            id="qz-pub-fail",
            function=ToolCall.FunctionBody(
                name=native_tool_name("qzone.post.publish"),
                arguments=json.dumps({"content": "hi", "image_ids": [art_qz]}),
            ),
        )
        qzone_wrapper = NS(context=NS(event=event_qz), messages=[Message(role="assistant", tool_calls=[qzone_call])])
        with (
            patch.object(sess_qz, "catalog", side_effect=lambda *a, **kw: (*orig_catalog(*a, **kw), fake_qzone_offer)),
            patch.object(
                executor_for(self.app),
                "execute",
                new=AsyncMock(return_value={"state": "failed", "code": "qzone_denied"}),
            ),
        ):
            await sess_qz.call("qzone.post.publish", qzone_wrapper, {"content": "hi", "image_ids": [art_qz]})
        self.assertEqual(executor_for(self.app)._submitted_review_image_count(sess_qz), 0)
        self.assertNotIn(art_qz, state_qz["_generated_image_delivery"]["published_artifacts"])
        with (
            patch.object(sess_qz, "catalog", side_effect=lambda *a, **kw: (*orig_catalog(*a, **kw), fake_qzone_offer)),
            patch.object(
                executor_for(self.app),
                "execute",
                new=AsyncMock(return_value={"state": "succeeded", "code": "ok"}),
            ),
        ):
            await sess_qz.call("qzone.post.publish", qzone_wrapper, {"content": "hi", "image_ids": [art_qz]})
        self.assertEqual(executor_for(self.app)._submitted_review_image_count(sess_qz), 1)
        self.assertIn(art_qz, state_qz["_generated_image_delivery"]["published_artifacts"])


class WireProjectionSubmittedEvictionNoImportErrorTests(unittest.TestCase):
    def test_submitted_generated_image_eviction_succeeds_without_import_error_warnings(self):
        event = NS(unified_msg_origin="onebot_qq:GroupMessage:10001", _extra={})
        event.get_extra = lambda k, d=None: event._extra.get(k, d)
        event.set_extra = lambda k, v: event._extra.__setitem__(k, v)
        mark_managed_turn(event, channel="group", event_ref="ev-evict-clean")

        gen_path = r"C:\synthetic_data\gen\submitted_photo.png"
        review_msg = Message(
            role="user",
            content=[
                ImageURLPart(
                    image_url=ImageURLPart.ImageURL(
                        url=_TINY_PNG_DATA_URL,
                        id=gen_path,
                        tool_result_index=0,
                    )
                ),
            ],
        )
        review_msg._turn_continuation = True

        messages = [
            Message(role="user", content="拍张照"),
            Message(
                role="assistant",
                content="",
                tool_calls=[
                    ToolCall(
                        id="call_gen",
                        function=ToolCall.FunctionBody(name="companion_v2_image_edit", arguments="{}"),
                    )
                ],
            ),
            Message(role="tool", tool_call_id="call_gen", content='{"ok": true}'),
            review_msg,
            Message(
                role="assistant",
                content="",
                tool_calls=[
                    ToolCall(
                        id="call_send",
                        function=ToolCall.FunctionBody(
                            name="send_message_to_user",
                            arguments=json.dumps({"messages": [{"type": "image", "path": gen_path}]}),
                        ),
                    )
                ],
            ),
            Message(
                role="tool",
                tool_call_id="call_send",
                content=json.dumps({"delivery_status": "unknown", "platform_code": "result=241", "retry_allowed": False}),
            ),
        ]

        with self.assertNoLogs("astrbot_host.core_reply_wire_projection", level="WARNING"):
            projected, stats = project_wire_messages(messages, event=event)
        self.assertEqual(stats.submitted_images_evicted, 1)
        self.assertEqual(len(projected[3].content), 1)
        self.assertEqual(projected[3].content[0].type, "text")
        self.assertIn("已通过 send_message_to_user 提交图片", projected[3].content[0].text)


class NegativeMergeDedupeAndRouting4xxDetailLogTests(unittest.IsolatedAsyncioTestCase):
    def test_negative_mode_merge_dedupes_identical_and_overlapping_tags_in_all_formats(self):
        thirty_six_tags = ", ".join(f"neg_tag_{i}" for i in range(36))
        for fmt in ("natural", "traditional", "nai"):
            with self.subTest(prompt_format=fmt):
                values = {
                    **OUTPUT_DEFAULTS,
                    "prompt_format": fmt,
                    "negative_mode": "merge",
                    "edit_negative_prompt": thirty_six_tags,
                    "negative_prompt": thirty_six_tags.upper().replace(", ", " ,  "),
                }
                built = apply_prompts(
                    {"prompt": "piano room", "negative_prompt": "NEG_TAG_0, neg_tag_35, clock, Clock"},
                    "image.edit",
                    values,
                )
                merged = built["negative_prompt"]
                tokens = [t.strip() for t in re.split(r"[,，\n]+", merged) if t.strip()]
                expected = [f"neg_tag_{i}" for i in range(36)] + ["clock"]
                self.assertEqual(tokens, expected)

    def test_negative_mode_merge_preserves_distinct_natural_lines_while_deduping_duplicates(self):
        values = {
            **OUTPUT_DEFAULTS,
            "prompt_format": "natural",
            "negative_mode": "merge",
            "edit_negative_prompt": "Avoid bright ceiling light.\nNo text overlays.",
            "negative_prompt": "avoid   bright ceiling light.\nNo distorted hands.",
        }
        built = apply_prompts({"prompt": "night room"}, "image.edit", values)
        self.assertEqual(
            built["negative_prompt"],
            "Avoid bright ceiling light.\nNo text overlays.\nNo distorted hands.",
        )

        # Chinese-comma natural line preserves Chinese comma separator after deduplication.
        zh_values = {
            **OUTPUT_DEFAULTS,
            "prompt_format": "natural",
            "negative_mode": "merge",
            "edit_negative_prompt": "不要文字，不要水印，不要文字",
            "negative_prompt": "不要水印，不要多手",
        }
        zh_built = apply_prompts({"prompt": "夜景"}, "image.edit", zh_values)
        self.assertEqual(zh_built["negative_prompt"], "不要文字，不要水印\n不要多手")

    async def test_output_routing_logs_redacted_truncated_400_detail_on_failover(self):
        fake_sk_endpoint = "sk-" + "topsecret-endpoint-key-12345"
        fake_sk_backup = "sk-" + "backup-key-99999"
        fake_sk_leaked = "sk-" + "leaked999999999999"
        fake_aiza_1 = "AIza" + "SyD1234567890abcdefghijklmnop"
        fake_aiza_2 = "AIza" + "SyREAL_SECRET_KEY_1234567890123"
        fake_gh_pat = "github_" + "pat_11ABCDEFG1234567890_secret"
        fake_aws_ak = "AKIA" + "IOSFODNN7EXAMPLE"
        fake_jwt_hdr = "eyJ" + "hbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9"
        fake_jwt_short = "eyJ" + "hbGciOiJIUzI1NiJ9.secret"
        fake_jwt_full = fake_jwt_hdr + ".eyJzdWIiOiIxMjM0NTY3ODkwIn0.dozjgNryP4J3jVmNHl0w5N_XgL0n3I9PlFUP0THsR8U"
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            settings = {
                "enabled": True,
                "backend": "auto",
                "operation_routes": {"edit": ["online:ep-bad", "online:ep-ok"]},
                "endpoints": [
                    {
                        "id": "ep-bad",
                        "enabled": True,
                        "base_url": "https://relay-a.example/v1",
                        "api_key": fake_sk_endpoint,
                        "platform": "openai",
                        "model": "gpt-image-2.6-flare",
                    },
                    {
                        "id": "ep-ok",
                        "enabled": True,
                        "base_url": "https://relay-b.example/v1",
                        "api_key": fake_sk_backup,
                        "platform": "openai",
                        "model": "backup-image",
                    },
                ],
            }
            router = output_routing.OutputRoutingBackend(settings, root / "routes")
            inv = ImageInvocation(
                scope_key="test:scope",
                request_id="req-400",
                invocation_id="inv-400",
                origin_key="origin-400",
                operation="edit",
                prompt="secret user prompt phrase",
                negative_prompt="",
                parameters={},
                reference_ids=("ref-1",),
                envelope={
                    "arguments": {"prompt": "secret user prompt phrase"},
                    "nai_prompt": {"positive": "secret nai positive tag", "negative": "secret nai negative tag"},
                },
            )
            ref = ReferenceImage("ref-1", image_bytes("red"), "source", "a" * 64, role="identity")

            async def _fake_execute(self_backend, _inv, _refs, dispatch):
                if self_backend.config["id"] == "ep-bad":
                    raise output_routing.Rejected(
                        "native_endpoint_rejected",
                        endpoint_id="ep-bad",
                        status=400,
                        reason="bad_request",
                        detail=(
                            f'code=invalid_request message=Unsupported image count for Bearer {fake_jwt_short} '
                            f'key {fake_sk_endpoint} and {fake_sk_leaked} '
                            'token="quoted_secret_tok_999" api_key: \'single_quoted_key_123\' '
                            '{"api_key": "json_secret_key_888"} '
                            f'https://generativelanguage.googleapis.com/v1/models?key={fake_aiza_1} '
                            f'jwt {fake_jwt_full} '
                            'https://user:superpass@relay-a.example/v1 '
                            'secret user prompt phrase secret nai positive tag ' + ("x" * 260)
                        ),
                        switchable=True,
                        kind=output_routing.REJECTED_ENDPOINT,
                        scope=output_routing.SCOPE_ENDPOINT,
                    )
                await dispatch()
                return BackendResult(images=(image_bytes("blue"),), receipt={"backend": "online", "endpoint_id": "ep-ok"})

            with (
                patch.object(output_routing.OnlineImageBackend, "execute", _fake_execute),
                self.assertLogs("astrbot_host.native_extensions.image_native.output_routing", level=logging.WARNING) as logs,
            ):
                res = await router.execute(inv, (ref,), lambda: None)

            self.assertEqual(res.receipt["endpoint_id"], "ep-ok")
            rejected_lines = [line for line in logs.output if "endpoint rejected" in line]
            self.assertEqual(len(rejected_lines), 1)
            line = rejected_lines[0]
            self.assertIn("endpoint_id=ep-bad", line)
            self.assertIn("status=400", line)
            self.assertIn("reason=bad_request", line)
            self.assertIn("Unsupported image count", line)
            # Zero secret/token/JWT/Google-key/prompt leakage.
            for secret in (
                fake_sk_endpoint,
                fake_sk_leaked,
                fake_jwt_short,
                "quoted_secret_tok_999",
                "single_quoted_key_123",
                "json_secret_key_888",
                fake_aiza_1,
                "dozjgNryP4J3jVmNHl0w5N_XgL0n3I9PlFUP0THsR8U",
                "superpass",
                "secret user prompt phrase",
                "secret nai positive tag",
            ):
                self.assertNotIn(secret, line)
            # Also verify _sanitize_log_detail directly on each secret format without truncation hiding later tokens.
            for raw_secret_line, forbidden in (
                ('failed with token="super_secret_token_999"', "super_secret_token_999"),
                ("bad api_key: 'my-secret-value-123'", "my-secret-value-123"),
                ('{"api_key": "super_secret_key_999"}', "super_secret_key_999"),
                (f"https://generativelanguage.googleapis.com/v1/models?key={fake_aiza_1}", fake_aiza_1),
                (f"Invalid jwt {fake_jwt_full}", fake_jwt_hdr),
                ("echoed secret nai negative tag here", "secret nai negative tag"),
            ):
                redacted = output_routing._sanitize_log_detail(
                    raw_secret_line,
                    output_routing._secrets(settings["endpoints"][0], inv),
                )
                self.assertNotIn(forbidden, redacted)

            # Real _error_detail() redacts BEFORE 160-char truncation and covers underscore/password/cookie keys.
            pad = "A" * 145
            for raw_json_msg, leaked_fragment in (
                (f'{pad} api_key="SUPER_SECRET_TRUNC_999"', "SUPER_S"),
                (f"{pad} {fake_jwt_hdr}.eyJzdWIiOiIxMjM0NTY3ODkwIn0.sig1234567890", "eyJ" + "hbGci"),
                (f"{pad} {fake_aiza_2}", "AIza" + "Sy"),
                ("client_secret=my_client_secret_value_12345", "my_client_secret_value"),
                ("refresh_token=rt_secret_987654321", "rt_secret_987654321"),
                ("id_token=idtok_secret_123456", "idtok_secret_123456"),
                ("private_key=priv_abc123456", "priv_abc123456"),
                ("Cookie: session_id=supersecretcookie123", "supersecretcookie123"),
                ('password="MyP@ssw0rd!"', "MyP@ssw0rd!"),
                ("Authorization: Basic dXNlcjpzZWNyZXRwYXNz", "dXNlcjpzZWNyZXRwYXNz"),
                ("Authorization: Token my_super_secret_token_12345", "my_super_secret_token_12345"),
                ("Authorization: ApiKey abcdef1234567890", "abcdef1234567890"),
                ("Authorization: Api-Key supersecret456", "supersecret456"),
                ("Authorization: OAuth my_oauth_secret_789", "my_oauth_secret_789"),
                ("Authorization: CustomScheme custom_secret_888", "custom_secret_888"),
                (
                    f"Authorization: AWS4-HMAC-SHA256 Credential={fake_aws_ak}/20261229/us-east-1/s3/aws4_request, SignedHeaders=host;x-amz-date, Signature=9f8e7d6c5b4a3210deadbeef",
                    "9f8e7d6c5b4a3210deadbeef",
                ),
                (
                    'Authorization: Digest username="bob", nonce="n123", response="secr3t_digest_val"',
                    "secr3t_digest_val",
                ),
                ("Proxy-Authorization: Basic cHJveHk6cGFzcw==", "cHJveHk6cGFzcw=="),
                ("secret_key=my_super_secret_key_999", "my_super_secret_key_999"),
                ("access_key=my_super_access_key_999", "my_super_access_key_999"),
                ("x-auth-key: my_super_auth_key_999", "my_super_auth_key_999"),
                (fake_gh_pat, "github_" + "pat_11ABCDEFG"),
                (r'upstream error: {\"api_key\":\"REAL_SECRET_999\"}', "REAL_SECRET_999"),
                (json.dumps(json.dumps({"api_key": 'secret"LEAKED_TAIL'})), "LEAKED_TAIL"),
                (json.dumps(json.dumps({"authorization": 'Bearer tok"LEAKED_TAIL'})), "LEAKED_TAIL"),
                (json.dumps(json.dumps({"message": 'err Bearer tok"LEAKED_TAIL'})), "LEAKED_TAIL"),
                (r'{"headers": {"Authorization": "Digest username=\"bob\", nonce=\"n123\", response=\"secr3t\""}}', "secr3t"),
                (r'{"api_key": "abc\"def_secret_value"}', "def_secret_value"),
                (r'{"Cookie": "a=\"1\"; session=SECRET_COOKIE_VAL"}', "SECRET_COOKIE_VAL"),
            ):
                with self.subTest(raw_error_detail=raw_json_msg[:60]):
                    raw_body = json.dumps({"error": {"message": raw_json_msg}}).encode("utf-8")
                    bounded = output_routing._error_detail(raw_body, ())
                    self.assertLessEqual(len(bounded), output_routing.MAX_ERROR_DETAIL_CHARS)
                    self.assertNotIn(leaked_fragment, bounded)
                    direct = output_routing._redact(raw_json_msg, ())
                    self.assertNotIn(leaked_fragment, direct)
            # Natural-language error codes and diagnostic prose must NOT break failure_scope.
            for status_code, status_msg, expected_keyword in (
                (400, "token: insufficient_quota", "insufficient_quota"),
                (403, "token: insufficient_quota.", "insufficient_quota"),
                (400, "auth: authentication failed", "authentication"),
                (403, "auth: credentials are invalid", "credentials are invalid"),
                (400, "api_key: invalid_api_key", "invalid_api_key"),
                (403, "Authorization: invalid_api_key.", "invalid_api_key"),
                (403, "Authorization: authentication failed", "authentication"),
                (403, "Authorization: credentials are invalid", "credentials are invalid"),
                (403, "Authorization: api key is invalid", "api key is invalid"),
            ):
                with self.subTest(failure_scope_msg=status_msg):
                    raw_body = json.dumps({"error": {"message": status_msg}}).encode("utf-8")
                    detail_out = output_routing._error_detail(raw_body, ())
                    self.assertIn(expected_keyword, detail_out)
                    self.assertEqual(output_routing.failure_scope(status_code, detail_out), output_routing.SCOPE_ACCOUNT)
            for prose_msg, expected_fragment in (
                ("Authorization: header missing", "header missing"),
                ("Authorization: header is invalid", "header is invalid"),
            ):
                with self.subTest(prose_msg=prose_msg):
                    self.assertIn(expected_fragment, output_routing._redact(prose_msg, ()))
            # Linear O(N) redaction guarantees no quadratic backtracking on adversarial inputs.
            import time
            for stress_input in (
                "a-" * 16000 + "x",
                "a-" * 16000 + "://@x",
                "a-" * 16000 + ":=bearer x",
            ):
                t0 = time.monotonic()
                _ = output_routing._redact(stress_input, ())
                elapsed = time.monotonic() - t0
                self.assertLess(elapsed, 0.15)
            # _sanitize_log_detail bounds input scan length before redacting huge upstream bodies.
            huge_out = output_routing._sanitize_log_detail("a-" * 30000 + " api_key=tail_secret", ())
            self.assertLessEqual(len(huge_out), output_routing.MAX_ERROR_DETAIL_CHARS)
            # Non-secret numeric fields like max_tokens remain intact.
            safe_detail = output_routing._error_detail(
                json.dumps({"error": {"code": "400", "message": "max_tokens=4096 exceeded"}}).encode("utf-8"),
                (),
            )
            self.assertIn("max_tokens=4096", safe_detail)
            # Detail is cleanly truncated to bounded length.
            detail_part = line.split("detail=", 1)[1]
            self.assertLessEqual(len(detail_part), output_routing.MAX_ERROR_DETAIL_CHARS)


if __name__ == "__main__":
    unittest.main()
