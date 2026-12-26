"""Single-source role timezone policy and sleep-schedule consistency checks.

Resolves whether a role's sleep/wake rhythm, state board, meals and proactive
clock follow the user/relationship's local timezone (``follow_user``) or run on
the role's own configured city timezone (``role_city``), while preserving full
backward compatibility for installations that explicitly configured a role
timezone before ``timezone_mode`` existed.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from companion_v2.foundation.refs import RoleOwnerRef

DEFAULT_TIMEZONE = "Asia/Shanghai"
TIMEZONE_MODES = ("follow_user", "role_city")
DEFAULT_TIMEZONE_MODE = "follow_user"


@dataclass(frozen=True)
class RoleTimezonePolicy:
    """Resolved timezone authority for one private role context."""

    configured_mode: str
    effective_mode: str
    mode_explicit: bool
    user_timezone: str
    configured_role_timezone: str
    effective_role_timezone: str
    is_cross_timezone: bool

    def document(self):
        return {
            "timezone_mode": self.effective_mode,
            "configured_mode": self.configured_mode,
            "mode_explicit": self.mode_explicit,
            "user_timezone": self.user_timezone,
            "configured_role_timezone": self.configured_role_timezone,
            "effective_role_timezone": self.effective_role_timezone,
            "role_timezone": self.effective_role_timezone,
            "is_cross_timezone": self.is_cross_timezone,
        }


def valid_timezone(name):
    if not isinstance(name, str) or not name.strip() or len(name.strip()) > 128:
        return None
    cleaned = name.strip()
    try:
        ZoneInfo(cleaned)
    except Exception:
        return None
    return cleaned


def normalize_timezone_mode(value, *, fallback=DEFAULT_TIMEZONE_MODE):
    cleaned = str(value or "").strip().lower()
    if cleaned in TIMEZONE_MODES:
        return cleaned
    return fallback


def _read_user_timezone(store, context):
    if store is None or context is None:
        return None
    try:
        from companion_v2.configuration.models import ConfigLayer, ConfigTarget
        from companion_v2.proactive.configuration import (
            GROUP as CONTACT_GROUP,
            ContactConfigurationOwner,
            configuration_fields as contact_fields,
            target_for as contact_target_for,
        )

        owner = ContactConfigurationOwner(store)
        fields = contact_fields()
        try:
            target = contact_target_for(context)
        except Exception:
            scope = getattr(context, "scope", None)
            role = getattr(getattr(context, "role_binding", None), "role", None)
            installation_id = getattr(scope, "installation_id", None)
            if not installation_id:
                return None
            target = ConfigTarget(installation_id, ConfigLayer.INSTALLATION, role)
        snapshot = owner.read(target, fields)
        field = snapshot.fields.get(CONTACT_GROUP + ".quiet_timezone")
        return valid_timezone(field.value if field is not None else None)
    except Exception:
        return None


def _read_life_snapshot(store, context):
    if store is None or context is None:
        return None
    try:
        from .configuration import LifeConfigurationOwner, configuration_fields, target_for

        return LifeConfigurationOwner(store).read(target_for(context), configuration_fields())
    except Exception:
        return None


def _read_planning_timezone_field(store, context):
    if store is None or context is None:
        return None, False
    try:
        from companion_v2.role_work.state.configuration import (
            GROUP as STATE_GROUP,
            StateConfigurationOwner,
            configuration_fields as state_fields,
            target_for as state_target_for,
        )

        snapshot = StateConfigurationOwner(store).read(state_target_for(context), state_fields())
        field = snapshot.fields.get(STATE_GROUP + ".planning_timezone")
        if field is None:
            return None, False
        return valid_timezone(field.value), field.source is not None
    except Exception:
        return None, False


def _snapshot_field(snapshot, field_id):
    fields = getattr(snapshot, "fields", None)
    if isinstance(fields, Mapping):
        return fields.get(field_id)
    return None


def resolve_role_timezone_policy(
    runtime,
    context,
    *,
    user_timezone=None,
    life_snapshot=None,
    life_settings=None,
    planning_timezone=None,
):
    """Resolve the single effective timezone policy for a role/window pair."""
    store = getattr(runtime, "configuration_store", runtime) if runtime is not None else None
    user_tz = valid_timezone(user_timezone) or _read_user_timezone(store, context) or DEFAULT_TIMEZONE

    snapshot = life_snapshot if life_snapshot is not None else _read_life_snapshot(store, context)
    mode_field = _snapshot_field(snapshot, "role.life.timezone_mode")
    sleep_tz_field = _snapshot_field(snapshot, "role.life.sleep_timezone")
    life_tz_field = _snapshot_field(snapshot, "role.life.timezone")

    mode_explicit = mode_field is not None and getattr(mode_field, "source", None) is not None
    raw_mode = mode_field.value if mode_field is not None else None
    if raw_mode is None and isinstance(life_settings, Mapping):
        raw_mode = life_settings.get("timezone_mode")
        if str(raw_mode or "").strip().lower() in TIMEZONE_MODES:
            mode_explicit = True
    configured_mode = normalize_timezone_mode(raw_mode)

    sleep_tz_explicit = sleep_tz_field is not None and getattr(sleep_tz_field, "source", None) is not None
    sleep_tz = valid_timezone(sleep_tz_field.value if sleep_tz_field is not None else None)
    if sleep_tz is None and isinstance(life_settings, Mapping):
        sleep_tz = valid_timezone(life_settings.get("sleep_timezone"))

    life_tz_explicit = life_tz_field is not None and getattr(life_tz_field, "source", None) is not None
    life_tz = valid_timezone(life_tz_field.value if life_tz_field is not None else None)
    if life_tz is None and isinstance(life_settings, Mapping):
        life_tz = valid_timezone(life_settings.get("timezone"))

    plan_tz = valid_timezone(planning_timezone)
    plan_tz_explicit = False
    if plan_tz is None:
        plan_tz, plan_tz_explicit = _read_planning_timezone_field(store, context)
    elif plan_tz != DEFAULT_TIMEZONE:
        plan_tz_explicit = True

    configured_role_tz = sleep_tz or life_tz or plan_tz or user_tz

    if mode_explicit:
        effective_mode = configured_mode
        if effective_mode == "follow_user":
            effective_role_tz = user_tz
        else:
            effective_role_tz = configured_role_tz
    else:
        # Backward compatibility: honor explicit cross-timezone configurations
        # created before ``timezone_mode`` existed, while defaulting new or
        # same-timezone installations to ``follow_user``.
        if sleep_tz_explicit and sleep_tz and sleep_tz != user_tz:
            effective_mode = "role_city"
            effective_role_tz = sleep_tz
        elif plan_tz_explicit and plan_tz and plan_tz != user_tz:
            effective_mode = "role_city"
            effective_role_tz = plan_tz
        elif life_tz_explicit and life_tz and life_tz != user_tz:
            effective_mode = "role_city"
            effective_role_tz = life_tz
        else:
            effective_mode = "follow_user"
            effective_role_tz = user_tz

    return RoleTimezonePolicy(
        configured_mode=configured_mode,
        effective_mode=effective_mode,
        mode_explicit=mode_explicit,
        user_timezone=user_tz,
        configured_role_timezone=configured_role_tz,
        effective_role_timezone=effective_role_tz,
        is_cross_timezone=(effective_role_tz != user_tz),
    )


def _has_config_store(runtime):
    if runtime is None:
        return False
    store = getattr(runtime, "configuration_store", runtime)
    return callable(getattr(store, "read_one", None)) or callable(getattr(store, "read_all", None))


def _coerce_policy(runtime_or_policy, context=None, **resolve_kwargs):
    if isinstance(runtime_or_policy, RoleTimezonePolicy):
        return runtime_or_policy
    if context is None or not _has_config_store(runtime_or_policy):
        return None
    return resolve_role_timezone_policy(runtime_or_policy, context, **resolve_kwargs)


def effective_conversation_timezone(
    runtime_or_policy,
    configured_calendar_tz=None,
    *,
    context=None,
    fallback=DEFAULT_TIMEZONE,
    return_policy=False,
):
    """Resolve the effective foreground conversation/calendar timezone.

    Works identically for ``ScopeKind.PRIVATE`` and ``ScopeKind.GROUP`` because
    ``role.life.timezone_mode`` is role-shared and ``quiet_timezone`` inherits
    from the installation layer. Returns ``policy.effective_role_timezone``
    whenever ``follow_user`` applies, while preserving legacy explicit
    ``calendar_timezone`` overrides when ``timezone_mode`` has never been set.
    """
    policy = _coerce_policy(runtime_or_policy, context)
    configured = valid_timezone(configured_calendar_tz)
    if policy is not None and policy.effective_mode == "follow_user":
        if (policy.mode_explicit or configured is None
                or configured == policy.user_timezone or configured == DEFAULT_TIMEZONE):
            effective = policy.effective_role_timezone
        else:
            effective = configured
    else:
        effective = (
            configured
            or (policy.effective_role_timezone if policy is not None else None)
            or valid_timezone(fallback)
            or DEFAULT_TIMEZONE
        )
    return (effective, policy) if return_policy else effective


def effective_planning_timezone(
    runtime_or_policy,
    configured_planning_tz=None,
    *,
    context=None,
    fallback=DEFAULT_TIMEZONE,
    return_policy=False,
):
    """Resolve the effective planning/schedule/patrol/outfit timezone.

    Returns ``policy.effective_role_timezone`` whenever ``follow_user`` applies
    so daily/horizon planning slots, state patrols, daily outfits, and routine
    reservations stay aligned with the role's lived clock across private and
    group scopes.
    """
    policy = _coerce_policy(
        runtime_or_policy,
        context,
        planning_timezone=configured_planning_tz,
    )
    configured = valid_timezone(configured_planning_tz)
    if policy is not None and policy.effective_mode == "follow_user":
        if (policy.mode_explicit or configured is None
                or configured == policy.user_timezone or configured == DEFAULT_TIMEZONE):
            effective = policy.effective_role_timezone
        else:
            effective = configured
    else:
        effective = (
            configured
            or (policy.effective_role_timezone if policy is not None else None)
            or valid_timezone(fallback)
            or DEFAULT_TIMEZONE
        )
    return (effective, policy) if return_policy else effective


def effective_sleep_settings(runtime, context, settings, *, life_snapshot=None, user_timezone=None):
    """Return a copy of ``role.life`` settings with effective timezone policy unified."""
    raw_planning_tz = settings.get("planning_timezone") if isinstance(settings, Mapping) else None
    policy = resolve_role_timezone_policy(
        runtime,
        context,
        user_timezone=user_timezone,
        life_snapshot=life_snapshot,
        life_settings=settings,
        planning_timezone=raw_planning_tz,
    )
    resolved = dict(settings)
    resolved["timezone_mode"] = policy.effective_mode
    resolved["sleep_timezone"] = policy.effective_role_timezone
    resolved["effective_role_timezone"] = policy.effective_role_timezone
    resolved["user_timezone"] = policy.user_timezone
    if policy.effective_mode == "follow_user":
        if (
            policy.mode_explicit
            or valid_timezone(resolved.get("timezone")) in (None, policy.user_timezone, DEFAULT_TIMEZONE)
        ):
            resolved["timezone"] = policy.effective_role_timezone
        resolved["planning_timezone"] = effective_planning_timezone(
            policy, resolved.get("planning_timezone"),
        )
        resolved["calendar_timezone"] = effective_conversation_timezone(
            policy, resolved.get("calendar_timezone"),
        )
    return resolved, policy


def _parse_iso(value):
    if isinstance(value, datetime):
        return value if value.tzinfo is not None else None
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    return parsed if parsed.tzinfo is not None else None


def is_night_sleep_consistent_with_schedule(
    started_at,
    *,
    sleep_timezone,
    sleep_time,
    sleep_variation_minutes=20,
    sleep_window_minutes=120,
    owner=None,
):
    """True when an automatic night sleep's start instant matches the current timezone schedule.

    A legitimate ``daily-sleep-*`` episode starts near its scheduled bedtime in
    ``sleep_timezone`` (allowing generous variation, early coverage, and grace).
    If the operator switched ``sleep_timezone`` or ``timezone_mode`` while an
    older timezone's night sleep was active, ``started_at`` lands hours outside
    the current timezone's bedtime band and must be reconciled rather than
    producing a bogus deep-night wake-up.
    """
    started = _parse_iso(started_at)
    tz_name = valid_timezone(sleep_timezone)
    if started is None or tz_name is None:
        return True
    try:
        bedtime = time.fromisoformat(str(sleep_time))
    except (TypeError, ValueError):
        return True
    zone = ZoneInfo(tz_name)
    local_day = started.astimezone(zone).date()
    variation = max(0, min(120, int(sleep_variation_minutes or 0)))
    window = max(0, min(360, int(sleep_window_minutes or 0)))
    early_tolerance = timedelta(hours=4)
    late_tolerance = timedelta(minutes=max(120, window) + 180)
    started_utc = started.astimezone(timezone.utc)

    from .scheduling import bedtime_at

    for offset in (-1, 0, 1):
        candidate_day = local_day + timedelta(days=offset)
        if isinstance(owner, RoleOwnerRef):
            anchor = bedtime_at(owner, candidate_day, tz_name, bedtime, variation)
            lower = anchor - early_tolerance
            upper = anchor + late_tolerance
        else:
            anchor = datetime.combine(candidate_day, bedtime, tzinfo=zone).astimezone(timezone.utc)
            lower = anchor - early_tolerance - timedelta(minutes=variation)
            upper = anchor + late_tolerance + timedelta(minutes=variation)
        if lower <= started_utc <= upper:
            return True
    return False


def _role_owner_for_context(context):
    try:
        scope = context.scope
        return RoleOwnerRef(scope.installation_id, scope.bot_id, context.role_binding.role.subject_id)
    except AttributeError:
        return None


def sleep_receipt_plausible_for_wake(
    runtime,
    context,
    sleep_record,
    *,
    policy=None,
    life_settings=None,
):
    """Check whether a completed/active sleep receipt matches the current timezone schedule.

    Only evaluates automatic scheduled night sleeps (``daily-sleep-*`` or
    ``kind == "night"`` when automatic sleep is enabled). Short naps, manual
    sleeps, and synthetic test receipts without automatic sleep configuration
    remain untouched.
    """
    if sleep_record is None:
        return True

    request_id = ""
    sleep_kind = ""
    started_at = None

    if isinstance(sleep_record, Mapping):
        if "sleep_execution" in sleep_record and isinstance(sleep_record["sleep_execution"], Mapping):
            sleep_record = sleep_record["sleep_execution"]
        elif "body_sleep" in sleep_record and isinstance(sleep_record["body_sleep"], Mapping):
            body = sleep_record["body_sleep"]
            last = body.get("last_completed") if isinstance(body.get("last_completed"), Mapping) else None
            sleep_record = last or body
        sleep_kind = str(sleep_record.get("kind") or "").strip().lower()
        request_id = str(sleep_record.get("request_id") or "").strip()
        started_at = _parse_iso(sleep_record.get("started_at"))
    else:
        work = getattr(sleep_record, "work", None)
        receipt = getattr(sleep_record, "sleep", None)
        request_id = str(getattr(work, "request_id", "") or "").strip()
        sleep_kind = str(getattr(receipt, "kind", "") or "").strip().lower()
        started_at = _parse_iso(getattr(sleep_record, "started_at", None))

    if sleep_kind in ("nap", "manual"):
        return True

    is_scheduled_night = request_id.startswith("daily-sleep-") or sleep_kind == "night"
    if not is_scheduled_night or started_at is None:
        return True

    settings = life_settings
    if settings is None and runtime is not None and context is not None:
        store = getattr(runtime, "configuration_store", runtime)
        snapshot = _read_life_snapshot(store, context)
        if snapshot is not None:
            try:
                from .configuration import values as life_values

                settings = life_values(snapshot)
            except Exception:
                settings = None
    if not isinstance(settings, Mapping):
        return True
    if not request_id.startswith("daily-sleep-") and not settings.get("sleep_enabled", False):
        return True

    resolved_policy = policy or resolve_role_timezone_policy(runtime, context, life_settings=settings)
    return is_night_sleep_consistent_with_schedule(
        started_at,
        sleep_timezone=resolved_policy.effective_role_timezone,
        sleep_time=settings.get("sleep_time", "00:30"),
        sleep_variation_minutes=settings.get("sleep_variation_minutes", 20),
        sleep_window_minutes=settings.get("sleep_window_minutes", 120),
        owner=_role_owner_for_context(context),
    )
