"""Read the effective system prompt overrides for one conversation."""

from __future__ import annotations

import logging

from .catalog import ENTRY_BY_KEY, FIELD_DEFAULTS
from .configuration import (
    GROUP, RoleSystemPromptConfigurationOwner, configuration_fields, target_for,
)

logger = logging.getLogger(__name__)


PROMPT_STATE_INHERIT = "inherit_default"
PROMPT_STATE_CUSTOM = "custom_text"
PROMPT_STATE_DISABLED = "disabled"
DISABLED_SENTINEL = "__DISABLED__"


def resolve_prompt_state(key: str, raw_value: object) -> tuple[str, str]:
    """Resolve one system prompt slot into tri-state ``(state, effective_text)``.

    Locked format/safety entries (``can_disable=False``) NEVER disable on empty
    or sentinel input and safely inherit their built-in default.
    """
    entry = ENTRY_BY_KEY[key]
    default_text = FIELD_DEFAULTS[key]
    if not isinstance(raw_value, str):
        return PROMPT_STATE_INHERIT, default_text
    cleaned = raw_value.strip()
    if cleaned == "" or cleaned == DISABLED_SENTINEL:
        if entry.can_disable:
            return PROMPT_STATE_DISABLED, ""
        return PROMPT_STATE_INHERIT, default_text
    if cleaned == default_text.strip():
        return PROMPT_STATE_INHERIT, default_text
    return PROMPT_STATE_CUSTOM, cleaned


class SystemPromptContext:
    def __init__(self, runtime):
        self.runtime = runtime
        self.owner = RoleSystemPromptConfigurationOwner(runtime)
        self.fields = configuration_fields()

    def read(self, context):
        snapshot = self.owner.read(target_for(context), self.fields)
        prefix = GROUP + "."
        return {
            field.field_id.removeprefix(prefix): snapshot.fields[field.field_id].value
            for field in self.fields
        }

    def prompt_states(self, context) -> dict[str, tuple[str, str]]:
        """Return ``{key: (state, effective_text)}`` across all declared prompt entries."""
        try:
            values = self.read(context)
        except Exception as error:
            logger.warning("[CompanionV2] 系统提示词状态读取降级 error_type=%s", type(error).__name__)
            return {key: (PROMPT_STATE_INHERIT, default) for key, default in FIELD_DEFAULTS.items()}
        return {key: resolve_prompt_state(key, values.get(key)) for key in ENTRY_BY_KEY}

    def disabled_keys(self, context) -> frozenset[str]:
        """Return the set of removable prompt keys explicitly disabled for this role."""
        return frozenset(
            key for key, (state, _text) in self.prompt_states(context).items()
            if state == PROMPT_STATE_DISABLED
        )

    def overrides(self, context):
        """Return replacements, including empty text for an optional disabled block."""
        states = self.prompt_states(context)
        result = {}
        for key, (state, text) in states.items():
            if state == PROMPT_STATE_CUSTOM:
                result[key] = text
            elif state == PROMPT_STATE_DISABLED:
                result[key] = ""
        return result

    def compose(self, context, key: str) -> str:
        """Return Zone 1 (role override or default) paired with tamper-proof Zone 2 protocol."""
        from .dual_zone import compose_dual_zone_prompt

        states = self.prompt_states(context)
        state, text = states[key]
        if state == PROMPT_STATE_DISABLED:
            return compose_dual_zone_prompt(key, "", disabled=True)
        if state == PROMPT_STATE_CUSTOM:
            return compose_dual_zone_prompt(key, text, disabled=False)
        return compose_dual_zone_prompt(key, None, disabled=False)
