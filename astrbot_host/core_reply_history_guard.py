"""Repair illegal tool-call pairing in the history we are about to send.

The core reply path hands the persisted conversation to the SDK, which converts
it into the exact message list every provider (and every fallback provider) sees.
If one stored entry is an ``assistant`` message with ``tool_calls`` and no
matching ``tool`` message, the whole turn dies with HTTP 400 on OpenAI-compatible
relays and on Gemini relays alike, and the character answers with the persona's
custom error line instead of a reply -- observed in production as the literal
``出错了......`` persona fallback.

Nothing in the host heals that direction, and third-party request hooks rewrite
``req.contexts`` behind us, so the legality check has to run *after* every other
request hook and *before* the SDK freezes the request.

The same hook also removes the other half of that contract: history may not
advertise a tool the request does not declare.  Our own turns are the source of
those examples -- they store their assistant tool calls -- so a later request
without companion tools (V2 declined the turn and AstrBot's own pipeline answers,
or the lean manifest dropped the action) shows the model a call it can copy but
cannot execute.  Observed in production twice in 48h as AstrBot's
``未找到指定的工具`` on ``companion_v2_group_participation_choose``.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from typing import Any

from companion_v2.conversation.history_legality import (
    MISSING_TOOL_RESULT_TEXT,
    ToolPairingRepair,
    repair_tool_call_pairing,
)
from companion_v2.conversation.text_processing import strip_legacy_room_label
from companion_v2.conversation.voice_markup import (
    extract_pc_instructions,
    strip_pc_instructions,
)
from .core_reply import CORE_REPLY_CONTEXT_EXTRA
from .core_reply_tool_guard import (
    _value,
    declared_tool_names,
    drop_undeclared_companion_calls,
    is_managed_request,
    summarize_names,
    turn_identity,
)


logger = logging.getLogger(__name__)


def _event_ref(event: Any) -> str:
    try:
        core = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
    except Exception:
        return "unknown"
    prepared = core.get("prepared") if isinstance(core, dict) else None
    if isinstance(prepared, Mapping):
        return str(prepared.get("event_ref") or "unknown")
    return "unknown"


def _is_companion_turn(event: Any) -> bool:
    """Stay inside this plugin's jurisdiction, like every other core-path hook."""
    try:
        return is_managed_request(event)
    except Exception:
        return False


def _tool_message(call_id: str, text: str) -> Any:
    from astrbot.core.agent.message import Message
    return Message(role="tool", tool_call_id=call_id, content=text)


def _factory_for(messages: list[Any]):
    """Keep repaired messages in the shape of the list they join."""
    for message in messages:
        if not isinstance(message, Mapping):
            return _tool_message
    return None


def _repair(messages: Any, event: Any, *, where: str) -> ToolPairingRepair:
    if not _is_companion_turn(event):
        return ToolPairingRepair()
    if not isinstance(messages, list) or not messages:
        return ToolPairingRepair()
    try:
        report = repair_tool_call_pairing(
            messages,
            placeholder=MISSING_TOOL_RESULT_TEXT,
            factory=_factory_for(messages),
        )
    except Exception:
        # This check exists so that a damaged history does not cost the turn, so it
        # must never be the reason one is lost. The host logs hook errors and keeps
        # going, but leaning on that would leave the repair silently skipped, with
        # nothing naming why the same request failed again.
        logger.warning("[CompanionV2] 历史工具调用配对复核失败，保留原样继续 where=%s event_ref=%s",
                       where, _event_ref(event), exc_info=True)
        return ToolPairingRepair()
    if report.changed:
        # Visible on purpose: a silent repair would hide whichever hook dropped
        # the result, and this line is the only signal that a turn was saved
        # from a permanent provider error.
        logger.warning(
            "[CompanionV2] 历史工具调用配对已修复 where=%s filled=%s dropped_isolated=%s event_ref=%s",
            where, report.filled, report.dropped_isolated_tool_messages, _event_ref(event),
        )
    return report


def _copy_with(item, key, value):
    return {**item, key: value} if isinstance(item, Mapping) else item.model_copy(update={key: value})


