"""BiliBot 直播记忆联动：默认关、装插件才连上、探测失败不炸主链。

修复前的行为：``_get_bilibili_ai_bot_api`` 固定返回 None，而配置
``bilibili_ai_memory_integration_enabled`` 没有任何分支读取，于是界面写着
「默认开启」、状态面板永远停在「等待插件」，装了插件也连不上。
"""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock

from astrbot_host.native_extensions.live.bilibili_live import LiveDanmakuEvent
from astrbot_host.native_extensions.live.runtime import LiveRuntime

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "astrbot_host" / "native_extensions" / "live"


def memory_api(*, with_write=True, with_recall=True):
    api = NS(activity_overview=lambda *args: "")
    if with_write:
        api.record_live_event = AsyncMock(return_value={"ok": True})
    if with_recall:
        api.recall_user = AsyncMock(return_value={})
    return api


class BilibiliAiMemoryProbeTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.temporary = TemporaryDirectory(prefix="v2-live-bilibili-ai-")
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)

    def live(self, *, enabled, stars=None, has_getter=True, context=None):
        registry = dict(stars or {})
        if context is None:
            context = NS(get_all_stars=lambda: ())
            if has_getter:
                context.get_registered_star = lambda name: registry.get(name)
        controller = NS(native_extensions=None, session=None, settings=None)
        config = {"auto_connect": False, "bili_live_log_events": False,
                  "twitch_live_log_events": False,
                  "bilibili_ai_memory_integration_enabled": enabled}
        runtime = LiveRuntime(context, config, self.root / "extensions" / "live", controller)
        self.addAsyncCleanup(runtime.terminate)
        return runtime

    @staticmethod
    def event(text="下次想看月亮的故事", *, uid="42", username="同名观众"):
        return LiveDanmakuEvent("danmaku", username, text,
                                raw={"platform": "bili", "user_id": uid, "login": "viewer"})

    # ── 打包默认值 ──────────────────────────────────────────────

    def test_packaged_default_is_disabled(self):
        defaults = json.loads((PACKAGE / "settings-defaults.json").read_text(encoding="utf-8"))
        schema = json.loads((PACKAGE / "settings-schema.json").read_text(encoding="utf-8"))
        self.assertIs(defaults["bilibili_ai_memory_integration_enabled"], False)
        self.assertIs(schema["bilibili_ai_memory_integration_enabled"]["default"], False)

    # ── 开关 ────────────────────────────────────────────────────

    def test_disabled_switch_returns_none_even_when_plugin_present(self):
        runtime = self.live(enabled=False, stars={
            "astrbot_plugin_bilibili_ai_bot": NS(star_cls=NS(memory_api=memory_api()))})
        self.assertIsNone(runtime._get_bilibili_ai_bot_api())

    def test_enabled_and_plugin_present_returns_api(self):
        api = memory_api()
        runtime = self.live(enabled=True, stars={
            "astrbot_plugin_bilibili_ai_bot": NS(star_cls=NS(memory_api=api))})
        self.assertIs(runtime._get_bilibili_ai_bot_api(), api)

    def test_legacy_plugin_name_is_also_accepted(self):
        api = memory_api()
        runtime = self.live(enabled=True, stars={
            "astrbot_plugin_bilibili_bot": NS(star_cls=NS(memory_api=api))})
        self.assertIs(runtime._get_bilibili_ai_bot_api(), api)

    def test_inactive_plugin_is_ignored_even_when_it_keeps_an_instance(self):
        runtime = self.live(enabled=True, stars={
            "astrbot_plugin_bilibili_ai_bot": NS(activated=False, star_cls=NS(memory_api=memory_api()))})
        self.assertIsNone(runtime._get_bilibili_ai_bot_api())

    # ── 探测失败的四种形状 ───────────────────────────────────────

    def test_enabled_without_plugin_returns_none(self):
        self.assertIsNone(self.live(enabled=True)._get_bilibili_ai_bot_api())

    def test_plugin_without_memory_api_returns_none(self):
        runtime = self.live(enabled=True, stars={
            "astrbot_plugin_bilibili_ai_bot": NS(star_cls=NS(check_cookie=lambda: None))})
        self.assertIsNone(runtime._get_bilibili_ai_bot_api())

    def test_memory_api_without_record_live_event_returns_none(self):
        runtime = self.live(enabled=True, stars={
            "astrbot_plugin_bilibili_ai_bot": NS(star_cls=NS(memory_api=memory_api(with_write=False)))})
        self.assertIsNone(runtime._get_bilibili_ai_bot_api())

    def test_context_without_registered_star_getter_returns_none(self):
        context = NS(get_all_stars=lambda: ())
        runtime = self.live(enabled=True, context=context)
        self.assertIsNone(runtime._get_bilibili_ai_bot_api())

    def test_getter_exception_is_swallowed(self):
        context = NS(get_all_stars=lambda: ())
        context.get_registered_star = lambda name: (_ for _ in ()).throw(RuntimeError("boom"))
        runtime = self.live(enabled=True, context=context)
        self.assertIsNone(runtime._get_bilibili_ai_bot_api())

    # ── 写入路径受开关约束 ────────────────────────────────────────

    async def test_live_event_write_is_skipped_when_disabled(self):
        api = memory_api()
        runtime = self.live(enabled=False, stars={
            "astrbot_plugin_bilibili_ai_bot": NS(star_cls=NS(memory_api=api))})
        await runtime._record_bilibili_ai_live_event(self.event())
        api.record_live_event.assert_not_awaited()

    async def test_live_event_write_reaches_api_when_enabled(self):
        api = memory_api()
        runtime = self.live(enabled=True, stars={
            "astrbot_plugin_bilibili_ai_bot": NS(star_cls=NS(memory_api=api))})
        await runtime._record_bilibili_ai_live_event(self.event())
        api.record_live_event.assert_awaited_once()
        self.assertEqual(api.record_live_event.await_args.kwargs["user_id"], "42")

    async def test_bili_reply_only_recalls_live_scoped_memory_for_the_current_bili_uid(self):
        api = memory_api()
        api.recall_user.return_value = {
            "profile": {"facts": ["private profile fact"]},
            "memories": [{"text": "public live topic"}],
        }
        runtime = self.live(enabled=True, stars={
            "astrbot_plugin_bilibili_ai_bot": NS(star_cls=NS(memory_api=api))})
        event = self.event(uid="42")
        twitch = LiveDanmakuEvent("danmaku", event.username, "Twitch text",
                                  raw={"platform": "twitch", "user_id": "43"})
        context = await runtime._build_bili_live_auxiliary_context([event, twitch])
        api.recall_user.assert_awaited_once_with(
            "42", event.content, reader_scope="bili_live", memory_limit=3,
            video_limit=1, exclude_event_ids={event.event_id},
        )
        self.assertIn("public live topic", context)
        self.assertNotIn("private profile fact", context)


if __name__ == "__main__":
    unittest.main()
