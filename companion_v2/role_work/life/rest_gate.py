"""Rest reply gate and wake-after backlog over the role's own sleep receipts.

V1 (``astrbot_plugin_private_companion/user_rest_gate.py`` plus the rest-gate
block in ``main.py``) stopped a passive reply inside the event task while the
character was asleep and decided, by probability or by a small model judgement,
whether to wake up for that message; a message that was not answered went into a
per-user ``rest_reply_backlog`` that the next reply injected once.

V2 owns its timers in ``conversation_flows``, so the same intent is expressed as
a *deferral* the host adds to ``due_at`` while accepting the input (the T52
busy-gate wording). Nothing here sleeps, queues, seals, dispatches or sends, and
nothing here reorders a part that was already dispatched. The deferral is
bounded by ``MAX_DEFER_SECONDS``, which is also the ceiling
``ConversationFlow.accept`` and ``deadline_for_deferral`` accept, so a rest
deferral can never make a batch reach ``deadline_elapsed``.

What V1 stopped and V2 only postpones is recorded here as an honest design
difference: V2 never silently swallows an accepted message, so "kept sleeping"
means "answered as late as the durable timer allows", and the admitted inputs
stay in their own batch.

The sleepy signal is the role's *actual* sleep receipt -- the active
``role_activities`` row written by ``role_work/life/runtime.py`` and completed by
``life/body_clock.py`` -- parsed with the shared ``role_work.codec``. The planned
wake comes from that same receipt's ``work.due_at``. ``role_work/state``'s
``busy`` field and any platform online status are deliberately not consulted:
they are reported material for a reply, never an automatic reason to withhold
one (``state/maintenance.py`` and ``conversation/life_context.py``). No model is
called here at all: the judgement is injected by the caller, and an unavailable
or unknown judgement always keeps the role asleep.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, time, timedelta, timezone
import json
import logging
import random
import re
from typing import Any
import zoneinfo

from companion_v2.configuration.models import ConfigurationError
from companion_v2.decision.turn_intent_bundle import coerce_turn_intent_bundle, has_hard_crisis_signal
from companion_v2.execution.models import digest, encode, stamp
from companion_v2.foundation.refs import ScopeKind, normalize_utc
from companion_v2.role_work.codec import activity_from_json
from companion_v2.role_work.models import RoleActivityState as ActivityState
from companion_v2.role_work.state.ownership import role_owner
from .rest_actions import (
    DEFAULT_REST_SLEEP_ACTION,
    REST_SLEEP_ACTION_HOLD,
    REST_SLEEP_ACTIONS,
    normalize_rest_sleep_action,
)

logger = logging.getLogger(__name__)


GROUP = "role.life"
OWNER = "role.life.settings"
GROUP_SLEEP_MUTE_WAKE_MODES = ("none", "mention", "urgent_mention")
GROUP_SLEEP_MUTE_REASON = "role_sleeping_group_muted"
# One durable wait per accepted batch. The value is the same ceiling
# ``ConversationFlow.accept`` validates and ``deadline_for_deferral`` extends by,
# so a rest deferral is always expressible and never outlives its own deadline.
MAX_DEFER_SECONDS = 900
# V1 read ``rest_backlog_max_messages`` with only a lower bound; the registered
# upper bound also caps the stored document.
MAX_BACKLOG_ENTRIES = 32
MAX_BACKLOG_TEXT_CHARS = 180
BACKLOG_TTL = timedelta(hours=18)
MAX_SLEEP_RECEIPTS = 8
MODES = ("probability", "llm")
# V1 ``plugin_bootstrap`` accepted these aliases for the model-judgement mode.
MODE_ALIASES = {"model": "llm", "模型": "llm", "llm_judge": "llm", "llm-judge": "llm"}
DEFAULT_TIMEZONE = "Asia/Shanghai"
WINDOW_PATTERN = re.compile(r"(\d{1,2}):(\d{2})-(\d{1,2}):(\d{2})")
WINDOW_TRANSLATION = str.maketrans({"：": ":", "—": "-", "–": "-", "－": "-", "~": "-", "～": "-", "至": "-", "到": "-"})
WINDOW_SEPARATORS = re.compile(r"[,;；，、]+")
PREFIX = "role.life.rest_gate.v1:"

# The eight V1 rest-gate keys, with the V1 defaults
# (``_conf_schema.json`` + ``plugin_bootstrap.py``).
DEFAULTS = {
    "enable_rest_reply_simulation": False,
    "rest_sleep_action": DEFAULT_REST_SLEEP_ACTION,
    "rest_reply_mode": "probability",
    "rest_reply_probability": 18,
    "rest_reply_llm_threshold": 65,
    "rest_reply_active_windows": "23:00-08:30,12:20-13:40",
    "rest_reply_awake_grace_minutes": 30,
    "enable_rest_backlog_reply": True,
    "rest_backlog_max_messages": 4,
}
BOOLEAN_FIELDS = ("enable_rest_reply_simulation", "enable_rest_backlog_reply")
INTEGER_FIELDS = ("rest_reply_probability", "rest_reply_llm_threshold",
                  "rest_reply_awake_grace_minutes", "rest_backlog_max_messages")
TEXT_FIELDS = ("rest_sleep_action", "rest_reply_mode", "rest_reply_active_windows")
LIMITS = {
    "rest_reply_probability": (0, 100),
    "rest_reply_llm_threshold": (0, 100),
    "rest_reply_awake_grace_minutes": (0, 240),
    "rest_backlog_max_messages": (1, MAX_BACKLOG_ENTRIES),
}
REST_FIELDS = frozenset(DEFAULTS)
BACKLOG_INSTRUCTION = (
    "下面是角色休息期间到达、当时没有回复的私聊，按到达顺序列出，只作为醒来后的补看材料：不声称当时已经回过，不把整段休息说成没有收到消息，也不把它当成新请求重复索取信息。"
)


def normalize_mode(value):
    """V1 coerced unknown mode text to ``probability``; the read path keeps that."""
    mode = " ".join(str(value or "").split()).strip().lower()
    mode = MODE_ALIASES.get(mode, mode)
    return mode if mode in MODES else "probability"


def parse_windows(value):
    """``23:00-08:30,12:20-13:40`` as ``(start, end)`` minute pairs.

    Faithful to V1 ``proactive_engine._parse_window_minutes``: separators are
    normalized, hours are taken modulo 24, and an end that is not after its start
    is read as crossing midnight (``end += 24 * 60``), which is what makes the
    V1 default windows work at all. An empty value means "no restriction".
    """
    compact = re.sub(r"\s+", "", str(value or ""))
    if not compact:
        return ()
    result = []
    for part in WINDOW_SEPARATORS.split(compact.translate(WINDOW_TRANSLATION)):
        if not part:
            continue
        match = WINDOW_PATTERN.fullmatch(part)
        if match is None:
            raise ConfigurationError("rest_gate_settings_invalid", "rest windows must look like 23:00-08:30")
        start_hour, start_minute, end_hour, end_minute = (int(item) for item in match.groups())
        if start_minute > 59 or end_minute > 59:
            raise ConfigurationError("rest_gate_settings_invalid", "rest windows use whole minutes")
        start = (start_hour % 24) * 60 + start_minute
        end = (end_hour % 24) * 60 + end_minute
        if end <= start:
            end += 24 * 60
        result.append((start, end))
    return tuple(result)


def window_active(windows, *, minutes):
    """True when the local minute of day falls inside one configured window."""
    if not windows:
        return True
    return any(start <= candidate < end for start, end in windows
               for candidate in (minutes, minutes + 24 * 60))


def _local_datetime(now, timezone):
    """Localized datetime for the configured sleep timezone; bad zones fall back."""
    try:
        zone = zoneinfo.ZoneInfo(str(timezone or DEFAULT_TIMEZONE))
    except Exception:
        zone = zoneinfo.ZoneInfo(DEFAULT_TIMEZONE)
    return normalize_utc(now, field="rest gate time").astimezone(zone)


def _active_window_instance(settings, *, now):
    """Return ``(wake_at, window_key)`` for the explicit rest window containing ``now``.

    ``window_key`` anchors to the window instance's local start date and minute
    bounds ``(start, end)`` so messages arriving at different seconds or across
    local midnight within the same window share one stable awake-grace key,
    while distinct dates or distinct windows remain separate.
    """
    windows = settings.windows()
    if not windows:
        return None
    local = _local_datetime(now, settings.sleep_timezone)
    minutes = local.hour * 60 + local.minute
    for start, end in windows:
        for candidate in (minutes, minutes + 24 * 60):
            if start <= candidate < end:
                origin_date = local.date() - timedelta(days=1 if candidate >= 24 * 60 else 0)
                end_day = origin_date + timedelta(days=end // (24 * 60))
                end_minute = end % (24 * 60)
                wake_local = datetime.combine(
                    end_day,
                    time(end_minute // 60, end_minute % 60),
                    tzinfo=local.tzinfo,
                )
                wake_at = wake_local.astimezone(timezone.utc)
                return wake_at, f"rest_window:{origin_date.isoformat()}:{start}-{end}"
    return None


def window_wake_at(settings, *, now):
    """End of the configured rest window containing ``now``, or ``None``.

    Only used to keep the rest-reply gate useful for windows that already run
    role sleep; a role that has no sleep receipt can still rest through the
    explicit window without pretending an execution receipt exists.
    """
    matched = _active_window_instance(settings, now=now)
    return matched[0] if matched is not None else None


def local_minutes(now, timezone):
    """Local minute of day for the configured sleep timezone; bad zones fall back."""
    local = _local_datetime(now, timezone)
    return local.hour * 60 + local.minute


def boundary_score(
    text,
    *,
    turn_intent_bundle=None,
    prototype_router=None,
    query_vector=None,
):
    """Return ``(score, reason)`` for rest/sleep boundary urgency.

    1. Class-A hard safety guardrail: acute self-harm / crisis signals ALWAYS
       return ``(100, "hard_safety_crisis")`` regardless of bundle or router state.
    2. Authoritative ``TurnIntentBundle`` (Laya or offline ``prototype_router``)
       evaluating ``wake_urgency``.
    3. Direct zero-LLM ``<0.3ms`` ``SemanticPrototypeRouter`` fallback when a
       query embedding vector is available (Fail-Open below ``tau=0.62``).
    4. Strict Fail-Open ``(0, "normal")`` — zero regex keyword guessing so
       colloquial "急着买奶茶" or third-party "我妈叫我别说话" never mis-trigger.
    """
    if has_hard_crisis_signal(text):
        return 100, "hard_safety_crisis"
    bundle = coerce_turn_intent_bundle(turn_intent_bundle)
    if bundle is not None and bundle.is_authoritative and bundle.has_head("wake_urgency"):
        prefix = "laya" if bundle.is_laya_bundle else "prototype"
        if bundle.wake_urgency == "urgent":
            return 100, f"{prefix}_wake_urgent"
        if bundle.wake_urgency == "quiet_respect":
            return -100, f"{prefix}_quiet_respect"
        return 0, f"{prefix}_normal"
    compact = re.sub(r"\s+", "", str(text or ""))
    if not compact:
        return 0, "empty"
    if prototype_router is not None and query_vector is not None:
        route_fn = getattr(prototype_router, "route_vector", None)
        if callable(route_fn):
            match = route_fn(query_vector)
            if getattr(match, "matched", False):
                if match.route == "urgent":
                    return 100, "prototype_wake_urgent"
                if match.route == "quiet_respect":
                    return -100, "prototype_quiet_respect"
    return 0, "normal"


@dataclass(frozen=True)
class Settings:
    """The eight V1 fields plus the existing sleep timezone the windows are read in.

    ``sleep_timezone`` is the role-wide sleep field registered by
    ``life/configuration.py``; it is consumed here because the same windows are
    local time and is not re-registered as a rest-gate field.
    """

    enable_rest_reply_simulation: bool
    rest_reply_mode: str
    rest_reply_probability: int
    rest_reply_llm_threshold: int
    rest_reply_active_windows: str
    rest_reply_awake_grace_minutes: int
    enable_rest_backlog_reply: bool
    rest_backlog_max_messages: int
    rest_sleep_action: str = DEFAULT_REST_SLEEP_ACTION
    sleep_timezone: str = DEFAULT_TIMEZONE
    sleep_enabled: bool = False
    sleep_time: str = "00:30"
    sleep_minutes: int = 480

    def __post_init__(self):
        for name in BOOLEAN_FIELDS:
            if type(getattr(self, name)) is not bool:
                raise ConfigurationError("rest_gate_settings_invalid", f"{name} must be a boolean")
        if type(self.sleep_enabled) is not bool:
            raise ConfigurationError("rest_gate_settings_invalid", "sleep_enabled must be a boolean")
        for name, (minimum, maximum) in LIMITS.items():
            value = getattr(self, name)
            if type(value) is not int or not minimum <= value <= maximum:
                raise ConfigurationError("rest_gate_settings_invalid",
                                         f"{name} must be an integer from {minimum} to {maximum}")
        if type(self.rest_reply_mode) is not str or self.rest_reply_mode not in MODES:
            raise ConfigurationError("rest_gate_settings_invalid", "rest_reply_mode must be probability or llm")
        if type(self.rest_sleep_action) is not str or self.rest_sleep_action not in REST_SLEEP_ACTIONS:
            raise ConfigurationError(
                "rest_gate_settings_invalid",
                "rest_sleep_action must be 'defer_15m' or 'hold_until_wake'",
            )
        if type(self.rest_reply_active_windows) is not str:
            raise ConfigurationError("rest_gate_settings_invalid", "rest_reply_active_windows requires text")
        parse_windows(self.rest_reply_active_windows)
        if type(self.sleep_timezone) is not str or not self.sleep_timezone.strip():
            raise ConfigurationError("rest_gate_settings_invalid", "the sleep timezone requires an IANA name")
        if type(self.sleep_time) is not str or not self.sleep_time.strip():
            raise ConfigurationError("rest_gate_settings_invalid", "sleep_time requires HH:MM")
        if type(self.sleep_minutes) is not int or not 1 <= self.sleep_minutes <= 1440:
            raise ConfigurationError("rest_gate_settings_invalid", "sleep_minutes must be 1..1440")

    @classmethod
    def from_values(cls, values=None):
        values = values or {}
        sleep_time = values.get("sleep_time")
        sleep_minutes = values.get("sleep_minutes")
        return cls(
            enable_rest_reply_simulation=values.get(
                "enable_rest_reply_simulation", DEFAULTS["enable_rest_reply_simulation"]),
            rest_reply_mode=normalize_mode(values.get("rest_reply_mode", DEFAULTS["rest_reply_mode"])),
            rest_reply_probability=values.get("rest_reply_probability", DEFAULTS["rest_reply_probability"]),
            rest_reply_llm_threshold=values.get("rest_reply_llm_threshold", DEFAULTS["rest_reply_llm_threshold"]),
            rest_reply_active_windows=values.get(
                "rest_reply_active_windows", DEFAULTS["rest_reply_active_windows"]),
            rest_reply_awake_grace_minutes=values.get(
                "rest_reply_awake_grace_minutes", DEFAULTS["rest_reply_awake_grace_minutes"]),
            enable_rest_backlog_reply=values.get(
                "enable_rest_backlog_reply", DEFAULTS["enable_rest_backlog_reply"]),
            rest_backlog_max_messages=values.get(
                "rest_backlog_max_messages", DEFAULTS["rest_backlog_max_messages"]),
            rest_sleep_action=normalize_rest_sleep_action(
                values.get("rest_sleep_action", DEFAULTS["rest_sleep_action"]),
                strict=False,
            ),
            sleep_timezone=str(values.get("sleep_timezone") or DEFAULT_TIMEZONE),
            sleep_enabled=values.get("sleep_enabled", False),
            sleep_time=str(sleep_time) if isinstance(sleep_time, str) and sleep_time.strip() else "00:30",
            sleep_minutes=sleep_minutes if type(sleep_minutes) is int else 480,
        )

    def uses_default_windows(self):
        return self.rest_reply_active_windows == DEFAULTS["rest_reply_active_windows"]

    def windows(self):
        # When automatic sleep is configured with a custom bedtime/duration and
        # the rest-reply active windows remain untouched at their default, align
        # the night rest window with the role's actual sleep schedule instead of
        # hardcoding 23:00-08:30.
        if (self.sleep_enabled and self.uses_default_windows()
                and (self.sleep_time != "00:30" or self.sleep_minutes != 480)):
            parts = self.sleep_time.split(":")
            if len(parts) == 2 and parts[0].isdigit() and parts[1].isdigit():
                start_minute = (int(parts[0]) % 24) * 60 + min(59, int(parts[1]))
                padded_start = (start_minute - 30) % (24 * 60)
                padded_duration = min(23 * 60, max(60, self.sleep_minutes) + 60)
                return ((padded_start, padded_start + padded_duration), (12 * 60 + 20, 13 * 60 + 40))
        return parse_windows(self.rest_reply_active_windows)

    def max_backlog(self):
        return max(1, min(MAX_BACKLOG_ENTRIES, self.rest_backlog_max_messages))


def validate_values(values):
    """Read-side contract: the whole ``role.life`` value set must stay usable."""
    Settings.from_values(values)
    return values


def validate_changes(changes, reset=()):
    """Write-side contract: reject a rest field the reader would have to coerce."""
    normalized = {}
    for key, value in dict(changes or {}).items():
        name = str(key).rsplit(".", 1)[-1]
        if name in REST_FIELDS:
            normalized[name] = value
    if not normalized:
        return changes
    mode = normalized.get("rest_reply_mode")
    if mode is not None:
        text = " ".join(str(mode).split()).strip().lower()
        if MODE_ALIASES.get(text, text) not in MODES:
            raise ConfigurationError("rest_gate_settings_invalid", "rest_reply_mode must be probability or llm")
    if "rest_sleep_action" in normalized:
        raw_action = normalized["rest_sleep_action"]
        if type(raw_action) is not str:
            raise ConfigurationError(
                "rest_gate_settings_invalid",
                "rest_sleep_action must be 'defer_15m' or 'hold_until_wake'",
            )
        normalized["rest_sleep_action"] = normalize_rest_sleep_action(raw_action, strict=True)
    Settings.from_values({**DEFAULTS, **normalized})
    return changes


def read_settings(runtime, context):
    """One window read of this group; unusable stored values fall back to defaults."""
    from .configuration import LifeConfigurationOwner, configuration_fields, target_for, values
    from .timezone_policy import effective_sleep_settings
    store = getattr(runtime, "configuration_store", None)
    if store is None:
        return Settings.from_values(DEFAULTS)
    try:
        snapshot = LifeConfigurationOwner(store).read(
            target_for(context), configuration_fields())
        effective, _ = effective_sleep_settings(runtime, context, values(snapshot), life_snapshot=snapshot)
        return Settings.from_values(effective)
    except (ValueError, TypeError, KeyError, AttributeError):
        return Settings.from_values(DEFAULTS)


def sleep_receipts(runtime, context, *, limit=MAX_SLEEP_RECEIPTS):
    """Bounded read of this role's sleeping or recently interrupted receipts; grants nothing.

    The owner key and the record shape are the ones ``RoleBodyClock.active``
    uses, so the gate can only ever see the same execution receipts the shared
    body already reads.
    """
    rows = runtime.read_all("""SELECT record_json FROM role_activities WHERE owner_key = ? AND state IN ('active','paused')
          AND json_extract(record_json, '$.scope.kind') = 'private'
          AND json_extract(record_json, '$.work.kind') = 'sleep'
        ORDER BY updated_at, activity_id LIMIT ?""", (digest(role_owner(context)), limit))
    activities = []
    for row in rows:
        try:
            activities.append(activity_from_json(row["record_json"]))
        except (ValueError, TypeError, KeyError):
            continue  # A receipt that cannot be read is never treated as sleep.
    return tuple(activities)


def active_sleep_execution(runtime, context, *, now):
    """Return resting state strictly from an active execution-confirmed sleep receipt.

    Used by background scheduling even when ``enable_rest_reply_simulation`` is
    off: disabling passive rest-reply deferral only means incoming user messages
    are answered immediately, while an actively sleeping role whose background
    state is frozen should still defer discretionary proactive outreach until
    ``wake_at``.
    """
    now = normalize_utc(now, field="rest gate time")
    try:
        receipts = sleep_receipts(runtime, context)
    except Exception:
        receipts = ()
    if not receipts:
        return {"resting": False, "reason": "not_sleeping", "sleep": None, "wake_at": None, "until_seconds": None}
    activity = receipts[-1]
    wake_at = activity.work.due_at if activity.work else None
    if activity.state is ActivityState.PAUSED:
        return {"resting": False, "reason": "sleep_interrupted", "sleep": activity.activity_id,
                "wake_at": wake_at, "until_seconds": 0.0}
    if activity.state is not ActivityState.ACTIVE:
        return {"resting": False, "reason": "not_sleeping", "sleep": None, "wake_at": None, "until_seconds": None}
    if wake_at is not None and wake_at <= now:
        return {"resting": False, "reason": "sleep_timer_due", "sleep": activity.activity_id,
                "wake_at": wake_at, "until_seconds": 0.0}
    until = None if wake_at is None else max(0.0, (wake_at - now).total_seconds())
    return {"resting": True, "reason": "sleep_execution", "sleep": activity.activity_id,
            "wake_at": wake_at, "until_seconds": until}


def group_sleep_wake_urgency(
    text,
    *,
    turn_intent_bundle=None,
    prototype_router=None,
    query_vector=None,
):
    """Only actionable requests and urgent signals can interrupt group silence."""
    score, reason = boundary_score(
        text,
        turn_intent_bundle=turn_intent_bundle,
        prototype_router=prototype_router,
        query_vector=query_vector,
    )
    if score >= 100 and reason not in {
        "hard_safety_crisis",
        "laya_wake_urgent",
        "prototype_wake_urgent",
        "explicit_wakeup_request",
        "urgent_or_explicit_wakeup",
    }:
        return 0, reason
    return score, reason


def group_sleep_mute_decision(
    runtime,
    context,
    *,
    now,
    mute_enabled: bool,
    allow_wake: str = "none",
    mentioned: bool = False,
    text: str = "",
    turn_intent_bundle=None,
) -> dict[str, Any]:
    """Pure sleep-mute decision for group outbound paths.

    1. First consults ``active_sleep_execution`` so an actively sleeping role is
       muted automatically and resumes immediately upon natural wake or PAUSED
       interruption from private chat.
    2. When automatic sleep is disabled (``sleep_enabled=False``) and the role is
       not currently in an active interrupted-sleep pause, smoothly falls back to
       the rest window configured for this group.
    3. Enforces the three wake tiers: ``none``, ``mention`` (explicit @bot only,
       excluding @all), and ``urgent_mention`` (explicit @bot plus
       an urgent request or a request to wake up).
    """
    mode = allow_wake if isinstance(allow_wake, str) and allow_wake in GROUP_SLEEP_MUTE_WAKE_MODES else "none"
    if not mute_enabled:
        return {
            "muted": False,
            "resting": False,
            "reason": "disabled",
            "allow_wake": mode,
            "sleep_source": None,
            "sleep": None,
            "wake_at": None,
        }
    utc_now = normalize_utc(now, field="rest gate time")
    sleep = active_sleep_execution(runtime, context, now=utc_now)
    sleep_source: str | None = "sleep_execution" if sleep.get("resting") else None
    if not sleep.get("resting"):
        wake_at = sleep.get("wake_at")
        actively_interrupted = (
            sleep.get("reason") == "sleep_interrupted"
            and (wake_at is None or wake_at > utc_now)
        )
        if not actively_interrupted:
            try:
                life_settings = read_settings(runtime, context)
            except Exception:
                life_settings = Settings.from_values(DEFAULTS)
            if not life_settings.sleep_enabled and life_settings.enable_rest_reply_simulation:
                fallback_sleep = sleep_context(runtime, context, now=utc_now, settings=life_settings)
                if fallback_sleep.get("resting"):
                    sleep = fallback_sleep
                    sleep_source = fallback_sleep.get("reason") or "rest_window"
    if not sleep.get("resting"):
        return {
            "muted": False,
            "resting": False,
            "reason": sleep.get("reason") or "not_sleeping",
            "allow_wake": mode,
            "sleep_source": None,
            "sleep": sleep.get("sleep"),
            "wake_at": sleep.get("wake_at"),
        }
    base = {
        "resting": True,
        "allow_wake": mode,
        "sleep_source": sleep_source,
        "sleep": sleep.get("sleep"),
        "wake_at": sleep.get("wake_at"),
    }
    if mode == "none":
        return {"muted": True, "reason": GROUP_SLEEP_MUTE_REASON, **base}
    if mode == "mention":
        if mentioned is True:
            return {"muted": False, "reason": "sleep_mute_mention_wake", **base}
        return {"muted": True, "reason": GROUP_SLEEP_MUTE_REASON, **base}
    if mentioned is True:
        score, boundary_reason = group_sleep_wake_urgency(text, turn_intent_bundle=turn_intent_bundle)
        if score >= 100:
            return {
                "muted": False,
                "reason": "sleep_mute_urgent_mention_wake",
                "boundary_score": score,
                "boundary_reason": boundary_reason,
                **base,
            }
        return {
            "muted": True,
            "reason": GROUP_SLEEP_MUTE_REASON,
            "boundary_score": score,
            "boundary_reason": boundary_reason,
            **base,
        }
    return {"muted": True, "reason": GROUP_SLEEP_MUTE_REASON, **base}


def sleep_context(runtime, context, *, now, settings=None):
    """Is the role actually asleep inside one configured window right now?"""
    settings = settings or Settings.from_values(DEFAULTS)
    now = normalize_utc(now, field="rest gate time")
    try:
        receipts = sleep_receipts(runtime, context)
    except Exception:
        receipts = ()
    if not receipts:
        # Sleep may be disabled while the operator still expects the explicit
        # rest windows to hold replies. That is not a fake sleep receipt: the
        # window itself is the durable rest bound, and it only applies when the
        # operator enabled the rest-reply simulation and configured windows.
        if settings.enable_rest_reply_simulation:
            matched = _active_window_instance(settings, now=now)
            if matched is not None:
                window_wake, window_key = matched
                return {"resting": True, "reason": "rest_window", "sleep": None,
                        "window_key": window_key,
                        "wake_at": window_wake,
                        "until_seconds": max(0.0, (window_wake - now).total_seconds())}
        return {"resting": False, "reason": "not_sleeping", "sleep": None, "wake_at": None, "until_seconds": None}
    active = [receipt for receipt in receipts if receipt.state is ActivityState.ACTIVE]
    if not active and not settings.sleep_enabled and settings.enable_rest_reply_simulation:
        # Older interrupted receipts must not make a disabled sleep schedule
        # permanently immune to the operator's explicit rest windows.
        matched = _active_window_instance(settings, now=now)
        if matched is not None:
            window_wake, window_key = matched
            return {"resting": True, "reason": "rest_window", "sleep": None,
                    "window_key": window_key,
                    "wake_at": window_wake,
                    "until_seconds": max(0.0, (window_wake - now).total_seconds())}
    activity = receipts[-1]
    wake_at = activity.work.due_at if activity.work else None
    if activity.state is ActivityState.PAUSED:
        return {"resting": False, "reason": "sleep_interrupted", "sleep": activity.activity_id,
                "wake_at": wake_at, "until_seconds": 0.0}
    if activity.state is not ActivityState.ACTIVE:
        return {"resting": False, "reason": "not_sleeping", "sleep": None, "wake_at": None, "until_seconds": None}
    if wake_at is not None and wake_at <= now:
        # The durable timer has already expired; the waking owner completes it.
        return {"resting": False, "reason": "sleep_timer_due", "sleep": activity.activity_id,
                "wake_at": wake_at, "until_seconds": 0.0}
    if (not (settings.sleep_enabled and settings.uses_default_windows())
            and not window_active(settings.windows(), minutes=local_minutes(now, settings.sleep_timezone))):
        return {"resting": False, "reason": "outside_active_window", "sleep": activity.activity_id,
                "wake_at": wake_at, "until_seconds": None}
    until = None if wake_at is None else max(0.0, (wake_at - now).total_seconds())
    return {"resting": True, "reason": "sleep_window", "sleep": activity.activity_id,
            "wake_at": wake_at, "until_seconds": until}


def hold_defer(sleep, *, now):
    """How long one held reply waits: up to the planned wake, capped for the flow."""
    del now
    until = sleep.get("until_seconds") if isinstance(sleep, dict) else None
    if until is None:
        return float(MAX_DEFER_SECONDS)
    return float(min(MAX_DEFER_SECONDS, max(1.0, until)))


def awake_grace(state, *, now):
    """The V1 awake-grace record, valid only for the same physical sleep."""
    value = state.get("awake_until") if isinstance(state, dict) else None
    if not value:
        return {"active": False, "sleep": None, "until": None}
    try:
        until = datetime.fromisoformat(value)
    except (TypeError, ValueError):
        return {"active": False, "sleep": None, "until": None}
    if until <= normalize_utc(now, field="rest gate time"):
        return {"active": False, "sleep": None, "until": None}
    return {"active": True, "sleep": state.get("awake_sleep"), "until": until}


def sleep_grace_key(sleep):
    """Non-empty identifier tying awake grace to one sleep receipt or explicit rest window."""
    if not isinstance(sleep, dict):
        return None
    for field in ("sleep", "window_key"):
        value = sleep.get(field)
        if isinstance(value, str) and value:
            return value
    return None


def judgement(settings, *, now, sleep, text="", grace=None, judge=None, turn_intent_bundle=None):
    """The whole decision as a plain mapping; no storage and no model call.

    ``judge`` is an optional synchronous callable
    ``judge(text=..., sleep=..., settings=...) -> (score, reason)``. It is only
    consulted in ``llm`` mode, that mode is off by default, and a missing,
    failing or unknown judgement always keeps the role asleep.
    """
    now = normalize_utc(now, field="rest gate time")
    result = {"resting": False, "action": "reply", "reason": "not_sleeping", "defer": 0.0,
              "score": 0, "boundary": "not_sleeping"}
    if not isinstance(settings, Settings) or not settings.enable_rest_reply_simulation:
        result["reason"] = "disabled"
        return result
    if not (isinstance(sleep, dict) and sleep.get("resting")):
        result["reason"] = (sleep or {}).get("reason") or "not_sleeping"
        return result
    result["resting"] = True
    grace_key = sleep_grace_key(sleep)
    if (isinstance(grace, dict) and grace.get("active")
            and grace_key is not None and grace.get("sleep") == grace_key):
        # V1: a role called awake once is not re-judged for the next messages.
        result["reason"] = "awake_grace"
        return result
    score, reason = boundary_score(text, turn_intent_bundle=turn_intent_bundle)
    result["score"], result["boundary"] = score, reason
    if reason == "hard_safety_crisis":
        result["reason"] = reason
        return result
    threshold = settings.rest_reply_llm_threshold
    if score < 0:
        result.update(action="hold", reason=reason, defer=hold_defer(sleep, now=now))
        return result
    # 0 表示关闭“评分捷径”：明确叫醒/在吗这类文本不再直接放行，交给
    # 概率或模型判定。否则 0 会被 max(1, …) 变成“任何正分都放行”，
    # 概率调到 0 也照样一叫就醒（用户实际遇到的语义）。
    if threshold > 0 and score >= threshold:
        result["reason"] = reason
        return result
    if settings.rest_reply_mode == "llm":
        decided = None
        if callable(judge):
            try:
                decided = judge(text=text, sleep=sleep, settings=settings)
            except Exception:
                decided = None
        if not (isinstance(decided, (tuple, list)) and len(decided) == 2
                and type(decided[0]) is int and 0 <= decided[0] <= 100):
            # Unknown judgement is not permission to reply.
            result.update(action="hold", reason="judge_unavailable", defer=hold_defer(sleep, now=now))
            return result
        result["score"] = decided[0]
        if decided[0] >= settings.rest_reply_llm_threshold:
            result["reason"] = "judge_wake"
            return result
        result.update(action="hold", reason="judge_keeps_sleeping", defer=hold_defer(sleep, now=now))
        return result
    probability = max(0, min(100, settings.rest_reply_probability))
    if random.random() * 100 < probability:
        result["reason"] = "probability_hit"
        return result
    result.update(action="hold", reason="probability_miss", defer=hold_defer(sleep, now=now))
    return result


def metadata_key(context):
    return PREFIX + digest([context.key])


def empty_document():
    return {"version": 1, "awake_until": None, "awake_sleep": None, "last": None, "backlog": []}


def document(runtime, context):
    """The gate's own durable document; damaged content reads as never slept."""
    row = runtime.read_one("SELECT value FROM runtime_metadata WHERE key = ?", (metadata_key(context),))
    if row is None:
        return empty_document()
    try:
        value = json.loads(row["value"])
    except (TypeError, ValueError):
        return empty_document()
    if type(value) is not dict or value.get("version") != 1:
        return empty_document()
    backlog = value.get("backlog")
    if type(backlog) is not list or any(type(entry) is not dict for entry in backlog):
        backlog = []
    awake_until = value.get("awake_until") if isinstance(value.get("awake_until"), str) else None
    awake_sleep = value.get("awake_sleep") if isinstance(value.get("awake_sleep"), str) else None
    last = value.get("last") if isinstance(value.get("last"), dict) else None
    return {"version": 1, "awake_until": awake_until, "awake_sleep": awake_sleep, "last": last,
            "backlog": backlog[-MAX_BACKLOG_ENTRIES:]}