def _current_turn_start(messages, current_prompt=None):
    """Find the user input that started the active assistant/tool turn."""
    prompt = current_prompt.strip() if isinstance(current_prompt, str) else ""
    last_user_index = None
    for index in range(len(messages) - 1, -1, -1):
        message = messages[index]
        # AstrBot can attach tool-generated images and reminders as user-role
        # messages inside the current tool turn, and prepend static begin_dialogs.
        if (
            _value(message, "role") != "user"
            or _value(message, "_turn_continuation", False)
            or _value(message, "_is_begin_dialog", False)
        ):
            continue
        last_user_index = index
        if not prompt:
            break
        content = _value(message, "content")
        if isinstance(content, str) and content.strip() == prompt:
            return index
        if isinstance(content, list):
            text = "\n".join(
                str(_value(part, "text", "") or "")
                for part in content
                if _value(part, "type") == "text"
            ).strip()
            if text == prompt:
                return index
        break
    if prompt:
        # Prompt and history can use different text forms for multimodal input.
        # Preserve the latest user turn in that ambiguous shape rather than risk
        # dropping reasoning that the active tool loop still needs.
        return last_user_index if last_user_index is not None else len(messages)
    # Without a prompt, preserve the assistant/tool rounds following the last
    # user message. This conservative fallback covers an in-flight tool loop.
    return last_user_index if last_user_index is not None else len(messages)


def _trim_assistant_reasoning(message, *, trim_signed=False):
    """Remove historical reasoning on a copy, preserving tool protocol data."""
    from astrbot.core.agent.message import Message

    if not isinstance(message, (Mapping, Message)) or _value(message, "role") != "assistant":
        return message, 0, False
    if _value(message, "reasoning_signature"):
        return message, 0, False
    content = _value(message, "content")
    if not isinstance(content, list):
        return message, 0, False
    think_parts = [part for part in content if _value(part, "type") == "think"]
    if not think_parts:
        return message, 0, False
    updated = [part for part in content if _value(part, "type") != "think"]
    if any(_value(part, "encrypted") or _value(part, "signature") for part in think_parts):
        if not trim_signed or _value(message, "tool_calls") or _value(message, "function_call"):
            return message, 0, False
        if not updated or any(_value(part, "type") != "text" for part in updated):
            return message, 0, False
        if not any(str(_value(part, "text") or "").strip() for part in updated):
            return message, 0, False
    if len(updated) == len(content):
        return message, 0, False
    removed_chars = sum(
        len(text)
        for part in think_parts
        for field in ("think", "encrypted", "signature")
        if isinstance((text := _value(part, field)), str)
    )
    # `None` is the normal assistant tool-call shape when no visible content
    # remains. It also avoids serializing an empty reasoning-only message.
    replacement = _copy_with(message, "content", updated or None)
    return replacement, removed_chars, True


MAX_KEEP_RECENT_REASONING_TURNS = 20


def parse_keep_recent_reasoning_turns(raw_value: Any) -> int:
    """Parse bounded ``keep_recent_reasoning_turns`` (default 0, range 0..20)."""
    if type(raw_value) is int:
        return max(0, min(MAX_KEEP_RECENT_REASONING_TURNS, raw_value))
    return 0


def _reasoning_trim_cutoff(
    messages: list[Any], current_turn_start: int, keep_recent_turns: int = 0,
) -> int:
    """Return the exclusive index up to which historical reasoning should be trimmed.

    When ``keep_recent_turns <= 0``, returns ``current_turn_start`` (100% identical to
    trimming every completed historical turn). When ``keep_recent_turns > 0``, preserves
    reasoning blocks inside the last ``N`` completed assistant turns immediately before
    ``current_turn_start``.
    """
    keep = parse_keep_recent_reasoning_turns(keep_recent_turns)
    if keep <= 0 or current_turn_start <= 0:
        return max(0, current_turn_start)
    prefix = messages[:current_turn_start]

    def _is_user_turn_boundary(msg: Any) -> bool:
        return _value(msg, "role") == "user" and not _value(msg, "_turn_continuation", False)

    if not any(_is_user_turn_boundary(msg) for msg in prefix):
        asst_indices = [idx for idx, msg in enumerate(prefix) if _value(msg, "role") == "assistant"]
        if len(asst_indices) <= keep:
            return 0
        return asst_indices[-keep]
    completed_turn_starts: list[int] = []
    turn_start: int | None = None
    turn_has_assistant = False
    for idx, msg in enumerate(prefix):
        if _is_user_turn_boundary(msg):
            if turn_start is None:
                turn_start = idx
            elif turn_has_assistant:
                completed_turn_starts.append(turn_start)
                turn_start = idx
                turn_has_assistant = False
        elif _value(msg, "role") == "assistant":
            if turn_start is None:
                turn_start = idx
            turn_has_assistant = True
    if turn_start is not None and turn_has_assistant:
        completed_turn_starts.append(turn_start)
    if len(completed_turn_starts) <= keep:
        return 0
    return completed_turn_starts[-keep]


