"""Role perception defaults with private-window overrides, fixed at input sealing."""

from datetime import timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from companion_v2.configuration.models import ConfigLayer, ConfigTarget, ConfigurationError
from companion_v2.configuration.role_settings import RoleSharedSettingsOwner
from companion_v2.configuration.registry import FieldDefinition, ValueKind
from companion_v2.execution.models import require

from .context_budgets import (
    HARD_CAP_AWARENESS_CHARS,
    HARD_CAP_AWARENESS_ITEMS,
    HARD_CAP_GROWTH_CHARS,
    HARD_CAP_GROWTH_ITEMS,
    HARD_CAP_INSPIRATIONS_CHARS,
    HARD_CAP_INSPIRATIONS_ITEMS,
    HARD_CAP_LIFE_LOOKBACK_DAYS,
    HARD_CAP_OPEN_ITEMS,
    HARD_CAP_OPEN_ITEMS_CHARS,
    HARD_CAP_PRIVATE_REPLY_AFTER_CHARS,
    HARD_CAP_PRIVATE_REPLY_AFTER_TURNS,
    HARD_CAP_PRIVATE_REPLY_BEFORE_CHARS,
    HARD_CAP_PRIVATE_REPLY_BEFORE_TURNS,
    HARD_CAP_RELATIONSHIP_CHARS,
    HARD_CAP_RELATIONSHIP_ITEMS,
    HARD_CAP_SELF_REVIEW_CHARS,
    HARD_CAP_SELF_REVIEW_ITEMS,
    HARD_CAP_SENT_HISTORY_CHARS,
    HARD_CAP_SENT_HISTORY_LOOKBACK_HOURS,
    HARD_CAP_SENT_HISTORY_ROUNDS,
)
from .life_context import (DEFAULT_JOURNAL_LIMIT, JOURNAL_MODES, MAX_ACTIVITIES,
                           MAX_JOURNALS, MAX_JOURNALS_PER_KIND, MAX_PAYLOAD_CHARS)


# Mirror module hard ceilings from the single context_budgets SSOT without
# importing runtime consumers (avoids cycles through native_history -> messages).
MAX_PRIVATE_REPLY_BEFORE_TURNS = HARD_CAP_PRIVATE_REPLY_BEFORE_TURNS
MAX_PRIVATE_REPLY_AFTER_TURNS = HARD_CAP_PRIVATE_REPLY_AFTER_TURNS
MAX_PRIVATE_REPLY_BEFORE_CHARS = HARD_CAP_PRIVATE_REPLY_BEFORE_CHARS
MAX_PRIVATE_REPLY_AFTER_CHARS = HARD_CAP_PRIVATE_REPLY_AFTER_CHARS
MAX_RELATIONSHIP_MEMORIES = HARD_CAP_RELATIONSHIP_ITEMS
MAX_RELATIONSHIP_CHARS = HARD_CAP_RELATIONSHIP_CHARS
MAX_GROWTH_RECORDS = HARD_CAP_GROWTH_ITEMS
MAX_GROWTH_CHARS = HARD_CAP_GROWTH_CHARS
MAX_SELF_REVIEW_ITEMS = HARD_CAP_SELF_REVIEW_ITEMS
MAX_SELF_REVIEW_CHARS = HARD_CAP_SELF_REVIEW_CHARS
MAX_OPEN_ITEMS = HARD_CAP_OPEN_ITEMS
MAX_OPEN_ITEMS_CHARS = HARD_CAP_OPEN_ITEMS_CHARS
MAX_AWARENESS_ITEMS = HARD_CAP_AWARENESS_ITEMS
MAX_AWARENESS_CHARS = HARD_CAP_AWARENESS_CHARS
MAX_INSPIRATIONS_ITEMS = HARD_CAP_INSPIRATIONS_ITEMS
MAX_INSPIRATIONS_CHARS = HARD_CAP_INSPIRATIONS_CHARS

