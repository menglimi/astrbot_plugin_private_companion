"""Read-only outbound wire projection for core-reply conversation history.

AstrBot 4.30 tracks conversation history mutations via ``ConversationHistoryObserver``
after ``on_llm_request``, ``on_agent_begin``, and ``on_agent_done``. Any plugin that
rewrites ``req.contexts`` or ``run_context.messages`` in place triggers
``context.rebased(origin="plugin")``, which rewrites persisted conversation history
and invalidates KV-cache prefixes across subsequent turns.

This module moves all history legality repairs (reasoning replay trim, Breeze
``<pc_instr>`` normalization, tool-call pairing repair, orphan batch cleanup, and
undeclared ``companion_v2_*`` tool-call omission) into a pure copy-on-write
outbound wire projection installed on the active runner's provider boundary
(``_recorded_responses`` on AstrBot 4.30+, or ``_sanitize_contexts_for_provider``
on older hosts). ``req.contexts`` and ``run_context.messages`` stay 100% untouched.
"""

from __future__ import annotations

from collections.abc import Mapping
from contextlib import aclosing
from dataclasses import dataclass
import logging
from types import SimpleNamespace
from typing import Any

from companion_v2.conversation.history_legality import (
    MISSING_TOOL_RESULT_TEXT,
    repair_tool_call_pairing,
)
from companion_v2.conversation.voice_markup import (
    extract_pc_instructions,
    strip_pc_instructions,
)
from .core_reply_history_guard import (
    _copy_with,
    _event_ref,
    _factory_for,
    _is_companion_turn,
    _trim_replayed_reasoning,
)
from .core_reply_tool_guard import (
    _call_name,
    _has_content,
    _value,
    declared_tool_names,
    summarize_names,
    turn_identity,
    undeclared_companion_calls,
)

logger = logging.getLogger(__name__)

CORE_WIRE_PROJECTION_EXTRA = "_companion_v2_wire_projection"
_UNSET = object()


@dataclass(frozen=True)
class WireProjectionStats:
    """Summary of read-only outbound wire transformations applied to a call."""

    reasoning_trimmed: int = 0
    pc_instr_normalized: int = 0
    pairing_filled: int = 0
    pairing_dropped_isolated: int = 0
    orphan_batches_removed: int = 0
    undeclared_calls_dropped: int = 0
    undeclared_results_dropped: int = 0
    undeclared_emptied: int = 0
    undeclared_names: tuple[str, ...] = ()

    @property
    def changed(self) -> bool:
        return bool(
            self.reasoning_trimmed
            or self.pc_instr_normalized
            or self.pairing_filled
            or self.pairing_dropped_isolated
            or self.orphan_batches_removed
            or self.undeclared_calls_dropped
            or self.undeclared_results_dropped
        )


def _clone_message_update(message: Any, key: str, value: Any) -> Any:
    if isinstance(message, Mapping):
        cloned = dict(message)
        cloned[key] = value
        return cloned
    model_copy = getattr(message, "model_copy", None)
    if callable(model_copy):
        cloned = model_copy(update={key: value})
        private = getattr(message, "__pydantic_private__", None)
        if private:
            cloned.__pydantic_private__ = dict(private)
        return cloned
    return message


def _clone_message_drop(message: Any, key: str) -> Any:
    if isinstance(message, Mapping):
        if key not in message:
            return message
        return {k: v for k, v in message.items() if k != key}
    model_copy = getattr(message, "model_copy", None)
    if callable(model_copy):
        cloned = model_copy(update={key: None})
        private = getattr(message, "__pydantic_private__", None)
        if private:
            cloned.__pydantic_private__ = dict(private)
        return cloned
    return message


def _project_trim_reasoning(messages: list[Any]) -> tuple[list[Any], int]:
    from astrbot.core.agent.message import Message, ThinkPart

    working: list[Any] | None = None
    trimmed = 0
    for index, message in enumerate(messages):
        if not isinstance(message, (Mapping, Message)) or _value(message, "role") != "assistant":
            continue
        if _value(message, "tool_calls") or _value(message, "reasoning_signature"):
            continue
        content = _value(message, "content")
        if not isinstance(content, list) or not any(
            _value(part, "type") == "text" and str(_value(part, "text", "") or "").strip()
            for part in content
        ):
            continue
        think_parts = [part for part in content if _value(part, "type") == "think"]
        if not think_parts or any(_value(part, "encrypted") or _value(part, "signature") for part in think_parts):
            continue
        updated = []
        msg_changed = False
        for part in content:
            if isinstance(part, (Mapping, ThinkPart)) and _value(part, "type") == "think":
                original = _value(part, "think")
                text = _trim_replayed_reasoning(original)
                if text != original:
                    part = _copy_with(part, "think", text)
                    msg_changed = True
            updated.append(part)
        if msg_changed:
            if working is None:
                working = list(messages)
            working[index] = _clone_message_update(message, "content", updated)
            trimmed += 1
    return (working if working is not None else messages), trimmed


