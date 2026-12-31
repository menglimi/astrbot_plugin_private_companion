"""Role-wide sleep defaults with explicit window overrides for routines."""

from dataclasses import replace
from datetime import time
import json
from zoneinfo import ZoneInfo

from companion_v2.configuration.models import ApplyMode, ConfigLayer, ConfigTarget, ConfigurationError
from companion_v2.configuration.owners import OwnerSnapshot
from companion_v2.configuration.role_settings import RoleSharedSettingsOwner
from companion_v2.configuration.registry import FieldDefinition, ValueKind
from companion_v2.foundation.refs import ScopeKind, ScopeRef
from companion_v2.storage.read_cache import cached_read
from .rest_gate import DEFAULTS as REST_GATE_DEFAULTS, LIMITS as REST_GATE_LIMITS
from .rest_gate import validate_changes as validate_rest_changes, validate_values as validate_rest_values
from .timezone_policy import DEFAULT_TIMEZONE_MODE, TIMEZONE_MODES, valid_timezone

GROUP = "role.life"
DEFAULTS = {"enabled": False, "diary_enabled": True, "diary_time": "23:50", "timezone": "Asia/Shanghai",
            "timezone_mode": DEFAULT_TIMEZONE_MODE,
            "sleep_enabled": False, "sleep_time": "00:30", "sleep_timezone": "Asia/Shanghai",
            "sleep_variation_minutes": 20, "sleep_window_minutes": 120, "sleep_minutes": 480,
            "sleepy_minutes": 60, "wind_down_minutes": 20, "wake_recovery_minutes": 30,
            "reading_enabled": False, "reading_previous_chars": 0, "reading_share_in_group": False, "derive_enabled": True,
            "diary_style_prompt": "",
            "dream_enabled": True, "dream_theme_candidates": "", "dream_mixed_themes_enabled": False,
            "dream_intimate_theme_enabled": False, "dream_afterglow_mode": "auto",
            "homeostasis_enabled": True,
            "homeostasis_bimodal_nap_enabled": True,
            "homeostasis_chat_burst_window_seconds": 90,
            "homeostasis_coregulation_hourly_cap_pct": 18,
            **REST_GATE_DEFAULTS}
OWNER = "role.life.settings"
SLEEP_RHYTHM_LIMITS = {
    "sleepy_minutes": (10, 240),
    "wind_down_minutes": (5, 120),
    "wake_recovery_minutes": (5, 180),
}
HOMEOSTASIS_LIMITS = {
    "homeostasis_chat_burst_window_seconds": (15, 300),
    "homeostasis_coregulation_hourly_cap_pct": (5, 35),
}
ROLE_SHARED_LIFE_FIELDS = frozenset((
    "timezone", "timezone_mode", "sleep_enabled", "sleep_time", "sleep_timezone",
    "sleep_variation_minutes", "sleep_window_minutes", "sleep_minutes",
    "sleepy_minutes", "wind_down_minutes", "wake_recovery_minutes",
    "reading_share_in_group",
    "homeostasis_enabled", "homeostasis_bimodal_nap_enabled",
    "homeostasis_chat_burst_window_seconds", "homeostasis_coregulation_hourly_cap_pct",
))
# Backward-compatible alias imported by configuration management, soul presets and tests.
SLEEP_FIELDS = ROLE_SHARED_LIFE_FIELDS
AFTERGLOW_MODES = ("auto", "轻", "标准", "明显")


def configuration_fields():
    fields = []
    for name, value in DEFAULTS.items():
        kind = ValueKind.BOOLEAN if type(value) is bool else ValueKind.INTEGER if type(value) is int else ValueKind.TEXT
        bounds = ({"minimum": 0, "maximum": 120} if name == "sleep_variation_minutes" else
                  {"minimum": 0, "maximum": 2000} if name == "reading_previous_chars" else
                  {"minimum": 0, "maximum": 360} if name == "sleep_window_minutes" else
                  {"minimum": SLEEP_RHYTHM_LIMITS[name][0], "maximum": SLEEP_RHYTHM_LIMITS[name][1]}
                  if name in SLEEP_RHYTHM_LIMITS else
                  {"minimum": HOMEOSTASIS_LIMITS[name][0], "maximum": HOMEOSTASIS_LIMITS[name][1]}
                  if name in HOMEOSTASIS_LIMITS else
                  {"minimum": REST_GATE_LIMITS[name][0], "maximum": REST_GATE_LIMITS[name][1]}
                  if name in REST_GATE_LIMITS else {"minimum": 1, "maximum": 1440})
        fields.append(FieldDefinition(GROUP + "." + name, GROUP, GROUP, kind, value,
            layers=(ConfigLayer.WINDOW, ConfigLayer.ROLE), apply_mode=ApplyMode.IMMEDIATE, owner_id=OWNER,
            **(bounds if kind is ValueKind.INTEGER else {})))
    return tuple(fields)


def target_for(context):
    return ConfigTarget(context.scope.installation_id, ConfigLayer.WINDOW, context.role_binding.role, context.scope)


