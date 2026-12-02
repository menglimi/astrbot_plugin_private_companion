"""Fair, live waiting for original background tasks; SQLite owns every slot.

Only callers still holding their original input may wait here. The queue never
reconstructs jobs, renews deadlines or retries an attempt after it has started.
"""

import asyncio
from time import monotonic

from companion_v2.foundation.outcome import Outcome
from .models import Lane, QUEUED, require, stamp


class BackgroundTaskQueue:
    def __init__(self, supervisor, *, interval=0.05):
        self.supervisor = supervisor
        self.interval = interval
        self._pending = {}
        self._next_poll = 0.0
        self._kinds = set()

    def register(self, kinds):
        if any(self.supervisor.registrations[kind].definition.lane is not Lane.BACKGROUND for kind in kinds):
            raise ValueError("only background owners may register for waiting")
        self._kinds.update(kinds)

    def recover(self, *, limit=32):
        """Retire never-started background jobs orphaned by a previous generation or expired deadline.

        Sweeps all background ``created`` tasks with ``attempt_no = 0`` regardless of
        whether their kind registered with this waiter (for example ``memory.reflect``
        or ``proactive.judge``), while preserving foreground tasks and unexpired
        durable ``background_deliveries`` that the delivery coordinator resumes
        across restarts.
        """
        if type(limit) is not int or not 1 <= limit <= 100:
            raise ValueError("recovery requires a bounded page")
        generation = require(self.supervisor.check_generation())
        now_stamp = stamp(self.supervisor._now())
        with self.supervisor.runtime.transaction() as connection:
            has_deliveries = connection.execute(
                "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'background_deliveries'"
            ).fetchone() is not None
            if has_deliveries:
                rows = connection.execute(
                    """SELECT t.task_id, t.deadline_at FROM execution_tasks t
                       WHERE t.lane = ? AND t.state = 'created' AND t.attempt_no = 0
                         AND (t.generation < ? OR t.deadline_at <= ?)
                         AND NOT (
                             t.deadline_at > ?
                             AND EXISTS (
                                 SELECT 1 FROM background_deliveries d
                                 WHERE d.task_id = t.task_id AND d.state = 'pending'
                             )
                         )
                       ORDER BY t.task_id LIMIT ?""",
                    (Lane.BACKGROUND.value, generation, now_stamp, now_stamp, limit),
                ).fetchall()
            else:
                rows = connection.execute(
                    """SELECT t.task_id, t.deadline_at FROM execution_tasks t
                       WHERE t.lane = ? AND t.state = 'created' AND t.attempt_no = 0
                         AND (t.generation < ? OR t.deadline_at <= ?)
                       ORDER BY t.task_id LIMIT ?""",
                    (Lane.BACKGROUND.value, generation, now_stamp, limit),
                ).fetchall()
            for row in rows:
                reason = "owner_expired" if row["deadline_at"] <= now_stamp else "owner_unavailable"
                require(self.supervisor.discard_queued(row["task_id"], reason=reason))
        return tuple(row["task_id"] for row in rows)

    def _advance(self):
        if monotonic() < self._next_poll:
            return
        self._next_poll = monotonic() + self.interval
        # Insertion order gives older eligible work first refusal. A blocked
        # kind/scope does not prevent other eligible kinds from using a slot.
        for task_id, (context, future) in tuple(self._pending.items()):
            if future.done():
                continue
            result = self.supervisor.claim_task(context, task_id)
            if result.failure or result.unwrap().claim is not None:
                future.set_result(result)
                continue
            current = self.supervisor.read(context, task_id)
            if current.failure:
                future.set_result(current)
            elif current.unwrap().state not in QUEUED:
                future.set_result(result)

    @staticmethod
    def _settled(future):
        return future.result() if future.done() and not future.cancelled() else None

    def _retire(self, task_id, future, *, interrupted):
        """Release a queue reservation this waiter will never honour.

        The caller's prepared inputs die with the invocation that submitted them,
        so the reservation cannot be served later. Keep the actual cause: a
        resolved refusal keeps its own code, and an interrupted wait names its own
        condition, instead of relabelling every case as a generic owner shutdown.
        """
        settled = self._settled(future)
        claim = settled.unwrap().claim if settled is not None and settled.is_success else None
        if claim is not None:
            # Another waiter allocated our claim before our runner could begin it.
            self.supervisor.abandon(claim, reason="runner_cancelled")
            return
        code = interrupted or (
            settled.failure.code if settled is not None and settled.failure is not None else None)
        self.supervisor.discard_queued(task_id, reason="owner_unavailable", code=code)

    async def claim(self, context, task_id):
        current = self.supervisor.read(context, task_id)
        if current.failure:
            return current
        if self.supervisor.registrations[current.unwrap().spec.kind].definition.lane is not Lane.BACKGROUND:
            return Outcome.failed("task_lane_mismatch", "only background tasks may wait in this queue")
        if task_id in self._pending:
            return Outcome.failed("task_already_waiting", "the original task already has a live waiter")
        future = asyncio.get_running_loop().create_future()
        self._pending[task_id] = (context, future)
        self._next_poll = 0.0
        try:
            while not future.done():
                self._advance()
                if not future.done():
                    await asyncio.wait((future,), timeout=self.interval)
        except asyncio.CancelledError:
            self._retire(task_id, future, interrupted="owner_unavailable")
            raise
        except BaseException:
            self._retire(task_id, future, interrupted="task_claim_interrupted")
            raise
        finally:
            self._pending.pop(task_id, None)
            self._next_poll = 0.0
        result = future.result()
        if not (result.is_success and result.unwrap().claim is not None):
            self._retire(task_id, future, interrupted=None)
        return result
