"""Tests for NTQQ result=241 ambiguous delivery, group image quote anchoring,
wire-projection eviction of submitted generated images, and Laya media/temporal rubrics.
"""

from __future__ import annotations

import base64
import copy
import json
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock

from astrbot.core.agent.message import ImageURLPart, Message, TextPart, ToolCall
from astrbot.core.agent.run_context import ContextWrapper
from astrbot.core.agent.tool import ToolSet
from astrbot.core.astr_agent_context import AstrAgentContext
from astrbot.core.message.components import Image, Plain, Reply
from astrbot.core.message.message_event_result import (
    MessageChain,
    MessageEventResult,
    ResultContentType,
)
from astrbot.core.provider.entities import ProviderRequest
from astrbot.core.star.context import Context

from astrbot_host.core_reply import (
    CORE_REPLY_CONTEXT_EXTRA,
    activate_core_reply_delivery_guard,
    extract_ambiguous_onebot_send_code,
    is_ambiguous_onebot_send_error,
    is_definite_platform_rejection,
    prepare_core_reply_event,
)
from astrbot_host.core_reply_native_send import (
    SendMessageToUserTool,
    clear_core_reply_send_tool_cache,
    inject_core_reply_send_tool,
)
from astrbot_host.core_reply_tool_guard import mark_managed_turn
from astrbot_host.core_reply_wire_projection import project_wire_messages
from companion_v2.conversation.voice_reply import VoiceReplyPolicy
from companion_v2.decision.schemas import MEDIA_REQUEST_CHOICES, TEMPORAL_RECALL_SCOPE_CHOICES
from companion_v2.decision.turn_intent_bundle import (
    compose_turn_intent_questions,
    parse_turn_intent_bundle,
)
from companion_v2.execution.models import TaskError
from companion_v2.foundation.outcome import Outcome
from tests.test_core_reply_pipeline import PipelineEvent


_TINY_PNG_B64 = base64.b64encode(
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
    b"\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc\xf8\xcf\xc0"
    b"\x00\x00\x03\x01\x01\x00\x18\xdd\x8d\xb0\x00\x00\x00\x00IEND\xaeB`\x82"
).decode("ascii")
_TINY_PNG_DATA_URL = f"data:image/png;base64,{_TINY_PNG_B64}"


class _ActionFailed(Exception):
    """Minimal stand-in matching aiocqhttp.exceptions.ActionFailed."""

    def __init__(self, result):
        self.result = result
        super().__init__(f"<ActionFailed {result!r}>")


_ActionFailed.__name__ = "ActionFailed"


class _WireEvent:
    def __init__(self, umo: str = "onebot_qq:GroupMessage:10001"):
        self.unified_msg_origin = umo
        self._extra: dict = {}

    def get_extra(self, key, default=None):
        return self._extra.get(key, default)

    def set_extra(self, key, value):
        self._extra[key] = value


def _prepare_native_send(
    *,
    channel: str = "group",
    event_id: str = "800001",
    extra_prepared: dict | None = None,
):
    clear_core_reply_send_tool_cache()
    event = PipelineEvent()
    if channel == "group":
        event.unified_msg_origin = "qq-main:GroupMessage:10001"
    platform = NS(meta=lambda: NS(id="qq-main", name="aiocqhttp"), send_by_session=AsyncMock())
    host = Context.__new__(Context)
    host.platform_manager = NS(platform_insts=[platform])
    host.astrbot_config_mgr = NS(get_conf=lambda _: {})
    authorize = AsyncMock(return_value=Outcome.success(True))
    observed: list[str] = []
    stages: list[str] = []
    prepared = {"event_id": event_id, "channel": channel, "context": object()}
    if extra_prepared:
        prepared.update(extra_prepared)
    prepare_core_reply_event(
        event,
        prepared,
        authorize=authorize,
        on_sent=lambda _prep, text: observed.append(text),
        on_delivery=stages.append,
    )
    original = SendMessageToUserTool()
    request = ProviderRequest(func_tool=ToolSet(tools=[original]))
    assert inject_core_reply_send_tool(event, request)
    wrapper = ContextWrapper(context=AstrAgentContext(context=host, event=event))
    tool = request.func_tool.get_tool(original.name)
    return event, wrapper, tool, platform, observed, stages