def values(snapshot):
    # A configuration-service snapshot carries ``values``; an owner snapshot
    # carries the same effective fields under ``fields``.
    source = getattr(snapshot, "values", None)
    if not isinstance(source, dict):
        source = {key: field.value for key, field in snapshot.fields.items()}
    result = {name.rsplit(".", 1)[-1]: value for name, value in source.items()}
    ZoneInfo(result["timezone"])
    ZoneInfo(result["sleep_timezone"])
    if result.get("timezone_mode", DEFAULT_TIMEZONE_MODE) not in TIMEZONE_MODES:
        raise ValueError("unsupported role timezone mode")
    result["timezone_mode"] = result.get("timezone_mode", DEFAULT_TIMEZONE_MODE)
    for name in ("diary_time", "sleep_time"):
        parsed = time.fromisoformat(result[name])
        if parsed.tzinfo is not None or parsed.second or parsed.microsecond or len(result[name]) != 5:
            raise ValueError("use HH:MM local time")
    if type(result["sleep_variation_minutes"]) is not int or not 0 <= result["sleep_variation_minutes"] <= 120:
        raise ValueError("sleep variation must be 0..120 minutes")
    if type(result["sleep_window_minutes"]) is not int or not 0 <= result["sleep_window_minutes"] <= 360:
        raise ValueError("sleep window must be 0..360 minutes")
    for name, (low, high) in SLEEP_RHYTHM_LIMITS.items():
        val = result.get(name, DEFAULTS[name])
        if type(val) is not int or not low <= val <= high:
            raise ValueError(f"{name} must be {low}..{high} minutes")
        result[name] = val
    for name in ("homeostasis_enabled", "homeostasis_bimodal_nap_enabled"):
        val = result.get(name, DEFAULTS[name])
        if type(val) is not bool:
            raise ValueError(f"{name} must be a boolean")
        result[name] = val
    for name, (low, high) in HOMEOSTASIS_LIMITS.items():
        val = result.get(name, DEFAULTS[name])
        if type(val) is not int or not low <= val <= high:
            raise ValueError(f"{name} must be {low}..{high}")
        result[name] = val
    if result["dream_afterglow_mode"] not in AFTERGLOW_MODES:
        raise ValueError("unsupported dream afterglow mode")
    # The eight rest-gate fields are closed here too, so a malformed stored value
    # degrades to the defaults instead of reaching the reply gate.
    validate_rest_values(result)
    return result


def dream_settings(runtime, context):
    """Best-effort dream writing preferences; unusable stored values degrade to defaults."""
    try:
        snapshot = LifeConfigurationOwner(runtime).read(target_for(context), configuration_fields())
        return values(snapshot)
    except (ValueError, TypeError):
        return dict(DEFAULTS)


