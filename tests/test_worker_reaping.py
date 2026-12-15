"""Worker reaping fault isolation (from upstream test_worker_fault_isolation_and_windows_subproc.py)."""

from __future__ import annotations

import asyncio
import unittest

from tests import astrbot_data_root  # noqa: F401 - isolate AstrBot data path


class WorkerReapingTests(unittest.IsolatedAsyncioTestCase):
    async def test_reap_done_workers_pops_before_inspect_and_isolates_ordinary_errors(self):
        from companion_v2.foundation.worker_reaping import reap_done_workers

        async def ok_coro():
            return "good"

        async def boom_coro():
            raise RuntimeError("boom")

        async def cancel_coro():
            await asyncio.sleep(10)

        t_ok = asyncio.create_task(ok_coro())
        t_boom = asyncio.create_task(boom_coro())
        t_cancel = asyncio.create_task(cancel_coro())
        t_cancel.cancel()
        await asyncio.gather(t_ok, t_boom, t_cancel, return_exceptions=True)

        workers = {"ok": t_ok, "boom": t_boom, "cancel": t_cancel}
        results = {}
        errors = {}
        cancelled = []

        reaped = reap_done_workers(
            workers,
            on_result=lambda k, _w, r: results.__setitem__(k, r),
            on_error=lambda k, _w, e: errors.__setitem__(k, type(e).__name__),
            on_cancelled=lambda k, _w: cancelled.append(k),
            label="unit_test",
        )
        self.assertEqual(workers, {})
        self.assertEqual(results, {"ok": "good"})
        self.assertEqual(errors, {"boom": "RuntimeError"})
        self.assertEqual(cancelled, ["cancel"])
        self.assertEqual(len(reaped), 1)

    async def test_reap_done_workers_propagates_supervisor_fencing_after_popping_slot(self):
        from companion_v2.execution.models import TaskError
        from companion_v2.foundation.worker_reaping import reap_done_workers

        for code in ("supervisor_fenced", "supervisor_generation_conflict"):
            async def fenced(c=code):
                raise TaskError(c, "fenced")

            task = asyncio.create_task(fenced())
            await asyncio.gather(task, return_exceptions=True)
            workers = {"k1": task}
            with self.assertRaises(TaskError) as caught:
                reap_done_workers(workers, label="fencing_test")
            self.assertEqual(caught.exception.code, code)
            self.assertEqual(workers, {}, "slot must be popped even when fencing propagates")


if __name__ == "__main__":
    unittest.main()