def save(runtime, context, value):
    with runtime.transaction() as connection:
        connection.execute("""INSERT INTO runtime_metadata(key, value) VALUES (?, ?)
            ON CONFLICT(key) DO UPDATE SET value = excluded.value""",
            (metadata_key(context), encode(value)))
    return value


def _source_document(source):
    if source is None:
        return None
    try:
        return json.loads(encode(source))
    except (TypeError, ValueError):
        return None


def backlog_entry(*, now, reason, source=None, capability="", sleep=None):
    return {"at": stamp(normalize_utc(now, field="rest gate time")), "reason": " ".join(str(reason or "").split())[:80],
            "source": _source_document(source), "capability": str(capability or "")[:64], "sleep": sleep}


def _parse_entry_time(entry):
    raw = entry.get("at") if isinstance(entry, dict) else None
    if not isinstance(raw, str) or not raw:
        return None
    try:
        parsed = datetime.fromisoformat(raw)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return None
    return normalize_utc(parsed, field="rest gate time")


def _latest_sleep_activity(runtime, context):
    """Return the active/paused sleep receipt, else the most recent completed sleep."""
    try:
        row = runtime.read_one(
            """SELECT record_json FROM role_activities
               WHERE owner_key = ?
                 AND state IN ('active', 'paused', 'completed')
                 AND json_extract(record_json, '$.scope.kind') = 'private'
                 AND json_extract(record_json, '$.work.kind') = 'sleep'
               ORDER BY CASE WHEN state IN ('active', 'paused') THEN 0 ELSE 1 END,
                        updated_at DESC, activity_id DESC
               LIMIT 1""",
            (digest(role_owner(context)),),
        )
    except Exception:
        return None
    if row is None:
        return None
    try:
        return activity_from_json(row["record_json"])
    except (ValueError, TypeError, KeyError):
        return None


