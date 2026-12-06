"""Unified, fault-isolated reaping for completed background asyncio workers.

Every reaping loop in ``companion_v2`` shares three invariants:

1. Remove the finished slot with ``pop(key, None)`` *before* inspecting the
   task, so no failure or propagation can ever wedge a worker slot permanently.
2. Check ``worker.cancelled()`` and ``worker.exception()`` explicitly instead of
   calling bare ``worker.result()``.
3. Propagate only genuine supervisor fencing signals (or fatal ``BaseException``
   subclasses such as ``SystemExit`` / ``KeyboardInterrupt``). Any ordinary
   worker ``Exception`` is logged with full traceback and isolated via
   ``on_error`` so one task failure can never put the entire host application
   into a permanent ``faulted`` state.
"""

from __future__ import annotations

import logging
from typing import Any, Callable, MutableMapping

SUPERVISOR_FENCING_CODES = frozenset({
    "supervisor_fenced",
    "supervisor_generation_conflict",
})

_DEFAULT_LOGGER = logging.getLogger(__name__)


def is_supervisor_fencing_error(error: BaseException) -> bool:
    """Return True iff ``error`` signals that this supervisor has been fenced."""
    return getattr(error, "code", None) in SUPERVISOR_FENCING_CODES


def reap_done_workers(
    workers: MutableMapping[Any, Any],
    *,
    extract: Callable[[Any], Any] | None = None,
    on_result: Callable[[Any, Any, Any], Any] | None = None,
    on_error: Callable[[Any, Any, Exception], Any] | None = None,
    on_cancelled: Callable[[Any, Any], Any] | None = None,
    log: logging.Logger | None = None,
    label: str = "background_worker",
) -> list[tuple[Any, Any, Any]]:
    """Pop and inspect all completed tasks in ``workers`` with fault isolation.

    Returns a list of ``(key, entry, result)`` tuples for tasks that finished
    normally (not cancelled and not raised). Fencing errors are re-raised *after*
    the failing slot has already been popped.
    """
    reaped: list[tuple[Any, Any, Any]] = []
    target_logger = log or _DEFAULT_LOGGER
    fencing_error: BaseException | None = None

    for key, entry in tuple(workers.items()):
        worker = extract(entry) if extract is not None else entry
        if not worker.done():
            continue
        # Always release the slot before inspecting the task outcome.
        workers.pop(key, None)
        if worker.cancelled():
            if on_cancelled is not None:
                on_cancelled(key, entry)
            continue
        exc = worker.exception()
        if exc is not None:
            if not isinstance(exc, Exception):
                raise exc
            if is_supervisor_fencing_error(exc):
                if fencing_error is None:
                    fencing_error = exc
                continue
            target_logger.error(
                "[CompanionV2] 后台 worker 异常已隔离 label=%s key=%s error_type=%s",
                label,
                key,
                type(exc).__name__,
                exc_info=(type(exc), exc, exc.__traceback__),
            )
            if on_error is not None:
                on_error(key, entry, exc)
            continue
        result = worker.result()
        if on_result is not None:
            on_result(key, entry, result)
        reaped.append((key, entry, result))

    if fencing_error is not None:
        raise fencing_error
    return reaped
