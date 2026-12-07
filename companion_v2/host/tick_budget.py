"""One bounded slice of the conversation host's maintenance pass.

``CompanionApplication._drive`` calls a long list of component ``advance()``
methods on every pass. Each of them is a small read over the stored history — but
"small" is a function of how much history the installation has, and a single unit
that grows with it occupies the event loop for its whole duration: intake, timers,
streaming callbacks and page requests all wait behind it. The audit that motivated
this module found thirty-eight such stalls of 30-39 s.

The scheduler keeps the list, its order and the per-unit ``await`` that lets
intake run (a deferred yield, not a timed sleep). What it adds is a ceiling: once
a pass has spent its budget, the remaining units are left for the next pass, which
resumes at the unit that did not run. A rotation always advances, so a unit that
keeps being deferred is served first next time and nothing starves.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
import inspect
import logging
import sqlite3
import time
from typing import Callable

from companion_v2.foundation.worker_reaping import is_supervisor_fencing_error
from companion_v2.storage.runtime import StorageReaderBusyError, StorageWriterBusyError


logger = logging.getLogger(__name__)
SLOW_UNIT_WARNING_SECONDS = 0.5
SLOW_UNIT_LOG_INTERVAL_SECONDS = 300.0
_STORAGE_BUSY_ERRORS = (sqlite3.OperationalError, StorageReaderBusyError, StorageWriterBusyError)


@dataclass(frozen=True)
class StagedOffload:
    """One prepared off-loop maintenance step for single-pass or coalesced execution."""

    kind: str  # "skip" or "offload"
    scan: Callable[[], object] | None = None
    apply: Callable[[object], object] | None = None
    cleanup: Callable[[], None] | None = None
    value: object = None
    barrier_before: bool = False
    barrier_after: bool = False


@dataclass(frozen=True)
class TickUnit:
    """One named maintenance step a drive pass may defer to a later slice."""

    name: str
    run: Callable[[], object]
    offload: bool = False
    stage: Callable[[], StagedOffload | None] | None = None


@dataclass(frozen=True)
class TickReport:
    """What one slice actually executed.

    ``completed`` is False when the budget ran out before the rotation finished;
    the host then treats the pass as "more work is ready" instead of sleeping.
    ``results`` holds only the units that ran, so a reader must not assume a key
    is present.
    """

    completed: bool
    ran: tuple[str, ...]
    results: dict[str, object]


class TickScheduler:
    """Run ordered maintenance units inside one bounded slice of the loop.

    The first rotation is deliberately unbounded: it runs every unit once, exactly
    as the unconditional pass did before this module existed. A component decides
    things from that first look — the expression service opens its one-minute
    discovery gate from it, whether or not it found work — so delaying a unit inside
    that rotation would change what the first look sees. From the second rotation
    on, the bound applies.
    """

    def __init__(self, units: tuple[TickUnit, ...], *, budget_seconds: float,
                 clock: Callable[[], float] = time.monotonic) -> None:
        if not units or not all(isinstance(unit, TickUnit) and callable(unit.run) for unit in units):
            raise ValueError("a tick rotation needs named callable units")
        if type(budget_seconds) not in (int, float) or not budget_seconds > 0:
            raise ValueError("a tick slice needs a positive budget")
        if len({unit.name for unit in units}) != len(units):
            raise ValueError("tick unit names identify their results and must be unique")
        self._units = tuple(units)
        self._budget_seconds = float(budget_seconds)
        self._clock = clock
        self._cursor = 0
        self._rotated = False
        self._slow_log_at: dict[str, float] = {}
        self._slow_suppressed: dict[str, int] = {}
        self._failures: dict[str, tuple[int, float]] = {}

    @property
    def cursor(self) -> int:
        """Index of the unit the next slice starts from."""

        return self._cursor

    @property
    def names(self) -> tuple[str, ...]:
        return tuple(unit.name for unit in self._units)

    def _cooling_down(self, unit: TickUnit) -> bool:
        failure = self._failures.get(unit.name)
        return failure is not None and self._clock() < failure[1]

    def _record_failure(self, unit, error, results) -> bool:
        if is_supervisor_fencing_error(error):
            raise error
        if isinstance(error, _STORAGE_BUSY_ERRORS):
            # Retry the same position on the next slice.
            results[unit.name] = {"deferred": "sqlite_operational_error", "message": str(error)[:200]}
            return False
        count = self._failures.get(unit.name, (0, 0.0))[0] + 1
        backoff = min(300.0, 5.0 * 3 ** min(count - 1, 4))
        self._failures[unit.name] = (count, self._clock() + backoff)
        results[unit.name] = {"isolated_error": type(error).__name__, "consecutive_failures": count}
        logger.error(
            "[CompanionV2] 维护单元异常已隔离 unit=%s error_type=%s consecutive_failures=%d retry_seconds=%.0f",
            unit.name, type(error).__name__, count, backoff,
            exc_info=(type(error), error, error.__traceback__),
        )
        return True

    @staticmethod
    def _cleanup_batch(batch, *, interrupted_by=None):
        failure = None
        for _, plan in batch:
            if plan.cleanup is None:
                continue
            try:
                plan.cleanup()
            except Exception as error:
                if failure is None or is_supervisor_fencing_error(error):
                    failure = error
        if failure is not None:
            if interrupted_by is not None:
                logger.error(
                    "[CompanionV2] 维护单元清理失败 error_type=%s", type(failure).__name__,
                    exc_info=(type(failure), failure, failure.__traceback__),
                )
                if (not isinstance(interrupted_by, Exception)
                        or is_supervisor_fencing_error(interrupted_by)):
                    return
            raise failure

    def _stage_startup_batch(self):
        batch: list[tuple[TickUnit, StagedOffload]] = []
        try:
            for candidate in self._units[self._cursor:]:
                if candidate.stage is None or self._cooling_down(candidate):
                    break
                try:
                    plan = candidate.stage()
                except Exception as error:
                    if is_supervisor_fencing_error(error):
                        raise
                    return batch, error
                if plan is None:
                    break
                if plan.barrier_before and batch:
                    self._cleanup_batch(((candidate, plan),))
                    break
                batch.append((candidate, plan))
                if plan.barrier_after:
                    break
        except BaseException as error:
            self._cleanup_batch(batch, interrupted_by=error)
            raise
        return batch, None

    async def _run_startup_batch(self, batch, ran, results):
        def scan():
            values = []
            for _, plan in batch:
                try:
                    values.append(plan.value if plan.kind == "skip" else plan.scan())
                except Exception as error:
                    if is_supervisor_fencing_error(error):
                        raise
                    return values, error
            return values, None

        completed = 0
        try:
            if any(plan.kind == "offload" for _, plan in batch):
                values, failure = await asyncio.to_thread(scan)
            else:
                values, failure = scan()
            for (unit, plan), value in zip(batch, values):
                try:
                    if plan.kind != "skip" and plan.apply is not None:
                        value = plan.apply(value)
                        if inspect.isawaitable(value):
                            value = await value
                except Exception as error:
                    if is_supervisor_fencing_error(error):
                        raise
                    failure = error
                    break
                self._failures.pop(unit.name, None)
                results[unit.name] = value
                ran.append(unit.name)
                self._cursor += 1
                completed += 1
        except BaseException as error:
            self._cleanup_batch(batch[completed:], interrupted_by=error)
            raise
        self._cleanup_batch(batch[completed:])
        return failure

    async def advance(self) -> TickReport:
        """Run units from the cursor until the slice is spent, then report.

        At least one unit always runs, so a slice can never be wasted and a slow
        rotation cannot deadlock on the budget check.
        """

        started = self._clock()
        ran: list[str] = []
        results: dict[str, object] = {}
        while self._cursor < len(self._units):
            if ran and self._rotated and self._clock() - started >= self._budget_seconds:
                return TickReport(False, tuple(ran), results)
            unit = self._units[self._cursor]
            if self._cooling_down(unit):
                self._cursor += 1
                continue
            if not self._rotated and unit.stage is not None:
                batch, stage_error = self._stage_startup_batch()
                if batch or stage_error is not None:
                    failure = await self._run_startup_batch(batch, ran, results) if batch else None
                    failure = failure if failure is not None else stage_error
                    if failure is not None:
                        failed_unit = self._units[self._cursor]
                        if not self._record_failure(failed_unit, failure, results):
                            return TickReport(False, tuple(ran), results)
                        ran.append(failed_unit.name)
                        self._cursor += 1
                    continue
            unit_started = time.monotonic()
            awaited = False
            try:
                if unit.offload:
                    results[unit.name] = await asyncio.to_thread(unit.run)
                else:
                    result = unit.run()
                    if inspect.isawaitable(result):
                        awaited = True
                        results[unit.name] = await result
                    else:
                        results[unit.name] = result
                self._failures.pop(unit.name, None)
            except Exception as error:
                if not self._record_failure(unit, error, results):
                    return TickReport(False, tuple(ran), results)
            finally:
                unit_finished = time.monotonic()
                elapsed = unit_finished - unit_started
                if not unit.offload and not awaited and elapsed >= SLOW_UNIT_WARNING_SECONDS:
                    last_logged = self._slow_log_at.get(unit.name, 0.0)
                    if unit_finished - last_logged >= SLOW_UNIT_LOG_INTERVAL_SECONDS:
                        self._slow_log_at[unit.name] = unit_finished
                        suppressed = self._slow_suppressed.pop(unit.name, 0)
                        if suppressed > 0:
                            logger.warning(
                                "[CompanionV2] 维护单元主线程耗时过长 unit=%s elapsed_ms=%d suppressed=%d",
                                unit.name,
                                round(elapsed * 1000),
                                suppressed,
                            )
                        else:
                            logger.warning(
                                "[CompanionV2] 维护单元主线程耗时过长 unit=%s elapsed_ms=%d",
                                unit.name,
                                round(elapsed * 1000),
                            )
                    else:
                        self._slow_suppressed[unit.name] = self._slow_suppressed.get(unit.name, 0) + 1
            ran.append(unit.name)
            self._cursor += 1
            # The same yield the drive loop already made between components: it
            # lets intake, cancellation and other routes run inside one slice.
            # On the unbounded first rotation, offloaded batches already yield
            # via ``asyncio.to_thread``; skipping extra yields between fast
            # synchronous units keeps paired startup observations atomic.
            if self._rotated and self._cursor < len(self._units):
                await asyncio.sleep(0)
        self._cursor = 0
        self._rotated = True
        return TickReport(True, tuple(ran), results)
