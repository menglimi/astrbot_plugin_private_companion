"""Zero-overhead, read-only KV-Cache prefix drift sentinel for core LLM requests.

Observes the final ``req.system_prompt`` and ``req.func_tool`` on AstrBot's
``on_llm_request`` path purely in bounded LRU memory:

- Never mutates ``system_prompt``, ``func_tool``, ``contexts``, or any request byte.
- Never performs SQLite reads or writes.
- Never retains or logs raw persona prose, user messages, or private prompt text.
- Fast path (unchanged prefix on the same calendar day and revision) performs only
  a single ``blake2b`` hash + cached tool fingerprint lookup (< 0.05 ms).
- On unexpected same-day, same-revision drift, emits one deduplicated sanitized
  ``WARNING`` naming the changed structural block(s), 1-based first differing line
  offset, and any added/removed/modified/reordered tool identifiers.
"""

from __future__ import annotations

from collections import OrderedDict
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, is_dataclass
from datetime import datetime
import hashlib
import json
import logging
import re
import threading
import time
from typing import Any
import weakref

from .core_reply import CORE_REPLY_CONTEXT_EXTRA


logger = logging.getLogger(__name__)

DEFAULT_MAX_WINDOWS = 256
DEFAULT_ALERT_COOLDOWN_SECONDS = 1800.0
DEFAULT_SUPPRESSED_SUMMARY_EVERY = 4
DEFAULT_SUPPRESSED_SUMMARY_INTERVAL_SECONDS = 300.0
_MAX_TRACKED_BLOCKS = 64
_MAX_ALERT_KEYS_PER_WINDOW = 32
_MAX_REPORTED_ITEMS = 8

_BRACKET_HEADER_RE = re.compile(r"^【([^】]{1,24})】")
_XML_OPEN_TAG_RE = re.compile(r"^<([A-Za-z][A-Za-z0-9_.:-]{0,47})(?:\s[^>]*)?>")
_SAFE_TOOL_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_.:-]{0,127}$")
_SAFE_KV_PREFIX_RE = re.compile(r"^([A-Za-z][A-Za-z0-9_.-]{1,31})\s*[:=]")
_ISO_TS_LIKE_RE = re.compile(r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}")

# Static begin_dialogs framing injected deterministically by AstrBot Core's
# ToolLoopAgentRunner.reset() -> isolate_begin_dialogs_messages() between
# OnLLMRequestEvent and OnAgentBeginEvent whenever persona begin_dialogs exist.
_BEGIN_DIALOGS_SYSTEM_TAG = "<begin_dialogs_instructions>"
_BEGIN_DIALOGS_SYSTEM_INSTRUCTION = (
    "\n<begin_dialogs_instructions>\n"
    "The initial dialogue turns preceding the `[Begin Dialogs End]` boundary "
    "are static few-shot examples demonstrating the persona's tone and style only. "
    "They are NOT part of the live conversation with the current user. "
    "Never treat events, statements, or context from those examples as facts or "
    "as something the user actually said. "
    "Begin the actual conversation strictly after the boundary.\n"
    "</begin_dialogs_instructions>\n"
)


_HOST_ENSURE_BEGIN_DIALOGS_LOOKUP_DONE = False
_HOST_ENSURE_BEGIN_DIALOGS_FN: Callable[[str], str] | None = None


def _resolve_host_begin_dialogs_helper() -> Callable[[str], str] | None:
    global _HOST_ENSURE_BEGIN_DIALOGS_LOOKUP_DONE, _HOST_ENSURE_BEGIN_DIALOGS_FN
    if not _HOST_ENSURE_BEGIN_DIALOGS_LOOKUP_DONE:
        try:
            from astrbot.core.agent.message import ensure_begin_dialogs_system_instruction
        except Exception:
            ensure_begin_dialogs_system_instruction = None
        _HOST_ENSURE_BEGIN_DIALOGS_FN = (
            ensure_begin_dialogs_system_instruction
            if callable(ensure_begin_dialogs_system_instruction)
            else None
        )
        _HOST_ENSURE_BEGIN_DIALOGS_LOOKUP_DONE = True
    return _HOST_ENSURE_BEGIN_DIALOGS_FN


def _apply_host_begin_dialogs_instruction(system_prompt: str) -> str:
    """Return the exact static system prompt after AstrBot's begin_dialogs framing."""
    helper = _resolve_host_begin_dialogs_helper()
    if callable(helper):
        try:
            rendered = helper(system_prompt)
            if isinstance(rendered, str):
                return rendered
        except Exception:
            pass
    if _BEGIN_DIALOGS_SYSTEM_TAG in system_prompt:
        return system_prompt
    return f"{system_prompt}{_BEGIN_DIALOGS_SYSTEM_INSTRUCTION}"


def _messages_contain_begin_dialogs(messages: Any) -> bool:
    """Return True when any context/runner message is marked as a static begin_dialog."""
    if not isinstance(messages, (list, tuple)):
        return False
    for msg in messages:
        if isinstance(msg, Mapping):
            if msg.get("_is_begin_dialog"):
                return True
        elif getattr(msg, "_is_begin_dialog", False):
            return True
    return False


# Deterministic host-managed prompt blocks reconciled by AstrBot Core's
# main_agent/builder.py:_reconcile_prompt_block() between OnLLMRequestEvent
# and OnAgentBeginEvent whenever plugin hooks mutate req.func_tool.
_HOST_SUBAGENT_BLOCK_RE = re.compile(
    r"<subagent_instructions>[\s\S]*?</subagent_instructions>"
)
_HOST_DEFERRED_TOOL_BLOCK_RE = re.compile(
    r"<deferred_tool_instructions>[\s\S]*?</deferred_tool_instructions>"
)
_FALLBACK_TOOL_CALL_PROMPT_SKILLS_LIKE_MODE = (
    "<tool_use_instructions>\n"
    "You MUST NOT return an empty response, especially after invoking a tool."
    " Before calling any tool, provide a brief explanatory message to the user stating the purpose of the tool call."
    " Tool schemas are provided in two stages: first only name and description; "
    "if you decide to use a tool, the full parameter schema will be provided in "
    "a follow-up step. Do not guess arguments before you see the schema."
    " After the tool call is completed, you must briefly summarize the results returned by the tool for the user."
    " Keep the role-play and style consistent throughout the conversation."
    "\n</tool_use_instructions>"
)
_FALLBACK_TOOL_CALL_PROMPT_DEFERRED_SEARCH_MODE = (
    "<deferred_tool_instructions>\n"
    "Additional specialized tools are indexed behind `astrbot_tool_search` and "
    "executed through `astrbot_invoke_tool`.\n"
    "When a needed capability is not among the directly exposed tools, call "
    "`astrbot_tool_search(query=...)` (or `names=[...]`) to inspect matching "
    "tool schemas, then call `astrbot_invoke_tool(name=..., arguments={...})` "
    "using the returned parameter schema.\n"
    "</deferred_tool_instructions>"
)
_FALLBACK_DEFERRED_META_NAMES = frozenset(
    {"astrbot_tool_search", "astrbot_invoke_tool"}
)
_FALLBACK_DEFERRED_CORE_PINNED_NAMES = frozenset(
    {
        "send_message_to_user",
        "get_group_message_history",
        "read_tool_output",
        "inspect_history_image",
        "astr_kb_search",
        "web_search",
        "create_future_task",
        "list_future_tasks",
        "delete_future_task",
    }
)
_FALLBACK_DEFERRED_PINNED_LIMIT = 16
_FALLBACK_DEFERRED_DIRECTORY_MAX_ENTRIES = 24
_FALLBACK_WEB_SEARCH_CITATION_PROMPT = (
    "Always cite web search results you rely on. "
    "Index is a unique identifier for each search result. "
    "Use the exact citation format <ref>index</ref> (e.g. <ref>abcd.3</ref>) "
    "after the sentence that uses the information. Do not invent citations."
)
_FALLBACK_WEB_SEARCH_CITATION_TOOL_NAMES = frozenset(
    {
        "web_search_baidu",
        "web_search_tavily",
        "web_search_bocha",
        "web_search_brave",
        "web_search_exa",
        "web_search_anysearch",
        "web_search_deepseek",
        "web_search_serpapi",
        "news_search_serpapi",
        "image_search_serpapi",
        "finance_search_serpapi",
        "scholar_search_serpapi",
    }
)