def _trim_history_reasoning(
    messages,
    event,
    *,
    where,
    current_prompt=None,
    trim_signed=False,
    keep_recent_turns: int = 0,
):
    if not isinstance(messages, list):
        return
    current_turn_start = _current_turn_start(messages, current_prompt)
    trim_end = _reasoning_trim_cutoff(messages, current_turn_start, keep_recent_turns)
    trimmed = saved_chars = 0
    for index, message in enumerate(messages[:trim_end]):
        updated, removed_chars, changed = _trim_assistant_reasoning(
            message, trim_signed=trim_signed and current_turn_start < len(messages),
        )
        if changed:
            messages[index] = updated
            trimmed += 1
            saved_chars += removed_chars
    if trimmed:
        logger.info(
            "[CompanionV2] 已清理历史助手思考 where=%s messages=%s saved_chars=%s event_ref=%s",
            where, trimmed, saved_chars, _event_ref(event),
        )


def _strip_legacy_room_labels(messages):
    if not isinstance(messages, list):
        return
    for index, message in enumerate(messages):
        if _value(message, "role") != "assistant":
            continue
        content = _value(message, "content")
        if isinstance(content, str):
            cleaned = strip_legacy_room_label(content)
            if cleaned != content:
                messages[index] = _copy_with(message, "content", cleaned)
        elif isinstance(content, list):
            updated = content.copy()
            changed = False
            for pos, part in enumerate(content):
                if _value(part, "type") != "text":
                    continue
                text = _value(part, "text")
                if not isinstance(text, str):
                    continue
                cleaned = strip_legacy_room_label(text)
                if cleaned != text:
                    updated[pos] = _copy_with(part, "text", cleaned)
                    changed = True
                    break
            if changed:
                messages[index] = _copy_with(message, "content", updated)


def _normalize_history_pc_instructions(messages, event, *, where):
    """Rewrite Breeze performance notes in assistant history into the asked shape.

    The conversation stores the model's raw output, so a <pc_instr> note -- and in
    practice the broken shape that puts it inside <pc_tts> -- is replayed to the
    model on the next turn.  History is normalised rather than blanked: a note the
    extractor accepts is moved to its own line before the speech tags, so the
    replayed example matches the rule; a stray note (mid/tail of a block, or
    unterminated) is dropped.  <pc_tts> and every other character stay, no other
    role is touched, and a text part holding a code fence is skipped whole -- a tag
    there is sample code, not markup.
    """
    if not isinstance(messages, list):
        return
    stripped = 0
    for index, message in enumerate(messages):
        if _value(message, "role") != "assistant":
            continue
        content = _value(message, "content")
        if not isinstance(content, list):
            continue
        updated = []
        changed = False
        for part in content:
            text = _value(part, "text") if _value(part, "type") == "text" else None
            if isinstance(text, str) and "<pc_instr" in text and "```" not in text:
                notes = extract_pc_instructions(text)
                cleaned = strip_pc_instructions(text)
                if len(notes) == 1:
                    cleaned = f"<pc_instr>{notes[0]}</pc_instr>\n" + cleaned.lstrip("\n")
                if cleaned != text:
                    part = _copy_with(part, "text", cleaned)
                    changed = True
            updated.append(part)
        if changed:
            messages[index] = _copy_with(message, "content", updated)
            stripped += 1
    if stripped:
        logger.info("[CompanionV2] 已整理历史 Breeze 表演说明 where=%s messages=%s event_ref=%s",
                    where, stripped, _event_ref(event))


def canonicalize_request_tools(req: Any) -> bool:
    """Sort ``req.func_tool.tools`` canonically by ``tool.name`` after all plugins ran."""
    tool_set = getattr(req, "func_tool", None)
    tools = getattr(tool_set, "tools", None)
    if not isinstance(tools, (list, tuple)) or len(tools) < 2:
        return False
    ordered = sorted(
        tools,
        key=lambda tool: (
            str(getattr(tool, "name", "") or ""),
            str(getattr(tool, "description", "") or ""),
        ),
    )
    if isinstance(tools, list) and tools == ordered:
        return False
    from copy import copy

    scoped = copy(tool_set)
    scoped.tools = ordered
    req.func_tool = scoped
    return True