def _filter_backlog_entries(entries, *, now=None, latest_sleep=None, target_sleep=None):
    """Drop backlog items older than BACKLOG_TTL or bound to a superseded sleep session."""
    valid_items = []
    for item in entries or ():
        if type(item) is not dict:
            continue
        item_at = _parse_entry_time(item)
        if item_at is None:
            continue
        valid_items.append((item, item_at))
    if not valid_items:
        return []

    if now is not None:
        anchor_now = normalize_utc(now, field="rest gate time")
    else:
        anchor_candidates = [item_at for _, item_at in valid_items]
        if latest_sleep is not None:
            for ts in (getattr(latest_sleep, "updated_at", None), getattr(latest_sleep, "started_at", None)):
                if isinstance(ts, datetime) and ts.tzinfo is not None:
                    anchor_candidates.append(normalize_utc(ts, field="rest gate time"))
        anchor_now = max(anchor_candidates)

    resolved_sleep_id = None
    if isinstance(target_sleep, str) and target_sleep:
        resolved_sleep_id = target_sleep
    elif (latest_sleep is not None
          and isinstance(getattr(latest_sleep, "activity_id", None), str)
          and latest_sleep.activity_id):
        resolved_sleep_id = latest_sleep.activity_id
    else:
        newest_sleep = None
        newest_at = None
        for item, item_at in valid_items:
            sid = item.get("sleep")
            if isinstance(sid, str) and sid and (newest_at is None or item_at >= newest_at):
                newest_sleep = sid
                newest_at = item_at
        resolved_sleep_id = newest_sleep

    latest_sleep_started_at = None
    if latest_sleep is not None and isinstance(getattr(latest_sleep, "started_at", None), datetime):
        if latest_sleep.started_at.tzinfo is not None:
            latest_sleep_started_at = normalize_utc(latest_sleep.started_at, field="rest gate time")

    kept = []
    for item, item_at in valid_items:
        if anchor_now - item_at > BACKLOG_TTL:
            continue
        item_sleep = item.get("sleep")
        if resolved_sleep_id is not None:
            if isinstance(item_sleep, str) and item_sleep:
                if item_sleep != resolved_sleep_id:
                    continue
            elif latest_sleep_started_at is not None and item_at < latest_sleep_started_at:
                continue
        kept.append(item)
    return kept


