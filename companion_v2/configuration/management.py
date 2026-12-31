"""Authorized editors for the image, reaction and budget settings the cottage shows.

Each group here already had a registered owner, a real field contract and a live
consumer; what they did not have was a dashboard read-write path, so the only way
to change them was the AstrBot plugin form. These editors add that path without
adding a second save mechanism: every write goes through
``ConfigurationService.patch`` with the same owner, layer, revision and
idempotency rules as the rest of the cottage.
"""

from contextlib import ExitStack
import json
import logging
import re
from dataclasses import asdict

from companion_v2.configuration.models import ApplyMode, ConfigLayer, ConfigTarget, ConfigurationError, fingerprint
from companion_v2.execution.models import TaskError, digest, require
from companion_v2.execution.service import outcome
from companion_v2.foundation.refs import OperationRef, ScopeKind, VersionRef
from companion_v2.identity_policy.object_access import ObjectAccessPolicy

from .contract import contract_of, definitions_of, layers_of, provenance_of
from .layer_service import shadowed_window_report_for_group

from ..conversation.media.quota import (GROUP as QUOTA_GROUP, OWNER as QUOTA_OWNER,
    configuration_fields as quota_fields)
from ..conversation.media.review import (GROUP as REVIEW_GROUP, OWNER as REVIEW_OWNER,
    configuration_fields as review_fields)
from ..conversation.media.output_settings import (GROUP as IMAGE_OUTPUT_GROUP, OWNER as IMAGE_OUTPUT_OWNER)
from ..conversation.busy_gate import (GROUP as BUSY_GROUP, OWNER as BUSY_OWNER,
    configuration_fields as busy_fields)
from ..conversation.participation import (CONFIG_GROUP as PARTICIPATION_GROUP,
    CONFIG_OWNER as PARTICIPATION_OWNER, configuration_fields as participation_fields)
from ..conversation.recall_settings import (GROUP as RECALL_GROUP, OWNER as RECALL_OWNER,
    configuration_fields as recall_fields)
from ..conversation.web_understanding import (GROUP as WEB_GROUP, OWNER as WEB_OWNER,
    configuration_fields as web_fields)
from ..conversation.relay_settings import (GROUP as RELAY_GROUP, OWNER as RELAY_OWNER,
    configuration_fields as relay_fields)
from ..expression.reaction_configuration import (GROUP as REACTION_GROUP, OWNER as REACTION_OWNER,
    configuration_fields as reaction_fields)
from ..expression.configuration import (GROUP as EXPRESSION_GROUP, OWNER as EXPRESSION_OWNER,
    PRIVATE_GROUP as EXPRESSION_PRIVATE_GROUP, PRIVATE_OWNER as EXPRESSION_PRIVATE_OWNER,
    configuration_fields as expression_fields,
    private_configuration_fields as expression_private_fields,
    private_target_for as expression_private_target_for)
from ..memory.person.configuration import (GROUP as PERSON_GROUP, LEARNING_GROUP as PERSON_LEARNING_GROUP,
    configuration_fields as person_fields,
    legacy_window_snapshot as legacy_person_window_snapshot,
    legacy_window_fields as legacy_person_window_fields,
    legacy_window_target_for as legacy_person_window_target_for,
    relationship_target_for as person_relationship_target_for)
from ..relationships.private_access import (GROUP as PRIVATE_ACCESS_GROUP,
    configuration_fields as private_access_fields)
from ..relationships.group_access import (GROUP as GROUP_ACCESS_GROUP,
    OWNER as GROUP_ACCESS_OWNER,
    configuration_fields as group_access_fields)
from ..knowledge.configuration import (GROUP as KNOWLEDGE_GROUP, OWNER as KNOWLEDGE_OWNER,
    configuration_fields as knowledge_fields)
from ..model_gateway.budget import GROUP as BUDGET_GROUP, OWNER as BUDGET_OWNER, SOFT_FIELDS
from ..role_work.growth.configuration import (GROUP as GROWTH_GROUP, OWNER as GROWTH_OWNER,
    SKILLS_GROUP, SKILLS_OWNER, configuration_fields as growth_fields,
    skill_configuration_fields)
from ..role_profile.configuration import (FIELD_LIMITS as ROLE_PROFILE_FIELD_LIMITS,
    GROUP as ROLE_PROFILE_GROUP, OWNER as ROLE_PROFILE_OWNER,
    configuration_fields as role_profile_fields)
from ..system_prompts.configuration import (GROUP as SYSTEM_PROMPT_GROUP,
    MAX_PROMPT_CHARS, OWNER as SYSTEM_PROMPT_OWNER)
from ..system_prompts.catalog import ENTRY_BY_KEY as SYSTEM_PROMPT_ENTRIES
from ..system_prompts.preview import build_role_preview as build_system_prompt_preview
from ..conversation.context_budgets import ContextBudgetConfig
from ..conversation.perception_settings import GROUP as PERCEPTION_GROUP
from ..memory.configuration import GROUP as MEMORY_GROUP
from ..role_work.state.configuration import GROUP as STATE_GROUP
from ..relationships.profile import (FIELD_LIMITS as RELATIONSHIP_PROFILE_FIELD_LIMITS,
    GROUP as RELATIONSHIP_PROFILE_GROUP, OWNER as RELATIONSHIP_PROFILE_OWNER,
    configuration_fields as relationship_profile_fields,
    target_for as relationship_profile_target_for)
from ..role_work.life.configuration import (GROUP as LIFE_GROUP, OWNER as LIFE_OWNER, SLEEP_FIELDS,
    configuration_fields as life_fields)
from ..screen.configuration import (GROUP as SCREEN_GROUP, OWNER as SCREEN_OWNER,
    configuration_fields as screen_fields)
from ..qzone.configuration import (GROUP as QZONE_GROUP, OWNER as QZONE_OWNER,
    configuration_fields as qzone_fields)
from ..device.configuration import (GROUP as PHONE_GROUP, OWNER as PHONE_OWNER,
    configuration_fields as phone_fields, target_for as phone_target_for)
from ..library.configuration import (GROUP as LIBRARY_GROUP, OWNER as LIBRARY_OWNER,
    configuration_fields as library_fields)
from ..references.configuration import (GROUP as REFERENCE_GROUP, OWNER as REFERENCE_OWNER,
    configuration_fields as reference_fields)
from ..references.wardrobe import (GROUP as WARDROBE_GROUP, OWNER as WARDROBE_OWNER,
    configuration_fields as wardrobe_fields)
from ..proactive.configuration import (GROUP as CONTACT_GROUP, WINDOW_QUOTA_FIELDS,
    configuration_fields as contact_fields)
from ..conversation.content.authoring_service import (GROUP as AUTHORING_GROUP,
    configuration_fields as authoring_fields)

from .service import ConfigurationService

logger = logging.getLogger(__name__)


