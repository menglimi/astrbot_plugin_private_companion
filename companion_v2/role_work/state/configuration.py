"""Unified state and platform-presentation options with exact private grants."""

from companion_v2.configuration.models import ApplyMode, ConfigLayer, ConfigTarget, ConfigurationError
from companion_v2.configuration.registry import FieldDefinition, ValueKind
from companion_v2.execution.models import digest
from companion_v2.foundation.refs import ScopeKind
from companion_v2.identity_policy.models import AuthorizationTier, GrantState
from companion_v2.identity_policy.personas import PersonaDirectory
from companion_v2.identity_policy.repository import PersistentIdentityDirectory
from companion_v2.storage.read_cache import RevisionReadCache
from .cycle import DEFAULTS as CYCLE_DEFAULTS, validate_settings
from .humanized import DEFAULTS as HUMANIZED_DEFAULTS, LIMITS as HUMANIZED_LIMITS
from .humanized import validate_settings as validate_humanized
from .projection_policy import (
    DEFAULT_STATE_PROJECTION_STYLE,
    STATE_PROJECTION_STYLES,
)
from .settings_scope import PRESENCE_FIELDS, PhysicalSettingsOwner, role_preference
from ..background_gate import (
    DEFAULT_BACKGROUND_GATE_ENGINE,
    validate_gate_engine as validate_background_gate_engine,
)

from companion_v2.conversation.context_budgets import (
    HARD_CAP_STATE_DIALOGUE_CHARS,
    HARD_CAP_STATE_DIALOGUE_ITEMS,
    HARD_CAP_STATE_DIALOGUE_LOOKBACK_DAYS,
)

DEFAULT_DIALOGUE_LOOKBACK_DAYS = 3
MAX_DIALOGUE_LOOKBACK_DAYS = HARD_CAP_STATE_DIALOGUE_LOOKBACK_DAYS
DEFAULT_DIALOGUE_LIMIT = 32
MAX_DIALOGUE_LIMIT = HARD_CAP_STATE_DIALOGUE_ITEMS
DEFAULT_DIALOGUE_MAX_CHARS = 10000
MAX_DIALOGUE_MAX_CHARS = HARD_CAP_STATE_DIALOGUE_CHARS
from companion_v2.agenda.planning_config import DEFAULTS as PLANNING_DEFAULTS, MAXIMUMS as PLANNING_MAXIMUMS
from companion_v2.agenda.planning_config import WEATHER_MAX_AGE_MINIMUM
from companion_v2.agenda.planning_config import validate_settings as validate_planning
from companion_v2.agenda.calendar_access import revoke_role_calendar_grants

GROUP = "role.state"
OWNER = "role.state.settings"
FEATURE_SWITCHES = {name: name + "_enabled" for name in (
    "energy", "health", "hunger", "sleep", "cycle", "mood", "busy", "location")}
