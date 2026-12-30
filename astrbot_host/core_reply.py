"""Adapt a governed V2 reply to AstrBot's active message pipeline."""

from __future__ import annotations

import asyncio
from collections import OrderedDict, deque
from collections.abc import Awaitable, Callable, Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, is_dataclass
from inspect import isawaitable
import json
import logging
import re
import time
from typing import Any
import weakref

from companion_v2.execution.models import TaskContext, TaskError, encode, require
from companion_v2.foundation.outcome import Outcome
from .group_courtesy import DENIALS as GROUP_COURTESY_DENIALS


logger = logging.getLogger(__name__)

CORE_REPLY_CONTEXT_EXTRA = "_companion_v2_core_reply_context"
_COMPANION_PLUGIN_NAME = "astrbot_plugin_private_companion"
SOFT_BARGE_IN_EXTRA = "_companion_v2_soft_barge_in_aborted"


def is_core_reply_turn_discarded(event: Any) -> bool:
    """Check whether any turn-level cancellation has suppressed this reply."""
    if event is None:
        return False
    from .core_reply_steering import is_steering_aborted

    if is_steering_aborted(event):
        return True
    getter = getattr(event, "get_extra", None)
    if not callable(getter):
        return False
    try:
        if getter(SOFT_BARGE_IN_EXTRA) is True:
            return True
        state = getter(CORE_REPLY_CONTEXT_EXTRA)
    except Exception:
        return False
    if not isinstance(state, dict):
        return False
    return bool(
        state.get("recall_aborted")
        or state.get("silent_suppressed")
        or state.get("soft_barge_in_aborted")
        or (state.get("group_participation") or {}).get("mode") == "skip"
    )
# Pre-send verification rejections that intentionally silence an outbound reply
# rather than representing a transport or authorization fault. Suppressing them
# cleanly at the send boundary avoids bubbling unhandled TaskError tracebacks
# into AstrBot's RespondStage.
SILENT_SEND_DENIAL_CODES = frozenset({"message_withdrawn", "host_group_target_required"}) | GROUP_COURTESY_DENIALS
_QQ_PACE_PLATFORMS = frozenset({"aiocqhttp", "qq_official", "qq_official_webhook"})
# Inter-part pause around QQ Record sends (across both single-send splits and
# separate RespondStage event.send() calls) to avoid 0ms anti-flood rejections.
QQ_RECORD_PART_PACE_SECONDS = 0.65
_IN_MANAGED_CORE_DELIVERY: ContextVar[Any] = ContextVar(
    "_companion_v2_in_managed_core_delivery", default=None
)
# Per-session tail tasks ensuring background post-text media (whole-reply TTS
# and separate-after reaction stickers) always deliver in turn order without
# holding AstrBot's session lock across synthesis latency.
_SESSION_POST_DELIVERY_CHAINS: dict[str, asyncio.Task[Any]] = {}
_SESSION_DELAYED_STICKER_TASKS: dict[str, set[asyncio.Task[Any]]] = {}
# Per-session FIFO voice queue guaranteeing zero cross-turn interleaving while
# allowing stale queued AMBIENT voice turns to be preempted by newer turns
# (STRICTLY NEVER preempting EXPLICIT / ASMR / singing turns).
@dataclass
class _QueuedVoiceWaiter:
    event_ref: str
    tier: Any
    cancel_event: asyncio.Event
    cancelled: bool = False
    reason: str = ""


class _SessionVoiceTurnQueue:
    """Per-session voice turn serializer with ambient-only queued preemption."""

    def __init__(self) -> None:
        self.lock = asyncio.Lock()
        self.waiting: list[_QueuedVoiceWaiter] = []

    def preempt_queued_ambient(self, *, reason: str = "preempted_by_newer_turn") -> int:
        """Cancel queued (not yet running) AMBIENT waiters; never touch EXPLICIT waiters."""
        from companion_v2.conversation.voice_reply import VoiceIntentTier

        preempted = 0
        for waiter in list(self.waiting):
            if waiter.tier is VoiceIntentTier.AMBIENT and not waiter.cancelled:
                waiter.cancelled = True
                waiter.reason = reason
                waiter.cancel_event.set()
                preempted += 1
        return preempted

    async def acquire(self, *, tier: Any, event_ref: str = "") -> bool:
        from companion_v2.conversation.voice_reply import VoiceIntentTier

        self.preempt_queued_ambient()
        has_active_ahead = any(not w.cancelled for w in self.waiting)
        if not self.lock.locked() and not has_active_ahead:
            await self.lock.acquire()
            return True

        waiter = _QueuedVoiceWaiter(
            event_ref=event_ref,
            tier=tier,
            cancel_event=asyncio.Event(),
        )
        self.waiting.append(waiter)
        try:
            if tier is VoiceIntentTier.EXPLICIT:
                await self.lock.acquire()
                return True

            acquire_task = asyncio.create_task(self.lock.acquire())
            cancel_task = asyncio.create_task(waiter.cancel_event.wait())
            try:
                done, pending = await asyncio.wait(
                    (acquire_task, cancel_task),
                    return_when=asyncio.FIRST_COMPLETED,
                )
                for task in pending:
                    task.cancel()
                if pending:
                    await asyncio.gather(*pending, return_exceptions=True)

                if waiter.cancelled:
                    if (
                        acquire_task.done()
                        and not acquire_task.cancelled()
                        and acquire_task.exception() is None
                        and acquire_task.result() is True
                    ):
                        self.lock.release()
                    return False

                if acquire_task in done:
                    acquire_task.result()
                    return True
                return False
            except BaseException:
                for task in (acquire_task, cancel_task):
                    if not task.done():
                        task.cancel()
                await asyncio.gather(acquire_task, cancel_task, return_exceptions=True)
                if (
                    acquire_task.done()
                    and not acquire_task.cancelled()
                    and acquire_task.exception() is None
                    and acquire_task.result() is True
                ):
                    self.lock.release()
                raise
        finally:
            try:
                self.waiting.remove(waiter)
            except ValueError:
                pass

    def release(self) -> None:
        if self.lock.locked():
            self.lock.release()


_SESSION_VOICE_TURN_QUEUES: OrderedDict[str, _SessionVoiceTurnQueue] = OrderedDict()
_SESSION_VOICE_TURN_LOCKS: OrderedDict[str, asyncio.Lock] = OrderedDict()
_MAX_VOICE_TURN_LOCKS = 512
# Bounded O(1) monotonic per-group message counter for drift-aware voice bridging.
_GROUP_ACTIVITY_SEQ: OrderedDict[str, int] = OrderedDict()
_MAX_GROUP_ACTIVITY_TRACKED = 512
# Bounded per-session self-echo message_id ring buffer for OneBot v11 [Reply] anchor correlation.
_BOT_SELF_SENT_MSG_IDS: OrderedDict[str, deque[tuple[float, str, str]]] = OrderedDict()
_MAX_BOT_SELF_SENT_PER_SESSION = 16
VOICE_DRIFT_BRIDGE_MIN_INTERVENING = 2
VOICE_SYNTHESIS_PRESENCE_PULSE_SECONDS = 4.5
VOICE_SELF_ECHO_CORRELATION_WINDOW_SECONDS = 15.0


def _session_voice_turn_queue(session_key: str) -> _SessionVoiceTurnQueue:
    queue = _SESSION_VOICE_TURN_QUEUES.get(session_key)
    if queue is not None:
        _SESSION_VOICE_TURN_QUEUES.move_to_end(session_key)
        _SESSION_VOICE_TURN_LOCKS[session_key] = queue.lock
        _SESSION_VOICE_TURN_LOCKS.move_to_end(session_key)
        return queue
    queue = _SessionVoiceTurnQueue()
    _SESSION_VOICE_TURN_QUEUES[session_key] = queue
    _SESSION_VOICE_TURN_LOCKS[session_key] = queue.lock
    while len(_SESSION_VOICE_TURN_QUEUES) > _MAX_VOICE_TURN_LOCKS:
        oldest_key, oldest_queue = next(iter(_SESSION_VOICE_TURN_QUEUES.items()))
        if oldest_queue.lock.locked() or oldest_queue.waiting:
            break
        _SESSION_VOICE_TURN_QUEUES.pop(oldest_key, None)
        _SESSION_VOICE_TURN_LOCKS.pop(oldest_key, None)
    return queue


def _session_voice_turn_lock(session_key: str) -> asyncio.Lock:
    return _session_voice_turn_queue(session_key).lock


def _group_activity_key(target: Any) -> str:
    if isinstance(target, str):
        return target.strip()
    origin = getattr(target, "unified_msg_origin", None)
    if isinstance(origin, str) and origin.strip():
        return origin.strip()
    getter = getattr(target, "get_group_id", None)
    if callable(getter):
        try:
            gid = str(getter() or "").strip()
            if gid:
                return f"group:{gid}"
        except Exception:
            pass
    return ""


def record_group_chat_activity(target: Any) -> int:
    """Increment the O(1) per-group inbound message sequence for drift-aware voice bridging."""
    key = _group_activity_key(target)
    if not key:
        return 0
    seq = _GROUP_ACTIVITY_SEQ.get(key, 0) + 1
    _GROUP_ACTIVITY_SEQ[key] = seq
    _GROUP_ACTIVITY_SEQ.move_to_end(key)
    while len(_GROUP_ACTIVITY_SEQ) > _MAX_GROUP_ACTIVITY_TRACKED:
        _GROUP_ACTIVITY_SEQ.popitem(last=False)
    return seq


def group_chat_activity_seq(target: Any) -> int:
    """Read the current per-group inbound message sequence (0 if unseen)."""
    key = _group_activity_key(target)
    if not key:
        return 0
    return _GROUP_ACTIVITY_SEQ.get(key, 0)


def _event_self_id(target: Any) -> str:
    if target is None or isinstance(target, str):
        return ""
    getter = getattr(target, "get_self_id", None)
    if callable(getter):
        try:
            value = str(getter() or "").strip()
            if value:
                return value
        except Exception:
            pass
    msg_obj = getattr(target, "message_obj", None)
    return str(getattr(msg_obj, "self_id", "") or "").strip()


def _event_account_id_for_self_sent(target: Any) -> str:
    """Resolve canonical account_id matching ``group_event_route(event).account_id``.

    On OneBot/aiocqhttp this returns ``self_id``; on non-OneBot platforms
    (``lark``, ``qq_official``, ``wechat_native``, ``douyin``, etc.) this
    returns ``platform_meta.id`` so self-echo/send recording aligns with
    quote-reply lookup in ``group_scope_resolver``. Falls back to
    ``_event_self_id(target)`` for lightweight test stubs lacking full
    ``platform_meta``.
    """
    try:
        from companion_v2.adapters.astrbot.native import event_account_id
        acct = str(event_account_id(target) or "").strip()
        if acct:
            return acct
    except Exception:
        pass
    return _event_self_id(target)


def _bot_self_sent_key(target: Any, account_id: str = "") -> str:
    if isinstance(target, str):
        base = target.strip()
        if not base:
            return ""
        acct = str(account_id or "").strip()
        return f"{base}\x00{acct}" if acct else base
    # For group events, key on (platform_id, group_id, account_id) rather than
    # unified_msg_origin so OneBot unique_session=True (which embeds sender_id
    # into UMO: self_id_group vs admin_id_group) correlates self-echoes cleanly.
    msg_obj = getattr(target, "message_obj", None)
    group_id = str(getattr(msg_obj, "group_id", "") or "").strip()
    if not group_id:
        getter = getattr(target, "get_group_id", None)
        if callable(getter):
            try:
                group_id = str(getter() or "").strip()
            except Exception:
                group_id = ""
    if group_id:
        platform_id = str(
            getattr(getattr(target, "platform_meta", None), "id", "")
            or getattr(getattr(target, "session", None), "platform_id", "")
            or ""
        ).strip()
        base = f"{platform_id}:GroupMessage:{group_id}" if platform_id else f"group:{group_id}"
    else:
        base = _group_activity_key(target)
    if not base:
        return ""
    acct = str(account_id or "").strip() or _event_account_id_for_self_sent(target)
    return f"{base}\x00{acct}" if acct else base


def record_bot_self_sent_message_id(
    target: Any,
    message_id: str,
    *,
    text: str = "",
    now: float | None = None,
    account_id: str = "",
) -> bool:
    """Record a bot self-echo message_id for short-window [Reply] anchor correlation."""
    key = _bot_self_sent_key(target, account_id=account_id)
    mid = str(message_id or "").strip()
    if not key or not mid:
        return False
    ts = float(now) if isinstance(now, (int, float)) else time.monotonic()
    preview = " ".join(str(text or "").split()).strip()[:120]
    bucket = _BOT_SELF_SENT_MSG_IDS.get(key)
    if bucket is None:
        bucket = deque(maxlen=_MAX_BOT_SELF_SENT_PER_SESSION)
        _BOT_SELF_SENT_MSG_IDS[key] = bucket
    else:
        _BOT_SELF_SENT_MSG_IDS.move_to_end(key)
    bucket.append((ts, mid, preview))
    while len(_BOT_SELF_SENT_MSG_IDS) > _MAX_GROUP_ACTIVITY_TRACKED:
        _BOT_SELF_SENT_MSG_IDS.popitem(last=False)
    return True


def is_bot_self_sent_message_id(
    target: Any,
    message_id: str,
    *,
    account_id: str = "",
) -> bool:
    """Return True if ``message_id`` was recently sent by the bot in ``target``."""
    key = _bot_self_sent_key(target, account_id=account_id)
    mid = str(message_id or "").strip()
    if not key or not mid:
        return False
    bucket = _BOT_SELF_SENT_MSG_IDS.get(key)
    if not bucket:
        return False
    return any(recorded_mid == mid for _ts, recorded_mid, _preview in bucket)


def lookup_recent_bot_self_sent_message_id(
    target: Any,
    *,
    since_monotonic: float = 0.0,
    expected_text: str = "",
    window_seconds: float = VOICE_SELF_ECHO_CORRELATION_WINDOW_SECONDS,
    account_id: str = "",
) -> str:
    """Correlate a bot self-echo message_id sent near ``since_monotonic``."""
    key = _bot_self_sent_key(target, account_id=account_id)
    if not key:
        return ""
    bucket = _BOT_SELF_SENT_MSG_IDS.get(key)
    if not bucket:
        return ""
    anchor_ts = float(since_monotonic or 0.0)
    horizon = max(1.0, float(window_seconds or VOICE_SELF_ECHO_CORRELATION_WINDOW_SECONDS))
    expected_clean = " ".join(str(expected_text or "").split()).strip()[:80]
    fallback_mid = ""
    for ts, mid, preview in reversed(bucket):
        if anchor_ts > 0.0:
            if ts < anchor_ts - 1.0:
                continue
            if ts > anchor_ts + horizon:
                continue
        if expected_clean and preview and (expected_clean in preview or preview in expected_clean):
            return mid
        if not fallback_mid:
            fallback_mid = mid
    return fallback_mid


def _extract_sent_message_id(send_result: Any) -> str:
    """Extract a OneBot v11 message_id from ``send_result`` when the adapter returns it."""
    if isinstance(send_result, Mapping):
        direct = send_result.get("message_id")
        if direct is not None and str(direct).strip():
            return str(direct).strip()
        data = send_result.get("data")
        if isinstance(data, Mapping) and data.get("message_id") is not None:
            mid = str(data.get("message_id")).strip()
            if mid:
                return mid
    return ""


def _is_onebot_direct_group_text_chain(wire: Any) -> bool:
    """Return True when ``wire`` can be sent in a single OneBot v11 ``send_group_msg`` call."""
    chain = getattr(wire, "chain", None)
    if not chain:
        return False
    for comp in chain:
        name = type(comp).__name__
        if name in {"Record", "Node", "Nodes", "File"}:
            return False
    return True


async def _send_with_onebot_mid_capture(
    event: Any,
    wire: Any,
    original_send: Any,
    *args: Any,
    capture_onebot_mid: bool = False,
    **kwargs: Any,
) -> tuple[Any, str]:
    """Send ``wire`` while capturing OneBot v11 ``send_group_msg`` ``message_id`` when available.

    ``AiocqhttpMessageEvent.send()`` discards the dict returned by ``bot.send_group_msg()``.
    When sending a normal group text bubble through an unmodified ``AiocqhttpMessageEvent``,
    dispatching through ``bot.call_action("send_group_msg", ...)`` + ``super().send(wire)``
    preserves identical OneBot wire payloads and AstrBot bookkeeping while capturing the
    exact self-sent ``message_id`` for group voice ``[Reply]`` anchoring.
    """
    if capture_onebot_mid and not args and not kwargs and _is_onebot_direct_group_text_chain(wire):
        platform_getter = getattr(event, "get_platform_name", None)
        platform_name = ""
        if callable(platform_getter):
            try:
                platform_name = str(platform_getter() or "").strip().lower()
            except Exception:
                platform_name = ""
        group_getter = getattr(event, "get_group_id", None)
        group_id = ""
        if callable(group_getter):
            try:
                group_id = str(group_getter() or "").strip()
            except Exception:
                group_id = ""
        bot = getattr(event, "bot", None)
        parser = getattr(event, "_parse_onebot_json", None)
        bound_func = getattr(original_send, "__func__", None)
        class_send = getattr(type(event), "send", None)
        call_action = getattr(bot, "call_action", None)
        send_group_msg = getattr(bot, "send_group_msg", None)
        if (
            platform_name == "aiocqhttp"
            and group_id.isdigit()
            and bot is not None
            and (callable(call_action) or callable(send_group_msg))
            and callable(parser)
            and bound_func is class_send
        ):
            segments = await parser(wire)
            if not segments:
                return None, ""
            routing_params: dict[str, Any] = {}
            raw_msg = getattr(getattr(event, "message_obj", None), "raw_message", None)
            if isinstance(raw_msg, Mapping) and raw_msg.get("self_id"):
                routing_params["self_id"] = raw_msg["self_id"]
            if callable(call_action):
                raw_resp = await call_action(
                    "send_group_msg",
                    group_id=int(group_id),
                    message=segments,
                    **routing_params,
                )
            else:
                raw_resp = await send_group_msg(
                    group_id=int(group_id),
                    message=segments,
                    **routing_params,
                )
            sent_mid = _extract_sent_message_id(raw_resp)
            try:
                super_send = getattr(super(type(event), event), "send", None)
                if callable(super_send):
                    await super_send(wire)
                elif hasattr(event, "_has_send_oper"):
                    setattr(event, "_has_send_oper", True)
            except Exception:
                if hasattr(event, "_has_send_oper"):
                    try:
                        setattr(event, "_has_send_oper", True)
                    except Exception:
                        pass
            return raw_resp, sent_mid

    send_result = await original_send(wire, *args, **kwargs)
    return send_result, _extract_sent_message_id(send_result)


_DEFINITE_REJECTION_CLASS_NAMES = frozenset({
    "ActionFailed",
    "BadRequest",
    "Forbidden",
    "Unauthorized",
    "PermissionDenied",
    "NotFound",
    "InvalidRequestError",
})
_DEFINITE_REJECTION_TASK_CODES = frozenset({
    "core_reply_platform_unavailable",
    "core_reply_tool_target_changed",
    "core_reply_text_removed",
    "group_participation_skipped",
    "group_image_review_blocked",
})
_INDETERMINATE_ERROR_CLASS_NAMES = frozenset({
    "NetworkError",
    "TimingError",
    "TimeoutError",
    "ReadTimeout",
    "ConnectTimeout",
    "WriteTimeout",
    "PoolTimeout",
    "ServerDisconnectedError",
    "ClientConnectionError",
    "RemoteProtocolError",
})
_AMBIGUOUS_ONEBOT_RETCODES = frozenset({None, 100, "100", 1200, "1200"})
_NTQQ_AMBIGUOUS_RESULT_241_RE = re.compile(r"\bresult\s*[:=]\s*241\b", re.IGNORECASE)
_NTQQ_ERR_FIELD_RE = re.compile(r"\berr(?:_?msg)?\s*[:=]\s*(.*)$", re.IGNORECASE)
_ONEBOT_UNCONFIRMED_RECEIPT_RE = re.compile(
    r"\b(?:delivery\s+was\s+not\s+confirmed|returned\s+no\s+message\s+receipt)\b",
    re.IGNORECASE,
)
_PLATFORM_MODERATION_ERR_RE = re.compile(
    r"(?:禁言|敏感|违规|违禁|风控|审核|拦截|屏蔽|封禁|踢出|退群|无权限|权限不足"
    r"|banned|muted|forbidden|permission|blocked|moderation|censor|risk[\s_-]*control|sensitive|spam)",
    re.IGNORECASE,
)


