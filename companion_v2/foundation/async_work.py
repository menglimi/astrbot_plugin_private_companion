"""Cancellation-safe worker-thread offload with SQLite pool-aligned concurrency gating.

Pure domain primitive (zero AstrBot / host dependencies):

1. ``run_sync_work_shielded`` protects calling coroutines holding ``async with lock:``
   from lock-tearing on cancellation: because Python cannot forcibly kill a running
   worker thread, cancelling a bare ``await asyncio.to_thread(...)`` lets the coroutine
   exit the lock while the worker thread is still mutating files or SQLite state.
   Shielding the worker task ensures the worker thread finishes cleanly before
   ``CancelledError`` propagates.
2. ``sync_io_semaphore`` provides a per-event-loop ``asyncio.Semaphore`` sized to
   ``active_sqlite_tuning_profile().reader_pool_size``, preventing bursts of concurrent
   WebUI or group requests from exhausting the thread pool and piling up behind SQLite
   locks on 4C4G low-IOPS hosts.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from typing import Any, TypeVar
from weakref import WeakKeyDictionary

T = TypeVar("T")

_LOOP_SEMAPHORES: WeakKeyDictionary[asyncio.AbstractEventLoop, dict[int, asyncio.Semaphore]] = (
    WeakKeyDictionary()
)


def _default_sqlite_concurrency_limit() -> int:
    try:
        from companion_v2.storage.sqlite_tuning import active_sqlite_tuning_profile
        pool = int(active_sqlite_tuning_profile().reader_pool_size)
        return max(2, min(pool, 16))
    except Exception:
        return 4


def sync_io_semaphore(limit: int | None = None) -> asyncio.Semaphore:
    """Return a per-event-loop semaphore bucketed by ``(loop, limit)``."""
    loop = asyncio.get_running_loop()
    target = max(1, int(limit)) if limit is not None else _default_sqlite_concurrency_limit()
    per_loop = _LOOP_SEMAPHORES.get(loop)
    if per_loop is None:
        per_loop = {}
        _LOOP_SEMAPHORES[loop] = per_loop
    semaphore = per_loop.get(target)
    if semaphore is None:
        semaphore = asyncio.Semaphore(target)
        per_loop[target] = semaphore
    return semaphore


async def run_sync_work_shielded(
    func: Callable[..., T],
    *args: Any,
    semaphore: asyncio.Semaphore | None = None,
    **kwargs: Any,
) -> T:
    """Execute blocking sync work in a worker thread without tearing caller locks on cancel."""
    async def _run() -> T:
        worker = asyncio.create_task(asyncio.to_thread(func, *args, **kwargs))
        try:
            return await asyncio.shield(worker)
        except asyncio.CancelledError:
            # Wait for the underlying thread to finish before releasing any lock held
            # by the caller, then retrieve any exception to prevent asyncio warnings
            # before re-raising CancelledError faithfully.
            while not worker.done():
                try:
                    await asyncio.shield(worker)
                except asyncio.CancelledError:
                    continue
                except BaseException:
                    break
            if worker.done() and not worker.cancelled():
                try:
                    worker.exception()
                except BaseException:
                    pass
            raise

    if semaphore is None:
        return await _run()
    async with semaphore:
        return await _run()


async def run_sqlite_work_shielded(
    func: Callable[..., T],
    *args: Any,
    limit: int | None = None,
    **kwargs: Any,
) -> T:
    """Offload synchronous SQLite work behind the pool-aligned semaphore with cancel shielding."""
    return await run_sync_work_shielded(
        func,
        *args,
        semaphore=sync_io_semaphore(limit),
        **kwargs,
    )


__all__ = [
    "run_sqlite_work_shielded",
    "run_sync_work_shielded",
    "sync_io_semaphore",
]