class GroupEditor:
    """One configuration group's dashboard contract.

    ``layers`` is deliberately the group's own layer tuple. Single-layer groups
    are edited at that layer; inherited groups prefer role defaults unless they
    name an explicit target. Object pages keep their own window-level overrides.
    """

    group = ""
    owner = ""
    layers = (ConfigLayer.WINDOW,)
    target_layer = None
    operation_prefix = None
    error_prefix = "configuration"

    def __init__(self, app, context):
        self.app, self.context, self.runtime = app, context, app.runtime
        self.policy = ObjectAccessPolicy(self.runtime)

    @property
    def short_names(self):
        return {field.field_id.removeprefix(self.group + ".") for field in self.app.configuration.registry.group(self.group)
                if field.field_id.startswith(self.group + ".")}

    def _target(self):
        layer = self._target_layer()
        if layer is ConfigLayer.INSTALLATION:
            return ConfigTarget(self.context.scope.installation_id, ConfigLayer.INSTALLATION)
        if layer is ConfigLayer.WINDOW:
            # A registered private scope already identifies its participant. Keep
            # ordinary window settings on the same key their runtime readers use;
            # relationship-aware groups override this with an explicit subject.
            return ConfigTarget(self.context.scope.installation_id, ConfigLayer.WINDOW,
                                self.context.role_binding.role, self.context.scope)
        if layer is ConfigLayer.RELATIONSHIP:
            raise RuntimeError(f"{self.group} must provide a relationship target")
        return ConfigTarget(self.context.scope.installation_id, ConfigLayer.ROLE,
                            self.context.role_binding.role, bot_id=self.context.scope.bot_id)

    def _target_layer(self):
        layer = self.target_layer
        if layer is None:
            layer = (self.layers[0] if len(self.layers) == 1 else
                     ConfigLayer.ROLE if ConfigLayer.ROLE in self.layers else
                     ConfigLayer.WINDOW if ConfigLayer.WINDOW in self.layers else self.layers[0])
        if layer not in self.layers:
            raise RuntimeError(f"{self.group} target layer is not writable")
        return layer

    def _code(self, suffix):
        return f"{self.error_prefix}_{suffix}"

    def _authorize(self, operator, action):
        now, context = self.app.now(), self.context
        target_layer = self._target_layer()
        if target_layer is ConfigLayer.WINDOW:
            # A window-scoped group belongs to one original participant; the
            # binding is re-read here so a stale page cannot write to a new role.
            if (getattr(context, "management_scope", "") == "group"
                    and context.scope.kind is ScopeKind.GROUP):
                # The group management API builds this context from the selected
                # configured group and verifies its route before the editor runs.
                # Re-resolve the binding only when the group already has one.
                binding = self.app.tasks.identity.resolve_role(context.scope, observed_at=now)
                if binding.is_success and binding.unwrap() != context.role_binding:
                    raise TaskError(self._code("target_changed"), "the group role binding changed")
            else:
                if context.scope.kind is not ScopeKind.PRIVATE or context.audience.recipients != (context.actor.subject,):
                    raise TaskError(self._code("scope_invalid"), "select one original private participant")
                current = require(self.app.tasks.identity.resolve_authenticated(context.actor.principal, observed_at=now))
                binding = require(self.app.tasks.identity.resolve_role(context.scope, observed_at=now))
                if (current.subject != context.actor.subject or current.binding_id != context.actor.binding_id
                        or current.binding_revision != context.actor.binding_revision or binding != context.role_binding):
                    raise TaskError(self._code("target_changed"), "the selected participant or role binding changed")
                self.app.tasks._context(context, now)
        target = self._target()
        scope = (target.authorization_scope if target_layer is ConfigLayer.INSTALLATION else
                 target.scope if target.scope is not None else context.scope)
        require(self.policy.scope_access(operator, scope=scope, action=action, observed_at=now, core_only=True))
        return target

    def _settings(self, snapshot):
        """Short names only: the page never sees a fully qualified field id."""
        prefix = self.group + "."
        return {key.removeprefix(prefix): value for key, value in snapshot.values.items() if key.startswith(prefix)}

    def _definitions(self):
        return definitions_of(self.app.configuration.registry, self.group)

    def _layers(self):
        """The inheritance chain this editor writes into, outermost first.

        ``ConfigTarget.chain`` always starts at installation, so the page can show
        which of these layers a value actually came from instead of collapsing the
        whole chain into one "继承" label.
        """
        return layers_of(self._target())

    def _provenance(self, snapshot):
        """Per field: where the effective value came from, and whether this layer set it."""
        return provenance_of(snapshot, self.group)

    def _field_contract(self):
        """Bounds and kinds the workbench renders controls from."""
        return contract_of(self.app.configuration.registry, self.group)

    def _extra_status(self, operator, snapshot):
        """Optional group-owned metadata attached to the status projection."""
        return {}

    def _after_configure(self, operator, data, result):
        """Apply group-owned side effects inside the configuration transaction."""

    def _post_commit_configure(self, operator, data, result):
        """Apply group-owned runtime refreshes after the configuration transaction commits."""

    @outcome
    def status(self, operator):
        with self.runtime.read_snapshot():
            target = self._authorize(operator, "configuration.read")
            snapshot = require(self.app.configuration.read(operator, target=target, group_id=self.group,
                                                           observed_at=self.app.now()))
            definitions = self._definitions()
            modes = {field.apply_mode for field in definitions.values()}
            shadowed_fields, shadowed_windows = (
                shadowed_window_report_for_group(
                    self.app.configuration, target, self.group, current_scope=self.context.scope
                )
                if target.layer is ConfigLayer.ROLE else ([], [])
            )
            prefix = self.group + "."
            window_overrides = (
                sorted(
                    key.removeprefix(prefix)
                    for key, eff in snapshot.fields.items()
                    if key.startswith(prefix) and eff.source is not None and eff.source.layer is ConfigLayer.WINDOW
                )
                if target.layer is ConfigLayer.WINDOW else []
            )
            return {"settings": self._settings(snapshot), "edit_token": snapshot.edit_token,
                    "revision": snapshot.revision, "configuration_token": snapshot.resolution_token,
                    "group_id": self.group,
                    "scope": target.layer.value,
                    "apply_mode": "next_task" if ApplyMode.NEXT_TASK in modes else "immediate",
                    # Layer provenance: which node of the chain each value came from.
                    "layers": self._layers(), "provenance": self._provenance(snapshot),
                    "shadowed_window_fields": shadowed_fields,
                    "shadowed_windows": shadowed_windows,
                    "window_override_fields": window_overrides,
                    "fields": self._field_contract(),
                    **self._extra_status(operator, snapshot)}

    def _partition_partial_changes(self, current_values, changes):
        return None

    def _supports_partial_changes(self) -> bool:
        return type(self)._partition_partial_changes is not GroupEditor._partition_partial_changes

    @outcome
    def configure(self, operator, data, *, allow_unstarted=False):
        if (type(data) is not dict or not {"operation_key", "edit_token", "changes"} <= set(data)
                or set(data) - {"operation_key", "edit_token", "changes", "reset_to_inherit", "allow_partial"}
                or type(data["operation_key"]) is not str or not data["operation_key"].strip()
                or len(data["operation_key"]) > 128 or type(data["edit_token"]) is not str
                or len(data["edit_token"]) != 64 or type(data["changes"]) is not dict
                or (not data["changes"] and not data.get("reset_to_inherit"))
                or ("reset_to_inherit" in data and (type(data["reset_to_inherit"]) is not list
                    or any(type(name) is not str for name in data["reset_to_inherit"])))
                or ("allow_partial" in data and type(data["allow_partial"]) is not bool)
                or any(type(key) is not str for key in data["changes"])):
            raise TaskError(self._code("configuration_invalid"), "provide explicit setting changes and an edit token")
        resets = data.get("reset_to_inherit", [])
        if (set(data["changes"]).union(resets) - self.short_names
                or set(data["changes"]).intersection(resets) or len(set(resets)) != len(resets)):
            raise TaskError(self._code("configuration_invalid"), "unknown setting for this group")
        partial_errors = []
        effective_changes = dict(data["changes"])
        allow_partial = data.get("allow_partial", True)
        supports_partial = self._supports_partial_changes()
        config_store = getattr(self.app.configuration, "store", self.runtime)
        with ExitStack() as stack:
            stack.enter_context(self.runtime.transaction())
            if config_store is not self.runtime:
                stack.enter_context(config_store.transaction())
            target = self._authorize(operator, "configuration.write")
            # The first-run wizard saves settings on the current, assembled host
            # before starting any task workers. Its API holds the lifecycle lock.
            if not (allow_unstarted and self.app.state == "new"):
                require(self.app.tasks.check_generation())
            op_id = (self.operation_prefix or f"{self.group}-config:") + digest(
                [operator.subject, target.key, data["operation_key"]])
            raw_request_fp = ""
            replayed_partial_result = None
            existing_op = None
            if supports_partial:
                raw_request_fp = fingerprint({
                    "target": target.document(),
                    "group": self.group,
                    "schema": self.app.configuration.registry.fingerprint,
                    "actor": [
                        operator.principal.host_id,
                        operator.principal.platform,
                        operator.principal.native_account_id,
                        operator.binding_id,
                        operator.binding_revision,
                    ],
                    "requested_changes": data["changes"],
                    "reset": sorted(resets),
                    "expected": data["edit_token"],
                    "allow_partial": allow_partial,
                })
                existing_op = self.app.configuration.operations.get(op_id)
                if existing_op.is_success:
                    row = config_store.read_one(
                        "SELECT result_json FROM configuration_changes WHERE operation_id = ?",
                        (op_id,),
                    )
                    if row is not None:
                        try:
                            stored_doc = json.loads(row["result_json"])
                        except (TypeError, ValueError):
                            stored_doc = None
                        stored_meta = stored_doc.get("partial_meta") if isinstance(stored_doc, dict) else None
                        if isinstance(stored_meta, dict):
                            if stored_meta.get("request_fingerprint") != raw_request_fp:
                                raise TaskError(
                                    "idempotency_key_conflict",
                                    "operation key was already used with different configuration changes",
                                )
                            replayed_partial_result = {
                                "replayed": True,
                                "operation_id": op_id,
                                "partial": True,
                                "saved_fields": list(stored_meta.get("saved_fields") or ()),
                                "skipped_fields": list(stored_meta.get("skipped_fields") or ()),
                                "field_errors": list(stored_meta.get("field_errors") or ()),
                            }
            if replayed_partial_result is not None:
                result = replayed_partial_result
                self._after_configure(operator, data, result)
            else:
                if supports_partial and not (existing_op is not None and existing_op.is_success):
                    # Verify optimistic lock edit_token BEFORE partial partitioning so
                    # stale tokens always fail with configuration_revision_conflict and
                    # never partition or leak validation errors against a drifted snapshot.
                    current_snap = require(self.app.configuration.read(
                        operator, target=target, group_id=self.group, observed_at=self.app.now()))
                    if current_snap.edit_token != data["edit_token"]:
                        raise TaskError(
                            "configuration_revision_conflict",
                            "configuration, inheritance, binding, or policy changed",
                        )
                    if allow_partial and effective_changes:
                        prefix = self.group + "."
                        current_values = {
                            field_id.removeprefix(prefix): item.value
                            for field_id, item in current_snap.fields.items()
                        }
                        partitioned = self._partition_partial_changes(current_values, effective_changes)
                        if partitioned is not None:
                            valid_changes, field_errors = partitioned
                            if field_errors:
                                if not valid_changes and not resets:
                                    raise TaskError(
                                        self._code("configuration_invalid"),
                                        field_errors[0]["message"],
                                        details={"field_errors": field_errors},
                                    )
                                effective_changes = valid_changes
                                partial_errors = field_errors
                result_extra = None
                if partial_errors:
                    result_extra = {
                        "partial_meta": {
                            "request_fingerprint": raw_request_fp,
                            "saved_fields": sorted(effective_changes),
                            "skipped_fields": [item["field"] for item in partial_errors],
                            "field_errors": partial_errors,
                        },
                    }
                try:
                    receipt = require(self.app.configuration.patch(operator, target=target, group_id=self.group,
                        operation=OperationRef(op_id, self.owner, target.authorization_scope,
                                               VersionRef(op_id, 1), op_id),
                        expected_edit_token=data["edit_token"],
                        changes={self.group + "." + name: value for name, value in effective_changes.items()},
                        reset_to_inherit=tuple(self.group + "." + name for name in resets),
                        observed_at=self.app.now(),
                        result_extra=result_extra))
                except ConfigurationError as error:
                    raise TaskError(error.code, str(error), details=getattr(error, "details", None)) from error
                result = {"replayed": receipt.replayed, "operation_id": op_id}
                if partial_errors:
                    result.update({
                        "partial": True,
                        "saved_fields": sorted(effective_changes),
                        "skipped_fields": [item["field"] for item in partial_errors],
                        "field_errors": partial_errors,
                    })
                self._after_configure(operator, data, result)
        # Mint the next token after the write transaction has committed, so the
        # editor does not pay for a second full section projection and the write
        # lock is released first.  A failed token read is a slow-path fallback,
        # not a failed save.
        try:
            snapshot = require(self.app.configuration.read(
                operator, target=target, group_id=self.group, observed_at=self.app.now()))
            result["edit_token"] = snapshot.edit_token
        except (TaskError, ConfigurationError):
            result["edit_token"] = ""
        try:
            self._post_commit_configure(operator, data, result)
        except Exception:
            logger.exception("post-commit configure failed for group %s", self.group)
        self.app.notify()
        return result

    def _window_target_for_reset(self):
        """Return the concrete window ``ConfigTarget`` for resetting overrides."""
        if ConfigLayer.WINDOW not in self.layers:
            raise TaskError(self._code("scope_not_supported"), "该设置分区不支持会话级覆盖")
        scope = getattr(self.context, "scope", None)
        role_binding = getattr(self.context, "role_binding", None)
        if scope is None or role_binding is None or getattr(scope, "native_scope_id", "*") == "*":
            raise TaskError(self._code("scope_invalid"), "请先选择一个具体的私聊或群聊会话")
        return ConfigTarget(scope.installation_id, ConfigLayer.WINDOW, role_binding.role, scope)

    @outcome
    def reset_window_overrides(self, operator, data):
        """Clear explicit window-layer overrides for this group so fields inherit from role/global."""
        if (type(data) is not dict or "operation_key" not in data
                or set(data) - {"operation_key", "fields", "edit_token"}):
            raise TaskError(self._code("configuration_invalid"), "provide a valid window reset request")
        key = data["operation_key"]
        if type(key) is not str or not key.strip() or len(key) > 128:
            raise TaskError(self._code("configuration_invalid"), "provide a stable operation key")
        expected_token = data.get("edit_token")
        if expected_token is not None and (type(expected_token) is not str or len(expected_token) != 64):
            raise TaskError(self._code("configuration_invalid"), "provide a valid edit token")
        requested_fields = data.get("fields")
        if requested_fields is not None:
            if (type(requested_fields) is not list or not requested_fields
                    or any(type(name) is not str for name in requested_fields)
                    or len(set(requested_fields)) != len(requested_fields)
                    or set(requested_fields) - self.short_names):
                raise TaskError(self._code("configuration_invalid"), "provide valid fields to reset")
        prefix = self.group + "."
        with self.runtime.transaction():
            self._authorize(operator, "configuration.write")
            require(self.app.tasks.check_generation())
            window_target = self._window_target_for_reset()
            now = self.app.now()
            window_snapshot = require(self.app.configuration.read(
                operator, target=window_target, group_id=self.group, observed_at=now))
            op_id = (self.operation_prefix or f"{self.group}-window-reset:") + digest(
                [operator.subject, window_target.key, key])
            explicit_window = sorted(
                fid.removeprefix(prefix)
                for fid, eff in window_snapshot.fields.items()
                if fid.startswith(prefix) and eff.source is not None and eff.source.layer is ConfigLayer.WINDOW
            )
            to_reset = explicit_window if requested_fields is None else [
                name for name in requested_fields if name in explicit_window
            ]
            if not to_reset:
                return {"operation_id": op_id, "replayed": False, "reset_fields": []}
            try:
                receipt = require(self.app.configuration.patch(
                    operator,
                    target=window_target,
                    group_id=self.group,
                    operation=OperationRef(op_id, self.owner, window_target.authorization_scope,
                                           VersionRef(op_id, 1), op_id),
                    expected_edit_token=expected_token or window_snapshot.edit_token,
                    changes={},
                    reset_to_inherit=tuple(prefix + name for name in to_reset),
                    observed_at=now,
                ))
            except ConfigurationError as error:
                raise TaskError(error.code, str(error)) from error
        self.app.notify()
        return {
            "operation_id": op_id,
            "replayed": receipt.replayed,
            "reset_fields": [k.removeprefix(prefix) for k in receipt.changed_fields],
        }