class NTQQAmbiguousDelivery241Tests(unittest.IsolatedAsyncioTestCase):
    def test_result_241_empty_or_non_moderation_err_is_not_definite_rejection(self):
        cases = [
            _ActionFailed(
                {
                    "status": "failed",
                    "retcode": 100,
                    "wording": "send group message rejected: result=241 err=",
                }
            ),
            _ActionFailed(
                {
                    "status": "failed",
                    "retcode": 100,
                    "message": "send group message rejected: result=241 err=system busy",
                }
            ),
            _ActionFailed(
                {
                    "status": "failed",
                    "retcode": 100,
                    "wording": "send group message rejected: result=241",
                }
            ),
            _ActionFailed(
                {
                    "status": "failed",
                    "retcode": 100,
                    "result": 241,
                    "errMsg": "",
                }
            ),
            _ActionFailed(
                {
                    "status": "failed",
                    "retcode": 1200,
                    "wording": "NTQQ send failed: result=241 err=",
                }
            ),
            _ActionFailed(
                {
                    "status": "failed",
                    "retcode": 100,
                    "data": {"result": 241, "errMsg": ""},
                }
            ),
        ]
        for err in cases:
            with self.subTest(err=repr(err)):
                self.assertTrue(is_ambiguous_onebot_send_error(err))
                self.assertEqual(extract_ambiguous_onebot_send_code(err), "result=241")
                self.assertFalse(is_definite_platform_rejection(err))

        unconfirmed = _ActionFailed(
            {
                "status": "failed",
                "retcode": 100,
                "wording": (
                    "group message delivery was not confirmed: "
                    "QQ returned no message receipt; check the conversation before retrying"
                ),
            }
        )
        self.assertEqual(extract_ambiguous_onebot_send_code(unconfirmed), "unconfirmed_receipt")
        self.assertFalse(is_definite_platform_rejection(unconfirmed))

    def test_genuine_moderation_and_definite_action_failed_stay_definite_rejection(self):
        definite_cases = [
            _ActionFailed(
                {
                    "status": "failed",
                    "retcode": 100,
                    "wording": "send group message rejected: result=241 err=消息涉嫌违规被拦截",
                }
            ),
            _ActionFailed(
                {
                    "status": "failed",
                    "retcode": 100,
                    "wording": "send group message rejected: result=241 err=muted in group",
                }
            ),
            _ActionFailed(
                {
                    "status": "failed",
                    "retcode": 100,
                    "wording": "send group message rejected: result=241 err=risk control blocked",
                }
            ),
            _ActionFailed(
                {
                    "status": "failed",
                    "retcode": 100,
                    "wording": "group file upload failed: code=-36",
                }
            ),
            _ActionFailed(
                {
                    "status": "failed",
                    "retcode": 1403,
                    "wording": "send group message rejected: result=241 err=",
                }
            ),
            _ActionFailed(
                {
                    "status": "failed",
                    "retcode": 100,
                    "data": {"result": 241, "errMsg": "消息涉嫌违规"},
                }
            ),
        ]
        for err in definite_cases:
            with self.subTest(err=repr(err)):
                self.assertFalse(is_ambiguous_onebot_send_error(err))
                self.assertTrue(is_definite_platform_rejection(err))

    async def test_native_send_result_241_returns_neutral_unknown_receipt_and_blocks_replay(self):
        event, wrapper, tool, platform, observed, stages = _prepare_native_send(channel="group")
        platform.send_by_session.side_effect = _ActionFailed(
            {
                "status": "failed",
                "retcode": 100,
                "wording": "send group message rejected: result=241 err=",
            }
        )
        args = {"messages": [{"type": "image", "url": "https://example.invalid/sample.png"}]}
        receipt_raw = await tool.call(wrapper, **args)

        self.assertFalse(receipt_raw.lower().startswith("error:"))
        receipt = json.loads(receipt_raw)
        self.assertEqual(receipt["delivery_status"], "unknown")
        self.assertEqual(receipt["platform_code"], "result=241")
        self.assertFalse(receipt["retry_allowed"])
        self.assertIn("请勿声称发送失败", receipt["instruction"])
        self.assertIn("不要再次调用 send_message_to_user", receipt["instruction"])
        self.assertIn("补发配文", receipt["instruction"])
        self.assertNotIn("<pc_turn_done/>", receipt["instruction"])

        state = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
        self.assertEqual(
            (state["send_unknown"], state["send_ambiguous_ack"], state["send_failed"], state["send_returns"]),
            (0, 1, 0, 0),
        )
        self.assertEqual(stages, ["started", "ambiguous_ack"])
        self.assertEqual(observed, [])

        # Any retry of the same image in the same turn is hard-blocked without re-hitting the platform.
        with self.assertRaises(TaskError) as replay:
            await tool.call(wrapper, **args)
        self.assertEqual(replay.exception.code, "core_reply_delivery_unknown")
        platform.send_by_session.assert_awaited_once()

        # Subsequent caption text via event.send MUST continue cleanly instead of being
        # killed by send_unknown, while silent <pc_turn_done/> still ends cleanly.
        event.set_result(
            MessageEventResult()
            .message("刚练完琴，顺手拍的")
            .set_result_content_type(ResultContentType.LLM_RESULT)
        )
        activate_core_reply_delivery_guard(event)
        await event.send(MessageChain(chain=[Plain("刚练完琴，顺手拍的")]))
        self.assertEqual(len(event.sent), 1)
        self.assertEqual(state["send_returns"], 1)

        sentinel_res = await event.send(MessageChain(chain=[Plain("<pc_turn_done/>")]))
        self.assertIsNone(sentinel_res)
        self.assertEqual(len(event.sent), 1)
        self.assertTrue(state.get("_turn_done_sentinel"))

    async def test_native_send_transport_timeout_still_sets_send_unknown_and_blocks_followup(self):
        event, wrapper, tool, platform, observed, stages = _prepare_native_send(channel="group")
        platform.send_by_session.side_effect = TimeoutError("transport timed out")
        args = {"messages": [{"type": "image", "url": "https://example.invalid/timeout.png"}]}
        with self.assertRaises(TimeoutError):
            await tool.call(wrapper, **args)

        state = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
        self.assertEqual(
            (state["send_unknown"], state["send_ambiguous_ack"], state["send_failed"], state["send_returns"]),
            (1, 0, 0, 0),
        )
        self.assertEqual(stages, ["started", "unknown", "finished"])
        self.assertEqual(observed, [])

        event.set_result(
            MessageEventResult()
            .message("好像没发出去")
            .set_result_content_type(ResultContentType.LLM_RESULT)
        )
        activate_core_reply_delivery_guard(event)
        with self.assertRaises(TaskError) as blocked:
            await event.send(MessageChain(chain=[Plain("好像没发出去")]))
        self.assertEqual(blocked.exception.code, "core_reply_delivery_unknown")
        self.assertEqual(event.sent, [])

        sentinel_res = await event.send(MessageChain(chain=[Plain("<pc_turn_done/>")]))
        self.assertIsNone(sentinel_res)
        self.assertTrue(state.get("_turn_done_sentinel"))

    async def test_native_send_genuine_moderation_241_still_raises_definite_failure(self):
        event, wrapper, tool, platform, _observed, stages = _prepare_native_send(channel="group")
        platform.send_by_session.side_effect = _ActionFailed(
            {
                "status": "failed",
                "retcode": 100,
                "wording": "send group message rejected: result=241 err=消息涉嫌违规",
            }
        )
        with self.assertRaises(_ActionFailed):
            await tool.call(wrapper, messages=[{"type": "image", "url": "https://example.invalid/blocked.png"}])
        state = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
        self.assertEqual((state["send_unknown"], state["send_failed"], state["send_returns"]), (0, 1, 0))
        self.assertEqual(stages, ["started", "failed", "finished"])


