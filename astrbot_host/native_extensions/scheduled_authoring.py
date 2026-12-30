"""Run existing native authoring against an authorized calendar occurrence."""

import asyncio
from datetime import datetime, timedelta, timezone
import json
import logging
import sqlite3
import time
from types import SimpleNamespace

from astrbot_host.content_access import ensure_content_access
from companion_v2.content.models import (
    Call,
    Chapter,
    ContentError,
    JsonObject,
    Origin,
    WorkOwner,
    digest as content_digest,
    manuscript as content_manuscript,
)
from companion_v2.content.service import ContentService
from companion_v2.conversation.content.access import document, owner_for
from companion_v2.conversation.content.authoring_service import (
    effective_settings,
    normalize_direction_prompt,
)
from companion_v2.conversation.content.authoring_tasks import DRAFT_KIND
from companion_v2.conversation.content.cover_assets import ContentCoverService
from companion_v2.conversation.content.library import (
    catalogue,
    check_audience,
    manuscript,
)
from companion_v2.conversation.foreground import (
    BackgroundPromptTrigger,
    PromptRequest,
    SealedForegroundContext,
)
from companion_v2.execution.models import TaskError, digest, encode, require, stamp
from companion_v2.foundation.outcome import Outcome
from companion_v2.role_work.life.calendar_work import (
    require_window,
    reserve_routine_slot,
    routine_for,
)


logger = logging.getLogger(__name__)


