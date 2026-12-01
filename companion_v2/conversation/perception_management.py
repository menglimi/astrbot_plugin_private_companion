"""Authorized editor for private conversation perception prompts."""

from companion_v2.execution.models import TaskError, digest, require
from companion_v2.execution.service import outcome
from companion_v2.foundation.refs import OperationRef, VersionRef
from companion_v2.configuration.contract import layers_of, provenance_of
from companion_v2.configuration.models import ConfigLayer
from companion_v2.configuration.role_settings import shadowed_window_report
from companion_v2.role_work.life.management import RoleLifeManagement

from .perception_settings import DEFAULTS, GROUP, OWNER, role_target_for, target_for, validate


class PerceptionManagement:
    def __init__(self, app, context, *, layer=ConfigLayer.ROLE):
        if layer not in (ConfigLayer.ROLE, ConfigLayer.WINDOW):
            raise ValueError("perception settings support role defaults or one private window")
        self.app, self.context = app, context
        self.layer = layer
        self.window_target = target_for(context)
        self.target = role_target_for(context) if layer is ConfigLayer.ROLE else self.window_target
        self.access = RoleLifeManagement(app, context)

    def _status(self, operator):
        self.access.authorize(operator)
        snapshot = self.app.perception_settings.snapshot(operator, self.context, self.app.now(), target=self.target)
        shadowed_fields, shadowed_windows = (
            shadowed_window_report(self.app.configuration, self.target, GROUP, current_scope=self.context.scope)
            if self.layer is ConfigLayer.ROLE else ([], [])
        )
        window_overrides = (
            sorted(key.removeprefix(GROUP + ".") for key, eff in snapshot.fields.items()
                   if eff.source is not None and eff.source.layer is ConfigLayer.WINDOW)
            if self.layer is ConfigLayer.WINDOW else []
        )
        return {"settings": validate({key.removeprefix(GROUP + "."): value
                                      for key, value in snapshot.values.items()}),
                "edit_token": snapshot.edit_token, "scope": self.layer.value,
                "configuration_layer": self.layer.value,
                "layers": layers_of(self.target), "provenance": provenance_of(snapshot, GROUP),
                "shadowed_window_fields": shadowed_fields,
                "shadowed_windows": shadowed_windows,
                "window_override_fields": window_overrides,
                "apply_mode": "next_sealed_reply"}

    @outcome
    def status(self, operator):
        with self.app.runtime.read_snapshot():
            return self._status(operator)

    @outcome
    def configure(self, operator, data):
        if (type(data) is not dict or not {"operation_key", "edit_token", "changes"} <= set(data)
                or set(data) - {"operation_key", "edit_token", "changes", "reset_to_inherit"}):
            raise TaskError("perception_configuration_invalid", "provide explicit perception changes")
        resets = data.get("reset_to_inherit", [])
        changes = data["changes"]
        if (type(data["operation_key"]) is not str or not data["operation_key"].strip()
                or len(data["operation_key"]) > 128 or type(data["edit_token"]) is not str
                or type(changes) is not dict or type(resets) is not list
                or any(type(name) is not str for name in resets)
                or (not changes and not resets)
                or set(changes).intersection(resets) or len(set(resets)) != len(resets)
                or (set(changes) | set(resets)) - set(DEFAULTS)
                or any(type(value) is not type(DEFAULTS[name]) for name, value in changes.items())):
            raise TaskError("perception_configuration_invalid", "provide explicit perception changes")
        with self.app.runtime.transaction():
            self.access.authorize(operator)
            op_id = "perception-config:" + digest([operator.subject, self.target.key, data["operation_key"]])
            receipt = require(self.app.configuration.patch(operator, target=self.target, group_id=GROUP,
                operation=OperationRef(op_id, OWNER, self.target.authorization_scope, VersionRef(op_id, 1), op_id),
                expected_edit_token=data["edit_token"],
                changes={GROUP + "." + name: value for name, value in changes.items()},
                reset_to_inherit=tuple(GROUP + "." + name for name in resets),
                observed_at=self.app.now()))
            return {"operation_id": op_id, "replayed": receipt.replayed,
                    "status": self._status(operator)}

    @outcome
    def reset_window_overrides(self, operator, data):
        if (type(data) is not dict or "operation_key" not in data
                or set(data) - {"operation_key", "fields", "edit_token"}):
            raise TaskError("perception_configuration_invalid", "provide a valid window reset request")
        key = data["operation_key"]
        if type(key) is not str or not key.strip() or len(key) > 128:
            raise TaskError("perception_configuration_invalid", "provide a stable operation key")
        expected_token = data.get("edit_token")
        if expected_token is not None and (type(expected_token) is not str or len(expected_token) != 64):
            raise TaskError("perception_configuration_invalid", "provide a valid edit token")
        requested_fields = data.get("fields")
        if requested_fields is not None:
            if (type(requested_fields) is not list or not requested_fields
                    or any(type(name) is not str for name in requested_fields)
                    or len(set(requested_fields)) != len(requested_fields)
                    or set(requested_fields) - set(DEFAULTS)):
                raise TaskError("perception_configuration_invalid", "provide valid perception fields to reset")
        with self.app.runtime.transaction():
            self.access.authorize(operator)
            now = self.app.now()
            window_snapshot = self.app.perception_settings.snapshot(
                operator, self.context, now, target=self.window_target)
            op_id = "perception-window-reset:" + digest([operator.subject, self.window_target.key, key])
            if expected_token is None:
                existing = self.app.configuration.store.read_one(
                    "SELECT result_json FROM configuration_changes WHERE operation_id = ?", (op_id,))
                if existing is not None:
                    import json
                    saved = json.loads(existing["result_json"])
                    saved_fields = [k.removeprefix(GROUP + ".") for k in saved.get("changed_fields", ())]
                    if requested_fields is None or set(saved_fields) <= set(requested_fields):
                        return {"operation_id": op_id, "replayed": True, "reset_fields": saved_fields,
                                "status": self._status(operator)}
            explicit_window = sorted(
                field_id.removeprefix(GROUP + ".")
                for field_id, eff in window_snapshot.fields.items()
                if eff.source is not None and eff.source.layer is ConfigLayer.WINDOW
            )
            if requested_fields is None:
                if not explicit_window:
                    return {"operation_id": op_id, "replayed": False, "reset_fields": [],
                            "status": self._status(operator)}
                to_reset = tuple(explicit_window)
            else:
                to_reset = tuple(requested_fields)
            receipt = require(self.app.configuration.patch(
                operator, target=self.window_target, group_id=GROUP,
                operation=OperationRef(op_id, OWNER, self.window_target.authorization_scope, VersionRef(op_id, 1), op_id),
                expected_edit_token=expected_token or window_snapshot.edit_token,
                changes={},
                reset_to_inherit=tuple(GROUP + "." + name for name in to_reset),
                observed_at=now,
            ))
            return {"operation_id": op_id, "replayed": receipt.replayed,
                    "reset_fields": [field_id.removeprefix(GROUP + ".") for field_id in receipt.changed_fields],
                    "status": self._status(operator)}
