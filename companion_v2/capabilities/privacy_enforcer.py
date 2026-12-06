"""Unified default-deny privacy boundary enforcer for pure domain layers.

This module belongs strictly to ``companion_v2`` and imports zero host or web
framework dependencies. It provides three composable, fail-closed gates:

1. Context gate (``is_private_owner_context``): any ``None``, unknown, group,
   public, or multi-recipient context defaults to non-private (fail-closed).
2. Projection gates (``filter_public_tools``, ``redact_public_state_fields``):
   strip high-sensitivity peripheral tools and private role/contact fields when
   rendering non-private contexts.
3. Outbound public text gate (``public_text_guard`` + ``redact_secrets`` +
   cookie CR/LF sanitizers): unify internal-term leak detection, dynamic
   intimate alias blocking, and comprehensive secret redaction.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from copy import deepcopy
from dataclasses import dataclass
from enum import Enum
import re
from typing import Any

from companion_v2.capabilities.privacy import CORE_GROUP_ACTIONS, PRIVACY_ACTIONS
from companion_v2.foundation.refs import ScopeKind, ScopeRef
from companion_v2.qzone.comments import DEFAULT_LEAK_PATTERNS
from companion_v2.sources.privacy import REDACTED, redact_text


class AudienceChannel(str, Enum):
    """Normalized visibility channel for outbound projections and replies."""

    PRIVATE = "private"
    GROUP = "group"
    PUBLIC_QZONE = "public_qzone"
    UNKNOWN = "unknown"


# High-sensitivity peripheral actions blocked by default outside a verified
# single-owner private conversation.
DEFAULT_PUBLIC_BLOCKED_TOOLS: frozenset[str] = frozenset(
    PRIVACY_ACTIONS
    | CORE_GROUP_ACTIONS
    | {
        "screen.read",
        "screen.observe",
        "camera.capture",
        "camera.observe",
        "location.read",
        "location.snapshot",
        "reality.location.read",
        "device.location.read",
        "device.phone.task",
        "device.phone.control",
        "phone.task",
        "phone.control",
    }
)

DEFAULT_PUBLIC_BLOCKED_TOOL_PREFIXES: tuple[str, ...] = (
    "screen.",
    "camera.",
    "location.",
    "reality.camera.",
    "reality.snapshot.",
    "reality.device.",
    "reality.location.",
    "device.phone.",
    "phone.task",
)

# Role-state and acquaintance fields that must never project into public or
# group contexts. Normalized lowercase for case-insensitive matching.
DEFAULT_PRIVATE_STATE_FIELDS: frozenset[str] = frozenset(
    {
        # Physiological cycle & private health indicators
        "cycle",
        "cycle_timeline",
        "cycle_feeling",
        "cycle_clock",
        "cycle_sources",
        "cycle_shared",
        "cycle_state",
        "cycle_discomfort",
        "menstrual_cycle",
        "period_status",
        # Private acquaintance remarks, intimate aliases & private-chat stats
        "legacy_private_contact",
        "private_note",
        "private_notes",
        "private_remark",
        "private_remarks",
        "private_nickname",
        "intimate_alias",
        "intimate_aliases",
        "private_alias",
        "private_contact",
        "private_profile",
        "private_context",
        "private_stats",
        "private_history",
        "private_messages",
        "private_chat_summary",
        "private_memory",
        "private_memories",
        # High-sensitivity physical/device snapshots
        "gps",
        "exact_location",
        "coordinates",
        "latitude",
        "longitude",
        "home_address",
        "screen_capture",
        "camera_snapshot",
        "device_snapshot",
    }
)

_PRIVATE_CONDITION_KINDS: frozenset[str] = frozenset(
    {"cycle", "private", "health_private", "menstrual"}
)

_MAX_REDACT_DEPTH = 16

# Pre-compiled secret and injection patterns (all idempotent w.r.t. [REDACTED]).
_GOOGLE_API_KEY_RE = re.compile(
    r"(?<![A-Za-z0-9_-])AIza[0-9A-Za-z_-]{20,}(?![A-Za-z0-9_-])"
)
_PREFIX_TOKEN_RE = re.compile(
    r"(?<![A-Za-z0-9_])(?:"
    r"sk-(?:proj-|ant-|live-|test-)?[A-Za-z0-9_-]{8,}"
    r"|(?:pk|rk|ak)[_-][A-Za-z0-9._-]{8,}"
    r"|gh[pousr]_[A-Za-z0-9_]{16,}"
    r"|github_pat_[A-Za-z0-9_]{20,}"
    r"|abk_[A-Za-z0-9_-]{12,}"
    r"|xox[baprs]-[A-Za-z0-9-]{10,}"
    r"|mfa\.[A-Za-z0-9_-]{20,}"
    r"|(?:AKIA|ASIA)[A-Z0-9]{16}"
    r"|[0-9]{6,}:[A-Za-z0-9_-]{25,}"
    r")(?![A-Za-z0-9_-])"
)
_AUTH_HEADER_RE = re.compile(
    r"(?i)\b(authorization[ \t]*:[ \t]*)(?:(?:bearer|basic|digest|token|apikey|api-key)[ \t]+)?(?!\[REDACTED\])[^\s,;'\"><\r\n]+"
)
_BEARER_ANY_RE = re.compile(
    r"(?i)\bBearer[ \t]+(?!\[REDACTED\])[^\s,;'\"><\r\n]+"
)
_URL_QUERY_SECRET_RE = re.compile(
    r"(?i)([?&](?:key|api[_-]?key|apikey|token|access[_-]?token|refresh[_-]?token"
    r"|secret|client[_-]?secret|auth|password|passwd|p_skey|skey|qzonetoken"
    r"|sig|signature)=)(?!\[REDACTED\])([^&#\s'\"><\r\n]+)"
)
_EXTRA_ASSIGN_SECRET_RE = re.compile(
    r"""(?i)(?P<prefix>["']?(?:x-api-key|apikey|api[_-]?key|p_skey|skey|qzonetoken|g_tk|auth[_-]?token|session[_-]?token)["']?\s*[:：=]\s*)"""
    r"""(?P<value>"(?:[^"\\\r\n]|\\.)*"|'(?:[^'\\\r\n]|\\.)*'|[^\s,;，。；&"'{}\[\]\r\n]+)"""
)
_COOKIE_HEADER_LINE_RE = re.compile(
    r"(?im)^([ \t]*(?:set-)?cookie[ \t]*:[ \t]*)(?!\[REDACTED\])([^\r\n]+)"
)
_COOKIE_CRLF_INJECTION_RE = re.compile(
    r"(?i)(?:(?:set-)?cookie\s*:|(?:^|[;\s])(?:p_skey|skey|uin|p_uin|qzonetoken)\s*=)[^\r\n]*(?:\r|\x00|\n[ \t]*[A-Za-z0-9-]+[ \t]*:)"
)
_CONTROL_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_COOKIE_UNSAFE_CHARS_RE = re.compile(r"[\r\n\x00-\x1f\x7f]")


@dataclass(frozen=True, slots=True)
class GuardDecision:
    """Structured result from an outbound public text privacy check."""

    allowed: bool
    sanitized_text: str
    reasons: tuple[str, ...] = ()


def sanitize_cookie_value(value: object) -> str:
    """Strip CR/LF, NUL, and ASCII control characters from a cookie token."""
    if value is None:
        return ""
    cleaned = _COOKIE_UNSAFE_CHARS_RE.sub("", str(value))
    return cleaned.strip().strip('"')


def sanitize_cookie_fields(fields: Mapping[object, object] | None) -> dict[str, str]:
    """Return a clean cookie dict with CR/LF and control characters stripped."""
    if not isinstance(fields, Mapping):
        return {}
    sanitized: dict[str, str] = {}
    for raw_key, raw_value in fields.items():
        key = _COOKIE_UNSAFE_CHARS_RE.sub("", str(raw_key or "")).strip()
        if not key or "=" in key or ";" in key:
            continue
        sanitized[key] = sanitize_cookie_value(raw_value)
    return sanitized


def sanitize_cookie_header(raw: object) -> str:
    """Strip CR/LF and control characters from a raw Cookie header string."""
    if raw is None:
        return ""
    return _COOKIE_UNSAFE_CHARS_RE.sub("", str(raw)).strip()


def redact_secrets(
    text: object,
    *,
    extra_secrets: Iterable[str] = (),
) -> str:
    """Idempotently redact API keys, tokens, URL credentials, and cookie secrets.

    Covers Bearer headers, OpenAI/Anthropic/GitHub/Slack/AWS/Telegram prefixes,
    Google ``AIza...`` keys, URL ``?key=``/``&api_key=`` parameters, ``api_key=``
    assignments, JWTs, PEM private keys, Cookie headers, and caller-supplied
    ``extra_secrets``.
    """
    if text is None:
        return ""
    cleaned = str(text)
    if not cleaned:
        return ""

    # Redact explicit runtime secrets first (longest-first to avoid partial leaves).
    literals = sorted(
        {
            item.strip()
            for item in extra_secrets
            if isinstance(item, str) and item.strip()
        },
        key=len,
        reverse=True,
    )
    for secret in literals:
        if secret in cleaned:
            cleaned = cleaned.replace(secret, REDACTED)

    # Normalize multi-token Authorization headers (e.g. Basic/Bearer/Token) before
    # generic key=value redaction so credentials after the auth scheme never remain.
    cleaned = _AUTH_HEADER_RE.sub(r"\1" + REDACTED, cleaned)

    # Reuse the repository's durable source redactor (PEM, JWT, URL auth,
    # standard tokens, and Chinese/English key-value assignments).
    cleaned = redact_text(cleaned)

    # Reinforce with Google AIza keys, broad Bearer/prefix tokens, URL query
    # parameters (?key=, &api_key=, etc.), extended assignments, and Cookie headers.
    cleaned = _GOOGLE_API_KEY_RE.sub(REDACTED, cleaned)
    cleaned = _PREFIX_TOKEN_RE.sub(REDACTED, cleaned)
    cleaned = _BEARER_ANY_RE.sub("Bearer " + REDACTED, cleaned)
    cleaned = _URL_QUERY_SECRET_RE.sub(r"\1" + REDACTED, cleaned)

    def _replace_extra_assign(match: re.Match[str]) -> str:
        raw_val = match.group("value")
        if raw_val == REDACTED or raw_val in (f'"{REDACTED}"', f"'{REDACTED}'"):
            return match.group(0)
        if len(raw_val) >= 2 and raw_val[0] in ('"', "'") and raw_val[-1] == raw_val[0]:
            replacement = raw_val[0] + REDACTED + raw_val[-1]
        else:
            replacement = REDACTED
        return match.group("prefix") + replacement

    cleaned = _EXTRA_ASSIGN_SECRET_RE.sub(_replace_extra_assign, cleaned)
    cleaned = _COOKIE_HEADER_LINE_RE.sub(r"\1" + REDACTED, cleaned)
    return cleaned


def _compile_terms_pattern(terms: Iterable[str]) -> re.Pattern[str] | None:
    normalized = sorted(
        {
            item.strip()
            for item in terms
            if isinstance(item, str) and item.strip()
        },
        key=len,
        reverse=True,
    )
    if not normalized:
        return None
    return re.compile("|".join(re.escape(term) for term in normalized), flags=re.IGNORECASE)


_DEFAULT_INTERNAL_PATTERN = _compile_terms_pattern(DEFAULT_LEAK_PATTERNS)


def _extract_tool_action(tool: Any) -> str | None:
    """Extract a canonical action name from supported tool representations."""
    if isinstance(tool, str):
        action = tool.strip()
        return action or None
    if isinstance(tool, Mapping):
        for key in ("action", "name"):
            value = tool.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()
        fn = tool.get("function")
        if isinstance(fn, Mapping):
            fn_name = fn.get("name")
            if isinstance(fn_name, str) and fn_name.strip():
                return fn_name.strip()
        return None
    # ExtensionToolDescriptor -> .tool.action; provider -> .descriptor.tool.action
    descriptor = getattr(tool, "descriptor", None)
    if descriptor is not None:
        inner = _extract_tool_action(descriptor)
        if inner:
            return inner
    nested_tool = getattr(tool, "tool", None)
    if nested_tool is not None:
        inner = _extract_tool_action(nested_tool)
        if inner:
            return inner
    for attr in ("action", "name"):
        value = getattr(tool, attr, None)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return None


def _normalize_scope_kind(scope_kind: ScopeKind | ScopeRef | str | None) -> ScopeKind | None:
    """Resolve an explicit ScopeKind; returns None for unknown or invalid input."""
    if scope_kind is None:
        return None
    if isinstance(scope_kind, ScopeRef):
        return scope_kind.kind if isinstance(scope_kind.kind, ScopeKind) else None
    if isinstance(scope_kind, ScopeKind):
        return scope_kind
    if type(scope_kind) is str:
        lowered = scope_kind.strip().lower()
        try:
            return ScopeKind(lowered)
        except ValueError:
            return None
    return None


def _normalize_channel(channel: AudienceChannel | str | None) -> AudienceChannel | None:
    if channel is None:
        return None
    if isinstance(channel, AudienceChannel):
        return channel
    if type(channel) is str:
        lowered = channel.strip().lower()
        try:
            return AudienceChannel(lowered)
        except ValueError:
            return AudienceChannel.UNKNOWN
    return AudienceChannel.UNKNOWN


class PrivacyBoundaryEnforcer:
    """Default-deny privacy boundary enforcer for context, tools, state, and text."""

    def __init__(
        self,
        *,
        public_blocked_tools: Iterable[str] = DEFAULT_PUBLIC_BLOCKED_TOOLS,
        public_blocked_tool_prefixes: Iterable[str] = DEFAULT_PUBLIC_BLOCKED_TOOL_PREFIXES,
        private_state_fields: Iterable[str] = DEFAULT_PRIVATE_STATE_FIELDS,
        internal_leak_terms: Iterable[str] = DEFAULT_LEAK_PATTERNS,
    ) -> None:
        self.public_blocked_tools: frozenset[str] = frozenset(
            item.strip().lower()
            for item in public_blocked_tools
            if isinstance(item, str) and item.strip()
        )
        self.public_blocked_tool_prefixes: tuple[str, ...] = tuple(
            item.strip().lower()
            for item in public_blocked_tool_prefixes
            if isinstance(item, str) and item.strip()
        )
        self.private_state_fields: frozenset[str] = frozenset(
            item.strip().lower()
            for item in private_state_fields
            if isinstance(item, str) and item.strip()
        )
        terms = tuple(
            item.strip()
            for item in internal_leak_terms
            if isinstance(item, str) and item.strip()
        )
        self.internal_leak_terms: tuple[str, ...] = terms
        if terms == DEFAULT_LEAK_PATTERNS:
            self._internal_pattern = _DEFAULT_INTERNAL_PATTERN
        else:
            self._internal_pattern = _compile_terms_pattern(terms)

    def resolve_channel(
        self,
        scope_kind: ScopeKind | ScopeRef | str | None,
        *,
        channel: AudienceChannel | str | None = None,
    ) -> AudienceChannel:
        """Map a scope and optional explicit channel to a normalized AudienceChannel."""
        explicit = _normalize_channel(channel)
        if explicit is not None:
            if explicit is not AudienceChannel.PRIVATE:
                return explicit
            # Explicit PRIVATE still requires scope_kind to confirm PRIVATE.
        resolved = _normalize_scope_kind(scope_kind)
        if resolved is ScopeKind.PRIVATE:
            return AudienceChannel.PRIVATE
        if resolved in (ScopeKind.GROUP, ScopeKind.THREAD):
            return AudienceChannel.GROUP
        if type(scope_kind) is str and scope_kind.strip().lower() in ("qzone", "public_qzone"):
            return AudienceChannel.PUBLIC_QZONE
        return AudienceChannel.UNKNOWN

    def is_private_owner_context(
        self,
        scope_kind: ScopeKind | ScopeRef | str | None,
        *,
        is_owner: bool = True,
        audience_size: int | None = None,
        channel: AudienceChannel | str | None = None,
    ) -> bool:
        """Return True ONLY for an explicit single-owner private conversation.

        Strictly fail-closed: ``None``, unknown strings, group/thread/system/device
        scopes, non-bool ``is_owner``, non-owner actors, multi-recipient audiences,
        or non-private channels (e.g. ``PUBLIC_QZONE``) always return ``False``.
        """
        if type(is_owner) is not bool or not is_owner:
            return False
        if audience_size is not None and (type(audience_size) is not int or audience_size != 1):
            return False
        explicit_channel = _normalize_channel(channel)
        if explicit_channel is not None and explicit_channel is not AudienceChannel.PRIVATE:
            return False
        return _normalize_scope_kind(scope_kind) is ScopeKind.PRIVATE

    def _is_tool_blocked_in_public(
        self,
        action: str,
        *,
        extra_blocked: frozenset[str],
        allowed_overrides: frozenset[str],
    ) -> bool:
        lowered = action.strip().lower()
        if lowered in allowed_overrides:
            return False
        if lowered in self.public_blocked_tools or lowered in extra_blocked:
            return True
        return any(lowered.startswith(prefix) for prefix in self.public_blocked_tool_prefixes)

    def filter_public_tools(
        self,
        tools: Iterable[Any],
        scope_kind: ScopeKind | ScopeRef | str | None,
        *,
        is_owner: bool = True,
        audience_size: int | None = None,
        channel: AudienceChannel | str | None = None,
        allow_sensitive_tools: bool = False,
        allowed_tool_overrides: Iterable[str] = (),
        extra_blocked_tools: Iterable[str] = (),
    ) -> list[Any]:
        """Filter out high-sensitivity tools whenever the context is not private owner.

        Unidentifiable tool items are dropped fail-closed in non-private scopes.
        Explicit opt-in requires both ``allow_sensitive_tools=True`` and naming
        each permitted action in ``allowed_tool_overrides``.
        """
        items = list(tools)
        if self.is_private_owner_context(
            scope_kind,
            is_owner=is_owner,
            audience_size=audience_size,
            channel=channel,
        ):
            return items

        extra_blocked = frozenset(
            item.strip().lower()
            for item in extra_blocked_tools
            if isinstance(item, str) and item.strip()
        )
        overrides = (
            frozenset(
                item.strip().lower()
                for item in allowed_tool_overrides
                if isinstance(item, str) and item.strip()
            )
            if allow_sensitive_tools is True
            else frozenset()
        )

        kept: list[Any] = []
        for tool in items:
            action = _extract_tool_action(tool)
            if not action:
                # Fail-closed: opaque/unidentifiable tool is never exposed publicly.
                continue
            if self._is_tool_blocked_in_public(
                action,
                extra_blocked=extra_blocked,
                allowed_overrides=overrides,
            ):
                continue
            kept.append(tool)
        return kept

    def redact_public_state_fields(
        self,
        state: Mapping[str, Any] | None,
        scope_kind: ScopeKind | ScopeRef | str | None,
        *,
        is_owner: bool = True,
        audience_size: int | None = None,
        channel: AudienceChannel | str | None = None,
        extra_private_fields: Iterable[str] = (),
    ) -> dict[str, Any]:
        """Return a non-mutating copy of ``state`` with private fields stripped in public scopes.

        Strips physiological cycle fields, private notes/remarks/intimate aliases,
        ``legacy_private_contact`` address projections, ``contexts['private']``,
        and private/cycle condition entries whenever the scope is not a verified
        private owner context.
        """
        if state is None:
            return {}
        if not isinstance(state, Mapping):
            raise TypeError("state must be a mapping or None")

        if self.is_private_owner_context(
            scope_kind,
            is_owner=is_owner,
            audience_size=audience_size,
            channel=channel,
        ):
            return deepcopy(dict(state))

        blocked_fields = self.private_state_fields | frozenset(
            item.strip().lower()
            for item in extra_private_fields
            if isinstance(item, str) and item.strip()
        )
        return self._redact_mapping(state, blocked_fields=blocked_fields, depth=0)

    def _redact_mapping(
        self,
        mapping: Mapping[Any, Any],
        *,
        blocked_fields: frozenset[str],
        depth: int,
    ) -> dict[str, Any]:
        if depth >= _MAX_REDACT_DEPTH:
            return {}

        legacy_address = (
            str(mapping.get("address_basis") or "").strip().lower() == "legacy_private_contact"
        )
        result: dict[str, Any] = {}
        for raw_key, value in mapping.items():
            key = str(raw_key)
            lowered = key.strip().lower()
            if lowered in blocked_fields:
                continue
            if legacy_address and lowered in ("address_name", "address_basis"):
                continue
            if lowered == "contexts" and isinstance(value, Mapping):
                filtered_contexts = {
                    str(ctx_key): self._redact_value(
                        ctx_val, blocked_fields=blocked_fields, depth=depth + 1
                    )
                    for ctx_key, ctx_val in value.items()
                    if not (
                        str(ctx_key).strip().lower() == "private"
                        or str(ctx_key).strip().lower().startswith("private:")
                    )
                }
                result[key] = filtered_contexts
                continue
            if lowered == "conditions" and isinstance(value, Sequence) and not isinstance(value, (str, bytes)):
                filtered_conditions = []
                for entry in value:
                    if isinstance(entry, Mapping):
                        kind = str(entry.get("kind") or "").strip().lower()
                        if kind in _PRIVATE_CONDITION_KINDS:
                            continue
                        filtered_conditions.append(
                            self._redact_mapping(
                                entry, blocked_fields=blocked_fields, depth=depth + 1
                            )
                        )
                    else:
                        filtered_conditions.append(deepcopy(entry))
                result[key] = filtered_conditions
                continue
            result[key] = self._redact_value(value, blocked_fields=blocked_fields, depth=depth + 1)
        return result

    def _redact_value(
        self,
        value: Any,
        *,
        blocked_fields: frozenset[str],
        depth: int,
    ) -> Any:
        if depth >= _MAX_REDACT_DEPTH:
            return None
        if isinstance(value, Mapping):
            return self._redact_mapping(value, blocked_fields=blocked_fields, depth=depth)
        if isinstance(value, list):
            return [
                self._redact_value(item, blocked_fields=blocked_fields, depth=depth + 1)
                for item in value
            ]
        if isinstance(value, tuple):
            return tuple(
                self._redact_value(item, blocked_fields=blocked_fields, depth=depth + 1)
                for item in value
            )
        return deepcopy(value)

    @staticmethod
    def redact_secrets(text: object, *, extra_secrets: Iterable[str] = ()) -> str:
        """Convenience wrapper around module-level ``redact_secrets``."""
        return redact_secrets(text, extra_secrets=extra_secrets)

    @staticmethod
    def sanitize_cookie_fields(fields: Mapping[object, object] | None) -> dict[str, str]:
        """Convenience wrapper around module-level ``sanitize_cookie_fields``."""
        return sanitize_cookie_fields(fields)

    @staticmethod
    def sanitize_cookie_header(raw: object) -> str:
        """Convenience wrapper around module-level ``sanitize_cookie_header``."""
        return sanitize_cookie_header(raw)

    def public_text_guard(
        self,
        text: object,
        *,
        intimate_aliases: Iterable[str] = (),
        extra_secrets: Iterable[str] = (),
        extra_internal_terms: Iterable[str] = (),
        block_on_secret: bool = True,
    ) -> GuardDecision:
        """Unified outbound public text gate (internal terms + intimate aliases + secrets).

        Never leaks raw secrets or intimate aliases into ``reasons`` or
        ``sanitized_text``.
        """
        if not isinstance(text, str) or not text.strip():
            return GuardDecision(allowed=False, sanitized_text="", reasons=("empty_text",))

        reasons: list[str] = []
        working = text

        # 1. Detect and sanitize Cookie CR/LF header injection and raw control bytes.
        cookie_crlf = bool(_COOKIE_CRLF_INJECTION_RE.search(working))
        has_raw_nul = "\x00" in working
        if cookie_crlf:
            reasons.append("cookie_crlf_injection")
        if has_raw_nul:
            reasons.append("control_char_sanitized")
        if "\r" in working:
            working = working.replace("\r\n", "\n").replace("\r", "")
        if has_raw_nul or _CONTROL_CHARS_RE.search(working):
            working = _CONTROL_CHARS_RE.sub("", working)

        # 2. Comprehensive secret redaction (Bearer, sk-..., AIza..., ?key=, api_key=, Cookie, extra).
        after_secrets = redact_secrets(working, extra_secrets=extra_secrets)
        if after_secrets != working:
            reasons.append("secret_leak")
        working = after_secrets

        # 3. Dynamic intimate alias blacklist check & masking (never emit alias in reasons).
        alias_pattern = _compile_terms_pattern(intimate_aliases)
        if alias_pattern is not None and alias_pattern.search(working):
            reasons.append("intimate_alias_leak")
            working = alias_pattern.sub(REDACTED, working)

        # 4. Internal-term leak detection (aligned with qzone DEFAULT_LEAK_PATTERNS).
        internal_pattern = (
            _compile_terms_pattern((*self.internal_leak_terms, *extra_internal_terms))
            if extra_internal_terms
            else self._internal_pattern
        )
        if internal_pattern is not None and internal_pattern.search(working):
            reasons.append("internal_term_leak")
            working = internal_pattern.sub(REDACTED, working)

        if not working.strip():
            if "empty_text" not in reasons:
                reasons.append("empty_text")
            return GuardDecision(allowed=False, sanitized_text="", reasons=tuple(reasons))

        blocking_reasons = {
            "empty_text",
            "internal_term_leak",
            "intimate_alias_leak",
            "cookie_crlf_injection",
        }
        if block_on_secret:
            blocking_reasons.add("secret_leak")

        allowed = not any(reason in blocking_reasons for reason in reasons)
        return GuardDecision(
            allowed=allowed,
            sanitized_text=working,
            reasons=tuple(dict.fromkeys(reasons)),
        )


DEFAULT_PRIVACY_ENFORCER = PrivacyBoundaryEnforcer()

__all__ = [
    "AudienceChannel",
    "DEFAULT_PRIVATE_STATE_FIELDS",
    "DEFAULT_PRIVACY_ENFORCER",
    "DEFAULT_PUBLIC_BLOCKED_TOOLS",
    "DEFAULT_PUBLIC_BLOCKED_TOOL_PREFIXES",
    "GuardDecision",
    "PrivacyBoundaryEnforcer",
    "REDACTED",
    "redact_secrets",
    "sanitize_cookie_fields",
    "sanitize_cookie_header",
    "sanitize_cookie_value",
]