def _project_normalize_pc_instructions(messages: list[Any]) -> tuple[list[Any], int]:
    working: list[Any] | None = None
    normalized = 0
    for index, message in enumerate(messages):
        if _value(message, "role") != "assistant":
            continue
        content = _value(message, "content")
        if not isinstance(content, list):
            continue
        updated = []
        msg_changed = False
        for part in content:
            text = _value(part, "text") if _value(part, "type") == "text" else None
            if isinstance(text, str) and "<pc_instr" in text and "```" not in text:
                notes = extract_pc_instructions(text)
                cleaned = strip_pc_instructions(text)
                if len(notes) == 1:
                    cleaned = f"<pc_instr>{notes[0]}</pc_instr>\n" + cleaned.lstrip("\n")
                if cleaned != text:
                    part = _copy_with(part, "text", cleaned)
                    msg_changed = True
            updated.append(part)
        if msg_changed:
            if working is None:
                working = list(messages)
            working[index] = _clone_message_update(message, "content", updated)
            normalized += 1
    return (working if working is not None else messages), normalized


def _project_drop_orphan_tool_batches(messages: list[Any]) -> tuple[list[Any], int]:
    """Non-mutating equivalent of ``repair_tool_call_history`` for unmanaged turns."""
    output: list[Any] = []
    removed = 0
    index = 0
    total = len(messages)
    while index < total:
        message = messages[index]
        role = _value(message, "role")
        tool_calls = _value(message, "tool_calls")
        if not (role == "assistant" and tool_calls):
            output.append(message)
            index += 1
            continue
        end = index + 1
        while end < total and _value(messages[end], "role") == "tool":
            end += 1
        answered = {
            str(_value(part, "tool_call_id"))
            for part in messages[index + 1:end]
            if _value(part, "tool_call_id") is not None
        }
        identifiers = [
            str(_value(call, "id"))
            for call in tool_calls
            if _value(call, "id") is not None
        ]
        if identifiers and set(identifiers) <= answered:
            output.append(message)
            output.extend(messages[index + 1:end])
            index = end
            continue
        removed += 1
        if _has_content(message):
            output.append(_clone_message_drop(message, "tool_calls"))
        index = end
    if not removed:
        return messages, 0
    return output, removed


def _project_drop_undeclared_companion_calls(
    messages: list[Any],
    declared: frozenset[str] | None,
) -> tuple[list[Any], dict[str, Any]]:
    """Copy-on-write equivalent of ``drop_undeclared_companion_calls``."""
    if not messages or declared is None:
        return messages, {}
    dropped = undeclared_companion_calls(messages, declared)
    if not dropped:
        return messages, {}
    names = sorted({item["name"] for item in dropped})
    ids = {item["id"] for item in dropped if isinstance(item.get("id"), str) and item["id"]}
    by_message: dict[int, set[str]] = {}
    for item in dropped:
        by_message.setdefault(id(item["message"]), set()).add(item["name"])
    survivors: list[Any] = []
    results = 0
    emptied = 0
    for message in messages:
        if _value(message, "role") == "tool" and _value(message, "tool_call_id") in ids:
            results += 1
            continue
        wanted = by_message.get(id(message))
        if wanted:
            calls = list(_value(message, "tool_calls") or ())
            kept = [call for call in calls if _call_name(call) not in wanted]
            if len(kept) != len(calls):
                if kept:
                    survivors.append(_clone_message_update(message, "tool_calls", kept))
                    continue
                cloned = _clone_message_drop(message, "tool_calls")
                if not _has_content(cloned):
                    emptied += 1
                    continue
                survivors.append(cloned)
                continue
        survivors.append(message)
    return survivors, {
        "names": names,
        "calls": len(dropped),
        "results": results,
        "emptied": emptied,
    }


def _resolve_declared_tools(req: Any, func_tool: Any) -> frozenset[str] | None:
    if func_tool is not _UNSET:
        return declared_tool_names(SimpleNamespace(func_tool=func_tool))
    return declared_tool_names(req)


