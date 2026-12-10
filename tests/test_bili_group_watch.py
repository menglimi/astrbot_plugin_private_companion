"""群聊里也旁听视频与链接：开关独立、额度独立、只认主人。

群里什么人都有，所以这块的默认值全是最保守的：开关默认关、额度默认 1、
只处理主人发的消息。这个文件守住这三条，以及「群聊不吃私聊额度」这个前提。
"""

import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS

from astrbot_host.native_extensions.bili.runtime import BiliRuntime


def _runtime(config, data_root):
    return BiliRuntime(NS(), config, data_root, None)


def _today():
    return datetime.now(timezone.utc).astimezone().date().isoformat()


class GroupGateTests(unittest.TestCase):
    """群聊两道闸：开关与额度。"""

    def setUp(self):
        self._root = TemporaryDirectory(prefix="bili-group-")
        self.addCleanup(self._root.cleanup)
        self.root = self._root.name

    def runtime(self, **config):
        base = {"enabled": True, "watch_shared_links": True,
                "watch_local_files": True}
        base.update(config)
        return _runtime(base, self.root)

    def _record(self, runtime, bvid, *, source="shared", hours_ago=0.0):
        records = runtime.records()
        stamp = datetime.now(timezone.utc) - timedelta(hours=hours_ago)
        records.record(bvid=bvid, title="标题", author="UP", duration_seconds=60,
                       local_day=stamp.astimezone().date().isoformat(),
                       source=source, note="摘要", watched_at=stamp)

    # ── 默认关 ────────────────────────────────────────────────────────

    def test_group_links_are_off_by_default(self):
        """watch_in_groups 没开时，群聊里的链接一条都不看。"""
        self.assertFalse(self.runtime().shared_link_allowed("BV1xx411c7mD",
                                                           from_group=True))

    def test_group_local_files_are_off_by_default(self):
        self.assertFalse(self.runtime().local_file_allowed(from_group=True))

    def test_private_link_still_works_when_group_is_off(self):
        """关的是群聊，私聊不受影响。"""
        self.assertTrue(self.runtime().shared_link_allowed("BV1xx411c7mD"))
        self.assertTrue(self.runtime().local_file_allowed())

    # ── 开了之后要看 ──────────────────────────────────────────────────

    def test_group_link_allowed_once_the_switch_is_on(self):
        runtime = self.runtime(watch_in_groups=True)
        self.assertTrue(runtime.shared_link_allowed("BV1xx411c7mD", from_group=True))

    def test_group_local_file_allowed_once_the_switch_is_on(self):
        runtime = self.runtime(watch_in_groups=True)
        self.assertTrue(runtime.local_file_allowed(from_group=True))

    # ── 额度独立 ──────────────────────────────────────────────────────

    def test_group_links_use_their_own_quota(self):
        """群聊额度用完不影响私聊。"""
        runtime = self.runtime(watch_in_groups=True, group_shared_link_daily_limit=1)
        self._record(runtime, "BVgroup00001", source="shared_group")
        self.assertFalse(runtime.shared_link_allowed("BV1xx411c7mD", from_group=True))
        self.assertTrue(runtime.shared_link_allowed("BV1xx411c7mD"))

    def test_private_links_do_not_eat_the_group_quota(self):
        """反过来也一样：私聊看了几条，群聊的额度还在。"""
        runtime = self.runtime(watch_in_groups=True, group_shared_link_daily_limit=1,
                               shared_link_daily_limit=1)
        self._record(runtime, "BVprivate0001", source="shared")
        self.assertFalse(runtime.shared_link_allowed("BV1xx411c7mD"))
        self.assertTrue(runtime.shared_link_allowed("BV1xx411c7mD", from_group=True))

    def test_group_local_files_use_their_own_quota(self):
        runtime = self.runtime(watch_in_groups=True, group_local_file_daily_limit=1)
        self._record(runtime, "local_group_1", source="local_group")
        self.assertFalse(runtime.local_file_allowed(from_group=True))
        self.assertTrue(runtime.local_file_allowed())

    def test_group_quota_defaults_to_one(self):
        """默认只给 1 条：群里的东西不是她想看的，顺带而已。"""
        runtime = self.runtime(watch_in_groups=True)
        self.assertEqual(runtime._group_shared_link_limit(), 1)
        self.assertEqual(runtime._group_local_file_limit(), 1)

    def test_zero_group_quota_means_none(self):
        """配 0 是「群里一条都不看」，不能退化成默认值。"""
        runtime = self.runtime(watch_in_groups=True, group_shared_link_daily_limit=0,
                               group_local_file_daily_limit=0)
        self.assertFalse(runtime.shared_link_allowed("BV1xx411c7mD", from_group=True))
        self.assertFalse(runtime.local_file_allowed(from_group=True))

    def test_bad_group_quota_falls_back(self):
        runtime = self.runtime(watch_in_groups=True,
                               group_shared_link_daily_limit="不是数字")
        self.assertEqual(runtime._group_shared_link_limit(), 1)

    # ── 总开关与私聊开关仍然管着群聊 ──────────────────────────────────

    def test_capability_master_switch_still_wins(self):
        runtime = self.runtime(watch_in_groups=True, enabled=False)
        self.assertFalse(runtime.shared_link_allowed("BV1xx411c7mD", from_group=True))

    def test_private_feature_switch_still_wins_for_groups(self):
        """「看她发来的 B 站链接」关着时，群聊也不看——群聊不是绕过它的后门。"""
        runtime = self.runtime(watch_in_groups=True, watch_shared_links=False)
        self.assertFalse(runtime.shared_link_allowed("BV1xx411c7mD", from_group=True))


