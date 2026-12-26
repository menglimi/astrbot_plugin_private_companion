"""Supervised book-cover image generation for native Content works."""

from __future__ import annotations

import asyncio
from datetime import timedelta
import hashlib
import logging

from companion_v2.conversation.content.cover_assets import MAX_COVER_BYTES, fit_cover_bytes
from companion_v2.execution.models import (
    Lane,
    ProviderBinding,
    SideEffect,
    TaskDefinition,
    TaskError,
    TaskRegistration,
    TaskResult,
    TaskSpec,
    digest,
    require,
)
from companion_v2.execution.runner import ExactTaskRunner
from companion_v2.execution.service import outcome
from companion_v2.foundation.refs import ScopeKind
from companion_v2.references.prompt_authoring import author_scene_image_prompt, detect_image_prompt_mode
from companion_v2.storage.image_payloads import store_image


KIND = "content.work.cover"
CALL_ID = "content-work-cover"
TASK_PREFIX = CALL_ID + "-"
INVOCATION_PREFIX = "content-work-cov-"
TIMEOUT = 180
MAX_PROMPT_CHARS = 1200
logger = logging.getLogger(__name__)


def build_cover_prompt(*, title: str, work_type: str = "", body: str = "") -> str:
    """Build a concise pure-visual book cover prompt without text or watermarks."""
    clean_title = " ".join(str(title or "").split())[:80]
    clean_type = " ".join(str(work_type or "").split())[:40]
    excerpt = " ".join(str(body or "").split())[:280]
    parts = []
    if clean_title and clean_type:
        parts.append(f'Book cover illustration for a {clean_type} work titled "{clean_title}".')
    elif clean_title:
        parts.append(f'Book cover illustration for a literary work titled "{clean_title}".')
    elif clean_type:
        parts.append(f"Book cover illustration for a {clean_type} literary work.")
    else:
        parts.append("Literary book cover illustration.")
    if excerpt:
        parts.append(f"Atmosphere and visual motif inspired by: {excerpt}")
    parts.append(
        "Pure visual artwork, expressive lighting, clean editorial composition, no text, no letters, no watermark."
    )
    return " ".join(parts)[:MAX_PROMPT_CHARS]


