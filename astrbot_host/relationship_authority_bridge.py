"""Publish bounded V2 private relationship authority onto core LLM requests.

When ``private_companion`` V2 injects private relationship context
(``relationship.profile`` or adopted ``relationship`` memory) into an AstrBot
core reply request, downstream host hooks running later on the same
``on_llm_request`` pipeline need an unambiguous, read-only signal that V2 owns
private relationship and preferred-address authority for this turn.

This module keeps that contract strictly decoupled:
- Zero imports from any external companion or memory plugin.
- Strictly limited to single-person ``ScopeKind.PRIVATE`` human turns.
- Never attaches markers on group, multi-recipient, or unconfigured turns.
- Preserves unrelated attributes and existing ``private_companion_context``
  entries on both ``event`` and ``req``.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Mapping
from dataclasses import dataclass
import logging
import re
from typing import Any

from companion_v2.execution.models import TaskContext
from companion_v2.foundation.refs import ScopeKind, SubjectKind
from companion_v2.relationships.profile import FIELD_LABELS


logger = logging.getLogger(__name__)

V2_RELATIONSHIP_PROJECTION_SCHEMA = "chat.relationship_projection.v2"
V2_RELATIONSHIP_PROJECTION_VERSION = "v2"
V2_RELATIONSHIP_PROJECTION_AUTHORITY = "private_companion.v2.relationship_profile"

PREFERRED_ADDRESS_MAX_CHARS = 80
ROLE_RELATION_MAX_CHARS = 240

_PROFILE_SECTION_HEADER = "【当前私聊关系资料】"
_PROFILE_HEADER_RE = re.compile(r"(?:^|\n\n)【当前私聊关系资料】\n")
_PROFILE_FIELD_PREFIXES = (
    ("default_nickname", f"- {FIELD_LABELS['default_nickname']}："),
    ("role_relation", f"- {FIELD_LABELS['role_relation']}："),
    ("interaction", f"- {FIELD_LABELS['interaction']}："),
)

_PREFERRED_ADDRESS_ATTR = "_private_companion_preferred_address"
_PREFERRED_ADDRESS_LOCKED_ATTR = "_private_companion_preferred_address_locked"
_CONTEXT_ATTR = "private_companion_context"
_PROJECTION_KEY = "relationship_projection"

_V2_MARKER_OWNED_ATTR = "_private_companion_v2_relationship_authority_owned"
_V2_CONTEXT_CREATED_ATTR = "_private_companion_v2_context_created"
_CACHE_KEY_FIELD = "_v2_relationship_authority_cache_key"
_CACHE_VALUE_FIELD = "_v2_relationship_authority_cache_value"


@dataclass(frozen=True, slots=True)
class V2RelationshipAuthority:
    """Bounded, read-only relationship authority derived from V2 private context."""

    preferred_address: str
    preferred_address_locked: bool
    role_relation: str
    has_interaction_guide: bool
    has_relationship_profile: bool
    has_relationship_memory: bool

    def to_projection(self) -> dict[str, Any]:
        return {
            "schema_version": V2_RELATIONSHIP_PROJECTION_SCHEMA,
            "version": V2_RELATIONSHIP_PROJECTION_VERSION,
            "authority": V2_RELATIONSHIP_PROJECTION_AUTHORITY,
            "read_only": True,
            "scope": "private",
            "preferred_address": self.preferred_address,
            "preferred_address_locked": self.preferred_address_locked,
            "role_relation": self.role_relation,
            "has_interaction_guide": self.has_interaction_guide,
            "has_relationship_profile": self.has_relationship_profile,
            "has_relationship_memory": self.has_relationship_memory,
        }


def _clean_text(value: Any, limit: int) -> str:
    if not isinstance(value, str) or not value or limit <= 0:
        return ""
    sanitized = "".join(" " if ord(ch) < 32 or ord(ch) == 127 else ch for ch in value)
    collapsed = " ".join(sanitized.split())
    if not collapsed:
        return ""
    return collapsed[:limit].strip()


def _context_sections(prepared: Mapping[str, Any]) -> frozenset[str]:
    raw = prepared.get("context_sections")
    if isinstance(raw, (tuple, list, set, frozenset)):
        return frozenset(item for item in raw if isinstance(item, str) and item)
    return frozenset()


def is_private_relationship_context(prepared: Any) -> bool:
    """Return True only for an admitted single-person private human turn."""
    if not isinstance(prepared, Mapping):
        return False
    channel = prepared.get("channel")
    if channel is not None and channel != "private":
        return False
    context = prepared.get("context")
    return (
        isinstance(context, TaskContext)
        and context.scope.kind is ScopeKind.PRIVATE
        and context.audience.recipients == (context.actor.subject,)
        and context.actor.subject.kind is SubjectKind.HUMAN
    )


_ALL_FIELD_PREFIXES = tuple(f"- {label}：" for label in FIELD_LABELS.values())


def _extract_profile_fields_from_block(block_body: str) -> dict[str, str]:
    extracted: dict[str, str] = {}
    current_field: str | None = None
    for raw_line in block_body.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("【") and line.endswith("】"):
            break
        matched_field = False
        for field_name, prefix in _PROFILE_FIELD_PREFIXES:
            if line.startswith(prefix):
                value = line[len(prefix):].strip()
                if field_name not in extracted and value:
                    extracted[field_name] = value
                current_field = field_name
                matched_field = True
                break
        if matched_field:
            continue
        if any(line.startswith(prefix) for prefix in _ALL_FIELD_PREFIXES):
            current_field = None
            continue
        if current_field is not None and current_field in extracted:
            extracted[current_field] = extracted[current_field] + " " + line
    return extracted


def extract_profile_fields_from_prepared(prepared: Mapping[str, Any]) -> dict[str, str] | None:
    """Fallback parser for V2's own sealed ``【当前私聊关系资料】`` block.

    Only consulted when live structured capture from ``application`` is
    unavailable. Strictly gated by ``context_sections`` when present so quoted
    user text in other sections can never spoof relationship authority.
    """
    sections = _context_sections(prepared)
    if "context_sections" in prepared and "relationship_profile" not in sections:
        return None

    blocks = prepared.get("prompt_context_blocks")
    if isinstance(blocks, (tuple, list)):
        header_prefix = _PROFILE_SECTION_HEADER + "\n"
        for item in blocks:
            if not isinstance(item, Mapping):
                continue
            text = item.get("text")
            if isinstance(text, str) and text.lstrip().startswith(header_prefix):
                body = text.lstrip()[len(header_prefix):]
                fields = _extract_profile_fields_from_block(body)
                return fields or None
        return None

    for key in ("prompt_context_instruction", "prompt_instruction"):
        text = prepared.get(key)
        if not isinstance(text, str) or _PROFILE_SECTION_HEADER not in text:
            continue
        match = _PROFILE_HEADER_RE.search(text)
        if match is None:
            continue
        rest = text[match.end():]
        next_section = rest.find("\n\n【")
        body = rest[:next_section] if next_section != -1 else rest
        fields = _extract_profile_fields_from_block(body)
        if fields:
            return fields
    return None


def read_v2_relationship_profile_fields(
    application: Any,
    context: Any,
    *,
    at: Any = None,
) -> tuple[bool, dict[str, Any] | None]:
    """Read structured V2 ``relationship.profile`` fields from the live owner.

    Returns ``(live_available, fields)`` so callers distinguish a confirmed empty
    live profile ``(True, None)`` from an unavailable owner ``(False, None)``.
    """
    messages = getattr(application, "messages", None)
    owner = getattr(messages, "relationship_profile_context", None)
    capture = getattr(owner, "capture", None)
    if not callable(capture) or not isinstance(context, TaskContext):
        return False, None
    try:
        snapshot = capture(context, at)
    except Exception as error:
        logger.warning(
            "[CompanionV2] 关系档案权威读取降级 error_type=%s",
            type(error).__name__,
        )
        return False, None
    if snapshot is None:
        return True, None
    fields = snapshot.get("fields") if isinstance(snapshot, Mapping) else None
    if isinstance(fields, Mapping):
        return True, dict(fields)
    return True, None


def build_v2_relationship_authority(
    prepared: Any,
    *,
    profile_fields: Mapping[str, Any] | None = None,
    allow_prepared_fallback: bool = True,
) -> V2RelationshipAuthority | None:
    """Build bounded V2 relationship authority, or ``None`` when inactive."""
    if not is_private_relationship_context(prepared):
        return None

    sections = _context_sections(prepared)
    has_relationship_memory = "relationship" in sections

    if isinstance(profile_fields, Mapping):
        fields: Mapping[str, Any] = profile_fields
    elif allow_prepared_fallback:
        fields = extract_profile_fields_from_prepared(prepared) or {}
    else:
        fields = {}

    preferred_address = _clean_text(fields.get("default_nickname"), PREFERRED_ADDRESS_MAX_CHARS)
    role_relation = _clean_text(fields.get("role_relation"), ROLE_RELATION_MAX_CHARS)
    has_interaction_guide = bool(_clean_text(fields.get("interaction"), 1))
    has_relationship_profile = bool(preferred_address or role_relation or has_interaction_guide)

    if not (has_relationship_profile or has_relationship_memory):
        return None

    preferred_address_locked = bool(preferred_address or role_relation)
    return V2RelationshipAuthority(
        preferred_address=preferred_address,
        preferred_address_locked=preferred_address_locked,
        role_relation=role_relation,
        has_interaction_guide=has_interaction_guide,
        has_relationship_profile=has_relationship_profile,
        has_relationship_memory=has_relationship_memory,
    )


def _safe_setattr(target: Any, name: str, value: Any) -> bool:
    try:
        setattr(target, name, value)
        return True
    except (AttributeError, TypeError):
        return False


def _safe_delattr(target: Any, name: str) -> None:
    if not hasattr(target, name):
        return
    try:
        delattr(target, name)
    except (AttributeError, TypeError):
        pass


def _clear_v2_markers(target: Any) -> None:
    if target is None:
        return
    if getattr(target, _V2_MARKER_OWNED_ATTR, False) is True:
        _safe_delattr(target, _PREFERRED_ADDRESS_ATTR)
        _safe_delattr(target, _PREFERRED_ADDRESS_LOCKED_ATTR)
        _safe_delattr(target, _V2_MARKER_OWNED_ATTR)

    existing = getattr(target, _CONTEXT_ATTR, None)
    if isinstance(existing, Mapping):
        projection = existing.get(_PROJECTION_KEY)
        if (
            isinstance(projection, Mapping)
            and projection.get("authority") == V2_RELATIONSHIP_PROJECTION_AUTHORITY
        ):
            remaining = {key: value for key, value in existing.items() if key != _PROJECTION_KEY}
            if remaining:
                _safe_setattr(target, _CONTEXT_ATTR, remaining)
                _safe_delattr(target, _V2_CONTEXT_CREATED_ATTR)
            elif getattr(target, _V2_CONTEXT_CREATED_ATTR, False) is True:
                _safe_delattr(target, _CONTEXT_ATTR)
                _safe_delattr(target, _V2_CONTEXT_CREATED_ATTR)
            else:
                _safe_setattr(target, _CONTEXT_ATTR, remaining)


def _apply_to_target(target: Any, authority: V2RelationshipAuthority) -> None:
    if target is None:
        return
    owned_before = getattr(target, _V2_MARKER_OWNED_ATTR, False) is True
    wrote_address_marker = False

    if authority.preferred_address:
        wrote_address_marker = _safe_setattr(target, _PREFERRED_ADDRESS_ATTR, authority.preferred_address) or wrote_address_marker
    elif owned_before:
        _safe_delattr(target, _PREFERRED_ADDRESS_ATTR)

    if authority.preferred_address_locked:
        wrote_address_marker = _safe_setattr(target, _PREFERRED_ADDRESS_LOCKED_ATTR, True) or wrote_address_marker
    elif owned_before:
        _safe_delattr(target, _PREFERRED_ADDRESS_LOCKED_ATTR)

    if wrote_address_marker:
        _safe_setattr(target, _V2_MARKER_OWNED_ATTR, True)
    elif owned_before:
        _safe_delattr(target, _V2_MARKER_OWNED_ATTR)

    existing = getattr(target, _CONTEXT_ATTR, None)
    if existing is None:
        if _safe_setattr(target, _CONTEXT_ATTR, {_PROJECTION_KEY: authority.to_projection()}):
            _safe_setattr(target, _V2_CONTEXT_CREATED_ATTR, True)
    elif isinstance(existing, Mapping):
        merged = dict(existing)
        merged[_PROJECTION_KEY] = authority.to_projection()
        _safe_setattr(target, _CONTEXT_ATTR, merged)


def apply_v2_relationship_authority(
    event: Any,
    req: Any,
    authority: V2RelationshipAuthority | None,
) -> bool:
    """Attach (or clear stale V2-owned) relationship authority markers on event and req."""
    if authority is None:
        _clear_v2_markers(event)
        _clear_v2_markers(req)
        return False
    _apply_to_target(event, authority)
    _apply_to_target(req, authority)
    return True


def attach_v2_relationship_authority(
    event: Any,
    req: Any,
    prepared: Any,
    *,
    profile_fields: Mapping[str, Any] | None = None,
    allow_prepared_fallback: bool = True,
) -> bool:
    """Build and attach V2 relationship authority markers synchronously."""
    authority = build_v2_relationship_authority(
        prepared,
        profile_fields=profile_fields,
        allow_prepared_fallback=allow_prepared_fallback,
    )
    return apply_v2_relationship_authority(event, req, authority)


async def prefetch_v2_relationship_authority_io(
    prepared: Any,
    *,
    application: Any = None,
    now: Callable[[], Any] | None = None,
    cache: Mapping[str, Any] | None = None,
) -> tuple[bool, dict[str, Any] | None] | None:
    """Read V2 relationship profile fields off-loop without mutating event, req, or cache."""
    if not is_private_relationship_context(prepared):
        return None
    context = prepared["context"]
    cache_key = (id(prepared), prepared.get("turn_id"), prepared.get("event_id"), context.key)
    if isinstance(cache, Mapping) and cache.get(_CACHE_KEY_FIELD) == cache_key and _CACHE_VALUE_FIELD in cache:
        return None
    sections = _context_sections(prepared)
    should_read_profile = "relationship_profile" in sections or "context_sections" not in prepared
    if not should_read_profile or application is None:
        return None
    prewarm_rel = prepared.get("_prewarm_relationship_profile")
    if isinstance(prewarm_rel, Mapping) and prewarm_rel.get("context_key") == context.key:
        return None
    messages = getattr(application, "messages", None)
    owner = getattr(messages, "relationship_profile_context", None)
    if not callable(getattr(owner, "capture", None)):
        return None
    observed_at = now() if callable(now) else None
    return await asyncio.to_thread(
        read_v2_relationship_profile_fields,
        application,
        context,
        at=observed_at,
    )


async def attach_v2_relationship_authority_async(
    event: Any,
    req: Any,
    prepared: Any,
    *,
    application: Any = None,
    now: Callable[[], Any] | None = None,
    cache: dict[str, Any] | None = None,
    prefetched_profile: tuple[bool, dict[str, Any] | None] | None = None,
) -> bool:
    """Resolve V2 private relationship authority off-loop and stamp event and req."""
    if not is_private_relationship_context(prepared):
        return apply_v2_relationship_authority(event, req, None)

    context = prepared["context"]
    cache_key = (id(prepared), prepared.get("turn_id"), prepared.get("event_id"), context.key)
    if isinstance(cache, dict) and cache.get(_CACHE_KEY_FIELD) == cache_key and _CACHE_VALUE_FIELD in cache:
        return apply_v2_relationship_authority(event, req, cache[_CACHE_VALUE_FIELD])

    sections = _context_sections(prepared)
    should_read_profile = "relationship_profile" in sections or "context_sections" not in prepared
    live_available = False
    profile_fields: dict[str, Any] | None = None

    if prefetched_profile is not None:
        live_available, profile_fields = prefetched_profile
    elif should_read_profile and application is not None:
        prewarm_rel = prepared.get("_prewarm_relationship_profile")
        if (
            isinstance(prewarm_rel, Mapping)
            and prewarm_rel.get("context_key") == context.key
        ):
            live_available = bool(prewarm_rel.get("live"))
            raw_fields = prewarm_rel.get("fields")
            profile_fields = dict(raw_fields) if isinstance(raw_fields, Mapping) else None
        else:
            messages = getattr(application, "messages", None)
            owner = getattr(messages, "relationship_profile_context", None)
            if callable(getattr(owner, "capture", None)):
                observed_at = now() if callable(now) else None
                live_available, profile_fields = await asyncio.to_thread(
                    read_v2_relationship_profile_fields,
                    application,
                    context,
                    at=observed_at,
                )

    authority = build_v2_relationship_authority(
        prepared,
        profile_fields=profile_fields,
        allow_prepared_fallback=not live_available,
    )
    if isinstance(cache, dict):
        cache[_CACHE_KEY_FIELD] = cache_key
        cache[_CACHE_VALUE_FIELD] = authority
    return apply_v2_relationship_authority(event, req, authority)


__all__ = [
    "PREFERRED_ADDRESS_MAX_CHARS",
    "ROLE_RELATION_MAX_CHARS",
    "V2RelationshipAuthority",
    "prefetch_v2_relationship_authority_io",
    "V2_RELATIONSHIP_PROJECTION_AUTHORITY",
    "V2_RELATIONSHIP_PROJECTION_SCHEMA",
    "V2_RELATIONSHIP_PROJECTION_VERSION",
    "apply_v2_relationship_authority",
    "attach_v2_relationship_authority",
    "attach_v2_relationship_authority_async",
    "build_v2_relationship_authority",
    "extract_profile_fields_from_prepared",
    "is_private_relationship_context",
    "read_v2_relationship_profile_fields",
]
