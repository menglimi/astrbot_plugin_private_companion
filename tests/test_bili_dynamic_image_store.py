"""动态配图落盘：发出去的动态要留下那张图，以后页面才看得到。

以前的实现把图传给 B站 图床之后就删掉本地临时文件，`bili_dynamic_log.image_path`
永远是空的——所以历史动态里的图一张都显示不出来。这个文件守住三条：

- 发成功 → 图留在能力目录，路径记进台账；
- 没发出去 → 刚存的图要删掉，不留孤儿；
- 只留最近 N 张，超出的按时间删旧的。
"""

import os
import unittest
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
from types import SimpleNamespace
from unittest.mock import AsyncMock

from astrbot_host.native_extensions.bili.runtime import DYNAMIC_IMAGE_DIR, BiliRuntime


def _runtime(config=None, *, data_root="."):
    runtime = BiliRuntime(NS(), config or {}, data_root, None)
    runtime.record_watch_memory = AsyncMock(return_value=False)
    return runtime


PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 64


class StoreImageTests(unittest.TestCase):
    """落盘这一步本身。"""

    def setUp(self):
        self._tmp = TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.runtime = _runtime({"enabled": True}, data_root=self.root)

    def tearDown(self):
        self._tmp.cleanup()

    def test_stores_image_and_returns_relative_path(self):
        relative = self.runtime._store_dynamic_image(PNG, "image/png")
        self.assertTrue(relative.startswith(DYNAMIC_IMAGE_DIR + "/"))
        self.assertTrue(relative.endswith(".png"))
        # 存的是相对路径：整个能力目录搬走也不会失效
        self.assertTrue((self.root / relative).is_file())
        self.assertEqual((self.root / relative).read_bytes(), PNG)

    def test_suffix_follows_mime_type(self):
        for mime, suffix in (("image/jpeg", ".jpg"), ("image/webp", ".webp"),
                             ("image/gif", ".gif")):
            relative = self.runtime._store_dynamic_image(PNG, mime)
            self.assertTrue(relative.endswith(suffix), f"{mime} 应该存成 {suffix}")

    def test_unknown_mime_falls_back_to_png(self):
        self.assertTrue(self.runtime._store_dynamic_image(PNG, "image/tiff").endswith(".png"))

    def test_empty_content_stores_nothing(self):
        self.assertEqual(self.runtime._store_dynamic_image(b"", "image/png"), "")

    def test_each_call_gets_a_distinct_name(self):
        first = self.runtime._store_dynamic_image(PNG, "image/png")
        second = self.runtime._store_dynamic_image(PNG, "image/png")
        self.assertNotEqual(first, second)


class DiscardImageTests(unittest.TestCase):
    """没发出去时要能清干净。"""

    def setUp(self):
        self._tmp = TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.runtime = _runtime({"enabled": True}, data_root=self.root)

    def tearDown(self):
        self._tmp.cleanup()

    def test_discard_removes_the_file(self):
        relative = self.runtime._store_dynamic_image(PNG, "image/png")
        self.runtime._discard_dynamic_image(relative)
        self.assertFalse((self.root / relative).exists())

    def test_discard_tolerates_missing_file(self):
        # 已经是空串或文件早没了，都不能抛错
        self.runtime._discard_dynamic_image("")
        self.runtime._discard_dynamic_image(f"{DYNAMIC_IMAGE_DIR}/nope.png")


class PruneImageTests(unittest.TestCase):
    """保留策略。"""

    def setUp(self):
        self._tmp = TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def _make(self, count):
        """建 count 张图，并把 mtime 明确拉开。

        同一秒内创建的文件 mtime 可能完全相同，只按 mtime 排序就不稳定——
        测试要钉的是「留最新的 N 张」，不是文件系统的时间精度。
        """
        runtime = _runtime({"enabled": True}, data_root=self.root)
        paths = []
        for index in range(count):
            relative = runtime._store_dynamic_image(PNG, "image/png")
            paths.append(relative)
            stamp = 1_700_000_000 + index
            os.utime(self.root / relative, (stamp, stamp))
        return runtime, paths

    def test_keeps_only_the_newest(self):
        runtime, paths = self._make(5)
        runtime.config = {"enabled": True, "auto_dynamic_image_keep": 2}
        runtime._prune_dynamic_images()
        alive = [p for p in paths if (self.root / p).exists()]
        self.assertEqual(len(alive), 2)
        # 留下的是最后写的两张
        self.assertEqual(alive, paths[-2:])

    def test_zero_means_unlimited(self):
        runtime, paths = self._make(4)
        runtime.config = {"enabled": True, "auto_dynamic_image_keep": 0}
        runtime._prune_dynamic_images()
        self.assertEqual(sum(1 for p in paths if (self.root / p).exists()), 4)

    def test_missing_directory_is_not_an_error(self):
        runtime = _runtime({"enabled": True, "auto_dynamic_image_keep": 2},
                           data_root=self.root)
        runtime._prune_dynamic_images()  # 目录还不存在，不该抛

    def test_bad_value_falls_back_to_default(self):
        runtime, paths = self._make(3)
        runtime.config = {"enabled": True, "auto_dynamic_image_keep": "不是数字"}
        runtime._prune_dynamic_images()
        # 回落 20，3 张都留着
        self.assertEqual(sum(1 for p in paths if (self.root / p).exists()), 3)


