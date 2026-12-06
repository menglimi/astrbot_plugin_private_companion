"""Unit and real Windows kernel tests for the pure-stdlib Windows Job Object manager."""

from __future__ import annotations

import ast
import asyncio
import ctypes
from ctypes import wintypes
from pathlib import Path
import subprocess
import sys
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from companion_v2.runtime import windows_job_object as wjo
from companion_v2.runtime.windows_job_object import (
    DEFAULT_JOB_LIMIT_FLAGS,
    EXPECTED_STRUCT_SIZES,
    JOB_OBJECT_LIMIT_BREAKAWAY_OK,
    JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE,
    WindowsJobObject,
    attach_process_to_host_job,
    close_host_job_object,
    get_host_job_object,
    get_win32_struct_sizes,
    run_subprocess_in_host_job,
)

ROOT = Path(__file__).resolve().parents[1]

WIRED_SUBPROCESS_FILES = (
    "astrbot_host/video/loader.py",
    "astrbot_host/video/decoder.py",
    "astrbot_host/video/compressor.py",
    "astrbot_host/audio/loader.py",
    "astrbot_host/files/loader.py",
    "astrbot_host/voice.py",
    "astrbot_host/native_extensions/game/runtime.py",
    "astrbot_host/native_extensions/game/tunnel.py",
    "astrbot_host/native_extensions/together/tunnel.py",
    "astrbot_host/native_extensions/together/speech_methods.py",
    "astrbot_host/native_extensions/live/soullink_runtime.py",
    "astrbot_host/native_extensions/live/common.py",
    "astrbot_host/native_extensions/live/speech_methods.py",
    "astrbot_host/native_extensions/reality/mihome_client.py",
)


def _is_windows_pid_alive(pid: int) -> bool:
    """Check whether a Windows PID is still running using SYNCHRONIZE + WaitForSingleObject."""
    if sys.platform != "win32" or pid <= 0:
        return False
    SYNCHRONIZE = 0x00100000
    WAIT_TIMEOUT = 0x00000102
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    kernel32.WaitForSingleObject.restype = wintypes.DWORD
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.CloseHandle.restype = wintypes.BOOL

    handle = kernel32.OpenProcess(SYNCHRONIZE, False, int(pid))
    if not handle:
        return False
    try:
        return kernel32.WaitForSingleObject(handle, 0) == WAIT_TIMEOUT
    finally:
        kernel32.CloseHandle(handle)


