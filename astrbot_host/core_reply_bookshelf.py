"""Private-chat bookshelf inspection and reading-progression tools.

Exposes two strictly private-chat tools backed by the real ``role_life``
reading ledger and ``life_runtime``:
- ``life.bookshelf.list`` (read-only): lists real non-revoked books on the
  role's bookshelf with authentic segment progress and completed reflections
  only (never fabricates titles or exposes unread raw text).
- ``life.bookshelf.read_next`` (effectful): starts reading the next unread
  segment of a real book via ``RoleLifeRuntime.start_reading``, honoring all
  existing role-life authorization, sleep, active-reading, and source-integrity
  guards.
"""

from __future__ import annotations

from typing import Any

from companion_v2.execution.models import TaskContext, TaskError, encode, require
from companion_v2.foundation.refs import RoleOwnerRef, ScopeKind
from companion_v2.model_gateway.models import ToolSpec
from companion_v2.role_work.life.configuration import GROUP as LIFE_CONFIG_GROUP, target_for as life_target_for, values as life_values
from companion_v2.role_work.models import RoleActivityState as State


BOOKSHELF_LIST_ACTION = "life.bookshelf.list"
BOOKSHELF_READ_NEXT_ACTION = "life.bookshelf.read_next"
BOOKSHELF_ACTIONS = frozenset({BOOKSHELF_LIST_ACTION, BOOKSHELF_READ_NEXT_ACTION})

BOOKSHELF_LIST_SPEC = ToolSpec(
    BOOKSHELF_LIST_ACTION,
    "查看当前私聊角色阅读书架上真实存在的书籍及阅读进度（只读，不编造书目或未读正文）。",
    encode({
        "type": "object",
        "properties": {
            "include_completed": {
                "type": "boolean",
                "description": "是否包含已全部读完的书，默认 true。",
            },
            "limit": {
                "type": "integer",
                "minimum": 1,
                "maximum": 50,
                "description": "最多返回的书籍数量（1-50，默认 20）。",
            },
        },
        "additionalProperties": False,
    }),
)

BOOKSHELF_READ_NEXT_SPEC = ToolSpec(
    BOOKSHELF_READ_NEXT_ACTION,
    "在私聊中自主开启书架上某本真实书籍的下一段未读内容阅读（需先确认书架存在该书；"
    "若正在睡眠、已在阅读或该书已读完会如实返回状态，绝不编造未读内容）。",
    encode({
        "type": "object",
        "properties": {
            "book_id": {
                "type": "string",
                "minLength": 1,
                "maxLength": 160,
                "description": "由 life.bookshelf.list 返回的精确 book_id。",
            },
            "title": {
                "type": "string",
                "minLength": 1,
                "maxLength": 160,
                "description": "未提供 book_id 时，可按书名选择书架上的书。",
            },
        },
        "additionalProperties": False,
    }),
)

_STATE_SORT_PRIORITY = {
    "reading": 0,
    "in_progress": 1,
    "unread": 2,
    "completed": 3,
}


def bookshelf_available(application: Any, context: TaskContext) -> bool:
    """Return True when private-chat bookshelf tools may be offered for ``context``."""
    if not isinstance(context, TaskContext) or context.scope.kind is not ScopeKind.PRIVATE:
        return False
    return (
        getattr(application, "role_life", None) is not None
        and getattr(application, "life_runtime", None) is not None
    )


def _require_private_bookshelf_context(application: Any, context: TaskContext) -> RoleOwnerRef:
    if not isinstance(context, TaskContext) or context.scope.kind is not ScopeKind.PRIVATE:
        raise TaskError("life_scope_invalid", "bookshelf tools are only available in private chat")
    if context.audience.recipients != (context.actor.subject,):
        raise TaskError("private_result_required", "bookshelf tools require the original private audience")
    if getattr(application, "role_life", None) is None or getattr(application, "life_runtime", None) is None:
        raise TaskError("life_unavailable", "role bookshelf service is unavailable")
    return RoleOwnerRef(
        context.scope.installation_id,
        context.scope.bot_id,
        context.role_binding.role.subject_id,
    )


def _book_title_from_description(description: str, fallback: str) -> str:
    if isinstance(description, str) and description.strip():
        head = description.split(" · ", 1)[0].strip()
        if head:
            return head
    return fallback


