"""Huawei Health account binding and read-only health summary service."""

from __future__ import annotations

import asyncio
import datetime
import hashlib
import json
import math
import os
import threading
import time
import uuid
import weakref
from pathlib import Path

from .vendor.hw_auth import (
    HuaweiAuth, HuaweiAuthError, MIN_COOKIE_SPECS, compute_expire_at,
)
from .vendor.hw_client import (
    AuthExpired, HuaweiHealthClient, HuaweiHealthError, format_distance_m,
    format_duration_s,
)
from .vendor.hw_credentials import HuaweiCredentialsStore, harden_dir_permissions
from .vendor.hw_login import HuaweiLoginManager, LoginFlowError
from .vendor.hw_store import HealthStore


DEFAULT_CLIENT_ID = "106533743"
DEFAULT_VERSION = "HealthKitRunningGroupPortal_6.26.4.200"
DEFAULT_TIMEZONE = "+0800"
SUMMARY_MAX_AGE = 3600
COLD_REPLY_WAIT_SECONDS = 1.0
DEFAULT_CONFIG = {
    "cookie_json": "",
    "cookie_CASTGC": "",
    "cookie_sid": "",
    "cookie_hwid_cas_sid": "",
    "cookie_HuaweiID_CAS_ISCASLOGIN": "",
    "cookie_CASLOGINSITE": "",
    "cookie_LOGINACCSITE": "",
    "browser_path": "",
    "headless": True,
    "page_timeout": 90,
    "token_ttl": 3000,
    "data_ttl": 600,
    "warmup": False,
    "login_daily_limit": 3,
    "timezone": DEFAULT_TIMEZONE,
    "client_id": DEFAULT_CLIENT_ID,
    "api_version": DEFAULT_VERSION,
    "bound_subject_id": "",
    "bound_role_id": "",
}


def _int_cfg(value, default: int, lo: int | None = None, hi: int | None = None) -> int:
    try:
        result = int(value)
    except (TypeError, ValueError):
        result = default
    if lo is not None:
        result = max(lo, result)
    if hi is not None:
        result = min(hi, result)
    return result


class HealthDataEmpty(HuaweiHealthError):
    """The cloud returned successfully, but there are no readings to project."""