def extract_ambiguous_onebot_send_code(error: BaseException) -> str | None:
    """Return a short protocol code when an OneBot/NTQQ send error has ambiguous delivery.

    NTQQ group sends can broadcast the message to the group and still return
    ``PbSendMsg`` ``result=241`` with an empty or non-moderation ``errMsg``, or
    omit the confirmation receipt. Those must be classified as ``send_unknown``
    rather than a definite platform rejection so callers neither retry blindly
    nor claim the message was blocked.
    """
    if not isinstance(error, Exception):
        return None
    mro_names = {cls.__name__ for cls in type(error).__mro__}
    result = getattr(error, "result", None)
    if not isinstance(result, Mapping):
        info = getattr(error, "info", None)
        if isinstance(info, Mapping):
            result = info
    is_mapping_result = isinstance(result, Mapping)
    if "ActionFailed" not in mro_names and not is_mapping_result:
        return None
    retcode = result.get("retcode") if is_mapping_result else getattr(error, "retcode", None)
    if retcode not in _AMBIGUOUS_ONEBOT_RETCODES:
        return None

    text_fields: list[str] = []
    explicit_err_parts: list[str] = []
    data_field = result.get("data") if is_mapping_result else None
    if is_mapping_result:
        payload_mappings = [result]
        if isinstance(data_field, Mapping):
            payload_mappings.append(data_field)
        for payload in payload_mappings:
            for key in ("wording", "message", "msg", "errMsg", "err_msg", "err"):
                raw_val = payload.get(key)
                if isinstance(raw_val, str) and raw_val.strip():
                    text_fields.append(raw_val.strip())
                    if key in ("errMsg", "err_msg", "err"):
                        explicit_err_parts.append(raw_val.strip())
    if not text_fields:
        raw_str = str(error).strip()
        if raw_str:
            text_fields.append(raw_str)
    combined_text = "\n".join(text_fields)

    if combined_text and _ONEBOT_UNCONFIRMED_RECEIPT_RE.search(combined_text):
        return "unconfirmed_receipt"

    has_result_241 = bool(combined_text and _NTQQ_AMBIGUOUS_RESULT_241_RE.search(combined_text))
    if not has_result_241 and is_mapping_result:
        if result.get("result") in (241, "241") or (
            isinstance(data_field, Mapping) and data_field.get("result") in (241, "241")
        ):
            has_result_241 = True
    if not has_result_241:
        return None

    for field_text in text_fields:
        match = _NTQQ_ERR_FIELD_RE.search(field_text)
        if match is not None:
            extracted = match.group(1).strip().strip("'\"<>}")
            if extracted and extracted.lower() not in {"none", "null", "undefined"}:
                explicit_err_parts.append(extracted)
    err_detail = " ".join(explicit_err_parts).strip()
    if err_detail and _PLATFORM_MODERATION_ERR_RE.search(err_detail):
        return None
    return "result=241"


def is_ambiguous_onebot_send_error(error: BaseException) -> bool:
    """Return True when *error* is an ambiguous OneBot/NTQQ send acknowledgement."""
    return extract_ambiguous_onebot_send_code(error) is not None


def is_definite_platform_rejection(error: BaseException) -> bool:
    """Return True only when the platform synchronously confirmed the send was NOT delivered.

    Indeterminate transport or lifecycle errors (``TimeoutError``, ``ConnectionError``,
    ``NetworkError``, ``CancelledError``, HTTP 408/5xx, ambiguous NTQQ/OneBot
    ``result=241`` acknowledgements, or generic runtime errors) always return False
    so delivery remains classified as ``send_unknown``.
    """
    if not isinstance(error, Exception):
        return False
    if isinstance(error, (TimeoutError, asyncio.TimeoutError, ConnectionError)):
        return False
    mro_names = {cls.__name__ for cls in type(error).__mro__}
    if mro_names & _INDETERMINATE_ERROR_CLASS_NAMES:
        return False
    if is_ambiguous_onebot_send_error(error):
        return False
    if "ActionFailed" in mro_names:
        result = getattr(error, "result", None)
        if isinstance(result, Mapping):
            status = str(result.get("status", "") or "").strip().lower()
            if status == "failed":
                return True
            if not status and result.get("retcode") not in (None, 0):
                return True
        else:
            return True
    result_payload = getattr(error, "result", None)
    if isinstance(result_payload, Mapping):
        status = str(result_payload.get("status", "") or "").strip().lower()
        if status == "failed" and result_payload.get("retcode") not in (None, 0):
            return True
    for attr in ("status_code", "status"):
        code = getattr(error, attr, None)
        if type(code) is int:
            if 400 <= code < 500 and code != 408:
                return True
            if code >= 500 or code == 408:
                return False
    response_obj = getattr(error, "response", None)
    if response_obj is not None:
        for attr in ("status_code", "status"):
            code = getattr(response_obj, attr, None)
            if type(code) is int:
                if 400 <= code < 500 and code != 408:
                    return True
                if code >= 500 or code == 408:
                    return False
    if isinstance(error, PermissionError):
        return True
    if mro_names & _DEFINITE_REJECTION_CLASS_NAMES:
        return True
    if isinstance(error, TaskError) and error.code in _DEFINITE_REJECTION_TASK_CODES:
        return True
    return False


_is_definite_platform_rejection = is_definite_platform_rejection


class _ReplyReceipts:
    """Console receipts for real sends in one admitted reply, including late media."""

    def __init__(self, prepared):
        if isinstance(prepared, Mapping):
            self.event_ref = prepared.get("event_ref", "unknown")
            self.channel = prepared.get("channel", "unknown")
        else:
            self.event_ref = getattr(prepared, "event_ref", "unknown")
            self.channel = getattr(prepared, "channel", "unknown")
        self.started_at = time.perf_counter()
        self.pending = {}
        self.stream_started_at = None
        self.sequence = 0
        self.counts = {"returned": 0, "failed": 0, "unknown": 0, "ambiguous_ack": 0}

    def observe(self, stage, part=None):
        if stage == "stream_started":
            # The adapter may re-enter send() for each bubble. Only count the
            # outer stream if it ends without any nested native sends.
            self.stream_started_at = time.perf_counter()
            return
        if stage == "started":
            self.stream_started_at = None
            self.sequence += 1
            components = getattr(part, "chain", None) or ()
            kind = "+".join(dict.fromkeys(type(item).__name__ for item in components))
            if not kind:
                kind = "Plain" if isinstance(part, str) else "native"
            self.pending[asyncio.current_task()] = (self.sequence, time.perf_counter(), kind)
            return
        if stage not in self.counts:
            return
        pending = self.pending.pop(asyncio.current_task(), None)
        if pending is not None:
            sequence, started_at, kind = pending
        elif self.stream_started_at is not None:
            self.sequence += 1
            sequence, started_at, kind = self.sequence, self.stream_started_at, "stream"
            self.stream_started_at = None
        else:
            return
        self.counts[stage] += 1
        logger.log(logging.INFO if stage == "returned" else logging.WARNING,
                   "[CompanionV2] 回复分段投递回执 event_ref=%s channel=%s sequence=%d kind=%s "
                   "status=%s elapsed_ms=%d platform_confirmed=false",
                   self.event_ref, self.channel, sequence, kind, stage,
                   round((time.perf_counter() - started_at) * 1000))

    def finish(self, _task=None):
        parts = sum(self.counts.values())
        if not parts:
            return
        try:
            logger.info("[CompanionV2] 核心回复回执 event_ref=%s channel=%s parts=%d "
                        "returned=%d failed=%d unknown=%d total_elapsed_ms=%d platform_confirmed=false",
                        self.event_ref, self.channel, parts, self.counts["returned"],
                        self.counts["failed"], self.counts["unknown"],
                        round((time.perf_counter() - self.started_at) * 1000))
        except Exception:
            pass  # A broken log handler must not interrupt the reply cleanup.


def _post_delivery_session_key(event: Any, state: Mapping[str, Any] | None = None) -> str:
    origin = getattr(event, "unified_msg_origin", None)
    if isinstance(origin, str) and origin.strip():
        return origin.strip()
    prepared = state.get("prepared") if isinstance(state, Mapping) else None
    if isinstance(prepared, Mapping):
        context = prepared.get("context")
        scope = getattr(context, "scope", None)
        if scope is not None:
            platform = getattr(scope, "platform", "") or ""
            kind = getattr(getattr(scope, "kind", None), "value", getattr(scope, "kind", "")) or ""
            session_id = getattr(scope, "session_id", "") or getattr(scope, "conversation_id", "") or ""
            if session_id:
                return f"{platform}:{kind}:{session_id}"
    return f"event:{id(event)}"


def enqueue_session_post_delivery(
    event: Any,
    state: dict[str, Any],
    coro_factory: Callable[[], Awaitable[Any]],
) -> asyncio.Task[Any]:
    """Queue a per-session ordered background post-text delivery task."""
    key = _post_delivery_session_key(event, state)
    previous = _SESSION_POST_DELIVERY_CHAINS.get(key)

    async def _run() -> Any:
        if previous is not None and not previous.done():
            try:
                await previous
            except BaseException:
                pass
        if is_core_reply_turn_discarded(event) or state.get("send_unknown"):
            return None
        try:
            return await coro_factory()
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.warning("[CompanionV2] 异步后置媒体投递异常 session=%s", key, exc_info=True)
            return None

    task: asyncio.Task[Any] = asyncio.create_task(_run())
    _SESSION_POST_DELIVERY_CHAINS[key] = task
    state["_post_delivery_task"] = task

    def _cleanup(done: asyncio.Task[Any]) -> None:
        if _SESSION_POST_DELIVERY_CHAINS.get(key) is done:
            _SESSION_POST_DELIVERY_CHAINS.pop(key, None)
        if not done.cancelled():
            try:
                done.exception()
            except Exception:
                pass

    task.add_done_callback(_cleanup)
    return task


async def await_core_reply_post_delivery(event: Any, *, timeout: float | None = None) -> Any:
    """Await any background post-text voice/reaction/sticker tasks within a single shared timeout."""
    getter = getattr(event, "get_extra", None)
    state = getter(CORE_REPLY_CONTEXT_EXTRA) if callable(getter) else None
    task = state.get("_post_delivery_task") if isinstance(state, dict) else None
    deadline = (time.monotonic() + max(0.0, float(timeout))) if timeout is not None else None
    result = None
    primary_error: BaseException | None = None
    try:
        if task is not None:
            if deadline is not None:
                remaining = max(0.0, deadline - time.monotonic())
                result = await asyncio.wait_for(asyncio.shield(task), timeout=remaining)
            else:
                result = await task
    except BaseException as exc:
        primary_error = exc
        raise
    finally:
        if not isinstance(primary_error, asyncio.CancelledError):
            remaining = max(0.0, deadline - time.monotonic()) if deadline is not None else None
            if remaining is None or remaining > 0.0:
                try:
                    await flush_deferred_sticker_tasks(
                        event,
                        timeout=remaining,
                        cancel_on_timeout=False,
                    )
                except (asyncio.TimeoutError, TimeoutError):
                    if primary_error is None:
                        raise
    return result


def cancel_deferred_sticker_tasks(state: Mapping[str, Any] | None) -> int:
    """Cancel any pending non-blocking delayed post-reply sticker tasks on *state*."""
    if not isinstance(state, Mapping):
        return 0
    tasks = state.get("_deferred_sticker_tasks")
    if not isinstance(tasks, set) or not tasks:
        return 0
    cancelled = 0
    for task in tuple(tasks):
        if not task.done():
            task.cancel()
            cancelled += 1
    return cancelled


async def flush_deferred_sticker_tasks(
    event: Any,
    *,
    timeout: float | None = None,
    cancel_on_timeout: bool = False,
) -> int:
    """Await all pending delayed post-reply sticker tasks scheduled for *event*."""
    getter = getattr(event, "get_extra", None)
    state = getter(CORE_REPLY_CONTEXT_EXTRA) if callable(getter) else None
    if not isinstance(state, Mapping):
        return 0
    tasks = state.get("_deferred_sticker_tasks")
    if not isinstance(tasks, set) or not tasks:
        return 0
    pending = tuple(task for task in tuple(tasks) if not task.done())
    if not pending:
        return 0
    gather = asyncio.gather(*pending, return_exceptions=True)
    if timeout is not None:
        wait_target = gather if cancel_on_timeout else asyncio.shield(gather)
        await asyncio.wait_for(wait_target, timeout=max(0.0, float(timeout)))
    else:
        await gather
    return len(pending)


def _schedule_delayed_post_reply_sticker(
    event: Any,
    state: dict[str, Any],
    part: Any,
    *,
    delay_seconds: float,
    authorize_delivery: Callable[[], Awaitable[Any]],
    target_current: Callable[..., Awaitable[bool]] | None = None,
    send_wire: Callable[..., Awaitable[Any]],
    send_args: tuple[Any, ...],
    send_kwargs: dict[str, Any],
    notify_sent: Callable[[str], Any] | None = None,
    notify_part: Callable[..., Any] | None = None,
    sticker_info: Mapping[str, Any] | None = None,
) -> asyncio.Task[Any]:
    """Schedule a delayed post-reply sticker outside the synchronous ``event.send()`` loop.

    Releases ``event.send()`` (and any outer session lock) immediately while still
    guarding delivery with session/group turn epoch, interrupt/barge-in checks,
    connection lease verification, and shutdown draining.
    """
    key = _post_delivery_session_key(event, state)
    session_tasks = _SESSION_DELAYED_STICKER_TASKS.setdefault(key, set())
    deferred_tasks: set[asyncio.Task[Any]] = state.setdefault("_deferred_sticker_tasks", set())
    # Snapshot multi-target route at scheduling time because segmentation pops
    # state["_multitarget_active_route"] immediately once event.send() returns.
    raw_route = state.get("_multitarget_active_route")
    route_snapshot = dict(raw_route) if isinstance(raw_route, Mapping) else None

    async def _deliver() -> None:
        from .core_reply_idempotency import (
            record_core_reply_delivery,
            should_drop_core_reply_duplicate,
        )
        from .core_reply_image_review_gate import enforce_group_image_review_gate
        from .core_reply_media_delivery import native_wire_message
        from .core_reply_reaction_delivery import is_deferred_bubble_superseded

        def _aborted() -> bool:
            return bool(
                is_deferred_bubble_superseded(event, state, part)
                or private_reply_interrupted(state, has_media=True)
                or state.get("soft_barge_in_aborted")
                or state.get("silent_suppressed")
                or state.get("recall_aborted")
                or is_core_reply_turn_discarded(event)
                or state.get("send_unknown")
            )

        deadline = time.monotonic() + max(0.0, float(delay_seconds))
        while True:
            if _aborted():
                return
            rem = deadline - time.monotonic()
            if rem <= 0.0:
                break
            await asyncio.sleep(min(0.2, rem))
        if _aborted():
            return
        if should_drop_core_reply_duplicate(event, part):
            return
        gate_outcome = await enforce_group_image_review_gate(
            event, part, source="core_reply_final"
        )
        deliver_part = part
        if gate_outcome.blocked_count > 0:
            if gate_outcome.message is None:
                return
            deliver_part = gate_outcome.message
        if _aborted():
            return
        send_started = False
        try:
            await authorize_delivery()
            wire = await native_wire_message(event, deliver_part)
            assert_core_reply_connection(event)
            if callable(target_current) and not await target_current(event, state, route_snapshot):
                return
            if _aborted():
                return
            state["send_attempts"] += 1
            send_started = True
            if callable(notify_part):
                notify_part("started", part=wire)
            send_result, _mid = await _send_with_onebot_mid_capture(
                event,
                wire,
                send_wire,
                *send_args,
                capture_onebot_mid=True,
                **send_kwargs,
            )
            if send_result is not False:
                sent_mid = _mid or _extract_sent_message_id(send_result)
                from .core_reply_outbound import (
                    extract_post_reply_sticker_marker,
                    observe_group_scroll_bot_send,
                    record_memory_outgoing_segment,
                )
                if sent_mid:
                    record_bot_self_sent_message_id(event, sent_mid, text="[表情]")
                    observe_group_scroll_bot_send(event, state.get("prepared"), sent_mid)
                state["send_returns"] += 1
                record_core_reply_delivery(event, deliver_part)
                receipt_result = (
                    {"message_id": sent_mid}
                    if (sent_mid and not _extract_sent_message_id(send_result))
                    else send_result
                )
                if callable(notify_part):
                    notify_part("returned", result=receipt_result, part=deliver_part)
                if isinstance(sticker_info, Mapping):
                    state["_sent_post_reply_sticker"] = dict(sticker_info)
                sticker_marker = extract_post_reply_sticker_marker(deliver_part)
                if sticker_marker:
                    if callable(notify_sent):
                        try:
                            notify_sent(sticker_marker)
                        except Exception:
                            pass
                    try:
                        from .core_reply_followup_guard import _event_display_name, event_sender_id
                        if isinstance(route_snapshot, Mapping):
                            seg_sender = str(route_snapshot.get("sender_id") or "") if route_snapshot.get("valid") else ""
                            seg_name = str(route_snapshot.get("display_name") or "") if route_snapshot.get("valid") else ""
                            seg_quote = str(route_snapshot.get("quote_msg_id") or "") if route_snapshot.get("valid") else ""
                        else:
                            prepared_ctx = state.get("prepared") if isinstance(state.get("prepared"), Mapping) else {}
                            captured = prepared_ctx.get("native_input")
                            seg_sender = (
                                str(getattr(getattr(captured, "principal", None), "native_account_id", "") or "")
                                or event_sender_id(event)
                            )
                            seg_name = _event_display_name(event, "")
                            seg_quote = str(prepared_ctx.get("event_id") or "")
                        record_memory_outgoing_segment(
                            event,
                            target_sender_id=seg_sender,
                            target_sender_name=seg_name,
                            quote_msg_id=seg_quote,
                            text=sticker_marker,
                        )
                    except Exception:
                        pass
            else:
                state["send_failed"] += 1
                if callable(notify_part):
                    notify_part("failed", part=deliver_part, continuing=True)
        except asyncio.CancelledError:
            raise
        except Exception as error:
            if send_started:
                if is_definite_platform_rejection(error):
                    state["send_failed"] += 1
                    if callable(notify_part):
                        notify_part("failed", part=deliver_part, continuing=True)
                else:
                    state["send_unknown"] += 1
                    if callable(notify_part):
                        notify_part("unknown", part=deliver_part, continuing=True)
            logger.warning(
                "[CompanionV2] 延迟表情气泡后台投递跳过 event_ref=%s error_type=%s",
                str((state.get("prepared") or {}).get("event_ref") or "unknown"),
                type(error).__name__,
            )

    task = asyncio.create_task(_deliver(), name="companion:delayed-post-reply-sticker")
    session_tasks.add(task)
    deferred_tasks.add(task)

    def _cleanup(done: asyncio.Task[Any]) -> None:
        session_tasks.discard(done)
        deferred_tasks.discard(done)
        if not deferred_tasks and state.pop("_unregister_active_on_sticker_drain", False):
            unregister_active_core_reply(event)
        if not session_tasks and _SESSION_DELAYED_STICKER_TASKS.get(key) is session_tasks:
            _SESSION_DELAYED_STICKER_TASKS.pop(key, None)

    task.add_done_callback(_cleanup)
    return task


async def drain_or_cancel_post_delivery_chains(timeout: float = 2.0) -> int:
    """Gracefully drain active per-session post-delivery chains, cancelling stragglers on shutdown."""
    drained = 0
    wait_budget = max(0.0, float(timeout))
    deadline = time.monotonic() + wait_budget
    while True:
        snapshot = [
            *_SESSION_POST_DELIVERY_CHAINS.values(),
            *(t for tasks in tuple(_SESSION_DELAYED_STICKER_TASKS.values()) for t in tuple(tasks)),
        ]
        pending = [task for task in snapshot if not task.done()]
        if not pending:
            break
        remaining = deadline - time.monotonic()
        done: set[asyncio.Task[Any]] = set()
        still_pending: set[asyncio.Task[Any]] = set(pending)
        if remaining > 0:
            try:
                done, still_pending = await asyncio.wait(pending, timeout=remaining)
            except asyncio.CancelledError:
                for task in pending:
                    if not task.done():
                        task.cancel()
                await asyncio.gather(*pending, return_exceptions=True)
                _SESSION_POST_DELIVERY_CHAINS.clear()
                _SESSION_DELAYED_STICKER_TASKS.clear()
                raise
        for task in done:
            drained += 1
            if not task.cancelled():
                try:
                    task.exception()
                except Exception:
                    pass
        if still_pending:
            for task in still_pending:
                if not task.done():
                    task.cancel()
            await asyncio.gather(*still_pending, return_exceptions=True)
            drained += len(still_pending)
            break
    # Clear any completed/stray references so shutdown always leaves the registry empty.
    all_remaining = [
        *_SESSION_POST_DELIVERY_CHAINS.values(),
        *(t for tasks in tuple(_SESSION_DELAYED_STICKER_TASKS.values()) for t in tuple(tasks)),
    ]
    for task in all_remaining:
        if not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
            drained += 1
    _SESSION_POST_DELIVERY_CHAINS.clear()
    _SESSION_DELAYED_STICKER_TASKS.clear()
    return drained


