"""Operator-confirmed, per-person relationship context for one role."""

from __future__ import annotations

from companion_v2.configuration.models import (ApplyMode, ConfigLayer, ConfigTarget,
                                               ConfigurationError)
from companion_v2.configuration.owners import SparseConfigurationOwner
from companion_v2.configuration.registry import FieldDefinition, ValueKind
from companion_v2.execution.models import TaskError
from companion_v2.foundation.refs import ScopeKind, SubjectKind
from companion_v2.storage.runtime import StorageRuntime
from companion_v2.system_prompts.catalog import RELATIONSHIP_INSTRUCTION as INSTRUCTION
from companion_v2.system_prompts.context import SystemPromptContext


GROUP = "relationship.profile"
OWNER = "relationship.profile.settings"
TOTAL_CHAR_LIMIT = 3000
FIELD_LIMITS = {
    "default_nickname": 100,
    "user_gender": 80,
    "user_birthday": 100,
    "user_occupation": 160,
    "role_relation": 240,
    "interaction": 900,
    "extra": 900,
}
FIELD_LABELS = {
    "default_nickname": "对用户的称呼",
    "user_gender": "用户性别",
    "user_birthday": "用户生日",
    "user_occupation": "用户职业",
    "role_relation": "用户与角色的关系",
    "interaction": "相处方式",
    "extra": "其他补充",
}


def configuration_fields():
    return tuple(
        FieldDefinition(
            f"{GROUP}.{name}", GROUP, GROUP, ValueKind.TEXT, "",
            layers=(ConfigLayer.RELATIONSHIP,), apply_mode=ApplyMode.IMMEDIATE,
            maximum_chars=limit, owner_id=OWNER, core_only=True,
        )
        for name, limit in FIELD_LIMITS.items()
    )


def target_for(context):
    if (context.scope.kind is not ScopeKind.PRIVATE
            or context.audience.recipients != (context.actor.subject,)
            or context.actor.subject.kind is not SubjectKind.HUMAN):
        raise TaskError("relationship_profile_scope_invalid",
                        "select one identified person in a private conversation")
    return ConfigTarget(
        context.scope.installation_id, ConfigLayer.RELATIONSHIP,
        context.role_binding.role, bot_id=context.scope.bot_id,
        subject=context.actor.subject,
    )


def _validate_relationship_field(name, value):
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
    return None


def validate_fields(values, *, allow_partial: bool = False):
    """Validate relationship profile fields and return ``(normalized, field_errors)``."""
    if type(values) is not dict:
        return {}, [{
            "field": "_root", "code": "invalid_type", "limit": None, "actual": None,
            "message": "relationship profile fields are incomplete",
        }]
    unknown = sorted(set(values) - set(FIELD_LIMITS))
    missing = sorted(set(FIELD_LIMITS) - set(values))
    errors = []
    for name in unknown:
        errors.append({
            "field": name, "code": "unknown_field", "limit": None, "actual": None,
            "message": f"{name} is not a supported relationship profile field",
        })
    if missing and not allow_partial:
        for name in missing:
            errors.append({
                "field": name, "code": "missing_field", "limit": FIELD_LIMITS[name], "actual": None,
                "message": "relationship profile fields are incomplete",
            })
        return {}, errors
    normalized = {name: values.get(name, "") for name in FIELD_LIMITS}
    total = 0
    for name in FIELD_LIMITS:
        err = _validate_relationship_field(name, normalized[name])
        if err is not None:
            errors.append(err)
        else:
            total += len(normalized[name])
    if total > TOTAL_CHAR_LIMIT:
        errors.append({
            "field": "_total", "code": "total_length_exceeded", "limit": TOTAL_CHAR_LIMIT, "actual": total,
            "message": f"the complete relationship profile must be no longer than {TOTAL_CHAR_LIMIT} characters",
        })
    return normalized, errors


