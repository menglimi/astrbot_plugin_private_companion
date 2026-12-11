"""Role-owned canon fields used by the dashboard and conversation runtime."""

import base64
import binascii
import json
import re

from companion_v2.configuration.models import ApplyMode, ConfigLayer, ConfigTarget, ConfigurationError
from companion_v2.configuration.owners import SparseConfigurationOwner
from companion_v2.configuration.registry import FieldDefinition, ValueKind
from companion_v2.role_work.worldview import (
    DEFAULT_WORLDVIEW_MODE,
    INNER_VOICE_MAX_CHARS,
    WORLDVIEW_CUSTOM_MAX_CHARS,
    WORLDVIEW_MODES,
)


GROUP = "role.profile"
OWNER = "role.profile.settings"
MAX_AVATAR_BYTES = 24 * 1024
MAX_AVATAR_DATA_URL_CHARS = len("data:image/jpeg;base64,") + ((MAX_AVATAR_BYTES + 2) // 3) * 4
FIELD_LIMITS = {
    "name": 80,
    "species": 120,
    "birthday": 120,
    "age": 80,
    "gender": 60,
    "occupation": 240,
    "identity": 2000,
    "appearance_points": 700,
    "hair": 240,
    "eyes": 200,
    "clothing": 420,
    "image_identity_hint": 600,
    "appearance": 1800,
    "personality": 2400,
    "first_person": 80,
    "speech_style": 700,
    "emotional_style": 700,
    "social_distance": 1000,
    "reaction_patterns": 1400,
    "voice_examples": 1800,
    "signature_phrases": 320,
    "daily_habits": 400,
    "key_lore": 1000,
    "character_extra": 700,
    "motivations": 1800,
    "core_values": 700,
    "desire": 700,
    "hobbies": 500,
    "boundaries": 1800,
    "taboos": 600,
    "world_name": 700,
    "era": 360,
    "tone": 520,
    "rules": 900,
    "scenes": 650,
    "network": 750,
    "world_extra": 600,
    "world": 4200,
    "main_companion_subject": 256,
    "expression_private_source_mode": 16,
    "expression_private_source_subject_ids": 4000,
    "expression_private_application_mode": 16,
    "expression_private_application_subject_ids": 4000,
    "worldview_adaptation": 16,
    "worldview_custom_note": WORLDVIEW_CUSTOM_MAX_CHARS,
    "persona_inner_voice_prompt": INNER_VOICE_MAX_CHARS,
    "avatar_data_url": MAX_AVATAR_DATA_URL_CHARS,
}
FIELD_DEFAULTS = {
    "expression_private_source_mode": "owner",
    "expression_private_source_subject_ids": "[]",
    "expression_private_application_mode": "all",
    "expression_private_application_subject_ids": "[]",
    "worldview_adaptation": DEFAULT_WORLDVIEW_MODE,
    "worldview_custom_note": "",
    "persona_inner_voice_prompt": "",
    "avatar_data_url": "",
}
CONTROL_FIELDS = frozenset({"main_companion_subject", "expression_private_source_mode",
    "expression_private_source_subject_ids", "expression_private_application_mode",
    "expression_private_application_subject_ids", "worldview_adaptation",
    "worldview_custom_note", "persona_inner_voice_prompt", "avatar_data_url"})
TOTAL_CHAR_LIMIT = 30000


def configuration_fields():
    return tuple(
        FieldDefinition(
            f"{GROUP}.{name}", GROUP, GROUP, ValueKind.TEXT, FIELD_DEFAULTS.get(name, ""),
            layers=(ConfigLayer.ROLE,), apply_mode=ApplyMode.IMMEDIATE,
            owner_id=OWNER, core_only=True,
        )
        for name in FIELD_LIMITS
    )


def target_for(context):
    return ConfigTarget(
        context.scope.installation_id,
        ConfigLayer.ROLE,
        context.role_binding.role,
        bot_id=context.scope.bot_id,
    )


def _validate_role_field(name, value):
    limit = FIELD_LIMITS[name]
    if type(value) is not str:
        return {
            "field": name, "code": "invalid_type", "limit": limit, "actual": None,
            "message": f"{name} must be text no longer than {limit} characters",
        }
    if len(value) > limit:
        return {
            "field": name, "code": "max_length_exceeded", "limit": limit, "actual": len(value),
            "message": f"{name} must be text no longer than {limit} characters",
        }
    if name == "avatar_data_url" and value:
        prefix = "data:image/jpeg;base64,"
        if (not value.startswith(prefix) or len(value) > MAX_AVATAR_DATA_URL_CHARS
                or not re.fullmatch(r"data:image/jpeg;base64,[A-Za-z0-9+/]+={0,2}", value)):
            return {
                "field": name, "code": "invalid_avatar", "limit": MAX_AVATAR_DATA_URL_CHARS, "actual": len(value),
                "message": "avatar_data_url must be a bounded JPEG data URL",
            }
        try:
            image_bytes = base64.b64decode(value[len(prefix):], validate=True)
        except (binascii.Error, ValueError):
            return {
                "field": name, "code": "invalid_avatar", "limit": MAX_AVATAR_BYTES, "actual": len(value),
                "message": "avatar_data_url is invalid",
            }
        if (not image_bytes or len(image_bytes) > MAX_AVATAR_BYTES
                or not image_bytes.startswith(b"\xff\xd8\xff") or not image_bytes.endswith(b"\xff\xd9")):
            return {
                "field": name, "code": "invalid_avatar", "limit": MAX_AVATAR_BYTES, "actual": len(image_bytes),
                "message": "avatar_data_url is not a bounded JPEG image",
            }
    elif name in ("expression_private_source_mode", "expression_private_application_mode"):
        if value not in ("owner", "selected", "all"):
            return {
                "field": name, "code": "unsupported_value", "limit": limit, "actual": len(value),
                "message": f"{name} is unsupported",
            }
    elif name == "worldview_adaptation":
        if value not in WORLDVIEW_MODES:
            return {
                "field": name, "code": "unsupported_value", "limit": limit, "actual": len(value),
                "message": "worldview_adaptation is unsupported",
            }
    elif name in ("worldview_custom_note", "persona_inner_voice_prompt"):
        if "\x00" in value:
            return {
                "field": name, "code": "invalid_characters", "limit": limit, "actual": len(value),
                "message": f"{name} contains unsupported control characters",
            }
    elif name in ("expression_private_source_subject_ids", "expression_private_application_subject_ids"):
        try:
            ids = json.loads(value)
        except (TypeError, ValueError):
            return {
                "field": name, "code": "invalid_json", "limit": limit, "actual": len(value),
                "message": f"{name} must be a JSON array",
            }
        if (type(ids) is not list or len(ids) > 100
                or any(type(item) is not str or not item or item != item.strip() or len(item) > 256 for item in ids)
                or len(set(ids)) != len(ids)):
            return {
                "field": name, "code": "invalid_ids", "limit": 100, "actual": len(ids) if isinstance(ids, list) else None,
                "message": f"{name} contains invalid IDs",
            }
    return None


def validate_fields(values, *, allow_partial: bool = False):
    """Validate role profile fields and return ``(normalized, field_errors)``."""
    if type(values) is not dict:
        return {}, [{
            "field": "_root", "code": "invalid_type", "limit": None, "actual": None,
            "message": "role profile fields are incomplete",
        }]
    unknown = sorted(set(values) - set(FIELD_LIMITS))
    missing = sorted(set(FIELD_LIMITS) - set(values))
    errors = []
    for name in unknown:
        errors.append({
            "field": name, "code": "unknown_field", "limit": None, "actual": None,
            "message": f"{name} is not a supported role profile field",
        })
    if missing and not allow_partial:
        for name in missing:
            errors.append({
                "field": name, "code": "missing_field", "limit": FIELD_LIMITS[name], "actual": None,
                "message": "role profile fields are incomplete",
            })
        return {}, errors
    normalized = {name: values.get(name, FIELD_DEFAULTS.get(name, "")) for name in FIELD_LIMITS}
    total = 0
    for name in FIELD_LIMITS:
        err = _validate_role_field(name, normalized[name])
        if err is not None:
            errors.append(err)
        elif name != "avatar_data_url":
            total += len(normalized[name])
    if total > TOTAL_CHAR_LIMIT:
        errors.append({
            "field": "_total", "code": "total_length_exceeded", "limit": TOTAL_CHAR_LIMIT, "actual": total,
            "message": f"the complete role profile must be no longer than {TOTAL_CHAR_LIMIT} characters",
        })
    return normalized, errors


def partition_profile_changes(current_values, changes):
    """Split *changes* into ``(valid_changes, field_errors)`` so valid edits are never lost."""
    base = {name: current_values.get(name, FIELD_DEFAULTS.get(name, "")) for name in FIELD_LIMITS}
    valid_changes = {}
    field_errors = []
    for name, value in changes.items():
        if name not in FIELD_LIMITS:
            field_errors.append({
                "field": name, "code": "unknown_field", "limit": None, "actual": None,
                "message": f"{name} is not a supported role profile field",
            })
            continue
        err = _validate_role_field(name, value)
        if err is not None:
            field_errors.append(err)
            continue
        valid_changes[name] = value
    # Enforce TOTAL_CHAR_LIMIT while keeping as many valid fields as fit.
    merged = dict(base)
    running_total = sum(len(merged[k]) for k in FIELD_LIMITS if k != "avatar_data_url" and isinstance(merged[k], str))
    accepted = {}
    for name, value in valid_changes.items():
        if name == "avatar_data_url":
            accepted[name] = value
            continue
        old_len = len(merged[name]) if isinstance(merged[name], str) else 0
        new_total = running_total - old_len + len(value)
        if new_total > TOTAL_CHAR_LIMIT:
            field_errors.append({
                "field": name, "code": "total_length_exceeded", "limit": TOTAL_CHAR_LIMIT, "actual": new_total,
                "message": f"the complete role profile must be no longer than {TOTAL_CHAR_LIMIT} characters",
            })
            continue
        merged[name] = value
        running_total = new_total
        accepted[name] = value
    return accepted, field_errors


def validate_values(values, *, allow_partial: bool = False):
    normalized, errors = validate_fields(values, allow_partial=allow_partial)
    if errors:
        raise ConfigurationError(
            "role_profile_configuration_invalid",
            errors[0]["message"],
            details={"field_errors": errors},
        )
    return normalized


class RoleProfileConfigurationOwner(SparseConfigurationOwner):
    """Keep every write path within the same bounded role-profile contract."""

    owner_id = OWNER

    @staticmethod
    def _values(snapshot, fields):
        prefix = GROUP + "."
        raw = {
            field.field_id.removeprefix(prefix): snapshot.fields[field.field_id].value
            for field in fields
        }
        return {name: raw.get(name, FIELD_DEFAULTS.get(name, "")) for name in FIELD_LIMITS}

    def read(self, target, fields):
        snapshot = super().read(target, fields)
        validate_values(self._values(snapshot, fields))
        return snapshot

    def preview_set(self, target, fields, *, changes):
        current = super().read(target, fields)
        values = self._values(current, fields)
        prefix = GROUP + "."
        values.update({name.removeprefix(prefix): value for name, value in changes.items()})
        validate_values(values)
        return super().preview_set(target, fields, changes=changes)

    def write(self, target, fields, *, changes, reset, expected_revision, observed_at):
        current = super().read(target, fields)
        values = self._values(current, fields)
        prefix = GROUP + "."
        values.update({name.removeprefix(prefix): value for name, value in changes.items()})
        for name in reset:
            short_name = name.removeprefix(prefix)
            values[short_name] = FIELD_DEFAULTS.get(short_name, "")
        validate_values(values)
        return super().write(
            target, fields, changes=changes, reset=reset,
            expected_revision=expected_revision, observed_at=observed_at,
        )
