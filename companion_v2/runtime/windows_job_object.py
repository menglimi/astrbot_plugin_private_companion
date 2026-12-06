"""Pure-stdlib Windows Job Object lifecycle manager for external subprocess trees.

On Windows, assigning spawned child processes to a Job Object configured with
``JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE`` guarantees that the NT kernel terminates
every child and descendant process automatically if the host process crashes,
is forcefully terminated, or closes the job handle.

On non-Windows platforms (Linux / macOS), all APIs are lightweight no-ops and
do not import ``ctypes``.
"""

from __future__ import annotations

import logging
import subprocess
import sys
import threading
from typing import Any

logger = logging.getLogger(__name__)

# Win32 Job Object constants (winnt.h / jobapi2.h)
JOB_OBJECT_INFO_CLASS_EXTENDED_LIMIT = 9  # JobObjectExtendedLimitInformation
JOB_OBJECT_LIMIT_BREAKAWAY_OK = 0x00000800
JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x00002000
DEFAULT_JOB_LIMIT_FLAGS = (
    JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE | JOB_OBJECT_LIMIT_BREAKAWAY_OK
)

# Minimum process rights required by AssignProcessToJobObject (MSDN)
PROCESS_TERMINATE = 0x0001
PROCESS_SET_QUOTA = 0x0100
PROCESS_ASSIGN_JOB_RIGHTS = PROCESS_SET_QUOTA | PROCESS_TERMINATE

# Expected Win32 ABI struct sizes (bytes) keyed by pointer width (4=x86, 8=x64/arm64)
EXPECTED_STRUCT_SIZES: dict[int, dict[str, int]] = {
    4: {
        "JOBOBJECT_BASIC_LIMIT_INFORMATION": 48,
        "IO_COUNTERS": 48,
        "JOBOBJECT_EXTENDED_LIMIT_INFORMATION": 112,
    },
    8: {
        "JOBOBJECT_BASIC_LIMIT_INFORMATION": 64,
        "IO_COUNTERS": 48,
        "JOBOBJECT_EXTENDED_LIMIT_INFORMATION": 144,
    },
}

_WIN32_API_LOCK = threading.Lock()
_WIN32_API_CACHE: Any | None = None
_WIN32_API_FAILED = False

_HOST_JOB_LOCK = threading.Lock()
_HOST_JOB: WindowsJobObject | None = None


def _build_win32_structures() -> tuple[type, type, type]:
    """Define 32-bit and 64-bit ABI-exact Win32 Job Object ctypes structures."""
    import ctypes

    class JOBOBJECT_BASIC_LIMIT_INFORMATION(ctypes.Structure):
        _fields_ = [
            ("PerProcessUserTimeLimit", ctypes.c_int64),
            ("PerJobUserTimeLimit", ctypes.c_int64),
            ("LimitFlags", ctypes.c_uint32),
            ("MinimumWorkingSetSize", ctypes.c_size_t),
            ("MaximumWorkingSetSize", ctypes.c_size_t),
            ("ActiveProcessLimit", ctypes.c_uint32),
            ("Affinity", ctypes.c_size_t),
            ("PriorityClass", ctypes.c_uint32),
            ("SchedulingClass", ctypes.c_uint32),
        ]

    class IO_COUNTERS(ctypes.Structure):
        _fields_ = [
            ("ReadOperationCount", ctypes.c_uint64),
            ("WriteOperationCount", ctypes.c_uint64),
            ("OtherOperationCount", ctypes.c_uint64),
            ("ReadTransferCount", ctypes.c_uint64),
            ("WriteTransferCount", ctypes.c_uint64),
            ("OtherTransferCount", ctypes.c_uint64),
        ]

    class JOBOBJECT_EXTENDED_LIMIT_INFORMATION(ctypes.Structure):
        _fields_ = [
            ("BasicLimitInformation", JOBOBJECT_BASIC_LIMIT_INFORMATION),
            ("IoInfo", IO_COUNTERS),
            ("ProcessMemoryLimit", ctypes.c_size_t),
            ("JobMemoryLimit", ctypes.c_size_t),
            ("PeakProcessMemoryUsed", ctypes.c_size_t),
            ("PeakJobMemoryUsed", ctypes.c_size_t),
        ]

    return (
        JOBOBJECT_BASIC_LIMIT_INFORMATION,
        IO_COUNTERS,
        JOBOBJECT_EXTENDED_LIMIT_INFORMATION,
    )