GROUP = "conversation.perception"
OWNER = GROUP
DEFAULTS = {
    "current_time_enabled": True,
    "calendar_enabled": True,
    "calendar_timezone": "Asia/Shanghai",
    "health_enabled": False,
    "health_proactive_enabled": False,
    "screen_context_enabled": True,
    "holiday_enabled": True,
    "holiday_country": "CN",
    "lunar_enabled": True,
    "automatic_solar_terms_enabled": True,
    "almanac_enabled": False,
    "platform_enabled": True,
    "model_route_enabled": True,
    "configured_modalities_enabled": True,
    "guidance": "",
    "sent_history_round_limit": 8,
    "sent_history_max_chars": 3200,
    "sent_history_lookback_hours": 0,
    "life_activity_limit": MAX_ACTIVITIES,
    "life_diary_limit": MAX_JOURNALS_PER_KIND,
    "life_dream_limit": MAX_JOURNALS_PER_KIND,
    "life_journal_limit": DEFAULT_JOURNAL_LIMIT,
    "life_diary_mode": "auto",
    "life_dream_mode": "auto",
    "life_max_chars": MAX_PAYLOAD_CHARS,
    **{f"life_{kind}_max_chars": MAX_PAYLOAD_CHARS for kind in ("activity", "diary", "dream")},
    **{f"life_{kind}_lookback_days": 0 for kind in ("activity", "diary", "dream")},
    "private_reply_before_turns": MAX_PRIVATE_REPLY_BEFORE_TURNS,
    "private_reply_after_turns": MAX_PRIVATE_REPLY_AFTER_TURNS,
    "private_reply_before_chars": MAX_PRIVATE_REPLY_BEFORE_CHARS,
    "private_reply_after_chars": MAX_PRIVATE_REPLY_AFTER_CHARS,
    "relationship_context_limit": MAX_RELATIONSHIP_MEMORIES,
    "relationship_context_max_chars": MAX_RELATIONSHIP_CHARS,
    "growth_context_limit": MAX_GROWTH_RECORDS,
    "growth_context_max_chars": MAX_GROWTH_CHARS,
    "self_review_context_limit": MAX_SELF_REVIEW_ITEMS,
    "self_review_context_max_chars": MAX_SELF_REVIEW_CHARS,
    "open_items_context_limit": MAX_OPEN_ITEMS,
    "open_items_context_max_chars": MAX_OPEN_ITEMS_CHARS,
    "awareness_context_limit": MAX_AWARENESS_ITEMS,
    "awareness_context_max_chars": MAX_AWARENESS_CHARS,
    "inspirations_context_limit": MAX_INSPIRATIONS_ITEMS,
    "inspirations_context_max_chars": MAX_INSPIRATIONS_CHARS,
}
CONTEXT_LIMITS = {
    "sent_history_round_limit": HARD_CAP_SENT_HISTORY_ROUNDS, "sent_history_max_chars": HARD_CAP_SENT_HISTORY_CHARS,
    "sent_history_lookback_hours": HARD_CAP_SENT_HISTORY_LOOKBACK_HOURS,
    "life_activity_limit": MAX_ACTIVITIES, "life_diary_limit": MAX_JOURNALS_PER_KIND,
    "life_dream_limit": MAX_JOURNALS_PER_KIND, "life_journal_limit": MAX_JOURNALS,
    "life_max_chars": MAX_PAYLOAD_CHARS,
    **{f"life_{kind}_max_chars": MAX_PAYLOAD_CHARS for kind in ("activity", "diary", "dream")},
    **{f"life_{kind}_lookback_days": HARD_CAP_LIFE_LOOKBACK_DAYS for kind in ("activity", "diary", "dream")},
    "private_reply_before_turns": MAX_PRIVATE_REPLY_BEFORE_TURNS,
    "private_reply_after_turns": MAX_PRIVATE_REPLY_AFTER_TURNS,
    "private_reply_before_chars": MAX_PRIVATE_REPLY_BEFORE_CHARS,
    "private_reply_after_chars": MAX_PRIVATE_REPLY_AFTER_CHARS,
    "relationship_context_limit": MAX_RELATIONSHIP_MEMORIES,
    "relationship_context_max_chars": MAX_RELATIONSHIP_CHARS,
    "growth_context_limit": MAX_GROWTH_RECORDS,
    "growth_context_max_chars": MAX_GROWTH_CHARS,
    "self_review_context_limit": MAX_SELF_REVIEW_ITEMS,
    "self_review_context_max_chars": MAX_SELF_REVIEW_CHARS,
    "open_items_context_limit": MAX_OPEN_ITEMS,
    "open_items_context_max_chars": MAX_OPEN_ITEMS_CHARS,
    "awareness_context_limit": MAX_AWARENESS_ITEMS,
    "awareness_context_max_chars": MAX_AWARENESS_CHARS,
    "inspirations_context_limit": MAX_INSPIRATIONS_ITEMS,
    "inspirations_context_max_chars": MAX_INSPIRATIONS_CHARS,
}


