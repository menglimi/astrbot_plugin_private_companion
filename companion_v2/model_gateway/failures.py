"""Fixed failure classifications; never carry provider text or exception details."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import Enum
from threading import RLock


PERMANENT_MODEL_CONFIG_ERROR_CODES = frozenset({
    "host_provider_changed",
    "model_provider_unavailable",
    "model_task_unregistered",
    "staging_provider_missing",
})
PERMANENT_UPSTREAM_CONFIG_STATUSES = frozenset({401, 403, 404})
PERMANENT_NOT_STARTED_CAUSES = frozenset({
    "provider_config_changed",
    "provider_auth_rejected",
    "model_or_endpoint_not_found",
})


def is_permanent_model_config_error(
    code_or_error: object,
    *,
    status_code: int | None = None,
    details: Mapping[str, object] | None = None,
) -> bool:
    """Return True when a failure represents a permanent/stale model route or auth config error.

    Covers both V2 route-config error codes (``host_provider_changed``,
    ``model_provider_unavailable``, ``model_task_unregistered``,
    ``staging_provider_missing``) and permanent upstream HTTP auth/endpoint
    rejections (401/403/404, ``provider_auth_rejected``,
    ``model_or_endpoint_not_found``). These errors cannot recover by retrying
    every 30s or 5m: they require either an operator config edit or a live
    AstrBot provider catalog change.
    """
    if type(status_code) is int and status_code in PERMANENT_UPSTREAM_CONFIG_STATUSES:
        return True
    if isinstance(details, Mapping):
        if _mapping_is_permanent_config_error(details):
            return True
    if code_or_error is None:
        return False
    if isinstance(code_or_error, str):
        return code_or_error.strip() in PERMANENT_MODEL_CONFIG_ERROR_CODES
    if isinstance(code_or_error, Mapping):
        return _mapping_is_permanent_config_error(code_or_error)
    for attr in ("code", "error_code", "task_error_code"):
        raw = getattr(code_or_error, attr, None)
        if isinstance(raw, str) and raw.strip() in PERMANENT_MODEL_CONFIG_ERROR_CODES:
            return True
    raw_status = getattr(code_or_error, "status_code", None)
    if type(raw_status) is int and raw_status in PERMANENT_UPSTREAM_CONFIG_STATUSES:
        return True
    raw_cause = getattr(code_or_error, "cause", None)
    if isinstance(raw_cause, str) and raw_cause.strip() in PERMANENT_NOT_STARTED_CAUSES:
        return True
    obj_details = getattr(code_or_error, "details", None)
    if isinstance(obj_details, Mapping) and _mapping_is_permanent_config_error(obj_details):
        return True
    return False


def _mapping_is_permanent_config_error(payload: Mapping[str, object]) -> bool:
    for key in ("code", "error_code", "task_error_code"):
        raw = payload.get(key)
        if isinstance(raw, str) and raw.strip() in PERMANENT_MODEL_CONFIG_ERROR_CODES:
            return True
    raw_status = payload.get("status_code")
    if type(raw_status) is int and raw_status in PERMANENT_UPSTREAM_CONFIG_STATUSES:
        return True
    raw_cause = payload.get("cause")
    if isinstance(raw_cause, str) and raw_cause.strip() in PERMANENT_NOT_STARTED_CAUSES:
        return True
    for nested_key in ("details", "diagnosis"):
        nested = payload.get(nested_key)
        if isinstance(nested, Mapping) and _mapping_is_permanent_config_error(nested):
            return True
    return False


def routing_change_signature(app_or_router: object) -> str:
    """Cheap read-only fingerprint of live provider catalog and saved configuration."""
    if app_or_router is None:
        return ""
    router = getattr(app_or_router, "router", app_or_router)
    parts: list[str] = []
    sig_fn = getattr(router, "catalog_signature", None)
    if callable(sig_fn):
        try:
            sig = sig_fn()
            if sig:
                parts.append(f"cat:{sig}")
        except Exception:
            pass
    live_ids_fn = getattr(router, "live_provider_ids", None)
    if callable(live_ids_fn):
        try:
            ids = live_ids_fn()
            if ids is not None:
                parts.append("live:" + ",".join(sorted(str(x) for x in ids if x)))
        except Exception:
            pass
    elif hasattr(router, "providers") and isinstance(getattr(router, "providers", None), Mapping):
        parts.append("prov:" + ",".join(sorted(str(k) for k in router.providers)))
    configuration = getattr(app_or_router, "configuration", None) or getattr(router, "configuration", None)
    store = getattr(configuration, "store", None) if configuration is not None else None
    if store is not None and callable(getattr(store, "read_one", None)):
        try:
            row = store.read_one("SELECT COUNT(*) AS cnt, COALESCE(MAX(rowid), 0) AS rid FROM configuration_changes", ())
            if row is not None:
                parts.append(f"cfg:{row['cnt']}:{row['rid']}")
        except Exception:
            pass
        try:
            target_row = store.read_one(
                "SELECT COUNT(*) AS cnt, COALESCE(SUM(revision), 0) AS rev FROM configuration_targets",
                (),
            )
            if target_row is not None:
                parts.append(f"tgt:{target_row['cnt']}:{target_row['rev']}")
        except Exception:
            pass
    return "|".join(parts)


@dataclass
class _BackoffEntry:
    failures: int
    next_at: datetime
    signature: str
    code: str


class ConfigErrorBackoff:
    """Exponential backoff (up to 60 min) with hourly deduped logs & immediate config-change wakeup."""

    def __init__(self, *, base_seconds: int = 300, max_seconds: int = 3600, log_interval_seconds: int = 3600):
        self.base_seconds = max(1, int(base_seconds))
        self.max_seconds = max(self.base_seconds, int(max_seconds))
        self.log_interval_seconds = max(1, int(log_interval_seconds))
        self._lock = RLock()
        self._entries: dict[object, _BackoffEntry] = {}
        self._last_logged: dict[tuple[str, str, str], datetime] = {}

    def record_failure(
        self,
        key: object,
        now: datetime,
        *,
        code: str,
        provider_id: str = "",
        task_kind: str = "",
        signature: str = "",
    ) -> tuple[datetime, bool]:
        with self._lock:
            existing = self._entries.get(key)
            failures = (existing.failures + 1) if existing is not None else 1
            exponent = min(max(failures - 1, 0), 6)
            delay_seconds = min(self.max_seconds, self.base_seconds * (2 ** exponent))
            next_at = now + timedelta(seconds=delay_seconds)
            self._entries[key] = _BackoffEntry(
                failures=failures,
                next_at=next_at,
                signature=signature or "",
                code=code or "",
            )
            log_key = (task_kind or "", provider_id or "", code or "")
            last_logged = self._last_logged.get(log_key)
            should_log = (
                last_logged is None
                or (now - last_logged).total_seconds() >= self.log_interval_seconds
            )
            if should_log:
                self._last_logged[log_key] = now
            return next_at, should_log

    def record_success(self, key: object) -> None:
        with self._lock:
            self._entries.pop(key, None)

    def clear(self, key: object | None = None) -> None:
        with self._lock:
            if key is None:
                self._entries.clear()
            else:
                self._entries.pop(key, None)

    def detect_recovery(self, key: object, *, signature: str = "") -> bool:
        """Return True and clear backoff when config/catalog signature changed after a failure."""
        if not signature:
            return False
        with self._lock:
            entry = self._entries.get(key)
            if entry is None or not entry.signature:
                return False
            if entry.signature != signature:
                self._entries.pop(key, None)
                return True
            return False

    def blocked_until(self, key: object, now: datetime, *, signature: str = "") -> datetime | None:
        with self._lock:
            entry = self._entries.get(key)
            if entry is None:
                return None
            if signature and entry.signature and entry.signature != signature:
                self._entries.pop(key, None)
                return None
            if now >= entry.next_at:
                return None
            return entry.next_at

    def failure_count(self, key: object) -> int:
        with self._lock:
            entry = self._entries.get(key)
            return entry.failures if entry is not None else 0


class ModelFailure(str, Enum):
    PREPARATION = "request_preparation_failed"
    TRANSPORT = "provider_request_failed"
    NATIVE_PARSE = "native_response_parse_failed"
    PROVIDER_RECHECK = "provider_recheck_failed"
    ROLE_RECHECK = "role_recheck_failed"
    WIRE_DECODE = "response_contract_rejected"
    ADAPTER = "adapter_failed"
    INTERRUPTED = "provider_wait_interrupted"
    TIMEOUT = "provider_wait_timed_out"
    GATEWAY_RECHECK = "request_recheck_failed"
    RECOVERY = "runtime_interrupted"
    REFUSAL = "provider_refused"

    def document(self) -> dict[str, str]:
        return {"phase": _PHASES[self], "code": self.value}


_PHASES = {
    ModelFailure.PREPARATION: "preparation",
    ModelFailure.TRANSPORT: "provider_request",
    ModelFailure.NATIVE_PARSE: "native_parse",
    ModelFailure.PROVIDER_RECHECK: "provider_recheck",
    ModelFailure.ROLE_RECHECK: "role_recheck",
    ModelFailure.WIRE_DECODE: "response_validation",
    ModelFailure.ADAPTER: "gateway_adapter",
    ModelFailure.INTERRUPTED: "gateway_wait",
    ModelFailure.TIMEOUT: "gateway_wait",
    ModelFailure.GATEWAY_RECHECK: "gateway_recheck",
    ModelFailure.RECOVERY: "recovery",
    ModelFailure.REFUSAL: "provider_refusal",
}
