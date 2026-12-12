"""Sample the live stack of an event loop whose heartbeat has stalled.

The monitored asyncio event loop runs a tiny low-cost heartbeat coroutine that
refreshes a monotonic timestamp every ``check_interval_seconds`` (default 0.25s).
A lightweight daemon ``threading.Thread`` observes elapsed time since the last
heartbeat without depending on the blocked loop to resume:

- Lags in ``[debug_threshold_seconds, warn_threshold_seconds)`` (default
  ``[0.5s, 1.5s)``) are recorded in ``snapshot()`` and logged at ``DEBUG`` so
  routine desktop/OS scheduling jitter never spams ``[WARN]``.
- When a stall reaches ``warn_threshold_seconds`` (default ``1.5s``) outside the
  cold-boot ``startup_grace_seconds`` window (default ``20.0s``), the daemon
  thread immediately captures the live event-loop thread stack via
  ``sys._current_frames().get(loop_thread_id)`` *before* the blocking call even
  returns, extracts a compact application frame summary, and emits a
  rate-limited ``[WARN]`` (default ``30.0s`` cooldown).
"""

from __future__ import annotations

import asyncio
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
import logging
import sys
import sysconfig
import threading
import time
from typing import Any


logger = logging.getLogger(__name__)

DEFAULT_CHECK_INTERVAL_SECONDS = 0.25
DEFAULT_WARN_THRESHOLD_SECONDS = 1.5
# Backwards-compatible alias retained for callers importing the original constant.
DEFAULT_STALL_THRESHOLD_SECONDS = DEFAULT_WARN_THRESHOLD_SECONDS
DEFAULT_DEBUG_THRESHOLD_SECONDS = 0.5
DEFAULT_MIN_LOG_INTERVAL_SECONDS = 30.0
DEFAULT_STARTUP_GRACE_SECONDS = 20.0
DEFAULT_MAX_RECORDS = 64
# A tracked SQLite call alone can use four frames. Keep the business caller too.
_MAX_STACK_FRAMES = 10
_MAX_STACK_WALK = 64
_MAX_DEBUG_LAGS = 32
_LAUNCHER_FRAME_BASENAMES = frozenset({"main.py", "launch_backend.py", "runpy.py"})


def _compute_stdlib_roots() -> tuple[str, ...]:
    roots: set[str] = set()
    try:
        paths = sysconfig.get_paths()
    except Exception:
        paths = {}
    for key in ("stdlib", "platstdlib"):
        raw = paths.get(key)
        if isinstance(raw, str) and raw.strip():
            roots.add(raw.replace("\\", "/").rstrip("/").lower())
    return tuple(sorted(roots))


_STDLIB_ROOTS: tuple[str, ...] = _compute_stdlib_roots()


def _is_boilerplate_frame(filename: str) -> bool:
    """Return True for stdlib / asyncio / threading frames when app frames exist."""
    if not filename or filename.startswith("<"):
        return True
    norm = filename.replace("\\", "/").lower()
    if (
        "/asyncio/" in norm
        or "/concurrent/futures/" in norm
        or norm.endswith("/selectors.py")
        or norm.endswith("/threading.py")
    ):
        return True
    if "/site-packages/" in norm or "/dist-packages/" in norm:
        return False
    return any(norm.startswith(root + "/") for root in _STDLIB_ROOTS)


def _compact_frame_path(filename: str) -> str:
    """Render at most ``parent/file.py`` so logs pinpoint code without leaking host paths."""
    if not filename:
        return "<unknown>"
    if filename.startswith("<"):
        return "<internal>"
    parts = [segment for segment in filename.replace("\\", "/").split("/") if segment]
    relative = "/".join(parts[-2:])
    return "".join(char if char.isprintable() else "?" for char in relative[-160:]) or "<unknown>"


def _is_launcher_only_app_frames(filenames: list[str]) -> bool:
    """Return True when every kept app frame is a top-level launcher entrypoint."""
    if not filenames:
        return False
    for raw in filenames:
        base = raw.replace("\\", "/").rsplit("/", 1)[-1].lower()
        if base not in _LAUNCHER_FRAME_BASENAMES:
            return False
    return True