def _can_write_cleanup(runtime) -> bool:
    current = getattr(runtime, "current_read_snapshot", None)
    if callable(current):
        try:
            diagnostic = current()
        except Exception:
            diagnostic = None
        if isinstance(diagnostic, dict) and not diagnostic.get("writer_owned"):
            return False
    return True


def append_backlog(state, *, now, settings, entry):
    """Newest last, deduplicated by original source, session- & TTL-bounded."""
    if not settings.enable_rest_backlog_reply:
        return state
    backlog = _filter_backlog_entries(
        state.get("backlog", ()),
        now=now,
        target_sleep=entry.get("sleep") if isinstance(entry, dict) else None,
    )
    source = entry.get("source")
    if source is not None:
        backlog = [item for item in backlog if item.get("source") != source]
    elif backlog and backlog[-1].get("at") == entry["at"] and backlog[-1].get("reason") == entry["reason"]:
        return state
    backlog.append(entry)
    state = dict(state)
    state["backlog"] = backlog[-settings.max_backlog():]
    return state


def pending(runtime, context, *, now=None, persist_cleanup=True):
    """The recorded wake-after backlog, oldest first, auto-pruning stale/old-session entries."""
    state = document(runtime, context)
    raw_backlog = state["backlog"]
    if not raw_backlog:
        return ()
    latest_sleep = _latest_sleep_activity(runtime, context)
    filtered = _filter_backlog_entries(raw_backlog, now=now, latest_sleep=latest_sleep)
    if persist_cleanup and len(filtered) != len(raw_backlog) and _can_write_cleanup(runtime):
        try:
            cleaned = dict(state)
            cleaned["backlog"] = filtered
            save(runtime, context, cleaned)
        except Exception as error:
            logger.debug("V2 rest backlog read-path cleanup skipped: %s", type(error).__name__)
    return tuple(filtered)


