# -*- coding: utf-8 -*-
"""Regression tests for recall abort, zero history leak, sticker requests, and QQ emoji reactions."""

from __future__ import annotations

from tests import astrbot_data_root  # noqa: F401 - isolate SDK data root before import

import asyncio
from datetime import datetime, timezone
import gc
import json
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock

from astrbot.core.message.components import Plain
from astrbot.core.message.message_event_result import MessageChain, MessageEventResult, ResultContentType

from astrbot_host.core_reply import (
    CORE_REPLY_CONTEXT_EXTRA,
    abort_active_core_reply,
    activate_core_reply_delivery_guard,
    active_core_reply_count,
    prepare_core_reply_event,
    register_active_core_reply,
    restore_core_reply_event,
    unregister_active_core_reply,
)
from astrbot_host.core_reply_turn_gate import _is_recall_aborted
from astrbot_host.qq_emoji_react import (
    QQEmojiReactTool,
    TOOL_NAME as QQ_EMOJI_REACT_TOOL_NAME,
    inject_qq_emoji_react_tool,
    parse_onebot_message_id,
    resolve_qq_emoji,
)
from astrbot_host import qq_pre_reply_reaction as pre_reaction
from astrbot_host import recalls as host_recalls
from companion_v2.conversation.recalls import MessageRecall
from companion_v2.execution.models import TaskError
from companion_v2.expression.reaction_preferences import OPT_OUT, REQUEST, ReactionPreferences, matches
from companion_v2.foundation.outcome import Outcome
from companion_v2.foundation.refs import ScopeKind, ScopeRef


class _FakeBot:
    def __init__(self, *, fail: Exception | None = None, response=None):
        self.calls: list[tuple[str, dict]] = []
        self.fail = fail
        self.response = response if response is not None else {"status": "ok", "retcode": 0, "data": {"result": True}}

    async def call_action(self, action: str, **params):
        self.calls.append((action, params))
        if self.fail is not None:
            raise self.fail
        return self.response


class _FakeEvent:
    def __init__(
        self,
        *,
        message_id: int | str = -2066291913,
        platform: str = "aiocqhttp",
        streaming: bool = False,
        bot=None,
        umo: str = "onebot_qq:GroupMessage:10001",
    ):
        self.bot = bot if bot is not None else _FakeBot()
        self.is_wake = True
        self.unified_msg_origin = umo
        self._platform = platform
        self._stopped = False
        self.stop_calls = 0
        self.extra: dict = {}
        self.sent: list = []
        self.streamed: list = []
        self._result = MessageEventResult(
            chain=[Plain("准备发送的回复")],
            result_content_type=(
                ResultContentType.STREAMING_RESULT if streaming else ResultContentType.LLM_RESULT
            ),
        )
        raw_mid = int(message_id) if isinstance(message_id, int) or (
            isinstance(message_id, str) and message_id.lstrip("-").isdigit()
        ) else message_id
        self.message_obj = NS(
            message_id=str(message_id),
            raw_message={"message_id": raw_mid, "self_id": 100001},
        )
        self.send = self._send
        self.send_streaming = self._send_streaming

    def get_platform_name(self):
        return self._platform

    def get_extra(self, key=None, default=None):
        if key is None:
            return self.extra
        return self.extra.get(key, default)

    def set_extra(self, key, value):
        self.extra[key] = value

    def get_result(self):
        return self._result

    def stop_event(self):
        self._stopped = True
        self.stop_calls += 1

    def is_stopped(self):
        return self._stopped

    async def _send(self, *args, **kwargs):
        self.sent.append((args, kwargs))
        return "sent"

    async def _send_streaming(self, *args, **kwargs):
        self.streamed.append((args, kwargs))
        return "streamed"


class _FakeRunner:
    def __init__(self, event, req=None):
        self.run_context = NS(context=NS(event=event), messages=[])
        self.req = req
        self.stop_called = 0
        self._aborted = False

    def request_stop(self):
        self.stop_called += 1
        self._aborted = True

    def was_aborted(self):
        return self._aborted


def _make_scope(*, kind: ScopeKind = ScopeKind.GROUP, scope_id: str = "90001") -> ScopeRef:
    return ScopeRef(
        installation_id="inst-test",
        platform="onebot_qq",
        kind=kind,
        native_scope_id=scope_id,
        bot_id="bot-1",
        account_id="100001",
        conversation_id="conv-1",
        session_id=scope_id,
    )


def _make_recall(message_id: str, *, kind: ScopeKind = ScopeKind.GROUP, scope_id: str = "90001") -> MessageRecall:
    return MessageRecall(
        installation_id="inst-test",
        platform="onebot_qq",
        bot_id="bot-1",
        account_id="100001",
        kind=kind,
        native_scope_id=scope_id,
        message_id=message_id,
        sender_id="200002",
    )


