"""看别人发来的链接：开关、日限、冷却三层都要过。"""

from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
import unittest

from astrbot_host.native_extensions.bili.runtime import BiliRuntime


def _runtime(config, data_root):
    return BiliRuntime(NS(), config, data_root, None)


class SharedLinkGateTests(unittest.TestCase):
    def setUp(self):
        self._root = TemporaryDirectory(prefix="bili-shared-")
        self.addCleanup(self._root.cleanup)
        self.root = self._root.name

    def runtime(self, **config):
        base = {"enabled": True, "watch_shared_links": True}
        base.update(config)
        return _runtime(base, self.root)

    def _watch(self, runtime, bvid, *, hours_ago=0.0, source="shared"):
        records = runtime.records()
        day = datetime.now(timezone.utc).astimezone().date().isoformat()
        stamp = datetime.now(timezone.utc) - timedelta(hours=hours_ago)
        if hours_ago > 0 and stamp.astimezone().date().isoformat() != day:
            day = stamp.astimezone().date().isoformat()
        records.record(bvid=bvid, title="标题", author="UP", duration_seconds=60,
                       local_day=day, source=source, note="摘要", watched_at=stamp)

    def test_allows_a_fresh_link(self):
        self.assertTrue(self.runtime().shared_link_allowed("BV1xx411c7mD"))

    def test_refuses_when_the_capability_is_off(self):
        self.assertFalse(self.runtime(enabled=False).shared_link_allowed("BV1xx411c7mD"))

    def test_refuses_when_the_switch_is_off(self):
        self.assertFalse(
            self.runtime(watch_shared_links=False).shared_link_allowed("BV1xx411c7mD"))

    def test_refuses_the_same_link_within_the_cooldown(self):
        runtime = self.runtime()
        self._watch(runtime, "BV1xx411c7mD", hours_ago=1)
        self.assertFalse(runtime.shared_link_allowed("BV1xx411c7mD"))

    def test_allows_the_same_link_after_the_cooldown(self):
        runtime = self.runtime()
        self._watch(runtime, "BV1xx411c7mD", hours_ago=13)
        self.assertTrue(runtime.shared_link_allowed("BV1xx411c7mD"))

    def test_refuses_after_the_daily_limit(self):
        runtime = self.runtime()
        for index in range(3):
            self._watch(runtime, f"BV1shared{index:04d}", hours_ago=1)
        self.assertFalse(runtime.shared_link_allowed("BV1fresh0002"))

    def test_a_custom_daily_limit_is_honoured(self):
        runtime = self.runtime(shared_link_daily_limit=1)
        self._watch(runtime, "BV1shared0001", hours_ago=1)
        self.assertFalse(runtime.shared_link_allowed("BV1fresh0002"))

    def test_zero_limit_blocks_everything(self):
        runtime = self.runtime(shared_link_daily_limit=0)
        self.assertFalse(runtime.shared_link_allowed("BV1fresh0002"))

    def test_only_shared_source_counts_against_the_limit(self):
        runtime = self.runtime()
        for index in range(3):
            self._watch(runtime, f"BV1proact{index:04d}", hours_ago=1, source="proactive")
        # 主动刷的视频不占分享额度
        self.assertTrue(runtime.shared_link_allowed("BV1fresh0002"))

    def test_refuses_when_the_store_is_unreadable(self):
        runtime = self.runtime()
        runtime._records = NS(latest=lambda _bvid: None,
                              watched_on=lambda _day: (_ for _ in ()).throw(RuntimeError()))
        self.assertFalse(runtime.shared_link_allowed("BV1xx411c7mD"))


class LocalVideoGateTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self._root = TemporaryDirectory(prefix="bili-local-")
        self.addCleanup(self._root.cleanup)
        self.root = self._root.name
        self.runtime = BiliRuntime(NS(), {"enabled": True}, self.root, None)

    async def test_missing_file_is_refused(self):
        with self.assertRaises(LookupError) as caught:
            await self.runtime.analyze_local_video(str(Path(self.root) / "nope.mp4"))
        self.assertEqual(str(caught.exception), "bili_local_video_missing")

    async def test_a_directory_is_refused(self):
        with self.assertRaises(LookupError) as caught:
            await self.runtime.analyze_local_video(self.root)
        self.assertEqual(str(caught.exception), "bili_local_video_missing")

    async def test_unreadable_content_is_refused(self):
        # 分析返回「未取得可靠画面内容」时不该写进记录
        target = Path(self.root) / "clip.mp4"
        target.write_bytes(b"\x00" * 16)

        async def fake_vision(info):
            info["analysis_basis"] = "metadata"
            return ""

        self.runtime._host = NS(_analyze_video_with_vision=fake_vision)
        with self.assertRaises(LookupError) as caught:
            await self.runtime.analyze_local_video(str(target))
        self.assertEqual(str(caught.exception), "bili_local_video_unreadable")
        self.assertEqual(self.runtime.records().recent(days=1, limit=10), ())