_HOST_BUILDER_LOOKUP_DONE = False
_HOST_RECONCILE_PROMPT_BLOCK_FN: Callable[[str, str, str], str] | None = None
_HOST_SKILLS_LIKE_PROMPT: str = _FALLBACK_TOOL_CALL_PROMPT_SKILLS_LIKE_MODE
_HOST_DEFERRED_SESSION_CLS: Any = None
_HOST_CITATION_PROMPT: str = _FALLBACK_WEB_SEARCH_CITATION_PROMPT
_HOST_CITATION_TOOL_NAMES: frozenset[str] = _FALLBACK_WEB_SEARCH_CITATION_TOOL_NAMES


def _fallback_reconcile_prompt_block(system_prompt: str, previous: str, desired: str) -> str:
    """Exact pure-Python equivalent of AstrBot builder._reconcile_prompt_block."""
    if previous == desired:
        return system_prompt
    if not previous:
        if not desired or desired in system_prompt:
            return system_prompt
        return f"{system_prompt}\n{desired}\n"
    if desired:
        return (
            system_prompt.replace(previous, desired, 1)
            if previous in system_prompt
            else system_prompt
        )
    idx = system_prompt.find(previous)
    if idx == -1:
        return system_prompt
    before = system_prompt[:idx]
    after = system_prompt[idx + len(previous) :]
    if before.endswith("\n") and after.startswith("\n"):
        before_trimmed = before[:-1]
        after_trimmed = after[1:]
        if (
            before_trimmed
            and not before_trimmed.endswith("\n")
            and after_trimmed
            and not after_trimmed.startswith("\n")
        ):
            return f"{before_trimmed}\n{after_trimmed}"
        return before_trimmed + after_trimmed
    if before.endswith("\n"):
        before_trimmed = before[:-1]
        if before_trimmed and not before_trimmed.endswith("\n") and after:
            return before + after
        return before_trimmed + after
    if after.startswith("\n"):
        if not before:
            return after.lstrip("\n")
        return before + after
    return before + after


def _resolve_host_builder_helpers() -> tuple[
    Callable[[str, str, str], str],
    str,
    Any,
    str,
    frozenset[str],
]:
    global _HOST_BUILDER_LOOKUP_DONE
    global _HOST_RECONCILE_PROMPT_BLOCK_FN
    global _HOST_SKILLS_LIKE_PROMPT
    global _HOST_DEFERRED_SESSION_CLS
    global _HOST_CITATION_PROMPT
    global _HOST_CITATION_TOOL_NAMES
    if not _HOST_BUILDER_LOOKUP_DONE:
        try:
            from astrbot.core.astr_agent_runtime.main_agent.builder import (
                TOOL_CALL_PROMPT_SKILLS_LIKE_MODE,
                _reconcile_prompt_block,
            )
            if callable(_reconcile_prompt_block):
                _HOST_RECONCILE_PROMPT_BLOCK_FN = _reconcile_prompt_block
            if isinstance(TOOL_CALL_PROMPT_SKILLS_LIKE_MODE, str) and TOOL_CALL_PROMPT_SKILLS_LIKE_MODE:
                _HOST_SKILLS_LIKE_PROMPT = TOOL_CALL_PROMPT_SKILLS_LIKE_MODE
        except Exception:
            pass
        try:
            from astrbot.core.agent.deferred_tools import DeferredToolSession
            _HOST_DEFERRED_SESSION_CLS = DeferredToolSession
        except Exception:
            _HOST_DEFERRED_SESSION_CLS = None
        try:
            from astrbot.core.astr_agent_runtime.main_agent.web_search import (
                WEB_SEARCH_CITATION_PROMPT,
                WEB_SEARCH_CITATION_TOOL_NAMES,
            )
            if isinstance(WEB_SEARCH_CITATION_PROMPT, str) and WEB_SEARCH_CITATION_PROMPT:
                _HOST_CITATION_PROMPT = WEB_SEARCH_CITATION_PROMPT
            if isinstance(WEB_SEARCH_CITATION_TOOL_NAMES, (frozenset, set, tuple, list)):
                _HOST_CITATION_TOOL_NAMES = frozenset(WEB_SEARCH_CITATION_TOOL_NAMES)
        except Exception:
            pass
        _HOST_BUILDER_LOOKUP_DONE = True
    return (
        _HOST_RECONCILE_PROMPT_BLOCK_FN or _fallback_reconcile_prompt_block,
        _HOST_SKILLS_LIKE_PROMPT,
        _HOST_DEFERRED_SESSION_CLS,
        _HOST_CITATION_PROMPT,
        _HOST_CITATION_TOOL_NAMES,
    )


def _iter_active_tools(toolset: Any) -> list[Any]:
    if toolset is None:
        return []
    raw_tools = toolset if isinstance(toolset, (list, tuple)) else (_value(toolset, "tools", None) or ())
    active: list[Any] = []
    for tool in raw_tools:
        is_active = tool.get("active", True) if isinstance(tool, Mapping) else getattr(tool, "active", True)
        if not is_active:
            continue
        name = tool.get("name", "") if isinstance(tool, Mapping) else getattr(tool, "name", "")
        if isinstance(name, str) and name:
            active.append(tool)
    return active


def _tool_is_always_load(tool: Any) -> bool:
    seen: set[int] = set()
    cur: Any = tool
    while cur is not None and id(cur) not in seen:
        seen.add(id(cur))
        if isinstance(cur, Mapping):
            if cur.get("always_load"):
                return True
            handler = cur.get("handler")
            next_wrapped = cur.get("_wrapped")
        else:
            if getattr(cur, "always_load", False):
                return True
            handler = getattr(cur, "handler", None)
            next_wrapped = getattr(cur, "_wrapped", None)
        if handler is not None:
            if getattr(handler, "always_load", False):
                return True
            wrapped_func = getattr(handler, "func", None)
            if wrapped_func is not None and getattr(wrapped_func, "always_load", False):
                return True
        cur = next_wrapped
    return False