class RecallSendDenialStopEventTests(unittest.IsolatedAsyncioTestCase):
    async def test_message_withdrawn_send_denial_calls_stop_event_and_prevents_history_leak(self):
        event = _FakeEvent(message_id=-2066291913)
        scope = _make_scope()
        req = NS(conversation=NS(cid="cid-1"))
        prepared = {
            "channel": "group",
            "event_id": "-2066291913",
            "context": NS(scope=scope),
        }

        async def authorize(_prepared):
            return Outcome.failed("message_withdrawn", "the trigger message was withdrawn before delivery")

        prepare_core_reply_event(event, prepared, authorize=authorize)
        event.get_extra(CORE_REPLY_CONTEXT_EXTRA)["_active_provider_request"] = req
        activate_core_reply_delivery_guard(event)

        outcome = await event.send(MessageChain([Plain("本轮表情包用不了")]))

        self.assertIsNone(outcome)
        self.assertEqual(event.sent, [])
        self.assertEqual(event.get_result().chain, [])
        self.assertTrue(event.is_stopped())
        self.assertEqual(event.stop_calls, 1)
        self.assertTrue(event.get_extra(CORE_REPLY_CONTEXT_EXTRA)["silent_suppressed"])
        self.assertIsNone(req.conversation)

        # Mirror AstrBot internal.py:499 + 553 history persistence guard.
        runner = _FakeRunner(event, req=req)
        should_save = (not event.is_stopped() or runner.was_aborted()) and bool(req.conversation)
        self.assertFalse(should_save)
        restore_core_reply_event(event)

    async def test_message_withdrawn_streaming_denial_calls_stop_event(self):
        event = _FakeEvent(message_id=-2066291913, streaming=True)
        req = NS(conversation=NS(cid="cid-stream"))
        prepared = {
            "channel": "private",
            "event_id": "-2066291913",
            "context": NS(scope=_make_scope(kind=ScopeKind.PRIVATE, scope_id="200002")),
        }

        async def authorize(_prepared):
            return Outcome.failed("message_withdrawn", "the trigger message was withdrawn before delivery")

        prepare_core_reply_event(event, prepared, authorize=authorize)
        event.get_extra(CORE_REPLY_CONTEXT_EXTRA)["_active_provider_request"] = req
        activate_core_reply_delivery_guard(event)

        outcome = await event.send_streaming("stream")

        self.assertIsNone(outcome)
        self.assertEqual(event.streamed, [])
        self.assertEqual(event.get_result().chain, [])
        self.assertTrue(event.is_stopped())
        self.assertIsNone(req.conversation)
        restore_core_reply_event(event)

    async def test_non_silent_send_denial_still_raises_without_silent_suppression(self):
        event = _FakeEvent(message_id=12345)
        req = NS(conversation=NS(cid="cid-non-silent"))
        prepared = {
            "channel": "group",
            "event_id": "12345",
            "context": NS(scope=_make_scope()),
        }

        async def authorize(_prepared):
            return Outcome.failed("core_reply_context_changed", "context changed")

        prepare_core_reply_event(event, prepared, authorize=authorize)
        event.get_extra(CORE_REPLY_CONTEXT_EXTRA)["_active_provider_request"] = req
        activate_core_reply_delivery_guard(event)

        with self.assertRaises(TaskError) as raised:
            await event.send(MessageChain([Plain("hello")]))
        self.assertEqual(raised.exception.code, "core_reply_context_changed")
        # Non-silent send denials still raise (not silently swallowed), while also
        # stopping event + clearing req.conversation so unsent turns never leak into history.
        self.assertTrue(event.is_stopped())
        self.assertIsNone(req.conversation)
        self.assertFalse(event.get_extra(CORE_REPLY_CONTEXT_EXTRA)["silent_suppressed"])
        self.assertTrue(event.get_extra(CORE_REPLY_CONTEXT_EXTRA)["denial_notified"])
        restore_core_reply_event(event)


class ActiveRecallAbortRegistryTests(unittest.IsolatedAsyncioTestCase):
    async def test_platform_recall_immediately_aborts_active_event_and_cleans_up_registry(self):
        before = active_core_reply_count()
        scope = _make_scope()
        event = _FakeEvent(message_id=-2066291913)
        req = NS(conversation=NS(cid="cid-inflight"))
        runner = _FakeRunner(event, req=req)
        hook_calls = []
        event.set_extra("agent_runner", runner)
        event.set_extra("agent_stop_callback", lambda: hook_calls.append("callback"))
        prepared = {
            "channel": "group",
            "event_id": "-2066291913",
            "event_ref": "ev-inflight-1",
            "context": NS(scope=scope),
        }

        async def authorize(_prepared):
            return Outcome.success(True)

        prepare_core_reply_event(event, prepared, authorize=authorize)
        event.get_extra(CORE_REPLY_CONTEXT_EXTRA)["_active_provider_request"] = req
        self.assertEqual(active_core_reply_count(), before + 1)

        record = _make_recall("-2066291913")
        fake_notice = NS(
            message_obj=NS(
                raw_message={"post_type": "notice", "notice_type": "group_recall", "message_id": -2066291913},
                message=[],
            ),
            message_str="",
        )
        controller = NS(
            _control_lock=asyncio.Lock(),
            session=NS(
                application=NS(
                    platform_recall=lambda rec: Outcome.success({
                        "replayed": False,
                        "withdrawn_inputs": 1,
                        "revoked_quotes": 0,
                        "recalled_replies": 0,
                        "cancelled": 0,
                    }),
                    reply_settings=None,
                )
            ),
        )

        orig_capture = host_recalls.capture_recall
        host_recalls.capture_recall = lambda _ctrl, _ev: record
        try:
            result = await host_recalls.receive_notice(controller, fake_notice)
        finally:
            host_recalls.capture_recall = orig_capture

        self.assertIsNone(result.failure)
        self.assertTrue(event.get_extra("agent_stop_requested"))
        self.assertTrue(event.is_stopped())
        self.assertTrue(event.get_extra(CORE_REPLY_CONTEXT_EXTRA)["recall_aborted"])
        self.assertTrue(_is_recall_aborted(event))
        self.assertEqual(runner.stop_called, 1)
        self.assertEqual(hook_calls, ["callback"])
        self.assertEqual(event.get_result().chain, [])
        # Even though runner.was_aborted() is True, req.conversation is None so internal.py:553 skips saving!
        self.assertTrue(runner.was_aborted())
        self.assertIsNone(req.conversation)

        restore_core_reply_event(event)
        self.assertEqual(active_core_reply_count(), before)

    async def test_recall_abort_uses_astrbot_active_event_registry_and_handles_throwing_hook(self):
        from astrbot.core.utils.active_event_registry import active_event_registry

        scope = _make_scope()
        event = _FakeEvent(message_id=-998877)
        stopped_via_registry = []
        stop_cb = lambda: stopped_via_registry.append(True)
        active_event_registry.register_agent_stop_callback(event, stop_cb)
        event.set_extra("cancel_agent", lambda: (_ for _ in ()).throw(RuntimeError("hook boom")))
        prepared = {"channel": "group", "event_id": "-998877", "context": NS(scope=scope)}

        prepare_core_reply_event(event, prepared, authorize=AsyncMock(return_value=Outcome.success(True)))
        try:
            aborted = abort_active_core_reply(_make_recall("-998877"), "-998877")
            self.assertEqual(aborted, 1)
            self.assertEqual(stopped_via_registry, [True])
            self.assertTrue(event.get_extra("agent_stop_requested"))
            self.assertTrue(event.is_stopped())
            signal_for = getattr(active_event_registry, "get_background_stop_signal", None)
            if callable(signal_for):
                self.assertTrue(signal_for(event).is_set())
        finally:
            try:
                active_event_registry.unregister_agent_stop_callback(event, stop_cb)
            except TypeError:
                active_event_registry.unregister_agent_stop_callback(event)
            restore_core_reply_event(event)

    async def test_recall_does_not_abort_unrelated_scope_or_message_and_respects_silence_flag(self):
        scope_a = _make_scope(scope_id="90001")
        scope_b = _make_scope(scope_id="90002")
        event_a = _FakeEvent(message_id=101)
        event_b = _FakeEvent(message_id=101)
        prepare_core_reply_event(
            event_a,
            {"channel": "group", "event_id": "101", "context": NS(scope=scope_a)},
            authorize=AsyncMock(return_value=Outcome.success(True)),
        )
        prepare_core_reply_event(
            event_b,
            {"channel": "group", "event_id": "101", "context": NS(scope=scope_b)},
            authorize=AsyncMock(return_value=Outcome.success(True)),
        )
        try:
            # Recall in scope_a must not touch scope_b or other message IDs.
            self.assertEqual(abort_active_core_reply(_make_recall("999", scope_id="90001"), "999"), 0)
            self.assertFalse(event_a.get_extra("agent_stop_requested"))

            # When recall_silence_enabled is False, active turn is not aborted.
            app_no_silence = NS(
                reply_settings=NS(capture=lambda _ctx, _at: {"settings": {"recall_silence_enabled": False}}),
                tasks=NS(now=lambda: datetime.now(timezone.utc)),
            )
            self.assertEqual(
                abort_active_core_reply(_make_recall("101", scope_id="90001"), "101", application=app_no_silence),
                0,
            )
            self.assertFalse(event_a.get_extra("agent_stop_requested"))

            # Default (enabled) aborts only scope_a, never scope_b.
            self.assertEqual(abort_active_core_reply(_make_recall("101", scope_id="90001"), "101"), 1)
            self.assertTrue(event_a.get_extra("agent_stop_requested"))
            self.assertFalse(event_b.get_extra("agent_stop_requested"))
        finally:
            restore_core_reply_event(event_a)
            restore_core_reply_event(event_b)

    async def test_registry_cleans_up_automatically_on_task_completion_and_gc(self):
        before = active_core_reply_count()
        scope = _make_scope()

        async def _ephemeral_turn():
            ev = _FakeEvent(message_id=-4242)
            prepare_core_reply_event(
                ev,
                {"channel": "group", "event_id": "-4242", "context": NS(scope=scope)},
                authorize=AsyncMock(return_value=Outcome.success(True)),
            )
            self.assertEqual(active_core_reply_count(), before + 1)

        task = asyncio.create_task(_ephemeral_turn())
        await task
        await asyncio.sleep(0)
        self.assertEqual(active_core_reply_count(), before)

        # Weakref cleanup even without task or explicit restore.
        def _register_and_drop():
            ev = _FakeEvent(message_id=-5353)
            ev.set_extra(CORE_REPLY_CONTEXT_EXTRA, {})
            register_active_core_reply(ev, {"event_id": "-5353", "context": NS(scope=scope)})
            self.assertEqual(active_core_reply_count(), before + 1)
            unregister_active_core_reply(ev)

        _register_and_drop()
        gc.collect()
        self.assertEqual(active_core_reply_count(), before)