def extract_blocker_stack(frame: Any, *, max_frames: int = _MAX_STACK_FRAMES) -> tuple[str, ...]:
    """Extract a compact top-N stack summary from a live frame (innermost first).

    Prefers application frames by skipping stdlib/asyncio boilerplate, falling
    back to the innermost raw frames if the thread is purely inside stdlib/C wait.
    When every remaining app frame is only a top-level launcher frame (e.g.
    ``main.py`` / ``launch_backend.py``), prepend the innermost raw stdlib/C
    frame so OS/socket/path stalls remain immediately legible.
    """
    if frame is None or max_frames <= 0:
        return ()
    all_frames: list[str] = []
    app_frames: list[str] = []
    app_filenames: list[str] = []
    current = frame
    depth = 0
    while current is not None and depth < _MAX_STACK_WALK:
        depth += 1
        code = getattr(current, "f_code", None)
        if code is None:
            break
        filename = str(getattr(code, "co_filename", "") or "")
        func_name = str(getattr(code, "co_name", "") or "?")
        lineno = int(getattr(current, "f_lineno", 0) or 0)
        entry = f"{_compact_frame_path(filename)}:{lineno}({func_name})"
        all_frames.append(entry)
        if not _is_boilerplate_frame(filename):
            app_frames.append(entry)
            app_filenames.append(filename)
            if len(app_frames) >= max_frames:
                break
        current = getattr(current, "f_back", None)
    if app_frames:
        if (
            all_frames
            and all_frames[0] not in app_frames
            and _is_launcher_only_app_frames(app_filenames)
        ):
            selected = [all_frames[0], *app_frames]
        else:
            selected = app_frames
    else:
        selected = all_frames
    return tuple(selected[:max_frames])


def _capture_thread_stack(thread_id: int | None, *, max_frames: int = _MAX_STACK_FRAMES) -> tuple[str, ...]:
    if thread_id is None:
        return ()
    try:
        frame = sys._current_frames().get(thread_id)
    except Exception:
        return ()
    return extract_blocker_stack(frame, max_frames=max_frames)


@dataclass(frozen=True)
class EventLoopStallRecord:
    """Single observed event-loop stall with optional live MainThread stack sample."""

    observed_at_monotonic: float
    lag_seconds: float
    active_task_count: int = 0
    sample_tasks: tuple[str, ...] = ()
    stack_frames: tuple[str, ...] = ()
    sampled_live: bool = False

    @property
    def lag_ms(self) -> int:
        return round(self.lag_seconds * 1000)

    @property
    def stack_summary(self) -> str:
        return " <- ".join(self.stack_frames) if self.stack_frames else "unavailable"


