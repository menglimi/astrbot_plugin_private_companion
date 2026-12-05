"""Dual-zone role system prefix foundation for byte-stable LLM KV-Cache sharing.

This module establishes a single source of truth that physically separates:

- **Zone A** (:class:`ZoneAPrefixBundle`, placed in the ``system`` message):
  pure persona, stable role profile, worldview, and stable guidelines. Keyed
  exclusively by :class:`RolePrefixIdentity` ``(role_id, binding_rev,
  persona_hash, worldview_hash)`` so every channel for the same role version
  shares a byte-identical system prefix with zero SQLite I/O.
- **Zone B** (:class:`ZoneBDynamicTail`, appended to the ``user`` tail):
  real-time timestamps, dynamic context fragments, channel-specific ephemeral
  JSON output protocols, and inner monologue/round anchors across six channels
  (foreground chat, proactive, state maintenance, agenda, diary, dream).

Pure domain module under ``companion_v2``: zero imports from ``astrbot_host``
or external host SDKs, zero database/file I/O, thread-safe bounded LRU cache.
"""

from __future__ import annotations

from collections import OrderedDict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from enum import Enum
import hashlib
import json
import logging
import re
import threading
from types import MappingProxyType
from typing import Any


logger = logging.getLogger(__name__)

DEFAULT_CACHE_MAX_ENTRIES = 128
MAX_IDENTITY_FIELD_CHARS = 512
EMPTY_TEXT_SHA256 = hashlib.sha256(b"").hexdigest()


class PrefixChannel(str, Enum):
    """The six conversation/background channels that share a role's Zone A prefix."""

    FOREGROUND_CHAT = "foreground_chat"
    PROACTIVE = "proactive"
    STATE_MAINTENANCE = "state_maintenance"
    AGENDA = "agenda"
    JOURNAL_DIARY = "journal_diary"
    JOURNAL_DREAM = "journal_dream"


ALL_PREFIX_CHANNELS: tuple[PrefixChannel, ...] = tuple(PrefixChannel)


class ZoneABlockKind(str, Enum):
    """Canonical static block kinds ordered deterministically inside Zone A."""

    PERSONA = "persona"
    ROLE_PROFILE = "role_profile"
    WORLDVIEW = "worldview"
    STABLE_RULES = "stable_rules"
    PINNED_CONTEXT = "pinned_context"


class VolatilePolicy(str, Enum):
    """How Zone A assembly handles volatile tokens detected in rendered text."""

    WARN = "warn"
    STRICT = "strict"
    IGNORE = "ignore"


_CANONICAL_KIND_RANK: Mapping[str, int] = MappingProxyType({
    ZoneABlockKind.PERSONA.value: 10,
    ZoneABlockKind.ROLE_PROFILE.value: 20,
    ZoneABlockKind.WORLDVIEW.value: 30,
    ZoneABlockKind.STABLE_RULES.value: 40,
    ZoneABlockKind.PINNED_CONTEXT.value: 50,
})

_DEFAULT_BLOCK_TITLES: Mapping[str, str] = MappingProxyType({
    ZoneABlockKind.PERSONA.value: "",
    ZoneABlockKind.ROLE_PROFILE.value: "角色稳定档案",
    ZoneABlockKind.WORLDVIEW.value: "世界观设定",
    ZoneABlockKind.STABLE_RULES.value: "稳定准则",
    ZoneABlockKind.PINNED_CONTEXT.value: "",
})

_CHANNEL_LABELS: Mapping[PrefixChannel, str] = MappingProxyType({
    PrefixChannel.FOREGROUND_CHAT: "前台对话",
    PrefixChannel.PROACTIVE: "主动消息",
    PrefixChannel.STATE_MAINTENANCE: "状态维护",
    PrefixChannel.AGENDA: "日程规划",
    PrefixChannel.JOURNAL_DIARY: "私人日记",
    PrefixChannel.JOURNAL_DREAM: "梦境记录",
})

_DEFAULT_CHANNEL_JSON_PROTOCOLS: Mapping[PrefixChannel, str] = MappingProxyType({
    PrefixChannel.FOREGROUND_CHAT: "",
    PrefixChannel.PROACTIVE: (
        '本轮仅输出一个 JSON 对象：{"decision":"send"|"skip","text":"用户可见正文",'
        '"decision_confidence":0.0-1.0}（skip 时 text 为空并附 skip_reason）。'
    ),
    PrefixChannel.STATE_MAINTENANCE: (
        '本轮仅输出角色状态 JSON 对象：包含 energy/hunger/health/sleep/busy/mood/location/'
        'presence/online_mode/conditions 等字段，不向聊天对象写回复。'
    ),
    PrefixChannel.AGENDA: (
        '本轮仅输出日程规划 JSON 对象：包含 schedule_items（title/start/end/detail）'
        '及必要的调整说明，所有时间使用本地时区 ISO 格式。'
    ),
    PrefixChannel.JOURNAL_DIARY: (
        '本轮仅输出日记 JSON 对象：{"body":"日记正文","form":"文体","recall":null,"afterglow":""}。'
    ),
    PrefixChannel.JOURNAL_DREAM: (
        '本轮仅输出梦境 JSON 对象：{"body":"梦境内容或片段","form":"梦的记法",'
        '"recall":"full"|"fragments"|"afterglow","afterglow":"醒后余韵"}。'
    ),
})

# Volatile timestamp / counter metadata keys that must never leak into Zone A
# structured blocks and break prompt-prefix KV-Cache reuse.
VOLATILE_METADATA_KEYS: frozenset[str] = frozenset({
    "context_at",
    "captured_at",
    "observed_at",
    "generated_at",
    "rendered_at",
    "requested_at",
    "fetched_at",
    "evaluated_at",
    "measured_at",
    "synced_at",
    "updated_at",
    "last_seen",
    "last_seen_at",
    "local_now",
    "current_time",
    "server_time",
    "wall_clock",
    "now_iso",
    "now_utc",
    "minutes_until_midnight",
    "minutes_since_latest_message",
    "minutes_since_latest_dialogue",
    "minutes_since_latest_proactive",
    "minutes_since_latest_user_message",
    "minutes_since_latest_assistant_message",
})

# Linear-time regexes (zero nested quantifiers) for volatile token detection.
_ISO_MICROSECOND_RE = re.compile(
    r"(?<!\d)\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}\.\d{1,9}(?:Z|[+-]\d{2}:?\d{2})?(?!\d)"
)
_ISO_SECOND_RE = re.compile(
    r"(?<!\d)\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:Z|[+-]\d{2}:?\d{2})?(?!\d)"
)
_CLOCK_SECOND_RE = re.compile(
    r"(?<!\d)(?:[01]\d|2[0-3]):[0-5]\d:[0-5]\d(?!\d)"
)
_LIVE_CLOCK_LABEL_RE = re.compile(
    r"(?:当前时间|此刻时间|现在时间|实时时间|本地时间|current_time|local_now)"
    r"\s*[:：=]\s*[^\n\r,，;；}）】]{1,40}",
    re.IGNORECASE,
)
_VOLATILE_JSON_KEY_RE = re.compile(
    r'"(?:context_at|captured_at|observed_at|generated_at|rendered_at|requested_at|'
    r"fetched_at|evaluated_at|measured_at|synced_at|last_seen|last_seen_at|local_now|"
    r"current_time|server_time|wall_clock|now_iso|now_utc|minutes_until_midnight|"
    r'minutes_since_latest_[a-z_]{1,24}|msg_count|active_days)"\s*:'
)
_EPOCH_TS_RE = re.compile(
    r'(?:"(?:timestamp|ts|epoch_ms|unix_ts)"\s*:\s*|(?<![\w])(?:ts|timestamp|epoch_ms)=)'
    r"1[5-9]\d{8}(?:\d{3})?(?!\d)"
)
_CHANNEL_JSON_DIRECTIVE_RE = re.compile(
    r"(?:从\s*\{\s*开始[、,，]?\s*到\s*\}\s*结束|"
    r"仅输出\s*(?:一个\s*)?(?:合法的\s*)?JSON|"
    r"只输出\s*(?:一个\s*)?(?:合法的\s*)?JSON|"
    r"仅输出\s*\{[^\n\r]{0,80}\}|"
    r"output\s+only\s+(?:a\s+)?(?:valid\s+)?json(?:\s+object)?|"
    r"return\s+only\s+(?:a\s+)?(?:valid\s+)?json(?:\s+object)?)",
    re.IGNORECASE,
)
_CHANNEL_JSON_SCHEMA_KEY_RE = re.compile(
    r'"(?:decision_confidence|skip_reason|online_mode|review_after_minutes|'
    r'dream_fragments|afterglow|schedule_items|contact_intent|contact_brief|'
    r'maintenance_basis)"\s*:|'
    r'"decision"\s*:\s*"(?:send|skip)"'
)
_EPHEMERAL_TURN_MARKER_RE = re.compile(
    r'"(?:turn_id|event_id|request_id|trace_id|cause_id|round_guidance)"\s*:|'
    r"<companion_v2_native_functional_command(?:_receipt)?>|"
    r"<round_guidance>"
)
_TIMESTAMP_KEY_SUFFIXES = ("_at", "_timestamp", "_time")
_MULTI_BLANK_RE = re.compile(r"\n{3,}")