class GroupImageOnlyQuoteAnchorTests(unittest.IsolatedAsyncioTestCase):
    async def test_group_image_only_send_preserves_reply_quote_anchor(self):
        _event, wrapper, tool, platform, _observed, _stages = _prepare_native_send(
            channel="group",
            event_id="800001",
        )
        await tool.call(wrapper, messages=[{"type": "image", "url": "https://example.invalid/sample.png"}])
        platform.send_by_session.assert_awaited_once()
        sent_chain = platform.send_by_session.call_args.args[1]
        self.assertEqual([type(part) for part in sent_chain.chain], [Reply, Image])
        self.assertEqual(str(sent_chain.chain[0].id), "800001")

    async def test_group_image_deferred_text_with_voice_policy_preserves_reply_quote_without_tts(self):
        event, wrapper, tool, platform, _observed, _stages = _prepare_native_send(
            channel="group",
            event_id="800001",
            extra_prepared={
                "voice_reply_policy": VoiceReplyPolicy(
                    generation_mode="model_tag",
                    language="ja",
                    foreign_text_mode="translation",
                ),
            },
        )
        prepare_called = AsyncMock()
        event.get_extra(CORE_REPLY_CONTEXT_EXTRA)["prepare_send"] = prepare_called

        await tool.call(
            wrapper,
            messages=[
                {"type": "plain", "text": "高马尾的样子，给你看一眼"},
                {"type": "image", "url": "https://example.invalid/sample.png"},
            ],
        )
        prepare_called.assert_not_awaited()
        platform.send_by_session.assert_awaited_once()
        sent_chain = platform.send_by_session.call_args.args[1]
        self.assertEqual([type(part) for part in sent_chain.chain], [Reply, Image])
        self.assertEqual(str(sent_chain.chain[0].id), "800001")

    async def test_group_image_only_respects_disabled_group_quote_and_missing_anchor(self):
        _ev1, wrapper1, tool1, platform1, _o1, _s1 = _prepare_native_send(
            channel="group",
            event_id="800001",
            extra_prepared={"outbound_settings": {"reply_quote_group_enabled": False}},
        )
        await tool1.call(wrapper1, messages=[{"type": "image", "url": "https://example.invalid/noquote.png"}])
        chain1 = platform1.send_by_session.call_args.args[1]
        self.assertEqual([type(part) for part in chain1.chain], [Image])

        _ev2, wrapper2, tool2, platform2, _o2, _s2 = _prepare_native_send(
            channel="group",
            event_id="",
        )
        await tool2.call(wrapper2, messages=[{"type": "image", "url": "https://example.invalid/noanchor.png"}])
        chain2 = platform2.send_by_session.call_args.args[1]
        self.assertEqual([type(part) for part in chain2.chain], [Image])

    async def test_private_image_only_send_does_not_inject_group_quote(self):
        _event, wrapper, tool, platform, _observed, _stages = _prepare_native_send(
            channel="private",
            event_id="123456",
        )
        await tool.call(wrapper, messages=[{"type": "image", "url": "https://example.invalid/private.png"}])
        sent_chain = platform.send_by_session.call_args.args[1]
        self.assertEqual([type(part) for part in sent_chain.chain], [Image])


