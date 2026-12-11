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
from .rest_gate import DEFAULTS as REST_GATE_DEFAULTS, LIMITS as REST_GATE_LIMITS
from .rest_gate import validate_changes as validate_rest_changes, validate_values as validate_rest_values
from .timezone_policy import DEFAULT_TIMEZONE_MODE, TIMEZONE_MODES

GROUP = "role.life"
DEFAULTS = {"enabled": False, "diary_enabled": True, "diary_time": "23:50", "timezone": "Asia/Shanghai",
            "timezone_mode": DEFAULT_TIMEZONE_MODE,
            "sleep_enabled": False, "sleep_time": "00:30", "sleep_timezone": "Asia/Shanghai",
            "sleep_variation_minutes": 20, "sleep_window_minutes": 120, "sleep_minutes": 480,
            "reading_enabled": False, "reading_share_in_group": False, "derive_enabled": True,
            "diary_style_prompt": "",
            "dream_theme_candidates": "", "dream_mixed_themes_enabled": False,
            "dream_intimate_theme_enabled": False, "dream_afterglow_mode": "auto",
            **REST_GATE_DEFAULTS}
OWNER = "role.life.settings"
ROLE_SHARED_LIFE_FIELDS = frozenset((
    "timezone", "timezone_mode", "sleep_enabled", "sleep_time", "sleep_timezone",
    "sleep_variation_minutes", "sleep_window_minutes", "sleep_minutes",
    "reading_share_in_group",
))
# Backward-compatible alias imported by configuration management, soul presets and tests.
SLEEP_FIELDS = ROLE_SHARED_LIFE_FIELDS
AFTERGLOW_MODES = ("auto", "轻", "标准", "明显")


def configuration_fields():
    fields = []
    for name, value in DEFAULTS.items():
        kind = ValueKind.BOOLEAN if type(value) is bool else ValueKind.INTEGER if type(value) is int else ValueKind.TEXT
        bounds = ({"minimum": 0, "maximum": 120} if name == "sleep_variation_minutes" else
                  {"minimum": 0, "maximum": 360} if name == "sleep_window_minutes" else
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

    def role_explicit_value_overrides_window(self, field):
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
        """Keep an opted-in private window's routine when AstrBot rotates its conversation."""
        enabled = snapshot.fields.get(GROUP + ".enabled")
        scope = target.scope
        if (target.layer is not ConfigLayer.WINDOW or scope is None or not scope.is_resolved
                or scope.kind is not ScopeKind.PRIVATE or enabled is None or enabled.source is not None):
            return snapshot
        row = self.store.read_one("""SELECT t.target_json
            FROM configuration_values v JOIN configuration_targets t USING (target_key)
            WHERE v.field_id = ? AND json_extract(t.target_json, '$.layer') = 'window'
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
            ORDER BY t.updated_at DESC, t.target_key DESC LIMIT 1""",
            (GROUP + ".enabled", target.installation_id, target.role.subject_id,
             target.subject.subject_id if target.subject else None, scope.platform, scope.bot_id,
             scope.account_id, scope.native_scope_id, scope.session_id, scope.conversation_id))
        if row is None:
            return snapshot
        previous = replace(target, scope=ScopeRef.restore(json.loads(row["target_json"])["scope"]))
        prior = super().read(previous, fields)
        inherited = {key: replace(value, explicit=False) for key, value in prior.fields.items()
                     if value.source == previous and snapshot.fields[key].source is None}
        return replace(snapshot, fields={**snapshot.fields, **inherited},
                       dependencies=tuple(dict.fromkeys((*snapshot.dependencies, *prior.dependencies))))


def migrate_life_timezone_to_role(runtime):
    """Promote legacy window-layer ``role.life.timezone`` to role scope and clean orphaned window overrides.

    Idempotent and safe to run on every startup:
    1. Promotes any valid private-window ``role.life.timezone`` onto its role target
       when the role target does not yet have an explicit ``role.life.timezone``.
    2. Removes orphaned window-layer ``role.life.timezone`` rows so the Dashboard
       never displays a misleading per-session ``(本会话覆盖)`` badge on a role-shared field.
    """
    from companion_v2.configuration.migrations import promote_values_to_role
    from companion_v2.storage.runtime import table_exists

    store = getattr(runtime, "configuration_store", runtime)
    if (store is None or not table_exists(store, "configuration_targets")
            or not table_exists(store, "configuration_values")):
        return {"promoted": 0, "cleaned_window_overrides": 0}
    tz_field_id = GROUP + ".timezone"
    tz_fields = tuple(field for field in configuration_fields() if field.field_id == tz_field_id)
    promoted = promote_values_to_role(store, tz_fields)
    cleaned = 0
    installation_id = getattr(store, "installation_id", None)
    with store.transaction() as connection:
        rows = connection.execute(
            """SELECT v.target_key, t.target_json
               FROM configuration_values AS v
               JOIN configuration_targets AS t USING (target_key)
               WHERE v.field_id = ?""",
            (tz_field_id,),
        ).fetchall()
        window_keys = []
        for row in rows:
            try:
                target_doc = json.loads(row["target_json"])
            except (TypeError, ValueError):
                continue
            if (type(target_doc) is not dict
                    or target_doc.get("layer") != ConfigLayer.WINDOW.value):
                continue
            if installation_id and target_doc.get("installation_id") != installation_id:
                continue
            window_keys.append(row["target_key"])
        for target_key in window_keys:
            cur = connection.execute(
                "DELETE FROM configuration_values WHERE target_key = ? AND field_id = ?",
                (target_key, tz_field_id),
            )
            if cur.rowcount:
                cleaned += cur.rowcount
                connection.execute(
                    "UPDATE configuration_targets SET revision = revision + 1 WHERE target_key = ?",
                    (target_key,),
                )
    return {"promoted": len(promoted), "cleaned_window_overrides": cleaned}