class ExplicitStickerRequestRegexTests(unittest.TestCase):
    def test_natural_chinese_explicit_sticker_requests_match(self):
        positives = (
            "给这条消息贴个表情包试试",
            "给我的回复贴个表情包试试",
            "配个表情包看看",
            "发张表情包试试",
            "发张表情包看看",
            "来个表情包呀",
            "帮我给这条消息贴个表情包试试",
            "请给我发一张表情包吧",
            "补个表情包呗",
            "整张梗图瞧瞧",
            "甩个表情包玩玩",
            "给它贴个表情试试看",
            "来个表情包好不好",
            "发个表情包行不行",
            "贴个表情包可以吗",
            "配个表情包嘛！",
            "来张表情包哦~",
            "来个表情包呢",
            "想看个表情包",
            "要看表情包呀",
            "给我发表情包",
            "给我一张表情包",
            "表情包来一张",
            "表情包发一个看看",
        )
        for text in positives:
            with self.subTest(text=text):
                self.assertTrue(matches(REQUEST, text), f"Expected explicit request match for: {text!r}")
                self.assertFalse(matches(OPT_OUT, text), f"Unexpected opt-out match for: {text!r}")

    def test_casual_mentions_and_opt_outs_do_not_trigger_explicit_request(self):
        non_requests = (
            "我最喜欢收集表情包了",
            "表情包好搞笑",
            "这个表情包真好玩",
            "刚才那张表情包不合适",
            "这张表情包不错",
            "发了好多表情包",
            "找了个表情包",
            "贴了个表情包",
            "你平时会发表情包吗",
            "为什么不能发表情包",
            "帮我看看这个表情包是什么意思",
            "[表情包]",
        )
        for text in non_requests:
            with self.subTest(text=text):
                self.assertFalse(matches(REQUEST, text), f"False positive explicit request for: {text!r}")

        opt_outs = (
            "别发表情包",
            "不要发表情包",
            "别贴表情包",
            "不要贴表情包",
            "请不要发表情包",
            "别再发表情包",
        )
        for text in opt_outs:
            with self.subTest(text=text):
                self.assertTrue(matches(OPT_OUT, text), f"Expected opt-out match for: {text!r}")
                requested = matches(REQUEST, text) and not matches(OPT_OUT, text)
                self.assertFalse(requested, f"Opt-out must suppress explicit request for: {text!r}")

    def test_multi_clause_natural_explicit_sticker_requests_and_opt_out_precedence(self):
        multi_clause_positives = (
            "你帮我看看你现在房间里摆了什么，窗外天气怎么样呀？顺便给我发个表情包试试",
            "你看看房间里有什么？顺便给我发个表情包试试",
            "天气真冷，对了给这条消息贴个表情包试试",
            "天气真冷，对了，给这条消息贴个表情包试试",
            "今天好累\n另外来张表情包看看",
            "晚饭吃什么呀；还有给我配个表情包吧",
            "这题终于写完了！然后再发个表情包试试",
            "明天降温了，可以顺便给我发个表情包吗？",
            "外面在下雪，而且也想看表情包呀",
            "最后表情包来一张！",
        )
        for text in multi_clause_positives:
            with self.subTest(text=text):
                self.assertTrue(matches(REQUEST, text), f"Expected multi-clause explicit request match for: {text!r}")
                self.assertFalse(matches(OPT_OUT, text), f"Unexpected opt-out match for: {text!r}")

        multi_clause_non_requests = (
            "这个表情包好搞笑",
            "刚才那个表情包不错",
            "哈哈，这个表情包好搞笑，刚才那个表情包不错",
            "今天聊得真开心，对了刚才那个表情包不错",
            "表情包，我最近存了好多",
            "你帮我看看房间里有什么？平时你会发表情包吗",
        )
        for text in multi_clause_non_requests:
            with self.subTest(text=text):
                self.assertFalse(matches(REQUEST, text), f"False positive multi-clause request for: {text!r}")

        opt_out_conflicts = (
            "别发表情包，给我发个表情包",
            "顺便给我发个表情包试试，算了别发表情包",
            "天气真冷，不要再发表情包了，对了给这条消息贴个表情包试试",
            "以后别贴表情包；顺便给我发个表情包试试",
        )
        for text in opt_out_conflicts:
            with self.subTest(text=text):
                self.assertTrue(matches(OPT_OUT, text), f"Expected opt-out match for: {text!r}")
                self.assertFalse(matches(REQUEST, text), f"Opt-out must suppress multi-clause REQUEST for: {text!r}")

    def test_prepare_native_sets_explicit_request_flag_and_bypasses_zero_probability(self):
        import sqlite3
        from contextlib import contextmanager

        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        conn.executescript(
            """
            CREATE TABLE reaction_inputs (
                owner TEXT, event_key TEXT, actor TEXT, received_at REAL, signal TEXT,
                PRIMARY KEY (owner, event_key)
            );
            CREATE TABLE reaction_preferences (
                owner TEXT, actor TEXT, auto_disabled INTEGER,
                PRIMARY KEY (owner, actor)
            );
            CREATE TABLE reaction_turns (
                batch TEXT, owner TEXT, actor TEXT, explicit_request INTEGER,
                PRIMARY KEY (batch, owner, actor)
            );
            CREATE TABLE reaction_deliveries (
                owner TEXT, actor TEXT, id TEXT, batch TEXT, delivered_at REAL,
                feedback_event TEXT, feedback_signal TEXT
            );
            CREATE TABLE reaction_affinity (
                owner TEXT, actor TEXT, id TEXT, score INTEGER,
                positive_count INTEGER, negative_count INTEGER,
                PRIMARY KEY (owner, actor, id)
            );
            """
        )

        @contextmanager
        def _db():
            yield conn
            conn.commit()

        now = datetime(2026, 12, 3, 14, 0, 0, tzinfo=timezone.utc)
        service = NS(
            store=NS(db=_db),
            app=NS(messages=None, now=lambda: now),
            check=lambda _ctx: None,
            owner=lambda _ctx: "owner-1",
        )
        prefs = ReactionPreferences(service)
        context = NS(
            key="ctx-1",
            scope=_make_scope(),
            actor=NS(principal=NS(native_account_id="200002")),
        )
        zero_prob_settings = {"reactions_cooldown_seconds": 180, "reactions_trigger_probability": 0.0}

        prefs.prepare_native(context, "turn-req", event_id="-2066291913", text="给这条消息贴个表情包试试", at=now)
        self.assertEqual(prefs.state(context, "turn-req"), (False, True))
        self.assertTrue(prefs.available(context, "turn-req", zero_prob_settings))

        prefs.prepare_native(
            context,
            "turn-multi-req",
            event_id="1249814033",
            text="你看看房间里有什么？顺便给我发个表情包试试",
            at=now,
        )
        self.assertEqual(prefs.state(context, "turn-multi-req"), (False, True))
        self.assertTrue(prefs.available(context, "turn-multi-req", zero_prob_settings))

        prefs.prepare_native(context, "turn-casual", event_id="1249814034", text="这个表情包真好玩", at=now)
        self.assertEqual(prefs.state(context, "turn-casual"), (False, False))
        self.assertFalse(prefs.available(context, "turn-casual", zero_prob_settings))

        prefs.prepare_native(context, "turn-optout", event_id="1249814035", text="别发表情包，给我发个表情包", at=now)
        self.assertEqual(prefs.state(context, "turn-optout"), (True, False))
        self.assertFalse(prefs.available(context, "turn-optout", zero_prob_settings))
        conn.close()


