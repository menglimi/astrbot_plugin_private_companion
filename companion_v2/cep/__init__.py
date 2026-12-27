"""Pure-domain Companion Extension Protocol (CEP v2.5) core package.

Standalone-ready by construction: zero ``astrbot`` or ``astrbot_host`` imports.
"""

from .contracts import (
    ALLOWED_CONTRIBUTION_SLOTS,
    ALLOWED_DIAGNOSTIC_STATUSES,
    ALLOWED_FIELD_TYPES,
    CEP_PROTOCOL_TAG,
    CEP_PROTOCOL_VERSION,
    CONTRIBUTION_ITEM_SCHEMA_VERSION,
    CONTRIBUTION_PATCH_SCHEMA_VERSION,
    CONTRIBUTIONS_SCHEMA_VERSION,
    DIAGNOSTICS_SCHEMA_VERSION,
    MANIFEST_SCHEMA_VERSION,
    MOUNTED_CONTRIBUTION_SLOTS,
    RESERVED_CONTRIBUTION_SLOTS,
    CepContributionRegistry,
    ContributionFieldSpec,
    ExtensionDiagnosticRecord,
    SettingsContributionSpec,
    is_forbidden_setting_key,
    redact_mapping,
    sanitize_text,
)
from .events import (
    ACTIVITY_EVENT_SCHEMA_VERSION,
    ACTIVITY_INTERACTION_TOPIC,
    ALLOWED_ACTIVITY_DOMAINS,
    ALLOWED_ACTIVITY_PHASES,
    ActivityEventBus,
    ActivityInteractionEvent,
    CompanionActivityConsumer,
)

__all__ = [
    "ACTIVITY_EVENT_SCHEMA_VERSION",
    "ACTIVITY_INTERACTION_TOPIC",
    "ALLOWED_ACTIVITY_DOMAINS",
    "ALLOWED_ACTIVITY_PHASES",
    "ALLOWED_CONTRIBUTION_SLOTS",
    "ALLOWED_DIAGNOSTIC_STATUSES",
    "ALLOWED_FIELD_TYPES",
    "ActivityEventBus",
    "ActivityInteractionEvent",
    "CEP_PROTOCOL_TAG",
    "CEP_PROTOCOL_VERSION",
    "CONTRIBUTION_ITEM_SCHEMA_VERSION",
    "CONTRIBUTION_PATCH_SCHEMA_VERSION",
    "CONTRIBUTIONS_SCHEMA_VERSION",
    "CepContributionRegistry",
    "CompanionActivityConsumer",
    "ContributionFieldSpec",
    "DIAGNOSTICS_SCHEMA_VERSION",
    "ExtensionDiagnosticRecord",
    "MANIFEST_SCHEMA_VERSION",
    "MOUNTED_CONTRIBUTION_SLOTS",
    "RESERVED_CONTRIBUTION_SLOTS",
    "SettingsContributionSpec",
    "is_forbidden_setting_key",
    "redact_mapping",
    "sanitize_text",
]