class ImageOutputManagement(GroupEditor):
    group = IMAGE_OUTPUT_GROUP
    owner = IMAGE_OUTPUT_OWNER
    layers = (ConfigLayer.INSTALLATION, ConfigLayer.ROLE)
    error_prefix = "image_output"


class ImageQuotaManagement(GroupEditor):
    """Daily image allowances: an installation/role ceiling, not a window one."""

    group, owner = QUOTA_GROUP, QUOTA_OWNER
    layers = quota_fields()[0].layers
    error_prefix = "image_quota"


class ImageReviewManagement(GroupEditor):
    """Role defaults for image review, with exact window overrides on object pages."""

    group, owner = REVIEW_GROUP, REVIEW_OWNER
    layers = review_fields()[0].layers
    error_prefix = "image_review"


class BusyGateManagement(GroupEditor):
    """The busy reply gate: whether a reply waits for a quiet window, and how long.

    Role defaults apply across its conversations; object pages can adjust their
    own wait behavior independently.
    """

    group, owner = BUSY_GROUP, BUSY_OWNER
    layers = busy_fields()[0].layers
    error_prefix = "busy_gate"


class ReactionRetrievalManagement(GroupEditor):
    """Installation-wide reaction retrieval settings for the shared role catalogs."""

    group, owner = REACTION_GROUP, REACTION_OWNER
    layers = reaction_fields()[0].layers
    target_layer = ConfigLayer.INSTALLATION
    error_prefix = "reaction_configuration"