@contextmanager
def managed_core_delivery(event: Any):
    """Mark the current async task context as actively delivering *event*'s core reply."""
    token = _IN_MANAGED_CORE_DELIVERY.set(event)
    try:
        yield
    finally:
        _IN_MANAGED_CORE_DELIVERY.reset(token)


def is_managed_core_delivery_active(event: Any) -> bool:
    """Return True when the current async task is delivering a managed core stream part."""
    return event is not None and _IN_MANAGED_CORE_DELIVERY.get() is event


def is_core_delivery_guard_active(event: Any, state: Mapping[str, Any] | None = None) -> bool:
    """Return True only when *event* is delivering its final/managed core reply.

    External tool sends invoked while a tool batch is active (or while a lazy
    agent stream is still running tools) must bypass core reply segmentation,
    voice synthesis, presentation and tracking, taking the ``external_tool_send``
    path instead.
    """
    from .core_reply_tool_dispatch import is_core_tool_batch_active

    if is_core_tool_batch_active(event):
        return False
    if is_managed_core_delivery_active(event):
        return True
    if state is None:
        getter = getattr(event, "get_extra", None)
        extra = getter(CORE_REPLY_CONTEXT_EXTRA) if callable(getter) else None
        state = extra if isinstance(extra, Mapping) else None
    return bool(isinstance(state, Mapping) and state.get("delivery_guard_active"))


def is_task_error(error: Any) -> bool:
    """Recognize a TaskError even when hot reload produced a second class object.

    A plugin reload re-executes ``companion_v2.execution.models``, so an error
    raised by the previous instance is an instance of a different class object
    with the same qualified name. ``isinstance`` alone would miss it and let a
    retained send wrapper bypass its own denial accounting.
    """
    if isinstance(error, TaskError):
        return True
    return _foreign_task_error_code(error) is not None


def task_error_code(error: Any) -> str | None:
    """Return the stable diagnostic code of *error*, or ``None`` when it is not a TaskError."""
    if isinstance(error, TaskError):
        code = getattr(error, "code", None)
        return code if isinstance(code, str) else None
    return _foreign_task_error_code(error)


def _foreign_task_error_code(error: Any) -> str | None:
    if not isinstance(error, Exception):
        return None
    error_type = type(error)
    if error_type.__name__ != "TaskError":
        return None
    if not str(getattr(error_type, "__module__", "")).endswith("companion_v2.execution.models"):
        return None
    code = getattr(error, "code", None)
    return code if isinstance(code, str) else None


def _is_silent_send_denial(error: BaseException) -> bool:
    code = task_error_code(error)
    return code is not None and code in SILENT_SEND_DENIAL_CODES


def _clear_suppressed_result_chain(event: Any) -> None:
    getter = getattr(event, "get_result", None)
    result = getter() if callable(getter) else None
    chain = getattr(result, "chain", None)
    if isinstance(chain, list):
        chain.clear()


def _stop_suppressed_event(event: Any) -> None:
    stopper = getattr(event, "stop_event", None)
    if callable(stopper):
        stopper()


def _should_skip_stop_event_for_inflight_legacy_host(event: Any, state: Any) -> bool:
    """Avoid triggering AstrBot <=4.29.x scheduler ``break`` without ``aclosing`` mid-stream."""
    if not (isinstance(state, dict) and state.get("_core_agent_began") is True):
        return False
    try:
        from .astrbot_compat import host_pipeline_closes_stopped_generators
        return not host_pipeline_closes_stopped_generators()
    except Exception:
        return False


def suppress_recalled_turn_history(
    event: Any,
    *,
    req: Any = None,
    runner: Any = None,
    allow_stop_event: bool = True,
) -> None:
    """Stop event propagation and prevent AstrBot from saving a recalled turn to history.

    AstrBot's ``internal.py`` saves history when ``not event.is_stopped() or
    agent_runner.was_aborted()``, and skips persistence in ``_save_to_history``
    when ``req.conversation`` is ``None``.  Stopping the event prevents history
    writes on normal send-denials, while clearing ``req.conversation`` closes the
    ``was_aborted()`` bypass when an in-flight runner is aborted due to recall.

    On AstrBot <=4.29.x, calling ``event.stop_event()`` after ``on_agent_begin``
    causes ``PipelineScheduler._process_stages`` to ``break`` out of the
    suspended ``InternalAgentSubStage`` async generator without ``aclose()``,
    leaking ``session_lock_manager.acquire_lock(umo)``.  In that narrow window
    we clear ``req.conversation`` and set ``agent_stop_requested`` instead so
    the generator exits cleanly and releases the session lock.
    """
    getter = getattr(event, "get_extra", None)
    state = getter(CORE_REPLY_CONTEXT_EXTRA) if callable(getter) else None
    if allow_stop_event and not _should_skip_stop_event_for_inflight_legacy_host(event, state):
        _stop_suppressed_event(event)
    else:
        setter = getattr(event, "set_extra", None)
        if callable(setter):
            try:
                setter("agent_stop_requested", True)
            except Exception:
                pass
    candidates = []
    if req is not None:
        candidates.append(req)
    if isinstance(state, dict):
        active_req = state.get("_active_provider_request")
        if active_req is not None:
            candidates.append(active_req)
    if runner is not None:
        runner_req = getattr(runner, "req", None)
        if runner_req is not None:
            candidates.append(runner_req)
    for request in candidates:
        if getattr(request, "conversation", None) is not None:
            try:
                request.conversation = None
            except Exception:
                pass


_MAX_ACTIVE_CORE_REPLY_EVENTS = 1024
_ACTIVE_CORE_REPLY_EVENTS: OrderedDict[tuple[str, str], list[tuple[Callable[[], Any], int]]] = OrderedDict()


def core_reply_recall_scope_key(target: Any) -> str | None:
    """Return a canonical route scope key shared by ScopeRef and MessageRecall."""
    if isinstance(target, str):
        stripped = target.strip()
        return stripped or None
    if target is None:
        return None
    installation_id = getattr(target, "installation_id", None)
    platform = getattr(target, "platform", None)
    bot_id = getattr(target, "bot_id", None)
    account_id = getattr(target, "account_id", None)
    kind = getattr(target, "kind", None)
    kind_value = getattr(kind, "value", kind)
    native_scope_id = getattr(target, "native_scope_id", None)
    if all(isinstance(v, str) and v for v in (
        installation_id, platform, bot_id, account_id, kind_value, native_scope_id
    )):
        return "|".join((
            installation_id, platform, bot_id, account_id, kind_value, native_scope_id
        ))
    return None


def _normalize_platform_message_id(value: Any) -> str | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, int):
        return str(value) if value != 0 else None
    if isinstance(value, str):
        stripped = value.strip()
        return stripped or None
    return None


def _active_reply_keys(event: Any, prepared: Any) -> tuple[tuple[str, str], ...]:
    scope_key = None
    if isinstance(prepared, Mapping):
        context = prepared.get("context")
        scope = getattr(context, "scope", None)
        scope_key = core_reply_recall_scope_key(scope) or core_reply_recall_scope_key(prepared.get("scope_key"))
    if scope_key is None:
        return ()
    message_ids: list[str] = []
    if isinstance(prepared, Mapping):
        for candidate in (
            prepared.get("event_id"),
            getattr(prepared.get("native_input"), "event_id", None),
        ):
            normalized = _normalize_platform_message_id(candidate)
            if normalized and normalized not in message_ids:
                message_ids.append(normalized)
        for key_name in ("surviving_event_ids", "merged_event_ids"):
            extra_ids = prepared.get(key_name)
            if isinstance(extra_ids, (list, tuple)):
                for candidate in extra_ids:
                    normalized = _normalize_platform_message_id(candidate)
                    if normalized and normalized not in message_ids:
                        message_ids.append(normalized)
    message_obj = getattr(event, "message_obj", None)
    raw = getattr(message_obj, "raw_message", None)
    raw_mid = raw.get("message_id") if isinstance(raw, Mapping) else getattr(raw, "message_id", None)
    for candidate in (raw_mid, getattr(message_obj, "message_id", None)):
        normalized = _normalize_platform_message_id(candidate)
        if normalized and normalized not in message_ids:
            message_ids.append(normalized)
    getter = getattr(event, "get_extra", None)
    if callable(getter):
        try:
            from .core_reply_followup_guard import GROUP_MULTITARGET_EXTRA
            mt_bundle = getter(GROUP_MULTITARGET_EXTRA)
            if isinstance(mt_bundle, Mapping):
                for slot in mt_bundle.get("slots") or ():
                    if not isinstance(slot, Mapping):
                        continue
                    for candidate in (
                        slot.get("quote_msg_id"),
                        *(slot.get("message_ids") or ()),
                    ):
                        normalized = _normalize_platform_message_id(candidate)
                        if normalized and normalized not in message_ids:
                            message_ids.append(normalized)
        except Exception:
            pass
    return tuple((scope_key, mid) for mid in message_ids)


def _prune_active_core_replies() -> None:
    empty_keys = []
    for key, entries in _ACTIVE_CORE_REPLY_EVENTS.items():
        live = [(ref, event_id) for ref, event_id in entries if ref() is not None]
        if live:
            entries[:] = live
        else:
            empty_keys.append(key)
    for key in empty_keys:
        _ACTIVE_CORE_REPLY_EVENTS.pop(key, None)
    while len(_ACTIVE_CORE_REPLY_EVENTS) > _MAX_ACTIVE_CORE_REPLY_EVENTS:
        _ACTIVE_CORE_REPLY_EVENTS.popitem(last=False)


def _remove_active_entry(key: tuple[str, str], event_id: int) -> None:
    entries = _ACTIVE_CORE_REPLY_EVENTS.get(key)
    if not entries:
        return
    entries[:] = [(ref, eid) for ref, eid in entries if eid != event_id and ref() is not None]
    if not entries:
        _ACTIVE_CORE_REPLY_EVENTS.pop(key, None)


def register_active_core_reply(event: Any, prepared: Any = None) -> tuple[tuple[str, str], ...]:
    """Track an in-flight core-reply event by (scope_key, platform_message_id)."""
    getter = getattr(event, "get_extra", None)
    state = getter(CORE_REPLY_CONTEXT_EXTRA) if callable(getter) else None
    if prepared is None and isinstance(state, dict):
        prepared = state.get("prepared")
    unregister_active_core_reply(event)
    keys = _active_reply_keys(event, prepared)
    if not keys:
        return ()
    _prune_active_core_replies()
    event_id = id(event)
    for key in keys:
        def _on_gc(_ref: Any, *, _k: tuple[str, str] = key, _eid: int = event_id) -> None:
            _remove_active_entry(_k, _eid)

        try:
            ref: Callable[[], Any] = weakref.ref(event, _on_gc)
        except TypeError:
            ref = lambda _ev=event: _ev
        entries = _ACTIVE_CORE_REPLY_EVENTS.get(key)
        if entries is None:
            entries = []
            _ACTIVE_CORE_REPLY_EVENTS[key] = entries
        else:
            _ACTIVE_CORE_REPLY_EVENTS.move_to_end(key)
        entries.append((ref, event_id))
    while len(_ACTIVE_CORE_REPLY_EVENTS) > _MAX_ACTIVE_CORE_REPLY_EVENTS:
        _ACTIVE_CORE_REPLY_EVENTS.popitem(last=False)
    if isinstance(state, dict):
        state["_active_recall_keys"] = keys
        try:
            task = asyncio.current_task()
        except RuntimeError:
            task = None
        if task is not None:
            def _cleanup_on_task_done(_task: Any) -> None:
                if callable(getattr(event, "get_extra", None)) and event.get_extra(CORE_REPLY_CONTEXT_EXTRA) is state:
                    pending_stickers = state.get("_deferred_sticker_tasks")
                    if isinstance(pending_stickers, set) and any(
                        t is not None and not t.done() for t in tuple(pending_stickers)
                    ):
                        state["_unregister_active_on_sticker_drain"] = True
                    else:
                        unregister_active_core_reply(event)
            state["_active_recall_task"] = task
            state["_active_recall_task_done"] = _cleanup_on_task_done
            task.add_done_callback(_cleanup_on_task_done)
    return keys


def unregister_active_core_reply(event: Any) -> int:
    """Remove an event from the active in-flight core-reply registry."""
    getter = getattr(event, "get_extra", None)
    state = getter(CORE_REPLY_CONTEXT_EXTRA) if callable(getter) else None
    removed = 0
    event_id = id(event)
    if isinstance(state, dict):
        old_task = state.pop("_active_recall_task", None)
        old_done = state.pop("_active_recall_task_done", None)
        if old_task is not None and old_done is not None:
            try:
                old_task.remove_done_callback(old_done)
            except Exception:
                pass
        keys = state.pop("_active_recall_keys", None) or ()
        for key in keys:
            before = len(_ACTIVE_CORE_REPLY_EVENTS.get(key, ()))
            _remove_active_entry(key, event_id)
            after = len(_ACTIVE_CORE_REPLY_EVENTS.get(key, ()))
            if before > after:
                removed += before - after
    return removed


def active_core_reply_count() -> int:
    """Return the number of currently tracked live in-flight core-reply events."""
    _prune_active_core_replies()
    seen: set[int] = set()
    for entries in _ACTIVE_CORE_REPLY_EVENTS.values():
        for ref, event_id in entries:
            if ref() is not None:
                seen.add(event_id)
    return len(seen)


def _should_silence_recalled_turn(state: Any, *, application: Any = None, now: Any = None) -> bool:
    if not isinstance(state, dict):
        return True
    app = application if application is not None else state.get("application")
    prepared = state.get("prepared")
    context = prepared.get("context") if isinstance(prepared, Mapping) else None
    reply_settings = getattr(app, "reply_settings", None)
    if reply_settings is None or context is None:
        return True
    try:
        observed_at = now() if callable(now) else (now if now is not None else app.tasks.now())
        captured = reply_settings.capture(context, observed_at)
        return bool(captured["settings"].get("recall_silence_enabled", True))
    except Exception:
        return True


def _cancel_runner_object(runner: Any, event: Any) -> bool:
    if runner is None:
        return False
    suppress_recalled_turn_history(event, runner=runner)
    for attr in ("request_stop", "abort", "cancel"):
        hook = getattr(runner, attr, None)
        if callable(hook):
            try:
                hook()
                return True
            except Exception:
                pass
    return False


def _invoke_event_runner_abort(event: Any) -> bool:
    """Best-effort immediate stop signal on any live runner attached to *event*."""
    invoked = False
    try:
        from astrbot.core.utils.active_event_registry import active_event_registry
        stop_signal = getattr(active_event_registry, "get_background_stop_signal", None)
        try:
            if callable(stop_signal):
                stop_signal(event).set()
        except Exception:
            pass
        callbacks = getattr(active_event_registry, "_agent_stop_callbacks", None)
        registered = callbacks.get(event) if isinstance(callbacks, Mapping) else None
        if callable(registered):
            registered()
            invoked = True
        elif registered is not None:
            for callback in tuple(registered):
                if callable(callback):
                    try:
                        callback()
                        invoked = True
                    except Exception:
                        pass
    except Exception:
        pass

    try:
        from .astrbot_compat import find_active_runners_for_event
        for runner in find_active_runners_for_event(event):
            if _cancel_runner_object(runner, event):
                invoked = True
    except Exception:
        pass

    getter = getattr(event, "get_extra", None)
    if callable(getter):
        for extra_key in ("_companion_v2_core_tool_dispatch", "_companion_v2_core_turn_gate"):
            try:
                extra = getter(extra_key)
                if isinstance(extra, Mapping) and extra.get("runner") is not None:
                    if _cancel_runner_object(extra.get("runner"), event):
                        invoked = True
            except Exception:
                pass
        for extra_key in ("agent_runner", "_agent_runner"):
            try:
                runner = getter(extra_key)
                if runner is not None and _cancel_runner_object(runner, event):
                    invoked = True
            except Exception:
                pass
        for hook_key in ("agent_stop_callback", "_agent_stop_callback", "cancel_agent", "abort_agent"):
            try:
                hook = getter(hook_key)
                if callable(hook):
                    hook()
                    invoked = True
            except Exception:
                pass

    for attr in ("cancel_agent", "abort_agent", "request_agent_stop"):
        hook = getattr(event, attr, None)
        if callable(hook):
            try:
                hook()
                invoked = True
            except Exception:
                pass
    return invoked


abort_core_reply_runner = _invoke_event_runner_abort


def _scope_matches_umo(scope_or_key: Any, umo: str) -> bool:
    if not scope_or_key or not umo:
        return False
    if isinstance(scope_or_key, str):
        raw = scope_or_key.strip()
        if raw == umo:
            return True
        parts = raw.split("|")
        if len(parts) == 6:
            _inst, _plat, _bot, _acct, kind_val, native_scope = parts
            if native_scope and umo.endswith(f":{native_scope}"):
                if kind_val == "group" and "GroupMessage" in umo:
                    return True
                if kind_val == "private" and "FriendMessage" in umo:
                    return True
                if "GroupMessage" not in umo and "FriendMessage" not in umo:
                    return True
        return False
    native_scope = str(getattr(scope_or_key, "native_scope_id", "") or "").strip()
    kind = getattr(scope_or_key, "kind", None)
    kind_val = str(getattr(kind, "value", kind) or "").strip()
    if native_scope and umo.endswith(f":{native_scope}"):
        if kind_val == "group" and "GroupMessage" in umo:
            return True
        if kind_val == "private" and "FriendMessage" in umo:
            return True
        if not kind_val:
            return True
    return False


def _revoke_host_pending_steer(
    scope_or_key: Any,
    normalized_mid: str,
    *,
    astrbot_context: Any = None,
) -> int:
    """Invoke AstrBot's duck-typed steer revocation hooks on live turns/runners for this scope."""
    revoked = 0
    seen_targets: set[int] = set()
    revoked_umos: set[str] = set()
    contexts: list[Any] = []
    if astrbot_context is not None:
        contexts.append(astrbot_context)
    try:
        from .core_reply_followup_guard import active_followup_guard_host_contexts
        for ctx in active_followup_guard_host_contexts():
            if ctx not in contexts:
                contexts.append(ctx)
    except Exception:
        pass
    if not contexts:
        contexts.append(None)

    try:
        from .astrbot_compat import active_host_runners, active_host_turns
    except Exception:
        return 0

    def _try_revoke(target: Any, method_names: tuple[str, ...]) -> bool:
        nonlocal revoked
        if target is None or id(target) in seen_targets:
            return False
        seen_targets.add(id(target))
        for method_name in method_names:
            hook = getattr(target, method_name, None)
            if not callable(hook):
                continue
            try:
                result = hook(normalized_mid)
            except Exception:
                continue
            if result:
                revoked += int(result) if type(result) is int else 1
                logger.info(
                    "[CompanionV2] 检测到撤回，已撤销宿主在途待处理追发 message_id=%s hook=%s",
                    normalized_mid, method_name,
                )
                return True
            return False
        return False

    # Priority 1: AstrBot 4.30+ AgentTurn objects directly (cleans NativeAgentSession._steering + receipt).
    for ctx in contexts:
        try:
            turns = active_host_turns(ctx)
        except Exception:
            turns = {}
        for umo, turn in turns.items():
            if not _scope_matches_umo(scope_or_key, str(umo)):
                continue
            if _try_revoke(turn, ("discard_pending_steer", "revoke_steer")):
                revoked_umos.add(str(umo))
                session_runner = getattr(getattr(turn, "session", None), "_runner", None)
                if session_runner is not None:
                    seen_targets.add(id(session_runner))

    # Priority 2: Fallback to active runners view (supports direct ToolLoopAgentRunner or legacy runners).
    for ctx in contexts:
        try:
            runners = active_host_runners(ctx)
        except Exception:
            runners = None
        if not isinstance(runners, Mapping):
            continue
        for umo in tuple(runners.keys()):
            umo_str = str(umo)
            if umo_str in revoked_umos or not _scope_matches_umo(scope_or_key, umo_str):
                continue
            try:
                runner = runners.get(umo)
            except Exception:
                continue
            if _try_revoke(runner, ("discard_pending_steer", "revoke_steer", "discard_pending_follow_up")):
                revoked_umos.add(umo_str)
    return revoked


