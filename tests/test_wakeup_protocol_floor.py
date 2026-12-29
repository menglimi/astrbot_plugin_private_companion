"""Regression tests ensuring host AgentWakeupEvent turns enforce the outbound protocol floor.

Covers non-streaming response history purification (`observe_companion_model_session`),
delivery boundary decoration (`guard_companion_core_delivery`), streaming and direct
`event.send*` floor installation (`receive_companion_message`,
`observe_companion_core_waiting_llm_request`, `prepare_companion_core_request`,
`observe_companion_core_agent_begin`), Markdown code preservation, and full wakeup
isolation (zero core-reply claiming or companion turn writes).
"""

from __future__ import annotations

import ast
from pathlib import Path
from types import SimpleNamespace as NS
import unittest
from unittest.mock import Mock

from astrbot.core.message.components import Plain
from astrbot.core.message.message_event_result import MessageChain, MessageEventResult

from astrbot_host.core_reply import CORE_REPLY_CONTEXT_EXTRA
from astrbot_host.wakeup_protocol_floor import (
    WAKEUP_PROTOCOL_FLOOR_EXTRA,
    install_wakeup_protocol_floor,
)
from companion_v2.conversation.wakeup_protocol_floor import (
    StreamingWakeupProtocolFloorFilter,
    strip_wakeup_companion_protocols,
)
from tests.test_core_reply_reload_delivery_handover import _loaded_main_entry

try:
    from astrbot.core.platform.agent_wakeup_event import AgentWakeupEvent
    from astrbot.core.platform.message_session import MessageSession
    from astrbot.core.platform.platform_metadata import PlatformMetadata
except Exception:  # pragma: no cover - fallback for stripped test harnesses
    AgentWakeupEvent = None
    MessageSession = None
    PlatformMetadata = None


REPO_ROOT = Path(__file__).resolve().parent.parent


class _FakeWakeupEvent:
    """Minimal stand-in matching AstrBot's AgentWakeupEvent contract."""

    event_kind = "agent_wakeup"

    def __init__(self, *, source: str = "plugin", source_id: str = "demo_plugin"):
        self.source = source
        self.source_id = source_id
        self.platform_meta = NS(name="aiocqhttp", id="onebot_test")
        self.unified_msg_origin = "onebot_test:FriendMessage:200001"
        self.message_obj = NS(
            type=NS(value="FriendMessage"),
            raw_message="wakeup prompt",
            message=[Plain("wakeup prompt")],
            message_id="wakeup-1",
            self_id="100001",
            session_id="200001",
            sender=NS(user_id="200001", nickname="System"),
        )
        self.message_str = "wakeup prompt"
        self._extra: dict = {}
        self._result = None
        self._has_send_oper = False
        self.sent: list = []
        self.streamed_chunks: list[str] = []

    def get_extra(self, key, default=None):
        return self._extra.get(key, default)

    def set_extra(self, key, value):
        self._extra[key] = value

    def get_result(self):
        return self._result

    def set_result(self, result):
        self._result = result

    async def send(self, message):
        self.sent.append(message)
        self._has_send_oper = True

    async def send_streaming(self, generator, use_fallback: bool = False):
        buffer: MessageChain | None = None
        async for chain in generator:
            if isinstance(chain, str):
                self.streamed_chunks.append(chain)
                chunk_chain = MessageChain(chain=[Plain(chain)])
            else:
                if not getattr(chain, "chain", None):
                    continue
                text = "".join(p.text for p in chain.chain if isinstance(p, Plain))
                if text:
                    self.streamed_chunks.append(text)
                chunk_chain = chain
            if buffer is None:
                buffer = MessageChain(chain=list(chunk_chain.chain))
            else:
                buffer.chain.extend(chunk_chain.chain)
        if buffer is not None:
            buffer.squash_plain()
            await self.send(buffer)


