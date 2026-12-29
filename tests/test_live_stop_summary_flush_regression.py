"""Regression tests for async off-loop live stop summary flushing."""

from __future__ import annotations

import asyncio
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
import unittest

from astrbot_host.native_extensions.live.bilibili_live import LiveDanmakuEvent
from astrbot_host.native_extensions.live.runtime import LiveRuntime
from astrbot_host.native_extensions.live.state import LiveStateStore


class LiveStopSummaryFlushTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.temporary = TemporaryDirectory(prefix="v2-live-stop-flush-")
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.controller = NS(native_extensions=None, session=None, settings=None)
        self.context = NS(get_all_stars=lambda: ())
        self.config = {
            "auto_connect": False,
            "live_auto_register_min_events": 1,
            "live_afterglow_enabled": False,
            "bili_live_log_events": False,
            "twitch_live_log_events": False,
            "bilibili_ai_memory_integration_enabled": False,
        }
        self.live = LiveRuntime(self.context, self.config, self.root / "extensions" / "live", self.controller)
        self.addAsyncCleanup(self.live.terminate)

    async def test_stop_summary_cancels_debounce_and_flushes_off_loop_outside_lock(self):
        self.live._live_state_store._debounce_seconds = 30.0
        self.live._live_state_store.save()
        self.live._live_state_store.schedule_async_save(delay_seconds=30.0)
        pending = self.live._live_state_store._debounce_task
        self.assertIsNotNone(pending)

        lock = asyncio.Lock()
        self.live._live_state_store.owner._data_lock = lock
        original_flush = self.live._live_state_store.save_async
        observed_locked_during_flush = []

        async def spy_flush(*, force=False):
            observed_locked_during_flush.append(lock.locked())
            self.assertTrue(force)
            return await original_flush(force=force)

        self.live._live_state_store.save_async = spy_flush
        event = LiveDanmakuEvent("danmaku", "观众甲", "晚安啦", raw={"platform": "bili", "user_id": "101"})
        self.live._bili_session_events.append(event)

        await self.live._write_private_companion_live_summary(platform="bili")

        self.assertEqual(observed_locked_during_flush, [False])
        self.assertTrue(pending.cancelled() or pending.done())
        self.assertTrue(self.live._live_state_store.path.exists())
        reloaded = LiveStateStore(self.live).data["live_stream_companion"]["summaries"]
        self.assertEqual(len(reloaded), 1)
        self.assertEqual(list(self.live._bili_session_events), [])

    async def test_stop_summary_falls_back_when_custom_store_save_rejects_force_kwarg(self):
        saved_calls = []
        original_store = self.live._live_state_store

        class LegacyStore:
            def __init__(self, owner):
                self.owner = owner

            def refresh_profiles(self):
                return None

            def save(self):
                saved_calls.append("saved")

            async def flush_async(self):
                return None

        legacy_owner = NS(data={"bot_diaries": [], "live_stream_companion": {}}, _data_lock=asyncio.Lock())
        legacy_store = LegacyStore(legacy_owner)
        legacy_store.flush_async = None
        self.live._live_state_store = legacy_store
        self.addCleanup(setattr, self.live, "_live_state_store", original_store)
        self.live._bili_session_events.append(
            LiveDanmakuEvent("danmaku", "观众乙", "明天见", raw={"platform": "bili", "user_id": "102"})
        )

        await self.live._write_private_companion_live_summary(platform="bili")

        self.assertEqual(saved_calls, ["saved"])
        self.assertEqual(len(legacy_owner.data["live_stream_companion"]["summaries"]), 1)
        self.assertEqual(list(self.live._bili_session_events), [])


if __name__ == "__main__":
    unittest.main()
