"""Deterministic unit tests for Windows suspended child resume and double-cancel safety."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, patch

from companion_v2.foundation import subprocess_kit


class _FakeJob:
    def __init__(self, *, active: bool = True, assign_ok: bool = True, terminate_raises: bool = False) -> None:
        self.active = active
        self.assigned = False
        self.assign_ok = assign_ok
        self.terminate_raises = terminate_raises
        self.assign_handle_calls: list[int] = []
        self.assign_process_calls: list[object] = []
        self.terminate_sync_calls: list[dict] = []
        self.terminate_async_calls: list[dict] = []
        self.close_count = 0

    def assign_handle(self, handle: int) -> bool:
        self.assign_handle_calls.append(handle)
        if self.assign_ok:
            self.assigned = True
            return True
        return False

    def assign_process(self, process: object) -> bool:
        self.assign_process_calls.append(process)
        if self.assign_ok:
            self.assigned = True
            return True
        return False

    def terminate_sync(self, exit_code: int = 1, *, wait_zero_timeout: float = 2.0) -> bool:
        self.terminate_sync_calls.append({"exit_code": exit_code, "wait_zero_timeout": wait_zero_timeout})
        if self.terminate_raises:
            raise RuntimeError("job terminate failed")
        return True

    async def terminate_async(self, exit_code: int = 1, *, wait_zero_timeout: float = 2.0) -> bool:
        self.terminate_async_calls.append({"exit_code": exit_code, "wait_zero_timeout": wait_zero_timeout})
        return True

    def close(self) -> None:
        self.close_count += 1
        self.active = False
        self.assigned = False


class _FakeProcess:
    def __init__(self, pid: int | None = 4242) -> None:
        self.pid = pid
        self.returncode: int | None = None
        self.killed = False
        self.kill_count = 0

    def kill(self) -> None:
        self.killed = True
        self.kill_count += 1
        self.returncode = 1

    async def wait(self) -> int:
        if self.returncode is None:
            self.returncode = 0
        return self.returncode


class AttachJobAndResumeTests(unittest.TestCase):
    def test_handle_none_resumes_via_open_process_and_closes_temp_handle(self) -> None:
        proc = _FakeProcess(pid=4242)
        job = _FakeJob(active=True, assign_ok=True)
        fake_kernel32 = SimpleNamespace(
            OpenProcess=MagicMock(return_value=7777),
            CloseHandle=MagicMock(return_value=1),
        )
        host_attacher = MagicMock()

        with patch.object(subprocess_kit, "_extract_process_handle", return_value=None), \
                patch.object(subprocess_kit, "_kernel32", fake_kernel32), \
                patch.object(subprocess_kit, "_resume_process_handle", return_value=True) as mock_resume:
            subprocess_kit._attach_job_and_resume(
                proc, job, True, host_job_attacher=host_attacher
            )

        self.assertEqual(job.assign_process_calls, [proc])
        fake_kernel32.OpenProcess.assert_called_once_with(
            subprocess_kit._PROCESS_SUSPEND_RESUME, False, 4242
        )
        mock_resume.assert_called_once_with(7777)
        fake_kernel32.CloseHandle.assert_called_once_with(7777)
        self.assertFalse(proc.killed)
        self.assertEqual(job.terminate_sync_calls, [])

    def test_handle_none_open_process_failure_kills_child_and_raises_oserror(self) -> None:
        proc = _FakeProcess(pid=4242)
        job = _FakeJob(active=True, assign_ok=True)
        fake_kernel32 = SimpleNamespace(
            OpenProcess=MagicMock(return_value=0),
            CloseHandle=MagicMock(return_value=1),
        )

        with patch.object(subprocess_kit, "_extract_process_handle", return_value=None), \
                patch.object(subprocess_kit, "_kernel32", fake_kernel32), \
                patch.object(subprocess_kit, "_resume_process_handle") as mock_resume:
            with self.assertRaises(OSError) as ctx:
                subprocess_kit._attach_job_and_resume(
                    proc, job, True, host_job_attacher=None
                )

        self.assertIn("Failed to resume suspended Windows child process", str(ctx.exception))
        fake_kernel32.OpenProcess.assert_called_once_with(
            subprocess_kit._PROCESS_SUSPEND_RESUME, False, 4242
        )
        mock_resume.assert_not_called()
        fake_kernel32.CloseHandle.assert_not_called()
        self.assertEqual(len(job.terminate_sync_calls), 1)
        self.assertTrue(proc.killed)

    def test_handle_none_resume_failure_closes_temp_handle_kills_child_and_raises(self) -> None:
        proc = _FakeProcess(pid=5150)
        job = _FakeJob(active=True, assign_ok=True, terminate_raises=True)
        fake_kernel32 = SimpleNamespace(
            OpenProcess=MagicMock(return_value=8888),
            CloseHandle=MagicMock(return_value=1),
        )

        with patch.object(subprocess_kit, "_extract_process_handle", return_value=None), \
                patch.object(subprocess_kit, "_kernel32", fake_kernel32), \
                patch.object(subprocess_kit, "_resume_process_handle", return_value=False) as mock_resume:
            with self.assertRaises(OSError):
                subprocess_kit._attach_job_and_resume(
                    proc, job, True, host_job_attacher=None
                )

        mock_resume.assert_called_once_with(8888)
        fake_kernel32.CloseHandle.assert_called_once_with(8888)
        self.assertEqual(len(job.terminate_sync_calls), 1)
        # Even when job.terminate_sync fails, process.kill() must still execute.
        self.assertTrue(proc.killed)

    def test_handle_none_without_pid_kills_child_and_raises_oserror(self) -> None:
        proc = _FakeProcess(pid=None)
        job = _FakeJob(active=True, assign_ok=False)

        with patch.object(subprocess_kit, "_extract_process_handle", return_value=None):
            with self.assertRaises(OSError):
                subprocess_kit._attach_job_and_resume(
                    proc, job, True, host_job_attacher=None
                )

        self.assertTrue(proc.killed)


class SpawnManagedSubprocessDoubleCancelTests(unittest.IsolatedAsyncioTestCase):
    async def _drain_background_cleanups(self) -> None:
        pending = list(subprocess_kit._BACKGROUND_CLEANUP_TASKS)
        if pending:
            await asyncio.wait_for(asyncio.gather(*pending, return_exceptions=False), timeout=2.0)
            await asyncio.sleep(0)

    async def test_double_cancel_during_terminate_shields_cleanup_and_closes_job(self) -> None:
        fake_proc = _FakeProcess(pid=7001)
        fake_job = _FakeJob(active=True, assign_ok=True)
        spawn_started = asyncio.Event()
        spawn_release = asyncio.Event()
        term_started = asyncio.Event()
        term_release = asyncio.Event()
        term_completed = asyncio.Event()

        async def fake_create_subprocess_exec(*_args, **_kwargs):
            spawn_started.set()
            await spawn_release.wait()
            return fake_proc

        async def fake_terminate_tree(process, *, job=None, **_kwargs):
            term_started.set()
            await term_release.wait()
            process.kill()
            if job is not None:
                job.close()
            term_completed.set()

        with patch.object(subprocess_kit.os, "name", "nt"), \
                patch.object(subprocess_kit, "WindowsProcessJob", return_value=fake_job), \
                patch.object(subprocess_kit, "_can_resume_suspended", return_value=True), \
                patch.object(subprocess_kit, "hidden_subprocess_kwargs", return_value={}), \
                patch.object(subprocess_kit, "_attach_job_and_resume") as mock_attach, \
                patch.object(subprocess_kit, "terminate_process_tree_async", side_effect=fake_terminate_tree), \
                patch.object(asyncio, "create_subprocess_exec", side_effect=fake_create_subprocess_exec):
            task = asyncio.create_task(
                subprocess_kit.spawn_managed_subprocess_async("dummy.exe", use_job=True)
            )
            await asyncio.wait_for(spawn_started.wait(), timeout=2.0)
            # First cancel interrupts awaiting asyncio.shield(spawning).
            task.cancel()
            await asyncio.sleep(0)
            spawn_release.set()
            await asyncio.wait_for(term_started.wait(), timeout=2.0)
            # Second cancel hits while termination cleanup is still in flight.
            task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await task

            self.assertTrue(fake_job.active)

            # Release termination gate and verify shielded cleanup still completes cleanly.
            term_release.set()
            await asyncio.wait_for(term_completed.wait(), timeout=2.0)
            await self._drain_background_cleanups()

        mock_attach.assert_called_once()
        self.assertTrue(fake_proc.killed)
        self.assertFalse(fake_job.active)
        self.assertEqual(subprocess_kit._BACKGROUND_CLEANUP_TASKS, set())

    async def test_double_cancel_before_spawn_resolves_still_reaps_child_and_closes_job(self) -> None:
        fake_proc = _FakeProcess(pid=7002)
        fake_job = _FakeJob(active=True, assign_ok=True)
        spawn_started = asyncio.Event()
        spawn_release = asyncio.Event()
        term_completed = asyncio.Event()

        async def fake_create_subprocess_exec(*_args, **_kwargs):
            spawn_started.set()
            await spawn_release.wait()
            return fake_proc

        async def fake_terminate_tree(process, *, job=None, **_kwargs):
            self.assertIs(job, fake_job)
            self.assertTrue(job.active)
            process.kill()
            if job is not None:
                job.close()
            term_completed.set()

        with patch.object(subprocess_kit.os, "name", "nt"), \
                patch.object(subprocess_kit, "WindowsProcessJob", return_value=fake_job), \
                patch.object(subprocess_kit, "_can_resume_suspended", return_value=True), \
                patch.object(subprocess_kit, "hidden_subprocess_kwargs", return_value={}), \
                patch.object(subprocess_kit, "_attach_job_and_resume"), \
                patch.object(subprocess_kit, "terminate_process_tree_async", side_effect=fake_terminate_tree), \
                patch.object(asyncio, "create_subprocess_exec", side_effect=fake_create_subprocess_exec):
            task = asyncio.create_task(
                subprocess_kit.spawn_managed_subprocess_async("dummy.exe", use_job=True)
            )
            await asyncio.wait_for(spawn_started.wait(), timeout=2.0)
            # First cancel enters cleanup; second cancel arrives before spawn even finishes.
            task.cancel()
            await asyncio.sleep(0)
            task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await task

            self.assertTrue(fake_job.active)
            # When the underlying OS spawn eventually finishes, shielded cleanup still reaps it.
            spawn_release.set()
            await asyncio.wait_for(term_completed.wait(), timeout=2.0)
            await self._drain_background_cleanups()

        self.assertTrue(fake_proc.killed)
        self.assertFalse(fake_job.active)
        self.assertEqual(subprocess_kit._BACKGROUND_CLEANUP_TASKS, set())

    async def test_attach_failure_with_intervening_cancel_shields_teardown_and_closes_job(self) -> None:
        fake_proc = _FakeProcess(pid=7003)
        fake_job = _FakeJob(active=True, assign_ok=True)
        term_started = asyncio.Event()
        term_release = asyncio.Event()
        term_completed = asyncio.Event()

        async def fake_create_subprocess_exec(*_args, **_kwargs):
            return fake_proc

        async def fake_terminate_tree(process, *, job=None, **_kwargs):
            term_started.set()
            await term_release.wait()
            process.kill()
            if job is not None:
                job.close()
            term_completed.set()

        with patch.object(subprocess_kit.os, "name", "nt"), \
                patch.object(subprocess_kit, "WindowsProcessJob", return_value=fake_job), \
                patch.object(subprocess_kit, "_can_resume_suspended", return_value=True), \
                patch.object(subprocess_kit, "hidden_subprocess_kwargs", return_value={}), \
                patch.object(
                    subprocess_kit,
                    "_attach_job_and_resume",
                    side_effect=OSError("Failed to resume suspended Windows child process"),
                ), \
                patch.object(subprocess_kit, "terminate_process_tree_async", side_effect=fake_terminate_tree), \
                patch.object(asyncio, "create_subprocess_exec", side_effect=fake_create_subprocess_exec):
            task = asyncio.create_task(
                subprocess_kit.spawn_managed_subprocess_async("dummy.exe", use_job=True)
            )
            await asyncio.wait_for(term_started.wait(), timeout=2.0)
            task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await task

            self.assertTrue(fake_job.active)
            term_release.set()
            await asyncio.wait_for(term_completed.wait(), timeout=2.0)
            await self._drain_background_cleanups()

        self.assertTrue(fake_proc.killed)
        self.assertFalse(fake_job.active)
        self.assertEqual(subprocess_kit._BACKGROUND_CLEANUP_TASKS, set())


if __name__ == "__main__":
    unittest.main()
