"""Installation-scoped access policy for non-whitelisted groups.

Symmetric with ``companion_v2/relationships/private_access.py`` (which owns
installation defaults for unbound private accounts), this group owns the
installation-wide policy for groups not listed in ``multi_host.group_targets``.

Defaults preserve 100% backward compatibility for existing installations
(``non_whitelisted_policy = "off"``) and take effect immediately on save
without requiring plugin reload or host binding changes.

Zero ``astrbot`` or ``astrbot_host`` imports.
"""

from __future__ import annotations

from companion_v2.configuration.models import ApplyMode, ConfigLayer, ConfigTarget, ConfigurationError
from companion_v2.configuration.owners import SparseConfigurationOwner
from companion_v2.configuration.registry import FieldDefinition, ValueKind
from companion_v2.conversation.group_scope_policy import (
    NonWhitelistedAdminScope,
    NonWhitelistedGroupPolicy,
    NonWhitelistedMemoryMode,
    parse_non_whitelisted_admin_scope,
    parse_non_whitelisted_memory_mode,
    parse_non_whitelisted_policy,
)


GROUP = "group_access"
OWNER = GROUP

NON_WHITELISTED_POLICY_DEFAULT = NonWhitelistedGroupPolicy.OFF.value
NON_WHITELISTED_ADMIN_SCOPE_DEFAULT = NonWhitelistedAdminScope.ASTRBOT_ADMIN_OR_CORE.value
NON_WHITELISTED_MEMORY_MODE_DEFAULT = NonWhitelistedMemoryMode.READ_ONLY_ISOLATED.value

POLICIES = frozenset(item.value for item in NonWhitelistedGroupPolicy)
ADMIN_SCOPES = frozenset(item.value for item in NonWhitelistedAdminScope)
MEMORY_MODES = frozenset(item.value for item in NonWhitelistedMemoryMode)

DEFAULTS = {
    "non_whitelisted_policy": NON_WHITELISTED_POLICY_DEFAULT,
    "non_whitelisted_admin_scope": NON_WHITELISTED_ADMIN_SCOPE_DEFAULT,
    "non_whitelisted_memory_mode": NON_WHITELISTED_MEMORY_MODE_DEFAULT,
}


def validate(values):
    if type(values) is not dict or set(values) != set(DEFAULTS):
        raise ConfigurationError("group_access_configuration_invalid",
                                 "provide the declared non-whitelisted group access settings")
    policy = values.get("non_whitelisted_policy")
    if type(policy) is not str or policy not in POLICIES:
        raise ConfigurationError("group_access_configuration_invalid",
                                 "non_whitelisted_policy must be off, admin_split_voice, or admin_full_companion")
    admin_scope = values.get("non_whitelisted_admin_scope")
    if type(admin_scope) is not str or admin_scope not in ADMIN_SCOPES:
        raise ConfigurationError("group_access_configuration_invalid",
                                 "non_whitelisted_admin_scope must be astrbot_admin_or_core or core_only")
    memory_mode = values.get("non_whitelisted_memory_mode")
    if type(memory_mode) is not str or memory_mode not in MEMORY_MODES:
        raise ConfigurationError("group_access_configuration_invalid",
                                 "non_whitelisted_memory_mode must be read_only_isolated or follow_memory_plugin")
    return values


def configuration_fields():
    """Installation-layer fields applying immediately without restart."""
    layers = (ConfigLayer.INSTALLATION,)
    return (
        FieldDefinition(
            f"{GROUP}.non_whitelisted_policy",
            GROUP,
            GROUP,
            ValueKind.TEXT,
            NON_WHITELISTED_POLICY_DEFAULT,
            layers=layers,
            apply_mode=ApplyMode.IMMEDIATE,
            owner_id=OWNER,
        ),
        FieldDefinition(
            f"{GROUP}.non_whitelisted_admin_scope",
            GROUP,
            GROUP,
            ValueKind.TEXT,
            NON_WHITELISTED_ADMIN_SCOPE_DEFAULT,
            layers=layers,
            apply_mode=ApplyMode.IMMEDIATE,
            owner_id=OWNER,
        ),
        FieldDefinition(
            f"{GROUP}.non_whitelisted_memory_mode",
            GROUP,
            GROUP,
            ValueKind.TEXT,
            NON_WHITELISTED_MEMORY_MODE_DEFAULT,
            layers=layers,
            apply_mode=ApplyMode.IMMEDIATE,
            owner_id=OWNER,
        ),
    )


class GroupAccessConfigurationOwner(SparseConfigurationOwner):
    owner_id = OWNER

    def preview_set(self, target, fields, *, changes):
        result = super().preview_set(target, fields, changes=changes)
        validate({key.removeprefix(GROUP + "."): item.value for key, item in result.items()})
        return result

    def write(self, target, fields, *, changes, reset, expected_revision, observed_at):
        with self.store.transaction():
            result = super().write(
                target,
                fields,
                changes=changes,
                reset=reset,
                expected_revision=expected_revision,
                observed_at=observed_at,
            )
            validate({
                key.removeprefix(GROUP + "."): item.value
                for key, item in self.read(target, fields).fields.items()
            })
            return result


class GroupAccessSettings:
    """Installation-layer reader for non-whitelisted group policy."""

    def __init__(self, configuration):
        self.configuration = configuration
        self.owner = GroupAccessConfigurationOwner(configuration.runtime)
        self.definitions = configuration.registry.group(GROUP)
        self.settings = self

    def read_installation(self, installation_id: str) -> dict[str, str]:
        target = ConfigTarget(installation_id, ConfigLayer.INSTALLATION)
        store = getattr(self.configuration, "store", None) or self.configuration.runtime
        with store.read_snapshot():
            snapshot = self.owner.read(target, self.definitions)
            return {key: item.value for key, item in snapshot.fields.items()}

    def policy_for_installation(self, installation_id: str) -> dict[str, object]:
        values = self.read_installation(installation_id)
        policy = parse_non_whitelisted_policy(values.get(f"{GROUP}.non_whitelisted_policy"))
        admin_scope = parse_non_whitelisted_admin_scope(values.get(f"{GROUP}.non_whitelisted_admin_scope"))
        memory_mode = parse_non_whitelisted_memory_mode(values.get(f"{GROUP}.non_whitelisted_memory_mode"))
        return {
            "policy": policy,
            "admin_scope": admin_scope,
            "memory_mode": memory_mode,
            "non_whitelisted_policy": policy.value,
            "non_whitelisted_admin_scope": admin_scope.value,
            "non_whitelisted_memory_mode": memory_mode.value,
        }


__all__ = [
    "ADMIN_SCOPES",
    "DEFAULTS",
    "GROUP",
    "GroupAccessConfigurationOwner",
    "GroupAccessSettings",
    "MEMORY_MODES",
    "NON_WHITELISTED_ADMIN_SCOPE_DEFAULT",
    "NON_WHITELISTED_MEMORY_MODE_DEFAULT",
    "NON_WHITELISTED_POLICY_DEFAULT",
    "OWNER",
    "POLICIES",
    "configuration_fields",
    "validate",
]