def _budget_options(values, mapping, *, non_default_only=False):
    source = values if isinstance(values, dict) else {}
    resolved = {}
    for option_name, field_name in mapping:
        default = DEFAULTS[field_name]
        value = source.get(field_name, default)
        if not non_default_only or value != default:
            resolved[option_name] = value
    return resolved


def life_context_options(values):
    return {name.removeprefix("life_"): value for name, value in values.items() if name.startswith("life_")}


def sent_history_options(values, at):
    hours = values["sent_history_lookback_hours"]
    return {"limit": values["sent_history_round_limit"], "max_chars": values["sent_history_max_chars"],
            **({"since": at - timedelta(hours=hours)} if hours else {})}


def private_reply_context_options(values, *, non_default_only=False):
    return _budget_options(values, (
        ("before_turns", "private_reply_before_turns"),
        ("after_turns", "private_reply_after_turns"),
        ("before_chars", "private_reply_before_chars"),
        ("after_chars", "private_reply_after_chars"),
    ), non_default_only=non_default_only)


def relationship_context_options(values, *, non_default_only=False):
    return _budget_options(values, (
        ("limit", "relationship_context_limit"),
        ("max_chars", "relationship_context_max_chars"),
    ), non_default_only=non_default_only)


def growth_context_options(values, *, non_default_only=False):
    return _budget_options(values, (
        ("limit", "growth_context_limit"),
        ("max_chars", "growth_context_max_chars"),
    ), non_default_only=non_default_only)


def self_review_context_options(values, *, non_default_only=False):
    return _budget_options(values, (
        ("limit", "self_review_context_limit"),
        ("max_chars", "self_review_context_max_chars"),
    ), non_default_only=non_default_only)


def open_items_context_options(values, *, non_default_only=False):
    return _budget_options(values, (
        ("limit", "open_items_context_limit"),
        ("max_chars", "open_items_context_max_chars"),
    ), non_default_only=non_default_only)


def awareness_context_options(values, *, non_default_only=False):
    return _budget_options(values, (
        ("max_items", "awareness_context_limit"),
        ("max_chars", "awareness_context_max_chars"),
    ), non_default_only=non_default_only)


def inspirations_context_options(values, *, non_default_only=False):
    return _budget_options(values, (
        ("limit", "inspirations_context_limit"),
        ("max_chars", "inspirations_context_max_chars"),
    ), non_default_only=non_default_only)


def target_for(context):
    return ConfigTarget(context.scope.installation_id, ConfigLayer.WINDOW,
                        context.role_binding.role, context.scope)


def role_target_for(context):
    return ConfigTarget(context.scope.installation_id, ConfigLayer.ROLE,
                        context.role_binding.role, bot_id=context.scope.bot_id)


def validate(values):
    if type(values) is not dict or set(values) != set(DEFAULTS):
        raise ConfigurationError("perception_configuration_invalid", "provide the declared perception settings")
    if any(type(values[name]) is not bool for name in (
            "current_time_enabled", "calendar_enabled", "health_enabled", "health_proactive_enabled", "screen_context_enabled",
            "holiday_enabled", "lunar_enabled",
            "automatic_solar_terms_enabled", "almanac_enabled",
            "platform_enabled", "model_route_enabled", "configured_modalities_enabled")):
        raise ConfigurationError("perception_configuration_invalid", "perception switches must be boolean")
    for name, maximum in CONTEXT_LIMITS.items():
        if type(values[name]) is not int or not 0 <= values[name] <= maximum:
            raise ConfigurationError("perception_configuration_invalid",
                                     f"{name} must be an integer from 0 to {maximum}")
    if any(values[name] not in JOURNAL_MODES for name in ("life_diary_mode", "life_dream_mode")):
        raise ConfigurationError("perception_configuration_invalid", "choose a supported journal context mode")
    if values["holiday_country"] not in ("CN", "WEEKEND_ONLY"):
        raise ConfigurationError("perception_holiday_country_invalid", "choose China holidays or weekend-only recognition")
    if (type(values["calendar_timezone"]) is not str or len(values["calendar_timezone"]) > 128
            or not values["calendar_timezone"].strip()):
        raise ConfigurationError("perception_timezone_invalid", "use an IANA calendar timezone")
    try:
        ZoneInfo(values["calendar_timezone"])
    except (ZoneInfoNotFoundError, ValueError, TypeError) as error:
        raise ConfigurationError("perception_timezone_invalid", "use an IANA calendar timezone") from error
    guidance = values["guidance"]
    if type(guidance) is not str or len(guidance.encode("utf-8")) > 2048 or any(
            ord(character) < 32 and character not in "\n\t" for character in guidance):
        raise ConfigurationError("perception_guidance_invalid", "keep guidance within 2 KiB")
    return values