def hash_utf8(text: str) -> str:
    """Return the lowercase 64-char SHA-256 hex digest of UTF-8 bytes."""
    if not isinstance(text, str):
        raise TypeError("hash_utf8 expects a str")
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def normalize_prefix_text(text: str) -> str:
    """Canonicalize line endings and outer whitespace for byte-stable prompts."""
    if not isinstance(text, str):
        raise TypeError("prefix text must be a str")
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    lines = [line.rstrip() for line in normalized.split("\n")]
    joined = "\n".join(lines).strip()
    return _MULTI_BLANK_RE.sub("\n\n", joined)


def hash_stable_text(text: str) -> str:
    """Compute a deterministic SHA-256 hash over normalized static text."""
    return hash_utf8(normalize_prefix_text(text))


def coerce_channel(channel: PrefixChannel | str) -> PrefixChannel:
    """Validate and coerce a channel identifier into :class:`PrefixChannel`."""
    if isinstance(channel, PrefixChannel):
        return channel
    if isinstance(channel, str):
        try:
            return PrefixChannel(channel.strip())
        except ValueError as exc:
            valid = ", ".join(item.value for item in ALL_PREFIX_CHANNELS)
            raise ValueError(f"unsupported prefix channel {channel!r}; expected one of: {valid}") from exc
    raise TypeError(f"channel must be PrefixChannel or str, got {type(channel).__name__}")


def coerce_volatile_policy(policy: VolatilePolicy | str) -> VolatilePolicy:
    """Validate and coerce a volatile-token handling policy."""
    if isinstance(policy, VolatilePolicy):
        return policy
    if isinstance(policy, str):
        try:
            return VolatilePolicy(policy.strip().lower())
        except ValueError as exc:
            raise ValueError(f"unsupported volatile_policy {policy!r}; expected warn, strict, or ignore") from exc
    raise TypeError(f"volatile_policy must be VolatilePolicy or str, got {type(policy).__name__}")


def _validate_opaque(value: str, *, field: str, allow_empty: bool = False) -> str:
    if type(value) is not str:
        raise ValueError(f"{field} must be a str")
    if not value:
        if allow_empty:
            return value
        raise ValueError(f"{field} must be a non-empty string")
    if value != value.strip() or "\n" in value or "\r" in value or "\x00" in value:
        raise ValueError(f"{field} must not contain surrounding whitespace or control newlines")
    if len(value) > MAX_IDENTITY_FIELD_CHARS:
        raise ValueError(f"{field} exceeds {MAX_IDENTITY_FIELD_CHARS} characters")
    return value


def _canonical_json(value: Any) -> str:
    def _default(item: Any) -> Any:
        if isinstance(item, (datetime, date)):
            return item.isoformat()
        if isinstance(item, Enum):
            return item.value
        raise TypeError(f"unsupported JSON value type: {type(item).__name__}")

    return json.dumps(
        value,
        default=_default,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )


def _is_full_iso_datetime(value: str) -> bool:
    return bool(_ISO_MICROSECOND_RE.fullmatch(value) or _ISO_SECOND_RE.fullmatch(value))


def _is_subsecond_iso_datetime(value: str) -> bool:
    return bool(_ISO_MICROSECOND_RE.fullmatch(value))


def strip_volatile_metadata(
    value: Any,
    *,
    extra_strip_keys: frozenset[str] = frozenset(),
    preserve_keys: frozenset[str] = frozenset(),
) -> Any:
    """Recursively strip volatile microsecond/ISO timestamp metadata fields.

    Pure function: never mutates the input structure. Date-only static values
    (e.g. ``"birthday": "2001-05-12"``) and coarse habit clocks (e.g.
    ``"sleep_time": "23:00"``) are preserved untouched.
    """
    blocked = (VOLATILE_METADATA_KEYS | extra_strip_keys) - preserve_keys
    cleaned, _ = _strip_volatile_metadata_inner(value, blocked=blocked, preserve=preserve_keys)
    return cleaned


def _strip_volatile_metadata_inner(
    value: Any,
    *,
    blocked: frozenset[str],
    preserve: frozenset[str],
) -> tuple[Any, bool]:
    if isinstance(value, Mapping):
        changed = False
        cleaned: dict[str, Any] = {}
        for raw_key, raw_item in value.items():
            key = str(raw_key)
            key_lower = key.casefold()
            if key in blocked or key_lower in blocked:
                changed = True
                continue
            if key not in preserve and key_lower not in preserve:
                if isinstance(raw_item, datetime):
                    changed = True
                    continue
                if isinstance(raw_item, str):
                    candidate = raw_item.strip()
                    if _is_subsecond_iso_datetime(candidate):
                        changed = True
                        continue
                    if key_lower.endswith(_TIMESTAMP_KEY_SUFFIXES) and _is_full_iso_datetime(candidate):
                        changed = True
                        continue
            sub_cleaned, sub_changed = _strip_volatile_metadata_inner(
                raw_item, blocked=blocked, preserve=preserve
            )
            if sub_changed:
                changed = True
            # Drop nested dict shells that contained ONLY stripped volatile keys.
            if sub_changed and isinstance(raw_item, Mapping) and raw_item and sub_cleaned == {}:
                continue
            cleaned[key] = sub_cleaned
        return cleaned, changed

    if isinstance(value, (list, tuple)):
        changed = False
        items: list[Any] = []
        for entry in value:
            sub_cleaned, sub_changed = _strip_volatile_metadata_inner(
                entry, blocked=blocked, preserve=preserve
            )
            if sub_changed:
                changed = True
            if sub_changed and isinstance(entry, Mapping) and entry and sub_cleaned == {}:
                continue
            items.append(sub_cleaned)
        return items, changed

    return value, False


def _sanitize_json_line_or_keep(
    line: str,
    *,
    extra_strip_keys: frozenset[str],
    preserve_keys: frozenset[str],
) -> tuple[str | None, bool]:
    """Strip volatile metadata fields from a standalone JSON object/array line."""
    stripped = line.strip()
    if len(stripped) < 2 or stripped[0] not in "{[" or stripped[-1] not in "}]":
        return line, False
    try:
        parsed = json.loads(stripped)
    except (TypeError, ValueError):
        return line, False
    if not isinstance(parsed, (dict, list)):
        return line, False
    blocked = (VOLATILE_METADATA_KEYS | extra_strip_keys) - preserve_keys
    cleaned, changed = _strip_volatile_metadata_inner(parsed, blocked=blocked, preserve=preserve_keys)
    if not changed:
        return line, False
    if (isinstance(parsed, dict) and parsed and cleaned == {}) or (
        isinstance(parsed, list) and parsed and cleaned == []
    ):
        return None, True
    return _canonical_json(cleaned), True