def repair_request_history(
    event: Any,
    req: Any,
    *,
    trim_historical_reasoning: bool = True,
    trim_signed_historical_reasoning: bool = False,
    keep_recent_reasoning_turns: int = 0,
) -> ToolPairingRepair:
    """Repair ``req.contexts`` before the SDK converts it into agent messages."""
    if not _is_companion_turn(event):
        return ToolPairingRepair()
    canonicalize_request_tools(req)
    messages = getattr(req, "contexts", None)
    if trim_historical_reasoning:
        _trim_history_reasoning(
            messages,
            event,
            where="request",
            current_prompt=getattr(req, "prompt", None),
            trim_signed=trim_signed_historical_reasoning,
            keep_recent_turns=keep_recent_reasoning_turns,
        )
    _strip_legacy_room_labels(messages)
    _normalize_history_pc_instructions(messages, event, where="request")
    report = _repair(messages, event, where="request")
    drop_undeclared_companion_history(messages, req, event, where="request")
    return report


def repair_run_context_history(
    event: Any, run_context: Any, *, trim_historical_reasoning: bool = True,
    trim_signed_historical_reasoning: bool = False,
    keep_recent_reasoning_turns: int = 0,
) -> ToolPairingRepair:
    """Repair the messages the runner will actually send, if a hook got there first."""
    if not _is_companion_turn(event):
        return ToolPairingRepair()
    messages = getattr(run_context, "messages", None)
    if isinstance(messages, list) and messages:
        from .core_reply_wire_projection import _project_ensure_begin_dialogs_boundary

        bounded, _inserted = _project_ensure_begin_dialogs_boundary(messages)
        if bounded is not messages:
            messages[:] = bounded
    try:
        from .core_reply_tool_dispatch import active_core_runner
        runner = active_core_runner(event, run_context)
    except Exception:
        runner = None
    request = getattr(runner, "req", None) if runner is not None else None
    if trim_historical_reasoning:
        _trim_history_reasoning(
            messages, event, where="run_context", current_prompt=getattr(request, "prompt", None),
            trim_signed=trim_signed_historical_reasoning,
            keep_recent_turns=keep_recent_reasoning_turns,
        )
    _strip_legacy_room_labels(messages)
    _normalize_history_pc_instructions(messages, event, where="run_context")
    report = _repair(messages, event, where="run_context")
    if runner is not None:
        # The request the runner holds is the one that will be sent, so its tool
        # set -- not a re-derived one -- decides which example stays.
        drop_undeclared_companion_history(messages, getattr(runner, "req", None), event, where="run_context")
    return report


def drop_undeclared_companion_history(messages: Any, req: Any, event: Any, *, where: str,
                                      declared=None) -> dict | None:
    """Take the undeclared companion example out of the history we are sending.

    The model imitates what the history shows it, and this plugin is the only
    writer of ``companion_v2_*`` calls.  When the request declares none of them --
    V2 declined the turn and AstrBot's own pipeline answers, or the lean manifest
    dropped the action -- those stored calls are the example that makes the model
    ask for a tool it cannot execute.  Dropping call and result together keeps the
    pairing the repair above just proved; every other plugin's tools stay as they
    are.
    """
    if not isinstance(messages, list) or not messages:
        return None
    names = declared if declared is not None else declared_tool_names(req)
    if names is None:
        return None
    try:
        report = drop_undeclared_companion_calls(messages, names)
    except Exception:
        # This hook exists so a damaged history does not cost the turn; it must
        # never be the reason one is lost, but a silent skip would leave the same
        # echo in place with nothing naming why.
        logger.warning("[CompanionV2] 历史未挂载工具调用清理失败，保留原样继续 where=%s event_ref=%s",
                       where, _event_ref(event), exc_info=True)
        return None
    if not report:
        return None
    turn, reference = turn_identity(event)
    logger.warning(
        "[CompanionV2] 历史中本轮未挂载的陪伴工具调用已移除 reason=tool_not_in_request "
        "where=%s tools=%s calls=%s results=%s emptied=%s declared=%s turn=%s event_ref=%s",
        where, ",".join(report["names"]), report["calls"], report["results"],
        report["emptied"], summarize_names(names), turn, reference,
    )
    return report
