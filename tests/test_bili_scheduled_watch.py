"""日程排到刷视频时段时，执行端能安静地挑一条看，失败也不炸日程。"""

from types import SimpleNamespace as NS
import unittest

from companion_v2.foundation.outcome import Outcome
from companion_v2.host.tick_offload import (
    _bili_watch_prior_allows_retry, _bili_watch_retryable,
    _bili_watch_service, _run_bili_watch,
)


class FakeService:
    def __init__(self, *, picked=("BV1fresh0002", 3), error=None, wants=True):
        self.watch_keyword = "科技"
        self.calls = []
        self._picked = picked
        self._error = error
        self._wants = wants

    async def wants_to_watch_now(self):
        self.calls.append(("pace",))
        return self._wants

    async def pick_next_videos(self, *, count=1, keyword="", pool_limit=0):
        self.calls.append(("pick", count))
        if self._error is not None:
            raise self._error
        return [{"bvid": self._picked[0], "_bucket": "pool"}]

    async def watch_video(self, bvid, *, source, task_context, bucket=""):
        self.calls.append(("watch", bvid, source, task_context, bucket))
        return {"record": NS(bvid=bvid)}


def routine_with(service):
    """生产装配的形状：``native_tool_port`` 是 Composite，真正的服务在 ``ports`` 里。

    这里刻意不给 Composite 加 ``service`` 方法——加了就等于把那个 bug 藏回去。
    """
    registry = ActiveRegistry(service)
    composite = NS(ports=(registry,))
    return NS(app=NS(native_tool_port=composite), context="task-context-1")


class ActiveRegistry:
    """原生 registry：只认 ``active_service``，与 ``native_extensions/__init__.py`` 同形。"""

    def __init__(self, service):
        self._service = service

    def active_service(self, name):
        return self._service if name == "bili" else None


class BiliScheduledWatchTests(unittest.IsolatedAsyncioTestCase):
    def test_service_lookup_returns_none_without_a_registry(self):
        self.assertIsNone(_bili_watch_service(NS(app=NS(native_tool_port=None))))
        # 生产装配是 Composite 套一层，没有 service 方法；必须沿 ports 找到 registry
        self.assertIsNotNone(_bili_watch_service(routine_with(FakeService())))
        # 未启动 / 已卸载的能力就是「没有」，不能拿到半死实例
        idle = NS(active_service=lambda name: None)
        self.assertIsNone(_bili_watch_service(
            NS(app=NS(native_tool_port=NS(ports=(idle,))))))
        self.assertIsNone(_bili_watch_service(NS(app=NS())))

    def test_service_lookup_resolves_bili(self):
        service = FakeService()
        self.assertIs(_bili_watch_service(routine_with(service)), service)

    async def test_scheduled_watch_picks_then_watches(self):
        service = FakeService()
        await _run_bili_watch(routine_with(service), {"id": "plan-1", "sequence": 1})
        self.assertEqual(service.calls[0], ("pace",))
        self.assertEqual(service.calls[1], ("pick", 1))
        self.assertEqual(service.calls[2][0], "watch")
        self.assertEqual(service.calls[2][1], "BV1fresh0002")
        self.assertEqual(service.calls[2][2], "proactive")
        self.assertEqual(service.calls[2][3], "task-context-1")

    async def test_she_can_say_not_now(self):
        service = FakeService(wants=False)
        await _run_bili_watch(routine_with(service), {"id": "plan-1", "sequence": 1})
        # 只说「不想刷」就该停住，不该再去挑视频
        self.assertEqual(service.calls, [("pace",)])

    async def test_missing_capability_is_silent(self):
        await _run_bili_watch(NS(app=NS(native_tool_port=None), context=None),
                              {"id": "plan-1", "sequence": 1})

    async def test_pace_runtime_error_is_a_retryable_worker_failure(self):
        service = FakeService()

        async def fail_pace():
            service.calls.append(("pace",))
            raise RuntimeError("temporary model failure")

        service.wants_to_watch_now = fail_pace
        with self.assertRaisesRegex(RuntimeError, "temporary model failure"):
            await _run_bili_watch(routine_with(service), {"id": "plan-1", "sequence": 1})
        # RoleLifeRuntime.launch 将未捕获异常映射为 life_execution_failed。
        self.assertTrue(_bili_watch_retryable(
            Outcome.failed("life_execution_failed", "routine stopped")))

    async def test_watch_runtime_error_is_a_retryable_worker_failure(self):
        service = FakeService()

        async def fail_watch(bvid, *, source, task_context, bucket=""):
            service.calls.append(("watch", bvid, source, task_context, bucket))
            raise RuntimeError("temporary watch failure")

        service.watch_video = fail_watch
        with self.assertRaisesRegex(RuntimeError, "temporary watch failure"):
            await _run_bili_watch(routine_with(service), {"id": "plan-1", "sequence": 1})
        self.assertTrue(_bili_watch_retryable(
            Outcome.failed("life_execution_failed", "routine stopped")))

    def test_retryable_failure_is_cleared_before_relaunch(self):
        routine = NS(results={
            "bili_watch:plan-1:1": Outcome.failed("life_execution_failed", "temporary"),
        })
        self.assertTrue(_bili_watch_prior_allows_retry(routine, "bili_watch:plan-1:1"))
        self.assertNotIn("bili_watch:plan-1:1", routine.results)

    def test_completed_and_nonretryable_results_are_not_retried(self):
        success = Outcome.success({"record": "done"})
        timeout = Outcome.failed("life_wake_timeout", "deadline elapsed")
        self.assertFalse(_bili_watch_retryable(success))
        self.assertFalse(_bili_watch_retryable(timeout))
        routine = NS(results={"done": success, "timeout": timeout})
        self.assertFalse(_bili_watch_prior_allows_retry(routine, "done"))
        self.assertFalse(_bili_watch_prior_allows_retry(routine, "timeout"))
        self.assertEqual(routine.results, {"done": success, "timeout": timeout})

    async def test_nothing_to_watch_is_silent(self):
        service = FakeService(error=LookupError("bili_nothing_to_watch"))
        await _run_bili_watch(routine_with(service), {"id": "plan-1", "sequence": 1})
        self.assertEqual([call[0] for call in service.calls], ["pace", "pick"])

    async def test_the_pick_carries_its_source_bucket(self):
        service = FakeService()
        await _run_bili_watch(routine_with(service), {"id": "plan-1", "sequence": 1})
        # 记录时要靠 bucket 算来源配额
        self.assertEqual(service.calls[2][4], "pool")
