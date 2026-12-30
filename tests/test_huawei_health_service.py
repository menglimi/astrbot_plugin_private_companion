import asyncio
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import json
import logging
from pathlib import Path
import tempfile
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch

from astrbot_host.huawei_health import service as huawei_service
from astrbot_host.huawei_health.api import HuaweiHealthWebAPI
from astrbot_host.huawei_health.service import HealthDataEmpty, HuaweiHealthService
from astrbot_host.huawei_health.vendor import hw_credentials
from astrbot_host.huawei_health.vendor.hw_auth import HuaweiAuthError
from astrbot_host.huawei_health.vendor.hw_client import AuthExpired, HuaweiHealthError
from astrbot_host.huawei_health.vendor.hw_login import HuaweiLoginSession


class HuaweiHealthApiContractTests(unittest.TestCase):
    def test_status_and_credential_routes_share_the_service_resolver(self):
        self.assertTrue(callable(getattr(HuaweiHealthWebAPI, "_service", None)))
        self.assertTrue(callable(getattr(HuaweiHealthWebAPI, "status", None)))


class HuaweiHealthAclTests(unittest.TestCase):
    def test_current_process_sid_is_used_before_inheritance_is_removed(self):
        sid = "S-1-5-21-123-456-789-1001"
        results = [SimpleNamespace(returncode=0, stdout='"HOST\\user","' + sid + '"\n'),
                   SimpleNamespace(returncode=0), SimpleNamespace(returncode=0)]
        with patch.object(hw_credentials.os, "name", "nt"), \
                patch.object(hw_credentials.os.path, "isdir", return_value=True), \
                patch.object(hw_credentials.subprocess, "run", side_effect=results) as run:
            self.assertEqual(hw_credentials.harden_dir_permissions("health-dir"), "")
        self.assertEqual(run.call_args_list[0].args[0], ["whoami", "/user", "/fo", "csv", "/nh"])
        self.assertIn("*" + sid + ":(OI)(CI)F", run.call_args_list[1].args[0])
        self.assertEqual(run.call_args_list[2].args[0], ["icacls", "health-dir", "/inheritance:r"])

    def test_unverified_identity_never_removes_inherited_access(self):
        with patch.object(hw_credentials.os, "name", "nt"), \
                patch.object(hw_credentials.os.path, "isdir", return_value=True), \
                patch.object(hw_credentials.subprocess, "run",
                             return_value=SimpleNamespace(returncode=1, stdout="")) as run:
            self.assertIn("SID", hw_credentials.harden_dir_permissions("health-dir"))
        self.assertEqual(run.call_count, 1)

    def test_failed_grant_does_not_remove_inherited_access(self):
        results = [SimpleNamespace(returncode=0, stdout='"HOST\\user","S-1-5-21-123-456-789-1001"\n'),
                   SimpleNamespace(returncode=5)]
        with patch.object(hw_credentials.os, "name", "nt"), \
                patch.object(hw_credentials.os.path, "isdir", return_value=True), \
                patch.object(hw_credentials.subprocess, "run", side_effect=results) as run:
            self.assertIn("授权返回码 5", hw_credentials.harden_dir_permissions("health-dir"))
        self.assertEqual(run.call_count, 2)