def sanitize_zone_a_payload(
    value: Any,
    *,
    strip_metadata: bool = True,
    extra_strip_keys: frozenset[str] = frozenset(),
    preserve_keys: frozenset[str] = frozenset(),
) -> str:
    """Normalize structured or text Zone A input into deterministic UTF-8 text.

    - Structured ``Mapping`` / ``list`` payloads have volatile timestamp
      metadata fields stripped (when ``strip_metadata=True``) and are
      serialized deterministically with ``sort_keys=True``.
    - Duck-typed contribution objects exposing ``.payload`` (and optional
      ``.state``) are unwrapped cleanly without importing host/storage modules.
    - Text blocks with standalone JSON envelope lines (such as pinned
      ``growth`` / ``self_review`` sections) have volatile metadata keys inside
      those JSON lines stripped automatically while leaving natural prose
      untouched so accidental prose leaks remain visible to
      :func:`detect_volatile_tokens`.
    """
    if value is None:
        return ""
    if hasattr(value, "payload") and not isinstance(value, (str, bytes, Mapping)):
        state = getattr(value, "state", None)
        state_val = state.value if isinstance(state, Enum) else state
        if state_val is not None and str(state_val).casefold() != "ready":
            return ""
        value = getattr(value, "payload")
        if value is None:
            return ""

    if isinstance(value, Mapping):
        if strip_metadata:
            blocked = (VOLATILE_METADATA_KEYS | extra_strip_keys) - preserve_keys
            cleaned, changed = _strip_volatile_metadata_inner(value, blocked=blocked, preserve=preserve_keys)
            if changed and value and cleaned == {}:
                return ""
            if not cleaned:
                return ""
            return _canonical_json(cleaned)
        return _canonical_json(value) if value else ""

    if isinstance(value, (list, tuple)):
        if not value:
            return ""
        if all(isinstance(item, str) for item in value):
            parts = [
                sanitize_zone_a_payload(
                    item,
                    strip_metadata=strip_metadata,
                    extra_strip_keys=extra_strip_keys,
                    preserve_keys=preserve_keys,
                )
                for item in value
            ]
            return "\n".join(part for part in parts if part)
        if strip_metadata:
            blocked = (VOLATILE_METADATA_KEYS | extra_strip_keys) - preserve_keys
            cleaned, changed = _strip_volatile_metadata_inner(value, blocked=blocked, preserve=preserve_keys)
            if changed and value and cleaned == []:
                return ""
            return _canonical_json(cleaned) if cleaned else ""
        return _canonical_json(list(value))

    if not isinstance(value, str):
        raise TypeError(f"unsupported Zone A payload type: {type(value).__name__}")

    normalized = normalize_prefix_text(value)
    if not normalized or not strip_metadata:
        return normalized

    # Fast path: whole text is a single JSON object/array.
    if normalized[0] in "{[" and normalized[-1] in "}]":
        replaced, changed = _sanitize_json_line_or_keep(
            normalized, extra_strip_keys=extra_strip_keys, preserve_keys=preserve_keys
        )
        if changed:
            return "" if replaced is None else replaced
        # Even if no volatile keys were present, canonicalize valid JSON key order.
        try:
            parsed = json.loads(normalized)
            if isinstance(parsed, (dict, list)):
                return _canonical_json(parsed)
        except (TypeError, ValueError):
            pass
        return normalized

    # Multi-line block: strip volatile metadata inside standalone JSON lines.
    out_lines: list[str] = []
    any_changed = False
    for line in normalized.split("\n"):
        replaced, changed = _sanitize_json_line_or_keep(
            line, extra_strip_keys=extra_strip_keys, preserve_keys=preserve_keys
        )
        if changed:
            any_changed = True
            if replaced is not None:
                out_lines.append(replaced)
        else:
            out_lines.append(line)
    if not any_changed:
        return normalized
    return normalize_prefix_text("\n".join(out_lines))


@dataclass(frozen=True, slots=True)
class VolatileTokenFinding:
    """One cache-busting pattern detected inside a rendered Zone A system prefix."""

    code: str
    severity: str
    excerpt: str
    start: int
    end: int
    hint: str


class VolatilePrefixError(ValueError):
    """Raised in strict mode when Zone A contains cache-busting volatile tokens."""

    def __init__(
        self,
        findings: Sequence[VolatileTokenFinding],
        *,
        identity: RolePrefixIdentity | None = None,
    ) -> None:
        self.findings: tuple[VolatileTokenFinding, ...] = tuple(findings)
        self.identity = identity
        summary = ", ".join(f"{item.code}({item.excerpt!r})" for item in self.findings[:5])
        role_hint = f" for role={identity.role_id!r}" if identity is not None else ""
        super().__init__(f"Zone A prefix contains volatile cache-busting tokens{role_hint}: {summary}")


def _span_overlaps(start: int, end: int, occupied: list[tuple[int, int]]) -> bool:
    for occ_start, occ_end in occupied:
        if start < occ_end and end > occ_start:
            return True
    return False


def _bounded_excerpt(text: str, max_chars: int = 80) -> str:
    compact = " ".join(text.split())
    if len(compact) <= max_chars:
        return compact
    return compact[: max_chars - 1] + "…"


_VOLATILE_SCAN_RULES: tuple[tuple[re.Pattern[str], str, str, str | None, str], ...] = (
    (
        _ISO_MICROSECOND_RE,
        "iso_microsecond_timestamp",
        "high",
        "time",
        "strip microsecond metadata field or move timestamp into Zone B user tail",
    ),
    (
        _ISO_SECOND_RE,
        "iso_datetime_second",
        "high",
        "time",
        "move second-level ISO timestamp into Zone B user tail",
    ),
    (
        _CLOCK_SECOND_RE,
        "realtime_clock_second",
        "high",
        "time",
        "move real-time clock reading into Zone B user tail",
    ),
    (
        _LIVE_CLOCK_LABEL_RE,
        "realtime_clock_second",
        "high",
        None,
        "move live current-time label into Zone B user tail",
    ),
    (
        _VOLATILE_JSON_KEY_RE,
        "volatile_metadata_key",
        "high",
        None,
        "strip volatile metadata envelope key before Zone A assembly",
    ),
    (
        _EPOCH_TS_RE,
        "unix_epoch_timestamp",
        "high",
        None,
        "move epoch timestamp out of shared Zone A prefix",
    ),
    (
        _CHANNEL_JSON_DIRECTIVE_RE,
        "channel_json_protocol",
        "high",
        "protocol",
        "move channel-specific JSON output directive into Zone B user tail",
    ),
    (
        _CHANNEL_JSON_SCHEMA_KEY_RE,
        "channel_json_protocol",
        "high",
        "protocol",
        "move channel-specific JSON schema contract into Zone B user tail",
    ),
    (
        _EPHEMERAL_TURN_MARKER_RE,
        "ephemeral_turn_marker",
        "medium",
        None,
        "move per-turn identifier or ephemeral command tag into Zone B user tail",
    ),
)


def detect_volatile_tokens(text: str) -> tuple[VolatileTokenFinding, ...]:
    """Statically scan Zone A text for high-risk KV-Cache busting patterns.

    Detects:
    - ``iso_microsecond_timestamp``: sub-second ISO-8601 timestamps
    - ``iso_datetime_second``: second-precision ISO-8601 timestamps
    - ``realtime_clock_second``: ``HH:MM:SS`` live clocks or explicit live-clock labels
    - ``volatile_metadata_key``: volatile envelope keys (``context_at``, ``local_now``, etc.)
    - ``unix_epoch_timestamp``: 10/13-digit epoch timestamps
    - ``channel_json_protocol``: channel-specific ephemeral JSON output contracts
    - ``ephemeral_turn_marker``: per-turn identifiers or dynamic command tags

    Static dates (``2001-05-12``) and coarse persona routines (``23:00 睡觉``)
    are intentionally NOT flagged.
    """
    if not isinstance(text, str):
        raise TypeError("detect_volatile_tokens expects a str")
    if not text:
        return ()

    findings: list[VolatileTokenFinding] = []
    occupied_by_group: dict[str, list[tuple[int, int]]] = {}

    for pattern, code, severity, span_group, hint in _VOLATILE_SCAN_RULES:
        occupied = occupied_by_group.setdefault(span_group, []) if span_group else None
        for match in pattern.finditer(text):
            span = match.span()
            if occupied is not None:
                if _span_overlaps(span[0], span[1], occupied):
                    continue
                occupied.append(span)
            findings.append(
                VolatileTokenFinding(
                    code=code,
                    severity=severity,
                    excerpt=_bounded_excerpt(match.group(0)),
                    start=span[0],
                    end=span[1],
                    hint=hint,
                )
            )

    findings.sort(key=lambda item: (item.start, item.end, item.code))
    return tuple(findings)