def get_win32_struct_sizes() -> dict[str, int]:
    """Return actual ``ctypes.sizeof`` values for the Win32 Job Object structs."""
    import ctypes

    basic_cls, io_cls, ext_cls = _build_win32_structures()
    return {
        "pointer_size": ctypes.sizeof(ctypes.c_void_p),
        "JOBOBJECT_BASIC_LIMIT_INFORMATION": ctypes.sizeof(basic_cls),
        "IO_COUNTERS": ctypes.sizeof(io_cls),
        "JOBOBJECT_EXTENDED_LIMIT_INFORMATION": ctypes.sizeof(ext_cls),
    }


class _Win32JobApi:
    """Private kernel32 binding with explicit 64-bit-safe argtypes/restype."""

    __slots__ = (
        "basic_limit_cls",
        "io_counters_cls",
        "extended_limit_cls",
        "invalid_handle_value",
        "_kernel32",
        "_ctypes",
    )

    def __init__(self) -> None:
        import ctypes
        from ctypes import wintypes

        (
            self.basic_limit_cls,
            self.io_counters_cls,
            self.extended_limit_cls,
        ) = _build_win32_structures()

        ptr_size = ctypes.sizeof(ctypes.c_void_p)
        expected = EXPECTED_STRUCT_SIZES.get(ptr_size)
        if expected is not None:
            actual = {
                "JOBOBJECT_BASIC_LIMIT_INFORMATION": ctypes.sizeof(self.basic_limit_cls),
                "IO_COUNTERS": ctypes.sizeof(self.io_counters_cls),
                "JOBOBJECT_EXTENDED_LIMIT_INFORMATION": ctypes.sizeof(self.extended_limit_cls),
            }
            if actual != expected:
                raise RuntimeError(
                    f"Unexpected Win32 Job Object struct sizes for {ptr_size * 8}-bit: "
                    f"actual={actual}, expected={expected}"
                )

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

        kernel32.CreateJobObjectW.argtypes = [wintypes.LPVOID, wintypes.LPCWSTR]
        kernel32.CreateJobObjectW.restype = wintypes.HANDLE

        kernel32.SetInformationJobObject.argtypes = [
            wintypes.HANDLE,
            ctypes.c_int,
            wintypes.LPVOID,
            wintypes.DWORD,
        ]
        kernel32.SetInformationJobObject.restype = wintypes.BOOL

        kernel32.OpenProcess.argtypes = [
            wintypes.DWORD,
            wintypes.BOOL,
            wintypes.DWORD,
        ]
        kernel32.OpenProcess.restype = wintypes.HANDLE

        kernel32.AssignProcessToJobObject.argtypes = [
            wintypes.HANDLE,
            wintypes.HANDLE,
        ]
        kernel32.AssignProcessToJobObject.restype = wintypes.BOOL

        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel32.CloseHandle.restype = wintypes.BOOL

        self._kernel32 = kernel32
        self._ctypes = ctypes
        self.invalid_handle_value = ctypes.c_void_p(-1).value

    def is_valid_handle(self, handle: Any) -> bool:
        return bool(handle) and handle != self.invalid_handle_value

    def create_job(self, name: str | None = None) -> tuple[Any, int]:
        handle = self._kernel32.CreateJobObjectW(None, name)
        if not self.is_valid_handle(handle):
            return None, self._ctypes.get_last_error()
        return handle, 0

    def set_extended_limits(self, job_handle: Any, limit_flags: int) -> tuple[bool, int]:
        info = self.extended_limit_cls()
        info.BasicLimitInformation.LimitFlags = int(limit_flags)
        ok = bool(
            self._kernel32.SetInformationJobObject(
                job_handle,
                JOB_OBJECT_INFO_CLASS_EXTENDED_LIMIT,
                self._ctypes.byref(info),
                self._ctypes.sizeof(info),
            )
        )
        return ok, 0 if ok else self._ctypes.get_last_error()

    def open_process(self, pid: int, access: int = PROCESS_ASSIGN_JOB_RIGHTS) -> tuple[Any, int]:
        handle = self._kernel32.OpenProcess(int(access), False, int(pid))
        if not self.is_valid_handle(handle):
            return None, self._ctypes.get_last_error()
        return handle, 0

    def assign_process(self, job_handle: Any, process_handle: Any) -> tuple[bool, int]:
        ok = bool(self._kernel32.AssignProcessToJobObject(job_handle, process_handle))
        return ok, 0 if ok else self._ctypes.get_last_error()

    def close_handle(self, handle: Any) -> bool:
        if not self.is_valid_handle(handle):
            return False
        return bool(self._kernel32.CloseHandle(handle))