def partition_profile_changes(current_values, changes):
    """Split *changes* into ``(valid_changes, field_errors)`` so valid edits are never lost."""
    base = {name: current_values.get(name, "") for name in FIELD_LIMITS}
    valid_changes = {}
    field_errors = []
    for name, value in changes.items():
        if name not in FIELD_LIMITS:
            field_errors.append({
                "field": name, "code": "unknown_field", "limit": None, "actual": None,
                "message": f"{name} is not a supported relationship profile field",
            })
            continue
        err = _validate_relationship_field(name, value)
        if err is not None:
            field_errors.append(err)
            continue
        valid_changes[name] = value
    merged = dict(base)
    running_total = sum(len(merged[k]) for k in FIELD_LIMITS if isinstance(merged[k], str))
    accepted = {}
    for name, value in valid_changes.items():
        old_len = len(merged[name]) if isinstance(merged[name], str) else 0
        new_total = running_total - old_len + len(value)
        if new_total > TOTAL_CHAR_LIMIT:
            field_errors.append({
                "field": name, "code": "total_length_exceeded", "limit": TOTAL_CHAR_LIMIT, "actual": new_total,
                "message": f"the complete relationship profile must be no longer than {TOTAL_CHAR_LIMIT} characters",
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
            "relationship_profile_configuration_invalid",
            errors[0]["message"],
            details={"field_errors": errors},
        )
    return normalized


class RelationshipProfileConfigurationOwner(SparseConfigurationOwner):
    """Keep per-person profile writes within the same bounded contract."""

    owner_id = OWNER

    @staticmethod
    def _values(snapshot, fields):
        prefix = GROUP + "."
        raw = {
            field.field_id.removeprefix(prefix): snapshot.fields[field.field_id].value
            for field in fields
        }
        return {name: raw.get(name, "") for name in FIELD_LIMITS}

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
            values[name.removeprefix(prefix)] = ""
        validate_values(values)
        return super().write(
            target, fields, changes=changes, reset=reset,
            expected_revision=expected_revision, observed_at=observed_at,
        )


class ConversationRelationshipProfileContext:
    def __init__(self, runtime: StorageRuntime):
        self.runtime = runtime
        self.owner = RelationshipProfileConfigurationOwner(runtime)
        self.fields = configuration_fields()

    def capture(self, context, at):
        del at
        try:
            target = target_for(context)
        except TaskError:
            return None
        snapshot = self.owner.read(target, self.fields)
        values = {
            name: snapshot.fields[f"{GROUP}.{name}"].value
            for name in FIELD_LIMITS
        }
        if not any(value.strip() for value in values.values()):
            return None
        return {
            "role_id": context.role_binding.role.subject_id,
            "subject_id": context.actor.subject.subject_id,
            "context_key": context.key,
            "revision": snapshot.revision,
            "fields": values,
        }

    def instruction(self, snapshot, context):
        if snapshot is None:
            return ""
        required = {"role_id", "subject_id", "context_key", "revision", "fields"}
        if (type(snapshot) is not dict or set(snapshot) != required
                or snapshot["role_id"] != context.role_binding.role.subject_id
                or snapshot["subject_id"] != context.actor.subject.subject_id
                or snapshot["context_key"] != context.key
                or type(snapshot["revision"]) is not int or snapshot["revision"] < 0):
            raise TaskError("relationship_profile_snapshot_invalid",
                            "the sealed relationship profile does not match this person")
        try:
            values = validate_values(snapshot["fields"])
        except (ConfigurationError, TypeError, ValueError) as error:
            raise TaskError("relationship_profile_snapshot_invalid",
                            "the sealed relationship profile is invalid") from error
        from companion_v2.foundation.display_names import sanitize_display_name
        lines = []
        for name, value in values.items():
            raw = value.strip()
            if not raw:
                continue
            rendered = sanitize_display_name(raw, max_graphemes=FIELD_LIMITS.get(name, 100)) if name in ("preferred_name", "display_name", "nickname") else raw
            if rendered:
                lines.append(f"- {FIELD_LABELS[name]}：{rendered}")
        instruction = INSTRUCTION
        try:
            instruction = SystemPromptContext(self.runtime).overrides(context).get("relationship") or INSTRUCTION
        except Exception:
            pass
        return "\n\n【当前私聊关系资料】\n" + instruction + "\n" + "\n".join(lines) if lines else ""


__all__ = ["FIELD_LABELS", "FIELD_LIMITS", "GROUP", "INSTRUCTION", "OWNER",
           "TOTAL_CHAR_LIMIT", "ConversationRelationshipProfileContext",
           "RelationshipProfileConfigurationOwner", "configuration_fields",
           "target_for", "validate_values"]