class NegativeOneBotMessageIdAndReactionToolTests(unittest.IsolatedAsyncioTestCase):
    async def asyncTearDown(self):
        await pre_reaction.cancel_all_pre_reply_reactions()

    def prepare_reaction(self, event, *, quotes=(), authorize=None, channel="group"):
        prepare_core_reply_event(
            event, {"channel": channel, "native_input": NS(quotes=quotes)},
            authorize=authorize or AsyncMock(return_value=Outcome.success(True)),
        )
        self.addCleanup(restore_core_reply_event, event)

    async def test_pre_reply_reaction_accepts_negative_onebot_message_id_and_rejects_zero(self):
        bot = _FakeBot()
        event = _FakeEvent(message_id=-2066291913, bot=bot)
        config = {"qq_pre_reply_reaction": {"enabled": True, "emoji_id": 212}}

        applied = await pre_reaction.apply_pre_reply_reaction(event, config=config)
        self.assertTrue(applied)
        for _ in range(8):
            await asyncio.sleep(0)
        self.assertEqual(
            bot.calls,
            [(pre_reaction.ACTION, {"message_id": -2066291913, "emoji_id": 212, "set": True, "emoji_type": "1"})],
        )
        cleared = await pre_reaction.clear_pre_reply_reaction(event)
        self.assertTrue(cleared)
        self.assertEqual(bot.calls[1][1]["message_id"], -2066291913)
        self.assertEqual(bot.calls[1][1]["set"], False)

        # message_id == 0 must be rejected.
        zero_bot = _FakeBot()
        zero_event = _FakeEvent(message_id=0, bot=zero_bot)
        self.assertFalse(await pre_reaction.apply_pre_reply_reaction(zero_event, config=config))
        for _ in range(4):
            await asyncio.sleep(0)
        self.assertEqual(zero_bot.calls, [])

    async def test_qq_emoji_react_tool_accepts_negative_message_id_and_rejects_zero(self):
        bot = _FakeBot()
        event = _FakeEvent(message_id=-2066291913, bot=bot)
        self.prepare_reaction(event, quotes=(NS(message_id="-100020003"),))
        tool = QQEmojiReactTool(event)
        ctx = NS(context=NS(event=event))

        # Default target message_id (negative -2066291913) with friendly name.
        payload = json.loads(await tool.call(ctx, emoji="点赞"))
        self.assertTrue(payload["ok"], payload)
        self.assertEqual(payload["message_id"], -2066291913)
        self.assertEqual(payload["emoji_id"], 76)
        self.assertEqual(
            bot.calls,
            [("set_msg_emoji_like", {"message_id": -2066291913, "emoji_id": 76, "set": True, "emoji_type": "1"})],
        )

        # Multi-emoji support: a 2nd DISTINCT emoji on the same message succeeds,
        # while repeating the exact same (message_id, emoji_id, emoji_type) is
        # idempotent without sending a duplicate platform call.
        second = json.loads(await tool.call(ctx, emoji="爱心"))
        self.assertTrue(second["ok"], second)
        self.assertEqual(second["emoji_id"], 66)
        self.assertEqual(len(bot.calls), 2)

        repeat_same = json.loads(await tool.call(ctx, emoji="点赞"))
        self.assertTrue(repeat_same["ok"], repeat_same)
        self.assertEqual(repeat_same["status"], "already_applied")
        self.assertEqual(repeat_same["code"], "already_reacted")
        self.assertIn("不要重复调用", repeat_same["status_summary"])
        self.assertEqual(len(bot.calls), 2)

        # Explicit message_id="0" is rejected.
        zero_res = json.loads(await tool.call(ctx, emoji="212", message_id="0"))
        self.assertFalse(zero_res["ok"])
        self.assertEqual(zero_res["code"], "invalid_message_id")
        self.assertEqual(len(bot.calls), 2)

        outside = json.loads(await tool.call(ctx, emoji="212", message_id="-42"))
        self.assertEqual(outside["code"], "message_out_of_scope")
        self.assertEqual(len(bot.calls), 2)

        # A validated quote can be targeted by its signed message ID.
        other_res = json.loads(await tool.call(ctx, emoji="212", message_id="-100020003"))
        self.assertTrue(other_res["ok"], other_res)
        self.assertEqual(other_res["message_id"], -100020003)
        self.assertEqual(other_res["emoji_id"], 212)
        self.assertEqual(len(bot.calls), 3)

        # Removing reaction (set=False) succeeds and clears per-turn lock for that emoji.
        remove_res = json.loads(await tool.call(ctx, emoji="点赞", set=False))
        self.assertTrue(remove_res["ok"], remove_res)
        self.assertEqual(bot.calls[-1][1]["set"], False)
        event.stop_event()
        stopped = json.loads(await tool.call(ctx, emoji="点赞"))
        self.assertEqual(stopped["code"], "reaction_unavailable")
        self.assertEqual(len(bot.calls), 4)

    async def test_qq_emoji_reaction_rechecks_authorization_before_dispatch(self):
        event = _FakeEvent()
        authorize = AsyncMock(return_value=Outcome.failed("core_access_denied", "revoked reply access"))
        self.prepare_reaction(event, authorize=authorize)
        tool = QQEmojiReactTool(event)
        payload = json.loads(await tool.call(NS(context=NS(event=event)), emoji="赞"))
        self.assertEqual(payload["code"], "reaction_unavailable")
        authorize.assert_awaited_once()
        self.assertEqual(event.bot.calls, [])

    async def test_qq_emoji_react_tool_hides_on_non_onebot_and_handles_adapter_rejection(self):
        # Non-OneBot platform: injection is a clean no-op.
        tg_event = _FakeEvent(platform="telegram", bot=NS())
        tg_req = NS(func_tool=None, system_prompt="base")
        self.assertFalse(inject_qq_emoji_react_tool(tg_event, tg_req))
        self.assertIsNone(tg_req.func_tool)
        self.assertEqual(tg_req.system_prompt, "base")

        # Direct call on non-OneBot returns structured unsupported error.
        tg_tool = QQEmojiReactTool(tg_event)
        tg_res = json.loads(await tg_tool.call(NS(context=NS(event=tg_event)), emoji="赞"))
        self.assertFalse(tg_res["ok"])
        self.assertEqual(tg_res["code"], "platform_unsupported")

        # OneBot platform injects cleanly (idempotent) in group chats by default,
        # hides in private chats by default (allow_private=False), and respects private_tool_profile="none" when enabled.
        ob_event = _FakeEvent(platform="aiocqhttp", message_id=-2066291913)
        self.prepare_reaction(ob_event, channel="group")
        ob_req = NS(func_tool=None, system_prompt="base", extra_user_content_parts=[])
        self.assertTrue(inject_qq_emoji_react_tool(ob_event, ob_req))
        self.assertTrue(inject_qq_emoji_react_tool(ob_event, ob_req))
        tool_names = [t.name for t in ob_req.func_tool.tools]
        self.assertEqual(tool_names.count(QQ_EMOJI_REACT_TOOL_NAME), 1)

        priv_event = _FakeEvent(platform="aiocqhttp", message_id=-2066291914, umo="onebot_qq:FriendMessage:20001")
        self.prepare_reaction(priv_event, channel="private")
        priv_default_req = NS(func_tool=None, system_prompt="base")
        self.assertFalse(inject_qq_emoji_react_tool(priv_event, priv_default_req))
        self.assertIsNone(priv_default_req.func_tool)

        priv_optin_req = NS(func_tool=None, system_prompt="base")
        self.assertTrue(
            inject_qq_emoji_react_tool(priv_event, priv_optin_req, config={"qq_emoji_react": {"allow_private": True}})
        )
        priv_event.get_extra(CORE_REPLY_CONTEXT_EXTRA)["prepared"]["private_tool_profile"] = "none"
        none_req = NS(func_tool=None, system_prompt="base")
        self.assertFalse(
            inject_qq_emoji_react_tool(priv_event, none_req, config={"qq_emoji_react": {"allow_private": True}})
        )
        self.assertIsNone(none_req.func_tool)

        # Adapter returns explicit failure payload -> structured feedback.
        rej_bot = _FakeBot(response={"status": "failed", "retcode": 1200, "wording": "unsupported action"})
        rej_event = _FakeEvent(message_id=-2066291913, bot=rej_bot)
        self.prepare_reaction(rej_event)
        rej_tool = QQEmojiReactTool(rej_event)
        rej_res = json.loads(await rej_tool.call(NS(context=NS(event=rej_event)), emoji="爱心"))
        self.assertFalse(rej_res["ok"])
        self.assertEqual(rej_res["code"], "platform_rejected")
        self.assertEqual(rej_res["retcode"], 1200)

        # Adapter raises exception -> structured error + no retry on same target.
        err_bot = _FakeBot(fail=RuntimeError("adapter offline"))
        err_event = _FakeEvent(message_id=-2066291913, bot=err_bot)
        self.prepare_reaction(err_event)
        err_tool = QQEmojiReactTool(err_event)
        err_res = json.loads(await err_tool.call(NS(context=NS(event=err_event)), emoji="思考"))
        self.assertFalse(err_res["ok"])
        self.assertEqual(err_res["code"], "platform_error")
        retry_res = json.loads(await err_tool.call(NS(context=NS(event=err_event)), emoji="思考"))
        self.assertFalse(retry_res["ok"])
        self.assertEqual(retry_res["code"], "reaction_unconfirmed")
        self.assertEqual(len(err_bot.calls), 1)

    def test_helper_parsers(self):
        self.assertEqual(parse_onebot_message_id(-2066291913), -2066291913)
        self.assertEqual(parse_onebot_message_id("-2066291913"), -2066291913)
        self.assertEqual(parse_onebot_message_id("1249814034"), 1249814034)
        self.assertIsNone(parse_onebot_message_id(0))
        self.assertIsNone(parse_onebot_message_id("0"))
        self.assertIsNone(parse_onebot_message_id(True))
        self.assertIsNone(parse_onebot_message_id("abc"))

        self.assertEqual(resolve_qq_emoji("赞"), (76, "1"))
        self.assertEqual(resolve_qq_emoji("👍"), (76, "1"))
        self.assertEqual(resolve_qq_emoji("212"), (212, "1"))
        self.assertEqual(resolve_qq_emoji("128077"), (128077, "2"))
        self.assertEqual(resolve_qq_emoji("🥳"), (ord("🥳"), "2"))
        self.assertIsNone(resolve_qq_emoji("-1"))
        self.assertIsNone(resolve_qq_emoji("完全不认识的表情名"))