def _collect_reading_books(
    application: Any,
    context: TaskContext,
    *,
    owner: RoleOwnerRef,
    now: Any,
    routine_context_key: str | None = None,
) -> list[dict[str, Any]]:
    """Collect real non-revoked reading books and exact segment progress for ``(owner, scope)``."""
    role_life = application.role_life
    journal = getattr(application, "role_journal", None)
    sources = getattr(journal, "sources", None) if journal is not None else None
    allowed_context_keys = {context.key}
    if routine_context_key:
        allowed_context_keys.add(routine_context_key)

    grouped: dict[str, list[Any]] = {}
    source_valid_cache: dict[str, bool] = {}
    cursor = None
    while True:
        page = role_life.activities_for_role(owner, limit=100, after_id=cursor)
        for activity in page:
            if activity.scope != context.scope or activity.work is None:
                continue
            if activity.work.kind != "reading" or activity.work.source is None:
                continue
            source = activity.work.source
            book_id = source.source_id
            if book_id not in source_valid_cache:
                if sources is not None:
                    check = sources.validate_reference_for_audience(
                        source,
                        recipient=context.actor.subject,
                        observed_at=now,
                    )
                    source_valid_cache[book_id] = check.is_success
                else:
                    source_valid_cache[book_id] = True
            if not source_valid_cache[book_id]:
                continue
            grouped.setdefault(book_id, []).append(activity)
        if len(page) < 100:
            break
        cursor = page[-1].activity_id

    books: list[dict[str, Any]] = []
    for book_id, segments in grouped.items():
        segments.sort(
            key=lambda item: (
                item.work.start_offset if item.work.start_offset is not None else 0,
                item.work.end_offset if item.work.end_offset is not None else 0,
                item.activity_id,
            )
        )
        title = _book_title_from_description(segments[0].description, book_id)
        total_parts = len(segments)
        completed_segments = [
            seg for seg in segments if seg.state is State.COMPLETED and seg.reading is not None
        ]
        completed_parts = len(completed_segments)
        active_segments = [seg for seg in segments if seg.state is State.ACTIVE]
        unread_candidates = [
            (index + 1, seg)
            for index, seg in enumerate(segments)
            if seg.state in (State.PLANNED, State.PAUSED)
        ]
        actionable_unread = [
            (part_idx, seg)
            for part_idx, seg in unread_candidates
            if seg.work.context_key in allowed_context_keys
        ]
        next_pair = actionable_unread[0] if actionable_unread else None
        total_chars = max((seg.work.end_offset or 0) for seg in segments)
        read_chars = sum(
            max(0, (seg.work.end_offset or 0) - (seg.work.start_offset or 0))
            for seg in completed_segments
        )
        progress_percent = round(completed_parts * 100 / total_parts) if total_parts else 0
        if active_segments:
            state = "reading"
        elif completed_parts >= total_parts and total_parts > 0:
            state = "completed"
        elif completed_parts == 0:
            state = "unread"
        else:
            state = "in_progress"
        latest_reflection = ""
        if completed_segments:
            completed_with_reflection = [
                seg for seg in completed_segments
                if seg.reading is not None and isinstance(seg.reading.reflection, str) and seg.reading.reflection.strip()
            ]
            if completed_with_reflection:
                latest_seg = max(completed_with_reflection, key=lambda seg: seg.updated_at)
                latest_reflection = " ".join(latest_seg.reading.reflection.split())[:240]
        updated_at = max(seg.updated_at for seg in segments)
        books.append({
            "book_id": book_id,
            "title": title,
            "state": state,
            "completed_parts": completed_parts,
            "total_parts": total_parts,
            "unread_parts": len(unread_candidates),
            "progress_percent": progress_percent,
            "read_chars": read_chars,
            "total_chars": total_chars,
            "active_activity_id": active_segments[0].activity_id if active_segments else None,
            "next_activity_id": next_pair[1].activity_id if next_pair is not None else None,
            "next_part_index": next_pair[0] if next_pair is not None else None,
            "can_read_next": next_pair is not None and not active_segments,
            "latest_reflection": latest_reflection or None,
            "updated_at": updated_at.isoformat(),
            "_next_activity": next_pair[1] if next_pair is not None else None,
            "_updated_at_dt": updated_at,
        })

    books.sort(
        key=lambda item: (
            _STATE_SORT_PRIORITY.get(item["state"], 9),
            -item["_updated_at_dt"].timestamp(),
            item["book_id"],
        )
    )
    return books


def _public_book_record(entry: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in entry.items() if not key.startswith("_")}