def _make_real_wakeup_event(*, source: str = "plugin", source_id: str = "demo_plugin"):
    if AgentWakeupEvent is None or MessageSession is None or PlatformMetadata is None:
        return _FakeWakeupEvent(source=source, source_id=source_id), None

    delivered: list[MessageChain] = []

    async def _send_message(_session, message):
        delivered.append(message)
        return True

    ctx = NS(send_message=_send_message)
    session = MessageSession.from_str("onebot_test:FriendMessage:200001")
    meta = PlatformMetadata(name="aiocqhttp", description="test", id="onebot_test")
    event = AgentWakeupEvent(
        context=ctx,
        session=session,
        platform_meta=meta,
        prompt="作品已完成，请轻声提醒对方查看。",
        source=source,
        source_id=source_id,
    )
    return event, delivered


def _new_bare_plugin(plugin_main):
    plugin_cls = next(
        value
        for value in vars(plugin_main).values()
        if isinstance(value, type) and hasattr(value, "guard_companion_core_delivery")
    )
    plugin = object.__new__(plugin_cls)
    plugin.staging = NS(
        runtime=None,
        session=None,
        now=lambda: None,
        claims=Mock(side_effect=AssertionError("wakeup must not enter companion claims")),
    )
    plugin._private_turn_lifecycle_tracker = NS(
        mark_first_token_or_delivered=Mock(
            side_effect=AssertionError("wakeup must not mutate lifecycle tracker")
        )
    )
    plugin._adopt_core_reply_delivery = Mock(
        side_effect=AssertionError("wakeup must not adopt core reply delivery")
    )
    plugin._observe_session = Mock(
        side_effect=AssertionError("wakeup must not write companion session observations")
    )
    plugin._dsh_tasks = None
    plugin.context = NS(get_config=lambda _umo=None: {})
    return plugin


