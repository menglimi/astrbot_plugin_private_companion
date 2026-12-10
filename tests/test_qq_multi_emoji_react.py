# -*- coding: utf-8 -*-
"""Comprehensive tests for multi-emoji & batch QQ bubble reactions (qq_emoji_react)."""

from __future__ import annotations

import json
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock

from astrbot_host.core_reply import CORE_REPLY_CONTEXT_EXTRA
from astrbot_host.qq_emoji_react import (
    DEFAULT_JITTER_MAX_SECONDS,
    DEFAULT_JITTER_MIN_SECONDS,
    DEFAULT_MAX_PER_TURN,
    GroupEmojiRateLimiter,
    QQEmojiReactTool,
    QQ_RETCODE_ALREADY_REACTED,
    QQ_RETCODE_EMOJI_LIMIT_REACHED,
    RecentGroupMessageRegistry,
    inject_qq_emoji_react_tool,
    resolve_qq_emoji,
)
from companion_v2.foundation.outcome import Outcome


class _FakeBot:
    def __init__(self, handler=None):
        self.calls: list[tuple[str, dict]] = []
        self._handler = handler

    async def call_action(self, action: str, **params):
        self.calls.append((action, params))
        if callable(self._handler):
            return self._handler(action, params)
        return {"status": "ok", "retcode": 0, "data": {"result": True}}


class _FakeGroupEvent:
    def __init__(
        self,
        bot,
        *,
        message_id: int = -144743365,
        group_id: str = "90001",
        sender_id: str = "20001",
        sender_name: str = "Alice",
        text: str = "来两个心",
        channel: str = "group",
    ):
        self.bot = bot
        self._platform = "aiocqhttp"
        self._stopped = False
        self._extras: dict = {}
        self.message_str = text
        self.unified_msg_origin = f"onebot_qq:GroupMessage:{group_id}"
        self.message_obj = NS(
            message_id=str(message_id),
            group_id=group_id,
            type="GroupMessage",
            sender=NS(user_id=sender_id, nickname=sender_name, card=""),
            raw_message={
                "message_id": message_id,
                "message_type": "group" if channel == "group" else "private",
                "group_id": int(group_id) if channel == "group" else 0,
                "self_id": 10001,
            },
        )
        prepared = {
            "channel": channel,
            "event_id": str(message_id),
            "native_input": NS(quotes=()),
            "group_tool_profile": "full",
            "private_tool_profile": "full",
        }
        self._extras[CORE_REPLY_CONTEXT_EXTRA] = {
            "prepared": prepared,
            "authorize": AsyncMock(return_value=Outcome.success(True)),
            "_require_authorization_result": lambda outcome: outcome.unwrap(),
        }

    def get_platform_name(self):
        return self._platform

    def get_group_id(self):
        return self.message_obj.group_id

    def is_private_chat(self):
        return False

    def is_stopped(self):
        return self._stopped

    def stop_event(self):
        self._stopped = True

    def get_extra(self, key=None, default=None):
        if key is None:
            return self._extras
        return self._extras.get(key, default)

    def set_extra(self, key, value):
        self._extras[key] = value