class ScheduledAuthoring:
    BLOCKED_LOG_INTERVAL_SECONDS = 300.0
    BLOCKED_LOG_MAX_KEYS = 256
    MAX_SLOT_ATTEMPTS = 3
    RETRY_COOLDOWN_SECONDS = 300
    NEW_WORK_COOLDOWN_SECONDS = 24 * 3600
    RETRYABLE_FAILURE_CODES = frozenset({
        "content_authoring_output",
        "content_authoring_failed",
        "content_authoring_capacity",
        "content_storage_unavailable",
        "task_lane_full",
        "model_usage_unknown",
        "provider_timeout",
        "provider_unavailable",
        "model_timeout",
    })

    @classmethod
    def is_retryable_failure(cls, code: str | None) -> bool:
        return isinstance(code, str) and code in cls.RETRYABLE_FAILURE_CODES

    @staticmethod
    def _parse_metadata(raw) -> dict:
        if not raw:
            return {}
        try:
            value = json.loads(raw)
        except (TypeError, ValueError):
            return {}
        return value if isinstance(value, dict) else {}

    def _can_retry_metadata(self, meta: dict, now: datetime) -> bool:
        if meta.get("state") != "failed":
            return False
        if not self.is_retryable_failure(meta.get("code")):
            return False
        attempts = int(meta.get("attempts") or 1)
        if attempts >= self.MAX_SLOT_ATTEMPTS:
            return False
        failed_at = meta.get("at")
        if isinstance(failed_at, str) and failed_at:
            try:
                parsed = datetime.fromisoformat(failed_at)
                if now < parsed + timedelta(seconds=self.RETRY_COOLDOWN_SECONDS):
                    return False
            except ValueError:
                pass
        return True

    def status_key(self, context) -> str:
        return "content.calendar.last:" + self.app.calendar.records.role_key(context)

    def last_run_status(self, context) -> dict | None:
        row = self.runtime.read_one(
            "SELECT value FROM runtime_metadata WHERE key=?",
            (self.status_key(context),),
        )
        if row is None:
            return None
        meta = self._parse_metadata(row["value"])
        return meta or None

    def __init__(self, consumer):
        self.consumer = consumer
        self.app = consumer.application
        self.runtime = self.app.runtime
        self._blocked_log_at: dict[tuple[str, str, str], float] = {}
        self._log_clock = time.monotonic

    def _warn_blocked(self, context, stage: str, code: str, *, window=None) -> None:
        now = self._log_clock()
        key = (getattr(context, "key", ""), stage, code)
        last = self._blocked_log_at.get(key)
        if last is not None and now - last < self.BLOCKED_LOG_INTERVAL_SECONDS:
            return
        if len(self._blocked_log_at) >= self.BLOCKED_LOG_MAX_KEYS and key not in self._blocked_log_at:
            oldest = min(self._blocked_log_at, key=self._blocked_log_at.__getitem__)
            self._blocked_log_at.pop(oldest, None)
        self._blocked_log_at[key] = now
        role = getattr(getattr(context, "role_binding", None), "role", None)
        role_id = getattr(role, "subject_id", "")
        window_id = f"{window.get('id', '')}:{window.get('sequence', '')}" if isinstance(window, dict) else "-"
        logger.warning(
            "[CompanionV2] 定时创作被阻止 stage=%s code=%s role=%s window=%s",
            stage,
            code,
            role_id,
            window_id,
        )

    def port(self):
        port = self.consumer.registry.active_service("content")
        if port is None or not isinstance(
            getattr(port, "service", None), ContentService
        ):
            raise TaskError(
                "content_provider_unavailable",
                "the native Content service is not running",
            )
        return port

    def admit(self, context, action):
        self.consumer.live()
        registry = self.consumer.registry
        declaration = self.consumer.declarations.get("content.work." + action)
        if (
            declaration is None
            or registry.current_declaration(declaration.host_tool_id) != declaration
        ):
            raise TaskError(
                "content_provider_unavailable",
                "the native Content service is not running",
            )
        port = self.port()
        at = self.app.now()
        require(
            self.app.tasks.check_context_access(
                context, action="conversation.reply", observed_at=at
            )
        )
        self.app.external.admit(declaration.descriptor, context, at)
        return port

    def ready(self, context, window=None):
        if window is not None:
            row = self.runtime.read_one(
                "SELECT value FROM runtime_metadata WHERE key=?",
                (self.key(context, window),),
            )
            if row is not None:
                meta = self._parse_metadata(row["value"])
                if not self._can_retry_metadata(meta, self.app.now()):
                    return False
        if DRAFT_KIND not in self.app.gateway.router.profiles:
            if window is not None:
                self._warn_blocked(context, "ready", "model_task_unregistered", window=window)
            return False
        if not effective_settings(self.runtime, context).enabled:
            if window is not None:
                self._warn_blocked(context, "ready", "content_authoring_disabled", window=window)
            return False
        if self.app.gateway.ledger.background_deferral(
            context, DRAFT_KIND, at=self.app.now()
        ):
            return False
        ensure_content_access(self.runtime, context, observed_at=self.app.now())
        try:
            for action in ("read", "list"):
                self.admit(context, action)
        except TaskError as error:
            if window is not None:
                self._warn_blocked(context, "ready", error.code, window=window)
            return False
        return True

    @staticmethod
    def _parse_utc_timestamp(value) -> datetime | None:
        if type(value) is not str or not value.strip():
            return None
        text = value.strip()
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        try:
            parsed = datetime.fromisoformat(text)
        except ValueError:
            return None
        return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=timezone.utc)

    @classmethod
    def _new_work_cooldown(cls, settings) -> timedelta:
        if isinstance(settings, dict) and "authoring_new_work_cooldown_hours" in settings:
            raw = settings.get("authoring_new_work_cooldown_hours")
            if type(raw) in (int, float) and raw >= 0:
                return timedelta(hours=float(raw))
        return timedelta(seconds=cls.NEW_WORK_COOLDOWN_SECONDS)

    def _latest_work_timestamp(self, works, context) -> datetime | None:
        latest = None
        for work in works:
            for field in ("candidate_at", "head_created_at", "updated_at", "created_at"):
                parsed = self._parse_utc_timestamp(work.get(field))
                if parsed is not None and (latest is None or parsed > latest):
                    latest = parsed
        try:
            last_status = self.last_run_status(context)
        except Exception:  # noqa: BLE001 - minimal test stubs may not expose runtime.read_one
            last_status = None
        if isinstance(last_status, dict):
            candidates = [last_status.get("last_written_at")]
            if last_status.get("state") == "written":
                candidates.append(last_status.get("at"))
            for raw_stamp in candidates:
                parsed = self._parse_utc_timestamp(raw_stamp)
                if parsed is not None and (latest is None or parsed > latest):
                    latest = parsed
        return latest

    def _has_active_or_future_writing_window(self, page, now_utc: datetime) -> bool:
        for item in page.get("items") or ():
            if not isinstance(item, dict) or routine_for(item) != "writing":
                continue
            end_at = self._parse_utc_timestamp(item.get("end"))
            if end_at is not None and end_at > now_utc:
                return True
        return False

    def plan_continuation(self, context, now, settings, page, *, sleep_plan):
        now_utc = now if now.tzinfo is not None else now.replace(tzinfo=timezone.utc)
        if (
            not settings["planning_enabled"]
            or page["scan_truncated"]
            or page["occurrences_truncated"]
            or self._has_active_or_future_writing_window(page, now_utc)
            or not self.ready(context)
        ):
            return None
        try:
            port = self.admit(context, "list")
            works = catalogue(
                port.service.repository.path, self.consumer.access, context
            )
            has_unfinished = any(work["needs_writing"] for work in works)
            if works and not has_unfinished:
                cooldown = self._new_work_cooldown(settings)
                latest_at = self._latest_work_timestamp(works, context)
                if latest_at is not None and now_utc < latest_at + cooldown:
                    return None
            action = "save_candidate" if has_unfinished else "create"
            self.admit(context, action)
            if has_unfinished:
                slot_title, slot_detail = None, None
            elif works:
                slot_title = "文学创作"
                slot_detail = "结合角色创作方向，写一篇新作品或连载开篇。"
            else:
                slot_title = "文学创作"
                slot_detail = "写一篇短作或新作品开篇。"
            from companion_v2.role_work.life.timezone_policy import effective_planning_timezone
            effective_tz = effective_planning_timezone(
                self.app.runtime, settings["planning_timezone"], context=context,
            )
            return reserve_routine_slot(
                self.app.calendar,
                context,
                routine="writing",
                timezone=effective_tz,
                now=now_utc,
                items=page["items"],
                sleep_plan=sleep_plan,
                title=slot_title,
                detail=slot_detail,
            )
        except (TaskError, ContentError, sqlite3.Error) as error:
            code = getattr(error, "code", type(error).__name__)
            self._warn_blocked(context, "plan_continuation", code)
            return None

    def key(self, context, window):
        return "content.calendar:" + digest(
            [
                self.app.calendar.records.role_key(context),
                window["id"],
                window["sequence"],
            ]
        )

    def operation(
        self,
        context,
        action,
        key,
        parameters,
        guard,
        *,
        administrator=False,
        **arguments,
    ):
        if (administrator and action != "adopt") or (
            not administrator and action not in ("create", "save_candidate")
        ):
            raise TaskError(
                "content_access_action", "the host path cannot use this Content action"
            )
        port = self.port() if administrator else self.admit(context, action)
        owner = WorkOwner(**owner_for(context))
        audience = document(context.audience)
        contributor = JsonObject.capture(
            {
                "kind": "role_output",
                "role": document(context.role_binding.role),
                "requested_by": document(context.actor.subject),
            }
        )
        origin = Origin(
            key,
            JsonObject.capture(
                {"schema": "companion.calendar-authoring.v1", **parameters}
            ),
            JsonObject.capture(document(context.actor)),
            JsonObject.capture(document(context.role_binding)),
            JsonObject.capture(audience),
        )

        def check():
            guard()
            current = self.port() if administrator else self.admit(context, action)
            if current is not port:
                raise TaskError(
                    "content_provider_changed", "the Content service changed"
                )

        def access(request):
            check()
            if (
                request.owner != owner
                or request.origin != origin
                or request.action != action
                or request.contributor is not None
                and request.contributor != contributor
            ):
                raise ContentError("content_host_target_mismatch")
            if request.stored_audience is not None:
                check_audience(request.stored_audience.value(), audience)
            for source in request.sources:
                self.consumer.access.reference(source.value(), context)

        # The live provider owns the original repository and version CAS.
        # This access port binds a single trusted host action instead of a chat call.
        service = ContentService(port.service.repository, SimpleNamespace(check=access))
        if action in ("create", "save_candidate"):
            arguments["contributor"] = contributor
        return getattr(service, action)(
            Call(origin, check), owner, operation_key=key, **arguments
        )

    async def run(self, life, window):
        from companion_v2.foundation.async_work import run_sqlite_work_shielded
        await life.preflight()
        context = life.context
        at = self.app.now()
        key = self.key(context, window)

        def validate():
            life.authorize()
            if (
                not life.settings["enabled"]
                or not effective_settings(self.runtime, context).enabled
            ):
                raise TaskError(
                    "content_authoring_disabled",
                    "the scheduled authoring switch changed",
                )
            if self.app.role_state.body_clock.pending_sleep(context):
                raise TaskError("life_sleeping", "the role is sleeping")
            return require_window(self.app.calendar, context, window, self.app.now())

        def _ready_validate_admit_sync():
            if not self.ready(context, window):
                return None
            validate()
            return self.admit(context, "list")

        port = await run_sqlite_work_shielded(_ready_validate_admit_sync)
        if port is None:
            return None
        path = port.service.repository.path
        works = await run_sqlite_work_shielded(catalogue, path, self.consumer.access, context)
        current = [item for item in works if item["needs_writing"]]
        title = window["title"]
        intended = [
            item for item in current if item["title"] and item["title"] in title
        ]
        current.sort(
            key=lambda item: item["candidate_at"] or item["created_at"], reverse=True
        )
        work = (intended or current or [None])[0]
        if (
            any(token in title for token in ("新作", "新篇", "新故事", "新小说"))
            and not intended
        ):
            work = None
        if work is None and "续写" in title and works:
            return None
        action = "save_candidate" if work else "create"
        self.admit(context, action)
        base, head, chapters = None, None, ()
        if work:
            head = await asyncio.to_thread(
                manuscript,
                path,
                self.consumer.access,
                context,
                work["work_id"],
                work["head_version"],
            )
            chapters = tuple(Chapter(**item) for item in head["chapters"])
            base = head
            if work["candidate_version"]:
                draft = await asyncio.to_thread(
                    manuscript,
                    path,
                    self.consumer.access,
                    context,
                    work["work_id"],
                    work["candidate_version"],
                )
                proposed = tuple(Chapter(**item) for item in draft["chapters"])
                if proposed[: len(chapters)] == chapters:
                    chapters, base = proposed, draft
                elif not {chapter.chapter_id for chapter in proposed}.intersection(
                    chapter.chapter_id for chapter in chapters
                ):
                    # Older chat tools saved only the appended paragraphs.
                    chapters, base = chapters + proposed, draft
                else:
                    raise TaskError(
                        "content_candidate_conflict",
                        "the latest candidate needs manual review",
                    )
        authoring_settings = await run_sqlite_work_shielded(
            effective_settings, self.runtime, context
        )
        direction = normalize_direction_prompt(authoring_settings.direction_prompt)
        brief_lines = [
            "按当前角色的日程进行一次私人创作。写具体的作品正文。",
            title,
        ]
        if window.get("detail"):
            brief_lines.append(window["detail"])
        if direction:
            brief_lines.append(
                "创作方向与体裁/篇幅偏好（请优先遵循其中指定的题材、体裁、语气与篇幅/连载节奏）：\n"
                + direction
            )
        if work:
            continuation_line = "继续《" + work["title"] + "》，从现有稿末尾推进一个连贯的小节。"
            if type(work["target_chars"]) is int and work["target_chars"] > 0:
                continuation_line += (
                    f"原计划约 {work['target_chars']} 字，已存约 {sum(len(c.text) for c in chapters)} 字；"
                    "接近目标时安排自然收尾。"
                )
            brief_lines.append(continuation_line)
        elif direction:
            brief_lines.append(
                "结合上述创作方向完成本次写作；若规划为长篇或连载则写出扎实开篇并将 finished 设为 false，"
                "若适合单篇完结则完整收尾并将 finished 设为 true。"
            )
        else:
            brief_lines.append(
                "可自由选择合适体裁，完成一篇结构完整的独立作品或连载开篇（留待下次续写时将 finished 设为 false）。"
            )
        brief = "\n".join(brief_lines)
        binding = BackgroundPromptTrigger(
            key, context.actor.principal, context.scope, at
        )
        request = PromptRequest(
            binding,
            life.instruction,
            SealedForegroundContext((), (), ()),
            "",
            context.role_binding,
        )
        # The durable claim precedes any model call. A restart may leave a missed
        # slot, but it cannot write the same calendar occurrence twice; bounded
        # retries only reopen explicitly retryable transient failures.
        def _claim_slot_sync():
            with self.runtime.transaction() as connection:
                existing = connection.execute(
                    "SELECT value FROM runtime_metadata WHERE key=?",
                    (key,),
                ).fetchone()
                if existing is None:
                    claimed_attempts = 1
                    connection.execute(
                        "INSERT INTO runtime_metadata(key,value) VALUES (?,?)",
                        (key, encode({"state": "running", "at": stamp(at), "attempts": claimed_attempts})),
                    )
                    return claimed_attempts
                meta = self._parse_metadata(existing["value"])
                if not self._can_retry_metadata(meta, at):
                    return None
                claimed_attempts = int(meta.get("attempts") or 1) + 1
                connection.execute(
                    "UPDATE runtime_metadata SET value=? WHERE key=?",
                    (encode({"state": "running", "at": stamp(at), "attempts": claimed_attempts}), key),
                )
                return claimed_attempts

        attempts = await run_sqlite_work_shielded(_claim_slot_sync)
        if attempts is None:
            return None
        try:
            version = (
                (
                    work["candidate_version"]
                    if base is not head
                    else work["head_version"]
                )
                if work
                else ""
            )

            def validate_write():
                self.admit(context, action)
                return validate()

            output = await self.app.authoring.draft_scheduled(
                context,
                request,
                key=key,
                deadline=datetime.fromisoformat(window["end"]),
                guard=validate_write,
                brief=brief,
                previous_text="\n\n".join(chapter.text for chapter in chapters),
                version=version,
                work_type=work["work_type"] if work else "",
            )
            await life.preflight()
            def _persist_draft_sync():
                record = validate()
                if record["revision"] != window["revision"]:
                    raise TaskError(
                        "life_schedule_changed",
                        "the original plan changed while the model was writing",
                    )
                if work:
                    latest = next(
                        (
                            item
                            for item in catalogue(path, self.consumer.access, context)
                            if item["work_id"] == work["work_id"]
                        ),
                        None,
                    )
                    if latest is None or (
                        latest["head_version"],
                        latest["candidate_version"],
                    ) != (work["head_version"], work["candidate_version"]):
                        raise TaskError(
                            "content_candidate_conflict",
                            "another revision arrived during writing",
                        )
                finished = output.finished
                if work and type(work["target_chars"]) is int:
                    finished = (
                        finished
                        and sum(len(c.text) for c in chapters) + len(output.body)
                        >= work["target_chars"]
                    )
                parameters = {
                    "window": window["id"],
                    "sequence": window["sequence"],
                    "finished": finished,
                    "scheduled_serial": not finished,
                }
                source_docs = []
                for item in record["sources"]:
                    reference = self.consumer.access.reference(item, context)
                    source_docs.append(JsonObject.capture(document(reference)))
                if work and base is not head:
                    for item in base["sources"]:
                        source_docs.append(JsonObject.capture(item))
                if work:
                    arguments = {
                        "work_id": work["work_id"],
                        "base_revision": work["revision"],
                        "base_version": work["head_version"],
                        "chapters": chapters
                        + (
                            Chapter(
                                "continuation-" + digest(key)[:24], output.body, "续写"
                            ),
                        ),
                    }
                else:
                    title = output.title[:200]
                    arguments = {
                        "title": title,
                        "work_type": output.work_type[:80],
                        "chapters": (Chapter("chapter-1", output.body, title),),
                    }
                receipt = self.operation(
                    context,
                    action,
                    key,
                    parameters,
                    validate_write,
                    sources=tuple(source_docs),
                    **arguments,
                )
                written_chapters = arguments["chapters"]
                basis_hash = content_digest(content_manuscript(written_chapters))
                work_title = work["title"] if work else arguments["title"]
                work_type = work["work_type"] if work else arguments["work_type"]
                head_version = receipt.version_id if action == "create" else work["head_version"]
                return receipt, basis_hash, work_title, work_type, head_version

            receipt, basis_hash, work_title, work_type, head_version = await run_sqlite_work_shielded(
                _persist_draft_sync
            )
            cover_association = await self._maybe_attach_cover(
                context,
                work_id=receipt.work_id,
                version_id=receipt.version_id,
                basis_hash=basis_hash,
                title=work_title,
                work_type=work_type,
                body=output.body,
                head_version=head_version,
                operation_key=key,
            )
            finished_at = stamp(self.app.now())
            result = {
                "state": "written",
                "work_id": receipt.work_id,
                "version_id": receipt.version_id,
                "operation_id": receipt.operation_id,
                "attempts": attempts,
                "at": finished_at,
            }
            if cover_association is not None and isinstance(cover_association.asset, dict):
                result["cover_asset_id"] = cover_association.asset.get("asset_id")
        except (TaskError, ContentError, sqlite3.Error) as error:
            finished_at = stamp(self.app.now())
            result = {
                "state": "failed",
                "code": getattr(error, "code", "content_storage_unavailable"),
                "attempts": attempts,
                "at": finished_at,
            }
            self._warn_blocked(context, "run", result["code"], window=window)
        def _finalize_slot_sync():
            last_written_at = result["at"] if result["state"] == "written" else None
            if last_written_at is None:
                try:
                    previous_status = self.last_run_status(context)
                except Exception:  # noqa: BLE001 - best-effort preservation of prior written timestamp
                    previous_status = None
                if isinstance(previous_status, dict):
                    last_written_at = previous_status.get("last_written_at") or (
                        previous_status.get("at") if previous_status.get("state") == "written" else None
                    )
            summary = {
                "state": result["state"],
                "code": result.get("code"),
                "work_id": result.get("work_id"),
                "window_title": str(window.get("title") or "")[:120],
                "attempts": attempts,
                "retryable": result["state"] == "failed" and self.is_retryable_failure(result.get("code")) and attempts < self.MAX_SLOT_ATTEMPTS,
                "at": result["at"],
            }
            if last_written_at:
                summary["last_written_at"] = last_written_at
            with self.runtime.transaction() as connection:
                connection.execute(
                    "UPDATE runtime_metadata SET value=? WHERE key=?", (encode(result), key)
                )
                connection.execute(
                    "INSERT INTO runtime_metadata(key,value) VALUES (?,?) "
                    "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                    (self.status_key(context), encode(summary)),
                )

        await run_sqlite_work_shielded(_finalize_slot_sync)
        if result["state"] == "failed":
            return Outcome.failed(
                result["code"], "the calendar writing slot did not save a version"
            )
        return Outcome.success(result)

    async def _maybe_attach_cover(
        self,
        context,
        *,
        work_id: str,
        version_id: str,
        basis_hash: str,
        title: str,
        work_type: str,
        body: str,
        head_version: str,
        operation_key: str,
    ):
        """Generate and bind a version cover when cover_enabled is true; degrade cleanly on any failure."""
        try:
            cover_service = ContentCoverService(self.runtime, context=context)
            cover_settings = cover_service.settings()
            if not cover_settings.get("cover_enabled"):
                return None
            max_covers = int(cover_settings.get("max_covers_per_work") or 2)
            existing = cover_service.list_for_version(work_id, version_id, purpose="cover")
            if len(existing) >= max_covers:
                return None
            if head_version == version_id:
                active = [
                    item for item in cover_service.list(work_id)
                    if item.purpose == "cover" and item.state == "active"
                ]
                if len(active) >= max_covers:
                    return None
            generator = getattr(self.app, "work_covers", None)
            if generator is None:
                logger.info(
                    "[CompanionV2] 作品封面跳过：生图组件未装配 work_id=%s version_id=%s",
                    work_id,
                    version_id,
                )
                return None
            if not generator.available(context, at=self.app.now()):
                logger.info(
                    "[CompanionV2] 作品封面跳过：生图能力未开启或路由不可用 work_id=%s version_id=%s",
                    work_id,
                    version_id,
                )
                return None
            asset = await generator.generate(
                context,
                work_id=work_id,
                version_id=version_id,
                title=title,
                work_type=work_type,
                body=body,
                operation_key=operation_key,
            )
            if not isinstance(asset, dict) or not asset.get("asset_id"):
                return None
            return cover_service.associate(
                work_id=work_id,
                version_id=version_id,
                basis_hash=basis_hash,
                purpose="cover",
                asset=asset,
                at=self.app.now(),
                settings=cover_settings,
                head_version=head_version,
            )
        except Exception as error:  # noqa: BLE001 - cover failure must never block or undo a saved manuscript
            logger.warning(
                "[CompanionV2] 作品封面生成或绑定失败，已降级为无封面 work_id=%s version_id=%s code=%s",
                work_id,
                version_id,
                getattr(error, "code", type(error).__name__),
            )
            return None