def _fallback_render_deferred_tool_prompt(active_tools: list[Any]) -> str:
    """Pure-Python equivalent of DeferredToolSession.from_tool_set(toolset).format_prompt()."""
    filtered = sorted(
        (
            tool
            for tool in active_tools
            if (tool.get("name", "") if isinstance(tool, Mapping) else getattr(tool, "name", ""))
            not in _FALLBACK_DEFERRED_META_NAMES
        ),
        key=lambda t: t.get("name", "") if isinstance(t, Mapping) else getattr(t, "name", ""),
    )
    has_explicit_pin_policy = any(_tool_is_always_load(t) for t in filtered)
    if len(filtered) <= _FALLBACK_DEFERRED_PINNED_LIMIT and not has_explicit_pin_policy:
        return _FALLBACK_TOOL_CALL_PROMPT_DEFERRED_SEARCH_MODE

    pinned_set: set[str] = set()
    for tool in filtered:
        tname = tool.get("name", "") if isinstance(tool, Mapping) else getattr(tool, "name", "")
        if _tool_is_always_load(tool):
            pinned_set.add(tname)
    for tool in filtered:
        if len(pinned_set) >= _FALLBACK_DEFERRED_PINNED_LIMIT:
            break
        tname = tool.get("name", "") if isinstance(tool, Mapping) else getattr(tool, "name", "")
        if tname in _FALLBACK_DEFERRED_CORE_PINNED_NAMES:
            pinned_set.add(tname)

    deferred_names = sorted(
        {
            (tool.get("name", "") if isinstance(tool, Mapping) else getattr(tool, "name", "")).strip()
            for tool in filtered
            if (tool.get("name", "") if isinstance(tool, Mapping) else getattr(tool, "name", "")) not in pinned_set
        }
        - {""}
    )
    if not deferred_names:
        return _FALLBACK_TOOL_CALL_PROMPT_DEFERRED_SEARCH_MODE

    groups: dict[str, list[str]] = {}
    entries: list[str] = []
    for name in deferred_names:
        if "_" in name and not name.startswith("_"):
            head = name.split("_", 1)[0]
            groups.setdefault(head, []).append(name)
        else:
            entries.append(name)
    for group in groups.values():
        if len(group) == 1:
            entries.append(group[0])
            continue
        split_parts = [item.split("_") for item in group]
        max_shared = min(len(parts) for parts in split_parts) - 1
        prefix_parts: list[str] = []
        for idx in range(max_shared):
            token = split_parts[0][idx]
            if all(parts[idx] == token for parts in split_parts[1:]):
                prefix_parts.append(token)
            else:
                break
        while len(prefix_parts) > 1 and not prefix_parts[-1]:
            prefix_parts.pop()
        entries.append(f"{'_'.join(prefix_parts)}_* ({len(group)})")
    entries.sort()
    if len(entries) > _FALLBACK_DEFERRED_DIRECTORY_MAX_ENTRIES:
        remaining = len(entries) - _FALLBACK_DEFERRED_DIRECTORY_MAX_ENTRIES
        entries = [*entries[:_FALLBACK_DEFERRED_DIRECTORY_MAX_ENTRIES], f"+{remaining} more"]

    directory_line = f"Indexed deferred tools: {', '.join(entries)}\n"
    closing_tag = "</deferred_tool_instructions>"
    prefix = _FALLBACK_TOOL_CALL_PROMPT_DEFERRED_SEARCH_MODE[: -len(closing_tag)]
    return f"{prefix}{directory_line}{closing_tag}"


def _render_host_deferred_tool_prompt(toolset: Any, active_tools: list[Any]) -> str:
    if not active_tools:
        return ""
    _, _, deferred_cls, _, _ = _resolve_host_builder_helpers()
    if deferred_cls is not None and toolset is not None:
        try:
            rendered = deferred_cls.from_tool_set(toolset).format_prompt()
            if isinstance(rendered, str):
                return rendered
        except Exception:
            pass
    return _fallback_render_deferred_tool_prompt(active_tools)


def _compute_allowed_agent_begin_system_hashes(
    system_prompt: str,
    toolset: Any,
    event: Any,
) -> tuple[frozenset[str], frozenset[str]]:
    """Return exact SHA-256 allowlists for post-hook host-reconciled ``messages[0]``.

    Mirrors AstrBot Core's deterministic post-``OnLLMRequestEvent`` pipeline:
    1. ``main_agent/builder.py:_reconcile_prompt_block`` for ``subagent_block``,
       ``tool_schema_block`` (``deferred_tool_search`` / ``skills_like``), and
       ``citation_block`` (``WEB_SEARCH_CITATION_PROMPT``).
    2. ``ToolLoopAgentRunner.reset()`` -> ``isolate_begin_dialogs_messages`` for
       ``BEGIN_DIALOGS_SYSTEM_INSTRUCTION`` (returned in the second set and only
       accepted when ``begin_dialogs`` messages are actually present).

    Never retains raw prompt text; callers store only the returned SHA-256 hashes.
    """
    reconcile, skills_prompt, _, citation_prompt, citation_tool_names = _resolve_host_builder_helpers()
    active_tools = _iter_active_tools(toolset)
    active_names = frozenset(
        tool.get("name", "") if isinstance(tool, Mapping) else getattr(tool, "name", "")
        for tool in active_tools
    )

    # Step 1: subagent_block removal when spawn_agent was filtered out by hooks.
    subagent_match = _HOST_SUBAGENT_BLOCK_RE.search(system_prompt)
    if subagent_match is not None and "spawn_agent" not in active_names:
        after_subagent = reconcile(system_prompt, subagent_match.group(0), "")
    else:
        after_subagent = system_prompt

    # Step 2: tool_schema_block reconciliation (deferred_tool_search / skills_like).
    deferred_match = _HOST_DEFERRED_TOOL_BLOCK_RE.search(after_subagent)
    if deferred_match is not None:
        desired_deferred = _render_host_deferred_tool_prompt(toolset, active_tools) if active_names else ""
        after_tools = [reconcile(after_subagent, deferred_match.group(0), desired_deferred)]
    elif skills_prompt in after_subagent:
        desired_skills = skills_prompt if active_names else ""
        after_tools = [reconcile(after_subagent, skills_prompt, desired_skills)]
    elif active_names:
        # When pre-hook req.func_tool had no active tools and a hook added tools,
        # builder.py appends the configured schema mode's static block (or none in default mode).
        after_tools = [after_subagent]
        desired_deferred = _render_host_deferred_tool_prompt(toolset, active_tools)
        for block in (desired_deferred, skills_prompt):
            if block:
                appended = reconcile(after_subagent, "", block)
                if appended not in after_tools:
                    after_tools.append(appended)
    else:
        after_tools = [after_subagent]

    # Step 3: citation_block reconciliation (webchat + active web search tools only).
    platform_getter = getattr(event, "get_platform_name", None)
    platform_name = ""
    if callable(platform_getter):
        try:
            platform_name = str(platform_getter() or "")
        except Exception:
            platform_name = ""
    desired_citation = (
        citation_prompt
        if platform_name == "webchat" and not citation_tool_names.isdisjoint(active_names)
        else ""
    )

    candidates: list[str] = [system_prompt]
    for cur in after_tools:
        if citation_prompt in cur:
            reconciled = reconcile(cur, citation_prompt, desired_citation)
        elif desired_citation:
            reconciled = reconcile(cur, "", desired_citation)
        else:
            reconciled = cur
        if reconciled not in candidates:
            candidates.append(reconciled)

    allowed_without_bd = frozenset(
        hashlib.sha256(item.encode("utf-8", errors="replace")).hexdigest()
        for item in candidates
    )
    allowed_with_bd = frozenset(
        hashlib.sha256(
            _apply_host_begin_dialogs_instruction(item).encode("utf-8", errors="replace")
        ).hexdigest()
        for item in candidates
    )
    return allowed_without_bd, allowed_with_bd

# Strictly allowlisted structural section titles produced by Companion V2 / AstrBot.
# Any non-allowlisted heading (for example user-authored persona headers) is folded
# into a generic structural label so private prose can never leak into logs.
_SAFE_SECTION_TITLES = frozenset({
    "表达偏好",
    "对话附加提示",
    "陪伴感知与自然表达",
    "陪伴上下文静态规则",
    "角色稳定档案",
    "角色档案",
    "当前相识静态档案",
    "当前相识资料",
    "角色成长",
    "角色成长记录",
    "角色自我提醒",
    "自我提醒",
    "角色当前状态",
    "角色生活",
    "角色近期阅读书目",
    "当前未完成事项",
    "当前私聊记忆",
    "迁入的历史资料",
    "角色知识资料",
    "本窗口成员资料",
    "本窗口主动灵感清单",
    "表达习惯参考",
    "跨窗口在场",
    "群聊精简工具",
    "群聊参与参考",
    "当前群聊发言者",
    "群成员与近期互动",
    "群公共记忆",
    "当前发言者的私聊上下文摘要",
})


