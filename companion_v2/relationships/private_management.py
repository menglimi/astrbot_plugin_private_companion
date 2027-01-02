"""Private-member editors sharing the established configuration owners."""

import logging

from companion_v2.configuration.management import (
    AcquaintanceManagement, PrivateAcquaintanceManagement,
    PrivateAcquaintanceLearningManagement, ProactiveContactManagement,
    RelationshipProfileManagement, PrivateExpressionLearningManagement, RoleGrowthManagement,
)
from companion_v2.configuration.contract import contract_of, layers_of, provenance_of
from companion_v2.configuration.models import ConfigLayer, ConfigurationError
from companion_v2.conversation.reply_management import ReplyManagement
from companion_v2.conversation.reply_settings import GROUP as REPLY_GROUP, OWNER as REPLY_OWNER
from companion_v2.execution.models import TaskError, digest, require
from companion_v2.execution.service import outcome
from companion_v2.foundation.refs import OperationRef, ScopeKind, VersionRef
from companion_v2.proactive import contact_pause
from companion_v2.proactive.configuration import target_for
from companion_v2.proactive.rhythm_configuration import relationship_target_for
from companion_v2.storage.models import OperationState
from companion_v2.storage.repositories import OperationRepository

from .affect_dynamics import (
    AffectDynamicsStore,
    evaluate_emotional_spill,
    pair_from_context,
    project_relationship_milestone,
)
from .reply_temperature import (
    boundary_clamp_from_harassment,
    harassment_lookup_keys,
    project_reply_temperature,
)


PRIVATE_REPLY_FIELDS = frozenset((
    "enabled", "streaming", "streaming_mode", "llm_controlled", "rule_mode", "threshold",
    "min_segment_chars", "max_segments", "part_gap_ms", "part_gap_mode", "part_gap_min_ms",
    "part_gap_max_ms", "part_gap_log_base", "prompt", "split_words", "match_width_variants",
    "rule_regex", "style_prompt", "enable_humanized_expression", "humanized_expression_prompt",
    "content_cleanup_enabled", "content_cleanup_mode", "content_cleanup_scope", "content_cleanup_rule",
    "content_cleanup_words", "content_replacement_enabled", "content_replacements",
    "reply_quote_enabled", "reply_quote_first_part_only", "reply_quote_skip_chars",
    "image_position", "reply_mention_speaker_enabled", "forward_message_adaptation_enabled",
    "voice_enabled", "voice_trigger_mode", "voice_generation_mode", "voice_segment_mode",
    "voice_delivery_mode", "voice_position", "voice_language", "voice_foreign_text_mode",
    "voice_provider_id", "voice_zh_provider_id", "voice_ja_provider_id", "voice_en_provider_id",
    "voice_probability", "voice_cooldown_seconds", "voice_min_speech_chars", "voice_max_speech_chars", "voice_timeout_seconds",
    "voice_daily_voice_probability", "voice_gate_prompt",
    "voice_trigger_keywords", "voice_extra_prompt",
    "voice_asmr_enabled", "voice_asmr_mode", "voice_asmr_reference_id",
    "voice_asmr_dsp_profile", "voice_asmr_ear_motion",
    "voice_asmr_qq_stereo_mode", "voice_asmr_room_tone",
    "voice_qq_voice_normalize",
    "voice_drift_bridge_mode", "voice_group_ambient_max_stale_seconds",
    "voice_stream_read_idle_timeout_seconds",
    # 7.6.11 prosody: 口语节奏与声学微调（与 reply_settings 的 voice_prosody_* 字段同步）
    "voice_prosody_enabled", "voice_prosody_rhythm", "voice_prosody_tidy",
    "voice_prosody_shape_enabled", "voice_prosody_emotion_shape",
    "voice_prosody_zh_pitch", "voice_prosody_zh_tempo", "voice_prosody_zh_eq",
    "voice_prosody_ja_pitch", "voice_prosody_ja_tempo", "voice_prosody_ja_eq",
    "voice_prosody_en_pitch", "voice_prosody_en_tempo", "voice_prosody_en_eq",
    "voice_prosody_extension_id",
    "enable_private_image_self_recognition",
    "private_image_self_recognition_hint", "image_understanding_private_enabled",
    "video_understanding_private_enabled", "file_understanding_private_enabled",
    "enable_private_image_vision_cache", "private_image_vision_cache_max_items",
    "private_image_vision_custom_prompt", "private_image_vision_max_chars",
    "private_image_vision_wait_seconds", "private_image_provider_failure_cooldown_seconds",
    "video_understanding_enabled", "video_understanding_max_chars",
    "video_understanding_wait_seconds", "video_understanding_target_mb",
    "video_understanding_max_duration_seconds", "video_understanding_oversize_action",
    "video_understanding_quoted_enabled", "video_understanding_qa_enabled",
    "video_self_recognition_hint", "video_understanding_prompt",
    "file_understanding_enabled", "file_understanding_format_groups", "file_understanding_max_size_mb",
    "file_understanding_max_chars", "file_understanding_timeout_seconds", "file_understanding_prompt",
))


