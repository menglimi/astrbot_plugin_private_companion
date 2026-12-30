"""Pure-domain dual-track physiological homeostasis engine.

Decouples benign daytime fulfillment (**Activity Engagement** ``E`` in ``0..100``,
eustress that deepens slow-wave sleep quality) from genuine stress load
(**Allostatic Strain** ``A`` in ``0..100``, distress requiring multi-source
recovery), coupled with a bimodal Borbely-SAFTE circadian rhythm, Utility AI
smooth response curves, and a unified physiological energy reservoir.

Architectural & licensing invariants:
- ZERO ``astrbot`` or ``astrbot_host`` imports (pure Python stdlib + pure
  ``companion_v2`` domain primitives).
- ZERO static natural-language wordlists: relies exclusively on structured
  enums (``activity_kind``, ``outing_kind``, ``interruptibility``, CEP v2.5
  ``domain``/``phase``, ``shared_activity_seed``, and zero-extra-call
  ``<pc_meta>.state_delta.chat_load`` piggyback).
- ZERO over-defensive chat locks.
- MIT/Apache-2.0 inspirations credited in ``THIRD_PARTY_NOTICES.md``:
  ``Arcascope/circadian`` (MIT), ``Morephine/feltstate`` (MIT),
  ``fenghua2006/emotion-engine`` (MIT), ``igiagkiozis/CrystalAI`` (MIT),
  ``zkat/big-brain`` (Apache-2.0). Published academic models (Borbely 1982,
  Hursh et al. 2004 SAFTE 24h+12h harmonic, Meijman & Mulder 1998, McEwen 1998,
  Kaplan 1995 ART, Butler & Randall 2013 Co-Regulation) are independently derived
  directly from equations; zero GPL/AGPL code is copied.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
import json
import math
import threading
from typing import Any

from companion_v2.execution.models import encode, stamp
from companion_v2.foundation.refs import normalize_utc


# ---------------------------------------------------------------------------
# Canonical structured enumerations & physical constants (zero wordlists)
# ---------------------------------------------------------------------------

CHAT_LOAD_LEVELS: frozenset[str] = frozenset({"soothing", "light", "engaged", "taxing"})
DEFAULT_CHAT_LOAD = "light"

# Canonical single-source-of-truth impulse & rate constants used by BOTH
# production RoleBodyClock timelines and evaluate_homeostasis_snapshot.
CHAT_LOAD_STRAIN_WEIGHTS: dict[str, float] = {
    "soothing": 0.0,
    "light": 0.65,
    "engaged": 1.90,
    "taxing": 4.00,
}
CHAT_LOAD_ENGAGEMENT_WEIGHTS: dict[str, float] = {
    "soothing": 1.20,
    "light": 1.10,
    "engaged": 1.80,
    "taxing": 2.10,
}
TIMELINE_CALENDAR_EFFORT_RATE = 11.5
TIMELINE_CALENDAR_ENGAGEMENT_RATE = 8.5
TIMELINE_CALENDAR_RECOVERY_RATE = 0.42
TIMELINE_READING_STRAIN_RATE = 3.5
TIMELINE_READING_ENGAGEMENT_RATE = 9.0
TIMELINE_GROUP_STRAIN_IMPULSE = 0.55
TIMELINE_GROUP_ENGAGEMENT_IMPULSE = 0.70
TIMELINE_SHARED_EFFORT_IMPULSE = 1.60
TIMELINE_SHARED_ENGAGEMENT_IMPULSE = 1.30
TIMELINE_NAP_RECOVERY_RATE = 0.55

# Borbely Two-Process time constants (hours), independent pure-Python / MIT circadian alignment.
BORBELY_WAKE_TAU_HOURS = 18.2
BORBELY_SLEEP_TAU_HOURS = 4.2

# Elastic allostatic strain relaxation (MIT emotion-engine elastic half-life).
STRAIN_BASE_DECAY_PER_HOUR = 0.07
STRAIN_ELASTICITY_BETA = 0.80
ENGAGEMENT_WAKE_DECAY_PER_HOUR = 0.025

# Multi-source bounded recovery ceilings (global boundedness & anti-spam proofs).
CO_REGULATION_TURN_DOSE = 0.04
CO_REGULATION_HOURLY_CAP = 0.18
CO_REGULATION_DAILY_CAP = 0.25
LEISURE_HOURLY_CAP = 0.25
LEISURE_DAILY_CAP = 0.30
# Continuous refresh rate (1/hour) for the cooperative hourly recovery shadow lattice.
# Instantaneous cap B_inst is calibrated via (1 - B_inst)*exp(-kappa*B_inst) == 1 - B_hourly
# so even infinite spam spread across 60 minutes never exceeds B_hourly.
_DISCRETE_RECOVERY_REFRESH_PER_HOUR = 0.25
REST_ACTIVITY_RECOVERY_CAP = 0.32
NAP_STRAIN_RELIEF_CAP = 0.30

# Dual-track sleep quality calibration.
ENGAGEMENT_BONUS_MAX = 4.0
ENGAGEMENT_BONUS_CENTER = 55.0
ENGAGEMENT_BONUS_WIDTH = 25.0
STRAIN_QUALITY_FREE_THRESHOLD = 45.0
STRAIN_QUALITY_LOWER_SLOPE = 0.32
STRAIN_QUALITY_UPPER_SLOPE = 0.18

# Backward-compatible workload_score projection weights.
WORKLOAD_ENGAGEMENT_WEIGHT = 0.30
WORKLOAD_STRAIN_WEIGHT = 0.70

# Private bubble-folding defaults (burst gap, max span, and max bubbles per burst).
DEFAULT_CHAT_BURST_WINDOW_SECONDS = 90
DEFAULT_CHAT_BURST_MAX_SPAN_SECONDS = 300
DEFAULT_CHAT_BURST_MAX_BUBBLES = 12

# Bimodal Borbely-SAFTE 24h + 12h circadian harmonic parameters (pure-Python derivation).
CIRCADIAN_24H_ACROPHASE_HOUR = 17.5
CIRCADIAN_12H_HARMONIC_AMPLITUDE = 0.50
CIRCADIAN_12H_ACROPHASE_HOUR = 9.5

# Smooth Utility AI nap propensity threshold (calibrated across the full 11:00..16:00 window).
NAP_PROPENSITY_THRESHOLD = 0.58

# Per-runtime lightweight monotonic epoch counter (avoids putting high-frequency
# runtime_metadata into body_clock _WORKLOAD_TABLES).
_HOMEOSTASIS_EPOCH_LOCK = threading.Lock()


def bump_homeostasis_epoch(runtime) -> int:
    """Increment the runtime-local homeostasis version counter on signal/seed writes."""
    if runtime is None:
        return 0
    with _HOMEOSTASIS_EPOCH_LOCK:
        next_val = int(getattr(runtime, "_homeostasis_signal_epoch", 0) or 0) + 1
        try:
            setattr(runtime, "_homeostasis_signal_epoch", next_val)
        except (AttributeError, TypeError):
            return next_val
        return next_val


def homeostasis_epoch(runtime) -> int:
    """Read the runtime-local homeostasis signal version counter."""
    if runtime is None:
        return 0
    return int(getattr(runtime, "_homeostasis_signal_epoch", 0) or 0)

# Zero-migration runtime_metadata prefixes & retention bounds.
# Effort/load signals and recovery/soothing signals are stored in separate ring
# buffers so high-frequency soothing or low-weight custom CEP spam can never
# evict prior taxing turns or high-effort shared activities.
CHAT_LOAD_META_PREFIX = "homeostasis-chat-load.v1:"
CHAT_LOAD_SOOTHING_META_PREFIX = "homeostasis-chat-soothing.v1:"
CEP_ACTIVITY_META_PREFIX = "homeostasis-cep-activity.v1:"
CEP_RECOVERY_META_PREFIX = "homeostasis-cep-recovery.v1:"
_RING_BUFFER_MAX_ITEMS = 256
_CHAT_LOAD_EFFORT_MAX_ITEMS = 1024
_CEP_EFFORT_MAX_ITEMS = 512
_SOOTHING_HOURLY_RING_CAP = 24
_CEP_RECOVERY_HOURLY_RING_CAP = 24
_RING_BUFFER_RETENTION_HOURS = 48

# Idle energy bucket fallback targets when live physiology is unavailable.
IDLE_ENERGY_BUCKET_TARGETS: dict[str, int] = {
    "morning": 70,
    "noon": 70,
    "afternoon": 66,
    "evening": 55,
    "night": 45,
    "late_night": 35,
}
IDLE_NO_UPWARD_ENERGY_PERIODS: frozenset[str] = frozenset({"evening", "night", "late_night"})


@dataclass(frozen=True)
class HomeostasisConfig:
    """Tunable parameters for the dual-track physiological homeostasis engine."""

    enabled: bool = True
    bimodal_nap_enabled: bool = True
    chat_burst_window_seconds: int = DEFAULT_CHAT_BURST_WINDOW_SECONDS
    coregulation_hourly_cap: float = CO_REGULATION_HOURLY_CAP
    coregulation_turn_dose: float = CO_REGULATION_TURN_DOSE
    leisure_hourly_cap: float = LEISURE_HOURLY_CAP
    rest_activity_cap: float = REST_ACTIVITY_RECOVERY_CAP
    nap_strain_relief_cap: float = NAP_STRAIN_RELIEF_CAP
    strain_base_decay_per_hour: float = STRAIN_BASE_DECAY_PER_HOUR
    strain_elasticity: float = STRAIN_ELASTICITY_BETA
    wake_tau_hours: float = BORBELY_WAKE_TAU_HOURS
    sleep_tau_hours: float = BORBELY_SLEEP_TAU_HOURS
    workload_engagement_weight: float = WORKLOAD_ENGAGEMENT_WEIGHT
    workload_strain_weight: float = WORKLOAD_STRAIN_WEIGHT

    @classmethod
    def from_settings(cls, settings: Mapping[str, Any] | None) -> "HomeostasisConfig":
        """Build a bounded config from role.life settings, degrading safely to defaults."""
        if not isinstance(settings, Mapping):
            return cls()
        raw_enabled = settings.get("homeostasis_enabled", True)
        enabled = raw_enabled if type(raw_enabled) is bool else True
        raw_bimodal = settings.get("homeostasis_bimodal_nap_enabled", True)
        bimodal = raw_bimodal if type(raw_bimodal) is bool else True
        raw_burst = settings.get("homeostasis_chat_burst_window_seconds", DEFAULT_CHAT_BURST_WINDOW_SECONDS)
        burst = (
            max(15, min(300, int(raw_burst)))
            if type(raw_burst) is int
            else DEFAULT_CHAT_BURST_WINDOW_SECONDS
        )
        raw_cap_pct = settings.get("homeostasis_coregulation_hourly_cap_pct", round(CO_REGULATION_HOURLY_CAP * 100))
        cap = (
            max(5, min(35, int(raw_cap_pct))) / 100.0
            if type(raw_cap_pct) is int
            else CO_REGULATION_HOURLY_CAP
        )
        return cls(
            enabled=enabled,
            bimodal_nap_enabled=bimodal,
            chat_burst_window_seconds=burst,
            coregulation_hourly_cap=cap,
        )


DEFAULT_HOMEOSTASIS_CONFIG = HomeostasisConfig()


def _finite_float(raw: Any, default: float) -> float:
    """Parse ``raw`` as a finite float (rejecting ``bool``, ``NaN``, and ``Inf``)."""
    if isinstance(raw, bool) or not isinstance(raw, (int, float)):
        return default
    val = float(raw)
    return val if math.isfinite(val) else default


def _optional_finite_float(raw: Any) -> float | None:
    """Return finite float or ``None`` (rejecting ``bool``, ``NaN``, and ``Inf``)."""
    if isinstance(raw, bool) or not isinstance(raw, (int, float)):
        return None
    val = float(raw)
    return val if math.isfinite(val) else None


def _clamp(value: float, low: float, high: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return low
    val = float(value)
    if not math.isfinite(val):
        return low
    return max(low, min(high, val))


def normalize_chat_load(raw: Any) -> str:
    """Return canonical chat_load enum ('' if absent/invalid; never guesses from prose)."""
    if not isinstance(raw, str):
        return ""
    candidate = raw.strip().lower()
    return candidate if candidate in CHAT_LOAD_LEVELS else ""


# ---------------------------------------------------------------------------
# Structured activity & mood-tide classifiers (zero wordlists)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class CalendarActivityProfile:
    """Effort, recovery, and engagement weights derived solely from structured enums."""

    effort_weight: float
    recovery_weight: float
    engagement_weight: float
    structured: bool


_EFFORT_ACTIVITY_KINDS: dict[str, tuple[float, float]] = {
    # activity_kind -> (effort_weight, engagement_weight)
    "focus": (1.00, 1.10),
    "writing": (0.85, 1.00),
    "chore": (0.75, 0.80),
}
_RESTORATIVE_ACTIVITY_KINDS: dict[str, tuple[float, float]] = {
    # activity_kind -> (recovery_weight, engagement_weight)
    "rest": (1.20, 0.15),
    "music": (1.00, 0.55),
    "leisure": (0.90, 0.65),
    "post_meal": (0.80, 0.35),
    "meal": (0.50, 0.45),
}
_ART_RESTORATIVE_OUTING_KINDS: frozenset[str] = frozenset({"walk", "cafe", "travel"})
_EFFORT_OUTING_KINDS: frozenset[str] = frozenset({"errand", "transit"})
_SOCIAL_OUTING_KINDS: frozenset[str] = frozenset({"dining", "social"})


def classify_calendar_activity(
    *,
    activity_kind: str = "",
    outing_kind: str = "",
    interruptibility: str = "",
    routine: str = "",
) -> CalendarActivityProfile:
    """Split a calendar block into effort vs. restorative vs. engagement weights."""
    kind = str(activity_kind or "").strip().lower()
    outing = str(outing_kind or "").strip().lower()
    intr = str(interruptibility or "").strip().lower()
    rout = str(routine or "").strip().lower()

    if kind == "sleep" or rout == "sleep":
        return CalendarActivityProfile(0.0, 0.0, 0.0, structured=True)
    if kind == "wake":
        return CalendarActivityProfile(0.0, 0.0, 0.20, structured=True)

    dnd_mult = 1.20 if intr == "do_not_disturb" else 1.0

    if kind in _RESTORATIVE_ACTIVITY_KINDS:
        rec, eng = _RESTORATIVE_ACTIVITY_KINDS[kind]
        return CalendarActivityProfile(0.0, rec, eng, structured=True)

    if kind in _EFFORT_ACTIVITY_KINDS:
        eff, eng = _EFFORT_ACTIVITY_KINDS[kind]
        return CalendarActivityProfile(eff * dnd_mult, 0.0, eng, structured=True)

    if kind == "reading" or rout == "reading":
        if intr in ("busy", "do_not_disturb"):
            return CalendarActivityProfile(0.55 * dnd_mult, 0.0, 0.90, structured=True)
        return CalendarActivityProfile(0.0, 0.45, 0.75, structured=True)

    if kind == "outing" or outing:
        if outing in _ART_RESTORATIVE_OUTING_KINDS:
            return CalendarActivityProfile(0.0, 1.00, 1.00, structured=True)
        if outing in _EFFORT_OUTING_KINDS:
            return CalendarActivityProfile(0.85 * dnd_mult, 0.0, 0.95, structured=True)
        if outing in _SOCIAL_OUTING_KINDS:
            return CalendarActivityProfile(0.25, 0.35, 1.00, structured=True)
        if kind == "outing":
            return CalendarActivityProfile(0.35, 0.25, 0.85, structured=True)

    # Untagged legacy calendar record: conservative effort + normal engagement.
    return CalendarActivityProfile(0.55 * dnd_mult, 0.0, 0.80, structured=False)


@dataclass(frozen=True)
class SharedActivityCredit:
    """Homeostasis contribution of one CEP v2.5 or shared-activity event."""

    engagement_credit: float
    recovery_dose: float
    effort_credit: float = 0.0


def classify_shared_activity(
    domain_or_kind: str,
    *,
    metadata: Mapping[str, Any] | None = None,
    outcome: str = "",
    mood_tone: str = "",
) -> SharedActivityCredit:
    """Map CEP v2.5 ``activity.interaction`` or ``shared_activity_seed`` to bounded credits."""
    key = str(domain_or_kind or "").strip().lower()
    meta = metadata if isinstance(metadata, Mapping) else {}
    outing = str(meta.get("outing_kind") or "").strip().lower()
    intensity = str(meta.get("intensity") or "").strip().lower()
    clean_outcome = str(outcome or "").strip().lower()
    clean_tone = str(mood_tone or "").strip().lower()

    if key == "map":
        if outing in _EFFORT_OUTING_KINDS:
            return SharedActivityCredit(engagement_credit=3.0, recovery_dose=0.0, effort_credit=2.0)
        return SharedActivityCredit(engagement_credit=4.0, recovery_dose=0.075, effort_credit=0.0)
    if key in ("music", "together_watch", "video", "together_read"):
        return SharedActivityCredit(engagement_credit=3.5, recovery_dose=0.065, effort_credit=0.0)
    if key == "together_call":
        dose = 0.06 if clean_tone != "tense" else 0.0
        eff = 2.0 if clean_tone == "tense" else 0.0
        return SharedActivityCredit(engagement_credit=4.0, recovery_dose=dose, effort_credit=eff)
    if key in ("game", "game_completed"):
        if intensity == "competitive" or clean_outcome == "loss_streak":
            return SharedActivityCredit(engagement_credit=4.0, recovery_dose=0.0, effort_credit=1.5)
        return SharedActivityCredit(engagement_credit=3.5, recovery_dose=0.055, effort_credit=0.0)
    if key == "custom":
        mode = str(meta.get("mode") or "").strip().lower()
        activity = str(meta.get("activity") or "").strip().lower()
        if mode == "work" or activity == "shared_work":
            return SharedActivityCredit(engagement_credit=3.5, recovery_dose=0.0, effort_credit=1.2)
        if mode in ("watch", "novel") or activity in ("watch_party", "shared_reading"):
            return SharedActivityCredit(engagement_credit=3.5, recovery_dose=0.065, effort_credit=0.0)
        if mode == "call" or activity == "voice_call":
            dose = 0.06 if clean_tone != "tense" else 0.0
            eff = 2.0 if clean_tone == "tense" else 0.0
            return SharedActivityCredit(engagement_credit=4.0, recovery_dose=dose, effort_credit=eff)
        if intensity == "soothing" or clean_tone == "warm":
            return SharedActivityCredit(engagement_credit=2.5, recovery_dose=0.04, effort_credit=0.0)
        return SharedActivityCredit(engagement_credit=2.0, recovery_dose=0.02, effort_credit=0.0)
    return SharedActivityCredit(engagement_credit=0.0, recovery_dose=0.0, effort_credit=0.0)


@dataclass(frozen=True)
class MoodTide:
    """Read-only emotional trajectory slope (MIT feltstate tide + emotion-engine pre-bias).

    When ``updated_at`` and ``initial_offset`` are populated, timeline integration applies
    the tide causally only for ``t >= updated_at`` via exact analytical exponential decay,
    preventing retroactive rewriting of earlier segments and guaranteeing strict pure-rest
    monotonicity.
    """

    state: str  # "rising" | "falling" | "peak" | "valley" | "steady"
    delta_net: float
    relaxation_multiplier: float  # Strictly positive [0.85, 1.25] -> preserves Lyapunov stability
    updated_at: datetime | None = None
    half_life_minutes: float = 120.0
    initial_offset: float | None = None


NEUTRAL_MOOD_TIDE = MoodTide(state="steady", delta_net=0.0, relaxation_multiplier=1.0)


def _smooth_sigmoid(x: float, steepness: float = 2.0) -> float:
    z = _clamp(-float(steepness) * float(x), -40.0, 40.0)
    return 1.0 / (1.0 + math.exp(z))


def _mood_net_valence(axes: Mapping[str, Any] | None) -> float | None:
    if not isinstance(axes, Mapping):
        return None
    try:
        joy = float(axes["joy"])
        anger = float(axes["anger"])
        sorrow = float(axes["sorrow"])
        fear = float(axes["fear"])
    except (KeyError, TypeError, ValueError):
        return None
    if not all(math.isfinite(v) for v in (joy, anger, sorrow, fear)):
        return None
    distress = (anger + sorrow + fear) / 3.0
    return joy - distress


def compute_mood_tide(
    current_axes: Mapping[str, Any] | None,
    previous_axes: Mapping[str, Any] | None = None,
    *,
    baseline: float = 6.0,
    age_minutes: float | None = None,
    half_life_minutes: float = 120.0,
    updated_at: datetime | None = None,
) -> MoodTide:
    """Compute a smooth, C1-continuous, read-only mood tide and relaxation multiplier.

    Uses smooth hyperbolic-tangent / logistic mappings with pure exponential half-life
    attenuation (no hard cliff at 240m or delta=0.6). When ``updated_at`` is supplied,
    carries ``(updated_at, half_life_minutes, initial_offset)`` for exact causal ODE
    integration across timelines.
    """
    net_cur = _mood_net_valence(current_axes)
    if net_cur is None:
        return NEUTRAL_MOOD_TIDE
    hl = max(30.0, float(half_life_minutes))
    attenuation = 1.0
    if age_minutes is not None:
        age = max(0.0, float(age_minutes))
        attenuation = 0.5 ** (age / hl)
    joy_cur = float(current_axes["joy"])
    distress_cur = (
        float(current_axes["anger"]) + float(current_axes["sorrow"]) + float(current_axes["fear"])
    ) / 3.0
    net_prev = _mood_net_valence(previous_axes)
    raw_delta = (net_cur - net_prev) if net_prev is not None else 0.0
    delta = raw_delta * attenuation

    # C1-continuous asymmetric slope bias in (-0.15, +0.25), matching slope 1/12 at 0.
    if raw_delta >= 0.0:
        alpha_slope = 0.25 * math.tanh(raw_delta / 3.0)
    else:
        alpha_slope = 0.15 * math.tanh(raw_delta / 1.8)

    # Smooth tonic peak / valley bias (zero step discontinuities).
    peak_gate = _smooth_sigmoid(joy_cur - max(8.0, float(baseline) + 1.5), 2.0) * _smooth_sigmoid(
        2.2 - distress_cur, 2.0
    )
    valley_gate = _smooth_sigmoid(distress_cur - 5.5, 2.0) * _smooth_sigmoid(3.5 - joy_cur, 2.0)
    alpha_tonic = 0.15 * peak_gate - 0.12 * valley_gate

    raw_alpha = alpha_slope + alpha_tonic
    if raw_alpha >= 0.0:
        alpha_0 = 0.25 * math.tanh(raw_alpha / 0.25)
    else:
        alpha_0 = 0.15 * math.tanh(raw_alpha / 0.15)

    alpha_now = alpha_0 * attenuation
    mult_now = _clamp(1.0 + alpha_now, 0.85, 1.25)
    norm_updated = (
        normalize_utc(updated_at, field="mood updated_at") if updated_at is not None else None
    )

    if abs(alpha_now) < 0.015:
        state = "steady"
    elif delta >= 0.6:
        state = "rising"
    elif delta <= -0.6:
        state = "falling"
    elif alpha_now > 0.0 and joy_cur >= max(7.5, float(baseline) + 1.0) and distress_cur <= 2.5:
        state = "peak"
    elif alpha_now < 0.0 and distress_cur >= 5.0 and joy_cur <= 4.0:
        state = "valley"
    elif delta > 0.15:
        state = "rising"
    elif delta < -0.15:
        state = "falling"
    else:
        state = "steady"

    return MoodTide(
        state=state,
        delta_net=round(delta, 4),
        relaxation_multiplier=round(mult_now, 4),
        updated_at=norm_updated,
        half_life_minutes=hl,
        initial_offset=round(alpha_0, 6),
    )


# ---------------------------------------------------------------------------
# Exact closed-form analytic ODE integrators (step-size invariant < 1e-12)
# ---------------------------------------------------------------------------


def elastic_relaxation_rate(
    strain: float,
    *,
    base_rate: float = STRAIN_BASE_DECAY_PER_HOUR,
    elasticity: float = STRAIN_ELASTICITY_BETA,
    extra_rate: float = 0.0,
    tide_multiplier: float = 1.0,
) -> float:
    """Instantaneous elastic homeostatic pull: higher strain decays faster to avoid stuck tails."""
    a = _clamp(strain, 0.0, 100.0)
    lam0 = max(1e-6, _finite_float(base_rate, STRAIN_BASE_DECAY_PER_HOUR))
    beta = max(0.0, _finite_float(elasticity, STRAIN_ELASTICITY_BETA))
    ext = max(0.0, _finite_float(extra_rate, 0.0))
    tide = _clamp(_finite_float(tide_multiplier, 1.0), 0.5, 1.5)
    return (lam0 * (1.0 + beta * (a / 100.0)) + ext) * tide


def evolve_strain_interval(
    strain: float,
    dt_hours: float,
    *,
    input_rate: float = 0.0,
    recovery_rate: float = 0.0,
    base_rate: float = STRAIN_BASE_DECAY_PER_HOUR,
    elasticity: float = STRAIN_ELASTICITY_BETA,
    tide_multiplier: float = 1.0,
) -> float:
    """Exact closed-form analytic Riccati/linear solution for allostatic strain on ``[0, dt]``.

    Solves ``dA/dt = u - c*A - k*A^2`` analytically where:
    - ``c = (base_rate + recovery_rate) * tide_multiplier > 0``
    - ``k = base_rate * elasticity * tide_multiplier / 100 >= 0``

    Mathematical guarantees:
    1. **Exact semigroup / step-size invariance** (error ``< 1e-12`` between 1 step
       of 6h and 360 steps of 1m) for BOTH linear (``elasticity=0``) and nonlinear
       elastic half-life (``elasticity>0``).
    2. **Global boundedness**: ``A0 in [0, 100] => A(dt) in [0, 100]``, never NaN/Inf.
    3. **Global Lyapunov stability**: ``V(A) = 0.5 * (A - A*)^2`` satisfies ``dV/dt <= 0``
       everywhere on ``[0, 100]`` with zero oscillation.
    """
    a0 = _clamp(strain, 0.0, 100.0)
    dt = max(0.0, _finite_float(dt_hours, 0.0))
    if dt <= 0.0:
        return a0

    u = max(0.0, _finite_float(input_rate, 0.0))
    lam0 = max(1e-6, _finite_float(base_rate, STRAIN_BASE_DECAY_PER_HOUR))
    rec = max(0.0, _finite_float(recovery_rate, 0.0))
    beta = max(0.0, _finite_float(elasticity, STRAIN_ELASTICITY_BETA))
    tide = _clamp(_finite_float(tide_multiplier, 1.0), 0.5, 1.5)

    c = (lam0 + rec) * tide
    k = (lam0 * beta * tide) / 100.0

    # Guard against extreme non-physical input rates (e.g. u = 1e6) overflowing floats.
    if u >= 1e9:
        return 100.0

    # Linear regime (exact exponential relaxation toward A_eq, absorbed at 100.0).
    if k <= 1e-15:
        a_eq = u / c
        decay = math.exp(-c * dt)
        return _clamp(a_eq + (a0 - a_eq) * decay, 0.0, 100.0)

    # Elastic Riccati regime: solve exact ODE without distorting u by c/k, absorbing at 100.0.
    # Preserves BOTH exact semigroup step-size invariance (< 1e-12) AND strict monotonicity
    # in (input_rate, recovery_rate, tide_multiplier) for all u >= 0.
    s = math.sqrt(c * c + 4.0 * k * u)
    r_plus = (2.0 * u) / (c + s)
    r_minus = -(c + s) / (2.0 * k)  # Strictly negative
    span = r_plus - r_minus  # == s / k > 0
    exp_term = math.exp(-s * dt)

    # Numerically stable increment form (eliminates cancellation on small dt so 360-step
    # float64 accumulation stays well below 1e-13):
    # A(dt) = a0 + (r_plus - a0) * (a0 - r_minus) * (1 - exp(-s*dt)) / denom
    one_minus_e = -math.expm1(-s * dt)
    denom = (a0 - r_minus) * one_minus_e + span * exp_term
    if denom <= 0.0:
        return _clamp(r_plus, 0.0, 100.0)
    result = a0 + ((r_plus - a0) * (a0 - r_minus) * one_minus_e) / denom
    return _clamp(result, 0.0, 100.0)


def evolve_engagement_interval(
    engagement: float,
    dt_hours: float,
    *,
    input_rate: float = 0.0,
    decay_rate: float = ENGAGEMENT_WAKE_DECAY_PER_HOUR,
) -> float:
    """Exact closed-form linear evolution for daytime Activity Engagement ``E in [0, 100]``."""
    e0 = _clamp(engagement, 0.0, 100.0)
    dt = max(0.0, _finite_float(dt_hours, 0.0))
    if dt <= 0.0:
        return e0
    lam = max(1e-6, _finite_float(decay_rate, ENGAGEMENT_WAKE_DECAY_PER_HOUR))
    u = max(0.0, _finite_float(input_rate, 0.0))
    e_eq = min(100.0, u / lam)
    return _clamp(e_eq + (e0 - e_eq) * math.exp(-lam * dt), 0.0, 100.0)


def evolve_borbely_sleep_pressure(
    pressure: float,
    dt_hours: float,
    *,
    asleep: bool = False,
    engagement: float = 0.0,
    quality: float = 0.85,
    tau_w: float = BORBELY_WAKE_TAU_HOURS,
    tau_s: float = BORBELY_SLEEP_TAU_HOURS,
) -> float:
    """Exact closed-form Borbely Process S evolution (MIT Arcascope/circadian constants)."""
    s0 = _clamp(pressure, 0.0, 100.0)
    dt = max(0.0, _finite_float(dt_hours, 0.0))
    if dt <= 0.0:
        return s0
    if asleep:
        q = _clamp(_finite_float(quality, 0.85), 0.25, 1.15)
        tau = max(0.5, _finite_float(tau_s, BORBELY_SLEEP_TAU_HOURS))
        return _clamp(s0 * math.exp(-(q * dt) / tau), 0.0, 100.0)
    e = _clamp(_finite_float(engagement, 0.0), 0.0, 100.0)
    gamma_e = 1.0 + 0.15 * (e / 100.0)
    tau = max(1.0, _finite_float(tau_w, BORBELY_WAKE_TAU_HOURS))
    return _clamp(100.0 - (100.0 - s0) * math.exp(-(gamma_e * dt) / tau), 0.0, 100.0)


def apply_bounded_recovery(
    strain: float,
    prior_hour_dose: float,
    delta_dose: float,
    *,
    hourly_cap: float = CO_REGULATION_HOURLY_CAP,
) -> tuple[float, float, float]:
    """Standalone single-window telescoping saturation utility (not called by timeline integrator).

    Uses ``f(H) = 1 - B * (1 - exp(-H / B))`` and multiplies strain by ``f(H + d) / f(H)``.
    For multi-channel chronological timelines (combining hourly + daily bounds across
    concurrent ``coreg`` / ``leisure`` / ``rest`` / ``nap`` channels without step cliffs),
    use ``integrate_homeostasis_timeline_detailed``, which maintains a Kamke-cooperative
    shadow-reference lattice.

    Guarantees:
    - Exact telescoping over arbitrary ``n`` steps: total 1-hour reduction fraction is
      ``B * (1 - exp(-H_total / B)) < B`` (e.g. strictly ``< 18%`` even under 100-round spam).
    - Exact splitting/batching invariance: two pulses of ``0.04`` equal one pulse of ``0.08``.
    - Returns ``(new_strain, new_hour_dose, effective_reduction_fraction)``.
    """
    a = _clamp(strain, 0.0, 100.0)
    h_prev = max(0.0, _finite_float(prior_hour_dose, 0.0))
    delta = max(0.0, _finite_float(delta_dose, 0.0))
    cap = _clamp(_finite_float(hourly_cap, CO_REGULATION_HOURLY_CAP), 0.01, 0.90)
    if delta <= 0.0 or a <= 0.0:
        return a, h_prev, 0.0
    h_next = h_prev + delta
    f_prev = 1.0 - cap * (1.0 - math.exp(-h_prev / cap))
    f_next = 1.0 - cap * (1.0 - math.exp(-h_next / cap))
    ratio = _clamp(f_next / max(1e-12, f_prev), 0.0, 1.0)
    new_a = _clamp(a * ratio, 0.0, 100.0)
    return new_a, h_next, max(0.0, 1.0 - ratio)


def compute_borbely_episode_pressure(
    episodes: Sequence[Any],
    *,
    now: datetime,
    engagement: float = 0.0,
    tau_w: float = BORBELY_WAKE_TAU_HOURS,
    tau_s: float = BORBELY_SLEEP_TAU_HOURS,
    sleep_enabled: bool = True,
) -> float | None:
    """Compute continuous Borbely Process S across recent sleep/wake episodes (0..100).

    Used by the unified homeostasis energy reservoir so Process S reflects real
    exponential buildup (tau_w = 18.2h, modulated by engagement E) and exponential
    sleep discharge (tau_s = 4.2h) based on actual slept duration (excluding planned
    episodes, future episodes starting after ``now``, and interrupted awake gaps),
    and honoring ``sleep_enabled=False`` staleness consistently with ``sleep_profile``.
    """
    from .physiology import STALE_DISABLED_SLEEP_MINUTES, actual_sleep_seconds, is_nap_activity

    now_utc = normalize_utc(now, field="borbely observation")
    valid = sorted(
        (
            ep
            for ep in episodes
            if getattr(getattr(ep, "state", None), "value", None) not in ("cancelled", "planned")
            and normalize_utc(ep.started_at, field="sleep start") <= now_utc
        ),
        key=lambda ep: (normalize_utc(ep.started_at, field="sleep start"), getattr(ep, "activity_id", "")),
    )
    if not valid:
        return None
    has_active = any(
        getattr(getattr(ep, "state", None), "value", "") == "active" for ep in valid
    )
    if not sleep_enabled and not has_active:
        non_naps = [ep for ep in valid if not is_nap_activity(ep)]
        anchor = non_naps[-1] if non_naps else valid[-1]
        anchor_end = min(now_utc, normalize_utc(anchor.updated_at, field="sleep end"))
        awake_minutes = max(0.0, (now_utc - anchor_end).total_seconds() / 60.0)
        if awake_minutes > STALE_DISABLED_SLEEP_MINUTES:
            return None

    horizon = now_utc - timedelta(hours=72)
    recent = [
        ep
        for ep in valid
        if normalize_utc(ep.updated_at, field="sleep end") >= horizon
        or normalize_utc(ep.started_at, field="sleep start") >= horizon
    ]
    if not recent:
        recent = [valid[-1]]

    s = 25.0
    cursor = min(normalize_utc(recent[0].started_at, field="sleep start"), now_utc)
    for ep in recent:
        ep_start = normalize_utc(ep.started_at, field="sleep start")
        state_val = getattr(getattr(ep, "state", None), "value", "")
        raw_end = normalize_utc(ep.updated_at, field="sleep end")
        ep_end = now_utc if state_val == "active" else min(now_utc, raw_end)
        if ep_start > cursor:
            awake_h = (ep_start - cursor).total_seconds() / 3600.0
            s = evolve_borbely_sleep_pressure(
                s, awake_h, asleep=False, engagement=engagement, tau_w=tau_w, tau_s=tau_s
            )
            cursor = ep_start
        if ep_end > cursor:
            wall_h = (ep_end - cursor).total_seconds() / 3600.0
            receipt = getattr(ep, "sleep", None)
            quality = ((receipt.quality_min + receipt.quality_max) / 200.0) if receipt else 0.80
            if receipt is not None:
                slept_s = max(0.0, actual_sleep_seconds(ep, now_utc))
                if state_val == "active":
                    slept_h = min(wall_h, slept_s / 3600.0)
                else:
                    full_wall_s = max(1.0, (raw_end - ep_start).total_seconds())
                    clipped_wall_s = max(0.0, (ep_end - cursor).total_seconds())
                    slept_h = min(wall_h, (slept_s * min(1.0, clipped_wall_s / full_wall_s)) / 3600.0)
            else:
                slept_h = wall_h
            if slept_h > 0.0:
                s = evolve_borbely_sleep_pressure(
                    s, slept_h, asleep=True, quality=quality, tau_w=tau_w, tau_s=tau_s
                )
            awake_gap_h = max(0.0, wall_h - slept_h)
            if awake_gap_h > 0.0:
                s = evolve_borbely_sleep_pressure(
                    s, awake_gap_h, asleep=False, engagement=engagement, tau_w=tau_w, tau_s=tau_s
                )
            cursor = ep_end
    if now_utc > cursor:
        tail_h = (now_utc - cursor).total_seconds() / 3600.0
        s = evolve_borbely_sleep_pressure(
            s, tail_h, asleep=False, engagement=engagement, tau_w=tau_w, tau_s=tau_s
        )
    return round(s, 2)


# ---------------------------------------------------------------------------
# Piecewise-exact timeline integrator (MIT feltstate last_arousal invariant)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class HomeostasisEvent:
    """One chronological event for piecewise-exact dual-track timeline simulation."""

    at: datetime
    kind: str  # "chat" | "rest" | "effort" | "shared" | "sleep" | "nap" | "group" | "reading"
    duration_hours: float = 0.0
    strain_impulse: float = 0.0
    engagement_impulse: float = 0.0
    strain_input_rate: float = 0.0
    engagement_input_rate: float = 0.0
    recovery_rate: float = 0.0
    recovery_channel: str = ""  # "coreg" | "leisure" | ""
    recovery_dose: float = 0.0
    sleep_quality: float = 0.85
    scale_by_headroom: bool = False


def _calibrated_instant_cap(hourly_cap: float, refresh_rate: float = _DISCRETE_RECOVERY_REFRESH_PER_HOUR) -> float:
    """Solve ``(1 - b) * exp(-refresh_rate * b) = 1 - hourly_cap`` for instantaneous floor cap ``b``.

    Guarantees that even infinite spam spread uniformly across 60 minutes can reduce strain
    by at most ``hourly_cap`` while remaining strictly increasing and C-infinity smooth in ``hourly_cap``.
    """
    cap = _clamp(float(hourly_cap), 0.01, 0.90)
    kappa = max(0.0, float(refresh_rate))
    if kappa <= 1e-12:
        return cap
    target = 1.0 - cap
    b = cap / (1.0 + kappa)
    for _ in range(8):
        exp_kb = math.exp(-kappa * b)
        f_val = (1.0 - b) * exp_kb - target
        df_val = -exp_kb * (1.0 + kappa * (1.0 - b))
        if abs(df_val) <= 1e-15:
            break
        b = _clamp(b - f_val / df_val, 0.0, cap)
    return b


def _effective_channel_caps(config: HomeostasisConfig) -> tuple[float, float, float, float]:
    """Return ``(coreg_h_inst, coreg_daily, leisure_h_inst, leisure_daily)``.

    Daily caps scale proportionally with configured hourly caps (preserving defaults
    ``18% -> 25%`` and ``25% -> 30%``) so raising ``coregulation_hourly_cap`` across
    ``5%..35%`` is strictly monotone and never silently truncated at ``25%``.
    """
    coreg_h_cfg = _clamp(float(config.coregulation_hourly_cap), 0.01, 0.90)
    leisure_h_cfg = _clamp(float(config.leisure_hourly_cap), 0.01, 0.90)
    coreg_daily = _clamp(coreg_h_cfg * (CO_REGULATION_DAILY_CAP / CO_REGULATION_HOURLY_CAP), coreg_h_cfg, 0.65)
    leisure_daily = _clamp(leisure_h_cfg * (LEISURE_DAILY_CAP / LEISURE_HOURLY_CAP), leisure_h_cfg, 0.70)
    coreg_h_inst = _calibrated_instant_cap(coreg_h_cfg)
    leisure_h_inst = _calibrated_instant_cap(leisure_h_cfg)
    return coreg_h_inst, coreg_daily, leisure_h_inst, leisure_daily


def integrate_homeostasis_timeline_detailed(
    initial_engagement: float,
    initial_strain: float,
    events: Sequence[HomeostasisEvent],
    *,
    start_at: datetime,
    end_at: datetime,
    config: HomeostasisConfig = DEFAULT_HOMEOSTASIS_CONFIG,
    mood_tide: MoodTide = NEUTRAL_MOOD_TIDE,
) -> tuple[float, float, dict[str, float]]:
    """Breakpoint sweep-line piecewise-exact timeline integrator.

    Enforces:
    1. Exact temporal causality (MIT feltstate ``last_arousal`` + sweep-line splitting):
       instantaneous events arriving mid-segment split the surrounding duration at their
       exact timestamp; causal mood tides only affect intervals at or after ``updated_at``
       via exact analytical exponential-decay integration (never retroactively altering
       earlier history).
    2. Exclusive sleep/nap priority & non-stacking overlap envelope: overlapping
       ``reading``/calendar segments never swallow a ``nap`` or ``sleep``, and stacked
       identical effort segments never double-integrate.
    3. Strict global physical monotonicity & continuity: ``rest``, ``nap``, ``sleep``,
       ``coreg``, and ``leisure`` evolve a Kamke-cooperative shadow-reference lattice
       with zero discontinuous cliffs, guaranteeing that adding any recovery pulse or
       rest/nap/sleep at any timestamp (or raising recovery caps) NEVER increases strain
       at any later timestamp.
    4. Exact anti-spam bounding: infinite ``coreg`` or ``leisure`` spam over any 60-minute
       span stays strictly within the configured hourly cap, and 24-hour totals stay within
       the proportional daily cap.
    """
    t0 = normalize_utc(start_at, field="homeostasis start")
    t_end = normalize_utc(end_at, field="homeostasis end")
    e = _clamp(initial_engagement, 0.0, 100.0)
    a = _clamp(initial_strain, 0.0, 100.0)
    sleep_obs_survival = 1.0
    nap_obs_survival = 1.0
    rest_obs_survival = 1.0

    # Kamke-cooperative shadow-reference lattice for independent, strictly monotone,
    # globally continuous bounded recovery across discrete (coreg/leisure) and continuous
    # (rest/nap) channels:
    # - u_h_* / u_d_no_c / u_d_no_l / u_d_raw bound coreg & leisure (hourly + daily caps).
    # - u_d_no_r / u_d_no_n / u_d_no_rn bound rest (rest_activity_cap) & nap (nap_strain_relief_cap).
    u_h_no_c = a
    u_h_no_l = a
    u_h_raw = a
    u_d_no_c = a
    u_d_no_l = a
    u_d_raw = a
    u_d_no_r = a
    u_d_no_n = a
    u_d_no_rn = a
    coreg_h_inst, coreg_daily, leisure_h_inst, leisure_daily = _effective_channel_caps(config)
    rest_cap = _clamp(_finite_float(config.rest_activity_cap, REST_ACTIVITY_RECOVERY_CAP), 0.01, 0.90)
    nap_cap = _clamp(_finite_float(config.nap_strain_relief_cap, NAP_STRAIN_RELIEF_CAP), 0.01, 0.90)

    mood_updated_at = (
        normalize_utc(mood_tide.updated_at, field="mood tide updated_at")
        if mood_tide.updated_at is not None and mood_tide.initial_offset is not None
        else None
    )
    mood_alpha = (
        _clamp(_finite_float(mood_tide.initial_offset, 0.0), -0.15, 0.25)
        if mood_updated_at is not None and mood_tide.initial_offset is not None
        else 0.0
    )
    mood_gamma = (
        math.log(2.0) / max(0.5, _finite_float(mood_tide.half_life_minutes, 120.0) / 60.0)
        if mood_updated_at is not None
        else 0.0
    )

    def _mood_interval_multiplier(b_start: datetime, b_end: datetime) -> float:
        if mood_updated_at is None:
            return _clamp(_finite_float(mood_tide.relaxation_multiplier, 1.0), 0.85, 1.25)
        if b_end <= mood_updated_at:
            return 1.0
        dt_h_seg = (b_end - b_start).total_seconds() / 3600.0
        if dt_h_seg <= 0.0:
            return 1.0
        tau1 = max(0.0, (b_start - mood_updated_at).total_seconds() / 3600.0)
        dt_eff = dt_h_seg + (mood_alpha / mood_gamma) * math.exp(-mood_gamma * tau1) * (
            -math.expm1(-mood_gamma * dt_h_seg)
        )
        return _clamp(dt_eff / dt_h_seg, 0.85, 1.25)

    def _breakdown() -> dict[str, float]:
        coreg_rel = _clamp((u_d_no_c - a) / u_d_no_c, 0.0, coreg_daily) if u_d_no_c > 1e-6 else 0.0
        shared_rel = _clamp((u_d_no_l - a) / u_d_no_l, 0.0, leisure_daily) if u_d_no_l > 1e-6 else 0.0
        rest_rel = _clamp(1.0 - rest_obs_survival, 0.0, rest_cap)
        nap_rel = _clamp(1.0 - nap_obs_survival, 0.0, nap_cap)
        tide_future = mood_updated_at is not None and t_end < mood_updated_at
        eff_tide_mult = (
            1.0
            if tide_future
            else _clamp(_finite_float(mood_tide.relaxation_multiplier, 1.0), 0.85, 1.25)
        )
        return {
            "sleep_carryover": round(sleep_obs_survival, 4),
            "nap_relief": round(nap_rel, 4),
            "rest_activity_relief": round(rest_rel, 4),
            "shared_activity_relief": round(shared_rel, 4),
            "coregulation_relief": round(coreg_rel, 4),
            "mood_tide_multiplier": round(eff_tide_mult, 4),
            "elastic_relaxation_rate": round(
                elastic_relaxation_rate(
                    a,
                    base_rate=config.strain_base_decay_per_hour,
                    elasticity=config.strain_elasticity,
                    tide_multiplier=eff_tide_mult,
                ),
                4,
            ),
        }

    if t_end <= t0:
        return round(e, 4), round(a, 4), _breakdown()

    # Partition into clipped continuous segments and timestamped instantaneous pulses.
    segments: list[tuple[datetime, datetime, HomeostasisEvent]] = []
    pulses_by_time: dict[datetime, list[tuple[int, HomeostasisEvent]]] = {}
    breakpoints: set[datetime] = {t0, t_end}
    if mood_updated_at is not None and t0 < mood_updated_at < t_end:
        breakpoints.add(mood_updated_at)

    for idx, ev in enumerate(events):
        ev_at = normalize_utc(ev.at, field="event time")
        dur_h = max(0.0, _finite_float(ev.duration_hours, 0.0))
        eng_imp = max(0.0, _finite_float(ev.engagement_impulse, 0.0))
        str_imp = max(0.0, _finite_float(ev.strain_impulse, 0.0))
        rec_dose = max(0.0, _finite_float(ev.recovery_dose, 0.0))
        has_pulse = (
            ev.kind != "sleep"
            and (
                eng_imp > 0.0
                or str_imp > 0.0
                or (rec_dose > 0.0 and bool(ev.recovery_channel))
            )
        )
        if dur_h > 0.0:
            ev_end = ev_at + timedelta(hours=dur_h)
            if ev_end <= t0 or ev_at >= t_end:
                continue
            seg_start = max(ev_at, t0)
            seg_end = min(ev_end, t_end)
            if seg_end > seg_start:
                segments.append((seg_start, seg_end, ev))
                breakpoints.add(seg_start)
                breakpoints.add(seg_end)
                if has_pulse and ev_end <= t_end:
                    pulses_by_time.setdefault(ev_end, []).append((idx, ev))
        else:
            if ev_at < t0 or ev_at > t_end:
                continue
            if has_pulse:
                breakpoints.add(ev_at)
                pulses_by_time.setdefault(ev_at, []).append((idx, ev))

    ordered_bp = sorted(breakpoints)

    def _apply_strain_impulse(val: float, impulse: float, scale_by_headroom: bool) -> float:
        if scale_by_headroom:
            eff_imp = min(100.0, impulse)
            return _clamp(val + eff_imp * (1.0 - val / 100.0), 0.0, 100.0)
        return _clamp(val + impulse, 0.0, 100.0)

    def _evolve_discrete_shadows(
        dt_h_seg: float,
        *,
        a_next: float,
        input_rate: float,
        recovery_rate: float,
        tide_multiplier: float,
    ) -> None:
        nonlocal u_h_no_c, u_h_no_l, u_h_raw, u_d_no_c, u_d_no_l, u_d_raw
        kw = {
            "input_rate": input_rate,
            "recovery_rate": recovery_rate,
            "base_rate": config.strain_base_decay_per_hour,
            "elasticity": config.strain_elasticity,
            "tide_multiplier": tide_multiplier,
        }
        # Single-segment Riccati ODE steps are semigroup-exact (< 1e-12); the convex
        # refresh on u_h_* preserves exact Kamke monotonicity across all channels while
        # exhibiting a negligible (~0.01/100) Jensen split drift under nonlinear elasticity.
        lam_h = math.exp(-_DISCRETE_RECOVERY_REFRESH_PER_HOUR * dt_h_seg)
        one_minus_lam = -math.expm1(-_DISCRETE_RECOVERY_REFRESH_PER_HOUR * dt_h_seg)
        u_h_no_c = _clamp(one_minus_lam * a_next + lam_h * evolve_strain_interval(u_h_no_c, dt_h_seg, **kw), a_next, 100.0)
        u_h_no_l = _clamp(one_minus_lam * a_next + lam_h * evolve_strain_interval(u_h_no_l, dt_h_seg, **kw), a_next, 100.0)
        u_h_raw = _clamp(one_minus_lam * a_next + lam_h * evolve_strain_interval(u_h_raw, dt_h_seg, **kw), max(u_h_no_c, u_h_no_l), 100.0)
        u_d_no_c = _clamp(evolve_strain_interval(u_d_no_c, dt_h_seg, **kw), a_next, 100.0)
        u_d_no_l = _clamp(evolve_strain_interval(u_d_no_l, dt_h_seg, **kw), a_next, 100.0)
        u_d_raw = _clamp(evolve_strain_interval(u_d_raw, dt_h_seg, **kw), max(u_d_no_c, u_d_no_l), 100.0)

    def _evolve_all_unbounded(
        dt_h_seg: float,
        *,
        input_rate: float,
        recovery_rate: float,
        tide_multiplier: float,
    ) -> None:
        nonlocal a, u_d_no_r, u_d_no_n, u_d_no_rn
        kw = {
            "input_rate": input_rate,
            "recovery_rate": recovery_rate,
            "base_rate": config.strain_base_decay_per_hour,
            "elasticity": config.strain_elasticity,
            "tide_multiplier": tide_multiplier,
        }
        a_next = evolve_strain_interval(a, dt_h_seg, **kw)
        u_d_no_r = _clamp(evolve_strain_interval(u_d_no_r, dt_h_seg, **kw), a_next, 100.0)
        u_d_no_n = _clamp(evolve_strain_interval(u_d_no_n, dt_h_seg, **kw), a_next, 100.0)
        u_d_no_rn = _clamp(
            evolve_strain_interval(u_d_no_rn, dt_h_seg, **kw),
            max(u_d_no_r, u_d_no_n),
            100.0,
        )
        _evolve_discrete_shadows(
            dt_h_seg,
            a_next=a_next,
            input_rate=input_rate,
            recovery_rate=recovery_rate,
            tide_multiplier=tide_multiplier,
        )
        a = a_next

    def _apply_pulses_at(ts: datetime) -> None:
        nonlocal e, a, u_h_no_c, u_h_no_l, u_h_raw, u_d_no_c, u_d_no_l, u_d_raw
        nonlocal u_d_no_r, u_d_no_n, u_d_no_rn
        batch = pulses_by_time.get(ts)
        if not batch:
            return
        for _idx, ev in sorted(batch, key=lambda pair: pair[0]):
            eng_imp = max(0.0, _finite_float(ev.engagement_impulse, 0.0))
            if eng_imp > 0.0:
                delta_e = (
                    min(100.0, eng_imp) * (1.0 - e / 100.0)
                    if ev.scale_by_headroom
                    else eng_imp
                )
                e = _clamp(e + delta_e, 0.0, 100.0)
            imp = max(0.0, _finite_float(ev.strain_impulse, 0.0))
            if imp > 0.0:
                scale = bool(ev.scale_by_headroom)
                a = _apply_strain_impulse(a, imp, scale)
                u_h_no_c = _apply_strain_impulse(u_h_no_c, imp, scale)
                u_h_no_l = _apply_strain_impulse(u_h_no_l, imp, scale)
                u_h_raw = _apply_strain_impulse(u_h_raw, imp, scale)
                u_d_no_c = _apply_strain_impulse(u_d_no_c, imp, scale)
                u_d_no_l = _apply_strain_impulse(u_d_no_l, imp, scale)
                u_d_raw = _apply_strain_impulse(u_d_raw, imp, scale)
                u_d_no_r = _apply_strain_impulse(u_d_no_r, imp, scale)
                u_d_no_n = _apply_strain_impulse(u_d_no_n, imp, scale)
                u_d_no_rn = _apply_strain_impulse(u_d_no_rn, imp, scale)
            dose = max(0.0, _finite_float(ev.recovery_dose, 0.0))
            if dose > 0.0 and ev.recovery_channel:
                is_coreg = ev.recovery_channel == "coreg"
                if is_coreg:
                    theta = -math.expm1(-dose / CO_REGULATION_HOURLY_CAP)
                    floor_a = max((1.0 - coreg_h_inst) * u_h_no_c, (1.0 - coreg_daily) * u_d_no_c)
                    floor_nl = max((1.0 - coreg_h_inst) * u_h_raw, (1.0 - coreg_daily) * u_d_raw)
                    a = _clamp(a - theta * max(0.0, a - floor_a), 0.0, 100.0)
                    u_h_no_l = _clamp(u_h_no_l - theta * max(0.0, u_h_no_l - floor_nl), a, 100.0)
                    u_d_no_l = _clamp(u_d_no_l - theta * max(0.0, u_d_no_l - floor_nl), a, 100.0)
                else:
                    theta = -math.expm1(-dose / LEISURE_HOURLY_CAP)
                    floor_a = max((1.0 - leisure_h_inst) * u_h_no_l, (1.0 - leisure_daily) * u_d_no_l)
                    floor_nc = max((1.0 - leisure_h_inst) * u_h_raw, (1.0 - leisure_daily) * u_d_raw)
                    a = _clamp(a - theta * max(0.0, a - floor_a), 0.0, 100.0)
                    u_h_no_c = _clamp(u_h_no_c - theta * max(0.0, u_h_no_c - floor_nc), a, 100.0)
                    u_d_no_c = _clamp(u_d_no_c - theta * max(0.0, u_d_no_c - floor_nc), a, 100.0)
                # Keep continuous rest/nap counterfactuals Kamke-cooperative across discrete pulses.
                u_d_no_r = _clamp(u_d_no_r - theta * max(0.0, u_d_no_r - floor_a), a, 100.0)
                u_d_no_n = _clamp(u_d_no_n - theta * max(0.0, u_d_no_n - floor_a), a, 100.0)
                u_d_no_rn = _clamp(
                    u_d_no_rn - theta * max(0.0, u_d_no_rn - floor_a),
                    max(u_d_no_r, u_d_no_n),
                    100.0,
                )

    for i, b_start in enumerate(ordered_bp):
        _apply_pulses_at(b_start)
        if i + 1 >= len(ordered_bp):
            break
        b_end = ordered_bp[i + 1]
        dt_h = (b_end - b_start).total_seconds() / 3600.0
        if dt_h <= 0.0:
            continue

        seg_tide = _mood_interval_multiplier(b_start, b_end)
        active = [ev for s_start, s_end, ev in segments if s_start <= b_start and s_end >= b_end]
        if not active:
            _evolve_all_unbounded(dt_h, input_rate=0.0, recovery_rate=0.0, tide_multiplier=seg_tide)
            e = evolve_engagement_interval(e, dt_h, input_rate=0.0)
            continue

        sleep_evs = [ev for ev in active if ev.kind == "sleep"]
        if sleep_evs:
            q = max(_clamp(_finite_float(ev.sleep_quality, 0.85), 0.25, 1.15) for ev in sleep_evs)
            base_sleep_rate = (q / max(0.5, _finite_float(config.sleep_tau_hours, BORBELY_SLEEP_TAU_HOURS))) * 1.35
            nap_overlap_rate = max(
                (
                    _clamp(_finite_float(ev.sleep_quality, 0.85), 0.25, 1.15) * TIMELINE_NAP_RECOVERY_RATE
                    for ev in active
                    if ev.kind == "nap"
                ),
                default=0.0,
            )
            rest_overlap_rate = max(
                (max(0.0, _finite_float(ev.recovery_rate, 0.0)) for ev in active if ev.kind == "rest"),
                default=0.0,
            )
            eff_sleep_rate = max(base_sleep_rate, nap_overlap_rate, rest_overlap_rate)
            sleep_tide = max(1.0, seg_tide)
            a_before_sleep = a
            _evolve_all_unbounded(dt_h, input_rate=0.0, recovery_rate=eff_sleep_rate, tide_multiplier=sleep_tide)
            if a_before_sleep > 1e-6:
                sleep_obs_survival *= _clamp(a / a_before_sleep, 0.0, 1.0)
            else:
                sleep_obs_survival *= math.exp(-eff_sleep_rate * dt_h)
            e = evolve_engagement_interval(e, dt_h, input_rate=0.0, decay_rate=eff_sleep_rate)
            continue

        nap_evs = [ev for ev in active if ev.kind == "nap"]
        if nap_evs:
            q = max(_clamp(_finite_float(ev.sleep_quality, 0.80), 0.25, 1.15) for ev in nap_evs)
            nap_rate = q * TIMELINE_NAP_RECOVERY_RATE
            rest_overlap_rate = max(
                (max(0.0, _finite_float(ev.recovery_rate, 0.0)) for ev in active if ev.kind == "rest"),
                default=0.0,
            )
            eff_nap_rate = max(nap_rate, rest_overlap_rate)
            base_kw = {
                "input_rate": 0.0,
                "base_rate": config.strain_base_decay_per_hour,
                "elasticity": config.strain_elasticity,
                "tide_multiplier": seg_tide,
            }
            u_d_no_rn_next = evolve_strain_interval(u_d_no_rn, dt_h, recovery_rate=0.0, **base_kw)
            if rest_overlap_rate > 0.0:
                unn_plain = evolve_strain_interval(u_d_no_n, dt_h, recovery_rate=0.0, **base_kw)
                unn_rec = evolve_strain_interval(u_d_no_n, dt_h, recovery_rate=rest_overlap_rate, **base_kw)
                u_d_no_n_next = _clamp(
                    min(unn_plain, max(unn_rec, (1.0 - rest_cap) * u_d_no_rn_next)),
                    0.0,
                    u_d_no_rn_next,
                )
            else:
                u_d_no_n_next = _clamp(
                    evolve_strain_interval(u_d_no_n, dt_h, recovery_rate=0.0, **base_kw),
                    0.0,
                    u_d_no_rn_next,
                )
            unr_plain = evolve_strain_interval(u_d_no_r, dt_h, recovery_rate=0.0, **base_kw)
            unr_rec = evolve_strain_interval(u_d_no_r, dt_h, recovery_rate=nap_rate, **base_kw)
            u_d_no_r_next = _clamp(
                min(unr_plain, max(unr_rec, (1.0 - nap_cap) * u_d_no_rn_next)),
                0.0,
                u_d_no_rn_next,
            )
            a_plain = evolve_strain_interval(a, dt_h, recovery_rate=0.0, **base_kw)
            a_rec = evolve_strain_interval(a, dt_h, recovery_rate=eff_nap_rate, **base_kw)
            floor_nap = (1.0 - nap_cap) * u_d_no_n_next
            floor_a = (
                min(floor_nap, (1.0 - rest_cap) * u_d_no_r_next)
                if rest_overlap_rate > 0.0
                else floor_nap
            )
            a_next = _clamp(min(a_plain, max(a_rec, floor_a)), 0.0, 100.0)
            if a_plain > 1e-6:
                nap_obs_survival *= _clamp(a_next / a_plain, 0.0, 1.0)
            u_d_no_n = max(a_next, u_d_no_n_next)
            u_d_no_r = max(a_next, u_d_no_r_next)
            u_d_no_rn = max(u_d_no_rn_next, u_d_no_n, u_d_no_r)
            _evolve_discrete_shadows(
                dt_h,
                a_next=a_next,
                input_rate=0.0,
                recovery_rate=eff_nap_rate,
                tide_multiplier=seg_tide,
            )
            a = a_next
            # Daytime naps preserve daytime engagement E (no sleep discharge on E).
            continue

        # Awake continuous envelope (non-stacking max across overlapping segments).
        u_strain = max(max(0.0, _finite_float(ev.strain_input_rate, 0.0)) for ev in active)
        u_eng = max(max(0.0, _finite_float(ev.engagement_input_rate, 0.0)) for ev in active)
        rec_rate = max(max(0.0, _finite_float(ev.recovery_rate, 0.0)) for ev in active)

        if rec_rate > 0.0:
            base_kw = {
                "input_rate": u_strain,
                "base_rate": config.strain_base_decay_per_hour,
                "elasticity": config.strain_elasticity,
                "tide_multiplier": seg_tide,
            }
            u_d_no_rn_next = evolve_strain_interval(u_d_no_rn, dt_h, recovery_rate=0.0, **base_kw)
            u_d_no_r_next = _clamp(
                evolve_strain_interval(u_d_no_r, dt_h, recovery_rate=0.0, **base_kw),
                0.0,
                u_d_no_rn_next,
            )
            unn_plain = evolve_strain_interval(u_d_no_n, dt_h, recovery_rate=0.0, **base_kw)
            unn_rec = evolve_strain_interval(u_d_no_n, dt_h, recovery_rate=rec_rate, **base_kw)
            u_d_no_n_next = _clamp(
                min(unn_plain, max(unn_rec, (1.0 - rest_cap) * u_d_no_rn_next)),
                0.0,
                u_d_no_rn_next,
            )
            a_plain = evolve_strain_interval(a, dt_h, recovery_rate=0.0, **base_kw)
            a_rec = evolve_strain_interval(a, dt_h, recovery_rate=rec_rate, **base_kw)
            a_next = _clamp(min(a_plain, max(a_rec, (1.0 - rest_cap) * u_d_no_r_next)), 0.0, 100.0)
            if a_plain > 1e-6:
                rest_obs_survival *= _clamp(a_next / a_plain, 0.0, 1.0)
            u_d_no_r = max(a_next, u_d_no_r_next)
            u_d_no_n = max(a_next, u_d_no_n_next)
            u_d_no_rn = max(u_d_no_rn_next, u_d_no_r, u_d_no_n)
            _evolve_discrete_shadows(
                dt_h,
                a_next=a_next,
                input_rate=u_strain,
                recovery_rate=rec_rate,
                tide_multiplier=seg_tide,
            )
            a = a_next
        else:
            _evolve_all_unbounded(dt_h, input_rate=u_strain, recovery_rate=0.0, tide_multiplier=seg_tide)
        e = evolve_engagement_interval(e, dt_h, input_rate=u_eng)

    return round(e, 4), round(a, 4), _breakdown()


def integrate_homeostasis_timeline(
    initial_engagement: float,
    initial_strain: float,
    events: Sequence[HomeostasisEvent],
    *,
    start_at: datetime,
    end_at: datetime,
    config: HomeostasisConfig = DEFAULT_HOMEOSTASIS_CONFIG,
    mood_tide: MoodTide = NEUTRAL_MOOD_TIDE,
) -> tuple[float, float]:
    """Piecewise-exact timeline integrator returning ``(engagement, strain)``."""
    e, a, _breakdown = integrate_homeostasis_timeline_detailed(
        initial_engagement,
        initial_strain,
        events,
        start_at=start_at,
        end_at=end_at,
        config=config,
        mood_tide=mood_tide,
    )
    return e, a


# ---------------------------------------------------------------------------
# Private chat merged-turn folding (eliminates raw bubble punishment)
# ---------------------------------------------------------------------------


def fold_private_bubble_turns(
    observations: Iterable[Mapping[str, Any]],
    *,
    burst_window_seconds: int = DEFAULT_CHAT_BURST_WINDOW_SECONDS,
    max_burst_span_seconds: int = DEFAULT_CHAT_BURST_MAX_SPAN_SECONDS,
    max_burst_bubbles: int = DEFAULT_CHAT_BURST_MAX_BUBBLES,
) -> list[dict[str, Any]]:
    """Collapse raw private message bubbles into logical conversation turns.

    - Bubbles sharing a non-empty ``batch_id`` or ``turn_id`` count as 1 turn.
    - Untagged bubbles (empty ``batch_id`` and ``turn_id``) arriving within
      ``burst_window_seconds`` of the previous bubble fold into 1 logical turn,
      bounded by ``max_burst_span_seconds`` (default 5 min) and ``max_burst_bubbles``
      (default 12) so a multi-hour continuous chat is never collapsed into 1 turn.
    """
    window = max(1, int(burst_window_seconds))
    max_span = max(window, int(max_burst_span_seconds))
    max_bubbles = max(1, int(max_burst_bubbles))
    parsed: list[tuple[datetime, str, str, str]] = []
    for item in observations:
        raw_ts = item.get("at") or item.get("observed_at") or item.get("created_at")
        moment: datetime | None = None
        if isinstance(raw_ts, datetime):
            moment = normalize_utc(raw_ts, field="bubble time")
        elif isinstance(raw_ts, str) and raw_ts.strip():
            text = raw_ts.strip()
            if text.endswith(("Z", "z")):
                text = text[:-1] + "+00:00"
            try:
                moment = normalize_utc(datetime.fromisoformat(text), field="bubble time")
            except ValueError:
                moment = None
        if moment is None:
            continue
        batch_id = str(item.get("batch_id") or "").strip()
        turn_id = str(item.get("turn_id") or "").strip()
        load = normalize_chat_load(item.get("chat_load"))
        parsed.append((moment, batch_id, turn_id, load))

    parsed.sort(key=lambda row: row[0])
    turns: list[dict[str, Any]] = []
    seen_ids: dict[str, int] = {}
    last_untagged_at: datetime | None = None

    for moment, batch_id, turn_id, load in parsed:
        group_key = f"b:{batch_id}" if batch_id else (f"t:{turn_id}" if turn_id else "")
        if group_key:
            if group_key in seen_ids:
                idx = seen_ids[group_key]
                turns[idx]["bubble_count"] += 1
                turns[idx]["ended_at"] = moment
                if load and not turns[idx]["chat_load"]:
                    turns[idx]["chat_load"] = load
                continue
            seen_ids[group_key] = len(turns)
            turns.append({
                "turn_key": group_key,
                "started_at": moment,
                "ended_at": moment,
                "bubble_count": 1,
                "chat_load": load,
            })
            continue

        # Untagged bubble: fold consecutive rapid bubbles within gap, span, and count caps.
        if (
            turns
            and turns[-1]["turn_key"].startswith("burst:")
            and last_untagged_at is not None
            and (moment - last_untagged_at).total_seconds() <= window
            and (moment - turns[-1]["started_at"]).total_seconds() <= max_span
            and turns[-1]["bubble_count"] < max_bubbles
        ):
            turns[-1]["bubble_count"] += 1
            turns[-1]["ended_at"] = moment
            if load and not turns[-1]["chat_load"]:
                turns[-1]["chat_load"] = load
        else:
            turns.append({
                "turn_key": f"burst:{len(turns)}",
                "started_at": moment,
                "ended_at": moment,
                "bubble_count": 1,
                "chat_load": load,
            })
        last_untagged_at = moment

    return turns


# ---------------------------------------------------------------------------
# Bimodal Borbely-SAFTE circadian rhythm & Utility AI smooth response curves
# ---------------------------------------------------------------------------


def bimodal_circadian_alertness(local_hour: float) -> float:
    """Pure-Python 24h + 12h dual-harmonic circadian alertness curve (Hursh 2004 SAFTE law).

    Returns a smooth dimensionless alertness value in ``[-1.5, +1.5]`` with:
    - Circadian nadir around 04:00–05:30 (strongest nocturnal sleep gate)
    - Morning alertness peak around 09:30–11:00
    - Natural post-lunch dip around 13:30–15:30
    - Evening wake-maintenance zone around 19:00–21:00
    """
    h = _finite_float(local_hour, 12.0) % 24.0
    c24 = math.cos(2.0 * math.pi * (h - CIRCADIAN_24H_ACROPHASE_HOUR) / 24.0)
    c12 = CIRCADIAN_12H_HARMONIC_AMPLITUDE * math.cos(
        4.0 * math.pi * (h - CIRCADIAN_12H_ACROPHASE_HOUR) / 24.0
    )
    return c24 + c12


def afternoon_dip_propensity(local_minutes: float) -> float:
    """Smooth ``[0, 1]`` post-lunch dip propensity derived from the 12h circadian trough.

    Peaks cleanly around 14:00–15:30 (``local_minutes ~ 870..930``) and stays near 0
    outside midday/afternoon so automatic naps emerge naturally without harsh cliffs.
    """
    h = (_finite_float(local_minutes, 720.0) % 1440.0) / 60.0
    # 12h cosine trough is centered at CIRCADIAN_12H_ACROPHASE_HOUR + 6.0 == 15.5h;
    # combine with a daytime Gaussian envelope centered at 14.5h (width 2.0h) so the
    # 03:30 nocturnal trough is never mistaken for an afternoon nap dip.
    trough_12h = max(0.0, -math.cos(4.0 * math.pi * (h - CIRCADIAN_12H_ACROPHASE_HOUR) / 24.0))
    daytime_gate = math.exp(-((h - 14.5) / 2.0) ** 2)
    return _clamp(daytime_gate * (0.35 + 0.65 * trough_12h), 0.0, 1.0)


def logistic_response_curve(x: float, *, midpoint: float, steepness: float) -> float:
    """Smooth Utility AI logistic response curve ``[0, 1]`` (MIT CrystalAI / big-brain)."""
    x_f = _finite_float(x, 0.0)
    mid_f = _finite_float(midpoint, 0.0)
    steep_f = _finite_float(steepness, 1.0)
    z = _clamp(-steep_f * (x_f - mid_f), -40.0, 40.0)
    return 1.0 / (1.0 + math.exp(z))


def smooth_workload_sleep_extension(load: float) -> int:
    """Continuous convex sleep-duration extension ``0..30m`` replacing the 55/80 step cliff."""
    clamped = _clamp(_finite_float(load, 0.0), 0.0, 100.0)
    return int(round(30.0 * ((clamped / 100.0) ** 1.5)))


_ENGAGEMENT_BONUS_ZERO_BASE = math.exp(
    -(((0.0 - ENGAGEMENT_BONUS_CENTER) / ENGAGEMENT_BONUS_WIDTH) ** 2)
)


def engagement_sleep_quality_bonus(activity_engagement: float) -> float:
    """Smooth shifted-Gaussian slow-wave sleep quality bonus ``+0..+4`` (zero at ``e=0``, exact ``+4`` at ``e=55``)."""
    e = _clamp(_finite_float(activity_engagement, 0.0), 0.0, 100.0)
    raw = math.exp(-(((e - ENGAGEMENT_BONUS_CENTER) / ENGAGEMENT_BONUS_WIDTH) ** 2))
    normalized = max(0.0, (raw - _ENGAGEMENT_BONUS_ZERO_BASE) / (1.0 - _ENGAGEMENT_BONUS_ZERO_BASE))
    return ENGAGEMENT_BONUS_MAX * normalized


def dual_track_sleep_quality_range(
    *,
    activity_engagement: float,
    allostatic_strain: float,
    sleep_debt_minutes: int | float,
    interruptions: int = 0,
    early_interruptions: int = 0,
) -> tuple[int, int]:
    """Compute bounded ``(quality_min, quality_max)`` from dual-track ``(E, A)``.

    Healthy daytime engagement ``E`` *rewards* sleep quality (``+0..+4``), while ONLY
    elevated allostatic strain ``A > 45`` penalizes sleep quality.
    """
    e = _clamp(_finite_float(activity_engagement, 0.0), 0.0, 100.0)
    a = _clamp(_finite_float(allostatic_strain, 0.0), 0.0, 100.0)
    debt = _clamp(_finite_float(sleep_debt_minutes, 0.0), 0.0, 720.0)
    intr = max(0, min(20, int(_finite_float(interruptions, 0.0))))
    early = max(0, min(intr, int(_finite_float(early_interruptions, 0.0))))

    bonus = engagement_sleep_quality_bonus(e)
    excess_strain = max(0.0, a - STRAIN_QUALITY_FREE_THRESHOLD)

    lower_raw = (
        82.0
        + bonus
        - excess_strain * STRAIN_QUALITY_LOWER_SLOPE
        - min(20.0, debt * 0.025)
        - intr * 7.0
        - early * 5.0
    )
    upper_raw = (
        95.0
        + bonus * 0.5
        - excess_strain * STRAIN_QUALITY_UPPER_SLOPE
        - min(12.0, debt * 0.015)
        - intr * 4.0
        - early * 3.0
    )
    lower = max(25, min(92, round(lower_raw)))
    upper = max(lower + 3, min(98, round(upper_raw)))
    return lower, upper


def nap_propensity(
    profile: Mapping[str, Any],
    *,
    local_minutes: float,
    allostatic_strain: float | None = None,
    bimodal_enabled: bool = True,
) -> tuple[bool, float]:
    """Evaluate smooth bimodal Borbely-SAFTE nap propensity across ``11:00..16:00``.

    Returns ``(is_ready, propensity_0_to_1)``. Calibrated so legacy fatigue thresholds
    (``pressure >= 38`` with ``strain >= 40`` or ``debt >= 90``) are satisfied smoothly
    across the full nap window while the 12h afternoon dip gently assists midday naps
    under high sleep pressure without false-triggering on relaxed happy days.
    """
    if profile.get("has_sleep_history") is not True:
        return False, 0.0
    awake = _optional_finite_float(profile.get("awake_minutes"))
    pressure = _optional_finite_float(profile.get("sleep_pressure"))
    loc_m = _optional_finite_float(local_minutes)
    if awake is None or pressure is None or loc_m is None or awake < 300.0:
        return False, 0.0
    if not (660.0 <= loc_m < 960.0):
        return False, 0.0

    dip = afternoon_dip_propensity(loc_m) if bimodal_enabled else 0.0
    strain_candidate = _optional_finite_float(allostatic_strain)
    if strain_candidate is None:
        strain_candidate = _optional_finite_float(profile.get("allostatic_strain"))
    if strain_candidate is None:
        strain_candidate = _finite_float(profile.get("workload_score"), 0.0)
    strain = _clamp(strain_candidate, 0.0, 100.0)
    debt = max(0.0, _finite_float(profile.get("sleep_debt_minutes"), 0.0))

    effective_pressure = pressure + (3.5 * dip if bimodal_enabled else 0.0)
    pressure_u = logistic_response_curve(effective_pressure, midpoint=35.0, steepness=0.45)
    fatigue_drive = max(
        logistic_response_curve(strain, midpoint=33.0, steepness=0.20),
        logistic_response_curve(debt, midpoint=75.0, steepness=0.10),
    )
    bimodal_override = (
        0.78 * dip * logistic_response_curve(effective_pressure, midpoint=50.0, steepness=0.35)
        if bimodal_enabled
        else 0.0
    )
    propensity = _clamp(pressure_u * max(fatigue_drive, bimodal_override), 0.0, 1.0)
    return propensity >= NAP_PROPENSITY_THRESHOLD, round(propensity, 4)


# ---------------------------------------------------------------------------
# Unified physiological energy reservoir & idle decay (replaces zombie stress)
# ---------------------------------------------------------------------------


def derive_energy_attractor(
    *,
    sleep_pressure: float | None,
    allostatic_strain: float,
    local_hour: float,
) -> float:
    """Unified physiological energy target derived from Process S, strain A, and bimodal C."""
    eff_s = _optional_finite_float(sleep_pressure)
    s = _clamp(eff_s if eff_s is not None else 25.0, 0.0, 100.0)
    a = _clamp(_finite_float(allostatic_strain, 0.0), 0.0, 100.0)
    c_alert = bimodal_circadian_alertness(_finite_float(local_hour, 12.0))
    return _clamp(100.0 - 0.55 * s - 0.35 * a + c_alert * 8.0, 10.0, 100.0)


def apply_idle_homeostasis_decay(
    values: dict[str, Any],
    *,
    elapsed_minutes: float,
    local_period: str,
    local_hour: float | None = None,
    homeostasis_snapshot: "HomeostasisSnapshot | Mapping[str, Any] | None" = None,
    sleep_pressure: float | None = None,
) -> bool:
    """Advance resting physiological values smoothly during idle bucket flips.

    Replaces the disconnected ``("stress", 20)`` / ``("mood_score", 65)`` zombie
    island in ``maintenance.py``:
    - ``energy`` tracks the unified physiological attractor when live homeostasis
      data is available (and circadian bucket target otherwise), strictly respecting
      the evening/night no-upward-drift guardrail.
    - Never injects legacy ``stress`` keys into modern state records; if a legacy
      persisted record still carries a numeric ``stress`` value, relaxes it cleanly
      via exact closed-form elastic strain decay (``evolve_strain_interval``).
    """
    eff_elapsed = _optional_finite_float(elapsed_minutes)
    if not isinstance(values, dict) or eff_elapsed is None or eff_elapsed < 15.0:
        return False

    step = max(1, min(5, int(min(1e6, eff_elapsed) // 30)))
    bucket_target = IDLE_ENERGY_BUCKET_TARGETS.get(local_period, 70)
    allow_upward = local_period not in IDLE_NO_UPWARD_ENERGY_PERIODS
    eff_local_hour = _optional_finite_float(local_hour)

    energy_target: float = float(bucket_target)
    strain_attractor: float = 0.0
    eff_sleep_pressure: float | None = _optional_finite_float(sleep_pressure)
    if homeostasis_snapshot is not None:
        if isinstance(homeostasis_snapshot, HomeostasisSnapshot):
            raw_strain = _optional_finite_float(homeostasis_snapshot.allostatic_strain)
            strain_attractor = _clamp(raw_strain, 0.0, 100.0) if raw_strain is not None else 0.0
            if eff_sleep_pressure is None:
                eff_sleep_pressure = _optional_finite_float(homeostasis_snapshot.borbely_sleep_pressure)
            if eff_local_hour is not None and (eff_sleep_pressure is not None or strain_attractor > 0.0):
                energy_target = min(
                    float(bucket_target),
                    derive_energy_attractor(
                        sleep_pressure=eff_sleep_pressure,
                        allostatic_strain=strain_attractor,
                        local_hour=eff_local_hour,
                    ),
                )
        elif isinstance(homeostasis_snapshot, Mapping):
            raw_a = _optional_finite_float(homeostasis_snapshot.get("allostatic_strain"))
            if raw_a is not None:
                strain_attractor = _clamp(raw_a, 0.0, 100.0)
                if eff_sleep_pressure is None:
                    eff_sleep_pressure = _optional_finite_float(homeostasis_snapshot.get("borbely_sleep_pressure"))
                if eff_local_hour is not None and (eff_sleep_pressure is not None or strain_attractor > 0.0):
                    energy_target = min(
                        float(bucket_target),
                        derive_energy_attractor(
                            sleep_pressure=eff_sleep_pressure,
                            allostatic_strain=strain_attractor,
                            local_hour=eff_local_hour,
                        ),
                    )

    updated = False
    energy_val = values.get("energy")
    if type(energy_val) in (int, float) and math.isfinite(float(energy_val)):
        target_int = round(energy_target)
        if energy_val > target_int:
            values["energy"] = max(target_int, energy_val - step)
            updated = True
        elif energy_val < target_int and allow_upward:
            values["energy"] = min(target_int, energy_val + step)
            updated = True

    # Legacy persisted record cleanup: relax leftover numeric "stress" via exact
    # elastic homeostasis ODE toward strain_attractor; never create the key anew.
    legacy_stress = values.get("stress")
    if type(legacy_stress) in (int, float) and math.isfinite(float(legacy_stress)):
        dt_h = max(0.0, min(1e6, eff_elapsed) / 60.0)
        c_eq = STRAIN_BASE_DECAY_PER_HOUR
        k_eq = (STRAIN_BASE_DECAY_PER_HOUR * STRAIN_ELASTICITY_BETA) / 100.0
        u_eq = c_eq * strain_attractor + k_eq * strain_attractor * strain_attractor
        relaxed = evolve_strain_interval(
            float(legacy_stress),
            dt_h,
            input_rate=u_eq,
            recovery_rate=0.0,
        )
        new_stress = round(relaxed, 2) if isinstance(legacy_stress, float) else round(relaxed)
        if new_stress != legacy_stress:
            values["stress"] = new_stress
            updated = True

    return updated


# ---------------------------------------------------------------------------
# Dual-track snapshot evaluation (5-source natural recovery network)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class HomeostasisSnapshot:
    """Complete dual-track physiological state projection."""

    activity_engagement: float  # Track 1: E in [0, 100]
    allostatic_strain: float  # Track 2: A in [0, 100]
    workload_score: int  # Backward-compatible 0..100 projection
    engagement_sleep_bonus: float  # +0..+4 sleep quality bonus
    energy_attractor: int  # Unified physiological energy target 10..100
    circadian_alertness: float  # Bimodal 24h+12h C(h)
    afternoon_dip: float  # Smooth post-lunch dip 0..1
    mood_tide: str  # "rising"|"falling"|"peak"|"valley"|"steady"
    borbely_sleep_pressure: float | None = None
    has_structured_signals: bool = False
    recovery_breakdown: dict[str, float] = field(default_factory=dict)
    channel_breakdown: dict[str, float] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "activity_engagement": round(self.activity_engagement, 2),
            "allostatic_strain": round(self.allostatic_strain, 2),
            "workload_score": int(self.workload_score),
            "engagement_sleep_bonus": round(self.engagement_sleep_bonus, 2),
            "energy_attractor": int(self.energy_attractor),
            "circadian_alertness": round(self.circadian_alertness, 3),
            "afternoon_dip": round(self.afternoon_dip, 3),
            "mood_tide": self.mood_tide,
            **(
                {"borbely_sleep_pressure": round(self.borbely_sleep_pressure, 2)}
                if self.borbely_sleep_pressure is not None
                else {}
            ),
            "recovery_breakdown": dict(self.recovery_breakdown),
            "channel_breakdown": dict(self.channel_breakdown),
        }


def evaluate_homeostasis_snapshot(
    *,
    # Post-wake (or full-window if no recovery sleep) inputs:
    private_turn_loads: Mapping[str, float] | None = None,
    calendar_effort_minutes: float = 0.0,
    calendar_rest_minutes: float = 0.0,
    calendar_engagement_minutes: float = 0.0,
    reading_busy_minutes: float = 0.0,
    reading_leisure_minutes: float = 0.0,
    group_turns: float = 0.0,
    shared_engagement_credits: float = 0.0,
    shared_effort_credits: float = 0.0,
    shared_recovery_doses_by_hour: Mapping[int, float] | Sequence[float] = (),
    shared_recovery_events: Sequence[tuple[datetime, float]] = (),
    soothing_doses_by_hour: Mapping[int, float] | Sequence[float] = (),
    soothing_events: Sequence[tuple[datetime, float]] = (),
    # Pre-sleep carry inputs:
    pre_engagement: float = 0.0,
    pre_strain: float = 0.0,
    sleep_carryover: float = 1.0,
    # Daytime naps since last major wake: list of (nap_minutes, quality_0_to_1)
    naps: Sequence[tuple[float, float]] = (),
    # Quiet elapsed hours since last stressor + read-only mood tide + circadian clock:
    quiet_hours: float = 0.0,
    mood_tide: MoodTide = NEUTRAL_MOOD_TIDE,
    local_minutes: float = 12 * 60.0,
    sleep_pressure_hint: float | None = None,
    has_structured_signals: bool = False,
    config: HomeostasisConfig = DEFAULT_HOMEOSTASIS_CONFIG,
) -> HomeostasisSnapshot:
    """Convenience adapter that synthesizes canonical timeline events and delegates
    to the single production ``evaluate_homeostasis_from_timeline`` engine.
    """
    carry = _clamp(_finite_float(sleep_carryover, 1.0), 0.0, 1.0)
    init_e = _clamp(max(0.0, _finite_float(pre_engagement, 0.0)) * carry, 0.0, 100.0)
    init_a = _clamp(max(0.0, _finite_float(pre_strain, 0.0)) * carry, 0.0, 100.0)

    t0 = datetime(2026, 1, 1, 8, 0, tzinfo=timezone.utc)
    cursor = t0
    events: list[HomeostasisEvent] = []

    cal_eff_h = max(0.0, _finite_float(calendar_effort_minutes, 0.0)) / 60.0
    if cal_eff_h > 0.0:
        events.append(HomeostasisEvent(
            at=cursor,
            kind="effort",
            duration_hours=cal_eff_h,
            strain_input_rate=TIMELINE_CALENDAR_EFFORT_RATE,
            engagement_input_rate=TIMELINE_CALENDAR_ENGAGEMENT_RATE,
        ))
        cursor += timedelta(hours=cal_eff_h)

    read_busy_h = max(0.0, _finite_float(reading_busy_minutes, 0.0)) / 60.0
    if read_busy_h > 0.0:
        events.append(HomeostasisEvent(
            at=cursor,
            kind="reading",
            duration_hours=read_busy_h,
            strain_input_rate=TIMELINE_READING_STRAIN_RATE * 1.6,
            engagement_input_rate=TIMELINE_READING_ENGAGEMENT_RATE,
        ))
        cursor += timedelta(hours=read_busy_h)

    loads = private_turn_loads or {}
    for load_kind in ("light", "engaged", "taxing"):
        count = max(0, min(500, int(round(_finite_float(loads.get(load_kind, 0.0), 0.0)))))
        for _ in range(count):
            events.append(HomeostasisEvent(
                at=cursor,
                kind="chat",
                strain_impulse=CHAT_LOAD_STRAIN_WEIGHTS[load_kind],
                engagement_impulse=CHAT_LOAD_ENGAGEMENT_WEIGHTS[load_kind],
                scale_by_headroom=True,
            ))

    grp_n = max(0, min(500, int(round(_finite_float(group_turns, 0.0)))))
    for _ in range(grp_n):
        events.append(HomeostasisEvent(
            at=cursor,
            kind="group",
            strain_impulse=TIMELINE_GROUP_STRAIN_IMPULSE,
            engagement_impulse=TIMELINE_GROUP_ENGAGEMENT_IMPULSE,
            scale_by_headroom=True,
        ))

    eff_shared_effort = max(0.0, _finite_float(shared_effort_credits, 0.0))
    eff_shared_eng = max(0.0, _finite_float(shared_engagement_credits, 0.0))
    if eff_shared_effort > 0.0 or eff_shared_eng > 0.0:
        events.append(HomeostasisEvent(
            at=cursor,
            kind="shared",
            strain_impulse=TIMELINE_SHARED_EFFORT_IMPULSE * eff_shared_effort,
            engagement_impulse=TIMELINE_SHARED_ENGAGEMENT_IMPULSE * eff_shared_eng,
            scale_by_headroom=True,
        ))

    for nap_m, nap_q in naps:
        nap_h = max(0.0, _finite_float(nap_m, 0.0)) / 60.0
        if nap_h > 0.0:
            events.append(HomeostasisEvent(
                at=cursor, kind="nap", duration_hours=nap_h, sleep_quality=_finite_float(nap_q, 0.80)
            ))
            cursor += timedelta(hours=nap_h)

    cal_rest_h = max(0.0, _finite_float(calendar_rest_minutes, 0.0)) / 60.0
    if cal_rest_h > 0.0:
        events.append(HomeostasisEvent(
            at=cursor,
            kind="rest",
            duration_hours=cal_rest_h,
            engagement_input_rate=TIMELINE_CALENDAR_ENGAGEMENT_RATE * 0.75,
            recovery_rate=TIMELINE_CALENDAR_RECOVERY_RATE,
        ))
        cursor += timedelta(hours=cal_rest_h)

    cal_eng_h = max(0.0, _finite_float(calendar_engagement_minutes, 0.0)) / 60.0
    covered_cal_eng_h = cal_eff_h + cal_rest_h * 0.75
    extra_cal_eng_h = max(0.0, cal_eng_h - covered_cal_eng_h)
    if extra_cal_eng_h > 0.0:
        events.append(HomeostasisEvent(
            at=cursor,
            kind="effort",
            duration_hours=extra_cal_eng_h,
            strain_input_rate=0.0,
            engagement_input_rate=TIMELINE_CALENDAR_ENGAGEMENT_RATE,
        ))
        cursor += timedelta(hours=extra_cal_eng_h)

    read_leis_h = max(0.0, _finite_float(reading_leisure_minutes, 0.0)) / 60.0
    if read_leis_h > 0.0:
        events.append(HomeostasisEvent(
            at=cursor,
            kind="rest",
            duration_hours=read_leis_h,
            engagement_input_rate=TIMELINE_READING_ENGAGEMENT_RATE,
            recovery_rate=TIMELINE_CALENDAR_RECOVERY_RATE * 0.45,
        ))
        cursor += timedelta(hours=read_leis_h)

    def _emit_timed_pulses(
        timed: Sequence[tuple[datetime, float]],
        *,
        kind: str,
        channel: str,
        engagement_impulse: float = 0.0,
    ) -> None:
        parsed_timed = sorted(
            ((normalize_utc(ts, field="recovery event time"), max(0.0, _finite_float(dose, 0.0))) for ts, dose in timed),
            key=lambda pair: pair[0],
        )
        if not parsed_timed:
            return
        base_ts = parsed_timed[0][0]
        for ts, dose in parsed_timed:
            events.append(HomeostasisEvent(
                at=cursor + (ts - base_ts),
                kind=kind,
                engagement_impulse=engagement_impulse,
                recovery_channel=channel,
                recovery_dose=dose,
                scale_by_headroom=True,
            ))

    def _emit_hourly_buckets(
        buckets_input: Mapping[int, float] | Sequence[float],
        *,
        kind: str,
        channel: str,
        engagement_impulse: float = 0.0,
    ) -> None:
        if isinstance(buckets_input, Mapping):
            ordered_items = sorted(
                ((int(hour_k), max(0.0, _finite_float(dose, 0.0))) for hour_k, dose in buckets_input.items()),
                key=lambda pair: pair[0],
            )
            if not ordered_items:
                return
            min_hour = ordered_items[0][0]
            for hour_k, dose in ordered_items:
                events.append(HomeostasisEvent(
                    at=cursor + timedelta(hours=hour_k - min_hour),
                    kind=kind,
                    engagement_impulse=engagement_impulse,
                    recovery_channel=channel,
                    recovery_dose=dose,
                    scale_by_headroom=True,
                ))
        else:
            for idx, dose in enumerate(buckets_input):
                events.append(HomeostasisEvent(
                    at=cursor + timedelta(hours=idx),
                    kind=kind,
                    engagement_impulse=engagement_impulse,
                    recovery_channel=channel,
                    recovery_dose=max(0.0, _finite_float(dose, 0.0)),
                    scale_by_headroom=True,
                ))

    if shared_recovery_events:
        _emit_timed_pulses(shared_recovery_events, kind="shared", channel="leisure")
    elif shared_recovery_doses_by_hour:
        _emit_hourly_buckets(shared_recovery_doses_by_hour, kind="shared", channel="leisure")

    sooth_turns = max(0, min(500, int(round(_finite_float(loads.get("soothing", 0.0), 0.0)))))
    if soothing_events:
        _emit_timed_pulses(
            soothing_events,
            kind="chat",
            channel="coreg",
            engagement_impulse=CHAT_LOAD_ENGAGEMENT_WEIGHTS["soothing"],
        )
    elif soothing_doses_by_hour:
        _emit_hourly_buckets(
            soothing_doses_by_hour,
            kind="chat",
            channel="coreg",
            engagement_impulse=CHAT_LOAD_ENGAGEMENT_WEIGHTS["soothing"] if sooth_turns else 0.0,
        )
    elif sooth_turns > 0:
        for _ in range(sooth_turns):
            events.append(HomeostasisEvent(
                at=cursor,
                kind="chat",
                engagement_impulse=CHAT_LOAD_ENGAGEMENT_WEIGHTS["soothing"],
                recovery_channel="coreg",
                recovery_dose=config.coregulation_turn_dose,
                scale_by_headroom=True,
            ))

    last_ev_at = max((ev.at + timedelta(hours=max(0.0, ev.duration_hours)) for ev in events), default=cursor)
    t_end = max(cursor, last_ev_at) + timedelta(hours=max(0.0, min(720.0, _finite_float(quiet_hours, 0.0))))
    if t_end <= t0:
        t_end = t0 + timedelta(seconds=1)

    return evaluate_homeostasis_from_timeline(
        initial_engagement=init_e,
        initial_strain=init_a,
        events=events,
        start_at=t0,
        end_at=t_end,
        sleep_carryover=carry,
        mood_tide=mood_tide,
        local_minutes=local_minutes,
        borbely_sleep_pressure=sleep_pressure_hint,
        has_structured_signals=has_structured_signals,
        config=config,
    )


def evaluate_homeostasis_from_timeline(
    *,
    initial_engagement: float,
    initial_strain: float,
    events: Sequence[HomeostasisEvent],
    start_at: datetime,
    end_at: datetime,
    sleep_carryover: float = 1.0,
    mood_tide: MoodTide = NEUTRAL_MOOD_TIDE,
    local_minutes: float = 12 * 60.0,
    borbely_sleep_pressure: float | None = None,
    borbely_episodes: Sequence[Any] | None = None,
    borbely_now: datetime | None = None,
    borbely_sleep_enabled: bool = True,
    has_structured_signals: bool = False,
    channel_breakdown: Mapping[str, float] | None = None,
    config: HomeostasisConfig = DEFAULT_HOMEOSTASIS_CONFIG,
) -> HomeostasisSnapshot:
    """Build a complete ``HomeostasisSnapshot`` via sweep-line exact chronological ODE integration."""
    e, a, rec = integrate_homeostasis_timeline_detailed(
        initial_engagement,
        initial_strain,
        events,
        start_at=start_at,
        end_at=end_at,
        config=config,
        mood_tide=mood_tide,
    )
    effective_borbely = _optional_finite_float(borbely_sleep_pressure)
    if effective_borbely is None and borbely_episodes is not None:
        effective_borbely = compute_borbely_episode_pressure(
            borbely_episodes,
            now=borbely_now or end_at,
            engagement=e,
            tau_w=config.wake_tau_hours,
            tau_s=config.sleep_tau_hours,
            sleep_enabled=borbely_sleep_enabled,
        )
    rec["sleep_carryover"] = round(
        min(
            _clamp(_finite_float(sleep_carryover, 1.0), 0.0, 1.0),
            _clamp(_finite_float(rec.get("sleep_carryover", 1.0), 1.0), 0.0, 1.0),
        ),
        4,
    )
    wl = int(
        round(
            _clamp(
                _finite_float(config.workload_engagement_weight, WORKLOAD_ENGAGEMENT_WEIGHT) * e
                + _finite_float(config.workload_strain_weight, WORKLOAD_STRAIN_WEIGHT) * a,
                0.0,
                100.0,
            )
        )
    )
    eff_local_minutes = _finite_float(local_minutes, 12.0 * 60.0)
    local_hour = (eff_local_minutes % 1440.0) / 60.0
    c_alert = bimodal_circadian_alertness(local_hour)
    dip = afternoon_dip_propensity(eff_local_minutes)
    bonus = engagement_sleep_quality_bonus(e)
    energy_target = round(
        derive_energy_attractor(
            sleep_pressure=effective_borbely,
            allostatic_strain=a,
            local_hour=local_hour,
        )
    )
    end_utc = normalize_utc(end_at, field="homeostasis end")
    tide_future = (
        mood_tide.updated_at is not None
        and normalize_utc(mood_tide.updated_at, field="mood tide updated_at") > end_utc
    )
    effective_tide_state = "steady" if tide_future else mood_tide.state
    clean_channels = {
        str(k): _finite_float(v, 0.0) for k, v in (channel_breakdown or {}).items()
    }
    return HomeostasisSnapshot(
        activity_engagement=round(e, 2),
        allostatic_strain=round(a, 2),
        workload_score=wl,
        engagement_sleep_bonus=round(bonus, 2),
        energy_attractor=int(energy_target),
        circadian_alertness=round(c_alert, 3),
        afternoon_dip=round(dip, 3),
        mood_tide=effective_tide_state,
        borbely_sleep_pressure=round(effective_borbely, 2) if effective_borbely is not None else None,
        has_structured_signals=bool(has_structured_signals),
        recovery_breakdown=rec,
        channel_breakdown=clean_channels,
    )


# ---------------------------------------------------------------------------
# Zero-migration runtime_metadata ring buffers (chat_load & CEP v2.5 events)
# ---------------------------------------------------------------------------


def _parse_iso_utc(raw: Any) -> datetime | None:
    if isinstance(raw, datetime):
        return normalize_utc(raw, field="homeostasis timestamp")
    if not isinstance(raw, str) or not raw.strip():
        return None
    text = raw.strip()
    if text.endswith(("Z", "z")):
        text = text[:-1] + "+00:00"
    try:
        return normalize_utc(datetime.fromisoformat(text), field="homeostasis timestamp")
    except ValueError:
        return None


def _append_ring_record(
    runtime,
    storage_key: str,
    entry: dict[str, Any],
    *,
    now: datetime,
    max_items: int = _RING_BUFFER_MAX_ITEMS,
    hourly_rate_cap: int | None = None,
) -> bool:
    """Persist one bounded JSON record into ``runtime_metadata`` with 48h TTL pruning."""
    tx = getattr(runtime, "transaction", None)
    if not callable(tx):
        return False
    cutoff = stamp(now - timedelta(hours=_RING_BUFFER_RETENTION_HOURS))
    hour_cutoff = stamp(now - timedelta(hours=1))
    now_s = stamp(now)
    cap = max(16, int(max_items))
    try:
        with runtime.transaction() as conn:
            row = conn.execute(
                "SELECT value FROM runtime_metadata WHERE key = ?",
                (storage_key,),
            ).fetchone()
            existing: list[dict[str, Any]] = []
            if row is not None:
                try:
                    parsed = json.loads(row["value"])
                    if isinstance(parsed, dict) and isinstance(parsed.get("items"), list):
                        existing = [
                            item for item in parsed["items"]
                            if isinstance(item, dict) and str(item.get("at") or "") >= cutoff
                        ]
                except (TypeError, ValueError, json.JSONDecodeError):
                    existing = []
            dedup_id = str(entry.get("id") or "").strip()
            if dedup_id:
                existing = [item for item in existing if str(item.get("id") or "") != dedup_id]
            if hourly_rate_cap is not None and hourly_rate_cap > 0:
                recent_hour_count = sum(
                    1 for item in existing if hour_cutoff <= str(item.get("at") or "") <= now_s
                )
                if recent_hour_count >= hourly_rate_cap:
                    return True
            existing.append(entry)
            epoch_min = datetime.min.replace(tzinfo=timezone.utc)
            existing.sort(key=lambda item: _parse_iso_utc(item.get("at")) or epoch_min)
            existing = existing[-cap:]
            conn.execute(
                """INSERT INTO runtime_metadata(key, value) VALUES (?, ?)
                   ON CONFLICT(key) DO UPDATE SET value = excluded.value""",
                (storage_key, encode({"items": existing})),
            )
        bump_homeostasis_epoch(runtime)
        return True
    except Exception:
        return False


def _read_ring_records(
    runtime,
    storage_key: str,
    *,
    window_start: datetime,
    window_end: datetime,
) -> list[dict[str, Any]]:
    read_one = getattr(runtime, "read_one", None)
    if not callable(read_one):
        return []
    try:
        row = read_one("SELECT value FROM runtime_metadata WHERE key = ?", (storage_key,))
    except Exception:
        return []
    if row is None:
        return []
    try:
        parsed = json.loads(row["value"])
    except (TypeError, ValueError, json.JSONDecodeError):
        return []
    items = parsed.get("items") if isinstance(parsed, dict) else None
    if not isinstance(items, list):
        return []
    start_utc = normalize_utc(window_start, field="ring start")
    end_utc = normalize_utc(window_end, field="ring end")
    result: list[dict[str, Any]] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        ts = _parse_iso_utc(item.get("at"))
        if ts is None or not (start_utc <= ts <= end_utc):
            continue
        result.append({**item, "_ts": ts})
    return result


def record_chat_load_signal(
    runtime,
    owner_key: str,
    *,
    chat_load: str,
    at: datetime,
    turn_id: str = "",
) -> bool:
    """Record one ``<pc_meta>.state_delta.chat_load`` piggyback sample (zero schema migration).

    Segregates ``soothing`` into a dedicated hourly-throttled buffer so rapid soothing
    spam can never evict earlier ``engaged`` / ``taxing`` load tags.
    """
    clean_load = normalize_chat_load(chat_load)
    if not clean_load or not owner_key:
        return False
    now = normalize_utc(at, field="chat_load time")
    entry = {
        "at": stamp(now),
        "chat_load": clean_load,
        "id": str(turn_id or "").strip()[:128],
    }
    if clean_load == "soothing":
        return _append_ring_record(
            runtime,
            f"{CHAT_LOAD_SOOTHING_META_PREFIX}{owner_key}",
            entry,
            now=now,
            max_items=_RING_BUFFER_MAX_ITEMS,
            hourly_rate_cap=_SOOTHING_HOURLY_RING_CAP,
        )
    return _append_ring_record(
        runtime,
        f"{CHAT_LOAD_META_PREFIX}{owner_key}",
        entry,
        now=now,
        max_items=_CHAT_LOAD_EFFORT_MAX_ITEMS,
    )


def read_chat_load_signals(
    runtime,
    owner_key: str,
    *,
    window_start: datetime,
    window_end: datetime,
) -> list[dict[str, Any]]:
    """Read persisted ``chat_load`` samples across effort and soothing channels."""
    if not owner_key:
        return []
    load_items = _read_ring_records(
        runtime,
        f"{CHAT_LOAD_META_PREFIX}{owner_key}",
        window_start=window_start,
        window_end=window_end,
    )
    soothing_items = _read_ring_records(
        runtime,
        f"{CHAT_LOAD_SOOTHING_META_PREFIX}{owner_key}",
        window_start=window_start,
        window_end=window_end,
    )
    merged = [*load_items, *soothing_items]
    merged.sort(key=lambda item: item["_ts"])
    return merged


def record_cep_homeostasis_event(
    runtime,
    owner_key: str,
    event_or_dict: Any,
    *,
    at: datetime | None = None,
) -> bool:
    """Persist one CEP v2.5 ``activity.interaction`` homeostasis credit (end/start phases)."""
    if not owner_key:
        return False
    if hasattr(event_or_dict, "to_dict") and callable(event_or_dict.to_dict):
        payload = event_or_dict.to_dict()
    elif isinstance(event_or_dict, Mapping):
        payload = dict(event_or_dict)
    else:
        return False

    phase = str(payload.get("phase") or "").strip().lower()
    # Credit settled activities on "end" (or explicit standalone signals with phase="").
    if phase not in ("end", ""):
        return False
    domain = str(payload.get("domain") or "").strip().lower()
    if not domain:
        return False

    raw_ts = payload.get("occurred_at")
    if at is not None:
        now = normalize_utc(at, field="cep activity time")
    else:
        ts_val = _optional_finite_float(raw_ts)
        if ts_val is not None:
            try:
                now = datetime.fromtimestamp(ts_val, tz=timezone.utc)
            except (ValueError, OverflowError, OSError):
                now = datetime.now(timezone.utc)
        else:
            now = datetime.now(timezone.utc)

    meta = payload.get("metadata") if isinstance(payload.get("metadata"), Mapping) else {}
    res = payload.get("result") if isinstance(payload.get("result"), Mapping) else {}
    outcome = str(res.get("outcome") or meta.get("outcome") or "").strip().lower()
    mood_tone = str(meta.get("mood_tone") or "").strip().lower()
    outing_kind = str(meta.get("outing_kind") or "").strip().lower()
    intensity = str(meta.get("intensity") or "").strip().lower()
    mode = str(meta.get("mode") or "").strip().lower()
    activity = str(meta.get("activity") or "").strip().lower()
    session_id = str(payload.get("session_id") or payload.get("event_id") or "").strip()[:120]
    room_id = str(meta.get("room_id") or session_id).strip()[:120]
    ext_id = str(payload.get("extension_id") or "").strip()[:120]
    dedup_id = f"{ext_id}:{domain}:{session_id}" if session_id else ""

    entry = {
        "id": dedup_id,
        "at": stamp(now),
        "domain": domain,
        "session_id": session_id,
        "room_id": room_id,
        "outing_kind": outing_kind,
        "intensity": intensity,
        "mode": mode,
        "activity": activity,
        "outcome": outcome,
        "mood_tone": mood_tone,
    }
    credit = classify_shared_activity(
        domain,
        metadata={
            "outing_kind": outing_kind,
            "intensity": intensity,
            "mode": mode,
            "activity": activity,
        },
        outcome=outcome,
        mood_tone=mood_tone,
    )
    if credit.effort_credit <= 0.0 and credit.recovery_dose <= 0.0 and credit.engagement_credit <= 0.0:
        return False
    if credit.effort_credit > 0.0:
        return _append_ring_record(
            runtime,
            f"{CEP_ACTIVITY_META_PREFIX}{owner_key}",
            entry,
            now=now,
            max_items=_CEP_EFFORT_MAX_ITEMS,
        )
    return _append_ring_record(
        runtime,
        f"{CEP_RECOVERY_META_PREFIX}{owner_key}",
        entry,
        now=now,
        max_items=_RING_BUFFER_MAX_ITEMS,
        hourly_rate_cap=_CEP_RECOVERY_HOURLY_RING_CAP,
    )


def read_cep_homeostasis_events(
    runtime,
    owner_key: str,
    *,
    window_start: datetime,
    window_end: datetime,
) -> list[dict[str, Any]]:
    """Read recorded CEP v2.5 ``activity.interaction`` homeostasis entries across effort & recovery queues."""
    if not owner_key:
        return []
    effort_items = _read_ring_records(
        runtime,
        f"{CEP_ACTIVITY_META_PREFIX}{owner_key}",
        window_start=window_start,
        window_end=window_end,
    )
    recovery_items = _read_ring_records(
        runtime,
        f"{CEP_RECOVERY_META_PREFIX}{owner_key}",
        window_start=window_start,
        window_end=window_end,
    )
    merged: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for item in (*effort_items, *recovery_items):
        item_id = str(item.get("id") or "").strip()
        if item_id:
            if item_id in seen_ids:
                continue
            seen_ids.add(item_id)
        merged.append(item)
    merged.sort(key=lambda item: item["_ts"])
    return merged


def make_cep_activity_homeostasis_hook(runtime, owner_key_resolver):
    """Create a pure-domain ``ActivityEventBus`` subscriber callback feeding homeostasis."""

    def _on_activity(payload: Mapping[str, Any]) -> bool:
        if not isinstance(payload, Mapping):
            return False
        phase = str(payload.get("phase") or "").strip().lower()
        if phase == "start":
            if owner_key_resolver(payload):
                bump_homeostasis_epoch(runtime)
                return True
            return False
        owner_key = owner_key_resolver(payload)
        if not owner_key:
            return False
        return record_cep_homeostasis_event(runtime, str(owner_key), payload)

    return _on_activity


__all__ = [
    "BORBELY_SLEEP_TAU_HOURS",
    "BORBELY_WAKE_TAU_HOURS",
    "CEP_ACTIVITY_META_PREFIX",
    "CHAT_LOAD_ENGAGEMENT_WEIGHTS",
    "CHAT_LOAD_LEVELS",
    "CHAT_LOAD_META_PREFIX",
    "CHAT_LOAD_SOOTHING_META_PREFIX",
    "CHAT_LOAD_STRAIN_WEIGHTS",
    "CIRCADIAN_12H_ACROPHASE_HOUR",
    "CIRCADIAN_12H_HARMONIC_AMPLITUDE",
    "CIRCADIAN_24H_ACROPHASE_HOUR",
    "CO_REGULATION_DAILY_CAP",
    "CO_REGULATION_HOURLY_CAP",
    "CO_REGULATION_TURN_DOSE",
    "DEFAULT_CHAT_BURST_MAX_BUBBLES",
    "DEFAULT_CHAT_BURST_MAX_SPAN_SECONDS",
    "DEFAULT_CHAT_BURST_WINDOW_SECONDS",
    "DEFAULT_CHAT_LOAD",
    "DEFAULT_HOMEOSTASIS_CONFIG",
    "ENGAGEMENT_BONUS_MAX",
    "IDLE_ENERGY_BUCKET_TARGETS",
    "IDLE_NO_UPWARD_ENERGY_PERIODS",
    "LEISURE_HOURLY_CAP",
    "NAP_PROPENSITY_THRESHOLD",
    "NAP_STRAIN_RELIEF_CAP",
    "NEUTRAL_MOOD_TIDE",
    "REST_ACTIVITY_RECOVERY_CAP",
    "STRAIN_BASE_DECAY_PER_HOUR",
    "STRAIN_ELASTICITY_BETA",
    "STRAIN_QUALITY_FREE_THRESHOLD",
    "TIMELINE_CALENDAR_EFFORT_RATE",
    "TIMELINE_CALENDAR_ENGAGEMENT_RATE",
    "TIMELINE_CALENDAR_RECOVERY_RATE",
    "TIMELINE_GROUP_ENGAGEMENT_IMPULSE",
    "TIMELINE_GROUP_STRAIN_IMPULSE",
    "TIMELINE_NAP_RECOVERY_RATE",
    "TIMELINE_READING_ENGAGEMENT_RATE",
    "TIMELINE_READING_STRAIN_RATE",
    "TIMELINE_SHARED_EFFORT_IMPULSE",
    "TIMELINE_SHARED_ENGAGEMENT_IMPULSE",
    "WORKLOAD_ENGAGEMENT_WEIGHT",
    "WORKLOAD_STRAIN_WEIGHT",
    "CalendarActivityProfile",
    "HomeostasisConfig",
    "HomeostasisEvent",
    "HomeostasisSnapshot",
    "MoodTide",
    "SharedActivityCredit",
    "afternoon_dip_propensity",
    "apply_bounded_recovery",
    "apply_idle_homeostasis_decay",
    "bimodal_circadian_alertness",
    "bump_homeostasis_epoch",
    "classify_calendar_activity",
    "classify_shared_activity",
    "compute_borbely_episode_pressure",
    "compute_mood_tide",
    "derive_energy_attractor",
    "dual_track_sleep_quality_range",
    "elastic_relaxation_rate",
    "engagement_sleep_quality_bonus",
    "evaluate_homeostasis_from_timeline",
    "evaluate_homeostasis_snapshot",
    "evolve_borbely_sleep_pressure",
    "evolve_engagement_interval",
    "evolve_strain_interval",
    "fold_private_bubble_turns",
    "homeostasis_epoch",
    "integrate_homeostasis_timeline",
    "integrate_homeostasis_timeline_detailed",
    "logistic_response_curve",
    "make_cep_activity_homeostasis_hook",
    "nap_propensity",
    "normalize_chat_load",
    "read_cep_homeostasis_events",
    "read_chat_load_signals",
    "record_cep_homeostasis_event",
    "record_chat_load_signal",
    "smooth_workload_sleep_extension",
]
