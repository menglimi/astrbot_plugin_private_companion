"""Host-agnostic canonical memory identity contract for external memory reads and writes.

This module lives in pure domain (``companion_v2``) and intentionally imports
nothing from AstrBot or ``astrbot_host`` so standalone runtimes and future host
adapters share one canonical identity value object and payload projection.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
import re
from typing import Protocol

from companion_v2.foundation.refs import ScopeKind


UNKNOWN_ID_SENTINELS = frozenset({"unknown", "none", "null", "n/a"})
BOT_ID_PLACEHOLDERS = frozenset({"self", "bot", "bot_self"})
RUNTIME_SELF_ID_PLACEHOLDERS = frozenset({
    "",
    "self",
    "unknown",
    "bot",
    "bot_self",
    "none",
    "null",
    "astrbot",
    "n/a",
})
V2_DERIVED_BOT_HASH_RE = re.compile(r"^bot-[0-9a-f]{32}$", re.IGNORECASE)


def clean_identity_id(value, *, limit: int = 120) -> str:
    """Normalize an opaque identifier string; reject blank and unknown sentinels."""

    if not isinstance(value, str):
        return ""
    cleaned = value.strip()
    if not cleaned or cleaned.casefold() in UNKNOWN_ID_SENTINELS:
        return ""
    return cleaned[:limit]


def clean_bot_id(value) -> str:
    """Normalize a bot identifier, stripping generic self/bot placeholders."""

    cleaned = clean_identity_id(value, limit=120)
    return "" if cleaned.casefold() in BOT_ID_PLACEHOLDERS else cleaned


def clean_runtime_self_id(value) -> str:
    """Return a concrete host runtime self_id; reject placeholders and V2 derived hashes."""

    if type(value) is bool or value is None:
        return ""
    if isinstance(value, int):
        text = str(value)
    elif isinstance(value, str):
        text = value.strip()
    else:
        return ""
    if not text or len(text) > 120 or any(ord(ch) < 32 for ch in text):
        return ""
    if text.casefold() in RUNTIME_SELF_ID_PLACEHOLDERS:
        return ""
    if V2_DERIVED_BOT_HASH_RE.fullmatch(text):
        return ""
    return text


def is_v2_derived_bot_id(value: str, *, known_derived: tuple[str, ...] = ()) -> bool:
    """Return True when ``value`` is V2's internal derived bot storage identifier."""

    if not value:
        return False
    if value in known_derived:
        return True
    lowered = value.casefold()
    return lowered.startswith("bot-") or lowered == "staging-bot"


def clean_concrete_runtime_self_id(value, *, known_derived: tuple[str, ...] = ()) -> str:
    """Return a concrete host runtime self_id; reject placeholders and V2 derived bot IDs."""

    cleaned = clean_runtime_self_id(value)
    if not cleaned or is_v2_derived_bot_id(cleaned, known_derived=known_derived):
        return ""
    return cleaned


def normalize_identity_scope_kind(value) -> str:
    """Normalize a scope kind or transport message type to ``'private'``, ``'group'``, or ``''``."""

    if isinstance(value, ScopeKind):
        kind = value.value
    else:
        kind = str(value or "").strip().lower()
    if kind in {"private", "friend", "friendmessage", "c2c", "dm"}:
        return "private"
    if kind in {"group", "groupmessage", "guild", "channel"}:
        return "group"
    return ""


