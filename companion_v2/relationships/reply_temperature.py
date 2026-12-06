"""4-tier ReplyTemperature projection for trailing ephemeral user-side hints.

Pure domain module (zero AstrBot imports). Composes:
1. Per-(role, user) ``InteractionDynamics`` (already decayed to current time),
2. Shared role mood / energy (optional), and
3. Boundary clamps (e.g. harassment strike/cooldown or explicit ceiling)

into one of four temperature tiers (``guarded | neutral | warm | close``) and a
natural Chinese emotional undertone hint strictly bounded to ``<= 80`` characters.

KV-Cache Invariant:
* ``neutral`` or disabled projections return ``hint == ""`` (0 extra characters).
* Non-empty hints are intended ONLY for trailing ephemeral
  ``extra_user_content_parts`` (NEVER ``system_prompt``), keeping ``system_hash``
  100% byte-invariant across turns.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from .affect_dynamics import (
    ACTIVE_NEGATIVE_THRESHOLD,
    InteractionDynamics,
    project_relationship_milestone,
)


TIERS: tuple[str, ...] = ("guarded", "neutral", "warm", "close")
TIER_ORDER: dict[str, int] = {name: index for index, name in enumerate(TIERS)}
TIER_LABELS_ZH: dict[str, str] = {
    "guarded": "谨慎收着",
    "neutral": "平稳自然",
    "warm": "温和亲近",
    "close": "依恋亲昵",
}

REPLY_TEMPERATURE_PREFIX = "【本轮情绪底色】"
MAX_HINT_CHARS = 80


@dataclass(frozen=True)
class BoundaryClamp:
    """Optional safety or comfort ceiling capping the projected reply temperature."""

    max_tier: str = "close"
    harassment_active: bool = False
    cooldown_active: bool = False
    forced_guarded: bool = False

    def __post_init__(self) -> None:
        if self.max_tier not in TIER_ORDER:
            raise ValueError(f"unsupported max_tier: {self.max_tier!r}")
        if any(type(flag) is not bool for flag in (self.harassment_active, self.cooldown_active, self.forced_guarded)):
            raise ValueError("boundary clamp flags must be boolean")


@dataclass(frozen=True)
class ReplyTemperatureProjection:
    """Result of projecting dynamics + role mood/energy + boundary clamps."""

    tier: str
    hint: str
    affect_label: str
    boundary_clamped: bool = False
    mood_influence: str = "none"
    energy_influence: str = "none"
    milestone_stage: str | None = None

    def __post_init__(self) -> None:
        if self.tier not in TIER_ORDER:
            raise ValueError(f"unsupported reply temperature tier: {self.tier!r}")
        if len(self.hint) > MAX_HINT_CHARS:
            raise ValueError(f"reply temperature hint exceeds {MAX_HINT_CHARS} characters")

    @property
    def tier_label_zh(self) -> str:
        return TIER_LABELS_ZH[self.tier]

    def to_dict(self) -> dict[str, Any]:
        return {
            "tier": self.tier,
            "tier_label": self.tier_label_zh,
            "hint": self.hint,
            "affect_label": self.affect_label,
            "boundary_clamped": self.boundary_clamped,
            "mood_influence": self.mood_influence,
            "energy_influence": self.energy_influence,
            "milestone_stage": self.milestone_stage,
        }


def _mood_signal(role_mood: Any) -> str:
    """Distill shared role mood into ``high_joy | high_distress | none``."""
    if isinstance(role_mood, Mapping):
        joy = role_mood.get("joy")
        anger = role_mood.get("anger")
        sorrow = role_mood.get("sorrow")
        fear = role_mood.get("fear")
        if all(type(v) in (int, float) for v in (joy, anger, sorrow, fear)):
            max_distress = max(anger, sorrow, fear)
            if max_distress >= 8 and joy <= 5:
                return "high_distress"
            if joy >= 8 and max_distress <= 3:
                return "high_joy"
    return "none"


def _energy_signal(role_energy: Any) -> str:
    """Distill role energy ``0..100`` into ``low | high | none``."""
    if type(role_energy) in (int, float):
        if role_energy <= 25:
            return "low"
        if role_energy >= 80:
            return "high"
    return "none"


def _truncate_hint(text: str) -> str:
    cleaned = " ".join(str(text or "").split()).strip()
    if not cleaned:
        return ""
    if len(cleaned) <= MAX_HINT_CHARS:
        return cleaned
    return cleaned[: MAX_HINT_CHARS - 1].rstrip("，,、；; ") + "。"


def render_reply_temperature_hint(
    tier: str,
    *,
    dynamics: InteractionDynamics,
    boundary_clamped: bool = False,
    mood_influence: str = "none",
    energy_influence: str = "none",
) -> str:
    """Render a crisp natural-Chinese hint <= 80 chars (empty string for neutral)."""
    if tier == "neutral":
        return ""
    if tier == "guarded":
        if boundary_clamped:
            body = "保持冷静克制与清晰边界，简短回应即可。"
        elif dynamics.hurt_level >= ACTIVE_NEGATIVE_THRESHOLD:
            if dynamics.recent_repair_turns > 0:
                body = "被哄后气消了些，嘴上还带点别扭，但语气比刚才松动了一点。"
            else:
                body = "心里还有点小委屈，语气略收着、慢半拍，若对方诚恳哄劝会慢慢软化。"
        else:
            body = "此刻略显疏离，回复简短克制，保持礼貌分寸。"
    elif tier == "warm":
        if energy_influence == "low":
            body = "氛围轻松温和，但精力偏低，语气轻柔简短、自然接话即可。"
        elif mood_influence == "high_distress":
            body = "心里虽有点闷，对对方仍保持温和自然，不必强撑热闹。"
        elif dynamics.positive_tier == "lively":
            body = "当下氛围轻快愉悦，语气温和带点笑意，自然接梗回应。"
        else:
            body = "当下氛围轻松温和，语气温润自然，可以多带一点熟稔笑意。"
    elif tier == "close":
        if energy_influence == "low":
            body = "此刻格外亲近，精力偏低，用轻柔黏一点的短句自然回应。"
        elif dynamics.positive_tier == "affectionate":
            body = "此刻格外亲近依恋，语气柔和松弛、带点自然亲昵，仍贴合本色。"
        else:
            body = "此刻很亲近放松，语气柔软亲切、带点熟稔偏爱，自然不刻意。"
    else:
        return ""
    return _truncate_hint(REPLY_TEMPERATURE_PREFIX + body)


def project_reply_temperature(
    dynamics: InteractionDynamics,
    *,
    role_mood: Any = None,
    role_energy: Any = None,
    boundary_clamp: BoundaryClamp | None = None,
    enabled: bool = True,
    include_milestone: bool = False,
) -> ReplyTemperatureProjection:
    """Project current dynamics, shared mood/energy, and boundary clamps into 4 tiers."""
    milestone = project_relationship_milestone(dynamics).stage_id if include_milestone else None
    if not enabled:
        return ReplyTemperatureProjection(
            tier="neutral",
            hint="",
            affect_label=dynamics.affect_label,
            boundary_clamped=False,
            mood_influence="none",
            energy_influence="none",
            milestone_stage=milestone,
        )

    clamp = boundary_clamp or BoundaryClamp()
    mood_sig = _mood_signal(role_mood)
    energy_sig = _energy_signal(role_energy)

    # Hard boundary clamp takes precedence over positive affect.
    if clamp.forced_guarded or clamp.harassment_active or clamp.cooldown_active:
        hint = render_reply_temperature_hint(
            "guarded",
            dynamics=dynamics,
            boundary_clamped=True,
            mood_influence=mood_sig,
            energy_influence=energy_sig,
        )
        return ReplyTemperatureProjection(
            tier="guarded",
            hint=hint,
            affect_label=dynamics.affect_label,
            boundary_clamped=True,
            mood_influence=mood_sig,
            energy_influence=energy_sig,
            milestone_stage=milestone,
        )

    # Step 1: Base tier from per-(role, user) interaction dynamics.
    if dynamics.hurt_level >= ACTIVE_NEGATIVE_THRESHOLD or dynamics.avoidant_level >= ACTIVE_NEGATIVE_THRESHOLD:
        tier = "guarded"
    elif dynamics.positive_level >= 3.25:
        tier = "close"
    elif dynamics.positive_level >= 1.25:
        tier = "warm"
    else:
        tier = "neutral"

    # Step 2: Gentle modulation from shared role mood & energy (never overrides guarded).
    if tier != "guarded":
        if tier == "close" and (energy_sig == "low" or mood_sig == "high_distress"):
            tier = "warm"
        elif tier == "neutral" and mood_sig == "high_joy" and dynamics.positive_level >= 0.85:
            tier = "warm"

    # Step 3: Enforce configured ceiling without jumping upward.
    clamped = False
    if TIER_ORDER[tier] > TIER_ORDER[clamp.max_tier]:
        tier = clamp.max_tier
        clamped = True

    hint = render_reply_temperature_hint(
        tier,
        dynamics=dynamics,
        boundary_clamped=clamped,
        mood_influence=mood_sig,
        energy_influence=energy_sig,
    )
    return ReplyTemperatureProjection(
        tier=tier,
        hint=hint,
        affect_label=dynamics.affect_label,
        boundary_clamped=clamped,
        mood_influence=mood_sig,
        energy_influence=energy_sig,
        milestone_stage=milestone,
    )


def harassment_lookup_keys(context, *, event_origin: str | None = None) -> tuple[str | None, str | None]:
    """Extract ``(sender_id, scope)`` matching ``harassment.py``'s runtime key convention."""
    if context is None:
        return None, None
    actor = getattr(context, "actor", None)
    principal = getattr(actor, "principal", None)
    subject = getattr(actor, "subject", None)
    sender_id = getattr(principal, "native_account_id", None) or getattr(subject, "subject_id", None)
    sender_str = str(sender_id) if sender_id else None

    if isinstance(event_origin, str) and event_origin.strip():
        return sender_str, event_origin.strip()
    scope_ref = getattr(context, "scope", None)
    platform = getattr(scope_ref, "platform", None)
    session_id = getattr(scope_ref, "session_id", None)
    if platform and session_id:
        return sender_str, f"{platform}:FriendMessage:{session_id}"
    return sender_str, None