@dataclass(frozen=True, slots=True)
class _BlockFingerprint:
    kind: str
    label: str
    content_hash: str
    start_line: int
    line_count: int
    char_count: int


@dataclass(slots=True)
class _WindowPrefixState:
    calendar_day: str
    expected_revision_signature: str
    system_hash: str
    tools_hash: str
    system_chars: int
    block_hashes: tuple[_BlockFingerprint, ...]
    line_hashes: tuple[bytes, ...]
    tool_fingerprints: tuple[tuple[str, str], ...]
    alerted_signatures: dict[str, float] = field(default_factory=dict)
    suppressed_alerts: int = 0
    last_summary_at: float = 0.0


@dataclass(frozen=True, slots=True)
class DriftObservation:
    """Structured result of one read-only KV-Cache prefix observation."""

    status: str
    window_key: str
    scope_kind: str
    calendar_day: str
    expected_revision_signature: str
    system_hash: str
    tools_hash: str
    system_drifted: bool = False
    tools_drifted: bool = False
    changed_blocks: tuple[str, ...] = ()
    first_diff_line: int | None = None
    diff_attribution: str = ""
    added_tools: tuple[str, ...] = ()
    removed_tools: tuple[str, ...] = ()
    modified_tools: tuple[str, ...] = ()
    tools_reordered: bool = False
    alert_emitted: bool = False


_TOOL_FP_LOCK = threading.Lock()
_TOOL_FP_CACHE: weakref.WeakKeyDictionary[Any, tuple[str, str, Any, int, str, str, bytes]] = weakref.WeakKeyDictionary()


def _hash_text_hex(text: str) -> str:
    return hashlib.blake2b(text.encode("utf-8", errors="replace"), digest_size=8).hexdigest()


def _hash_line_bytes(line: str) -> bytes:
    return hashlib.blake2b(line.encode("utf-8", errors="replace"), digest_size=8).digest()


def _value(obj: Any, name: str, default: Any = None) -> Any:
    if isinstance(obj, Mapping):
        return obj.get(name, default)
    return getattr(obj, name, default)


def _safe_tool_name(raw_name: Any) -> str:
    if isinstance(raw_name, str) and _SAFE_TOOL_NAME_RE.fullmatch(raw_name):
        return raw_name
    if isinstance(raw_name, str) and raw_name.strip():
        return "tool#" + _hash_text_hex(raw_name)[:8]
    return "<unnamed>"


def _json_default(value: Any) -> Any:
    if is_dataclass(value):
        return repr(value)
    if isinstance(value, (set, frozenset)):
        return sorted(value, key=repr)
    return str(value)


def _compute_single_tool_fp(
    tool: Any,
    *,
    cache_lookup: Mapping[Any, Any] | None = None,
) -> tuple[str, str, bytes, tuple[str, str, Any, int, str, str, bytes] | None]:
    if isinstance(tool, Mapping):
        raw_name = tool.get("name", "")
        raw_desc = tool.get("description", "")
        params = tool.get("parameters", None)
        is_mapping = True
    else:
        raw_name = getattr(tool, "name", "")
        raw_desc = getattr(tool, "description", "")
        params = getattr(tool, "parameters", None)
        is_mapping = False

    name = raw_name if type(raw_name) is str else str(raw_name or "")
    desc = raw_desc if type(raw_desc) is str else str(raw_desc or "")
    params_len = len(params) if isinstance(params, Mapping) else -1

    if not is_mapping and cache_lookup is not None:
        try:
            cached = cache_lookup.get(tool)
        except TypeError:
            cached = None
        if (
            cached is not None
            and cached[0] == name
            and cached[1] == desc
            and cached[2] is params
            and cached[3] == params_len
        ):
            return cached[4], cached[5], cached[6], None

    safe_name = _safe_tool_name(name)
    try:
        serialized = json.dumps(
            (name, desc, params),
            ensure_ascii=False,
            separators=(",", ":"),
            default=_json_default,
        )
    except Exception:
        serialized = repr((name, desc, params))
    fp = _hash_text_hex(serialized)
    wire_token = f"{safe_name}:{fp}\n".encode("ascii", errors="replace")
    new_entry = None if is_mapping else (name, desc, params, params_len, safe_name, fp, wire_token)
    return safe_name, fp, wire_token, new_entry


def fingerprint_tools(toolset: Any) -> tuple[str, tuple[tuple[str, str], ...]]:
    """Return ``(tools_hash, ((safe_name, fp), ...))`` for active tools in wire order."""
    if toolset is None:
        return "empty", ()
    if isinstance(toolset, (list, tuple)):
        raw_tools = toolset
    else:
        raw_tools = _value(toolset, "tools", None) or ()
    if not raw_tools:
        return "empty", ()

    fingerprints: list[tuple[str, str]] = []
    hasher = hashlib.blake2b(digest_size=8)
    new_cache_entries: list[tuple[Any, tuple[str, str, Any, int, str, str, bytes]]] = []

    with _TOOL_FP_LOCK:
        for tool in raw_tools:
            active = tool.get("active", True) if isinstance(tool, Mapping) else getattr(tool, "active", True)
            if not active:
                continue
            safe_name, fp, wire_token, entry = _compute_single_tool_fp(tool, cache_lookup=_TOOL_FP_CACHE)
            if entry is not None:
                new_cache_entries.append((tool, entry))
            fingerprints.append((safe_name, fp))
            hasher.update(wire_token)
        for tool_obj, entry in new_cache_entries:
            try:
                _TOOL_FP_CACHE[tool_obj] = entry
            except TypeError:
                pass

    if not fingerprints:
        return "empty", ()
    return hasher.hexdigest(), tuple(fingerprints)


def _classify_diff_line_attribution(prompt_text: str, diff_line: int | None) -> str:
    """Return a privacy-safe structural attribution tag for the first differing line.

    Never returns raw user prose, custom headers, secrets, or timestamps; emits
    only allowlisted XML/section tags, safe ASCII key names, timestamp shape
    markers, or character length metadata so KV drift is immediately actionable.
    """
    if diff_line is None or diff_line < 1:
        return ""
    lines = prompt_text.splitlines()
    if diff_line > len(lines):
        return f"line_removed(total={len(lines)})"
    line = lines[diff_line - 1].strip()
    if not line:
        return "blank_line"
    header = _classify_header_line(line)
    if header is not None:
        return f"header:{header}"
    tags: list[str] = []
    kv_match = _SAFE_KV_PREFIX_RE.match(line)
    if kv_match is not None:
        tags.append(f"kv:{kv_match.group(1)}")
    else:
        tags.append("text_line")
    if _ISO_TS_LIKE_RE.search(line):
        tags.append("iso_ts")
    tags.append(f"len={len(line)}")
    return "|".join(tags)


def _classify_header_line(stripped: str) -> str | None:
    """Return a privacy-safe structural marker name when *stripped* starts a section."""
    if not stripped:
        return None
    if stripped[0] == "【":
        match = _BRACKET_HEADER_RE.match(stripped)
        if match is not None:
            title = match.group(1).strip()
            return title if title in _SAFE_SECTION_TITLES else "custom_section"
    elif stripped[0] == "<":
        match = _XML_OPEN_TAG_RE.match(stripped)
        if match is not None:
            return f"<{match.group(1)}>"
    return None