class WakeupProtocolFloorPureDomainTests(unittest.TestCase):
    """Verify pure-domain import boundary and protocol stripping variants."""

    def test_wakeup_protocol_floor_zero_astrbot_imports(self):
        rel = "companion_v2/conversation/wakeup_protocol_floor.py"
        tree = ast.parse((REPO_ROOT / rel).read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    self.assertFalse(
                        alias.name.startswith("astrbot"),
                        f"Forbidden import {alias.name} in {rel}",
                    )
            elif isinstance(node, ast.ImportFrom):
                mod = node.module or ""
                self.assertFalse(
                    mod.startswith("astrbot"),
                    f"Forbidden from-import {mod} in {rel}",
                )

    def test_strip_all_wakeup_protocol_variants(self):
        for variant in (
            "发过去了\n<<PRIVATE_COMPANION_SPLIT>>\n戴上耳机听吧",
            "发过去了\n&lt;&lt;PRIVATE_COMPANION_SPLIT&gt;&gt;\n戴上耳机听吧",
            "发过去了\n＜＜PRIVATE_COMPANION_SPLIT＞＞\n戴上耳机听吧",
            "发过去了\n\\<\\<PRIVATE_COMPANION_SPLIT\\>\\>\n戴上耳机听吧",
            "发过去了\n{{split_marker}}\n戴上耳机听吧",
            "发过去了\n<<PRIVATE_COMPANOIN_SPLIT>>\n戴上耳机听吧",
        ):
            self.assertEqual(
                strip_wakeup_companion_protocols(variant),
                "发过去了\n\n戴上耳机听吧",
                variant,
            )

        dirty = (
            "<pc_instr>柔声贴耳</pc_instr>"
            "<pc_tts lang=\"zh\">发过去了</pc_tts>[pause][気だるげに]\n"
            "<<PRIVATE_COMPANION_SPLIT>>\n"
            "<pc_seg/>戴上耳机听吧<pc_reply slot=\"1\">，难得哄你一回呢</pc_reply>"
            "<pc_reaction_expression>smile</pc_reaction_expression>"
            "<pc_meta>{\"done\":true}</pc_meta><pc_closing/><pc_turn_done/>"
            "<pc_boundary_flag reason=\"ok\"/>"
            "<｜DSML｜invoke name=\"noop\">arg</｜DSML｜invoke>"
            "<pc_skip/>[[PC_SKIP]]"
        )
        cleaned = strip_wakeup_companion_protocols(dirty)
        self.assertEqual(cleaned, "发过去了\n\n戴上耳机听吧，难得哄你一回呢")
        self.assertEqual(strip_wakeup_companion_protocols("<pc_skip/>"), "")
        self.assertEqual(strip_wakeup_companion_protocols("[[PC_SKIP]]"), "")

        ordinary = "普通的 [笑] 和 第[一]章 以及 a < b"
        self.assertEqual(strip_wakeup_companion_protocols(ordinary), ordinary)

        flt = StreamingWakeupProtocolFloorFilter()
        streamed = (
            "".join(
                flt.feed(piece)
                for piece in (
                    "看 ``<<PRIVATE_COMPANION_SPLIT>> <pc_tts>keep</pc_tts>`` ",
                    "发过去了\n<<PRIVATE_",
                    "COMPANION_SPLIT>>\n戴上耳机听吧",
                )
            )
            + flt.finish()
        )
        self.assertIn("``<<PRIVATE_COMPANION_SPLIT>> <pc_tts>keep</pc_tts>``", streamed)
        self.assertIn("发过去了\n\n戴上耳机听吧", streamed)


class WakeupProtocolFloorTests(unittest.IsolatedAsyncioTestCase):
    """End-to-end regression coverage for AgentWakeupEvent protocol hard floor."""

    async def test_non_streaming_wakeup_sanitizes_response_and_delivery_without_hijack(self):
        with _loaded_main_entry() as plugin_main:
            plugin = _new_bare_plugin(plugin_main)
            event, _ = _make_real_wakeup_event(source="plugin", source_id="demo_plugin")

            leaked = (
                "发过去了\n"
                "<<PRIVATE_COMPANION_SPLIT>>\n"
                "戴上耳机听吧，难得哄你一回呢"
            )
            # 1. on_llm_response purifies completion_text & result_chain before history persistence
            response = NS(
                role="assistant",
                is_chunk=False,
                completion_text=leaked,
                result_chain=MessageChain(
                    chain=[
                        Plain("发过去了\n<<PRIVATE_"),
                        Plain("COMPANION_SPLIT>>\n戴上耳机听吧，难得哄你一回呢"),
                    ]
                ),
                tools_call_name=[],
            )
            await plugin.observe_companion_model_session(event, response)

            self.assertEqual(
                response.completion_text,
                "发过去了\n\n戴上耳机听吧，难得哄你一回呢",
            )
            self.assertNotIn("<<PRIVATE_COMPANION_SPLIT>>", response.completion_text)
            chain_text = "".join(
                p.text for p in response.result_chain.chain if isinstance(p, Plain)
            )
            self.assertEqual(chain_text, "发过去了\n\n戴上耳机听吧，难得哄你一回呢")
            self.assertIsNone(event.get_extra(CORE_REPLY_CONTEXT_EXTRA))

            # 2. on_decorating_result purifies both result.chain and result.result_chain
            dirty_result = MessageEventResult().message(
                "发过去了\n<<PRIVATE_COMPANION_SPLIT>>\n"
                "<pc_seg/><pc_instr>贴耳轻声</pc_instr>"
                "<pc_tts lang=\"zh\">戴上耳机听吧</pc_tts>"
                "<pc_reply slot=\"1\">，难得哄你一回呢</pc_reply>"
                "<<PRIVATE_COMPANION_END>><pc_closing/>"
            )
            dirty_result.result_chain = MessageChain(
                chain=[
                    Plain("发过去了\n<<PRIVATE_"),
                    Plain("COMPANION_SPLIT>>\n戴上耳机听吧"),
                ]
            )
            event.set_result(dirty_result)
            await plugin.guard_companion_core_delivery(event)

            final_text = "".join(
                p.text for p in event.get_result().chain if isinstance(p, Plain)
            )
            self.assertNotIn("<<PRIVATE_COMPANION", final_text)
            self.assertNotIn("<pc_", final_text)
            self.assertNotIn("贴耳轻声", final_text)
            self.assertEqual(final_text, "发过去了\n\n戴上耳机听吧，难得哄你一回呢")

            nested_text = "".join(
                p.text for p in event.get_result().result_chain.chain if isinstance(p, Plain)
            )
            self.assertEqual(nested_text, "发过去了\n\n戴上耳机听吧")

            # Wakeup isolation strictly preserved
            self.assertIsNone(event.get_extra(CORE_REPLY_CONTEXT_EXTRA))
            self.assertTrue(event.get_extra(WAKEUP_PROTOCOL_FLOOR_EXTRA)["installed"])
            plugin._adopt_core_reply_delivery.assert_not_called()
            plugin._observe_session.assert_not_called()

    async def test_wakeup_response_skips_chunks_and_non_assistant_roles(self):
        with _loaded_main_entry() as plugin_main:
            plugin = _new_bare_plugin(plugin_main)
            event, _ = _make_real_wakeup_event(source="cron", source_id="job-1")

            chunk_resp = NS(
                role="assistant",
                is_chunk=True,
                completion_text="发过去了\n<<PRIVATE_COMPANION_SPLIT>>\n戴上耳机听吧",
                result_chain=MessageChain(chain=[Plain("发过去了<<PRIVATE_COMPANION_SPLIT>>")]),
            )
            await plugin.observe_companion_model_session(event, chunk_resp)
            self.assertIn("<<PRIVATE_COMPANION_SPLIT>>", chunk_resp.completion_text)

            user_resp = NS(
                role="user",
                is_chunk=False,
                completion_text="<<PRIVATE_COMPANION_SPLIT>>",
                result_chain=MessageChain(chain=[Plain("<<PRIVATE_COMPANION_SPLIT>>")]),
            )
            await plugin.observe_companion_model_session(event, user_resp)
            self.assertEqual(user_resp.completion_text, "<<PRIVATE_COMPANION_SPLIT>>")

    async def test_wakeup_streaming_and_direct_send_across_all_entry_hooks_and_sources(self):
        with _loaded_main_entry() as plugin_main:
            plugin = _new_bare_plugin(plugin_main)
            entry_hooks = (
                ("receive_companion_message", "plugin"),
                ("observe_companion_core_waiting_llm_request", "cron"),
                ("prepare_companion_core_request", "background_task"),
                ("observe_companion_core_agent_begin", "plugin"),
            )
            for hook_name, source in entry_hooks:
                event, delivered = _make_real_wakeup_event(source=source, source_id=f"src-{source}")
                req = NS(system_prompt="original", contexts=[], func_tool=None)
                if hook_name == "receive_companion_message":
                    await plugin.receive_companion_message(event)
                elif hook_name == "observe_companion_core_waiting_llm_request":
                    await plugin.observe_companion_core_waiting_llm_request(event)
                elif hook_name == "prepare_companion_core_request":
                    await plugin.prepare_companion_core_request(event, req)
                    self.assertEqual(req.system_prompt, "original")
                elif hook_name == "observe_companion_core_agent_begin":
                    await plugin.observe_companion_core_agent_begin(event, NS())

                # Floor is installed & idempotent, without claiming core reply
                self.assertTrue(event.get_extra(WAKEUP_PROTOCOL_FLOOR_EXTRA)["installed"], hook_name)
                self.assertTrue(install_wakeup_protocol_floor(event), hook_name)
                self.assertIsNone(event.get_extra(CORE_REPLY_CONTEXT_EXTRA), hook_name)

                async def _leaking_stream():
                    for piece in (
                        "发过去了\n<<PRIVATE_",
                        "COMPANION_SPLIT>>\n<pc_s",
                        "eg/><pc_in",
                        "str>柔声贴耳</pc_in",
                        "str><pc_t",
                        "ts lang=\"zh\">戴上耳机听吧</pc_",
                        "tts><pc_rep",
                        "ly slot=\"1\">，难得哄你一回呢</pc_",
                        "reply>[[PC_",
                        "SKIP]]",
                    ):
                        yield MessageChain(chain=[Plain(piece)])

                await event.send_streaming(_leaking_stream())
                sent_list = delivered if delivered is not None else event.sent
                self.assertEqual(len(sent_list), 1, hook_name)
                streamed_text = "".join(
                    p.text for p in sent_list[0].chain if isinstance(p, Plain)
                )
                self.assertNotIn("PRIVATE_COMPANION", streamed_text, hook_name)
                self.assertNotIn("<pc_", streamed_text, hook_name)
                self.assertNotIn("[[PC_SKIP]]", streamed_text, hook_name)
                self.assertNotIn("柔声贴耳", streamed_text, hook_name)
                self.assertEqual(
                    streamed_text,
                    "发过去了\n\n戴上耳机听吧，难得哄你一回呢",
                    hook_name,
                )

                # Direct send() is also sanitized & pure <pc_skip/> does not emit empty ghost message
                await event.send(
                    MessageChain(
                        chain=[Plain("发过去了\n<<PRIVATE_COMPANION_SPLIT>>\n戴上耳机听吧")]
                    )
                )
                self.assertEqual(len(sent_list), 2, hook_name)
                direct_text = "".join(
                    p.text for p in sent_list[1].chain if isinstance(p, Plain)
                )
                self.assertEqual(direct_text, "发过去了\n\n戴上耳机听吧", hook_name)

                await event.send(MessageChain(chain=[Plain("<pc_skip/>")]))
                self.assertEqual(len(sent_list), 2, f"{hook_name} should suppress empty stripped send")

            plugin.staging.claims.assert_not_called()

    async def test_wakeup_preserves_markdown_code_blocks_in_streaming_and_non_streaming(self):
        with _loaded_main_entry() as plugin_main:
            plugin = _new_bare_plugin(plugin_main)
            event, delivered = _make_real_wakeup_event(source="plugin", source_id="demo_plugin")
            await plugin.observe_companion_core_waiting_llm_request(event)

            payload = (
                "发过去了\n<<PRIVATE_COMPANION_SPLIT>>\n戴上耳机听吧\n"
                "```python\n"
                "MARKER = '<<PRIVATE_COMPANION_SPLIT>>'\n"
                "```\n"
                "行内示例 `<<PRIVATE_COMPANION_SPLIT>>` 与 `<pc_tts>保留</pc_tts>`"
            )
            result = MessageEventResult().message(payload)
            event.set_result(result)
            await plugin.guard_companion_core_delivery(event)
            cleaned_non_stream = "".join(
                p.text for p in event.get_result().chain if isinstance(p, Plain)
            )
            self.assertIn("发过去了\n\n戴上耳机听吧", cleaned_non_stream)
            self.assertIn("MARKER = '<<PRIVATE_COMPANION_SPLIT>>'", cleaned_non_stream)
            self.assertIn("`<<PRIVATE_COMPANION_SPLIT>>`", cleaned_non_stream)
            self.assertIn("`<pc_tts>保留</pc_tts>`", cleaned_non_stream)

            async def _chunked_md():
                for offset in range(0, len(payload), 5):
                    yield MessageChain(chain=[Plain(payload[offset:offset + 5])])

            await event.send_streaming(_chunked_md())
            sent_list = delivered if delivered is not None else event.sent
            self.assertEqual(len(sent_list), 1)
            cleaned_stream = "".join(
                p.text for p in sent_list[0].chain if isinstance(p, Plain)
            )
            self.assertIn("发过去了\n\n戴上耳机听吧", cleaned_stream)
            self.assertIn("MARKER = '<<PRIVATE_COMPANION_SPLIT>>'", cleaned_stream)
            self.assertIn("`<<PRIVATE_COMPANION_SPLIT>>`", cleaned_stream)
            self.assertIn("`<pc_tts>保留</pc_tts>`", cleaned_stream)

    async def test_notice_event_still_returns_without_installing_wakeup_floor(self):
        with _loaded_main_entry() as plugin_main:
            plugin = _new_bare_plugin(plugin_main)
            notice_event = _FakeWakeupEvent()
            notice_event.event_kind = "message"
            notice_event.message_str = ""
            notice_event.message_obj = NS(
                type=NS(value="FriendMessage"),
                raw_message={"post_type": "notice", "notice_type": "friend_recall"},
                message=[],
                message_str="",
                message_id="notice-1",
            )
            await plugin.receive_companion_message(notice_event)
            self.assertIsNone(notice_event.get_extra(WAKEUP_PROTOCOL_FLOOR_EXTRA))
            plugin.staging.claims.assert_not_called()


if __name__ == "__main__":
    unittest.main()