class LifeConfigurationOwner(RoleSharedSettingsOwner):
    owner_id = OWNER
    # Before role-wide sleep settings were introduced, this group used the
    # generic sparse owner.  Keep that identity readable for an already
    # recorded operation, but never accept it for a newly created operation.
    legacy_owner_ids = ("configuration",)

    def is_shared(self, field):
        return field.group_id == GROUP and field.field_id.rsplit(".", 1)[-1] in ROLE_SHARED_LIFE_FIELDS

    def role_value_overrides_window(self, field):
        return field.field_id == GROUP + ".timezone"

    def adopt_window_value_on_write(self, field, changed_fields):
        if field.field_id in (GROUP + ".timezone_mode", GROUP + ".timezone"):
            return field.field_id in changed_fields
        return super().adopt_window_value_on_write(field, changed_fields)

    def _validate_timezone_mode_changes(self, changes):
        key = GROUP + ".timezone_mode"
        if key in (changes or {}):
            value = changes[key]
            if value not in TIMEZONE_MODES:
                raise ConfigurationError("life_timezone_mode_invalid",
                                         "timezone_mode must be follow_user or role_city")

    # The rest-gate fields are window-scoped and must not reach the reader in a
    # shape it would have to coerce, so a write is checked before it is stored.
    def preview_set(self, target, fields, *, changes):
        result = super().preview_set(target, fields, changes=changes)
        self._validate_timezone_mode_changes(changes)
        validate_rest_changes(changes)
        return result

    def write(self, target, fields, *, changes, reset, expected_revision, observed_at):
        self._validate_timezone_mode_changes(changes)
        validate_rest_changes(changes, reset)
        return super().write(target, fields, changes=changes, reset=reset,
                             expected_revision=expected_revision, observed_at=observed_at)

    def read(self, target, fields):
        snapshot = super().read(target, fields)
        snapshot = self._inherit_previous_window(target, fields, snapshot)
        timezone_id, sleep_timezone_id = GROUP + ".timezone", GROUP + ".sleep_timezone"
        if (sleep_timezone_id in snapshot.fields and snapshot.fields[sleep_timezone_id].source is None
                and timezone_id in snapshot.fields):
            fallback = dict(snapshot.fields)
            fallback[sleep_timezone_id] = replace(fallback[sleep_timezone_id], value=fallback[timezone_id].value,
                source=fallback[timezone_id].source, explicit=fallback[timezone_id].explicit,
                source_revision=fallback[timezone_id].source_revision)
            snapshot = OwnerSnapshot(snapshot.revision, snapshot.dependencies, fallback, snapshot.lifecycle_token)
        return snapshot

    def _inherit_previous_window(self, target, fields, snapshot):
        """Keep an opted-in private window's routine settings when AstrBot rotates its conversation.

        Each unconfigured field falls back independently to the most recent prior
        private window of the same participant that explicitly set that field, so
        writing one field on the rotated window (such as ``role.life.enabled``)
        never drops the remaining customized fields back to defaults.
        """
        scope = target.scope
        if (target.layer is not ConfigLayer.WINDOW or target.role is None or scope is None
                or not scope.is_resolved or scope.kind is not ScopeKind.PRIVATE):
            return snapshot
        missing = {
            key for key, value in snapshot.fields.items()
            if key != GROUP + ".timezone" and value.source is None
        }
        if not missing:
            return snapshot
        field_ids = tuple(sorted(missing))
        placeholders = ",".join("?" for _ in field_ids)
        subject_id = target.subject.subject_id if target.subject else None
        cache_key = (
            "role.life.prior_windows",
            target.installation_id,
            target.role.subject_id,
            subject_id,
            scope.platform,
            scope.bot_id,
            scope.account_id,
            scope.native_scope_id,
            scope.session_id,
            scope.conversation_id,
            field_ids,
        )
        prior_target_jsons = cached_read(
            self.store,
            cache_key,
            frozenset({"configuration_targets", "configuration_values"}),
            lambda: tuple(
                row["target_json"]
                for row in self.store.read_all(
                    f"""SELECT DISTINCT t.target_json, t.updated_at, t.target_key
                        FROM configuration_values v JOIN configuration_targets t USING (target_key)
                        WHERE v.field_id IN ({placeholders})
                          AND json_extract(t.target_json, '$.layer') = 'window'
                          AND json_extract(t.target_json, '$.installation_id') = ?
                          AND json_extract(t.target_json, '$.role_id') = ?
                          AND json_extract(t.target_json, '$.subject_id') IS ?
                          AND json_extract(t.target_json, '$.scope.kind') = 'private'
                          AND json_extract(t.target_json, '$.scope.platform') = ?
                          AND json_extract(t.target_json, '$.scope.bot_id') = ?
                          AND json_extract(t.target_json, '$.scope.account_id') = ?
                          AND json_extract(t.target_json, '$.scope.native_scope_id') = ?
                          AND json_extract(t.target_json, '$.scope.session_id') = ?
                          AND json_extract(t.target_json, '$.scope.conversation_id') <> ?
                        ORDER BY t.updated_at DESC, t.target_key DESC""",
                    (*field_ids, target.installation_id, target.role.subject_id, subject_id,
                     scope.platform, scope.bot_id, scope.account_id, scope.native_scope_id,
                     scope.session_id, scope.conversation_id),
                )
            ),
        )
        if not prior_target_jsons:
            return snapshot
        inherited = {}
        dependencies = list(snapshot.dependencies)
        remaining = set(missing)
        for target_json in prior_target_jsons:
            if not remaining:
                break
            previous = replace(target, scope=ScopeRef.restore(json.loads(target_json)["scope"]))
            prior = super().read(previous, fields)
            added = {
                key: replace(value, explicit=False)
                for key, value in prior.fields.items()
                if key in remaining and value.source == previous
            }
            if not added:
                continue
            inherited.update(added)
            remaining.difference_update(added)
            dependencies.extend(prior.dependencies)
        if not inherited:
            return snapshot
        return replace(
            snapshot,
            fields={**snapshot.fields, **inherited},
            dependencies=tuple(dict.fromkeys(dependencies)),
        )


def migrate_life_timezone_to_role(runtime):
    """Promote the newest valid private-window timezone for each role and bot."""
    from companion_v2.configuration.migrations import promote_values_to_role
    from companion_v2.storage.runtime import table_exists

    store = runtime.configuration_store
    if not table_exists(store, "configuration_targets") or not table_exists(store, "configuration_values"):
        return 0
    marker = "migration:role-life-timezone:v1"
    if store.read_one("SELECT 1 FROM runtime_metadata WHERE key = ?", (marker,)):
        return 0

    field_id = GROUP + ".timezone"
    fields = tuple(field for field in configuration_fields() if field.field_id == field_id)
    with store.transaction() as connection:
        if connection.execute("SELECT 1 FROM runtime_metadata WHERE key = ?", (marker,)).fetchone():
            return 0
        has_legacy = connection.execute(
            """SELECT 1 FROM configuration_values JOIN configuration_targets USING (target_key)
               WHERE field_id = ? AND json_extract(target_json, '$.layer') = 'window' LIMIT 1""",
            (field_id,),
        ).fetchone()
        if not has_legacy:
            return 0
        promoted = promote_values_to_role(store, fields, accept_value=lambda value: valid_timezone(value) == value)
        connection.execute("INSERT INTO runtime_metadata(key, value) VALUES (?, 'complete')", (marker,))
    return len(promoted)
