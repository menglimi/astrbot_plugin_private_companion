"""Background self-review runs that propose reviewable guidance for one role.

A run inspects only the role's own observable behaviour inside one exact private
conversation -- confirmed replies and completed life/journal receipts -- and asks
the original role model what it might do differently. The output is a candidate:
it lands in `role_self_review_items` as `pending` and changes nothing until an
authenticated operator accepts an individual item. Accepted guidance always
carries a short expiry and is rechecked against its original evidence before it
may be injected into a later reply.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta
import json
import logging

from companion_v2.conversation.foreground import (BackgroundPromptTrigger, PromptMaterial, PromptRequest,
    SealedForegroundContext)
from companion_v2.execution.models import (Lane, ProviderBinding, SideEffect, TaskDefinition, TaskError,
    TaskRegistration, TaskResult, TaskSpec, digest, encode, require, stamp)
from companion_v2.execution.runner import ExactTaskRunner
from companion_v2.execution.service import outcome
from companion_v2.expression import feedback as expression_feedback
from companion_v2.foundation.refs import OperationRef, ScopeKind, VersionRef
from companion_v2.memory.activity_receipts import RoleReceiptReader
from companion_v2.model_gateway.failures import (
    ConfigErrorBackoff,
    is_permanent_model_config_error,
    routing_change_signature,
)
from companion_v2.model_gateway.models import ModelTaskProfile

logger = logging.getLogger(__name__)
from companion_v2.storage.models import OperationState
from companion_v2.storage.repositories import OperationRepository

from . import self_review
from .self_review_evidence import SelfReviewEvidenceCatalog, evidence_handles, window_document

KIND = "role.self_review"
OWNER = "role.self_review"
# The host selects the prompt output format; every owner that builds a
# PromptRequest must use a format registered by that boundary.
OUTPUT_FORMAT = "role_self_review"
CURSOR_PREFIX = "role.self_review.cursor.v1:"
# The status view may only report states the dashboard already labels. A restart
# keeps the cursor but loses the in-memory report, so a settled window has to be
# described as `succeeded` ("最近一次已产出") and never as `not_run`.
SETTLED_STATE = "succeeded"
# The newest non-success outcome is kept on disk together with its stable code:
# after a restart the dashboard can still say why the daily review is not moving.
OUTCOME_PREFIX = "role.self_review.outcome.v1:"
AUTO_APPLY_KINDS = frozenset({"try_next_time", "keep"})
AUTO_ACTOR = "system:self-review"
# This switch is role-scoped through the persisted runtime profile.  Off means no
# new review run and no accepted guidance is injected; history stays readable.
ENABLED_KEY = "role.self_review.enabled.v1"
MIN_EVIDENCE = 2
# A deterministic output-contract failure will not fix itself by asking again a
# few minutes later: the same model with the same prompt returns the same shape.
# Back off for hours instead of burning a full request every five minutes.
OUTPUT_FAILURE_RETRY_SECONDS = 6 * 3600
CONFIG_FAILURE_RETRY_SECONDS = 3600
TRANSIENT_FAILURE_RETRY_SECONDS = 5 * 60
SELF_REVIEW_BUDGET_SECONDS = 180
SELF_REVIEW_MAX_BUDGET_SECONDS = 600
SELF_REVIEW_MARGIN_SECONDS = 30
SELF_REVIEW_PROVIDER_TIMEOUT_SECONDS = SELF_REVIEW_BUDGET_SECONDS - SELF_REVIEW_MARGIN_SECONDS


def retry_delay(code):
    """Seconds to wait before retrying one failed self-review run."""
    if code in {"self_review_output_invalid", "self_review_material_changed"}:
        return OUTPUT_FAILURE_RETRY_SECONDS
    if is_permanent_model_config_error(code):
        return CONFIG_FAILURE_RETRY_SECONDS
    return TRANSIENT_FAILURE_RETRY_SECONDS


def failure_code(value):
    """Stable diagnostic code for a failed run: an error or a stored reason."""
    code = getattr(value, "code", value)
    return code if type(code) is str and code else "self_review_failed"


TERMINAL_AVAILABLE = frozenset({"self_review_private_audience_required"})
PROMPT = (
    "只依据提供的证据，复盘最近一天这段私聊中有记录的角色工作、产出与回复：检查完成回执与送达回复是否支持结论、是否回应请求、表达不确定性、遵守来源和授权、是否把计划或提案说成完成，并回味相处时的语气温度、共情分寸与接话呼吸感（如哪里说得太生硬啰嗦、哪处贴心默契值得保持）。材料只覆盖本窗口留痕部分，不代表全天情况；不评价用户或第三方，不贴人格标签，不以一次失误推断长期问题，也不以材料缺失断言事情未发生。证据有限时减少建议或使用 no_change；每条指导从 evidence[].handle 中原样复制证据标识，next_action 具体、短而可执行（像角色私下对下次相处分寸的留心），expires_at 用带时区的短期 ISO 8601。输出仅是待审候选，不表示已修改提示、配置或记忆。"
)


def self_review_profile(provider, *, max_output_tokens=2048,
                        timeout_seconds=SELF_REVIEW_PROVIDER_TIMEOUT_SECONDS,
                        reasoning_policy="off"):
    return ModelTaskProfile(KIND, Lane.BACKGROUND, provider,
        "依据角色自己的近期行为证据，提出待审阅的自我复盘指导候选。",
        max_output_tokens=max_output_tokens, timeout_seconds=timeout_seconds,
        reasoning_policy=reasoning_policy)


def parse_output(raw, *, allowed_evidence, now, allowed_signal_ids=None):
    """Bridge the candidate contract onto this service's error vocabulary."""
    try:
        return self_review.parse_output(
            raw, allowed_evidence=allowed_evidence, now=now,
            allowed_signal_ids=allowed_signal_ids,
        )
    except ValueError as error:
        subcode = str(error) or "invalid_output"
        logger.warning("[CompanionV2] 自我复盘契约校验失败 code=self_review_output_invalid subcode=%s", subcode)
        raise TaskError("self_review_output_invalid", subcode) from error