class ModelBudgetManagement(GroupEditor):
    """Installation-wide optional-work controls; role limits cannot enable the master."""

    group, owner = BUDGET_GROUP, BUDGET_OWNER
    layers = SOFT_FIELDS[0].layers
    target_layer = ConfigLayer.INSTALLATION
    error_prefix = "model_budget"


class RecallManagement(GroupEditor):
    """Reading back a participant's just-retracted inbound text, window scoped."""

    group, owner = RECALL_GROUP, RECALL_OWNER
    layers = recall_fields()[0].layers
    error_prefix = "recall"


class WebUnderstandingManagement(GroupEditor):
    """Reading a page the participant linked, window scoped."""

    group, owner = WEB_GROUP, WEB_OWNER
    layers = web_fields()[0].layers
    error_prefix = "web_understanding"


class RelayManagement(GroupEditor):
    """Cross-window relaying: who may send where, and whether it needs confirmation."""

    group, owner = RELAY_GROUP, RELAY_OWNER
    layers = relay_fields()[0].layers
    error_prefix = "relay"


class ScreenManagement(GroupEditor):
    """Whether screen captures may be interpreted and reused as diary material."""

    group, owner = SCREEN_GROUP, SCREEN_OWNER
    layers = screen_fields()[0].layers
    error_prefix = "screen"


class QzoneManagement(GroupEditor):
    """Which public Zone actions the role may take, and how fast.

    The group is role-shared like ``role.life``: the Zone account belongs to the
    role, so ``RoleSharedSettingsOwner`` keeps a window value only as the legacy
    fallback and the editor just names the group.
    """

    group, owner = QZONE_GROUP, QZONE_OWNER
    layers = qzone_fields()[0].layers
    error_prefix = "qzone"


