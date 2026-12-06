"""3-tier evidence classification for proactive contact materials.

Pure domain module (zero AstrBot imports).

Separates proactive evidence into three explicit epistemic tiers so prompts and
persona judges protect confirmed facts without chilling warm casual check-ins:
- ``[确定发生]``: verified dialogues, execution receipts, and live observations.
- ``[计划中]``: schedules, appointments, creative works, outfits, and dreams.
- ``[可顺口猜问]``: soft context cues where friendly everyday check-ins are fine.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any


EVIDENCE_TIER_CONFIRMED = "[确定发生]"
EVIDENCE_TIER_PLANNED = "[计划中]"
EVIDENCE_TIER_CASUAL = "[可顺口猜问]"

_PLANNED_OWNERS = frozenset({
    "agenda.calendar",
    "proactive.calendar",
    "proactive.reminder",
    "proactive.date",
    "proactive.journal",
    "proactive.outfit",
})
_CONFIRMED_OWNERS = frozenset({
    "conversation.host_input",
    "conversation.message",
    "role.journal",
    "proactive.activity",
    "proactive.growth",
    "proactive.weather",
    "proactive.weather_change",
    "proactive.official_alert",
    "proactive.service_balance",
    "proactive.news",
    "proactive.screen",
    "reality.location",
    "proactive.reminiscence",
})


def classify_evidence_tier(owner: str, payload: Mapping[str, Any] | None = None) -> str:
    """Classify one proactive evidence source into the 3-tier evidence vocabulary."""
    if isinstance(payload, Mapping):
        event_kind = str(payload.get("event") or payload.get("kind") or "").lower()
        if any(token in event_kind for token in ("plan", "schedule", "dream", "appointment", "upcoming")):
            return EVIDENCE_TIER_PLANNED
        if payload.get("basis") in ("planned", "dream"):
            return EVIDENCE_TIER_PLANNED
    if owner in _PLANNED_OWNERS:
        return EVIDENCE_TIER_PLANNED
    if owner in _CONFIRMED_OWNERS:
        return EVIDENCE_TIER_CONFIRMED
    return EVIDENCE_TIER_CASUAL