class EventLoopStallWatchdog:
    """Monitor an asyncio event loop via heartbeat + daemon-thread stack sampler."""

    def __init__(
        self,
        *,
        name: str = "companion",
        check_interval_seconds: float = DEFAULT_CHECK_INTERVAL_SECONDS,
        stall_threshold_seconds: float | None = None,
        warn_threshold_seconds: float | None = None,
        debug_threshold_seconds: float | None = None,
        min_log_interval_seconds: float = DEFAULT_MIN_LOG_INTERVAL_SECONDS,
        startup_grace_seconds: float = DEFAULT_STARTUP_GRACE_SECONDS,
        max_records: int = DEFAULT_MAX_RECORDS,
        on_stall: Callable[[EventLoopStallRecord], Any] | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if check_interval_seconds <= 0:
            raise ValueError("check_interval_seconds must be positive")
        if warn_threshold_seconds is not None and stall_threshold_seconds is not None:
            if float(warn_threshold_seconds) != float(stall_threshold_seconds):
                raise ValueError("warn_threshold_seconds and stall_threshold_seconds must match when both are set")
        resolved_threshold = (
            float(warn_threshold_seconds)
            if warn_threshold_seconds is not None
            else (
                float(stall_threshold_seconds)
                if stall_threshold_seconds is not None
                else DEFAULT_WARN_THRESHOLD_SECONDS
            )
        )
        if resolved_threshold <= 0:
            raise ValueError("stall_threshold_seconds must be positive")
        if debug_threshold_seconds is not None:
            resolved_debug = float(debug_threshold_seconds)
            if resolved_debug < 0:
                raise ValueError("debug_threshold_seconds must be non-negative")
        elif resolved_threshold > DEFAULT_DEBUG_THRESHOLD_SECONDS:
            resolved_debug = DEFAULT_DEBUG_THRESHOLD_SECONDS
        else:
            resolved_debug = resolved_threshold * 0.5
        if min_log_interval_seconds < 0:
            raise ValueError("min_log_interval_seconds must be non-negative")
        if startup_grace_seconds < 0:
            raise ValueError("startup_grace_seconds must be non-negative")

        self._name = str(name or "companion").strip() or "companion"
        self._interval = float(check_interval_seconds)
        self._threshold = resolved_threshold
        self._debug_threshold = min(resolved_debug, resolved_threshold)
        self._min_log_interval = float(min_log_interval_seconds)
        self._startup_grace = float(startup_grace_seconds)
        self._on_stall = on_stall
        self._clock = clock

        self._lock = threading.Lock()
        self._stop_event: threading.Event | None = None
        self._records: deque[EventLoopStallRecord] = deque(maxlen=max(1, int(max_records)))
        self._debug_lags: deque[dict[str, Any]] = deque(maxlen=_MAX_DEBUG_LAGS)
        self._task: asyncio.Task[Any] | None = None
        self._monitor_thread: threading.Thread | None = None
        self._loop_thread_id: int | None = None
        self._stopping = False
        self._started_at: float | None = None
        self._last_heartbeat: float | None = None
        self._heartbeat_seq = 0
        self._handled_stall_seq = 0
        self._handled_grace_seq = 0
        self._last_stall_sample_at = -1e9
        self._stall_count = 0
        self._debug_lag_count = 0
        self._startup_grace_stalls = 0
        self._suppressed_warn_since_log = 0
        self._suppressed_warn_total = 0
        self._max_lag_seconds = 0.0
        self._last_log_at = -1e9
        self._ticks = 0

    @property
    def running(self) -> bool:
        return self._task is not None and not self._task.done()

    def start(self, loop: asyncio.AbstractEventLoop | None = None) -> bool:
        """Start heartbeat coroutine and daemon stack-sampler thread (idempotent)."""
        if self.running or self._monitor_thread is not None:
            return False
        target_loop = loop
        if target_loop is None:
            try:
                target_loop = asyncio.get_running_loop()
            except RuntimeError:
                return False
        now = self._clock()
        stop_event = threading.Event()
        with self._lock:
            self._stopping = False
            self._stop_event = stop_event
            self._started_at = now
            self._last_heartbeat = now
            self._heartbeat_seq += 1
            self._handled_stall_seq = 0
            self._handled_grace_seq = 0
            self._loop_thread_id = threading.get_ident()
        self._task = target_loop.create_task(
            self._run(),
            name=f"companion-event-loop-watchdog:{self._name}",
        )
        monitor = threading.Thread(
            target=self._monitor_loop,
            args=(target_loop, stop_event),
            name=f"companion-evloop-sampler:{self._name}",
            daemon=True,
        )
        self._monitor_thread = monitor
        monitor.start()
        return True

    def _in_startup_grace_locked(self, current: float) -> bool:
        if self._startup_grace <= 0.0 or self._started_at is None:
            return False
        return (current - self._started_at) < self._startup_grace

    def in_startup_grace(self, now: float | None = None) -> bool:
        """Whether the watchdog is still inside its cold-boot warmup grace window."""
        current = self._clock() if now is None else float(now)
        with self._lock:
            return self._in_startup_grace_locked(current)

    async def stop(self) -> None:
        """Stop heartbeat coroutine and join daemon stack-sampler thread cleanly."""
        self._stopping = True
        stop_event = self._stop_event
        if stop_event is not None:
            stop_event.set()
        task = self._task
        thread = self._monitor_thread
        try:
            if task is not None and not task.done():
                task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    pass
                except Exception:
                    pass
            if thread is not None and thread.is_alive():
                await asyncio.to_thread(thread.join, 1.0)
        finally:
            if self._task is task:
                self._task = None
            if self._monitor_thread is thread:
                self._monitor_thread = None
            if self._stop_event is stop_event:
                self._stop_event = None

    def _record_stall_locked(
        self,
        *,
        seq: int,
        lag_seconds: float,
        now: float,
        stack_frames: tuple[str, ...],
        sampled_live: bool,
    ) -> tuple[EventLoopStallRecord, bool, int]:
        record = EventLoopStallRecord(
            observed_at_monotonic=now,
            lag_seconds=lag_seconds,
            active_task_count=0,
            sample_tasks=(),
            stack_frames=stack_frames,
            sampled_live=sampled_live,
        )
        self._handled_stall_seq = seq
        self._last_stall_sample_at = now
        self._stall_count += 1
        if lag_seconds > self._max_lag_seconds:
            self._max_lag_seconds = lag_seconds
        self._records.append(record)
        should_warn = (now - self._last_log_at) >= self._min_log_interval
        suppressed = 0
        if should_warn:
            self._last_log_at = now
            suppressed = self._suppressed_warn_since_log
            self._suppressed_warn_since_log = 0
        else:
            self._suppressed_warn_since_log += 1
            self._suppressed_warn_total += 1
        return record, should_warn, suppressed

    def _emit_stall_side_effects(
        self,
        record: EventLoopStallRecord,
        *,
        should_warn: bool,
        suppressed: int,
        callback_loop: asyncio.AbstractEventLoop | None = None,
    ) -> None:
        if should_warn:
            logger.warning(
                "[CompanionV2] 事件循环卡顿告警 watchdog=%s lag_ms=%d threshold_ms=%d "
                "live_sample=%s suppressed=%d stack=%s",
                self._name,
                record.lag_ms,
                round(self._threshold * 1000),
                "yes" if record.sampled_live else "no",
                suppressed,
                record.stack_summary,
            )
        else:
            logger.debug(
                "[CompanionV2] 事件循环卡顿告警冷却期抑制 watchdog=%s lag_ms=%d threshold_ms=%d "
                "live_sample=%s stack=%s",
                self._name,
                record.lag_ms,
                round(self._threshold * 1000),
                "yes" if record.sampled_live else "no",
                record.stack_summary,
            )
        if callable(self._on_stall):
            if callback_loop is None:
                self._call_on_stall(record)
            else:
                try:
                    callback_loop.call_soon_threadsafe(self._call_on_stall, record)
                except RuntimeError:
                    # The owning loop can close while the sampler is stopping.
                    pass

    def _call_on_stall(self, record: EventLoopStallRecord) -> None:
        try:
            self._on_stall(record)
        except Exception:
            logger.debug("[CompanionV2] 事件循环看门狗回调异常", exc_info=True)

    def _emit_grace_debug(self, lag_seconds: float, remaining_ms: int) -> None:
        logger.debug(
            "[CompanionV2] 启动预热期内跳过事件循环卡顿告警 watchdog=%s lag_ms=%d "
            "grace_remaining_ms=%d",
            self._name,
            round(lag_seconds * 1000),
            remaining_ms,
        )

    def _emit_micro_lag_debug(self, lag_seconds: float) -> None:
        logger.debug(
            "[CompanionV2] 事件循环轻微抖动 watchdog=%s lag_ms=%d debug_threshold_ms=%d "
            "warn_threshold_ms=%d",
            self._name,
            round(lag_seconds * 1000),
            round(self._debug_threshold * 1000),
            round(self._threshold * 1000),
        )

    def _monitor_loop(self, loop: asyncio.AbstractEventLoop, stop_event: threading.Event) -> None:
        poll_interval = max(0.01, min(0.1, self._threshold / 4.0, self._interval / 2.0))
        while not stop_event.wait(poll_interval):
            if self._stopping:
                break
            grace_debug: tuple[float, int] | None = None
            stall_emit: tuple[EventLoopStallRecord, bool, int] | None = None
            with self._lock:
                if self._stopping or self._last_heartbeat is None:
                    continue
                now = self._clock()
                lag = max(0.0, (now - self._last_heartbeat) - self._interval)
                if lag < self._threshold:
                    continue
                seq = self._heartbeat_seq
                if self._in_startup_grace_locked(now):
                    if self._handled_grace_seq != seq:
                        self._handled_grace_seq = seq
                        self._startup_grace_stalls += 1
                        remaining_ms = round(
                            max(0.0, self._startup_grace - (now - float(self._started_at or now))) * 1000
                        )
                        grace_debug = (lag, remaining_ms)
                else:
                    already_sampled = self._handled_stall_seq == seq
                    can_resample_ongoing = (
                        already_sampled
                        and self._min_log_interval > 0.0
                        and (now - self._last_stall_sample_at) >= self._min_log_interval
                    )
                    if not already_sampled or can_resample_ongoing:
                        stack_frames = _capture_thread_stack(self._loop_thread_id)
                        stall_emit = self._record_stall_locked(
                            seq=seq,
                            lag_seconds=lag,
                            now=now,
                            stack_frames=stack_frames,
                            sampled_live=bool(stack_frames),
                        )
            if grace_debug is not None:
                self._emit_grace_debug(*grace_debug)
            elif stall_emit is not None:
                record, should_warn, suppressed = stall_emit
                self._emit_stall_side_effects(
                    record, should_warn=should_warn, suppressed=suppressed, callback_loop=loop,
                )

    async def _run(self) -> None:
        with self._lock:
            self._loop_thread_id = threading.get_ident()
            beat_at = self._clock()
            self._last_heartbeat = beat_at
            if self._heartbeat_seq == 0:
                self._heartbeat_seq = 1
        while not self._stopping:
            expected_at = beat_at + self._interval
            try:
                await asyncio.sleep(self._interval)
            except asyncio.CancelledError:
                break
            if self._stopping:
                break
            now = self._clock()
            grace_debug: tuple[float, int] | None = None
            micro_lag: float | None = None
            stall_emit: tuple[EventLoopStallRecord, bool, int] | None = None
            with self._lock:
                prev_seq = self._heartbeat_seq
                lag = max(0.0, now - expected_at)
                self._ticks += 1
                self._last_heartbeat = now
                self._heartbeat_seq = prev_seq + 1
                beat_at = now
                if self._handled_stall_seq == prev_seq:
                    if lag > self._max_lag_seconds:
                        self._max_lag_seconds = lag
                    if self._records and lag > self._records[-1].lag_seconds:
                        prev_rec = self._records[-1]
                        self._records[-1] = EventLoopStallRecord(
                            observed_at_monotonic=prev_rec.observed_at_monotonic,
                            lag_seconds=lag,
                            active_task_count=prev_rec.active_task_count,
                            sample_tasks=prev_rec.sample_tasks,
                            stack_frames=prev_rec.stack_frames,
                            sampled_live=prev_rec.sampled_live,
                        )
                elif lag >= self._threshold:
                    if self._in_startup_grace_locked(now):
                        if self._handled_grace_seq != prev_seq:
                            self._handled_grace_seq = prev_seq
                            self._startup_grace_stalls += 1
                            remaining_ms = round(
                                max(0.0, self._startup_grace - (now - float(self._started_at or now))) * 1000
                            )
                            grace_debug = (lag, remaining_ms)
                    else:
                        stall_emit = self._record_stall_locked(
                            seq=prev_seq,
                            lag_seconds=lag,
                            now=now,
                            stack_frames=(),
                            sampled_live=False,
                        )
                elif lag >= self._debug_threshold:
                    self._debug_lag_count += 1
                    if lag > self._max_lag_seconds:
                        self._max_lag_seconds = lag
                    self._debug_lags.append({"lag_ms": round(lag * 1000)})
                    micro_lag = lag
            if grace_debug is not None:
                self._emit_grace_debug(*grace_debug)
            elif stall_emit is not None:
                record, should_warn, suppressed = stall_emit
                self._emit_stall_side_effects(record, should_warn=should_warn, suppressed=suppressed)
            elif micro_lag is not None:
                self._emit_micro_lag_debug(micro_lag)

    def snapshot(self) -> dict[str, Any]:
        """Return a thread-safe pure-dict telemetry summary for diagnostics and health checks."""
        with self._lock:
            monitor = self._monitor_thread
            records_copy = tuple(self._records)
            debug_lags_copy = tuple(self._debug_lags)
            return {
                "name": self._name,
                "running": self.running,
                "sampler_alive": monitor is not None and monitor.is_alive(),
                "check_interval_ms": round(self._interval * 1000),
                "stall_threshold_ms": round(self._threshold * 1000),
                "warn_threshold_ms": round(self._threshold * 1000),
                "debug_threshold_ms": round(self._debug_threshold * 1000),
                "min_log_interval_ms": round(self._min_log_interval * 1000),
                "startup_grace_ms": round(self._startup_grace * 1000),
                "ticks": self._ticks,
                "stall_count": self._stall_count,
                "debug_lag_count": self._debug_lag_count,
                "suppressed_warn_count": self._suppressed_warn_total,
                "startup_grace_stalls": self._startup_grace_stalls,
                "max_lag_ms": round(self._max_lag_seconds * 1000),
                "recent_stalls": [
                    {
                        "lag_ms": rec.lag_ms,
                        "active_task_count": rec.active_task_count,
                        "sample_tasks": list(rec.sample_tasks),
                        "stack_frames": list(rec.stack_frames),
                        "stack": rec.stack_summary,
                        "sampled_live": rec.sampled_live,
                    }
                    for rec in records_copy
                ],
                "recent_debug_lags": list(debug_lags_copy),
            }