class HuaweiHealthServiceTests(unittest.IsolatedAsyncioTestCase):
    async def test_expired_token_and_old_summary_are_not_current(self):
        with tempfile.TemporaryDirectory() as directory:
            service = HuaweiHealthService(directory, logger=logging.getLogger("test"))
            service.store.set("token", {"token": "old", "expire_at": 1})
            service._latest = {"observed_at": (datetime.now(timezone.utc) - timedelta(days=2)).isoformat(),
                               "summary": "历史记录"}
            status = await service.status()
            self.assertFalse(status["token"]["valid"])
            self.assertFalse(status["bound"])
            self.assertFalse(status["summary_available"])
            self.assertIsNone(service.cached_context())

    async def test_failed_and_empty_refresh_preserve_last_observation_without_repeating_login(self):
        with tempfile.TemporaryDirectory() as directory:
            service = HuaweiHealthService(directory, logger=logging.getLogger("test"))
            old = {"observed_at": "2026-01-01T00:00:00+00:00", "summary": "历史记录"}
            service._latest = old
            service._cached = AsyncMock(side_effect=HuaweiAuthError("verification required"))
            with self.assertRaises(HuaweiAuthError):
                await service.refresh_summary()
            service._cached.assert_awaited_once()
            service._cached = AsyncMock(side_effect=HuaweiHealthError("upstream failed"))
            with self.assertRaises(HuaweiHealthError):
                await service.refresh_summary()
            service._cached = AsyncMock(return_value={})
            with self.assertRaises(HealthDataEmpty):
                await service.refresh_summary()
            self.assertIs(service._latest, old)
            self.assertFalse(service.latest_path.exists())
            self.assertIsNone(service.cached_context())

    async def test_partial_data_keeps_daily_measurements_and_clearing_survives_reload(self):
        with tempfile.TemporaryDirectory() as directory:
            service = HuaweiHealthService(directory, logger=logging.getLogger("test"))
            service._cached = AsyncMock(side_effect=[
                {"daily": [{"day": "2026-10-01", "restBpm": {"avg": 62}}]},
                HuaweiHealthError("private upstream details"), [],
                {"daily": [{"day": "2026-10-01", "avgHrv": {"max": 48}}]}, {}, {}, {},
            ])
            first_turn = await service.reply_context()
            summary = first_turn["summary"]
            self.assertEqual(summary, service.cached_context()["summary"])
            self.assertIn("2026-10-01 62 bpm", summary)
            self.assertIn("2026-10-01 48 ms", summary)
            self.assertNotIn("private upstream details", summary)
            self.assertTrue(service.latest_path.is_file())
            await service.invalidate_auth_cache()
            restored = HuaweiHealthService(directory, logger=logging.getLogger("test"))
            self.assertIsNone(restored.cached_context())

    async def test_status_and_persistent_config_are_bounded_and_offline_safe(self):
        with tempfile.TemporaryDirectory(prefix="companion-huawei-health-") as directory:
            service = HuaweiHealthService(directory, logger=logging.getLogger("test"))
            await service.initialize()
            status = await service.status()
            self.assertFalse(status["bound"])
            self.assertFalse(status["token"]["cached"])
            self.assertIn("browser", status)
            service.config["headless"] = False
            self.assertTrue(service.config.save_config())
            restored = HuaweiHealthService(directory, logger=logging.getLogger("test"))
            self.assertFalse(restored.config["headless"])

    async def test_completed_records_create_weekly_and_recovery_materials(self):
        with tempfile.TemporaryDirectory(prefix="companion-huawei-health-") as directory:
            service = HuaweiHealthService(directory, logger=logging.getLogger("test"))
            now = datetime.now(timezone.utc)
            end_ns = int(now.timestamp() * 1e9)
            end_ms = int(now.timestamp() * 1000)
            sleep = [{"startTime": end_ns - 8 * 3600 * 10**9, "endTime": end_ns,
                      "value": [{"fieldName": "all_sleep_time", "floatValue": 430}]}]
            activities = [{"startTime": end_ms - 32 * 60000, "endTime": end_ms,
                           "activityType": 1, "distance": 5200, "duration": 32 * 60000}]
            hr = {"daily": [{"day": f"2026-09-{day:02d}", "restBpm": {"avg": value}}
                            for day, value in zip(range(24, 31), (50, 51, 52, 60, 61, 62, 63))]}
            hrv = {"daily": [{"day": f"2026-09-{day:02d}", "hrv": {"avg": value}}
                             for day, value in zip(range(24, 31), (60, 58, 59, 40, 42, 41, 39))]}
            events = service._health_events(sleep, activities, hr, hrv)
            kinds = {item["kind"] for item in events}
            self.assertIn("sleep_completed", kinds)
            self.assertIn("workout_completed", kinds)
            self.assertIn("weekly_review", kinds)
            self.assertIn("recovery_trend", kinds)

    async def test_cached_summary_expires_instead_of_claiming_stale_health(self):
        with tempfile.TemporaryDirectory(prefix="companion-huawei-health-") as directory:
            service = HuaweiHealthService(directory, logger=logging.getLogger("test"))
            service._latest = {
                "basis": "huawei_health_cloud",
                "observed_at": (datetime.now(timezone.utc) - timedelta(hours=2)).isoformat(),
                "summary": "旧摘要",
            }
            self.assertIsNone(service.cached_context(max_age_seconds=3600))
            service._latest["observed_at"] = datetime.now(timezone.utc).isoformat()
            self.assertEqual(service.cached_context(max_age_seconds=3600)["summary"], "旧摘要")
            self.assertTrue(service.allowed_for("any-user", "any-role"))
            service.bind_scope("user-1", "role-1")
            self.assertTrue(service.allowed_for("user-1", "role-1"))
            self.assertFalse(service.allowed_for("user-2", "role-1"))
            self.assertFalse(service.allowed_for("user-1", "role-2"))

    async def test_invalidate_auth_cache_cancels_inflight_refresh_and_blocks_stale_resurrection(self):
        with tempfile.TemporaryDirectory(prefix="companion-huawei-health-") as directory:
            service = HuaweiHealthService(directory, logger=logging.getLogger("test"))
            started = asyncio.Event()
            release = asyncio.Event()

            async def slow_fetch(*, force: bool = False):
                started.set()
                await release.wait()
                return "旧账号摘要", []

            service.fetch_today = slow_fetch
            generation_before = service._cache_generation
            bg_task = service.schedule_refresh()
            self.assertIsNotNone(bg_task)
            await asyncio.wait_for(started.wait(), timeout=2.0)

            await service.invalidate_auth_cache()
            self.assertIsNone(service._refresh_task)
            self.assertGreater(service._cache_generation, generation_before)

            release.set()
            await asyncio.gather(bg_task, return_exceptions=True)
            self.assertTrue(bg_task.cancelled())
            self.assertIsNone(service._latest)
            self.assertFalse(service.latest_path.exists())
            self.assertEqual(service._retry_after, 0.0)
            restored = HuaweiHealthService(directory, logger=logging.getLogger("test"))
            self.assertIsNone(restored.cached_context())

    async def test_account_change_before_or_during_disk_write_never_writes_old_summary(self):
        with tempfile.TemporaryDirectory(prefix="companion-huawei-health-") as directory:
            service = HuaweiHealthService(directory, logger=logging.getLogger("test"))

            # Case 1: generation rotates while fetch_today is in flight (e.g., login thread reset)
            async def fetch_rotated(*, force: bool = False):
                service.clear_health_cache()
                return "旧号数据", []

            service.fetch_today = fetch_rotated
            with self.assertRaises(HuaweiAuthError):
                await service.refresh_summary(force=True)
            self.assertIsNone(service._latest)
            self.assertFalse(service.latest_path.exists())
            self.assertEqual(service._retry_after, 0.0)

            # Case 2: generation rotates after temp file write, right before atomic replace
            service.fetch_today = AsyncMock(return_value=("写盘前换号旧摘要", []))
            real_write_text = Path.write_text

            def write_text_then_invalidate(path_self: Path, *args, **kwargs):
                written = real_write_text(path_self, *args, **kwargs)
                if path_self.suffix == ".tmp":
                    service.clear_health_cache()
                return written

            with patch.object(Path, "write_text", write_text_then_invalidate):
                with self.assertRaises(HuaweiAuthError):
                    await service.refresh_summary(force=True)

            self.assertIsNone(service._latest)
            self.assertFalse(service.latest_path.exists())
            self.assertEqual(list(Path(directory).glob("*.tmp")), [])

    async def test_clear_credentials_during_foreground_refresh_does_not_resurrect_summary(self):
        with tempfile.TemporaryDirectory(prefix="companion-huawei-health-") as directory:
            service = HuaweiHealthService(directory, logger=logging.getLogger("test"))
            service.credentials = SimpleNamespace(
                clear=lambda: 1,
                status=lambda: {"state": "absent"},
            )
            entered = asyncio.Event()
            release = asyncio.Event()

            async def old_fetch(*, force: bool = False):
                entered.set()
                await release.wait()
                return "旧账号心率 70 bpm", []

            service.fetch_today = old_fetch
            foreground = asyncio.create_task(service.refresh_summary(force=True))
            await asyncio.wait_for(entered.wait(), timeout=2.0)

            cleared = await service.clear_credentials()
            self.assertTrue(cleared)
            release.set()

            with self.assertRaises(HuaweiAuthError):
                await foreground
            self.assertIsNone(service._latest)
            self.assertFalse(service.latest_path.exists())

            # A subsequent refresh for the new account works cleanly with no stale backoff.
            service.fetch_today = AsyncMock(return_value=("新账号心率 58 bpm", []))
            fresh = await service.refresh_summary(force=True)
            self.assertEqual(fresh["summary"], "新账号心率 58 bpm")
            self.assertEqual(service.cached_context()["summary"], "新账号心率 58 bpm")
            restored = HuaweiHealthService(directory, logger=logging.getLogger("test"))
            self.assertEqual(restored.cached_context()["summary"], "新账号心率 58 bpm")

    async def test_password_auto_renewal_on_first_metric_still_persists_summary(self):
        with tempfile.TemporaryDirectory(prefix="companion-huawei-health-") as directory:
            service = HuaweiHealthService(directory, logger=logging.getLogger("test"))
            login_state = {"state": "IDLE"}

            def fake_start(mode, manual=False):
                service.clear_health_cache()
                service.store.set("token", {
                    "token": "renewed-token",
                    "expire_at": time.time() + 3000,
                    "obtained_at": "2026-12-29 21:00:00",
                })
                login_state["state"] = "DONE"
                return dict(login_state)

            service.login_manager = SimpleNamespace(
                login_mode="password",
                start=fake_start,
                status=lambda: dict(login_state),
                is_busy=lambda: False,
                cancel=lambda: {"state": "IDLE"},
            )

            class FakeClient:
                def __init__(self, token, **_kwargs):
                    self.token = token

                def resting_heart_rate(self, _days):
                    return {"daily": [{"day": "2026-12-29", "restBpm": {"avg": 59}}]}

                def sleep_records(self, _days):
                    return []

                def activities(self, _days, _limit):
                    return []

                def hrv_stats(self, _days):
                    return {}

                def stress_stats(self, _days):
                    return {}

                def athletic_performance(self):
                    return {}

                def personal_bests(self, _kind):
                    return {}

            with patch.object(huawei_service, "HuaweiHealthClient", FakeClient):
                latest = await service.refresh_summary(force=True)

            self.assertIn("2026-12-29 59 bpm", latest["summary"])
            self.assertTrue(service.latest_path.is_file())
            self.assertEqual(service.cached_context()["summary"], latest["summary"])

    async def test_concurrent_refresh_single_flight_and_worker_thread_atomic_writes(self):
        with tempfile.TemporaryDirectory(prefix="companion-huawei-health-") as directory:
            service = HuaweiHealthService(directory, logger=logging.getLogger("test"))
            loop_thread = threading.get_ident()
            write_threads: list[int] = []
            fetch_calls = 0

            async def slow_fetch(*, force: bool = False):
                nonlocal fetch_calls
                fetch_calls += 1
                await asyncio.sleep(0.03)
                return f"摘要 #{fetch_calls}", []

            real_write = service._write_latest_summary_sync

            def spy_write(latest, expected_generation, **kwargs):
                write_threads.append(threading.get_ident())
                return real_write(latest, expected_generation, **kwargs)

            service.fetch_today = slow_fetch
            service._write_latest_summary_sync = spy_write

            results = await asyncio.gather(*(service.refresh_summary(force=True) for _ in range(8)))
            self.assertEqual(fetch_calls, 1)
            self.assertEqual(len(write_threads), 1)
            self.assertNotEqual(write_threads[0], loop_thread)
            self.assertTrue(all(item["summary"] == "摘要 #1" for item in results))
            self.assertEqual(list(Path(directory).glob("*.tmp")), [])

            # Direct multi-threaded atomic write contention should produce zero conflicts or temp leaks.
            generation = service._cache_generation
            now_iso = datetime.now(timezone.utc).isoformat()

            def write_worker(idx: int) -> bool:
                payload = {
                    "basis": "huawei_health_cloud",
                    "privacy": "private_only",
                    "source": "huawei_health_web",
                    "observed_at": now_iso,
                    "summary": f"并发摘要-{idx}",
                    "events": [],
                }
                return real_write(payload, generation)

            with ThreadPoolExecutor(max_workers=8) as pool:
                outcomes = list(pool.map(write_worker, range(16)))
            self.assertTrue(all(outcomes))
            persisted = json.loads(service.latest_path.read_text(encoding="utf-8"))
            self.assertTrue(persisted["summary"].startswith("并发摘要-"))
            self.assertEqual(list(Path(directory).glob("*.tmp")), [])

    async def test_cold_reply_context_warms_in_background_without_repeated_stalls(self):
        with tempfile.TemporaryDirectory(prefix="companion-huawei-health-") as directory:
            service = HuaweiHealthService(directory, logger=logging.getLogger("test"))
            self.assertLessEqual(huawei_service.COLD_REPLY_WAIT_SECONDS, 1.0)
            fetch_calls = 0
            release = asyncio.Event()

            async def slow_fetch(*, force: bool = False):
                nonlocal fetch_calls
                fetch_calls += 1
                await release.wait()
                return "后台预热摘要", []

            service.fetch_today = slow_fetch
            with patch.object(huawei_service, "COLD_REPLY_WAIT_SECONDS", 0.08):
                t0 = time.monotonic()
                turn1 = await service.reply_context()
                t1 = time.monotonic()
                self.assertIsNone(turn1)
                self.assertIsNotNone(service._refresh_task)
                self.assertLess(t1 - t0, 0.5)

                # Subsequent turns while the warmup is still in flight return immediately.
                t2 = time.monotonic()
                turn2 = await service.reply_context()
                turn3 = await service.reply_context()
                turn4 = await service.reply_context()
                t3 = time.monotonic()
                self.assertIsNone(turn2)
                self.assertIsNone(turn3)
                self.assertIsNone(turn4)
                self.assertLess(t3 - t2, 0.05)
                self.assertEqual(fetch_calls, 1)

                bg_task = service._refresh_task
                release.set()
                await asyncio.wait_for(bg_task, timeout=2.0)

                turn5 = await service.reply_context()
                self.assertIsNotNone(turn5)
                self.assertEqual(turn5["summary"], "后台预热摘要")
                self.assertEqual(fetch_calls, 1)

    async def test_manual_login_during_inflight_cookie_token_fetch_never_overwrites_new_token(self):
        with tempfile.TemporaryDirectory(prefix="companion-huawei-health-") as directory:
            service = HuaweiHealthService(directory, logger=logging.getLogger("test"))
            token_fetch_started = threading.Event()
            release_token_fetch = threading.Event()

            class FakeAuth:
                token_expire_at = 0.0

                def fetch_token(self):
                    token_fetch_started.set()
                    release_token_fetch.wait(timeout=5.0)
                    return "TOKEN_A"

            class FakeClient:
                def __init__(self, token, **_kwargs):
                    self.token = token

                def resting_heart_rate(self, _days):
                    bpm = 99 if self.token == "TOKEN_A" else 61
                    return {"daily": [{"day": "2026-12-29", "restBpm": {"avg": bpm}}]}

                def sleep_records(self, _days):
                    return []

                def activities(self, _days, _limit):
                    return []

                def hrv_stats(self, _days):
                    return {}

                def stress_stats(self, _days):
                    return {}

                def athletic_performance(self):
                    return {}

                def personal_bests(self, _kind):
                    return {}

            with patch.object(HuaweiHealthService, "auth", new_callable=lambda: property(lambda _s: FakeAuth())), \
                    patch.object(huawei_service, "HuaweiHealthClient", FakeClient):
                old_refresh = asyncio.create_task(service.refresh_summary(force=True))
                await asyncio.to_thread(token_fetch_started.wait, 2.0)
                self.assertTrue(token_fetch_started.is_set())

                # Simulate Account B completing manual browser login while Account A's
                # cookie OAuth fetch_token is still running.
                service.clear_health_cache()
                service.store.set("token", {
                    "token": "TOKEN_B",
                    "expire_at": time.time() + 3000,
                    "obtained_at": "2026-12-29 22:00:00",
                })
                release_token_fetch.set()

                with self.assertRaises(HuaweiAuthError):
                    await old_refresh

                self.assertEqual((service.store.get("token") or {}).get("token"), "TOKEN_B")
                self.assertIsNone(service.store.get("hr:7"))
                self.assertIsNone(service._latest)

                fresh = await service.refresh_summary(force=True)
                self.assertIn("2026-12-29 61 bpm", fresh["summary"])
                self.assertNotIn("99 bpm", fresh["summary"])

    async def test_invalidate_and_credential_mutations_cancel_inflight_login_session(self):
        with tempfile.TemporaryDirectory(prefix="companion-huawei-health-") as directory:
            service = HuaweiHealthService(directory, logger=logging.getLogger("test"))
            finish_entered = threading.Event()
            release_finish = threading.Event()
            saved_cookies: list[list[dict]] = []

            class FakeSessionAuth:
                token_expire_at = 0.0

                def _call(self, _ws, method, **_kwargs):
                    if method == "Network.getAllCookies":
                        finish_entered.set()
                        release_finish.wait(timeout=5.0)
                        return {"result": {"cookies": [{"name": "CASTGC", "value": "old-castgc", "domain": ".id1.cloud.huawei.com"}]}}
                    return {}

                def _js(self, _ws, _expr):
                    return ""

                def save_cookies(self, cookies):
                    saved_cookies.append(cookies)
                    Path(service.cookie_file).write_text("[]", encoding="utf-8")
                    return True

            session = HuaweiLoginSession(service.login_manager, mode="auto", manual=False)
            session._auth = FakeSessionAuth()
            session._ws = object()
            session._set_state("SUBMITTING", refresh=True)
            worker = threading.Thread(target=session._finish, args=("TOKEN_A",), daemon=True)
            session._thread = worker
            service.login_manager._session = session
            worker.start()
            self.assertTrue(finish_entered.wait(timeout=2.0))

            service.credentials = SimpleNamespace(clear=lambda: 1, status=lambda: {"state": "absent"})

            async def release_soon():
                await asyncio.sleep(0.05)
                release_finish.set()

            releaser = asyncio.create_task(release_soon())
            cleared = await service.clear_credentials()
            await releaser

            self.assertTrue(cleared)
            self.assertFalse(worker.is_alive())
            self.assertEqual(saved_cookies, [])
            self.assertFalse(Path(service.cookie_file).exists())
            self.assertIsNone(service.store.get("token"))
            self.assertEqual(session.snapshot()["state"], "FAILED")

            # Cancelling a coroutine awaiting _password_token also cancels its login session.
            cancelled_flag = {"called": False}
            started_ev = threading.Event()

            def fake_start(_mode, manual=False):
                started_ev.set()
                return {"state": "LAUNCHING"}

            def fake_cancel():
                cancelled_flag["called"] = True
                return {"state": "FAILED"}

            service.login_manager = SimpleNamespace(
                login_mode="password",
                start=fake_start,
                status=lambda: {"state": "LAUNCHING"},
                is_busy=lambda: started_ev.is_set() and not cancelled_flag["called"],
                cancel=fake_cancel,
            )
            pwd_task = asyncio.create_task(service._password_token())
            try:
                self.assertTrue(await asyncio.to_thread(started_ev.wait, 2.0))
                pwd_task.cancel()
                with self.assertRaises(asyncio.CancelledError):
                    await pwd_task
            finally:
                if not pwd_task.done():
                    pwd_task.cancel()
                    await asyncio.gather(pwd_task, return_exceptions=True)
            self.assertTrue(cancelled_flag["called"])

    async def test_refresh_summary_cancellation_works_without_task_cancelling_method(self):
        with tempfile.TemporaryDirectory(prefix="companion-huawei-health-") as directory:
            service = HuaweiHealthService(directory, logger=logging.getLogger("test"))
            entered = asyncio.Event()
            release = asyncio.Event()

            async def blocked_fetch(*, force: bool = False):
                entered.set()
                await release.wait()
                return "旧摘要", []

            service.fetch_today = blocked_fetch
            real_current_task = asyncio.current_task

            class Py310TaskProxy:
                def __init__(self, inner):
                    self._inner = inner

                def __hash__(self):
                    return hash(self._inner)

                def __eq__(self, other):
                    return self._inner == other or (isinstance(other, Py310TaskProxy) and self._inner == other._inner)

            # 1) Foreground caller gets HuaweiAuthError when invalidate_auth_cache cancels inner flight.
            with patch.object(service, "_current_task", side_effect=lambda: Py310TaskProxy(real_current_task())):
                fg = asyncio.create_task(service.refresh_summary(force=True))
                await asyncio.wait_for(entered.wait(), timeout=2.0)
                await service.invalidate_auth_cache()
                release.set()
                with self.assertRaises(HuaweiAuthError):
                    await fg

            # 2) Background schedule_refresh stays cancelled when invalidated under Python 3.10 proxy.
            entered.clear()
            release.clear()
            with patch.object(service, "_current_task", side_effect=lambda: Py310TaskProxy(real_current_task())):
                bg = service.schedule_refresh()
                self.assertIsNotNone(bg)
                await asyncio.wait_for(entered.wait(), timeout=2.0)
                await service.invalidate_auth_cache()
                release.set()
                await asyncio.gather(bg, return_exceptions=True)
                self.assertTrue(bg.cancelled())

    async def test_mid_fetch_password_auto_renewal_retries_cleanly_without_backoff_lockout(self):
        with tempfile.TemporaryDirectory(prefix="companion-huawei-health-") as directory:
            service = HuaweiHealthService(directory, logger=logging.getLogger("test"))
            service.store.set("token", {
                "token": "old-token",
                "expire_at": time.time() + 3000,
                "obtained_at": "2026-12-29 20:00:00",
            })
            login_state = {"state": "IDLE"}
            renew_count = 0

            def fake_start(_mode, manual=False):
                nonlocal renew_count
                renew_count += 1
                service.clear_health_cache()
                service.store.set("token", {
                    "token": "new-token",
                    "expire_at": time.time() + 3000,
                    "obtained_at": "2026-12-29 21:00:00",
                })
                login_state["state"] = "DONE"
                return dict(login_state)

            service.login_manager = SimpleNamespace(
                login_mode="password",
                start=fake_start,
                status=lambda: dict(login_state),
                is_busy=lambda: False,
                cancel=lambda: {"state": "IDLE"},
            )

            class FakeClient:
                def __init__(self, token, **_kwargs):
                    self.token = token

                def resting_heart_rate(self, _days):
                    bpm = 64 if self.token == "old-token" else 57
                    return {"daily": [{"day": "2026-12-29", "restBpm": {"avg": bpm}}]}

                def sleep_records(self, _days):
                    if self.token == "old-token":
                        raise AuthExpired("expired mid-fetch")
                    return []

                def activities(self, _days, _limit):
                    return []

                def hrv_stats(self, _days):
                    return {}

                def stress_stats(self, _days):
                    return {}

                def athletic_performance(self):
                    return {}

                def personal_bests(self, _kind):
                    return {}

            with patch.object(huawei_service, "HuaweiHealthClient", FakeClient):
                latest = await service.refresh_summary(force=True)

            self.assertEqual(renew_count, 1)
            self.assertEqual(service._retry_after, 0.0)
            self.assertIn("2026-12-29 57 bpm", latest["summary"])
            self.assertNotIn("64 bpm", latest["summary"])
            self.assertEqual(service.cached_context()["summary"], latest["summary"])
            self.assertTrue(service.latest_path.is_file())

    async def test_slower_non_forced_refresh_never_overwrites_newer_forced_refresh(self):
        with tempfile.TemporaryDirectory(prefix="companion-huawei-health-") as directory:
            service = HuaweiHealthService(directory, logger=logging.getLogger("test"))
            nonforce_started = asyncio.Event()
            release_nonforce = asyncio.Event()

            async def staged_fetch(*, force: bool = False):
                if not force:
                    nonforce_started.set()
                    await release_nonforce.wait()
                    return "旧非强制摘要", []
                return "最新强制摘要", []

            service.fetch_today = staged_fetch
            slow_nonforce = asyncio.create_task(service.refresh_summary(force=False))
            await asyncio.wait_for(nonforce_started.wait(), timeout=2.0)

            forced_result = await service.refresh_summary(force=True)
            self.assertEqual(forced_result["summary"], "最新强制摘要")

            release_nonforce.set()
            nonforce_result = await slow_nonforce
            self.assertEqual(nonforce_result["summary"], "最新强制摘要")
            self.assertEqual(service.cached_context()["summary"], "最新强制摘要")
            persisted = json.loads(service.latest_path.read_text(encoding="utf-8"))
            self.assertEqual(persisted["summary"], "最新强制摘要")

    async def test_error_resilience_in_invalidation_tmp_cleanup_and_cached_shield(self):
        with tempfile.TemporaryDirectory(prefix="companion-huawei-health-") as directory:
            service = HuaweiHealthService(directory, logger=logging.getLogger("test"))
            service._latest = {"observed_at": datetime.now(timezone.utc).isoformat(), "summary": "旧摘要"}
            service.latest_path.write_text('{"summary": "旧摘要"}\n', encoding="utf-8")

            # Failing store.delete("token") must not skip clear_health_cache().
            with patch.object(service.store, "delete", side_effect=RuntimeError("db locked")):
                await service.invalidate_auth_cache()
            self.assertIsNone(service._latest)
            self.assertFalse(service.latest_path.exists())

            # Failing temporary.unlink() in finally must not break atomic write completion.
            real_unlink = Path.unlink

            def flaky_unlink(path_self: Path, *args, **kwargs):
                if path_self.suffix == ".tmp":
                    raise PermissionError("transient scanner lock")
                return real_unlink(path_self, *args, **kwargs)

            payload = {
                "basis": "huawei_health_cloud",
                "privacy": "private_only",
                "source": "huawei_health_web",
                "observed_at": datetime.now(timezone.utc).isoformat(),
                "summary": "稳定摘要",
                "events": [],
            }
            with patch.object(Path, "unlink", flaky_unlink):
                self.assertTrue(service._write_latest_summary_sync(payload, service._cache_generation))
            self.assertEqual(service.cached_context()["summary"], "稳定摘要")

            # Cancelling a caller of _cached() while producer fails must not leak unretrieved exceptions.
            loop = asyncio.get_running_loop()
            unhandled = []
            prev_handler = loop.get_exception_handler()
            loop.set_exception_handler(lambda _loop, ctx: unhandled.append(ctx))
            try:
                gate = threading.Event()
                service._client = AsyncMock(return_value=SimpleNamespace(token="tok"))

                def failing_producer(_client):
                    gate.wait(timeout=2.0)
                    raise HuaweiHealthError("boom")

                waiter = asyncio.create_task(service._cached("k:err", failing_producer, force=True))
                await asyncio.sleep(0.02)
                waiter.cancel()
                with self.assertRaises(asyncio.CancelledError):
                    await waiter
                gate.set()
                await asyncio.sleep(0.05)
                self.assertEqual(unhandled, [])
            finally:
                loop.set_exception_handler(prev_handler)

    async def test_password_token_never_cancels_subsequent_or_preexisting_manual_login_session(self):
        with tempfile.TemporaryDirectory(prefix="companion-huawei-health-") as directory:
            service = HuaweiHealthService(directory, logger=logging.getLogger("test"))

            class FakeSession:
                def __init__(self, name: str, state: str = "LAUNCHING"):
                    self.name = name
                    self.state = state
                    self.cancelled = False
                    self.joined = False

                def snapshot(self):
                    return {"state": self.state}

                def is_running(self):
                    return self.state not in ("DONE", "FAILED")

                def cancel(self):
                    self.cancelled = True
                    self.state = "FAILED"

                def join(self, _timeout=5.0):
                    self.joined = True

            class FakeLoginManager:
                def __init__(self):
                    self.login_mode = "password"
                    self.session = None
                    self.started = []

                def current_session(self):
                    return self.session

                def is_busy(self):
                    return bool(self.session and self.session.state not in ("IDLE", "DONE", "FAILED"))

                def status(self):
                    return self.session.snapshot() if self.session else {"state": "IDLE"}

                def start(self, mode="manual", *_args, **_kwargs):
                    if self.is_busy():
                        return self.session.snapshot()
                    sess = FakeSession(f"{mode}-{len(self.started) + 1}")
                    self.session = sess
                    self.started.append(sess)
                    return sess.snapshot()

                def cancel(self):
                    if self.session is not None:
                        self.session.cancel()
                    return self.status()

            manager = FakeLoginManager()
            service.login_manager = manager

            # Case 1: Session A fails/cancelled during sleep(0.5), user opens manual Session B.
            # Waking _password_token() must not cancel Session B.
            real_sleep = asyncio.sleep
            sleep_entered = asyncio.Event()
            release_sleep = asyncio.Event()

            async def controlled_sleep(delay):
                if delay == 0.5:
                    sleep_entered.set()
                    await release_sleep.wait()
                    return
                await real_sleep(delay)

            with patch.object(huawei_service.asyncio, "sleep", controlled_sleep):
                pwd_task = asyncio.create_task(service._password_token())
                await asyncio.wait_for(sleep_entered.wait(), timeout=2.0)
                sess_a = manager.session
                self.assertIsNotNone(sess_a)

                # User cancels Session A and starts manual Session B.
                sess_a.cancel()
                await service.start_login(prefer_auto=False)
                sess_b = manager.session
                self.assertIsNot(sess_b, sess_a)
                self.assertFalse(sess_b.cancelled)

                release_sleep.set()
                with self.assertRaises(HuaweiAuthError):
                    await pwd_task

            self.assertFalse(sess_b.cancelled)
            self.assertEqual(sess_b.state, "LAUNCHING")

            # Case 2: While manual Session B is already active, calling _password_token()
            # must reject without hijacking or cancelling Session B.
            with self.assertRaises(HuaweiAuthError):
                await service._password_token()
            self.assertFalse(sess_b.cancelled)
            self.assertEqual(sess_b.state, "LAUNCHING")
            self.assertEqual(len(manager.started), 2)

    async def test_queued_password_start_aborts_after_cookie_import_or_close(self):
        with tempfile.TemporaryDirectory(prefix="companion-huawei-health-") as directory:
            service = HuaweiHealthService(directory, logger=logging.getLogger("test"))
            start_calls = 0

            class TrackingManager:
                def __init__(self):
                    self.login_mode = "password"
                    self.session = None

                def set_login_mode(self, mode):
                    self.login_mode = mode

                def current_session(self):
                    return self.session

                def is_busy(self):
                    return False

                def status(self):
                    return {"state": "IDLE"}

                def start(self, *_args, **_kwargs):
                    nonlocal start_calls
                    start_calls += 1
                    return {"state": "LAUNCHING"}

                def cancel(self):
                    return {"state": "FAILED"}

            service.login_manager = TrackingManager()

            # Delay worker execution of _start_auto_login until after invalidate_auth_cache runs.
            real_to_thread = asyncio.to_thread
            queued_ready = asyncio.Event()
            release_queued = asyncio.Event()

            async def delayed_to_thread(func, *args, **kwargs):
                if getattr(func, "__name__", "") == "_start_auto_login":
                    queued_ready.set()
                    await release_queued.wait()
                return await real_to_thread(func, *args, **kwargs)

            with patch.object(huawei_service.asyncio, "to_thread", delayed_to_thread):
                pwd_task = asyncio.create_task(service._password_token())
                await asyncio.wait_for(queued_ready.wait(), timeout=2.0)

                service.login_manager.set_login_mode("cookie")
                await service.invalidate_auth_cache()
                release_queued.set()

                with self.assertRaises(HuaweiAuthError):
                    await pwd_task

            self.assertEqual(start_calls, 0)

            # Calling refresh_summary after aclose() fails fast without invoking fetch_today.
            fetch_mock = AsyncMock(return_value=("should not run", []))
            service.fetch_today = fetch_mock
            await service.aclose()
            with self.assertRaises(HuaweiAuthError):
                await service.refresh_summary(force=True)
            fetch_mock.assert_not_awaited()

    async def test_start_login_cancels_inflight_refresh_and_fetch_today_aborts_on_auth_change(self):
        with tempfile.TemporaryDirectory(prefix="companion-huawei-health-") as directory:
            service = HuaweiHealthService(directory, logger=logging.getLogger("test"))
            called_metrics: list[str] = []

            async def fake_cached(key, _producer, force=False):
                called_metrics.append(key)
                if key == "hr:7":
                    return {"daily": [{"day": "2026-12-29", "restBpm": {"avg": 60}}]}
                if key == "sleep:30":
                    with service._latest_io_lock:
                        service._auth_generation += 1
                    return []
                return {}

            service._cached = fake_cached
            with self.assertRaises(HuaweiAuthError):
                await service.fetch_today(force=True)
            self.assertEqual(called_metrics, ["hr:7", "sleep:30"])

            # start_login() cancels an active background refresh immediately.
            started = asyncio.Event()
            release = asyncio.Event()

            async def blocked_fetch(*, force: bool = False):
                started.set()
                await release.wait()
                return "旧摘要", []

            service.fetch_today = blocked_fetch
            service.login_manager = SimpleNamespace(
                is_busy=lambda: False,
                start=lambda *_args, **_kwargs: {"state": "LAUNCHING"},
                cancel=lambda: {"state": "FAILED"},
            )
            bg_task = service.schedule_refresh()
            self.assertIsNotNone(bg_task)
            await asyncio.wait_for(started.wait(), timeout=2.0)

            res = await service.start_login(prefer_auto=False)
            self.assertEqual(res["state"], "LAUNCHING")
            self.assertIsNone(service._refresh_task)
            release.set()
            await asyncio.gather(bg_task, return_exceptions=True)
            self.assertTrue(bg_task.cancelled())

    async def test_auth_transition_during_disk_write_and_cached_producer_blocks_stale_writes(self):
        with tempfile.TemporaryDirectory(prefix="companion-huawei-health-") as directory:
            service = HuaweiHealthService(directory, logger=logging.getLogger("test"))
            service.fetch_today = AsyncMock(return_value=("写盘时被手动登录打断的旧摘要", []))
            real_write_text = Path.write_text
            loop = asyncio.get_running_loop()

            def write_text_then_auth_transition(path_self: Path, *args, **kwargs):
                written = real_write_text(path_self, *args, **kwargs)
                if path_self.suffix == ".tmp":
                    # Simulates start_login() calling _begin_auth_transition() on the event loop.
                    done = threading.Event()
                    def _run_on_loop():
                        service._begin_auth_transition()
                        done.set()
                    loop.call_soon_threadsafe(_run_on_loop)
                    done.wait(timeout=2.0)
                return written

            with patch.object(Path, "write_text", write_text_then_auth_transition):
                with self.assertRaises(HuaweiAuthError):
                    await service.refresh_summary(force=True)

            self.assertIsNone(service._latest)
            self.assertFalse(service.latest_path.exists())
            self.assertEqual(list(Path(directory).glob("*.tmp")), [])

            # _cached() must also reject SQLite writes when only _auth_generation rotated mid-producer.
            service._client = AsyncMock(return_value=SimpleNamespace(token="tok-old"))

            def producer_with_auth_bump(_client):
                with service._latest_io_lock:
                    service._auth_generation += 1
                return {"daily": [{"day": "2026-12-29", "restBpm": {"avg": 88}}]}

            with self.assertRaises(HuaweiAuthError):
                await service._cached("hr:7", producer_with_auth_bump, force=True)
            self.assertIsNone(service.store.get("hr:7"))

    async def test_invalidate_auth_cache_serializes_with_inflight_latest_write(self):
        with tempfile.TemporaryDirectory(prefix="companion-huawei-health-") as directory:
            service = HuaweiHealthService(directory, logger=logging.getLogger("test"))
            lock_acquired = threading.Event()
            release_lock = threading.Event()

            def simulate_inflight_commit():
                with service._latest_io_lock:
                    lock_acquired.set()
                    release_lock.wait(timeout=3.0)
                    service._latest = {
                        "observed_at": datetime.now(timezone.utc).isoformat(),
                        "summary": "并发临界区旧摘要",
                    }

            writer = threading.Thread(target=simulate_inflight_commit, daemon=True)
            writer.start()
            self.assertTrue(lock_acquired.wait(timeout=2.0))

            timer = threading.Timer(0.05, release_lock.set)
            timer.start()
            try:
                await service.invalidate_auth_cache()
            finally:
                timer.cancel()
                writer.join(timeout=2.0)

            self.assertIsNone(service._latest)
            self.assertFalse(service.latest_path.exists())

    async def test_start_login_preempts_queued_password_auto_login_and_offloads_mode_save(self):
        with tempfile.TemporaryDirectory(prefix="companion-huawei-health-") as directory:
            service = HuaweiHealthService(directory, logger=logging.getLogger("test"))
            loop_thread = threading.get_ident()
            mode_threads: list[int] = []
            started_modes: list[str] = []

            class RacingManager:
                def __init__(self):
                    self.login_mode = "password"
                    self.session = None

                def set_login_mode(self, mode):
                    mode_threads.append(threading.get_ident())
                    self.login_mode = mode

                def current_session(self):
                    return self.session

                def is_busy(self):
                    return self.session is not None

                def status(self):
                    return {"state": "LAUNCHING" if self.session else "IDLE"}

                def start(self, mode="manual", *_args, **_kwargs):
                    started_modes.append(mode)
                    if self.session is None:
                        self.session = SimpleNamespace(
                            mode=mode,
                            snapshot=lambda: {"state": "LAUNCHING", "mode": mode},
                            is_running=lambda: True,
                            cancel=lambda: None,
                            join=lambda _t=5.0: None,
                        )
                    return self.session.snapshot()

                def cancel(self):
                    self.session = None
                    return {"state": "FAILED"}

            service.login_manager = RacingManager()

            real_to_thread = asyncio.to_thread
            auto_queued = asyncio.Event()
            release_auto = asyncio.Event()
            manual_gate = asyncio.Event()

            async def staged_to_thread(func, *args, **kwargs):
                name = getattr(func, "__name__", "")
                if name == "_start_auto_login":
                    auto_queued.set()
                    await release_auto.wait()
                    res = await real_to_thread(func, *args, **kwargs)
                    return res
                if name == "_start_manual":
                    # Let the queued auto-login try to grab _login_gate_lock first.
                    release_auto.set()
                    await manual_gate.wait()
                return await real_to_thread(func, *args, **kwargs)

            with patch.object(huawei_service.asyncio, "to_thread", staged_to_thread):
                pwd_task = asyncio.create_task(service._password_token())
                await asyncio.wait_for(auto_queued.wait(), timeout=2.0)

                login_task = asyncio.create_task(service.start_login(prefer_auto=False))
                with self.assertRaises(HuaweiAuthError):
                    await pwd_task
                manual_gate.set()
                manual_res = await login_task

            self.assertEqual(manual_res["mode"], "manual")
            self.assertEqual(started_modes, ["manual"])

            # Credential/cookie mutations offload set_login_mode() to a worker thread.
            service.credentials = SimpleNamespace(
                save=lambda _a, _p: {"state": "ok"},
                clear=lambda: 1,
                status=lambda: {"state": "absent"},
            )
            await service.save_credentials("user@example.com", "secret-pass")
            await service.clear_credentials()
            self.assertEqual(len(mode_threads), 2)
            self.assertTrue(all(tid != loop_thread for tid in mode_threads))

    async def test_commit_login_token_atomically_prevents_cross_account_metric_mixing(self):
        with tempfile.TemporaryDirectory(prefix="companion-huawei-health-") as directory:
            service = HuaweiHealthService(directory, logger=logging.getLogger("test"))
            service.store.set("token", {
                "token": "TOKEN_A",
                "expire_at": time.time() + 3000,
                "obtained_at": "2026-12-29 21:00:00",
            })
            service.store.set("hr:7", {"daily": [{"day": "2026-12-29", "restBpm": {"avg": 99}}]}, ttl=600)

            class FakeClient:
                def __init__(self, token, **_kwargs):
                    self.token = token

                def resting_heart_rate(self, _days):
                    bpm = 99 if self.token == "TOKEN_A" else 58
                    return {"daily": [{"day": "2026-12-29", "restBpm": {"avg": bpm}}]}

                def sleep_records(self, _days):
                    return []

                def activities(self, _days, _limit):
                    return []

                def hrv_stats(self, _days):
                    return {}

                def stress_stats(self, _days):
                    return {}

                def athletic_performance(self):
                    return {}

                def personal_bests(self, _kind):
                    return {}

            # Pause inside commit_login_token after token write & generation bump,
            # right before store.clear_except("token"), while a concurrent refresh starts.
            clear_entered = threading.Event()
            release_clear = threading.Event()
            real_clear_except = service.store.clear_except

            def staged_clear_except(keep: str):
                clear_entered.set()
                release_clear.wait(timeout=3.0)
                return real_clear_except(keep)

            class FakeFallbackAuth:
                token_expire_at = 0.0

                def _call(self, _ws, method, **_kwargs):
                    if method == "Network.getAllCookies":
                        return {"result": {"cookies": [{"name": "CASTGC", "value": "b-castgc", "domain": ".id1.cloud.huawei.com"}]}}
                    return {}

                def _js(self, _ws, _expr):
                    return ""

                def save_cookies(self, _cookies):
                    return True

            # Exercise visible-window fallback (manual=False, mode="manual") through _finish().
            session = HuaweiLoginSession(service.login_manager, mode="auto", manual=False)
            session.mode = "manual"
            session._fallback_used = True
            session._auth = FakeFallbackAuth()
            session._ws = object()
            auth_before = service._auth_generation

            with patch.object(service.store, "clear_except", staged_clear_except), \
                    patch.object(huawei_service, "HuaweiHealthClient", FakeClient):
                login_thread = threading.Thread(target=session._finish, args=("TOKEN_B",), daemon=True)
                login_thread.start()
                self.assertTrue(await asyncio.to_thread(clear_entered.wait, 2.0))

                # Concurrent foreground refresh starting mid-commit must observe TOKEN_B only
                # and never mix Account A's 99 bpm from token or SQLite cache.
                refresh_task = asyncio.create_task(service.refresh_summary(force=True))
                await asyncio.sleep(0.05)
                release_clear.set()
                latest = await refresh_task
                login_thread.join(timeout=2.0)

            self.assertGreater(service._auth_generation, auth_before)
            self.assertEqual((service.store.get("token") or {}).get("token"), "TOKEN_B")
            self.assertIn("2026-12-29 58 bpm", latest["summary"])
            self.assertNotIn("99 bpm", latest["summary"])

    async def test_cached_never_reuses_stale_inflight_task_across_account_rotation(self):
        with tempfile.TemporaryDirectory(prefix="companion-huawei-health-") as directory:
            service = HuaweiHealthService(directory, logger=logging.getLogger("test"))
            service.store.set("token", {
                "token": "TOKEN_A",
                "expire_at": time.time() + 3000,
                "obtained_at": "2026-12-29 21:00:00",
            })
            old_producer_entered = threading.Event()
            release_old_producer = threading.Event()

            class FakeClient:
                def __init__(self, token, **_kwargs):
                    self.token = token

                def resting_heart_rate(self, _days):
                    if self.token == "TOKEN_A":
                        old_producer_entered.set()
                        release_old_producer.wait(timeout=3.0)
                        return {"daily": [{"day": "2026-12-29", "restBpm": {"avg": 99}}]}
                    return {"daily": [{"day": "2026-12-29", "restBpm": {"avg": 61}}]}

                def sleep_records(self, _days):
                    return []

                def activities(self, _days, _limit):
                    return []

                def hrv_stats(self, _days):
                    return {}

                def stress_stats(self, _days):
                    return {}

                def athletic_performance(self):
                    return {}

                def personal_bests(self, _kind):
                    return {}

            with patch.object(huawei_service, "HuaweiHealthClient", FakeClient):
                # 1) Account A starts refresh and blocks inside _cached("hr:7").
                refresh_a = asyncio.create_task(service.refresh_summary(force=True))
                self.assertTrue(await asyncio.to_thread(old_producer_entered.wait, 2.0))

                # 2) Account B completes login on worker thread while task_A is still in _cache_inflight["hr:7"].
                service.commit_login_token("TOKEN_B", time.time() + 3000, manual=True)

                # 3) Account B's first refresh must launch a fresh task rather than reusing stale task_A
                #    and must succeed with zero backoff.
                latest_b = await service.refresh_summary(force=True)
                self.assertIn("2026-12-29 61 bpm", latest_b["summary"])
                self.assertNotIn("99 bpm", latest_b["summary"])
                self.assertEqual(service._retry_after, 0.0)

                # 4) Releasing stale task_A rejects cleanly without clobbering Account B's cache/summary.
                release_old_producer.set()
                with self.assertRaises(HuaweiAuthError):
                    await refresh_a

                self.assertEqual(service.cached_context()["summary"], latest_b["summary"])
                self.assertEqual(service.store.get("hr:7")["daily"][0]["restBpm"]["avg"], 61)

            # start_login() also fails fast after aclose().
            await service.aclose()
            with self.assertRaises(HuaweiAuthError):
                await service.start_login(prefer_auto=False)


if __name__ == "__main__":
    unittest.main()
