"""Adaptive private-chat debounce policy.

Ordinary private replies use AstrBot's core pipeline, where every inbound event
would otherwise become its own model request.  This module owns only the pure
timing decision and preset/mode normalization: how long to wait after the
latest message in a burst before letting one merged turn proceed.

Timing is signal-tiered so complete turns release quickly while short/ambiguous
fragments, bare punctuation, active bursts, and explicit deferral/media-coming
cues get room to complete without bloating single-message latency.  Nothing
here reads storage, calls a model, or sends.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any
import unicodedata

from companion_v2.decision.prototype_router import (
    OFFLINE_DEBOUNCE_HOLD_ROUTES,
    SemanticPrototypeRouter,
)


SEMANTIC_MODES = frozenset({"off", "onnx", "laya"})
PRESET_MODES = frozenset({"fast", "balanced", "patient", "custom"})
IMAGE_MODES = frozenset({"timed", "infinite"})
DEFAULT_IMAGE_WAIT_MS = 1800
DEFAULT_IMAGE_HOLD_TTL_MINUTES = 15

PRESET_CONFIGS: dict[str, dict[str, object]] = {
    "fast": {
        "private_debounce_min_ms": 900,
        "private_debounce_max_ms": 2200,
        "private_debounce_total_ms": 6000,
        "private_debounce_semantic_mode": "off",
    },
    "balanced": {
        "private_debounce_min_ms": 1200,
        "private_debounce_max_ms": 3000,
        "private_debounce_total_ms": 10000,
        "private_debounce_semantic_mode": "off",
    },
    "patient": {
        "private_debounce_min_ms": 1800,
        "private_debounce_max_ms": 3800,
        "private_debounce_total_ms": 12000,
        "private_debounce_semantic_mode": "laya",
    },
}

DEFAULTS = {
    "private_debounce_enabled": True,
    "private_debounce_text_enabled": True,
    "private_debounce_preset": "balanced",
    "private_debounce_semantic_enabled": False,
    "private_debounce_semantic_mode": "off",
    "private_debounce_min_ms": 1200,
    "private_debounce_max_ms": 3000,
    "private_debounce_total_ms": 10000,
    "private_debounce_image_enabled": True,
    "private_debounce_image_mode": "timed",
    "private_debounce_image_wait_ms": DEFAULT_IMAGE_WAIT_MS,
    "private_debounce_image_hold_ttl_minutes": DEFAULT_IMAGE_HOLD_TTL_MINUTES,
}
# Defaults stay adaptive; the wider range also preserves fixed legacy windows.
LIMITS = {
    "private_debounce_min_ms": (10, 120000),
    "private_debounce_max_ms": (10, 120000),
    "private_debounce_total_ms": (10, 120000),
    "private_debounce_image_wait_ms": (10, 120000),
    "private_debounce_image_hold_ttl_minutes": (0, 1440),
}
MAX_MERGED_CHARS = 8000
BARE_IMAGE_CAPTION_WAIT_SECONDS = 4.0
BARE_IMAGE_WAIT_PRESETS = frozenset({"balanced", "patient"})

_UNSET = object()

DEBOUNCE_HOLD_PROTOTYPE_THRESHOLD: float = 0.60
_DEFAULT_DEFERRAL_ROUTER: SemanticPrototypeRouter | None = None

_TERMINAL_PUNCTUATION = ("。", "！", "？", "!", "?", "\n")
_HARD_INCOMPLETE_SUFFIXES = (
    "...", "……", "…", "，", ",", "、", "；", ";", "：", ":", "—", "--",
)
_SOFT_TRAILING_SUFFIXES = ("~", "～")
_INCOMPLETE_SUFFIXES = _HARD_INCOMPLETE_SUFFIXES + _SOFT_TRAILING_SUFFIXES
_SOFT_SUFFIX_COMPLETE_MIN_CHARS = 15


def set_default_deferral_router(router: SemanticPrototypeRouter | None) -> None:
    """Install (or clear) the embedding prototype router for deferral/media-hold detection."""
    global _DEFAULT_DEFERRAL_ROUTER
    _DEFAULT_DEFERRAL_ROUTER = router


def get_default_deferral_router() -> SemanticPrototypeRouter | None:
    """Return the active deferral/media-hold prototype router, if built."""
    return _DEFAULT_DEFERRAL_ROUTER


def infer_preset(min_ms: int, max_ms: int, total_ms: int, semantic_mode: str) -> str:
    """Return the named preset matching the given values, or ``custom``."""
    for name, cfg in PRESET_CONFIGS.items():
        if (
            cfg["private_debounce_min_ms"] == min_ms
            and cfg["private_debounce_max_ms"] == max_ms
            and cfg["private_debounce_total_ms"] == total_ms
            and cfg["private_debounce_semantic_mode"] == semantic_mode
        ):
            return name
    return "custom"


def resolve_semantic_mode(*, semantic_mode=None, semantic_enabled=_UNSET):
    """Resolve the canonical semantic debounce mode as a single source of truth.

    ``semantic_mode`` (``off | laya | onnx``) is canonical. Legacy
    ``semantic_enabled`` is consulted only when ``semantic_mode`` is omitted
    (``None``), so v7.5.3 rows storing ``semantic_mode="laya"`` beside legacy
    ``semantic_enabled=False`` never silently disable Laya.
    """
    if semantic_enabled is not _UNSET and type(semantic_enabled) is not bool:
        raise ValueError("private debounce switch must be boolean")
    if semantic_mode is None:
        return "onnx" if semantic_enabled is True else "off"
    if type(semantic_mode) is not str or semantic_mode not in SEMANTIC_MODES:
        raise ValueError("private debounce semantic mode is invalid")
    return semantic_mode


@dataclass(frozen=True)
class Policy:
    enabled: bool = True
    min_seconds: float = 1.2
    max_seconds: float = 3.0
    total_seconds: float = 10.0
    semantic_enabled: bool = _UNSET  # type: ignore[assignment]
    semantic_mode: str = _UNSET  # type: ignore[assignment]
    preset: str = "balanced"
    text_enabled: bool = True
    image_enabled: bool = True
    image_mode: str = "timed"
    image_wait_seconds: float | None = None
    image_hold_ttl_minutes: int = DEFAULT_IMAGE_HOLD_TTL_MINUTES

    def __post_init__(self):
        if (
            type(self.enabled) is not bool
            or type(self.text_enabled) is not bool
            or type(self.image_enabled) is not bool
        ):
            raise ValueError("private debounce switch must be boolean")
        if type(self.preset) is not str or self.preset not in PRESET_MODES:
            raise ValueError("private debounce preset is invalid")
        if type(self.image_mode) is not str or self.image_mode not in IMAGE_MODES:
            raise ValueError("private debounce image mode is invalid")
        if self.image_wait_seconds is not None:
            if (
                type(self.image_wait_seconds) not in (int, float)
                or not 0.01 <= self.image_wait_seconds <= 120
            ):
                raise ValueError("private debounce image timing is out of range")
        if type(self.image_hold_ttl_minutes) is not int or not 0 <= self.image_hold_ttl_minutes <= 1440:
            raise ValueError("private debounce image hold ttl is out of range")
        if self.semantic_mode is _UNSET:
            if self.semantic_enabled is _UNSET:
                resolved_mode = "off"
            else:
                if type(self.semantic_enabled) is not bool:
                    raise ValueError("private debounce switch must be boolean")
                resolved_mode = "onnx" if self.semantic_enabled else "off"
        else:
            resolved_mode = resolve_semantic_mode(
                semantic_mode=self.semantic_mode,
                semantic_enabled=self.semantic_enabled,
            )
        object.__setattr__(self, "semantic_mode", resolved_mode)
        object.__setattr__(self, "semantic_enabled", resolved_mode != "off")
        for name in ("min_seconds", "max_seconds", "total_seconds"):
            value = getattr(self, name)
            if type(value) not in (int, float) or not 0.01 <= value <= 120:
                raise ValueError("private debounce timing is out of range")
        if self.min_seconds > self.max_seconds:
            raise ValueError("private debounce minimum exceeds maximum")
        if self.total_seconds < self.max_seconds:
            raise ValueError("private debounce total is shorter than one window")

    @property
    def text_active(self) -> bool:
        return bool(self.enabled and self.text_enabled)

    @property
    def image_active(self) -> bool:
        return bool(self.enabled and self.image_enabled)

    @property
    def image_infinite(self) -> bool:
        return bool(self.enabled and self.image_enabled and self.image_mode == "infinite")

    @property
    def any_active(self) -> bool:
        return bool(self.enabled and (self.text_enabled or self.image_enabled))

    @property
    def image_hold_ttl_seconds(self) -> float | None:
        return None if self.image_hold_ttl_minutes <= 0 else float(self.image_hold_ttl_minutes * 60)

    @property
    def effective_image_wait_seconds(self) -> float:
        if self.image_wait_seconds is not None:
            return float(self.image_wait_seconds)
        span = max(0.0, self.max_seconds - self.min_seconds)
        return min(self.max_seconds, max(self.min_seconds, self.min_seconds + span * 0.30))

    @classmethod
    def from_milliseconds(
        cls,
        enabled,
        minimum,
        maximum,
        total,
        *,
        semantic_enabled=_UNSET,
        semantic_mode=None,
        preset=None,
        text_enabled=True,
        image_enabled=True,
        image_mode="timed",
        image_wait_ms=None,
        image_hold_ttl_minutes=DEFAULT_IMAGE_HOLD_TTL_MINUTES,
    ):
        mode = resolve_semantic_mode(
            semantic_mode=semantic_mode, semantic_enabled=semantic_enabled
        )
        inferred = infer_preset(minimum, maximum, total, mode)
        resolved_preset = (
            inferred
            if preset is None
            else ("custom" if preset != "custom" and preset != inferred else preset)
        )
        return cls(
            enabled=enabled,
            min_seconds=minimum / 1000,
            max_seconds=maximum / 1000,
            total_seconds=total / 1000,
            semantic_enabled=mode != "off",
            semantic_mode=mode,
            preset=resolved_preset,
            text_enabled=text_enabled,
            image_enabled=image_enabled,
            image_mode=image_mode,
            image_wait_seconds=None if image_wait_ms is None else image_wait_ms / 1000,
            image_hold_ttl_minutes=image_hold_ttl_minutes,
        )


def visible_characters(text):
    """Count non-whitespace characters, so punctuation and emoji are not zero."""
    return max(1, sum(1 for char in str(text or "") if not char.isspace()))


def content_characters(text) -> int:
    """Count non-whitespace, non-punctuation content characters."""
    count = 0
    for char in str(text or ""):
        if char.isspace():
            continue
        category = unicodedata.category(char)
        if category and category[0] in ("P", "Z", "C"):
            continue
        count += 1
    return count


def has_deferral_or_media_cue(
    text,
    *,
    debounce_hold: bool | None = None,
    prototype_router: SemanticPrototypeRouter | None = None,
    query_vector: Any = None,
    threshold: float = DEBOUNCE_HOLD_PROTOTYPE_THRESHOLD,
) -> bool:
    """Whether the message signals a pause or upcoming image/attachment (zero-wordlist Fail-Open).

    Authoritative signal order:
    1. Explicit Laya ``debounce_hold`` boolean signal when provided.
    2. Embedding ``SemanticPrototypeRouter`` against ``OFFLINE_DEBOUNCE_HOLD_ROUTES``
       (``<0.3 ms``, Fail-Open below ``threshold``).
    3. Strict Fail-Open ``False`` when neither semantic signal is available.
    """
    if type(debounce_hold) is bool:
        return debounce_hold
    stripped = str(text or "").strip()
    if not stripped and query_vector is None:
        return False
    active_router = prototype_router if prototype_router is not None else _DEFAULT_DEFERRAL_ROUTER
    if active_router is None or not active_router.is_ready or query_vector is None:
        return False
    match = active_router.route_vector(query_vector, threshold=threshold)
    return bool(match.matched and match.route == "deferral_hold")


def ends_incomplete(text) -> bool:
    """Whether ``text`` ends with a continuation marker indicating an unfinished thought.

    Hard continuation suffixes (ellipsis, comma, colon, dash) always signal
    incompleteness. Soft trailing ``~``/``～`` marks a short playful opener as
    incomplete (``<= 15`` visible chars), whereas on a ``> 15``-char complete
    sentence it is a tone-softening particle and must not force ``max_seconds``.
    """
    raw = str(text or "").rstrip()
    if raw.endswith(_HARD_INCOMPLETE_SUFFIXES):
        return True
    if raw.endswith(_SOFT_TRAILING_SUFFIXES):
        body = raw.rstrip("~～").rstrip()
        if not body or body.endswith(_HARD_INCOMPLETE_SUFFIXES) or content_characters(body) == 0:
            return True
        vlen = sum(1 for char in raw if not char.isspace())
        return vlen <= _SOFT_SUFFIX_COMPLETE_MIN_CHARS
    return False


_ends_incomplete = ends_incomplete


def _ends_complete(text):
    raw = str(text or "").rstrip()
    if raw.endswith(_TERMINAL_PUNCTUATION):
        return True
    if raw.endswith(_SOFT_TRAILING_SUFFIXES) and not ends_incomplete(raw):
        return True
    return False


def is_short_or_bare_ambiguous(text) -> bool:
    """Whether text is empty, bare punctuation, <=4 visible chars, or trailing-incomplete."""
    stripped = str(text or "").strip()
    if not stripped:
        return True
    if _ends_incomplete(stripped):
        return True
    if content_characters(stripped) == 0:
        return True
    return sum(1 for char in stripped if not char.isspace()) <= 4


def classify_turn_signal(
    text,
    *,
    input_count: int = 1,
    has_attachment: bool = False,
    deferral_satisfied: bool = False,
    debounce_hold: bool | None = None,
    prototype_router: SemanticPrototypeRouter | None = None,
    query_vector: Any = None,
) -> str:
    """Classify the latest burst input into a signal tier for adaptive endpointing."""
    stripped = str(text or "").strip()
    deferral_cue = has_deferral_or_media_cue(
        stripped,
        debounce_hold=debounce_hold,
        prototype_router=prototype_router,
        query_vector=query_vector,
    )
    if deferral_satisfied and not deferral_cue:
        return "deferral_released"
    if deferral_cue:
        return "deferral_cue"
    if not stripped:
        return "attachment_only" if has_attachment else "short_ambiguous"
    if _ends_incomplete(stripped):
        return "short_ambiguous"
    vlen = sum(1 for char in stripped if not char.isspace())
    if content_characters(stripped) == 0 or vlen <= 4:
        return "short_ambiguous"
    if vlen >= 15 or (vlen >= 6 and _ends_complete(stripped)):
        return "clear_complete"
    return "medium_open"


def quiet_seconds(
    text,
    policy,
    *,
    input_count: int = 1,
    has_attachment: bool = False,
    deferral_satisfied: bool = False,
    settle_override_seconds: float | None = None,
    image_only_burst: bool | None = None,
    debounce_hold: bool | None = None,
    prototype_router: SemanticPrototypeRouter | None = None,
    query_vector: Any = None,
):
    """Return the signal-tiered adaptive quiet window for the latest message in the burst.

    Ordinary utterances stay within ``policy.min_seconds..policy.max_seconds``;
    semantic deferral/media-coming holds expand up to ``6.0..8.0s`` (bounded by
    ``policy.total_seconds``) and auto-release rapidly once the attachment arrives.
    Pure image bursts use the independent image debounce wait when enabled.
    """
    if not policy.enabled:
        return 0.0

    signal = classify_turn_signal(
        text,
        input_count=input_count,
        has_attachment=has_attachment,
        deferral_satisfied=deferral_satisfied,
        debounce_hold=debounce_hold,
        prototype_router=prototype_router,
        query_vector=query_vector,
    )
    if signal == "attachment_only":
        pure_image = (input_count <= 1) if image_only_burst is None else bool(image_only_burst)
        if pure_image:
            if not policy.image_enabled:
                return 0.0
            image_wait = policy.effective_image_wait_seconds
            if settle_override_seconds is not None:
                ceiling = max(policy.total_seconds, image_wait)
                return min(ceiling, max(0.01, float(settle_override_seconds)))
            if (policy.image_wait_seconds is None
                    and policy.preset in BARE_IMAGE_WAIT_PRESETS
                    and policy.total_seconds >= BARE_IMAGE_CAPTION_WAIT_SECONDS):
                return min(policy.total_seconds, max(BARE_IMAGE_CAPTION_WAIT_SECONDS, policy.max_seconds))
            return image_wait
        if not policy.text_enabled:
            return 0.0
    elif not policy.text_enabled:
        return 0.0

    if signal == "deferral_cue":
        if policy.total_seconds >= 6.0:
            cue_wait = min(policy.total_seconds, max(policy.max_seconds, min(7.0, policy.total_seconds * 0.75)))
            return max(6.0, cue_wait)
        return min(policy.total_seconds, max(policy.max_seconds, policy.total_seconds * 0.75))

    if settle_override_seconds is not None:
        if signal == "deferral_released":
            released = min(policy.min_seconds, 0.6) if policy.min_seconds > 0.6 else policy.min_seconds
            return min(policy.total_seconds, max(0.01, min(float(settle_override_seconds), released)))
        return min(policy.total_seconds, max(0.01, float(settle_override_seconds)))

    span = max(0.0, policy.max_seconds - policy.min_seconds)

    if signal == "deferral_released":
        return min(policy.min_seconds, 0.6) if policy.min_seconds > 0.6 else policy.min_seconds

    if signal == "clear_complete":
        quiet = (
            policy.min_seconds
            if _ends_complete(text)
            else min(policy.max_seconds, policy.min_seconds + min(0.15, span * 0.12))
        )
    elif signal == "short_ambiguous":
        stripped = str(text or "").strip()
        if not stripped or _ends_incomplete(stripped) or content_characters(stripped) == 0:
            quiet = policy.max_seconds
        else:
            quiet = policy.min_seconds + span * 0.88
    elif signal == "attachment_only":
        if policy.preset in BARE_IMAGE_WAIT_PRESETS and policy.total_seconds >= BARE_IMAGE_CAPTION_WAIT_SECONDS:
            return min(policy.total_seconds, max(BARE_IMAGE_CAPTION_WAIT_SECONDS, policy.max_seconds))
        quiet = policy.min_seconds + span * 0.30
    else:
        vlen = visible_characters(text)
        progress = min(1.0, max(0.0, (vlen - 5) / 10.0))
        quiet = policy.min_seconds + span * (0.58 - 0.36 * progress)

    if input_count >= 2 and span > 0:
        burst_floor = policy.min_seconds + span * 0.40
        quiet = max(quiet, burst_floor)

    return min(policy.max_seconds, max(policy.min_seconds, quiet))


def merge_texts(texts, *, limit=MAX_MERGED_CHARS):
    """Merge consecutive plain-text inputs in order, without inventing text."""
    merged = "\n".join(str(text).strip() for text in texts if str(text).strip())
    return merged[-limit:] if len(merged) > limit else merged
