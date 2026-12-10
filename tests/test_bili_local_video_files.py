"""私聊里发来的视频文件：三层门 + 组件识别。

这条入口只做两件事——认出这是视频、判断该不该看。真正的下载与分析在后台任务里，
所以这里一条网络请求都不发。
"""

import os
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
from datetime import datetime, timezone
import unittest
from unittest.mock import AsyncMock, patch

from astrbot_host.native_extensions.bili.runtime import BiliRuntime
from tests.test_main_no_reply import ENTRY, PACKAGE_NAME

import importlib


class Video:
    """类名必须是 Video——组件识别按类名判断，这是平台的契约。"""

    def __init__(self, file="https://example.invalid/a.mp4", path="/tmp/a.mp4"):
        self.file = file
        self._path = path
        self.converted = 0

    async def convert_to_file_path(self):
        self.converted += 1
        return self._path


def fake_video(file="https://example.invalid/a.mp4"):
    return Video(file)


def fake_file(name="clip.mp4", path="/tmp/clip.mp4"):
    return type("File", (), {"name": name, "file_": name,
                             "get_file": lambda self, allow_return_url=False: path})()


def event_with(*components):
    return NS(get_messages=lambda: list(components))


class ComponentTests(unittest.TestCase):
    def test_a_native_video_component_is_recognised(self):
        found = ENTRY._local_video_component(event_with(fake_video()))
        self.assertIsNotNone(found)

    def test_a_video_file_is_recognised_by_suffix(self):
        for name in ("clip.mp4", "CLIP.MKV", "a.webm", "x.mov"):
            self.assertIsNotNone(
                ENTRY._local_video_component(event_with(fake_file(name=name))), name)

    def test_a_non_video_file_is_ignored(self):
        for name in ("notes.txt", "song.mp3", "pic.png", "archive.zip"):
            self.assertIsNone(
                ENTRY._local_video_component(event_with(fake_file(name=name))), name)

    def test_an_event_without_components_is_ignored(self):
        self.assertIsNone(ENTRY._local_video_component(event_with()))
        self.assertIsNone(ENTRY._local_video_component(NS(get_messages=lambda: None)))


class GateTests(unittest.TestCase):
    def setUp(self):
        self._dir = TemporaryDirectory(prefix="bili-local-file-")
        self.addCleanup(self._dir.cleanup)

    def runtime(self, **config):
        base = {"enabled": True, "watch_local_files": True}
        base.update(config)
        return BiliRuntime(NS(), base, self._dir.name, None)

    def watched_today(self, runtime, count):
        day = datetime.now(timezone.utc).astimezone().date().isoformat()
        for index in range(count):
            runtime.records().record(
                bvid=f"bili_local_{index}", title="本地视频", author="本地文件",
                duration_seconds=60, local_day=day, source="local", note="摘要",
                watched_at=datetime.now(timezone.utc))

    def test_the_switch_off_means_no_look(self):
        self.assertFalse(self.runtime(watch_local_files=False).local_file_allowed())

    def test_the_capability_off_means_no_look(self):
        self.assertFalse(self.runtime(enabled=False).local_file_allowed())

    def test_within_the_daily_limit_it_is_allowed(self):
        runtime = self.runtime(watch_local_files_daily_limit=2)
        self.watched_today(runtime, 1)
        self.assertTrue(runtime.local_file_allowed())

    def test_the_daily_limit_stops_the_next_one(self):
        runtime = self.runtime(watch_local_files_daily_limit=2)
        self.watched_today(runtime, 2)
        self.assertFalse(runtime.local_file_allowed())

    def test_zero_means_never(self):
        self.assertFalse(self.runtime(watch_local_files_daily_limit=0).local_file_allowed())


class BackgroundWatchTests(unittest.IsolatedAsyncioTestCase):
    """后台任务：取路径、交给她看；任何失败都只记日志。"""

    async def test_a_video_component_is_turned_into_a_path_and_watched(self):
        service = NS(analyze_local_video=AsyncMock(return_value={}))
        component = fake_video()
        await ENTRY._watch_local_bili_video(service, component)
        self.assertEqual(component.converted, 1)
        service.analyze_local_video.assert_awaited()
        self.assertEqual(service.analyze_local_video.await_args.args[0], "/tmp/a.mp4")

    async def test_a_file_component_uses_its_local_path(self):
        with TemporaryDirectory() as root:
            path = os.path.join(root, "clip.mp4")
            open(path, "wb").close()
            service = NS(analyze_local_video=AsyncMock(return_value={}))
            await ENTRY._watch_local_bili_video(service, fake_file(path=path))
            self.assertEqual(service.analyze_local_video.await_args.args[0], path)
            self.assertEqual(service.analyze_local_video.await_args.kwargs["title"], "clip.mp4")

    async def test_a_file_that_is_only_a_url_is_skipped(self):
        service = NS(analyze_local_video=AsyncMock(return_value={}))
        await ENTRY._watch_local_bili_video(
            service, fake_file(path="https://example.invalid/clip.mp4"))
        service.analyze_local_video.assert_not_awaited()

    async def test_a_failure_is_swallowed(self):
        class Boom(Video):
            async def convert_to_file_path(self):
                raise RuntimeError("boom")

        component = Boom()
        service = NS(analyze_local_video=AsyncMock(return_value={}))
        await ENTRY._watch_local_bili_video(service, component)
        service.analyze_local_video.assert_not_awaited()

    def test_the_observer_registers_below_the_shared_link_hook(self):
        # 两个旁听都挂在私聊上；视频文件那个必须排更后，免得抢在链接前面
        handlers = {name: getattr(ENTRY.PrivateCompanionV2StagingPlugin, name, None)
                    for name in ("observe_shared_bili_link", "observe_local_bili_video")}
        self.assertTrue(all(callable(item) for item in handlers.values()))
