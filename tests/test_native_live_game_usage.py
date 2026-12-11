"""Real Live/Game model call sites keep actual receipts on their own ledgers."""

import asyncio
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock

from tests import test_astrbot_staging_host as host_support
from astrbot.core.provider.entities import LLMResponse, TokenUsage
from astrbot_host.native_extensions.live.bilibili_live import LiveDanmakuEvent
from astrbot_host.native_extensions.live.runtime import LiveRuntime


class NativeLiveGameUsageTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        temporary = TemporaryDirectory(prefix="v2-live-game-usage-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.response = LLMResponse(role="assistant", completion_text="苹果",
                                    usage=TokenUsage(80, 20, 12))
        self.provider = NS(text_chat=AsyncMock(return_value=self.response),
                           meta=lambda: NS(id="actual-provider"))
        self.context = NS(get_using_provider=lambda *args: self.provider,
                          get_all_stars=lambda: (), send_message=AsyncMock())
        controller = NS(native_extensions=None, session=None, settings=None)
        self.live = LiveRuntime(self.context, {"auto_connect": False,
            "bili_live_auto_reply_mode": "direct", "bili_live_auto_reply_force_full_tts": False,
            "twitch_auto_reply_tts_enabled": False, "subtitle_enabled": False,
            "mouth_sync_enabled": False}, self.root / "extensions" / "live", controller)
        self.addAsyncCleanup(self.live.terminate)
        self.room = NS(session_id="qq:FriendMessage:200", game_type="gomoku", game=object())

    async def test_bili_and_twitch_direct_replies_record_actual_usage_and_flush_on_stop(self):
        self.live._get_bili_reply_session = AsyncMock(return_value=self.room.session_id)
        self.live._get_twitch_reply_session = AsyncMock(return_value=self.room.session_id)
        self.live._should_reply_to_bili_live_events_by_air = AsyncMock(return_value=(True, "fixture"))
        bili = LiveDanmakuEvent("danmaku", "观众A", "下次想听夜航", raw={"uid": 42})
        twitch = LiveDanmakuEvent("danmaku", "观众B", "下次想听银河", raw={"platform": "twitch", "user_id": "42"})
        await self.live._reply_to_bili_live_events([bili])
        self.assertTrue(await self.live._reply_to_twitch_live_events([twitch]))
        self.assertEqual(self.provider.text_chat.await_count, 2)
        self.assertEqual(self.context.send_message.await_count, 2)
        summary = self.live.token_usage.summary()
        self.assertEqual(summary["totals"]["reported_tokens"], 224)
        self.assertEqual(set(summary["by_task"]), {"live_bili_reply", "live_twitch_reply"})
        self.assertEqual(summary["by_provider"]["actual-provider"]["calls"], 2)
        self.assertEqual(summary["totals"]["cache_read_tokens"], 40)
        await self.live.terminate()
        saved = json.loads(self.live.token_usage.path.read_text(encoding="utf-8"))
        self.assertEqual(saved["totals"]["calls"], 2)
        self.assertNotIn(bili.content, self.live.token_usage.path.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
