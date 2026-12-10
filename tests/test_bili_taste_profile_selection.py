"""兴趣画像参与挑视频：手填的意向要真的影响搜什么、怎么排。

画像与观看记录是两件事——记录是「看过什么」，画像是「打算多看点 / 少看点」。
这个文件只验证画像那一侧：填了要生效、没填不能改变原有行为、关掉开关要完全不参与。
"""

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock

from astrbot_host.native_extensions.bili.runtime import BiliRuntime
from companion_v2.bili import taste_profile


def _runtime(config=None, *, data_root="."):
    runtime = BiliRuntime(NS(), config or {}, data_root, None)
    # 记忆桥会往能力目录写外发件箱；这里不验证那条链路。
    runtime.record_watch_memory = AsyncMock(return_value=False)
    return runtime


def _write_profile(root, *, interests=(), dislikes=(), seeds=()):
    """按画像的真实落盘格式写一份，避免测试绕开 load_profile 的清洗逻辑。"""
    payload = {
        "interests": [{"topic": topic, "type": "theme", "weight": 0.8, "evidence": "测试"}
                      for topic in interests],
        "dislikes": [{"topic": topic, "type": "theme", "weight": 0.6, "evidence": "测试"}
                     for topic in dislikes],
        "explore_seeds": list(seeds),
    }
    taste_profile.save_profile(root, payload, source="manual")


class TasteProfileSelectionTests(unittest.TestCase):
    """画像怎么影响「搜什么」与「怎么排」。"""

    def setUp(self):
        self._tmp = TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    # ── 空画像：不能改变原有行为 ─────────────────────────────────────────

    def test_empty_profile_keeps_search_keywords_unchanged(self):
        """没填画像时，搜索词与「完全不读画像」时一样。

        这是「默认开启画像」的前提：空画像的 profile_prompt_block 是空串，
        三处调用点拿到空值就等于没接，行为必须与接入前逐字相同。
        """
        plain = _runtime({"enabled": True}, data_root=self.root)
        # 没有任何记录、没有画像：两侧都应该是空列表
        self.assertEqual(plain._search_keywords(), [])

    def test_empty_profile_yields_empty_prompt_block(self):
        self.assertEqual(taste_profile.profile_prompt_block(taste_profile.empty_profile()), "")

    # ── 有画像：要真的生效 ───────────────────────────────────────────────

    def test_interests_become_search_directions(self):
        """「多留意」的条目应该成为搜索方向，且排在其他来源前面。"""
        _write_profile(self.root, interests=["独立游戏开发幕后", "冷门语言学"])
        runtime = _runtime({"enabled": True}, data_root=self.root)
        words = runtime._search_keywords()
        self.assertIn("独立游戏开发幕后", words)
        self.assertIn("冷门语言学", words)
        # 手填的排最前：第一个词就是画像里的第一条
        self.assertEqual(words[0], "独立游戏开发幕后")

    def test_dislikes_are_excluded_from_search_directions(self):
        """「少看或不看」只做排除：它自己不该成为搜索方向。"""
        _write_profile(self.root, interests=["手工DIY教程"], dislikes=["标题党营销号"])
        runtime = _runtime({"enabled": True}, data_root=self.root)
        words = runtime._search_keywords()
        self.assertIn("手工DIY教程", words)
        self.assertNotIn("标题党营销号", words)

    def test_taste_index_merges_profile_into_liked_and_disliked(self):
        """画像要并进口味查表。

        ``ranking.build_index`` 的返回键是 ``interests`` / ``negative``（不是
        liked/disliked）——入参叫 liked/disliked，出参换了名字，这里按出参断言。
        """
        _write_profile(self.root, interests=["观星"], dislikes=["剧本化情感"])
        runtime = _runtime({"enabled": True}, data_root=self.root)
        index = runtime._taste_index()
        self.assertIn("观星", index["interests"])
        self.assertIn("剧本化情感", index["negative"])

    def test_explore_seeds_do_not_leak_into_search_directions(self):
        """探索种子是「故意试试」，不该被当成主要搜索方向抢位。"""
        _write_profile(self.root, interests=["观星"], seeds=["冷门语言学"])
        runtime = _runtime({"enabled": True}, data_root=self.root)
        words = runtime._search_keywords()
        self.assertNotIn("冷门语言学", words)

    # ── 开关：关掉就完全不参与 ───────────────────────────────────────────

    def test_disabled_switch_makes_profile_invisible(self):
        """关掉 taste_profile_enable 后，画像读出来必须是空画像。"""
        _write_profile(self.root, interests=["观星"], dislikes=["剧本化情感"])
        runtime = _runtime({"enabled": True, "taste_profile_enable": False},
                           data_root=self.root)
        profile = runtime._taste_profile()
        self.assertEqual(profile["interests"], [])
        self.assertEqual(profile["dislikes"], [])
        self.assertNotIn("观星", runtime._search_keywords())

    def test_switch_defaults_to_on(self):
        """没写这个键时按开启处理——空画像本身无害，不必让人先去开一个开关。"""
        _write_profile(self.root, interests=["观星"])
        runtime = _runtime({"enabled": True}, data_root=self.root)
        self.assertEqual([item["topic"] for item in runtime._taste_profile()["interests"]],
                         ["观星"])

    # ── 配置优先：显式写了搜索方向就不被画像覆盖 ─────────────────────────

    def test_explicit_watch_keyword_still_wins(self):
        """用户显式写了刷视频方向时，画像不抢位——那是最明确的指令。"""
        _write_profile(self.root, interests=["观星"])
        runtime = _runtime({"enabled": True, "watch_keyword": "纪录片"}, data_root=self.root)
        self.assertEqual(runtime._search_keywords(), ["纪录片"])

    # ── 读失败：不能阻断选片 ─────────────────────────────────────────────

    def test_corrupt_profile_file_does_not_break_selection(self):
        """画像文件写坏了只当没填，不能抛错挡住看视频。"""
        (self.root / taste_profile.PROFILE_FILE).write_text("{ 不是合法 json", encoding="utf-8")
        runtime = _runtime({"enabled": True}, data_root=self.root)
        self.assertEqual(runtime._taste_profile()["interests"], [])
        self.assertEqual(runtime._search_keywords(), [])


class TasteProfileConfigTests(unittest.TestCase):
    """schema 与 defaults 必须对得上，否则界面能改、保存却没地方落。"""

    def test_schema_and_defaults_agree(self):
        base = Path(__file__).resolve().parent.parent / "astrbot_host/native_extensions/bili"
        schema = json.loads((base / "settings-schema.json").read_text(encoding="utf-8"))
        defaults = json.loads((base / "settings-defaults.json").read_text(encoding="utf-8"))
        self.assertEqual(set(schema), set(defaults))

    def test_profile_switch_is_declared(self):
        base = Path(__file__).resolve().parent.parent / "astrbot_host/native_extensions/bili"
        schema = json.loads((base / "settings-schema.json").read_text(encoding="utf-8"))
        field = schema.get("taste_profile_enable")
        self.assertIsNotNone(field, "taste_profile_enable 必须出现在 schema 里")
        self.assertEqual(field["type"], "bool")
        self.assertIs(field["default"], True)


if __name__ == "__main__":
    unittest.main()