class GroupSourceTests(unittest.IsolatedAsyncioTestCase):
    """群聊来的记录要带自己的记号，额度才分得开。"""

    async def asyncSetUp(self):
        self._root = TemporaryDirectory(prefix="bili-group-src-")
        self.addCleanup(self._root.cleanup)
        self.root = self._root.name

    def runtime(self, **config):
        base = {"enabled": True, "watch_shared_links": True,
                "watch_local_files": True, "watch_in_groups": True}
        base.update(config)
        return _runtime(base, self.root)

    async def test_shared_link_from_group_is_marked(self):
        runtime = self.runtime()
        runtime.watch_video = _fake_watch_video(runtime)
        await runtime.watch_shared_link("BV1xx411c7mD", from_group=True)
        self.assertEqual(runtime._seen_source, "shared_group")

    async def test_shared_link_from_private_keeps_the_old_mark(self):
        runtime = self.runtime()
        runtime.watch_video = _fake_watch_video(runtime)
        await runtime.watch_shared_link("BV1xx411c7mD")
        self.assertEqual(runtime._seen_source, "shared")


def _fake_watch_video(runtime):
    async def fake(bvid, *, source="search"):
        runtime._seen_source = source
        return None

    return fake


class GroupConfigTests(unittest.TestCase):
    """三个键必须真的落在 schema 与 defaults 里，否则界面能改、后端读不到。"""

    def setUp(self):
        self.base = (Path(__file__).resolve().parent.parent
                     / "astrbot_host/native_extensions/bili")

    def test_schema_and_defaults_agree(self):
        import json
        schema = json.loads((self.base / "settings-schema.json").read_text(encoding="utf-8"))
        defaults = json.loads((self.base / "settings-defaults.json").read_text(encoding="utf-8"))
        self.assertEqual(set(schema), set(defaults))

    def test_group_switch_is_declared_and_off(self):
        import json
        schema = json.loads((self.base / "settings-schema.json").read_text(encoding="utf-8"))
        field = schema.get("watch_in_groups")
        self.assertIsNotNone(field, "watch_in_groups 必须出现在 schema 里")
        self.assertEqual(field["type"], "bool")
        self.assertIs(field["default"], False)

    def test_group_quotas_are_declared_and_gated(self):
        import json
        schema = json.loads((self.base / "settings-schema.json").read_text(encoding="utf-8"))
        for key in ("group_shared_link_daily_limit", "group_local_file_daily_limit"):
            field = schema.get(key)
            self.assertIsNotNone(field, f"{key} 必须出现在 schema 里")
            self.assertEqual(field["type"], "int")
            self.assertEqual(field["default"], 1)
            # 群聊开关关着时这两项不该显示
            self.assertEqual(field["condition"], {"watch_in_groups": True})


if __name__ == "__main__":
    unittest.main()
