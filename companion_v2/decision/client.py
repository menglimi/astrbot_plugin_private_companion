"""Decision-model port and errors; transport belongs to the host adapter."""

from __future__ import annotations

import math
import numbers
import re
from typing import Protocol

from .contract import LayaDecision


_HTTP_STATUS_RE = re.compile(r"\bHTTP\s+([1-5][0-9]{2})\b")
_TRANSIENT_4XX_STATUSES = frozenset({408, 429})

# Canonical three-lane isolation identifiers (foreground chat vs companion
# background vs memory/external write freight).
LANE_REALTIME_CHAT = "realtime_chat"
LANE_BACKGROUND_COMPANION = "background_companion"
LANE_BACKGROUND_MEMORY = "background_memory"
ALL_LAYA_LANES = (
    LANE_REALTIME_CHAT,
    LANE_BACKGROUND_COMPANION,
    LANE_BACKGROUND_MEMORY,
)
_LANE_ALIASES = {
    "realtime_chat": LANE_REALTIME_CHAT,
    "foreground_realtime": LANE_REALTIME_CHAT,
    "foreground": LANE_REALTIME_CHAT,
    "realtime": LANE_REALTIME_CHAT,
    "chat": LANE_REALTIME_CHAT,
    "background_companion": LANE_BACKGROUND_COMPANION,
    "companion_background": LANE_BACKGROUND_COMPANION,
    "background": LANE_BACKGROUND_COMPANION,
    "background_memory": LANE_BACKGROUND_MEMORY,
    "background_memory_write": LANE_BACKGROUND_MEMORY,
    "memory_write": LANE_BACKGROUND_MEMORY,
    "memory": LANE_BACKGROUND_MEMORY,
    "background_external": LANE_BACKGROUND_MEMORY,
    "external": LANE_BACKGROUND_MEMORY,
}
_REALTIME_CHAT_SOURCES = frozenset({
    "conversation",
    "turn_intent_bundle",
    "group_admission",
    "private_debounce",
    "private_reply_decision",
    "private_closing",
    "followup_guard",
    "image_review_gate",
    "group_repeat",
    "harassment_guard",
    "qq_pre_reply_reaction",
    "poke_action",
    "poke_context_gate",
    "multimodal_gate",
    "expression_style_preseal",
    "passive_posture",
    "probe",
    "dashboard_preview",
})
_BACKGROUND_COMPANION_SOURCES = frozenset({
    "role_intervention",
    "state_background_gate",
    "state_delta",
    "dsh_task",
    "dsh_completion",
    "proactive_cadence",
    "proactive_judge",
    "proactive_judge_prescreen",
    "qzone_gate",
})
_MEMORY_FOREGROUND_PREFIXES = (
    "memory_companion.recall_gate",
    "memory_companion.temporal_recall_scope",
)


def normalize_laya_lane(lane: object, *, default: str | None = None) -> str | None:
    """Normalize a lane identifier (accepting documented aliases) to a canonical lane."""
    if isinstance(lane, str):
        cleaned = lane.strip().lower()
        if cleaned in _LANE_ALIASES:
            return _LANE_ALIASES[cleaned]
    return default


def infer_laya_lane(
    *,
    logical_source: object = None,
    lane: object = None,
    default_lane: str = LANE_REALTIME_CHAT,
) -> str:
    """Resolve the canonical Laya execution lane from explicit ``lane`` or ``logical_source``."""
    explicit = normalize_laya_lane(lane)
    if explicit is not None:
        return explicit
    fallback = normalize_laya_lane(default_lane) or LANE_REALTIME_CHAT
    if not isinstance(logical_source, str):
        return fallback
    src = logical_source.strip().lower()
    if not src:
        return fallback
    for prefix in _MEMORY_FOREGROUND_PREFIXES:
        if src == prefix or src.startswith(prefix + "."):
            return LANE_REALTIME_CHAT
    if src.startswith("memory_companion.") or src.startswith("memory."):
        return LANE_BACKGROUND_MEMORY
    if src == "external_plugin" or src.startswith("external_"):
        return LANE_BACKGROUND_MEMORY
    if (
        src in _BACKGROUND_COMPANION_SOURCES
        or src.startswith(("proactive_", "qzone_", "dsh_"))
    ):
        return LANE_BACKGROUND_COMPANION
    if src in _REALTIME_CHAT_SOURCES or src.startswith("dry_run_"):
        return LANE_REALTIME_CHAT
    return fallback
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