@dataclass(frozen=True, slots=True)
class RolePrefixIdentity:
    """Immutable strongly-typed cache version key for a role's Zone A prefix.

    Any mutation to ``role_id``, ``binding_rev``, ``persona_hash``, or
    ``worldview_hash`` yields a distinct identity and automatically rotates the
    cached Zone A bundle with zero cross-role bleed.
    """

    role_id: str
    binding_rev: int
    persona_hash: str
    worldview_hash: str = ""

    def __post_init__(self) -> None:
        _validate_opaque(self.role_id, field="role_id")
        if type(self.binding_rev) is not int or self.binding_rev < 0:
            raise ValueError("binding_rev must be a non-negative int")
        _validate_opaque(self.persona_hash, field="persona_hash")
        _validate_opaque(self.worldview_hash, field="worldview_hash", allow_empty=True)

    @property
    def fingerprint(self) -> str:
        """Stable 64-char SHA-256 fingerprint of this identity tuple."""
        return hash_utf8(_canonical_json([
            self.role_id,
            self.binding_rev,
            self.persona_hash,
            self.worldview_hash,
        ]))

    @classmethod
    def from_content(
        cls,
        *,
        role_id: str,
        binding_rev: int,
        persona_text: str,
        worldview_text: str = "",
        profile_text: str = "",
        stable_rules_text: str = "",
    ) -> RolePrefixIdentity:
        """Build an identity by deterministically hashing normalized static texts."""
        norm_persona = normalize_prefix_text(persona_text)
        norm_profile = normalize_prefix_text(profile_text) if profile_text else ""
        norm_rules = normalize_prefix_text(stable_rules_text) if stable_rules_text else ""
        if norm_profile or norm_rules:
            persona_hash = hash_utf8(_canonical_json([norm_persona, norm_profile, norm_rules]))
        else:
            persona_hash = hash_utf8(norm_persona)
        norm_worldview = normalize_prefix_text(worldview_text) if worldview_text else ""
        worldview_hash = hash_utf8(norm_worldview) if norm_worldview else ""
        return cls(
            role_id=role_id,
            binding_rev=binding_rev,
            persona_hash=persona_hash,
            worldview_hash=worldview_hash,
        )

    def with_updates(
        self,
        *,
        role_id: str | None = None,
        binding_rev: int | None = None,
        persona_hash: str | None = None,
        worldview_hash: str | None = None,
    ) -> RolePrefixIdentity:
        """Return a derived identity with selected fields updated."""
        return RolePrefixIdentity(
            role_id=self.role_id if role_id is None else role_id,
            binding_rev=self.binding_rev if binding_rev is None else binding_rev,
            persona_hash=self.persona_hash if persona_hash is None else persona_hash,
            worldview_hash=self.worldview_hash if worldview_hash is None else worldview_hash,
        )


@dataclass(frozen=True, slots=True)
class ZoneABlock:
    """One immutable static paragraph block inside Zone A."""

    kind: str
    content: str
    title: str = ""
    key: str = ""
    sha256: str = ""

    def __post_init__(self) -> None:
        raw_kind = self.kind.value if isinstance(self.kind, ZoneABlockKind) else self.kind
        kind = _validate_opaque(raw_kind, field="kind")
        object.__setattr__(self, "kind", kind)
        content = normalize_prefix_text(self.content)
        object.__setattr__(self, "content", content)
        if type(self.title) is not str:
            raise ValueError("title must be a str")
        title = self.title.strip()
        object.__setattr__(self, "title", title)
        if type(self.key) is not str:
            raise ValueError("key must be a str")
        key = self.key.strip() or (f"{kind}:{title}" if title else kind)
        object.__setattr__(self, "key", key)
        computed_sha = hash_utf8(self.render())
        if self.sha256:
            if self.sha256 != computed_sha:
                raise ValueError("ZoneABlock sha256 does not match rendered block content")
        else:
            object.__setattr__(self, "sha256", computed_sha)

    def render(self) -> str:
        """Render the block deterministically without duplicating existing headers."""
        if not self.content:
            return ""
        if self.title:
            header = f"【{self.title}】"
            if self.content.startswith(header):
                return self.content
            return f"{header}\n{self.content}"
        return self.content


@dataclass(frozen=True, slots=True)
class ZoneADiff:
    """Block-level diff between two Zone A bundles for prefix-jump monitoring."""

    identity_changed: bool
    changed_identity_fields: tuple[str, ...]
    sha256_changed: bool
    added_blocks: tuple[str, ...]
    removed_blocks: tuple[str, ...]
    modified_blocks: tuple[str, ...]

    @property
    def unexpected_drift(self) -> bool:
        """True when rendered bytes drifted despite an identical RolePrefixIdentity."""
        return (not self.identity_changed) and self.sha256_changed


@dataclass(frozen=True, slots=True)
class ZoneAPrefixBundle:
    """Immutable byte-stable Zone A bundle shared across all channels of a role."""

    identity: RolePrefixIdentity
    blocks: tuple[ZoneABlock, ...]
    rendered_system_text: str
    sha256: str
    block_hashes: Mapping[str, str]
    volatile_findings: tuple[VolatileTokenFinding, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.identity, RolePrefixIdentity):
            raise TypeError("identity must be a RolePrefixIdentity")
        blocks = tuple(self.blocks)
        if any(not isinstance(block, ZoneABlock) for block in blocks):
            raise TypeError("blocks must contain only ZoneABlock instances")
        object.__setattr__(self, "blocks", blocks)
        if type(self.rendered_system_text) is not str:
            raise TypeError("rendered_system_text must be a str")
        expected_sha = hash_utf8(self.rendered_system_text)
        if self.sha256 != expected_sha:
            raise ValueError("ZoneAPrefixBundle sha256 does not match rendered_system_text")
        if not isinstance(self.block_hashes, Mapping):
            raise TypeError("block_hashes must be a Mapping")
        object.__setattr__(self, "block_hashes", MappingProxyType(dict(self.block_hashes)))
        findings = tuple(self.volatile_findings)
        if any(not isinstance(item, VolatileTokenFinding) for item in findings):
            raise TypeError("volatile_findings must contain only VolatileTokenFinding instances")
        object.__setattr__(self, "volatile_findings", findings)

    @property
    def byte_length(self) -> int:
        return len(self.rendered_system_text.encode("utf-8"))

    @property
    def char_length(self) -> int:
        return len(self.rendered_system_text)

    @property
    def is_clean(self) -> bool:
        return not self.volatile_findings

    def diff(self, other: ZoneAPrefixBundle) -> ZoneADiff:
        """Compute a block-level diff from ``self`` to ``other``."""
        return diff_zone_a_bundles(self, other)


def diff_zone_a_bundles(previous: ZoneAPrefixBundle, current: ZoneAPrefixBundle) -> ZoneADiff:
    """Compare two :class:`ZoneAPrefixBundle` instances at identity and block granularity."""
    changed_fields = tuple(
        field_name
        for field_name in ("role_id", "binding_rev", "persona_hash", "worldview_hash")
        if getattr(previous.identity, field_name) != getattr(current.identity, field_name)
    )
    prev_keys = set(previous.block_hashes)
    curr_keys = set(current.block_hashes)
    added = tuple(sorted(curr_keys - prev_keys))
    removed = tuple(sorted(prev_keys - curr_keys))
    modified = tuple(
        sorted(
            key
            for key in (prev_keys & curr_keys)
            if previous.block_hashes[key] != current.block_hashes[key]
        )
    )
    return ZoneADiff(
        identity_changed=bool(changed_fields),
        changed_identity_fields=changed_fields,
        sha256_changed=previous.sha256 != current.sha256,
        added_blocks=added,
        removed_blocks=removed,
        modified_blocks=modified,
    )


@dataclass(frozen=True, slots=True)
class ZoneBDynamicTail:
    """Volatile channel-specific tail appended strictly to the user message."""

    channel: PrefixChannel
    rendered_user_tail: str
    section_names: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(self, "channel", coerce_channel(self.channel))
        if type(self.rendered_user_tail) is not str:
            raise TypeError("rendered_user_tail must be a str")
        object.__setattr__(self, "section_names", tuple(str(name) for name in self.section_names))

    @property
    def is_empty(self) -> bool:
        return not self.rendered_user_tail.strip()

    @property
    def sha256(self) -> str:
        return hash_utf8(self.rendered_user_tail)

    def attach_to_user_message(self, user_text: str = "") -> str:
        """Append this Zone B tail to a user prompt without touching Zone A."""
        base = normalize_prefix_text(user_text) if user_text else ""
        tail = self.rendered_user_tail.strip()
        if base and tail:
            return f"{base}\n\n{tail}"
        return base or tail