SPECIAL_DISPLAY_FEATURES = ("health", "hunger", "sleep", "cycle", "busy")
DEFAULT_GRANT_SCOPE = "role"
GRANT_SCOPES = frozenset({"window", "role"})
DEFAULT_PRESENCE_PRIORITY = "custom_first"
PRESENCE_PRIORITIES = frozenset({"custom_first", "online_first"})
DEFAULT_STATE_INJECTION_MODE = "full"
STATE_INJECTION_MODES = frozenset({"full", "feeling_only"})
DEFAULT_REPLY_CYCLE_HINT_MODE = "default"
REPLY_CYCLE_HINT_MODES = frozenset({"default", "phase_preference", "off"})
DEFAULTS = {"enabled": False, "maintenance_grant_scope": DEFAULT_GRANT_SCOPE,
    "background_gate_engine": DEFAULT_BACKGROUND_GATE_ENGINE,
    "maintenance_minutes": 30, "hunger_enabled": True,
    "health_enabled": True, "cycle_enabled": False, "calendar_enabled": True,
    "energy_enabled": True, "sleep_enabled": True, "busy_enabled": True, "location_enabled": True,
    "reply_state_injection_mode": DEFAULT_STATE_INJECTION_MODE,
    "proactive_state_injection_mode": DEFAULT_STATE_INJECTION_MODE,
    "state_projection_style": DEFAULT_STATE_PROJECTION_STYLE,
    "reply_cycle_hint_mode": DEFAULT_REPLY_CYCLE_HINT_MODE,
    "energy_expression_prompt": "", "hunger_expression_prompt": "", "health_expression_prompt": "",
    "home_show_energy": True, "home_show_health": True, "home_show_hunger": True,
    "home_show_sleep": True, "home_show_cycle": True, "home_show_busy": True,
    "home_show_location": True, "home_show_mood": True,
    **{"home_only_special_" + name: False for name in SPECIAL_DISPLAY_FEATURES},
    # Refresh without a stop/start toggle. Four seconds reduces request frequency;
    # actual expiry and flicker depend on the QQ client and need field validation.
    "typing_enabled": False, "typing_refresh_seconds": 4, "presence_enabled": False,
    "online_status_enabled": False, "presence_priority": DEFAULT_PRESENCE_PRIORITY,
    # Bounded mood dynamics. The probability shape the update, the half-life shapes the
    # regression, and the step cap keeps one message from swinging an axis to an extreme.
    # Retained for stored-config compatibility; role simulation is always persona-wide.
    "mood_enabled": False, "mood_cross_window": True, "mood_update_probability": 0.6,
    "mood_interest_window_minutes": 120, "mood_update_max_delta": 2,
    "mood_decay_half_life_minutes": 90, "mood_neutral_band": 3,
    # Bounded humanised expression plus the V1 daily-review cadence/retention.
    "maintenance_dialogue_lookback_days": DEFAULT_DIALOGUE_LOOKBACK_DAYS,
    "maintenance_dialogue_limit": DEFAULT_DIALOGUE_LIMIT,
    "maintenance_dialogue_max_chars": DEFAULT_DIALOGUE_MAX_CHARS,
    **HUMANIZED_DEFAULTS, **CYCLE_DEFAULTS, **PLANNING_DEFAULTS}
MOOD_LIMITS = {"mood_interest_window_minutes": (5, 1440), "mood_update_max_delta": (1, 4),
    "mood_decay_half_life_minutes": (5, 1440), "mood_neutral_band": (1, 4)}
MAINTENANCE_CONTEXT_LIMITS = {
    "maintenance_dialogue_lookback_days": (1, MAX_DIALOGUE_LOOKBACK_DAYS),
    "maintenance_dialogue_limit": (0, MAX_DIALOGUE_LIMIT),
    "maintenance_dialogue_max_chars": (0, MAX_DIALOGUE_MAX_CHARS),
}
PERMISSIONS = {"enabled": ("role.state.read", "role.state.maintain"),
    "typing_enabled": ("platform.typing",), "presence_enabled": ("platform.presence",),
    "online_status_enabled": ("platform.presence",)}
EXPRESSION_PROMPTS = ("energy_expression_prompt", "hunger_expression_prompt", "health_expression_prompt")


def validate_expression_prompts(values):
    for name in EXPRESSION_PROMPTS:
        value = values.get(name, "")
        if type(value) is not str or len(value) > 512:
            raise ConfigurationError("state_expression_prompt_invalid", f"{name} must be text up to 512 characters")


def validate_grant_scope(values):
    scope = values.get("maintenance_grant_scope", DEFAULT_GRANT_SCOPE)
    if scope not in GRANT_SCOPES:
        raise ConfigurationError("state_grant_scope_invalid",
            "maintenance_grant_scope must be 'window' or 'role'")


def validate_presence_priority(values):
    priority = values.get("presence_priority", DEFAULT_PRESENCE_PRIORITY)
    if priority not in PRESENCE_PRIORITIES:
        raise ConfigurationError("state_presence_priority_invalid",
            "presence_priority must be 'custom_first' or 'online_first'")