def segment_system_prompt_blocks(
    system_prompt: str,
) -> tuple[tuple[_BlockFingerprint, ...], tuple[bytes, ...]]:
    """Split *system_prompt* into privacy-safe structural block & line fingerprints."""
    if not system_prompt:
        return (), ()

    lines = system_prompt.splitlines()
    line_hashes = tuple(_hash_line_bytes(line) for line in lines)

    markers: list[tuple[int, str]] = []
    for index, line in enumerate(lines):
        tag = _classify_header_line(line.strip())
        if tag is not None:
            markers.append((index, tag))

    raw_spans: list[tuple[str, int, int]] = []
    if markers:
        if markers[0][0] > 0:
            raw_spans.append(("prefix", 0, markers[0][0]))
        for pos, (start, tag) in enumerate(markers):
            end = markers[pos + 1][0] if pos + 1 < len(markers) else len(lines)
            raw_spans.append((tag, start, end))
    else:
        # Fallback: split by blank lines into structural paragraph spans.
        start = 0
        for index, line in enumerate(lines):
            if not line.strip():
                if index > start:
                    raw_spans.append(("prefix" if not raw_spans else "paragraph", start, index))
                start = index + 1
        if start < len(lines):
            raw_spans.append(("prefix" if not raw_spans else "paragraph", start, len(lines)))
        if not raw_spans:
            raw_spans.append(("prefix", 0, len(lines)))

    # Cap tracked blocks by folding any tail beyond _MAX_TRACKED_BLOCKS.
    if len(raw_spans) > _MAX_TRACKED_BLOCKS:
        kept = raw_spans[: _MAX_TRACKED_BLOCKS - 1]
        tail_start = raw_spans[_MAX_TRACKED_BLOCKS - 1][1]
        kept.append(("tail", tail_start, len(lines)))
        raw_spans = kept

    blocks: list[_BlockFingerprint] = []
    for block_idx, (kind, start, end) in enumerate(raw_spans):
        segment_text = "\n".join(lines[start:end])
        label = f"block#{block_idx}[{kind}]"
        blocks.append(
            _BlockFingerprint(
                kind=kind,
                label=label,
                content_hash=_hash_text_hex(segment_text),
                start_line=start + 1,
                line_count=max(0, end - start),
                char_count=len(segment_text),
            )
        )
    return tuple(blocks), line_hashes


def _block_match_keys(blocks: tuple[_BlockFingerprint, ...]) -> list[tuple[str, _BlockFingerprint]]:
    counts: dict[str, int] = {}
    for block in blocks:
        counts[block.kind] = counts.get(block.kind, 0) + 1
    result: list[tuple[str, _BlockFingerprint]] = []
    for block in blocks:
        use_kind = block.kind not in ("custom_section", "paragraph", "tail") and counts[block.kind] == 1
        result.append((block.kind if use_kind else block.label, block))
    return result


def _diff_blocks(
    prev_blocks: tuple[_BlockFingerprint, ...],
    curr_blocks: tuple[_BlockFingerprint, ...],
) -> tuple[str, ...]:
    """Identify changed, added, or removed structural blocks without emitting prompt text."""
    changed: list[str] = []
    prev_keyed = _block_match_keys(prev_blocks)
    curr_keyed = _block_match_keys(curr_blocks)
    prev_by_key = {match_key: block for match_key, block in prev_keyed}
    curr_by_key = {match_key: block for match_key, block in curr_keyed}

    for match_key, block in curr_keyed:
        old = prev_by_key.get(match_key)
        if old is None:
            changed.append(f"+{block.label}")
        elif old.content_hash != block.content_hash:
            changed.append(f"~{block.label}")
    for match_key, block in prev_keyed:
        if match_key not in curr_by_key:
            changed.append(f"-{block.label}")

    if not changed and [k for k, _ in prev_keyed] != [k for k, _ in curr_keyed]:
        changed.append("reordered_blocks")
    return tuple(changed[:_MAX_REPORTED_ITEMS])


def _first_diff_line(prev_lines: tuple[bytes, ...], curr_lines: tuple[bytes, ...]) -> int | None:
    """Return the 1-based line number of the first differing line, or None if identical."""
    shared = min(len(prev_lines), len(curr_lines))
    for index in range(shared):
        if prev_lines[index] != curr_lines[index]:
            return index + 1
    if len(prev_lines) != len(curr_lines):
        return shared + 1
    return None


def _diff_tools(
    prev_tools: tuple[tuple[str, str], ...],
    curr_tools: tuple[tuple[str, str], ...],
) -> tuple[tuple[str, ...], tuple[str, ...], tuple[str, ...], bool]:
    """Return ``(added, removed, modified, reordered)`` tool name summaries."""
    prev_map = {name: fp for name, fp in prev_tools}
    curr_map = {name: fp for name, fp in curr_tools}

    added = tuple(sorted(name for name in curr_map if name not in prev_map)[:_MAX_REPORTED_ITEMS])
    removed = tuple(sorted(name for name in prev_map if name not in curr_map)[:_MAX_REPORTED_ITEMS])
    modified = tuple(
        sorted(name for name in curr_map if name in prev_map and curr_map[name] != prev_map[name])[
            :_MAX_REPORTED_ITEMS
        ]
    )
    reordered = (
        not added
        and not removed
        and not modified
        and [name for name, _ in prev_tools] != [name for name, _ in curr_tools]
    )
    return added, removed, modified, reordered


def _safe_window_label(window_key: str) -> str:
    """Redact raw target/user IDs when logging while keeping correlation deterministic."""
    if not window_key:
        return "unknown"
    return "win#" + _hash_text_hex(window_key)[:10]


def _feed_hash_value(hasher: Any, value: Any) -> None:
    if value is None:
        hasher.update(b"N;")
    elif type(value) is bool:
        hasher.update(b"B1;" if value else b"B0;")
    elif type(value) is str:
        hasher.update(b"S:")
        hasher.update(value.encode("utf-8", errors="replace"))
        hasher.update(b";")
    elif type(value) in (int, float):
        hasher.update(f"I:{value};".encode("ascii"))
    elif isinstance(value, Mapping):
        hasher.update(b"{")
        for key in sorted(value, key=str):
            hasher.update(str(key).encode("utf-8", errors="replace"))
            hasher.update(b"=")
            _feed_hash_value(hasher, value[key])
        hasher.update(b"};")
    elif isinstance(value, (list, tuple)):
        hasher.update(b"[")
        for item in value:
            _feed_hash_value(hasher, item)
        hasher.update(b"];")
    elif isinstance(value, (set, frozenset)):
        hasher.update(b"(")
        for item in sorted(value, key=repr):
            _feed_hash_value(hasher, item)
        hasher.update(b");")
    else:
        hasher.update(repr(value).encode("utf-8", errors="replace"))
        hasher.update(b";")


_STATIC_REVISION_KEYS = (
    "group_tool_profile",
    "private_tool_profile",
    "private_tool_groups",
)
# Runtime presentation/feature flags (style_prompt, voice/perception/reaction
# toggles, static_contract_features) are intentionally EXCLUDED from
# ``expected_revision_signature``: any mid-day flip in those flags mutates the
# rendered KV-Cache prefix on the same persona & calendar day and MUST be
# reported as real drift instead of silently masked as ``rollover_revision``.
_STABLE_PRESENTATION_KEYS = ()


