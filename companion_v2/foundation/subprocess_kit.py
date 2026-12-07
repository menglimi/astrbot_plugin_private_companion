"""Zero-dependency cross-platform subprocess tree manager and Windows-safe file primitives.

Design highlights:
- Pure Python stdlib (``ctypes`` on Windows, process groups on POSIX): zero
  third-party dependencies and zero host/AstrBot imports so ``companion_v2`` and
  ``astrbot_host`` share one authoritative implementation.
- Layered on top of ``companion_v2.runtime.windows_job_object``: reuses the
  host Job Object ABI structures and attaches every spawned child to the
  process-wide host Job Object first (host crash safety), then nests a per-task
  ``WindowsProcessJob`` bound with ``JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE`` and
  ``JOB_OBJECT_LIMIT_DIE_ON_UNHANDLED_EXCEPTION`` (explicitly *excluding*
  ``SILENT_BREAKAWAY_OK`` / ``BREAKAWAY_OK`` so grandchild processes such as
  ``ffmpeg.exe`` spawned by a worker cannot escape per-task teardown).
- Race-free startup on Windows via ``CREATE_SUSPENDED | CREATE_NO_WINDOW |
  CREATE_NEW_PROCESS_GROUP`` -> ``AssignProcessToJobObject`` ->
  ``NtResumeProcess``, paired with ``STARTUPINFO(STARTF_USESHOWWINDOW, SW_HIDE)``
  so no console window ever flashes on desktop hosts.
- Deterministic teardown: ``TerminateJobObject`` followed by polling
  ``JobObjectBasicAccountingInformation.ActiveProcesses == 0`` before returning
  or removing temporary directories, eliminating lingering handle ``WinError 32``.
- Graceful fallback to ``taskkill /F /T /PID`` + process kill if the host runs
  inside a restricted container that disallows nested Job Objects.
- Windows-safe ``atomic_replace_win_safe``, ``unlink_win_safe``, and
  ``SafeTemporaryDirectory`` with bounded exponential backoff on ``WinError 5/32``.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
import logging
import os
from pathlib import Path
import shutil
import signal
import subprocess
import tempfile
import time
from typing import Any, Mapping, Sequence

from companion_v2.runtime.windows_job_object import (
    JOB_OBJECT_INFO_CLASS_EXTENDED_LIMIT as _JOB_OBJECT_EXTENDED_LIMIT_INFORMATION,
    JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE as _JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE,
    PROCESS_SET_QUOTA as _PROCESS_SET_QUOTA,
    PROCESS_TERMINATE as _PROCESS_TERMINATE,
    _build_win32_structures,
    attach_process_to_host_job,
)

logger = logging.getLogger(__name__)

# Windows process / job constants
_CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
_CREATE_NEW_PROCESS_GROUP = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200)
_CREATE_SUSPENDED = 0x00000004
_STARTF_USESHOWWINDOW = getattr(subprocess, "STARTF_USESHOWWINDOW", 0x00000001)
_SW_HIDE = getattr(subprocess, "SW_HIDE", 0)

_PROCESS_SUSPEND_RESUME = 0x0800
_PROCESS_QUERY_LIMITED_INFORMATION = 0x1000

_JOB_OBJECT_BASIC_ACCOUNTING_INFORMATION = 1

# Explicitly exclude BREAKAWAY_OK (0x0800) and SILENT_BREAKAWAY_OK (0x1000)
# so grandchildren (e.g. ffmpeg.exe) stay bound to the per-task job and die with it.
_JOB_OBJECT_LIMIT_DIE_ON_UNHANDLED_EXCEPTION = 0x00000400
_JOB_LIMIT_FLAGS = (
    _JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    | _JOB_OBJECT_LIMIT_DIE_ON_UNHANDLED_EXCEPTION
)

_WIN_TRANSIENT_ERRNOS = frozenset({5, 32, 33})  # ERROR_ACCESS_DENIED, SHARING_VIOLATION, LOCK_VIOLATION
_WIN_RETRY_DELAYS = (0.02, 0.05, 0.12, 0.25, 0.40)


# ---------------------------------------------------------------------------
# Windows ctypes bindings (reusing companion_v2.runtime.windows_job_object ABI)
# ---------------------------------------------------------------------------

if os.name == "nt":
    import ctypes
    from ctypes import wintypes

    class _SECURITY_ATTRIBUTES(ctypes.Structure):
        _fields_ = [
            ("nLength", wintypes.DWORD),
            ("lpSecurityDescriptor", ctypes.c_void_p),
            ("bInheritHandle", wintypes.BOOL),
        ]

    class _JOBOBJECT_BASIC_ACCOUNTING_INFORMATION(ctypes.Structure):
        _fields_ = [
            ("TotalUserTime", ctypes.c_int64),
            ("TotalKernelTime", ctypes.c_int64),
            ("ThisPeriodTotalUserTime", ctypes.c_int64),
            ("ThisPeriodTotalKernelTime", ctypes.c_int64),
            ("TotalPageFaultCount", wintypes.DWORD),
            ("TotalProcesses", wintypes.DWORD),
            ("ActiveProcesses", wintypes.DWORD),
            ("TotalTerminatedProcesses", wintypes.DWORD),
        ]

    (
        _JOBOBJECT_BASIC_LIMIT_INFORMATION,
        _IO_COUNTERS,
        _JOBOBJECT_EXTENDED_LIMIT_INFORMATION,
    ) = _build_win32_structures()

    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _kernel32.CreateJobObjectW.argtypes = [
        ctypes.POINTER(_SECURITY_ATTRIBUTES),
        wintypes.LPCWSTR,
    ]
    _kernel32.CreateJobObjectW.restype = wintypes.HANDLE

    _kernel32.SetInformationJobObject.argtypes = [
        wintypes.HANDLE,
        ctypes.c_int,
        ctypes.c_void_p,
        wintypes.DWORD,
    ]
    _kernel32.SetInformationJobObject.restype = wintypes.BOOL

    _kernel32.QueryInformationJobObject.argtypes = [
        wintypes.HANDLE,
        ctypes.c_int,
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.POINTER(wintypes.DWORD),
    ]
    _kernel32.QueryInformationJobObject.restype = wintypes.BOOL

    _kernel32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    _kernel32.AssignProcessToJobObject.restype = wintypes.BOOL

    _kernel32.TerminateJobObject.argtypes = [wintypes.HANDLE, wintypes.UINT]
    _kernel32.TerminateJobObject.restype = wintypes.BOOL

    _kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    _kernel32.OpenProcess.restype = wintypes.HANDLE

    _kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    _kernel32.CloseHandle.restype = wintypes.BOOL

    try:
        _ntdll = ctypes.WinDLL("ntdll", use_last_error=True)
        _ntdll.NtResumeProcess.argtypes = [wintypes.HANDLE]
        _ntdll.NtResumeProcess.restype = ctypes.c_long
    except (AttributeError, OSError):
        _ntdll = None
else:
    _kernel32 = None
    _ntdll = None


def _can_resume_suspended() -> bool:
    return os.name == "nt" and _ntdll is not None


def _resume_process_handle(handle: int) -> bool:
    if os.name != "nt" or _ntdll is None or not handle:
        return False
    status = int(_ntdll.NtResumeProcess(handle))
    return status == 0


def _extract_process_handle(process: Any) -> int | None:
    """Return the underlying Windows process HANDLE from Popen or asyncio Process."""
    if os.name != "nt" or process is None:
        return None
    direct = getattr(process, "_handle", None)
    if direct is not None:
        try:
            value = int(direct)
            return value if value > 0 else None
        except (TypeError, ValueError):
            pass
    transport = getattr(process, "_transport", None)
    inner = getattr(transport, "_proc", None) if transport is not None else None
    inner_handle = getattr(inner, "_handle", None) if inner is not None else None
    if inner_handle is not None:
        try:
            value = int(inner_handle)
            return value if value > 0 else None
        except (TypeError, ValueError):
            pass
    return None


class WindowsProcessJob:
    """Pure-ctypes Windows Job Object that traps an entire process tree."""

    def __init__(self) -> None:
        self._handle: int | None = None
        self.assigned: bool = False
        if os.name != "nt" or _kernel32 is None:
            return
        sa = _SECURITY_ATTRIBUTES()
        sa.nLength = ctypes.sizeof(_SECURITY_ATTRIBUTES)
        sa.lpSecurityDescriptor = None
        sa.bInheritHandle = False  # Never let children inherit the Job handle.
        handle = _kernel32.CreateJobObjectW(ctypes.byref(sa), None)
        if not handle:
            err = ctypes.get_last_error()
            logger.debug("[SubprocessKit] CreateJobObjectW failed winerr=%s", err)
            return
        info = _JOBOBJECT_EXTENDED_LIMIT_INFORMATION()
        info.BasicLimitInformation.LimitFlags = _JOB_LIMIT_FLAGS
        ok = _kernel32.SetInformationJobObject(
            handle,
            _JOB_OBJECT_EXTENDED_LIMIT_INFORMATION,
            ctypes.byref(info),
            ctypes.sizeof(info),
        )
        if not ok:
            err = ctypes.get_last_error()
            _kernel32.CloseHandle(handle)
            logger.debug("[SubprocessKit] SetInformationJobObject failed winerr=%s", err)
            return
        self._handle = int(handle)

    @property
    def active(self) -> bool:
        return self._handle is not None

    def assign_handle(self, process_handle: int) -> bool:
        if self._handle is None or not process_handle or _kernel32 is None:
            return False
        ok = bool(_kernel32.AssignProcessToJobObject(self._handle, process_handle))
        if ok:
            self.assigned = True
            return True
        err = ctypes.get_last_error()
        logger.debug(
            "[SubprocessKit] AssignProcessToJobObject fell back winerr=%s", err
        )
        return False

    def assign_process(self, process: Any) -> bool:
        if self._handle is None or _kernel32 is None:
            return False
        handle = _extract_process_handle(process)
        if handle is not None:
            return self.assign_handle(handle)
        pid = getattr(process, "pid", None)
        if not pid:
            return False
        opened = _kernel32.OpenProcess(
            _PROCESS_SET_QUOTA | _PROCESS_TERMINATE, False, int(pid)
        )
        if not opened:
            return False
        try:
            return self.assign_handle(int(opened))
        finally:
            _kernel32.CloseHandle(opened)

    def active_process_count(self) -> int | None:
        if self._handle is None or _kernel32 is None:
            return None
        info = _JOBOBJECT_BASIC_ACCOUNTING_INFORMATION()
        returned = wintypes.DWORD(0)
        ok = _kernel32.QueryInformationJobObject(
            self._handle,
            _JOB_OBJECT_BASIC_ACCOUNTING_INFORMATION,
            ctypes.byref(info),
            ctypes.sizeof(info),
            ctypes.byref(returned),
        )
        if not ok:
            return None
        return int(info.ActiveProcesses)

    def wait_until_empty_sync(self, timeout: float = 2.0) -> bool:
        if self._handle is None or not self.assigned:
            return True
        deadline = time.monotonic() + max(0.05, float(timeout))
        delay = 0.01
        while True:
            count = self.active_process_count()
            if count is None or count == 0:
                return True
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return False
            time.sleep(min(delay, remaining))
            delay = min(0.05, delay * 1.5)

    async def wait_until_empty_async(self, timeout: float = 2.0) -> bool:
        if self._handle is None or not self.assigned:
            return True
        deadline = time.monotonic() + max(0.05, float(timeout))
        delay = 0.01
        while True:
            count = self.active_process_count()
            if count is None or count == 0:
                return True
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return False
            await asyncio.sleep(min(delay, remaining))
            delay = min(0.05, delay * 1.5)

    def terminate_sync(self, exit_code: int = 1, *, wait_zero_timeout: float = 2.0) -> bool:
        if self._handle is None or _kernel32 is None or not self.assigned:
            return False
        ok = bool(_kernel32.TerminateJobObject(self._handle, int(exit_code)))
        self.wait_until_empty_sync(timeout=wait_zero_timeout)
        return ok

    async def terminate_async(self, exit_code: int = 1, *, wait_zero_timeout: float = 2.0) -> bool:
        if self._handle is None or _kernel32 is None or not self.assigned:
            return False
        ok = bool(_kernel32.TerminateJobObject(self._handle, int(exit_code)))
        await self.wait_until_empty_async(timeout=wait_zero_timeout)
        return ok

    def close(self) -> None:
        handle = self._handle
        self._handle = None
        self.assigned = False
        if handle is not None and _kernel32 is not None:
            try:
                _kernel32.CloseHandle(handle)
            except OSError:
                pass

    def __del__(self) -> None:
        self.close()


# ---------------------------------------------------------------------------
# Spawn kwargs & process tree termination
# ---------------------------------------------------------------------------

def hidden_subprocess_kwargs(
    *,
    new_process_group: bool = True,
    suspended: bool = False,
) -> dict[str, Any]:
    """Return platform kwargs that hide console windows and isolate process trees."""
    if os.name == "nt":
        flags = _CREATE_NO_WINDOW
        if new_process_group:
            flags |= _CREATE_NEW_PROCESS_GROUP
        if suspended and _can_resume_suspended():
            flags |= _CREATE_SUSPENDED
        startupinfo = subprocess.STARTUPINFO()
        startupinfo.dwFlags |= _STARTF_USESHOWWINDOW
        startupinfo.wShowWindow = _SW_HIDE
        return {"creationflags": flags, "startupinfo": startupinfo}
    return {"start_new_session": True}


def _taskkill_tree_sync(pid: int) -> None:
    if os.name != "nt" or not pid:
        return
    try:
        subprocess.run(
            ["taskkill", "/F", "/T", "/PID", str(int(pid))],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=3.0,
            check=False,
            **hidden_subprocess_kwargs(new_process_group=False, suspended=False),
        )
    except Exception:
        pass


def _close_process_pipes(process: Any) -> None:
    for attr in ("stdin", "stdout", "stderr"):
        stream = getattr(process, attr, None)
        if stream is None:
            continue
        close = getattr(stream, "close", None)
        if callable(close):
            try:
                close()
            except Exception:
                pass


def terminate_process_tree_sync(
    process: Any,
    *,
    job: WindowsProcessJob | None = None,
    grace_seconds: float = 0.0,
    wait_timeout: float = 3.0,
) -> None:
    """Kill ``process`` and every descendant, waiting up to ``wait_timeout`` for exit."""
    if process is None:
        if job is not None:
            job.close()
        return
    try:
        still_running = process.poll() is None if hasattr(process, "poll") else process.returncode is None
        if still_running and grace_seconds > 0:
            try:
                if os.name == "nt":
                    process.terminate()
                else:
                    os.killpg(os.getpgid(process.pid), signal.SIGTERM)
            except (OSError, ProcessLookupError):
                pass
            try:
                process.wait(timeout=grace_seconds)
                still_running = False
            except Exception:
                still_running = process.poll() is None if hasattr(process, "poll") else process.returncode is None

        if job is not None and job.assigned:
            # Always terminate the job even if direct child already exited so
            # orphaned grandchildren (e.g. ffmpeg.exe) cannot outlive it.
            job.terminate_sync(exit_code=1, wait_zero_timeout=min(2.0, max(0.2, wait_timeout)))
        elif still_running:
            if os.name == "nt":
                _taskkill_tree_sync(process.pid)
            else:
                try:
                    os.killpg(os.getpgid(process.pid), signal.SIGKILL)
                except (OSError, ProcessLookupError):
                    pass
            try:
                process.kill()
            except (OSError, ProcessLookupError):
                pass

        _close_process_pipes(process)
        if hasattr(process, "wait"):
            try:
                process.wait(timeout=max(0.2, float(wait_timeout)))
            except Exception:
                pass
    finally:
        if job is not None:
            job.close()


async def terminate_process_tree_async(
    process: Any,
    *,
    job: WindowsProcessJob | None = None,
    grace_seconds: float = 0.0,
    wait_timeout: float = 3.0,
) -> None:
    """Asynchronously kill ``process`` and every descendant with bounded wait."""
    if process is None:
        if job is not None:
            job.close()
        return
    try:
        still_running = process.returncode is None
        if still_running and grace_seconds > 0:
            try:
                if os.name == "nt":
                    process.terminate()
                else:
                    os.killpg(os.getpgid(process.pid), signal.SIGTERM)
            except (OSError, ProcessLookupError):
                pass
            try:
                await asyncio.wait_for(process.wait(), timeout=grace_seconds)
                still_running = False
            except (asyncio.TimeoutError, OSError):
                still_running = process.returncode is None

        if job is not None and job.assigned:
            await job.terminate_async(
                exit_code=1,
                wait_zero_timeout=min(2.0, max(0.2, wait_timeout)),
            )
        elif still_running:
            pid = getattr(process, "pid", None)
            if os.name == "nt":
                if pid:
                    await asyncio.to_thread(_taskkill_tree_sync, pid)
            else:
                if pid:
                    try:
                        os.killpg(os.getpgid(pid), signal.SIGKILL)
                    except (OSError, ProcessLookupError):
                        pass
            kill_fn = getattr(process, "kill", None)
            if callable(kill_fn):
                try:
                    kill_fn()
                except (OSError, ProcessLookupError):
                    pass

        # Reap the direct child with a strict upper bound so a broken pipe
        # can never wedge shutdown or timeout recovery.
        wait_fn = getattr(process, "wait", None)
        comm_fn = getattr(process, "communicate", None)
        if callable(wait_fn):
            if process.returncode is None or still_running:
                try:
                    await asyncio.wait_for(wait_fn(), timeout=max(0.2, float(wait_timeout)))
                except (asyncio.TimeoutError, OSError):
                    pass
        elif callable(comm_fn):
            try:
                await asyncio.wait_for(comm_fn(), timeout=max(0.2, float(wait_timeout)))
            except (asyncio.TimeoutError, OSError):
                pass
        _close_process_pipes(process)
    finally:
        if job is not None:
            job.close()


_BACKGROUND_CLEANUP_TASKS: set[asyncio.Task[Any]] = set()


def _track_cleanup_task(task: asyncio.Task[Any]) -> asyncio.Task[Any]:
    """Keep a strong reference to shielded cleanup tasks until completion."""
    _BACKGROUND_CLEANUP_TASKS.add(task)
    task.add_done_callback(_BACKGROUND_CLEANUP_TASKS.discard)
    return task


def _attach_job_and_resume(
    process: Any,
    job: WindowsProcessJob | None,
    was_suspended: bool,
    *,
    host_job_attacher: Any = attach_process_to_host_job,
) -> None:
    """Bind ``process`` to host + per-task Job Objects and always resume if suspended."""
    handle = _extract_process_handle(process)
    try:
        # Attach to the process-wide host Job Object first (outer crash-safety net)
        # before nesting the fresh per-task WindowsProcessJob inside it on Windows 8+.
        if os.name == "nt" and callable(host_job_attacher):
            try:
                host_job_attacher(process)
            except Exception:
                pass
        if job is not None and job.active:
            if handle is not None:
                job.assign_handle(handle)
            elif getattr(process, "pid", None):
                job.assign_process(process)
    finally:
        if was_suspended:
            resumed = False
            if handle is not None:
                resumed = _resume_process_handle(handle)
            else:
                pid = getattr(process, "pid", None)
                if pid and _kernel32 is not None:
                    opened = _kernel32.OpenProcess(
                        _PROCESS_SUSPEND_RESUME, False, int(pid)
                    )
                    if opened:
                        try:
                            resumed = _resume_process_handle(int(opened))
                        finally:
                            try:
                                _kernel32.CloseHandle(opened)
                            except Exception:
                                pass
            if not resumed:
                # Never leave a suspended process orphaned.
                if job is not None and job.assigned:
                    try:
                        job.terminate_sync(exit_code=1, wait_zero_timeout=0.5)
                    except Exception:
                        pass
                kill_fn = getattr(process, "kill", None)
                killed = False
                if callable(kill_fn):
                    try:
                        kill_fn()
                        killed = True
                    except Exception:
                        pass
                if not killed:
                    pid = getattr(process, "pid", None)
                    if pid and (job is None or not job.assigned):
                        _taskkill_tree_sync(int(pid))
                raise OSError("Failed to resume suspended Windows child process")


@dataclass
class ManagedAsyncProcess:
    """Async subprocess paired with its Windows Job Object for tree-safe lifecycle."""

    process: asyncio.subprocess.Process
    job: WindowsProcessJob | None = None

    async def terminate_tree(
        self,
        *,
        grace_seconds: float = 0.0,
        wait_timeout: float = 3.0,
    ) -> None:
        await terminate_process_tree_async(
            self.process,
            job=self.job,
            grace_seconds=grace_seconds,
            wait_timeout=wait_timeout,
        )

    async def finalize(self, *, wait_zero_timeout: float = 1.5) -> None:
        """Ensure no grandchild remains after normal exit and release the Job handle."""
        try:
            if self.job is not None and self.job.assigned:
                count = self.job.active_process_count()
                if count and count > 0:
                    await self.job.terminate_async(exit_code=1, wait_zero_timeout=wait_zero_timeout)
        finally:
            if self.job is not None:
                self.job.close()

    async def __aenter__(self) -> ManagedAsyncProcess:
        return self

    async def __aexit__(self, exc_type, exc, tb) -> None:
        if self.process.returncode is None or exc_type is not None:
            await self.terminate_tree()
        else:
            await self.finalize()


async def spawn_managed_subprocess_async(
    *args: str,
    cwd: str | Path | None = None,
    env: Mapping[str, str] | None = None,
    stdin: Any = asyncio.subprocess.DEVNULL,
    stdout: Any = asyncio.subprocess.PIPE,
    stderr: Any = asyncio.subprocess.PIPE,
    use_job: bool = True,
    host_job_attacher: Any = attach_process_to_host_job,
) -> ManagedAsyncProcess:
    """Start an asyncio subprocess bound to host + per-task Windows Job Objects with zero console window."""
    job = WindowsProcessJob() if (os.name == "nt" and use_job) else None
    use_suspended = bool(job is not None and job.active and _can_resume_suspended())
    kwargs = hidden_subprocess_kwargs(new_process_group=True, suspended=use_suspended)
    if cwd is not None:
        kwargs["cwd"] = str(cwd)
    if env is not None:
        kwargs["env"] = dict(env)

    async def _cleanup_aborted_spawn() -> None:
        spawned: Any = None
        try:
            spawned = await spawning
            try:
                _attach_job_and_resume(
                    spawned, job, use_suspended, host_job_attacher=host_job_attacher
                )
            except Exception:
                pass
            await terminate_process_tree_async(spawned, job=job, wait_timeout=2.0)
        except Exception:
            pass
        finally:
            if job is not None:
                job.close()

    async def _cleanup_attached(proc: Any) -> None:
        try:
            await terminate_process_tree_async(proc, job=job, wait_timeout=2.0)
        except Exception:
            pass
        finally:
            if job is not None:
                job.close()

    # Shield creation so an intervening cancellation cannot orphan the spawned handle.
    spawning = asyncio.ensure_future(
        asyncio.create_subprocess_exec(
            *args,
            stdin=stdin,
            stdout=stdout,
            stderr=stderr,
            **kwargs,
        )
    )
    try:
        process = await asyncio.shield(spawning)
    except BaseException:
        cleanup = _track_cleanup_task(asyncio.ensure_future(_cleanup_aborted_spawn()))
        try:
            await asyncio.shield(cleanup)
        finally:
            if job is not None:
                job.close()
        raise

    try:
        _attach_job_and_resume(
            process, job, use_suspended, host_job_attacher=host_job_attacher
        )
    except BaseException:
        cleanup = _track_cleanup_task(asyncio.ensure_future(_cleanup_attached(process)))
        try:
            await asyncio.shield(cleanup)
        finally:
            if job is not None:
                job.close()
        raise

    return ManagedAsyncProcess(process=process, job=job)


@dataclass(frozen=True)
class SubprocessOutcome:
    returncode: int
    stdout: bytes
    stderr: bytes


async def run_managed_subprocess_async(
    *args: str,
    timeout: float,
    input_bytes: bytes | None = None,
    cwd: str | Path | None = None,
    env: Mapping[str, str] | None = None,
    stdout: Any = asyncio.subprocess.PIPE,
    stderr: Any = asyncio.subprocess.PIPE,
    use_job: bool = True,
    host_job_attacher: Any = attach_process_to_host_job,
) -> SubprocessOutcome:
    """Run an async subprocess with hard timeout and guaranteed tree teardown on BaseException."""
    stdin = asyncio.subprocess.PIPE if input_bytes is not None else asyncio.subprocess.DEVNULL
    managed = await spawn_managed_subprocess_async(
        *args,
        cwd=cwd,
        env=env,
        stdin=stdin,
        stdout=stdout,
        stderr=stderr,
        use_job=use_job,
        host_job_attacher=host_job_attacher,
    )
    try:
        out, err = await asyncio.wait_for(
            managed.process.communicate(input_bytes),
            timeout=max(0.05, float(timeout)),
        )
        return SubprocessOutcome(
            returncode=int(managed.process.returncode or 0),
            stdout=out or b"",
            stderr=err or b"",
        )
    except BaseException:
        await managed.terminate_tree(wait_timeout=3.0)
        raise
    finally:
        if managed.process.returncode is None:
            await managed.terminate_tree(wait_timeout=3.0)
        else:
            await managed.finalize()


def run_managed_subprocess_sync(
    args: Sequence[str],
    *,
    timeout: float,
    input_bytes: bytes | None = None,
    cwd: str | Path | None = None,
    env: Mapping[str, str] | None = None,
    stdout: Any = subprocess.PIPE,
    stderr: Any = subprocess.PIPE,
    use_job: bool = True,
    host_job_attacher: Any = attach_process_to_host_job,
) -> SubprocessOutcome:
    """Run a sync subprocess inside host + per-task Job Objects (Windows) / session (POSIX) with tree kill."""
    job = WindowsProcessJob() if (os.name == "nt" and use_job) else None
    use_suspended = bool(job is not None and job.active and _can_resume_suspended())
    kwargs = hidden_subprocess_kwargs(new_process_group=True, suspended=use_suspended)
    if cwd is not None:
        kwargs["cwd"] = str(cwd)
    if env is not None:
        kwargs["env"] = dict(env)
    stdin = subprocess.PIPE if input_bytes is not None else subprocess.DEVNULL

    process = subprocess.Popen(
        list(args),
        stdin=stdin,
        stdout=stdout,
        stderr=stderr,
        **kwargs,
    )
    try:
        _attach_job_and_resume(
            process, job, use_suspended, host_job_attacher=host_job_attacher
        )
        out, err = process.communicate(
            input=input_bytes,
            timeout=max(0.05, float(timeout)),
        )
        return SubprocessOutcome(
            returncode=int(process.returncode or 0),
            stdout=out or b"",
            stderr=err or b"",
        )
    except BaseException:
        terminate_process_tree_sync(process, job=job, wait_timeout=3.0)
        raise
    finally:
        if process.poll() is None:
            terminate_process_tree_sync(process, job=job, wait_timeout=3.0)
        elif job is not None:
            try:
                count = job.active_process_count()
                if count and count > 0:
                    job.terminate_sync(exit_code=1, wait_zero_timeout=1.5)
            finally:
                job.close()


# ---------------------------------------------------------------------------
# Windows-safe atomic replacement, deletion, and temporary directory
# ---------------------------------------------------------------------------

def _is_transient_win_lock(exc: OSError) -> bool:
    if isinstance(exc, PermissionError):
        return True
    winerror = getattr(exc, "winerror", None)
    return winerror in _WIN_TRANSIENT_ERRNOS


def atomic_replace_win_safe(
    src: str | Path,
    dst: str | Path,
    *,
    retries: int = 5,
    delays: Sequence[float] = _WIN_RETRY_DELAYS,
) -> None:
    """Atomically replace ``dst`` with ``src``, retrying transient Windows sharing locks."""
    attempts = max(1, int(retries))
    last_exc: OSError | None = None
    for attempt in range(attempts):
        try:
            os.replace(src, dst)
            return
        except OSError as exc:
            last_exc = exc
            if not _is_transient_win_lock(exc) or attempt >= attempts - 1:
                raise
            delay = delays[min(attempt, len(delays) - 1)] if delays else 0.05
            time.sleep(delay)
    if last_exc is not None:
        raise last_exc


def unlink_win_safe(
    path: str | Path,
    *,
    retries: int = 4,
    delays: Sequence[float] = _WIN_RETRY_DELAYS,
    ignore_errors: bool = True,
) -> bool:
    """Remove a file with transient Windows lock retries; returns True if absent/deleted."""
    target = Path(path)
    attempts = max(1, int(retries))
    for attempt in range(attempts):
        try:
            target.unlink(missing_ok=True)
            return True
        except FileNotFoundError:
            return True
        except OSError as exc:
            if not _is_transient_win_lock(exc) or attempt >= attempts - 1:
                if ignore_errors:
                    return False
                raise
            delay = delays[min(attempt, len(delays) - 1)] if delays else 0.05
            time.sleep(delay)
    return False


def rmtree_win_safe(
    path: str | Path,
    *,
    retries: int = 4,
    delays: Sequence[float] = _WIN_RETRY_DELAYS,
    ignore_errors: bool = True,
) -> bool:
    """Recursively delete ``path`` with bounded Windows lock retries."""
    target = Path(path)
    if not target.exists():
        return True
    attempts = max(1, int(retries))
    for attempt in range(attempts):
        try:
            shutil.rmtree(target)
            return True
        except FileNotFoundError:
            return True
        except OSError as exc:
            if not _is_transient_win_lock(exc) or attempt >= attempts - 1:
                if ignore_errors:
                    shutil.rmtree(target, ignore_errors=True)
                    return not target.exists()
                raise
            delay = delays[min(attempt, len(delays) - 1)] if delays else 0.05
            time.sleep(delay)
    return not target.exists()


class SafeTemporaryDirectory:
    """Context manager like ``tempfile.TemporaryDirectory`` that never leaks ``WinError 32``."""

    def __init__(
        self,
        *,
        prefix: str = "tmp-",
        dir: str | Path | None = None,
        retries: int = 4,
    ) -> None:
        self._retries = max(1, int(retries))
        self.name = tempfile.mkdtemp(prefix=prefix, dir=str(dir) if dir is not None else None)

    def cleanup(self) -> bool:
        return rmtree_win_safe(self.name, retries=self._retries, ignore_errors=True)

    def __enter__(self) -> str:
        return self.name

    def __exit__(self, exc_type, exc, tb) -> None:
        # Never mask an active business exception with a Windows directory cleanup lock error.
        self.cleanup()