def validate_injection_modes(values):
    for name in ("reply_state_injection_mode", "proactive_state_injection_mode"):
        mode = values.get(name, DEFAULT_STATE_INJECTION_MODE)
        if type(mode) is not str or mode not in STATE_INJECTION_MODES:
            raise ConfigurationError(
                "state_injection_mode_invalid",
                f"{name} must be 'full' or 'feeling_only'",
            )


def validate_reply_cycle_hint_mode(values):
    mode = values.get("reply_cycle_hint_mode", DEFAULT_REPLY_CYCLE_HINT_MODE)
    if type(mode) is not str or mode not in REPLY_CYCLE_HINT_MODES:
        raise ConfigurationError(
            "state_cycle_hint_mode_invalid",
            "reply_cycle_hint_mode must be 'default', 'phase_preference', or 'off'",
        )


def validate_state_projection_style(values):
    style = values.get("state_projection_style", DEFAULT_STATE_PROJECTION_STYLE)
    if type(style) is not str or style not in STATE_PROJECTION_STYLES:
        raise ConfigurationError(
            "state_projection_style_invalid",
            "state_projection_style must be 'structured' or 'embodied_prose'",
        )


def validate_maintenance_context(values):
    for name, (low, high) in MAINTENANCE_CONTEXT_LIMITS.items():
        value = values.get(name, DEFAULTS[name])
        if type(value) is not int or not low <= value <= high:
            raise ConfigurationError(
                "state_maintenance_context_invalid",
                f"{name} must be an integer from {low} to {high}",
            )


def validate_mood_settings(values):
    """Mood bounds are closed here too, so a page or direct write cannot widen them."""
    for name, (low, high) in MOOD_LIMITS.items():
        value = values[name]
        if type(value) is not int or not low <= value <= high:
            raise ConfigurationError("state_mood_settings", f"{name} must be an integer from {low} to {high}")
    probability = values["mood_update_probability"]
    if type(probability) not in (int, float) or not 0 <= probability <= 1:
        raise ConfigurationError("state_mood_settings", "mood_update_probability must be a fraction from 0 to 1")
    for name in ("mood_enabled", "mood_cross_window"):
        if type(values[name]) is not bool:
            raise ConfigurationError("state_mood_settings", f"{name} must be a boolean")


def sync_window_grants(runtime, target, participant, settings, changed, observed_at):
    if target.layer is not ConfigLayer.WINDOW or participant is None:
        return
    identity = PersistentIdentityDirectory(runtime)
    for action in {action for actions in PERMISSIONS.values() for action in actions}:
        options = [name for name, actions in PERMISSIONS.items() if action in actions]
        if not changed.intersection(options):
            continue
        prefix = "state-grant:" + digest([target.key, participant, action]) + ":"
        for grant in identity.snapshot().grants:
            if grant.grant_id.startswith(prefix) and grant.state is GrantState.ACTIVE:
                identity.revoke_grant(grant.grant_id, revoked_at=observed_at,
                                      expected_revision=identity.revision)
        if any(settings[name] for name in options):
            identity.issue_grant(grant_id=prefix + str(identity.revision), subject=participant,
                scope=target.scope, capability=action, tier=AuthorizationTier.STANDARD,
                valid_from=observed_at, expected_revision=identity.revision)


def target_for(context):
    return ConfigTarget(context.scope.installation_id, ConfigLayer.WINDOW, context.role_binding.role, context.scope)


def migrate_presence_to_role(runtime):
    """Promote legacy window-scoped QQ presence switches to role defaults."""
    from companion_v2.configuration.migrations import promote_values_to_role
    fields = tuple(field for field in configuration_fields()
                   if field.field_id.rsplit(".", 1)[-1] in PRESENCE_FIELDS)
    return promote_values_to_role(runtime, fields)