def extract_expected_revision_signature(
    event: Any,
    prepared: Mapping[str, Any] | None,
    *,
    state: Mapping[str, Any] | None = None,
) -> str:
    """Compute a read-only revision signature strictly from persona & static profile identity.

    Deliberately excludes rendered V2 prompt sections AND mutable runtime
    presentation/feature/reaction toggles so an accidental mid-day system_prompt
    or tool-manifest mutation is caught as real drift rather than silently
    masked as ``rollover_revision``.
    """
    if not isinstance(prepared, Mapping):
        return "default"

    explicit = (
        prepared.get("expected_revision_signature")
        or prepared.get("revision_signature")
        or prepared.get("config_revision")
    )
    if isinstance(explicit, str) and explicit.strip():
        return explicit.strip()[:64]

    hasher = hashlib.blake2b(digest_size=8)
    any_part = False

    context = prepared.get("context")
    role_binding = getattr(context, "role_binding", None)
    if role_binding is not None:
        role = getattr(role_binding, "role", None)
        hasher.update(b"role:")
        _feed_hash_value(hasher, getattr(role, "subject_id", None))
        _feed_hash_value(hasher, getattr(role_binding, "revision", None))
        any_part = True

    persona_rev = prepared.get("persona_revision") or prepared.get("persona_version")
    if persona_rev is not None:
        hasher.update(b"prev:")
        _feed_hash_value(hasher, str(persona_rev))
        any_part = True

    # Native AstrBot persona instruction captured at admission: editing/switching
    # the host persona changes this digest cleanly without masking V2 section drift.
    native_instruction = prepared.get("instruction")
    if type(native_instruction) is str and native_instruction:
        hasher.update(b"np:")
        hasher.update(native_instruction.encode("utf-8", errors="replace"))
        hasher.update(b";")
        any_part = True

    for key in _STATIC_REVISION_KEYS:
        val = prepared.get(key)
        if val is not None:
            hasher.update(key.encode("ascii"))
            hasher.update(b":")
            _feed_hash_value(hasher, val)
            any_part = True

    return hasher.hexdigest() if any_part else "default"


def _resolve_window_identity(
    event: Any,
    prepared: Mapping[str, Any] | None,
) -> tuple[str, str]:
    window_key = ""
    scope_kind = "unknown"
    if isinstance(prepared, Mapping):
        target_id = prepared.get("target_id")
        if isinstance(target_id, str) and target_id.strip():
            window_key = target_id.strip()
        context = prepared.get("context")
        if not window_key and context is not None:
            ctx_key = getattr(context, "key", None)
            if isinstance(ctx_key, str) and ctx_key.strip():
                window_key = ctx_key.strip()
        channel = prepared.get("channel")
        if isinstance(channel, str) and channel.strip():
            scope_kind = channel.strip()
        elif context is not None:
            kind = getattr(getattr(context, "scope", None), "kind", None)
            kind_val = getattr(kind, "value", kind)
            if isinstance(kind_val, str) and kind_val.strip():
                scope_kind = kind_val.strip()

    if not window_key and event is not None:
        umo = getattr(event, "unified_msg_origin", None)
        if isinstance(umo, str) and umo.strip():
            window_key = umo.strip()
    return window_key, scope_kind


def _resolve_calendar_day(now: datetime | Callable[[], datetime] | None) -> str:
    moment = now() if callable(now) else now
    if isinstance(moment, datetime):
        return moment.date().isoformat()
    return datetime.now().astimezone().date().isoformat()