class PhoneManagement(GroupEditor):
    """Role-wide ADB device settings for the autonomous phone step chain."""

    group, owner = PHONE_GROUP, PHONE_OWNER
    layers = phone_fields()[0].layers
    error_prefix = "device_phone"

    def _target(self):
        app = getattr(self, "app", None)
        if app is not None and getattr(app, "phone_settings", None) is not None:
            return app.phone_settings.target_for(self.context)
        return phone_target_for(self.context)

    def _authorize_activity(self, operator, action, at):
        if (self.context.scope.kind is not ScopeKind.PRIVATE
                or self.context.audience.recipients != (self.context.actor.subject,)):
            raise TaskError("phone_private_required", "select the private window for these records")
        target = self._authorize(operator, action)
        require(self.app.tasks.check_context_binding(self.context, observed_at=at))
        if self.app.private_access_gate.denied(self.context, at=at):
            raise TaskError("private_access_dialogue_denied", "the target private route is unavailable")
        return target

    @outcome
    def delete_activity(self, operator, identifiers):
        now = self.app.now()
        self._authorize_activity(operator, "configuration.write", now)
        require(self.app.tasks.check_generation())
        return {"deleted": self.app.phone_actions.remove_archive(self.context, identifiers, now)}

    @outcome
    def manage_activity(self, operator, data):
        from ..device.activity import PhoneActivityDiary

        now = self.app.now()
        self._authorize_activity(operator, "configuration.write", now)
        require(self.app.tasks.check_generation())
        kind = data["kind"]
        base = {"kind", "id", "revision"}
        if kind == "step" and set(data) == base | {"step", "judgment", "note"}:
            return PhoneActivityDiary(self.app, self.context).edit_step(
                data["id"], data["revision"], step=data["step"], judgment=data["judgment"], note=data["note"])
        if kind == "practice" and set(data) == base | {"state", "condition", "steps", "check", "avoid"}:
            return {"item": self.app.phone_actions.skills.edit_practice(
                self.context, data["id"], data["revision"], state=data["state"],
                condition=data["condition"], steps=data["steps"], check=data["check"], avoid=data["avoid"])}
        raise TaskError("phone_activity_request_invalid", "invalid phone activity edit")

    @outcome
    def activity(self, operator, *, view, before="", day="", record_id="", step=0):
        from ..device.activity import PhoneActivityDiary

        now = self.app.now()
        target = self._authorize_activity(operator, "configuration.read", now)
        diary = PhoneActivityDiary(self.app, self.context)
        if view == "screenshot":
            return diary.screenshot(record_id, step)
        if view == "record":
            result = {"item": diary.detail(record_id)}
        elif view == "overview":
            settings = self.app.phone_settings.read_for(operator, target, now)
            result = diary.overview(settings)
        elif view == "live":
            result = diary.live()
        elif view == "skills":
            result = diary.skills()
        elif view == "experience":
            result = diary.experience()
        else:
            result = diary.history(before=before, day=day)
        return {"date": diary.today.isoformat(), "timezone": diary.zone.key, **result}

    @staticmethod
    def _adb_diagnostic(settings, *, config_source, target, available=False):
        from ..device.adb import diagnose_adb_not_found

        resolved_role_id = target.role.subject_id if target.role is not None else ""
        resolved_bot_id = target.bot_id or ""
        if available:
            return {
                "available": True,
                "reason": "ok",
                "configured_adb_path": str(settings.adb or "").strip(),
                "config_source": config_source,
                "resolved_role_id": resolved_role_id,
                "resolved_bot_id": resolved_bot_id,
            }
        details = diagnose_adb_not_found(settings.adb)
        return {
            "available": False,
            **details,
            "config_source": config_source,
            "resolved_role_id": resolved_role_id,
            "resolved_bot_id": resolved_bot_id,
        }

    @outcome
    def status(self, operator):
        from ..device.adb import AdbError, discover_adb

        base = require(super().status(operator))
        target = self._target()
        settings, config_source = self.app.phone_settings.read_with_source(operator, target, self.app.now())
        try:
            discover_adb(settings.adb)
            diagnostic = self._adb_diagnostic(settings, config_source=config_source, target=target, available=True)
        except AdbError:
            diagnostic = self._adb_diagnostic(settings, config_source=config_source, target=target, available=False)
        base["settings"]["payment_confirmation"] = settings.payment_confirmation
        return {**base, "adb_diagnostic": diagnostic}

    @outcome
    def connection(self, operator, data, *, include_diagnostics=False):
        from ..device.adb import AdbClient, AdbError, discover_adb

        action = data["action"]
        arguments = {"scan": (), "pair": ("address", "code"), "connect": ("address",),
                     "use": ("serial", "edit_token", "operation_key")}
        if (type(action) is not str or action not in arguments
                or set(data) != {"action", *arguments[action]}
                or any(type(data[name]) is not str or not data[name].strip() or len(data[name]) > 256
                       for name in arguments[action])):
            raise TaskError("device_phone_connection_invalid", "invalid phone connection request")
        address_pattern = r"[A-Za-z0-9][A-Za-z0-9_.-]*:[0-9]{1,5}"
        if action in ("pair", "connect") and not re.fullmatch(address_pattern, data["address"]):
            raise TaskError("adb_address_invalid", "provide the Android debugging address and port")
        if action == "use" and (len(data["edit_token"]) != 64 or len(data["operation_key"]) > 128):
            raise TaskError("device_phone_connection_invalid", "invalid phone configuration version")
        target = self._authorize(operator, "configuration.read" if action == "scan" else "configuration.write")
        self.app.tasks.check_generation()
        settings, config_source = self.app.phone_settings.read_with_source(operator, target, self.app.now())
        try:
            adb = AdbClient(discover_adb(settings.adb), timeout=8)
            if action == "pair":
                adb.pair(data["address"], data["code"])
            elif action == "connect":
                adb.connect(data["address"])
            devices = adb.devices()
        except AdbError as error:
            if error.code == "adb_not_found":
                diag = self._adb_diagnostic(settings, config_source=config_source, target=target, available=False)
                if include_diagnostics:
                    # Older dashboard bridges forward only the machine code from an error envelope.
                    source = "role" if config_source == "role_config" else config_source
                    return {"adb_error": {"code": error.code, "adb_path": diag["configured_adb_path"],
                                          "source": source, "role_id": diag["resolved_role_id"]},
                            "adb_diagnostic": diag}
                raise TaskError(error.code, str(error), details=diag) from None
            raise TaskError(error.code, "ADB did not complete the requested operation") from None
        if action != "use":
            return {"devices": [{"serial": item.serial, "model": item.model, "state": item.state,
                     "wireless": bool(re.fullmatch(address_pattern, item.serial)
                                      or "_adb-tls-connect._tcp" in item.serial)} for item in devices]}

        serial = data["serial"]
        if not any(device.serial == serial and device.state == "device" for device in devices):
            raise TaskError("adb_no_device", "the selected phone is no longer connected")
        connect = serial if re.fullmatch(address_pattern, serial) else ""
        # Carry effective settings forward when the role still reads the old phone.json file.
        return require(self.configure(operator, {"edit_token": data["edit_token"],
            "operation_key": data["operation_key"], "changes": {"enabled": True, "serial": serial,
            "connect": connect, "adb_path": settings.adb, "max_steps": settings.max_steps,
            "unicode_input": settings.unicode_input, "ime_restore_seconds": settings.ime_restore_seconds,
            "allowed_actions": ",".join(settings.allowed), "allowed_subjects": ",".join(settings.allowed_subjects),
            "payment_confirmation": settings.payment_confirmation,
            "proactive_enabled": settings.proactive_enabled,
            "proactive_packages": ",".join(settings.proactive_packages)}}))


class ContentAuthoringManagement(GroupEditor):
    """Role-level direction and availability for native Content creation."""

    group = AUTHORING_GROUP
    owner = ConfigurationService.OWNER
    layers = authoring_fields()[0].layers
    error_prefix = "content_authoring"

    def _after_configure(self, operator, data, result):
        from ..conversation.content.authoring_service import effective_settings
        from ..conversation.content.provisioning import ensure_content_access

        if getattr(self.context, "role_binding", None) is None:
            return
        if not effective_settings(self.runtime, self.context).enabled:
            return
        ensure_content_access(self.runtime, self.context, observed_at=self.app.now())


class AcquaintanceManagement(GroupEditor):
    """Role defaults for acquaintance cards, shared by that role's contacts."""

    group = PERSON_GROUP
    owner = ConfigurationService.OWNER
    layers = (ConfigLayer.ROLE,)
    error_prefix = "person"

    def _field_contract(self):
        contract = super()._field_contract()
        for definition in contract.values():
            definition["editable_layers"] = [ConfigLayer.ROLE.value]
        return contract