_GRANT_MEMO_MAIN_TABLES = frozenset({
    "identity_grants",
    "identity_policy_metadata",
    "identity_bindings",
    "role_bindings",
})
_GRANT_MEMO_CONFIG_TABLES = frozenset({
    "configuration_values",
    "configuration_targets",
})
_GRANT_MEMO_MAX_ENTRIES = 256


def _grants_memo_token(runtime):
    main_cache = getattr(runtime, "_read_cache", None)
    if not isinstance(main_cache, RevisionReadCache):
        return None
    config_store = getattr(runtime, "configuration_store", None)
    if config_store is None:
        config_store = getattr(runtime, "_configuration_store", None)
    if config_store is None or config_store is runtime:
        return main_cache.epoch_token(_GRANT_MEMO_MAIN_TABLES | _GRANT_MEMO_CONFIG_TABLES)
    cfg_cache = getattr(config_store, "_read_cache", None)
    if not isinstance(cfg_cache, RevisionReadCache):
        return None
    main_tok = main_cache.epoch_token(_GRANT_MEMO_MAIN_TABLES)
    cfg_tok = cfg_cache.epoch_token(_GRANT_MEMO_CONFIG_TABLES)
    if main_tok is None or cfg_tok is None:
        return None
    return (main_tok, cfg_tok)


def _grants_memo_store(runtime):
    memo = getattr(runtime, "_state_grants_memo", None)
    if not isinstance(memo, dict):
        memo = {}
        try:
            setattr(runtime, "_state_grants_memo", memo)
        except Exception:
            return None
    return memo


def ensure_window_presentation_grants(runtime, context, observed_at):
    """Issue missing grants for a private window after role-level presence changes."""
    if context.scope.kind is not ScopeKind.PRIVATE:
        return
    memo_token = _grants_memo_token(runtime)
    memo = _grants_memo_store(runtime) if memo_token is not None else None
    subject = context.actor.subject
    memo_key = ("presentation", context.key, subject.kind.value, subject.subject_id)
    if memo is not None:
        cached = memo.get(memo_key)
        if cached is not None and cached[0] == memo_token and observed_at >= cached[1]:
            return
    target = target_for(context)
    fields = configuration_fields()
    snapshot = StateConfigurationOwner(runtime).read(target, fields)
    settings = {name: snapshot.fields[GROUP + "." + name].value for name in DEFAULTS}
    identity = PersistentIdentityDirectory(runtime)
    by_action = {}
    for option in ("typing_enabled", "presence_enabled", "online_status_enabled"):
        for action in PERMISSIONS[option]:
            by_action.setdefault(action, set()).add(option)
    has_time_bounded = False
    for action, options in by_action.items():
        prefix = "state-grant:" + digest([target.key, subject, action]) + ":"
        subject_grants = (
            identity.grants_for_subject_capability(subject, action)
            if callable(getattr(identity, "grants_for_subject_capability", None))
            else identity.grants_for_subject(subject)
        )
        matching = tuple(grant for grant in subject_grants
                         if grant.grant_id.startswith(prefix) and grant.scope == target.scope)
        for grant in matching:
            if grant.expires_at is not None or grant.valid_from > observed_at:
                has_time_bounded = True
        active = tuple(grant for grant in matching if grant.state is GrantState.ACTIVE
                       and grant.valid_from <= observed_at
                       and (grant.expires_at is None or grant.expires_at > observed_at))
        if not any(settings[name] for name in options):
            for grant in active:
                identity.revoke_grant(grant.grant_id, revoked_at=observed_at,
                                      expected_revision=identity.revision)
            continue
        if matching:
            continue
        identity.issue_grant(grant_id=prefix + str(identity.revision), subject=subject,
            scope=target.scope, capability=action, tier=AuthorizationTier.STANDARD,
            valid_from=observed_at, expected_revision=identity.revision)
    if memo is not None and not has_time_bounded:
        post_token = _grants_memo_token(runtime)
        if post_token is not None:
            if len(memo) >= _GRANT_MEMO_MAX_ENTRIES:
                memo.clear()
            memo[memo_key] = (post_token, observed_at)