@dataclass(frozen=True, slots=True)
class DualZonePrompt:
    """Type-level physical isolation pairing immutable Zone A with dynamic Zone B."""

    zone_a: ZoneAPrefixBundle
    zone_b: ZoneBDynamicTail

    def __post_init__(self) -> None:
        if not isinstance(self.zone_a, ZoneAPrefixBundle):
            raise TypeError("zone_a must be a ZoneAPrefixBundle")
        if not isinstance(self.zone_b, ZoneBDynamicTail):
            raise TypeError("zone_b must be a ZoneBDynamicTail")

    @property
    def identity(self) -> RolePrefixIdentity:
        return self.zone_a.identity

    @property
    def channel(self) -> PrefixChannel:
        return self.zone_b.channel

    @property
    def system_prompt(self) -> str:
        return self.zone_a.rendered_system_text

    @property
    def system_sha256(self) -> str:
        return self.zone_a.sha256

    @property
    def user_tail(self) -> str:
        return self.zone_b.rendered_user_tail

    def to_messages(self, user_input: str = "") -> tuple[dict[str, str], ...]:
        """Emit standard ``(system, user)`` messages with strict Zone A/B separation."""
        messages: list[dict[str, str]] = [
            {"role": "system", "content": self.zone_a.rendered_system_text},
        ]
        user_content = self.zone_b.attach_to_user_message(user_input)
        if user_content:
            messages.append({"role": "user", "content": user_content})
        return tuple(messages)


@dataclass(frozen=True, slots=True)
class ZoneASource:
    """Reusable static Zone A source specification for one role version."""

    identity: RolePrefixIdentity
    persona: str = ""
    role_profile: Any = ""
    worldview: Any = ""
    stable_rules: Any = ""
    pinned_blocks: Sequence[Any] = ()
    extra_blocks: Sequence[Any] = ()


@dataclass(frozen=True, slots=True)
class PrefixCacheStats:
    """In-memory LRU telemetry snapshot (zero SQLite/file I/O)."""

    hits: int
    misses: int
    evictions: int
    size: int
    max_entries: int

    @property
    def hit_rate(self) -> float:
        total = self.hits + self.misses
        return (self.hits / total) if total else 0.0


def _coerce_zone_a_block(
    item: Any,
    *,
    default_kind: str,
    strip_metadata: bool,
    extra_strip_keys: frozenset[str],
    preserve_keys: frozenset[str],
) -> ZoneABlock | None:
    if item is None:
        return None
    if isinstance(item, ZoneABlock):
        sanitized = sanitize_zone_a_payload(
            item.content,
            strip_metadata=strip_metadata,
            extra_strip_keys=extra_strip_keys,
            preserve_keys=preserve_keys,
        )
        if not sanitized:
            return None
        return ZoneABlock(kind=item.kind, content=sanitized, title=item.title, key=item.key)

    # Support duck-typed ContextContribution-like objects without importing them.
    if hasattr(item, "payload") and hasattr(item, "purpose") and not isinstance(item, Mapping):
        sanitized = sanitize_zone_a_payload(
            item,
            strip_metadata=strip_metadata,
            extra_strip_keys=extra_strip_keys,
            preserve_keys=preserve_keys,
        )
        if not sanitized:
            return None
        purpose = str(getattr(item, "purpose") or "").strip()
        return ZoneABlock(
            kind=default_kind,
            content=sanitized,
            title=purpose,
            key=f"{default_kind}:{purpose}" if purpose else default_kind,
        )

    if isinstance(item, Mapping) and "content" in item and set(item).issubset({"kind", "title", "content", "key"}):
        raw_kind = str(item.get("kind") or default_kind).strip() or default_kind
        title = str(item.get("title") or "").strip()
        key = str(item.get("key") or "").strip()
        sanitized = sanitize_zone_a_payload(
            item["content"],
            strip_metadata=strip_metadata,
            extra_strip_keys=extra_strip_keys,
            preserve_keys=preserve_keys,
        )
        if not sanitized:
            return None
        return ZoneABlock(kind=raw_kind, content=sanitized, title=title, key=key)

    sanitized = sanitize_zone_a_payload(
        item,
        strip_metadata=strip_metadata,
        extra_strip_keys=extra_strip_keys,
        preserve_keys=preserve_keys,
    )
    if not sanitized:
        return None
    return ZoneABlock(
        kind=default_kind,
        content=sanitized,
        title=_DEFAULT_BLOCK_TITLES.get(default_kind, ""),
    )


def _canonical_block_sort_key(block: ZoneABlock) -> tuple[int, str, str, str, str]:
    rank = _CANONICAL_KIND_RANK.get(block.kind, 100)
    return (rank, block.kind, block.key, block.title, block.sha256)


def _finalize_unique_block_keys(blocks: Sequence[ZoneABlock]) -> tuple[ZoneABlock, ...]:
    """Assign deterministic, collision-free keys to sorted Zone A blocks."""
    counts_by_kind: dict[str, int] = {}
    for block in blocks:
        counts_by_kind[block.kind] = counts_by_kind.get(block.kind, 0) + 1

    used_keys: set[str] = set()
    finalized: list[ZoneABlock] = []
    for block in blocks:
        if counts_by_kind[block.kind] == 1 and block.kind in _CANONICAL_KIND_RANK:
            candidate = block.kind
        else:
            candidate = block.key or (f"{block.kind}:{block.title}" if block.title else block.kind)
        if candidate in used_keys:
            suffix = 2
            while f"{candidate}#{suffix}" in used_keys:
                suffix += 1
            candidate = f"{candidate}#{suffix}"
        used_keys.add(candidate)
        if candidate == block.key:
            finalized.append(block)
        else:
            finalized.append(
                ZoneABlock(kind=block.kind, content=block.content, title=block.title, key=candidate)
            )
    return tuple(finalized)


def build_zone_a_bundle(
    identity: RolePrefixIdentity,
    *,
    persona: str = "",
    role_profile: Any = "",
    worldview: Any = "",
    stable_rules: Any = "",
    pinned_blocks: Sequence[Any] = (),
    extra_blocks: Sequence[Any] = (),
    strip_metadata: bool = True,
    extra_strip_keys: frozenset[str] = frozenset(),
    preserve_keys: frozenset[str] = frozenset(),
    volatile_policy: VolatilePolicy | str = VolatilePolicy.WARN,
    log: logging.Logger | None = None,
) -> ZoneAPrefixBundle:
    """Purely assemble a byte-stable :class:`ZoneAPrefixBundle` (zero shared state/IO).

    Steps:
    1. Sanitize each static block and strip accidental volatile timestamp
       metadata fields (when ``strip_metadata=True``).
    2. Sort all non-empty blocks canonically:
       ``persona -> role_profile -> worldview -> stable_rules -> pinned_context -> custom``.
    3. Render and hash deterministically.
    4. Run :func:`detect_volatile_tokens` according to ``volatile_policy``
       (``strict`` raises :class:`VolatilePrefixError`; ``warn`` logs a
       structured warning and attaches findings; ``ignore`` skips scanning).
    """
    if not isinstance(identity, RolePrefixIdentity):
        raise TypeError("identity must be a RolePrefixIdentity")
    policy = coerce_volatile_policy(volatile_policy)

    raw_blocks: list[ZoneABlock] = []
    named_slots = (
        (ZoneABlockKind.PERSONA.value, persona),
        (ZoneABlockKind.ROLE_PROFILE.value, role_profile),
        (ZoneABlockKind.WORLDVIEW.value, worldview),
        (ZoneABlockKind.STABLE_RULES.value, stable_rules),
    )
    for kind, value in named_slots:
        if not value:
            continue
        block = _coerce_zone_a_block(
            value,
            default_kind=kind,
            strip_metadata=strip_metadata,
            extra_strip_keys=extra_strip_keys,
            preserve_keys=preserve_keys,
        )
        if block is not None:
            raw_blocks.append(block)

    for seq, default_kind in (
        (pinned_blocks, ZoneABlockKind.PINNED_CONTEXT.value),
        (extra_blocks, "custom_static"),
    ):
        for item in seq:
            block = _coerce_zone_a_block(
                item,
                default_kind=default_kind,
                strip_metadata=strip_metadata,
                extra_strip_keys=extra_strip_keys,
                preserve_keys=preserve_keys,
            )
            if block is not None:
                raw_blocks.append(block)

    ordered = _finalize_unique_block_keys(sorted(raw_blocks, key=_canonical_block_sort_key))
    rendered = "\n\n".join(block.render() for block in ordered if block.render())
    sha = hash_utf8(rendered)
    block_hashes = MappingProxyType({block.key: block.sha256 for block in ordered})

    findings: tuple[VolatileTokenFinding, ...] = ()
    if policy is not VolatilePolicy.IGNORE and rendered:
        findings = detect_volatile_tokens(rendered)
        if findings:
            if policy is VolatilePolicy.STRICT:
                raise VolatilePrefixError(findings, identity=identity)
            active_logger = log or logger
            codes = ",".join(sorted({item.code for item in findings}))
            active_logger.warning(
                "[RoleSystemPrefix] Zone A volatile token warning role_id=%s binding_rev=%d count=%d codes=%s",
                identity.role_id,
                identity.binding_rev,
                len(findings),
                codes,
            )

    return ZoneAPrefixBundle(
        identity=identity,
        blocks=ordered,
        rendered_system_text=rendered,
        sha256=sha,
        block_hashes=block_hashes,
        volatile_findings=findings,
    )


