"""Role-level sleep pressure, recovery, workload and bounded sleep quality."""

from datetime import timedelta
import math

from companion_v2.execution.models import digest
from companion_v2.foundation.refs import normalize_utc
from companion_v2.role_work.models import RoleActivityState as State, RoleSleepReceipt


def actual_sleep_seconds(activity, now):
    receipt = activity.sleep
    recorded = receipt.slept_seconds if receipt else 0
    if activity.state is State.ACTIVE:
        now = normalize_utc(now, field="sleep observation")
        return min(172800, recorded + max(0, round((now - activity.updated_at).total_seconds())))
    if receipt:
        return recorded
    if activity.state in (State.COMPLETED, State.CANCELLED):
        return max(0, round((activity.updated_at - activity.started_at).total_seconds()))
    return 0


def _legacy_base_need(activity):
    if activity.work and activity.work.due_at:
        minutes = round((activity.work.due_at - activity.started_at).total_seconds() / 60)
        return max(1, min(1440, minutes))
    return 480


STALE_DISABLED_SLEEP_MINUTES = 24 * 60
NAP_MANUAL_MAX_MINUTES = 60
NAP_RELIEF_MAX = 14.0
NAP_RELIEF_RATE = 0.25
CIRCADIAN_DRIVE_MAX = 14.0
CIRCADIAN_TAU_MINUTES = 75.0
LATE_SLEEP_OVERSLEEP_SUPPRESS_MINUTES = 45
SLEEP_DEBT_HORIZON_DAYS = 14
SLEEP_DEBT_HEALTHY_NIGHT_RATIO = 0.90
SLEEP_DEBT_HEALTHY_NIGHT_DECAY = 0.30
SLEEP_DEBT_DAILY_DECAY_RATE = 0.15
SLEEP_DEBT_ZENO_SNAP_MINUTES = 5.0
SLEEP_PRESSURE_DEBT_WEIGHT = 0.08
SLEEP_PRESSURE_DEBT_MAX = 30.0
MANUAL_MAJOR_MIN_SLEPT_MINUTES = 240
_MANUAL_MAJOR_MIN_SLEPT_MINUTES = MANUAL_MAJOR_MIN_SLEPT_MINUTES
_PAUSED_MAJOR_MIN_SLEPT_SECONDS = 180 * 60


def is_nap_activity(activity) -> bool:
    """Return True for scheduled naps or short manual naps (<= 60m target)."""
    receipt = getattr(activity, "sleep", None)
    if receipt is None:
        return False
    return receipt.kind == "nap" or (receipt.kind == "manual" and receipt.target_minutes <= NAP_MANUAL_MAX_MINUTES)