def ensure_role_state_grants(runtime, context, observed_at):
    """Issue the role-wide state grants for this private window.

    The default ``role`` mode treats one private window's opt-in as the role's
    opt-in and walks other windows automatically.  The stricter ``window`` mode
    keeps the grant tied to the window where the user enabled or re-saved
    maintenance, so one participant cannot authorize another participant's
    private window.  Existing grants and explicit revocations are left
    untouched in either mode.
    """
    if context.scope.kind is not ScopeKind.PRIVATE:
        return
    memo_token = _grants_memo_token(runtime)
    memo = _grants_memo_store(runtime) if memo_token is not None else None
    subject = context.actor.subject
    memo_key = ("role_state", context.key, subject.kind.value, subject.subject_id)
    if memo is not None and memo.get(memo_key) == memo_token:
        return
    target = target_for(context)
    fields = configuration_fields()
    snapshot = StateConfigurationOwner(runtime).read(target, fields)
    if snapshot.fields[GROUP + ".maintenance_grant_scope"].value != "role":
        if memo is not None:
            post_token = _grants_memo_token(runtime)
            if post_token is not None:
                if len(memo) >= _GRANT_MEMO_MAX_ENTRIES:
                    memo.clear()
                memo[memo_key] = post_token
        return
    if not bool(snapshot.fields[GROUP + ".enabled"].value):
        if memo is not None:
            post_token = _grants_memo_token(runtime)
            if post_token is not None:
                if len(memo) >= _GRANT_MEMO_MAX_ENTRIES:
                    memo.clear()
                memo[memo_key] = post_token
        return
    identity = PersistentIdentityDirectory(runtime)
    for action in PERMISSIONS["enabled"]:
        prefix = "state-grant:" + digest([target.key, subject, action]) + ":"
        subject_grants = (
            identity.grants_for_subject_capability(subject, action)
            if callable(getattr(identity, "grants_for_subject_capability", None))
            else identity.grants_for_subject(subject)
        )
        matching = tuple(grant for grant in subject_grants
                         if grant.grant_id.startswith(prefix) and grant.scope == target.scope)
        if matching:
            continue
        identity.issue_grant(grant_id=prefix + str(identity.revision), subject=subject,
            scope=target.scope, capability=action, tier=AuthorizationTier.STANDARD,
            valid_from=observed_at, expected_revision=identity.revision)
    if memo is not None:
        post_token = _grants_memo_token(runtime)
        if post_token is not None:
            if len(memo) >= _GRANT_MEMO_MAX_ENTRIES:
                memo.clear()
            memo[memo_key] = post_token


def role_target_for(context):
    return ConfigTarget(context.scope.installation_id, ConfigLayer.ROLE, context.role_binding.role,
                        bot_id=context.scope.bot_id)


def configuration_fields():
    fields = []
    for name, value in DEFAULTS.items():
        kind = (ValueKind.BOOLEAN if type(value) is bool else ValueKind.PROBABILITY if name == "mood_update_probability"
                else ValueKind.INTEGER if type(value) is int else ValueKind.TEXT)
        bounds = {}
        if name in MOOD_LIMITS:
            bounds = {"minimum": MOOD_LIMITS[name][0], "maximum": MOOD_LIMITS[name][1]}
        elif name in MAINTENANCE_CONTEXT_LIMITS:
            bounds = {"minimum": MAINTENANCE_CONTEXT_LIMITS[name][0],
                      "maximum": MAINTENANCE_CONTEXT_LIMITS[name][1]}
        elif name in HUMANIZED_LIMITS:
            bounds = {"minimum": HUMANIZED_LIMITS[name][0], "maximum": HUMANIZED_LIMITS[name][1]}
        elif name == "planning_weather_max_age_minutes":
            # Bounded here too, so the registry cannot advertise a value validate_settings rejects.
            bounds = {"minimum": WEATHER_MAX_AGE_MINIMUM, "maximum": PLANNING_MAXIMUMS[name]}
        elif name == "cycle_discomfort_chance":
            bounds = {"minimum": 0, "maximum": 100}
        elif kind is ValueKind.INTEGER:
            phase_energy = name.startswith("cycle_") and name.endswith("_energy")
            bounds = {"minimum": -50 if phase_energy else 1,
                      "maximum": PLANNING_MAXIMUMS.get(name, 30 if name.startswith("cycle_")
                                                       else 10 if name == "typing_refresh_seconds" else 1440)}
        fields.append(FieldDefinition(GROUP + "." + name, GROUP, GROUP, kind, value,
            layers=(ConfigLayer.ROLE, ConfigLayer.WINDOW), apply_mode=ApplyMode.IMMEDIATE,
            core_only=True, owner_id=OWNER, **bounds))
    return tuple(fields)