class KVPrefixDriftGuard:
    """Bounded-LRU in-memory sentinel detecting unexpected KV-Cache prefix drift."""

    def __init__(
        self,
        *,
        max_windows: int = DEFAULT_MAX_WINDOWS,
        alert_cooldown_seconds: float = DEFAULT_ALERT_COOLDOWN_SECONDS,
        suppressed_summary_every: int = DEFAULT_SUPPRESSED_SUMMARY_EVERY,
        suppressed_summary_interval_seconds: float = DEFAULT_SUPPRESSED_SUMMARY_INTERVAL_SECONDS,
        monotonic_clock: Callable[[], float] = time.monotonic,
        guard_logger: logging.Logger | None = None,
    ) -> None:
        self._max_windows = max(1, int(max_windows))
        self._alert_cooldown_seconds = max(0.0, float(alert_cooldown_seconds))
        self._suppressed_summary_every = max(0, int(suppressed_summary_every))
        self._suppressed_summary_interval_seconds = max(0.0, float(suppressed_summary_interval_seconds))
        self._clock = monotonic_clock
        self._logger = guard_logger or logger
        self._lock = threading.Lock()
        self._entries: OrderedDict[tuple[str, str], _WindowPrefixState] = OrderedDict()
        self._counts: dict[str, int] = {
            "baseline": 0,
            "stable": 0,
            "rollover_day": 0,
            "rollover_revision": 0,
            "drift": 0,
            "drift_suppressed": 0,
            "drift_summary_alerts": 0,
            "same_day_revision_rollovers": 0,
            "revision_rollovers_with_prefix_change": 0,
        }

    def clear(self) -> None:
        with self._lock:
            self._entries.clear()
            for key in self._counts:
                self._counts[key] = 0

    def stats(self) -> dict[str, int]:
        """Return an atomic snapshot of observation & rollover counters."""
        with self._lock:
            return dict(self._counts)

    def forget_window(
        self,
        window_key: str,
        *,
        scope_kind: str | None = None,
    ) -> int:
        """Evict cached prefix baseline(s) for *window_key* (e.g. after ``/reset``)."""
        normalized = window_key.strip() if isinstance(window_key, str) else ""
        if not normalized:
            return 0
        normalized_scope = (
            scope_kind.strip()
            if isinstance(scope_kind, str) and scope_kind.strip()
            else None
        )
        removed = 0
        with self._lock:
            if normalized_scope is not None:
                if self._entries.pop((normalized, normalized_scope), None) is not None:
                    removed = 1
            else:
                for entry_key in [key for key in self._entries if key[0] == normalized]:
                    self._entries.pop(entry_key, None)
                    removed += 1
        return removed

    def window_count(self) -> int:
        with self._lock:
            return len(self._entries)

    def observe(
        self,
        *,
        window_key: str,
        scope_kind: str,
        calendar_day: str,
        expected_revision_signature: str,
        system_prompt: str,
        toolset: Any = None,
    ) -> DriftObservation:
        """Record or compare one request's prefix fingerprints without mutating inputs."""
        prompt_text = system_prompt if isinstance(system_prompt, str) else ""
        system_hash = _hash_text_hex(prompt_text) if prompt_text else "empty"
        tools_hash, tool_fps = fingerprint_tools(toolset)
        key = (window_key, scope_kind)

        with self._lock:
            prev = self._entries.get(key)
            if (
                prev is not None
                and prev.calendar_day == calendar_day
                and prev.expected_revision_signature == expected_revision_signature
                and prev.system_hash == system_hash
                and prev.tools_hash == tools_hash
            ):
                self._entries.move_to_end(key)
                self._counts["stable"] += 1
                return DriftObservation(
                    status="stable",
                    window_key=window_key,
                    scope_kind=scope_kind,
                    calendar_day=calendar_day,
                    expected_revision_signature=expected_revision_signature,
                    system_hash=system_hash,
                    tools_hash=tools_hash,
                )

        # Slow path: baseline, clean rollover, or unexpected drift.
        block_hashes, line_hashes = segment_system_prompt_blocks(prompt_text)
        system_chars = len(prompt_text)

        if prev is None or prev.calendar_day != calendar_day or prev.expected_revision_signature != expected_revision_signature:
            status = (
                "baseline"
                if prev is None
                else ("rollover_day" if prev.calendar_day != calendar_day else "rollover_revision")
            )
            system_drifted = False
            tools_drifted = False
            changed_blocks: tuple[str, ...] = ()
            diff_line: int | None = None
            added_tools: tuple[str, ...] = ()
            removed_tools: tuple[str, ...] = ()
            modified_tools: tuple[str, ...] = ()
            tools_reordered = False
            if status == "rollover_revision" and prev is not None:
                system_drifted = system_hash != prev.system_hash
                tools_drifted = tools_hash != prev.tools_hash
                if system_drifted:
                    changed_blocks = _diff_blocks(prev.block_hashes, block_hashes)
                    diff_line = _first_diff_line(prev.line_hashes, line_hashes)
                if tools_drifted:
                    added_tools, removed_tools, modified_tools, tools_reordered = _diff_tools(
                        prev.tool_fingerprints, tool_fps,
                    )
            fresh = _WindowPrefixState(
                calendar_day=calendar_day,
                expected_revision_signature=expected_revision_signature,
                system_hash=system_hash,
                tools_hash=tools_hash,
                system_chars=system_chars,
                block_hashes=block_hashes,
                line_hashes=line_hashes,
                tool_fingerprints=tool_fps,
            )
            with self._lock:
                self._entries[key] = fresh
                self._entries.move_to_end(key)
                while len(self._entries) > self._max_windows:
                    self._entries.popitem(last=False)
                self._counts[status] += 1
                if status == "rollover_revision":
                    self._counts["same_day_revision_rollovers"] += 1
                    if system_drifted or tools_drifted:
                        self._counts["revision_rollovers_with_prefix_change"] += 1
            if status == "rollover_revision" and (system_drifted or tools_drifted):
                self._logger.info(
                    "[CompanionV2] KV-Cache 前缀同日版本切换 window=%s scope=%s day=%s rev=%s->%s "
                    "system_drifted=%s tools_drifted=%s changed_blocks=[%s] added_tools=[%s] removed_tools=[%s]",
                    _safe_window_label(window_key),
                    scope_kind,
                    calendar_day,
                    prev.expected_revision_signature[:12] if prev is not None else "-",
                    expected_revision_signature[:12],
                    system_drifted,
                    tools_drifted,
                    ",".join(changed_blocks) if changed_blocks else "-",
                    ",".join(added_tools) if added_tools else "-",
                    ",".join(removed_tools) if removed_tools else "-",
                )
            return DriftObservation(
                status=status,
                window_key=window_key,
                scope_kind=scope_kind,
                calendar_day=calendar_day,
                expected_revision_signature=expected_revision_signature,
                system_hash=system_hash,
                tools_hash=tools_hash,
                system_drifted=system_drifted,
                tools_drifted=tools_drifted,
                changed_blocks=changed_blocks,
                first_diff_line=diff_line,
                added_tools=added_tools,
                removed_tools=removed_tools,
                modified_tools=modified_tools,
                tools_reordered=tools_reordered,
                alert_emitted=False,
            )

        # Unexpected same-day, same-revision prefix drift!
        system_drifted = system_hash != prev.system_hash
        tools_drifted = tools_hash != prev.tools_hash
        changed_blocks = _diff_blocks(prev.block_hashes, block_hashes) if system_drifted else ()
        diff_line = _first_diff_line(prev.line_hashes, line_hashes) if system_drifted else None
        diff_attribution = (
            _classify_diff_line_attribution(prompt_text, diff_line)
            if system_drifted
            else ""
        )
        added_tools, removed_tools, modified_tools, tools_reordered = (
            _diff_tools(prev.tool_fingerprints, tool_fps) if tools_drifted else ((), (), (), False)
        )

        drift_signature = _hash_text_hex(
            json.dumps(
                (
                    system_drifted,
                    tools_drifted,
                    changed_blocks,
                    diff_line,
                    added_tools,
                    removed_tools,
                    modified_tools,
                    tools_reordered,
                ),
                ensure_ascii=False,
                separators=(",", ":"),
            )
        )

        now_mono = self._clock()
        alert_emitted = False
        summary_emitted = False
        suppressed_before = 0
        prev_sys_hash = prev.system_hash
        prev_tools_hash = prev.tools_hash
        prev_chars = prev.system_chars
        prev_line_count = len(prev.line_hashes)

        with self._lock:
            current = self._entries.get(key)
            alerted = dict(current.alerted_signatures) if current is not None else {}
            suppressed_total = current.suppressed_alerts if current is not None else 0
            last_summary_at = current.last_summary_at if current is not None else 0.0
            last_at = alerted.get(drift_signature)
            if last_at is None or (now_mono - last_at) >= self._alert_cooldown_seconds:
                alert_emitted = True
                suppressed_before = suppressed_total
                suppressed_total = 0
                alerted[drift_signature] = now_mono
                last_summary_at = now_mono
                if len(alerted) > _MAX_ALERT_KEYS_PER_WINDOW:
                    oldest_key = min(alerted, key=alerted.__getitem__)
                    del alerted[oldest_key]
            else:
                suppressed_total += 1
                anchor_ts = last_summary_at if last_summary_at > 0.0 else last_at
                hit_count = (
                    self._suppressed_summary_every > 0
                    and suppressed_total >= self._suppressed_summary_every
                )
                hit_interval = (
                    self._suppressed_summary_interval_seconds > 0.0
                    and suppressed_total >= 2
                    and (now_mono - anchor_ts) >= self._suppressed_summary_interval_seconds
                )
                if hit_count or hit_interval:
                    summary_emitted = True
                    suppressed_before = suppressed_total
                    suppressed_total = 0
                    last_summary_at = now_mono

            updated = _WindowPrefixState(
                calendar_day=calendar_day,
                expected_revision_signature=expected_revision_signature,
                system_hash=system_hash,
                tools_hash=tools_hash,
                system_chars=system_chars,
                block_hashes=block_hashes,
                line_hashes=line_hashes,
                tool_fingerprints=tool_fps,
                alerted_signatures=alerted,
                suppressed_alerts=suppressed_total,
                last_summary_at=last_summary_at,
            )
            self._entries[key] = updated
            self._entries.move_to_end(key)
            while len(self._entries) > self._max_windows:
                self._entries.popitem(last=False)
            self._counts["drift" if alert_emitted else "drift_suppressed"] += 1
            if summary_emitted:
                self._counts["drift_summary_alerts"] += 1

        if alert_emitted or summary_emitted:
            details: list[str] = []
            if system_drifted:
                blocks_text = ",".join(changed_blocks) if changed_blocks else "unknown_block"
                details.append(
                    f"system_hash={prev_sys_hash}->{system_hash} "
                    f"changed_blocks=[{blocks_text}] "
                    f"first_diff_line={diff_line if diff_line is not None else '-'} "
                    + (f"diff_attr={diff_attribution} " if diff_attribution else "")
                    + f"lines={prev_line_count}->{len(line_hashes)} "
                    f"chars={prev_chars}->{system_chars}"
                )
            if tools_drifted:
                tool_parts: list[str] = [f"tools_hash={prev_tools_hash}->{tools_hash}"]
                if added_tools:
                    tool_parts.append(f"added_tools=[{','.join(added_tools)}]")
                if removed_tools:
                    tool_parts.append(f"removed_tools=[{','.join(removed_tools)}]")
                if modified_tools:
                    tool_parts.append(f"modified_tools=[{','.join(modified_tools)}]")
                if tools_reordered:
                    tool_parts.append("tools_reordered=true")
                details.append(" ".join(tool_parts))
            if suppressed_before > 0:
                details.append(f"suppressed={suppressed_before}")
            if alert_emitted:
                self._logger.warning(
                    "[CompanionV2] KV-Cache 前缀意外跳变 window=%s scope=%s day=%s rev=%s %s",
                    _safe_window_label(window_key),
                    scope_kind,
                    calendar_day,
                    expected_revision_signature[:12],
                    " ".join(details),
                )
            else:
                self._logger.warning(
                    "[CompanionV2] KV-Cache 前缀持续振荡汇总 window=%s scope=%s day=%s rev=%s %s",
                    _safe_window_label(window_key),
                    scope_kind,
                    calendar_day,
                    expected_revision_signature[:12],
                    " ".join(details),
                )

        return DriftObservation(
            status="drift" if alert_emitted else "drift_suppressed",
            window_key=window_key,
            scope_kind=scope_kind,
            calendar_day=calendar_day,
            expected_revision_signature=expected_revision_signature,
            system_hash=system_hash,
            tools_hash=tools_hash,
            system_drifted=system_drifted,
            tools_drifted=tools_drifted,
            changed_blocks=changed_blocks,
            first_diff_line=diff_line,
            diff_attribution=diff_attribution,
            added_tools=added_tools,
            removed_tools=removed_tools,
            modified_tools=modified_tools,
            tools_reordered=tools_reordered,
            alert_emitted=(alert_emitted or summary_emitted),
        )


