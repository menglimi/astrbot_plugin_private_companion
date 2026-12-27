"""Unit and integration tests for the universal outbound protocol hard floor.

Covers pure-domain stripping and streaming state-machine behavior across
arbitrary chunk boundaries, markdown code preservation, multi-platform
unmanaged events (OneBot, WebChat, Telegram, Discord, WeChat), non-streaming
LLM history purification, and managed passthrough streaming.
"""

from __future__ import annotations

import ast
from pathlib import Path
from types import SimpleNamespace as NS
import unittest

from astrbot.api.message_components import At, Image as CompImage, Plain, Reply
from astrbot.core.message.message_event_result import MessageChain, MessageEventResult

from astrbot_host.core_reply import CORE_REPLY_CONTEXT_EXTRA, prepare_core_reply_event
from astrbot_host.protocol_floor_guard import (
    UNMANAGED_PROTOCOL_FLOOR_EXTRA,
    install_unmanaged_protocol_floor,
    restore_unmanaged_protocol_floor,
    wrap_stream_with_protocol_floor,
)
from companion_v2.conversation.protocol_floor import (
    StreamingProtocolFloorFilter,
    strip_unhandled_companion_protocols,
)
from tests.native_adapter_support import FakeEvent


REPO_ROOT = Path(__file__).resolve().parent.parent


class _FakeGroupEvent(FakeEvent):
    """Realistic OneBot group event compatible with ``group_event_route``."""

    def __init__(
        self,
        platform,
        *,
        group_id: str,
        sender: str,
        login: str = "100",
        event_id: str = "1001",
        text: str = "",
        role: str = "member",
        mentioned_bot: bool = False,
        native_wakeup: bool = False,
        quoted_reply: Reply | None = None,
        attached_image: CompImage | None = None,
        raw_image_seg: dict | None = None,
        sender_name: str = "群友",
    ):
        self.bot = platform.client
        self.platform_meta = platform.meta()
        kind = NS(value="GroupMessage")
        self.role = role
        self.is_at_or_wake_command = bool(mentioned_bot or native_wakeup)

        native_parts: list = []
        raw_segments: list[dict] = []
        if quoted_reply is not None:
            native_parts.append(quoted_reply)
            raw_segments.append({"type": "reply", "data": {"id": str(quoted_reply.id)}})
        if mentioned_bot:
            native_parts.append(At(qq=login, name="Bot"))
            raw_segments.append({"type": "at", "data": {"qq": str(login)}})
        if text:
            native_parts.append(Plain(text))
            raw_segments.append({"type": "text", "data": {"text": text}})
        if attached_image is not None:
            native_parts.append(attached_image)
            raw_segments.append(
                raw_image_seg
                or {
                    "type": "image",
                    "data": {
                        "file": getattr(attached_image, "file", ""),
                        "url": getattr(attached_image, "url", ""),
                    },
                }
            )

        raw_msg = {
            "post_type": "message",
            "message_type": "group",
            "self_id": int(login) if str(login).isdigit() else login,
            "user_id": int(sender) if str(sender).isdigit() else sender,
            "group_id": int(group_id) if str(group_id).isdigit() else group_id,
            "message_id": int(event_id) if str(event_id).isdigit() else event_id,
            "sender": {"user_id": sender, "nickname": sender_name, "card": sender_name, "role": role},
            "message": raw_segments,
        }
        self.message_obj = NS(
            type=kind,
            group_id=group_id,
            self_id=login,
            sender=NS(user_id=sender, nickname=sender_name, card=sender_name),
            message_id=event_id,
            session_id=group_id,
            message=native_parts,
            message_str=text,
            raw_message=raw_msg,
        )
        self.message_str = text
        self.session = NS(
            message_type=kind,
            platform_name=self.platform_meta.id,
            platform_id=self.platform_meta.id,
            session_id=group_id,
        )
        self.unified_msg_origin = f"{self.platform_meta.id}:GroupMessage:{group_id}"
        self.created_at = 0.0
        self._extra = {}
        self._has_send_oper = False
        self.response_handled = False
        self.sent = []
        self.streamed_chunks: list[str] = []
        self._result = None

    def get_sender_id(self):
        return self.message_obj.sender.user_id

    def get_sender_name(self):
        return self.message_obj.sender.nickname

    def get_self_id(self):
        return self.message_obj.self_id

    def get_platform_name(self):
        return self.platform_meta.name

    def get_result(self):
        return self._result

    def set_result(self, result):
        self._result = result

    def is_admin(self):
        return self.role == "admin"

    def track_temporary_local_file(self, _path):
        pass

    async def send(self, message):
        self.sent.append(message)
        self._has_send_oper = True
        return {"message_id": "99001"}

    async def send_streaming(self, generator, *args, **kwargs):
        buf: list[str] = []
        async for chunk in generator:
            if isinstance(chunk, str):
                buf.append(chunk)
                self.streamed_chunks.append(chunk)
            else:
                text = "".join(
                    p.text for p in getattr(chunk, "chain", ()) if isinstance(p, Plain)
                )
                if text:
                    buf.append(text)
                    self.streamed_chunks.append(text)
        joined = "".join(buf)
        if joined:
            self.sent.append(MessageChain(chain=[Plain(joined)]))
        self._has_send_oper = True