def abort_active_core_reply(
    scope_or_key: Any,
    message_id: Any,
    *,
    application: Any = None,
    now: Any = None,
    astrbot_context: Any = None,
) -> int:
    """Immediately abort active core-reply turns, evict queued inbox entries, and revoke host steers."""
    scope_key = core_reply_recall_scope_key(scope_or_key)
    normalized_mid = _normalize_platform_message_id(message_id)
    if not scope_key or not normalized_mid:
        return 0
    _prune_active_core_replies()
    entries = list(_ACTIVE_CORE_REPLY_EVENTS.get((scope_key, normalized_mid), ()))
    aborted = 0
    silence_blocked_by_settings = False
    seen_ids: set[int] = set()
    for ref, event_id in entries:
        if event_id in seen_ids:
            continue
        event = ref()
        if event is None:
            continue
        seen_ids.add(event_id)
        getter = getattr(event, "get_extra", None)
        state = getter(CORE_REPLY_CONTEXT_EXTRA) if callable(getter) else None
        if not _should_silence_recalled_turn(state, application=application, now=now):
            silence_blocked_by_settings = True
            continue
        survivor_check = state.get("has_surviving_followups") if isinstance(state, dict) else None
        if callable(survivor_check):
            try:
                if survivor_check(event, normalized_mid):
                    continue
            except Exception:
                pass
        try:
            from .core_reply_followup_guard import GROUP_MULTITARGET_EXTRA
            mt_bundle = getter(GROUP_MULTITARGET_EXTRA) if callable(getter) else None
            if isinstance(mt_bundle, Mapping) and mt_bundle.get("slots"):
                mt_matched = False
                for slot in mt_bundle.get("slots") or ():
                    if not isinstance(slot, dict):
                        continue
                    slot_mids = tuple(slot.get("message_ids") or ())
                    if normalized_mid == slot.get("quote_msg_id") or normalized_mid in slot_mids:
                        if not slot.get("recalled"):
                            slot["recalled"] = True
                            mt_matched = True
                if any(isinstance(s, Mapping) and not s.get("recalled") for s in (mt_bundle.get("slots") or ())):
                    if mt_matched:
                        aborted += 1
                    continue
        except Exception:
            pass
        if isinstance(state, dict):
            state["recall_aborted"] = True
            state["silent_suppressed"] = True
            cancel_deferred_sticker_tasks(state)
        on_recall_abort = state.get("on_recall_abort") if isinstance(state, dict) else None
        if callable(on_recall_abort):
            try:
                on_recall_abort(event)
            except Exception:
                pass
        setter = getattr(event, "set_extra", None)
        if callable(setter):
            try:
                setter("agent_stop_requested", True)
            except Exception:
                pass
        _clear_suppressed_result_chain(event)
        suppress_recalled_turn_history(event)
        _invoke_event_runner_abort(event)
        finish_core_reply_presence(event, force=True)
        aborted += 1
        event_ref = (state.get("prepared") or {}).get("event_ref") if isinstance(state, dict) and isinstance(state.get("prepared"), Mapping) else None
        logger.info("[CompanionV2] 检测到撤回，已立即中止进行中的核心回复 event_ref=%s message_id=%s",
                    event_ref, normalized_mid)

    if not silence_blocked_by_settings:
        try:
            from .core_reply_followup_guard import evict_recalled_followup_waiters
            evicted = evict_recalled_followup_waiters(scope_or_key, normalized_mid)
            if evicted:
                aborted += evicted
        except Exception:
            pass
        try:
            from .qq_emoji_react import recent_group_message_registry
            recent_group_message_registry().evict_message(normalized_mid)
        except Exception:
            pass
        aborted += _revoke_host_pending_steer(
            scope_or_key,
            normalized_mid,
            astrbot_context=astrbot_context,
        )
    return aborted


Authorize = Callable[[Any], Awaitable[Any]]
OnDenied = Callable[[Any, BaseException], Awaitable[Any] | Any]
OnSent = Callable[[Any, str], Any]
OnDelivery = Callable[[str], Any]
PrepareSend = Callable[[Any, Any, Callable[..., Awaitable[Any]], int, int], Awaitable[Any] | Any]


def _require_authorization_result(result: Any) -> None:
    if not isinstance(result, Outcome):
        raise TypeError("core reply authorization must return an Outcome")
    require(result)


def _adopt_reloaded_owner(event: Any) -> bool:
    """Hand off an in-flight core reply to a newly activated plugin instance after hot reload."""
    getter = getattr(event, "get_extra", None)
    state = getter(CORE_REPLY_CONTEXT_EXTRA) if callable(getter) else None
    if not isinstance(state, dict):
        return False
    if state.get("send_unknown") or state.get("recall_aborted"):
        return False
    context = state.get("astrbot_context")
    star_getter = getattr(context, "get_registered_star", None)
    if not callable(star_getter):
        return False
    try:
        metadata = star_getter(_COMPANION_PLUGIN_NAME)
        if metadata is None or not getattr(metadata, "activated", True):
            return False
        plugin = getattr(metadata, "star_cls", None)
        if plugin is None:
            return False
        staging = getattr(plugin, "staging", None)
        if getattr(staging, "_terminated", False):
            return False
        owner_token = getattr(plugin, "_core_reply_owner_token", None)
        adopt = getattr(plugin, "_adopt_core_reply_delivery", None)
        if not callable(owner_token) or not callable(adopt):
            return False
        if owner_token() is state.get("owner"):
            return False
        return bool(adopt(event))
    except Exception:
        logger.warning("[CompanionV2] 热重载后自动接管在途核心回复失败", exc_info=True)
        return False


def assert_core_reply_connection(event: Any) -> None:
    """Keep a native turn on the account connection it was admitted with."""
    _adopt_reloaded_owner(event)
    state = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
    guard = state.get("assert_connection_current") if isinstance(state, dict) else None
    if guard is not None:
        guard()


def _cancel_connection_watcher(state: dict) -> None:
    """Stop any watcher a previous plugin instance left attached to this turn."""
    old_task = state.pop("_connection_owner_task", None)
    old_done = state.pop("_connection_owner_done", None)
    if old_task is not None and old_done is not None:
        try:
            old_task.remove_done_callback(old_done)
        except (ValueError, RuntimeError):
            pass
    previous = state.pop("_connection_waiter", None)
    if previous is not None:
        previous.cancel()
    state.pop("_connection_prepared", None)


def watch_core_reply_connection(event: Any) -> None:
    """Cancel only this turn when its admitted account connection is replaced."""
    state = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
    waiter = state.get("wait_connection_changed") if isinstance(state, dict) else None
    if not isinstance(state, dict):
        return
    if waiter is None:
        # A reloaded owner refused to keep watching (for example an
        # irreversible rebind denial).  A watcher installed by the previous
        # instance must never cancel this turn behind authorize_delivery.
        _cancel_connection_watcher(state)
        state["wait_connection_changed"] = None
        return
    task = asyncio.current_task()
    if task is None or (state.get("_connection_owner_task") is task
                        and state.get("_connection_prepared") is state["prepared"]):
        return
    _cancel_connection_watcher(state)
    prepared = state["prepared"]

    async def changed():
        try:
            await waiter()
        except BaseException as error:
            # A reload can leave a previous instance's ``TaskError`` class object
            # here.  Recognised or not, it reports the same fact as a normal
            # return: the admitted connection is gone.  The turn is cancelled
            # below, exactly like any other connection change; anything that is
            # not a TaskError is a real bug and must surface instead of hiding
            # behind a quiet cancel.
            if not is_task_error(error):
                raise
            # A recognised TaskError deliberately falls through: the watcher ends
            # here without re-raising, and the turn is cancelled once below.
        if (event.get_extra(CORE_REPLY_CONTEXT_EXTRA) is state
                and state.get("prepared") is prepared and not task.done()):
            task.cancel()

    worker = asyncio.create_task(changed(), name="companion:core-account-connection")

    def finished(_):
        worker.cancel()
        if state.get("_connection_waiter") is worker:
            state.pop("_connection_waiter", None)
            state.pop("_connection_owner_task", None)
            state.pop("_connection_owner_done", None)
            state.pop("_connection_prepared", None)

    state.update(_connection_waiter=worker, _connection_owner_task=task,
                 _connection_owner_done=finished, _connection_prepared=prepared)
    task.add_done_callback(finished)


def restore_core_reply_prepared(prepared: Mapping) -> Mapping:
    """Reconstruct captured values after reload without choosing new settings."""
    from companion_v2.conversation.voice_reply import VoiceReplyPolicy

    restored = {}
    context = prepared.get("context")
    if is_dataclass(context) and not isinstance(context, TaskContext):
        current = TaskContext.restore(json.loads(encode(context)))
        if current.key != context.key:
            raise TaskError("core_reply_context_changed", "reload changed the captured reply context")
        restored["context"] = current
    for name in ("voice_reply_policy", "configured_voice_reply_policy"):
        policy = prepared.get(name)
        if is_dataclass(policy) and not isinstance(policy, VoiceReplyPolicy):
            restored[name] = VoiceReplyPolicy(**json.loads(encode(policy)))
    return {**prepared, **restored} if restored else prepared


def is_core_sendable_message(message: Any) -> bool:
    """Distinguish reply content from empty streams and agent metadata."""
    if isinstance(message, str):
        return bool(message.strip())
    if getattr(message, "type", None) in {"tool_call", "tool_result", "agent_stats", "reasoning", "break"}:
        return False
    chain = getattr(message, "chain", None)
    if isinstance(chain, (list, tuple)):
        return any(bool(getattr(component, "text", "").strip())
                   if isinstance(getattr(component, "text", None), str) else True
                   for component in chain)
    return bool(_plain_text(message).strip())


def _plain_text(message: Any) -> str:
    if isinstance(message, str):
        return message
    if getattr(message, "type", None) in {"tool_call", "tool_result", "agent_stats", "reasoning", "break"}:
        return ""
    getter = getattr(message, "get_plain_text", None)
    return getter() if callable(getter) else ""


def sent_core_text(message: Any) -> str:
    """Observe the spoken text of native TTS as well as delivered plain text."""
    text = _plain_text(message)
    chain = getattr(message, "chain", ())
    spoken = [text for component in chain
              if getattr(getattr(component, "type", None), "name", None) == "Record"
              for text in (getattr(component, "_companion_v2_spoken_text", None),
                           getattr(component, "text", None))
              if isinstance(text, str) and text.strip()][:1]
    # Native dual output includes the same body as Plain and Record. Keep one
    # observation for it, while retaining genuinely additional spoken content.
    for body in dict.fromkeys(spoken):
        if body.strip() not in text:
            text = text + ("\n" if text else "") + body
    return text


def is_core_reply_stream(event: Any) -> bool:
    get_result = getattr(event, "get_result", None)
    result = get_result() if callable(get_result) else None
    return getattr(getattr(result, "result_content_type", None), "name", None) == "STREAMING_RESULT"


def _is_core_reply_result(event: Any) -> bool:
    getter = getattr(event, "get_result", None)
    if not callable(getter):
        return True
    result = getter()
    if getattr(getattr(result, "result_content_type", None), "name", None) in {"LLM_RESULT", "STREAMING_RESULT"}:
        return True
    check = getattr(result, "is_llm_result", None)
    return bool(check()) if callable(check) else False


def _watch_delivery_turn_end(event: Any, state: dict) -> None:
    """Drop this turn's send net when the task that owns the reply finishes.

    The net is bound to the turn identity, so a leftover one can never be read by
    a later turn; removing it anyway keeps the event's reply state from keeping a
    body after the turn it belonged to is over.  Without a running task (a plain
    synchronous host call) there is nothing to watch and the identity alone still
    protects the next turn.
    """
    try:
        task = asyncio.current_task()
    except RuntimeError:
        return
    if task is None:
        return
    old_task, old_callback = state.pop("_delivery_net_task", None), state.pop(
        "_delivery_net_task_done", None)
    if old_task is not None and old_callback is not None:
        old_task.remove_done_callback(old_callback)

    def delivery_net_done(_task):
        from .core_reply_reaction_delivery import cancel_core_reaction_prefetch
        from .core_reply_voice import cancel_pending_core_voice_segment_prefetch
        cancel_pending_core_voice_segment_prefetch(state)
        cancel_core_reaction_prefetch(state)
        if event.get_extra(CORE_REPLY_CONTEXT_EXTRA) is state:
            from .core_reply_idempotency import finish_core_reply_delivery_turn
            finish_core_reply_delivery_turn(event)

    state["_delivery_net_task"], state["_delivery_net_task_done"] = task, delivery_net_done
    task.add_done_callback(delivery_net_done)


def _message_has_media(message: Any) -> bool:
    """True when message carries any Image/Record/Video/File component (never drop paid media on text_only)."""
    chain = getattr(message, "chain", None)
    if not isinstance(chain, (list, tuple)):
        return False
    for component in chain:
        ctype = getattr(getattr(component, "type", None), "name", None)
        if ctype in {"Image", "Record", "Video", "File"}:
            return True
        cls_name = type(component).__name__
        if cls_name in {"Image", "Record", "Video", "File"}:
            return True
    return False


def _private_interrupt_mode(state: Mapping) -> str:
    prepared = state.get("prepared") if isinstance(state, Mapping) else None
    if isinstance(prepared, Mapping):
        for candidate in (
            prepared.get("private_interrupt_mode"),
            (prepared.get("presentation_settings") or {}).get("private_interrupt_mode")
            if isinstance(prepared.get("presentation_settings"), Mapping)
            else None,
            (prepared.get("segmentation_settings") or {}).get("private_interrupt_mode")
            if isinstance(prepared.get("segmentation_settings"), Mapping)
            else None,
        ):
            if candidate in {"text_only", "off", "all"}:
                return candidate
    return "text_only"


def private_reply_interrupt_pending(state, *, has_media: bool = False) -> bool:
    mode = _private_interrupt_mode(state)
    if mode == "off":
        return False
    if mode == "text_only" and has_media:
        return False
    signal = state.get("_private_input_signal")
    return signal is not None and signal.is_set()


def private_reply_interrupted(state, *, has_media: bool = False):
    if not private_reply_interrupt_pending(state, has_media=has_media):
        return False
    if not state.get("reply_interrupted"):
        state["reply_interrupted"] = True
        logger.info("[CompanionV2] 新私聊消息中断未发送的回复分段 event_ref=%s confirmed=%s mode=%s",
                    state["prepared"].get("event_ref"), state["send_returns"], _private_interrupt_mode(state))
        _keep_confirmed_reply_history(state)
    return True


def track_private_reply_history(event, run_context, response):
    """Remember the exact final assistant message before AstrBot sends it."""
    state = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
    prepared = state.get("prepared") if isinstance(state, dict) else None
    original = getattr(response, "completion_text", None)
    messages = getattr(run_context, "messages", None)
    if not (isinstance(prepared, Mapping) and prepared.get("channel") == "private"
            and original and messages and getattr(response, "role", None) == "assistant"):
        return
    message = messages[-1]
    if getattr(message, "role", None) != "assistant" or getattr(message, "tool_calls", None):
        return
    confirmed = state.get("_confirmed_reply_texts") or ()
    already_interrupted = state.get("reply_interrupted")
    start_index = 0 if already_interrupted else len(confirmed)
    state["_private_reply_history"] = message, response, original, start_index
    if already_interrupted:
        _keep_confirmed_reply_history(state)


def _keep_confirmed_reply_history(state):
    record = state.pop("_private_reply_history", None)
    if record is None:
        return
    message, response, original, start_index = record
    confirmed = "\n".join((state.get("_confirmed_reply_texts") or ())[start_index:])
    body = message.content
    if body == original:
        message.content = confirmed
    elif isinstance(body, list):
        from astrbot.core.agent.message import TextPart

        if "".join(part.text for part in body if isinstance(part, TextPart)) != original:
            return
        message.content = [part for part in body if not isinstance(part, TextPart)]
        if confirmed:
            message.content.append(TextPart(text=confirmed))
    else:
        return
    if response.completion_text == original:
        response.completion_text = confirmed