class HealthConfig(dict):
    """Small persistent JSON config with the ``get`` contract used by vendor code."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        try:
            saved = json.loads(self.path.read_text(encoding="utf-8"))
        except (FileNotFoundError, OSError, ValueError, TypeError):
            saved = {}
        super().__init__({**DEFAULT_CONFIG, **(saved if isinstance(saved, dict) else {})})

    def save_config(self) -> bool:
        payload = json.dumps(self, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
        temporary = self.path.with_name(".config-" + os.urandom(8).hex() + ".tmp")
        try:
            temporary.write_text(payload, encoding="utf-8", newline="\n")
            temporary.replace(self.path)
            return True
        finally:
            temporary.unlink(missing_ok=True)


class HuaweiHealthService:
    """Owns one user-authorized Huawei Health cloud account per installation."""

    def __init__(self, data_dir, *, logger):
        self.data_dir = str(Path(data_dir))
        Path(self.data_dir).mkdir(parents=True, exist_ok=True)
        self.logger = logger
        self.config = HealthConfig(Path(self.data_dir) / "config.json")
        self.cookie_file = os.path.join(self.data_dir, "hw_cookies.json")
        self.db_path = os.path.join(self.data_dir, "health.db")
        self.latest_path = Path(self.data_dir) / "latest_health.json"
        self.store = HealthStore(self.db_path)
        self.credentials = HuaweiCredentialsStore(self.data_dir)
        self.login_manager = HuaweiLoginManager(self)
        self._lock = asyncio.Lock()
        self._latest_io_lock = threading.Lock()
        self._store_lock = threading.RLock()
        self._login_gate_lock = threading.Lock()
        self._cache_inflight: dict[str, tuple[asyncio.Task, int, int, int]] = {}
        self._cache_active: set[asyncio.Task] = set()
        self._cache_generation = 0
        self._auth_generation = 0
        self._manual_login_pending = 0
        self._auto_renewal_seq = 0
        self._last_auto_renewal_generation = -1
        self._retry_after = 0.0
        self._cold_wait_after = 0.0
        try:
            saved = json.loads(self.latest_path.read_text(encoding="utf-8"))
            self._latest = saved if isinstance(saved, dict) else None
        except (FileNotFoundError, OSError, ValueError, TypeError):
            self._latest = None
        self._refresh_task: asyncio.Task | None = None
        self._refresh_inflight: asyncio.Task | None = None
        self._refresh_inflight_meta: tuple[int, int, int, bool] | None = None
        self._refresh_active: set[asyncio.Task] = set()
        self._cancelled_tasks: weakref.WeakSet[asyncio.Task] = weakref.WeakSet()
        self._refresh_flight_seq = 0
        self._last_committed_flight_seq = 0
        self._harden_task: asyncio.Task | None = None
        self._initialized = False
        self._closed = False

    @property
    def auth(self) -> HuaweiAuth:
        return HuaweiAuth(
            cookie_file=self.cookie_file,
            profile_dir=os.path.join(self.data_dir, "browser_profile"),
            browser_path=(self.config.get("browser_path") or "").strip(),
            headless=bool(self.config.get("headless", True)),
            page_timeout=_int_cfg(self.config.get("page_timeout"), 90, 1, 600),
            logger=self.logger,
        )

    async def initialize(self) -> None:
        if self._initialized:
            return
        self._initialized = True
        async def _harden_bg() -> None:
            try:
                await asyncio.to_thread(harden_dir_permissions, self.data_dir)
            except Exception:
                pass

        try:
            task = asyncio.create_task(_harden_bg(), name="companion-v2:huawei-health-harden")
            self._harden_task = task
            task.add_done_callback(
                lambda t: setattr(self, "_harden_task", None) if self._harden_task is t else None
            )
        except RuntimeError:
            pass
        raw = str(self.config.get("cookie_json") or "").strip()
        fields = {name: self.config.get("cookie_" + name, "")
                  for name, _, _ in MIN_COOKIE_SPECS}
        if raw or any(str(value or "").strip() for value in fields.values()):
            try:
                await asyncio.to_thread(self.auth.import_cookie_sources, raw, fields, True)
            except Exception as error:
                self.logger.warning("[HuaweiHealth] 配置 cookie 导入失败 error_type=%s",
                                    type(error).__name__)

    async def _cancel_active_login(self) -> None:
        manager = getattr(self, "login_manager", None)
        if manager is None:
            return

        def _cancel_sync() -> None:
            with self._login_gate_lock:
                is_busy = getattr(manager, "is_busy", None)
                current_session = getattr(manager, "current_session", None)
                session = None
                if callable(current_session):
                    try:
                        session = current_session()
                    except Exception:
                        session = None
                busy = False
                if callable(is_busy):
                    try:
                        busy = bool(is_busy())
                    except Exception:
                        busy = False
                running = bool(
                    session is not None
                    and callable(getattr(session, "is_running", None))
                    and session.is_running()
                )
                if not busy and not running:
                    return
                cancel = getattr(manager, "cancel", None)
                if callable(cancel):
                    cancel()

        try:
            await asyncio.to_thread(_cancel_sync)
        except Exception as error:
            self.logger.warning(
                "[HuaweiHealth] 取消在途登录会话失败 error_type=%s", type(error).__name__
            )

    async def _cancel_owned_login_session(
        self, owned_session, *, fallback_manager_cancel: bool = False
    ) -> None:
        manager = getattr(self, "login_manager", None)
        if owned_session is None:
            if fallback_manager_cancel and manager is not None:
                cancel = getattr(manager, "cancel", None)
                if callable(cancel):
                    def _fallback_cancel_sync() -> None:
                        with self._login_gate_lock:
                            cancel()
                    try:
                        await asyncio.to_thread(_fallback_cancel_sync)
                    except Exception as error:
                        self.logger.warning(
                            "[HuaweiHealth] 取消在途登录会话失败 error_type=%s",
                            type(error).__name__,
                        )
            return

        def _cancel_sync() -> None:
            with self._login_gate_lock:
                cancel_fn = getattr(owned_session, "cancel", None)
                if callable(cancel_fn):
                    cancel_fn()
                current_fn = getattr(manager, "current_session", None)
                current = current_fn() if callable(current_fn) else None
                if current is owned_session and callable(getattr(manager, "cancel", None)):
                    manager.cancel()
                elif callable(getattr(owned_session, "join", None)):
                    owned_session.join(15)

        try:
            await asyncio.to_thread(_cancel_sync)
        except Exception as error:
            self.logger.warning(
                "[HuaweiHealth] 取消在途登录会话失败 error_type=%s", type(error).__name__
            )

    def _on_manual_login_finished(self) -> None:
        with self._latest_io_lock:
            self._auth_generation += 1

    async def _password_token(self) -> str:
        manager = self.login_manager
        auth_generation = self._auth_generation
        cancel_flag = threading.Event()
        started_box: dict = {"owned": None, "fallback": False}
        owned_session = None
        fallback_cancel = False

        def _start_auto_login():
            with self._login_gate_lock:
                with self._latest_io_lock:
                    if (
                        cancel_flag.is_set()
                        or self._closed
                        or self._manual_login_pending > 0
                        or auth_generation != self._auth_generation
                        or getattr(manager, "login_mode", "cookie") != "password"
                    ):
                        raise HuaweiAuthError("健康账号已更新，请重新拉取。")
                is_busy = getattr(manager, "is_busy", None)
                if callable(is_busy) and is_busy():
                    raise HuaweiAuthError("当前已有登录会话进行中，请先在感知页的华为健康卡完成验证。")
                current_fn = getattr(manager, "current_session", None)
                prev_session = current_fn() if callable(current_fn) else None
                manager.start("auto", manual=False)
                cur_session = current_fn() if callable(current_fn) else None
                owned = (
                    cur_session
                    if (cur_session is not None and cur_session is not prev_session)
                    else None
                )
                fallback = owned is None and not callable(current_fn)
                with self._latest_io_lock:
                    stale = (
                        cancel_flag.is_set()
                        or self._closed
                        or self._manual_login_pending > 0
                        or auth_generation != self._auth_generation
                        or getattr(manager, "login_mode", "cookie") != "password"
                    )
                if stale:
                    if owned is not None:
                        if callable(getattr(owned, "cancel", None)):
                            owned.cancel()
                        if callable(getattr(owned, "join", None)):
                            owned.join(15)
                    elif fallback and callable(getattr(manager, "cancel", None)):
                        manager.cancel()
                    raise HuaweiAuthError("健康账号已更新，请重新拉取。")
                started_box["owned"] = owned
                started_box["fallback"] = fallback
                return owned, fallback

        def _cancel_started_box_sync() -> None:
            with self._login_gate_lock:
                cancel_flag.set()
                owned_now = started_box["owned"]
                fallback_now = bool(started_box["fallback"])
                started_box["owned"] = None
                started_box["fallback"] = False
                try:
                    if owned_now is not None:
                        if callable(getattr(owned_now, "cancel", None)):
                            owned_now.cancel()
                        current_fn = getattr(manager, "current_session", None)
                        current = current_fn() if callable(current_fn) else None
                        if current is owned_now and callable(getattr(manager, "cancel", None)):
                            manager.cancel()
                        elif callable(getattr(owned_now, "join", None)):
                            owned_now.join(15)
                    elif fallback_now and callable(getattr(manager, "cancel", None)):
                        manager.cancel()
                except Exception as error:
                    self.logger.warning(
                        "[HuaweiHealth] 取消在途登录会话失败 error_type=%s",
                        type(error).__name__,
                    )

        try:
            owned_session, fallback_cancel = await asyncio.to_thread(_start_auto_login)
        except LoginFlowError as error:
            labels = {
                "credentials_missing": "尚未保存账号密码，请先在感知页的华为健康卡保存凭据。",
                "credentials_corrupt": "账号密码凭据已损坏，请重新保存。",
                "credentials_locked": "账号密码凭据被占用或无权读取，请稍后重试。",
                "credentials_unavailable": "当前系统不支持安全凭据登录，请使用 Cookie 方式。",
                "daily_limit": "今日自动登录失败次数已达上限，请稍后再试。",
                "cooldown": "自动登录失败冷却中，请稍后再试。",
            }
            raise HuaweiAuthError(labels.get(error.code, "自动登录无法启动。")) from error
        except asyncio.CancelledError:
            cancel_flag.set()
            try:
                await asyncio.shield(asyncio.to_thread(_cancel_started_box_sync))
            except BaseException:
                pass
            raise
        deadline = time.monotonic() + 100
        try:
            while time.monotonic() < deadline:
                if self._closed or auth_generation != self._auth_generation:
                    raise HuaweiAuthError("健康账号已更新，请重新拉取。")
                if owned_session is not None and callable(getattr(owned_session, "snapshot", None)):
                    status = owned_session.snapshot()
                else:
                    status = manager.status()
                state = status.get("state") or "IDLE"
                if state == "DONE":
                    if self._closed or auth_generation != self._auth_generation:
                        raise HuaweiAuthError("健康账号已更新，请重新拉取。")
                    cached = await asyncio.to_thread(self._read_token_sync)
                    if cached.get("token"):
                        with self._latest_io_lock:
                            if self._closed or auth_generation != self._auth_generation:
                                raise HuaweiAuthError("健康账号已更新，请重新拉取。")
                            self._auto_renewal_seq += 1
                            self._last_auto_renewal_generation = self._cache_generation
                        return cached["token"]
                    raise HuaweiAuthError("自动登录完成但未拿到有效 token。")
                if state == "FAILED":
                    raise HuaweiAuthError(status.get("message") or "自动登录失败。")
                if state in ("NEED_SMS", "NEED_CRED", "NEED_TRUST"):
                    raise HuaweiAuthError("自动登录需要你在感知页的华为健康卡继续完成验证。")
                await asyncio.sleep(0.5)
            await self._cancel_owned_login_session(
                owned_session, fallback_manager_cancel=fallback_cancel
            )
            raise HuaweiAuthError("自动登录等待超时，已取消本次会话。")
        except asyncio.CancelledError:
            cancel_flag.set()
            if owned_session is not None and callable(getattr(owned_session, "cancel", None)):
                try:
                    owned_session.cancel()
                except Exception:
                    pass
            try:
                await asyncio.shield(
                    self._cancel_owned_login_session(
                        owned_session, fallback_manager_cancel=fallback_cancel
                    )
                )
            except BaseException:
                pass
            raise
        except HuaweiAuthError:
            if self._closed or auth_generation != self._auth_generation:
                await self._cancel_owned_login_session(
                    owned_session, fallback_manager_cancel=fallback_cancel
                )
            raise

    def _read_token_sync(self) -> dict:
        with self._store_lock:
            cached = self.store.get("token")
            return cached if isinstance(cached, dict) else {}

    def _read_cached_metric_sync(self, key: str) -> tuple[bool, object]:
        with self._store_lock:
            hit = self.store.get(key)
            if hit is not None or self.store.has(key):
                return True, hit
            return False, None

    def commit_login_token(self, token: str, expire_at: float, *, manual: bool = False) -> None:
        """Atomically persist a newly obtained login token, rotate generations, and clear caches."""
        with self._store_lock:
            self.store.set("token", {
                "token": token,
                "expire_at": expire_at,
                "obtained_at": time.strftime("%Y-%m-%d %H:%M:%S"),
            })
            with self._latest_io_lock:
                if manual:
                    self._auth_generation += 1
                self._cache_generation += 1
                self._retry_after = 0.0
                self._cold_wait_after = 0.0
                self._latest = None
                try:
                    self.latest_path.unlink(missing_ok=True)
                except OSError as error:
                    self.logger.warning(
                        "[HuaweiHealth] 摘要清理失败 error_type=%s", type(error).__name__
                    )
            try:
                self.store.clear_except("token")
            except Exception:
                pass

    def _save_token_if_current_sync(
        self,
        *,
        token: str,
        mode: str,
        token_expire_at: float,
        ttl: int,
        start_cache_gen: int,
        auth_generation: int,
        start_auto_seq: int,
    ) -> None:
        with self._store_lock:
            with self._latest_io_lock:
                if (
                    self._closed
                    or self._effective_refresh_generation(
                        start_cache_gen, auth_generation, start_auto_seq
                    ) is None
                ):
                    raise HuaweiAuthError("健康账号已更新，请重新拉取。")
            stored = self.store.get("token") or {}
            if mode == "password" and stored.get("token") == token and stored.get("expire_at"):
                expire_at = float(stored["expire_at"])
            else:
                expire_at = compute_expire_at(token_expire_at, ttl, time.time())
            self.store.set("token", {
                "token": token, "expire_at": expire_at,
                "obtained_at": time.strftime("%Y-%m-%d %H:%M:%S"),
            })

    def _delete_token_if_current_sync(
        self,
        used_token: str,
        expected_cache_gen: int,
        expected_auth_gen: int,
    ) -> None:
        with self._store_lock:
            with self._latest_io_lock:
                if (
                    self._closed
                    or expected_cache_gen != self._cache_generation
                    or expected_auth_gen != self._auth_generation
                ):
                    return
            if (self.store.get("token") or {}).get("token") == used_token:
                self.store.delete("token")

    def _store_cached_metric_sync(
        self,
        key: str,
        result,
        ttl: int,
        expected_cache_gen: int,
        expected_auth_gen: int,
    ) -> None:
        with self._store_lock:
            with self._latest_io_lock:
                if (
                    self._closed
                    or expected_cache_gen != self._cache_generation
                    or expected_auth_gen != self._auth_generation
                ):
                    raise HuaweiAuthError("健康账号已更新，请重新拉取。")
            if ttl > 0:
                self.store.set(key, result, ttl=ttl)

    async def _token(self, force: bool = False, stale_token: str = "") -> str:
        if not force:
            cached = await asyncio.to_thread(self._read_token_sync)
            if cached.get("token") and cached.get("expire_at", 0) > time.time():
                return cached["token"]
        async with self._lock:
            with self._latest_io_lock:
                start_cache_gen = self._cache_generation
                auth_generation = self._auth_generation
                start_auto_seq = self._auto_renewal_seq
            cached = await asyncio.to_thread(self._read_token_sync)
            if cached.get("token") and cached.get("expire_at", 0) > time.time():
                if not force or (stale_token and cached.get("token") != stale_token):
                    return cached["token"]
            mode = getattr(self.login_manager, "login_mode", "cookie")
            auth = self.auth
            if mode == "password":
                try:
                    token = await self._password_token()
                except HuaweiAuthError:
                    if self._effective_refresh_generation(
                        start_cache_gen, auth_generation, start_auto_seq
                    ) is None:
                        raise
                    if self.login_manager.is_busy() or not os.path.exists(self.cookie_file):
                        raise
                    token = await asyncio.to_thread(auth.fetch_token)
            else:
                token = await asyncio.to_thread(auth.fetch_token)
            ttl = _int_cfg(self.config.get("token_ttl"), 3000, 0, 86400)
            await asyncio.to_thread(
                self._save_token_if_current_sync,
                token=token,
                mode=mode,
                token_expire_at=float(getattr(auth, "token_expire_at", 0.0) or 0.0),
                ttl=ttl,
                start_cache_gen=start_cache_gen,
                auth_generation=auth_generation,
                start_auto_seq=start_auto_seq,
            )
            return token

    async def _client(self, force: bool = False, stale_token: str = "") -> HuaweiHealthClient:
        token = await self._token(force=force, stale_token=stale_token)
        return HuaweiHealthClient(
            token,
            client_id=str(self.config.get("client_id") or DEFAULT_CLIENT_ID),
            version=str(self.config.get("api_version") or DEFAULT_VERSION),
            timezone=str(self.config.get("timezone") or DEFAULT_TIMEZONE),
        )

    async def _cached(self, key: str, producer, ttl: int | None = None, force: bool = False):
        if not force:
            found, hit = await asyncio.to_thread(self._read_cached_metric_sync, key)
            if found:
                return hit
        ttl = _int_cfg(self.config.get("data_ttl"), 600, 0, 86400) if ttl is None else ttl
        if _int_cfg(self.config.get("data_ttl"), 600, 0, 86400) <= 0:
            ttl = 0
        with self._latest_io_lock:
            cur_cache_gen = self._cache_generation
            cur_auth_gen = self._auth_generation
            cur_auto_seq = self._auto_renewal_seq
        entry = self._cache_inflight.get(key)
        reusable = (
            entry is not None
            and not entry[0].done()
            and entry[2] == cur_auth_gen
            and self._effective_refresh_generation(entry[1], entry[2], entry[3]) == cur_cache_gen
        )
        if reusable:
            task = entry[0]
        else:
            async def produce():
                used_token = ""
                async def run(force_auth: bool, stale_token: str = ""):
                    nonlocal used_token
                    with self._latest_io_lock:
                        start_cache_gen = self._cache_generation
                        start_auth_gen = self._auth_generation
                        start_auto_seq = self._auto_renewal_seq
                    client = await self._client(force=force_auth, stale_token=stale_token)
                    used_token = client.token
                    generation = self._effective_refresh_generation(
                        start_cache_gen, start_auth_gen, start_auto_seq
                    )
                    if generation is None:
                        raise HuaweiAuthError("健康账号已更新，请重新拉取。")
                    try:
                        result = await asyncio.to_thread(producer, client)
                    except AuthExpired:
                        await asyncio.to_thread(
                            self._delete_token_if_current_sync,
                            used_token,
                            generation,
                            start_auth_gen,
                        )
                        raise
                    if (
                        generation != self._cache_generation
                        or start_auth_gen != self._auth_generation
                    ):
                        raise HuaweiAuthError("健康账号已更新，请重新拉取。")
                    return result, generation, start_auth_gen
                try:
                    try:
                        result, generation, start_auth_gen = await run(False)
                    except AuthExpired:
                        result, generation, start_auth_gen = await run(True, stale_token=used_token)
                    await asyncio.to_thread(
                        self._store_cached_metric_sync,
                        key,
                        result,
                        ttl,
                        generation,
                        start_auth_gen,
                    )
                    return result
                finally:
                    current = asyncio.current_task()
                    if current is not None:
                        self._cache_active.discard(current)
                        existing = self._cache_inflight.get(key)
                        if existing is not None and existing[0] is current:
                            self._cache_inflight.pop(key, None)

            task = asyncio.create_task(produce())
            self._cache_active.add(task)
            self._cache_inflight[key] = (task, cur_cache_gen, cur_auth_gen, cur_auto_seq)
            task.add_done_callback(self._consume_task_exception)
        return await asyncio.shield(task)

    def _collect_and_clear_cache_tasks(self) -> list[asyncio.Task]:
        inflight = [entry[0] for entry in self._cache_inflight.values()]
        active = list(self._cache_active)
        self._cache_inflight.clear()
        self._cache_active.clear()
        return list(dict.fromkeys((*inflight, *active)))

    def clear_health_cache(self) -> None:
        """Synchronous cache reset for the login worker thread; keeps the token row."""
        with self._store_lock:
            with self._latest_io_lock:
                self._cache_generation += 1
                self._retry_after = 0.0
                self._cold_wait_after = 0.0
                self._latest = None
                try:
                    self.latest_path.unlink(missing_ok=True)
                except OSError as error:
                    self.logger.warning("[HuaweiHealth] 摘要清理失败 error_type=%s", type(error).__name__)
            try:
                self.store.clear_except("token")
            except Exception:
                pass

    def _clear_auth_storage_sync(self) -> None:
        with self._store_lock:
            try:
                self.store.delete("token")
            except Exception as error:
                self.logger.warning("[HuaweiHealth] 令牌清理失败 error_type=%s", type(error).__name__)
            self.clear_health_cache()

    async def invalidate_auth_cache(self) -> None:
        with self._latest_io_lock:
            self._auth_generation += 1
            self._cache_generation += 1
            self._retry_after = 0.0
            self._cold_wait_after = 0.0
            self._latest = None
        refresh_task = self._refresh_task
        self._refresh_task = None
        active_refreshes = list(self._refresh_active)
        self._refresh_active.clear()
        self._refresh_inflight = None
        self._refresh_inflight_meta = None
        inflight = self._collect_and_clear_cache_tasks()
        for task in dict.fromkeys((refresh_task, *active_refreshes, *inflight)):
            if task is not None and not task.done():
                self._cancelled_tasks.add(task)
                task.cancel()
        try:
            await self._cancel_active_login()
        finally:
            await asyncio.to_thread(self._clear_auth_storage_sync)

    def _begin_auth_transition(self) -> None:
        with self._latest_io_lock:
            self._auth_generation += 1
        refresh_task = self._refresh_task
        self._refresh_task = None
        active_refreshes = list(self._refresh_active)
        self._refresh_active.clear()
        self._refresh_inflight = None
        self._refresh_inflight_meta = None
        inflight = self._collect_and_clear_cache_tasks()
        for task in dict.fromkeys((refresh_task, *active_refreshes, *inflight)):
            if task is not None and not task.done():
                self._cancelled_tasks.add(task)
                task.cancel()

    async def import_cookie(self, text: str = "", fields: dict | None = None) -> int:
        self._begin_auth_transition()
        await self._cancel_active_login()
        count = await asyncio.to_thread(self.auth.import_cookie_sources, text or "", fields or {})
        await asyncio.to_thread(self.login_manager.set_login_mode, "cookie")
        await self.invalidate_auth_cache()
        return count

    async def clear_cookie(self) -> None:
        self._begin_auth_transition()
        await self._cancel_active_login()
        await asyncio.to_thread(self.auth.clear_cookies)
        await self.invalidate_auth_cache()

    async def save_credentials(self, account: str, password: str) -> dict:
        account, password = str(account or "").strip(), str(password or "")
        if not account or not password:
            raise ValueError("账号和密码都不能为空")
        self._begin_auth_transition()
        await self._cancel_active_login()
        result = await asyncio.to_thread(self.credentials.save, account, password)
        await asyncio.to_thread(self.login_manager.set_login_mode, "password")
        await self.invalidate_auth_cache()
        return result

    async def clear_credentials(self) -> bool:
        self._begin_auth_transition()
        await self._cancel_active_login()
        result = await asyncio.to_thread(self.credentials.clear)
        await asyncio.to_thread(self.login_manager.set_login_mode, "cookie")
        await self.invalidate_auth_cache()
        return int(result or 0) > 0

    async def start_login(self, *, auto_trust: bool = True, prefer_auto: bool = False,
                          visible_fallback: bool = False) -> dict:
        if self._closed:
            raise HuaweiAuthError("健康服务已关闭。")
        with self._latest_io_lock:
            self._manual_login_pending += 1
        transitioned = False
        try:
            if not bool(self.login_manager.is_busy()):
                self._begin_auth_transition()
                transitioned = True

            def _start_manual() -> tuple[dict, bool]:
                with self._login_gate_lock:
                    was_busy = bool(self.login_manager.is_busy())
                    if not was_busy and not transitioned:
                        with self._latest_io_lock:
                            self._auth_generation += 1
                    res = self.login_manager.start(
                        "auto" if prefer_auto else "manual",
                        auto_trust, visible_fallback, True, prefer_auto,
                    )
                    return res, was_busy

            result, was_busy = await asyncio.to_thread(_start_manual)
            if not was_busy and not transitioned:
                self._begin_auth_transition()
            return result
        finally:
            with self._latest_io_lock:
                self._manual_login_pending = max(0, self._manual_login_pending - 1)

    async def login_status(self) -> dict:
        return self.login_manager.status()

    async def submit_sms(self, code: str) -> dict:
        return await asyncio.to_thread(self.login_manager.submit_sms, str(code or "").strip())

    async def submit_trust(self, choice: str) -> dict:
        return await asyncio.to_thread(self.login_manager.submit_trust, str(choice or "later"))

    async def cancel_login(self) -> dict:
        return await asyncio.to_thread(self.login_manager.cancel)

    def _stat_line(self, stats: dict, count_label: str = "条") -> str:
        if not stats:
            return "无数据"
        parts = []
        for key, label in (("avg", "均"), ("min", "最低"), ("max", "最高")):
            if stats.get(key) is not None:
                parts.append("%s%s" % (label, stats[key]))
        if stats.get("count") is not None:
            parts.append("%s %s" % (stats["count"], count_label))
        return " / ".join(parts) if parts else "无数据"

    def _metric_text(self, parsed: dict, unit: str) -> str:
        lines = []
        for stats in (parsed.get("overall") or {}).values():
            if isinstance(stats, dict) and any(stats.get(k) is not None for k in ("avg", "min", "max")):
                lines.append(f"{self._stat_line(stats, '天')}（{unit}）")
        daily = self._daily_points(parsed)
        if daily:
            lines.append("按天：" + "；".join(f"{day} {value:g} {unit}" for day, value in daily[-7:]))
        return "\n".join(lines)

    def _stress_text(self, stats: dict) -> str:
        overall = (stats or {}).get("overall") if isinstance(stats, dict) else None
        daily = (stats or {}).get("daily") if isinstance(stats, dict) else None
        values = overall.get("stressScore") if isinstance(overall, dict) else None
        if not isinstance(values, dict) or not values:
            return ""
        line = "均%s / 最低%s / 最高%s（%s 次采样）" % (
            values.get("avg", "-"), values.get("min", "-"), values.get("max", "-"),
            values.get("count", "-"))
        if isinstance(daily, list) and daily:
            line += "\n按天：" + "；".join(
                "%s %s" % (item.get("day"), (item.get("stressScore") or {}).get("avg", "-"))
                for item in daily[-7:] if isinstance(item, dict))
        return line

    def _performance_text(self, data: dict) -> str:
        if not isinstance(data, dict) or not data:
            return ""
        bits = []
        for key, label in (("runningAbility", "跑力"), ("condition", "状态"),
                           ("fitness", "体能"), ("fatigue", "疲劳")):
            if data.get(key) is not None:
                bits.append("%s %s" % (label, round(float(data[key]), 1)))
        times = data.get("predictedTimes") or {}
        labels = {"km1": "1km", "km3": "3km", "km5": "5km", "km10": "10km",
                  "halfMarathon": "半马", "marathon": "全马"}
        predicted = []
        for key, label in labels.items():
            value = times.get(key) if isinstance(times, dict) else None
            if isinstance(value, (int, float)) and value > 0:
                predicted.append("%s %s" % (label, format_duration_s(value)))
        if predicted:
            bits.append("预测 " + " / ".join(predicted))
        return "；".join(bits)

    def _personal_bests_text(self, data: dict) -> str:
        reports = data.get("sportReports") if isinstance(data, dict) else None
        if not isinstance(reports, list) or not reports:
            return ""
        lines = []
        for report in reports:
            if not isinstance(report, dict):
                continue
            labels = {"bestRunDistance": "最远跑步", "bestRunPartTime5KM": "5km 最佳",
                      "bestRunPartTime3KM": "3km 最佳", "bestRunPace": "最佳配速",
                      "accumulatedRunDistance": "累计跑步"}
            for item in report.get("personalBest") or []:
                if not isinstance(item, dict) or item.get("value") is None:
                    continue
                name = labels.get(item.get("name"), item.get("name"))
                value = float(item["value"])
                if "Distance" in str(item.get("name")):
                    text = format_distance_m(value)
                elif "Pace" in str(item.get("name")):
                    text = "%s / km" % format_duration_s(value)
                elif "Time" in str(item.get("name")):
                    text = format_duration_s(value)
                else:
                    text = str(item["value"])
                lines.append("%s：%s" % (name, text))
            for item in report.get("accumulate") or []:
                if isinstance(item, dict) and item.get("name") == "accumulatedRunDistance" and item.get("value") is not None:
                    lines.append("累计跑步：%s" % format_distance_m(float(item["value"])))
        return "；".join(dict.fromkeys(lines))

    def _sleep_text(self, records: list) -> str:
        if not records:
            return ""
        lines = []
        for record in records[-7:]:
            values = {}
            for item in record.get("value") or []:
                if not isinstance(item, dict):
                    continue
                for key in ("floatValue", "integerValue", "longValue", "doubleValue"):
                    if item.get(key) is not None:
                        values[item.get("fieldName")] = item[key]
                        break
            start = record.get("startTime")
            try:
                day = datetime.datetime.fromtimestamp(int(start) / 1e9).strftime("%m-%d")
            except Exception:
                day = "?"
            bits = []
            for keys, label, unit in (
                (("all_sleep_time", "allSleepTime"), "总睡", "分"),
                (("sleep_score", "sleepScore"), "得分", ""),
                (("deep_sleep_time", "deepSleepTime"), "深睡", "分"),
                (("dream_time", "dreamTime"), "REM", "分"),
                (("awake_time", "awakeTime"), "清醒", "分"),
                (("wakeup_count", "wakeupCount"), "夜醒", "次"),
            ):
                value = next((values.get(key) for key in keys if values.get(key) is not None), None)
                if value is not None:
                    bits.append("%s %s%s" % (label, value, unit))
            lines.append("%s %s" % (day, "，".join(bits) or "有记录"))
        return "\n".join(lines)

    @staticmethod
    def _activity_metrics(summary: dict) -> dict:
        """Flatten Huawei's dataSummary blocks into the few numbers worth showing."""
        result = {}
        for block in (summary or {}).get("dataSummary") or []:
            if not isinstance(block, dict):
                continue
            kind = str(block.get("dataTypeName") or "")
            values = {}
            for item in block.get("value") or []:
                if not isinstance(item, dict):
                    continue
                for key in ("floatValue", "integerValue", "longValue", "doubleValue"):
                    if item.get(key) is not None:
                        values[item.get("fieldName")] = item[key]
                        break
            if kind.endswith("continuous.distance.total"):
                result["distance"] = values.get("distance")
            elif kind.endswith("continuous.calories.burnt.total"):
                result["calories"] = values.get("calories_total")
            elif kind.endswith("continuous.heart_rate.statistics"):
                if values.get("avg") is not None:
                    result["heart_rate"] = "%s/%s" % (values.get("avg"), values.get("max", "-"))
            elif kind.endswith("continuous.steps.total"):
                result["steps"] = values.get("steps")
        return result

    def _activities_text(self, activities: list, limit: int = 5) -> str:
        if not activities:
            return ""
        lines = []
        for item in activities[:limit]:
            when = item.get("startTime") or item.get("endTime") or ""
            try:
                when = time.strftime("%m-%d %H:%M", time.localtime(int(when) / 1000))
            except Exception:
                when = str(when)
            summary = item.get("activitySummary") if isinstance(item.get("activitySummary"), dict) else {}
            metrics = self._activity_metrics(summary)
            start, end = item.get("startTime"), item.get("endTime")
            if isinstance(start, (int, float)) and isinstance(end, (int, float)) and end > start:
                metrics.setdefault("duration", (end - start) / 1000)
            distance = metrics.get("distance", item.get("distance"))
            duration = metrics.get("duration")
            calories, heart = metrics.get("calories"), metrics.get("heart_rate")
            details = []
            if distance:
                details.append(format_distance_m(distance))
            if duration:
                details.append(format_duration_s(duration))
            if calories:
                details.append("%s 千卡" % round(float(calories)))
            if metrics.get("steps") is not None:
                details.append("%s 步" % metrics["steps"])
            if heart:
                details.append("心率 %s" % heart)
            lines.append("%s 运动类型%s %s" % (
                when, item.get("activityType", "-"), " · ".join(details) or "无摘要"))
        return "\n".join(lines)

    @staticmethod
    def _epoch_iso(value, *, nanoseconds=False):
        try:
            number = float(value)
            seconds = number / 1e9 if nanoseconds else (number / 1000 if number > 1e11 else number)
            return datetime.datetime.fromtimestamp(seconds, datetime.timezone.utc).isoformat()
        except (TypeError, ValueError, OverflowError, OSError):
            return ""

    @staticmethod
    def _daily_points(parsed):
        """Huawei groups statistics under a field name, e.g. restBpm or avgHrv."""
        points = []
        for item in (parsed or {}).get("daily") or []:
            if not isinstance(item, dict):
                continue
            for stats in (item, *item.values()):
                if not isinstance(stats, dict):
                    continue
                value = stats.get("avg")
                if value is None:
                    value = stats.get("max")
                try:
                    value = float(value)
                except (TypeError, ValueError, OverflowError):
                    continue
                if math.isfinite(value):
                    points.append((item.get("day") or "", value))
                    break
        return points

    def _trend_event(self, resting_hr, hrv, now):
        hr_values = [value for _, value in self._daily_points(resting_hr)]
        hrv_values = [value for _, value in self._daily_points(hrv)]
        if len(hr_values) < 4 or len(hrv_values) < 4:
            return None
        recent_hr = sum(hr_values[-3:]) / 3
        baseline_hr = sum(hr_values[-6:-3]) / max(1, len(hr_values[-6:-3]))
        recent_hrv = sum(hrv_values[-3:]) / 3
        baseline_hrv = sum(hrv_values[-6:-3]) / max(1, len(hrv_values[-6:-3]))
        hr_change = ((recent_hr - baseline_hr) / baseline_hr * 100) if baseline_hr else 0
        hrv_change = ((recent_hrv - baseline_hrv) / baseline_hrv * 100) if baseline_hrv else 0
        if hr_change < 7 and hrv_change > -15:
            return None
        event_id = "recovery-" + hashlib.sha256(
            f"{now.date().isoformat()}:{round(hr_change, 1)}:{round(hrv_change, 1)}".encode()).hexdigest()[:20]
        return {
            "event_id": event_id,
            "kind": "recovery_trend",
            "occurred_at": now.isoformat(),
            "summary": "最近几天的恢复状态有些变化，可以作为关心或承接话题的背景，不要求主动提起。",
            "facts": {"resting_hr_change_percent": round(hr_change, 1),
                      "hrv_change_percent": round(hrv_change, 1)},
        }

    def _weekly_event(self, events, now):
        week_start = now - datetime.timedelta(days=7)
        completed = [event for event in events
                     if week_start <= datetime.datetime.fromisoformat(event["occurred_at"]) <= now]
        sleep_count = sum(event["kind"] == "sleep_completed" for event in completed)
        activity_count = sum(event["kind"] == "workout_completed" for event in completed)
        if sleep_count < 2 and activity_count < 1:
            return None
        event_id = "weekly-" + now.strftime("%G-W%V")
        return {
            "event_id": event_id,
            "kind": "weekly_review",
            "occurred_at": now.isoformat(),
            "summary": "最近一周有一些健康记录，可以作为一次轻松的共同回顾，也可以只当语气背景。",
            "facts": {"sleep_records": sleep_count, "workout_records": activity_count},
        }

    def _health_events(self, sleep_records, activities, resting_hr=None, hrv=None):
        sleep_records = sleep_records if isinstance(sleep_records, list) else []
        activities = activities if isinstance(activities, list) else []
        events = []
        for record in sleep_records[-7:]:
            if not isinstance(record, dict):
                continue
            start = self._epoch_iso(record.get("startTime"), nanoseconds=True)
            end = self._epoch_iso(record.get("endTime"), nanoseconds=True)
            if not end:
                continue
            values = {}
            for item in record.get("value") or []:
                if not isinstance(item, dict):
                    continue
                for key in ("floatValue", "integerValue", "longValue", "doubleValue"):
                    if item.get(key) is not None:
                        values[item.get("fieldName")] = item[key]
                        break
            total = next((values.get(key) for key in ("all_sleep_time", "allSleepTime")
                          if values.get(key) is not None), None)
            event_id = "sleep-" + hashlib.sha256(f"{start}:{end}:{total}".encode()).hexdigest()[:20]
            facts = {"started_at": start, "ended_at": end}
            if total is not None:
                facts["duration_minutes"] = round(float(total), 1)
            events.append({
                "event_id": event_id,
                "kind": "sleep_completed",
                "occurred_at": end,
                "summary": "昨晚的睡眠记录已经完成，适合作为一句自然问候或关心时的背景，不要求主动提起。",
                "facts": facts,
            })
        for item in activities[-10:]:
            if not isinstance(item, dict):
                continue
            started = self._epoch_iso(item.get("startTime"))
            ended = self._epoch_iso(item.get("endTime"))
            if not ended:
                continue
            activity_type = str(item.get("activityType") or "运动")
            summary = item.get("activitySummary")
            metrics = self._activity_metrics(summary) if isinstance(summary, dict) else {}
            distance = item.get("distance", metrics.get("distance"))
            duration = item.get("duration")
            facts = {"activity_type": activity_type}
            if isinstance(distance, (int, float)):
                facts["distance_km"] = round(float(distance) / 1000, 2)
            if isinstance(duration, (int, float)):
                facts["duration_minutes"] = round(float(duration) / 60000, 1)
            elif started and ended > started:
                elapsed = datetime.datetime.fromisoformat(ended) - datetime.datetime.fromisoformat(started)
                facts["duration_minutes"] = round(elapsed.total_seconds() / 60, 1)
            event_id = "workout-" + hashlib.sha256(
                f"{started}:{ended}:{activity_type}:{distance}".encode()).hexdigest()[:20]
            summary = "最近完成了一次运动，可以像熟人一样顺口问一句或分享自己的感受，不要求主动提起。"
            events.append({
                "event_id": event_id,
                "kind": "workout_completed",
                "occurred_at": ended,
                "summary": summary,
                "facts": facts,
            })
        now = datetime.datetime.now(datetime.timezone.utc)
        trend = self._trend_event(resting_hr, hrv, now)
        if trend is not None:
            events.append(trend)
        weekly = self._weekly_event(events, now)
        if weekly is not None:
            events.append(weekly)
        return events

    def _effective_refresh_generation(
        self,
        start_generation: int,
        start_auth_generation: int,
        start_auto_seq: int,
    ) -> int | None:
        if self._auth_generation != start_auth_generation:
            return None
        current = self._cache_generation
        if current == start_generation:
            return current
        if (
            self._auto_renewal_seq > start_auto_seq
            and current == self._last_auto_renewal_generation
        ):
            return current
        return None

    def _write_latest_summary_sync(
        self,
        latest: dict,
        expected_generation: int,
        *,
        expected_auth_generation: int | None = None,
        flight_seq: int | None = None,
    ) -> bool:
        payload = json.dumps(latest, ensure_ascii=False, indent=2) + "\n"
        temporary = self.latest_path.with_name(
            f"{self.latest_path.stem}.{os.getpid()}.{uuid.uuid4().hex}.tmp"
        )
        try:
            self.latest_path.parent.mkdir(parents=True, exist_ok=True)
            temporary.write_text(payload, encoding="utf-8", newline="\n")
            with self._latest_io_lock:
                if (
                    self._closed
                    or expected_generation != self._cache_generation
                    or (
                        expected_auth_generation is not None
                        and expected_auth_generation != self._auth_generation
                    )
                ):
                    return False
                if flight_seq is not None and flight_seq < self._last_committed_flight_seq:
                    return True
                temporary.replace(self.latest_path)
                self._latest = latest
                if flight_seq is not None:
                    self._last_committed_flight_seq = flight_seq
                return True
        except OSError as error:
            self.logger.warning("[HuaweiHealth] 摘要写入失败 error_type=%s", type(error).__name__)
            with self._latest_io_lock:
                if (
                    self._closed
                    or expected_generation != self._cache_generation
                    or (
                        expected_auth_generation is not None
                        and expected_auth_generation != self._auth_generation
                    )
                ):
                    return False
                if flight_seq is not None and flight_seq < self._last_committed_flight_seq:
                    return True
                self._latest = latest
                if flight_seq is not None:
                    self._last_committed_flight_seq = flight_seq
                return True
        finally:
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                pass

    @staticmethod
    def _consume_task_exception(finished: asyncio.Task) -> None:
        if finished.cancelled():
            return
        try:
            finished.exception()
        except BaseException:
            pass

    async def fetch_today(self, *, force: bool = False) -> tuple[str, list[dict]]:
        parts = []
        failed = []
        start_generation = self._cache_generation
        start_auth_generation = self._auth_generation
        start_auto_seq = self._auto_renewal_seq
        generation: int | None = None

        async def read(key, label, producer, format_result):
            nonlocal generation
            try:
                if start_auth_generation != self._auth_generation:
                    raise HuaweiAuthError("健康账号已更新，请重新拉取。")
                if generation is not None and generation != self._cache_generation:
                    raise HuaweiAuthError("健康账号已更新，请重新拉取。")
                data = await self._cached(key, producer, force=force)
                # A password renewal can rotate the cache on the first request.
                # Never mix subsequent readings across two logins.
                if generation is None:
                    resolved = self._effective_refresh_generation(
                        start_generation, start_auth_generation, start_auto_seq
                    )
                    if resolved is None:
                        raise HuaweiAuthError("健康账号已更新，请重新拉取。")
                    generation = resolved
                elif (
                    generation != self._cache_generation
                    or start_auth_generation != self._auth_generation
                ):
                    raise HuaweiAuthError("健康账号已更新，请重新拉取。")
                text = format_result(data) if data else ""
            except (HuaweiAuthError, AuthExpired):
                raise
            except Exception as error:
                failed.append(label)
                self.logger.warning("[HuaweiHealth] 指标读取失败 metric=%s error_type=%s",
                                    label, type(error).__name__)
                return None
            if text:
                parts.append(f"【{label}】\n{text}")
                return data
            return None

        resting_hr = await read("hr:7", "静息心率", lambda c: c.resting_heart_rate(7),
                                lambda data: self._metric_text(data, "bpm"))
        sleep_records = await read("sleep:30", "睡眠", lambda c: c.sleep_records(30), self._sleep_text)
        activities = await read("act:30:5", "运动", lambda c: c.activities(30, 5), self._activities_text)
        hrv_stats = await read("hrv:7", "睡眠 HRV", lambda c: c.hrv_stats(7),
                               lambda data: self._metric_text(data, "ms"))
        await read("stress:7", "压力", lambda c: c.stress_stats(7), self._stress_text)
        await read("perf:latest", "运动能力", lambda c: c.athletic_performance(), self._performance_text)
        await read("pb:running", "个人纪录", lambda c: c.personal_bests("running"), self._personal_bests_text)
        if not parts:
            if failed:
                raise HuaweiHealthError("华为健康取数失败")
            raise HealthDataEmpty("华为运动健康暂无可用记录")
        return "\n\n".join(parts)[:5000], self._health_events(
            sleep_records, activities, resting_hr, hrv_stats)

    async def _execute_refresh_summary(
        self,
        *,
        force: bool,
        start_generation: int,
        start_auth_generation: int,
        start_auto_seq: int,
        flight_seq: int,
    ) -> dict:
        current_task = asyncio.current_task()
        retried_for_renewal = False
        try:
            while True:
                try:
                    text, events = await self.fetch_today(force=force)
                    break
                except HuaweiAuthError:
                    renewed_gen = self._effective_refresh_generation(
                        start_generation, start_auth_generation, start_auto_seq
                    )
                    if (
                        not retried_for_renewal
                        and renewed_gen is not None
                        and renewed_gen != start_generation
                    ):
                        retried_for_renewal = True
                        start_generation = renewed_gen
                        start_auto_seq = self._auto_renewal_seq
                        continue
                    if renewed_gen is not None:
                        # A failed background pull must not relaunch OAuth on every chat turn.
                        self._retry_after = time.monotonic() + _int_cfg(
                            self.config.get("data_ttl"), 600, 60, 3600
                        )
                    raise
                except Exception:
                    if self._effective_refresh_generation(
                        start_generation, start_auth_generation, start_auto_seq
                    ) is not None:
                        # A failed background pull must not relaunch OAuth on every chat turn.
                        self._retry_after = time.monotonic() + _int_cfg(
                            self.config.get("data_ttl"), 600, 60, 3600
                        )
                    raise
            effective_generation = self._effective_refresh_generation(
                start_generation, start_auth_generation, start_auto_seq
            )
            if self._closed or effective_generation is None:
                raise HuaweiAuthError("健康账号已更新，请重新拉取。")
            latest = {
                "basis": "huawei_health_cloud",
                "privacy": "private_only",
                "source": "huawei_health_web",
                "observed_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
                "summary": text,
                "events": events,
            }
            committed = await asyncio.to_thread(
                self._write_latest_summary_sync,
                latest,
                effective_generation,
                expected_auth_generation=start_auth_generation,
                flight_seq=flight_seq,
            )
            if not committed:
                raise HuaweiAuthError("健康账号已更新，请重新拉取。")
            with self._latest_io_lock:
                if (
                    self._closed
                    or effective_generation != self._cache_generation
                    or start_auth_generation != self._auth_generation
                ):
                    raise HuaweiAuthError("健康账号已更新，请重新拉取。")
                self._retry_after = 0.0
                self._cold_wait_after = 0.0
                return dict(self._latest or latest)
        finally:
            if current_task is not None:
                self._refresh_active.discard(current_task)
                if self._refresh_inflight is current_task:
                    self._refresh_inflight = None
                    self._refresh_inflight_meta = None

    @staticmethod
    def _current_task() -> asyncio.Task | None:
        return asyncio.current_task()

    async def refresh_summary(self, *, force: bool = True) -> dict:
        if self._closed:
            raise HuaweiAuthError("健康服务已关闭。")
        generation = self._cache_generation
        auth_generation = self._auth_generation
        auto_seq = self._auto_renewal_seq
        task = self._refresh_inflight
        meta = self._refresh_inflight_meta
        reusable = (
            task is not None
            and not task.done()
            and meta is not None
            and self._effective_refresh_generation(meta[0], meta[1], meta[2]) == generation
            and (meta[3] or not force)
        )
        if not reusable:
            self._refresh_flight_seq += 1
            flight_seq = self._refresh_flight_seq
            task = asyncio.create_task(
                self._execute_refresh_summary(
                    force=force,
                    start_generation=generation,
                    start_auth_generation=auth_generation,
                    start_auto_seq=auto_seq,
                    flight_seq=flight_seq,
                ),
                name="companion-v2:huawei-health-refresh-flight",
            )
            self._refresh_active.add(task)
            self._refresh_inflight = task
            self._refresh_inflight_meta = (generation, auth_generation, auto_seq, bool(force))
            task.add_done_callback(self._consume_task_exception)
        try:
            return dict(await asyncio.shield(task))
        except asyncio.CancelledError:
            current = self._current_task()
            cancelling = getattr(current, "cancelling", None)
            caller_cancelled = (
                (callable(cancelling) and cancelling() > 0)
                or (current is not None and current in self._cancelled_tasks)
            )
            if caller_cancelled or not task.cancelled():
                raise
            if self._closed or self._effective_refresh_generation(
                generation, auth_generation, auto_seq
            ) is None:
                raise HuaweiAuthError("健康账号已更新，请重新拉取。")
            raise

    def bind_scope(self, subject_id: str, role_id: str) -> None:
        self.config["bound_subject_id"] = str(subject_id or "")
        self.config["bound_role_id"] = str(role_id or "")
        self.config.save_config()

    def allowed_for(self, subject_id: str, role_id: str) -> bool:
        """Installation-wide accounts stay usable; optional legacy scope still binds.

        The Huawei account belongs to the AstrBot installation's owner, not to a
        particular private chat.  Per-window exposure is controlled separately by
        ``health_enabled``.  If an older build stored an explicit bound scope, keep
        honouring it until the account is rebound.
        """
        bound_subject = self.config.get("bound_subject_id") or ""
        bound_role = self.config.get("bound_role_id") or ""
        if not bound_subject and not bound_role:
            return True
        return bool(subject_id and role_id and bound_subject == subject_id and bound_role == role_id)

    def is_bound(self) -> bool:
        if os.path.exists(self.cookie_file):
            return True
        try:
            token = self.store.get("token") or {}
            return bool(token.get("token") and token.get("expire_at", 0) > time.time()
                        or self.credentials.status().get("state") == "ok")
        except Exception:
            return False

    async def reply_context(self) -> dict | None:
        """Return cached health context and warm cold/stale caches without repeated turn stalls."""
        cached = self.cached_context()
        if cached is not None:
            if cached["age_seconds"] >= _int_cfg(self.config.get("data_ttl"), 600, 60, SUMMARY_MAX_AGE):
                self.schedule_refresh()
            return cached
        task, created = self._schedule_refresh()
        if task is not None and created and time.monotonic() >= self._cold_wait_after:
            await asyncio.wait({task}, timeout=COLD_REPLY_WAIT_SECONDS)
            if not task.done():
                self._cold_wait_after = time.monotonic() + min(
                    60, _int_cfg(self.config.get("data_ttl"), 600, 60, 3600)
                )
        return self.cached_context()

    def _schedule_refresh(self) -> tuple[asyncio.Task | None, bool]:
        if self._closed or time.monotonic() < self._retry_after or self.login_manager.is_busy():
            return None, False
        if self._refresh_task is not None and not self._refresh_task.done():
            return self._refresh_task, False
        if self._refresh_inflight is not None and not self._refresh_inflight.done():
            return self._refresh_inflight, False
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return None, False
        task = loop.create_task(self.refresh_summary(force=True), name="companion-v2:huawei-health-refresh")
        self._refresh_task = task

        def _done(finished: asyncio.Task) -> None:
            if self._refresh_task is finished:
                self._refresh_task = None
            if finished.cancelled():
                return
            try:
                exc = finished.exception()
            except BaseException:
                return
            if exc is not None:
                try:
                    self.logger.warning("[HuaweiHealth] 后台刷新失败 error_type=%s", type(exc).__name__)
                except Exception:
                    pass

        task.add_done_callback(_done)
        return task, True

    def schedule_refresh(self) -> asyncio.Task | None:
        task, _ = self._schedule_refresh()
        return task

    def _stop_login_sync(self) -> None:
        manager = getattr(self, "login_manager", None)
        if manager is None:
            return
        session = None
        try:
            session = manager.current_session()
        except Exception:
            session = None
        try:
            stop = getattr(manager, "stop", None)
            if callable(stop):
                stop()
            else:
                cancel = getattr(manager, "cancel", None)
                if callable(cancel):
                    cancel()
        except Exception as error:
            try:
                self.logger.warning("[HuaweiHealth] 停机关闭登录会话失败 error_type=%s", type(error).__name__)
            except Exception:
                pass
        if session is not None:
            close_browser = getattr(session, "_close_browser", None)
            if callable(close_browser) and (
                getattr(session, "_proc", None) is not None
                or getattr(session, "_ws", None) is not None
            ):
                try:
                    close_browser(sweep_profile=True)
                except Exception:
                    pass

    async def aclose(self) -> None:
        """Cancel background refresh/cache/harden tasks and shut down any login browser."""
        with self._latest_io_lock:
            self._closed = True
        refresh_task = self._refresh_task
        self._refresh_task = None
        active_refreshes = list(self._refresh_active)
        self._refresh_active.clear()
        self._refresh_inflight = None
        self._refresh_inflight_meta = None
        harden_task = self._harden_task
        self._harden_task = None
        inflight = self._collect_and_clear_cache_tasks()
        tasks = [
            task for task in dict.fromkeys((refresh_task, *active_refreshes, harden_task, *inflight))
            if task is not None and not task.done()
        ]
        for task in tasks:
            self._cancelled_tasks.add(task)
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        try:
            await asyncio.to_thread(self._stop_login_sync)
        except Exception as error:
            try:
                self.logger.warning("[HuaweiHealth] 登录线程关闭失败 error_type=%s", type(error).__name__)
            except Exception:
                pass
        if _SERVICES.get(self.data_dir) is self:
            _SERVICES.pop(self.data_dir, None)

    def cached_context(self, *, max_age_seconds: int = SUMMARY_MAX_AGE) -> dict | None:
        latest = self._latest
        if not latest or not isinstance(latest.get("summary"), str) or not latest["summary"].strip():
            return None
        try:
            observed = datetime.datetime.fromisoformat(latest["observed_at"])
            age = (datetime.datetime.now(datetime.timezone.utc) - observed).total_seconds()
        except (KeyError, TypeError, ValueError):
            return None
        if age < -600 or age > max(60, min(86400, max_age_seconds)):
            return None
        return {**{key: value for key, value in latest.items() if key != "events"},
                "age_seconds": round(max(0, age))}

    def cached_events(self, *, max_age_seconds: int = 129600) -> list[dict]:
        """Return recent completed health events without rotating the summary.

        The event producer owns windows and deduplication.  This method only
        filters by freshness so a stale cloud record never becomes "now".
        """
        latest = self._latest
        if not isinstance(latest, dict) or not isinstance(latest.get("events"), list):
            return []
        now = datetime.datetime.now(datetime.timezone.utc)
        result = []
        for event in latest["events"][:16]:
            if not isinstance(event, dict):
                continue
            try:
                occurred = datetime.datetime.fromisoformat(event["occurred_at"])
                age = (now - occurred).total_seconds()
            except (KeyError, TypeError, ValueError):
                continue
            if 0 <= age <= max(300, min(7 * 86400, max_age_seconds)):
                result.append({**event, "age_seconds": round(age)})
        return result

    async def status(self) -> dict:
        """Return a partial status even when one optional provider is unavailable.

        The dashboard binds each sub-status independently.  A broken token store or
        login-state reader must not turn the whole account card into "unreadable".
        """
        cookie = {"exists": os.path.exists(self.cookie_file), "count": 0, "mtime": ""}
        if cookie["exists"]:
            try:
                cookies = await asyncio.to_thread(self.auth.load_cookies)
                cookie["count"] = len(cookies)
                cookie["mtime"] = time.strftime("%Y-%m-%d %H:%M",
                    time.localtime(os.path.getmtime(self.cookie_file)))
            except Exception:
                pass
        try:
            token = self.store.get("token") or {}
        except Exception:
            token = {}
        try:
            left = int(token.get("expire_at", 0) - time.time()) if token.get("expire_at") else 0
        except (TypeError, ValueError, OverflowError):
            left = 0
        try:
            credentials = self.credentials.status()
        except Exception:
            credentials = {"state": "unavailable"}
        try:
            login = self.login_manager.status()
        except Exception as error:
            login = {"state": "ERROR", "mode": "manual", "auto_trust": True,
                     "message": f"登录状态暂不可读（{type(error).__name__}）",
                     "deadline_left": 0, "need": {"account": False, "sms": False, "trust": False},
                     "updated_at": "-", "prefer_auto": True, "daily_used": 0,
                     "daily_limit": 3, "cooldown_left": 0, "login_mode": "cookie"}
        try:
            browser = self._browser()
        except Exception as error:
            browser = {"path": "", "found": False, "error": type(error).__name__}
        valid = bool(token.get("token") and left > 0)
        bound = bool(cookie["count"] or valid or credentials.get("state") == "ok")
        return {
            "bound": bound,
            "cookie": cookie,
            "token": {"cached": bool(token.get("token")), "valid": valid, "left": max(0, left),
                      "obtained_at": token.get("obtained_at") or ""},
            "credentials": credentials,
            "login": login,
            "browser": browser,
            "latest": self._latest if bound else None,
            "summary_available": bound and self.cached_context() is not None,
            "data_dir": self.data_dir,
        }

    @staticmethod
    def _browser() -> dict:
        try:
            from .vendor.hw_auth import find_browser
            path = find_browser("")
        except Exception:
            path = ""
        return {"path": path, "found": bool(path)}