class MainRecallAndReactionHookTests(unittest.IsolatedAsyncioTestCase):
    async def test_main_agent_done_suppresses_history_only_for_recall_aborted_turns(self):
        from tests.test_main_no_reply import ENTRY

        plugin = ENTRY.PrivateCompanionV2StagingPlugin.__new__(ENTRY.PrivateCompanionV2StagingPlugin)
        plugin.staging = NS(session=None, now=lambda: datetime.now(timezone.utc))
        plugin._private_reply_followups = lambda: NS(finish=lambda _ev: None)
        plugin._observe_core_phase = lambda *_args, **_kwargs: None
        plugin._watch_empty_core_reply = lambda *_args, **_kwargs: None

        # Case 1: recall-aborted turn -> event stopped & req.conversation cleared.
        recalled_event = _FakeEvent(message_id=-2066291913)
        recalled_req = NS(conversation=NS(cid="cid-recalled"))
        recalled_runner = _FakeRunner(recalled_event, req=recalled_req)
        recalled_runner.request_stop()
        ENTRY.prepare_core_reply_event(
            recalled_event,
            {"channel": "group", "event_id": "-2066291913", "context": NS(scope=_make_scope())},
            authorize=AsyncMock(return_value=Outcome.success(True)),
        )
        recalled_state = recalled_event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
        recalled_state["_active_provider_request"] = recalled_req
        recalled_state["recall_aborted"] = True

        await plugin.observe_companion_core_agent_done(
            recalled_event, recalled_runner.run_context, NS(role="assistant", completion_text="[User aborted]")
        )
        self.assertTrue(recalled_event.is_stopped())
        self.assertIsNone(recalled_req.conversation)
        ENTRY.restore_core_reply_event(recalled_event)

        # Case 2: ordinary user /stop abort (NOT recall) -> req.conversation stays intact.
        normal_event = _FakeEvent(message_id=55555)
        normal_req = NS(conversation=NS(cid="cid-normal"))
        normal_runner = _FakeRunner(normal_event, req=normal_req)
        normal_runner.request_stop()
        ENTRY.prepare_core_reply_event(
            normal_event,
            {"channel": "group", "event_id": "55555", "context": NS(scope=_make_scope())},
            authorize=AsyncMock(return_value=Outcome.success(True)),
        )
        normal_event.get_extra(CORE_REPLY_CONTEXT_EXTRA)["_active_provider_request"] = normal_req

        await plugin.observe_companion_core_agent_done(
            normal_event, normal_runner.run_context, NS(role="assistant", completion_text="partial")
        )
        self.assertFalse(normal_event.is_stopped())
        self.assertIsNotNone(normal_req.conversation)
        ENTRY.restore_core_reply_event(normal_event)

    async def test_main_prepare_core_request_short_circuits_already_recall_aborted_event(self):
        import sys
        from tests.test_main_no_reply import ENTRY

        entry_core_reply = sys.modules[ENTRY.prepare_core_reply_event.__module__]
        plugin = ENTRY.PrivateCompanionV2StagingPlugin.__new__(ENTRY.PrivateCompanionV2StagingPlugin)
        plugin.staging = NS(
            session=None,
            now=lambda: datetime.now(timezone.utc),
            target_for_event=lambda _ev: None,
            authorize_core_reply=AsyncMock(side_effect=AssertionError("must not authorize after recall abort")),
        )
        plugin._adopt_core_reply_delivery = lambda _ev: None
        plugin._apply_private_follow_ups_to_request = lambda _ev, _req: None

        event = _FakeEvent(message_id=-2066291913)
        req = NS(contexts=[], conversation=NS(cid="cid-early"), func_tool=None, system_prompt="")
        ENTRY.prepare_core_reply_event(
            event,
            {"channel": "group", "event_id": "-2066291913", "context": NS(scope=_make_scope())},
            authorize=AsyncMock(return_value=Outcome.success(True)),
        )
        self.assertEqual(entry_core_reply.abort_active_core_reply(_make_recall("-2066291913"), "-2066291913"), 1)

        await plugin.prepare_companion_core_request(event, req)
        self.assertTrue(event.is_stopped())
        self.assertIsNone(req.conversation)
        plugin.staging.authorize_core_reply.assert_not_called()
        ENTRY.restore_core_reply_event(event)
        self.assertEqual(entry_core_reply.active_core_reply_count(), 0)

    async def test_all_suppressed_and_denied_paths_block_history_leak(self):
        import sys
        from tests.test_main_no_reply import ENTRY

        plugin = ENTRY.PrivateCompanionV2StagingPlugin.__new__(ENTRY.PrivateCompanionV2StagingPlugin)
        plugin.staging = NS(session=None, now=lambda: datetime.now(timezone.utc), target_for_event=lambda _ev: None)
        plugin._private_reply_followups = lambda: NS(finish=lambda _ev: None)
        plugin._observe_core_phase = lambda *_a, **_k: None
        plugin._watch_empty_core_reply = lambda *_a, **_k: None
        plugin._adopt_core_reply_delivery = lambda _ev: None
        plugin._apply_private_follow_ups_to_request = lambda _ev, _req: None
        plugin._record_no_reply = lambda *_a, **_k: None

        # 1. Request-phase denials (source_revoked, source_expired, delivery_lease_lost, role_changed)
        for code in ("source_revoked", "source_expired", "delivery_lease_lost", "role_changed"):
            with self.subTest(request_denial=code):
                ev = _FakeEvent(message_id=77001)
                req = NS(contexts=[], conversation=NS(cid=f"cid-{code}"), func_tool=None, system_prompt="")
                plugin.staging.authorize_core_reply = AsyncMock(return_value=Outcome.failed(code, f"denied: {code}"))
                ENTRY.prepare_core_reply_event(
                    ev,
                    {"channel": "group", "event_id": "77001", "context": NS(scope=_make_scope())},
                    authorize=AsyncMock(return_value=Outcome.success(True)),
                )
                await plugin.prepare_companion_core_request(ev, req)
                self.assertTrue(ev.is_stopped())
                self.assertIsNone(req.conversation)
                ENTRY.restore_core_reply_event(ev)

        # 2. Send-phase group_participation skip (sync & streaming) and _text_presentation_removed
        for streaming in (False, True):
            with self.subTest(group_skip_streaming=streaming):
                ev = _FakeEvent(message_id=77002, streaming=streaming)
                req = NS(conversation=NS(cid="cid-skip"))
                prepare_core_reply_event(
                    ev,
                    {"channel": "group", "event_id": "77002", "context": NS(scope=_make_scope())},
                    authorize=AsyncMock(return_value=Outcome.success(True)),
                )
                st = ev.get_extra(CORE_REPLY_CONTEXT_EXTRA)
                st["_active_provider_request"] = req
                st["group_participation"] = {"mode": "skip"}
                activate_core_reply_delivery_guard(ev)
                if streaming:
                    await ev.send_streaming("stream")
                else:
                    await ev.send(MessageChain([Plain("skipped")]))
                self.assertTrue(ev.is_stopped())
                self.assertIsNone(req.conversation)
                restore_core_reply_event(ev)

        # 3. Streaming non-silent send denial (e.g. delivery_lease_lost / role_changed)
        ev_stream_deny = _FakeEvent(message_id=77003, streaming=True)
        req_stream_deny = NS(conversation=NS(cid="cid-stream-deny"))
        prepare_core_reply_event(
            ev_stream_deny,
            {"channel": "private", "event_id": "77003", "context": NS(scope=_make_scope(kind=ScopeKind.PRIVATE))},
            authorize=AsyncMock(return_value=Outcome.failed("delivery_lease_lost", "lease lost")),
        )
        ev_stream_deny.get_extra(CORE_REPLY_CONTEXT_EXTRA)["_active_provider_request"] = req_stream_deny
        activate_core_reply_delivery_guard(ev_stream_deny)
        with self.assertRaises(TaskError):
            await ev_stream_deny.send_streaming("stream")
        self.assertTrue(ev_stream_deny.is_stopped())
        self.assertIsNone(req_stream_deny.conversation)
        restore_core_reply_event(ev_stream_deny)

        # 4. on_agent_done suppresses history for group skip, _text_presentation_removed, and denial_notified
        for label, patch_state in (
            ("group_skip", {"group_participation": {"mode": "skip"}}),
            ("text_removed", {"_text_presentation_removed": True}),
            ("denial_notified", {"denial_notified": True}),
        ):
            with self.subTest(agent_done=label):
                ev = _FakeEvent(message_id=77004)
                req = NS(conversation=NS(cid=f"cid-done-{label}"))
                runner = _FakeRunner(ev, req=req)
                ENTRY.prepare_core_reply_event(
                    ev,
                    {"channel": "group", "event_id": "77004", "context": NS(scope=_make_scope())},
                    authorize=AsyncMock(return_value=Outcome.success(True)),
                )
                st = ev.get_extra(CORE_REPLY_CONTEXT_EXTRA)
                st["_active_provider_request"] = req
                st.update(patch_state)
                await plugin.observe_companion_core_agent_done(
                    ev, runner.run_context, NS(role="assistant", completion_text="unsent"),
                )
                self.assertTrue(ev.is_stopped())
                self.assertIsNone(req.conversation)
                ENTRY.restore_core_reply_event(ev)

    async def test_negative_onebot_forward_id_passes_signed_int_to_get_forward_msg(self):
        from astrbot_host.core_reply_forwards import _fetch_forward_nodes

        calls: list[dict] = []

        async def call_action(action: str, **params):
            self.assertEqual(action, "get_forward_msg")
            calls.append(dict(params))
            # Simulate typed OneBot server that only accepts integer message_id/id.
            if isinstance(params.get("message_id"), int):
                return {"data": {"messages": [{"sender": {"nickname": "A"}, "content": "hi"}]}}
            return {"data": {"messages": []}}

        nodes = await _fetch_forward_nodes(
            call_action,
            "-2066291913",
            fetch_timeout=2.0,
            deadline=10.0,
            clock=lambda: 0.0,
        )
        self.assertIsNotNone(nodes)
        self.assertEqual(len(nodes), 1)
        self.assertIn({"message_id": -2066291913}, calls)

        # Zero must never emit integer 0 params.
        zero_calls: list[dict] = []

        async def call_action_zero(action: str, **params):
            zero_calls.append(dict(params))
            return {}

        await _fetch_forward_nodes(
            call_action_zero, "0", fetch_timeout=2.0, deadline=10.0, clock=lambda: 0.0,
        )
        self.assertEqual(zero_calls, [{"message_id": "0"}, {"id": "0"}])