def project_wire_messages(
    messages: Any,
    *,
    event: Any = None,
    req: Any = None,
    func_tool: Any = _UNSET,
    include_orphan_pairing: bool = True,
    where: str = "wire_projection",
) -> tuple[Any, WireProjectionStats]:
    """Return a provider-safe copy of *messages* without mutating the input list or items."""
    if not isinstance(messages, list) or not messages:
        return messages, WireProjectionStats()

    managed = _is_companion_turn(event) if event is not None else False
    if not managed:
        if not include_orphan_pairing:
            return messages, WireProjectionStats()
        projected, removed = _project_drop_orphan_tool_batches(messages)
        if removed:
            logger.warning(
                "[CompanionV2] 出站投影已清理缺少工具结果的历史轮次 mode=wire_projection where=%s batches=%s",
                where, removed,
            )
        return projected, WireProjectionStats(orphan_batches_removed=removed)

    working: list[Any] = messages
    working, reasoning_trimmed = _project_trim_reasoning(working)
    if reasoning_trimmed:
        logger.info(
            "[CompanionV2] 出站投影已清理历史推理重演 mode=wire_projection where=%s messages=%s event_ref=%s",
            where, reasoning_trimmed, _event_ref(event),
        )

    working, pc_instr_normalized = _project_normalize_pc_instructions(working)
    if pc_instr_normalized:
        logger.info(
            "[CompanionV2] 出站投影已整理历史 Breeze 表演说明 mode=wire_projection where=%s messages=%s event_ref=%s",
            where, pc_instr_normalized, _event_ref(event),
        )

    pairing_filled = 0
    pairing_dropped = 0
    try:
        # Operate on a shallow copy so repair_tool_call_pairing never mutates caller's list.
        pairing_copy = list(working)
        report = repair_tool_call_pairing(
            pairing_copy,
            placeholder=MISSING_TOOL_RESULT_TEXT,
            factory=_factory_for(pairing_copy),
        )
        if report.changed:
            working = pairing_copy
            pairing_filled = report.filled
            pairing_dropped = report.dropped_isolated_tool_messages
            logger.warning(
                "[CompanionV2] 出站投影已修复历史工具调用配对 mode=wire_projection where=%s "
                "filled=%s dropped_isolated=%s event_ref=%s",
                where, pairing_filled, pairing_dropped, _event_ref(event),
            )
    except Exception:
        logger.warning(
            "[CompanionV2] 出站投影历史工具调用配对复核失败，保留原样继续 where=%s event_ref=%s",
            where, _event_ref(event), exc_info=True,
        )

    declared = _resolve_declared_tools(req, func_tool)
    undeclared_report: dict[str, Any] = {}
    if declared is not None:
        try:
            working, undeclared_report = _project_drop_undeclared_companion_calls(working, declared)
        except Exception:
            logger.warning(
                "[CompanionV2] 出站投影未挂载工具调用清理失败，保留原样继续 where=%s event_ref=%s",
                where, _event_ref(event), exc_info=True,
            )
            undeclared_report = {}
        if undeclared_report:
            turn, reference = turn_identity(event)
            logger.warning(
                "[CompanionV2] 出站投影已移除未挂载陪伴工具调用 mode=wire_projection reason=tool_not_in_request "
                "where=%s tools=%s calls=%s results=%s emptied=%s declared=%s turn=%s event_ref=%s",
                where,
                ",".join(undeclared_report["names"]),
                undeclared_report["calls"],
                undeclared_report["results"],
                undeclared_report["emptied"],
                summarize_names(declared),
                turn,
                reference,
            )

    stats = WireProjectionStats(
        reasoning_trimmed=reasoning_trimmed,
        pc_instr_normalized=pc_instr_normalized,
        pairing_filled=pairing_filled,
        pairing_dropped_isolated=pairing_dropped,
        undeclared_calls_dropped=int(undeclared_report.get("calls", 0) or 0),
        undeclared_results_dropped=int(undeclared_report.get("results", 0) or 0),
        undeclared_emptied=int(undeclared_report.get("emptied", 0) or 0),
        undeclared_names=tuple(undeclared_report.get("names") or ()),
    )
    return working, stats


def _record_projection_stats(event: Any, stats: WireProjectionStats) -> None:
    getter = getattr(event, "get_extra", None)
    if not callable(getter):
        return
    try:
        state = getter(CORE_WIRE_PROJECTION_EXTRA)
    except Exception:
        return
    if isinstance(state, dict):
        state["last_stats"] = stats
        state["invocations"] = int(state.get("invocations", 0) or 0) + 1
        if stats.changed:
            state["changed_invocations"] = int(state.get("changed_invocations", 0) or 0) + 1