def _format_dynamic_value(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, str):
        return normalize_prefix_text(value)
    if isinstance(value, Mapping):
        return _canonical_json(value) if value else ""
    if isinstance(value, Sequence):
        if not value:
            return ""
        if all(isinstance(item, str) for item in value):
            parts = [normalize_prefix_text(item) for item in value]
            return "\n".join(part for part in parts if part)
        return _canonical_json(list(value))
    return normalize_prefix_text(str(value))


def build_zone_b_tail(
    channel: PrefixChannel | str,
    *,
    current_time: Any = None,
    dynamic_fragments: Any = None,
    json_protocol: str = "",
    inner_monologue: str = "",
    extra_sections: Mapping[str, Any] | Sequence[tuple[str, Any]] | None = None,
    include_channel_header: bool = True,
) -> ZoneBDynamicTail:
    """Build a channel-scoped :class:`ZoneBDynamicTail` for the user message tail."""
    ch = coerce_channel(channel)
    rendered_parts: list[str] = []
    section_names: list[str] = []

    def _add(name: str, header: str, raw_val: Any) -> None:
        text = _format_dynamic_value(raw_val)
        if not text:
            return
        section_names.append(name)
        rendered_parts.append(f"【{header}】\n{text}")

    _add("current_time", "实时时间", current_time)
    _add("dynamic_fragments", "动态上下文碎片", dynamic_fragments)
    if extra_sections is not None:
        items = extra_sections.items() if isinstance(extra_sections, Mapping) else extra_sections
        for label, payload in items:
            clean_label = str(label).strip()
            if not clean_label:
                continue
            _add(clean_label, clean_label, payload)
    _add("inner_monologue", "内心独白", inner_monologue)
    _add("json_protocol", "本轮通道输出协议", json_protocol)

    if not rendered_parts:
        return ZoneBDynamicTail(channel=ch, rendered_user_tail="", section_names=())

    body = "\n\n".join(rendered_parts)
    if include_channel_header:
        ch_label = _CHANNEL_LABELS[ch]
        body = f"[channel:{ch.value} | {ch_label}]\n{body}"
    return ZoneBDynamicTail(
        channel=ch,
        rendered_user_tail=body,
        section_names=tuple(section_names),
    )


def build_foreground_chat_tail(
    *,
    current_time: Any = None,
    dynamic_fragments: Any = None,
    turn_notes: Any = None,
    inner_monologue: str = "",
    response_protocol: str = "",
) -> ZoneBDynamicTail:
    """Zone B tail adapter for foreground interactive chat turns."""
    extra = (("本轮回合备注", turn_notes),) if turn_notes else None
    return build_zone_b_tail(
        PrefixChannel.FOREGROUND_CHAT,
        current_time=current_time,
        dynamic_fragments=dynamic_fragments,
        json_protocol=response_protocol,
        inner_monologue=inner_monologue,
        extra_sections=extra,
    )


def build_proactive_tail(
    *,
    current_time: Any = None,
    stage: str = "compose",
    contact_intent: Any = None,
    dynamic_fragments: Any = None,
    json_protocol: str | None = None,
    inner_monologue: str = "",
) -> ZoneBDynamicTail:
    """Zone B tail adapter for proactive contact (compose/plan/write/judge)."""
    extra: list[tuple[str, Any]] = []
    clean_stage = str(stage or "compose").strip()
    if clean_stage:
        extra.append(("主动阶段", clean_stage))
    if contact_intent:
        extra.append(("联系由头", contact_intent))
    protocol = (
        _DEFAULT_CHANNEL_JSON_PROTOCOLS[PrefixChannel.PROACTIVE]
        if json_protocol is None
        else json_protocol
    )
    return build_zone_b_tail(
        PrefixChannel.PROACTIVE,
        current_time=current_time,
        dynamic_fragments=dynamic_fragments,
        json_protocol=protocol,
        inner_monologue=inner_monologue,
        extra_sections=tuple(extra) or None,
    )


def build_state_maintenance_tail(
    *,
    current_time: Any = None,
    previous_simulation: Any = None,
    dynamic_fragments: Any = None,
    json_protocol: str | None = None,
    inner_monologue: str = "",
) -> ZoneBDynamicTail:
    """Zone B tail adapter for background role-state maintenance."""
    extra = (("上一轮状态快照", previous_simulation),) if previous_simulation else None
    protocol = (
        _DEFAULT_CHANNEL_JSON_PROTOCOLS[PrefixChannel.STATE_MAINTENANCE]
        if json_protocol is None
        else json_protocol
    )
    return build_zone_b_tail(
        PrefixChannel.STATE_MAINTENANCE,
        current_time=current_time,
        dynamic_fragments=dynamic_fragments,
        json_protocol=protocol,
        inner_monologue=inner_monologue,
        extra_sections=extra,
    )


def build_agenda_tail(
    *,
    current_time: Any = None,
    schedule_window: Any = None,
    dynamic_fragments: Any = None,
    json_protocol: str | None = None,
    inner_monologue: str = "",
) -> ZoneBDynamicTail:
    """Zone B tail adapter for role schedule / agenda planning."""
    extra = (("当前日程窗口", schedule_window),) if schedule_window else None
    protocol = (
        _DEFAULT_CHANNEL_JSON_PROTOCOLS[PrefixChannel.AGENDA]
        if json_protocol is None
        else json_protocol
    )
    return build_zone_b_tail(
        PrefixChannel.AGENDA,
        current_time=current_time,
        dynamic_fragments=dynamic_fragments,
        json_protocol=protocol,
        inner_monologue=inner_monologue,
        extra_sections=extra,
    )


def build_diary_tail(
    *,
    current_time: Any = None,
    target_date: str | date | None = None,
    writing_materials: Any = None,
    recent_entries: Any = None,
    json_protocol: str | None = None,
    inner_monologue: str = "",
) -> ZoneBDynamicTail:
    """Zone B tail adapter for private role diary writing."""
    extra: list[tuple[str, Any]] = []
    if target_date is not None:
        extra.append(("目标日期", target_date))
    if recent_entries:
        extra.append(("近期日记参考", recent_entries))
    protocol = (
        _DEFAULT_CHANNEL_JSON_PROTOCOLS[PrefixChannel.JOURNAL_DIARY]
        if json_protocol is None
        else json_protocol
    )
    return build_zone_b_tail(
        PrefixChannel.JOURNAL_DIARY,
        current_time=current_time,
        dynamic_fragments=writing_materials,
        json_protocol=protocol,
        inner_monologue=inner_monologue,
        extra_sections=tuple(extra) or None,
    )