def _load_win32_api() -> _Win32JobApi | None:
    """Lazily initialize the kernel32 Job Object binding on Windows only."""
    global _WIN32_API_CACHE, _WIN32_API_FAILED
    if sys.platform != "win32":
        return None
    if _WIN32_API_CACHE is not None:
        return _WIN32_API_CACHE
    if _WIN32_API_FAILED:
        return None
    with _WIN32_API_LOCK:
        if _WIN32_API_CACHE is not None:
            return _WIN32_API_CACHE
        if _WIN32_API_FAILED:
            return None
        try:
            _WIN32_API_CACHE = _Win32JobApi()
        except Exception as exc:
            _WIN32_API_FAILED = True
            logger.debug("[WindowsJobObject] kernel32 Job API unavailable: %s", exc)
            return None
        return _WIN32_API_CACHE


def _extract_live_pid(proc_or_pid: Any) -> int | None:
    """Extract a positive integer PID from a PID or subprocess handle if still live."""
    if proc_or_pid is None or isinstance(proc_or_pid, bool):
        return None
    if isinstance(proc_or_pid, int):
        return proc_or_pid if proc_or_pid > 0 else None
    if getattr(proc_or_pid, "returncode", None) is not None:
        return None
    pid = getattr(proc_or_pid, "pid", None)
    if isinstance(pid, bool) or not isinstance(pid, int) or pid <= 0:
        return None
    return pid


class WindowsJobObject:
    """Thread-safe, context-managed Windows Job Object wrapper.

    Safely degrades to an inert no-op on non-Windows platforms or when the
    OS environment disallows Job Object creation/assignment.
    """

    def __init__(
        self,
        *,
        limit_flags: int = DEFAULT_JOB_LIMIT_FLAGS,
        name: str | None = None,
        _api: Any | None = None,
    ) -> None:
        self._lock = threading.Lock()
        self._api = _api if _api is not None else _load_win32_api()
        self._handle: Any | None = None
        self._closed = False
        self._limit_flags = 0

        if self._api is None:
            return

        try:
            handle, err = self._api.create_job(name)
            if handle is None:
                logger.debug("[WindowsJobObject] CreateJobObjectW failed (winerr=%s)", err)
                return

            applied_flags = int(limit_flags)
            ok, err = self._api.set_extended_limits(handle, applied_flags)
            if (
                not ok
                and (applied_flags & JOB_OBJECT_LIMIT_BREAKAWAY_OK)
                and (applied_flags & JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE)
            ):
                fallback_flags = applied_flags & ~JOB_OBJECT_LIMIT_BREAKAWAY_OK
                ok, err = self._api.set_extended_limits(handle, fallback_flags)
                if ok:
                    applied_flags = fallback_flags

            if not ok:
                logger.debug(
                    "[WindowsJobObject] SetInformationJobObject failed (winerr=%s)",
                    err,
                )
                try:
                    self._api.close_handle(handle)
                except Exception:
                    pass
                return

            self._handle = handle
            self._limit_flags = applied_flags
        except Exception as exc:
            logger.debug("[WindowsJobObject] initialization degraded safely: %s", exc)
            self._handle = None
            self._limit_flags = 0

    @property
    def active(self) -> bool:
        with self._lock:
            return self._handle is not None and not self._closed

    @property
    def closed(self) -> bool:
        with self._lock:
            return self._closed

    @property
    def limit_flags(self) -> int:
        with self._lock:
            return self._limit_flags if self._handle is not None and not self._closed else 0

    def assign_pid(self, pid: int) -> bool:
        """Assign an existing OS process (and its future descendants) to this job."""
        if isinstance(pid, bool) or not isinstance(pid, int) or pid <= 0:
            return False
        with self._lock:
            if self._closed or self._handle is None or self._api is None:
                return False
            proc_handle = None
            try:
                proc_handle, err = self._api.open_process(pid, PROCESS_ASSIGN_JOB_RIGHTS)
                if proc_handle is None:
                    logger.debug(
                        "[WindowsJobObject] OpenProcess(pid=%s) skipped (winerr=%s)",
                        pid,
                        err,
                    )
                    return False
                ok, err = self._api.assign_process(self._handle, proc_handle)
                if not ok:
                    logger.debug(
                        "[WindowsJobObject] AssignProcessToJobObject(pid=%s) degraded (winerr=%s)",
                        pid,
                        err,
                    )
                    return False
                return True
            except Exception as exc:
                logger.debug(
                    "[WindowsJobObject] assign_pid(pid=%s) degraded safely: %s",
                    pid,
                    exc,
                )
                return False
            finally:
                if proc_handle is not None:
                    try:
                        self._api.close_handle(proc_handle)
                    except Exception:
                        pass

    def assign_process(self, proc_or_pid: Any) -> bool:
        """Assign a ``Popen``, ``asyncio.subprocess.Process``, or integer PID."""
        pid = _extract_live_pid(proc_or_pid)
        if pid is None:
            return False
        return self.assign_pid(pid)

    def close(self) -> None:
        """Idempotently close the Job Object handle (terminating active jobs)."""
        with self._lock:
            handle = self._handle
            self._handle = None
            self._limit_flags = 0
            self._closed = True
            api = self._api
        if handle is not None and api is not None:
            try:
                api.close_handle(handle)
            except Exception as exc:
                logger.debug("[WindowsJobObject] CloseHandle ignored error: %s", exc)

    def __enter__(self) -> WindowsJobObject:
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.close()

    def __del__(self) -> None:
        is_finalizing = getattr(sys, "is_finalizing", None)
        if callable(is_finalizing) and is_finalizing():
            return
        try:
            self.close()
        except Exception:
            pass