def boundary_clamp_from_harassment(
    runtime,
    *,
    sender_id: str | None = None,
    scope: str | None = None,
    now_ts: float | None = None,
) -> BoundaryClamp:
    """Inspect active harassment block/cooldown entries without blocking normal chat."""
    if runtime is None or not sender_id:
        return BoundaryClamp()
    try:
        from time import time
        from . import harassment

        settings = harassment.read_settings(runtime)
        if not settings.get("enabled"):
            return BoundaryClamp()
        current_ts = time() if now_ts is None else float(now_ts)
        user_id = str(sender_id)
        entry = None
        if scope:
            entry = harassment.entry_for(runtime, str(scope), user_id, at=current_ts)
        else:
            for item in harassment.entries(runtime, at=current_ts):
                if isinstance(item, Mapping) and str(item.get("user_id") or "") == user_id:
                    entry = item
                    break
        if not isinstance(entry, Mapping):
            return BoundaryClamp()
        kind = str(entry.get("kind") or "")
        until = entry.get("until")
        is_active = (not until) or float(until) > current_ts
        if not is_active:
            return BoundaryClamp()
        harassment_active = kind == "block"
        cooldown_active = kind == "cooldown"
        if harassment_active or cooldown_active:
            return BoundaryClamp(
                max_tier="guarded",
                harassment_active=harassment_active,
                cooldown_active=cooldown_active,
                forced_guarded=True,
            )
    except Exception:
        return BoundaryClamp()
    return BoundaryClamp()


__all__ = [
    "BoundaryClamp",
    "MAX_HINT_CHARS",
    "REPLY_TEMPERATURE_PREFIX",
    "ReplyTemperatureProjection",
    "TIERS",
    "TIER_LABELS_ZH",
    "TIER_ORDER",
    "boundary_clamp_from_harassment",
    "harassment_lookup_keys",
    "project_reply_temperature",
    "render_reply_temperature_hint",
]
