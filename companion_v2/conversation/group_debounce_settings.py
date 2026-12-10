"""Per-group debounce policy presets, validation, and legacy host-config fallback.

This pure domain module mirrors ``companion_v2/conversation/private_debounce.py``:
it owns only the 5 preset tiers, strict bounds/ordering validation for all 11
group debounce parameters, bidirectional preset inference, and lossless fallback
mapping from the legacy installation-level ``_conf_schema.json``
``group_high_intensity_queue`` object.

Zero I/O and zero host-runtime dependencies.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from math import isfinite
from types import MappingProxyType
from typing import Any, Protocol

from .private_debounce import Policy


PRESET_MODES = frozenset({"off", "standard", "speaker_burst", "group_burst", "smart_natural", "custom"})
BURST_MERGE_SCOPES = frozenset({"speaker", "group"})

DEFAULT_MIN_MS = 800
DEFAULT_MAX_MS = 1600
DEFAULT_TOTAL_MS = 3000
DEFAULT_BURST_WINDOW_SECONDS = 10
DEFAULT_BURST_RATE_THRESHOLD = 4
DEFAULT_BURST_MERGE_SECONDS = 6
DEFAULT_BURST_MAX_MESSAGES = 8
MAX_GROUP_INPUTS = 16

SMART_NATURAL_QUIET_SECONDS = 2.0
SMART_NATURAL_ACTIVE_SECONDS = 4.5
SMART_NATURAL_SAME_SPEAKER_EXTEND_SECONDS = 2.0
SMART_NATURAL_SPEAKER_CHANGE_EXTEND_SECONDS = 0.8
SMART_NATURAL_BARE_IMAGE_MIN_SECONDS = 4.0
SMART_NATURAL_TOTAL_CAP_SECONDS = 10.0
SMART_NATURAL_MENTION_CAP_SECONDS = 1.8
SMART_NATURAL_MIN_MS = 2000
SMART_NATURAL_MAX_MS = 4500
SMART_NATURAL_TOTAL_MS = 10000
SMART_NATURAL_BURST_MERGE_SECONDS = 5

PRESET_CONFIGS: dict[str, dict[str, object]] = {
    "off": {
        "group_debounce_enabled": False,
        "group_debounce_min_ms": DEFAULT_MIN_MS,
        "group_debounce_max_ms": DEFAULT_MAX_MS,
        "group_debounce_total_ms": DEFAULT_TOTAL_MS,
        "group_burst_enabled": False,
        "group_burst_merge_scope": "speaker",
        "group_burst_window_seconds": DEFAULT_BURST_WINDOW_SECONDS,
        "group_burst_rate_threshold": DEFAULT_BURST_RATE_THRESHOLD,
        "group_burst_merge_seconds": DEFAULT_BURST_MERGE_SECONDS,
        "group_burst_max_messages": DEFAULT_BURST_MAX_MESSAGES,
    },
    "standard": {
        "group_debounce_enabled": True,
        "group_debounce_min_ms": DEFAULT_MIN_MS,
        "group_debounce_max_ms": DEFAULT_MAX_MS,
        "group_debounce_total_ms": DEFAULT_TOTAL_MS,
        "group_burst_enabled": False,
        "group_burst_merge_scope": "speaker",
        "group_burst_window_seconds": DEFAULT_BURST_WINDOW_SECONDS,
        "group_burst_rate_threshold": DEFAULT_BURST_RATE_THRESHOLD,
        "group_burst_merge_seconds": DEFAULT_BURST_MERGE_SECONDS,
        "group_burst_max_messages": DEFAULT_BURST_MAX_MESSAGES,
    },
    "speaker_burst": {
        "group_debounce_enabled": True,
        "group_debounce_min_ms": DEFAULT_MIN_MS,
        "group_debounce_max_ms": DEFAULT_MAX_MS,
        "group_debounce_total_ms": DEFAULT_TOTAL_MS,
        "group_burst_enabled": True,
        "group_burst_merge_scope": "speaker",
        "group_burst_window_seconds": DEFAULT_BURST_WINDOW_SECONDS,
        "group_burst_rate_threshold": DEFAULT_BURST_RATE_THRESHOLD,
        "group_burst_merge_seconds": DEFAULT_BURST_MERGE_SECONDS,
        "group_burst_max_messages": DEFAULT_BURST_MAX_MESSAGES,
    },
    "group_burst": {
        "group_debounce_enabled": True,
        "group_debounce_min_ms": DEFAULT_MIN_MS,
        "group_debounce_max_ms": DEFAULT_MAX_MS,
        "group_debounce_total_ms": DEFAULT_TOTAL_MS,
        "group_burst_enabled": True,
        "group_burst_merge_scope": "group",
        "group_burst_window_seconds": DEFAULT_BURST_WINDOW_SECONDS,
        "group_burst_rate_threshold": DEFAULT_BURST_RATE_THRESHOLD,
        "group_burst_merge_seconds": DEFAULT_BURST_MERGE_SECONDS,
        "group_burst_max_messages": DEFAULT_BURST_MAX_MESSAGES,
    },
    "smart_natural": {
        "group_debounce_enabled": True,
        "group_debounce_min_ms": SMART_NATURAL_MIN_MS,
        "group_debounce_max_ms": SMART_NATURAL_MAX_MS,
        "group_debounce_total_ms": SMART_NATURAL_TOTAL_MS,
        "group_burst_enabled": True,
        "group_burst_merge_scope": "group",
        "group_burst_window_seconds": DEFAULT_BURST_WINDOW_SECONDS,
        "group_burst_rate_threshold": DEFAULT_BURST_RATE_THRESHOLD,
        "group_burst_merge_seconds": SMART_NATURAL_BURST_MERGE_SECONDS,
        "group_burst_max_messages": DEFAULT_BURST_MAX_MESSAGES,
    },
}

DEFAULTS: dict[str, object] = {
    "group_debounce_enabled": True,
    "group_debounce_preset": "standard",
    "group_debounce_min_ms": DEFAULT_MIN_MS,
    "group_debounce_max_ms": DEFAULT_MAX_MS,
    "group_debounce_total_ms": DEFAULT_TOTAL_MS,
    "group_burst_enabled": False,
    "group_burst_merge_scope": "speaker",
    "group_burst_window_seconds": DEFAULT_BURST_WINDOW_SECONDS,
    "group_burst_rate_threshold": DEFAULT_BURST_RATE_THRESHOLD,
    "group_burst_merge_seconds": DEFAULT_BURST_MERGE_SECONDS,
    "group_burst_max_messages": DEFAULT_BURST_MAX_MESSAGES,
}

LIMITS: dict[str, tuple[int, int]] = {
    "group_debounce_min_ms": (200, 5000),
    "group_debounce_max_ms": (200, 8000),
    "group_debounce_total_ms": (500, 15000),
    "group_burst_window_seconds": (2, 60),
    "group_burst_rate_threshold": (2, 30),
    "group_burst_merge_seconds": (4, 8),
    "group_burst_max_messages": (2, MAX_GROUP_INPUTS),
}

_CONCRETE_KEYS = frozenset(DEFAULTS) - {"group_debounce_preset"}


def infer_preset(
    *,
    enabled: bool = True,
    min_ms: int = DEFAULT_MIN_MS,
    max_ms: int = DEFAULT_MAX_MS,
    total_ms: int = DEFAULT_TOTAL_MS,
    burst_enabled: bool = False,
    burst_merge_scope: str = "speaker",
    burst_window_seconds: int = DEFAULT_BURST_WINDOW_SECONDS,
    burst_rate_threshold: int = DEFAULT_BURST_RATE_THRESHOLD,
    burst_merge_seconds: int = DEFAULT_BURST_MERGE_SECONDS,
    burst_max_messages: int = DEFAULT_BURST_MAX_MESSAGES,
) -> str:
    """Return the named preset matching concrete group debounce parameters, or ``custom``."""
    if not enabled:
        return "off"
    if not burst_enabled:
        if (
            min_ms == DEFAULT_MIN_MS
            and max_ms == DEFAULT_MAX_MS
            and total_ms == DEFAULT_TOTAL_MS
        ):
            return "standard"
        return "custom"
    if (
        min_ms == SMART_NATURAL_MIN_MS
        and max_ms == SMART_NATURAL_MAX_MS
        and total_ms == SMART_NATURAL_TOTAL_MS
        and burst_merge_scope == "group"
        and burst_window_seconds == DEFAULT_BURST_WINDOW_SECONDS
        and burst_rate_threshold == DEFAULT_BURST_RATE_THRESHOLD
        and burst_merge_seconds == SMART_NATURAL_BURST_MERGE_SECONDS
        and burst_max_messages == DEFAULT_BURST_MAX_MESSAGES
    ):
        return "smart_natural"
    if (
        min_ms == DEFAULT_MIN_MS
        and max_ms == DEFAULT_MAX_MS
        and total_ms == DEFAULT_TOTAL_MS
        and burst_window_seconds == DEFAULT_BURST_WINDOW_SECONDS
        and burst_rate_threshold == DEFAULT_BURST_RATE_THRESHOLD
        and burst_merge_seconds == DEFAULT_BURST_MERGE_SECONDS
        and burst_max_messages == DEFAULT_BURST_MAX_MESSAGES
    ):
        if burst_merge_scope == "speaker":
            return "speaker_burst"
        if burst_merge_scope == "group":
            return "group_burst"
    return "custom"


@dataclass(frozen=True)
class GroupDebounceTurnContext:
    """Pure structural signals describing one group debounce arrival."""

    is_active_group: bool = False
    is_followup: bool = False
    is_same_speaker_followup: bool = False
    is_speaker_change_followup: bool = False
    is_bare_image_without_text: bool = False
    is_pure_sticker: bool = False
    is_mentioned: bool = False
    elapsed_seconds: float = 0.0
    current_remaining_seconds: float = 0.0


@dataclass(frozen=True)
class GroupDebounceWaitPlan:
    """Resolved wait budget for one group debounce arrival."""

    wait_seconds: float
    extend_batch: bool
    cap_seconds: float
    reason: str


class GroupDebounceTimingPolicy(Protocol):
    """Boundary policy computing per-arrival debounce wait and extension rules."""

    def plan_wait(
        self,
        settings: "GroupDebounceSettings",
        turn: GroupDebounceTurnContext,
    ) -> GroupDebounceWaitPlan: ...


class StandardGroupDebounceTimingPolicy:
    """Classic fixed/burst group debounce timing."""

    def plan_wait(
        self,
        settings: "GroupDebounceSettings",
        turn: GroupDebounceTurnContext,
    ) -> GroupDebounceWaitPlan:
        if not settings.active:
            return GroupDebounceWaitPlan(0.0, False, 0.0, "disabled")
        cap = settings.total_seconds
        base = settings.max_seconds if turn.is_active_group else settings.min_seconds
        remaining_cap = max(0.0, cap - max(0.0, float(turn.elapsed_seconds)))
        return GroupDebounceWaitPlan(
            wait_seconds=min(base, remaining_cap),
            extend_batch=True,
            cap_seconds=cap,
            reason="standard",
        )


class SmartNaturalGroupDebounceTimingPolicy:
    """Clean-room situational natural group debounce timing.

    - Quiet group initial wait: 2.0s; active group initial wait: 4.5s
    - Same-speaker continuation: +2.0s; speaker switch: +0.8s
    - Bare image without text: >= 4.0s to capture trailing caption
    - Pure sticker/emoji follow-up: does not extend the open batch
    - Whole-batch hard cap: 10.0s
    - Explicit @mention: fast 1.8s response cap
    """

    def plan_wait(
        self,
        settings: "GroupDebounceSettings",
        turn: GroupDebounceTurnContext,
    ) -> GroupDebounceWaitPlan:
        if not settings.active:
            return GroupDebounceWaitPlan(0.0, False, 0.0, "disabled")
        elapsed = max(0.0, float(turn.elapsed_seconds))
        cap = min(SMART_NATURAL_TOTAL_CAP_SECONDS, settings.total_seconds)
        remaining_cap = max(0.0, cap - elapsed)
        if turn.is_mentioned:
            mention_wait = min(SMART_NATURAL_MENTION_CAP_SECONDS, remaining_cap)
            return GroupDebounceWaitPlan(
                wait_seconds=mention_wait,
                extend_batch=True,
                cap_seconds=SMART_NATURAL_MENTION_CAP_SECONDS,
                reason="mentioned_fast",
            )
        if turn.is_pure_sticker and turn.is_followup:
            return GroupDebounceWaitPlan(
                wait_seconds=max(0.0, min(float(turn.current_remaining_seconds), remaining_cap)),
                extend_batch=False,
                cap_seconds=cap,
                reason="pure_sticker_no_extend",
            )
        if turn.is_bare_image_without_text:
            wait = min(max(SMART_NATURAL_BARE_IMAGE_MIN_SECONDS, settings.min_seconds), remaining_cap)
            return GroupDebounceWaitPlan(
                wait_seconds=wait,
                extend_batch=True,
                cap_seconds=cap,
                reason="bare_image_wait_caption",
            )
        if turn.is_followup:
            if turn.is_same_speaker_followup:
                base = SMART_NATURAL_SAME_SPEAKER_EXTEND_SECONDS
                reason = "same_speaker_extend"
            elif turn.is_speaker_change_followup:
                base = SMART_NATURAL_SPEAKER_CHANGE_EXTEND_SECONDS
                reason = "speaker_change_extend"
            else:
                base = SMART_NATURAL_QUIET_SECONDS
                reason = "followup_default"
            return GroupDebounceWaitPlan(
                wait_seconds=min(base, remaining_cap),
                extend_batch=True,
                cap_seconds=cap,
                reason=reason,
            )
        base = SMART_NATURAL_ACTIVE_SECONDS if turn.is_active_group else SMART_NATURAL_QUIET_SECONDS
        reason = "active_group_open" if turn.is_active_group else "quiet_group_open"
        return GroupDebounceWaitPlan(
            wait_seconds=min(base, remaining_cap),
            extend_batch=True,
            cap_seconds=cap,
            reason=reason,
        )


_STANDARD_TIMING = StandardGroupDebounceTimingPolicy()
_SMART_NATURAL_TIMING = SmartNaturalGroupDebounceTimingPolicy()

GROUP_DEBOUNCE_TIMING_REGISTRY: MappingProxyType[str, GroupDebounceTimingPolicy] = MappingProxyType({
    "off": _STANDARD_TIMING,
    "standard": _STANDARD_TIMING,
    "speaker_burst": _STANDARD_TIMING,
    "group_burst": _STANDARD_TIMING,
    "custom": _STANDARD_TIMING,
    "smart_natural": _SMART_NATURAL_TIMING,
})


def resolve_group_debounce_timing_policy(preset: str | None) -> GroupDebounceTimingPolicy:
    """Resolve the group debounce timing strategy from ``GROUP_DEBOUNCE_TIMING_REGISTRY``."""
    key = str(preset or "standard").strip().lower()
    return GROUP_DEBOUNCE_TIMING_REGISTRY.get(key, _STANDARD_TIMING)


@dataclass(frozen=True)
class GroupDebounceSettings:
    """Validated per-group debounce configuration."""

    enabled: bool = True
    preset: str = "standard"
    min_ms: int = DEFAULT_MIN_MS
    max_ms: int = DEFAULT_MAX_MS
    total_ms: int = DEFAULT_TOTAL_MS
    burst_enabled: bool = False
    burst_merge_scope: str = "speaker"
    burst_window_seconds: int = DEFAULT_BURST_WINDOW_SECONDS
    burst_rate_threshold: int = DEFAULT_BURST_RATE_THRESHOLD
    burst_merge_seconds: int = DEFAULT_BURST_MERGE_SECONDS
    burst_max_messages: int = DEFAULT_BURST_MAX_MESSAGES

    def __post_init__(self) -> None:
        if type(self.enabled) is not bool:
            raise ValueError("group debounce enabled switch must be boolean")
        if type(self.burst_enabled) is not bool:
            raise ValueError("group burst enabled switch must be boolean")
        if type(self.preset) is not str or self.preset not in PRESET_MODES:
            raise ValueError("group debounce preset is invalid")
        if type(self.burst_merge_scope) is not str or self.burst_merge_scope not in BURST_MERGE_SCOPES:
            raise ValueError("group burst merge_scope is invalid")
        int_checks = (
            ("min_ms", "group_debounce_min_ms"),
            ("max_ms", "group_debounce_max_ms"),
            ("total_ms", "group_debounce_total_ms"),
            ("burst_window_seconds", "group_burst_window_seconds"),
            ("burst_rate_threshold", "group_burst_rate_threshold"),
            ("burst_merge_seconds", "group_burst_merge_seconds"),
            ("burst_max_messages", "group_burst_max_messages"),
        )
        for attr, key in int_checks:
            value = getattr(self, attr)
            low, high = LIMITS[key]
            if type(value) is not int or not low <= value <= high:
                raise ValueError(f"{key} must be an integer in [{low}, {high}]")
        if self.min_ms > self.max_ms:
            raise ValueError("group debounce minimum exceeds maximum")
        if self.total_ms < self.max_ms:
            raise ValueError("group debounce total is shorter than maximum")

    @property
    def active(self) -> bool:
        """Whether group debounce is active (``False`` bypasses with 0 wait)."""
        return self.enabled and self.preset != "off"

    @property
    def effective_preset(self) -> str:
        """Canonical active preset (``off`` whenever debouncing is disabled)."""
        return "off" if not self.active else self.preset

    @property
    def min_seconds(self) -> float:
        return self.min_ms / 1000.0

    @property
    def max_seconds(self) -> float:
        return self.max_ms / 1000.0

    @property
    def total_seconds(self) -> float:
        return self.total_ms / 1000.0

    def base_policy(self) -> Policy | None:
        """Return the base ``Policy`` for non-burst windows, or ``None`` when disabled."""
        if not self.active:
            return None
        return Policy(
            enabled=True,
            min_seconds=self.min_seconds,
            max_seconds=self.max_seconds,
            total_seconds=self.total_seconds,
        )

    def to_values(self) -> dict[str, object]:
        """Serialize to the canonical 11-key ``conversation.presentation`` dictionary."""
        return {
            "group_debounce_enabled": self.enabled,
            "group_debounce_preset": self.preset,
            "group_debounce_min_ms": self.min_ms,
            "group_debounce_max_ms": self.max_ms,
            "group_debounce_total_ms": self.total_ms,
            "group_burst_enabled": self.burst_enabled,
            "group_burst_merge_scope": self.burst_merge_scope,
            "group_burst_window_seconds": self.burst_window_seconds,
            "group_burst_rate_threshold": self.burst_rate_threshold,
            "group_burst_merge_seconds": self.burst_merge_seconds,
            "group_burst_max_messages": self.burst_max_messages,
        }

    @classmethod
    def from_preset(cls, preset: str) -> "GroupDebounceSettings":
        """Build a canonical ``GroupDebounceSettings`` from one of the 5 named presets."""
        if type(preset) is not str or preset not in PRESET_MODES:
            raise ValueError("group debounce preset is invalid")
        if preset == "custom":
            return cls(preset="custom")
        cfg = PRESET_CONFIGS[preset]
        return cls(
            enabled=bool(cfg["group_debounce_enabled"]),
            preset=preset,
            min_ms=int(cfg["group_debounce_min_ms"]),
            max_ms=int(cfg["group_debounce_max_ms"]),
            total_ms=int(cfg["group_debounce_total_ms"]),
            burst_enabled=bool(cfg["group_burst_enabled"]),
            burst_merge_scope=str(cfg["group_burst_merge_scope"]),
            burst_window_seconds=int(cfg["group_burst_window_seconds"]),
            burst_rate_threshold=int(cfg["group_burst_rate_threshold"]),
            burst_merge_seconds=int(cfg["group_burst_merge_seconds"]),
            burst_max_messages=int(cfg["group_burst_max_messages"]),
        )

    @classmethod
    def from_values(
        cls,
        values: Mapping[str, Any] | None,
        *,
        fallback: "GroupDebounceSettings | None" = None,
    ) -> "GroupDebounceSettings":
        """Validate and normalize a mapping of group debounce settings."""
        if values is None:
            return fallback if fallback is not None else cls()
        if not isinstance(values, Mapping):
            raise ValueError("group debounce settings must be a mapping")

        base = fallback.to_values() if fallback is not None else dict(DEFAULTS)
        has_preset = "group_debounce_preset" in values
        raw_preset = values["group_debounce_preset"] if has_preset else None
        if has_preset:
            if type(raw_preset) is not str or raw_preset not in PRESET_MODES:
                raise ValueError("group debounce preset is invalid")
            preset_cfg = PRESET_CONFIGS.get(raw_preset)
            if isinstance(preset_cfg, dict):
                # Expand unspecified concrete keys from the selected preset so
                # partial overrides like {"group_debounce_preset": "speaker_burst"}
                # resolve cleanly without losing explicitly supplied overrides.
                for key, default_val in preset_cfg.items():
                    if key not in values:
                        base[key] = default_val

        merged = {
            key: values[key] if key in values else base[key]
            for key in DEFAULTS
        }

        enabled = merged["group_debounce_enabled"]
        min_ms = merged["group_debounce_min_ms"]
        max_ms = merged["group_debounce_max_ms"]
        total_ms = merged["group_debounce_total_ms"]
        burst_enabled = merged["group_burst_enabled"]
        burst_merge_scope = merged["group_burst_merge_scope"]
        burst_window_seconds = merged["group_burst_window_seconds"]
        burst_rate_threshold = merged["group_burst_rate_threshold"]
        burst_merge_seconds = merged["group_burst_merge_seconds"]
        burst_max_messages = merged["group_burst_max_messages"]

        # Pre-validate primitive types before preset inference so bad types fail cleanly.
        if type(enabled) is not bool or type(burst_enabled) is not bool:
            raise ValueError("group debounce switches must be boolean")
        if type(burst_merge_scope) is not str or burst_merge_scope not in BURST_MERGE_SCOPES:
            raise ValueError("group burst merge_scope is invalid")
        for key in LIMITS:
            val = merged[key]
            low, high = LIMITS[key]
            if type(val) is not int or not low <= val <= high:
                raise ValueError(f"{key} must be an integer in [{low}, {high}]")

        inferred = infer_preset(
            enabled=enabled,
            min_ms=min_ms,
            max_ms=max_ms,
            total_ms=total_ms,
            burst_enabled=burst_enabled,
            burst_merge_scope=burst_merge_scope,
            burst_window_seconds=burst_window_seconds,
            burst_rate_threshold=burst_rate_threshold,
            burst_merge_seconds=burst_merge_seconds,
            burst_max_messages=burst_max_messages,
        )
        if not has_preset:
            resolved_preset = inferred
        elif raw_preset == "off":
            resolved_preset = "off"
        elif not enabled:
            resolved_preset = "off"
        elif raw_preset == "custom":
            resolved_preset = "custom"
        elif raw_preset != inferred:
            resolved_preset = "custom"
        else:
            resolved_preset = raw_preset

        return cls(
            enabled=enabled,
            preset=resolved_preset,
            min_ms=min_ms,
            max_ms=max_ms,
            total_ms=total_ms,
            burst_enabled=burst_enabled,
            burst_merge_scope=burst_merge_scope,
            burst_window_seconds=burst_window_seconds,
            burst_rate_threshold=burst_rate_threshold,
            burst_merge_seconds=burst_merge_seconds,
            burst_max_messages=burst_max_messages,
        )

    @classmethod
    def from_legacy_host_config(cls, config: Mapping[str, Any] | None) -> "GroupDebounceSettings":
        """Map legacy ``_conf_schema.json`` ``group_high_intensity_queue`` losslessly.

        Invalid or absent legacy configs fail open to the default ``standard`` tier.
        """
        if not isinstance(config, Mapping):
            return cls()
        raw = config.get("group_high_intensity_queue")
        if not isinstance(raw, Mapping):
            return cls()
        try:
            burst_enabled = raw.get("enabled", False)
            if type(burst_enabled) is not bool:
                raise ValueError("legacy group_high_intensity_queue.enabled must be boolean")
            if not burst_enabled:
                return cls()

            raw_scope = raw.get("merge_scope", "speaker")
            if raw_scope is None:
                raw_scope = "speaker"
            if type(raw_scope) is not str:
                raise ValueError("legacy merge_scope must be string")
            scope = raw_scope.strip().lower() or "speaker"
            if scope not in BURST_MERGE_SCOPES:
                raise ValueError("legacy merge_scope is invalid")

            raw_window = raw.get("burst_window_seconds", DEFAULT_BURST_WINDOW_SECONDS)
            raw_merge = raw.get("burst_merge_seconds", DEFAULT_BURST_MERGE_SECONDS)
            if (
                type(raw_window) not in (int, float)
                or isinstance(raw_window, bool)
                or not isfinite(raw_window)
                or not 2.0 <= float(raw_window) <= 60.0
            ):
                raise ValueError("legacy burst_window_seconds out of range")
            if (
                type(raw_merge) not in (int, float)
                or isinstance(raw_merge, bool)
                or not isfinite(raw_merge)
                or not 4.0 <= float(raw_merge) <= 8.0
            ):
                raise ValueError("legacy burst_merge_seconds out of range")

            raw_rate = raw.get("burst_rate_threshold", DEFAULT_BURST_RATE_THRESHOLD)
            raw_max = raw.get("burst_max_messages", DEFAULT_BURST_MAX_MESSAGES)
            if type(raw_rate) is not int or not 2 <= raw_rate <= 30:
                raise ValueError("legacy burst_rate_threshold out of range")
            if type(raw_max) is not int or not 2 <= raw_max <= MAX_GROUP_INPUTS:
                raise ValueError("legacy burst_max_messages out of range")

            window_sec = int(round(float(raw_window)))
            merge_sec = int(round(float(raw_merge)))
            exact_preset_floats = (
                float(raw_window) == float(DEFAULT_BURST_WINDOW_SECONDS)
                and float(raw_merge) == float(DEFAULT_BURST_MERGE_SECONDS)
            )
            inferred = infer_preset(
                enabled=True,
                min_ms=DEFAULT_MIN_MS,
                max_ms=DEFAULT_MAX_MS,
                total_ms=DEFAULT_TOTAL_MS,
                burst_enabled=True,
                burst_merge_scope=scope,
                burst_window_seconds=window_sec,
                burst_rate_threshold=raw_rate,
                burst_merge_seconds=merge_sec,
                burst_max_messages=raw_max,
            )
            resolved_preset = inferred if exact_preset_floats else "custom"
            return cls(
                enabled=True,
                preset=resolved_preset,
                min_ms=DEFAULT_MIN_MS,
                max_ms=DEFAULT_MAX_MS,
                total_ms=DEFAULT_TOTAL_MS,
                burst_enabled=True,
                burst_merge_scope=scope,
                burst_window_seconds=window_sec,
                burst_rate_threshold=raw_rate,
                burst_merge_seconds=merge_sec,
                burst_max_messages=raw_max,
            )
        except (TypeError, ValueError):
            return cls()


def from_legacy_host_config(config: Mapping[str, Any] | None) -> GroupDebounceSettings:
    """Convenience wrapper for ``GroupDebounceSettings.from_legacy_host_config``."""
    return GroupDebounceSettings.from_legacy_host_config(config)
