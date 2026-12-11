"""QQ Zone HTTP transport and credential acquisition on the host side.

This module owns exactly two host concerns: turning the operator's manual cookie
or the connected OneBot session into one ``QzoneCredential``, and performing one
bounded HTTP call with that credential. It decides nothing about business
meaning -- whether an answer counts as a delivered like, a rejected publish or an
expired login stays with the Zone core, which also owns retries, backoff and
cooldowns. Nothing here retries, and no failure is ever reported as a partial
success.

Two properties are load-bearing and easy to break by accident:

* **One call, one session.** ``send`` reads the credential once and builds the
  cookie header plus the ``Referer`` from that same immutable snapshot, so a
  refresh happening in between cannot mix two sessions inside one request. The
  ``g_tk`` already sits in the request the core prepared, from that same snapshot.
* **A failed effectful request is unknown, not failed.** A timed-out POST may
  already have reached QQ: it is reported as ``delivery_unknown`` and must never
  be replayed, while a failed GET is simply retryable.

Logs carry an action name, a status and boolean flags only: no cookie value, no
request body, no feed text and no tid ever reaches them, and the page-facing
state masks the account id.
"""

import asyncio
from collections.abc import Mapping
import inspect
import logging
import re
import time
import weakref

import aiohttp

from companion_v2.execution.models import TaskError
from companion_v2.qzone.protocol import (COOKIE_ACTIONS, COOKIE_DOMAINS, REFERER_ROOT, SECRET_KEYS,
                                         USER_AGENT, QzoneCredential, QzoneRequest, cookie_uin,
                                         credential_from_cookies, h5_index_request,
                                         has_identity_and_secret, parse_cookie_text,
                                         qzonetoken_from_index, redact_secret_text)
from companion_v2.qzone.transport import TransportOutcome


COOKIE_ACTION_TIMEOUT_SECONDS = 8.0
LOGIN_INFO_TIMEOUT_SECONDS = 5.0
MAX_QZONE_RESPONSE_BYTES = 4 * 1024 * 1024
_RESPONSE_CHUNK_BYTES = 65536
# 页面拉状态是 15 秒超时（product-page.js 的 bridge_timeout）。探测按「2 个 action ×
# (8 个 domain + 1 次无参)」逐个试，每次最多 8 秒——客户端一旦在 get_cookies 上挂住，
# 整轮仍可能超出页面等待上限。这里给手动探测保留 10 秒总预算，后台看守则可传入更宽裕的
# 25 秒总预算（单次动作 10 秒），避免重连或短暂 IPC 抖动时误判掉线。
COOKIE_PROBE_BUDGET_SECONDS = 10.0
BACKGROUND_ACTION_TIMEOUT_SECONDS = 10.0
BACKGROUND_PROBE_BUDGET_SECONDS = 25.0
QZONETOKEN_TIMEOUT_SECONDS = 12.0
QZONETOKEN_TTL_SECONDS = 1800.0
MAX_TOKEN_ENTRIES = 8

SOURCE_NONE = "none"
SOURCE_MANUAL = "manual"
SOURCE_RUNTIME = "runtime"
STATE_UNKNOWN = "unknown"
STATE_READY = "ready"
STATE_FAILED = "failed"
STATE_MANUAL_FAILED = "manual_failed"

_MANUAL_INVALID = "手动 QZONE_COOKIE 不可用：需包含 uin/p_uin 与 p_skey 或 skey"
_NO_CONNECTION = "没有可用的 OneBot 连接，且未配置手动 Cookie"
_NO_WS_CONNECTION = "OneBot 反向 WebSocket 尚未连接"
_RUNTIME_MISSING = "OneBot 未能提供可用的 QQ 空间凭据：uin={uin}，skey={skey}，p_skey={p_skey}"
_RUNTIME_TIMEOUT = "协议端响应超时，稍后重试"
_RUNTIME_WRONG_ACCOUNT = "协议端返回的 QQ 空间凭据与所选登录账号不一致"
_TIMEOUT_MARKERS = ("timeout", "timed out", "time out", "超时", "deadline", "etimedout")

