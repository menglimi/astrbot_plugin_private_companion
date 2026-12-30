"""High-level Laya configuration and decision operations."""

from __future__ import annotations

import asyncio
from collections import Counter, deque
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime, timedelta, timezone
import importlib.util
import json
import logging
import math
import re
import sqlite3
import threading
from time import perf_counter
from uuid import uuid4

from .client import (
    ALL_LAYA_LANES,
    LANE_BACKGROUND_COMPANION,
    LANE_BACKGROUND_MEMORY,
    LANE_REALTIME_CHAT,
    LayaClientError,
    LayaDecisionClient,
    coerce_positive_timeout,
    error_http_status,
    infer_laya_lane,
    normalize_laya_lane,
    resolve_effective_timeout,
)
from .contract import LayaDecision
from .store import (
    DECISION_CONTEXT_KNOB_LIMITS,
    MODE_MODELS,
    LayaSettingsStore,
    resolve_decision_capability_tier,
    resolve_decision_context_limits,
)
from companion_v2.foundation.refs import ScopeRef
from companion_v2.sources.privacy import redact_secret_text


logger = logging.getLogger(__name__)
_FOLLOWUP_REASONS = frozenset({"active_follow_up", "reply_follow_up"})
_FOLLOWUP_REPLY_ACTIONS = frozenset({"reply", "interject", "clarify"})
_SAFE_SKIP_REASONS = frozenset({"facts_invalid", "robot_message_reference", "explicit_event_rule"})
_SAFE_FAILURE_REASONS = {
    "laya_package_missing": "当前 AstrBot Python 环境未安装 Laya。",
    "laya_gpu_unavailable": "AstrBot 的 PyTorch 未启用 CUDA，本地 Laya 已跳过。",
    "laya_initialization_failed": "Laya Router 初始化失败。",
    "laya_model_path_invalid": "选定的本地检查点目录不完整。",
    "laya_inference_failed": "Laya 本地推理失败。",
    "laya_inference_timeout": "Laya 本地判断超时，本轮继续普通回复流程。",
    "laya_transport_failed": "Laya 服务连接失败。",
    "laya_auth_failed": "判断服务鉴权失败。",
    "laya_response_invalid": "Laya 返回格式无效。",
    "laya_response_too_large": "Laya 响应超过允许大小。",
    "laya_contract_invalid": "Laya 返回了插件合同之外的分类。",
    "laya_multimodal_unsupported": "当前判断后端不支持原生图片输入。",
    "laya_astrbot_provider_unavailable": "未检测到可用的 AstrBot 判断提供商，请先在 AstrBot「模型提供商 -> 判断」中新增并启用。",
    "laya_astrbot_provider_error": "AstrBot 判断提供商调用失败。",
    "laya_circuit_open": "Laya 端点熔断冷却中，本轮快速放行。",
}


_HTTP_REASON_RE = re.compile(r"^(?:Laya\s+|AstrBot\s+判断提供商返回\s+)?HTTP\s+([1-5][0-9]{2})(?:[：:\s·]+(.*))?$", re.DOTALL)
_AUTH_FALLBACK_RE = re.compile(r"^判断服务(?:拒绝访问|鉴权失败)（HTTP ([1-5][0-9]{2})）。$")
_OBSERVATION_BATCH_CHUNK = 400
_LEGACY_SCOPE_PAGE_SIZE = 200
_LEGACY_SCOPE_SCAN_BUDGET = 1000
_LEDGER_RING_MAXLEN = 512
_LEDGER_PRUNE_EVERY = 50
_LEDGER_ASYNC_WAIT_SECONDS = 0.25


def _default_breaker_snapshot(*, failure_threshold: int = 3, cooldown_seconds: float = 15.0) -> dict:
    return {
        "state": "closed",
        "cooldown_remaining_seconds": 0.0,
        "consecutive_failures": 0,
        "last_error_code": "",
        "failure_threshold": int(failure_threshold),
        "cooldown_seconds": float(cooldown_seconds),
    }


def _default_health_24h(window_hours: int = 24) -> dict:
    return {
        "window_hours": int(window_hours),
        "total_calls": 0,
        "ok_calls": 0,
        "error_rate": 0.0,
        "p50_ms": 0,
        "p95_ms": 0,
        "top_modules": [],
    }


def _percentile_ms(sorted_values: list[int], percentile: float) -> int:
    if not sorted_values:
        return 0
    if len(sorted_values) == 1:
        return int(sorted_values[0])
    index = max(0, min(len(sorted_values) - 1, math.ceil(percentile * len(sorted_values)) - 1))
    return int(sorted_values[index])