class WorkCoverGenerator:
    """Generate one book cover image via the host's native Image route."""

    def __init__(self, runtime):
        self.runtime = runtime
        self.port = None
        self.quota = None
        self.app = None
        self.runner = None
        self._pending = {}
        self._results = {}
        self.closed = False
        self.registrations = (
            TaskRegistration(
                TaskDefinition(
                    KIND,
                    KIND,
                    "extension.tool.invoke",
                    Lane.BACKGROUND,
                    side_effect=SideEffect.EXTERNAL_NETWORK,
                    binding=ProviderBinding(KIND, "host.image", "1", "content-work-cover-v1"),
                    timeout_seconds=TIMEOUT,
                    max_attempts=1,
                    concurrency=1,
                ),
                self.validate,
            ),
        )

    def attach(self, app):
        self.app = app
        self.quota = getattr(getattr(app, "messages", None), "image_quota", None)
        self.runner = ExactTaskRunner(
            app.tasks,
            frozenset({KIND}),
            self._generate,
            waiting=app.background_waiting,
        )

    def _route(self, context):
        if self.closed or self.port is None or self.app is None or self.runner is None:
            return None
        if getattr(self.app, "state", "") != "running":
            return None
        if getattr(getattr(context, "scope", None), "kind", None) is not ScopeKind.PRIVATE:
            return None
        route = getattr(self.port, "role_image_route", None)
        if not callable(route):
            return None
        return route(context, None)

    def available(self, context, at=None) -> bool:
        if self._route(context) is None:
            return False
        if self.quota is not None:
            observed = at or (self.app.now() if callable(getattr(self.app, "now", None)) else self.app.tasks.now())
            try:
                self.quota.admit_proactive(context, observed)
            except TaskError:
                return False
        return True

    @outcome
    def validate(self, spec, at):
        self.app.require_running()
        if self.closed:
            raise TaskError("work_cover_closed", "work cover generator is closed")
        if spec.task_id not in self._pending:
            raise TaskError("work_cover_unavailable", "work cover request is no longer active")
        return True

    async def generate(
        self,
        context,
        *,
        work_id: str,
        version_id: str,
        title: str,
        work_type: str = "",
        body: str = "",
        operation_key: str,
    ) -> dict | None:
        """Generate and store one cover asset; return None on any unavailability or failure."""
        prompt = build_cover_prompt(title=title, work_type=work_type, body=body)
        if not prompt:
            return None
        if self._route(context) is None:
            logger.info("[CompanionV2] 作品封面跳过：生图路由未就绪 work_id=%s version_id=%s", work_id, version_id)
            return None
        at = self.app.now() if callable(getattr(self.app, "now", None)) else self.app.tasks.now()
        if self.quota is not None:
            try:
                self.quota.admit_proactive(context, at)
            except TaskError as error:
                logger.warning(
                    "[CompanionV2] 作品封面跳过：配额受限 work_id=%s code=%s",
                    work_id,
                    error.code,
                )
                return None
        suffix = digest([context.key, work_id, version_id, operation_key])
        task_id = TASK_PREFIX + suffix
        invocation_id = INVOCATION_PREFIX + suffix
        if self.runtime.read_one("SELECT 1 FROM execution_tasks WHERE task_id=?", (task_id,)) is not None:
            return self._results.get(task_id)
        self._pending[task_id] = prompt
        try:
            with self.runtime.transaction():
                require(
                    self.app.tasks.submit(
                        TaskSpec(
                            task_id,
                            context,
                            KIND,
                            invocation_id,
                            operation_key,
                            at,
                            at + timedelta(seconds=TIMEOUT),
                        )
                    )
                )
            run_outcome = await self.runner.run(context, task_id)
            if not run_outcome.is_success:
                logger.warning(
                    "[CompanionV2] 作品封面生成降级 work_id=%s version_id=%s code=%s",
                    work_id,
                    version_id,
                    run_outcome.failure.code,
                )
                return None
            return self._results.pop(task_id, None)
        except Exception as error:  # noqa: BLE001 - cover generation degrades cleanly and never blocks authoring
            logger.warning(
                "[CompanionV2] 作品封面生成降级 work_id=%s version_id=%s error_type=%s",
                work_id,
                version_id,
                type(error).__name__,
            )
            return None
        finally:
            self._pending.pop(task_id, None)
            self._results.pop(task_id, None)

    async def _generate(self, run):
        spec = run.task.spec
        context = spec.context
        at = self.app.now() if callable(getattr(self.app, "now", None)) else self.app.tasks.now()
        raw_prompt = self._pending[spec.task_id]
        if self.quota is not None:
            self.quota.admit_proactive(context, at)
        prompt = raw_prompt
        try:
            if detect_image_prompt_mode(app=self.app, port=self.port, context=context, operation="generate").is_tag_based:
                authored = await author_scene_image_prompt(
                    app=self.app,
                    port=self.port,
                    context=context,
                    scene_prompt=raw_prompt,
                    include_character=False,
                    role_profile={},
                    persona="",
                    identity=None,
                    at=at,
                    source="content_work_cover",
                )
                if authored and getattr(authored, "prompt", ""):
                    prompt = authored.prompt
        except Exception:  # noqa: BLE001 - tag authoring fallback keeps raw visual prompt
            prompt = raw_prompt
        result = await self.port.generate_role_image(
            run,
            prompt,
            None,
            invocation_id=spec.request_ref,
            call_id=CALL_ID,
            subject_mode="scene_only",
        )
        asset = None
        if result.state == "succeeded" and result.effect == "committed":
            run.validate()
            asset = await asyncio.to_thread(self._store_cover, spec, result)
        if asset is None:
            logger.warning(
                "[CompanionV2] 作品封面未入库 task=%s state=%s code=%s",
                spec.task_id, result.state, result.error_code or "work_cover_missing_image",
            )
            if result.effect == "not_committed" and result.receipt_ref:
                return TaskResult("failed", effect="not_committed", receipt_ref=result.receipt_ref)
            return TaskResult("uncertain", effect="unknown", receipt_ref=result.receipt_ref)
        with self.runtime.transaction():
            run.validate()
            run.record_operation(result.operation_id)
            self._results[spec.task_id] = asset
        return TaskResult(
            "succeeded",
            effect="committed",
            result_ref=spec.request_ref,
            operation_id=result.operation_id,
            receipt_ref=result.receipt_ref,
        )

    def _store_cover(self, spec, result):
        if result.images:
            captured = result.images[0]
            descriptor = captured.descriptor
            raw, mime = captured.content, descriptor.mime_type
            width, height = descriptor.width, descriptor.height
        elif result.error_code == "host_image_limit" and result.operation_id and result.receipt_ref:
            # Chat intake is limited to 5 MiB. Only the native owner may recover the
            # original, bound to this exact cover task, operation and receipt.
            original = self.port.read_work_cover_image(spec, result.operation_id, result.receipt_ref)
            if original is None:
                return None
            metadata, raw = original
            if (metadata["operation_id"] != result.operation_id or metadata["frame_count"] != 1
                    or metadata["sha256"] != hashlib.sha256(raw).hexdigest()):
                raise TaskError("work_cover_invalid", "cover does not match its static image receipt")
            raw, mime, width, height = fit_cover_bytes(
                raw, metadata["media_type"], metadata["width"], metadata["height"], max_bytes=MAX_COVER_BYTES,
            )
        else:
            return None
        content_hash = hashlib.sha256(raw).hexdigest()
        marker = store_image(self.runtime.data_root, raw, mime_type=mime)
        return {
            "asset_id": "work-cover-" + content_hash[:24],
            "owner": "image.native",
            "content_hash": content_hash,
            "marker": marker.decode("ascii"),
            "mime_type": mime,
            "width": width,
            "height": height,
            "size_bytes": len(raw),
        }

    @property
    def active_handles(self):
        return self.runner.active_handles if self.runner is not None else ()

    def cancel_running(self):
        self.closed = True

    async def close(self):
        self.cancel_running()
        if self.runner is not None:
            await self.runner.close()


__all__ = ["CALL_ID", "KIND", "WorkCoverGenerator", "build_cover_prompt"]