def get_host_job_object() -> WindowsJobObject:
    """Return the process-wide lazy singleton Job Object for host subprocesses."""
    if sys.platform != "win32":
        return WindowsJobObject()
    global _HOST_JOB
    job = _HOST_JOB
    if job is not None and not job.closed:
        return job
    with _HOST_JOB_LOCK:
        job = _HOST_JOB
        if job is None or job.closed:
            job = WindowsJobObject()
            _HOST_JOB = job
        return job


def attach_process_to_host_job(proc_or_pid: Any) -> bool:
    """Attach a live subprocess or PID to the host Job Object (never raises)."""
    if sys.platform != "win32":
        return False
    try:
        return get_host_job_object().assign_process(proc_or_pid)
    except Exception as exc:
        logger.debug("[WindowsJobObject] attach_process_to_host_job degraded: %s", exc)
        return False


def close_host_job_object() -> None:
    """Close and clear the process-wide host Job Object singleton."""
    global _HOST_JOB
    with _HOST_JOB_LOCK:
        job = _HOST_JOB
        _HOST_JOB = None
    if job is not None:
        job.close()


def run_subprocess_in_host_job(
    *popenargs: Any,
    input: Any = None,
    capture_output: bool = False,
    timeout: float | None = None,
    check: bool = False,
    **kwargs: Any,
) -> subprocess.CompletedProcess:
    """Drop-in ``subprocess.run`` wrapper that attaches the child to the host Job Object."""
    if sys.platform != "win32":
        return subprocess.run(
            *popenargs,
            input=input,
            capture_output=capture_output,
            timeout=timeout,
            check=check,
            **kwargs,
        )

    if input is not None:
        if kwargs.get("stdin") is not None:
            raise ValueError("stdin and input arguments may not both be used.")
        kwargs["stdin"] = subprocess.PIPE

    if capture_output:
        if kwargs.get("stdout") is not None or kwargs.get("stderr") is not None:
            raise ValueError("stdout and stderr arguments may not be used with capture_output.")
        kwargs["stdout"] = subprocess.PIPE
        kwargs["stderr"] = subprocess.PIPE

    with subprocess.Popen(*popenargs, **kwargs) as process:
        attach_process_to_host_job(process)
        try:
            stdout, stderr = process.communicate(input, timeout=timeout)
        except subprocess.TimeoutExpired as exc:
            process.kill()
            if sys.platform == "win32":
                try:
                    exc.stdout, exc.stderr = process.communicate(timeout=2)
                except subprocess.TimeoutExpired:
                    pass
            else:
                process.wait()
            raise
        except BaseException:
            process.kill()
            raise
        retcode = process.poll()
        if retcode is None:
            retcode = process.wait()
        if check and retcode:
            raise subprocess.CalledProcessError(
                retcode,
                process.args,
                output=stdout,
                stderr=stderr,
            )
    return subprocess.CompletedProcess(process.args, retcode, stdout, stderr)
