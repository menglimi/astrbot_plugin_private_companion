"""Decision-model port and errors; transport belongs to the host adapter."""

from __future__ import annotations

import re
from typing import Protocol

from .contract import LayaDecision


_HTTP_STATUS_RE = re.compile(r"\bHTTP\s+([1-5][0-9]{2})\b")
_TRANSIENT_4XX_STATUSES = frozenset({408, 429})
_NON_BREAKER_ERROR_CODES = frozenset({
    "laya_disabled",
    "laya_initializing",
    "laya_endpoint_missing",
    "laya_endpoint_invalid",
    "laya_contract_invalid",
    "laya_auth_failed",
    "laya_package_missing",
    "laya_gpu_unavailable",
    "laya_model_path_invalid",
    "laya_multimodal_unsupported",
    "laya_astrbot_provider_unavailable",
})


class LayaClientError(RuntimeError):
    def __init__(self, code: str, reason: str, *, http_status: int | None = None):
        super().__init__(reason)
        self.code = code
        self.reason = reason
        self.http_status = (
            http_status
            if isinstance(http_status, int) and not isinstance(http_status, bool) and 100 <= http_status <= 599
            else None
        )


def error_http_status(error: object) -> int | None:
    """Read structured HTTP status first, falling back to generic HTTP status text only when absent."""
    status = getattr(error, "http_status", None)
    if isinstance(status, int) and not isinstance(status, bool) and 100 <= status <= 599:
        return status
    raw = str(getattr(error, "reason", error) or "")
    match = _HTTP_STATUS_RE.search(raw)
    if match:
        return int(match.group(1))
    return None


def is_circuit_breaker_failure(error: object) -> bool:
    """Return True only for server/transport/timeout outages; 4xx client errors (except 408/429) never trip."""
    code = str(getattr(error, "code", "") or "")
    if code in _NON_BREAKER_ERROR_CODES:
        return False
    status = error_http_status(error)
    if status is not None:
        if 400 <= status < 500:
            return status in _TRANSIENT_4XX_STATUSES
        return status >= 500
    if code in {"laya_inference_timeout", "laya_transport_failed", "laya_inference_failed"}:
        return True
    return code not in {"laya_response_invalid", "laya_response_too_large"}


class LayaDecisionClient(Protocol):
    async def decide(self, facts: dict, *, enabled_fields=None) -> LayaDecision: ...

    async def probe(self, *, enabled_fields=None) -> LayaDecision: ...

    async def classify_questions(self, model_state: str, questions: dict, *,
                                 timeout_seconds: float | None = None) -> dict: ...
