"""看番：挑一部、找没看过的集、逐集评价，评分太低就停。

守的是三条：不重复看同一集、不为了「看完一部」硬撑、评价失败不编造分数。
"""

from datetime import datetime, timezone
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
import unittest

from astrbot_host.native_extensions.bili.runtime import BiliRuntime
from companion_v2.bili.provider import BANGUMI_FOLLOW, BANGUMI_TRENDING, BANGUMI_WATCH
from tests.test_bili_native_provider import VERSION, _request

NOW = datetime(2026, 12, 9, 12, 0, tzinfo=timezone.utc)


def detail(season_id=100, title="夜航船", episodes=None):
    eps = episodes if episodes is not None else [
        {"ep_id": 1001, "ep_index": "1", "long_title": "出港", "aid": 5001},
        {"ep_id": 1002, "ep_index": "2", "long_title": "雾", "aid": 5002},
    ]
    return {"season_id": season_id, "title": title, "episodes": eps}


class FakeHost:
    def __init__(self, *, episodes=None, watched=(), evaluation=None,
                 analysis="这一集讲了出港前的准备，镜头很慢。", follow=True,
                 trending=None, timeline=None, memory=None):
        self._detail = detail(episodes=episodes)
        self.watched = set(watched)
        self.evaluation = evaluation if evaluation is not None else {
            "score": 8, "review": "看完有点安静。", "comment": "这句好。",
            "mood": "平静", "want_continue": True}
        self.analysis = analysis
        self.follow_result = follow
        self.trending = trending if trending is not None else [
            {"season_id": 100, "title": "夜航船", "score": 9.1}]
        self.timeline = timeline if timeline is not None else []
        self.memory = memory if memory is not None else {}
        self.saved = []
        self.followed = []

    async def get_bangumi_detail(self, *, season_id=None, ep_id=None):
        return dict(self._detail) if season_id in (None, self._detail["season_id"]) else None

    def _get_watched_ep_ids(self, season_id):
        return set(self.watched)

    async def _get_bangumi_context_with_summary(self, season_id, title):
        return "前几集讲他们在港口等潮。"

    async def _analyze_bangumi_episode(self, season_info, ep_info):
        return self.analysis

    async def _evaluate_bangumi_episode(self, season_info, ep_info, analysis, context):
        return dict(self.evaluation)

    def _save_bangumi_episode_memory(self, **kwargs):
        self.saved.append(kwargs)

    def _load_bangumi_memory(self):
        return dict(self.memory)

    async def get_bangumi_trending(self, season_type=1, day=3):
        return list(self.trending) if season_type == 1 else []

    async def get_bangumi_timeline(self, day_before=0, day_after=6):
        return list(self.timeline)

    async def _follow_bangumi(self, season_id):
        self.followed.append(season_id)
        return self.follow_result

    def _screen_write(self, kind):
        return True

    def _note_write_result(self, kind, code):
        return None


class BangumiWatchTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self._dir = TemporaryDirectory(prefix="bili-bangumi-")
        self.addCleanup(self._dir.cleanup)

    def runtime(self, host, **config):
        base = {"enabled": True, "auto_interact_enabled": False}
        base.update(config)
        runtime = BiliRuntime(NS(), base, self._dir.name, None)
        runtime._host = host
        self.activities = []
        runtime.record_role_activity = lambda ctx, **kw: self.activities.append(kw) or NS(
            activity_id=kw["activity_id"])
        self.memories = []

        async def remember(entry, *, generated_text=""):
            self.memories.append((entry, generated_text))
            return True

        runtime.record_watch_memory = remember
        return runtime

    async def test_it_watches_the_first_episode_it_has_not_seen(self):
        host = FakeHost(watched=(1001,))
        runtime = self.runtime(host)
        result = await runtime.watch_bangumi(season_id=100, task_context=NS(key="c"))
        self.assertEqual(result["count"], 1)
        self.assertEqual(result["episodes"][0]["ep_id"], 1002)
        self.assertEqual(len(host.saved), 1)
        self.assertEqual(host.saved[0]["score"], 8)

    async def test_the_episode_becomes_part_of_her_life(self):
        host = FakeHost()
        runtime = self.runtime(host)
        await runtime.watch_bangumi(season_id=100, task_context=NS(key="c"))
        self.assertEqual(len(self.activities), 1)
        day = datetime.now(timezone.utc).astimezone().date().isoformat()
        self.assertEqual(self.activities[0]["activity_id"],
                         f"bili-bangumi:100:1001:{day}")
        self.assertIn("夜航船", self.activities[0]["title"])
        self.assertEqual(len(self.memories), 1)
        entry, generated = self.memories[0]
        self.assertEqual(entry["tname"], "番剧")
        self.assertEqual(entry["review"], "看完有点安静。")
        self.assertEqual(generated, "")

    async def test_a_finished_season_is_not_rewatched(self):
        host = FakeHost(watched=(1001, 1002))
        runtime = self.runtime(host)
        with self.assertRaises(LookupError) as caught:
            await runtime.watch_bangumi(season_id=100, task_context=NS(key="c"))
        self.assertEqual(str(caught.exception), "bili_bangumi_all_watched")

    async def test_a_low_score_stops_her_unless_she_wants_more(self):
        host = FakeHost(evaluation={"score": 4, "review": "无聊。", "mood": "无聊",
                                    "want_continue": False})
        runtime = self.runtime(host, bangumi_episode_count=2)
        result = await runtime.watch_bangumi(season_id=100, task_context=NS(key="c"))
        self.assertEqual(result["count"], 1)
        self.assertEqual(len(host.saved), 1)

    async def test_a_low_score_with_want_continue_keeps_going(self):
        host = FakeHost(evaluation={"score": 5, "review": "慢热。", "mood": "平静",
                                    "want_continue": True})
        runtime = self.runtime(host, bangumi_episode_count=2)
        result = await runtime.watch_bangumi(season_id=100, task_context=NS(key="c"))
        self.assertEqual(result["count"], 2)
        self.assertEqual(len(host.saved), 2)

    async def test_an_unreadable_episode_invents_no_score(self):
        host = FakeHost(analysis="")
        runtime = self.runtime(host)
        result = await runtime.watch_bangumi(season_id=100, task_context=NS(key="c"))
        self.assertEqual(result["episodes"][0]["status"], "unreadable")
        self.assertNotIn("score", result["episodes"][0])
        self.assertEqual(host.saved, [])
        self.assertEqual(self.activities, [])

    async def test_a_missing_season_is_a_named_error(self):
        host = FakeHost()
        runtime = self.runtime(host)
        with self.assertRaises(LookupError) as caught:
            await runtime.watch_bangumi(season_id=999, task_context=NS(key="c"))
        self.assertEqual(str(caught.exception), "bili_bangumi_unavailable")

    async def test_picking_prefers_what_she_is_already_following(self):
        host = FakeHost(memory={"100": {"episodes": [{"ep_id": 1001}]}})
        runtime = self.runtime(host)
        picked = await runtime.pick_bangumi()
        self.assertEqual(picked, 100)

    async def test_a_completed_season_is_not_picked_again(self):
        host = FakeHost(memory={"100": {"completed": True}})
        runtime = self.runtime(host)
        self.assertEqual(await runtime.pick_bangumi(), 0)

    async def test_trending_merges_both_charts(self):
        host = FakeHost()
        runtime = self.runtime(host)
        items = await runtime.bangumi_trending()
        self.assertEqual([item["season_id"] for item in items], [100])
        self.assertEqual(items[0]["score"], 9.1)

    async def test_an_empty_trending_is_reported(self):
        host = FakeHost(trending=[])
        runtime = self.runtime(host)
        with self.assertRaises(LookupError) as caught:
            await runtime.bangumi_trending()
        self.assertEqual(str(caught.exception), "bili_bangumi_trending_unavailable")

    async def test_following_a_season_touches_the_account(self):
        host = FakeHost()
        runtime = self.runtime(host)
        self.assertTrue(await runtime.follow_bangumi(100))
        self.assertEqual(host.followed, [100])


class BangumiActionTests(unittest.IsolatedAsyncioTestCase):
    """三个 action 的契约：副作用分级、参数校验、写动作要过闸门。"""

    def setUp(self):
        self._dir = TemporaryDirectory(prefix="bili-bangumi-action-")
        self.addCleanup(self._dir.cleanup)

    def provider(self, host, **config):
        base = {"enabled": True, "enabled_write_actions": True}
        base.update(config)
        runtime = BiliRuntime(NS(), base, self._dir.name, None)
        runtime._host = host
        runtime.record_role_activity = lambda ctx, **kw: NS(activity_id="x")
        return runtime.build_native(VERSION)

    async def call(self, provider, action, **arguments):
        request = _request(provider, action=action, arguments=arguments)
        return await provider.execute(request, before_dispatch=lambda: True)

    def test_the_three_actions_declare_the_right_effects(self):
        service = self.provider(FakeHost())
        effects = {tool["action"]: tool["side_effect"] for tool in service.manifest()["tools"]}
        self.assertEqual(effects[BANGUMI_TRENDING], "none")
        self.assertEqual(effects[BANGUMI_WATCH], "local")
        self.assertEqual(effects[BANGUMI_FOLLOW], "external_network")

    async def test_trending_returns_what_the_host_gave(self):
        service = self.provider(FakeHost())
        result = await self.call(service, BANGUMI_TRENDING, limit=10)
        self.assertEqual(result["result"]["count"], 1)

    async def test_watch_refuses_bad_arguments(self):
        service = self.provider(FakeHost())
        with self.assertRaises(Exception):
            await self.call(service, BANGUMI_WATCH, count=9)

    async def test_follow_needs_a_season(self):
        service = self.provider(FakeHost())
        with self.assertRaises(Exception):
            await self.call(service, BANGUMI_FOLLOW)

    async def test_follow_reports_a_refusal_as_not_committed(self):
        host = FakeHost(follow=False)
        service = self.provider(host)
        result = await self.call(service, BANGUMI_FOLLOW, season_id=100)
        self.assertEqual(result["state"], "failed")
        self.assertEqual(result["effect"], "not_committed")
