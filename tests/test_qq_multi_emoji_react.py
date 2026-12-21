# -*- coding: utf-8 -*-
"""Comprehensive tests for human-like unlimited QQ emoji reactions (qq_emoji_react)."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, patch

from astrbot_host.core_reply import CORE_REPLY_CONTEXT_EXTRA
from astrbot_host import qq_emoji_react as mod
from astrbot_host.qq_emoji_react import (
    ChannelUnsupportedCache,
    DEFAULT_ALLOW_PRIVATE,
    DEFAULT_GROUP_RATE_LIMIT_PER_MIN,
    DEFAULT_JITTER_MAX_SECONDS,
    DEFAULT_JITTER_MIN_SECONDS,
    DEFAULT_MAX_MESSAGES_PER_TURN,
    DEFAULT_MAX_PER_MESSAGE,
    DEFAULT_MAX_PER_TURN,
    DEFAULT_PACING_MAX_MS,
    DEFAULT_PACING_MIN_MS,
    GroupEmojiRateLimiter,
    QQEmojiReactTool,
    QQ_RETCODE_ALREADY_REACTED,
    QQ_RETCODE_EMOJI_LIMIT_REACHED,
    RECENT_GROUP_EXPOSED_MAX,
    RecentGroupMessageRegistry,
    inject_qq_emoji_react_tool,
    read_settings,
    resolve_qq_emoji,
)
from astrbot_host.search_catalog import build_search_catalog
from companion_v2.foundation.outcome import Outcome


class ActionFailed(Exception):
    """Test double matching aiocqhttp.exceptions.ActionFailed shape."""

    def __init__(self, message: str = "", *, info: dict | None = None):
        super().__init__(message)
        self.info = info or {}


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
        self._channel = channel
        self.message_str = text
        self.unified_msg_origin = (
            f"onebot_qq:GroupMessage:{group_id}"
            if channel == "group"
            else f"onebot_qq:FriendMessage:{sender_id}"
        )
        self.message_obj = NS(
            message_id=str(message_id),
            group_id=group_id if channel == "group" else "",
            type="GroupMessage" if channel == "group" else "FriendMessage",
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
        return self._channel == "private"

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
    def test_defaults_and_config_roundtrip_and_schema_search_catalog(self):
        # Verify locked user-approved unlimited defaults.
        self.assertEqual(DEFAULT_MAX_PER_TURN, 0)
        self.assertEqual(DEFAULT_MAX_PER_MESSAGE, 0)
        self.assertEqual(DEFAULT_MAX_MESSAGES_PER_TURN, 0)
        self.assertEqual(DEFAULT_GROUP_RATE_LIMIT_PER_MIN, 40)
        self.assertEqual(DEFAULT_PACING_MIN_MS, 220)
        self.assertEqual(DEFAULT_PACING_MAX_MS, 450)
        self.assertEqual(DEFAULT_JITTER_MIN_SECONDS, 0.22)
        self.assertEqual(DEFAULT_JITTER_MAX_SECONDS, 0.45)
        self.assertIs(DEFAULT_ALLOW_PRIVATE, False)
        self.assertEqual(RECENT_GROUP_EXPOSED_MAX, 24)

        defaults = read_settings()
        self.assertEqual(
            defaults,
            {
                "max_per_message": 0,
                "max_per_turn": 0,
                "max_messages_per_turn": 0,
                "group_rate_limit_per_min": 40,
                "pacing_min_ms": 220,
                "pacing_max_ms": 450,
                "allow_private": False,
            },
        )

        # Round-trip custom values, clamping, and min > max normalization.
        parsed = read_settings(
            {
                "qq_emoji_react": {
                    "max_per_turn": 120,
                    "max_per_message": 25,
                    "max_messages_per_turn": 15,
                    "group_rate_limit_per_min": 0,
                    "pacing_min_ms": 600,
                    "pacing_max_ms": 300,
                    "allow_private": True,
                }
            }
        )
        self.assertEqual(parsed["max_per_turn"], 120)
        self.assertEqual(parsed["max_per_message"], 25)
        self.assertEqual(parsed["max_messages_per_turn"], 15)
        self.assertEqual(parsed["group_rate_limit_per_min"], 0)
        self.assertEqual(parsed["pacing_min_ms"], 600)
        self.assertEqual(parsed["pacing_max_ms"], 600)
        self.assertIs(parsed["allow_private"], True)

        # Legacy prefixed keys still work seamlessly.
        legacy = read_settings(
            {
                "qq_emoji_react_max_per_turn": 9,
                "qq_emoji_react_group_rate_limit_per_min": 0,
                "qq_emoji_react_allow_private": True,
            }
        )
        self.assertEqual(legacy["max_per_turn"], 9)
        self.assertEqual(legacy["group_rate_limit_per_min"], 0)
        self.assertIs(legacy["allow_private"], True)

        # Verify _conf_schema.json matches approved defaults exactly.
        schema = json.loads((Path(__file__).resolve().parents[1] / "_conf_schema.json").read_text(encoding="utf-8-sig"))
        self.assertIn("qq_emoji_react", schema)
        items = schema["qq_emoji_react"]["items"]
        self.assertEqual(items["max_per_turn"]["default"], 0)
        self.assertEqual(items["max_per_message"]["default"], 0)
        self.assertEqual(items["max_messages_per_turn"]["default"], 0)
        self.assertEqual(items["group_rate_limit_per_min"]["default"], 40)
        self.assertEqual(items["pacing_min_ms"]["default"], 220)
        self.assertEqual(items["pacing_max_ms"]["default"], 450)
        self.assertIs(items["allow_private"]["default"], False)

        # Verify search_catalog.py exposes all 7 qq_emoji_react keys with rich Chinese aliases.
        catalog = build_search_catalog({"qq_emoji_react": {"allow_private": False}})
        by_path = {item["path"]: item for item in catalog["plugin_config"]}
        expected_fields = (
            "max_per_turn",
            "max_per_message",
            "max_messages_per_turn",
            "group_rate_limit_per_min",
            "pacing_min_ms",
            "pacing_max_ms",
            "allow_private",
        )
        all_aliases: set[str] = set()
        for field in expected_fields:
            path = f"qq_emoji_react.{field}"
            self.assertIn(path, by_path)
            self.assertTrue(by_path[path]["label"])
            self.assertTrue(by_path[path]["hint"])
            all_aliases.update(by_path[path].get("aliases", ()))
        for required_alias in ("贴表情", "表情上限", "qq_emoji_react", "私聊贴表情", "连贴间隔", "表情限频"):
            self.assertIn(required_alias, all_aliases)

    def test_unicode_emoji_resolution_and_expanded_alias_table(self):
        self.assertEqual(resolve_qq_emoji("爱心"), (66, "1"))
        self.assertEqual(resolve_qq_emoji("比心"), (319, "1"))
        self.assertEqual(resolve_qq_emoji("💖"), (ord("💖"), "2"))
        self.assertEqual(resolve_qq_emoji("💗"), (ord("💗"), "2"))
        self.assertEqual(resolve_qq_emoji("❤️"), (ord("❤"), "2"))
        self.assertEqual(resolve_qq_emoji("✨"), (ord("✨"), "2"))
        self.assertEqual(resolve_qq_emoji("🔥"), (ord("🔥"), "2"))
        self.assertEqual(resolve_qq_emoji("🫶"), (ord("🫶"), "2"))
        self.assertEqual(resolve_qq_emoji("🌟"), (ord("🌟"), "2"))
        # Verify expanded QQ & Unicode aliases easily yield 25+ distinct emojis.
        sample_25 = [
            "赞", "爱心", "比心", "笑哭", "微笑", "思考", "ok", "打勾", "疑问", "庆祝",
            "鼓掌", "玫瑰", "惊讶", "拥抱", "亲亲", "狗头", "崇拜", "害羞", "得意", "西瓜",
            "喵喵", "樱花", "彩虹", "皇冠", "💖",
        ]
        resolved_pairs = [resolve_qq_emoji(name) for name in sample_25]
        self.assertTrue(all(pair is not None for pair in resolved_pairs), resolved_pairs)
        self.assertEqual(len(set(resolved_pairs)), 25)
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
        # 3 natural jitter sleeps between 4 serial platform calls, all within [0.22, 0.45]s.
        self.assertEqual(len(sleeps), 3)
        for d in sleeps:
            self.assertGreaterEqual(d, DEFAULT_JITTER_MIN_SECONDS)
            self.assertLessEqual(d, DEFAULT_JITTER_MAX_SECONDS)
        self.assertIn("不要重复调用", payload["status_summary"])

    async def test_25_emoji_burst_hits_mock_65001_at_21_with_compact_summary_and_adaptive_jitter(self):
        applied_on_server = [0]

        def handler(_action, _params):
            if applied_on_server[0] >= 20:
                return {
                    "status": "failed",
                    "retcode": QQ_RETCODE_EMOJI_LIMIT_REACHED,
                    "wording": "65001 single message emoji limit reached",
                }
            applied_on_server[0] += 1
            return {"status": "ok", "retcode": 0}

        bot = _FakeBot(handler=handler)
        event = _FakeGroupEvent(bot, message_id=-144743999, group_id="90088")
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
        emojis_25 = [
            "赞", "爱心", "比心", "笑哭", "微笑", "思考", "ok", "打勾", "疑问", "庆祝",
            "鼓掌", "玫瑰", "惊讶", "拥抱", "亲亲", "狗头", "崇拜", "害羞", "得意", "西瓜",
            "喵喵", "樱花", "彩虹", "皇冠", "💖",
        ]
        raw = await tool.call(ctx, emojis=emojis_25)
        payload = json.loads(raw)

        # 20 applied, #21 hits 65001 -> early stop (#22..#25 never hit network), ok=True!
        self.assertTrue(payload["ok"], payload)
        self.assertTrue(payload["message_full_by_qq"])
        self.assertEqual(payload["counts"]["applied"], 20)
        self.assertEqual(payload["counts"]["failed"], 0)
        self.assertEqual(payload["skipped_after_limit_count"], 5)
        self.assertEqual(payload["counts"]["skipped_after_limit"], 5)
        self.assertEqual(len(bot.calls), 21)

        # Compact response: NO 20-error / 7KB JSON dump!
        self.assertEqual(len(payload["results"]), 20)
        self.assertTrue(all(item.get("ok") is True for item in payload["results"]))
        self.assertLess(len(raw.encode("utf-8")), 3000)
        self.assertIn("已贴上 20 个表情并达到 QQ 单条消息的表情位上限", payload["status_summary"])
        self.assertIn("不要重复调用", payload["status_summary"])

        # Jitter verification: 20 sleeps before calls #2..#21; early calls 220..450ms,
        # long bursts (>=10) gently back off above base floor.
        self.assertEqual(len(sleeps), 20)
        for early in sleeps[:9]:
            self.assertGreaterEqual(early, 0.22)
            self.assertLessEqual(early, 0.45)
        for burst in sleeps[9:]:
            self.assertGreaterEqual(burst, 0.28)
            self.assertLessEqual(burst, 0.60)

    async def test_batch_across_recent_12_verified_messages_and_whitelist_rejects_forged_ids(self):
        registry = RecentGroupMessageRegistry()
        bot = _FakeBot()
        event = _FakeGroupEvent(bot, message_id=-9000, group_id="90001")
        group_key = "group:onebot:10001:90001"
        # Record 28 historical messages; latest 24 are exposed in the turn note while older IDs stay out of the note.
        for idx in range(1, 29):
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
        self.assertIn("-9028", note_text)
        self.assertIn("-9006", note_text)  # within expanded 24-entry window!
        self.assertNotIn("-9001", note_text)  # oldest evicted beyond exposed 24!
        self.assertNotIn("-9028", req.system_prompt)  # zero KV-cache pollution!
        # Re-injecting with different message history leaves system_prompt byte-identical.
        registry.record(group_key, message_id=-9029, sender_id="u29", sender_name="Member29", snippet="newest")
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
                {"message_id": "-9029", "emoji": "赞"},
                {"message_id": "-9006", "emoji": "💖"},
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
        self.assertEqual(registry.evict_message(-9012), 1)
        recalled_res = json.loads(await tool.call(ctx, emoji="赞", message_id="-9012"))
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
        self.assertTrue(res_65001["message_full_by_qq"])
        self.assertEqual(res_65001["counts"]["applied"], 1)
        self.assertEqual(res_65001["skipped_after_limit_count"], 2)
        self.assertIn("65001", res_65001["status_summary"])
        # Verify -200's second emoji ('比心' 319) was NOT sent over the wire!
        sent_pairs = [(p["message_id"], p["emoji_id"]) for _, p in bot.calls]
        self.assertIn((-200, 76), sent_pairs)
        self.assertNotIn((-200, 319), sent_pairs)
        self.assertIn((-300, ord("✨")), sent_pairs)

    async def test_group_rate_limit_default_40_unlimited_0_and_compact_user_cap(self):
        now = [100.0]
        limiter = GroupEmojiRateLimiter(clock=lambda: now[0])

        # 1) Default group_rate_limit_per_min = 40 allows 40 calls in 60s and compresses excess cleanly.
        bot_default = _FakeBot()
        event_default = _FakeGroupEvent(bot_default, message_id=-500, group_id="90040")
        tool_default = QQEmojiReactTool(
            event_default,
            config={"qq_emoji_react": {"pacing_min_ms": 0, "pacing_max_ms": 0}},
            recent_registry=RecentGroupMessageRegistry(),
            rate_limiter=limiter,
            sleep_fn=AsyncMock(),
        )
        ctx_default = NS(context=NS(event=event_default))
        # Generate 44 distinct numeric Unicode emojis (0x1F600..0x1F62B).
        batch_44 = [str(0x1F600 + i) for i in range(44)]
        res_40 = json.loads(await tool_default.call(ctx_default, emojis=batch_44))
        self.assertTrue(res_40["ok"])
        self.assertEqual(res_40["counts"]["applied"], 40)
        self.assertEqual(res_40["skipped_after_limit_count"], 4)
        self.assertEqual(len(res_40["results"]), 40)
        self.assertIn("防风控限频", res_40["status_summary"])

        # Advancing 61s resets sliding window.
        now[0] = 161.0
        res_after = json.loads(await tool_default.call(ctx_default, emoji="✨"))
        self.assertTrue(res_after["ok"])
        self.assertEqual(res_after["status"], "applied")

        # 2) group_rate_limit_per_min = 0 disables rate limiting completely.
        bot_unlimited = _FakeBot()
        event_unlimited = _FakeGroupEvent(bot_unlimited, message_id=-501, group_id="90041")
        tool_unlimited = QQEmojiReactTool(
            event_unlimited,
            config={"qq_emoji_react": {"group_rate_limit_per_min": 0, "pacing_min_ms": 0, "pacing_max_ms": 0}},
            recent_registry=RecentGroupMessageRegistry(),
            rate_limiter=limiter,
            sleep_fn=AsyncMock(),
        )
        ctx_unlimited = NS(context=NS(event=event_unlimited))
        batch_45 = [str(0x1F600 + i) for i in range(45)]
        res_unlim = json.loads(await tool_unlimited.call(ctx_unlimited, emojis=batch_45))
        self.assertTrue(res_unlim["ok"])
        self.assertEqual(res_unlim["counts"]["applied"], 45)
        self.assertEqual(res_unlim["counts"]["skipped_after_limit"], 0)
        self.assertEqual(len(bot_unlimited.calls), 45)

        # 3) Explicit user-configured non-zero cap compresses excess into skipped_after_limit_count.
        bot_cap = _FakeBot()
        event_cap = _FakeGroupEvent(bot_cap, message_id=-502, group_id="90042")
        tool_cap = QQEmojiReactTool(
            event_cap,
            config={"qq_emoji_react": {"max_per_turn": 3, "pacing_min_ms": 0, "pacing_max_ms": 0}},
            recent_registry=RecentGroupMessageRegistry(),
            rate_limiter=limiter,
            sleep_fn=AsyncMock(),
        )
        ctx_cap = NS(context=NS(event=event_cap))
        res_cap = json.loads(await tool_cap.call(ctx_cap, emojis=["爱心", "比心", "💖", "✨", "🔥", "🎉", "赞"]))
        self.assertTrue(res_cap["ok"])
        self.assertEqual(res_cap["counts"]["applied"], 3)
        self.assertEqual(res_cap["skipped_after_limit_count"], 4)
        self.assertEqual(len(res_cap["results"]), 3)
        self.assertIn("本轮贴表情上限", res_cap["status_summary"])

    async def test_allow_private_false_default_and_unsupported_channel_cache_zero_warn(self):
        cache = ChannelUnsupportedCache()

        # 1) Default allow_private=False hides tool in private chat and returns unsupported_in_channel with 0 WARN.
        bot_priv = _FakeBot()
        priv_event = _FakeGroupEvent(bot_priv, message_id=-762566613, channel="private")
        req_priv = NS(func_tool=None, system_prompt="base", extra_user_content_parts=[])
        with patch.object(mod.logger, "warning") as mock_warn:
            self.assertFalse(inject_qq_emoji_react_tool(priv_event, req_priv, unsupported_cache=cache))
            self.assertIsNone(req_priv.func_tool)
            self.assertEqual(req_priv.system_prompt, "base")

            direct_tool = QQEmojiReactTool(priv_event, unsupported_cache=cache, sleep_fn=AsyncMock())
            res_priv = json.loads(await direct_tool.call(NS(context=NS(event=priv_event)), emoji="爱心"))
            self.assertFalse(res_priv["ok"])
            self.assertEqual(res_priv["code"], "unsupported_in_channel")
            self.assertEqual(bot_priv.calls, [])
            mock_warn.assert_not_called()

        # 2) When allow_private=True and adapter raises ActionFailed("not supported on private messages"):
        #    log INFO only (0 WARN!), cache unsupported flag, stop batch immediately, and skip future retries.
        def reject_private(_action, _params):
            raise ActionFailed(
                "ActionFailed(status='failed', retcode=1200, message='set_msg_emoji_like is not supported on private messages')"
            )

        bot_reject = _FakeBot(handler=reject_private)
        priv_event2 = _FakeGroupEvent(bot_reject, message_id=-762566614, channel="private")
        cfg_allow = {"qq_emoji_react": {"allow_private": True}}
        req_priv2 = NS(func_tool=None, system_prompt="base", extra_user_content_parts=[])
        self.assertTrue(inject_qq_emoji_react_tool(priv_event2, req_priv2, config=cfg_allow, unsupported_cache=cache))

        tool_priv2 = QQEmojiReactTool(
            priv_event2,
            config=cfg_allow,
            unsupported_cache=cache,
            sleep_fn=AsyncMock(),
        )
        with patch.object(mod.logger, "warning") as mock_warn, patch.object(mod.logger, "info") as mock_info:
            res_batch = json.loads(
                await tool_priv2.call(NS(context=NS(event=priv_event2)), emojis=["爱心", "比心", "💖"])
            )
            self.assertFalse(res_batch["ok"])
            self.assertEqual(res_batch["code"], "unsupported_in_channel")
            self.assertEqual(res_batch["skipped_after_limit_count"], 2)
            # Only 1 probe call was attempted; remaining 2 emojis stopped immediately.
            self.assertEqual(len(bot_reject.calls), 1)
            mock_warn.assert_not_called()
            mock_info.assert_called()

            # Cached capability prevents future injection AND prevents future network calls!
            req_priv3 = NS(func_tool=None, system_prompt="base", extra_user_content_parts=[])
            self.assertFalse(inject_qq_emoji_react_tool(priv_event2, req_priv3, config=cfg_allow, unsupported_cache=cache))
            res_cached = json.loads(await tool_priv2.call(NS(context=NS(event=priv_event2)), emoji="赞"))
            self.assertFalse(res_cached["ok"])
            self.assertEqual(res_cached["code"], "unsupported_in_channel")
            self.assertEqual(len(bot_reject.calls), 1)
            mock_warn.assert_not_called()

        # 3) Group chat on the SAME bot instance remains 100% unaffected!
        group_bot = _FakeBot(
            handler=lambda _a, params: {"status": "ok", "retcode": 0}
            if params["message_id"] == -888
            else reject_private(_a, params)
        )
        priv_same_bot = _FakeGroupEvent(group_bot, message_id=-777, channel="private")
        group_same_bot = _FakeGroupEvent(group_bot, message_id=-888, group_id="90099", channel="group")
        t_priv = QQEmojiReactTool(priv_same_bot, config=cfg_allow, unsupported_cache=cache, sleep_fn=AsyncMock())
        with patch.object(mod.logger, "warning") as mock_warn:
            r_p = json.loads(await t_priv.call(NS(context=NS(event=priv_same_bot)), emoji="赞"))
            self.assertEqual(r_p["code"], "unsupported_in_channel")
            mock_warn.assert_not_called()

        req_grp = NS(func_tool=None, system_prompt="base", extra_user_content_parts=[])
        self.assertTrue(inject_qq_emoji_react_tool(group_same_bot, req_grp, config=cfg_allow, unsupported_cache=cache))
        t_grp = QQEmojiReactTool(group_same_bot, config=cfg_allow, unsupported_cache=cache, sleep_fn=AsyncMock())
        r_g = json.loads(await t_grp.call(NS(context=NS(event=group_same_bot)), emoji="赞"))
        self.assertTrue(r_g["ok"], r_g)

    async def test_action_failed_65001_early_stops_on_21st_emoji_and_65002_idempotent_zero_warn(self):
        class _ActionFailedWithInfo(Exception):
            def __init__(self, info):
                self.info = dict(info)
                super().__init__(f"ActionFailed({info})")

        # Simulate SnowLuma/aiocqhttp raising ActionFailed on emoji #21 with OIDB 65001 wording
        applied_on_bubble = []

        def snowluma_handler(_action, params):
            if len(applied_on_bubble) >= 20:
                raise _ActionFailedWithInfo({
                    "retcode": 1200,
                    "wording": "OIDB error 65001 on 0x9082_1: 表情已达上限，无法添加新的表情",
                })
            applied_on_bubble.append(params["emoji_id"])
            return {"status": "ok", "retcode": 0}

        bot = _FakeBot(handler=snowluma_handler)
        event = _FakeGroupEvent(bot, message_id=1535517981, group_id="90088")
        tool = QQEmojiReactTool(
            event,
            config={"qq_emoji_react": {"pacing_min_ms": 0, "pacing_max_ms": 0}},
            recent_registry=RecentGroupMessageRegistry(),
            rate_limiter=GroupEmojiRateLimiter(),
            sleep_fn=AsyncMock(),
        )
        batch_26 = [str(0x1F600 + i) for i in range(26)]
        with patch.object(mod.logger, "warning") as mock_warn, patch.object(mod.logger, "info") as mock_info:
            res = json.loads(await tool.call(NS(context=NS(event=event)), emojis=batch_26))
            self.assertTrue(res["ok"], res)
            self.assertEqual(res["counts"]["applied"], 20)
            self.assertEqual(res["counts"]["failed"], 0)
            self.assertEqual(res["counts"]["skipped_after_limit"], 6)
            self.assertTrue(res["message_full_by_qq"])
            # Must stop immediately on emoji #21 — NEVER send #22..#26!
            self.assertEqual(len(bot.calls), 21)
            mock_warn.assert_not_called()
            mock_info.assert_called()

        # Also verify ActionFailed carrying 65002 is treated idempotently as already_applied with 0 WARN
        def already_handler(_action, _params):
            raise _ActionFailedWithInfo({
                "retcode": 1200,
                "wording": "OIDB error 65002: already reacted",
            })

        bot2 = _FakeBot(handler=already_handler)
        event2 = _FakeGroupEvent(bot2, message_id=1535517982, group_id="90088")
        tool2 = QQEmojiReactTool(
            event2,
            config={"qq_emoji_react": {"pacing_min_ms": 0, "pacing_max_ms": 0}},
            recent_registry=RecentGroupMessageRegistry(),
            rate_limiter=GroupEmojiRateLimiter(),
            sleep_fn=AsyncMock(),
        )
        with patch.object(mod.logger, "warning") as mock_warn:
            res2 = json.loads(await tool2.call(NS(context=NS(event=event2)), emoji="赞"))
            self.assertTrue(res2["ok"], res2)
            self.assertEqual(res2["counts"]["already_applied"], 1)
            self.assertEqual(res2["counts"]["failed"], 0)
            mock_warn.assert_not_called()

    async def test_pre_and_post_context_group_key_parity_across_platform_names(self):
        """Canonical group key stays identical before and after CORE_REPLY_CONTEXT_EXTRA regardless of adapter ID."""
        from astrbot_host.qq_emoji_react import _event_group_key
        from companion_v2.foundation.refs import ScopeKind, ScopeRef

        bot = _FakeBot()

        for platform_id in ("onebot_qq", "aiocqhttp", "napcat_primary"):
            with self.subTest(platform_id=platform_id):
                registry = RecentGroupMessageRegistry()
                ev_pre = _FakeGroupEvent(
                    bot,
                    message_id=-161890123,
                    group_id="90011",
                    sender_id="20003",
                    sender_name="成员C",
                    text="给这条消息贴几个表情",
                )
                ev_pre.message_obj.raw_message["self_id"] = 10001
                # Pre-context stage: CORE_REPLY_CONTEXT_EXTRA has not been attached yet.
                ev_pre._extras.pop(CORE_REPLY_CONTEXT_EXTRA, None)

                pre_key = _event_group_key(ev_pre)
                self.assertEqual(pre_key, "group:onebot:10001:90011")
                self.assertTrue(
                    registry.record(
                        pre_key,
                        message_id=-161890123,
                        sender_id="20003",
                        sender_name="成员C",
                        snippet="给这条消息贴几个表情",
                    )
                )

                # Post-context stage: leader event has CORE_REPLY_CONTEXT_EXTRA with adapter-specific scope.platform.
                ev_post = _FakeGroupEvent(
                    bot,
                    message_id=166183101,
                    group_id="90011",
                    sender_id="20001",
                    sender_name="成员A",
                    text="有点失望",
                )
                ev_post.message_obj.raw_message["self_id"] = 10001
                scope = ScopeRef(
                    installation_id="inst-test",
                    platform=platform_id,
                    bot_id="bot-test",
                    account_id="10001",
                    kind=ScopeKind.GROUP,
                    native_scope_id="90011",
                    conversation_id="conv-90011",
                    session_id="90011",
                )
                ev_post.get_extra(CORE_REPLY_CONTEXT_EXTRA)["prepared"]["context"] = NS(scope=scope)

                post_key = _event_group_key(ev_post)
                self.assertEqual(post_key, pre_key)

                note = registry.format_turn_note(ev_post)
                self.assertIn("-161890123", note)
                self.assertIn("成员C", note)

                tool = QQEmojiReactTool(
                    ev_post,
                    config={"qq_emoji_react": {"pacing_min_ms": 0, "pacing_max_ms": 0}},
                    recent_registry=registry,
                    rate_limiter=GroupEmojiRateLimiter(),
                    sleep_fn=AsyncMock(),
                )
                _, allowed = tool._allowed_message_ids()
                self.assertIn(-161890123, allowed)
                self.assertIn(166183101, allowed)

                res = json.loads(
                    await tool.call(
                        NS(context=NS(event=ev_post)),
                        message_id="-161890123",
                        emoji="赞",
                    )
                )
                self.assertTrue(res["ok"], res)
                self.assertEqual(res["message_id"], -161890123)

        # Private chat always resolves to empty group key both pre- and post-context.
        priv = _FakeGroupEvent(bot, message_id=-123, channel="private")
        self.assertEqual(_event_group_key(priv), "")
        priv._extras.pop(CORE_REPLY_CONTEXT_EXTRA, None)
        self.assertEqual(_event_group_key(priv), "")

    async def test_multitarget_batch_pins_slots_under_eviction_guards_omitted_mid_and_respects_recall(self):
        """Multi-target batches pin all active slots, block omitted message_id ambiguity, and evict recalled slots."""
        from astrbot_host.core_reply_followup_guard import GROUP_MULTITARGET_EXTRA
        from companion_v2.foundation.refs import ScopeKind, ScopeRef

        registry = RecentGroupMessageRegistry()
        bot = _FakeBot()
        ev = _FakeGroupEvent(
            bot,
            message_id=166183101,
            group_id="90012",
            sender_id="20001",
            sender_name="成员A",
            text="有点失望",
        )
        ev.message_obj.raw_message["self_id"] = 10001
        scope = ScopeRef(
            installation_id="inst-test",
            platform="onebot_qq",
            bot_id="bot-test",
            account_id="10001",
            kind=ScopeKind.GROUP,
            native_scope_id="90012",
            conversation_id="conv-90012",
            session_id="90012",
        )
        prepared = ev.get_extra(CORE_REPLY_CONTEXT_EXTRA)["prepared"]
        prepared["context"] = NS(scope=scope)
        prepared["surviving_event_ids"] = ("166183101", "166183199")

        # Flood registry with 20 intervening messages so older batch IDs are evicted from ring buffer.
        group_key = "group:onebot:10001:90012"
        for i in range(20):
            registry.record(
                group_key,
                message_id=200000 + i,
                sender_id=f"990{i}",
                sender_name=f"路人{i}",
                snippet=f"插话{i}",
            )

        slots = [
            {
                "slot": "1",
                "sender_id": "20001",
                "display_name": "成员A",
                "quote_msg_id": "166183101",
                "message_ids": ("166183101",),
                "quoted_message_ids": (),
                "text": "有点失望",
                "recalled": False,
            },
            {
                "slot": "2",
                "sender_id": "20002",
                "display_name": "成员B",
                "quote_msg_id": "68395493",
                "message_ids": ("-690660463", "68395493"),
                "quoted_message_ids": ("-990002",),
                "text": "那家伙是谁啊\n霸道",
                "recalled": False,
            },
            {
                "slot": "3",
                "sender_id": "20003",
                "display_name": "成员C",
                "quote_msg_id": "-161890123",
                "message_ids": ("-161890123",),
                "quoted_message_ids": ("-990003",),
                "text": "给这条消息贴几个表情",
                "recalled": False,
            },
        ]
        ev.set_extra(
            GROUP_MULTITARGET_EXTRA,
            {"slots": tuple(slots), "slot_map": {s["slot"]: s for s in slots}, "speaker_count": 3},
        )

        # 1. Zone-C turn note pins slot1/slot2/slot3 without mutating system_prompt.
        req_single = NS(func_tool=None, system_prompt="static-sys", extra_user_content_parts=[])
        self.assertTrue(inject_qq_emoji_react_tool(ev, req_single, recent_registry=registry))
        sys_prompt_with_batch = req_single.system_prompt
        self.assertNotIn("-161890123", sys_prompt_with_batch)
        self.assertNotIn("slot1:", sys_prompt_with_batch)

        note_text = req_single.extra_user_content_parts[0].text
        self.assertIn("slot1:166183101(成员A:有点失望)", note_text)
        self.assertIn("slot2:68395493(成员B:", note_text)
        self.assertIn("slot2:-690660463(成员B)", note_text)
        self.assertIn("slot3:-161890123(成员C:给这条消息贴几个表情)", note_text)
        self.assertIn("多目标批次请显式传入目标 slot 对应的 message_id", note_text)
        # Slot tokens appear ahead of intervening recent messages.
        self.assertLess(note_text.index("slot3:-161890123"), note_text.index("200019"))

        tool = QQEmojiReactTool(
            ev,
            config={"qq_emoji_react": {"pacing_min_ms": 0, "pacing_max_ms": 0}},
            recent_registry=registry,
            rate_limiter=GroupEmojiRateLimiter(),
            sleep_fn=AsyncMock(),
        )
        ctx = NS(context=NS(event=ev))

        # 2. Omitting message_id in a >=2 slot batch returns ambiguous_multitarget_message_id (0 network calls).
        for kwargs in ({"emoji": "赞"}, {"emojis": ["赞", "可爱", "✨"]}):
            ambig = json.loads(await tool.call(ctx, **kwargs))
            self.assertFalse(ambig["ok"], ambig)
            self.assertEqual(ambig["code"], "ambiguous_multitarget_message_id")
            self.assertEqual(
                [item["slot"] for item in ambig["active_slots"]],
                ["1", "2", "3"],
            )
            self.assertEqual(
                [item["message_id"] for item in ambig["active_slots"]],
                ["166183101", "68395493", "-161890123"],
            )
            self.assertEqual(bot.calls, [])

        # 3. Explicit message_id for Slot 3, folded Slot 2 message, Slot 3 quoted target, and surviving folded ID succeed.
        res_slot3 = json.loads(await tool.call(ctx, message_id="-161890123", emojis=["赞", "可爱", "✨", "🌟"]))
        self.assertTrue(res_slot3["ok"], res_slot3)
        self.assertEqual(res_slot3["counts"]["applied"], 4)
        self.assertTrue(all(params["message_id"] == -161890123 for _, params in bot.calls))

        res_folded = json.loads(await tool.call(ctx, message_id="-690660463", emoji="爱心"))
        self.assertTrue(res_folded["ok"], res_folded)
        res_quoted = json.loads(await tool.call(ctx, message_id="-990003", emoji="比心"))
        self.assertTrue(res_quoted["ok"], res_quoted)
        res_surviving = json.loads(await tool.call(ctx, message_id="166183199", emoji="ok"))
        self.assertTrue(res_surviving["ok"], res_surviving)

        # 4. Forged/cross-group ID remains rejected.
        forged = json.loads(await tool.call(ctx, message_id="-777777", emoji="赞"))
        self.assertFalse(forged["ok"])
        self.assertEqual(forged["code"], "message_out_of_scope")

        # 5. Mid-turn recall of Slot 3 immediately rejects Slot 3 and omits it from turn note.
        slots[2]["recalled"] = True
        recalled_res = json.loads(await tool.call(ctx, message_id="-161890123", emoji="🔥"))
        self.assertFalse(recalled_res["ok"])
        self.assertEqual(recalled_res["code"], "message_out_of_scope")
        updated_note = registry.format_turn_note(ev)
        self.assertNotIn("-161890123", updated_note)
        self.assertIn("slot1:166183101", updated_note)
        self.assertIn("slot2:68395493", updated_note)


if __name__ == "__main__":
    unittest.main()