@dataclass(frozen=True)
class CanonicalMemoryIdentity:
    """Host-agnostic canonical identity projected into external memory reads and writes.

    Invariants:
    - ``owner_bot_id`` and ``bot_id`` are always aligned (never conflicting).
    - ``runtime_self_id`` only holds a concrete host adapter runtime self ID, never a
      ``bot-<32hex>`` V2 derived hash or placeholder.
    - ``v2_derived_bot_id`` preserves V2's internal derived storage key separately.
    - ``platform_instance_id`` preserves the host channel/instance identifier even when
      ``platform`` is normalized to the adapter platform name or falls back to the raw ID.
    """

    platform: str = ""
    platform_instance_id: str = ""
    owner_bot_id: str = ""
    bot_id: str = ""
    runtime_self_id: str = ""
    v2_derived_bot_id: str = ""

    def __post_init__(self) -> None:
        platform = clean_identity_id(self.platform, limit=80)
        platform_instance_id = clean_identity_id(self.platform_instance_id, limit=80)
        runtime_self_id = clean_runtime_self_id(self.runtime_self_id)
        v2_derived_bot_id = clean_bot_id(self.v2_derived_bot_id)
        known_derived = (v2_derived_bot_id,) if v2_derived_bot_id else ()
        if runtime_self_id and is_v2_derived_bot_id(runtime_self_id, known_derived=known_derived):
            runtime_self_id = ""
        owner_bot_id = clean_bot_id(self.owner_bot_id)
        bot_id = clean_bot_id(self.bot_id)
        aligned_owner = runtime_self_id or owner_bot_id or bot_id or v2_derived_bot_id
        object.__setattr__(self, "platform", platform or platform_instance_id)
        object.__setattr__(self, "platform_instance_id", platform_instance_id)
        object.__setattr__(self, "runtime_self_id", runtime_self_id)
        object.__setattr__(self, "v2_derived_bot_id", v2_derived_bot_id)
        object.__setattr__(self, "owner_bot_id", aligned_owner)
        object.__setattr__(self, "bot_id", aligned_owner)

    @property
    def distinct_adapter_platform_name(self) -> str:
        """Return ``platform`` only when it is distinct from ``platform_instance_id``."""

        if self.platform and self.platform != self.platform_instance_id:
            return self.platform
        return ""

    def document(self) -> dict[str, str]:
        """Serialize non-empty canonical identity fields as a pure JSON-ready mapping."""

        doc: dict[str, str] = {}
        if self.platform:
            doc["platform"] = self.platform
        if self.platform_instance_id:
            doc["platform_instance_id"] = self.platform_instance_id
        if self.owner_bot_id:
            doc["owner_bot_id"] = self.owner_bot_id
        if self.bot_id:
            doc["bot_id"] = self.bot_id
        if self.runtime_self_id:
            doc["runtime_self_id"] = self.runtime_self_id
        if self.v2_derived_bot_id:
            doc["v2_derived_bot_id"] = self.v2_derived_bot_id
        return doc

    def read_identity_block(self) -> dict[str, str]:
        """Project the host-neutral ``identity`` block for v1 external memory read/summary requests."""

        return self.document()

    def write_payload_fields(self) -> dict[str, str]:
        """Project explicit top-level canonical identity fields for v1 external memory writes."""

        fields: dict[str, str] = {}
        if self.platform:
            fields["platform"] = self.platform
        if self.platform_instance_id:
            fields["platform_instance_id"] = self.platform_instance_id
        if self.owner_bot_id:
            fields["owner_bot_id"] = self.owner_bot_id
        if self.bot_id:
            fields["bot_id"] = self.bot_id
        if self.runtime_self_id:
            fields["runtime_self_id"] = self.runtime_self_id
        return fields

    def apply_to_metadata(self, metadata: dict) -> dict:
        """Apply aligned canonical identity fields to a mutable push metadata mapping.

        - Always preserves ``platform_instance_id`` when available (including fallback/unprobed
          adapters) so downstream alias lookups work consistently.
        - Removes dirty/empty/derived ``runtime_self_id`` entries when no concrete runtime ID exists.
        - Keeps ``owner_bot_id`` and ``bot_id`` strictly aligned and separates ``v2_derived_bot_id``.
        """

        if self.platform_instance_id:
            metadata["platform_instance_id"] = self.platform_instance_id
        else:
            metadata.pop("platform_instance_id", None)

        if self.runtime_self_id:
            metadata["runtime_self_id"] = self.runtime_self_id
        else:
            metadata.pop("runtime_self_id", None)

        if self.owner_bot_id:
            metadata["owner_bot_id"] = self.owner_bot_id
            metadata["bot_id"] = self.bot_id or self.owner_bot_id
        else:
            metadata.pop("owner_bot_id", None)
            metadata.pop("bot_id", None)

        if self.v2_derived_bot_id:
            metadata["v2_derived_bot_id"] = self.v2_derived_bot_id
        else:
            metadata.pop("v2_derived_bot_id", None)
        return metadata


class MemoryIdentityResolver(Protocol):
    """Host-agnostic protocol for resolving canonical external memory identity."""

    def resolve(
        self,
        context: object | None,
        *,
        record_kind: str = "",
        fallback_platform: str = "",
    ) -> CanonicalMemoryIdentity:
        """Resolve canonical identity for a task context or standalone record."""