def mark_awake(state, *, now, settings, sleep):
    """V1 ``_mark_sleep_woken_by_user``: no re-judgement inside the grace window."""
    state = dict(state)
    if settings.rest_reply_awake_grace_minutes <= 0:
        state["awake_until"] = None
        state["awake_sleep"] = None
        return state
    state["awake_until"] = stamp(normalize_utc(now, field="rest gate time")
                                 + timedelta(minutes=settings.rest_reply_awake_grace_minutes))
    state["awake_sleep"] = sleep
    return state


def deferral(runtime, context, *, text="", now, event_key="", source=None, capability="",
             settings=None, judge=None, body_clock=None, turn_intent_bundle=None):
    """The one accept-path entry: judge once, record it, return a bounded delay.

    The host calls this immediately before ``flow.accept`` so the delay it returns
    is persisted into ``due_at`` by that same call. It never sleeps, and a
    repeated call for the same inbound returns the original answer instead of
    drawing again (V1's "same batch is judged once").
    """
    scope_kind = getattr(getattr(context, "scope", None), "kind", None)
    if scope_kind is not None and scope_kind is not ScopeKind.PRIVATE:
        return 0.0
    settings = settings or read_settings(runtime, context)
    sleep = sleep_context(runtime, context, now=now, settings=settings)
    if not settings.enable_rest_reply_simulation:
        if (body_clock is not None and sleep.get("sleep")
                and sleep.get("reason") in ("sleep_window", "outside_active_window")):
            body_clock.interrupt(context, sleep["sleep"], observed_at=now,
                                 grace_minutes=settings.rest_reply_awake_grace_minutes)
        return 0.0
    state = document(runtime, context)
    last = state.get("last")
    if event_key and isinstance(last, dict) and last.get("event") == event_key:
        value = last.get("defer")
        return float(value) if type(value) in (int, float) else 0.0
    decision = judgement(settings, now=now, sleep=sleep, text=text,
                         grace=awake_grace(state, now=now), judge=judge,
                         turn_intent_bundle=turn_intent_bundle)
    if decision["action"] == "hold":
        state = append_backlog(state, now=now, settings=settings,
                               entry=backlog_entry(now=now, reason=decision["reason"], source=source,
                                                   capability=capability, sleep=sleep.get("sleep")))
    else:
        if (body_clock is not None and sleep.get("sleep")
                and sleep.get("reason") in ("sleep_window", "outside_active_window")):
            body_clock.interrupt(context, sleep["sleep"], observed_at=now,
                                 grace_minutes=settings.rest_reply_awake_grace_minutes)
        if sleep.get("resting") and decision["reason"] != "awake_grace":
            state = mark_awake(state, now=now, settings=settings, sleep=sleep_grace_key(sleep))
    if event_key:
        state = dict(state)
        state["last"] = {"event": event_key, "defer": float(decision["defer"]), "reason": decision["reason"]}
    save(runtime, context, state)
    return float(decision["defer"])