def prepare_core_reply_event(
    event: Any,
    prepared: Any,
    *,
    authorize: Authorize,
    on_denied: OnDenied | None = None,
    on_sent: OnSent | None = None,
    on_delivery: OnDelivery | None = None,
    on_reply_end: Callable[[], Any] | None = None,
    on_recall_abort: Callable[[Any], Any] | None = None,
    has_surviving_followups: Callable[[Any, str], bool] | None = None,
    prepare_send: PrepareSend | None = None,
    voice_runtime_resolver: Callable[[], Mapping[str, Any]] | None = None,
    media_submit: Callable | None = None,
    owner: Any = None,
    application: Any = None,
    astrbot_context: Any = None,
    assert_connection_current: Callable[[], Any] | None = None,
    wait_connection_changed: Callable[[], Awaitable[Any]] | None = None,
) -> None:
    """Attach reply authorization and guard final delivery on this event."""
    from .protocol_floor_guard import restore_unmanaged_protocol_floor
    restore_unmanaged_protocol_floor(event)
    state = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
    if not isinstance(state, dict) or "_original_send" not in state:
        state = {
            "_original_send": event.send,
            "_original_send_streaming": getattr(event, "send_streaming", None),
        }

        async def authorize_delivery(*, notify_denial: bool = True) -> None:
            try:
                assert_core_reply_connection(event)
                result = await state["authorize"](state["prepared"])
                # Retained wrappers outlive their module during hot reload.
                # Check the current owner's Outcome class, just as we call
                # that owner's authorization callback through this state.
                state["_require_authorization_result"](result)
            except BaseException as error:
                if not notify_denial:
                    raise
                callback = state.get("on_denied")
                if not state.get("denial_notified"):
                    state["denial_notified"] = True
                    if callback is not None:
                        try:
                            callback_result = callback(state["prepared"], error)
                            if isawaitable(callback_result):
                                await callback_result
                        except BaseException:
                            pass
                notify_delivery("denied")
                raise

        state["_authorize_media_prefetch"] = lambda: authorize_delivery(notify_denial=False)

        async def authorized_send(message: Any, *args: Any, **kwargs: Any) -> Any:
            active_req = state.get("_active_provider_request")
            try:
                return await guarded_send(message, *args, **kwargs)
            except BaseException as error:
                finish_core_reply_presence(event, force=True)
                if _is_silent_send_denial(error):
                    state["silent_suppressed"] = True
                    _clear_suppressed_result_chain(event)
                    suppress_recalled_turn_history(event, req=active_req)
                    return None
                if state.get("denial_notified"):
                    suppress_recalled_turn_history(event, req=active_req)
                raise

        def arm_private_reply_interrupt() -> None:
            if "_private_input_signal" in state:
                return
            prepared = state["prepared"]
            runtime = getattr(state.get("application"), "runtime", None)
            if runtime is None or not isinstance(prepared, Mapping) or prepared.get("channel") != "private":
                return
            scope = getattr(prepared.get("context"), "scope", None)
            if scope is not None:
                from companion_v2.conversation.native_turns import watch_private_window_input

                state["_private_input_signal"] = watch_private_window_input(runtime, scope)

        # Preserve the bound SDK method for OneBot message ID capture.
        if getattr(getattr(event, "platform_meta", None), "name", None) == "discord":
            from .core_reply_media_delivery import send_discord_core_reply

            async def send_wire(message, *args, **kwargs):
                return await send_discord_core_reply(event, state, message)
        else:
            send_wire = state["_original_send"]

        def _is_qq_platform() -> bool:
            platform_getter = getattr(event, "get_platform_name", None)
            return callable(platform_getter) and platform_getter() in _QQ_PACE_PLATFORMS

        async def _pace_qq_send(*, current_has_record: bool) -> None:
            if not _is_qq_platform() or QQ_RECORD_PART_PACE_SECONDS <= 0:
                return
            last_at = state.get("_qq_last_send_monotonic")
            last_had_record = bool(state.get("_qq_last_send_had_record", False))
            if last_at is None or not (last_had_record or current_has_record):
                return
            remaining = QQ_RECORD_PART_PACE_SECONDS - (time.monotonic() - last_at)
            if remaining > 0:
                await asyncio.sleep(remaining)

        def _observe_outbound_images(*messages: Any) -> None:
            try:
                from .core_reply_media import record_outbound_bot_images
                seen: set[int] = set()
                for msg in messages:
                    if msg is None or id(msg) in seen:
                        continue
                    seen.add(id(msg))
                    record_outbound_bot_images(event, msg, state=state)
            except Exception:
                pass

        def _record_qq_send(_result=None, *, had_record: bool = False) -> None:
            if _is_qq_platform():
                state["_qq_last_send_monotonic"] = time.monotonic()
                state["_qq_last_send_had_record"] = had_record

        async def deliver_deferred_reaction(*args: Any, **kwargs: Any) -> tuple[bool, Any]:
            """Retrieve and deliver an optional separate-after reaction sticker."""
            from .core_reply_reaction_delivery import (
                cancel_core_reaction_prefetch,
                prepare_deferred_core_reaction_image,
            )
            signal = state.get("_private_input_signal")
            if signal is not None and signal.is_set():
                cancel_core_reaction_prefetch(state)
                return False, None
            from astrbot.core.message.components import Record
            from .core_reply_media_delivery import native_wire_message
            from .core_reply_voice import release_pending_voice_claim
            from .core_reply_idempotency import record_core_reply_delivery
            attachment = await prepare_deferred_core_reaction_image(
                event, authorize=authorize_delivery)
            if attachment is None:
                return False, None
            part = attachment
            attachment_has_record = any(
                isinstance(component, Record) for component in getattr(part, "chain", ())
            )
            await _pace_qq_send(current_has_record=attachment_has_record)
            try:
                await authorize_delivery()
                wire = await native_wire_message(event, part)
                assert_core_reply_connection(event)
            except BaseException:
                release_pending_voice_claim(event)
                raise
            if ((signal is not None and signal.is_set())
                    or private_reply_interrupted(state, has_media=True)):
                release_pending_voice_claim(event)
                return False, None
            arm_private_reply_interrupt()
            state["send_attempts"] += 1
            notify_delivery("started", part=wire)
            from .core_reply_behavior import observe_core_behavior_delivery
            observe_core_behavior_delivery(event, part, "started")
            try:
                send_result = await send_wire(wire, *args, **kwargs)
            except BaseException as error:
                if is_definite_platform_rejection(error):
                    release_pending_voice_claim(event)
                    state["send_failed"] += 1
                    notify_delivery("failed")
                    observe_core_behavior_delivery(event, part, "failed")
                    raise
                ambiguous_code = extract_ambiguous_onebot_send_code(error)
                if ambiguous_code is not None:
                    state["send_ambiguous_ack"] = state.get("send_ambiguous_ack", 0) + 1
                    notify_part("unknown", continuing=True, ambiguous=True)
                    observe_core_behavior_delivery(event, part, "unknown")
                    logger.warning(
                        "[CompanionV2] 延迟表情发送返回模糊回执，不重发当前项并结束本次附带发送 "
                        "code=%s event_ref=%s",
                        ambiguous_code,
                        str(state.get("prepared", {}).get("event_ref") or "unknown"),
                    )
                    _record_qq_send(had_record=attachment_has_record)
                    return False, None
                state["send_unknown"] += 1
                notify_part("unknown")
                observe_core_behavior_delivery(event, part, "unknown")
                raise
            if send_result is False:
                release_pending_voice_claim(event)
                state["send_failed"] += 1
                notify_part("failed")
                observe_core_behavior_delivery(event, part, "failed")
                raise TaskError("core_reply_platform_unavailable", "the platform did not accept this reply")
            _record_qq_send(had_record=attachment_has_record)
            _observe_outbound_images(wire, part)
            state["send_returns"] += 1
            record_core_reply_delivery(event, part)
            notify_part("returned", result=send_result, part=part)
            observe_core_behavior_delivery(event, part, "returned")
            try:
                from .core_reply_reaction_delivery import observe_core_reaction_returned
                observe_core_reaction_returned(event, part, submit=state.get("media_submit"))
            except Exception:
                pass
            return True, send_result

        def _resolve_deferred_voice_quote_id(explicit_quote_id: str = "") -> str:
            prepared_ctx = state.get("prepared")
            if not isinstance(prepared_ctx, Mapping) or prepared_ctx.get("channel") != "group":
                return ""
            outbound_cfg = prepared_ctx.get("outbound_settings")
            if not isinstance(outbound_cfg, Mapping):
                return ""
            if (not outbound_cfg.get("reply_quote_enabled", False)
                    or not outbound_cfg.get("reply_quote_group_enabled", True)):
                return ""
            explicit = str(explicit_quote_id or "").strip()
            if explicit:
                return explicit
            if state.get("_behavior_plan"):
                return ""
            return str(prepared_ctx.get("event_id") or "").strip()

        async def _send_deferred_media_chain(
            chain: Any,
            *,
            is_voice: bool = False,
            is_reaction: bool = False,
            quote_msg_id: str = "",
        ) -> bool:
            from astrbot.core.message.components import Record, Reply
            from astrbot.core.message.message_event_result import MessageChain
            from .core_reply_behavior import observe_core_behavior_delivery
            from .core_reply_idempotency import record_core_reply_delivery
            from .core_reply_media_delivery import (
                is_optional_singing_message,
                native_reply_messages,
                native_wire_message,
            )
            from .core_reply_voice import commit_pending_voice_claim, release_pending_voice_claim

            if chain is None:
                if is_voice:
                    release_pending_voice_claim(event)
                return False
            if is_voice or (is_reaction and quote_msg_id):
                anchor_id = _resolve_deferred_voice_quote_id(quote_msg_id)
                raw_items = getattr(chain, "chain", None)
                if (anchor_id and isinstance(raw_items, (list, tuple))
                        and not any(isinstance(item, Reply) for item in raw_items)):
                    derive = getattr(chain, "derive", None)
                    anchored = [Reply(id=anchor_id), *raw_items]
                    chain = derive(anchored) if callable(derive) else MessageChain(chain=anchored)
            parts = native_reply_messages(event, chain)
            progressed_any = False
            voice_claim_committed = False
            for part in parts:
                if state.get("silent_suppressed") or state.get("recall_aborted"):
                    if is_voice and not voice_claim_committed:
                        release_pending_voice_claim(event)
                    return progressed_any
                if private_reply_interrupted(state, has_media=True):
                    if is_voice and not voice_claim_committed:
                        release_pending_voice_claim(event)
                    return progressed_any
                current_has_record = any(
                    isinstance(component, Record) for component in getattr(part, "chain", ())
                )
                try:
                    await _pace_qq_send(current_has_record=current_has_record)
                    await authorize_delivery()
                    wire = await native_wire_message(event, part)
                    assert_core_reply_connection(event)
                except BaseException:
                    if is_voice and not voice_claim_committed:
                        release_pending_voice_claim(event)
                    raise
                if (is_core_reply_turn_discarded(event) or private_reply_interrupted(state, has_media=True)
                        or (callable(state.get("invalidated")) and state["invalidated"]())):
                    if is_voice and not voice_claim_committed:
                        release_pending_voice_claim(event)
                    return progressed_any
                state["send_attempts"] += 1
                notify_part("started", part=wire)
                observe_core_behavior_delivery(event, part, "started")
                try:
                    if current_has_record:
                        from .core_reply_voice import send_voice_part_with_highway_retry

                        def _can_retry_deferred_voice() -> bool:
                            return not (
                                state.get("silent_suppressed")
                                or state.get("recall_aborted")
                                or state.get("send_unknown")
                                or is_core_reply_turn_discarded(event)
                                or private_reply_interrupted(state, has_media=True)
                                or (callable(state.get("invalidated")) and state["invalidated"]())
                            )

                        send_result = await send_voice_part_with_highway_retry(
                            lambda: send_wire(wire),
                            can_retry=_can_retry_deferred_voice,
                            before_retry=lambda: assert_core_reply_connection(event),
                            event_ref=str(state.get("prepared", {}).get("event_ref") or "unknown"),
                        )
                    else:
                        send_result = await send_wire(wire)
                except BaseException as error:
                    if is_definite_platform_rejection(error):
                        if is_voice and not voice_claim_committed:
                            release_pending_voice_claim(event)
                        state["send_failed"] += 1
                        notify_part("failed")
                        observe_core_behavior_delivery(event, part, "failed")
                        raise
                    ambiguous_code = extract_ambiguous_onebot_send_code(error)
                    if ambiguous_code is not None:
                        state["send_ambiguous_ack"] = state.get("send_ambiguous_ack", 0) + 1
                        notify_part("unknown", continuing=True, ambiguous=True)
                        observe_core_behavior_delivery(event, part, "unknown")
                        logger.warning(
                            "[CompanionV2] 延迟媒体发送返回模糊回执，不重发当前项并继续后续发送 "
                            "code=%s has_record=%s event_ref=%s",
                            ambiguous_code,
                            current_has_record,
                            str(state.get("prepared", {}).get("event_ref") or "unknown"),
                        )
                        if is_voice and not voice_claim_committed:
                            commit_pending_voice_claim(event)
                            voice_claim_committed = True
                        progressed_any = True
                        _record_qq_send(had_record=current_has_record)
                        continue
                    state["send_unknown"] += 1
                    notify_part("unknown")
                    observe_core_behavior_delivery(event, part, "unknown")
                    raise
                if send_result is False:
                    if is_voice and not voice_claim_committed:
                        release_pending_voice_claim(event)
                    if is_optional_singing_message(part):
                        record_receipt("failed")
                        observe_core_behavior_delivery(event, part, "failed")
                        break
                    state["send_failed"] += 1
                    notify_part("failed")
                    observe_core_behavior_delivery(event, part, "failed")
                    return progressed_any
                progressed_any = True
                _record_qq_send(had_record=current_has_record)
                if not current_has_record:
                    _observe_outbound_images(wire, part)
                state["send_returns"] += 1
                record_core_reply_delivery(event, part)
                if current_has_record:
                    commit_pending_voice_claim(event)
                    voice_claim_committed = True
                notify_part("returned", result=send_result, part=part)
                observe_core_behavior_delivery(event, part, "returned")
                if is_reaction:
                    try:
                        from .core_reply_reaction_delivery import observe_core_reaction_returned
                        observe_core_reaction_returned(event, part, submit=state.get("media_submit"))
                    except Exception:
                        pass
            if is_voice and not voice_claim_committed:
                release_pending_voice_claim(event)
            return progressed_any

        async def deliver_post_text_media(
            *,
            voice_spec: dict[str, Any] | None = None,
            deliver_reaction: bool = False,
        ) -> None:
            """Synthesize and deliver optional whole-reply voice and reaction sticker in order."""
            if state.get("silent_suppressed") or state.get("recall_aborted"):
                return
            if private_reply_interrupted(state, has_media=True):
                return
            from astrbot.core.message.components import Plain, Reply
            from astrbot.core.message.message_event_result import MessageChain
            from companion_v2.conversation.voice_markup import visible_speech
            from companion_v2.conversation.voice_reply import VoiceIntentTier
            from . import core_reply_voice as voice_mod
            from .core_reply_reaction_delivery import prepare_deferred_core_reaction_image
            from .core_reply_voice import (
                build_voice_failure_feedback_text,
                prepare_deferred_whole_voice_stream,
                release_pending_voice_claim,
                resolve_group_drift_bridge_text,
                resolve_voice_intent_tier,
                stream_deferred_whole_voice,
            )

            session_key = _post_delivery_session_key(event, state)
            prepared_ctx = state.get("prepared") if isinstance(state.get("prepared"), Mapping) else {}
            channel = str(prepared_ctx.get("channel") or "").strip().lower()
            raw_baseline = (
                voice_spec.get("baseline_group_seq")
                if isinstance(voice_spec, Mapping)
                else None
            )
            baseline_group_seq = (
                int(raw_baseline)
                if type(raw_baseline) is int and raw_baseline >= 0
                else group_chat_activity_seq(session_key or event)
            )
            raw_text_delivered_at = (
                voice_spec.get("text_delivered_at")
                if isinstance(voice_spec, Mapping)
                else None
            )
            if isinstance(raw_text_delivered_at, (int, float)) and raw_text_delivered_at > 0:
                text_delivered_at = float(raw_text_delivered_at)
            elif isinstance(state.get("_last_text_sent_monotonic"), (int, float)):
                text_delivered_at = float(state["_last_text_sent_monotonic"])
            else:
                text_delivered_at = time.monotonic()

            def _resolve_bridge_anchor_id(explicit_quote_id: str = "") -> str:
                explicit = str(explicit_quote_id or "").strip()
                if explicit:
                    return explicit
                sent_mid = str(state.get("_last_sent_text_msg_id") or "").strip()
                if sent_mid:
                    return sent_mid
                if channel == "group":
                    acct_id = _event_account_id_for_self_sent(event)
                    echo_mid = lookup_recent_bot_self_sent_message_id(
                        event if event is not None else session_key,
                        since_monotonic=float(state.get("_last_text_sent_monotonic") or text_delivered_at),
                        expected_text=str(state.get("_last_sent_text_preview") or ""),
                        account_id=acct_id,
                    )
                    if not echo_mid and session_key:
                        echo_mid = lookup_recent_bot_self_sent_message_id(
                            session_key,
                            since_monotonic=float(state.get("_last_text_sent_monotonic") or text_delivered_at),
                            expected_text=str(state.get("_last_sent_text_preview") or ""),
                            account_id=acct_id,
                        )
                        if not echo_mid and acct_id:
                            echo_mid = lookup_recent_bot_self_sent_message_id(
                                session_key,
                                since_monotonic=float(state.get("_last_text_sent_monotonic") or text_delivered_at),
                                expected_text=str(state.get("_last_sent_text_preview") or ""),
                            )
                    if echo_mid:
                        state["_last_sent_text_msg_id"] = echo_mid
                        return echo_mid
                return str(prepared_ctx.get("event_id") or "").strip()

            def _should_drop_stale_group_ambient(
                *,
                tier: Any,
                policy: Any,
                intervening: int,
                elapsed: float,
            ) -> bool:
                if channel != "group" or tier is not VoiceIntentTier.AMBIENT:
                    return False
                if policy is None:
                    return False
                if getattr(policy, "delivery_mode", "voice_and_text") == "voice_only":
                    return False
                max_stale = int(getattr(policy, "group_ambient_max_stale_seconds", 55) or 0)
                if max_stale <= 0:
                    return False
                return elapsed >= max_stale and intervening >= VOICE_DRIFT_BRIDGE_MIN_INTERVENING

            def _current_intervening_group_messages(spec_override: Mapping[str, Any] | None = None) -> int:
                if channel != "group":
                    return 0
                seq_delta = max(0, group_chat_activity_seq(session_key or event) - baseline_group_seq)
                state_count = state.get("intervening_group_messages")
                spec_count = spec_override.get("intervening_group_messages") if isinstance(spec_override, Mapping) else None
                return max(
                    seq_delta,
                    state_count if type(state_count) is int and state_count >= 0 else 0,
                    spec_count if type(spec_count) is int and spec_count >= 0 else 0,
                )

            def _start_long_voice_presence_pulse(plan_obj: Any) -> asyncio.Task[Any] | None:
                if (channel != "private"
                        or getattr(plan_obj, "tier", None) is not VoiceIntentTier.EXPLICIT):
                    return None
                if len(getattr(plan_obj, "chunks", ())) < 2 and len(visible_speech(getattr(plan_obj, "speech", ""))) < 180:
                    return None
                app_obj = state.get("application")
                presence = getattr(app_obj, "presence", None)
                typing_fn = getattr(presence, "typing", None)
                ctx_obj = prepared_ctx.get("context")
                if not callable(typing_fn) or ctx_obj is None:
                    return None

                async def _pulse() -> None:
                    while True:
                        try:
                            res = typing_fn(ctx_obj)
                            if isawaitable(res):
                                await res
                        except asyncio.CancelledError:
                            raise
                        except Exception:
                            return
                        await asyncio.sleep(VOICE_SYNTHESIS_PRESENCE_PULSE_SECONDS)

                return asyncio.create_task(_pulse())

            async def _stop_pulse(pulse_task: asyncio.Task[Any] | None) -> None:
                if pulse_task is not None and not pulse_task.done():
                    pulse_task.cancel()
                    await asyncio.gather(pulse_task, return_exceptions=True)

            async def _send_text_bridge_or_feedback(text: str, *, anchor_id: str = "") -> bool:
                cleaned = str(text or "").strip()
                if not cleaned:
                    return False
                items: list[Any] = [Reply(id=anchor_id), Plain(cleaned)] if (anchor_id and channel == "group") else [Plain(cleaned)]
                try:
                    return await _send_deferred_media_chain(
                        MessageChain(chain=items),
                        is_voice=False,
                        quote_msg_id="",
                    )
                except asyncio.CancelledError:
                    raise
                except Exception as error:
                    logger.warning(
                        "[CompanionV2] 语音上下文桥接/反馈发送跳过 event_ref=%s error_type=%s",
                        prepared_ctx.get("event_ref", "unknown"),
                        type(error).__name__,
                    )
                    return False

            async def _deliver_streamed_voice_unit(
                *,
                unit_visible: str,
                unit_spans: Any,
                unit_singing: bool,
                unit_renderer: Any,
                unit_delivery: Any,
                unit_repair_fn: Any,
                unit_quote_id: str,
                unit_slot_context: Mapping[str, Any] | None,
                skip_cooldown_claim: bool,
                force_multitarget_bridge: bool,
                spec_for_drift: Mapping[str, Any] | None,
            ) -> bool:
                plan = await prepare_deferred_whole_voice_stream(
                    event,
                    state["prepared"],
                    visible_text=unit_visible,
                    spans=unit_spans,
                    singing=unit_singing,
                    renderer=unit_renderer,
                    delivery=unit_delivery,
                    authorize=authorize_delivery,
                    skip_cooldown_claim=skip_cooldown_claim,
                    repair_fn=unit_repair_fn,
                    slot_context=unit_slot_context,
                )
                if plan is None:
                    return False
                pre_synth_intervening = _current_intervening_group_messages(spec_for_drift)
                pre_synth_elapsed = max(0.0, time.monotonic() - text_delivered_at)
                if _should_drop_stale_group_ambient(
                    tier=plan.tier,
                    policy=plan.policy,
                    intervening=pre_synth_intervening,
                    elapsed=pre_synth_elapsed,
                ):
                    plan.note["state"] = "ambient_stale_dropped"
                    plan.note["stale_elapsed_seconds"] = round(pre_synth_elapsed, 2)
                    plan.note["intervening_group_messages"] = pre_synth_intervening
                    if plan.claim is not None:
                        plan.delivery.release(plan.claim, plan.claim["part_id"])
                    release_pending_voice_claim(event)
                    logger.info(
                        "[CompanionV2] 群聊自发语音排队超时且话题已漂移，已安静放弃合成 "
                        "event_ref=%s elapsed=%.1fs intervening=%d",
                        prepared_ctx.get("event_ref", "unknown"),
                        pre_synth_elapsed,
                        pre_synth_intervening,
                    )
                    return False
                pulse_task = _start_long_voice_presence_pulse(plan)
                stream_report: dict[str, Any] = {}
                delivered_clips = 0
                bridge_sent = False
                stale_dropped = False
                try:
                    async for _idx, _total, chunk_chain, _lang in stream_deferred_whole_voice(
                        event,
                        state["prepared"],
                        plan,
                        report=stream_report,
                    ):
                        await _stop_pulse(pulse_task)
                        pulse_task = None
                        if state.get("silent_suppressed") or state.get("recall_aborted"):
                            break
                        if private_reply_interrupted(state, has_media=True):
                            break
                        if delivered_clips == 0 and channel == "group":
                            intervening = _current_intervening_group_messages(spec_for_drift)
                            elapsed_since_text = max(0.0, time.monotonic() - text_delivered_at)
                            if _should_drop_stale_group_ambient(
                                tier=plan.tier,
                                policy=plan.policy,
                                intervening=intervening,
                                elapsed=elapsed_since_text,
                            ):
                                stale_dropped = True
                                plan.note["state"] = "ambient_stale_dropped"
                                plan.note["stale_elapsed_seconds"] = round(elapsed_since_text, 2)
                                plan.note["intervening_group_messages"] = intervening
                                release_pending_voice_claim(event)
                                logger.info(
                                    "[CompanionV2] 群聊自发语音合成滞后且话题已漂移，已安静放弃发送 "
                                    "event_ref=%s elapsed=%.1fs intervening=%d",
                                    prepared_ctx.get("event_ref", "unknown"),
                                    elapsed_since_text,
                                    intervening,
                                )
                                break
                            anchor_id = _resolve_bridge_anchor_id(unit_quote_id)
                            need_bridge = bool(
                                anchor_id
                                and (
                                    intervening >= VOICE_DRIFT_BRIDGE_MIN_INTERVENING
                                    or (force_multitarget_bridge and bool(unit_quote_id))
                                )
                            )
                            if need_bridge:
                                bridge_text, bridge_source = await resolve_group_drift_bridge_text(
                                    plan.tier,
                                    policy=plan.policy,
                                    prepared=prepared_ctx,
                                    application=state.get("application"),
                                    speech=plan.speech,
                                    slot_context=unit_slot_context,
                                )
                                plan.note["drift_bridge_mode"] = getattr(
                                    plan.policy, "drift_bridge_mode", "persona_llm"
                                )
                                plan.note["drift_bridge_source"] = bridge_source
                                plan.note["drift_bridge_anchor_id"] = anchor_id
                                if bridge_text:
                                    bridge_sent = await _send_text_bridge_or_feedback(
                                        bridge_text,
                                        anchor_id=anchor_id,
                                    )
                                plan.note["drift_bridge_sent"] = bridge_sent
                                plan.note["intervening_group_messages"] = intervening
                        sent_ok = await _send_deferred_media_chain(
                            chunk_chain,
                            is_voice=True,
                            # An empty anchor falls back to the initiating member.
                            # Keep an explicit slot target even after a text bridge.
                            quote_msg_id=unit_quote_id,
                        )
                        if sent_ok:
                            delivered_clips += 1
                    plan.note["delivered_clips"] = delivered_clips
                    if stale_dropped:
                        return False
                    aborted = bool(
                        state.get("silent_suppressed")
                        or state.get("recall_aborted")
                        or private_reply_interrupted(state, has_media=True)
                    )
                    if not aborted and plan.tier is VoiceIntentTier.EXPLICIT:
                        failed_count = int(stream_report.get("failed", 0))
                        has_err = bool(stream_report.get("error"))
                        if delivered_clips == 0 and (failed_count > 0 or has_err):
                            feedback = build_voice_failure_feedback_text(
                                plan.tier, partial=False, prepared=prepared_ctx,
                            )
                            if feedback:
                                anchor_id = _resolve_bridge_anchor_id(unit_quote_id) if channel == "group" else ""
                                plan.note["failure_feedback_sent"] = await _send_text_bridge_or_feedback(
                                    feedback, anchor_id=anchor_id,
                                )
                        elif delivered_clips > 0 and failed_count > 0:
                            feedback = build_voice_failure_feedback_text(
                                plan.tier, partial=True, prepared=prepared_ctx,
                            )
                            if feedback:
                                anchor_id = _resolve_bridge_anchor_id(unit_quote_id) if channel == "group" else ""
                                plan.note["partial_failure_feedback_sent"] = await _send_text_bridge_or_feedback(
                                    feedback, anchor_id=anchor_id,
                                )
                    return delivered_clips > 0
                finally:
                    await _stop_pulse(pulse_task)

            voice_task: asyncio.Task[Any] | None = None
            reaction_task: asyncio.Task[Any] | None = None
            slot_specs = (
                tuple(voice_spec.get("slot_specs") or ())
                if isinstance(voice_spec, Mapping)
                else ()
            )
            use_multitarget_voice = bool(
                voice_spec is not None
                and callable(voice_spec.get("renderer"))
                and len(slot_specs) >= 2
            )
            use_patched_legacy_synth = (
                voice_mod.synthesize_deferred_whole_voice
                is not voice_mod._ORIGINAL_SYNTHESIZE_DEFERRED_WHOLE_VOICE
            )

            if deliver_reaction:
                signal = state.get("_private_input_signal")
                if signal is None or not signal.is_set():
                    reaction_task = asyncio.create_task(
                        prepare_deferred_core_reaction_image(event, authorize=authorize_delivery)
                    )

            try:
                if voice_spec is not None and callable(voice_spec.get("renderer")):
                    if use_multitarget_voice:
                        queued_tier = (
                            VoiceIntentTier.EXPLICIT
                            if any(
                                resolve_voice_intent_tier(
                                    prepared_ctx,
                                    speech=str(item.get("visible_text") or ""),
                                    spans=item.get("spans", ()),
                                    singing=bool(item.get("singing", False)),
                                    slot_context=item,
                                )
                                is VoiceIntentTier.EXPLICIT
                                for item in slot_specs
                            )
                            else VoiceIntentTier.AMBIENT
                        )
                    else:
                        queued_tier = resolve_voice_intent_tier(
                            prepared_ctx,
                            speech=str(voice_spec.get("visible_text") or ""),
                            spans=voice_spec.get("spans", ()),
                            singing=bool(voice_spec.get("singing", False)),
                            slot_context=(
                                voice_spec.get("slot_context")
                                if isinstance(voice_spec.get("slot_context"), Mapping)
                                else None
                            ),
                        )
                    voice_queue = _session_voice_turn_queue(session_key)
                    acquired_voice_turn = await voice_queue.acquire(
                        tier=queued_tier,
                        event_ref=str(prepared_ctx.get("event_ref") or ""),
                    )
                    if not acquired_voice_turn:
                        diagnostics = state.setdefault("_voice_reply_diagnostics", [])
                        diagnostics.append(
                            {
                                "segment": 1,
                                "state": "ambient_preempted",
                                "intent_tier": queued_tier.value,
                                "deferred_whole": True,
                                "progressive": True,
                            }
                        )
                        release_pending_voice_claim(event)
                        logger.info(
                            "[CompanionV2] 排队中的自发语音已被更新轮次抢占取消 event_ref=%s session=%s",
                            prepared_ctx.get("event_ref", "unknown"),
                            session_key or "-",
                        )
                    else:
                        try:
                            if use_multitarget_voice:
                                claimed_any_slot_voice = False
                                for slot_item in slot_specs:
                                    if state.get("silent_suppressed") or state.get("recall_aborted"):
                                        break
                                    slot_repair_fn = None
                                    base_repair_fn = voice_spec.get("repair_fn")
                                    if callable(base_repair_fn):
                                        slot_vis = slot_item.get("visible_text", "")

                                        def _slot_repair(_v=slot_vis, _fn=base_repair_fn):
                                            return _fn(_v)

                                        slot_repair_fn = _slot_repair
                                    try:
                                        if use_patched_legacy_synth:
                                            slot_chain = await voice_mod.synthesize_deferred_whole_voice(
                                                event,
                                                state["prepared"],
                                                visible_text=slot_item.get("visible_text", ""),
                                                spans=slot_item.get("spans", ()),
                                                singing=bool(slot_item.get("singing", False)),
                                                renderer=voice_spec["renderer"],
                                                delivery=voice_spec.get("delivery"),
                                                authorize=authorize_delivery,
                                                skip_cooldown_claim=claimed_any_slot_voice,
                                                repair_fn=slot_repair_fn,
                                                slot_context=slot_item,
                                            )
                                            if slot_chain is not None:
                                                claimed_any_slot_voice = True
                                                await _send_deferred_media_chain(
                                                    slot_chain,
                                                    is_voice=True,
                                                    quote_msg_id=str(slot_item.get("quote_msg_id") or ""),
                                                )
                                        else:
                                            delivered_slot = await _deliver_streamed_voice_unit(
                                                unit_visible=slot_item.get("visible_text", ""),
                                                unit_spans=slot_item.get("spans", ()),
                                                unit_singing=bool(slot_item.get("singing", False)),
                                                unit_renderer=voice_spec["renderer"],
                                                unit_delivery=voice_spec.get("delivery"),
                                                unit_repair_fn=slot_repair_fn,
                                                unit_quote_id=str(slot_item.get("quote_msg_id") or ""),
                                                unit_slot_context=slot_item,
                                                skip_cooldown_claim=claimed_any_slot_voice,
                                                force_multitarget_bridge=not getattr(event, "supports_voice_quote", False),
                                                spec_for_drift=voice_spec,
                                            )
                                            if delivered_slot:
                                                claimed_any_slot_voice = True
                                    except asyncio.CancelledError:
                                        raise
                                    except Exception as error:
                                        release_pending_voice_claim(event)
                                        logger.warning(
                                            "[CompanionV2] 异步多目标分槽语音发送跳过 event_ref=%s slot=%s error_type=%s",
                                            prepared_ctx.get("event_ref", "unknown"),
                                            slot_item.get("slot", "-"),
                                            type(error).__name__,
                                        )
                            else:
                                single_quote_override = str(voice_spec.get("quote_msg_id") or "")
                                single_slot_context = voice_spec.get("slot_context")
                                if use_patched_legacy_synth:
                                    single_synth_kwargs = {
                                        "visible_text": voice_spec.get("visible_text", ""),
                                        "spans": voice_spec.get("spans", ()),
                                        "singing": bool(voice_spec.get("singing", False)),
                                        "renderer": voice_spec["renderer"],
                                        "delivery": voice_spec.get("delivery"),
                                        "authorize": authorize_delivery,
                                        "repair_fn": voice_spec.get("repair_fn"),
                                    }
                                    if isinstance(single_slot_context, Mapping):
                                        single_synth_kwargs["slot_context"] = single_slot_context
                                    voice_task = asyncio.create_task(
                                        voice_mod.synthesize_deferred_whole_voice(
                                            event,
                                            state["prepared"],
                                            **single_synth_kwargs,
                                        )
                                    )
                                    try:
                                        voice_chain = await voice_task
                                    except asyncio.CancelledError:
                                        raise
                                    except Exception as error:
                                        release_pending_voice_claim(event)
                                        logger.warning(
                                            "[CompanionV2] 异步整轮语音准备跳过 event_ref=%s error_type=%s",
                                            prepared_ctx.get("event_ref", "unknown"),
                                            type(error).__name__,
                                        )
                                        voice_chain = None
                                    if voice_chain is not None:
                                        try:
                                            await _send_deferred_media_chain(
                                                voice_chain,
                                                is_voice=True,
                                                quote_msg_id=single_quote_override,
                                            )
                                        except asyncio.CancelledError:
                                            raise
                                        except Exception as error:
                                            release_pending_voice_claim(event)
                                            logger.warning(
                                                "[CompanionV2] 异步整轮语音发送跳过 event_ref=%s error_type=%s",
                                                prepared_ctx.get("event_ref", "unknown"),
                                                type(error).__name__,
                                            )
                                else:
                                    try:
                                        await _deliver_streamed_voice_unit(
                                            unit_visible=voice_spec.get("visible_text", ""),
                                            unit_spans=voice_spec.get("spans", ()),
                                            unit_singing=bool(voice_spec.get("singing", False)),
                                            unit_renderer=voice_spec["renderer"],
                                            unit_delivery=voice_spec.get("delivery"),
                                            unit_repair_fn=voice_spec.get("repair_fn"),
                                            unit_quote_id=single_quote_override,
                                            unit_slot_context=(
                                                single_slot_context
                                                if isinstance(single_slot_context, Mapping)
                                                else None
                                            ),
                                            skip_cooldown_claim=False,
                                            force_multitarget_bridge=False,
                                            spec_for_drift=voice_spec,
                                        )
                                    except asyncio.CancelledError:
                                        raise
                                    except Exception as error:
                                        release_pending_voice_claim(event)
                                        logger.warning(
                                            "[CompanionV2] 渐进式整轮语音发送跳过 event_ref=%s error_type=%s",
                                            prepared_ctx.get("event_ref", "unknown"),
                                            type(error).__name__,
                                        )
                        finally:
                            voice_queue.release()

                if reaction_task is not None:
                    try:
                        reaction_chain = await reaction_task
                    except asyncio.CancelledError:
                        raise
                    except Exception as error:
                        logger.warning(
                            "[CompanionV2] 异步表情附件准备跳过 event_ref=%s error_type=%s",
                            prepared_ctx.get("event_ref", "unknown"),
                            type(error).__name__,
                        )
                        reaction_chain = None
                    if reaction_chain is not None:
                        signal = state.get("_private_input_signal")
                        reaction_meta = state.get("_reaction_reply")
                        target_slot = reaction_meta.get("target_slot") if isinstance(reaction_meta, Mapping) else None
                        slot_recalled = bool(isinstance(target_slot, Mapping) and target_slot.get("recalled"))
                        reaction_quote_id = (
                            str(reaction_meta.get("quote_msg_id") or "").strip()
                            if isinstance(reaction_meta, Mapping)
                            else ""
                        )
                        if (signal is None or not signal.is_set()) and not slot_recalled:
                            try:
                                await _send_deferred_media_chain(
                                    reaction_chain,
                                    is_reaction=True,
                                    quote_msg_id=reaction_quote_id,
                                )
                            except asyncio.CancelledError:
                                raise
                            except Exception as error:
                                logger.warning(
                                    "[CompanionV2] 异步表情附件发送跳过 event_ref=%s error_type=%s",
                                    prepared_ctx.get("event_ref", "unknown"),
                                    type(error).__name__,
                                )
            finally:
                for pending_task in (voice_task, reaction_task):
                    if pending_task is not None and not pending_task.done():
                        pending_task.cancel()
                        await asyncio.gather(pending_task, return_exceptions=True)

        def dispatch_post_text_delivery(
            *,
            voice_spec: dict[str, Any] | None = None,
            deliver_reaction: bool = False,
        ) -> asyncio.Task[Any]:
            spec_to_send = voice_spec
            if isinstance(voice_spec, Mapping) and "baseline_group_seq" not in voice_spec:
                session_key = _post_delivery_session_key(event, state)
                spec_to_send = {
                    **voice_spec,
                    "baseline_group_seq": group_chat_activity_seq(session_key or event),
                }
            return enqueue_session_post_delivery(
                event,
                state,
                lambda: deliver_post_text_media(
                    voice_spec=spec_to_send,
                    deliver_reaction=deliver_reaction,
                ),
            )

        async def guarded_send(message: Any, *args: Any, **kwargs: Any) -> Any:
            if getattr(message, "type", None) in {"tool_call", "tool_result", "agent_stats", "reasoning", "break"}:
                return await state["_original_send"](message, *args, **kwargs)
            # Strip trailing protocol before either branch: native bubble/stream
            # adapters can submit each bubble through send() directly. Leave
            # other protocol cleanup to presentation so its diagnostics
            # (removed-text/tool-call notes) still run.
            raw_message = _plain_text(message)
            from companion_v2.conversation.text_processing import (
                has_internal_trailing_protocol,
                has_turn_done_sentinel,
            )
            if has_internal_trailing_protocol(raw_message):
                from .core_reply_presentation import strip_internal_expression_message
                message = strip_internal_expression_message(message)
                if message is None:
                    if has_turn_done_sentinel(raw_message):
                        state["_turn_done_sentinel"] = True
                        state["silent_suppressed"] = True
                        finish_core_reply_presence(event)
                    return None
            if not is_core_delivery_guard_active(event, state):
                external_meta = getattr(message, "_companion_generated_image_meta", None)
                from .core_reply_presentation import strip_internal_expression_message
                message = strip_internal_expression_message(message)
                if message is None:
                    return None
                from .core_reply_image_review_gate import enforce_group_image_review_gate
                gate_outcome = await enforce_group_image_review_gate(
                    event, message, source="external_tool_send"
                )
                if gate_outcome.blocked_count > 0:
                    if gate_outcome.message is None:
                        return None
                    message = gate_outcome.message
                send_result = await send_wire(message, *args, **kwargs)
                if send_result is not False:
                    _observe_outbound_images(message)
                    try:
                        from .core_reply_external_images import observe_external_tool_send_returned
                        observe_external_tool_send_returned(event, message, message_meta=external_meta)
                    except Exception:
                        pass
                return send_result
            # Hand the turn over before anything reads or rewrites per-turn
            # state. Adoption updates this same dict in place, so the silent /
            # participation / interruption checks below already see the new
            # owner, and presentation bookkeeping written further down belongs
            # to that owner instead of being cleared by a late adoption.
            _adopt_reloaded_owner(event)
            if is_core_reply_turn_discarded(event):
                suppress_recalled_turn_history(event)
                return None
            if private_reply_interrupted(state, has_media=_message_has_media(message)):
                return None
            if state["send_unknown"]:
                raise TaskError("core_reply_delivery_unknown", "the platform send outcome is unknown; do not replay this reply")
            if state.get("_prepared_decoration"):
                from .core_reply_segmentation import unwrap_core_forward_node
                message = unwrap_core_forward_node(event, message)
            from .core_reply_idempotency import (
                NATIVE_TOOL_CHECKED_ATTR,
                evaluate_completed_turn_suppression,
                should_drop_native_tool_response,
            )
            native_tool_checked = getattr(message, NATIVE_TOOL_CHECKED_ATTR, False)
            from .core_reply_reaction_delivery import capture_core_reaction_intent
            capture_core_reaction_intent(event, message)
            from .core_reply_voice import capture_core_voice_message
            message = capture_core_voice_message(event, message)
            from .core_reply_presentation import present_core_reply_message
            voice_source = getattr(message, "_companion_v2_voice_source", _plain_text(message))
            message = present_core_reply_message(event, message, from_stream=True)
            if message is None:
                if state.get("_turn_done_sentinel"):
                    finish_core_reply_presence(event)
                elif state.get("_text_presentation_removed"):
                    suppress_recalled_turn_history(event)
                return None
            if state.get("_voice_authored") and hasattr(message, "chain"):
                object.__setattr__(message, "_companion_v2_voice_source", voice_source)
            if not native_tool_checked:
                suppress_turn, reaction_only, _reason = evaluate_completed_turn_suppression(event, message)
                if suppress_turn:
                    if reaction_only:
                        delivered_attachment, attachment_result = await deliver_deferred_reaction(*args, **kwargs)
                        if delivered_attachment:
                            return attachment_result
                    return None
                if should_drop_native_tool_response(event, message):
                    return None
            if not state.get("_async_post_text_delivery") and sent_core_text(message).strip():
                from .core_reply_reaction_delivery import prefetch_core_reaction_image
                prefetch_core_reaction_image(event, message, authorize=state["_authorize_media_prefetch"])
            callback = state.get("prepare_send")
            if callback is not None:
                message = callback(state["prepared"], message, authorize_delivery,
                                   state.get("voice_segment_index", 0),
                                   state.get("voice_segment_count", 1))
                if isawaitable(message):
                    message = await message
            try:
                prepared_for_sticker = state["prepared"]
                allow_post_reply_sticker = not (
                    isinstance(prepared_for_sticker, Mapping)
                    and prepared_for_sticker.get("lightweight_presentation_only") is True
                )
                if allow_post_reply_sticker:
                    sticker_decision = (
                        prepared_for_sticker.get("group_capability_decision")
                        if isinstance(prepared_for_sticker, Mapping)
                        else None
                    )
                    if sticker_decision is None:
                        from .group_scope_resolver import get_frozen_group_decision
                        sticker_decision = get_frozen_group_decision(event)
                    if sticker_decision is not None and not getattr(sticker_decision, "allow_reactions_and_stickers", True):
                        allow_post_reply_sticker = False
                if allow_post_reply_sticker:
                    from .core_reply_outbound import attach_post_reply_sticker_to_message
                    message = attach_post_reply_sticker_to_message(
                        event,
                        prepared_for_sticker,
                        message,
                        application=state.get("application"),
                        segment_index=state.get("voice_segment_index", 0),
                        segment_count=state.get("voice_segment_count", 1),
                    )
            except Exception as error:
                logger.debug("[CompanionV2] 群聊回复后表情补片降级 error_type=%s", type(error).__name__)
            from .core_reply_media_delivery import is_optional_singing_message, native_reply_messages, native_wire_message
            from .core_reply_voice import commit_pending_voice_claim, release_pending_voice_claim
            from .core_reply_image_delivery import observe_generated_image_send
            from .core_reply_idempotency import (record_core_reply_delivery,
                                                  should_drop_core_reply_duplicate)
            result = None
            outbound_parts = native_reply_messages(event, message)
            from astrbot.core.message.components import Record

            for part in outbound_parts:
                part_has_media = _message_has_media(part)
                if private_reply_interrupted(state, has_media=part_has_media):
                    break
                # Independent delayed post-reply sticker bubble (2.0-5.5s jitter),
                # scheduled in a non-blocking background task guarded by session/group
                # turn epoch and connection lease so event.send() returns immediately
                # and never holds session locks across the delay.
                _part_sticker_meta = None
                for _comp in getattr(part, "chain", ()) or ():
                    _cand_meta = getattr(_comp, "_companion_v2_reaction_attachment", None)
                    if isinstance(_cand_meta, dict) and _cand_meta.get("post_reply_sticker") is True:
                        _part_sticker_meta = _cand_meta
                        break
                if _part_sticker_meta is not None:
                    from .core_reply_reaction_delivery import is_deferred_bubble_superseded
                    if is_deferred_bubble_superseded(event, state, part):
                        state.pop("_sent_post_reply_sticker", None)
                        continue
                    _prep_map = state.get("prepared") if isinstance(state.get("prepared"), Mapping) else {}
                    _override_delay = _prep_map.get("post_reply_sticker_delay_override")
                    _delay_s = (
                        max(0.0, min(6.0, float(_override_delay)))
                        if isinstance(_override_delay, (int, float)) and not isinstance(_override_delay, bool)
                        else max(0.0, min(6.0, float(_part_sticker_meta.get("delay_seconds") or 0.0)))
                    )
                    if _delay_s > 0.0:
                        _pending_sticker_info = state.pop("_sent_post_reply_sticker", None)

                        def _notify_sticker_part(
                            stage: str,
                            *,
                            result: Any = None,
                            part: Any = None,
                            continuing: bool = False,
                        ) -> None:
                            record_receipt(stage, part)
                            observer = state.get("_group_part_observer")
                            if callable(observer):
                                try:
                                    observer(stage, result=result, part=part)
                                except Exception:
                                    pass
                            if not continuing:
                                callback = state.get("on_delivery")
                                if callback is not None:
                                    try:
                                        callback(stage)
                                    except Exception:
                                        pass

                        _schedule_delayed_post_reply_sticker(
                            event,
                            state,
                            part,
                            delay_seconds=_delay_s,
                            authorize_delivery=lambda: authorize_delivery(notify_denial=False),
                            target_current=None,
                            send_wire=send_wire,
                            send_args=args,
                            send_kwargs=kwargs,
                            notify_sent=notify_sent,
                            notify_part=_notify_sticker_part,
                            sticker_info=_pending_sticker_info,
                        )
                        continue
                # A repeat right after an accepted body is the same delivery twice.
                # Only this guarded native loop is compared: send_streaming paths
                # that do not re-enter it (native streaming bubbles) are not seen.
                # Dropping it here keeps the send accounting honest: no attempt, no
                # notification and no behavior record for a body that never leaves.
                if should_drop_core_reply_duplicate(event, part):
                    if any(
                        getattr(c, "_companion_v2_post_reply_sticker_marker", "")
                        for c in getattr(part, "chain", ()) or ()
                    ):
                        state.pop("_sent_post_reply_sticker", None)
                    continue
                from .core_reply_image_review_gate import enforce_group_image_review_gate
                gate_outcome = await enforce_group_image_review_gate(
                    event, part, source="core_reply_final"
                )
                if gate_outcome.blocked_count > 0:
                    remaining = getattr(gate_outcome.message, "chain", ())
                    removed = [c for c in getattr(part, "chain", ()) if all(c is not other for other in remaining)]
                    if any(getattr(c, "_companion_v2_post_reply_sticker_marker", "") for c in removed):
                        state.pop("_sent_post_reply_sticker", None)
                    if gate_outcome.message is None:
                        release_pending_voice_claim(event)
                        continue
                    part = gate_outcome.message
                current_has_record = any(isinstance(component, Record) for component in getattr(part, "chain", ()))
                await _pace_qq_send(current_has_record=current_has_record)
                try:
                    await authorize_delivery()
                    from .core_reply_t2i import apply_deferred_core_t2i
                    rendered = await apply_deferred_core_t2i(event, part)
                    wire = await native_wire_message(event, rendered)
                    assert_core_reply_connection(event)
                except BaseException:
                    if any(
                        getattr(c, "_companion_v2_post_reply_sticker_marker", "")
                        for rem_p in (part, *outbound_parts)
                        for c in getattr(rem_p, "chain", ()) or ()
                    ):
                        state.pop("_sent_post_reply_sticker", None)
                    release_pending_voice_claim(event)
                    raise
                if state.get("soft_barge_in_aborted") or private_reply_interrupted(
                        state, has_media=part_has_media or _message_has_media(wire)):
                    if any(
                        getattr(c, "_companion_v2_post_reply_sticker_marker", "")
                        for rem_p in (part, *outbound_parts)
                        for c in getattr(rem_p, "chain", ()) or ()
                    ):
                        state.pop("_sent_post_reply_sticker", None)
                    release_pending_voice_claim(event)
                    if state.get("soft_barge_in_aborted"):
                        suppress_recalled_turn_history(event)
                    break
                arm_private_reply_interrupt()
                state["send_attempts"] += 1
                notify_delivery("started", part=wire)
                from .core_reply_behavior import observe_core_behavior_delivery
                image_delivery = state.get("_generated_image_delivery")
                observe_generated_image_send(image_delivery, part, "started", state=state)
                observe_core_behavior_delivery(event, part, "started")
                try:
                    if current_has_record:
                        from .core_reply_voice import send_voice_part_with_highway_retry

                        def _can_retry_inline_voice() -> bool:
                            return not (
                                state.get("silent_suppressed")
                                or state.get("recall_aborted")
                                or state.get("soft_barge_in_aborted")
                                or state.get("send_unknown")
                                or is_core_reply_turn_discarded(event)
                                or private_reply_interrupted(state, has_media=True)
                            )

                        send_result, captured_mid = await send_voice_part_with_highway_retry(
                            lambda: _send_with_onebot_mid_capture(
                                event,
                                wire,
                                send_wire,
                                *args,
                                capture_onebot_mid=False,
                                **kwargs,
                            ),
                            can_retry=_can_retry_inline_voice,
                            before_retry=lambda: assert_core_reply_connection(event),
                            event_ref=str(state.get("prepared", {}).get("event_ref") or "unknown"),
                        )
                    else:
                        send_result, captured_mid = await _send_with_onebot_mid_capture(
                            event,
                            wire,
                            send_wire,
                            *args,
                            capture_onebot_mid=True,
                            **kwargs,
                        )
                except BaseException as error:
                    if is_definite_platform_rejection(error):
                        release_pending_voice_claim(event)
                        state["send_failed"] += 1
                        notify_part("failed")
                        observe_generated_image_send(image_delivery, part, "failed", state=state)
                        observe_core_behavior_delivery(event, part, "failed")
                        raise
                    ambiguous_code = extract_ambiguous_onebot_send_code(error)
                    if ambiguous_code is not None:
                        # NTQQ/SnowLuma ``result=241`` frequently delivers the
                        # bubble even though OneBot returns an error ack. Never
                        # resend the current bubble (anti-dup), and never poison
                        # global ``send_unknown`` or kill subsequent bubbles/voice.
                        state["send_ambiguous_ack"] = state.get("send_ambiguous_ack", 0) + 1
                        notify_part("unknown", continuing=True, ambiguous=True)
                        observe_generated_image_send(image_delivery, part, "ambiguous_ack", state=state)
                        observe_core_behavior_delivery(event, part, "unknown")
                        logger.warning(
                            "[CompanionV2] 平台返回模糊发送回执，不重发当前分段并继续后续收尾 "
                            "code=%s has_record=%s event_ref=%s",
                            ambiguous_code,
                            current_has_record,
                            str(state.get("prepared", {}).get("event_ref") or "unknown"),
                        )
                        if current_has_record:
                            commit_pending_voice_claim(event)
                        _record_qq_send(had_record=current_has_record)
                        continue
                    state["send_unknown"] += 1
                    notify_part("unknown")
                    observe_generated_image_send(image_delivery, part, "unknown", state=state)
                    observe_core_behavior_delivery(event, part, "unknown")
                    raise
                if send_result is False:
                    release_pending_voice_claim(event)
                    if any(
                        getattr(c, "_companion_v2_post_reply_sticker_marker", "")
                        for rem_p in (part, *outbound_parts)
                        for c in getattr(rem_p, "chain", ()) or ()
                    ):
                        state.pop("_sent_post_reply_sticker", None)
                    if is_optional_singing_message(part):
                        record_receipt("failed")
                        observe_core_behavior_delivery(event, part, "failed")
                        break
                    state["send_failed"] += 1
                    notify_part("failed")
                    observe_generated_image_send(image_delivery, part, "failed", state=state)
                    observe_core_behavior_delivery(event, part, "failed")
                    raise TaskError("core_reply_platform_unavailable", "the platform did not accept this reply")
                result = send_result
                if not current_has_record:
                    sent_mid = captured_mid or _extract_sent_message_id(send_result)
                    preview_txt = sent_core_text(part).strip()
                    if sent_mid:
                        state["_last_sent_text_msg_id"] = sent_mid
                        record_bot_self_sent_message_id(event, sent_mid, text=preview_txt)
                    state["_last_text_sent_monotonic"] = time.monotonic()
                    if preview_txt:
                        state["_last_sent_text_preview"] = preview_txt[:120]
                _record_qq_send(had_record=current_has_record)
                if not current_has_record:
                    _observe_outbound_images(wire, part)
                state["send_returns"] += 1
                record_core_reply_delivery(event, part)
                if current_has_record:
                    commit_pending_voice_claim(event)
                notify_part("returned", result=send_result, part=part)
                observe_core_behavior_delivery(event, part, "returned")
                observe_generated_image_send(image_delivery, part, "returned", state=state)
                from .core_reply_outbound import (
                    format_sent_text_with_sticker_marker,
                    record_same_target_reply_confirmed,
                )
                sent_plain = sent_core_text(part)
                sent_with_sticker = format_sent_text_with_sticker_marker(sent_plain, part)
                notify_sent(sent_with_sticker)
                if sent_plain.strip():
                    active_route_ar = state.get("_multitarget_active_route")
                    ar_anchor = (
                        str(active_route_ar.get("quote_msg_id") or "")
                        if isinstance(active_route_ar, Mapping) and active_route_ar.get("valid")
                        else ""
                    )
                    record_same_target_reply_confirmed(event, sent_plain, anchor_id=ar_anchor)
                if not state.get("_memory_segment_handled_by_seg"):
                    part_text = sent_with_sticker.strip()
                    if part_text:
                        from .core_reply_followup_guard import _event_display_name, event_sender_id
                        from .core_reply_outbound import record_memory_outgoing_segment
                        active_route = state.get("_multitarget_active_route")
                        if isinstance(active_route, Mapping):
                            seg_sender = str(active_route.get("sender_id") or "") if active_route.get("valid") else ""
                            seg_name = str(active_route.get("display_name") or "") if active_route.get("valid") else ""
                            seg_quote = str(active_route.get("quote_msg_id") or "") if active_route.get("valid") else ""
                        else:
                            prepared_ctx = state.get("prepared") if isinstance(state.get("prepared"), Mapping) else {}
                            captured = prepared_ctx.get("native_input")
                            seg_sender = (
                                str(getattr(getattr(captured, "principal", None), "native_account_id", "") or "")
                                or event_sender_id(event)
                            )
                            seg_name = _event_display_name(event, "")
                            seg_quote = str(prepared_ctx.get("event_id") or "")
                        record_memory_outgoing_segment(
                            event,
                            target_sender_id=seg_sender,
                            target_sender_name=seg_name,
                            quote_msg_id=seg_quote,
                            text=part_text,
                        )
                try:
                    from .core_reply_reaction_delivery import observe_core_reaction_returned
                    observe_core_reaction_returned(event, part, submit=state.get("media_submit"))
                except Exception:
                    pass
            # Consume the optional image only after the primary output is sent.
            # Managed incremental streams dispatch deferred media in a
            # per-session background task instead so session locks release
            # immediately after text delivery.
            if (not state.get("_async_post_text_delivery")
                    and any(sent_core_text(part).strip() for part in outbound_parts)):
                delivered_attachment, attachment_result = await deliver_deferred_reaction(*args, **kwargs)
                if delivered_attachment:
                    result = attachment_result
            return result

        def record_receipt(stage: str, part=None) -> None:
            try:
                state["_reply_receipts"].observe(stage, part)
            except Exception:
                pass  # Diagnostics must never change the send result.

        def notify_part(stage: str, *, result=None, part=None, continuing=False, ambiguous=False) -> None:
            # This runs at the actual platform boundary, including managed
            # bubbles dispatched while a tool has cleared event.get_result().
            notify_delivery(stage, part=part, continuing=continuing, ambiguous=ambiguous)
            observe = state.get("_group_part_observer")
            if observe is not None:
                obs_stage = "ambiguous_ack" if (ambiguous and stage == "unknown") else stage
                observe(obs_stage, result=result, part=part)

        def notify_delivery(stage: str, *, part=None, continuing=False, ambiguous=False) -> None:
            obs_stage = "ambiguous_ack" if (ambiguous and stage == "unknown") else stage
            record_receipt(obs_stage, part)
            if stage in {"finished", "denied"} and not continuing:
                observe = state.get("_group_part_observer")
                if observe is not None:
                    observe(stage)
            callback = state.get("on_delivery")
            if callback is not None and not (stage == "finished" and continuing):
                try:
                    callback(obs_stage)
                except Exception:
                    pass
            if stage in {"denied", "unknown", "failed"} and not continuing:
                finish_core_reply_presence(event, force=True)

        def notify_sent(text: str) -> None:
            if text and "_private_input_signal" in state:
                state.setdefault("_confirmed_reply_texts", []).append(text)
            callback = state.get("on_sent")
            if callback is not None and text:
                try:
                    # The callback schedules its own background work. The core
                    # send never awaits storage, extraction or diagnostics.
                    callback(state["prepared"], text)
                except Exception:
                    pass

        async def authorized_streaming(*args: Any, **kwargs: Any) -> Any:
            active_req = state.get("_active_provider_request")
            try:
                return await guarded_streaming(*args, **kwargs)
            except BaseException as error:
                finish_core_reply_presence(event, force=True)
                if _is_silent_send_denial(error):
                    state["silent_suppressed"] = True
                    _clear_suppressed_result_chain(event)
                    suppress_recalled_turn_history(event, req=active_req)
                    return None
                if state.get("denial_notified"):
                    suppress_recalled_turn_history(event, req=active_req)
                raise

        async def guarded_streaming(*args: Any, **kwargs: Any) -> Any:
            # AstrBot skips result decorators for an active stream with no chain.
            # Its own streaming result therefore activates the send check here.
            from .core_reply_tool_dispatch import is_core_tool_batch_active

            if (is_core_tool_batch_active(event)
                    or (not state.get("delivery_guard_active") and not is_core_reply_stream(event))):
                ext_args = list(args)
                ext_kwargs = dict(kwargs)
                ext_stream = ext_args[0] if ext_args else ext_kwargs.get("generator")
                if ext_stream is not None and hasattr(ext_stream, "__aiter__"):
                    async def _gated_external_stream():
                        from .core_reply_image_review_gate import (
                            chain_has_potential_group_review_media,
                            enforce_group_image_review_gate,
                        )
                        async for chunk in ext_stream:
                            chunk_chain = getattr(chunk, "chain", None)
                            if chain_has_potential_group_review_media(chunk_chain):
                                gate_outcome = await enforce_group_image_review_gate(
                                    event, chunk, source="external_tool_stream"
                                )
                                if gate_outcome.blocked_count > 0:
                                    if gate_outcome.message is None:
                                        continue
                                    chunk = gate_outcome.message
                            _observe_outbound_images(chunk)
                            yield chunk
                    if ext_args:
                        ext_args[0] = _gated_external_stream()
                    else:
                        ext_kwargs["generator"] = _gated_external_stream()
                    return await state["_original_send_streaming"](*ext_args, **ext_kwargs)
                return await state["_original_send_streaming"](*args, **kwargs)
            if is_core_reply_turn_discarded(event):
                suppress_recalled_turn_history(event)
                notify_delivery("finished")
                restore_core_reply_event(event)
                return None
            _adopt_reloaded_owner(event)
            state["_presence_stream_active"] = True
            attempts_before = state["send_attempts"]
            returned_before = state["send_returns"]
            unknown_before = state["send_unknown"]
            failed_before = state["send_failed"]
            chunks = []
            stream_started = False
            original_args = list(args)
            original_kwargs = dict(kwargs)
            stream = original_args[0] if original_args else original_kwargs.get("generator")
            if state["send_unknown"]:
                aclose = getattr(stream, "aclose", None)
                if callable(aclose):
                    try:
                        await aclose()
                    except Exception:
                        pass
                logger.warning(
                    "[CompanionV2] 前序平台发送结果未知，跳过后续流式输出避免重复发送 event_ref=%s",
                    state.get("prepared", {}).get("event_ref", "unknown"),
                )
                state["_presence_stream_active"] = False
                state["_turn_delivery_closed"] = True
                notify_delivery("finished")
                restore_core_reply_event(event)
                return None
            from .core_reply_segmentation import send_managed_core_stream, uses_managed_core_stream
            from .core_reply_presentation import (
                core_reply_presentation, present_core_reply_stream, presented_stream,
            )
            managed_core_stream = hasattr(stream, "__aiter__") and uses_managed_core_stream(event)
            # Do not flip delivery_guard_active before iterating a managed core
            # stream's lazy generator: tool calls inside the generator invoke
            # event.send() on the same event and must take external_tool_send.
            if not managed_core_stream:
                state["delivery_guard_active"] = True
            presentation = core_reply_presentation(event)
            platform_getter = getattr(event, "get_platform_name", None)
            platform = (platform_getter() if callable(platform_getter)
                        else getattr(getattr(event, "platform_meta", None), "name", None))
            native_bubbles = presentation is not None and platform == "aiocqhttp"
            # Managed core streams run their own protocol filter with live
            # reaction/voice capture hooks so tags are stripped without losing
            # <pc_tts> / <pc_reaction_expression> intent. When a managed turn
            # passes straight through AstrBot's native stream (seg+voice+reaction
            # all disabled), enforce the universal protocol floor across chunks
            # so stray split markers, <pc_tts>/<pc_instr>, [pause], or bare kana
            # stage cues never leak.
            if stream is not None and hasattr(stream, "__aiter__") and not managed_core_stream:
                from .protocol_floor_guard import wrap_stream_with_protocol_floor
                stream = wrap_stream_with_protocol_floor(
                    stream,
                    allow_split=False,
                    allow_voice=False,
                    allow_reply_target=False,
                )
            prepared_stream = (presentation if not managed_core_stream and not native_bubbles
                               and hasattr(stream, "__aiter__") else None)
            if prepared_stream is not None:
                stream = present_core_reply_stream(event, stream)
            if stream is not None and hasattr(stream, "__aiter__"):
                from .core_reply_thinking_recovery import wrap_managed_stream_with_thinking_recovery
                stream = wrap_managed_stream_with_thinking_recovery(event, state, stream)
            # Discord buffers the stream and forwards it to event.send().
            accounted_by_parts = managed_core_stream or native_bubbles or platform == "discord"
            state["_stream_send_accounted_by_parts"] = accounted_by_parts

            def start_stream() -> None:
                nonlocal stream_started
                if not stream_started:
                    stream_started = True
                    state["send_attempts"] += 1
                    notify_delivery("stream_started")

            if stream is not None and hasattr(stream, "__aiter__"):
                async def observed_stream():
                    from .core_reply_image_review_gate import (
                        chain_has_potential_group_review_media,
                        enforce_group_image_review_gate,
                    )
                    if is_core_reply_turn_discarded(event):
                        suppress_recalled_turn_history(event)
                        return
                    async for chunk in stream:
                        if is_core_reply_turn_discarded(event):
                            suppress_recalled_turn_history(event)
                            return
                        assert_core_reply_connection(event)
                        chunk_chain = getattr(chunk, "chain", None)
                        if chain_has_potential_group_review_media(chunk_chain):
                            gate_outcome = await enforce_group_image_review_gate(
                                event, chunk, source="core_reply_stream"
                            )
                            if is_core_reply_turn_discarded(event):
                                suppress_recalled_turn_history(event)
                                return
                            if gate_outcome.blocked_count > 0:
                                if gate_outcome.message is None:
                                    continue
                                chunk = gate_outcome.message
                        if not accounted_by_parts and is_core_sendable_message(chunk):
                            if is_core_reply_turn_discarded(event):
                                suppress_recalled_turn_history(event)
                                return
                            start_stream()
                        chunks.append(_plain_text(chunk))
                        _observe_outbound_images(chunk)
                        yield chunk
                if original_args:
                    original_args[0] = observed_stream()
                else:
                    original_kwargs["generator"] = observed_stream()
            try:
                await authorize_delivery()
                if is_core_reply_turn_discarded(event):
                    suppress_recalled_turn_history(event)
                    return None
                if not hasattr(stream, "__aiter__") and is_core_sendable_message(stream):
                    start_stream()
                try:
                    if managed_core_stream:
                        if event.send == state["_original_send"]:
                            event.send = state["_send_wrapper"]
                            from .core_reply_tracking import activate_core_reply_tracking
                            activate_core_reply_tracking(event)
                        generator = original_args[0] if original_args else original_kwargs["generator"]
                        result = await send_managed_core_stream(event, generator)
                    else:
                        with presented_stream(prepared_stream):
                            result = await state["_original_send_streaming"](*original_args, **original_kwargs)
                except TaskError as error:
                    if error.code == "core_reply_delivery_unknown":
                        logger.warning(
                            "[CompanionV2] 前序平台发送结果未知，中止流式重放避免管线异常 event_ref=%s",
                            state.get("prepared", {}).get("event_ref", "unknown"),
                        )
                        return None
                    if (stream_started and state["send_unknown"] == unknown_before
                            and not state.get("denial_notified")):
                        if is_definite_platform_rejection(error):
                            if state["send_failed"] == failed_before:
                                state["send_failed"] += 1
                                notify_delivery("failed")
                        else:
                            state["send_unknown"] += 1
                            notify_delivery("unknown")
                    raise
                except BaseException as error:
                    ambiguous_code = extract_ambiguous_onebot_send_code(error)
                    if ambiguous_code is not None and not state.get("denial_notified"):
                        state["send_ambiguous_ack"] = state.get("send_ambiguous_ack", 0) + 1
                        notify_part("unknown", continuing=True, ambiguous=True)
                        _record_qq_send(had_record=False)
                        logger.warning(
                            "[CompanionV2] 流式平台发送返回模糊回执，不重发并正常结束本段 "
                            "code=%s event_ref=%s",
                            ambiguous_code,
                            state.get("prepared", {}).get("event_ref", "unknown"),
                        )
                        return None
                    if (stream_started and state["send_unknown"] == unknown_before
                            and not state.get("denial_notified")):
                        if is_definite_platform_rejection(error):
                            if state["send_failed"] == failed_before:
                                state["send_failed"] += 1
                                notify_delivery("failed")
                        else:
                            state["send_unknown"] += 1
                            notify_delivery("unknown")
                    raise
                if stream_started and state["send_returns"] == returned_before:
                    state["send_returns"] += 1
                    notify_delivery("returned")
                    notify_sent("".join(chunks))
                return result
            finally:
                # RespondStage returns directly for streaming, without its usual
                # after_message_sent hook. Do not leave wrappers on this event.
                if stream_started and state["send_attempts"] > attempts_before + 1:
                    # QQ implements streaming through event.send. Count its
                    # real send invocations once, rather than the outer stream.
                    state["send_attempts"] -= 1
                try:
                    from .qq_pre_reply_reaction import clear_pre_reply_reaction
                    await clear_pre_reply_reaction(event)
                except Exception:
                    pass
                state["_presence_stream_active"] = False
                state["_turn_delivery_closed"] = True
                notify_delivery("finished")
                restore_core_reply_event(event)

        state["_send_wrapper"] = authorized_send
        state["_streaming_wrapper"] = authorized_streaming
        state["_authorize_delivery"] = authorize_delivery
        state["_notify_delivery"] = notify_delivery
        state["_notify_part"] = notify_part
        state["_notify_sent"] = notify_sent
        state["_deliver_deferred_reaction"] = deliver_deferred_reaction
        state["_dispatch_post_text_delivery"] = dispatch_post_text_delivery
        state["_pace_qq_send"] = _pace_qq_send
        state["_record_qq_send"] = _record_qq_send

    state.pop("_text_presentation", None)
    state.pop("_post_delivery_task", None)
    state.pop("_streaming_boundary", None)
    state.pop("_async_post_text_delivery", None)
    state.pop("_voice_async_whole_deferred", None)
    state.pop("_voice_async_runtime", None)
    state.pop("_text_presentation_removed", None)
    state.pop("_trailing_meta", None)
    state.pop("_prepared_decoration", None)
    state.pop("_deferred_t2i", None)
    state.pop("_private_input_signal", None)
    state.pop("_confirmed_reply_texts", None)
    state.pop("_private_reply_history", None)
    state.pop("_passive_cadence_prepared", None)
    state.pop("_passive_cadence_result", None)
    state.pop("reply_interrupted", None)
    state.pop("_core_request_seen", None)
    state.pop("_active_provider_request", None)
    state.pop("_thinking_recovery", None)
    state.pop("_thinking_recovery_tool_invoked", None)
    old_task, old_callback = state.pop("_presence_owner_task", None), state.pop("_presence_task_done", None)
    if old_task is not None and old_callback is not None:
        old_task.remove_done_callback(old_callback)
    state.update(
        prepared=prepared,
        _reply_receipts=_ReplyReceipts(prepared),
        authorize=authorize,
        _require_authorization_result=_require_authorization_result,
        on_denied=on_denied,
        on_sent=on_sent,
        on_delivery=on_delivery,
        on_reply_end=on_reply_end,
        on_recall_abort=on_recall_abort,
        has_surviving_followups=has_surviving_followups,
        prepare_send=prepare_send,
        voice_runtime_resolver=voice_runtime_resolver,
        media_submit=media_submit,
        owner=owner,
        application=application,
        astrbot_context=astrbot_context,
        assert_connection_current=assert_connection_current,
        wait_connection_changed=wait_connection_changed,
        delivery_guard_active=False,
        denial_notified=False,
        silent_suppressed=False,
        recall_aborted=False,
        send_attempts=0,
        send_returns=0,
        send_unknown=0,
        send_ambiguous_ack=0,
        send_failed=0,
        _presence_finished=False,
        _presence_agent_running=False,
        _presence_stream_active=False,
        _presence_no_delivery=False,
        _turn_delivery_closed=False,
    )
    event.set_extra(CORE_REPLY_CONTEXT_EXTRA, state)
    register_active_core_reply(event, prepared)
    watch_core_reply_connection(event)
    try:
        from .core_reply_reaction_delivery import record_session_turn_epoch
        _turn_id_epoch = str(
            (prepared.get("turn_id") if isinstance(prepared, Mapping) else "")
            or (prepared.get("event_id") if isinstance(prepared, Mapping) else "")
            or f"anon:{id(state)}:{time.monotonic_ns()}"
        ).strip()
        state["_session_turn_epoch"] = record_session_turn_epoch(event, _turn_id_epoch)
    except Exception:
        pass
    from .core_reply_idempotency import begin_core_reply_delivery_turn, reset_core_reply_delivery_net
    if begin_core_reply_delivery_turn(event):
        for key in ("_native_send_outcomes", "_native_send_ambiguous_media",
                    "_generated_image_review_ledger"):
            state.pop(key, None)
        # A new turn may legitimately repeat the last turn's words.  Re-entering
        # prepare with the same snapshot keeps the net instead of losing dedupe.
        reset_core_reply_delivery_net(event)
    _watch_delivery_turn_end(event, state)
    if on_reply_end is not None:
        # The native message task owns intake, the agent and RespondStage. Its
        # completion is a cleanup backstop for SDK paths with no final hook.
        task = asyncio.current_task()
        if task is not None:
            def reply_task_done(_task):
                if event.get_extra(CORE_REPLY_CONTEXT_EXTRA) is state:
                    state["_presence_agent_running"] = False
                    state["_presence_stream_active"] = False
                    restore_core_reply_event(event)
                    finish_core_reply_presence(event, force=True)
            state["_presence_owner_task"], state["_presence_task_done"] = task, reply_task_done
            task.add_done_callback(reply_task_done)
    event.send = state["_send_wrapper"]
    if callable(state["_original_send_streaming"]):
        event.send_streaming = state["_streaming_wrapper"]
    from .core_reply_voice import prepare_core_reply_voice
    prepare_core_reply_voice(event)