class _LayaLedgerWriter:
    """Bounded ring-buffer off-loop SQLite writer with periodic origin pruning."""

    def __init__(self, *, maxlen: int = _LEDGER_RING_MAXLEN, prune_every: int = _LEDGER_PRUNE_EVERY):
        self._lock = threading.Lock()
        self._flush_lock = threading.Lock()
        self._buffer: deque[tuple[str, object, str, object]] = deque(maxlen=maxlen)
        self._writes_since_prune: dict[tuple[int, str], int] = {}
        self._prune_every = max(1, int(prune_every))
        self._executor: ThreadPoolExecutor | None = None
        self.dropped_count = 0

    def _get_executor(self) -> ThreadPoolExecutor:
        with self._lock:
            if self._executor is None:
                self._executor = ThreadPoolExecutor(
                    max_workers=1,
                    thread_name_prefix="companion-laya-ledger",
                )
            return self._executor

    def _append_entry(self, kind: str, runtime, origin_key: str, payload: object) -> None:
        with self._lock:
            if len(self._buffer) >= (self._buffer.maxlen or _LEDGER_RING_MAXLEN):
                self.dropped_count += 1
            self._buffer.append((kind, runtime, origin_key, payload))

    def enqueue(self, runtime, origin_key: str, params: tuple) -> None:
        self._append_entry("insert", runtime, origin_key, params)

    def enqueue_application(self, runtime, origin_key: str, event_id: str, application: dict) -> None:
        self._append_entry("application", runtime, origin_key, (str(event_id), dict(application)))

    def pending_count(self, runtime=None) -> int:
        with self._lock:
            if runtime is None:
                return len(self._buffer)
            return sum(1 for item in self._buffer if item[1] is runtime)

    def _apply_one(self, connection, rt_id: int, kind: str, origin_key: str, payload: object,
                   origins_to_prune: set[str]) -> None:
        if kind == "application":
            event_id, application = payload  # type: ignore[misc]
            row = connection.execute(
                """SELECT processing_json FROM laya_decision_events
                   WHERE event_id = ? AND origin_key = ?""",
                (event_id, origin_key),
            ).fetchone()
            if row is None:
                return
            try:
                processing = json.loads(row["processing_json"] or "{}")
            except (TypeError, ValueError):
                processing = {}
            if not isinstance(processing, dict):
                processing = {}
            processing["application"] = application
            connection.execute(
                "UPDATE laya_decision_events SET processing_json = ? WHERE event_id = ?",
                (_diagnostic_json(processing, 16384), event_id),
            )
            return
        connection.execute(
            """INSERT INTO laya_decision_events
                (event_id, origin_key, batch_id, source, status, mode, reason_code, reason, elapsed_ms,
                 decision_json, enabled_fields_json, request_json, response_json, processing_json,
                 observed_at, scope_key)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            payload,
        )
        counter_key = (rt_id, origin_key)
        next_count = self._writes_since_prune.get(counter_key, 0) + 1
        if next_count >= self._prune_every:
            self._writes_since_prune[counter_key] = 0
            origins_to_prune.add(origin_key)
        else:
            self._writes_since_prune[counter_key] = next_count

    def _write_batch(self, runtime, batch: list[tuple[str, str, object]]) -> None:
        if not batch:
            return
        try:
            with runtime.transaction() as connection:
                origins_to_prune: set[str] = set()
                rt_id = id(runtime)
                for kind, origin_key, payload in batch:
                    self._apply_one(connection, rt_id, kind, origin_key, payload, origins_to_prune)
                for origin_key in origins_to_prune:
                    connection.execute(
                        """DELETE FROM laya_decision_events WHERE event_id IN (
                            SELECT event_id FROM laya_decision_events WHERE origin_key = ?
                            ORDER BY observed_at DESC, rowid DESC LIMIT -1 OFFSET 2000)""",
                        (origin_key,),
                    )
        except Exception as error:
            if len(batch) > 1:
                for entry in batch:
                    self._write_batch(runtime, [entry])
                return
            kind = batch[0][0]
            msg = "Laya 决策应用结果写入失败" if kind == "application" else "Laya 决策记录写入失败"
            logger.warning("%s code=%s detail=%s",
                           msg, type(error).__name__, _write_failure_detail(error))

    def flush(self, runtime=None) -> int:
        """Synchronously drain buffered ledger writes (all runtimes or one runtime)."""
        with self._flush_lock:
            with self._lock:
                if not self._buffer:
                    return 0
                if runtime is None:
                    items = list(self._buffer)
                    self._buffer.clear()
                else:
                    items = []
                    remaining: deque[tuple[str, object, str, object]] = deque(maxlen=self._buffer.maxlen)
                    for entry in self._buffer:
                        if entry[1] is runtime:
                            items.append(entry)
                        else:
                            remaining.append(entry)
                    self._buffer = remaining
            if not items:
                return 0
            grouped: dict[int, tuple[object, list[tuple[str, str, object]]]] = {}
            for kind, rt, origin_key, payload in items:
                bucket = grouped.get(id(rt))
                if bucket is None:
                    bucket = (rt, [])
                    grouped[id(rt)] = bucket
                bucket[1].append((kind, origin_key, payload))
            for rt, batch in grouped.values():
                self._write_batch(rt, batch)
            return len(items)

    async def _flush_on_executor_bounded(self, runtime, *, wait_seconds: float) -> None:
        loop = asyncio.get_running_loop()
        future = loop.run_in_executor(self._get_executor(), self.flush, runtime)
        if wait_seconds <= 0:
            future.add_done_callback(lambda fut: fut.exception() if not fut.cancelled() else None)
            return
        try:
            await asyncio.wait_for(asyncio.shield(future), timeout=wait_seconds)
        except asyncio.TimeoutError:
            future.add_done_callback(lambda fut: fut.exception() if not fut.cancelled() else None)
        except Exception:
            pass

    def schedule_flush_offloop(self, runtime=None) -> bool:
        """Schedule a non-blocking off-loop flush if an asyncio loop is running."""
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return False
        future = loop.run_in_executor(self._get_executor(), self.flush, runtime)
        future.add_done_callback(lambda fut: fut.exception() if not fut.cancelled() else None)
        return True

    async def enqueue_and_flush_async(
        self,
        runtime,
        origin_key: str,
        params: tuple,
        *,
        wait_seconds: float = _LEDGER_ASYNC_WAIT_SECONDS,
    ) -> None:
        self.enqueue(runtime, origin_key, params)
        await self._flush_on_executor_bounded(runtime, wait_seconds=wait_seconds)

    async def enqueue_application_and_flush_async(
        self,
        runtime,
        origin_key: str,
        event_id: str,
        application: dict,
        *,
        wait_seconds: float = _LEDGER_ASYNC_WAIT_SECONDS,
    ) -> None:
        self.enqueue_application(runtime, origin_key, event_id, application)
        await self._flush_on_executor_bounded(runtime, wait_seconds=wait_seconds)

    async def flush_async(self, runtime=None) -> int:
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(self._get_executor(), self.flush, runtime)

    def shutdown(self, *, timeout: float = 1.5) -> None:
        with self._lock:
            executor = self._executor
            self._executor = None
            self._writes_since_prune.clear()
        drained = False
        if executor is not None:
            try:
                fut = executor.submit(self.flush)
                fut.result(timeout=max(0.05, float(timeout)))
                drained = True
            except Exception:
                pass
            try:
                executor.shutdown(wait=drained, cancel_futures=False)
            except Exception:
                pass
        if not drained:
            try:
                self.flush()
            except Exception:
                pass

    async def shutdown_async(self, *, timeout: float = 1.5) -> None:
        with self._lock:
            executor = self._executor
            self._executor = None
            self._writes_since_prune.clear()
        drained = False
        if executor is not None:
            loop = asyncio.get_running_loop()
            try:
                await asyncio.wait_for(
                    loop.run_in_executor(executor, self.flush),
                    timeout=max(0.05, float(timeout)),
                )
                drained = True
            except Exception:
                pass
            try:
                executor.shutdown(wait=drained, cancel_futures=False)
            except Exception:
                pass
        if not drained:
            try:
                await asyncio.to_thread(self.flush)
            except Exception:
                pass


_LEDGER_WRITER = _LayaLedgerWriter()


def flush_laya_ledger(runtime=None) -> int:
    """Flush queued Laya decision ledger entries synchronously."""
    return _LEDGER_WRITER.flush(runtime)


async def flush_laya_ledger_async(runtime=None) -> int:
    """Flush queued Laya decision ledger entries off the asyncio event loop."""
    return await _LEDGER_WRITER.flush_async(runtime)


def shutdown_laya_ledger_writer(*, timeout: float = 1.5) -> None:
    """Flush pending Laya ledger writes and gracefully retire the background writer thread."""
    _LEDGER_WRITER.shutdown(timeout=timeout)


async def shutdown_laya_ledger_writer_async(*, timeout: float = 1.5) -> None:
    """Flush pending Laya ledger writes off-loop and gracefully retire the writer thread."""
    await _LEDGER_WRITER.shutdown_async(timeout=timeout)


def _onnx_packages_available() -> bool:
    try:
        return (
            importlib.util.find_spec("onnxruntime") is not None
            and importlib.util.find_spec("tokenizers") is not None
        )
    except (ImportError, ValueError):
        return False


def _sanitize_auth_text(text: object, *, api_key: str = "") -> str:
    """Redact credentials/tokens and collapse multi-line whitespace from error text."""
    return redact_secret_text(text, api_key=api_key, placeholder="<hidden>")


def _scalar_code(value: object) -> str:
    if isinstance(value, bool):
        return ""
    if isinstance(value, (str, int)):
        return str(value).strip()
    return ""


def _extract_auth_summary(detail: str, *, api_key: str = "") -> str:
    """Extract only whitelisted scalar code/message/detail fields from auth error text."""
    text = detail.strip()
    if not text:
        return ""
    if text[0] in "{[":
        try:
            document = json.loads(text)
        except (TypeError, ValueError):
            return ""
        if not isinstance(document, dict):
            return ""
        error_obj = document.get("error") if isinstance(document.get("error"), dict) else {}
        detail_obj = document.get("detail") if isinstance(document.get("detail"), dict) else {}
        errors = document.get("errors")
        first_error = errors[0] if isinstance(errors, list) and errors and isinstance(errors[0], dict) else {}
        raw_code = (
            _scalar_code(document.get("code"))
            or _scalar_code(error_obj.get("code"))
            or _scalar_code(detail_obj.get("code"))
            or _scalar_code(first_error.get("code"))
        )
        raw_message = ""
        for candidate in (
            document.get("message"),
            error_obj.get("message"),
            document.get("detail") if isinstance(document.get("detail"), str) else None,
            detail_obj.get("message"),
            first_error.get("message"),
        ):
            if isinstance(candidate, str) and candidate.strip():
                raw_message = candidate
                break
        code = _sanitize_auth_text(raw_code, api_key=api_key)
        message = _sanitize_auth_text(raw_message, api_key=api_key)
        if code and message:
            return message if message.startswith(code) else f"{code}: {message}"
        return code or message
    return _sanitize_auth_text(text, api_key=api_key)


def _safe_auth_error_summary(reason: object, *, api_key: str = "", http_status: int | None = None) -> str:
    """Format a bounded, credential-free HTTP 401/403 summary with whitelisted detail."""
    raw = str(reason or "").strip()
    if _AUTH_FALLBACK_RE.match(raw):
        return raw
    match = _HTTP_REASON_RE.match(raw)
    status = str(http_status) if isinstance(http_status, int) and 100 <= http_status <= 599 else (match.group(1) if match else "")
    detail = (match.group(2) or "").strip() if match else ""
    summary = _extract_auth_summary(detail, api_key=api_key) if match else ""
    if summary:
        prefix = f"Laya HTTP {status} · "
        max_body = 120 - len(prefix)
        if len(summary) > max_body:
            summary = summary[:max(1, max_body - 1)].rstrip() + "…"
        return prefix + summary
    if status == "403":
        return "判断服务拒绝访问（HTTP 403）。"
    if status == "401":
        return "判断服务鉴权失败（HTTP 401）。"
    if status:
        return f"判断服务鉴权失败（HTTP {status}）。"
    return "判断服务鉴权失败。"


def safe_laya_client_error_reason(error: object, *, api_key: str = "") -> str:
    """Format a redacted, bridge-safe error reason for live test/preview payloads."""
    code = getattr(error, "code", "")
    raw_reason = str(getattr(error, "reason", error) or "")
    status_code = error_http_status(error)
    if code == "laya_auth_failed":
        return _safe_auth_error_summary(raw_reason, api_key=api_key, http_status=status_code)
    if code == "laya_http_error":
        match = _HTTP_REASON_RE.match(raw_reason.strip())
        if match:
            status = str(status_code) if status_code is not None else match.group(1)
            detail = _sanitize_auth_text(match.group(2) or "", api_key=api_key)[:200]
            return f"Laya HTTP {status}：{detail}" if detail else f"Laya HTTP {status}。"
        if status_code is not None:
            return f"Laya HTTP {status_code}。"
        return "Laya HTTP 服务返回错误。"
    cleaned = _sanitize_auth_text(raw_reason, api_key=api_key)
    return cleaned[:240] if cleaned else _safe_log_reason(code, raw_reason, http_status=status_code)


def _safe_log_reason(reason_code, reason, *, api_key: str = "", http_status: int | None = None):
    if reason_code == "laya_rule_skip":
        return reason if reason in _SAFE_SKIP_REASONS else "程序规则跳过。"
    if reason_code == "laya_http_error":
        if isinstance(http_status, int) and 100 <= http_status <= 599:
            return f"Laya HTTP {http_status}。"
        match = _HTTP_REASON_RE.match(str(reason or "").strip())
        return f"Laya HTTP {match.group(1)}。" if match else "Laya HTTP 服务返回错误。"
    if reason_code == "laya_auth_failed":
        return _safe_auth_error_summary(reason, api_key=api_key, http_status=http_status)
    if reason_code == "laya_disabled":
        return "Laya 当前未启用。"
    if reason_code == "laya_no_decision_fields":
        return "没有启用任何决策分类。"
    if reason_code == "laya_initializing":
        return "本地模型正在预热，本轮继续普通回复流程。"
    return _SAFE_FAILURE_REASONS.get(reason_code, "Laya 调用失败；详细信息请查看 AstrBot 开发者日志。")


def _diagnostic_json(value, limit, *, sort_keys=False):
    if value is None:
        return None
    try:
        encoded = json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=sort_keys)
    except (TypeError, ValueError, RecursionError):
        encoded = json.dumps({"unavailable": True}, separators=(",", ":"))
    if len(encoded) <= limit:
        return encoded
    preview = encoded[:max(0, limit - 100)]
    while True:
        bounded = json.dumps({"truncated": True, "preview": preview},
                             ensure_ascii=False, separators=(",", ":"))
        if len(bounded) <= limit:
            return bounded
        preview = preview[:len(preview) // 2]


def _write_failure_detail(error):
    """Describe a row the database refused without quoting the row.

    SQLite's own message names the table, column or CHECK that rejected the write
    (``CHECK constraint failed: mode IN ('local', 'remote')``) and never repeats
    the stored values, so it is the one piece of a rejected ledger write that an
    operator can act on. Anything else keeps its type name only.
    """

    if not isinstance(error, sqlite3.Error):
        return "-"
    detail = " ".join(str(error).split())
    return detail[:160] or "-"


def _intervention_trace(client):
    trace = getattr(client, "last_trace", None)
    if not isinstance(trace, dict):
        return None
    request = trace.get("request") if isinstance(trace.get("request"), dict) else {}
    response = trace.get("response") if isinstance(trace.get("response"), dict) else None
    processing = trace.get("processing") if isinstance(trace.get("processing"), dict) else {}
    return {
        "request": {"model": request.get("model"), "sent": request.get("sent") is True},
        "response": {"format": response.get("format")} if response else None,
        "processing": processing,
    }


def _apply_followup_confidence_gate(decision: LayaDecision, facts: dict, threshold: int):
    """Suppress weak automatic continuations using Laya's calibrated action score.

    The threshold is deliberately scoped to the two follow-up candidates. A
    direct mention or an ordinary interjection is not blocked by this setting;
    those paths keep their existing explicit switches. A missing confidence
    fails open because an older server must not silently stop normal replies.
    """
    reason = facts.get("candidate_reason") if type(facts) is dict else None
    if threshold <= 0 or reason not in _FOLLOWUP_REASONS or decision.action not in _FOLLOWUP_REPLY_ACTIONS:
        return decision, None
    gate = {"candidate_reason": reason, "threshold_percent": threshold,
            "original_action": decision.action}
    if decision.action_confidence is None:
        return decision, {**gate, "status": "confidence_unavailable"}
    confidence = decision.action_confidence
    gate.update({"action_confidence": round(confidence, 4),
                 "action_probability_percent": round(confidence * 100, 2)})
    if confidence * 100 >= threshold:
        return decision, {**gate, "status": "passed"}
    return replace(decision, action="silent"), {**gate, "status": "below_threshold",
                                                "effective_action": "silent"}


def _ledger_mode(mode):
    """Map newer logical backends onto an allowed CHECK value without rebuilding the table.

    ``laya_decision_events.mode`` carries a CHECK constraint for the three
    original backends (``local`` | ``remote`` | ``jev``), so ``workers_ai``,
    ``gemini_decision``, and ``astrbot`` share the ``remote`` column while
    recording ``logical_mode`` inside ``processing_json``.
    """
    return "remote" if mode in {"workers_ai", "gemini_decision", "astrbot"} else mode


_LEDGER_ALLOWED_SOURCES = frozenset({"conversation", "dashboard_preview", "probe", "role_intervention"})


def _ledger_source(source):
    """Map newer logical sources onto an allowed CHECK value without rebuilding the table.

    The exact logical source (for example ``private_debounce``) is stored inside
    ``processing_json.logical_source`` and restored when materializing events so
    existing SQLite databases record every call without a table migration.
    """
    return source if source in _LEDGER_ALLOWED_SOURCES else "conversation"


_SELECT_EVENT_COLUMNS = """SELECT event_id, origin_key, batch_id, source, status, mode, reason_code,
        reason, elapsed_ms, decision_json, enabled_fields_json, request_json, response_json,
        processing_json, observed_at
    FROM laya_decision_events"""
_SELECT_EVENT_COLUMNS_WITH_ROWID = """SELECT rowid AS _rowid, event_id, origin_key, batch_id, source,
        status, mode, reason_code, reason, elapsed_ms, decision_json, enabled_fields_json,
        request_json, response_json, processing_json, observed_at
    FROM laya_decision_events"""


def _top_k_cutoff(indexed_keys: list[tuple[str, int]], legacy_keys: list[tuple[str, int]],
                  limit: int) -> tuple[str, int] | None:
    """Return the lowest (observed_at, rowid) currently inside the top-k merged set."""
    if limit <= 0 or len(indexed_keys) + len(legacy_keys) < limit:
        return None
    merged = sorted([*indexed_keys, *legacy_keys], reverse=True)
    return merged[limit - 1]


def _scope_metadata(scope) -> dict | None:
    """Build a compact, secret-free scope attribution dictionary for processing_json."""
    if scope is None:
        return None
    if isinstance(scope, str):
        cleaned = scope.strip()
        return {"scope_key": cleaned} if cleaned else None
    if isinstance(scope, dict):
        scope_key = str(scope.get("scope_key") or "").strip()
        if not scope_key:
            try:
                scope_key = ScopeRef.restore(scope).key
            except (KeyError, TypeError, ValueError):
                scope_key = ""
        kind = str(scope.get("kind") or "").strip()
        native_id = str(scope.get("native_scope_id") or "").strip()
    else:
        raw_key = getattr(scope, "key", None)
        scope_key = str((raw_key() if callable(raw_key) else raw_key) or "").strip()
        kind_obj = getattr(scope, "kind", None)
        kind = str(getattr(kind_obj, "value", kind_obj) or "").strip()
        native_id = str(getattr(scope, "native_scope_id", None) or "").strip()
    result = {}
    if scope_key:
        result["scope_key"] = scope_key
    if kind:
        result["kind"] = kind
    if native_id:
        result["native_scope_id"] = native_id
    return result or None


def _parse_observation_scope(context_json_raw) -> dict | None:
    try:
        ctx = json.loads(context_json_raw) if context_json_raw else {}
    except (TypeError, ValueError):
        return None
    if not isinstance(ctx, dict):
        return None
    audience = ctx.get("audience")
    scope_doc = audience.get("scope") if isinstance(audience, dict) else None
    if not isinstance(scope_doc, dict):
        return None
    return _scope_metadata(scope_doc)


def _public_scope_info(scope_meta: dict | None, *, request_doc=None, source=None) -> dict:
    """Build read-only display metadata without leaking message content."""
    kind = ""
    native_id = ""
    if isinstance(scope_meta, dict):
        kind = str(scope_meta.get("kind") or "").strip()
        native_id = str(scope_meta.get("native_scope_id") or "").strip()
    if not kind and isinstance(request_doc, dict):
        raw_state = request_doc.get("state")
        state_obj = None
        if isinstance(raw_state, dict):
            state_obj = raw_state
        elif isinstance(raw_state, str) and raw_state.strip().startswith("{"):
            try:
                parsed = json.loads(raw_state)
                if isinstance(parsed, dict):
                    state_obj = parsed
            except (TypeError, ValueError):
                state_obj = None
        facts = state_obj.get("facts") if isinstance(state_obj, dict) else None
        if isinstance(facts, dict) and facts.get("scope_kind"):
            kind = str(facts["scope_kind"]).strip()
    if not kind:
        if source == "probe":
            kind = "test"
        elif source in ("role_intervention", "private_debounce", "private_reply_decision", "state_background_gate"):
            kind = "private"
    info = {}
    if kind:
        info["kind"] = kind
    if native_id:
        info["native_scope_id"] = native_id
    return info


class LayaDecisionService:
    def __init__(self, store: LayaSettingsStore, *, runtime=None, origin_key=None,
                 scope=None, client_factory=None, astrbot_context=None,
                 onnx_available_fn=None, record_ledger: bool = True,
                 mutate_breaker: bool = True, default_lane: str | None = None):
        self.store = store
        self.runtime = runtime
        self.origin_key = str(origin_key) if origin_key else None
        self.scope = scope
        self._scope_meta = _scope_metadata(scope)
        self.event_ref = None
        self.source = "conversation"
        self.client_factory = client_factory
        self.astrbot_context = astrbot_context
        self.onnx_available_fn = onnx_available_fn
        self.record_ledger = bool(record_ledger)
        self.mutate_breaker = bool(mutate_breaker)
        self.default_lane = normalize_laya_lane(default_lane) or LANE_REALTIME_CHAT
        self._last_recorded_event_id = None

    def set_trace(self, event_ref=None, source="conversation"):
        self.event_ref = event_ref
        self.source = source
        self._last_recorded_event_id = None

    def record_application(self, application):
        event_id = self._last_recorded_event_id
        if (not getattr(self, "record_ledger", True) or self.runtime is None or self.origin_key is None
                or not event_id or type(application) is not dict):
            return
        try:
            _LEDGER_WRITER.enqueue_application(self.runtime, self.origin_key, event_id, application)
            if not _LEDGER_WRITER.schedule_flush_offloop(self.runtime):
                _LEDGER_WRITER.flush(self.runtime)
        except Exception as error:
            logger.warning("Laya 决策应用结果写入失败 code=%s detail=%s",
                           type(error).__name__, _write_failure_detail(error))

    async def record_application_async(self, application):
        event_id = self._last_recorded_event_id
        if (not getattr(self, "record_ledger", True) or self.runtime is None or self.origin_key is None
                or not event_id or type(application) is not dict):
            return
        try:
            await _LEDGER_WRITER.enqueue_application_and_flush_async(
                self.runtime, self.origin_key, event_id, application,
            )
        except Exception as error:
            logger.warning("Laya 决策应用结果写入失败 code=%s detail=%s",
                           type(error).__name__, _write_failure_detail(error))

    def _breaker_state_for_values(self, values: dict, *, lane: str | None = None) -> dict:
        default_threshold = int(values.get("breaker_failure_threshold") or 3)
        default_cooldown = float(values.get("breaker_cooldown_seconds") or 15.0)
        breaker_fn = getattr(self.client_factory, "breaker_status", None)
        if not callable(breaker_fn):
            return _default_breaker_snapshot(
                failure_threshold=default_threshold,
                cooldown_seconds=default_cooldown,
            )
        resolved_lane = normalize_laya_lane(lane) or LANE_REALTIME_CHAT
        lane_isolation = bool(values.get("lane_isolation_enabled", True))
        try:
            kwargs = {
                "mode": values.get("mode", "local"),
                "endpoint": values.get("endpoint", ""),
                "proxy": values.get("proxy", ""),
                "api_key": values.get("api_key", ""),
                "astrbot_provider_id": values.get("astrbot_provider_id", ""),
            }
            if getattr(self.client_factory, "supports_lane_isolation", False):
                kwargs["lane"] = resolved_lane
                kwargs["lane_isolation_enabled"] = lane_isolation
            snap = breaker_fn(**kwargs)
            if isinstance(snap, dict):
                return {
                    "state": str(snap.get("state") or "closed"),
                    "cooldown_remaining_seconds": round(max(0.0, float(snap.get("cooldown_remaining_seconds") or 0.0)), 2),
                    "consecutive_failures": int(snap.get("consecutive_failures") or 0),
                    "last_error_code": str(snap.get("last_error_code") or ""),
                    "failure_threshold": int(snap.get("failure_threshold") or default_threshold),
                    "cooldown_seconds": float(snap.get("cooldown_seconds") or default_cooldown),
                }
        except Exception:
            pass
        return _default_breaker_snapshot(
            failure_threshold=default_threshold,
            cooldown_seconds=default_cooldown,
        )

    def breaker_state(self, *, lane: str | None = None) -> dict:
        """Return a secret-free snapshot of the active endpoint+lane circuit breaker."""
        if not callable(getattr(self.client_factory, "breaker_status", None)):
            return _default_breaker_snapshot()
        try:
            raw_fast = getattr(self.store, "raw_fast", None)
            values = raw_fast() if callable(raw_fast) else self.store.raw()
            return self._breaker_state_for_values(values, lane=lane)
        except Exception:
            pass
        return _default_breaker_snapshot()

    def lane_breaker_states(self) -> dict[str, dict]:
        """Return secret-free circuit breaker snapshots for all three Laya lanes."""
        try:
            raw_fast = getattr(self.store, "raw_fast", None)
            values = raw_fast() if callable(raw_fast) else self.store.raw()
            return {
                lane: self._breaker_state_for_values(values, lane=lane)
                for lane in ALL_LAYA_LANES
            }
        except Exception:
            return {lane: _default_breaker_snapshot() for lane in ALL_LAYA_LANES}

    def is_ready_fast(self, *, lane: str | None = None) -> bool:
        """Pure-memory readiness check for hot paths (0 DB queries, 0 disk/HF scans)."""
        try:
            raw_fast = getattr(self.store, "raw_fast", None)
            values = raw_fast() if callable(raw_fast) else self.store.raw()
        except Exception:
            return False
        if not isinstance(values, dict) or values.get("enabled") is not True:
            return False
        mode = str(values.get("mode") or "")
        if mode not in MODE_MODELS:
            return False
        if mode == "local":
            fast_local = getattr(self.client_factory, "runtime_ready_fast", None)
            if callable(fast_local):
                try:
                    if not fast_local(local_model_path=str(values.get("local_model_path") or "")):
                        return False
                except Exception:
                    return False
            else:
                return False
        elif mode == "astrbot":
            if self.astrbot_context is None:
                return False
            catalog_fn = getattr(self.client_factory, "astrbot_decision_catalog", None)
            if not callable(catalog_fn):
                return False
            try:
                catalog = catalog_fn(self.astrbot_context)
            except Exception:
                return False
            if not isinstance(catalog, dict):
                return False
            providers = catalog.get("providers")
            if catalog.get("available") is not True and not (isinstance(providers, list) and providers):
                return False
            selected = str(values.get("astrbot_provider_id") or "").strip()
            if selected and isinstance(providers, list):
                if not any(isinstance(item, dict) and item.get("id") == selected for item in providers):
                    return False
        elif mode != "gemini_decision":
            if not str(values.get("endpoint") or "").strip():
                return False
        breaker = self._breaker_state_for_values(values, lane=lane)
        if str(breaker.get("state") or "closed") == "open":
            return False
        return True

    def health_24h(self, *, window_hours: int = 24) -> dict:
        """Compute 24h rolling latency, error rate, and top active modules from the ledger."""
        hours = max(1, int(window_hours))
        empty = _default_health_24h(hours)
        if self.runtime is None:
            return empty
        try:
            flush_laya_ledger(self.runtime)
            cutoff = (datetime.now(timezone.utc) - timedelta(hours=hours)).isoformat()
            rows = self.runtime.read_all(
                """SELECT source, status, elapsed_ms, processing_json
                   FROM laya_decision_events
                   WHERE observed_at >= ? AND status IN ('ok', 'failed')""",
                (cutoff,),
            )
        except Exception:
            return empty
        if not rows:
            return empty
        total_calls = 0
        ok_calls = 0
        latencies: list[int] = []
        module_counts: Counter[str] = Counter()
        for row in rows:
            total_calls += 1
            if row["status"] == "ok":
                ok_calls += 1
            raw_ms = row["elapsed_ms"]
            if isinstance(raw_ms, (int, float)) and not isinstance(raw_ms, bool) and raw_ms >= 0:
                latencies.append(int(round(raw_ms)))
            logical_source = str(row["source"] or "conversation").strip() or "conversation"
            raw_proc = row["processing_json"]
            if isinstance(raw_proc, str) and '"logical_source"' in raw_proc:
                try:
                    proc_doc = json.loads(raw_proc)
                    if isinstance(proc_doc, dict) and isinstance(proc_doc.get("logical_source"), str):
                        candidate = proc_doc["logical_source"].strip()
                        if candidate:
                            logical_source = candidate
                except (TypeError, ValueError):
                    pass
            module_counts[logical_source] += 1
        if total_calls <= 0:
            return empty
        latencies.sort()
        failed_calls = max(0, total_calls - ok_calls)
        top_modules = [
            {
                "source": source_name,
                "count": count,
                "share": round(count / total_calls, 4),
            }
            for source_name, count in sorted(module_counts.items(), key=lambda item: (-item[1], item[0]))[:3]
        ]
        return {
            "window_hours": hours,
            "total_calls": total_calls,
            "ok_calls": ok_calls,
            "error_rate": round(failed_calls / total_calls, 4),
            "p50_ms": _percentile_ms(latencies, 0.50),
            "p95_ms": _percentile_ms(latencies, 0.95),
            "top_modules": top_modules,
        }

    def _backend_multimodal_capabilities(self, values: dict) -> dict:
        disabled = {
            "supported": False,
            "kind": "none",
            "max_images": 0,
            "single_question": False,
            "is_small_jev": False,
            "model": str(values.get("remote_model") or MODE_MODELS.get(str(values.get("mode") or ""), "")),
            "negative_cached": False,
            "negative_cache_remaining_seconds": 0.0,
        }
        try:
            client = self._client(values)
        except Exception:
            return disabled
        caps = getattr(client, "multimodal_image_capabilities", None)
        if isinstance(caps, dict):
            return dict(caps)
        if bool(getattr(client, "supports_multimodal_images", False)):
            return {**disabled, "supported": True, "kind": str(values.get("mode") or "unknown")}
        return disabled

    def _backend_supports_multimodal(self, values: dict) -> bool:
        if values.get("multimodal_image_enabled", True) is False:
            return False
        caps = self._backend_multimodal_capabilities(values)
        if caps.get("supported") is True:
            return True
        if str(values.get("mode") or "") == "gemini_decision" and not caps.get("negative_cached"):
            return True
        return False

    def _endpoint_configured(self, status: dict) -> bool:
        mode = str(status.get("mode") or "")
        if mode == "local":
            return bool(status.get("package_installed") and status.get("model_cache_ready"))
        if mode == "gemini_decision":
            return True
        if mode == "astrbot":
            catalog = status.get("astrbot_decision")
            if not isinstance(catalog, dict):
                return False
            if catalog.get("available") is True:
                return True
            providers = catalog.get("providers")
            return bool(isinstance(providers, list) and providers)
        return bool(str(status.get("endpoint") or "").strip())

    def _onnx_available(self) -> bool:
        if callable(self.onnx_available_fn):
            try:
                return bool(self.onnx_available_fn())
            except Exception:
                return False
        return _onnx_packages_available()

    def readiness_status(self) -> dict:
        """Read local configuration and runtime readiness without flushing the ledger."""
        status = self.store.read()
        runtime_status = getattr(self.client_factory, "runtime_status", None)
        if status["mode"] == "local" and callable(runtime_status):
            status.update(runtime_status(local_model_path=status["local_model_path"]))
        catalog_fn = getattr(self.client_factory, "astrbot_decision_catalog", None)
        if callable(catalog_fn) and self.astrbot_context is not None:
            status["astrbot_decision"] = catalog_fn(self.astrbot_context)
        try:
            raw_values = self.store.raw()
        except Exception:
            raw_values = status
        mm_caps = self._backend_multimodal_capabilities(raw_values)
        status["multimodal_capabilities"] = mm_caps
        status["supports_multimodal"] = self._backend_supports_multimodal(raw_values)
        ctx_limits = self.context_limits(raw_values)
        status["capability_tier"] = ctx_limits["tier"]
        status["context_limits"] = ctx_limits
        status["onnx_available"] = self._onnx_available()
        status["endpoint_configured"] = self._endpoint_configured(status)
        status["breaker"] = self.breaker_state(lane=LANE_REALTIME_CHAT)
        status["lane_breakers"] = {
            lane: self._breaker_state_for_values(raw_values, lane=lane)
            for lane in ALL_LAYA_LANES
        }
        return status

    def reset_breakers(self) -> dict:
        """Manually reset all Laya circuit breakers and return refreshed status."""
        reset_fn = getattr(self.client_factory, "reset_breakers", None)
        if callable(reset_fn):
            try:
                reset_fn()
            except Exception:
                pass
        return self.status()

    def reset_multimodal_cache(self) -> dict:
        """Manually clear the 30-minute multimodal unsupported negative cache and return status."""
        reset_fn = getattr(self.client_factory, "reset_multimodal_cache", None)
        if callable(reset_fn):
            try:
                reset_fn()
            except Exception:
                pass
        return self.status()

    def status(self) -> dict:
        status = self.readiness_status()
        status["health_24h"] = self.health_24h()
        return status

    def save(self, revision, changes) -> dict:
        saved = self.store.update(revision, changes)
        reset_fn = getattr(self.client_factory, "reset_breakers", None)
        if callable(reset_fn):
            try:
                reset_fn()
            except Exception:
                pass
        return saved

    def _client(self, values: dict, *, lane: str | None = None) -> LayaDecisionClient:
        if values["mode"] not in {"local", "gemini_decision", "astrbot"} and not values["endpoint"].strip():
            raise LayaClientError("laya_endpoint_missing",
                                  "远程、Jev 或 Workers AI 模式需要填写判断服务地址")
        if self.client_factory is None:
            raise LayaClientError("laya_client_unavailable", "Laya 执行适配器暂不可用，本轮继续普通回复流程")
        kwargs = {
            "mode": values["mode"],
            "endpoint": values["endpoint"],
            "local_model_path": values["local_model_path"],
            "api_key": values["api_key"],
            "proxy": values.get("proxy", ""),
            "timeout_seconds": values["timeout_seconds"],
            "request_format": values.get("request_format", "native"),
            # An empty operator field must fall back to the backend's
            # own pinned model, which the client resolves from
            # MODE_MODELS; naming one here would override Jev and
            # Workers AI with the local checkpoint's name.
            "model": values.get("remote_model", "").strip(),
        }
        if getattr(self.client_factory, "supports_astrbot_context", False) or values["mode"] == "astrbot":
            kwargs["astrbot_context"] = self.astrbot_context
            kwargs["astrbot_provider_id"] = str(values.get("astrbot_provider_id") or "").strip()
        if not self.mutate_breaker and getattr(self.client_factory, "supports_mutate_breaker", False):
            kwargs["mutate_breaker"] = False
        if getattr(self.client_factory, "supports_lane_isolation", False):
            kwargs["lane"] = normalize_laya_lane(lane) or self.default_lane
            kwargs["lane_isolation_enabled"] = bool(values.get("lane_isolation_enabled", True))
            fg_conc = values.get("foreground_max_concurrency", 8)
            if isinstance(fg_conc, int) and not isinstance(fg_conc, bool):
                kwargs["foreground_max_concurrency"] = fg_conc
        if getattr(self.client_factory, "supports_question_chunking", False):
            max_q = values.get("max_questions_per_request", 0)
            if isinstance(max_q, int) and not isinstance(max_q, bool):
                kwargs["max_questions_per_request"] = max_q
            max_bt = values.get("max_batch_tokens", 0)
            if isinstance(max_bt, int) and not isinstance(max_bt, bool):
                kwargs["max_batch_tokens"] = max_bt
        if getattr(self.client_factory, "supports_extended_transport", False):
            for knob_key in DECISION_CONTEXT_KNOB_LIMITS:
                knob_val = values.get(knob_key, 0)
                if isinstance(knob_val, int) and not isinstance(knob_val, bool):
                    kwargs[knob_key] = knob_val
            kwargs["multimodal_image_enabled"] = bool(values.get("multimodal_image_enabled", True))
            bg_conc = values.get("background_max_concurrency", 2)
            if isinstance(bg_conc, int) and not isinstance(bg_conc, bool):
                kwargs["background_max_concurrency"] = bg_conc
            b_thr = values.get("breaker_failure_threshold", 3)
            if isinstance(b_thr, int) and not isinstance(b_thr, bool):
                kwargs["breaker_failure_threshold"] = b_thr
            b_cd = values.get("breaker_cooldown_seconds", 15)
            if isinstance(b_cd, int) and not isinstance(b_cd, bool):
                kwargs["breaker_cooldown_seconds"] = b_cd
            retries = values.get("max_retries", 0)
            if isinstance(retries, int) and not isinstance(retries, bool):
                kwargs["max_retries"] = retries
            headers = values.get("custom_headers")
            if isinstance(headers, dict) and headers:
                kwargs["custom_headers"] = dict(headers)
        return self.client_factory(**kwargs)

    def _fallback_values(self, values: dict) -> dict | None:
        """Build a fallback client config when a backup provider/endpoint is configured."""
        fb_pid = str(values.get("fallback_astrbot_provider_id") or "").strip()
        fb_mode = str(values.get("fallback_mode") or "").strip()
        fb_endpoint = str(values.get("fallback_endpoint") or "").strip()
        fb_model = str(values.get("fallback_remote_model") or "").strip()
        fb_key = str(values.get("fallback_api_key") or "").strip()
        if not (fb_pid or fb_mode or fb_endpoint):
            return None
        resolved_mode = fb_mode or ("astrbot" if fb_pid else values["mode"])
        if resolved_mode not in MODE_MODELS:
            return None
        if resolved_mode == "astrbot":
            if not fb_pid or (values["mode"] == "astrbot" and fb_pid == str(values.get("astrbot_provider_id") or "").strip()):
                return None
            return {
                **values,
                "mode": "astrbot",
                "astrbot_provider_id": fb_pid,
                "remote_model": fb_model or "",
            }
        if resolved_mode not in {"local", "gemini_decision"} and not fb_endpoint:
            return None
        if resolved_mode == values["mode"] and fb_endpoint == str(values.get("endpoint") or "").strip() and fb_model == str(values.get("remote_model") or "").strip():
            return None
        return {
            **values,
            "mode": resolved_mode,
            "endpoint": fb_endpoint or (values.get("endpoint") if resolved_mode == "gemini_decision" else ""),
            "api_key": fb_key or values.get("api_key", ""),
            "remote_model": fb_model or values.get("remote_model", ""),
            "astrbot_provider_id": "",
        }

    @staticmethod
    def _is_fallback_eligible_error(error: LayaClientError) -> bool:
        return error.code in {
            "laya_circuit_open",
            "laya_inference_timeout",
            "laya_transport_failed",
            "laya_http_error",
            "laya_auth_failed",
            "laya_astrbot_provider_error",
            "laya_astrbot_provider_unavailable",
        }

    async def _run_with_fallback(
        self,
        values: dict,
        runner,
        *,
        lane: str | None = None,
        state_holder: dict | None = None,
    ):
        """Run ``runner(client, target_values, is_fallback)`` with automatic fallback failover."""
        active_values = values
        client = self._client(values, lane=lane) if lane is not None else self._client(values)
        if state_holder is not None:
            state_holder["client"] = client
            state_holder["values"] = active_values
        try:
            result = await runner(client, values, False)
            return result, client, active_values
        except LayaClientError as primary_error:
            fb_values = (
                self._fallback_values(values)
                if self._is_fallback_eligible_error(primary_error)
                else None
            )
            if fb_values is None:
                raise
            fb_client = self._client(fb_values, lane=lane) if lane is not None else self._client(fb_values)
            active_values = fb_values
            if state_holder is not None:
                state_holder["client"] = fb_client
                state_holder["values"] = active_values
            result = await runner(fb_client, fb_values, True)
            return result, fb_client, active_values

    @staticmethod
    def _should_strip_images_on_fallback(
        primary_values: dict,
        fallback_values: dict,
        fallback_client: object,
        *,
        images,
        question_count: int,
    ) -> bool:
        """Return True when failover from multimodal primary to fallback should drop images cleanly."""
        if not images:
            return False
        if not getattr(fallback_client, "supports_multimodal_images", False):
            return True
        primary_mode = str(primary_values.get("mode") or "").strip().lower()
        fb_mode = str(fallback_values.get("mode") or "").strip().lower()
        # Text-only / SystemOne relays (e.g. StarBridge jev-latest) should never receive
        # GD2 multi-image/multi-head payloads during failover.
        if primary_mode == "gemini_decision" and fb_mode != "gemini_decision":
            if fb_mode in {"remote", "jev", "workers_ai", "local"}:
                return True
        caps = getattr(fallback_client, "multimodal_image_capabilities", None)
        if isinstance(caps, dict):
            if caps.get("supported") is False:
                return True
            if caps.get("single_question") and question_count > 1:
                return True
            max_imgs = caps.get("max_images")
            if isinstance(max_imgs, int) and max_imgs > 0:
                try:
                    if len(images) > max_imgs:
                        return True
                except TypeError:
                    pass
        return False

    def supports_multimodal_images(self) -> bool:
        """Whether the active enabled Laya backend supports native inline images."""
        try:
            values = self.store.raw()
        except Exception:
            return False
        if not values.get("enabled"):
            return False
        if values.get("mode") == "gemini_decision":
            return True
        try:
            client = self._client(values)
        except Exception:
            return False
        return bool(getattr(client, "supports_multimodal_images", False))

    async def _read_store_raw(self) -> dict:
        return await asyncio.to_thread(self.store.raw)

    async def test(self) -> dict:
        values = await self._read_store_raw()
        started = perf_counter()
        test_values = {**values, "decision_fields": {name: True for name in values["decision_fields"]}}
        client = None
        try:
            client = self._client(values)
            result = await client.probe(enabled_fields=test_values["decision_fields"])
        except LayaClientError as error:
            http_status = error_http_status(error)
            await self._record_async(test_values, "failed", round((perf_counter() - started) * 1000),
                                     reason_code=error.code, reason=error.reason,
                                     trace=getattr(client, "last_trace", None),
                                     http_status=http_status)
            raise
        decision = result.document()
        await self._record_async(test_values, "ok", round((perf_counter() - started) * 1000), decision=decision,
                                 trace=getattr(client, "last_trace", None))
        return {"status": "ok", "mode": values["mode"],
                "default_model": values["remote_model"] or MODE_MODELS[values["mode"]],
                "decision": decision}

    async def decide(self, facts: dict, *, action_only=False, only_fields=None,
                     timeout_seconds: float | None = None) -> dict:
        values = await self._read_store_raw()
        if not values["enabled"]:
            await self._record_async(values, "skipped", 0, reason_code="laya_disabled")
            return {"status": "skipped", "reason": "laya_disabled"}
        allowed_fields = frozenset({"action"}) if action_only else (
            frozenset(only_fields) if only_fields is not None else None
        )
        fields = {name: enabled and (allowed_fields is None or name in allowed_fields)
                  for name, enabled in values["decision_fields"].items()}
        if not any(fields.values()):
            await self._record_async(values, "skipped", 0, reason_code="laya_no_decision_fields",
                                     enabled_fields=fields)
            return {"status": "skipped", "reason": "laya_no_decision_fields"}
        started = perf_counter()
        client = None
        active_values = values
        try:
            client = self._client(values)
            if timeout_seconds is not None:
                result = await client.decide(facts, enabled_fields=fields, timeout_seconds=timeout_seconds)
            else:
                result = await client.decide(facts, enabled_fields=fields)
        except LayaClientError as error:
            fb_values = self._fallback_values(values) if self._is_fallback_eligible_error(error) else None
            if fb_values is not None:
                try:
                    fb_client = self._client(fb_values)
                    if timeout_seconds is not None:
                        result = await fb_client.decide(facts, enabled_fields=fields, timeout_seconds=timeout_seconds)
                    else:
                        result = await fb_client.decide(facts, enabled_fields=fields)
                    client = fb_client
                    active_values = fb_values
                    error = None
                except LayaClientError as fb_error:
                    error = fb_error
            if error is not None:
                if error.code in {"laya_initializing", "laya_gpu_unavailable", "laya_circuit_open"}:
                    await self._record_async(values, "skipped", round((perf_counter() - started) * 1000),
                                             reason_code=error.code, reason=error.reason,
                                             trace=getattr(client, "last_trace", None), enabled_fields=fields)
                    return {"status": "skipped", "reason": error.code}
                if error.code == "laya_rule_skip":
                    await self._record_async(values, "skipped", round((perf_counter() - started) * 1000),
                                             reason_code=error.code, reason=_safe_log_reason(error.code, error.reason),
                                             trace=getattr(client, "last_trace", None), enabled_fields=fields)
                    return {"status": "skipped", "reason": error.reason}
                http_status = error_http_status(error)
                await self._record_async(values, "failed", round((perf_counter() - started) * 1000),
                                         reason_code=error.code,
                                         reason=_safe_log_reason(error.code, error.reason, api_key=str(values.get("api_key") or ""),
                                                                 http_status=http_status),
                                         trace=getattr(client, "last_trace", None), enabled_fields=fields,
                                         http_status=http_status)
                raise
        except Exception as error:
            await self._record_async(values, "failed", round((perf_counter() - started) * 1000),
                                     reason_code=type(error).__name__, reason=_safe_log_reason(type(error).__name__, str(error)),
                                     trace=getattr(client, "last_trace", None), enabled_fields=fields)
            raise
        decision, confidence_gate = (
            _apply_followup_confidence_gate(result, facts, values["followup_confidence_threshold"])
            if fields.get("action") else (result, None)
        )
        decision_document = decision.document()
        elapsed_ms = round((perf_counter() - started) * 1000)
        trace = getattr(client, "last_trace", None)
        if confidence_gate is not None and isinstance(trace, dict):
            trace = {**trace, "processing": dict(trace.get("processing") or {})}
            trace["processing"]["confidence_gate"] = confidence_gate
            trace["processing"]["model_decision"] = result.document()
            trace["processing"]["effective_decision"] = decision_document
        await self._record_async(active_values, "ok", elapsed_ms, decision=decision_document, trace=trace,
                                 enabled_fields=fields)
        response = {"status": "ok", "decision": decision_document, "mode": active_values["mode"],
                    "elapsed_ms": elapsed_ms, "enabled_fields": fields,
                    "action_confidence": result.action_confidence}
        if result.reply_now_confidence is not None:
            response["reply_now_confidence"] = result.reply_now_confidence
            response["confidences"] = {"reply_now": result.reply_now_confidence}
        if confidence_gate is not None:
            response["confidence_gate"] = confidence_gate
        if confidence_gate is not None and confidence_gate["status"] == "below_threshold":
            response["reason"] = "laya_followup_confidence_below_threshold"
        return response

    async def classify_intervention(self, facts: dict) -> dict:
        """Use one bounded Laya question after the host has checked permission."""
        values = await self._read_store_raw()
        if not values["enabled"]:
            await self._record_async(values, "skipped", 0, reason_code="laya_disabled")
            return {"status": "skipped", "reason": "laya_disabled"}
        started = perf_counter()
        holder: dict = {"client": None, "values": values}
        try:
            choice, client, active_values = await self._run_with_fallback(
                values,
                lambda c, _v, _fb: c.classify_intervention(facts),
                lane=LANE_BACKGROUND_COMPANION,
                state_holder=holder,
            )
        except LayaClientError as error:
            client = holder["client"]
            if error.code in {"laya_initializing", "laya_gpu_unavailable", "laya_circuit_open"}:
                await self._record_async(values, "skipped", round((perf_counter() - started) * 1000),
                    reason_code=error.code, reason=error.reason, trace=_intervention_trace(client))
                return {"status": "skipped", "reason": error.code}
            http_status = error_http_status(error)
            await self._record_async(values, "failed", round((perf_counter() - started) * 1000),
                reason_code=error.code,
                reason=_safe_log_reason(error.code, error.reason, api_key=str(values.get("api_key") or ""),
                                        http_status=http_status),
                trace=_intervention_trace(client),
                http_status=http_status)
            raise
        except Exception as error:
            client = holder["client"]
            await self._record_async(values, "failed", round((perf_counter() - started) * 1000),
                reason_code=type(error).__name__, reason=_safe_log_reason(type(error).__name__, str(error)),
                trace=_intervention_trace(client))
            raise
        elapsed_ms = round((perf_counter() - started) * 1000)
        result = {"intervention_need": choice}
        await self._record_async(active_values, "ok", elapsed_ms, decision=result, trace=_intervention_trace(client))
        return {"status": "ok", **result, "mode": active_values["mode"], "elapsed_ms": elapsed_ms}

    async def classify_turn_completeness(self, facts: dict, *,
                                         timeout_seconds: float | None = None) -> dict:
        """Run a single-head turn_state Laya check for private continuous-input debounce."""
        values = await self._read_store_raw()
        if not values["enabled"]:
            await self._record_async(values, "skipped", 0, reason_code="laya_disabled")
            return {"status": "skipped", "reason": "laya_disabled"}
        started = perf_counter()
        holder: dict = {"client": None, "values": values}

        async def _call(c, _v, _fb):
            if timeout_seconds is not None:
                return await c.classify_turn_completeness(facts, timeout_seconds=timeout_seconds)
            return await c.classify_turn_completeness(facts)

        try:
            choice, client, active_values = await self._run_with_fallback(
                values, _call, state_holder=holder,
            )
        except LayaClientError as error:
            client = holder["client"]
            if error.code in {"laya_initializing", "laya_gpu_unavailable", "laya_circuit_open"}:
                await self._record_async(values, "skipped", round((perf_counter() - started) * 1000),
                    reason_code=error.code, reason=error.reason, trace=_intervention_trace(client))
                return {"status": "skipped", "reason": error.code}
            http_status = error_http_status(error)
            await self._record_async(values, "failed", round((perf_counter() - started) * 1000),
                reason_code=error.code,
                reason=_safe_log_reason(error.code, error.reason, api_key=str(values.get("api_key") or ""),
                                        http_status=http_status),
                trace=_intervention_trace(client),
                http_status=http_status)
            raise
        except Exception as error:
            client = holder["client"]
            await self._record_async(values, "failed", round((perf_counter() - started) * 1000),
                reason_code=type(error).__name__, reason=_safe_log_reason(type(error).__name__, str(error)),
                trace=_intervention_trace(client))
            raise
        elapsed_ms = round((perf_counter() - started) * 1000)
        result = {"turn_state": choice}
        await self._record_async(active_values, "ok", elapsed_ms, decision=result, trace=_intervention_trace(client))
        return {"status": "ok", **result, "mode": active_values["mode"], "elapsed_ms": elapsed_ms}

    async def classify_multimodal_gate(
        self,
        facts: dict,
        *,
        question_key: str,
        timeout_seconds: float | None = None,
    ) -> dict:
        """Run a single-head multimodal trigger gate micro-check via Laya/JEV."""
        values = await self._read_store_raw()
        if not values["enabled"]:
            await self._record_async(values, "skipped", 0, reason_code="laya_disabled")
            return {"status": "skipped", "reason": "laya_disabled"}
        started = perf_counter()
        holder: dict = {"client": None, "values": values}

        async def _call(c, _v, _fb):
            classify = getattr(c, "classify_multimodal_gate", None)
            if not callable(classify):
                return None, "laya_multimodal_gate_unsupported"
            if timeout_seconds is not None:
                return await classify(facts, question_key=question_key, timeout_seconds=timeout_seconds), None
            return await classify(facts, question_key=question_key), None

        try:
            (choice, skip_code), client, active_values = await self._run_with_fallback(
                values, _call, state_holder=holder,
            )
            if skip_code is not None:
                await self._record_async(values, "skipped", round((perf_counter() - started) * 1000),
                                         reason_code=skip_code)
                return {"status": "skipped", "reason": skip_code}
        except LayaClientError as error:
            client = holder["client"]
            if error.code in {"laya_initializing", "laya_gpu_unavailable", "laya_endpoint_missing", "laya_circuit_open"}:
                await self._record_async(values, "skipped", round((perf_counter() - started) * 1000),
                    reason_code=error.code, reason=error.reason, trace=_intervention_trace(client))
                return {"status": "skipped", "reason": error.code}
            http_status = error_http_status(error)
            await self._record_async(values, "failed", round((perf_counter() - started) * 1000),
                reason_code=error.code,
                reason=_safe_log_reason(error.code, error.reason, api_key=str(values.get("api_key") or ""),
                                        http_status=http_status),
                trace=_intervention_trace(client),
                http_status=http_status)
            raise
        except Exception as error:
            client = holder["client"]
            await self._record_async(values, "failed", round((perf_counter() - started) * 1000),
                reason_code=type(error).__name__, reason=_safe_log_reason(type(error).__name__, str(error)),
                trace=_intervention_trace(client))
            raise
        elapsed_ms = round((perf_counter() - started) * 1000)
        result = {question_key: choice}
        await self._record_async(active_values, "ok", elapsed_ms, decision=result, trace=_intervention_trace(client))
        return {"status": "ok", **result, "mode": active_values["mode"], "elapsed_ms": elapsed_ms}

    async def classify_passive_posture(self, facts: dict, *,
                                       timeout_seconds: float | None = None) -> dict:
        """Run a single-head float32-safe turn_posture Laya check for passive chat cadence."""
        values = await self._read_store_raw()
        if not values["enabled"]:
            await self._record_async(values, "skipped", 0, reason_code="laya_disabled")
            return {"status": "skipped", "reason": "laya_disabled"}
        started = perf_counter()
        holder: dict = {"client": None, "values": values}

        async def _call(c, _v, _fb):
            if timeout_seconds is not None:
                return await c.classify_passive_posture(facts, timeout_seconds=timeout_seconds)
            return await c.classify_passive_posture(facts)

        try:
            choice, client, active_values = await self._run_with_fallback(
                values, _call, state_holder=holder,
            )
        except LayaClientError as error:
            client = holder["client"]
            if error.code in {"laya_initializing", "laya_gpu_unavailable", "laya_circuit_open"}:
                await self._record_async(values, "skipped", round((perf_counter() - started) * 1000),
                                         reason_code=error.code, reason=error.reason, trace=_intervention_trace(client))
                return {"status": "skipped", "reason": error.code}
            http_status = error_http_status(error)
            await self._record_async(values, "failed", round((perf_counter() - started) * 1000),
                                     reason_code=error.code,
                                     reason=_safe_log_reason(error.code, error.reason, api_key=str(values.get("api_key") or ""),
                                                             http_status=http_status),
                                     trace=_intervention_trace(client),
                                     http_status=http_status)
            raise
        except Exception as error:
            client = holder["client"]
            await self._record_async(values, "failed", round((perf_counter() - started) * 1000),
                                     reason_code=type(error).__name__, reason=_safe_log_reason(type(error).__name__, str(error)),
                                     trace=_intervention_trace(client))
            raise
        elapsed_ms = round((perf_counter() - started) * 1000)
        trace = _intervention_trace(client)
        confidence = (trace or {}).get("processing", {}).get("confidence") if isinstance(trace, dict) else None
        result = {"turn_posture": choice}
        await self._record_async(active_values, "ok", elapsed_ms, decision=result, trace=trace)
        return {
            "status": "ok",
            **result,
            "confidence": confidence,
            "mode": active_values["mode"],
            "elapsed_ms": elapsed_ms,
        }

    async def classify_poke_action(self, facts: dict, *,
                                   timeout_seconds: float | None = None) -> dict:
        """Run a fast single-pass poke_action (+ optional poke_back_intensity) classification via Laya/JEV."""
        values = await self._read_store_raw()
        if not values["enabled"]:
            await self._record_async(values, "skipped", 0, reason_code="laya_disabled")
            return {"status": "skipped", "reason": "laya_disabled"}
        started = perf_counter()
        holder: dict = {"client": None, "values": values}

        async def _call(c, _v, _fb):
            dual_fn = getattr(c, "classify_poke_decision", None)
            if isinstance(facts, dict) and facts.get("super_poke_enabled") is True and callable(dual_fn):
                if timeout_seconds is not None:
                    dual = await dual_fn(facts, timeout_seconds=timeout_seconds)
                else:
                    dual = await dual_fn(facts)
                return (
                    dual["poke_action"],
                    str(dual.get("poke_back_intensity") or "normal"),
                    bool(dual.get("intensity_from_semantic", False)),
                )
            if timeout_seconds is not None:
                c_choice = await c.classify_poke_action(facts, timeout_seconds=timeout_seconds)
            else:
                c_choice = await c.classify_poke_action(facts)
            return (c_choice, "normal", False)

        try:
            (choice, intensity, intensity_from_semantic), client, active_values = await self._run_with_fallback(
                values, _call, lane=LANE_REALTIME_CHAT, state_holder=holder,
            )
        except LayaClientError as error:
            client = holder["client"]
            if error.code in {"laya_initializing", "laya_gpu_unavailable", "laya_circuit_open"}:
                await self._record_async(values, "skipped", round((perf_counter() - started) * 1000),
                    reason_code=error.code, reason=error.reason, trace=_intervention_trace(client))
                return {"status": "skipped", "reason": error.code}
            http_status = error_http_status(error)
            await self._record_async(values, "failed", round((perf_counter() - started) * 1000),
                reason_code=error.code,
                reason=_safe_log_reason(error.code, error.reason, api_key=str(values.get("api_key") or ""),
                                        http_status=http_status),
                trace=_intervention_trace(client),
                http_status=http_status)
            raise
        except Exception as error:
            client = holder["client"]
            await self._record_async(values, "failed", round((perf_counter() - started) * 1000),
                reason_code=type(error).__name__, reason=_safe_log_reason(type(error).__name__, str(error)),
                trace=_intervention_trace(client))
            raise
        elapsed_ms = round((perf_counter() - started) * 1000)
        result = {"poke_action": choice}
        if intensity_from_semantic:
            result["poke_back_intensity"] = intensity
        await self._record_async(active_values, "ok", elapsed_ms, decision=result, trace=_intervention_trace(client))
        return {
            "status": "ok",
            "poke_action": choice,
            "poke_back_intensity": intensity,
            "intensity_from_semantic": intensity_from_semantic,
            "mode": active_values["mode"],
            "elapsed_ms": elapsed_ms,
        }

    async def classify_poke_context_gate(self, facts: dict, *,
                                         timeout_seconds: float | None = None) -> dict:
        """Run a fast boolean pre-gate before Stream B generative LLM."""
        values = await self._read_store_raw()
        if not values["enabled"]:
            await self._record_async(values, "skipped", 0, reason_code="laya_disabled")
            return {"status": "skipped", "reason": "laya_disabled"}
        started = perf_counter()
        holder: dict = {"client": None, "values": values}

        async def _call(c, _v, _fb):
            if timeout_seconds is not None:
                return await c.classify_poke_context_gate(facts, timeout_seconds=timeout_seconds)
            return await c.classify_poke_context_gate(facts)

        try:
            should_join, client, active_values = await self._run_with_fallback(
                values, _call, state_holder=holder,
            )
        except LayaClientError as error:
            client = holder["client"]
            if error.code in {"laya_initializing", "laya_gpu_unavailable", "laya_circuit_open"}:
                await self._record_async(values, "skipped", round((perf_counter() - started) * 1000),
                    reason_code=error.code, reason=error.reason, trace=_intervention_trace(client))
                return {"status": "skipped", "reason": error.code}
            http_status = error_http_status(error)
            await self._record_async(values, "failed", round((perf_counter() - started) * 1000),
                reason_code=error.code,
                reason=_safe_log_reason(error.code, error.reason, api_key=str(values.get("api_key") or ""),
                                        http_status=http_status),
                trace=_intervention_trace(client),
                http_status=http_status)
            raise
        except Exception as error:
            client = holder["client"]
            await self._record_async(values, "failed", round((perf_counter() - started) * 1000),
                reason_code=type(error).__name__, reason=_safe_log_reason(type(error).__name__, str(error)),
                trace=_intervention_trace(client))
            raise
        elapsed_ms = round((perf_counter() - started) * 1000)
        choice = "join" if should_join else "skip"
        result = {"poke_context_join": choice, "should_join": bool(should_join)}
        await self._record_async(active_values, "ok", elapsed_ms, decision=result, trace=_intervention_trace(client))
        return {"status": "ok", "should_join": bool(should_join), "choice": choice,
                "mode": active_values["mode"], "elapsed_ms": elapsed_ms}

    async def classify_choice(self, head: str, question: dict, state: str, *,
                              allowed_choices, timeout_seconds: float | None = None,
                              logical_source: str | None = None,
                              lane: str | None = None) -> dict:
        """Run one bounded single-head choice check (e.g. proactive cadence micro-judgments)."""
        values = await self._read_store_raw()
        explicit_source = str(logical_source or "").strip()
        if explicit_source:
            call_source = explicit_source
        elif self.source and self.source != "conversation":
            call_source = str(self.source)
        else:
            call_source = f"choice:{head}"
        resolved_lane = infer_laya_lane(
            logical_source=call_source,
            lane=lane,
            default_lane=LANE_BACKGROUND_COMPANION,
        )
        if not values["enabled"]:
            await self._record_async(values, "skipped", 0, reason_code="laya_disabled", source=call_source)
            return {"status": "skipped", "reason": "laya_disabled"}
        started = perf_counter()
        holder: dict = {"client": None, "values": values}

        async def _call(c, _v, _fb):
            classify = getattr(c, "classify_choice", None)
            if not callable(classify):
                return None, "laya_client_unsupported"
            return await classify(
                head,
                question,
                state,
                allowed_choices=allowed_choices,
                timeout_seconds=timeout_seconds,
            ), None

        try:
            (choice, skip_code), client, active_values = await self._run_with_fallback(
                values, _call, lane=resolved_lane, state_holder=holder,
            )
            if skip_code is not None:
                await self._record_async(values, "skipped", round((perf_counter() - started) * 1000),
                                         reason_code=skip_code, source=call_source)
                return {"status": "skipped", "reason": skip_code}
        except LayaClientError as error:
            client = holder["client"]
            elapsed_ms = round((perf_counter() - started) * 1000)
            if error.code in {"laya_initializing", "laya_gpu_unavailable", "laya_endpoint_missing", "laya_circuit_open"}:
                await self._record_async(values, "skipped", elapsed_ms,
                                         reason_code=error.code, reason=error.reason,
                                         trace=_intervention_trace(client), source=call_source)
                return {"status": "skipped", "reason": error.code}
            http_status = error_http_status(error)
            await self._record_async(values, "failed", elapsed_ms,
                                     reason_code=error.code,
                                     reason=_safe_log_reason(error.code, error.reason, api_key=str(values.get("api_key") or ""),
                                                             http_status=http_status),
                                     trace=_intervention_trace(client), source=call_source,
                                     http_status=http_status)
            return {"status": "failed", "reason": error.code}
        except Exception as error:
            client = holder["client"]
            await self._record_async(values, "failed", round((perf_counter() - started) * 1000),
                                     reason_code=type(error).__name__,
                                     reason=_safe_log_reason(type(error).__name__, str(error)),
                                     trace=_intervention_trace(client), source=call_source)
            return {"status": "failed", "reason": type(error).__name__}
        elapsed_ms = round((perf_counter() - started) * 1000)
        await self._record_async(active_values, "ok", elapsed_ms, decision={head: choice},
                                 trace=_intervention_trace(client), source=call_source)
        return {"status": "ok", "choice": choice, "mode": active_values["mode"], "elapsed_ms": elapsed_ms}

    async def classify_state_delta(self, facts: dict, *,
                                   timeout_seconds: float | None = None) -> dict:
        """Run a single-head `state_delta_present` Laya check before full background state maintenance."""
        values = await self._read_store_raw()
        if not values["enabled"]:
            await self._record_async(values, "skipped", 0, reason_code="laya_disabled")
            return {"status": "skipped", "reason": "laya_disabled"}
        started = perf_counter()
        holder: dict = {"client": None, "values": values}

        async def _call(c, _v, _fb):
            if timeout_seconds is not None:
                return await c.classify_state_delta(facts, timeout_seconds=timeout_seconds)
            return await c.classify_state_delta(facts)

        try:
            choice, client, active_values = await self._run_with_fallback(
                values, _call, lane=LANE_BACKGROUND_COMPANION, state_holder=holder,
            )
        except LayaClientError as error:
            client = holder["client"]
            if error.code in {"laya_initializing", "laya_gpu_unavailable", "laya_circuit_open"}:
                await self._record_async(values, "skipped", round((perf_counter() - started) * 1000),
                    reason_code=error.code, reason=error.reason, trace=_intervention_trace(client))
                return {"status": "skipped", "reason": error.code}
            http_status = error_http_status(error)
            await self._record_async(values, "failed", round((perf_counter() - started) * 1000),
                reason_code=error.code,
                reason=_safe_log_reason(error.code, error.reason, api_key=str(values.get("api_key") or ""),
                                        http_status=http_status),
                trace=_intervention_trace(client),
                http_status=http_status)
            raise
        except Exception as error:
            client = holder["client"]
            await self._record_async(values, "failed", round((perf_counter() - started) * 1000),
                reason_code=type(error).__name__, reason=_safe_log_reason(type(error).__name__, str(error)),
                trace=_intervention_trace(client))
            raise
        elapsed_ms = round((perf_counter() - started) * 1000)
        result = {"state_delta_present": choice}
        await self._record_async(active_values, "ok", elapsed_ms, decision=result, trace=_intervention_trace(client))
        return {"status": "ok", **result, "mode": active_values["mode"], "elapsed_ms": elapsed_ms}

    async def classify_qzone_gate(self, kind: str, facts: dict, *,
                                  timeout_seconds: float | None = None) -> dict:
        """Run one single-head QZone semantic gate check when Laya / JEV is enabled."""
        values = await self._read_store_raw()
        if not values["enabled"]:
            await self._record_async(values, "skipped", 0, reason_code="laya_disabled")
            return {"status": "skipped", "reason": "laya_disabled"}
        started = perf_counter()
        holder: dict = {"client": None, "values": values}

        async def _call(c, _v, _fb):
            if timeout_seconds is not None:
                return await c.classify_qzone_gate(kind, facts, timeout_seconds=timeout_seconds)
            return await c.classify_qzone_gate(kind, facts)

        try:
            choice, client, active_values = await self._run_with_fallback(
                values, _call, lane=LANE_BACKGROUND_COMPANION, state_holder=holder,
            )
        except LayaClientError as error:
            client = holder["client"]
            if error.code in {"laya_initializing", "laya_gpu_unavailable", "laya_circuit_open"}:
                await self._record_async(values, "skipped", round((perf_counter() - started) * 1000),
                    reason_code=error.code, reason=error.reason, trace=_intervention_trace(client))
                return {"status": "skipped", "reason": error.code}
            http_status = error_http_status(error)
            await self._record_async(values, "failed", round((perf_counter() - started) * 1000),
                reason_code=error.code,
                reason=_safe_log_reason(error.code, error.reason, api_key=str(values.get("api_key") or ""),
                                        http_status=http_status),
                trace=_intervention_trace(client),
                http_status=http_status)
            raise
        except Exception as error:
            client = holder["client"]
            await self._record_async(values, "failed", round((perf_counter() - started) * 1000),
                reason_code=type(error).__name__, reason=_safe_log_reason(type(error).__name__, str(error)),
                trace=_intervention_trace(client))
            raise
        elapsed_ms = round((perf_counter() - started) * 1000)
        result = {"kind": kind, "choice": choice}
        await self._record_async(active_values, "ok", elapsed_ms, decision=result, trace=_intervention_trace(client))
        return {"status": "ok", **result, "mode": active_values["mode"], "elapsed_ms": elapsed_ms}

    async def classify_dsh_task(self, summary: dict) -> dict:
        """Reuse the global decision backend without granting task actions."""
        values = await self._read_store_raw()
        if not values["enabled"]:
            return {"status": "skipped", "reason": "laya_disabled"}
        started = perf_counter()
        holder: dict = {"client": None, "values": values}
        try:
            result, _client, active_values = await self._run_with_fallback(
                values,
                lambda c, _v, _fb: c.classify_dsh_task(summary),
                lane=LANE_BACKGROUND_COMPANION,
                state_holder=holder,
            )
        except LayaClientError as error:
            if error.code == "laya_circuit_open":
                await self._record_async(values, "skipped", round((perf_counter() - started) * 1000),
                                         reason_code=error.code, reason=error.reason)
                return {"status": "skipped", "reason": error.code}
            await self._record_async(values, "failed", round((perf_counter() - started) * 1000),
                                     reason_code=getattr(error, "code", type(error).__name__),
                                     reason="DSH completion classification unavailable")
            raise
        except Exception as error:
            await self._record_async(values, "failed", round((perf_counter() - started) * 1000),
                                     reason_code=getattr(error, "code", type(error).__name__),
                                     reason="DSH completion classification unavailable")
            raise
        await self._record_async(active_values, "ok", round((perf_counter() - started) * 1000),
                                 decision={"task": "dsh_completion", **result})
        return {"status": "ok", **result}

    def capability_tier(self, values: dict | None = None) -> str:
        """Resolve the active 3-tier decision capability profile for this service."""
        cfg = values
        if cfg is None:
            try:
                cfg = self.store.raw()
            except Exception:
                cfg = {}
        return resolve_decision_capability_tier(cfg, astrbot_context=self.astrbot_context)

    def context_limits(self, values: dict | None = None) -> dict:
        """Resolve effective 3-tier + manual override decision context limits."""
        cfg = values
        if cfg is None:
            try:
                cfg = self.store.raw()
            except Exception:
                cfg = {}
        return resolve_decision_context_limits(cfg, astrbot_context=self.astrbot_context)

    def turn_question_limit(self, values: dict) -> int | None:
        inspect_limit = getattr(self.client_factory, "question_limit", None)
        return inspect_limit(values, self.astrbot_context) if callable(inspect_limit) else None

    async def classify_questions(
        self,
        state: str,
        questions: dict,
        *,
        logical_source: str | None = None,
        timeout_seconds: float | None = None,
        images=None,
        image_resolution: str | None = None,
        allow_partial: bool | None = None,
        question_plan: dict | None = None,
        lane: str | None = None,
    ) -> dict:
        """Run one bounded custom decision call (choice/noul/score, optional images)."""
        values = await self._read_store_raw()
        if not values["enabled"]:
            return {"status": "skipped", "reason": "laya_disabled"}
        started = perf_counter()
        client = None
        call_source = str(logical_source or self.source or "laya_gate")
        resolved_lane = infer_laya_lane(
            logical_source=call_source,
            lane=lane,
            default_lane=self.default_lane,
        )

        def diagnostics():
            trace = _intervention_trace(client) or {}
            if question_plan:
                trace["processing"] = {**(trace.get("processing") or {}), "question_plan": question_plan}
            return trace
        active_values = values

        async def _run_classify(target_values: dict, *, is_fallback: bool = False):
            nonlocal client
            client = self._client(target_values, lane=resolved_lane)
            classify = getattr(client, "classify_questions", None)
            if not callable(classify):
                return None, "laya_custom_questions_unsupported"
            effective_images = images
            if is_fallback and self._should_strip_images_on_fallback(
                values,
                target_values,
                client,
                images=images,
                question_count=len(questions) if isinstance(questions, dict) else 1,
            ):
                effective_images = None
            elif effective_images and not getattr(client, "supports_multimodal_images", False):
                return None, "laya_multimodal_unsupported"
            explicit_timeout = coerce_positive_timeout(timeout_seconds)
            options = {"timeout_seconds": explicit_timeout}
            if effective_images is not None:
                options["images"] = effective_images
                if image_resolution is not None:
                    options["image_resolution"] = image_resolution
            if allow_partial is True or (allow_partial is None and call_source == "turn_intent_bundle"):
                options["allow_partial"] = True
            request = classify(state, questions, **options)
            if question_plan and explicit_timeout is not None:
                from .store import resolve_effective_timeout_mode

                parent_t = coerce_positive_timeout(target_values.get("timeout_seconds")) or explicit_timeout
                timeout_mode = resolve_effective_timeout_mode(
                    target_values,
                    capability_tier=str(getattr(client, "capability_tier", "") or ""),
                    astrbot_context=getattr(self, "astrbot_context", None),
                )
                effective_outer = resolve_effective_timeout(
                    parent_t,
                    explicit_timeout,
                    mode=timeout_mode,
                )
                try:
                    # Leave headroom above effective_outer so inner LayaDecisionClient._invoke
                    # fires its own TimeoutError first and records the failure on its breaker.
                    return await asyncio.wait_for(request, effective_outer + 0.35), None
                except asyncio.TimeoutError as exc:
                    raise LayaClientError("laya_inference_timeout", "本轮意图判断超时") from exc
            return await request, None

        try:
            try:
                raw, skip_code = await _run_classify(values, is_fallback=False)
            except LayaClientError as primary_error:
                fb_values = (
                    self._fallback_values(values)
                    if self._is_fallback_eligible_error(primary_error)
                    else None
                )
                if fb_values is None:
                    raise
                active_values = fb_values
                raw, skip_code = await _run_classify(fb_values, is_fallback=True)
            if skip_code is not None:
                return {"status": "skipped", "reason": skip_code}
            elapsed_ms = round((perf_counter() - started) * 1000)
            answers = raw.get("answers") if isinstance(raw, dict) and isinstance(raw.get("answers"), dict) else {}
            summary = {
                head: (ans.get("choice") if isinstance(ans, dict) and "choice" in ans
                       else ans.get("score") if isinstance(ans, dict) and "score" in ans
                       else ans.get("value") if isinstance(ans, dict) else None)
                for head, ans in answers.items()
            }
            await self._record_async(active_values, "ok", elapsed_ms, decision=summary, trace=diagnostics(),
                                     source=call_source)
            return {
                "status": "ok",
                "answers": answers,
                "summary": summary,
                "mode": active_values["mode"],
                "model": active_values["remote_model"] or MODE_MODELS[active_values["mode"]],
                "elapsed_ms": elapsed_ms,
            }
        except LayaClientError as error:
            elapsed_ms = round((perf_counter() - started) * 1000)
            if error.code in {"laya_initializing", "laya_gpu_unavailable", "laya_multimodal_unsupported", "laya_circuit_open"}:
                await self._record_async(values, "skipped", elapsed_ms,
                                         reason_code=error.code, reason=error.reason,
                                         trace=_intervention_trace(client), source=call_source)
                return {"status": "skipped", "reason": error.code}
            http_status = error_http_status(error)
            await self._record_async(values, "failed", elapsed_ms,
                                     reason_code=error.code,
                                     reason=_safe_log_reason(error.code, error.reason, api_key=str(values.get("api_key") or ""),
                                                             http_status=http_status),
                                     trace=_intervention_trace(client), source=call_source,
                                     http_status=http_status)
            raise
        except Exception as error:
            elapsed_ms = round((perf_counter() - started) * 1000)
            await self._record_async(values, "failed", elapsed_ms,
                                     reason_code=type(error).__name__,
                                     reason=_safe_log_reason(type(error).__name__, str(error)),
                                     trace=_intervention_trace(client), source=call_source)
            raise

    def _observations_available(self) -> bool:
        try:
            from companion_v2.storage.runtime import table_exists
            return table_exists(self.runtime, "astrbot_core_reply_observations")
        except Exception:
            return False

    def _resolve_scopes_from_observations(self, *, batch_ids, origin_keys,
                                          observations_available: bool | None = None):
        by_batch: dict[str, dict] = {}
        by_origin: dict[str, dict] = {}
        clean_batches = sorted({b for b in batch_ids if isinstance(b, str) and b.strip()})
        clean_origins = sorted({o for o in origin_keys if isinstance(o, str) and o.strip()})
        if not clean_batches and not clean_origins:
            return by_batch, by_origin
        available = self._observations_available() if observations_available is None else observations_available
        if not available:
            return by_batch, by_origin
        for start in range(0, len(clean_batches), _OBSERVATION_BATCH_CHUNK):
            chunk = clean_batches[start:start + _OBSERVATION_BATCH_CHUNK]
            placeholders = ",".join("?" * len(chunk))
            obs_rows = self.runtime.read_all(
                f"SELECT turn_id, context_json FROM astrbot_core_reply_observations WHERE turn_id IN ({placeholders})",
                tuple(chunk),
            )
            from companion_v2.storage.native_dedup import resolve_context_json
            for row in obs_rows:
                parsed = _parse_observation_scope(resolve_context_json(self.runtime, row["context_json"]))
                if parsed:
                    by_batch[row["turn_id"]] = parsed
        for start in range(0, len(clean_origins), _OBSERVATION_BATCH_CHUNK):
            chunk = clean_origins[start:start + _OBSERVATION_BATCH_CHUNK]
            placeholders = ",".join("?" * len(chunk))
            obs_rows = self.runtime.read_all(
                f"SELECT context_key, context_json FROM astrbot_core_reply_observations "
                f"WHERE context_key IN ({placeholders}) GROUP BY context_key",
                tuple(chunk),
            )
            from companion_v2.storage.native_dedup import resolve_context_json
            for row in obs_rows:
                parsed = _parse_observation_scope(resolve_context_json(self.runtime, row["context_json"]))
                if parsed:
                    by_origin[row["context_key"]] = parsed
        return by_batch, by_origin

    @staticmethod
    def _processing_scope(processing_raw) -> dict | None:
        if isinstance(processing_raw, dict):
            scope = processing_raw.get("scope")
            return scope if isinstance(scope, dict) else None
        if not isinstance(processing_raw, str) or '"scope"' not in processing_raw:
            return None
        try:
            parsed = json.loads(processing_raw)
        except (TypeError, ValueError):
            return None
        scope = parsed.get("scope") if isinstance(parsed, dict) else None
        return scope if isinstance(scope, dict) else None

    def _materialize_events(self, rows, by_batch, by_origin):
        events = []
        for row in rows:
            item = dict(row)
            item.pop("_rowid", None)
            origin_key = item.pop("origin_key", None)
            for source, target in (("decision_json", "decision"), ("enabled_fields_json", "enabled_fields"),
                                   ("request_json", "request"), ("response_json", "response"),
                                   ("processing_json", "processing")):
                try:
                    item[target] = json.loads(item.pop(source))
                except (TypeError, ValueError):
                    item[target] = None if target in {"decision", "request", "response"} else {}
            proc_scope = self._processing_scope(item.get("processing"))
            processing_doc = item.get("processing")
            if (isinstance(processing_doc, dict)
                    and isinstance(processing_doc.get("logical_source"), str)
                    and processing_doc["logical_source"].strip()):
                item["source"] = processing_doc["logical_source"].strip()
            if isinstance(processing_doc, dict):
                logical_mode = processing_doc.get("logical_mode")
                if isinstance(logical_mode, str) and logical_mode in MODE_MODELS:
                    item["mode"] = logical_mode
                    if logical_mode == "astrbot" and isinstance(processing_doc.get("astrbot_provider_id"), str):
                        item["astrbot_provider_id"] = processing_doc["astrbot_provider_id"]
            obs_scope = (by_batch.get(item.get("batch_id"))
                         or by_origin.get(origin_key)
                         or (self._scope_meta if origin_key == self.origin_key else None))
            item["scope_info"] = _public_scope_info(
                proc_scope or obs_scope,
                request_doc=item.get("request"),
                source=item.get("source"),
            )
            events.append(item)
        return events

    def _recent_by_scope(self, target_scope: str, limit: int) -> dict:
        indexed_rows = list(self.runtime.read_all(
            f"{_SELECT_EVENT_COLUMNS_WITH_ROWID} WHERE scope_key = ? "
            "ORDER BY observed_at DESC, rowid DESC LIMIT ?",
            (target_scope, limit),
        ))
        indexed_keys = [(row["observed_at"], int(row["_rowid"])) for row in indexed_rows]
        cutoff = _top_k_cutoff(indexed_keys, [], limit)

        # Older unindexed events may still be attributable through observations.
        # Bound the fallback for large histories and stop below the top-k cutoff.
        legacy_matched_ids: list[str] = []
        legacy_matched_keys: list[tuple[str, int]] = []
        by_batch: dict[str, dict] = {}
        by_origin: dict[str, dict] = {}
        checked_batches: set[str] = set()
        checked_origins: set[str] = set()
        observations_available: bool | None = None
        cursor: tuple[str, int] | None = None
        scanned = 0
        page_size = min(_LEGACY_SCOPE_PAGE_SIZE, max(limit * 4, 50))

        while scanned < _LEGACY_SCOPE_SCAN_BUDGET:
            batch_limit = min(page_size, _LEGACY_SCOPE_SCAN_BUDGET - scanned)
            where = ["scope_key IS NULL"]
            parameters = []
            if cursor is not None:
                where.append("(observed_at, rowid) < (?, ?)")
                parameters.extend(cursor)
            if cutoff is not None:
                where.append("(observed_at, rowid) > (?, ?)")
                parameters.extend(cutoff)
            page = self.runtime.read_all(
                "SELECT rowid AS _rowid, event_id, origin_key, batch_id, processing_json, observed_at "
                "FROM laya_decision_events WHERE " + " AND ".join(where) +
                " ORDER BY observed_at DESC, rowid DESC LIMIT ?",
                (*parameters, batch_limit),
            )
            if not page:
                break
            scanned += len(page)
            unresolved_batches = set()
            unresolved_origins = set()
            pre_scopes = []
            for row in page:
                proc_scope = self._processing_scope(row["processing_json"])
                pre_scopes.append(proc_scope)
                if proc_scope is None:
                    batch_id = row["batch_id"]
                    if batch_id and batch_id not in checked_batches:
                        unresolved_batches.add(batch_id)
                    origin_key = row["origin_key"]
                    if origin_key and origin_key not in checked_origins:
                        unresolved_origins.add(origin_key)
            if unresolved_batches or unresolved_origins:
                if observations_available is None:
                    observations_available = self._observations_available()
                if observations_available:
                    batch_res, origin_res = self._resolve_scopes_from_observations(
                        batch_ids=unresolved_batches,
                        origin_keys=unresolved_origins,
                        observations_available=True,
                    )
                    by_batch.update(batch_res)
                    by_origin.update(origin_res)
                checked_batches.update(unresolved_batches)
                checked_origins.update(unresolved_origins)
            reached_cutoff = False
            for row, proc_scope in zip(page, pre_scopes):
                row_key = (row["observed_at"], int(row["_rowid"]))
                if cutoff is not None and row_key <= cutoff:
                    reached_cutoff = True
                    break
                resolved = proc_scope or by_batch.get(row["batch_id"]) or by_origin.get(row["origin_key"])
                if resolved and resolved.get("scope_key") == target_scope:
                    legacy_matched_ids.append(row["event_id"])
                    legacy_matched_keys.append(row_key)
                    cutoff = _top_k_cutoff(indexed_keys, legacy_matched_keys, limit)
                    if len(legacy_matched_ids) >= limit:
                        break
            if reached_cutoff or len(legacy_matched_ids) >= limit or len(page) < batch_limit:
                break
            cursor = (page[-1]["observed_at"], int(page[-1]["_rowid"]))
            if cutoff is not None and cursor <= cutoff:
                break

        legacy_rows = []
        for start in range(0, len(legacy_matched_ids), _OBSERVATION_BATCH_CHUNK):
            chunk = legacy_matched_ids[start:start + _OBSERVATION_BATCH_CHUNK]
            placeholders = ",".join("?" * len(chunk))
            legacy_rows.extend(self.runtime.read_all(
                f"{_SELECT_EVENT_COLUMNS_WITH_ROWID} WHERE event_id IN ({placeholders})",
                tuple(chunk),
            ))

        if not indexed_rows and not legacy_rows:
            return {"events": []}
        combined = sorted(
            [*indexed_rows, *legacy_rows],
            key=lambda row: (row["observed_at"], int(row["_rowid"])),
            reverse=True,
        )[:limit]
        return {"events": self._materialize_events(combined, by_batch, by_origin)}

    def recent(self, limit=50, *, all_origins: bool = False, scope_key: str | None = None) -> dict:
        if self.runtime is None:
            return {"events": []}
        flush_laya_ledger(self.runtime)
        limit = max(0, int(limit))
        if limit == 0:
            return {"events": []}
        if scope_key is not None:
            target_scope = str(scope_key).strip()
            if not target_scope:
                return {"events": []}
            return self._recent_by_scope(target_scope, limit)

        if all_origins:
            rows = self.runtime.read_all(
                f"{_SELECT_EVENT_COLUMNS} ORDER BY observed_at DESC, rowid DESC LIMIT ?",
                (limit,),
            )
        else:
            if self.origin_key is None:
                return {"events": []}
            rows = self.runtime.read_all(
                f"{_SELECT_EVENT_COLUMNS} WHERE origin_key = ? "
                "ORDER BY observed_at DESC, rowid DESC LIMIT ?",
                (self.origin_key, limit),
            )
        unresolved_batches = set()
        unresolved_origins = set()
        for row in rows:
            if self._processing_scope(row["processing_json"]) is None:
                if row["batch_id"]:
                    unresolved_batches.add(row["batch_id"])
                if row["origin_key"]:
                    unresolved_origins.add(row["origin_key"])
        by_batch, by_origin = self._resolve_scopes_from_observations(
            batch_ids=unresolved_batches, origin_keys=unresolved_origins)
        return {"events": self._materialize_events(rows, by_batch, by_origin)}

    def _build_ledger_params(
        self,
        values,
        status,
        elapsed_ms,
        *,
        reason_code=None,
        reason=None,
        decision=None,
        trace=None,
        source: str | None = None,
        enabled_fields=None,
        http_status: int | None = None,
    ) -> tuple[str, tuple]:
        effective_source = str(source) if source is not None else self.source
        decision_json = _diagnostic_json(decision, 4096) if decision else None
        fields_to_record = enabled_fields if isinstance(enabled_fields, dict) else values["decision_fields"]
        enabled_fields_json = _diagnostic_json(fields_to_record, 2048, sort_keys=True)
        safe_reason = (_safe_log_reason(reason_code, reason, api_key=str(values.get("api_key") or ""),
                                        http_status=http_status)
                       if reason_code else None)
        trace = trace if isinstance(trace, dict) else {}
        processing = dict(trace.get("processing") or {})
        request_doc = trace.get("request")
        if isinstance(request_doc, dict) and isinstance(request_doc.get("lane"), str) and "lane" not in processing:
            processing["lane"] = request_doc["lane"]
        processing.update({"status": status, "reason_code": reason_code})
        if isinstance(http_status, int) and not isinstance(http_status, bool) and 100 <= http_status <= 599:
            processing["http_status"] = http_status
        if values["mode"] != _ledger_mode(values["mode"]):
            processing["logical_mode"] = str(values["mode"])[:64]
        if values["mode"] == "astrbot":
            processing["astrbot_provider_id"] = str(values.get("astrbot_provider_id") or "")[:128]
        if effective_source and effective_source not in _LEDGER_ALLOWED_SOURCES:
            processing["logical_source"] = str(effective_source)[:64]
        if self._scope_meta and "scope" not in processing:
            processing["scope"] = dict(self._scope_meta)
        scope_key = None
        for candidate in (processing.get("scope"), self._scope_meta):
            if isinstance(candidate, dict):
                raw_scope_key = str(candidate.get("scope_key") or "").strip()
                if raw_scope_key:
                    scope_key = raw_scope_key[:256]
                    break
        if safe_reason:
            processing["reason"] = safe_reason
        request_json = _diagnostic_json(trace.get("request"), 131072)
        response_json = _diagnostic_json(trace.get("response"), 65536)
        processing_json = _diagnostic_json(processing, 16384)
        event_id = uuid4().hex
        params = (
            event_id, self.origin_key, self.event_ref, _ledger_source(effective_source), status,
            _ledger_mode(values["mode"]),
            str(reason_code)[:96] if reason_code else None, str(safe_reason)[:1000] if safe_reason else None,
            elapsed_ms, decision_json, enabled_fields_json, request_json, response_json, processing_json,
            datetime.now(timezone.utc).isoformat(), scope_key,
        )
        return event_id, params

    def _record(self, values, status, elapsed_ms, *, reason_code=None, reason=None, decision=None, trace=None,
                source: str | None = None, enabled_fields=None, http_status: int | None = None):
        if not getattr(self, "record_ledger", True) or self.runtime is None or self.origin_key is None:
            return
        try:
            event_id, params = self._build_ledger_params(
                values, status, elapsed_ms,
                reason_code=reason_code, reason=reason, decision=decision,
                trace=trace, source=source, enabled_fields=enabled_fields,
                http_status=http_status,
            )
            _LEDGER_WRITER.enqueue(self.runtime, self.origin_key, params)
            _LEDGER_WRITER.flush(self.runtime)
            self._last_recorded_event_id = event_id
        except Exception as error:
            logger.warning("Laya 决策记录写入失败 code=%s detail=%s",
                           type(error).__name__, _write_failure_detail(error))

    async def _record_async(self, values, status, elapsed_ms, *, reason_code=None, reason=None, decision=None,
                            trace=None, source: str | None = None, enabled_fields=None,
                            http_status: int | None = None):
        if not getattr(self, "record_ledger", True) or self.runtime is None or self.origin_key is None:
            return
        try:
            event_id, params = self._build_ledger_params(
                values, status, elapsed_ms,
                reason_code=reason_code, reason=reason, decision=decision,
                trace=trace, source=source, enabled_fields=enabled_fields,
                http_status=http_status,
            )
            self._last_recorded_event_id = event_id
            await _LEDGER_WRITER.enqueue_and_flush_async(self.runtime, self.origin_key, params)
        except Exception as error:
            logger.warning("Laya 决策记录写入失败 code=%s detail=%s",
                           type(error).__name__, _write_failure_detail(error))