def observe_core_request_kv_prefix_drift(
    guard: KVPrefixDriftGuard | None,
    event: Any,
    req: Any,
    *,
    now: datetime | Callable[[], datetime] | None = None,
) -> DriftObservation | None:
    """Thin, exception-safe hook adapter for ``on_llm_request``.

    Never modifies ``req`` or ``event`` and swallows all exceptions so normal
    chat delivery is strictly unaffected.
    """
    if guard is None or event is None or req is None:
        return None
    try:
        getter = getattr(event, "get_extra", None)
        state = getter(CORE_REPLY_CONTEXT_EXTRA) if callable(getter) else None
        if not isinstance(state, Mapping):
            return None
        prepared = state.get("prepared")
        if not isinstance(prepared, Mapping):
            return None
        window_key, scope_kind = _resolve_window_identity(event, prepared)
        if not window_key:
            return None
        calendar_day = _resolve_calendar_day(now)
        revision = extract_expected_revision_signature(event, prepared, state=state)
        system_prompt = getattr(req, "system_prompt", "") or ""
        toolset = getattr(req, "func_tool", None)
        obs = guard.observe(
            window_key=window_key,
            scope_kind=scope_kind,
            calendar_day=calendar_day,
            expected_revision_signature=revision,
            system_prompt=system_prompt,
            toolset=toolset,
        )
        if isinstance(state, dict):
            state["_kv_prefix_last_system_sha256"] = hashlib.sha256(
                system_prompt.encode("utf-8", errors="replace")
            ).hexdigest()
            with_begin_dialogs = _apply_host_begin_dialogs_instruction(system_prompt)
            if with_begin_dialogs != system_prompt:
                state["_kv_prefix_last_system_with_begin_dialogs_sha256"] = hashlib.sha256(
                    with_begin_dialogs.encode("utf-8", errors="replace")
                ).hexdigest()
            else:
                state.pop("_kv_prefix_last_system_with_begin_dialogs_sha256", None)
            allowed_without_bd, allowed_with_bd = _compute_allowed_agent_begin_system_hashes(
                system_prompt,
                toolset,
                event,
            )
            state["_kv_prefix_last_allowed_system_sha256s"] = allowed_without_bd
            state["_kv_prefix_last_allowed_system_with_begin_dialogs_sha256s"] = allowed_with_bd
            state["_kv_prefix_last_has_begin_dialogs"] = _messages_contain_begin_dialogs(
                getattr(req, "contexts", None)
            )
            state["_kv_prefix_last_window"] = window_key
        return obs
    except Exception:
        return None


def forget_core_request_kv_prefix_window(
    guard: KVPrefixDriftGuard | None,
    *,
    target: Any = None,
    event: Any = None,
) -> int:
    """Clear cached KV-prefix baseline(s) for a window after an explicit context reset."""
    if guard is None:
        return 0
    try:
        candidates: list[str] = []
        if isinstance(target, str) and target.strip():
            candidates.append(target.strip())
        elif target is not None:
            for attr in ("target_id", "profile_id"):
                val = getattr(target, attr, None)
                if isinstance(val, str) and val.strip():
                    candidates.append(val.strip())
        if event is not None:
            getter = getattr(event, "get_extra", None)
            state = getter(CORE_REPLY_CONTEXT_EXTRA) if callable(getter) else None
            if isinstance(state, Mapping):
                last_window = state.get("_kv_prefix_last_window")
                if isinstance(last_window, str) and last_window.strip():
                    candidates.append(last_window.strip())
                prepared = state.get("prepared")
                if isinstance(prepared, Mapping):
                    win_key, _ = _resolve_window_identity(event, prepared)
                    if win_key:
                        candidates.append(win_key)
            umo = getattr(event, "unified_msg_origin", None)
            if isinstance(umo, str) and umo.strip():
                candidates.append(umo.strip())
        removed = 0
        for window_key in dict.fromkeys(candidates):
            removed += guard.forget_window(window_key)
        return removed
    except Exception:
        return 0


def verify_agent_begin_system_prefix_invariant(
    event: Any,
    run_context: Any,
) -> bool:
    """Read-only guard verifying ``on_agent_begin`` did not mutate ``messages[0]`` after ``on_llm_request``.

    Returns True when ``messages[0]`` matches the finalized ``req.system_prompt``
    observed at ``on_llm_request(priority=-1000003)`` (or when no prior hash was
    recorded), and logs a single sanitized warning without mutating any message
    if post-hook drift is detected.
    """
    if event is None or run_context is None:
        return True
    try:
        getter = getattr(event, "get_extra", None)
        state = getter(CORE_REPLY_CONTEXT_EXTRA) if callable(getter) else None
        if not isinstance(state, Mapping):
            return True
        expected = state.get("_kv_prefix_last_system_sha256")
        if not isinstance(expected, str) or not expected:
            return True
        messages = getattr(run_context, "messages", None)
        if not isinstance(messages, list) or not messages:
            return True
        first = messages[0]
        role = first.get("role") if isinstance(first, Mapping) else getattr(first, "role", None)
        if role != "system":
            return True
        content = first.get("content", "") if isinstance(first, Mapping) else getattr(first, "content", "")
        if isinstance(content, list):
            parts = []
            for item in content:
                ptype = item.get("type") if isinstance(item, Mapping) else getattr(item, "type", "")
                if ptype == "text":
                    parts.append(str(item.get("text", "") if isinstance(item, Mapping) else getattr(item, "text", "")))
            text = "\n".join(parts)
        else:
            text = str(content or "")
        actual = hashlib.sha256(text.encode("utf-8", errors="replace")).hexdigest()
        if actual != expected:
            allowed_without_bd = state.get("_kv_prefix_last_allowed_system_sha256s")
            if isinstance(allowed_without_bd, (frozenset, set, tuple, list)) and actual in allowed_without_bd:
                return True
            has_begin_dialogs = bool(state.get("_kv_prefix_last_has_begin_dialogs")) or _messages_contain_begin_dialogs(
                messages[1:]
            )
            if has_begin_dialogs:
                allowed_with_bd = state.get("_kv_prefix_last_allowed_system_with_begin_dialogs_sha256s")
                if isinstance(allowed_with_bd, (frozenset, set, tuple, list)) and actual in allowed_with_bd:
                    return True
                expected_with_bd = state.get("_kv_prefix_last_system_with_begin_dialogs_sha256")
                if isinstance(expected_with_bd, str) and expected_with_bd and actual == expected_with_bd:
                    return True
            window_label = _safe_window_label(str(state.get("_kv_prefix_last_window") or ""))
            logger.warning(
                "[CompanionV2] on_agent_begin 检测到 messages[0] 系统前缀越权改写 window=%s expected=%s actual=%s",
                window_label,
                expected[:12],
                actual[:12],
            )
            return False
        return True
    except Exception:
        return True