def adopt_core_reply_event(
    event: Any,
    *,
    owner: Any,
    prepared: Any = None,
    authorize: Authorize,
    on_denied: OnDenied | None = None,
    on_sent: OnSent | None = None,
    on_delivery: OnDelivery | None = None,
    on_reply_end: Callable[[], Any] | None = None,
    on_recall_abort: Callable[[Any], Any] | None = None,
    has_surviving_followups: Callable[[Any, str], bool] | None = None,
    prepare_send: PrepareSend | None = None,
    voice_runtime_resolver: Callable[[], Mapping[str, Any]] | None = None,
    media_submit: Callable | None = None,
    application: Any = None,
    astrbot_context: Any = None,
    assert_connection_current: Callable[[], Any] | None = None,
    wait_connection_changed: Callable[[], Awaitable[Any]] | None = None,
) -> bool:
    """Move an in-flight reply guard to the current plugin instance.

    The original send wrappers stay in place because they resolve callbacks
    through ``state`` on every call.  Replacing those callbacks lets a newly
    loaded host re-authenticate the same native event without replaying an
    already attempted platform send.
    """
    state = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
    if (not isinstance(state, dict) or "_original_send" not in state
            or "_send_wrapper" not in state):
        return False
    if prepared is None:
        prepared = state.get("prepared")
    if not isinstance(prepared, Mapping):
        return False
    changed_owner = state.get("owner") is not owner
    if changed_owner:
        prepared = restore_core_reply_prepared(prepared)
        old_task, old_callback = state.pop("_presence_owner_task", None), state.pop("_presence_task_done", None)
        if old_task is not None and old_callback is not None:
            old_task.remove_done_callback(old_callback)
        # A previous host may have denied before reaching the platform.  A
        # clean authorization from the new host can safely recover that send;
        # unknown or already-attempted sends stay fenced by guarded_send.
        if not state.get("send_unknown") and not state.get("send_attempts"):
            state["denial_notified"] = False
            if not state.get("recall_aborted"):
                state["silent_suppressed"] = False
            state["_presence_finished"] = False
            state.pop("_text_presentation", None)
            state.pop("_text_presentation_removed", None)
    state.update(
        prepared=prepared,
        owner=owner,
        **(
            {"astrbot_context": astrbot_context}
            if astrbot_context is not None
            else {}
        ),
        authorize=authorize,
        _require_authorization_result=_require_authorization_result,
        on_denied=on_denied,
        on_sent=on_sent,
        on_delivery=on_delivery,
        on_reply_end=on_reply_end,
        on_recall_abort=on_recall_abort if on_recall_abort is not None else state.get("on_recall_abort"),
        has_surviving_followups=(
            has_surviving_followups
            if has_surviving_followups is not None
            else state.get("has_surviving_followups")
        ),
        prepare_send=prepare_send,
        voice_runtime_resolver=(
            voice_runtime_resolver
            if voice_runtime_resolver is not None
            else state.get("voice_runtime_resolver")
        ),
        media_submit=media_submit,
        application=application if application is not None else state.get("application"),
        assert_connection_current=assert_connection_current,
        wait_connection_changed=wait_connection_changed,
    )
    if changed_owner:
        _cancel_connection_watcher(state)
    register_active_core_reply(event, prepared)
    watch_core_reply_connection(event)
    try:
        from .core_reply_reaction_delivery import record_session_turn_epoch
        _turn_id_epoch = str(
            (prepared.get("turn_id") if isinstance(prepared, Mapping) else "")
            or (prepared.get("event_id") if isinstance(prepared, Mapping) else "")
            or f"anon:{id(state)}:{time.monotonic_ns()}"
        ).strip()
        state["_session_turn_epoch"] = record_session_turn_epoch(event, _turn_id_epoch)
    except Exception:
        pass
    if changed_owner and on_reply_end is not None:
        task = asyncio.current_task()
        if task is not None:
            old_task, old_callback = state.pop("_presence_owner_task", None), state.pop("_presence_task_done", None)
            if old_task is not None and old_callback is not None:
                old_task.remove_done_callback(old_callback)
            def reply_task_done(_task):
                if event.get_extra(CORE_REPLY_CONTEXT_EXTRA) is state:
                    state["_presence_agent_running"] = False
                    state["_presence_stream_active"] = False
                    restore_core_reply_event(event)
                    finish_core_reply_presence(event, force=True)
            state["_presence_owner_task"], state["_presence_task_done"] = task, reply_task_done
            task.add_done_callback(reply_task_done)
    return True