def sleep_profile(episodes, *, workload_score, now, sleep_enabled=True):
    """Calculate current role physiology from durable sleep episodes and observations."""
    now = normalize_utc(now, field="sleep observation")
    episodes = sorted((item for item in episodes if item.state is not State.CANCELLED),
                      key=lambda item: (item.started_at, item.activity_id))
    horizon_cutoff = now - timedelta(days=SLEEP_DEBT_HORIZON_DAYS)
    debt = 0.0
    latest_major = None
    completed_naps = []
    prev_debt_ts = None
    for activity in episodes:
        if activity.state in (State.ACTIVE, State.PAUSED, State.PLANNED):
            if activity.state is State.PAUSED and not is_nap_activity(activity):
                paused_receipt = activity.sleep
                paused_base = paused_receipt.base_need_minutes if paused_receipt else _legacy_base_need(activity)
                # Only treat a paused sleep as a wake anchor after substantial real sleep;
                # a brief 5-10m interruption must never drop homeostatic sleep_pressure to 0.
                if actual_sleep_seconds(activity, now) >= max(
                    _PAUSED_MAJOR_MIN_SLEPT_SECONDS, round(paused_base * 60 * 0.5)
                ):
                    latest_major = activity
            continue
        receipt = activity.sleep
        base = receipt.base_need_minutes if receipt else _legacy_base_need(activity)
        slept = actual_sleep_seconds(activity, now) / 60
        quality = ((receipt.quality_min + receipt.quality_max) / 200) if receipt else 0.78
        in_horizon = activity.updated_at >= horizon_cutoff or activity.started_at >= horizon_cutoff
        if in_horizon and prev_debt_ts is not None and debt > 0.0:
            extra_gap_days = int(max(0.0, (activity.started_at - prev_debt_ts).total_seconds() / 86400.0 - 1.0))
            if extra_gap_days > 0:
                debt *= (1.0 - SLEEP_DEBT_DAILY_DECAY_RATE) ** extra_gap_days
                if debt <= SLEEP_DEBT_ZENO_SNAP_MINUTES:
                    debt = 0.0
        if is_nap_activity(activity):
            if in_horizon:
                debt = max(0.0, debt - slept * quality * 0.12)
                if 0.0 < debt <= SLEEP_DEBT_ZENO_SNAP_MINUTES:
                    debt = 0.0
                prev_debt_ts = activity.updated_at
            completed_naps.append((activity, slept, quality))
        elif receipt is not None and receipt.kind == "manual":
            # Manual sleep can only reduce (never inflate) sleep debt. Shorter catch-up
            # sleeps (< base_need or early-woken) credit supplemental recovery; full
            # manual sleeps (>= 4h) also anchor the major wake clock.
            if slept >= _MANUAL_MAJOR_MIN_SLEPT_MINUTES:
                latest_major = activity
            else:
                completed_naps.append((activity, slept, quality))
            if in_horizon:
                if (
                    receipt.target_minutes < base
                    or slept < base * SLEEP_DEBT_HEALTHY_NIGHT_RATIO
                    or base < _MANUAL_MAJOR_MIN_SLEPT_MINUTES
                ):
                    debt = max(0.0, debt - slept * quality * 0.5)
                else:
                    surplus_repay = min(debt, max(0.0, slept - base) * quality * 0.75)
                    debt = max(0.0, debt - surplus_repay)
                    debt *= (1.0 - SLEEP_DEBT_HEALTHY_NIGHT_DECAY)
                if 0.0 < debt <= SLEEP_DEBT_ZENO_SNAP_MINUTES:
                    debt = 0.0
                prev_debt_ts = activity.updated_at
        else:
            latest_major = activity
            if in_horizon:
                if slept >= base * SLEEP_DEBT_HEALTHY_NIGHT_RATIO:
                    if slept < base:
                        debt = debt * (1.0 - SLEEP_DEBT_HEALTHY_NIGHT_DECAY) + (base - slept)
                    else:
                        surplus_repay = min(debt, (slept - base) * quality * 0.75)
                        debt = max(0.0, debt - surplus_repay)
                        debt *= (1.0 - SLEEP_DEBT_HEALTHY_NIGHT_DECAY)
                else:
                    debt += max(0.0, base - slept)
                if 0.0 < debt <= SLEEP_DEBT_ZENO_SNAP_MINUTES:
                    debt = 0.0
                prev_debt_ts = activity.updated_at
        debt = min(720.0, max(0.0, debt))

    workload_score = max(0, min(100, int(workload_score)))
    latest = episodes[-1] if episodes else None
    active_episode = next((item for item in reversed(episodes) if item.state is State.ACTIVE), None)
    if prev_debt_ts is not None and debt > 0.0 and active_episode is None:
        tail_extra_days = int(max(0.0, (now - prev_debt_ts).total_seconds() / 86400.0 - 1.75))
        if tail_extra_days > 0:
            debt *= (1.0 - SLEEP_DEBT_DAILY_DECAY_RATE) ** tail_extra_days
            if debt <= SLEEP_DEBT_ZENO_SNAP_MINUTES:
                debt = 0.0
    if latest is None:
        awake_minutes = None
        pressure = None
    elif active_episode is not None:
        awake_minutes = 0
        pressure = 0
    else:
        # Anchor awake duration to the latest major sleep so daytime naps never reset
        # homeostatic sleep pressure to zero; naps instead provide bounded adenosine relief.
        anchor = latest_major if latest_major is not None else latest
        awake_minutes = max(0, round((now - anchor.updated_at).total_seconds() / 60))
        if not sleep_enabled and awake_minutes > STALE_DISABLED_SLEEP_MINUTES:
            # Automatic sleep is disabled and the last recorded sleep is stale;
            # do not report a pinned 100/100 sleep pressure as if the role were
            # suffering multi-day insomnia.
            return {"sleep_pressure": None, "sleep_debt_minutes": 0,
                    "workload_score": workload_score, "awake_minutes": None,
                    "has_sleep_history": False}
        nap_relief = 0.0
        if latest_major is not None:
            for nap_activity, slept, quality in completed_naps:
                if (nap_activity.started_at >= latest_major.started_at
                        and nap_activity.updated_at >= latest_major.updated_at):
                    nap_relief += slept * quality * NAP_RELIEF_RATE
            nap_relief = min(NAP_RELIEF_MAX, nap_relief)
        debt_pressure = min(SLEEP_PRESSURE_DEBT_MAX, debt * SLEEP_PRESSURE_DEBT_WEIGHT)
        raw_pressure = awake_minutes / 60 * 4.0 + debt_pressure + workload_score * 0.12 - nap_relief
        pressure = max(0, min(100, round(raw_pressure)))
    return {"sleep_pressure": pressure, "sleep_debt_minutes": round(debt),
            "workload_score": workload_score, "awake_minutes": awake_minutes,
            "has_sleep_history": latest is not None}


def sleep_quality_range(workload_score, sleep_debt_minutes, interruptions=0, early_interruptions=0):
    workload = max(0, min(100, int(workload_score)))
    debt = max(0, min(720, int(sleep_debt_minutes)))
    interruptions = max(0, min(20, int(interruptions)))
    early_interruptions = max(0, min(interruptions, int(early_interruptions)))
    penalty = workload * 0.18 + min(20, debt * 0.025) + interruptions * 7 + early_interruptions * 5
    lower = max(25, min(92, round(82 - penalty)))
    upper = max(lower + 3, min(98, round(95 - workload * 0.10 - min(12, debt * 0.015)
                                     - interruptions * 4 - early_interruptions * 3)))
    return lower, upper