class PrivateAcquaintanceSettingsMixin:
    """Stable per-person overrides, with read-only compatibility for old window rows."""

    legacy_fields = {}

    def _target(self):
        return person_relationship_target_for(self.context)

    def _authorize(self, operator, action):
        now, context = self.app.now(), self.context
        if (context.scope.kind is not ScopeKind.PRIVATE
                or context.audience.recipients != (context.actor.subject,)
                or context.actor.subject.kind.value != "human"):
            raise TaskError(self._code("scope_invalid"), "select one resolved private person")
        current = require(self.app.tasks.identity.resolve_authenticated(
            context.actor.principal, observed_at=now))
        binding = require(self.app.tasks.identity.resolve_role(context.scope, observed_at=now))
        if (current.subject != context.actor.subject
                or current.binding_id != context.actor.binding_id
                or current.binding_revision != context.actor.binding_revision
                or binding != context.role_binding):
            raise TaskError(self._code("target_changed"),
                            "the selected person or role binding changed")
        target = self._target()
        require(self.policy.scope_access(operator, scope=target.authorization_scope,
            action=action, observed_at=now, owner=context.actor.subject, core_only=True))
        return target

    @outcome
    def status(self, operator):
        result = require(super().status(operator))
        legacy = legacy_person_window_snapshot(self.app.configuration.store, self.context)
        if self.group == PERSON_GROUP:
            role_target = ConfigTarget(self.context.scope.installation_id, ConfigLayer.ROLE,
                self.context.role_binding.role, bot_id=self.context.scope.bot_id)
            inherited = require(self.app.configuration.read(operator, target=role_target,
                group_id=PERSON_GROUP, observed_at=self.app.now()))
            result["inherited_settings"] = {
                key.removeprefix(PERSON_GROUP + "."): value
                for key, value in inherited.values.items()
            }
        legacy_values = {}
        for name, legacy_id in self.legacy_fields.items():
            value = legacy.fields[legacy_id]
            if not result["provenance"][name]["explicit"] and value.explicit:
                result["settings"][name] = value.value
                result["provenance"][name] = {
                    "layer": ConfigLayer.WINDOW.value, "explicit": True,
                    "revision": value.source_revision, "legacy": True,
                }
            if value.explicit:
                legacy_values[legacy_id] = [value.value, value.source_revision]
        result["configuration_edit_token"] = result["edit_token"]
        result["edit_token"] = fingerprint([result["configuration_edit_token"], legacy.revision, legacy_values])
        return result

    @outcome
    def configure(self, operator, data):
        with self.runtime.transaction(), self.app.configuration.store.transaction():
            status = require(self.status(operator))
            if type(data) is not dict or data.get("edit_token") != status["edit_token"]:
                raise TaskError("configuration_revision_conflict",
                                "configuration, inheritance, binding, or legacy settings changed")
            result = require(super().configure(operator,
                {**data, "edit_token": status["configuration_edit_token"]}))
            reset_names = data.get("reset_to_inherit", [])
            legacy_reset = tuple(self.legacy_fields[name] for name in reset_names
                                 if name in self.legacy_fields)
            if legacy_reset:
                from companion_v2.configuration.owners import SparseConfigurationOwner
                legacy = legacy_person_window_snapshot(self.app.configuration.store, self.context)
                SparseConfigurationOwner(self.runtime).write(
                    legacy_person_window_target_for(self.context), legacy_person_window_fields(),
                    changes={}, reset=legacy_reset, expected_revision=legacy.revision,
                    observed_at=self.app.now())
            return result

    def _field_contract(self):
        contract = super()._field_contract()
        for definition in contract.values():
            definition["editable_layers"] = [ConfigLayer.RELATIONSHIP.value]
        return contract


class PrivateAcquaintanceManagement(PrivateAcquaintanceSettingsMixin, AcquaintanceManagement):
    """Per-person card overrides, inherited from the role's acquaintance defaults."""

    layers = person_fields()[0].layers
    target_layer = ConfigLayer.RELATIONSHIP
    operation_prefix = "person-relationship-config:"
    legacy_fields = {
        "acquaintance_enabled": "person.acquaintance_enabled",
        "acquaintance_card_chars": "person.acquaintance_card_chars",
    }


class PrivateAcquaintanceLearningManagement(PrivateAcquaintanceSettingsMixin, GroupEditor):
    """Per-person learning consent, independent of role-wide card defaults."""

    group = PERSON_LEARNING_GROUP
    owner = ConfigurationService.OWNER
    layers = (ConfigLayer.RELATIONSHIP,)
    target_layer = ConfigLayer.RELATIONSHIP
    error_prefix = "person"
    operation_prefix = "person-learning-relationship-config:"
    legacy_fields = {
        "acquaintance_learning_enabled": "person.acquaintance_learning_enabled",
    }

    def _field_contract(self):
        contract = GroupEditor._field_contract(self)
        for definition in contract.values():
            definition["editable_layers"] = [ConfigLayer.RELATIONSHIP.value]
        return contract


class PrivateAccessManagement(GroupEditor):
    """Role defaults for known private users and their refusal line.

    这一组**不是**按人开关：每个人的对话/主动权限始终是 grant
    （``conversation.reply`` / ``proactive.contact``），由关系页按人读写。
    这里只回答两件事——没人决定过的新用户从哪开始、没有对话权限时回哪一句。
    因此它的层只有安装与角色：默认值不该跟着某一个对话窗口变。
    """

    group = PRIVATE_ACCESS_GROUP
    owner = ConfigurationService.OWNER
    layers = private_access_fields()[0].layers
    error_prefix = "private_access"
    visible_fields = frozenset({"dialogue_default", "proactive_default",
                                "denied_reply", "notice_cooldown_seconds"})

    @property
    def short_names(self):
        return self.visible_fields

    def _settings(self, snapshot):
        return {key: value for key, value in super()._settings(snapshot).items()
                if key in self.visible_fields}

    def _definitions(self):
        return {key: value for key, value in super()._definitions().items()
                if key in self.visible_fields}

    def _provenance(self, snapshot):
        return {key: value for key, value in super()._provenance(snapshot).items()
                if key in self.visible_fields}

    def _field_contract(self):
        return {key: value for key, value in super()._field_contract().items()
                if key in self.visible_fields}


class StrangerPrivateAccessManagement(PrivateAccessManagement):
    """Installation defaults read by unbound private accounts."""

    target_layer = ConfigLayer.INSTALLATION
    visible_fields = frozenset({"denied_reply", "notice_cooldown_seconds",
                                "stranger_notice_enabled", "stranger_notice_daily_cap"})


class GroupAccessManagement(GroupEditor):
    """Installation-wide rules for non-whitelisted groups triggered by admins."""

    group = GROUP_ACCESS_GROUP
    owner = GROUP_ACCESS_OWNER
    target_layer = ConfigLayer.INSTALLATION
    layers = group_access_fields()[0].layers
    error_prefix = "group_access"


class RoleGrowthManagement(GroupEditor):
    """Role growth: reading habits, proposals and how strongly they steer plans."""

    group, owner = GROWTH_GROUP, GROWTH_OWNER
    layers = growth_fields()[0].layers
    error_prefix = "role_growth"


class LibraryManagement(GroupEditor):
    """The reading shelf: catalog, review and reading options for one role.

    The shelf belongs to a role body rather than one conversation window, so the
    fields carry role scope and a window cannot narrow them on its own.
    """

    group, owner = LIBRARY_GROUP, LIBRARY_OWNER
    layers = library_fields()[0].layers
    error_prefix = "library"