def _result_will_not_be_delivered(event: Any, state: Mapping[str, Any]) -> bool:
    """True when event.get_result() is non-LLM, concretely empty, or already deduped by AstrBot."""
    if not _is_core_reply_result(event):
        return True
    getter = getattr(event, "get_result", None)
    if not callable(getter):
        return False
    result = getter()
    if result is None:
        return True
    chain = getattr(result, "chain", None)
    if chain is None:
        return False
    if not is_core_sendable_message(result):
        return True
    get_extra = getattr(event, "get_extra", None)
    sent = get_extra("_send_message_to_user_current_session_plain_texts", []) if callable(get_extra) else []
    if isinstance(sent, list) and sent:
        text = _plain_text(result).strip()
        if text and text in sent and all(
            getattr(getattr(part, "type", None), "name", None) in {"Plain", "At", "Reply"}
            for part in chain
        ):
            reaction = state.get("_reaction_reply") if isinstance(state, Mapping) else None
            has_pending_reaction = bool(
                isinstance(reaction, Mapping)
                and reaction.get("enabled")
                and reaction.get("intent")
                and not reaction.get("attempted")
            )
            if not has_pending_reaction:
                return True
    return False


def is_core_reply_delivery_closed(event_or_state: Any) -> bool:
    """True when this turn has already terminated with no pending reply delivery."""
    if isinstance(event_or_state, Mapping):
        state = event_or_state
        event = None
    else:
        event = event_or_state
        getter = getattr(event_or_state, "get_extra", None)
        state = getter(CORE_REPLY_CONTEXT_EXTRA) if callable(getter) else None
    if not isinstance(state, Mapping):
        return False
    if state.get("_turn_delivery_closed"):
        return True
    if state.get("_presence_no_delivery"):
        if event is None or _result_will_not_be_delivered(event, state):
            return True
    return False


