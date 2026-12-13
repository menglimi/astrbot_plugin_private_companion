"""Expose the current private role's existing reading activities."""

import asyncio

from companion_v2.execution.models import TaskError, encode
from companion_v2.foundation.refs import ScopeKind
from companion_v2.model_gateway.models import ToolSpec
from companion_v2.role_work.life.configuration import GROUP, target_for
from companion_v2.role_work.models import RoleActivityState as State
from companion_v2.role_work.reader import READ_ACTION, READ_KIND

from .core_reply_tool_execution import executor_for


LIST = ToolSpec(
    "role.bookshelf.list",
    "查看自己的书架和真实阅读进度。对方说放了书、导入了书，或问读到哪里时先查。知道书名可用 query 查询。",
    encode({"type": "object", "properties": {"query": {"type": "string", "maxLength": 160}},
            "additionalProperties": False}),
)
START = ToolSpec(
    "role.bookshelf.start",
    "决定现在阅读时，用书架查到的 next_activity_id 开读下一段。成功后可说已开始，读完以书架进度为准。"
    "按本轮真实约定标明谁决定现在读、谁选了这本书。自己主动决定填 role，对方明确要求填 user，"
    "无法判断填 unknown。对方把书放上书架本身不代表要求你阅读。",
    encode({"type": "object", "properties": {
        "activity_id": {"type": "string", "minLength": 1, "maxLength": 128},
        "schedule_source": {"type": "string", "enum": ["role", "user", "unknown"], "description": "谁决定现在开读。"},
        "selection_source": {"type": "string", "enum": ["role", "user", "unknown"], "description": "谁选定这本书。"},
    }, "required": ["activity_id"], "additionalProperties": False}),
)
SHELF_LIMIT = 8


def bookshelf_catalog(app, context):
    if context.scope.kind is not ScopeKind.PRIVATE or getattr(app, "life_runtime", None) is None:
        return ()
    at = app.tasks.now()
    if not app.tasks.check_context_access(context, action="role.life.read", observed_at=at).is_success:
        return ()
    config = app.configuration.read(context.actor, target=target_for(context), group_id=GROUP, observed_at=at)
    flags = config.unwrap().values if config.is_success else {}
    if (flags.get("role.life.enabled") and flags.get("role.life.reading_enabled")
            and READ_KIND in app.gateway.router.profiles
            and all(app.tasks.check_context_access(context, action=action, observed_at=at).is_success
                    for action in ("role.life.run", READ_ACTION))):
        return LIST, START
    return (LIST,)


def _title(activity):
    return activity.description.rsplit(" · ", 1)[0]


def _books(life, context, *, source=None):
    at = life.app.tasks.now()
    books = {}
    for activity in life.activities():
        work = activity.work
        if (work.kind == "reading" and activity.state is not State.CANCELLED
                and work.source.scope == life.context.scope
                and (source is None or work.source == source)):
            books.setdefault(work.source, []).append(activity)
    visible = {}
    for original, chapters in books.items():
        chapters.sort(key=lambda activity: (activity.work.start_offset, activity.activity_id))
        source_access = life.app.role_journal.sources.validate_reference_for_audience(
            original, recipient=context.actor.subject, observed_at=at,
            expected_content_hash=chapters[0].work.content_hash,
        )
        if source_access.is_success:
            visible[original] = chapters
    return visible


def _next_part(chapters, life):
    part = next((a for a in chapters if a.state in (State.PLANNED, State.PAUSED)), None)
    if part is not None and part.state is State.PAUSED and life.reading_unsettled(part):
        return None
    return part


def _list_books(app, context, life, query):
    with app.runtime.read_snapshot():
        catalog = bookshelf_catalog(app, context)
        if LIST not in catalog:
            raise TaskError("bookshelf_unavailable", "the current private shelf is unavailable")
        books = _books(life, context)
        reading = any(activity.state is State.ACTIVE for chapters in books.values() for activity in chapters)
        matched = [(source, chapters) for source, chapters in books.items() if query in _title(chapters[0]).casefold()]
        matched.sort(key=lambda book: (book[0].issued_at, book[0].source_id), reverse=True)
        shown = matched[:SHELF_LIMIT]
        progress = app.role_life.book_progress_for_sources(
            life.owner, life.context.scope, (source.source_id for source, _ in shown),
            observed_at=app.tasks.now(),
        )
        items = []
        for source, chapters in shown:
            upcoming = _next_part(chapters, life) if START in catalog and not reading else None
            book_progress = progress.get(source.source_id, {})
            items.append({
                "title": _title(chapters[0]), "completed_segments": book_progress.get("completed", 0),
                "total_segments": book_progress.get("total", len(chapters)),
                "reading_now": any(activity.state is State.ACTIVE for activity in chapters),
                "next_activity_id": upcoming.activity_id if upcoming is not None else None,
            })
    return {"state": "succeeded", "effect": "none", "books": items, "more": len(matched) > len(items)}


async def execute_core_bookshelf(session, wrapper, call_id, action, arguments):
    app, context = session.application, session.context
    pending = session.prepared.get("native_maintenance_future")
    life = app.life_runtime.routines.get(context.key)
    if pending is not None and (life is None or life.instruction != session.prepared["instruction"]):
        await asyncio.shield(pending)
        life = app.life_runtime.routines.get(context.key)
    if action == LIST.action:
        life = life or app.life_runtime.for_context(context)
        query = arguments.get("query", "").strip().strip("《》").strip().casefold()
        return await asyncio.to_thread(_list_books, app, context, life, query)

    if life is None or life.instruction != session.prepared["instruction"] or life.guard is None:
        raise TaskError("bookshelf_reader_not_ready", "the original private reading routine is not ready")
    await life.preflight()
    await session.authorize(wrapper)

    saved = None

    def start(operation_id):
        nonlocal saved
        if START not in bookshelf_catalog(app, context):
            raise TaskError("bookshelf_start_unavailable", "reading is unavailable in this conversation")
        activity = life.activity(arguments["activity_id"])
        if activity.work.kind != "reading":
            raise TaskError("bookshelf_book_unavailable", "choose an item from the current bookshelf")
        chapters = _books(life, context, source=activity.work.source).get(activity.work.source, ())
        if _next_part(chapters, life) != activity:
            raise TaskError("bookshelf_book_changed", "look up the current next segment again")
        saved = life.prepare_reading(activity.activity_id, expected_revision=activity.revision, request_id=operation_id)
        return {"state": "succeeded", "effect": "committed", "operation_id": operation_id,
                "reading_state": "started", "title": _title(saved)}

    def commit():
        receipt = executor_for(app).local(session, call_id, action, arguments, start)
        return receipt, saved

    return await life.commit_reading_start(arguments["activity_id"], commit)