def install_core_reply_wire_projection(event: Any, run_context: Any) -> bool:
    """Install a read-only outbound wire projection wrapper on the active runner.

    Returns ``True`` when the outbound wrapper is active (so callers must NOT mutate
    ``run_context.messages`` in place), or ``False`` when no compatible runner hook
    is available and callers should fall back to legacy repair.
    """
    if event is None or run_context is None:
        return False
    getter = getattr(event, "get_extra", None)
    setter = getattr(event, "set_extra", None)
    existing = getter(CORE_WIRE_PROJECTION_EXTRA) if callable(getter) else None
    if isinstance(existing, dict) and existing.get("run_context") is run_context:
        return True

    try:
        from .core_reply_tool_dispatch import active_core_runner
        runner = active_core_runner(event, run_context)
    except Exception:
        runner = None
    if runner is None:
        return False

    recorded = getattr(runner, "_recorded_responses", None)
    if callable(recorded):
        had_local = "_recorded_responses" in getattr(runner, "__dict__", {})
        old_local = getattr(runner, "__dict__", {}).get("_recorded_responses")

        async def projected_recorded_responses(payload, *, contexts, streaming):
            func_tool = payload.get("func_tool", _UNSET) if isinstance(payload, Mapping) else _UNSET
            projected, stats = project_wire_messages(
                contexts,
                event=event,
                req=getattr(runner, "req", None),
                func_tool=func_tool,
                where="runner._recorded_responses",
            )
            _record_projection_stats(event, stats)
            async with aclosing(recorded(payload, contexts=projected, streaming=streaming)) as responses:
                async for response in responses:
                    yield response

        setattr(runner, "_recorded_responses", projected_recorded_responses)
        state = {
            "runner": runner,
            "run_context": run_context,
            "method": "_recorded_responses",
            "had_local": had_local,
            "old_local": old_local,
            "wrapper": projected_recorded_responses,
            "invocations": 0,
            "changed_invocations": 0,
            "last_stats": WireProjectionStats(),
        }
        if callable(setter):
            try:
                setter(CORE_WIRE_PROJECTION_EXTRA, state)
            except Exception:
                pass
        return True

    sanitizer = getattr(runner, "_sanitize_contexts_for_provider", None)
    if callable(sanitizer):
        had_local = "_sanitize_contexts_for_provider" in getattr(runner, "__dict__", {})
        old_local = getattr(runner, "__dict__", {}).get("_sanitize_contexts_for_provider")

        def projected_sanitize(contexts):
            projected, stats = project_wire_messages(
                contexts,
                event=event,
                req=getattr(runner, "req", None),
                where="runner._sanitize_contexts_for_provider",
            )
            _record_projection_stats(event, stats)
            return sanitizer(projected)

        setattr(runner, "_sanitize_contexts_for_provider", projected_sanitize)
        state = {
            "runner": runner,
            "run_context": run_context,
            "method": "_sanitize_contexts_for_provider",
            "had_local": had_local,
            "old_local": old_local,
            "wrapper": projected_sanitize,
            "invocations": 0,
            "changed_invocations": 0,
            "last_stats": WireProjectionStats(),
        }
        if callable(setter):
            try:
                setter(CORE_WIRE_PROJECTION_EXTRA, state)
            except Exception:
                pass
        return True

    return False


def restore_core_reply_wire_projection(event: Any, run_context: Any = None) -> None:
    """Restore the runner's original outbound method after a turn finishes."""
    getter = getattr(event, "get_extra", None)
    if not callable(getter):
        return
    try:
        state = getter(CORE_WIRE_PROJECTION_EXTRA)
    except Exception:
        return
    if not isinstance(state, dict):
        return
    if run_context is not None and state.get("run_context") is not run_context:
        return
    runner = state.get("runner")
    method = state.get("method")
    wrapper = state.get("wrapper")
    if runner is not None and isinstance(method, str) and getattr(runner, method, None) is wrapper:
        try:
            if state.get("had_local"):
                setattr(runner, method, state.get("old_local"))
            else:
                delattr(runner, method)
        except Exception:
            pass
    setter = getattr(event, "set_extra", None)
    if callable(setter):
        try:
            setter(CORE_WIRE_PROJECTION_EXTRA, None)
        except Exception:
            pass