logger = logging.getLogger(__name__)


class PrivateContactManagement(ProactiveContactManagement):
    """This private window's contact preferences override the global defaults."""

    target_layer = ConfigLayer.WINDOW
    operation_prefix = "proactive.contact-window-config:"

    def _target(self):
        return target_for(self.context)

    def _authorize(self, operator, action):
        if (self.context.scope.kind is not ScopeKind.PRIVATE
                or self.context.audience.recipients != (self.context.actor.subject,)):
            raise TaskError(self._code("scope_invalid"), "select one original private participant")
        target = super()._authorize(operator, action)
        self.app.tasks._context(self.context, self.app.now())
        return target

    @outcome
    def status(self, operator):
        status = require(super().status(operator))
        status["contact_agreement"] = contact_pause.current(self.app.runtime, self.context, self.app.now())
        schedule = getattr(self.app, "contact_schedule", None)
        if schedule is not None:
            status["schedule_diagnostic"] = schedule.diagnostic_for(
                self.context, at=self.app.now(), host_state=self.app.state)
        return status


class PrivateReplyManagement:
    """Private-window reply overrides inherit the selected role's defaults."""

    group = REPLY_GROUP
    owner = REPLY_OWNER
    operation_prefix = "reply-settings:"

    def __init__(self, app, context):
        self.app, self.context = app, context
        self.manager = ReplyManagement(app, context, layer=ConfigLayer.WINDOW)

    def _target(self):
        return self.manager.target

    def _snapshot(self, operator):
        if (self.context.scope.kind is not ScopeKind.PRIVATE
                or self.context.audience.recipients != (self.context.actor.subject,)):
            raise TaskError("reply_configuration_scope_invalid", "select one original private participant")
        return self.manager._snapshot(operator)

    @outcome
    def status(self, operator):
        with self.app.runtime.read_snapshot():
            snapshot = self._snapshot(operator)
            role_target = self.manager.target.__class__(
                self.context.scope.installation_id, ConfigLayer.ROLE,
                self.context.role_binding.role, bot_id=self.context.scope.bot_id,
            )
            inherited = require(self.app.configuration.read(operator, target=role_target,
                group_id=REPLY_GROUP, observed_at=self.app.now()))
            prefix = REPLY_GROUP + "."
            names = PRIVATE_REPLY_FIELDS
            fields = {name: item for name, item in contract_of(
                self.app.configuration.registry, REPLY_GROUP).items() if name in names}
            return {
                "settings": {key.removeprefix(prefix): value for key, value in snapshot.values.items()
                             if key.removeprefix(prefix) in names},
                "inherited_settings": {key.removeprefix(prefix): value for key, value in inherited.values.items()
                                       if key.removeprefix(prefix) in names},
                "edit_token": snapshot.edit_token,
                "revision": snapshot.revision,
                "configuration_token": snapshot.resolution_token,
                "scope": ConfigLayer.WINDOW.value,
                "layers": layers_of(self.manager.target),
                "provenance": {name: value for name, value in provenance_of(snapshot, REPLY_GROUP).items()
                               if name in names},
                "fields": fields,
                "editable_fields": sorted(names),
            }

    @outcome
    def configure(self, operator, data):
        required = {"operation_key", "edit_token", "changes"}
        if (type(data) is not dict or not required <= set(data) or set(data) - required - {"reset_to_inherit"}
                or type(data["operation_key"]) is not str or not data["operation_key"].strip()
                or len(data["operation_key"]) > 128 or type(data["edit_token"]) is not str
                or len(data["edit_token"]) != 64 or type(data["changes"]) is not dict
                or any(type(name) is not str for name in data["changes"])):
            raise TaskError("reply_configuration_invalid", "provide explicit private reply changes")
        changes = data["changes"]
        resets = data.get("reset_to_inherit", [])
        if (not isinstance(resets, list) or any(type(name) is not str for name in resets)
                or not changes and not resets or set(changes) - PRIVATE_REPLY_FIELDS
                or set(resets) - PRIVATE_REPLY_FIELDS or set(changes).intersection(resets)
                or len(set(resets)) != len(resets)):
            raise TaskError("reply_configuration_invalid", "private reply settings are invalid")
        with self.app.runtime.transaction():
            self._snapshot(operator)
            require(self.app.tasks.check_generation())
            target = self._target()
            op_id = self.operation_prefix + digest([operator.subject, target.key, data["operation_key"]])
            try:
                receipt = require(self.app.configuration.patch(operator, target=target, group_id=REPLY_GROUP,
                    operation=OperationRef(op_id, REPLY_OWNER, target.authorization_scope,
                                           VersionRef(op_id, 1), op_id),
                    expected_edit_token=data["edit_token"],
                    changes={REPLY_GROUP + "." + name: value for name, value in changes.items()},
                    reset_to_inherit=tuple(REPLY_GROUP + "." + name for name in resets),
                    observed_at=self.app.now()))
            except ConfigurationError as error:
                raise TaskError(error.code, str(error)) from error
            result = {"replayed": receipt.replayed, "operation_id": op_id,
                      "status": require(self.status(operator))}
        self.app.notify()
        return result


