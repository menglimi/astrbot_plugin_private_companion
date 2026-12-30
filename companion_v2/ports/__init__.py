"""Pure domain port protocols decoupling companion_v2 from concrete chat hosts."""

from .self_profile import (
    AVATAR_SOURCE_KINDS,
    SELF_PROFILE_ACTIONS,
    SelfProfileCapabilities,
    SelfProfileChangeRecord,
    SelfProfileLedger,
    SelfProfilePolicy,
    SelfProfilePort,
    SelfProfileResult,
    SelfProfileService,
)

__all__ = [
    "AVATAR_SOURCE_KINDS",
    "SELF_PROFILE_ACTIONS",
    "SelfProfileCapabilities",
    "SelfProfileChangeRecord",
    "SelfProfileLedger",
    "SelfProfilePolicy",
    "SelfProfilePort",
    "SelfProfileResult",
    "SelfProfileService",
]