class ProtocolFloorImportBoundaryTests(unittest.TestCase):
    """Verify zero astrbot/astrbot_host imports in pure-domain protocol_floor."""

    def test_protocol_floor_has_zero_astrbot_imports(self):
        rel = "companion_v2/conversation/protocol_floor.py"
        tree = ast.parse((REPO_ROOT / rel).read_text("utf-8"))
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


class OutboundProtocolFloorTests(unittest.IsolatedAsyncioTestCase):
    """Verify universal outbound protocol hard floor across streaming & non-streaming."""

    def test_strip_all_protocol_families_preserving_markdown_code(self):
        for variant in (
            "第一段\n<<PRIVATE_COMPANION_SPLIT>>\n第二段",
            "第一段\n&lt;&lt;PRIVATE_COMPANION_SPLIT&gt;&gt;\n第二段",
            "第一段\n＜＜PRIVATE_COMPANION_SPLIT＞＞\n第二段",
            "第一段\n\\<\\<PRIVATE_COMPANION_SPLIT\\>\\>\n第二段",
            "第一段\n{{split_marker}}\n第二段",
            "第一段\n<<PRIVATE_COMPANOIN_SPLIT>>\n第二段",
        ):
            self.assertEqual(strip_unhandled_companion_protocols(variant), "第一段\n\n第二段", variant)

        dirty = (
            "<pc_instr>柔声贴耳低语</pc_instr>\n"
            "<pc_tts lang=\"ja\">こんにちは</pc_tts>[pause][気だるげに]\n"
            "<<PRIVATE_COMPANION_SPLIT>>\n"
            "正文回应<pc_reaction_expression>smile</pc_reaction_expression>"
            "<pc_meta>{\"done\":true}</pc_meta><pc_closing/><pc_turn_done/>"
            "<pc_boundary_flag reason=\"ok\"/>"
            "<pc_reply slot=\"1\">引述</pc_reply>"
            "<｜DSML｜invoke name=\"noop\">arg</｜DSML｜invoke>"
            "<pc_skip/>[[PC_SKIP]]"
        )
        cleaned = strip_unhandled_companion_protocols(dirty)
        self.assertNotIn("<<PRIVATE_COMPANION_SPLIT>>", cleaned)
        self.assertNotIn("<pc_", cleaned)
        self.assertNotIn("[[PC_SKIP]]", cleaned)
        self.assertNotIn("DSML", cleaned)
        self.assertNotIn("[pause]", cleaned)
        self.assertNotIn("[気だるげに]", cleaned)
        self.assertNotIn("柔声贴耳低语", cleaned)
        self.assertIn("こんにちは", cleaned)
        self.assertIn("正文回应", cleaned)
        self.assertIn("引述", cleaned)

        self.assertEqual(strip_unhandled_companion_protocols("<pc_skip/>"), "")
        self.assertEqual(strip_unhandled_companion_protocols("<pc_skip></pc_skip>"), "")
        self.assertEqual(strip_unhandled_companion_protocols("[[PC_SKIP]]"), "")

        ordinary = "普通的 [笑] 和 第[一]章 以及 a < b"
        self.assertEqual(strip_unhandled_companion_protocols(ordinary), ordinary)

        md = (
            "外部文本\n<<PRIVATE_COMPANION_SPLIT>>\n外部第二段\n"
            "```python\n"
            "SPLIT = '<<PRIVATE_COMPANION_SPLIT>>'\n"
            "VOICE = '<pc_tts>keep me</pc_tts>'\n"
            "```\n"
            "行内代码 `<<PRIVATE_COMPANION_SPLIT>>` 与 `<pc_instr>keep</pc_instr>`"
        )
        cleaned_md = strip_unhandled_companion_protocols(md)
        self.assertIn("SPLIT = '<<PRIVATE_COMPANION_SPLIT>>'", cleaned_md)
        self.assertIn("VOICE = '<pc_tts>keep me</pc_tts>'", cleaned_md)
        self.assertIn("`<<PRIVATE_COMPANION_SPLIT>>`", cleaned_md)
        self.assertIn("`<pc_instr>keep</pc_instr>`", cleaned_md)
        self.assertIn("外部文本\n\n外部第二段", cleaned_md)

    async def test_streaming_bypass_chunk_split_zero_leak(self):
        ev = _FakeGroupEvent(
            NS(client=object(), meta=lambda: NS(name="aiocqhttp", id="onebot_qq")),
            group_id="50000002",
            sender="90000001",
            login="10000001",
            event_id="evt-floor-1",
            text="测试非白名单群聊的分段和语音（）",
            role="admin",
            mentioned_bot=True,
        )
        self.assertTrue(install_unmanaged_protocol_floor(ev))
        self.assertTrue(install_unmanaged_protocol_floor(ev))

        async def llm_stream():
            for piece in (
                "哼，测试一下就知道了。\n<<PRIVATE_",
                "COMPANION_SPLIT>>\n这段应该干净分段显示，",
                "绝不能漏出原始标记！\n<pc_in",
                "str>温柔小声</pc_in",
                "str><pc_t",
                "ts lang=\"ja\">わか",
                "ったわ</pc_",
                "tts>[pa",
                "use][気だ",
                "るげに][[PC_",
                "SKIP]]",
            ):
                yield MessageChain(chain=[Plain(piece)])

        await ev.send_streaming(llm_stream())
        self.assertEqual(len(ev.sent), 1)
        delivered = "".join(p.text for p in ev.sent[0].chain if isinstance(p, Plain))
        self.assertNotIn("<<PRIVATE_COMPANION_SPLIT>>", delivered)
        self.assertNotIn("PRIVATE_COMPANION", delivered)
        self.assertNotIn("<pc_", delivered)
        self.assertNotIn("[[PC_SKIP]]", delivered)
        self.assertNotIn("[pause]", delivered)
        self.assertNotIn("[気だるげに]", delivered)
        self.assertNotIn("温柔小声", delivered)
        self.assertIn("哼，测试一下就知道了。\n\n这段应该干净分段显示，绝不能漏出原始标记！", delivered)
        self.assertIn("わかったわ", delivered)
        self.assertGreaterEqual(len(ev.streamed_chunks), 2)

    async def test_streaming_preserves_bracketed_words_links_and_enabled_protocols(self):
        text = "[東京タワー] [こんにちは] [気だるげに](url) [pause](url) 你好"
        self.assertEqual(strip_unhandled_companion_protocols(text), text)
        floor = StreamingProtocolFloorFilter()
        self.assertEqual("".join(floor.feed(ch) for ch in text) + floor.finish(), text)
        for split in (True, False):
            for voice in (True, False):
                floor = StreamingProtocolFloorFilter(allow_split=split, allow_voice=voice)
                raw = "甲<<PRIVATE_COMPANION_SPLIT>><pc_tts>乙</pc_tts>[[PC_SKIP]]<think>内部</think>"
                result = "".join(floor.feed(ch) for ch in raw) + floor.finish()
                self.assertEqual(result, "甲" + ("<<PRIVATE_COMPANION_SPLIT>>" if split else "\n\n")
                                 + ("<pc_tts>乙</pc_tts>" if voice else "乙"))

    async def test_hidden_blocks_are_opaque_even_with_markdown_and_string_tail(self):
        raw = "甲<think>隐藏`不显示`\n```\n代码\n```\n</think>乙"
        for size in (1, 4, len(raw)):
            floor = StreamingProtocolFloorFilter()
            result = "".join(floor.feed(raw[i:i+size]) for i in range(0, len(raw), size)) + floor.finish()
            self.assertEqual(result, "甲乙")
        floor = StreamingProtocolFloorFilter()
        self.assertEqual(floor.feed("<think>" + "内容" * 10000 + "[debug]内部"), "")
        self.assertLess(len(floor._pending), 100)
        self.assertEqual(floor.finish(), "")

        async def stream():
            yield "正文["

        self.assertEqual("".join([chunk async for chunk in wrap_stream_with_protocol_floor(stream())]), "正文[")

    async def test_streaming_preserves_markdown_code_across_arbitrary_splits(self):
        md = (
            "先说重点<<PRIVATE_COMPANION_SPLIT>>再看代码\n"
            "```python\n"
            "TOKEN = '<<PRIVATE_COMPANION_SPLIT>>'\n"
            "```\n"
            "行内 `<<PRIVATE_COMPANION_SPLIT>>` 和 `[[PC_SKIP]]` 保留"
        )
        flt = StreamingProtocolFloorFilter()
        out = "".join(flt.feed(md[i:i + 4]) for i in range(0, len(md), 4)) + flt.finish()
        self.assertIn("先说重点\n\n再看代码", out)
        self.assertIn("TOKEN = '<<PRIVATE_COMPANION_SPLIT>>'", out)
        self.assertIn("`<<PRIVATE_COMPANION_SPLIT>>`", out)
        self.assertIn("`[[PC_SKIP]]`", out)

    async def test_streaming_double_backtick_inline_code_split_mid_delimiter(self):
        """Multi-backtick inline spans split mid-delimiter across chunks still close cleanly."""
        md = (
            "看 ``<<PRIVATE_COMPANION_SPLIT>> `nested` <pc_tts>keep</pc_tts>`` "
            "外部<<PRIVATE_COMPANION_SPLIT>>正文<pc_tts>语音</pc_tts>"
        )
        flt_char = StreamingProtocolFloorFilter()
        out_char = "".join(flt_char.feed(ch) for ch in md) + flt_char.finish()
        self.assertIn("``<<PRIVATE_COMPANION_SPLIT>> `nested` <pc_tts>keep</pc_tts>``", out_char)
        self.assertNotIn("外部<<PRIVATE_COMPANION_SPLIT>>", out_char)
        self.assertIn("外部\n\n正文语音", out_char)

        flt_chunks = StreamingProtocolFloorFilter()
        chunks = [
            "看 `",
            "`<<PRIVATE_COMPANION_SPLIT>> `nested` <pc_tts>keep</pc_tts>`",
            "` 外部<<PRIVATE_",
            "COMPANION_SPLIT>>正文<pc_tts>语音</pc_tts>",
        ]
        out_chunks = "".join(flt_chunks.feed(c) for c in chunks) + flt_chunks.finish()
        self.assertEqual(out_chunks, out_char)

    async def test_webchat_and_unmanaged_private_and_multi_platform_floor(self):
        for plat_name, umo in (
            ("webchat", "webchat:FriendMessage:web-1"),
            ("telegram", "tg-1:FriendMessage:42"),
            ("discord", "dc-1:FriendMessage:99"),
            ("wechat_native", "wx-1:FriendMessage:wxid_abc"),
        ):
            sent_texts: list[str] = []

            class _MinimalEvent:
                def __init__(self):
                    self._extra = {}
                    self.platform_meta = NS(name=plat_name, id=plat_name)
                    self.unified_msg_origin = umo

                def get_extra(self, k, d=None):
                    return self._extra.get(k, d)

                def set_extra(self, k, v):
                    self._extra[k] = v

                async def send(self, msg):
                    sent_texts.append(
                        msg if isinstance(msg, str)
                        else "".join(p.text for p in msg.chain if isinstance(p, Plain))
                    )

                async def send_streaming(self, gen):
                    parts = []
                    async for ch in gen:
                        parts.append(
                            ch if isinstance(ch, str)
                            else "".join(p.text for p in ch.chain if isinstance(p, Plain))
                        )
                    sent_texts.append("".join(parts))

            ev = _MinimalEvent()
            self.assertTrue(install_unmanaged_protocol_floor(ev))

            async def _gen():
                yield MessageChain(chain=[Plain("你好<<PRIVATE_")])
                yield MessageChain(chain=[Plain("COMPANION_SPLIT>>世界<pc_tts>语音</pc_tts>")])

            await ev.send_streaming(_gen())
            await ev.send(MessageChain(chain=[Plain("非流式&lt;&lt;PRIVATE_COMPANION_SPLIT&gt;&gt;正文[[PC_SKIP]]")]))
            self.assertEqual(sent_texts[0], "你好\n\n世界语音", plat_name)
            self.assertEqual(sent_texts[1], "非流式\n\n正文", plat_name)

            restore_unmanaged_protocol_floor(ev)
            self.assertIsNone(ev.get_extra(UNMANAGED_PROTOCOL_FLOOR_EXTRA))

    async def test_defense2_on_llm_response_history_purification_and_defense3_guard(self):
        from tests.test_core_reply_reload_delivery_handover import _loaded_main_entry

        with _loaded_main_entry() as plugin_main:
            plugin_cls = next(
                v for v in vars(plugin_main).values()
                if isinstance(v, type) and hasattr(v, "guard_companion_core_delivery")
            )
            plugin = object.__new__(plugin_cls)
            plugin.staging = NS(runtime=None, session=None, now=lambda: None)
            plugin._private_turn_lifecycle_tracker = None
            plugin._dsh_tasks = None

            ev = _FakeGroupEvent(
                NS(client=object(), meta=lambda: NS(name="aiocqhttp", id="onebot_qq")),
                group_id="50000002",
                sender="90000001",
                login="10000001",
                event_id="evt-floor-2",
                text="测试历史净化",
                role="admin",
                mentioned_bot=True,
            )
            raw_reply = (
                "第一句\n<<PRIVATE_COMPANION_SPLIT>>\n"
                "<pc_instr>soft</pc_instr><pc_tts>第二句</pc_tts>[[PC_SKIP]]\n"
                "`<<PRIVATE_COMPANION_SPLIT>>`"
            )
            response = NS(
                role="assistant",
                is_chunk=False,
                completion_text=raw_reply,
                result_chain=MessageChain(chain=[Plain(raw_reply)]),
                tools_call_name=[],
            )
            await plugin.observe_companion_model_session(ev, response)
            self.assertNotIn("\n<<PRIVATE_COMPANION_SPLIT>>\n", response.completion_text)
            self.assertNotIn("<pc_tts>", response.completion_text)
            self.assertNotIn("[[PC_SKIP]]", response.completion_text)
            self.assertIn("`<<PRIVATE_COMPANION_SPLIT>>`", response.completion_text)
            self.assertIn("第一句\n\n第二句", response.completion_text)
            chain_text = response.result_chain.chain[0].text
            self.assertEqual(chain_text, response.completion_text)

            dirty_result = MessageEventResult().message(
                "A\n&lt;&lt;PRIVATE_COMPANION_SPLIT&gt;&gt;\nB<pc_tts>C</pc_tts><pc_skip/>"
            )
            ev.set_result(dirty_result)
            plugin.context = NS(get_config=lambda _umo=None: {})
            await plugin.guard_companion_core_delivery(ev)
            cleaned_chain_text = "".join(p.text for p in ev.get_result().chain if isinstance(p, Plain))
            self.assertEqual(cleaned_chain_text, "A\n\nBC")

    async def test_managed_non_qq_passthrough_stream_applies_floor(self):
        ev = _FakeGroupEvent(
            NS(client=object(), meta=lambda: NS(name="telegram", id="tg-main")),
            group_id="tg-999",
            sender="90000001",
            login="100",
            event_id="8001",
            text="hi",
        )
        prepared = {
            "scope_kind": "group",
            "account_id": "100",
            "context": None,
            "voice_reply_policy": None,
            "configured_voice_reply_policy": None,
            "segmentation_settings": {"enabled": False, "llm_controlled": False},
        }

        async def _authorize(_prepared):
            from companion_v2.foundation.outcome import Outcome
            return Outcome.success(True)

        prepare_core_reply_event(ev, prepared, authorize=_authorize)
        ev.get_extra(CORE_REPLY_CONTEXT_EXTRA)["_reaction_reply"] = {"enabled": False, "capable": False}
        ev.set_result(NS(result_content_type=NS(name="STREAMING_RESULT"), chain=[]))

        async def _stream():
            for piece in ("第一段\n<<PRIVATE_", "COMPANION_SPLIT>>\n第二段", "<pc_tts>悄悄话</pc_tts>"):
                yield MessageChain([Plain(piece)])

        await ev.send_streaming(_stream(), use_fallback=True)
        joined = "".join(ev.streamed_chunks)
        self.assertNotIn("PRIVATE_COMPANION_SPLIT", joined)
        self.assertNotIn("<pc_tts>", joined)
        self.assertIn("第一段", joined)
        self.assertIn("第二段", joined)
        self.assertIn("悄悄话", joined)


if __name__ == "__main__":
    unittest.main()