AFFECT_EDITABLE_FIELDS = frozenset((
    "enabled",
    "positive_half_life_minutes",
    "negative_half_life_minutes",
    "half_life_minutes",
    "show_milestone",
    "emotional_spill_enabled",
    "emotional_spill_cooldown_minutes",
    "relationship_slow_burn_enabled",
    "reset_state",
))


def _read_role_mood_and_energy(app, context, at):
    role_state = getattr(app, "role_state", None)
    if role_state is None:
        return None, None
    try:
        projected = role_state.read(context, at=at, injection=True)
        values = projected.get("values") if isinstance(projected, dict) else None
        if isinstance(values, dict):
            return values.get("mood"), values.get("energy")
    except Exception:
        return None, None
    return None, None


class PrivateAffectManagement:
    """Per-(role, user) interaction affect dynamics, temperature preview, and settings."""

    group = "relationship.affect"
    owner = "relationship.affect.settings"
    operation_prefix = "relationship-affect:"

    def __init__(self, app, context):
        self.app, self.context = app, context
        self._auth = RelationshipProfileManagement(app, context)

    def _pair(self):
        pair = pair_from_context(self.context)
        if pair is None:
            raise TaskError("affect_scope_invalid", "select one resolved private person")
        return pair

    def _snapshot(self, operator, action="configuration.read"):
        self._auth._authorize(operator, action)
        role_id, user_key, bot_id = self._pair()
        now = self.app.now()
        store = AffectDynamicsStore(self.app.runtime)
        settings, revision = store.read_settings_with_revision(role_id, user_key, bot_id=bot_id)
        state = store.read_state(role_id, user_key, bot_id=bot_id, at=now)
        role_mood, role_energy = _read_role_mood_and_energy(self.app, self.context, now)
        sender_id, harassment_scope = harassment_lookup_keys(self.context)
        clamp = boundary_clamp_from_harassment(
            self.app.runtime,
            sender_id=sender_id,
            scope=harassment_scope,
            now_ts=now.timestamp(),
        )
        temperature = project_reply_temperature(
            state,
            role_mood=role_mood,
            role_energy=role_energy,
            boundary_clamp=clamp,
            enabled=settings.enabled,
            include_milestone=settings.show_milestone,
        )
        milestone = project_relationship_milestone(state)
        spill = evaluate_emotional_spill(state, at=now, settings=settings)
        # Hash ONLY persisted configuration and monotonic database revision —
        # never real-time wall-clock decayed transient state or state.updated_at.
        token = digest([
            "relationship.affect.v2",
            self.context.key,
            revision,
            settings.to_dict(),
        ])
        return {
            "settings": settings.to_dict(),
            "state": {
                **state.to_dict(),
                "positive_tier": state.positive_tier,
                "negative_tier": state.negative_tier,
                "affect_label": state.affect_label,
                "affect_label_zh": state.affect_label_zh,
            },
            "temperature": temperature.to_dict(),
            "milestone": milestone.to_dict(),
            "spill": spill.to_dict(),
            "revision": revision,
            "edit_token": token,
            "scope": ConfigLayer.RELATIONSHIP.value,
            "editable_fields": sorted(AFFECT_EDITABLE_FIELDS),
        }

    @outcome
    def status(self, operator):
        with self.app.runtime.read_snapshot():
            return self._snapshot(operator, action="configuration.read")

    @outcome
    def configure(self, operator, data):
        required = {"operation_key", "edit_token", "changes"}
        if (type(data) is not dict or not required <= set(data) or set(data) - required
                or type(data["operation_key"]) is not str or not data["operation_key"].strip()
                or len(data["operation_key"]) > 128 or type(data["edit_token"]) is not str
                or len(data["edit_token"]) != 64 or type(data["changes"]) is not dict
                or not data["changes"]
                or any(type(name) is not str for name in data["changes"])
                or set(data["changes"]) - AFFECT_EDITABLE_FIELDS):
            raise TaskError("affect_configuration_invalid", "provide valid affect settings changes")
        changes = dict(data["changes"])
        reset_requested = changes.pop("reset_state", False)
        if type(reset_requested) is not bool or (not changes and not reset_requested):
            raise TaskError("affect_configuration_invalid", "provide valid affect settings changes or reset_state=true")
        op_id = self.operation_prefix + digest([operator.subject, self.context.key, data["operation_key"]])
        operation = OperationRef(op_id, self.owner, self.context.scope, VersionRef(op_id, 1), op_id)
        operations = OperationRepository(self.app.runtime)
        param_hash = digest([
            operator.principal,
            operator.subject,
            self.context.role_binding,
            data["changes"],
        ])
        with self.app.runtime.transaction():
            current = self._snapshot(operator, action="configuration.write")
            require(self.app.tasks.check_generation())
            existing = operations.get(op_id)
            if existing.is_success:
                receipt = existing.unwrap()
                if receipt.parameter_hash != param_hash:
                    raise TaskError(
                        "idempotency_key_conflict",
                        "existing operation uses the same key with different parameters",
                    )
                if receipt.state is not OperationState.COMPLETED:
                    raise TaskError(
                        "configuration_operation_incomplete",
                        "original affect configuration result is unavailable",
                    )
                return {"replayed": True, "operation_id": op_id, "status": current}
            if data["edit_token"] != current["edit_token"]:
                raise TaskError("configuration_revision_conflict", "affect settings changed before saving")
            now = self.app.now()
            receipt = require(operations.reserve(operation, parameter_hash=param_hash, observed_at=now))
            if receipt.replayed:
                if receipt.state is not OperationState.COMPLETED:
                    raise TaskError(
                        "configuration_operation_incomplete",
                        "original affect configuration result is unavailable",
                    )
                return {"replayed": True, "operation_id": op_id, "status": current}
            role_id, user_key, bot_id = self._pair()
            store = AffectDynamicsStore(self.app.runtime)
            if changes:
                try:
                    store.write_settings(role_id, user_key, changes, bot_id=bot_id)
                except ValueError as error:
                    raise TaskError("affect_configuration_invalid", str(error)) from error
            if reset_requested:
                store.reset_state(role_id, user_key, at=now, bot_id=bot_id, keep_affinity=True)
                if not changes:
                    store.bump_settings_revision(role_id, user_key, bot_id=bot_id)
            require(operations.transition(
                op_id,
                expected_state=OperationState.ACCEPTED,
                next_state=OperationState.COMPLETED,
                observed_at=now,
            ))
            refreshed = self._snapshot(operator, action="configuration.read")
        self.app.notify()
        return {"replayed": False, "operation_id": op_id, "status": refreshed}


