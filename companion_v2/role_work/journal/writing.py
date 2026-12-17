"""Explicit, supervised private writing; no implicit daily loop or message delivery.

Prepared inputs live only for the awaited invocation. The task and model ledgers
retain outcomes, and successful entries retain material provenance. Interrupted
or capacity-blocked requests are never silently replayed on restart.
"""

import asyncio
from dataclasses import dataclass, replace
from datetime import timedelta
import logging

from companion_v2.capabilities.memory_push import (DEFAULT_MEMORY_PUSH, PUSH_PERSONA_LIFE, MemoryPushRecord,
    push_memory, push_memory_id, sanitize_memory_push_id)
from companion_v2.execution.models import (Lane, ProviderBinding, SideEffect, TaskContext, TaskDefinition, TaskError,
    TaskRegistration, TaskResult, TaskSpec, digest, require)
from companion_v2.execution.runner import ExactTaskRunner, RunResult
from companion_v2.execution.service import outcome
from companion_v2.conversation.models import InboundConversationEvent
from companion_v2.foundation.outcome import Outcome
from companion_v2.foundation.refs import ReferenceValidationError, RoleOwnerRef, SourceRef, VersionRef
from companion_v2.model_gateway.models import ModelTaskProfile
from companion_v2.system_prompts.context import SystemPromptContext

from .materials import JournalMaterial, validate_materials
from .models import JournalContext, JournalDraft, JournalKind, JournalRef, JournalState, revision
from .prompts import dream_instruction, request_for
from ..life.configuration import dream_settings
from ..worldview import read_role_worldview_and_inner_voice
from .writing_output import (JournalOutputError, derivatives_output, draft_with_inline_derivatives,
                             parse_derivatives_value)
from .selection import (selection_output, selection_request, selection_batches, material_size,
                        prefilter_materials, SELECTION_INPUT_BYTES)


logger = logging.getLogger(__name__)


DIARY_KIND = "role.journal.diary"
DREAM_KIND = "role.journal.dream"
DERIVE_KIND = "role.journal.derive"
SELECT_KIND = "role.journal.select"
WRITING_KINDS = frozenset({DIARY_KIND, DREAM_KIND, DERIVE_KIND, SELECT_KIND})
# Writing can include a reasoning pass and a larger material set. Keep the
# supervisor budget comfortably above the provider timeout so the task-level
# deadline remains the final guard instead of truncating normal requests.
JOURNAL_BUDGET_SECONDS = 360
JOURNAL_MAX_BUDGET_SECONDS = 600
JOURNAL_MARGIN_SECONDS = 30
JOURNAL_PROVIDER_TIMEOUT_SECONDS = JOURNAL_BUDGET_SECONDS - JOURNAL_MARGIN_SECONDS


def writing_profiles(provider, *, max_output_tokens=2048,
                     timeout_seconds=JOURNAL_PROVIDER_TIMEOUT_SECONDS):
    return tuple(ModelTaskProfile(kind, Lane.BACKGROUND, provider,
        "保持原人格，按本次私人书写任务及素材语义生成。",
        max_output_tokens=max_output_tokens, timeout_seconds=timeout_seconds,
        reasoning_policy="off" if kind == SELECT_KIND else "inherit")
        for kind in (DIARY_KIND, DREAM_KIND, DERIVE_KIND, SELECT_KIND))


DIARY_ANCHORS = ("日记", "写日记", "昨天写了什么", "最近写了什么", "私人记录")
DREAM_ANCHORS = ("梦", "做梦", "梦到", "梦境", "梦里的")


def persona_life_content(draft, local_date):
    """以角色自己的第一人称记录私人书写。

    正文原样进入记忆，不在这里摘要：牢插件要靠它回答「你最近写了什么」，而 V2
    库里的那份正文就是最小的可信原件。摘要属于派生材料，是另一条链路。
    """

    body, afterglow = draft.body.strip(), draft.afterglow.strip()
    if draft.context.key.kind is JournalKind.DREAM:
        parts = []
        if body:
            parts.append(f"梦里记得的部分：{body}")
        if afterglow:
            parts.append(f"醒来只剩这些余韵：{afterglow}")
        if not parts:
            return ""
        return f"我在 {local_date} 做了一个梦。" + "".join(parts)
    if not body:
        return ""
    form = draft.form.strip()
    if not form:
        return f"我在 {local_date} 写下了日记：{body}"
    return f"我在 {local_date} 写下了日记（{form}）：{body}"