def sleep_receipt(*, kind, base_need_minutes, target_minutes, workload_score, sleep_debt_minutes):
    quality_min, quality_max = sleep_quality_range(workload_score, sleep_debt_minutes)
    return RoleSleepReceipt(kind=kind, base_need_minutes=base_need_minutes,
        target_minutes=target_minutes, workload_score=workload_score,
        quality_min=quality_min, quality_max=quality_max)


def recommended_sleep_minutes(base_need_minutes, sleep_debt_minutes, workload_score):
    base = max(1, min(1440, int(base_need_minutes)))
    recovery = min(120, round(max(0, sleep_debt_minutes) * 0.45))
    workload = 30 if workload_score >= 80 else 15 if workload_score >= 55 else 0
    return min(1440, base + recovery + workload)


def adaptive_sleep_threshold_base(base_need_minutes: int = 480) -> float:
    """Scale base Process S threshold to configured sleep need so sleep + awake <= 24h."""
    base = max(1, min(1440, int(base_need_minutes)))
    healthy_awake_hours = max(10.0, (1440.0 - base) / 60.0)
    return max(44.0, min(60.0, healthy_awake_hours * 4.0 - 4.0))


def min_awake_for_night_sleep(base_need_minutes: int = 480) -> int:
    """Minimum awake duration before night-sleep readiness or Process C can trigger."""
    base = max(1, min(1440, int(base_need_minutes)))
    daily_awake = max(60, 1440 - base)
    return min(480, max(60, round(daily_awake * 0.5)))


def circadian_sleep_drive(
    delta_after_due_minutes: float,
    *,
    awake_minutes: int | None = None,
    base_need_minutes: int = 480,
) -> float:
    """Smooth saturating Borbely Process C restoring drive past nominal bedtime."""
    delta = max(0.0, float(delta_after_due_minutes))
    if delta <= 0.0:
        return 0.0
    if awake_minutes is not None and awake_minutes < min_awake_for_night_sleep(base_need_minutes):
        return 0.0
    return CIRCADIAN_DRIVE_MAX * (1.0 - math.exp(-delta / CIRCADIAN_TAU_MINUTES))


def night_sleep_ready(
    profile,
    *,
    base_need_minutes: int = 480,
    delta_after_due_minutes: float = 0.0,
):
    pressure = profile.get("sleep_pressure")
    if pressure is None:
        return True  # With no receipt history there is no pressure estimate to delay the first night.
    awake_minutes = profile.get("awake_minutes")
    if awake_minutes is not None and awake_minutes < min_awake_for_night_sleep(base_need_minutes):
        return False
    # Adapt the Process S threshold to the configured sleep duration so 8.5-9.5h sleepers
    # do not exceed a 24h cycle and drift forward every night at low workload.
    base_threshold = adaptive_sleep_threshold_base(base_need_minutes)
    min_threshold = min(48.0, max(36.0, base_threshold - 12.0))
    threshold = max(
        min_threshold,
        base_threshold
        - profile.get("workload_score", 0) * 0.12
        - profile.get("sleep_debt_minutes", 0) * 0.035,
    )
    circadian = circadian_sleep_drive(
        delta_after_due_minutes,
        awake_minutes=awake_minutes,
        base_need_minutes=base_need_minutes,
    )
    effective_pressure = min(100.0, float(pressure) + circadian)
    return effective_pressure >= threshold


NAP_WINDOW_START_MINUTES = 660
NAP_WINDOW_END_MINUTES = 960


def in_nap_window(local_minutes):
    return NAP_WINDOW_START_MINUTES <= local_minutes < NAP_WINDOW_END_MINUTES


def nap_ready(profile, *, local_minutes):
    pressure = profile.get("sleep_pressure")
    return (profile.get("has_sleep_history") is True and profile.get("awake_minutes") is not None
            and profile["awake_minutes"] >= 300 and in_nap_window(local_minutes)
            and pressure is not None and pressure >= 38
            and (profile.get("workload_score", 0) >= 40 or profile.get("sleep_debt_minutes", 0) >= 90))


def oversleep_extension(activity, *, sleep_debt_minutes, roll=None, late_start_minutes=0):
    """A single, repeatable snooze extension; high debt/workload makes it likelier."""
    receipt = activity.sleep
    if (receipt is None or receipt.oversleep_minutes or is_nap_activity(activity)
            or late_start_minutes > LATE_SLEEP_OVERSLEEP_SUPPRESS_MINUTES):
        return 0
    chance = min(70, 8 + min(30, sleep_debt_minutes // 10)
                 + receipt.workload_score // 4 + receipt.interruptions * 8)
    if roll is None:
        roll = int(digest([activity.activity_id, "oversleep"])[:8], 16) % 100
    if roll >= chance:
        return 0
    return 30 if chance >= 45 else 15
