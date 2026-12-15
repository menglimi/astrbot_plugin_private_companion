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
import re
from collections.abc import Mapping
from typing import Any

from companion_v2.conversation.history_legality import (
    MISSING_TOOL_RESULT_TEXT,
    ToolPairingRepair,
    repair_tool_call_pairing,
)
from companion_v2.conversation.text_processing import mask_markdown_code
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
_REPLAYED_TURN_MARKER = re.compile(
    r"(?P<open><system_reminder>)|</system_reminder>(?P<replay>[ \t\r\n]*th(?=[\u3400-\u9fff]))?"
)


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


def _trim_replayed_reasoning(text):
    if not isinstance(text, str) or text.count("</system_reminder>") < 2:
        return text
    first_replay = opened_at = None
    for marker in _REPLAYED_TURN_MARKER.finditer(mask_markdown_code(text)):
        if marker.group("open"):
            opened_at = marker.start()
        else:
            if opened_at is not None and marker.group("replay"):
                if first_replay is not None:
                    return text[:first_replay].rstrip()
                first_replay = opened_at
            opened_at = None
    return text


def _copy_with(item, key, value):
    return {**item, key: value} if isinstance(item, Mapping) else item.model_copy(update={key: value})


def _trim_history_reasoning(messages, event, *, where):
    if not isinstance(messages, list):
        return
    from astrbot.core.agent.message import Message, ThinkPart

    trimmed = 0
    for index, message in enumerate(messages):
        if not isinstance(message, (Mapping, Message)) or _value(message, "role") != "assistant":
            continue
        if _value(message, "tool_calls") or _value(message, "reasoning_signature"):
            continue
        content = _value(message, "content")
        if not isinstance(content, list) or not any(
                _value(part, "type") == "text" and str(_value(part, "text", "") or "").strip()
                for part in content):
            continue
        parts = [part for part in content if _value(part, "type") == "think"]
        if any(_value(part, "encrypted") or _value(part, "signature") for part in parts):
            continue
        updated = []
        for part in content:
            if isinstance(part, (Mapping, ThinkPart)) and _value(part, "type") == "think":
                original = _value(part, "think")
                text = _trim_replayed_reasoning(original)
                if text != original:
                    part = _copy_with(part, "think", text)
            updated.append(part)
        if updated != content:
            messages[index] = _copy_with(message, "content", updated)
            trimmed += 1
    if trimmed:
        logger.info("[CompanionV2] 已清理历史推理重演 where=%s messages=%s event_ref=%s",
                    where, trimmed, _event_ref(event))


def _normalize_history_pc_instructions(messages, event, *, where):
    """Rewrite Breeze performance notes in assistant history into the asked shape.

    The conversation stores the model's raw output, so a <pc_instr> note -- and in
    practice the broken shape that puts it inside <pc_tts> -- is replayed to the
    model on the next turn.  History is normalised rather than blanked: a note the
    extractor accepts is moved to its own line before the speech tags, so the
    replayed example matches the rule; a stray note (mid/tail of a block, or
    unterminated) is dropped.  <pc_tts> and every other character stay, no other
    role is touched, a text part holding a code fence is skipped whole, and a tag
    inside inline code is left alone -- there it is sample code, not markup.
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
            # Only a tag outside Markdown code is a note: inline code and fences
            # hold sample markup that must be replayed exactly as written.
            if (isinstance(text, str) and "```" not in text
                    and "<pc_instr" in mask_markdown_code(text)):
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
    ordered = sorted(tools, key=lambda tool: str(getattr(tool, "name", "") or ""))
    if list(tools) == ordered:
        return False
    if isinstance(tools, list):
        tools[:] = ordered
    else:
        from astrbot.core.agent.tool import ToolSet
        req.func_tool = ToolSet(tools=ordered)
    return True


def repair_request_history(event: Any, req: Any) -> ToolPairingRepair:
    """Repair ``req.contexts`` before the SDK converts it into agent messages."""
    if not _is_companion_turn(event):
        return ToolPairingRepair()
    canonicalize_request_tools(req)
    messages = getattr(req, "contexts", None)
    _trim_history_reasoning(messages, event, where="request")
    _normalize_history_pc_instructions(messages, event, where="request")
    report = _repair(messages, event, where="request")
    drop_undeclared_companion_history(messages, req, event, where="request")
    return report


def repair_run_context_history(event: Any, run_context: Any) -> ToolPairingRepair:
    """Repair the messages the runner will actually send, if a hook got there first."""
    if not _is_companion_turn(event):
        return ToolPairingRepair()
    messages = getattr(run_context, "messages", None)
    _trim_history_reasoning(messages, event, where="run_context")
    _normalize_history_pc_instructions(messages, event, where="run_context")
    report = _repair(messages, event, where="run_context")
    try:
        from .core_reply_tool_dispatch import active_core_runner
        runner = active_core_runner(event, run_context)
    except Exception:
        runner = None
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