class WireProjectionSubmittedGeneratedImageEvictionTests(unittest.TestCase):
    @staticmethod
    def _generated_review_message(path: str, *, tool_name: str = "companion_v2_image_generate") -> Message:
        msg = Message(
            role="user",
            content=[
                TextPart(text=f"[Image from tool '{tool_name}', path='{path}']"),
                ImageURLPart(
                    image_url=ImageURLPart.ImageURL(
                        url=_TINY_PNG_DATA_URL,
                        id=path,
                        tool_result_index=0,
                    )
                ),
            ],
        )
        msg._turn_continuation = True
        return msg

    @staticmethod
    def _send_call_pair(
        call_id: str,
        image_path: str,
        tool_result: str,
        *,
        deferred_proxy: bool = False,
    ) -> list[Message]:
        send_args = {"end_turn": False, "messages": [{"type": "image", "path": image_path}]}
        if deferred_proxy:
            call = ToolCall(
                id=call_id,
                function=ToolCall.FunctionBody(
                    name="astrbot_invoke_tool",
                    arguments=json.dumps({"name": "send_message_to_user", "arguments": send_args}),
                ),
            )
        else:
            call = ToolCall(
                id=call_id,
                function=ToolCall.FunctionBody(
                    name="send_message_to_user",
                    arguments=json.dumps(send_args),
                ),
            )
        return [
            Message(role="assistant", content="", tool_calls=[call]),
            Message(role="tool", tool_call_id=call_id, content=tool_result),
        ]

    @staticmethod
    def _count_image_parts(messages: list) -> int:
        total = 0
        for msg in messages:
            content = msg.get("content") if isinstance(msg, dict) else getattr(msg, "content", None)
            if isinstance(content, list):
                for part in content:
                    ptype = part.get("type") if isinstance(part, dict) else getattr(part, "type", None)
                    if ptype == "image_url":
                        total += 1
        return total

    def test_evicts_already_submitted_generated_image_in_followup_round_to_hd_zero(self):
        event = _WireEvent()
        mark_managed_turn(event, channel="group", event_ref="ev-gen-submit")
        gen_path = r"C:\synthetic_data\plugin_data\nai\sample_high_ponytail.png"
        gen_call = ToolCall(
            id="call_gen_1",
            function=ToolCall.FunctionBody(name="companion_v2_image_generate", arguments='{"prompt":"ponytail"}'),
        )

        # Round 2 (before send_message_to_user): generated image stays attached for vision review.
        round2_messages = [
            Message(role="user", content="看看你扎高马尾"),
            Message(role="assistant", content="", tool_calls=[gen_call]),
            Message(role="tool", tool_call_id="call_gen_1", content='{"ok": true, "delivered": false}'),
            self._generated_review_message(gen_path),
        ]
        proj_r2, stats_r2 = project_wire_messages(round2_messages, event=event)
        self.assertEqual(stats_r2.submitted_images_evicted, 0)
        self.assertEqual(self._count_image_parts(proj_r2), 1)

        # Round 3 (after send_message_to_user succeeded OR returned delivery_status="unknown"):
        # image attachment is automatically stripped (hd=0) without mutating source messages.
        for label, receipt in (
            ("sent", "Message sent to session onebot_qq:GroupMessage:10001\n[已送达当前会话 · 仅图片]"),
            ("unknown_241", json.dumps({"delivery_status": "unknown", "platform_code": "result=241", "retry_allowed": False})),
        ):
            with self.subTest(receipt=label):
                round3_messages = [
                    *copy.deepcopy(round2_messages),
                    *self._send_call_pair(
                        "call_send_1",
                        "C:/synthetic_data/plugin_data/nai/sample_high_ponytail.png",
                        receipt,
                    ),
                ]
                snapshot_before = copy.deepcopy(round3_messages)
                proj_r3, stats_r3 = project_wire_messages(round3_messages, event=event)

                self.assertEqual(stats_r3.submitted_images_evicted, 1)
                self.assertTrue(stats_r3.changed)
                self.assertEqual(self._count_image_parts(proj_r3), 0)
                review_parts = proj_r3[3].content
                self.assertEqual(len(review_parts), 1)
                self.assertEqual(review_parts[0].type, "text")
                self.assertIn("已通过 send_message_to_user 提交", review_parts[0].text)
                self.assertIn(gen_path, review_parts[0].text)
                # Copy-on-write guarantee: source messages remain 100% untouched.
                self.assertEqual(self._count_image_parts(round3_messages), 1)
                self.assertEqual(len(round3_messages[3].content), len(snapshot_before[3].content))

    def test_evicts_submitted_image_on_subsequent_turn_while_preserving_unsent_and_user_images(self):
        event = _WireEvent()
        mark_managed_turn(event, channel="group", event_ref="ev-multi-img")
        sent_path = r"C:\synthetic_data\gen\sent_a.png"
        unsent_path = r"C:\synthetic_data\gen\unsent_b.png"
        gen_call = ToolCall(
            id="call_gen_2",
            function=ToolCall.FunctionBody(name="companion_v2_image_generate", arguments='{"count":2}'),
        )
        two_images_msg = Message(
            role="user",
            content=[
                TextPart(text=f"[Image from tool 'companion_v2_image_generate', path='{sent_path}']"),
                ImageURLPart(image_url=ImageURLPart.ImageURL(url=_TINY_PNG_DATA_URL, id=sent_path, tool_result_index=0)),
                TextPart(text=f"[Image from tool 'companion_v2_image_generate', path='{unsent_path}']"),
                ImageURLPart(image_url=ImageURLPart.ImageURL(url=_TINY_PNG_DATA_URL, id=unsent_path, tool_result_index=0)),
            ],
        )
        two_images_msg._turn_continuation = True

        messages = [
            Message(
                role="user",
                content=[
                    TextPart(text="参考我这张图画两张"),
                    ImageURLPart(image_url=ImageURLPart.ImageURL(url="https://example.invalid/user_ref.jpg")),
                ],
            ),
            Message(role="assistant", content="", tool_calls=[gen_call]),
            Message(role="tool", tool_call_id="call_gen_2", content='{"ok": true}'),
            two_images_msg,
            *self._send_call_pair("call_send_a", sent_path, "Message sent to session ..."),
            Message(role="assistant", content="发给你啦"),
            Message(role="user", content="另一张怎么样？"),
        ]
        projected, stats = project_wire_messages(messages, event=event)
        self.assertEqual(stats.submitted_images_evicted, 1)
        # User reference image + unsent_b.png both stay attached; only sent_a.png is evicted.
        self.assertEqual(self._count_image_parts(projected), 2)
        remaining_ids = [
            part.image_url.id
            for part in projected[3].content
            if getattr(part, "type", None) == "image_url"
        ]
        self.assertEqual(remaining_ids, [unsent_path])

    def test_deferred_proxy_send_and_file_uri_evict_cleanly(self):
        event = _WireEvent()
        mark_managed_turn(event, channel="private", event_ref="ev-proxy-uri")
        gen_path = r"C:\synthetic_data\gen\proxy_pic.png"
        gen_call = ToolCall(
            id="call_gen_p",
            function=ToolCall.FunctionBody(name="companion_v2_image_generate", arguments="{}"),
        )
        messages = [
            Message(role="user", content="画一张"),
            Message(role="assistant", content="", tool_calls=[gen_call]),
            Message(role="tool", tool_call_id="call_gen_p", content='{"ok": true}'),
            self._generated_review_message(gen_path),
            *self._send_call_pair(
                "call_proxy_send",
                "file:///C:/synthetic_data/gen/proxy_pic.png",
                "Message sent to session ...",
                deferred_proxy=True,
            ),
        ]
        projected, stats = project_wire_messages(messages, event=event)
        self.assertEqual(stats.submitted_images_evicted, 1)
        self.assertEqual(self._count_image_parts(projected), 0)

    def test_preserves_image_when_send_message_to_user_failed_pre_send(self):
        event = _WireEvent()
        mark_managed_turn(event, channel="group", event_ref="ev-send-err")
        gen_path = r"C:\synthetic_data\gen\err_pic.png"
        gen_call = ToolCall(
            id="call_gen_e",
            function=ToolCall.FunctionBody(name="companion_v2_image_generate", arguments="{}"),
        )
        for failure_content in (
            "error: Permission denied",
            "Error executing tool send_message_to_user: group_image_review_blocked",
            json.dumps({"ok": False, "error": "blocked"}),
        ):
            with self.subTest(failure=failure_content):
                messages = [
                    Message(role="user", content="看看"),
                    Message(role="assistant", content="", tool_calls=[gen_call]),
                    Message(role="tool", tool_call_id="call_gen_e", content='{"ok": true}'),
                    self._generated_review_message(gen_path),
                    *self._send_call_pair(
                        "call_send_err",
                        gen_path,
                        failure_content,
                    ),
                ]
                projected, stats = project_wire_messages(messages, event=event)
                self.assertEqual(stats.submitted_images_evicted, 0)
                self.assertEqual(self._count_image_parts(projected), 1)

    def test_dict_turn_continuation_evicts_while_user_image_with_id_is_preserved(self):
        event = _WireEvent()
        mark_managed_turn(event, channel="group", event_ref="ev-dict-and-user-id")
        user_path = r"C:\synthetic_data\cache\user_upload.png"
        gen_path = r"C:\synthetic_data\gen\dict_gen.png"
        messages = [
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": "我发了一张图"},
                    {"type": "image_url", "image_url": {"url": _TINY_PNG_DATA_URL, "id": user_path}},
                ],
            },
            {
                "role": "assistant",
                "content": "",
                "tool_calls": [
                    {"id": "call_gen_d", "function": {"name": "companion_v2_image_generate", "arguments": "{}"}},
                ],
            },
            {"role": "tool", "tool_call_id": "call_gen_d", "content": '{"ok": true}'},
            {
                "role": "user",
                "_turn_continuation": True,
                "content": [
                    {"type": "image_url", "image_url": {"url": _TINY_PNG_DATA_URL, "id": gen_path}},
                ],
            },
            {
                "role": "assistant",
                "content": "",
                "tool_calls": [
                    {
                        "id": "call_send_d",
                        "function": {
                            "name": "send_message_to_user",
                            "arguments": json.dumps(
                                {
                                    "messages": [
                                        {"type": "image", "path": user_path},
                                        {"type": "image", "path": gen_path},
                                    ]
                                }
                            ),
                        },
                    }
                ],
            },
            {"role": "tool", "tool_call_id": "call_send_d", "content": "Message sent to session ..."},
        ]
        projected, stats = project_wire_messages(messages, event=event)
        self.assertEqual(stats.submitted_images_evicted, 1)
        # Regular user upload stays attached even when it carries an id; dict _turn_continuation gen image is evicted.
        self.assertEqual(self._count_image_parts([projected[0]]), 1)
        self.assertEqual(self._count_image_parts([projected[3]]), 0)
        self.assertEqual(self._count_image_parts([messages[3]]), 1)

    def test_preserve_history_images_keeps_acp_prefix_immutable_while_evicting_current_turn(self):
        event = _WireEvent()
        mark_managed_turn(event, channel="group", event_ref="ev-acp-prefix")
        old_path = r"C:\synthetic_data\gen\old_turn.png"
        cur_path = r"C:\synthetic_data\gen\cur_turn.png"
        old_gen = ToolCall(id="call_old_gen", function=ToolCall.FunctionBody(name="companion_v2_image_generate", arguments="{}"))
        cur_gen = ToolCall(id="call_cur_gen", function=ToolCall.FunctionBody(name="companion_v2_image_generate", arguments="{}"))

        messages = [
            Message(role="user", content="上一轮画图"),
            Message(role="assistant", content="", tool_calls=[old_gen]),
            Message(role="tool", tool_call_id="call_old_gen", content='{"ok": true}'),
            self._generated_review_message(old_path),
            *self._send_call_pair("call_old_send", old_path, "Message sent"),
            Message(role="assistant", content="上轮完成"),
            Message(role="user", content="这轮再画一张"),
            Message(role="assistant", content="", tool_calls=[cur_gen]),
            Message(role="tool", tool_call_id="call_cur_gen", content='{"ok": true}'),
            self._generated_review_message(cur_path),
            *self._send_call_pair("call_cur_send", cur_path, "Message sent"),
        ]
        projected, stats = project_wire_messages(
            messages,
            event=event,
            preserve_history_images=True,
        )
        # Only current-turn submitted image is evicted; prior ACP prefix stays untouched.
        self.assertEqual(stats.submitted_images_evicted, 1)
        self.assertEqual(self._count_image_parts([projected[3]]), 1)
        self.assertEqual(self._count_image_parts([projected[9]]), 0)