class StateConfigurationOwner(PhysicalSettingsOwner):
    owner_id = OWNER
    writes_main_runtime = True

    def preview_set(self, target, fields, *, changes):
        result = super().preview_set(target, fields, changes=changes)
        values = {key.rsplit(".", 1)[-1]: field.value for key, field in result.items()}
        validate_expression_prompts(values)
        validate_settings(values)
        validate_planning(values)
        validate_mood_settings(values)
        validate_humanized(values)
        validate_grant_scope(values)
        validate_background_gate_engine(values)
        validate_presence_priority(values)
        validate_injection_modes(values)
        validate_state_projection_style(values)
        validate_reply_cycle_hint_mode(values)
        validate_maintenance_context(values)
        return result

    def write(self, target, fields, *, changes, reset, expected_revision, observed_at):
        with self.runtime.transaction(), self.store.transaction():
            names = {key.rsplit(".", 1)[-1] for key in (*changes, *reset)}
            if target.layer is ConfigLayer.ROLE and any(not role_preference(name) for name in names):
                raise ConfigurationError("state_configuration_scope_not_supported",
                    "typing presentation settings belong to the selected window")
            participant = None
            if target.layer is ConfigLayer.WINDOW:
                route = PersonaDirectory(self.runtime).resolve(target.scope, observed_at=observed_at)
                if (target.scope.kind is not ScopeKind.PRIVATE or not route.is_success
                        or route.unwrap().binding.role != target.role or route.unwrap().route.user is None):
                    raise ConfigurationError("state_target_changed", "select the current private role and participant")
                participant = route.unwrap().route.user
            proposed = {key.rsplit(".", 1)[-1]: field.value for key, field in self.read(target, fields).fields.items()}
            proposed.update({key.rsplit(".", 1)[-1]: value for key, value in changes.items()})
            proposed.update({key.rsplit(".", 1)[-1]: DEFAULTS[key.rsplit(".", 1)[-1]] for key in reset})
            validate_settings(proposed)
            validate_expression_prompts(proposed)
            validate_planning(proposed)
            validate_mood_settings(proposed)
            validate_humanized(proposed)
            validate_grant_scope(proposed)
            validate_background_gate_engine(proposed)
            validate_presence_priority(proposed)
            validate_injection_modes(proposed)
            validate_state_projection_style(proposed)
            validate_reply_cycle_hint_mode(proposed)
            validate_maintenance_context(proposed)
            saved = super().write(target, fields, changes=changes, reset=reset,
                                  expected_revision=expected_revision, observed_at=observed_at)
            changed = {key.rsplit(".", 1)[-1] for key in (*changes, *reset)}
            if "calendar_enabled" in changed and not proposed["calendar_enabled"]:
                identity = PersistentIdentityDirectory(self.runtime)
                revoke_role_calendar_grants(identity, installation_id=target.installation_id,
                    bot_id=target.bot_id, role=target.role, revoked_at=observed_at)
            sync_window_grants(self.runtime, target, participant, proposed, changed, observed_at)
            return saved