EDITORS = {"profile": RelationshipProfileManagement, "person": PrivateAcquaintanceManagement,
           "person_learning": PrivateAcquaintanceLearningManagement,
           "contact": PrivateContactManagement, "growth": RoleGrowthManagement,
           "expression": PrivateExpressionLearningManagement, "reply": PrivateReplyManagement,
           "affect": PrivateAffectManagement}


class PrivateMemberSettings:
    def __init__(self, app, context):
        self.app, self.context = app, context

    @outcome
    def status(self, operator):
        sections, section_errors = {}, {}
        for name, editor in EDITORS.items():
            try:
                with self.app.runtime.read_snapshot():
                    sections[name] = require(editor(self.app, self.context).status(operator))
            except TaskError as error:
                section_errors[name] = {"code": error.code}
            except Exception:
                logger.exception("[CompanionV2] 私聊成员配置分区读取失败 section=%s", name)
                section_errors[name] = {"code": "member_settings_section_failed"}
        from .account_links import PrivateAccountLinks
        group = PrivateAccountLinks(self.app.runtime).group_for(self.context)
        return {"sections": sections, "section_errors": section_errors,
                "account_links": {"id": group["id"], "sharing": group.get("sharing", {})} if group else None}

    def _replayed_section_operation(self, name, editor, operator, section_key):
        if name == "affect":
            operation_id = editor.operation_prefix + digest([operator.subject, self.context.key, section_key])
            existing = OperationRepository(self.app.runtime).get(operation_id)
            if existing.is_success and existing.unwrap().state is OperationState.COMPLETED:
                return operation_id
            raise TaskError("configuration_operation_incomplete", "original member section result is unavailable")
        targets = [editor._target()]
        if name == "contact":
            legacy_target = relationship_target_for(self.context)
            if legacy_target not in targets:
                targets.append(legacy_target)
        prefixes = tuple(dict.fromkeys((getattr(editor, "operation_prefix", None),
                                        f"{editor.group}-config:")))
        for target in targets:
            for prefix in prefixes:
                if prefix is None:
                    continue
                operation_id = prefix + digest([operator.subject, target.key, section_key])
                if self.app.configuration.store.read_one("""SELECT operation_id FROM configuration_changes
                        WHERE operation_id = ? AND target_key = ? AND group_id = ?""",
                        (operation_id, target.key, editor.group)) is not None:
                    return operation_id
        raise TaskError("configuration_operation_incomplete", "original member section result is unavailable")

    @outcome
    def configure(self, operator, command):
        if (type(command) is not dict or set(command) != {"operation_key", "sections"}
                or type(command["operation_key"]) is not str or not command["operation_key"].strip()
                or len(command["operation_key"]) > 100
                or type(command["sections"]) is not dict or not command["sections"]
                or set(command["sections"]) - set(EDITORS)):
            raise TaskError("private_member_command_invalid", "provide member settings and stable operation key")
        editors = {name: EDITORS[name](self.app, self.context) for name in command["sections"]}
        op_id = "private-member-settings:" + digest([operator.subject, self.context.key, command["operation_key"]])
        operation = OperationRef(op_id, "relationships.private-settings", self.context.scope,
                                 VersionRef(op_id, 1), op_id)
        store = self.app.configuration.store
        operations = OperationRepository(store)
        # Validate every original token before shared owner revisions advance.
        # Acquire the main runtime lock before the configuration store lock so
        # multi-section edits share the global runtime -> store lock order with
        # GroupEditor.configure() and grant-syncing owners.
        with self.app.runtime.transaction(), store.transaction():
            snapshots = {name: require(editor.status(operator)) for name, editor in editors.items()}
            require(self.app.tasks.check_generation())
            receipt = require(operations.reserve(operation, parameter_hash=digest([
                operator.principal, operator.subject, operator.binding_id, operator.binding_revision,
                self.context.role_binding, command["sections"]]), observed_at=self.app.now()))
            contact = command["sections"].get("contact")
            resume = (len(editors) == 1 and type(contact) is dict and set(contact) == {"resume_agreement"}
                      and type(contact["resume_agreement"]) is str and len(contact["resume_agreement"]) == 64)
            for name, data in command["sections"].items():
                if resume:
                    editors[name]._authorize(operator, "configuration.write")
                    continue
                allowed_section_keys = {"edit_token", "changes", "reset_to_inherit"} if name in (
                    "reply", "person", "person_learning", "contact") else {
                    "edit_token", "changes"}
                if (type(data) is not dict or not {"edit_token", "changes"} <= set(data)
                        or set(data) - allowed_section_keys
                        or type(data["edit_token"]) is not str or len(data["edit_token"]) != 64
                        or type(data["changes"]) is not dict
                        or (not data["changes"] and not data.get("reset_to_inherit"))
                        or ("reset_to_inherit" in data and (type(data["reset_to_inherit"]) is not list
                            or any(type(field) is not str for field in data["reset_to_inherit"])) )):
                    raise TaskError("private_member_command_invalid", "provide each section's edit token and explicit changes")
                if not receipt.replayed and data["edit_token"] != snapshots[name]["edit_token"]:
                    raise TaskError("configuration_revision_conflict", "configuration, inheritance, binding, or policy changed")
            if receipt.replayed and receipt.state is not OperationState.COMPLETED:
                raise TaskError("configuration_operation_incomplete", "original member settings result is unavailable")
            results = {}
            for name, data in command["sections"].items():
                editor = editors[name]
                section_key = op_id + ":" + name
                if resume:
                    if not receipt.replayed:
                        contact_pause.cancel(self.app.runtime, self.context, revision=data["resume_agreement"])
                    results[name] = {"replayed": receipt.replayed, "operation_id": op_id,
                                     "status": require(editor.status(operator))}
                elif receipt.replayed:
                    results[name] = {"replayed": True, "operation_id":
                        self._replayed_section_operation(name, editor, operator, section_key),
                        "status": require(editor.status(operator))}
                else:
                    latest = require(editor.status(operator))
                    results[name] = require(editor.configure(operator,
                        {**data, "edit_token": latest["edit_token"], "operation_key": section_key}))
            if not receipt.replayed:
                require(operations.transition(op_id, expected_state=OperationState.ACCEPTED,
                    next_state=OperationState.COMPLETED, observed_at=self.app.now()))
            status = require(self.status(operator))
        self.app.notify()
        return {"results": results, **status}
