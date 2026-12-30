"""Native tool operation ownership without a Companion reply generation task."""

from __future__ import annotations

import asyncio
from dataclasses import replace
from datetime import timedelta
import json
import logging
import re

from companion_v2.conversation.external_tools import (
    CORE_TOOL_KIND_PREFIX as PREFIX, ExternalToolInvocation, ExternalToolResponse, _SourceAccess, core_tool_kind,
)
from companion_v2.execution.models import (
    SideEffect, TaskError, TaskRegistration, TaskResult, TaskSpec, digest, encode, require, stamp,
)
from companion_v2.execution.runner import ExactTaskRunner
from companion_v2.execution.service import TaskSupervisor, outcome
from companion_v2.conversation.messages import source_from_document
from companion_v2.conversation.native_tool_media import publish_native_images, read_native_images
from companion_v2.conversation.media.generated import IMAGE_ACTIONS
from companion_v2.conversation.tool_failures import (
    failure_guidance,
    retry_disposition_for,
    sanitize_upstream_detail,
)
from companion_v2.sources.dependencies import link


logger = logging.getLogger(__name__)
_GENERIC_PROXY_CALL_IDS = frozenset({"astrbot_invoke_tool", "astrbot_tool_search"})


def _is_generic_tool_call_id(call_id, action: str) -> bool:
    """Return True when the provider reused a generic tool/proxy name as call_id."""
    if not isinstance(call_id, str):
        return False
    normalized = call_id.strip()
    if not normalized:
        return True
    if normalized in _GENERIC_PROXY_CALL_IDS or normalized == action:
        return True
    if normalized.startswith("companion_v2_"):
        return True
    expected_native = "companion_v2_" + re.sub(r"[^a-zA-Z0-9_]", "_", str(action or ""))
    if len(expected_native) > 64:
        expected_native = expected_native[:47] + "_" + digest(str(action or ""))[:16]
    return normalized == expected_native


def supports_native_external(action):
    return True