def build_dream_tail(
    *,
    current_time: Any = None,
    target_date: str | date | None = None,
    dream_materials: Any = None,
    afterglow_hint: str = "",
    json_protocol: str | None = None,
    inner_monologue: str = "",
) -> ZoneBDynamicTail:
    """Zone B tail adapter for role dream journaling."""
    extra: list[tuple[str, Any]] = []
    if target_date is not None:
        extra.append(("目标日期", target_date))
    if afterglow_hint:
        extra.append(("醒后余韵倾向", afterglow_hint))
    protocol = (
        _DEFAULT_CHANNEL_JSON_PROTOCOLS[PrefixChannel.JOURNAL_DREAM]
        if json_protocol is None
        else json_protocol
    )
    return build_zone_b_tail(
        PrefixChannel.JOURNAL_DREAM,
        current_time=current_time,
        dynamic_fragments=dream_materials,
        json_protocol=protocol,
        inner_monologue=inner_monologue,
        extra_sections=tuple(extra) or None,
    )


class RoleSystemPrefixBuilder:
    """Thread-safe bounded-LRU Zone A builder and six-channel dual-zone composer.

    Guarantees:
    - O(1) in-memory LRU lookup and eviction keyed strictly by
      :class:`RolePrefixIdentity` (zero SQLite or filesystem I/O).
    - Byte-identical Zone A output across all six channels for the same
      :class:`RolePrefixIdentity`.
    - Automatic version rotation with zero cross-role bleed whenever
      ``role_id``, ``binding_rev``, ``persona_hash``, or ``worldview_hash``
      changes.
    - Pure assembly and static volatile-token scanning occur outside the cache
      lock so concurrent threads never serialize on text processing.
    """

    def __init__(
        self,
        *,
        max_entries: int = DEFAULT_CACHE_MAX_ENTRIES,
        volatile_policy: VolatilePolicy | str = VolatilePolicy.WARN,
        strip_metadata: bool = True,
        log: logging.Logger | None = None,
    ) -> None:
        if type(max_entries) is not int or max_entries < 1:
            raise ValueError("max_entries must be a positive int")
        self._max_entries = max_entries
        self._volatile_policy = coerce_volatile_policy(volatile_policy)
        self._strip_metadata = bool(strip_metadata)
        self._log = log or logger
        self._lock = threading.Lock()
        self._cache: OrderedDict[RolePrefixIdentity, ZoneAPrefixBundle] = OrderedDict()
        self._hits = 0
        self._misses = 0
        self._evictions = 0

    @property
    def max_entries(self) -> int:
        return self._max_entries

    @property
    def volatile_policy(self) -> VolatilePolicy:
        return self._volatile_policy

    def get_cached(self, identity: RolePrefixIdentity) -> ZoneAPrefixBundle | None:
        """O(1) thread-safe cache lookup without triggering a build."""
        if not isinstance(identity, RolePrefixIdentity):
            raise TypeError("identity must be a RolePrefixIdentity")
        with self._lock:
            bundle = self._cache.get(identity)
            if bundle is not None:
                self._cache.move_to_end(identity)
            return bundle

    def cache_stats(self) -> PrefixCacheStats:
        """Return an atomic snapshot of cache hit/miss/eviction metrics."""
        with self._lock:
            return PrefixCacheStats(
                hits=self._hits,
                misses=self._misses,
                evictions=self._evictions,
                size=len(self._cache),
                max_entries=self._max_entries,
            )

    def invalidate(
        self,
        role_id: str | None = None,
        *,
        identity: RolePrefixIdentity | None = None,
    ) -> int:
        """Evict one identity, all entries for a role_id, or the entire cache."""
        with self._lock:
            if identity is not None:
                return 1 if self._cache.pop(identity, None) is not None else 0
            if role_id is None:
                removed = len(self._cache)
                self._cache.clear()
                return removed
            targets = [key for key in self._cache if key.role_id == role_id]
            for key in targets:
                self._cache.pop(key, None)
            return len(targets)

    def clear(self) -> int:
        """Clear all cached Zone A bundles and return the evicted entry count."""
        return self.invalidate(role_id=None)

    def _effective_policy(
        self,
        *,
        strict: bool | None,
        volatile_policy: VolatilePolicy | str | None,
    ) -> VolatilePolicy:
        if strict is not None and volatile_policy is not None:
            raise ValueError("pass either strict or volatile_policy, not both")
        if strict is True:
            return VolatilePolicy.STRICT
        if strict is False:
            return VolatilePolicy.WARN
        if volatile_policy is not None:
            return coerce_volatile_policy(volatile_policy)
        return self._volatile_policy

    def build_zone_a(
        self,
        identity: RolePrefixIdentity,
        *,
        persona: str = "",
        role_profile: Any = "",
        worldview: Any = "",
        stable_rules: Any = "",
        pinned_blocks: Sequence[Any] = (),
        extra_blocks: Sequence[Any] = (),
        strip_metadata: bool | None = None,
        extra_strip_keys: frozenset[str] = frozenset(),
        preserve_keys: frozenset[str] = frozenset(),
        strict: bool | None = None,
        volatile_policy: VolatilePolicy | str | None = None,
    ) -> ZoneAPrefixBundle:
        """Return the cached or freshly built :class:`ZoneAPrefixBundle` for ``identity``."""
        if not isinstance(identity, RolePrefixIdentity):
            raise TypeError("identity must be a RolePrefixIdentity")
        policy = self._effective_policy(strict=strict, volatile_policy=volatile_policy)

        with self._lock:
            cached = self._cache.get(identity)
            if cached is not None:
                self._cache.move_to_end(identity)
                self._hits += 1
                if policy is VolatilePolicy.STRICT and cached.volatile_findings:
                    raise VolatilePrefixError(cached.volatile_findings, identity=identity)
                return cached

        # Pure build outside lock to avoid blocking concurrent threads on other roles.
        effective_strip = self._strip_metadata if strip_metadata is None else bool(strip_metadata)
        built = build_zone_a_bundle(
            identity,
            persona=persona,
            role_profile=role_profile,
            worldview=worldview,
            stable_rules=stable_rules,
            pinned_blocks=pinned_blocks,
            extra_blocks=extra_blocks,
            strip_metadata=effective_strip,
            extra_strip_keys=extra_strip_keys,
            preserve_keys=preserve_keys,
            volatile_policy=policy,
            log=self._log,
        )

        with self._lock:
            existing = self._cache.get(identity)
            if existing is not None:
                self._cache.move_to_end(identity)
                self._hits += 1
                if policy is VolatilePolicy.STRICT and existing.volatile_findings:
                    raise VolatilePrefixError(existing.volatile_findings, identity=identity)
                return existing
            self._misses += 1
            while len(self._cache) >= self._max_entries:
                self._cache.popitem(last=False)
                self._evictions += 1
            self._cache[identity] = built
            return built

    def build_zone_a_from_source(
        self,
        source: ZoneASource,
        *,
        strict: bool | None = None,
        volatile_policy: VolatilePolicy | str | None = None,
        strip_metadata: bool | None = None,
    ) -> ZoneAPrefixBundle:
        """Build or reuse Zone A from a :class:`ZoneASource` descriptor."""
        if not isinstance(source, ZoneASource):
            raise TypeError("source must be a ZoneASource")
        return self.build_zone_a(
            source.identity,
            persona=source.persona,
            role_profile=source.role_profile,
            worldview=source.worldview,
            stable_rules=source.stable_rules,
            pinned_blocks=source.pinned_blocks,
            extra_blocks=source.extra_blocks,
            strict=strict,
            volatile_policy=volatile_policy,
            strip_metadata=strip_metadata,
        )

    def _resolve_zone_a(
        self,
        target: ZoneAPrefixBundle | ZoneASource | RolePrefixIdentity,
        *,
        persona: str = "",
        role_profile: Any = "",
        worldview: Any = "",
        stable_rules: Any = "",
        pinned_blocks: Sequence[Any] = (),
        extra_blocks: Sequence[Any] = (),
        strict: bool | None = None,
        volatile_policy: VolatilePolicy | str | None = None,
        strip_metadata: bool | None = None,
    ) -> ZoneAPrefixBundle:
        if isinstance(target, ZoneAPrefixBundle):
            policy = self._effective_policy(strict=strict, volatile_policy=volatile_policy)
            if policy is VolatilePolicy.STRICT and target.volatile_findings:
                raise VolatilePrefixError(target.volatile_findings, identity=target.identity)
            return target
        if isinstance(target, ZoneASource):
            return self.build_zone_a_from_source(
                target,
                strict=strict,
                volatile_policy=volatile_policy,
                strip_metadata=strip_metadata,
            )
        if isinstance(target, RolePrefixIdentity):
            return self.build_zone_a(
                target,
                persona=persona,
                role_profile=role_profile,
                worldview=worldview,
                stable_rules=stable_rules,
                pinned_blocks=pinned_blocks,
                extra_blocks=extra_blocks,
                strict=strict,
                volatile_policy=volatile_policy,
                strip_metadata=strip_metadata,
            )
        raise TypeError(
            "target must be ZoneAPrefixBundle, ZoneASource, or RolePrefixIdentity, "
            f"got {type(target).__name__}"
        )

    def compose(
        self,
        channel: PrefixChannel | str,
        target: ZoneAPrefixBundle | ZoneASource | RolePrefixIdentity,
        *,
        current_time: Any = None,
        dynamic_fragments: Any = None,
        json_protocol: str = "",
        inner_monologue: str = "",
        extra_sections: Mapping[str, Any] | Sequence[tuple[str, Any]] | None = None,
        persona: str = "",
        role_profile: Any = "",
        worldview: Any = "",
        stable_rules: Any = "",
        pinned_blocks: Sequence[Any] = (),
        extra_blocks: Sequence[Any] = (),
        strict: bool | None = None,
        volatile_policy: VolatilePolicy | str | None = None,
        strip_metadata: bool | None = None,
    ) -> DualZonePrompt:
        """Pair a shared cached Zone A bundle with a channel-specific Zone B tail."""
        zone_a = self._resolve_zone_a(
            target,
            persona=persona,
            role_profile=role_profile,
            worldview=worldview,
            stable_rules=stable_rules,
            pinned_blocks=pinned_blocks,
            extra_blocks=extra_blocks,
            strict=strict,
            volatile_policy=volatile_policy,
            strip_metadata=strip_metadata,
        )
        zone_b = build_zone_b_tail(
            channel,
            current_time=current_time,
            dynamic_fragments=dynamic_fragments,
            json_protocol=json_protocol,
            inner_monologue=inner_monologue,
            extra_sections=extra_sections,
        )
        return DualZonePrompt(zone_a=zone_a, zone_b=zone_b)

    # ------------------------------------------------------------------
    # Six lightweight channel adapters (never pollute shared Zone A)
    # ------------------------------------------------------------------

    def adapt_foreground_chat(
        self,
        target: ZoneAPrefixBundle | ZoneASource | RolePrefixIdentity,
        *,
        current_time: Any = None,
        dynamic_fragments: Any = None,
        turn_notes: Any = None,
        inner_monologue: str = "",
        response_protocol: str = "",
        strict: bool | None = None,
        **zone_a_kwargs: Any,
    ) -> DualZonePrompt:
        zone_a = self._resolve_zone_a(target, strict=strict, **zone_a_kwargs)
        zone_b = build_foreground_chat_tail(
            current_time=current_time,
            dynamic_fragments=dynamic_fragments,
            turn_notes=turn_notes,
            inner_monologue=inner_monologue,
            response_protocol=response_protocol,
        )
        return DualZonePrompt(zone_a=zone_a, zone_b=zone_b)

    def adapt_proactive(
        self,
        target: ZoneAPrefixBundle | ZoneASource | RolePrefixIdentity,
        *,
        current_time: Any = None,
        stage: str = "compose",
        contact_intent: Any = None,
        dynamic_fragments: Any = None,
        json_protocol: str | None = None,
        inner_monologue: str = "",
        strict: bool | None = None,
        **zone_a_kwargs: Any,
    ) -> DualZonePrompt:
        zone_a = self._resolve_zone_a(target, strict=strict, **zone_a_kwargs)
        zone_b = build_proactive_tail(
            current_time=current_time,
            stage=stage,
            contact_intent=contact_intent,
            dynamic_fragments=dynamic_fragments,
            json_protocol=json_protocol,
            inner_monologue=inner_monologue,
        )
        return DualZonePrompt(zone_a=zone_a, zone_b=zone_b)

    def adapt_state_maintenance(
        self,
        target: ZoneAPrefixBundle | ZoneASource | RolePrefixIdentity,
        *,
        current_time: Any = None,
        previous_simulation: Any = None,
        dynamic_fragments: Any = None,
        json_protocol: str | None = None,
        inner_monologue: str = "",
        strict: bool | None = None,
        **zone_a_kwargs: Any,
    ) -> DualZonePrompt:
        zone_a = self._resolve_zone_a(target, strict=strict, **zone_a_kwargs)
        zone_b = build_state_maintenance_tail(
            current_time=current_time,
            previous_simulation=previous_simulation,
            dynamic_fragments=dynamic_fragments,
            json_protocol=json_protocol,
            inner_monologue=inner_monologue,
        )
        return DualZonePrompt(zone_a=zone_a, zone_b=zone_b)

    def adapt_agenda(
        self,
        target: ZoneAPrefixBundle | ZoneASource | RolePrefixIdentity,
        *,
        current_time: Any = None,
        schedule_window: Any = None,
        dynamic_fragments: Any = None,
        json_protocol: str | None = None,
        inner_monologue: str = "",
        strict: bool | None = None,
        **zone_a_kwargs: Any,
    ) -> DualZonePrompt:
        zone_a = self._resolve_zone_a(target, strict=strict, **zone_a_kwargs)
        zone_b = build_agenda_tail(
            current_time=current_time,
            schedule_window=schedule_window,
            dynamic_fragments=dynamic_fragments,
            json_protocol=json_protocol,
            inner_monologue=inner_monologue,
        )
        return DualZonePrompt(zone_a=zone_a, zone_b=zone_b)

    def adapt_diary(
        self,
        target: ZoneAPrefixBundle | ZoneASource | RolePrefixIdentity,
        *,
        current_time: Any = None,
        target_date: str | date | None = None,
        writing_materials: Any = None,
        recent_entries: Any = None,
        json_protocol: str | None = None,
        inner_monologue: str = "",
        strict: bool | None = None,
        **zone_a_kwargs: Any,
    ) -> DualZonePrompt:
        zone_a = self._resolve_zone_a(target, strict=strict, **zone_a_kwargs)
        zone_b = build_diary_tail(
            current_time=current_time,
            target_date=target_date,
            writing_materials=writing_materials,
            recent_entries=recent_entries,
            json_protocol=json_protocol,
            inner_monologue=inner_monologue,
        )
        return DualZonePrompt(zone_a=zone_a, zone_b=zone_b)

    def adapt_dream(
        self,
        target: ZoneAPrefixBundle | ZoneASource | RolePrefixIdentity,
        *,
        current_time: Any = None,
        target_date: str | date | None = None,
        dream_materials: Any = None,
        afterglow_hint: str = "",
        json_protocol: str | None = None,
        inner_monologue: str = "",
        strict: bool | None = None,
        **zone_a_kwargs: Any,
    ) -> DualZonePrompt:
        zone_a = self._resolve_zone_a(target, strict=strict, **zone_a_kwargs)
        zone_b = build_dream_tail(
            current_time=current_time,
            target_date=target_date,
            dream_materials=dream_materials,
            afterglow_hint=afterglow_hint,
            json_protocol=json_protocol,
            inner_monologue=inner_monologue,
        )
        return DualZonePrompt(zone_a=zone_a, zone_b=zone_b)


__all__ = [
    "ALL_PREFIX_CHANNELS",
    "DEFAULT_CACHE_MAX_ENTRIES",
    "DualZonePrompt",
    "EMPTY_TEXT_SHA256",
    "PrefixCacheStats",
    "PrefixChannel",
    "RolePrefixIdentity",
    "VOLATILE_METADATA_KEYS",
    "VolatilePolicy",
    "VolatilePrefixError",
    "VolatileTokenFinding",
    "ZoneABlock",
    "ZoneABlockKind",
    "ZoneADiff",
    "ZoneAPrefixBundle",
    "ZoneASource",
    "ZoneBDynamicTail",
    "RoleSystemPrefixBuilder",
    "build_agenda_tail",
    "build_diary_tail",
    "build_dream_tail",
    "build_foreground_chat_tail",
    "build_proactive_tail",
    "build_state_maintenance_tail",
    "build_zone_a_bundle",
    "build_zone_b_tail",
    "coerce_channel",
    "coerce_volatile_policy",
    "detect_volatile_tokens",
    "diff_zone_a_bundles",
    "hash_stable_text",
    "hash_utf8",
    "normalize_prefix_text",
    "sanitize_zone_a_payload",
    "strip_volatile_metadata",
]