class LayaMediaAndTemporalCriteriaTests(unittest.TestCase):
    def test_media_request_criteria_covers_visual_show_and_preserves_banter_and_code_inspection(self):
        questions = compose_turn_intent_questions(scope_kind="group")
        media_q = questions["media_request"]
        self.assertEqual(set(media_q["criteria"]), (set(MEDIA_REQUEST_CHOICES) - {"text_only"}) | {"opt_out"})
        opt_out = parse_turn_intent_bundle(
            {"answers": {"media_request": {"type": "choice", "choice": "opt_out"}}},
            asked_questions=questions,
            scope_kind="group",
        )
        self.assertEqual(opt_out.media_request, "text_only")

        image_gen_criterion = media_q["criteria"]["image_gen"]
        none_criterion = media_q["criteria"]["none"]
        instructions = media_q["instructions"]

        for token in ("看看", "展示", "看看你扎高马尾", "看看你今天穿什么"):
            self.assertIn(token, image_gen_criterion)
        for token in ("有高马尾摸吗", "看看这段代码"):
            self.assertIn(token, none_criterion)
            self.assertIn(token, instructions)

        bundle = parse_turn_intent_bundle(
            {"answers": {"media_request": {"type": "choice", "choice": "image_gen"}}},
            asked_questions=questions,
            scope_kind="group",
        )
        self.assertEqual(bundle.media_request, "image_gen")

    def test_temporal_recall_scope_criteria_excludes_habitual_and_quoted_message(self):
        questions = compose_turn_intent_questions(
            scope_kind="group",
            include_temporal_recall_scope=True,
        )
        temporal_q = questions["temporal_recall_scope"]
        self.assertEqual(tuple(temporal_q["criteria"].keys()), TEMPORAL_RECALL_SCOPE_CHOICES)

        instructions = temporal_q["instructions"]
        none_criterion = temporal_q["criteria"]["none"]
        recent_criterion = temporal_q["criteria"]["recent_moments"]

        for token in ("经常/一直/每次", "<Quoted Message>"):
            self.assertIn(token, instructions)
            self.assertIn(token, none_criterion)
        self.assertIn("经常/一直/每次", recent_criterion)

        bundle = parse_turn_intent_bundle(
            {"answers": {"temporal_recall_scope": {"type": "choice", "choice": "none"}}},
            asked_questions=questions,
            scope_kind="group",
        )
        self.assertEqual(bundle.temporal_recall_scope, "none")


if __name__ == "__main__":
    unittest.main()
