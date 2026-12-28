"""回归：下播小结立即落盘，不再被 5s debounce 吞掉。"""

from __future__ import annotations

import asyncio
import contextlib
import importlib
import json
import logging
from pathlib import Path
import sys
import tempfile
import time
from types import ModuleType, SimpleNamespace as NS
import unittest


def _install_astrbot_stubs() -> None:
    """最小 astrbot 桩：本机测试环境缺 deprecated/sqlalchemy 时仍可导入直播扩展。"""

    class _Dummy:
        def __init__(self, *args, **kwargs):
            pass

        def __call__(self, *args, **kwargs):
            return _Dummy()

        def __getattr__(self, name):
            return _Dummy()

    def module(name, **attrs):
        created = ModuleType(name)
        created.__path__ = []
        for key, value in attrs.items():
            setattr(created, key, value)
        sys.modules[name] = created
        return created

    logger = logging.getLogger("astrbot")
    module("astrbot")
    module("astrbot.api", logger=logger, llm_tool=lambda *a, **k: (lambda fn: fn), AstrBotConfig=dict)
    module("astrbot.api.star", Context=object, Star=object)
    module("astrbot.api.event", filter=_Dummy(), AstrMessageEvent=object, MessageChain=object)
    module("astrbot.api.message_components", Plain=object, Record=object, At=object, Face=object, Image=object)
    module("astrbot.api.provider", ProviderRequest=object, Provider=object, LLMResponse=object,
           TokenUsage=object, ProviderResponseData=object)
    module("astrbot.core")
    module("astrbot.core.agent")
    module("astrbot.core.agent.message", AssistantMessageSegment=object, UserMessageSegment=object,
           ToolCallMessageSegment=object, TextPart=object)
    module("astrbot.core.platform")
    module("astrbot.core.platform.astrbot_message", AstrBotMessage=object, MessageMember=object,
           MessageType=object, PlatformMetadata=object)
    module("astrbot.core.platform.message_session", MessageSession=_Dummy())
    module("astrbot.core.platform.message_type", MessageType=object)
    module("astrbot.core.platform.platform_metadata", PlatformMetadata=object)
    module("astrbot.core.provider")
    module("astrbot.core.provider.entities", LLMResponse=object, TokenUsage=object)
    module("astrbot.core.star")
    module("astrbot.core.star.star_handler", EventType=object, star_handlers_registry=[])
    module("astrbot.core.utils")
    module("astrbot.core.utils.astrbot_path", get_astrbot_data_path=lambda: "/tmp",
           get_astrbot_root=lambda: "/tmp", get_astrbot_config_path=lambda: "/tmp")
    module("astrbot.core.db")
    module("astrbot.core.db.sqlite", SQLiteDatabase=object)
    module("astrbot.core.db.vec_db", VecDB=object)


def _import_live_modules():
    """优先用真实宿主 SDK；导入失败（环境缺依赖）时退回 astrbot 桩。"""
    try:
        return _load_live_modules()
    except ModuleNotFoundError:
        pass
    for name in list(sys.modules):
        if name == "astrbot" or name.startswith(("astrbot.", "astrbot_host.native_extensions.live")):
            sys.modules.pop(name, None)
    _install_astrbot_stubs()
    return _load_live_modules()


def _load_live_modules():
    runtime_mod = importlib.import_module("astrbot_host.native_extensions.live.runtime")
    state_mod = importlib.import_module("astrbot_host.native_extensions.live.state")
    bili_mod = importlib.import_module("astrbot_host.native_extensions.live.bilibili_live")
    activity_mod = importlib.import_module("astrbot_host.native_extensions.live.activity_methods")
    return runtime_mod, state_mod, bili_mod, activity_mod


_RUNTIME_MOD, _STATE_MOD, _BILI_MOD, _ACTIVITY_MOD = _import_live_modules()
LiveRuntime = _RUNTIME_MOD.LiveRuntime
LiveStateStore = _STATE_MOD.LiveStateStore
LiveDanmakuEvent = _BILI_MOD.LiveDanmakuEvent
LiveActivityMethods = _ACTIVITY_MOD.LiveActivityMethods


class LiveStopSummaryFlushRegressionTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="live-stop-flush-")
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        controller = NS(native_extensions=None, session=None, settings=None)
        context = NS(get_all_stars=lambda: ())
        config = {"auto_connect": False, "live_auto_register_min_events": 1,
                  "live_afterglow_enabled": False, "bili_live_log_events": False,
                  "twitch_live_log_events": False, "bilibili_ai_memory_integration_enabled": False}
        self.live = LiveRuntime(context, config, self.root / "extensions" / "live", controller)
        self.addAsyncCleanup(self.live.terminate)

    async def test_stop_summary_is_on_disk_immediately_without_manual_flush(self):
        event = LiveDanmakuEvent("danmaku", "同名观众", "下次想听夜航",
                                 raw={"platform": "twitch", "user_id": "42", "login": "viewer"})
        self.live._twitch_session_started_at = time.time() - 120
        self.live._twitch_session_id = "twitch-session"
        await self.live._on_twitch_live_event(event)
        store = self.live._live_state_store
        calls = []
        real_save = store.save

        def spy_save(*args, **kwargs):
            calls.append(dict(kwargs))
            return real_save(*args, **kwargs)

        store.save = spy_save
        await self.live._stop_twitch_live(log=False)
        self.assertTrue(calls, "停播路径必须调用 store.save")
        self.assertTrue(all(call.get("force") is True for call in calls), calls)
        persisted = LiveStateStore(self.live).data["live_stream_companion"]["platforms"]["twitch"]
        self.assertEqual(len(persisted["summaries"]), 1)
        self.assertEqual(persisted["summaries"][0]["platform"], "twitch")
        self.assertIn("Twitch", persisted["summaries"][0]["summary"])
        self.assertFalse(store._dirty)


class LiveSaveDebounceContractTests(unittest.IsolatedAsyncioTestCase):
    async def test_ordinary_save_is_still_debounced_not_forced(self):
        with tempfile.TemporaryDirectory(prefix="live-save-debounce-") as tmp:
            store = LiveStateStore(NS(controller=None, data_dir=tmp))
            store._debounce_seconds = 0.08
            store.data["daily_state"]["counter"] = 0
            store.save(force=True)
            store.data["daily_state"]["counter"] = 1
            try:
                store.save()
                immediate = json.loads(store.path.read_text(encoding="utf-8"))
                self.assertEqual(immediate["daily_state"]["counter"], 0)
                self.assertTrue(store._dirty)
                self.assertIsNotNone(store._debounce_task)
                deadline = time.monotonic() + 3.0
                persisted = immediate
                while time.monotonic() < deadline:
                    persisted = json.loads(store.path.read_text(encoding="utf-8"))
                    if persisted["daily_state"]["counter"] == 1:
                        break
                    await asyncio.sleep(0.02)
                self.assertEqual(persisted["daily_state"]["counter"], 1)
                self.assertFalse(store._dirty)
            finally:
                task = store._debounce_task
                if task is not None and not task.done():
                    task.cancel()
                    with contextlib.suppress(asyncio.CancelledError, Exception):
                        await task

    def test_save_private_companion_only_passes_force_when_requested(self):
        methods = LiveActivityMethods.__new__(LiveActivityMethods)

        class RecordingStore:
            def __init__(self):
                self.calls = []

            def save(self, **kwargs):
                self.calls.append(kwargs)

        recording = RecordingStore()
        methods._live_state_store = recording
        plugin = NS(_save_data_sync=lambda: None)
        methods._save_private_companion(plugin)
        methods._save_private_companion(plugin, persist_immediately=True)
        self.assertEqual(recording.calls, [{}, {"force": True}])


if __name__ == "__main__":
    unittest.main()
