"""Pure-domain single source of truth for group capability resolution.

Unifies whitelisted groups (explicit target or account wildcard ``*``) and
admin-triggered non-whitelisted groups behind one immutable
:class:`GroupCapabilityDecision` so inbound prompt injection, self-hosted
context/vision intake, and outbound streaming/voice/split handling always obey
the exact same contract.

Zero ``astrbot`` or ``astrbot_host`` imports.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class GroupRouteOrigin(str, Enum):
    EXPLICIT = "explicit"
    WILDCARD = "wildcard"
    ADMIN_BYPASS = "admin_bypass"
    UNMANAGED = "unmanaged"


class NonWhitelistedGroupPolicy(str, Enum):
    OFF = "off"
    ADMIN_SPLIT_VOICE = "admin_split_voice"
    ADMIN_FULL_COMPANION = "admin_full_companion"


class NonWhitelistedAdminScope(str, Enum):
    ASTRBOT_ADMIN_OR_CORE = "astrbot_admin_or_core"
    CORE_ONLY = "core_only"


class NonWhitelistedMemoryMode(str, Enum):
    READ_ONLY_ISOLATED = "read_only_isolated"
    FOLLOW_MEMORY_PLUGIN = "follow_memory_plugin"


def parse_non_whitelisted_policy(
    value: NonWhitelistedGroupPolicy | str | None,
) -> NonWhitelistedGroupPolicy:
    if isinstance(value, NonWhitelistedGroupPolicy):
        return value
    if isinstance(value, str):
        normalized = value.strip().lower()
        for member in NonWhitelistedGroupPolicy:
            if member.value == normalized:
                return member
    return NonWhitelistedGroupPolicy.OFF


def parse_non_whitelisted_admin_scope(
    value: NonWhitelistedAdminScope | str | None,
) -> NonWhitelistedAdminScope:
    if isinstance(value, NonWhitelistedAdminScope):
        return value
    if isinstance(value, str):
        normalized = value.strip().lower()
        for member in NonWhitelistedAdminScope:
            if member.value == normalized:
                return member
    return NonWhitelistedAdminScope.ASTRBOT_ADMIN_OR_CORE


def parse_non_whitelisted_memory_mode(
    value: NonWhitelistedMemoryMode | str | None,
) -> NonWhitelistedMemoryMode:
    if isinstance(value, NonWhitelistedMemoryMode):
        return value
    if isinstance(value, str):
        normalized = value.strip().lower()
        for member in NonWhitelistedMemoryMode:
            if member.value == normalized:
                return member
    return NonWhitelistedMemoryMode.READ_ONLY_ISOLATED


@dataclass(frozen=True)
class GroupScopeInput:
    """Normalized host facts for resolving one inbound group turn."""

    configured_origin: GroupRouteOrigin
    account_registered: bool
    persona_mapped: bool
    is_astrbot_admin: bool
    is_core_subject: bool
    explicitly_triggered: bool
    policy: NonWhitelistedGroupPolicy = NonWhitelistedGroupPolicy.OFF
    admin_scope: NonWhitelistedAdminScope = NonWhitelistedAdminScope.ASTRBOT_ADMIN_OR_CORE
    memory_mode: NonWhitelistedMemoryMode = NonWhitelistedMemoryMode.READ_ONLY_ISOLATED


@dataclass(frozen=True)
class GroupCapabilityDecision:
    """Frozen per-turn capability contract consumed identically by inbound and outbound hooks.

    Enforcement map:
    - Direct runtime checks: ``claim_turn``, ``lightweight_presentation_only``,
      ``allow_companion_prompt_and_tools``, ``allow_reactions_and_stickers``,
      ``allow_admin_turn_self_hosted_context``, ``allow_passive_lurking_ingest``,
      ``allow_unsolicited_admission``, ``allow_group_repeat``,
      ``allow_group_pokes_and_proactive``, ``persist_in_group_directory``,
      ``non_whitelisted_memory_mode``.
    - Admission-boundary enforced (never entered when ``claim_turn=False`` or
      ``lightweight_presentation_only=True``): ``allow_turn_vision_and_forwards``,
      ``allow_expression_style``, ``allow_eager_background_vision``; and
      ``enforce_protocol_floor`` is always enforced unconditionally on every group turn.
    """

    origin: GroupRouteOrigin
    claim_turn: bool
    lightweight_presentation_only: bool
    # --- Active turn reply capabilities ---
    allow_segmentation: bool
    allow_voice: bool
    allow_companion_prompt_and_tools: bool
    allow_turn_vision_and_forwards: bool
    allow_reactions_and_stickers: bool
    allow_expression_style: bool
    allow_admin_turn_self_hosted_context: bool
    # --- Public-group background / autonomous safety guardrails ---
    allow_passive_lurking_ingest: bool
    allow_eager_background_vision: bool
    allow_unsolicited_admission: bool
    allow_group_repeat: bool
    allow_group_pokes_and_proactive: bool
    persist_in_group_directory: bool
    # --- Soft memory plugin hint & unconditional protocol floor ---
    non_whitelisted_memory_mode: NonWhitelistedMemoryMode = NonWhitelistedMemoryMode.READ_ONLY_ISOLATED
    enforce_protocol_floor: bool = True

    @property
    def is_whitelisted(self) -> bool:
        return self.origin in (GroupRouteOrigin.EXPLICIT, GroupRouteOrigin.WILDCARD)

    @property
    def is_admin_bypass(self) -> bool:
        return self.origin is GroupRouteOrigin.ADMIN_BYPASS


def resolve_group_capability_decision(scope_input: GroupScopeInput) -> GroupCapabilityDecision:
    """Resolve the single immutable :class:`GroupCapabilityDecision` for one group turn."""
    policy = parse_non_whitelisted_policy(scope_input.policy)
    admin_scope = parse_non_whitelisted_admin_scope(scope_input.admin_scope)
    memory_mode = parse_non_whitelisted_memory_mode(scope_input.memory_mode)

    if scope_input.configured_origin in (GroupRouteOrigin.EXPLICIT, GroupRouteOrigin.WILDCARD):
        return GroupCapabilityDecision(
            origin=scope_input.configured_origin,
            claim_turn=True,
            lightweight_presentation_only=False,
            allow_segmentation=True,
            allow_voice=True,
            allow_companion_prompt_and_tools=True,
            allow_turn_vision_and_forwards=True,
            allow_reactions_and_stickers=True,
            allow_expression_style=True,
            allow_admin_turn_self_hosted_context=True,
            allow_passive_lurking_ingest=True,
            allow_eager_background_vision=True,
            allow_unsolicited_admission=True,
            allow_group_repeat=True,
            allow_group_pokes_and_proactive=True,
            persist_in_group_directory=True,
            non_whitelisted_memory_mode=memory_mode,
            enforce_protocol_floor=True,
        )

    if admin_scope is NonWhitelistedAdminScope.CORE_ONLY:
        admin_eligible = bool(scope_input.is_core_subject)
    else:
        admin_eligible = bool(scope_input.is_astrbot_admin or scope_input.is_core_subject)

    can_bypass = (
        policy is not NonWhitelistedGroupPolicy.OFF
        and bool(scope_input.account_registered)
        and bool(scope_input.persona_mapped)
        and admin_eligible
        and bool(scope_input.explicitly_triggered)
    )

    if not can_bypass:
        return GroupCapabilityDecision(
            origin=GroupRouteOrigin.UNMANAGED,
            claim_turn=False,
            lightweight_presentation_only=False,
            allow_segmentation=False,
            allow_voice=False,
            allow_companion_prompt_and_tools=False,
            allow_turn_vision_and_forwards=False,
            allow_reactions_and_stickers=False,
            allow_expression_style=False,
            allow_admin_turn_self_hosted_context=False,
            allow_passive_lurking_ingest=False,
            allow_eager_background_vision=False,
            allow_unsolicited_admission=False,
            allow_group_repeat=False,
            allow_group_pokes_and_proactive=False,
            persist_in_group_directory=False,
            non_whitelisted_memory_mode=memory_mode,
            enforce_protocol_floor=True,
        )

    if policy is NonWhitelistedGroupPolicy.ADMIN_SPLIT_VOICE:
        return GroupCapabilityDecision(
            origin=GroupRouteOrigin.ADMIN_BYPASS,
            claim_turn=True,
            lightweight_presentation_only=True,
            allow_segmentation=True,
            allow_voice=True,
            allow_companion_prompt_and_tools=False,
            allow_turn_vision_and_forwards=False,
            allow_reactions_and_stickers=False,
            allow_expression_style=False,
            allow_admin_turn_self_hosted_context=False,
            allow_passive_lurking_ingest=False,
            allow_eager_background_vision=False,
            allow_unsolicited_admission=False,
            allow_group_repeat=False,
            allow_group_pokes_and_proactive=False,
            persist_in_group_directory=False,
            non_whitelisted_memory_mode=memory_mode,
            enforce_protocol_floor=True,
        )

    # NonWhitelistedGroupPolicy.ADMIN_FULL_COMPANION:
    # Full active-turn companion experience with all 6 public-group guardrails locked False.
    return GroupCapabilityDecision(
        origin=GroupRouteOrigin.ADMIN_BYPASS,
        claim_turn=True,
        lightweight_presentation_only=False,
        allow_segmentation=True,
        allow_voice=True,
        allow_companion_prompt_and_tools=True,
        allow_turn_vision_and_forwards=True,
        allow_reactions_and_stickers=True,
        allow_expression_style=True,
        allow_admin_turn_self_hosted_context=True,
        allow_passive_lurking_ingest=False,
        allow_eager_background_vision=False,
        allow_unsolicited_admission=False,
        allow_group_repeat=False,
        allow_group_pokes_and_proactive=False,
        persist_in_group_directory=False,
        non_whitelisted_memory_mode=memory_mode,
        enforce_protocol_floor=True,
    )


__all__ = [
    "GroupCapabilityDecision",
    "GroupRouteOrigin",
    "GroupScopeInput",
    "NonWhitelistedAdminScope",
    "NonWhitelistedGroupPolicy",
    "NonWhitelistedMemoryMode",
    "parse_non_whitelisted_admin_scope",
    "parse_non_whitelisted_memory_mode",
    "parse_non_whitelisted_policy",
    "resolve_group_capability_decision",
]