def _wait_windows_pid_exit(pid: int, timeout: float = 2.0) -> bool:
    """Wait up to ``timeout`` seconds for a Windows PID to terminate."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if not _is_windows_pid_alive(pid):
            return True
        time.sleep(0.02)
    return not _is_windows_pid_alive(pid)


def _force_kill_windows_pid(pid: int) -> None:
    """Best-effort fallback cleanup if a test assertion fails early."""
    if sys.platform != "win32" or pid <= 0:
        return
    try:
        subprocess.run(
            ["taskkill", "/F", "/T", "/PID", str(pid)],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=3,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            check=False,
        )
    except Exception:
        pass


class _FakeJobApi:
    """Deterministic Win32 Job API double for handle-leak and fallback verification."""

    def __init__(
        self,
        *,
        create_result: tuple[int | None, int] = (0x100000001, 0),
        set_limit_results: list[tuple[bool, int]] | None = None,
        open_result: tuple[int | None, int] = (0x200000002, 0),
        assign_result: tuple[bool, int] | Exception = (True, 0),
    ) -> None:
        self.create_result = create_result
        self.set_limit_results = list(set_limit_results or [(True, 0)])
        self.open_result = open_result
        self.assign_result = assign_result
        self.set_limit_calls: list[tuple[int, int]] = []
        self.open_calls: list[tuple[int, int]] = []
        self.assign_calls: list[tuple[int, int]] = []
        self.closed_handles: list[int] = []

    def create_job(self, name: str | None = None):
        return self.create_result

    def set_extended_limits(self, job_handle: int, limit_flags: int):
        self.set_limit_calls.append((job_handle, limit_flags))
        if self.set_limit_results:
            return self.set_limit_results.pop(0)
        return (False, 5)

    def open_process(self, pid: int, access: int):
        self.open_calls.append((pid, access))
        return self.open_result

    def assign_process(self, job_handle: int, process_handle: int):
        self.assign_calls.append((job_handle, process_handle))
        if isinstance(self.assign_result, Exception):
            raise self.assign_result
        return self.assign_result

    def close_handle(self, handle: int) -> bool:
        self.closed_handles.append(handle)
        return True


class WindowsJobObjectArchitectureAndContractTests(unittest.TestCase):
    def test_module_uses_pure_stdlib_and_no_top_level_ctypes_or_host_imports(self) -> None:
        stdlib_modules = getattr(sys, "stdlib_module_names", frozenset())
        for rel in (
            "companion_v2/runtime/__init__.py",
            "companion_v2/runtime/windows_job_object.py",
        ):
            source = (ROOT / rel).read_text(encoding="utf-8")
            tree = ast.parse(source, filename=rel)

            top_level_imports: set[str] = set()
            for node in tree.body:
                if isinstance(node, ast.Import):
                    top_level_imports.update(alias.name for alias in node.names)
                elif isinstance(node, ast.ImportFrom) and node.module:
                    top_level_imports.add(node.module)
            self.assertNotIn("ctypes", top_level_imports, rel)
            self.assertNotIn("ctypes.wintypes", top_level_imports, rel)

            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        top = alias.name.split(".", 1)[0]
                        self.assertNotIn(top, {"astrbot", "astrbot_host"}, rel)
                        if stdlib_modules:
                            self.assertIn(top, stdlib_modules, f"{rel} imports non-stdlib {alias.name}")
                elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                    top = node.module.split(".", 1)[0]
                    self.assertNotIn(top, {"astrbot", "astrbot_host"}, rel)
                    if stdlib_modules:
                        self.assertIn(top, stdlib_modules, f"{rel} imports non-stdlib {node.module}")

    def test_wiring_points_reference_host_job_helper(self) -> None:
        for rel in WIRED_SUBPROCESS_FILES:
            source = (ROOT / rel).read_text(encoding="utf-8-sig")
            tree = ast.parse(source, filename=rel)
            imported_names: set[str] = set()
            called_names: set[str] = set()
            for node in ast.walk(tree):
                if isinstance(node, ast.ImportFrom) and node.module == "companion_v2.runtime.windows_job_object":
                    imported_names.update(alias.name for alias in node.names)
                elif isinstance(node, ast.Name) and node.id in {
                    "attach_process_to_host_job",
                    "run_subprocess_in_host_job",
                }:
                    called_names.add(node.id)
            self.assertTrue(imported_names, f"{rel} missing windows_job_object import")
            self.assertTrue(imported_names & called_names, f"{rel} imported helper without using it")

    def test_win32_struct_sizes_and_alignment_match_platform_abi(self) -> None:
        sizes = get_win32_struct_sizes()
        ptr_size = sizes["pointer_size"]
        self.assertIn(ptr_size, EXPECTED_STRUCT_SIZES)
        expected = EXPECTED_STRUCT_SIZES[ptr_size]
        for name, expected_bytes in expected.items():
            self.assertEqual(sizes[name], expected_bytes, f"{name} size mismatch for {ptr_size * 8}-bit")

        basic_cls, io_cls, ext_cls = wjo._build_win32_structures()
        self.assertEqual(basic_cls.PerProcessUserTimeLimit.offset, 0)
        self.assertEqual(basic_cls.PerJobUserTimeLimit.offset, 8)
        self.assertEqual(basic_cls.LimitFlags.offset, 16)
        self.assertEqual(ext_cls.BasicLimitInformation.offset, 0)
        self.assertEqual(ext_cls.IoInfo.offset, expected["JOBOBJECT_BASIC_LIMIT_INFORMATION"])
        self.assertEqual(
            ext_cls.ProcessMemoryLimit.offset,
            expected["JOBOBJECT_BASIC_LIMIT_INFORMATION"] + expected["IO_COUNTERS"],
        )
        if ptr_size == 8:
            self.assertEqual(basic_cls.MinimumWorkingSetSize.offset, 24)
            self.assertEqual(basic_cls.MaximumWorkingSetSize.offset, 32)
            self.assertEqual(basic_cls.ActiveProcessLimit.offset, 40)
            self.assertEqual(basic_cls.Affinity.offset, 48)
            self.assertEqual(basic_cls.PriorityClass.offset, 56)
            self.assertEqual(basic_cls.SchedulingClass.offset, 60)
            self.assertEqual(ext_cls.PeakJobMemoryUsed.offset, 136)

    def test_non_windows_platforms_are_safe_noops(self) -> None:
        for fake_platform in ("linux", "darwin"):
            with self.subTest(platform=fake_platform), patch.object(wjo.sys, "platform", fake_platform):
                with WindowsJobObject() as job:
                    self.assertFalse(job.active)
                    self.assertEqual(job.limit_flags, 0)
                    self.assertFalse(job.assign_pid(12345))
                    self.assertFalse(job.assign_process(SimpleNamespace(pid=12345, returncode=None)))
                self.assertTrue(job.closed)
                self.assertFalse(attach_process_to_host_job(12345))
                self.assertFalse(get_host_job_object().active)

                with patch.object(wjo.subprocess, "run", return_value=subprocess.CompletedProcess(["ok"], 0)) as mocked_run:
                    completed = run_subprocess_in_host_job(["ok"], capture_output=True)
                    self.assertEqual(completed.returncode, 0)
                    mocked_run.assert_called_once()

    def test_assign_pid_always_closes_process_handle_and_degrades_safely(self) -> None:
        # 1. Success path closes process handle exactly once
        api = _FakeJobApi(open_result=(0x200000010, 0), assign_result=(True, 0))
        with WindowsJobObject(_api=api) as job:
            self.assertTrue(job.active)
            self.assertTrue(job.assign_pid(4321))
            self.assertEqual(api.open_calls, [(4321, wjo.PROCESS_ASSIGN_JOB_RIGHTS)])
            self.assertEqual(api.assign_calls, [(0x100000001, 0x200000010)])
            self.assertEqual(api.closed_handles, [0x200000010])
        self.assertEqual(api.closed_handles, [0x200000010, 0x100000001])

        # 2. AssignProcessToJobObject ACCESS_DENIED still closes process handle and returns False
        api_denied = _FakeJobApi(open_result=(0x200000020, 0), assign_result=(False, 5))
        with WindowsJobObject(_api=api_denied) as job:
            self.assertFalse(job.assign_pid(4322))
            self.assertEqual(api_denied.closed_handles, [0x200000020])
        self.assertEqual(api_denied.closed_handles, [0x200000020, 0x100000001])

        # 3. Unexpected exception inside assign_process still closes process handle and never raises
        api_boom = _FakeJobApi(open_result=(0x200000030, 0), assign_result=OSError("boom"))
        with WindowsJobObject(_api=api_boom) as job:
            self.assertFalse(job.assign_pid(4323))
            self.assertEqual(api_boom.closed_handles, [0x200000030])

        # 4. OpenProcess failure returns False without closing an invalid handle
        api_missing = _FakeJobApi(open_result=(None, 87))
        with WindowsJobObject(_api=api_missing) as job:
            self.assertFalse(job.assign_pid(999999))
            self.assertEqual(api_missing.closed_handles, [])
            self.assertEqual(api_missing.assign_calls, [])

    def test_breakaway_rejected_falls_back_to_kill_on_close_only(self) -> None:
        api = _FakeJobApi(set_limit_results=[(False, 5), (True, 0)])
        with WindowsJobObject(_api=api) as job:
            self.assertTrue(job.active)
            self.assertEqual(job.limit_flags, JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE)
            self.assertEqual(
                [flags for _, flags in api.set_limit_calls],
                [DEFAULT_JOB_LIMIT_FLAGS, JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE],
            )
        self.assertEqual(api.closed_handles, [0x100000001])

    def test_set_information_total_failure_closes_job_handle_without_leak(self) -> None:
        api = _FakeJobApi(set_limit_results=[(False, 5), (False, 5)])
        job = WindowsJobObject(_api=api)
        self.assertFalse(job.active)
        self.assertEqual(job.limit_flags, 0)
        self.assertEqual(api.closed_handles, [0x100000001])
        job.close()
        self.assertEqual(api.closed_handles, [0x100000001])

    def test_idempotent_close_and_invalid_inputs(self) -> None:
        api = _FakeJobApi()
        job = WindowsJobObject(_api=api)
        for bad in (None, 0, -5, True, False, "123", SimpleNamespace(), SimpleNamespace(pid=None),
                    SimpleNamespace(pid=1234, returncode=0), SimpleNamespace(pid=True, returncode=None)):
            self.assertFalse(job.assign_process(bad), f"expected False for {bad!r}")
        self.assertEqual(api.open_calls, [])

        for _ in range(5):
            job.close()
        self.assertTrue(job.closed)
        self.assertFalse(job.active)
        self.assertFalse(job.assign_pid(1234))
        self.assertEqual(api.closed_handles, [0x100000001])


@unittest.skipUnless(sys.platform == "win32", "Real Windows Job Object kernel tests require Windows")
class WindowsJobObjectRealKernelTests(unittest.IsolatedAsyncioTestCase):
    def test_kernel32_signatures_use_pointer_width_handles(self) -> None:
        api = wjo._load_win32_api()
        self.assertIsNotNone(api)
        k32 = api._kernel32
        self.assertEqual(k32.CreateJobObjectW.restype, wintypes.HANDLE)
        self.assertEqual(k32.OpenProcess.restype, wintypes.HANDLE)
        self.assertEqual(k32.SetInformationJobObject.argtypes[0], wintypes.HANDLE)
        self.assertEqual(k32.AssignProcessToJobObject.argtypes, [wintypes.HANDLE, wintypes.HANDLE])
        self.assertEqual(k32.CloseHandle.argtypes, [wintypes.HANDLE])

    def test_real_job_close_kills_child_and_grandchild_tree_under_2s(self) -> None:
        child_script = (
            "import subprocess, sys, time\n"
            "sys.stdin.readline()\n"
            "grandchild = subprocess.Popen(\n"
            "    [sys.executable, '-c', 'import time; time.sleep(60)'],\n"
            "    creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),\n"
            ")\n"
            "print(grandchild.pid, flush=True)\n"
            "time.sleep(60)\n"
        )
        job = WindowsJobObject()
        self.assertTrue(job.active)
        self.assertTrue(job.limit_flags & JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE)

        child = subprocess.Popen(
            [sys.executable, "-c", child_script],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        grandchild_pid = 0
        try:
            self.assertTrue(job.assign_pid(child.pid))
            assert child.stdin is not None and child.stdout is not None
            child.stdin.write(b"GO\n")
            child.stdin.flush()

            line = child.stdout.readline().decode("ascii", errors="strict").strip()
            self.assertTrue(line.isdigit(), f"unexpected grandchild pid output: {line!r}")
            grandchild_pid = int(line)

            # Confirm both child and grandchild are genuinely alive before closing the job.
            self.assertIsNone(child.poll())
            self.assertTrue(_is_windows_pid_alive(child.pid))
            self.assertTrue(_is_windows_pid_alive(grandchild_pid))

            started = time.monotonic()
            job.close()
            child.wait(timeout=2.0)
            grandchild_dead = _wait_windows_pid_exit(grandchild_pid, timeout=2.0)
            elapsed = time.monotonic() - started

            self.assertTrue(grandchild_dead, f"grandchild pid={grandchild_pid} survived job.close()")
            self.assertFalse(_is_windows_pid_alive(child.pid))
            self.assertFalse(_is_windows_pid_alive(grandchild_pid))
            self.assertLess(elapsed, 2.0, f"process tree termination took {elapsed:.3f}s (>= 2.0s)")

            # Closing again must be a safe idempotent no-op.
            job.close()
            self.assertTrue(job.closed)
        finally:
            job.close()
            if child.poll() is None:
                child.kill()
                child.wait(timeout=3)
            if grandchild_pid > 0 and _is_windows_pid_alive(grandchild_pid):
                _force_kill_windows_pid(grandchild_pid)

    def test_real_nested_job_object_kills_inner_child_without_affecting_outer(self) -> None:
        with WindowsJobObject(limit_flags=JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE) as outer:
            self.assertTrue(outer.active)
            child = subprocess.Popen(
                [sys.executable, "-c", "import time; time.sleep(60)"],
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
            try:
                self.assertTrue(outer.assign_pid(child.pid))
                with WindowsJobObject(
                    limit_flags=JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE | JOB_OBJECT_LIMIT_BREAKAWAY_OK
                ) as inner:
                    self.assertTrue(inner.active)
                    self.assertTrue(inner.assign_pid(child.pid))
                    self.assertIsNone(child.poll())
                # Closing inner must terminate child immediately while outer stays active.
                child.wait(timeout=2.0)
                self.assertIsNotNone(child.poll())
                self.assertTrue(outer.active)
            finally:
                if child.poll() is None:
                    child.kill()
                    child.wait(timeout=3)

    def test_real_exited_pid_returns_false_without_raising(self) -> None:
        with WindowsJobObject() as job:
            proc = subprocess.Popen(
                [sys.executable, "-c", "pass"],
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
            proc.wait(timeout=5.0)
            self.assertFalse(job.assign_process(proc))
            self.assertFalse(job.assign_pid(proc.pid))

    async def test_real_asyncio_subprocess_and_run_subprocess_in_host_job(self) -> None:
        proc = await asyncio.create_subprocess_exec(
            sys.executable,
            "-c",
            "import time; time.sleep(10)",
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        try:
            self.assertTrue(attach_process_to_host_job(proc))
        finally:
            if proc.returncode is None:
                proc.kill()
                await proc.wait()

        completed = run_subprocess_in_host_job(
            [sys.executable, "-c", "import sys; print(sys.stdin.read().strip() + ':ok')"],
            input="ping\n",
            capture_output=True,
            text=True,
            timeout=10,
            check=True,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        self.assertEqual(completed.returncode, 0)
        self.assertEqual(completed.stdout.strip(), "ping:ok")

        with self.assertRaises(subprocess.TimeoutExpired):
            run_subprocess_in_host_job(
                [sys.executable, "-c", "import time; time.sleep(10)"],
                capture_output=True,
                timeout=0.15,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )

    def test_concurrent_assign_and_close_is_thread_safe(self) -> None:
        job = WindowsJobObject()
        errors: list[BaseException] = []
        barrier = threading.Barrier(5)

        def worker(index: int) -> None:
            try:
                barrier.wait(timeout=2.0)
                for _ in range(25):
                    if index == 0:
                        job.close()
                    else:
                        job.assign_pid(999999)
            except BaseException as exc:
                errors.append(exc)

        threads = [threading.Thread(target=worker, args=(i,)) for i in range(5)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=5.0)
        job.close()
        self.assertEqual(errors, [])
        self.assertTrue(job.closed)

    def test_host_job_singleton_recreates_after_explicit_close(self) -> None:
        first = get_host_job_object()
        self.assertTrue(first.active)
        self.assertIs(get_host_job_object(), first)
        # Only exercise explicit close when no external processes depend on it in this test.
        close_host_job_object()
        self.assertTrue(first.closed)
        second = get_host_job_object()
        self.assertTrue(second.active)
        self.assertIsNot(first, second)


if __name__ == "__main__":
    unittest.main()