def coerce_positive_timeout(raw: object) -> float | None:
    """Return a positive finite timeout in seconds, or ``None`` when absent/invalid."""
    if raw is None or isinstance(raw, bool) or not isinstance(raw, numbers.Real):
        return None
    val = float(raw)
    if not math.isfinite(val) or val <= 0:
        return None
    return val


REMOTE_DECISION_MIN_TIMEOUT_SECONDS = 5.0
GEMINI_DECISION_MIN_TIMEOUT_SECONDS = 6.5
REMOTE_DECISION_FLOOR_APPLY_MIN_SECONDS = 0.5
REMOTE_DECISION_MODES = frozenset({"gemini_decision", "remote", "jev", "workers_ai", "astrbot"})


def remote_decision_timeout_floor(mode: str = "") -> float:
    """Return the default remote micro-timeout floor for a decision transport mode."""
    if str(mode or "").strip().lower() == "gemini_decision":
        return GEMINI_DECISION_MIN_TIMEOUT_SECONDS
    return REMOTE_DECISION_MIN_TIMEOUT_SECONDS


def resolve_effective_timeout(
    parent_timeout: float,
    child_timeout: float | None = None,
    *,
    mode: str = "",
    is_remote: bool | None = None,
    remote_floor: float | None = None,
) -> float:
    """Resolve an effective timeout with remote micro-timeout floor protection.

    - Local / unspecified callers preserve the explicit-child-timeout-first rule:
      ``parent=6.0, child=8.0 -> 8.0``, ``parent=6.0, child=1.5 -> 1.5``, ``child=None -> 6.0``.
    - Remote backends enforce a clean floor ``max(child, min(parent, floor))``
      (``6.5s`` for ``gemini_decision``, ``5.0s`` for other remote modes unless
      ``remote_floor`` is explicitly supplied) for normal caller budgets
      (``>= 0.5s``, e.g. legacy 0.8s-3.0s local-4B timeouts) so real remote HTTP
      calls are not prematurely guillotined, while still preserving explicit child
      timeouts longer than ``parent``, never exceeding an operator's configured
      ``parent`` below the floor, and honoring ultra-short ``< 0.5s`` soft-deadline probes.
    """
    parent = float(parent_timeout)
    explicit = coerce_positive_timeout(child_timeout)
    if explicit is None:
        return parent
    remote = (
        bool(is_remote)
        if is_remote is not None
        else (str(mode or "").strip().lower() in REMOTE_DECISION_MODES)
    )
    if not remote:
        return explicit
    if explicit >= parent or explicit < REMOTE_DECISION_FLOOR_APPLY_MIN_SECONDS:
        return explicit
    floor = max(
        0.0,
        float(remote_decision_timeout_floor(mode) if remote_floor is None else remote_floor),
    )
    return max(explicit, min(parent, floor))


def expand_outer_timeout(
    parent_timeout: float,
    child_timeout: float | None = None,
) -> float:
    """Expand an outer timeout envelope to ``max(parent_timeout, child_timeout)``."""
    parent = float(parent_timeout)
    explicit = coerce_positive_timeout(child_timeout)
    if explicit is None:
        return parent
    return max(parent, explicit)


class LayaDecisionClient(Protocol):
    async def decide(self, facts: dict, *, enabled_fields=None) -> LayaDecision: ...

    async def probe(self, *, enabled_fields=None) -> LayaDecision: ...

    async def classify_questions(self, model_state: str, questions: dict, *,
                                 timeout_seconds: float | None = None) -> dict: ...