def resolve_canonical_memory_identity(
    *,
    scope=None,
    record_platform: str = "",
    adapter_platform_name: str = "",
    resolved: Mapping | CanonicalMemoryIdentity | None = None,
    metadata: Mapping | None = None,
) -> CanonicalMemoryIdentity:
    """Resolve one aligned :class:`CanonicalMemoryIdentity` from scope, host hints, and metadata.

    Precedence:
    1. Host-resolved ``runtime_self_id`` (takes strict precedence over caller metadata).
    2. Sanitized metadata ``runtime_self_id``.
    3. Concrete non-derived, non-platform-instance owner/account/bot identifiers.
    4. V2 derived bot ID (``v2_derived_bot_id`` / ``scope.bot_id``) as last-resort fallback.
    """

    if isinstance(resolved, CanonicalMemoryIdentity):
        distinct_adapter = resolved.distinct_adapter_platform_name
        res: Mapping = {
            **resolved.document(),
            **({"adapter_platform_name": distinct_adapter} if distinct_adapter else {}),
        }
    elif isinstance(resolved, Mapping):
        res = resolved
    else:
        res = {}
    meta = metadata if isinstance(metadata, Mapping) else {}

    scope_platform_id = clean_identity_id(getattr(scope, "platform", None), limit=80)
    raw_platform = clean_identity_id(record_platform, limit=80) or scope_platform_id
    platform_instance_id = (
        scope_platform_id
        or raw_platform
        or clean_identity_id(res.get("platform_instance_id"), limit=80)
        or clean_identity_id(meta.get("platform_instance_id"), limit=80)
    )
    resolved_adapter_name = (
        clean_identity_id(adapter_platform_name, limit=80)
        or clean_identity_id(res.get("adapter_platform_name"), limit=80)
        or clean_identity_id(meta.get("adapter_platform_name"), limit=80)
    )
    platform = resolved_adapter_name or raw_platform or platform_instance_id
    platform_instance_norms = {
        value.casefold() for value in (platform_instance_id, raw_platform) if value
    }

    scope_account_id = clean_bot_id(getattr(scope, "account_id", None))
    scope_bot_id = clean_bot_id(getattr(scope, "bot_id", None))
    explicit_v2_derived = (
        clean_bot_id(meta.get("v2_derived_bot_id"))
        or clean_bot_id(res.get("v2_derived_bot_id"))
    )
    scope_bot_is_derived = bool(scope_bot_id and is_v2_derived_bot_id(scope_bot_id))
    base_derived = tuple(
        c for c in (explicit_v2_derived, scope_bot_id if scope_bot_is_derived else "") if c
    )

    resolved_runtime_self_id = clean_concrete_runtime_self_id(
        res.get("runtime_self_id"), known_derived=base_derived
    )
    meta_runtime_self_id = clean_concrete_runtime_self_id(
        meta.get("runtime_self_id"), known_derived=base_derived
    )
    runtime_self_id = resolved_runtime_self_id or meta_runtime_self_id

    resolved_owner_bot_id = clean_bot_id(res.get("owner_bot_id"))
    resolved_bot_id = clean_bot_id(res.get("bot_id"))
    meta_owner_bot_id = clean_bot_id(meta.get("owner_bot_id"))
    meta_bot_id = clean_bot_id(meta.get("bot_id"))
    known_derived = base_derived

    def _derived_candidate(value: str) -> str:
        return value if is_v2_derived_bot_id(value, known_derived=known_derived) else ""

    v2_derived_bot_id = (
        explicit_v2_derived
        or (scope_bot_id if scope_bot_is_derived else "")
        or _derived_candidate(resolved_bot_id)
        or _derived_candidate(meta_bot_id)
        or _derived_candidate(resolved_owner_bot_id)
        or _derived_candidate(meta_owner_bot_id)
    )

    def _concrete_candidate(value: str) -> str:
        if not value:
            return ""
        if value.casefold() in platform_instance_norms:
            return ""
        if is_v2_derived_bot_id(value, known_derived=known_derived):
            return ""
        return value

    concrete_owner_bot_id = (
        runtime_self_id
        or _concrete_candidate(resolved_owner_bot_id)
        or _concrete_candidate(meta_owner_bot_id)
        or _concrete_candidate(scope_account_id)
        or _concrete_candidate(resolved_bot_id)
        or _concrete_candidate(meta_bot_id)
        or _concrete_candidate(scope_bot_id)
    )
    owner_bot_id = concrete_owner_bot_id or v2_derived_bot_id

    return CanonicalMemoryIdentity(
        platform=platform,
        platform_instance_id=platform_instance_id,
        owner_bot_id=owner_bot_id,
        bot_id=owner_bot_id,
        runtime_self_id=runtime_self_id,
        v2_derived_bot_id=v2_derived_bot_id,
    )


__all__ = [
    "BOT_ID_PLACEHOLDERS",
    "CanonicalMemoryIdentity",
    "MemoryIdentityResolver",
    "RUNTIME_SELF_ID_PLACEHOLDERS",
    "UNKNOWN_ID_SENTINELS",
    "V2_DERIVED_BOT_HASH_RE",
    "clean_bot_id",
    "clean_concrete_runtime_self_id",
    "clean_identity_id",
    "clean_runtime_self_id",
    "is_v2_derived_bot_id",
    "normalize_identity_scope_kind",
    "resolve_canonical_memory_identity",
]