class KnowledgeManagement(GroupEditor):
    """World-book and knowledge-base import, plus how much of it reaches a turn.

    Two fields stay silent when wrong rather than refusing: ``import_paths`` is
    resolved against the AstrBot data root and ``source_ids`` only accepts
    ``kb:``/``doc:`` ids that exist in this installation, so a value that does
    not match simply imports nothing.
    """

    group, owner = KNOWLEDGE_GROUP, KNOWLEDGE_OWNER
    layers = knowledge_fields()[0].layers
    error_prefix = "knowledge"


class RoleGrowthSkillsManagement(GroupEditor):
    """Role skill domains and how strongly they steer plans."""

    group, owner = SKILLS_GROUP, SKILLS_OWNER
    layers = (ConfigLayer.ROLE,)
    error_prefix = "role_growth_skills"

    def _field_contract(self):
        contract = super()._field_contract()
        for definition in contract.values():
            definition["editable_layers"] = [ConfigLayer.ROLE.value]
        return contract


class ExpressionLearningManagement(GroupEditor):
    """Role-level learning policy; relationship and group exceptions stay separate."""

    group, owner = EXPRESSION_GROUP, EXPRESSION_OWNER
    layers = expression_fields()[0].layers
    error_prefix = "expression_learning"


class PrivateExpressionLearningManagement(GroupEditor):
    """The learning opt-in belongs to a stable private relationship, not a window."""

    group, owner = EXPRESSION_PRIVATE_GROUP, EXPRESSION_PRIVATE_OWNER
    layers = expression_private_fields()[0].layers
    error_prefix = "expression_learning_private"

    def _target(self):
        return expression_private_target_for(self.context)

    def _authorize(self, operator, action):
        now, context = self.app.now(), self.context
        if (context.scope.kind is not ScopeKind.PRIVATE
                or context.audience.recipients != (context.actor.subject,)
                or context.actor.subject.kind.value != "human"):
            raise TaskError(self._code("scope_invalid"), "select one resolved private person")
        current = require(self.app.tasks.identity.resolve_authenticated(
            context.actor.principal, observed_at=now))
        binding = require(self.app.tasks.identity.resolve_role(context.scope, observed_at=now))
        if (current.subject != context.actor.subject or current.binding_id != context.actor.binding_id
                or current.binding_revision != context.actor.binding_revision
                or binding != context.role_binding):
            raise TaskError(self._code("target_changed"), "the selected person or role binding changed")
        target = self._target()
        require(self.policy.scope_access(operator, scope=context.scope, action=action,
            observed_at=now, owner=context.actor.subject, core_only=True))
        return target

    @outcome
    def status(self, operator):
        result = require(super().status(operator))
        field = EXPRESSION_PRIVATE_GROUP + ".private_learning_enabled"
        if not result["provenance"]["private_learning_enabled"]["explicit"]:
            shared = require(ExpressionLearningManagement(self.app, self.context).status(operator))
            result["settings"]["private_learning_enabled"] = shared["settings"]["private_learning_enabled"]
        return result


class RoleProfileManagement(GroupEditor):
    """Stable identity, personality and world canon shared by the selected role."""

    group, owner = ROLE_PROFILE_GROUP, ROLE_PROFILE_OWNER
    layers = role_profile_fields()[0].layers
    error_prefix = "role_profile"

    def _field_contract(self):
        contract = super()._field_contract()
        for name, maximum in ROLE_PROFILE_FIELD_LIMITS.items():
            contract[name]["maximum_chars"] = maximum
        return contract

    def _partition_partial_changes(self, current_values, changes):
        from companion_v2.role_profile.configuration import partition_profile_changes
        return partition_profile_changes(current_values, changes)


class SystemPromptManagement(GroupEditor):
    """Fixed system prompt blocks, editable per role with restore-to-default."""

    group, owner = SYSTEM_PROMPT_GROUP, SYSTEM_PROMPT_OWNER
    layers = (ConfigLayer.ROLE,)
    error_prefix = "system_prompt"

    def _field_contract(self):
        contract = super()._field_contract()
        for key, field in contract.items():
            entry = asdict(SYSTEM_PROMPT_ENTRIES[key])
            entry.pop("default")
            field.update(maximum_chars=MAX_PROMPT_CHARS, prompt=entry)
        return contract

    def _role_group_values(self, group_id):
        try:
            fields = self.app.configuration.registry.group(group_id)
            if not fields:
                return None
            owner = self.app.configuration.owners.get(fields[0].owner_id)
            if owner is None:
                return None
            target = None
            if (self.context.scope.kind is ScopeKind.PRIVATE
                    and ConfigLayer.WINDOW in fields[0].layers
                    and self.context.scope.is_resolved):
                subject = self.context.actor.subject if group_id == CONTACT_GROUP else None
                candidate = ConfigTarget(
                    self.context.scope.installation_id,
                    ConfigLayer.WINDOW,
                    self.context.role_binding.role,
                    self.context.scope,
                    subject=subject,
                )
                try:
                    snapshot = owner.read(candidate, fields)
                    target = candidate
                except Exception:
                    target = None
            if target is None:
                role_target = ConfigTarget(
                    self.context.scope.installation_id,
                    ConfigLayer.ROLE,
                    self.context.role_binding.role,
                    bot_id=self.context.scope.bot_id,
                )
                snapshot = owner.read(role_target, fields)
            prefix = group_id + "."
            return {
                field.field_id.removeprefix(prefix): snapshot.fields[field.field_id].value
                for field in fields
            }
        except Exception:
            return None

    @outcome
    def status(self, operator):
        base = require(super().status(operator))
        perception_values = self._role_group_values(PERCEPTION_GROUP)
        proactive_values = self._role_group_values(CONTACT_GROUP)
        state_values = self._role_group_values(STATE_GROUP)
        life_values = self._role_group_values(LIFE_GROUP)
        memory_values = self._role_group_values(MEMORY_GROUP)
        preview = build_system_prompt_preview(
            base.get("settings"),
            perception_values=perception_values,
            proactive_values=proactive_values,
            state_values=state_values,
            life_values=life_values,
        )
        context_budgets = ContextBudgetConfig.from_settings(
            perception=perception_values,
            proactive=proactive_values,
            state=state_values,
            memory=memory_values,
        ).to_payload()
        return {**base, "prompt_preview": preview, "context_budgets": context_budgets}


class RelationshipProfileManagement(GroupEditor):
    """Operator-managed relationship details for one role and one private person."""

    group, owner = RELATIONSHIP_PROFILE_GROUP, RELATIONSHIP_PROFILE_OWNER
    layers = relationship_profile_fields()[0].layers
    error_prefix = "relationship_profile"

    def _target(self):
        return relationship_profile_target_for(self.context)

    def _authorize(self, operator, action):
        now, context = self.app.now(), self.context
        if (context.scope.kind is not ScopeKind.PRIVATE
                or context.audience.recipients != (context.actor.subject,)):
            raise TaskError(self._code("scope_invalid"), "select one resolved private person")
        current = require(self.app.tasks.identity.resolve_authenticated(
            context.actor.principal, observed_at=now))
        binding = require(self.app.tasks.identity.resolve_role(context.scope, observed_at=now))
        if (current.subject != context.actor.subject
                or current.binding_id != context.actor.binding_id
                or current.binding_revision != context.actor.binding_revision
                or binding != context.role_binding):
            raise TaskError(self._code("target_changed"),
                            "the selected person or role binding changed")
        target = self._target()
        require(self.policy.scope_access(
            operator, scope=target.authorization_scope, action=action,
            observed_at=now, owner=context.actor.subject, core_only=True))
        return target

    def _field_contract(self):
        contract = super()._field_contract()
        for name, maximum in RELATIONSHIP_PROFILE_FIELD_LIMITS.items():
            contract[name]["maximum_chars"] = maximum
        return contract

    def _partition_partial_changes(self, current_values, changes):
        from companion_v2.relationships.profile import partition_profile_changes
        return partition_profile_changes(current_values, changes)