def consume(runtime, context, *, now, settings=None, force: bool = False):
    """Take the backlog for the first reply after the role actually woke up."""
    settings = settings or read_settings(runtime, context)
    state = document(runtime, context)
    if not state["backlog"]:
        return ()
    if not force:
        if settings.sleep_enabled or settings.rest_sleep_action == REST_SLEEP_ACTION_HOLD:
            still_resting = active_sleep_execution(runtime, context, now=now)["resting"]
        else:
            still_resting = sleep_context(runtime, context, now=now, settings=settings)["resting"]
        if still_resting:
            return ()  # Still asleep: keep it for the wake, never surface it early.
    latest_sleep = _latest_sleep_activity(runtime, context)
    previous = state["backlog"]
    entries = tuple(_filter_backlog_entries(previous, now=now, latest_sleep=latest_sleep))
    state = dict(state)
    state["backlog"] = []
    save(runtime, context, state)
    logger.info("V2 rest backlog action=consumed count=%d expired=%d force=%s",
                len(entries), len(previous) - len(entries), force)
    return entries


def backlog_prompt(entries, texts, *, timezone=DEFAULT_TIMEZONE, max_messages=4, now=None):
    """V1 ``_take_rest_reply_backlog_prompt`` shape, over re-read originals.

    ``texts`` is positional: one already-authorized payload per entry, or ``None``
    when the original can no longer be read. Nothing is quoted from storage here,
    so a revoked or expired original simply reads as an unreadable message.
    """
    entries = tuple(entries or ())
    texts = tuple(texts or ())
    limit = max(0, min(MAX_BACKLOG_ENTRIES, int(max_messages)))
    try:
        zone = zoneinfo.ZoneInfo(str(timezone or DEFAULT_TIMEZONE))
    except Exception:
        zone = zoneinfo.ZoneInfo(DEFAULT_TIMEZONE)
    paired = tuple((entry, texts[i] if i < len(texts) else None) for i, entry in enumerate(entries))
    selected = paired[-limit:] if limit else ()
    parsed_locals = []
    for entry, _ in selected:
        local_dt = None
        try:
            local_dt = datetime.fromisoformat(entry["at"]).astimezone(zone)
        except (KeyError, TypeError, ValueError):
            pass
        parsed_locals.append(local_dt)
    if now is not None:
        ref_date = normalize_utc(now, field="rest gate time").astimezone(zone).date()
    else:
        dated = [dt.date() for dt in parsed_locals if dt is not None]
        ref_date = max(dated) if dated else None
    lines = []
    for index, ((_entry, raw), local_dt) in enumerate(zip(selected, parsed_locals), 1):
        moment = "刚才"
        if local_dt is not None:
            if ref_date is not None and local_dt.date() != ref_date:
                moment = local_dt.strftime("%m-%d %H:%M")
            else:
                moment = local_dt.strftime("%H:%M")
        body = " ".join(str(raw).split())[:MAX_BACKLOG_TEXT_CHARS] if raw else "发来了一条消息"
        lines.append(f"{index}. {moment}｜{body}")
    if not lines:
        return ""
    return "休息时有几条私聊没来得及回，醒来后补看到：\n" + "\n".join(lines) + "\n" + BACKLOG_INSTRUCTION