class SelfReviewService:
    page_size = 16
    scan_seconds = 86400
    empty_retry_seconds = 3600
    minimum_evidence = 1

    def __init__(self, runtime, *, window_hours=24):
        self.runtime = runtime
        self.operations = OperationRepository(runtime)
        self.window_hours = window_hours
        self.pending, self.committed, self.workers, self.results = {}, set(), {}, {}
        self.next_checks = {}
        self._config_backoff = ConfigErrorBackoff(base_seconds=300, max_seconds=3600, log_interval_seconds=3600)
        self.cursor = 0
        self.closed = False
        self.registrations = (TaskRegistration(TaskDefinition(KIND, OWNER, "role.self_review.read",
            Lane.BACKGROUND, side_effect=SideEffect.LOCAL, binding=ProviderBinding(OWNER, "local", "1", "review-1"),
            timeout_seconds=SELF_REVIEW_MAX_BUDGET_SECONDS, max_attempts=1, concurrency=1), self.validate),)

    def attach(self, app):
        self.app, self.tasks, self.gateway = app, app.tasks, app.gateway
        if app.role_self_review_evidence is None:
            raise TaskError("self_review_owner_unavailable", "the conversation owner is not attached")
        self.evidence = app.role_self_review_evidence
        self.runner = ExactTaskRunner(self.tasks, frozenset({KIND}), self.generate,
                                      waiting=app.background_waiting)

    @staticmethod
    def identifier(context, request_key):
        return "self-review:" + digest([context.scope, context.role_binding.role, request_key])

    def _bound(self, context, instruction):
        bound = self.app.state_maintenance.bindings.get(context.key)
        if bound is None or bound[:2] != (context, instruction):
            raise TaskError("self_review_binding_changed", "the original private role is no longer bound")
        return bound[2]

    async def guard(self, context, instruction):
        check = self._bound(context, instruction)
        if check is not None:
            await check(context.scope, context.role_binding, instruction)

    def enabled(self):
        """Role-level switch; default on and fails closed only on corrupt data."""
        row = self.runtime.read_one("SELECT value FROM runtime_metadata WHERE key = ?", (ENABLED_KEY,))
        if row is None:
            return True
        try:
            value = json.loads(row["value"])
            return value is not False
        except (TypeError, ValueError):
            return False

    def _invalidate_pin_cache(self, context_key=None):
        """Evict Layer-2 self_review pins in memory and persisted SQLite metadata."""
        pin_cache = getattr(self.app, "_daily_pin_cache", None)
        invalidate = getattr(pin_cache, "invalidate", None)
        if callable(invalidate):
            try:
                invalidate(role_key=context_key, section="self_review")
            except TypeError:
                invalidate(role_key=context_key)
            return
        host_invalidate = getattr(self.app, "invalidate_daily_pin_cache", None)
        if callable(host_invalidate):
            try:
                host_invalidate(context_key=context_key, section="self_review")
            except TypeError:
                host_invalidate(context_key=context_key)
            return
        self._delete_persisted_pin_rows(role_key=context_key, section="self_review")

    def _delete_persisted_pin_rows(self, *, role_key=None, section="self_review"):
        if self.runtime is None or not callable(getattr(self.runtime, "transaction", None)):
            return
        prefixes = ("daily_pin_snapshot:v1:", "daily_pin.v1:")
        with self.runtime.transaction() as connection:
            for prefix in prefixes:
                rows = connection.execute(
                    "SELECT key, value FROM runtime_metadata WHERE key GLOB ?",
                    (prefix + "*",),
                ).fetchall()
                for row in rows:
                    row_key = row["key"] if hasattr(row, "keys") else row[0]
                    raw_val = row["value"] if hasattr(row, "keys") else row[1]
                    try:
                        doc = json.loads(raw_val) if isinstance(raw_val, str) else None
                    except (TypeError, ValueError):
                        doc = None
                    if not isinstance(doc, dict):
                        continue
                    rk = str(doc.get("role_key") or "")
                    sec = str(doc.get("section") or "")
                    if (role_key is None or rk == role_key) and (section is None or sec == section):
                        connection.execute("DELETE FROM runtime_metadata WHERE key = ?", (row_key,))

    @outcome
    def set_enabled(self, *, enabled):
        if type(enabled) is not bool:
            raise TaskError("self_review_command_invalid", "enabled must be a boolean")
        with self.runtime.transaction() as connection:
            connection.execute("""INSERT INTO runtime_metadata(key, value) VALUES (?, ?)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value""",
                (ENABLED_KEY, json.dumps(bool(enabled))))
        self.app.notify()
        return {"enabled": bool(enabled)}

    def prepare(self, context, instruction, at):
        self.app.require_running()
        if not self.enabled():
            raise TaskError("self_review_disabled", "self-review is disabled for this role")
        self._bound(context, instruction)
        window = self.evidence.collect(context, at)
        if len(window.evidence) < MIN_EVIDENCE:
            return None
        return {"context": context, "instruction": instruction, "at": at,
                "window": window, "material_hash": window.material_hash,
                "catalogue": self.evidence.catalogue(window),
                "window_document": window_document(window)}

    @outcome
    def validate(self, spec, at):
        self.app.require_running()
        job = self.pending.get(spec.task_id)
        if job is None or job["context"] != spec.context or job["request_key"] != spec.request_ref:
            raise TaskError("self_review_job_unavailable", "original self-review inputs are unavailable")
        self._bound(spec.context, job["instruction"])
        window = self.evidence.collect(spec.context, at)
        if window.material_hash != job["material_hash"]:
            raise TaskError("self_review_material_changed", "reviewed behaviour changed or was withdrawn")
        return True

    def _task_budget_seconds(self, context, at) -> int:
        configured_timeout = SELF_REVIEW_PROVIDER_TIMEOUT_SECONDS
        router = getattr(self.gateway, "router", None)
        if router is not None and KIND in getattr(router, "profiles", {}):
            try:
                config_svc = getattr(router, "configuration", None)
                if config_svc is not None:
                    from companion_v2.configuration.models import ConfigTarget
                    snapshot = config_svc.read(
                        context.actor,
                        target=ConfigTarget.for_window(context.scope, context.role_binding.role),
                        group_id="model." + KIND,
                        observed_at=at,
                    ).unwrap()
                    timeout_field = snapshot.fields.get("model." + KIND + ".timeout_seconds")
                    raw_timeout = timeout_field.value if timeout_field is not None else None
                    if type(raw_timeout) is int and raw_timeout > 0:
                        configured_timeout = raw_timeout
            except Exception:
                pass
        return min(
            SELF_REVIEW_MAX_BUDGET_SECONDS,
            max(SELF_REVIEW_BUDGET_SECONDS, int(configured_timeout) + SELF_REVIEW_MARGIN_SECONDS),
        )

    async def run(self, context, instruction, *, prepared_job=None):
        if self.closed:
            raise TaskError("self_review_closed", "self-review worker is stopped")
        if KIND not in self.gateway.router.profiles:
            raise TaskError("model_task_unregistered", "self-review needs its background profile")
        await self.guard(context, instruction)
        job = prepared_job if prepared_job is not None else await asyncio.to_thread(
            self.prepare, context, instruction, self.tasks.now()
        )
        if job is None:
            return {"state": "no_reviewable_window"}
        request_key = digest([job["material_hash"], job["window_document"]])
        identifier = self.identifier(context, request_key)

        def _reserve_task_sync():
            if self.operations.get(identifier).is_success:
                return False
            budget_seconds = self._task_budget_seconds(context, job["at"])
            with self.runtime.transaction():
                reservation = require(self.operations.reserve(OperationRef(identifier, OWNER, context.scope,
                    VersionRef(identifier, 1), identifier),
                    parameter_hash=digest([context.key, request_key]), observed_at=job["at"]))
                if reservation.replayed:
                    return False
                self.pending[identifier] = {**job, "request_key": request_key}
                try:
                    require(self.tasks.submit(TaskSpec(identifier, context, KIND, request_key, identifier,
                        job["at"], job["at"] + timedelta(seconds=budget_seconds))))
                except BaseException:
                    self.pending.pop(identifier, None)
                    raise
            return True

        reserved = await asyncio.to_thread(_reserve_task_sync)
        if not reserved:
            return {"state": "already_attempted", "task_id": identifier}
        try:
            result = require(await self.runner.run(context, identifier))
            state = result.task.state
            # Prefer the runner's specific owner failure code (e.g.
            # ``self_review_output_invalid``) over the supervisor's generic stop
            # reason (``worker_error``) so deterministic output failures activate
            # the 6-hour backoff instead of hot-looping every 5 minutes.
            raw_code = (
                getattr(result, "failure_code", None)
                or getattr(result, "code", None)
                or result.task.reason
            )
            # ``owner_result`` is the supervisor's success receipt, not a reason
            # the page should show next to a completed run.
            reason = (None if state in ("succeeded", "completed")
                      or raw_code == "owner_result" else raw_code)
            report = {"state": state, "task_id": identifier, "code": reason}
            self.results[context.key] = report
            return report
        finally:
            self.pending.pop(identifier, None)
            self.committed.discard(identifier)

    async def _run_scheduled(self, context, instruction, cursor_key, at, *, prepared_job=None):
        try:
            if prepared_job is not None and getattr(self.run, "__func__", None) is SelfReviewService.run:
                result = await self.run(context, instruction, prepared_job=prepared_job)
            else:
                result = await self.run(context, instruction)
        except Exception as error:
            # Remember the failure before re-raising it: the retry deadline and,
            # later, a restarted process both explain the window from this record.
            await asyncio.to_thread(self._record_failure, context, "failed", failure_code(error), at)
            raise
        if result["state"] in {"succeeded", "completed", "already_attempted"}:
            await asyncio.to_thread(self._advance_cursor, cursor_key, at)
        elif result["state"] == "no_reviewable_window":
            self.next_checks[context.key] = self.tasks.now() + timedelta(seconds=self.empty_retry_seconds)
        else:
            code = failure_code(result.get("code"))
            await asyncio.to_thread(self._record_failure, context, "failed", code, at)
            self.next_checks[context.key] = self.tasks.now() + timedelta(seconds=retry_delay(code))
        return result

    async def generate(self, run):
        job = self.pending[run.task.task_id]
        context = job["context"]
        await self.guard(context, job["instruction"])

        def _prepare_prompt_inputs_sync():
            run.validate()
            owner_key = digest(self.evidence.receipts.life.owner(context))
            scope_key = digest(context.scope)
            active_rules = expression_feedback.recent_adopted_rules(
                self.runtime, owner_key=owner_key, scope_key=scope_key, at=self.tasks.now(),
            )
            return owner_key, scope_key, active_rules

        owner_key, scope_key, active_rules = await asyncio.to_thread(_prepare_prompt_inputs_sync)
        material = {"review_window": job["window_document"], "evidence": job["catalogue"]}
        # Keep the system instruction strictly fixed to PROMPT for 100% KV-cache stability;
        # per-round conditional rule feedback and the 5th inner voice channel ride in user_instruction.
        user_guidance_parts = []
        if active_rules:
            material["active_expression_rules"] = active_rules
            user_guidance_parts.append(
                "若 active_expression_rules 中有规则在对话证据里获得用户针对角色说话方式的明确正/负反馈"
                "（注意排除用户吐槽同事、影视角色等第三方语境），可在可选字段 rule_feedback 中返回 "
                "[{\"signal_id\":\"...\",\"verdict\":\"positive|negative|neutral\",\"evidence_handle\":\"...\"}]；无明确证据则省略。"
            )
        from ..worldview import read_inner_voice_instruction
        inner_voice = read_inner_voice_instruction(self.runtime, context, channel="self_review")
        if inner_voice:
            user_guidance_parts.append(inner_voice)
        user_instruction = "\n".join(part.strip() for part in user_guidance_parts if part)
        request = PromptRequest(BackgroundPromptTrigger(job["request_key"], context.actor.principal,
            context.scope, job["at"]), job["instruction"], SealedForegroundContext(
                (PromptMaterial(OWNER, "role_self_review_evidence", encode(material)),), (), ()),
            PROMPT, context.role_binding, output_format=OUTPUT_FORMAT,
            response_schema_json=encode(self_review.SCHEMA),
            response_format="json_object", user_instruction=user_instruction)
        from companion_v2.role_work.background_prefix import PrefixChannel, apply_background_zone_prefix
        request = apply_background_zone_prefix(
            request,
            channel=PrefixChannel.STATE_MAINTENANCE,
            role_instruction=job["instruction"],
        )
        from companion_v2.model_gateway.service import BackgroundValidationError

        allowed_handles = evidence_handles(job["window"])
        allowed_signals = {item["signal_id"] for item in active_rules} if active_rules else set()

        def _validate_self_review(completion_item):
            if completion_item.draft is None:
                raise TaskError("self_review_output_invalid", "self-review needs a complete response")
            try:
                return parse_output(
                    completion_item.draft.text,
                    allowed_evidence=allowed_handles,
                    now=self.tasks.now(),
                    allowed_signal_ids=allowed_signals,
                )
            except TaskError as error:
                if error.code == "self_review_output_invalid":
                    detail = str(error) or "invalid_shape"
                    raise BackgroundValidationError(
                        error,
                        f"自我复盘输出不符合 JSON 契约（{detail}）。请直接输出包含 summary 和 guidance 的单个 JSON 对象。",
                        parsed_json=(detail != "invalid_json"),
                    ) from error
                raise

        completion = None
        try:
            completion, output = await self.gateway.generate_with_validation_retry(
                run,
                request,
                _validate_self_review,
                before_retry=lambda: self.guard(context, job["instruction"]),
            )
            await self.guard(context, job["instruction"])

            def _commit_review_sync():
                has_auto_accepted = False
                with self.runtime.transaction() as connection:
                    run.validate()
                    run.begin_effect()
                    run_id = "self-review:" + digest([context.key, job["request_key"]])
                    now = self.tasks.now()
                    at = stamp(now)
                    has_questions = any(item.kind == "ask_user" for item in output.guidance)
                    connection.execute("""INSERT INTO role_self_review_runs VALUES
                        (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                        (run_id, owner_key, scope_key,
                         encode(job["window_document"]), job["material_hash"], output.summary,
                         "pending" if has_questions else "decided", at, None if has_questions else at))
                    for ordinal, item in enumerate(output.guidance):
                        if item.kind == "no_change":
                            continue
                        automatic = item.kind in AUTO_APPLY_KINDS
                        if automatic:
                            has_auto_accepted = True
                        state = "accepted" if automatic else "pending"
                        decided_at = at if automatic else None
                        decided_by = AUTO_ACTOR if automatic else None
                        decision_key = digest([run_id, ordinal, "automatic"]) if automatic else None
                        connection.execute("""INSERT INTO role_self_review_items VALUES
                            (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                            (run_id + ":item:" + str(ordinal), run_id, owner_key,
                             scope_key, item.kind, item.observation, item.next_action,
                             item.confidence, encode(sorted(item.evidence_handles)), stamp(item.expires_at),
                             state, at, decided_at, decided_by, decision_key, ordinal))
                    if output.rule_feedback:
                        expression_feedback.apply_structured_feedback(
                            connection, owner_key=owner_key, scope_key=scope_key,
                            verdicts=output.rule_feedback, source_run_id=run_id, at=now,
                        )
                    require(self.operations.transition(run.task.task_id, expected_state=OperationState.ACCEPTED,
                        next_state=OperationState.COMPLETED, observed_at=now))
                    self.committed.add(run.task.task_id)
                    run.record_operation(run.task.task_id)
                if has_auto_accepted:
                    try:
                        self._invalidate_pin_cache(context_key=context.key)
                    except Exception:
                        logger.warning(
                            "[CompanionV2] 自我复盘自动采纳后失效每日锚定缓存失败 context=%s",
                            context.key,
                            exc_info=True,
                        )
                return run_id

            run_id = await asyncio.to_thread(_commit_review_sync)
            self.app.notify()
            return TaskResult("succeeded", effect="committed", result_ref=run_id,
                receipt_ref=run.task.task_id, operation_id=run.task.task_id)
        except BaseException:
            if completion is not None and run.task.task_id not in self.committed:
                await asyncio.to_thread(self.gateway.ledger.discard, completion.call_id)
            raise

    def _metadata_key(self, prefix, context):
        return prefix + digest([self.evidence.receipts.life.owner(context), context.scope])

    def _cursor(self, context):
        """Persisted review cursor: the last closed window this role was reviewed over."""
        key = self._metadata_key(CURSOR_PREFIX, context)
        row = self.runtime.read_one("SELECT value FROM runtime_metadata WHERE key = ?", (key,))
        if row is None:
            return key, None
        value = json.loads(row["value"])
        if type(value) is not dict or set(value) != {"closed_at"} or type(value["closed_at"]) is not str:
            raise TaskError("self_review_cursor_invalid", "self-review cursor is invalid")
        try:
            closed_at = datetime.fromisoformat(value["closed_at"])
        except ValueError:
            raise TaskError("self_review_cursor_invalid", "self-review cursor is invalid") from None
        return key, closed_at

    def _last_failure(self, context):
        """Newest failed or blocked run recorded before this process started.

        The check covers the required fields only, so a record written by a later
        version (extra keys) still explains the window; otherwise one added field
        would silently degrade every older record back to the bare cursor view.
        """
        row = self.runtime.read_one("SELECT value FROM runtime_metadata WHERE key = ?",
                                    (self._metadata_key(OUTCOME_PREFIX, context),))
        if row is None:
            return None
        try:
            value = json.loads(row["value"])
            if type(value) is not dict:
                raise ValueError
            state, code, at_raw = value.get("state"), value.get("code"), value.get("at")
            if (state not in ("failed", "blocked") or type(code) is not str or not code
                    or type(at_raw) is not str):
                raise ValueError
            at = datetime.fromisoformat(at_raw)
            if at.tzinfo is None or at.utcoffset() is None:
                raise ValueError
        except (TypeError, ValueError):
            raise TaskError("self_review_outcome_invalid", "self-review outcome is invalid") from None
        return at, state, code

    def _record_failure(self, context, state, code, at):
        """Keep the newest non-success outcome so a restart can still explain it."""
        with self.runtime.transaction() as connection:
            connection.execute("""INSERT INTO runtime_metadata(key, value) VALUES (?, ?)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value""",
                (self._metadata_key(OUTCOME_PREFIX, context),
                 encode({"state": state, "code": code, "at": stamp(at)})))

    def _advance_cursor(self, key, closed_at):
        with self.runtime.transaction() as connection:
            connection.execute("""INSERT INTO runtime_metadata(key, value) VALUES (?, ?)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value""",
                (key, encode({"closed_at": stamp(closed_at)})))

    def due(self, context, at):
        """True when this role's window has moved on since its last review."""
        if not self.enabled():
            return False
        _, closed_at = self._cursor(context)
        return closed_at is None or at - closed_at >= timedelta(seconds=self.scan_seconds)

    def status(self, context):
        """Bounded, read-only view of this role's daily review state.

        Only this process' reports are in memory; the cursor and the last
        recorded failure outlive it. A restarted process therefore restores the
        newest of the two instead of pairing a persisted ``last_run_at`` with a
        fresh ``not_run``.
        """
        at = self.tasks.now()
        report = dict(self.results.get(context.key) or {})
        try:
            _, closed_at = self._cursor(context)
        except TaskError:
            closed_at = None
        state, code = report.get("state", "not_run"), report.get("code")
        if not report:
            try:
                failure = self._last_failure(context)
            except TaskError:
                failure = None
            if failure is not None and (closed_at is None or failure[0] > closed_at):
                _, state, code = failure
            elif closed_at is not None:
                state = SETTLED_STATE
        worker = self.workers.get(context.key)
        try:
            due = self.due(context, at)
        except TaskError:
            due = False
        # ``owner_result`` is the supervisor's success receipt, not a reason
        # the page should show next to a completed run.
        visible_code = None if state in ("succeeded", "completed") or code == "owner_result" else code
        return {
            "state": state,
            "code": visible_code,
            "enabled": self.enabled(),
            "last_run_at": stamp(closed_at) if closed_at is not None else None,
            "due": due,
            "worker": bool(worker is not None and not worker.done()),
            "next_check_at": stamp(self.next_checks[context.key])
                if context.key in self.next_checks else None,
        }

    def _routing_signature(self):
        return routing_change_signature(getattr(self, "app", None))

    def _backoff(self):
        backoff = getattr(self, "_config_backoff", None)
        if backoff is None:
            backoff = ConfigErrorBackoff(base_seconds=300, max_seconds=3600, log_interval_seconds=3600)
            self._config_backoff = backoff
        return backoff

    def _record_config_backoff(self, key, at, code):
        retry_at, should_log = self._backoff().record_failure(
            key,
            at,
            code=code,
            task_kind=KIND,
            signature=self._routing_signature(),
        )
        self.next_checks[key] = retry_at
        if should_log:
            logger.warning(
                "[CompanionV2] 每日自省因模型配置失效已退避 key=%s code=%s next_retry_at=%s"
                "（请在陪伴小屋模型页更换为有效模型，保存后立即恢复）",
                str(key)[:16], code, stamp(retry_at),
            )

    def advance(self):
        if self.closed:
            return
        now = self.tasks.now()
        backoff = self._backoff()
        for key, worker in tuple(self.workers.items()):
            if worker.done():
                del self.workers[key]
                if not worker.cancelled():
                    error = worker.exception()
                    if error:
                        code = failure_code(error)
                        self.results[key] = {"state": "failed", "code": code}
                        if is_permanent_model_config_error(error):
                            self._record_config_backoff(key, now, code)
                        else:
                            self.next_checks[key] = now + timedelta(seconds=retry_delay(code))
                    else:
                        result_payload = self.results.get(key)
                        if isinstance(result_payload, dict) and is_permanent_model_config_error(result_payload):
                            self._record_config_backoff(key, now, str(result_payload.get("code") or ""))
                        else:
                            backoff.record_success(key)
        if self.workers or KIND not in self.gateway.router.profiles:
            return
        bindings = tuple(self.app.state_maintenance.bindings.values())
        if not bindings:
            self.next_checks.clear()
            return
        current_sig = self._routing_signature()
        for _ in range(min(16, len(bindings))):
            context, instruction, _ = bindings[self.cursor % len(bindings)]
            self.cursor += 1
            at = self.tasks.now()
            if backoff.detect_recovery(context.key, signature=current_sig):
                self.next_checks.pop(context.key, None)
            if context.scope.kind is not ScopeKind.PRIVATE or self.next_checks.get(context.key, at) > at:
                continue
            self.next_checks[context.key] = at + timedelta(seconds=30)
            try:
                if not self.due(context, at):
                    continue
                job = self.prepare(context, instruction, at)
                if job is None:
                    self.next_checks[context.key] = at + timedelta(hours=1)
                    continue
                key, _ = self._cursor(context)
                self.workers[context.key] = asyncio.create_task(
                    self._run_scheduled(context, instruction, key, at), name="companion:self-review")
                self.workers[context.key].add_done_callback(lambda done: self.app.notify())
                return
            except TaskError as error:
                self.results[context.key] = {"state": "blocked", "code": error.code}
                self._record_failure(context, "blocked", error.code, at)
                if is_permanent_model_config_error(error):
                    self._record_config_backoff(context.key, at, error.code)

    def cancel_running(self):
        for worker in self.workers.values():
            worker.cancel()

    @property
    def active_handles(self):
        return self.runner.active_handles + tuple("self-review:" + key for key, worker in
            self.workers.items() if not worker.done())

    async def close(self):
        self.closed = True
        self.cancel_running()
        await self.runner.close()
        if self.workers:
            await asyncio.wait(tuple(self.workers.values()), timeout=0.25)