class QQMultiEmojiReactTests(unittest.IsolatedAsyncioTestCase):
    def test_unicode_emoji_resolution_supports_distinct_hearts_and_standard_emojis(self):
        self.assertEqual(resolve_qq_emoji("爱心"), (66, "1"))
        self.assertEqual(resolve_qq_emoji("比心"), (319, "1"))
        self.assertEqual(resolve_qq_emoji("💖"), (ord("💖"), "2"))
        self.assertEqual(resolve_qq_emoji("💗"), (ord("💗"), "2"))
        self.assertEqual(resolve_qq_emoji("❤️"), (ord("❤"), "2"))
        self.assertEqual(resolve_qq_emoji("✨"), (ord("✨"), "2"))
        self.assertEqual(resolve_qq_emoji("🔥"), (ord("🔥"), "2"))
        self.assertEqual(resolve_qq_emoji("🫶"), (ord("🫶"), "2"))
        self.assertEqual(resolve_qq_emoji("🌟"), (ord("🌟"), "2"))
        # Plain CJK characters must never be mistaken for Unicode emojis.
        self.assertIsNone(resolve_qq_emoji("心碎了"))
        self.assertIsNone(resolve_qq_emoji("好"))

    async def test_multi_distinct_emojis_on_single_message_with_jitter_and_dedup(self):
        bot = _FakeBot()
        event = _FakeGroupEvent(bot, message_id=-144743365)
        sleeps: list[float] = []

        async def record_sleep(delay: float):
            sleeps.append(delay)

        tool = QQEmojiReactTool(
            event,
            recent_registry=RecentGroupMessageRegistry(),
            rate_limiter=GroupEmojiRateLimiter(),
            sleep_fn=record_sleep,
        )
        ctx = NS(context=NS(event=event))

        # "来两个心" + sparkle, plus a duplicate '爱心' inside the same batch that auto-folds.
        raw = await tool.call(ctx, emojis=["爱心", "比心", "💖", "爱心", "✨"])
        payload = json.loads(raw)
        self.assertTrue(payload["ok"], payload)
        self.assertEqual(payload["counts"]["applied"], 4)
        self.assertEqual(payload["counts"]["failed"], 0)
        self.assertEqual(len(bot.calls), 4)
        self.assertEqual(
            [(p["emoji_id"], p["emoji_type"]) for _, p in bot.calls],
            [(66, "1"), (319, "1"), (ord("💖"), "2"), (ord("✨"), "2")],
        )
        # 3 natural jitter sleeps between 4 serial platform calls, all within [0.25, 0.45]s.
        self.assertEqual(len(sleeps), 3)
        for d in sleeps:
            self.assertGreaterEqual(d, DEFAULT_JITTER_MIN_SECONDS)
            self.assertLessEqual(d, DEFAULT_JITTER_MAX_SECONDS)
        self.assertIn("不要重复调用", payload["status_summary"])

    async def test_batch_across_recent_8_verified_messages_and_whitelist_rejects_forged_ids(self):
        registry = RecentGroupMessageRegistry()
        bot = _FakeBot()
        event = _FakeGroupEvent(bot, message_id=-9000, group_id="90001")
        group_key = "group:onebot:10001:90001"
        # Record 10 historical messages; only the latest 8 are exposed/whitelisted!
        for idx in range(1, 11):
            registry.record(
                group_key,
                message_id=-(9000 + idx),
                sender_id=f"u{idx}",
                sender_name=f"Member{idx}",
                snippet=f"msg-{idx}",
            )

        # Verify non-cached user-tail whitelist injection preserves system prompt KV-cache prefix.
        req = NS(func_tool=None, system_prompt="static-sys", extra_user_content_parts=[])
        self.assertTrue(inject_qq_emoji_react_tool(event, req, recent_registry=registry))
        sys_after_first = req.system_prompt
        self.assertEqual(len(req.extra_user_content_parts), 1)
        note_text = req.extra_user_content_parts[0].text
        self.assertTrue(getattr(req.extra_user_content_parts[0], "_no_save", False))
        self.assertIn("[近期可贴表情消息ID]", note_text)
        self.assertIn("-9010", note_text)
        self.assertNotIn("-9001", note_text)  # oldest evicted beyond recent 8!
        self.assertNotIn("-9010", req.system_prompt)  # zero KV-cache pollution!
        # Re-injecting with different message history leaves system_prompt byte-identical.
        registry.record(group_key, message_id=-9011, sender_id="u11", sender_name="Member11", snippet="newest")
        self.assertTrue(inject_qq_emoji_react_tool(event, req, recent_registry=registry))
        self.assertEqual(req.system_prompt, sys_after_first)
        self.assertEqual(len(req.extra_user_content_parts), 1)

        tool = QQEmojiReactTool(
            event,
            recent_registry=registry,
            rate_limiter=GroupEmojiRateLimiter(),
            sleep_fn=AsyncMock(),
        )
        ctx = NS(context=NS(event=event))
        raw = await tool.call(
            ctx,
            reactions=[
                {"message_id": "-9000", "emoji": "爱心"},
                {"message_id": "-9011", "emoji": "赞"},
                {"message_id": "-9010", "emoji": "💖"},
                {"message_id": "-777777", "emoji": "赞"},  # forged / cross-group ID!
            ],
        )
        payload = json.loads(raw)
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["counts"]["applied"], 3)
        self.assertEqual(payload["counts"]["failed"], 1)
        out_of_scope = [r for r in payload["results"] if r.get("code") == "message_out_of_scope"]
        self.assertEqual(len(out_of_scope), 1)
        self.assertEqual(out_of_scope[0]["message_id"], -777777)
        self.assertEqual(len(bot.calls), 3)

        # Recalling a message immediately evicts it from whitelist.
        self.assertEqual(registry.evict_message(-9009), 1)
        recalled_res = json.loads(await tool.call(ctx, emoji="赞", message_id="-9009"))
        self.assertFalse(recalled_res["ok"])
        self.assertEqual(recalled_res["code"], "message_out_of_scope")

    async def test_65002_idempotent_success_and_65001_graceful_skip_same_message(self):
        def handler(_action, params):
            if params["message_id"] == -100 and params["emoji_id"] == 66:
                return {"status": "failed", "retcode": QQ_RETCODE_ALREADY_REACTED, "wording": "65002 already liked"}
            if params["message_id"] == -200 and params["emoji_id"] == 76:
                return {"status": "failed", "retcode": QQ_RETCODE_EMOJI_LIMIT_REACHED, "wording": "65001 limit reached"}
            return {"status": "ok", "retcode": 0}

        registry = RecentGroupMessageRegistry()
        registry.record("group:onebot:10001:90001", message_id=-200, sender_id="u2", sender_name="Bob", snippet="hi")
        registry.record("group:onebot:10001:90001", message_id=-300, sender_id="u3", sender_name="Cara", snippet="hey")
        bot = _FakeBot(handler=handler)
        event = _FakeGroupEvent(bot, message_id=-100, group_id="90001")
        tool = QQEmojiReactTool(
            event,
            recent_registry=registry,
            rate_limiter=GroupEmojiRateLimiter(),
            sleep_fn=AsyncMock(),
        )
        ctx = NS(context=NS(event=event))

        # Single call hitting QQ 65002 returns ok=True idempotent success + clear status_summary!
        res_65002 = json.loads(await tool.call(ctx, emoji="爱心"))
        self.assertTrue(res_65002["ok"], res_65002)
        self.assertEqual(res_65002["status"], "already_applied")
        self.assertEqual(res_65002["retcode"], QQ_RETCODE_ALREADY_REACTED)
        self.assertIn("不要重复调用", res_65002["status_summary"])
        # Calling again hits local state without even calling platform!
        calls_before = len(bot.calls)
        res_repeat = json.loads(await tool.call(ctx, emoji="爱心"))
        self.assertTrue(res_repeat["ok"])
        self.assertEqual(res_repeat["status"], "already_applied")
        self.assertEqual(len(bot.calls), calls_before)

        # Batch hitting QQ 65001 on -200 skips remaining emoji on -200, but still applies to -300!
        res_65001 = json.loads(await tool.call(
            ctx,
            reactions=[
                {"message_id": "-200", "emoji": "赞"},
                {"message_id": "-200", "emoji": "比心"},  # skipped locally because -200 hit 65001
                {"message_id": "-300", "emoji": "✨"},     # still succeeds!
            ],
        ))
        self.assertTrue(res_65001["ok"])
        self.assertEqual(res_65001["counts"]["applied"], 1)
        self.assertEqual(res_65001["counts"]["failed"], 2)
        self.assertIn("65001", res_65001["status_summary"])
        # Verify -200's second emoji ('比心' 319) was NOT sent over the wire!
        sent_pairs = [(p["message_id"], p["emoji_id"]) for _, p in bot.calls]
        self.assertIn((-200, 76), sent_pairs)
        self.assertNotIn((-200, 319), sent_pairs)
        self.assertIn((-300, ord("✨")), sent_pairs)

    async def test_configurable_max_per_turn_and_group_rate_limit(self):
        bot = _FakeBot()
        event = _FakeGroupEvent(bot, message_id=-500, group_id="90002")
        now = [100.0]
        limiter = GroupEmojiRateLimiter(clock=lambda: now[0])

        # Default max per turn is 5.
        tool_default = QQEmojiReactTool(
            event,
            recent_registry=RecentGroupMessageRegistry(),
            rate_limiter=limiter,
            sleep_fn=AsyncMock(),
        )
        ctx = NS(context=NS(event=event))
        res_cap = json.loads(await tool_default.call(
            ctx,
            emojis=["爱心", "比心", "💖", "✨", "🔥", "🎉", "赞"],
        ))
        self.assertEqual(DEFAULT_MAX_PER_TURN, 5)
        self.assertEqual(res_cap["counts"]["applied"], 5)
        self.assertEqual(res_cap["counts"]["failed"], 2)
        self.assertIn("本轮贴表情上限", res_cap["status_summary"])

        # Per-group rate limit blocks excess calls within 60s and recovers after window passes.
        bot2 = _FakeBot()
        event2 = _FakeGroupEvent(bot2, message_id=-501, group_id="90003")
        tool_limited = QQEmojiReactTool(
            event2,
            config={"qq_emoji_react": {"qq_emoji_react_max_per_turn": 8, "qq_emoji_react_group_rate_limit_per_min": 2}},
            recent_registry=RecentGroupMessageRegistry(),
            rate_limiter=limiter,
            sleep_fn=AsyncMock(),
        )
        ctx2 = NS(context=NS(event=event2))
        res_rl = json.loads(await tool_limited.call(ctx2, emojis=["爱心", "比心", "💖"]))
        self.assertEqual(res_rl["counts"]["applied"], 2)
        self.assertEqual(res_rl["counts"]["failed"], 1)
        self.assertIn("防风控限频", res_rl["status_summary"])

        # Advance 61s -> sliding window resets and allows again!
        now[0] = 161.0
        res_after = json.loads(await tool_limited.call(ctx2, emoji="✨"))
        self.assertTrue(res_after["ok"])
        self.assertEqual(res_after["status"], "applied")


if __name__ == "__main__":
    unittest.main()