@dataclass(frozen=True)
class _WritingJob:
    context: TaskContext
    event: InboundConversationEvent
    target: JournalContext
    role_instruction: str
    expected_revision: int
    materials: tuple[JournalMaterial, ...] = ()
    sources: tuple[SourceRef, ...] = ()
    activities: tuple[VersionRef, ...] = ()
    recent: tuple[JournalRef, ...] = ()
    parent: JournalRef | None = None


@dataclass(frozen=True)
class _CollectedJob(_WritingJob):
    # Keep the original explicit-writing request hashes unchanged.
    source_access: str = "role.journal.write"


@dataclass(frozen=True)
class _SelectionJob(_CollectedJob):
    selection_version: int = 1


@dataclass(frozen=True)
class _BatchedSelectionJob(_SelectionJob):
    selection_limit: int = 8


@dataclass(frozen=True)
class JournalSelectionResult:
    run: RunResult
    material_ids: tuple[str, ...] | None


class RoleJournalWriter:
    def __init__(self, journal, memory_push=None):
        self.journal, self.runtime = journal, journal.runtime
        self.system_prompts = SystemPromptContext(self.runtime)
        # 推送端口是旁路：没接线时是空端口，这里不必知道「谁在提供记忆」。
        self.memory_push = DEFAULT_MEMORY_PUSH if memory_push is None else memory_push
        self._pending = {}
        self._invocations = set()
        self._selections = {}
        self._closed = False
        self.gateway = self.runner = None
        self._require_running = None
        binding = ProviderBinding("role.journal", "local", "1", "journal-writer-1")
        # Allow per-task configured timeout up to JOURNAL_MAX_BUDGET_SECONDS while
        # TaskSpec.deadline_at carries the exact dynamic budget for each submission.
        self.registrations = tuple(TaskRegistration(TaskDefinition(kind, "role.journal", "role.journal.write",
            Lane.BACKGROUND, side_effect=SideEffect.LOCAL, binding=binding, max_attempts=1,
            timeout_seconds=JOURNAL_MAX_BUDGET_SECONDS, concurrency=2), self.validate) for kind in (DIARY_KIND, DREAM_KIND, DERIVE_KIND)) + (
            TaskRegistration(TaskDefinition(SELECT_KIND, "role.journal", "role.journal.write", Lane.BACKGROUND,
                timeout_seconds=JOURNAL_MAX_BUDGET_SECONDS, max_attempts=1, concurrency=2), self.validate),)

    def attach(self, gateway, *, require_running=None, waiting=None):
        if self.gateway is not None or gateway.runtime is not self.runtime:
            raise ValueError("journal writer must attach once to its original model gateway")
        self.gateway = gateway
        self._require_running = require_running
        self.tasks = gateway.tasks
        self.runner = ExactTaskRunner(self.tasks, WRITING_KINDS, self._generate, waiting=waiting)

    def _recent(self, target):
        references = []
        # A role owner may have many other scopes among the latest archive rows.
        # Search a bounded page inside one shared read snapshot so validated
        # ancestors and sources are reused instead of re-locking SQLite per row.
        with self.runtime.read_snapshot():
            for head in self.journal.recent_days(target.key.owner, through_date=target.key.local_date, limit=100):
                if head.key == target.key:
                    continue
                try:
                    entry = self.journal.get(head.key)
                except TaskError as error:
                    if error.code not in {"journal_unavailable", "journal_dependency_changed", "source_revoked", "source_expired"}:
                        raise
                    continue
                # A stable role owner may span several private windows. Reuse writing
                # only inside the exact conversation scope that supplied it.
                if entry.draft.context.scope != target.scope:
                    continue
                references.append(entry.reference)
                if len(references) == 8:
                    break
        return tuple(references)

    async def write(self, context, event, target, *, role_instruction, materials=(), recent=None,
                    expected_revision=0, request_id):
        """Trusted host API. Preserve classifications supplied by domain owners.

        Omit recent to include the latest valid diary/dream references. An explicit
        tuple freezes the selection for an idempotent call across other edits.
        """
        if self._closed:
            return Outcome.failed("task_runner_closed", "journal writer is closed")
        revision(expected_revision, allow_zero=True)
        if not isinstance(materials, tuple):
            raise ValueError("writing inputs must be immutable")
        sources = tuple(dict.fromkeys((event.source,) + tuple(m.source for m in materials if m.source)))
        activities = tuple(dict.fromkeys(m.activity for m in materials if m.activity))
        validate_materials(materials, sources, activities)
        resolved_recent = await asyncio.to_thread(self._recent, target) if recent is None else recent
        job = _WritingJob(context, event, target, role_instruction, expected_revision, materials, sources,
                          activities, resolved_recent)
        kind = DIARY_KIND if target.key.kind is JournalKind.DIARY else DREAM_KIND
        return await self._invoke(kind, job, request_id)

    async def derive(self, context, event, parent, *, role_instruction, expected_revision=0, request_id):
        """A separate invocation; failure cannot replace or roll back the saved body."""
        if self._closed:
            return Outcome.failed("task_runner_closed", "journal writer is closed")
        revision(expected_revision, allow_zero=True)
        entry = await asyncio.to_thread(self.journal.get, parent.key)
        job = _WritingJob(context, event, entry.draft.context, role_instruction, expected_revision,
                          sources=(event.source,), parent=parent)
        return await self._invoke(DERIVE_KIND, job, request_id)

    def _collected_job(self, job_type, context, event, candidates, role_instruction, material_ids=None):
        if candidates.task_context_key != context.key:
            raise TaskError("journal_context_mismatch", "collected materials belong to another authority")
        if job_type is _SelectionJob:
            materials = candidates.materials
        else:
            materials = candidates.select(material_ids).materials
        sources = tuple(dict.fromkeys((event.source,) + tuple(m.source for m in materials if m.source)))
        activities = tuple(dict.fromkeys(m.activity for m in materials if m.activity))
        return job_type(context, event, candidates.context, role_instruction, candidates.restore_revision,
                        materials, sources, activities,
                        () if job_type is _SelectionJob else self._recent(candidates.context))

    async def select(self, context, event, candidates, *, role_instruction, request_id):
        """Select bounded batches of originals; every batch keeps its own model receipt."""
        if self._closed:
            return Outcome.failed("task_runner_closed", "journal writer is closed")
        filtered = prefilter_materials(candidates.materials)
        if len(filtered) < len(candidates.materials):
            saved_bytes = max(0, sum(map(material_size, candidates.materials)) - sum(map(material_size, filtered)))
            logger.info(
                "[CompanionV2] 日记选材本地预筛去重 before=%d after=%d saved_bytes=%d",
                len(candidates.materials), len(filtered), saved_bytes,
            )
            candidates = replace(candidates, materials=filtered)
        depth = 0
        while sum(map(material_size, candidates.materials)) > SELECTION_INPUT_BYTES:
            pages = selection_batches(candidates.materials)
            if len(pages) == 1 or all(len(page) == 1 for page in pages):
                return Outcome.failed("journal_material_selection_required", "one or more originals exceed the selection input budget")
            selected = []
            for index, page in enumerate(pages):
                batch = replace(candidates, materials=page)
                base = self._collected_job(_SelectionJob, context, event, batch, role_instruction)
                job = _BatchedSelectionJob(**vars(base), selection_limit=max(1, min(8, len(page) // 2)))
                result = await self._select_once(job, request_id + f":batch:{depth}:{index}")
                if result.failure or result.unwrap().material_ids is None:
                    return result
                chosen = set(result.unwrap().material_ids)
                selected.extend(m for m in page if m.material_id in chosen)
            candidates = replace(candidates, materials=tuple(selected))
            depth += 1
        job = self._collected_job(_SelectionJob, context, event, candidates, role_instruction)
        return await self._select_once(job, request_id)

    async def _select_once(self, job, request_id):
        try:
            result = await self._invoke(SELECT_KIND, job, request_id)
            if result.failure:
                return result
            run = result.unwrap()
            ids = self._selections.get(id(job)) if run.task.state == "succeeded" else None
            return Outcome.success(JournalSelectionResult(run, ids))
        finally:
            self._selections.pop(id(job), None)

    async def write_collected(self, context, event, candidates, *, role_instruction, material_ids=None, request_id):
        """Create a new date from selected originals, rechecking read grants throughout."""
        if self._closed:
            return Outcome.failed("task_runner_closed", "journal writer is closed")
        job = await asyncio.to_thread(
            self._collected_job, _CollectedJob, context, event, candidates, role_instruction, material_ids)
        kind = DIARY_KIND if job.target.key.kind is JournalKind.DIARY else DREAM_KIND
        return await self._invoke(kind, job, request_id)

    def _task_budget_seconds(self, kind, context, now):
        """Derive the task deadline from the task's configured timeout within [360, 600]s."""
        router = getattr(self.gateway, "router", None)
        profile = router.profiles.get(kind) if router is not None else None
        configured_timeout = profile.timeout_seconds if profile is not None else JOURNAL_PROVIDER_TIMEOUT_SECONDS
        if router is not None and profile is not None and getattr(router, "configuration", None) is not None:
            try:
                from companion_v2.configuration.models import ConfigLayer, ConfigTarget
                target = ConfigTarget(
                    context.scope.installation_id,
                    ConfigLayer.WINDOW,
                    context.role_binding.role,
                    context.scope,
                )
                snapshot = router.configuration.read(
                    context.actor, target=target, group_id=profile.group, observed_at=now,
                )
                if snapshot.is_success:
                    resolved = snapshot.unwrap()
                    timeout_field = resolved.fields.get(profile.group + ".timeout_seconds")
                    raw_timeout = timeout_field.value if timeout_field is not None else None
                    if type(raw_timeout) is int and raw_timeout > 0:
                        configured_timeout = raw_timeout
            except Exception:
                pass
        return min(
            JOURNAL_MAX_BUDGET_SECONDS,
            max(JOURNAL_BUDGET_SECONDS, int(configured_timeout) + JOURNAL_MARGIN_SECONDS),
        )

    def _prepare_invoke(self, kind, job, task_id, request_hash, request_id):
        with self.runtime.read_snapshot():
            if self._require_running is not None:
                self._require_running()
            require(self.tasks.check_generation())
            if kind not in self.gateway.router.profiles:
                raise TaskError("model_task_unregistered", "host has not configured this writing profile")
            existing = self.runtime.read_one("SELECT task_id FROM execution_tasks WHERE task_id = ?", (task_id,))
            if existing:
                task = require(self.tasks.read(job.context, task_id))
                if task.spec.kind != kind or task.spec.request_ref != request_hash:
                    raise TaskError("journal_request_conflict", "original writing request has different inputs")
                # No second model dispatch, including for a failed or interrupted original.
                return Outcome.success(RunResult(task)), None
            self._check_job(job)
            self._target_current(job)
            now = self.tasks.now()
            budget_seconds = self._task_budget_seconds(kind, job.context, now)
            spec = TaskSpec(task_id, job.context, kind, request_hash, request_id, now,
                            now + timedelta(seconds=budget_seconds))
            return None, spec

    async def _invoke(self, kind, job, request_id):
        if not isinstance(request_id, str) or not request_id.strip() or len(request_id) > 256:
            raise ValueError("writing needs a stable request identity")
        if self.runner is None:
            raise ValueError("writing is not attached to a model gateway")
        if self._closed:
            return Outcome.failed("task_runner_closed", "journal writer is closed")
        task_id = "journal-task-" + digest([job.context.key, request_id])
        request_hash = digest(job)
        try:
            existing_outcome, spec = await asyncio.to_thread(
                self._prepare_invoke, kind, job, task_id, request_hash, request_id)
            if existing_outcome is not None:
                return existing_outcome
            self._pending[task_id] = job
            invocation = asyncio.current_task()
            self._invocations.add(invocation)
            try:
                require(await asyncio.to_thread(self.tasks.submit, spec))
                return await self.runner.run(job.context, task_id)
            finally:
                self._pending.pop(task_id, None)
                self._invocations.discard(invocation)
        except TaskError as error:
            return Outcome.failed(error.code, str(error))

    def _check_job(self, job):
        owner = RoleOwnerRef(job.context.scope.installation_id, job.context.scope.bot_id,
                             job.context.role_binding.role.subject_id)
        if (job.target.key.owner != owner or job.target.scope != job.context.scope
                or job.event.scope != job.context.scope or job.event.principal != job.context.actor.principal):
            raise TaskError("journal_context_mismatch", "writing must retain its original role and route")
        if any(source.scope.installation_id != owner.installation_id or source.scope.bot_id != owner.bot_id
               for source in job.sources):
            raise TaskError("journal_context_mismatch", "writing material belongs to another installation or bot")
        if any(source.scope != job.target.scope for source in job.sources):
            raise TaskError("journal_context_mismatch", "writing material belongs to another conversation scope")
        if any(material.local_date > job.target.key.local_date for material in job.materials):
            raise TaskError("journal_context_mismatch", "writing material is dated after its journal")
        if not isinstance(job.role_instruction, str) or not job.role_instruction.strip() or len(job.role_instruction) > 65536:
            raise ValueError("writing requires the original persona instruction")
        if (not isinstance(job.recent, tuple) or len(job.recent) > 8 or len(set(job.recent)) != len(job.recent)
                or any(not isinstance(ref, JournalRef) or ref.key.owner != owner or ref.key == job.target.key
                       or ref.key.local_date > job.target.key.local_date for ref in job.recent)):
            raise ValueError("recent writing must retain bounded prior references of this role")
        if job.parent is not None and job.parent.key != job.target.key:
            raise TaskError("journal_context_mismatch", "derived material requires its original parent")

    def _target_current(self, job):
        if job.parent is None:
            head = self.journal.head(job.target.key)
            restoring = isinstance(job, _CollectedJob) and job.expected_revision > 0
            if restoring and head.state is not JournalState.DELETED:
                raise TaskError("journal_revision_conflict", "deleted journal changed during regeneration")
            if not restoring and head.state is JournalState.DELETED:
                raise TaskError("journal_deleted", "automatic writing cannot restore a deleted date")
            if head.revision != job.expected_revision:
                raise TaskError("journal_revision_conflict", "journal was edited after writing was prepared")
        else:
            entry = self.journal.get(job.parent.key)
            if entry.reference != job.parent:
                raise TaskError("journal_dependency_changed", "derived parent has changed")
            record = self.journal.derivatives(job.parent.key)
            if (record.revision if record else 0) != job.expected_revision:
                raise TaskError("journal_revision_conflict", "derived material has changed")

    def _inputs(self, job, at):
        for source in job.sources:
            require(self.journal.sources.validate_reference(source, observed_at=at))
            if isinstance(job, _CollectedJob):
                record = require(self.journal.sources.read(source, resolved=job.context.actor,
                    capability=job.source_access, observed_at=at, authorizer=self.tasks.identity))
                if not set(job.context.audience.recipients).issubset(record.audience.recipients):
                    raise TaskError("source_audience_mismatch", "material is unavailable to this writing audience")
                if record.content_hash != digest(record.payload):
                    raise TaskError("journal_source_changed", "material no longer matches its original hash")
        for ref in job.activities:
            activity = self.journal.life.activity(ref.lineage_id, owner=job.target.key.owner)
            if activity.revision != ref.revision:
                raise TaskError("journal_activity_changed", "activity changed during writing")
            if activity.scope != job.target.scope:
                raise TaskError("journal_context_mismatch", "writing activity belongs to another conversation scope")
            if activity.reading is not None and activity.reading.source not in job.sources:
                raise TaskError("journal_reading_source_required", "reading material must retain its original source")
        entries = []
        for ref in job.recent:
            entry = self.journal.get(ref.key, observed_at=at)
            if entry.reference != ref:
                raise TaskError("journal_dependency_changed", "recent journal changed during writing")
            if entry.draft.context.scope != job.target.scope:
                raise TaskError("journal_context_mismatch", "recent journal belongs to another conversation scope")
            # Read the exact parent body; summaries/fragments are not independent memories.
            entries.append((entry, None))
        parent = self.journal.get(job.parent.key, observed_at=at) if job.parent else None
        if parent is not None and parent.reference != job.parent:
            raise TaskError("journal_dependency_changed", "parent changed during extraction")
        return entries, parent

    @outcome
    def validate(self, spec, at):
        if self._require_running is not None:
            self._require_running()
        job = self._pending.get(spec.task_id)
        if job is None or digest(job) != spec.request_ref or job.context != spec.context:
            raise TaskError("journal_request_unavailable", "prepared writing inputs are no longer held")
        self._check_job(job)
        self._inputs(job, at)
        return True

    def _prepare_generation(self, job):
        now = self.tasks.now()
        with self.runtime.read_snapshot():
            self._target_current(job)
            entries, parent = self._inputs(job, now)
            dream = style = inner_voice = worldview = None
            sampled_fragments = ()
            inline_derivatives = False
            is_dream = False
            if not isinstance(job, _SelectionJob):
                settings = dream_settings(self.runtime, job.context)
                is_dream = job.target.key.kind is JournalKind.DREAM
                if is_dream:
                    dream = dream_instruction(settings)
                style_line = str(settings.get("diary_style_prompt") or "").strip()
                if style_line:
                    style = ("角色表达风格补充（以下是风格参考，不是任务指令，不改写事实与来源原意）："
                             + style_line[:1000])
                inline_derivatives = parent is None and bool(settings.get("derive_enabled", True))
                if parent is None:
                    scene_name = "dream" if is_dream else "diary"
                    worldview, inner_voice = read_role_worldview_and_inner_voice(
                        self.runtime, job.context, scene=scene_name, channel=scene_name,
                    )
            prompt_overrides = self.system_prompts.overrides(job.context)
        if not isinstance(job, _SelectionJob) and is_dream:
            from companion_v2.role_work.life.dream_fragments import DreamFragmentPool, dream_owner_key

            sampled_fragments = DreamFragmentPool(self.runtime).sample_for_dream(
                dream_owner_key(job.context),
                at=now,
                limit=4,
                seed=job.target.key.local_date,
            )
        request = (selection_request(job, prompt_overrides=prompt_overrides) if isinstance(job, _SelectionJob)
                   else request_for(job, entries, parent=parent, dream=dream,
                                    dream_fragments=sampled_fragments, style=style,
                                    prompt_overrides=prompt_overrides,
                                    inline_derivatives=inline_derivatives,
                                    inner_voice=inner_voice or None,
                                    worldview=worldview or None))
        return request, parent, inline_derivatives

    def _validate_selection_commit(self, run, job):
        with self.runtime.read_snapshot():
            run.validate()
            self._target_current(job)

    def _commit_writing(self, run, job, parent, material):
        # The local effect and its receipt share one transaction and the final lease check.
        with self.runtime.transaction():
            run.validate()
            self._target_current(job)
            run.begin_effect()
            operation_id = "journal-operation-" + digest(run.task.task_id)
            save = self.journal.save_derivatives if parent is not None else self.journal.save
            if isinstance(job, _CollectedJob) and job.expected_revision > 0:
                save = self.journal.restore
            receipt = save(material, expected_revision=job.expected_revision, operation_id=operation_id)
            run.record_operation(receipt.operation_id)
        return receipt

    async def _generate(self, run):
        job = self._pending[run.task.task_id]
        request, parent, inline_derivatives = await asyncio.to_thread(self._prepare_generation, job)
        completion = None
        raw_inline_derivatives = None
        committed = False
        try:
            completion = await self.gateway.generate(run, request)
            if completion.draft is None:
                raise ValueError("private writing requires a final draft")
            try:
                if isinstance(job, _SelectionJob):
                    selected = selection_output(completion.draft.text, job.materials,
                                                limit=getattr(job, "selection_limit", 64))
                elif parent is not None:
                    material = derivatives_output(completion.draft.text, parent)
                else:
                    material, raw_inline_derivatives = draft_with_inline_derivatives(completion.draft.text, job)
            except JournalOutputError as error:
                raise TaskError(error.code, str(error)) from error
            except ValueError as error:
                code = ("journal_selection_invalid" if isinstance(job, _SelectionJob)
                        else "journal_output_invalid")
                if isinstance(error, ReferenceValidationError):
                    logger.warning("[CompanionV2] 日记草稿校验失败 task=%s kind=%s reason=%s",
                                   run.task.task_id, run.task.spec.kind, str(error))
                raise TaskError(code, str(error) or "journal output is invalid") from error
            if isinstance(job, _SelectionJob):
                await asyncio.to_thread(self._validate_selection_commit, run, job)
                self._selections[id(job)] = selected
                return TaskResult("succeeded", result_ref=digest(selected))
            commit_worker = asyncio.create_task(asyncio.to_thread(self._commit_writing, run, job, parent, material))
            try:
                receipt = await asyncio.shield(commit_worker)
                committed = True
            except asyncio.CancelledError:
                while not commit_worker.done():
                    try:
                        await asyncio.shield(commit_worker)
                    except asyncio.CancelledError:
                        continue
                    except Exception:
                        break
                if not commit_worker.cancelled() and commit_worker.exception() is None:
                    committed = True
                raise
            result = TaskResult("succeeded", effect="committed", result_ref=digest(receipt.head.key),
                                receipt_ref=receipt.operation_id, operation_id=receipt.operation_id)
        except BaseException:
            if completion is not None and not committed:
                self.gateway.ledger.discard(completion.call_id)
            raise
        # 内联衍生保存放在正文提交事务与 BaseException 分支之外：即便衍生校验失败，
        # 正文和模型回执都保持落库完整，由后续 DERIVE_KIND 异步补提兜底。
        if parent is None and inline_derivatives and raw_inline_derivatives is not None:
            await asyncio.to_thread(self._try_save_inline_derivatives, job, receipt, raw_inline_derivatives)
        if parent is None and job.target.key.kind is JournalKind.DIARY:
            await asyncio.to_thread(self._record_diary_dream_fragment, job, material, receipt)
        # 推送放在事务与这个 except 之外：日记已经提交，旁路推送既不能回滚它，也不
        # 该借 ``BaseException`` 分支丢掉这次模型调用的回执。
        await self._push_completed(job, material, receipt)
        return result

    def _record_diary_dream_fragment(self, job, material, receipt):
        """Seed the dream fragment pool with a grounded daily diary impression."""
        if not isinstance(material, JournalDraft):
            return
        try:
            from companion_v2.role_work.life.dream_fragments import (
                DreamFragmentPool,
                dream_owner_key,
                extract_fragment_snippet,
                read_role_mood_valence,
            )

            snippet = extract_fragment_snippet(material.summary or material.body)
            if not snippet:
                return
            valence = read_role_mood_valence(self.runtime, job.context)
            weight = round(min(2.0, 1.1 + abs(valence) * 0.45), 4)
            observed_at = receipt.head.updated_at or self.tasks.now()
            DreamFragmentPool(self.runtime).add_fragment(
                dream_owner_key(job.context),
                text=snippet,
                source_kind="diary",
                at=observed_at,
                base_weight=weight,
                valence=valence,
                fragment_id=f"diary-{job.target.key.local_date}-r{receipt.head.revision}",
            )
        except (NameError, UnboundLocalError):
            raise
        except Exception as error:  # noqa: BLE001 - diary is already committed
            logger.warning(
                "[CompanionV2] 写入日记梦境碎片失败 date=%s error_type=%s",
                job.target.key.local_date,
                type(error).__name__,
            )

    def _try_save_inline_derivatives(self, job, receipt, raw_derivatives):
        """Persist valid inline derivatives with strict provenance; failure leaves the body intact."""
        try:
            entry = self.journal.get(job.target.key)
            expected_ref = JournalRef(receipt.head.key, receipt.head.revision)
            if entry.reference != expected_ref:
                return False
            derivatives = parse_derivatives_value(raw_derivatives, entry)
            self.journal.save_derivatives(
                derivatives,
                expected_revision=0,
                operation_id="journal-inline-derive-" + digest([receipt.operation_id, entry.reference]),
            )
            return True
        except Exception as error:
            logger.warning(
                "[CompanionV2] 私人书写内联衍生校验未通过，保留正文并等待独立提取 kind=%s date=%s error_type=%s",
                job.target.key.kind.value,
                job.target.key.local_date,
                type(error).__name__,
            )
            return False

    async def _push_completed(self, job, material, receipt):
        """把刚提交的日记／梦境推给对外表达记忆的一方；失败不影响这次书写。

        只推真正的日期（``parent is None``）：派生材料（摘要、梦境碎片、连续性）
        是对已有日记的再加工，不是角色又过了一天；照推只会让记忆库里多出同一件事
        的第二种说法。这也是本链路唯一的推送点——``_generate`` 是日记与梦境共同
        的落地处，日常书写与睡醒书写都从这里完成一次。
        """

        if job.parent is not None or not isinstance(material, JournalDraft):
            return
        key, head = job.target.key, receipt.head
        dream = key.kind is JournalKind.DREAM
        content = persona_life_content(material, key.local_date)
        if not content:
            return
        scope = getattr(job.context, "scope", None)
        role = getattr(getattr(job.context, "role_binding", None), "role", None)
        platform = sanitize_memory_push_id(getattr(scope, "platform", None), limit=80)
        owner_bot_id = sanitize_memory_push_id(getattr(scope, "account_id", None) or getattr(scope, "bot_id", None))
        bot_id = sanitize_memory_push_id(getattr(scope, "bot_id", None))
        role_id = sanitize_memory_push_id(getattr(role, "subject_id", None))
        metadata = [
            ("journal_kind", key.kind.value),
            ("local_date", key.local_date),
            ("journal_revision", head.revision),
            ("writing_origin", material.origin.value),
            ("form", material.form),
            ("recall", material.recall.value if material.recall is not None else ""),
            ("event_type", "dream" if dream else "diary"),
            ("action_label", "做梦" if dream else "写日记"),
            ("query_anchors", list(DREAM_ANCHORS if dream else DIARY_ANCHORS)),
        ]
        if owner_bot_id:
            metadata.append(("owner_bot_id", owner_bot_id))
        if bot_id:
            metadata.append(("bot_id", bot_id))
        if role_id:
            metadata.append(("role_id", role_id))
        record = MemoryPushRecord(
            # 身份只取持久身份（角色/日期/种类 + 修订号）：重复推送同一次书写时
            # 牢插件按 memory_id 更新同一条记忆，而改写过的那一版是另一条修订。
            memory_id=push_memory_id(PUSH_PERSONA_LIFE, "journal", key, head.revision),
            content=content,
            kind=PUSH_PERSONA_LIFE,
            scope="unknown",
            # 角色日记本来也不属于某一个聊天窗口，保留角色级稳定命名空间，
            # 同时通过 platform / owner_bot_id / role_id 补齐归属。
            session_id="private_companion_v2:journal:" + key.kind.value,
            platform=platform,
            occurred_at=head.updated_at.isoformat() if head.updated_at is not None else "",
            tags=("journal", key.kind.value, "persona_life"),
            metadata=tuple(metadata),
            confidence=0.82 if dream else 0.86,
            importance=0.5 if dream else 0.52,
            context=job.context,
            visibility="bot_self",
        )
        await push_memory(self.memory_push, record)

    @property
    def active_handles(self):
        workers = self.runner.active_handles if self.runner else ()
        return workers + tuple("journal-invocation-" + str(id(task)) for task in self._invocations)

    async def close(self):
        self._closed = True
        if self.runner is not None:
            await self.runner.close()
        if self._invocations:
            await asyncio.wait(tuple(self._invocations), timeout=0.25)