_SERVICES: dict[str, HuaweiHealthService] = {}


def get_huawei_health_service_for_root(root, *, logger) -> HuaweiHealthService:
    if root is None:
        raise RuntimeError("Huawei Health requires a V2 data root")
    path = str(Path(root) / "huawei_health")
    service = _SERVICES.get(path)
    if service is None:
        service = HuaweiHealthService(path, logger=logger)
        _SERVICES[path] = service
    return service


def get_huawei_health_service(controller, *, logger) -> HuaweiHealthService:
    runtime = getattr(controller, "runtime", None)
    root = getattr(runtime, "data_root", None) or getattr(controller, "data_root", None)
    return get_huawei_health_service_for_root(root, logger=logger)


async def ensure_huawei_health_service(controller, *, logger) -> HuaweiHealthService:
    service = get_huawei_health_service(controller, logger=logger)
    await service.initialize()
    return service


async def close_all_huawei_health_services() -> None:
    """Shut down all cached Huawei Health services and clear the process registry."""
    services = list(_SERVICES.values())
    _SERVICES.clear()
    for service in services:
        try:
            await service.aclose()
        except Exception as error:
            try:
                service.logger.warning("[HuaweiHealth] 服务停机清理失败 error_type=%s", type(error).__name__)
            except Exception:
                pass


__all__ = ["DEFAULT_CONFIG", "HuaweiHealthService", "close_all_huawei_health_services",
           "ensure_huawei_health_service", "get_huawei_health_service",
           "get_huawei_health_service_for_root"]