class PostDynamicImageTests(unittest.IsolatedAsyncioTestCase):
    """发动态这条链路上，图该留的时候留、该删的时候删。"""

    async def asyncSetUp(self):
        self._tmp = TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.runtime = _runtime({"enabled": True, "enabled_write_actions": True},
                                data_root=self.root)

    async def asyncTearDown(self):
        self._tmp.cleanup()

    def _host(self, *, image_ok=True, post_ok=True, image_sent=True):
        """造一个宿主。

        ``_post_dynamic_with_image`` 的第三个参数 ``image_state`` 是「真实带图了没有」
        的回执：带图那条遇到「图被拒」会退回纯文字，返回值仍然是成功，所以不能
        拿返回值判断。这里照真实实现的样子写回 ``sent``。
        """
        host = SimpleNamespace()
        host._screen_write = lambda _kind: True
        host.last_write_refusal = ""
        host._note_write_result = lambda _kind, _code: None
        host._upload_dynamic_image = AsyncMock(
            return_value={"uri": "x"} if image_ok else None)

        async def fake_post_with_image(body, info, image_state=None):
            if image_state is not None:
                image_state["sent"] = bool(post_ok and image_sent)
            return post_ok

        host._post_dynamic_with_image = fake_post_with_image
        host._post_dynamic_text = AsyncMock(return_value=post_ok)
        self.runtime.ensure_host = lambda: host
        return host

    def _image(self):
        return NS(content=PNG, mime_type="image/png")

    def _files(self):
        folder = self.root / DYNAMIC_IMAGE_DIR
        return sorted(folder.glob("*.*")) if folder.is_dir() else []

    async def test_successful_post_keeps_the_image(self):
        self._host()
        result = await self.runtime.post_dynamic_text("今天天气不错", image=self._image())
        self.assertEqual(result["status"], "posted")
        self.assertEqual(len(self._files()), 1)
        row = self.runtime.records().dynamics_recent(limit=1)[0]
        self.assertTrue(row["image_path"].startswith(DYNAMIC_IMAGE_DIR + "/"))

    async def test_image_rejected_falls_back_to_text_and_drops_the_image(self):
        """图被 B站 拒了、退回纯文字：这张图没被用上，台账里也不该挂着它。

        1284 引入的 ``image_state`` 就是为了区分这种情况——返回值是成功，但没带图。
        """
        self._host(image_sent=False)
        result = await self.runtime.post_dynamic_text("今天天气不错", image=self._image())
        self.assertEqual(result["status"], "posted")
        self.assertEqual(self._files(), [])
        row = self.runtime.records().dynamics_recent(limit=1)[0]
        self.assertEqual(row["image_path"], "")
        self.assertEqual(row["image_count"], 0)

    async def test_failed_image_post_removes_the_image(self):
        self._host(post_ok=False)
        result = await self.runtime.post_dynamic_text("今天天气不错", image=self._image())
        self.assertEqual(result["status"], "failed")
        self.assertEqual(self._files(), [])

    async def test_image_upload_failure_falls_back_to_text_and_keeps_no_image(self):
        host = self._host(image_ok=False)
        result = await self.runtime.post_dynamic_text("今天天气不错", image=self._image())
        self.assertEqual(result["status"], "posted")
        # 退回纯文字：图没传上去，本地那份也不该留
        self.assertEqual(self._files(), [])
        host._post_dynamic_text.assert_awaited_once()
        row = self.runtime.records().dynamics_recent(limit=1)[0]
        self.assertEqual(row["image_path"], "")
        self.assertEqual(row["image_count"], 0)

    async def test_text_only_post_writes_no_image_path(self):
        self._host()
        await self.runtime.post_dynamic_text("今天天气不错")
        row = self.runtime.records().dynamics_recent(limit=1)[0]
        self.assertEqual(row["image_path"], "")
        self.assertEqual(self._files(), [])


class ConfigTests(unittest.TestCase):
    def test_keep_key_is_declared(self):
        import json
        base = Path(__file__).resolve().parent.parent / "astrbot_host/native_extensions/bili"
        schema = json.loads((base / "settings-schema.json").read_text(encoding="utf-8"))
        field = schema.get("auto_dynamic_image_keep")
        self.assertIsNotNone(field, "auto_dynamic_image_keep 必须出现在 schema 里")
        self.assertEqual(field["type"], "int")
        self.assertEqual(field["default"], 20)


if __name__ == "__main__":
    unittest.main()