def execute_bookshelf_list(session: Any, arguments: dict[str, Any]) -> dict[str, Any]:
    """Read-only inspection of the role's private reading bookshelf."""
    app, context = session.application, session.context
    app.require_running()
    owner = _require_private_bookshelf_context(app, context)
    now = app.tasks.now()
    require(app.tasks.check_context_access(context, action="conversation.reply", observed_at=now))

    include_completed = arguments.get("include_completed", True) is not False
    raw_limit = arguments.get("limit", 20)
    limit = max(1, min(50, int(raw_limit))) if type(raw_limit) is int else 20

    routine = app.life_runtime.routines.get(context.key)
    routine_key = routine.context.key if routine is not None and routine.context is not None else context.key
    books = _collect_reading_books(app, context, owner=owner, now=now, routine_context_key=routine_key)
    filtered = [book for book in books if include_completed or book["state"] != "completed"]
    active_book = next((book for book in books if book["state"] == "reading"), None)

    sleeping = False
    body_clock = getattr(getattr(app, "role_state", None), "body_clock", None)
    if body_clock is not None:
        try:
            sleeping = bool(body_clock.active(context, "sleep"))
        except Exception:
            sleeping = False

    return {
        "state": "succeeded",
        "effect": "none",
        "payload": {
            "books": [_public_book_record(book) for book in filtered[:limit]],
            "total_books": len(books),
            "returned_books": min(len(filtered), limit),
            "currently_reading": active_book is not None,
            "active_book_id": active_book["book_id"] if active_book is not None else None,
            "sleeping": sleeping,
        },
    }


def execute_bookshelf_read_next(
    session: Any,
    arguments: dict[str, Any],
    *,
    call_id: str,
) -> dict[str, Any]:
    """Advance reading progress by starting the next unread segment of one real book."""
    app, context = session.application, session.context
    app.require_running()
    owner = _require_private_bookshelf_context(app, context)
    now = app.tasks.now()
    require(app.tasks.check_context_access(context, action="conversation.reply", observed_at=now))

    routine = app.life_runtime.for_context(context)
    config_snapshot = require(
        app.configuration.read(
            context.actor,
            target=life_target_for(routine.context),
            group_id=LIFE_CONFIG_GROUP,
            observed_at=now,
        )
    )
    settings = life_values(config_snapshot)
    if not settings["enabled"]:
        raise TaskError("life_disabled", "角色生活功能未开启，无法开始阅读。")
    if not settings["reading_enabled"]:
        raise TaskError("life_reading_disabled", "角色阅读功能未开启，无法开始阅读。")

    books = _collect_reading_books(
        app,
        context,
        owner=owner,
        now=now,
        routine_context_key=routine.context.key,
    )
    if not books:
        raise TaskError("bookshelf_empty", "当前书架上还没有可阅读的书籍。")

    requested_book_id = str(arguments.get("book_id") or "").strip()
    requested_title = str(arguments.get("title") or "").strip()
    selected = None

    if requested_book_id:
        selected = next((book for book in books if book["book_id"] == requested_book_id), None)
        if selected is None:
            raise TaskError("bookshelf_book_not_found", "书架上没有找到对应 book_id 的书籍。")
    elif requested_title:
        folded = requested_title.casefold()
        exact = [book for book in books if book["title"].casefold() == folded]
        if len(exact) == 1:
            selected = exact[0]
        elif len(exact) > 1:
            raise TaskError("bookshelf_book_ambiguous", "书架上有多个同名书籍，请先查询并使用精确 book_id。")
        else:
            partial = [book for book in books if folded in book["title"].casefold()]
            if len(partial) == 1:
                selected = partial[0]
            elif len(partial) > 1:
                raise TaskError("bookshelf_book_ambiguous", "书名匹配到多本书籍，请先查询并使用精确 book_id。")
            else:
                raise TaskError("bookshelf_book_not_found", "书架上没有找到对应书名的书籍。")
    else:
        selected = next((book for book in books if book["_next_activity"] is not None), None)
        if selected is None:
            if any(book["state"] == "reading" for book in books):
                raise TaskError("life_reading_active", "当前已经有一段阅读正在进行。")
            raise TaskError("bookshelf_all_completed", "书架上的书籍都已经全部读完了。")

    if selected["state"] == "reading":
        raise TaskError("life_reading_active", "这本书当前已经有一段阅读正在进行。")
    next_activity = selected["_next_activity"]
    if next_activity is None:
        raise TaskError("bookshelf_book_completed", "这本书在当前会话下已经没有未读片段了。")

    request_id = f"tool-read-next:{session.turn_id}:{call_id}"
    saved = routine.start_reading(
        next_activity.activity_id,
        expected_revision=next_activity.revision,
        request_id=request_id,
    )
    return {
        "state": "succeeded",
        "effect": "committed",
        "payload": {
            "status": "started",
            "book_id": selected["book_id"],
            "title": selected["title"],
            "activity_id": saved.activity_id,
            "part_index": selected["next_part_index"],
            "total_parts": selected["total_parts"],
            "completed_parts": selected["completed_parts"],
            "revision": saved.revision,
        },
    }