class RecallExternalMemoryBridgeHookTests(unittest.IsolatedAsyncioTestCase):
    async def test_receive_notice_forwards_recall_to_optional_duck_typed_memory_withdraw_hook(self):
        from unittest.mock import patch
        from astrbot_host import recalls
        from companion_v2.adapters.astrbot.memory_owner import MemoryOwnerHandle
        from companion_v2.capabilities.ownership import (
            MemoryOwnership,
            REASON_EXTERNAL_ACTIVE,
            REASON_MODULE_ABSENT,
            RENDER_EXTERNAL,
            RENDER_SELF,
        )

        record = _make_recall("-2066291913", kind=ScopeKind.GROUP)
        notice_event = NS(
            unified_msg_origin="qq:GroupMessage:100001",
            message_obj=NS(raw_message={"post_type": "notice", "notice_type": "group_recall"}),
            message_str="",
        )
        controller = NS(
            _control_lock=asyncio.Lock(),
            context=object(),
            now=lambda: datetime.now(timezone.utc),
            session=NS(
                application=NS(
                    platform_recall=lambda _rec: Outcome.success({
                        "withdrawn_inputs": 1,
                        "revoked_quotes": 0,
                        "recalled_replies": 0,
                        "cancelled": 0,
                    }),
                )
            ),
        )

        # Case 1: Direct bridge handle exposing async withdraw_message(session_id, message_id).
        direct_calls: list[tuple[str, str]] = []

        class _DirectBridge:
            async def withdraw_message(self, session_id: str, message_id: str):
                direct_calls.append((session_id, message_id))
                return {"ok": True, "withdrawn": True}

        direct_owner = MemoryOwnerHandle(
            MemoryOwnership(owner=RENDER_EXTERNAL, reason=REASON_EXTERNAL_ACTIVE, provider="memory_companion"),
            _DirectBridge(),
        )
        with (
            patch.object(recalls, "capture_recall", return_value=record),
            patch.object(recalls, "read_memory_owner", return_value=direct_owner),
        ):
            outcome = await recalls.receive_notice(controller, notice_event)
        self.assertIsNone(outcome.failure)
        self.assertEqual(direct_calls, [("qq:GroupMessage:100001", "-2066291913")])

        # Case 2: MemoryProviderRegistration-like handle whose `.plugin` exposes withdraw_message.
        plugin_calls: list[tuple[str, str]] = []

        class _PluginWithWithdraw:
            async def withdraw_message(self, session_id: str, message_id: str):
                plugin_calls.append((session_id, message_id))
                return {"ok": True, "withdrawn": True}

        reg_owner = MemoryOwnerHandle(
            MemoryOwnership(owner=RENDER_EXTERNAL, reason=REASON_EXTERNAL_ACTIVE, provider="memory_companion"),
            NS(plugin=_PluginWithWithdraw()),
        )
        with (
            patch.object(recalls, "capture_recall", return_value=record),
            patch.object(recalls, "read_memory_owner", return_value=reg_owner),
        ):
            outcome = await recalls.receive_notice(controller, notice_event)
        self.assertIsNone(outcome.failure)
        self.assertEqual(plugin_calls, [("qq:GroupMessage:100001", "-2066291913")])

        # Case 3: Private recall without unified_msg_origin derives FriendMessage session id
        # and accepts a synchronous duck-typed withdraw_message hook.
        sync_calls: list[tuple[str, str]] = []
        private_record = _make_recall("900012", kind=ScopeKind.PRIVATE)
        private_event = NS(
            unified_msg_origin="   ",
            message_obj=NS(raw_message={"post_type": "notice", "notice_type": "friend_recall"}),
            message_str="",
        )

        class _SyncBridge:
            def withdraw_message(self, session_id: str, message_id: str):
                sync_calls.append((session_id, message_id))
                return True

        sync_owner = MemoryOwnerHandle(
            MemoryOwnership(owner=RENDER_EXTERNAL, reason=REASON_EXTERNAL_ACTIVE, provider="memory_companion"),
            _SyncBridge(),
        )
        with (
            patch.object(recalls, "capture_recall", return_value=private_record),
            patch.object(recalls, "read_memory_owner", return_value=sync_owner),
        ):
            outcome = await recalls.receive_notice(controller, private_event)
        self.assertIsNone(outcome.failure)
        self.assertEqual(
            sync_calls,
            [(f"{private_record.platform}:FriendMessage:{private_record.native_scope_id}", "900012")],
        )

        # Case 4: Bridge raises, times out, lacks hook (older plugin), or is absent -> recall still succeeds.
        class _BrokenBridge:
            async def withdraw_message(self, _session_id: str, _message_id: str):
                raise RuntimeError("bridge down")

        class _SlowBridge:
            async def withdraw_message(self, _session_id: str, _message_id: str):
                await asyncio.sleep(5)

        broken_owner = MemoryOwnerHandle(
            MemoryOwnership(owner=RENDER_EXTERNAL, reason=REASON_EXTERNAL_ACTIVE, provider="memory_companion"),
            _BrokenBridge(),
        )
        slow_owner = MemoryOwnerHandle(
            MemoryOwnership(owner=RENDER_EXTERNAL, reason=REASON_EXTERNAL_ACTIVE, provider="memory_companion"),
            _SlowBridge(),
        )
        legacy_owner = MemoryOwnerHandle(
            MemoryOwnership(owner=RENDER_EXTERNAL, reason=REASON_EXTERNAL_ACTIVE, provider="memory_companion"),
            NS(),
        )
        absent_owner = MemoryOwnerHandle(
            MemoryOwnership(owner=RENDER_SELF, reason=REASON_MODULE_ABSENT),
            None,
        )
        for owner in (broken_owner, slow_owner, legacy_owner, absent_owner):
            with (
                patch.object(recalls, "capture_recall", return_value=record),
                patch.object(recalls, "read_memory_owner", return_value=owner),
                patch.object(recalls, "_EXTERNAL_MEMORY_WITHDRAW_TIMEOUT_SECONDS", 0.02),
            ):
                outcome = await recalls.receive_notice(controller, notice_event)
            self.assertIsNone(outcome.failure)


if __name__ == "__main__":
    unittest.main()