class CoreReplyToolExecutor:
    """Attach an exact operation worker to the existing supervisor generation."""

    def __init__(self, application):
        self.application, self.runtime = application, application.runtime
        self.external = getattr(application.tools, "external", None)
        self.providers = ({action: provider for action, provider in self.external.providers.items()
                           if supports_native_external(action)} if self.external is not None else {})
        self.registrations = tuple(TaskRegistration(replace(provider.descriptor.definition(),
            kind=core_tool_kind(provider.descriptor.tool.action), owner="astrbot.core-tool"), self.validate)
            for provider in self.providers.values())
        self.kinds = {provider.descriptor.tool.action: registration.definition.kind
                      for provider, registration in zip(self.providers.values(), self.registrations)}
        self.tasks = self.runner = None
        self._sessions = {}
        self._closed = False

    def _attach(self):
        self.application.require_running()
        if not self.registrations:
            raise TaskError("core_external_unavailable", "no native external tool owner is installed")
        if self.tasks is None:
            original = self.application.tasks
            self.tasks = TaskSupervisor(self.runtime, self.registrations, limits=original.limits, now=original.now)
            self.tasks.bind_worker_lifecycle(original.worker_lifecycle) if original.worker_lifecycle is not None else None
            require(self.tasks.attach(expected_generation=original.generation))
            self.runner = ExactTaskRunner(self.tasks, frozenset(self.kinds.values()), self._invoke)

    def _key(self, identifier):
        return PREFIX + identifier

    def _row(self, identifier):
        row = self.runtime.read_one("SELECT value FROM runtime_metadata WHERE key = ?", (self._key(identifier),))
        if row is None:
            raise TaskError("core_tool_invocation_missing", "the original native operation is unavailable")
        return json.loads(row["value"])

    def _save(self, row):
        with self.runtime.transaction() as connection:
            connection.execute("INSERT INTO runtime_metadata (key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value", (self._key(row["invocation_id"]), encode(row)))

    def _existing(self, session, call_id, action, arguments, *, external=False):
        canonical_args = encode(arguments)
        if _is_generic_tool_call_id(call_id, action):
            existing = self.runtime.read_one(
                """SELECT value FROM runtime_metadata WHERE key LIKE ?
                AND json_extract(value, '$.origin_key') = ?
                AND json_extract(value, '$.turn_id') = ?
                AND json_extract(value, '$.call_id') = ?
                AND json_extract(value, '$.action') = ?
                AND json_extract(value, '$.arguments_json') = ?
                LIMIT 1""",
                (PREFIX + "%", session.context.key, session.turn_id, call_id, action, canonical_args),
            )
            if existing is not None:
                row = json.loads(existing["value"])
                return row["invocation_id"], row
            prior_count_row = self.runtime.read_one(
                """SELECT COUNT(*) AS n FROM runtime_metadata WHERE key LIKE ?
                AND json_extract(value, '$.origin_key') = ?
                AND json_extract(value, '$.turn_id') = ?
                AND json_extract(value, '$.call_id') = ?""",
                (PREFIX + "%", session.context.key, session.turn_id, call_id),
            )
            seq = int(prior_count_row["n"]) if prior_count_row is not None and prior_count_row["n"] is not None else 0
            args_digest = digest([action, canonical_args])
            identifier = "native-tool-" + digest([session.turn_id, call_id, seq, action, args_digest])
            saved = self.runtime.read_one("SELECT value FROM runtime_metadata WHERE key = ?", (self._key(identifier),))
            if saved is not None:
                row = json.loads(saved["value"])
                if (row["origin_key"], row["action"], row["arguments_json"]) != (session.context.key, action, canonical_args):
                    raise TaskError("tool_call_conflict", "a native call ID cannot change its original arguments")
                return identifier, row
        else:
            identifier = "native-tool-" + digest([session.turn_id, call_id])
            saved = self.runtime.read_one("SELECT value FROM runtime_metadata WHERE key = ?", (self._key(identifier),))
            if saved is not None:
                row = json.loads(saved["value"])
                if (row["origin_key"], row["action"], row["arguments_json"]) != (session.context.key, action, canonical_args):
                    raise TaskError("tool_call_conflict", "a native call ID cannot change its original arguments")
                return identifier, row
        if external:
            return identifier, None
        unresolved = self.runtime.read_one("""SELECT value FROM runtime_metadata WHERE key LIKE ?
            AND json_extract(value, '$.origin_key') = ? AND json_extract(value, '$.action') = ?
            AND json_extract(value, '$.arguments_json') = ?
            AND json_extract(value, '$.state') IN ('queued', 'running', 'unknown') LIMIT 1""",
            (PREFIX + "%", session.context.key, action, canonical_args))
        if unresolved is not None:
            raise TaskError("external_effect_unresolved", "resolve the original unknown operation before repeating it")
        return identifier, None

    def local(self, session, call_id, action, arguments, command):
        """Keep a SQLite owner's command and native result in one transaction."""
        with self.runtime.transaction():
            identifier, prior = self._existing(session, call_id, action, arguments)
            if prior is not None:
                if prior["state"] not in ("succeeded", "failed"):
                    return {"state": "unknown", "effect": "unknown", "invocation_id": identifier}
                return {**prior["result"], "replayed": True}
            result = command(identifier)
            self._save({"invocation_id": identifier, "origin_key": session.context.key, "turn_id": session.turn_id,
                "call_id": call_id, "action": action, "arguments_json": encode(arguments),
                "state": result["state"], "effect": result.get("effect", "none"), "result": result})
            return result

    async def local_async(self, session, call_id, action, arguments, command, *, effectful=False):
        _, result = await self.local_async_operation(
            session, call_id, action, arguments, lambda _: command(), effectful=effectful,
        )
        return result

    async def local_async_operation(self, session, call_id, action, arguments, command, *, effectful=False):
        """Keep the provider call ID for dispatch and a distinct ID for the owner's records."""
        ephemeral_read_only = (not effectful) and (not getattr(session, "_persist_group_dir", True))
        if ephemeral_read_only:
            canonical_args = encode(arguments)
            mem = session.state.setdefault("_ephemeral_tool_invocations", {})
            key = (call_id, action, canonical_args)
            prior = mem.get(key)
            if prior is not None:
                if prior["state"] in ("succeeded", "failed"):
                    return prior, {**prior["result"], "replayed": True}
                return prior, {"state": "unknown", "effect": prior["effect"], "invocation_id": prior["invocation_id"]}
            identifier = "native-tool-" + digest([session.turn_id, call_id, len(mem), action, canonical_args])
            owner_call_id = identifier if _is_generic_tool_call_id(call_id, action) else call_id
            row = {"invocation_id": identifier, "origin_key": session.context.key, "turn_id": session.turn_id,
                "call_id": call_id, "owner_call_id": owner_call_id, "action": action,
                "arguments_json": canonical_args, "state": "running", "effect": "none", "result": None}
            mem[key] = row
            try:
                result = await command(owner_call_id)
                row.update(state=result["state"], effect=result["effect"], result=result)
                return row, result
            except BaseException:
                row.update(state="unknown")
                raise
        with self.runtime.transaction():
            identifier, prior = self._existing(session, call_id, action, arguments)
            if prior is not None:
                # Older offers and authoring subcalls used the original provider ID.
                if prior["state"] in ("succeeded", "failed"):
                    return prior, {**prior["result"], "replayed": True}
                return prior, {"state": "unknown", "effect": prior["effect"], "invocation_id": identifier}
            owner_call_id = identifier if _is_generic_tool_call_id(call_id, action) else call_id
            row = {"invocation_id": identifier, "origin_key": session.context.key, "turn_id": session.turn_id,
                "call_id": call_id, "owner_call_id": owner_call_id, "action": action,
                "arguments_json": encode(arguments), "state": "running",
                "effect": "unknown" if effectful else "none", "result": None}
            self._save(row)
        try:
            result = await command(owner_call_id)
            row.update(state=result["state"], effect=result["effect"], result=result)
            self._save(row)
            return row, result
        except BaseException:
            row.update(state="unknown")
            self._save(row)
            raise

    @outcome
    def validate(self, spec, at):
        self.application.require_running()
        row = self._row(spec.request_ref)
        provider = self.providers.get(row["action"])
        if (provider is None or row["provider_json"] != encode(provider.descriptor)
                or row["origin_key"] != spec.context.key or row["task_id"] != spec.task_id
                or self.kinds[row["action"]] != spec.kind):
            raise TaskError("core_tool_invocation_changed", "the native operation changed its original owner or context")
        self.external.admit(provider.descriptor, spec.context, at)
        return True

    def _turn_image_policy(self, session):
        from companion_v2.conversation.media.output_settings import (
            DEFAULT_MAX_CALLS_PER_TURN,
            effective_settings,
        )
        try:
            settings = effective_settings(self.runtime, session.context)
            limit = settings.get("max_calls_per_turn", DEFAULT_MAX_CALLS_PER_TURN)
            delivery_mode = str(settings.get("image_delivery_mode") or "auto_send").strip()
        except Exception:
            limit = DEFAULT_MAX_CALLS_PER_TURN
            delivery_mode = "auto_send"
        resolved_limit = limit if type(limit) is int else DEFAULT_MAX_CALLS_PER_TURN
        return resolved_limit, delivery_mode

    def _turn_image_limit(self, session):
        limit, _delivery_mode = self._turn_image_policy(session)
        return limit

    @staticmethod
    def _submitted_review_image_count(session) -> int:
        state = getattr(session, "state", None)
        if not isinstance(state, dict):
            return 0
        delivered_artifacts: set[str] = set()
        delivery = state.get("_generated_image_delivery")
        if isinstance(delivery, dict):
            delivered_artifacts.update(str(a) for a in (delivery.get("returned_artifacts") or ()) if a)
            delivered_artifacts.update(str(a) for a in (delivery.get("published_artifacts") or ()) if a)
            cached = delivery.get("cached") or {}
            cached_artifacts = delivery.get("cached_artifacts") or {}
            for locators, status in cached.items():
                if status in {"returned", "ambiguous_ack"}:
                    artifact = cached_artifacts.get(locators)
                    if artifact:
                        delivered_artifacts.add(str(artifact))
        review_ledger = state.get("_generated_image_review_ledger")
        if isinstance(review_ledger, dict):
            delivered_artifacts.update(
                str(a) for a in (review_ledger.get("submitted_artifacts") or ()) if a
            )
        # Map delivered artifacts back to unique generating call keys so a single multi-image
        # call never grants more than 1 call credit against ``used`` (which counts tool calls).
        artifact_to_call = {}
        for source_map in (delivery, review_ledger):
            if isinstance(source_map, dict):
                for offer_key, offer_arts in (source_map.get("offers") or {}).items():
                    for art in offer_arts or ():
                        if art:
                            artifact_to_call[str(art)] = offer_key
        submitted_call_units = set()
        for art_id in delivered_artifacts:
            submitted_call_units.add(artifact_to_call.get(art_id, ("artifact", art_id)))
        ledger_generated = 0
        ledger = state.get("_turn_delivery_ledger")
        entries = getattr(ledger, "entries", None)
        if isinstance(entries, (list, tuple)):
            ledger_generated = sum(
                1
                for item in entries
                if getattr(item, "confirmed", False)
                and getattr(item, "is_current_session", False)
                and getattr(item, "has_generated_image", False)
            )
        return max(len(submitted_call_units), ledger_generated)

    def _enforce_turn_image_limit(self, session, limit, *, delivery_mode: str = "auto_send"):
        has_turn_cap = type(limit) is int and limit >= 0
        if not has_turn_cap and delivery_mode != "model_review":
            return
        placeholders = ",".join("?" for _ in IMAGE_ACTIONS)
        row = self.runtime.read_one(
            f"""SELECT COUNT(*) AS n
            FROM runtime_metadata
            WHERE key LIKE ?
              AND json_extract(value, '$.origin_key') = ?
              AND json_extract(value, '$.turn_id') = ?
              AND json_extract(value, '$.action') IN ({placeholders})
              AND json_extract(value, '$.state') IN ('queued', 'running', 'succeeded', 'unknown')""",
            (PREFIX + "%", session.context.key, session.turn_id, *IMAGE_ACTIONS),
        )
        used = int(row["n"]) if row is not None and row["n"] is not None else 0
        if has_turn_cap and used >= limit:
            raise TaskError(
                "image_turn_limit_reached",
                f"this turn has already reached the image generation limit ({limit})",
            )
        if delivery_mode == "model_review":
            from .core_reply_image_prompt import MODEL_REVIEW_MAX_REDRAWS_PER_TURN
            unsubmitted = max(0, used - self._submitted_review_image_count(session))
            if unsubmitted >= 1 + MODEL_REVIEW_MAX_REDRAWS_PER_TURN:
                raise TaskError(
                    "image_turn_limit_reached",
                    f"this turn has already reached the model_review redraw limit ({MODEL_REVIEW_MAX_REDRAWS_PER_TURN})",
                )

    async def execute(self, session, call_id, action, arguments):
        if self._closed:
            raise TaskError("core_tool_owner_closed", "native tool ownership has closed")
        self._attach()
        provider = self.providers.get(action)
        if provider is None:
            raise TaskError("core_external_unavailable", "this action requires an unavailable native adapter")
        if action in IMAGE_ACTIONS:
            turn_image_limit, delivery_mode = self._turn_image_policy(session)
        else:
            turn_image_limit, delivery_mode = None, "auto_send"
        with self.runtime.transaction():
            self.external.admit(provider.descriptor, session.context, self.tasks.now())
            identifier, prior = self._existing(session, call_id, action, arguments, external=True)
            if prior is not None:
                return self._snapshot(prior, session.context)
            prior = self.external.repeated_failure(session.context, action, encode(arguments), session.turn_id)
            if prior is not None:
                return prior
            now = self.tasks.now()
            if action in IMAGE_ACTIONS:
                self._enforce_turn_image_limit(session, turn_image_limit, delivery_mode=delivery_mode)
                self.application.messages.image_quota.admit_native(session.context, now)
            deadline = now + timedelta(seconds=provider.descriptor.timeout_seconds)
            row = {"invocation_id": identifier, "origin_key": session.context.key, "turn_id": session.turn_id,
                "context_json": encode(session.context),
                "call_id": call_id, "action": action, "arguments_json": encode(arguments),
                "provider_json": encode(provider.descriptor), "task_id": identifier,
                "state": "queued", "effect": "none", "result": None}
            self._save(row)
            require(self.tasks.submit(TaskSpec(identifier, session.context, self.kinds[action], identifier,
                                               identifier, now, deadline)))
            self._sessions[identifier] = session
        try:
            run_result = require(await self.runner.run(session.context, identifier)).task
            row = self._row(identifier)
            if run_result.state in ("created", "retry_scheduled"):
                require(self.tasks.cancel(session.context, identifier, expected_revision=run_result.revision))
                effect = "not_committed" if provider.descriptor.side_effect is not SideEffect.NONE else "none"
                row.update(state="failed", effect=effect,
                           result={"state": "failed", "effect": effect, "invocation_id": identifier,
                                   "code": "core_tool_capacity_unavailable", "retry_disposition": "stop"})
                self._save(row)
            elif row["state"] in ("queued", "running"):
                row.update(state="unknown", effect="unknown" if provider.descriptor.side_effect is not SideEffect.NONE else "none")
                self._save(row)
            return self._snapshot(self._row(identifier), session.context)
        except BaseException:
            row = self._row(identifier)
            if row["state"] in ("queued", "running"):
                row.update(state="unknown", effect="unknown" if provider.descriptor.side_effect is not SideEffect.NONE else "none")
                self._save(row)
            raise
        finally:
            self._sessions.pop(identifier, None)

    async def _invoke(self, run):
        row = self._row(run.task.spec.request_ref)
        provider = self.providers[row["action"]]
        session = self._sessions.get(row["invocation_id"])
        if session is None or row["state"] != "queued":
            raise TaskError("core_tool_dispatch_closed", "the original native tool call cannot be dispatched again")
        run.validate()
        effectful = provider.descriptor.side_effect is not SideEffect.NONE
        if effectful:
            run.begin_effect()
        row.update(state="running", effect="unknown" if effectful else "none")
        self._save(row)

        def before_dispatch():
            session.assert_current()
            run.validate()
            self.external.admit(provider.descriptor, run.task.spec.context, self.tasks.now())

        try:
            descriptor = self.external.resolve(provider.descriptor)
            invocation = ExternalToolInvocation(row["invocation_id"], session.turn_id, row["call_id"],
                run.task.spec.context, descriptor, row["arguments_json"], run.task.spec.deadline_at, before_dispatch,
                task_run=run)
            response = await provider.invoke(invocation)
            self._accept(row, invocation, response)
        except asyncio.CancelledError:
            row.update(state="unknown", effect="unknown" if effectful else "none")
            self._save(row)
            raise
        except Exception as error:
            native_code = getattr(error, "code", None)
            code = (native_code if isinstance(native_code, str)
                    and re.fullmatch(r"[a-z][a-z0-9_]{0,95}", native_code)
                    else "core_tool_provider_unavailable")
            logger.warning("[CompanionV2] 原生工具调用未取得可确认结果 action=%s code=%s error_type=%s",
                           row["action"], code, type(error).__name__)
            row.update(state="unknown", effect="unknown" if effectful else "none")
            row["result"] = {"state": "unknown", "effect": row["effect"],
                             "invocation_id": row["invocation_id"], "code": code,
                             "retry_disposition": "external_effect_unknown"}
            self._save(row)
        current = self._row(row["invocation_id"])
        result = current.get("result") or {}
        return TaskResult("uncertain" if current["state"] == "unknown" else current["state"], current["effect"],
            result_ref=current["invocation_id"] if current["state"] == "succeeded" else None,
            operation_id=result.get("operation_id"), receipt_ref=result.get("receipt_ref"),
            retry_disposition=result.get("retry_disposition") or
                retry_disposition_for(result.get("code"), current["state"]))

    def _accept(self, row, invocation, response):
        if (not isinstance(response, ExternalToolResponse) or
                (response.invocation_id, response.origin_key, response.arguments_hash, response.binding) !=
                (invocation.invocation_id, invocation.context.key, invocation.arguments_hash, invocation.descriptor.binding)):
            raise TaskError("external_receipt_mismatch", "the native receipt differs from its original operation")
        effectful = invocation.descriptor.side_effect is not SideEffect.NONE
        expected = {"succeeded": "committed", "failed": "not_committed", "unknown": "unknown"}[response.state] if effectful else "none"
        if response.effect != expected:
            raise TaskError("external_receipt_mismatch", "the native outcome does not match this adapter's effect contract")
        source = response.source
        if source is not None and (source.reference.owner != invocation.descriptor.source_owner
                or source.audience != invocation.context.audience or source.reference.scope != invocation.context.scope
                or source.content_hash != digest(source.payload)):
            raise TaskError("external_source_scope_mismatch", "the native original must retain its owner and audience")
        with self.runtime.transaction():
            if source is not None:
                for reference in response.dependencies:
                    if reference.scope != invocation.context.scope:
                        raise TaskError("external_source_scope_mismatch", "native dependencies crossed the original scope")
                    for recipient in invocation.context.audience.recipients:
                        require(self.application.messages.sources.validate_reference_for_audience(
                            reference, recipient=recipient, observed_at=self.tasks.now()))
                require(self.application.messages.sources.publish(source, observed_at=self.tasks.now()))
                link(self.runtime, source.reference, response.dependencies, self.tasks.now())
            images = publish_native_images(self.application.messages, invocation.context, source.reference,
                invocation.descriptor.tool.action, response.images, at=self.tasks.now()) if response.images else []
            code = response.error_code
            if code is None and response.state != "succeeded":
                code = "external_not_started" if response.state == "failed" else "external_result_unknown"
            retry_disposition = response.retry_disposition or retry_disposition_for(code, response.state)
            result_doc = {
                "state": response.state, "effect": response.effect, "invocation_id": invocation.invocation_id,
                "operation_id": response.operation_id, "receipt_ref": response.receipt_ref,
                "code": code, "retry_disposition": retry_disposition,
            }
            if response.state == "failed":
                upstream_detail = sanitize_upstream_detail(getattr(response, "error_detail", None))
                if upstream_detail:
                    result_doc["upstream_detail"] = upstream_detail
            row.update(state=response.state, effect=response.effect,
                result=result_doc,
                source=json.loads(encode(source.reference)) if source is not None else None,
                source_hash=digest(source) if source is not None else None, images=images)
            self._save(row)

    def _snapshot(self, row, context):
        provider = self.providers[row["action"]]
        self.external.admit(provider.descriptor, context, self.tasks.now())
        result = dict(row.get("result") or {"state": "unknown", "effect": row["effect"], "invocation_id": row["invocation_id"]})
        if result.get("state") != "succeeded":
            if not result.get("code"):
                result["code"] = ("external_not_started" if result.get("state") == "failed"
                                  else "external_result_unknown")
            if result.get("retry_disposition") is None:
                result["retry_disposition"] = retry_disposition_for(result.get("code"), result["state"])
            upstream_detail = (
                sanitize_upstream_detail(result.get("upstream_detail"))
                if result.get("state") == "failed"
                else ""
            )
            if upstream_detail:
                result["upstream_detail"] = upstream_detail
            else:
                result.pop("upstream_detail", None)
            result.update(
                failure_guidance(
                    result.get("code"),
                    result["state"],
                    action=row["action"],
                    upstream_detail=upstream_detail,
                )
            )
        if row["state"] == "succeeded":
            task = require(self.tasks.read(context, row["task_id"]))
            task_row = self.runtime.read_one("SELECT record_json FROM execution_tasks WHERE task_id = ?",
                                             (row["task_id"],))
            task_data = json.loads(task_row["record_json"]) if task_row is not None else {}
            if (task.state, task.effect, task.operation_id, task.result_ref, task_data.get("receipt_ref")) != (
                    "succeeded", row["effect"], result.get("operation_id"), row["invocation_id"],
                    result.get("receipt_ref")):
                raise TaskError("core_tool_result_unresolved", "the original task has not accepted its result")
            if (result.get("state"), result.get("effect"), result.get("invocation_id")) != (
                    row["state"], row["effect"], row["invocation_id"]):
                raise TaskError("core_tool_result_unresolved", "the native receipt no longer matches its operation")
            try:
                reference = source_from_document(row["source"])
                source = require(self.application.messages.sources.read(reference, resolved=context.actor,
                    capability=provider.descriptor.binding.capability, observed_at=self.tasks.now(),
                    authorizer=_SourceAccess(self.external, provider.descriptor, context)))
                if digest(source) != row["source_hash"]:
                    raise TaskError("core_tool_result_changed", "the original native source has changed")
                images = read_native_images(self.application.messages, context, reference, row["action"], row.get("images", []),
                    capability=provider.descriptor.binding.capability,
                    authorizer=_SourceAccess(self.external, provider.descriptor, context), at=self.tasks.now())
            except TaskError as error:
                return {**result, "material_state": "unavailable", "code": result.get("code") or error.code}
            clean = {key: value for key, value in result.items()
                     if not (key in ("code", "retry_disposition") and value is None)}
            clean["ok"] = True
            clean["payload"] = source.payload
            clean["_images"] = images
            if row["action"] in IMAGE_ACTIONS:
                artifact_ids = []
                try:
                    parsed_payload = json.loads(source.payload) if isinstance(source.payload, str) else source.payload
                    if isinstance(parsed_payload, dict):
                        native_doc = parsed_payload.get("native")
                        if isinstance(native_doc, dict) and isinstance(native_doc.get("artifacts"), list):
                            artifact_ids = [
                                item["artifact_id"]
                                for item in native_doc["artifacts"]
                                if isinstance(item, dict) and isinstance(item.get("artifact_id"), str) and item["artifact_id"]
                            ]
                except (TypeError, ValueError):
                    artifact_ids = []
                image_count = len(images) or len(artifact_ids)
                clean["image_count"] = image_count
                if artifact_ids:
                    clean["artifact_ids"] = artifact_ids
                clean["status_summary"] = (
                    f"图片生成成功（共 {image_count} 张）。请勿重复调用生图工具。"
                    "若未自动投递且图片符合用户请求，请使用 send_message_to_user 发送工具返回的缓存原件；"
                    "若已自动投递或无法发送，请结合回执自然回复用户。"
                )
            return clean
        return result

    async def close(self):
        self._closed = True
        if self.runner is not None:
            await self.runner.close()


def executor_for(application):
    executor = getattr(application, "_core_reply_tool_executor", None)
    if executor is None:
        executor = CoreReplyToolExecutor(application)
        application._core_reply_tool_executor = executor
    return executor