class DiaryAndRestManagement(GroupEditor):
    """Diary and dream writing preferences, plus the rest-reply gate.

    This group mixes two scopes: the five sleep fields are role-shared while the
    rest are window settings. The private window remains the editor target because
    enabling diary work synchronizes that participant's grants.

    Named ``DiaryAndRestManagement`` rather than ``RoleLifeManagement`` because
    ``role_work.life.management`` already exports a ``RoleLifeManagement`` that
    four other modules use as an access checker; two classes with one name in a
    single call site is how the authorization one gets used as an editor.
    """

    group, owner = LIFE_GROUP, LIFE_OWNER
    layers = life_fields()[0].layers
    target_layer = ConfigLayer.WINDOW
    error_prefix = "role_life"

    def _field_contract(self):
        contract = super()._field_contract()
        for name, definition in contract.items():
            definition["write_layer"] = (ConfigLayer.ROLE.value if name in SLEEP_FIELDS
                                          else ConfigLayer.WINDOW.value)
            definition["editable_layers"] = ([ConfigLayer.ROLE.value] if name in SLEEP_FIELDS
                                              else [ConfigLayer.WINDOW.value])
        return contract

    def _extra_status(self, operator, snapshot):
        from companion_v2.role_work.life.timezone_policy import resolve_role_timezone_policy
        try:
            return {"timezone_policy": resolve_role_timezone_policy(self.runtime, self.context).document()}
        except Exception:
            return {}

    def _after_configure(self, operator, data, result):
        if "enabled" not in data["changes"]:
            return
        from companion_v2.role_work.life.management import RoleLifeManagement
        RoleLifeManagement(self.app, self.context).sync_configuration_grant(
            operator, data["changes"]["enabled"], result)

    def _post_commit_configure(self, operator, data, result):
        touched = set(data["changes"]) | set(data.get("reset_to_inherit") or ())
        if touched & {"timezone_mode", "timezone", "sleep_timezone"}:
            from companion_v2.role_work.life.runtime import reconcile_role_timezone_change
            reconcile_role_timezone_change(self.app, self.context, now=self.app.now())


class GroupParticipationManagement(GroupEditor):
    """How the role behaves inside a group window: observation, interjection, repeat-follow.

    The group carries three independent chains and the page says so with three
    sections. Two of them are budgeted self-initiated speech -- interjection and
    repeat-follow -- and neither creates a send path: a group turn still starts
    from an admitted member message. Switches are listed before the limits they
    govern, because a closed switch makes the numbers below it inert.

    ``group_repeat_interrupt_text`` is the one field whose bound is not in the
    registry: ``participation.py`` also rejects control characters and requires a
    non-blank line, and ``contract_of`` publishes no string lengths. Its owner
    therefore re-runs the same validation on preview and on write, so an invalid
    line is refused at the server rather than silently stored.
    """

    group, owner = PARTICIPATION_GROUP, PARTICIPATION_OWNER
    layers = participation_fields()[0].layers
    error_prefix = "group_participation"

    def configure(self, operator, data, *, allow_unstarted=False):
        if (type(data) is dict and type(data.get("changes")) is dict
                and isinstance(data["changes"].get("group_repeat_interrupt_images"), (list, tuple))):
            from ..conversation.participation import validate_interrupt_images
            try:
                normalized = validate_interrupt_images(data["changes"]["group_repeat_interrupt_images"])
            except ConfigurationError as error:
                return Outcome.failed(error.code, str(error))
            data = {
                **data,
                "changes": {**data["changes"], "group_repeat_interrupt_images": normalized},
            }
        return super().configure(operator, data, allow_unstarted=allow_unstarted)


class WardrobeManagement(GroupEditor):
    """The role's wardrobe: whether it may be used at all, and how much reaches a turn.

    Wardrobe items are registered rows rather than settings, so the editor publishes
    only the switches and the two ceilings: how many items one prompt may name and
    how many pictures one outfit request may take in. Its layer tuple is role-only,
    which keeps a single conversation from narrowing what the whole role wears.

    The two prose fields carry a registered 800-character maximum, but the
    workbench draws TEXT as a plain textarea and its ``valid()`` only checks the
    type, so an over-long note is refused on write
    (``wardrobe_configuration_invalid``) instead of being silently truncated.
    """

    group, owner = WARDROBE_GROUP, WARDROBE_OWNER
    layers = wardrobe_fields()[0].layers
    error_prefix = "wardrobe"

    def _target(self):
        app = getattr(self, "app", None)
        if app is not None and getattr(app, "wardrobe_settings", None) is not None:
            return app.wardrobe_settings.target(self.context)
        return super()._target()


class ReferenceManagement(GroupEditor):
    """Reference material for one role, and the daily-outfit path it feeds.

    The group carries no picture path: reference material is a registered asset, and
    a path in configuration text would bypass the ownership and visibility checks
    that asset layer exists to enforce. The two switches stay independent because
    agreeing to reference material is not agreeing to a picture every day, so the
    refusal codes differ: the validator's own ``photo_reference_configuration_invalid``
    and this editor's ``reference_*`` scope and target refusals.
    """

    group, owner = REFERENCE_GROUP, REFERENCE_OWNER
    layers = reference_fields()[0].layers
    error_prefix = "reference"

    def _target(self):
        app = getattr(self, "app", None)
        if app is not None and getattr(app, "reference_settings", None) is not None:
            return app.reference_settings.target(self.context)
        return super()._target()


class ProactiveContactManagement(GroupEditor):
    """Global defaults, independent of any selected bot, role or participant.

    The runtime still checks each participant's own contact permission;
    saving a shared switch does not change any participant's authorization.
    """

    group, owner = CONTACT_GROUP, CONTACT_GROUP
    layers = contact_fields()[0].layers
    target_layer = ConfigLayer.INSTALLATION
    error_prefix = "proactive_contact"

    def _field_contract(self):
        """Publish daily quota overrides on windows, never on relationship scope."""
        contract = super()._field_contract()
        for name in WINDOW_QUOTA_FIELDS:
            entry = contract.get(name)
            if entry is not None:
                entry["editable_layers"] = [layer for layer in entry["editable_layers"]
                                            if layer != ConfigLayer.RELATIONSHIP.value]
        return contract

    def _post_commit_configure(self, operator, data, result):
        touched = set(data["changes"]) | set(data.get("reset_to_inherit") or ())
        if "quiet_timezone" in touched:
            from companion_v2.role_work.life.runtime import reconcile_installation_timezone_change
            reconcile_installation_timezone_change(self.app, now=self.app.now())