_LOGIN_KEYS = ("user_id", "uin", "qq", "self_id")
_RESULT_WRAPPERS = ("data", "result", "retdata", "payload", "response")

# Request headers the caller may not override: the session snapshot decides the
# cookie, and the extension always presents the one browser identity it was
# verified against.
_SESSION_HEADERS = ("cookie", "user-agent")
_FIXED_HEADERS = ("referer", "origin")

_ACTION_LABEL = re.compile(r"[^A-Za-z0-9_.:-]")


def _accepts_kwarg(func, name: str) -> bool:
    try:
        params = inspect.signature(func).parameters
    except (TypeError, ValueError):
        return False
    if name in params:
        return True
    return any(param.kind is inspect.Parameter.VAR_KEYWORD for param in params.values())


def _seconds(value, fallback):
    """A positive duration, or the caller's default -- never an unlimited one."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return fallback
    return number if number > 0 else fallback


def _short(text, limit=160):
    """One bounded line with any cookie/key/g_tk pair redacted."""
    return redact_secret_text(text, limit=limit)


def _presence(value):
    return "有" if value else "无"


def _mask_uin(uin):
    text = str(int(uin or 0))
    if not text.strip("0"):
        return ""
    if len(text) <= 4:
        return "*" * len(text)
    return f"{text[:1]}{'*' * (len(text) - 3)}{text[-2:]}"


def _digits(value):
    """A positive account id from a reply field; anything else counts as absent."""
    text = str(value if value is not None else "").strip().lstrip("oO")
    return int(text) if text.isdigit() and int(text) > 0 else 0


def _login_uin(payload, depth=0):
    """Find the account id in a login-info reply without trusting its wrapper."""
    if depth > 4:
        return 0
    if isinstance(payload, dict):
        for key in _LOGIN_KEYS:
            found = _digits(payload.get(key))
            if found:
                return found
        for key in _RESULT_WRAPPERS:
            found = _login_uin(payload.get(key), depth + 1)
            if found:
                return found
        return 0
    if isinstance(payload, (list, tuple)):
        for item in payload[:8]:
            found = _login_uin(item, depth + 1)
            if found:
                return found
    return 0


def _cookie_candidates(result, depth=0):
    """Every place a OneBot reply may keep its cookie text, outermost first.

    ``get_cookies`` and ``get_credentials`` answer with the OneBot shape
    ``{"cookies": "<header text>", "csrf_token": "..."}``, and some builds wrap
    that again in ``data``. The protocol parser reads flat name/value replies, so
    the enclosing strings are offered to it as well; anything it does not
    recognize as cookie text parses to nothing and changes no field.
    """
    yield result
    if depth > 3:
        return
    if isinstance(result, dict):
        values = result.values()
    elif isinstance(result, (list, tuple)):
        values = result[:16]
    else:
        return
    for value in values:
        if type(value) is str:
            yield value
        elif isinstance(value, (dict, list, tuple)):
            yield from _cookie_candidates(value, depth + 1)


def _is_timeout_error(error) -> bool:
    if isinstance(error, (asyncio.TimeoutError, TimeoutError)):
        return True
    name = type(error).__name__.lower()
    if "timeout" in name or "timing" in name:
        return True
    text = str(error or "").lower()
    if any(marker in text for marker in _TIMEOUT_MARKERS):
        return True
    result = getattr(error, "result", None)
    if isinstance(result, Mapping):
        joined = " ".join(
            str(result.get(key) or "") for key in ("message", "wording", "msg", "error", "status")
        ).lower()
        if any(marker in joined for marker in _TIMEOUT_MARKERS):
            return True
    return False


def _ws_api_clients(bot):
    clients = getattr(bot, "_wsr_api_clients", None)
    if clients is not None:
        return clients
    wsr_api = getattr(getattr(bot, "_api", None), "_wsr_api", None)
    return getattr(wsr_api, "_api_clients", None) if wsr_api is not None else None


def _normalize_self_id(value) -> str:
    """Keep explicit numeric QQ uin values; ignore non-numeric route aliases like ``login-a``."""
    cleaned = str(value or "").strip()
    return cleaned if cleaned.isdecimal() else ""


def bot_ws_ready(bot, *, self_id=None) -> bool:
    """Check whether OneBot can use its HTTP API or an active reverse-WS client."""
    if bot is None:
        return False
    http_api = getattr(getattr(bot, "_api", None), "_http_api", None)
    if getattr(http_api, "_api_root", None):
        return True
    clients = _ws_api_clients(bot)
    if clients is None:
        return True
    if not isinstance(clients, Mapping):
        return bool(clients)
    target = str(self_id or "").strip()
    if target:
        if target in clients:
            return bool(clients.get(target))
        if target.isdecimal():
            return False
    return any(bool(ws) for ws in clients.values())


def _resolve_self_id(bot, *, explicit_self_id=None) -> str:
    explicit = _normalize_self_id(explicit_self_id)
    if explicit:
        return explicit
    if bot is None:
        return ""
    clients = _ws_api_clients(bot)
    if isinstance(clients, Mapping):
        connected_ids = [str(key) for key, ws in clients.items() if key and ws]
        if len(connected_ids) == 1:
            return connected_ids[0]
    for attr in ("self_id", "bot_self_id"):
        raw = getattr(bot, attr, None)
        if not callable(raw):
            candidate = str(raw or "").strip()
            if candidate:
                return candidate
    return ""


def _bot_invokers(bot, action, params):
    """The documented calling shapes of one OneBot action, in priority order.

    Each shape is bound through a default argument: several host generations
    expose the same concept under a different attribute, and a later lookup must
    not silently rewrite an earlier closure.
    """
    method = getattr(bot, action, None)
    if callable(method):
        yield lambda call=method: call(**params)
    api_call = getattr(getattr(bot, "api", None), "call_action", None)
    if callable(api_call):
        yield lambda call=api_call: call(action, **params)
    bot_call = getattr(bot, "call_action", None)
    if callable(bot_call):
        yield lambda call=bot_call: call(action, **params)


class QzoneHttpClient:
    """The host implementation of ``companion_v2.qzone.transport.QzoneTransport``."""

    def __init__(self, *, bot_provider=None, manual_cookie=None, logger=None,
                 credential_ttl_seconds=300, request_timeout_seconds=20.0,
                 self_id=None, clock=None):
        self._bot_provider = bot_provider
        self._bot_provider_accepts_self_id = (
            callable(bot_provider) and _accepts_kwarg(bot_provider, "self_id")
        )
        self._manual_cookie = manual_cookie
        self._logger = logging.getLogger(__name__) if logger is None else logger
        self._credential_ttl = _seconds(credential_ttl_seconds, 300.0)
        self._request_timeout = _seconds(request_timeout_seconds, 20.0)
        self._self_id = self_id
        self._clock = clock
        self._credential = None
        self._credential_at = 0.0
        self._credentials: dict[str, tuple[QzoneCredential, float]] = {}
        self._slot_locks: dict[str, asyncio.Lock] = {}
        self._sessions: weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, aiohttp.ClientSession] = (
            weakref.WeakKeyDictionary()
        )
        self._last_success_monotonic = 0.0
        self._tokens = {}
        self._lock = asyncio.Lock()
        self._state = {"source": SOURCE_NONE, "state": STATE_UNKNOWN, "uin_masked": "", "reason": ""}

    def _slot_key(self, self_id: str) -> str:
        cleaned = str(self_id or "").strip()
        return cleaned if cleaned else "__default__"

    def _lock_for_slot(self, slot_key: str) -> asyncio.Lock:
        lock = self._slot_locks.get(slot_key)
        if lock is None:
            lock = asyncio.Lock()
            self._slot_locks[slot_key] = lock
        return lock

    def _now(self) -> float:
        return float(self._clock()) if callable(self._clock) else time.monotonic()

    @property
    def last_success_monotonic(self) -> float:
        return self._last_success_monotonic

    def _configured_self_id(self) -> str:
        raw = self._self_id
        if callable(raw):
            try:
                raw = raw()
            except Exception:
                return ""
        return str(raw or "").strip()

    def _cached_slot(self, *, self_id: str) -> tuple[QzoneCredential | None, float]:
        slot = self._slot_key(self_id)
        entry = self._credentials.get(slot)
        if entry is not None:
            return entry
        if not self_id and self._credential is not None:
            return self._credential, self._credential_at
        return None, 0.0

    def _has_valid_cache(self, *, self_id: str) -> bool:
        credential, cached_at = self._cached_slot(self_id=self_id)
        return (
            credential is not None
            and cached_at + self._credential_ttl > self._now()
            and (credential.source == SOURCE_MANUAL or not self_id.isdecimal() or credential.uin == int(self_id))
        )

    def _clear_slot(self, *, self_id: str) -> None:
        slot = self._slot_key(self_id)
        self._credentials.pop(slot, None)
        if not self_id or (self._credential is not None and self_id.isdecimal() and self._credential.uin == int(self_id)):
            self._credential = None
            self._credential_at = 0.0

    def is_transport_ready(self, *, self_id=None) -> bool:
        """Whether a manual cookie or configured OneBot transport is available."""
        if self._manual_text():
            return True
        target = _normalize_self_id(self_id) or _normalize_self_id(self._configured_self_id())
        bot = self._connection(self_id=target)
        return bot_ws_ready(bot, self_id=target)

    def invalidate_credential(self, *, self_id="") -> None:
        """Drop cached session snapshot(s) so the next request acquires fresh cookies."""
        target = _normalize_self_id(self_id) or _normalize_self_id(self._configured_self_id())
        if target:
            self._clear_slot(self_id=target)
        else:
            self._credentials.clear()
            self._credential = None
            self._credential_at = 0.0

    def diagnostic_snapshot(self, *, self_id="") -> dict:
        """Pure local, redacted channel snapshot (zero network calls, zero secrets)."""
        target = _normalize_self_id(self_id) or _normalize_self_id(self._configured_self_id())
        manual_present = bool(self._manual_text())
        bot = self._connection(self_id=target)
        onebot_ready = bool(bot is not None and bot_ws_ready(bot, self_id=target))
        state = dict(self._state)
        return {
            "source": str(state.get("source") or SOURCE_NONE),
            "state": str(state.get("state") or STATE_UNKNOWN),
            "uin_masked": str(state.get("uin_masked") or ""),
            "reason": _short(state.get("reason") or ""),
            "transport_ready": bool(manual_present or onebot_ready),
            "manual_cookie_present": manual_present,
            "onebot_present": bot is not None,
            "onebot_connected": onebot_ready,
            "has_cached_credential": self._has_valid_cache(self_id=target),
        }

    # -- credential ------------------------------------------------------------------

    async def credential(self, *, refresh=False, budget_seconds=None,
                         action_timeout_seconds=None, self_id=None) -> QzoneCredential:
        """The current session for ``self_id``: cached per-bot slot while fresh, re-acquired otherwise.

        Each ``self_id`` owns an independent cache slot and lock so multi-bot hosts
        never cross-contaminate credentials across accounts. A non-timeout failure
        drops only that slot's snapshot, while a transient timeout preserves any
        still-valid cached credential.
        """
        preferred_self_id = _normalize_self_id(self_id) or _normalize_self_id(self._configured_self_id())
        slot_lock = self._lock_for_slot(self._slot_key(preferred_self_id))
        async with slot_lock:
            if not refresh and self._has_valid_cache(self_id=preferred_self_id):
                cached, _ = self._cached_slot(self_id=preferred_self_id)
                return cached
            try:
                return await self._acquire(
                    budget_seconds=budget_seconds,
                    action_timeout_seconds=action_timeout_seconds,
                    self_id=preferred_self_id,
                )
            except TaskError as error:
                if error.code != "qzone_credential_timeout":
                    self._clear_slot(self_id=preferred_self_id)
                raise
            except BaseException:
                self._clear_slot(self_id=preferred_self_id)
                raise

    async def _acquire(self, *, budget_seconds=None, action_timeout_seconds=None,
                       self_id="") -> QzoneCredential:
        manual = self._manual_text()
        if manual:
            fields = parse_cookie_text(manual)
            if has_identity_and_secret(fields):
                return self._remember(fields, SOURCE_MANUAL, self_id=self_id)
            self._record(SOURCE_MANUAL, STATE_MANUAL_FAILED, fields, "手动 Cookie 缺少身份或会话密钥")
            self._note("credential.acquire", "invalid", manual=True)
            raise TaskError("qzone_credential_invalid", _MANUAL_INVALID)

        bot = self._connection(self_id=self_id)
        if bot is None:
            self._record(SOURCE_NONE, STATE_FAILED, {}, _NO_CONNECTION)
            self._note("credential.acquire", "missing", manual=False)
            raise TaskError("qzone_credential_missing", _NO_CONNECTION)

        if not bot_ws_ready(bot, self_id=self_id):
            self._record(SOURCE_NONE, STATE_FAILED, {}, _NO_WS_CONNECTION)
            self._note("credential.acquire", "ws_not_ready", manual=False)
            raise TaskError("qzone_credential_missing", _NO_WS_CONNECTION)

        resolved_self_id = _resolve_self_id(bot, explicit_self_id=self_id)
        budget = (
            COOKIE_PROBE_BUDGET_SECONDS
            if budget_seconds is None
            else _seconds(budget_seconds, COOKIE_PROBE_BUDGET_SECONDS)
        )
        per_action = (
            COOKIE_ACTION_TIMEOUT_SECONDS
            if action_timeout_seconds is None
            else _seconds(action_timeout_seconds, COOKIE_ACTION_TIMEOUT_SECONDS)
        )
        fields, timed_out = await self._runtime_cookies(
            bot,
            budget_seconds=budget,
            action_timeout_seconds=per_action,
            self_id=resolved_self_id,
        )
        if not has_identity_and_secret(fields):
            if timed_out:
                has_valid_cache = self._has_valid_cache(self_id=resolved_self_id)
                if not has_valid_cache:
                    self._record(SOURCE_RUNTIME, STATE_FAILED, fields, _RUNTIME_TIMEOUT)
                self._note("credential.acquire", "timeout", manual=False, cached=has_valid_cache)
                raise TaskError("qzone_credential_timeout", _RUNTIME_TIMEOUT)
            uin, skey = bool(cookie_uin(fields)), bool(fields.get("skey") or fields.get("skey2"))
            p_skey = bool(fields.get("p_skey") or fields.get("pskey"))
            self._record(SOURCE_RUNTIME, STATE_FAILED, fields, "OneBot 未返回可用的身份或会话密钥")
            self._note("credential.acquire", "missing", manual=False, uin=uin, skey=skey, p_skey=p_skey)
            raise TaskError("qzone_credential_missing", _RUNTIME_MISSING.format(
                uin=_presence(uin), skey=_presence(skey), p_skey=_presence(p_skey)))
        if resolved_self_id.isdecimal() and cookie_uin(fields) != int(resolved_self_id):
            self._record(SOURCE_RUNTIME, STATE_FAILED, {}, _RUNTIME_WRONG_ACCOUNT)
            self._note("credential.acquire", "account_mismatch", manual=False)
            raise TaskError("qzone_credential_invalid", _RUNTIME_WRONG_ACCOUNT)
        return self._remember(fields, SOURCE_RUNTIME, self_id=self_id or resolved_self_id)

    def _manual_text(self):
        """The configured cookie, or an empty string when there is nothing to use."""
        manual = self._manual_cookie
        if callable(manual):
            try:
                manual = manual()
            except Exception:
                return ""
        return manual.strip() if type(manual) is str else ""

    def _connection(self, *, self_id: str = ""):
        """The OneBot connection to ask, if the host still has one to offer."""
        provider = self._bot_provider
        if not callable(provider):
            return None
        try:
            if self_id and self._bot_provider_accepts_self_id:
                return provider(self_id=self_id)
            return provider()
        except Exception:
            return None

    async def _runtime_cookies(self, bot, *, budget_seconds=None,
                               action_timeout_seconds=None, self_id=""):
        """Merge whatever the connected OneBot is willing to reveal about its session.

        For each action, tries ``{"domain": domain}`` across ``COOKIE_DOMAINS``
        and then the parameter-less ``{}`` fallback ONCE per action (avoiding
        redundant empty probes). Stops the moment both identity and secret are
        present, and distinguishes timeout/budget exhaustion from an empty reply.
        """
        budget = (
            COOKIE_PROBE_BUDGET_SECONDS
            if budget_seconds is None
            else _seconds(budget_seconds, COOKIE_PROBE_BUDGET_SECONDS)
        )
        per_action = (
            COOKIE_ACTION_TIMEOUT_SECONDS
            if action_timeout_seconds is None
            else _seconds(action_timeout_seconds, COOKIE_ACTION_TIMEOUT_SECONDS)
        )
        fields = {}
        saw_timeout = False
        budget_exhausted = False
        login_info_tried = False
        deadline = self._now() + budget

        async def _try_fill_uin_from_login():
            nonlocal saw_timeout, login_info_tried
            if cookie_uin(fields) or login_info_tried:
                return
            login_info_tried = True
            remaining = deadline - self._now()
            if remaining > 0.05:
                result, timed_out = await self._call_bot_action(
                    bot,
                    "get_login_info",
                    {},
                    timeout=min(LOGIN_INFO_TIMEOUT_SECONDS, remaining),
                    self_id=self_id,
                )
                if timed_out:
                    saw_timeout = True
                uin = _login_uin(result)
                if uin:
                    fields["uin"] = fields["p_uin"] = f"o{uin}"
            if not cookie_uin(fields) and str(self_id or "").isdecimal():
                fields["uin"] = fields["p_uin"] = f"o{self_id}"

        for action in COOKIE_ACTIONS:
            param_variants = [*({"domain": domain} for domain in COOKIE_DOMAINS), {}]
            for base_params in param_variants:
                remaining = deadline - self._now()
                if remaining <= 0.05:
                    budget_exhausted = True
                    self._note("credential.acquire", "budget", manual=False)
                    break
                result, timed_out = await self._call_bot_action(
                    bot,
                    action,
                    base_params,
                    timeout=min(per_action, remaining),
                    self_id=self_id,
                )
                if timed_out:
                    saw_timeout = True
                if result is not None:
                    for candidate in _cookie_candidates(result):
                        fields.update(parse_cookie_text(candidate))
                if not cookie_uin(fields) and any(fields.get(key) for key in SECRET_KEYS):
                    await _try_fill_uin_from_login()
                if has_identity_and_secret(fields):
                    return fields, False
            if budget_exhausted:
                break
        if not cookie_uin(fields) and not budget_exhausted:
            await _try_fill_uin_from_login()
        if has_identity_and_secret(fields):
            return fields, False
        return fields, (saw_timeout or budget_exhausted)

    @staticmethod
    async def _call_bot_action(bot, action, params, *, timeout, self_id=""):
        """Call one OneBot action and return ``(result, timed_out)``."""
        attempts = [{**params, "self_id": self_id}, dict(params)] if self_id else [dict(params)]
        for attempt_params in attempts:
            invoked = False
            for invoke in _bot_invokers(bot, action, attempt_params):
                invoked = True
                try:
                    result = invoke()
                    if not inspect.isawaitable(result):
                        return result, False
                    return await asyncio.wait_for(result, timeout=timeout), False
                except TypeError:
                    continue
                except Exception as error:
                    # A timeout or a refusal from OneBot itself: record whether it
                    # timed out so the caller can distinguish IPC stalls from empty replies.
                    return None, _is_timeout_error(error)
            if not invoked:
                return None, False
        return None, False

    @classmethod
    async def _bot_action(cls, bot, action, params, *, timeout):
        """Backward-compatible wrapper returning only the action payload."""
        result, _timed_out = await cls._call_bot_action(bot, action, params, timeout=timeout)
        return result

    def _remember(self, fields, source, *, self_id: str = ""):
        credential = credential_from_cookies(fields, source=source)
        now = self._now()
        self._credential = credential
        self._credential_at = now
        slot_id = str(self_id or "").strip()
        self._credentials[self._slot_key(slot_id)] = (credential, now)
        if credential.uin:
            self._credentials[str(credential.uin)] = (credential, now)
        self._last_success_monotonic = now
        self._state = {"source": source, "state": STATE_READY,
                       "uin_masked": _mask_uin(credential.uin), "reason": ""}
        self._note("credential.acquire", "ok", manual=(source == SOURCE_MANUAL))
        return credential

    def _record(self, source, state, fields, reason):
        uin = cookie_uin(fields)
        self._state = {"source": source, "state": state,
                       "uin_masked": _mask_uin(uin) if uin else "", "reason": _short(reason)}

    # -- requests --------------------------------------------------------------------

    async def _http_session(self) -> aiohttp.ClientSession:
        loop = asyncio.get_running_loop()
        session = self._sessions.get(loop)
        if session is not None and not getattr(session, "closed", False):
            return session
        session = aiohttp.ClientSession(trust_env=False)
        self._sessions[loop] = session
        return session

    async def close(self) -> None:
        """Close all pooled long-lived aiohttp sessions cleanly."""
        sessions = list(self._sessions.values())
        self._sessions.clear()
        for session in sessions:
            if session is not None and not getattr(session, "closed", False):
                try:
                    await session.close()
                except Exception:
                    pass

    aclose = close

    async def _read_bounded_text(self, response) -> str:
        headers = getattr(response, "headers", None)
        if headers is not None:
            raw_len = headers.get("Content-Length")
            if raw_len is not None:
                try:
                    if int(raw_len) > MAX_QZONE_RESPONSE_BYTES:
                        raise TaskError("qzone_response_too_large", "QQ 空间响应体超过 4 MiB 上限")
                except ValueError:
                    pass
        content = getattr(response, "content", None)
        iter_chunked = getattr(content, "iter_chunked", None)
        if callable(iter_chunked):
            buf = bytearray()
            async for chunk in iter_chunked(_RESPONSE_CHUNK_BYTES):
                if not chunk:
                    continue
                buf.extend(chunk)
                if len(buf) > MAX_QZONE_RESPONSE_BYTES:
                    raise TaskError("qzone_response_too_large", "QQ 空间响应体超过 4 MiB 上限")
            encoding = "utf-8"
            get_enc = getattr(response, "get_encoding", None)
            if callable(get_enc):
                try:
                    encoding = get_enc() or "utf-8"
                except Exception:
                    encoding = "utf-8"
            return buf.decode(encoding, errors="replace")
        text = await response.text()
        if len(str(text).encode("utf-8")) > MAX_QZONE_RESPONSE_BYTES:
            raise TaskError("qzone_response_too_large", "QQ 空间响应体超过 4 MiB 上限")
        return text

    async def send(self, request: QzoneRequest, *, timeout: float) -> TransportOutcome:
        """Perform exactly one request with one credential snapshot.

        A credential that cannot be acquired raises before anything is sent; a
        transport failure comes back as an outcome whose ``delivery_unknown``
        flag tells the caller whether replaying it is allowed.
        """
        credential = request.credential or await self.credential(
            self_id=getattr(request, "self_id", None),
        )
        outcome = await self._exchange(request, credential,
                                       timeout=_seconds(timeout, self._request_timeout))
        self._note(request.description, outcome.status, effectful=request.effectful,
                   retryable=outcome.retryable, delivery_unknown=outcome.delivery_unknown)
        return outcome

    async def _exchange(self, request, credential, timeout):
        """One bounded HTTP exchange on a pooled session with a 4 MiB streaming body cap."""
        headers = self._headers(request, credential)
        params = request.params or None
        req_timeout = aiohttp.ClientTimeout(total=timeout)
        try:
            session = await self._http_session()
            if str(request.method).upper() == "GET":
                call = session.get(request.url, params=params, headers=headers,
                                   allow_redirects=False, timeout=req_timeout)
            else:
                call = session.post(request.url, params=params, data=request.data or None,
                                    headers=headers, allow_redirects=False, timeout=req_timeout)
            async with call as response:
                text = await self._read_bounded_text(response)
                return TransportOutcome(status=int(response.status), text=text)
        except TaskError:
            raise
        except (asyncio.TimeoutError, aiohttp.ClientError, UnicodeError, OSError):
            return self._transport_failure(request)

    @staticmethod
    def _transport_failure(request):
        """A read can be repeated; a write that produced no answer cannot."""
        if request.effectful:
            return TransportOutcome(status=0, error="投递结果未知", retryable=False,
                                    delivery_unknown=True)
        return TransportOutcome(status=0, error="网络读取失败", retryable=True,
                                delivery_unknown=False)

    @staticmethod
    def _headers(request, credential):
        """The prepared request headers, signed with the snapshot that signs ``g_tk``."""
        extra = {}
        for key, value in (request.headers or {}).items():
            name = str(key).strip()
            if not name or value is None or name.lower() in _SESSION_HEADERS:
                continue
            extra[name] = str(value)
        referer = next((value for name, value in extra.items() if name.lower() == "referer"), "")
        headers = {"Cookie": credential.header, "User-Agent": USER_AGENT, "Origin": REFERER_ROOT,
                   "Referer": referer or credential.referer()}
        for name, value in extra.items():
            if name.lower() not in _FIXED_HEADERS:
                headers[name] = value
        return headers

    # -- H5 token --------------------------------------------------------------------

    async def qzonetoken(self, credential: QzoneCredential) -> str:
        """Best effort H5 token; callers still check the upload response."""
        try:
            uin = int(getattr(credential, "uin", 0) or 0)
        except (TypeError, ValueError):
            uin = 0
        if not uin:
            return ""
        cached = self._tokens.get(uin)
        if cached and cached[0] > time.monotonic():
            return cached[1]
        try:
            outcome = await self._exchange(h5_index_request(credential), credential,
                                           QZONETOKEN_TIMEOUT_SECONDS)
            token = qzonetoken_from_index(outcome.text) if outcome.ok else ""
        except Exception:
            token = ""
        if token:
            self._remember_token(uin, token)
        self._note("credential.qzonetoken", "ok" if token else "missing")
        return token

    def _remember_token(self, uin, token):
        now = time.monotonic()
        self._tokens = {key: value for key, value in self._tokens.items() if value[0] > now}
        self._tokens[uin] = (now + QZONETOKEN_TTL_SECONDS, token)
        while len(self._tokens) > MAX_TOKEN_ENTRIES:
            self._tokens.pop(next(iter(self._tokens)))

    # -- state -----------------------------------------------------------------------

    def note_auth_failure(self, reason: str, *, self_id: str = "") -> None:
        """Remember why the last call was refused and evict stale cached cookies."""
        self.invalidate_credential(self_id=self_id)
        self._state = {"source": self._state.get("source") or SOURCE_NONE, "state": STATE_FAILED,
                       "uin_masked": self._state.get("uin_masked", ""), "reason": _short(reason)}
        self._note("credential.auth_failure", "noted")

    @property
    def last_credential_state(self) -> dict:
        """The page-facing conclusion: a source, a state, a masked id and a reason."""
        return dict(self._state)

    def _note(self, action, status, **flags):
        """Record one conclusion: an action, a status and boolean flags only."""
        if self._logger is None:
            return
        label = _ACTION_LABEL.sub("", str(action))[:40] or "request"
        details = "".join(f" {name}={value}" for name, value in flags.items())
        self._logger.info("V2 qzone %s: status=%s%s", label, status, details)


__all__ = [
    "BACKGROUND_ACTION_TIMEOUT_SECONDS",
    "BACKGROUND_PROBE_BUDGET_SECONDS",
    "COOKIE_ACTION_TIMEOUT_SECONDS",
    "COOKIE_PROBE_BUDGET_SECONDS",
    "MAX_QZONE_RESPONSE_BYTES",
    "QzoneHttpClient",
    "bot_ws_ready",
]