def activate_core_reply_delivery_guard(event: Any) -> None:
    """Guard only AstrBot's final response, after result decorators have run."""
    state = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
    if not (isinstance(state, dict) and _is_core_reply_result(event)):
        return
    if is_core_reply_delivery_closed(event):
        return
    state["_presence_no_delivery"] = False
    try:
        from .core_reply_external_images import clear_active_external_tools
        clear_active_external_tools(event)
    except Exception:
        pass
    state["delivery_guard_active"] = True
    # A native agent can yield several results around tool calls. AstrBot's
    # after-send hook restores methods after each result, so re-arm here.
    rewrapped = False
    if event.send == state["_original_send"]:
        event.send = state["_send_wrapper"]
        rewrapped = True
    if getattr(event, "send_streaming", None) == state.get("_original_send_streaming"):
        if callable(state.get("_original_send_streaming")):
            event.send_streaming = state["_streaming_wrapper"]
            rewrapped = True
    if rewrapped and state.get("_presence_owner_task") is None:
        try:
            task = asyncio.current_task()
        except RuntimeError:
            task = None
        if task is not None:
            def reply_task_done(_task):
                if event.get_extra(CORE_REPLY_CONTEXT_EXTRA) is state:
                    state["_presence_agent_running"] = False
                    state["_presence_stream_active"] = False
                    restore_core_reply_event(event)
                    finish_core_reply_presence(event, force=True)
            state["_presence_owner_task"], state["_presence_task_done"] = task, reply_task_done
            task.add_done_callback(reply_task_done)


def restore_core_reply_event(event: Any) -> None:
    """Restore native event send methods after AstrBot finishes its response."""
    state = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
    if not isinstance(state, dict):
        return
    try:
        from .core_reply_external_images import clear_active_external_tools
        clear_active_external_tools(event)
    except Exception:
        pass
    state["delivery_guard_active"] = False
    state.pop("_prepared_decoration", None)
    state.pop("_deferred_t2i", None)
    state.pop("_private_reply_history", None)
    state.pop("_active_provider_request", None)
    pending_stickers = state.get("_deferred_sticker_tasks")
    if isinstance(pending_stickers, set) and any(
        t is not None and not t.done() for t in tuple(pending_stickers)
    ):
        state["_unregister_active_on_sticker_drain"] = True
    else:
        unregister_active_core_reply(event)
    if "_orig_platform_meta" in state:
        orig_meta = state.pop("_orig_platform_meta")
        try:
            event.platform_meta = orig_meta
        except Exception:
            pass
    streaming_boundary = state.pop("_streaming_boundary", None)
    if isinstance(streaming_boundary, Mapping) and streaming_boundary.get("bridged"):
        setter = getattr(event, "set_extra", None)
        if callable(setter):
            try:
                setter("enable_streaming", streaming_boundary.get("previous_enable_streaming"))
            except Exception:
                pass
    if "_original_send" in state:
        event.send = state["_original_send"]
    original_streaming = state.get("_original_send_streaming")
    if callable(original_streaming):
        event.send_streaming = original_streaming
    task, done = state.pop("_presence_owner_task", None), state.pop("_presence_task_done", None)
    if task is not None and done is not None:
        task.remove_done_callback(done)
    finish_core_reply_presence(event)


def finish_core_reply_presence(event: Any, *, force=False) -> None:
    """Close once, after the whole reply rather than an intermediate tool send."""
    state = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
    if not isinstance(state, dict) or state.get("_presence_finished"):
        return
    if not force and (state.get("_presence_agent_running") or state.get("_presence_stream_active")):
        return
    if force and "_orig_platform_meta" in state:
        orig_meta = state.pop("_orig_platform_meta")
        try:
            event.platform_meta = orig_meta
        except Exception:
            pass
    state["_presence_finished"] = True
    receipts = state.get("_reply_receipts")
    # Whole-reply voice/stickers may run after the streaming wrapper returns.
    pending_tails: list[asyncio.Task[Any]] = []
    tail = state.get("_post_delivery_task")
    if tail is not None and not tail.done():
        pending_tails.append(tail)
    deferred = state.get("_deferred_sticker_tasks")
    if isinstance(deferred, (set, list, tuple)):
        for dtask in list(deferred):
            if dtask is not None and not dtask.done() and dtask not in pending_tails:
                pending_tails.append(dtask)
    if pending_tails:
        remaining = len(pending_tails)

        def _on_tail_done(_done: Any = None) -> None:
            nonlocal remaining
            remaining -= 1
            if remaining <= 0:
                if receipts is not None:
                    receipts.finish()
                try:
                    from .core_reply_telemetry import finish_core_reply_telemetry
                    finish_core_reply_telemetry(event)
                except Exception:
                    pass

        for pending_task in pending_tails:
            pending_task.add_done_callback(_on_tail_done)
    elif receipts is not None:
        receipts.finish()
    from .core_reply_reaction_delivery import cancel_core_reaction_prefetch
    from .core_reply_voice import cancel_pending_core_voice_segment_prefetch
    cancel_pending_core_voice_segment_prefetch(state)
    cancel_core_reaction_prefetch(state)
    callback = state.get("on_reply_end")
    if callback is not None:
        try:
            callback()
        except Exception:
            pass  # Optional presentation must not turn a returned send into an error.


def repair_tool_call_history(contexts: Any) -> int:
    """Drop tool-call batches whose tool results are no longer in the history.

    AstrBot keeps one shared context list; trimming, another plugin's history
    cleanup or an interrupted tool batch can leave an assistant message with
    ``tool_calls`` but no matching ``tool`` messages.  OpenAI-compatible
    providers reject that whole request with a 400, so remove the orphan batch
    (and its stray tool messages) while keeping the assistant's visible text.
    """
    if not isinstance(contexts, list):
        return 0
    output, removed, index = [], 0, 0
    while index < len(contexts):
        message = contexts[index]
        if not (isinstance(message, dict) and message.get("role") == "assistant"
                and message.get("tool_calls")):
            output.append(message)
            index += 1
            continue
        end = index + 1
        while (end < len(contexts) and isinstance(contexts[end], dict)
               and contexts[end].get("role") == "tool"):
            end += 1
        calls = [call for call in message["tool_calls"] if isinstance(call, dict)]
        answered = {str(part.get("tool_call_id")) for part in contexts[index + 1:end]
                    if isinstance(part, dict)}
        identifiers = [str(call.get("id")) for call in calls if call.get("id") is not None]
        if identifiers and set(identifiers) <= answered:
            output.append(message)
            output.extend(contexts[index + 1:end])
            index = end
            continue
        removed += 1
        if str(message.get("content") or "").strip():
            output.append({key: value for key, value in message.items() if key != "tool_calls"})
        index = end
    if removed:
        contexts[:] = output
    return removed


def inject_core_reply_prompt(event: Any, req: Any) -> None:
    """Append only turn-stable V2 guidance to the selected core request."""
    state = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
    if not isinstance(state, dict):
        return

    from .core_reply_wire_projection import ensure_foreground_begin_dialogs_system_prompt

    ensure_foreground_begin_dialogs_system_prompt(req)
    prepared = state.get("prepared")
    system_prompt = getattr(req, "system_prompt", "") or ""
    # AstrBot already constructs the selected persona and its example dialogs.
    # The captured native instruction is only an authorization fingerprint.
    previous = state.pop("_stable_prompt_instruction", None)
    if isinstance(previous, str) and previous and previous in system_prompt:
        system_prompt = system_prompt.replace(previous, "", 1).rstrip()
    instruction = (prepared.get("stable_prompt_instruction") if isinstance(prepared, Mapping)
                   else getattr(prepared, "stable_prompt_instruction", None))
    if isinstance(instruction, str) and instruction:
        if instruction not in system_prompt:
            system_prompt = (f"{system_prompt.rstrip()}\n\n{instruction}"
                             if system_prompt.strip() else instruction)
        state["_stable_prompt_instruction"] = instruction
    req.system_prompt = system_prompt
    from .group_scope_resolver import get_frozen_group_decision
    decision = get_frozen_group_decision(event)
    allow_voice = decision is None or decision.allow_voice
    from .core_reply_voice import (
        breeze_format_reminder,
        prepare_core_reply_voice,
        static_voice_provider_instruction,
        static_voice_reply_policy,
        static_voice_singsing_enabled,
        voice_prompt_instruction,
        voice_turn_note,
    )
    voice_instruction = (
        voice_prompt_instruction(
            static_voice_reply_policy(prepared),
            static_voice_provider_instruction(prepared),
            prepared.get("voice_rules_instruction", "") if isinstance(prepared, Mapping) else "",
            singsing=static_voice_singsing_enabled(prepared))
        if allow_voice
        else ""
    )
    previous_voice = state.pop("_voice_prompt_instruction", None)
    if previous_voice and previous_voice in req.system_prompt:
        req.system_prompt = req.system_prompt.replace(previous_voice, "", 1).rstrip()
    if voice_instruction:
        req.system_prompt = (req.system_prompt.rstrip() + "\n\n" + voice_instruction).lstrip()
        state["_voice_prompt_instruction"] = voice_instruction
    notes = state.setdefault("_turn_notes", {})
    if isinstance(notes, dict) and allow_voice:
        notes["voice"] = voice_turn_note(prepared, event=event)
        # Breeze model-tag 回合把硬格式 reminder 贴进本轮用户尾注（不进 system prompt，
        # 因此 sys_hash 不变）；非 Breeze / 非语音回合这里一个字都不加。
        reminder = breeze_format_reminder(prepared)
        if reminder:
            notes["voice"] = "\n".join(part for part in (notes["voice"], reminder) if part)
    if allow_voice:
        prepare_core_reply_voice(event)