def validate_snapshot(values):
    """Read old sealed snapshots by filling fields introduced after sealing."""
    if type(values) is not dict or set(values) - set(DEFAULTS):
        raise ConfigurationError("perception_configuration_invalid", "sealed perception settings are invalid")
    return validate({**DEFAULTS, **values})


def configuration_fields():
    return tuple(FieldDefinition(GROUP + "." + name, GROUP, GROUP,
        ValueKind.BOOLEAN if type(value) is bool else ValueKind.INTEGER if name in CONTEXT_LIMITS else ValueKind.TEXT,
        value, layers=(ConfigLayer.ROLE, ConfigLayer.WINDOW), owner_id=OWNER,
        **({"minimum": 0, "maximum": CONTEXT_LIMITS[name]} if name in CONTEXT_LIMITS else {}))
        for name, value in DEFAULTS.items())


class PerceptionConfigurationOwner(RoleSharedSettingsOwner):
    owner_id = OWNER

    def is_shared(self, field):
        return field.group_id == GROUP

    def window_write_role_default(self, field):
        return False

    def adopt_window_value_on_write(self, field, changed_fields):
        return False

    def preview_set(self, target, fields, *, changes):
        result = super().preview_set(target, fields, changes=changes)
        validate({key.removeprefix(GROUP + "."): item.value for key, item in result.items()})
        return result

    def write(self, target, fields, *, changes, reset, expected_revision, observed_at):
        with self.store.transaction():
            result = super().write(target, fields, changes=changes, reset=reset,
                                   expected_revision=expected_revision, observed_at=observed_at)
            validate({key.removeprefix(GROUP + "."): item.value
                      for key, item in self.read(target, fields).fields.items()})
            return result


class PerceptionSettings:
    def __init__(self, configuration):
        self.configuration = configuration

    def snapshot(self, actor, context, at, *, target=None):
        return require(self.configuration.read(actor, target=target or target_for(context), group_id=GROUP,
                                               observed_at=at))

    def capture(self, context, at):
        snapshot = self.snapshot(context.actor, context, at)
        settings = validate({key.removeprefix(GROUP + "."): value
                             for key, value in snapshot.values.items()})
        return {"settings": settings, "configuration_token": snapshot.resolution_token}


def read_perception_values(app, context, at=None, *, role_only=False):
    """Read validated perception settings for trusted internal date projections."""
    service = getattr(app, "perception_settings", None)
    if service is None or context is None:
        return dict(DEFAULTS)
    if not role_only and at is not None and callable(getattr(service, "capture", None)):
        try:
            captured = service.capture(context, at)
            if isinstance(captured, dict) and isinstance(captured.get("settings"), dict):
                return validate_snapshot(captured["settings"])
        except Exception:
            pass
    configuration = getattr(service, "configuration", None)
    if configuration is not None:
        try:
            target = role_target_for(context) if role_only else target_for(context)
            with configuration.store.read_snapshot():
                definitions = configuration.registry.group(GROUP)
                owner = configuration._owners[definitions[0].owner_id]
                snapshot = owner.read(target, definitions)
            return validate({key.removeprefix(GROUP + "."): field.value
                             for key, field in snapshot.fields.items()})
        except Exception:
            pass
    return dict(DEFAULTS)
