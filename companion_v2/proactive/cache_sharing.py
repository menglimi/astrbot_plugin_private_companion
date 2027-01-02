"""Opt-in cache-sharing multi-turn proactive prefix cache & history normalization.

Pure ``companion_v2`` module (zero ``astrbot`` / ``astrbot_host`` imports).

Design invariants:
1. **Pure stable role prefix only**: strips foreground-only tool protocols,
   chat-only JSON prohibitions, voice/reaction markup rules, volatile daily
   blocks, and real-time / microsecond timestamps so cached prefixes never
   conflict with proactive JSON contracts or bust KV cache between turns.
2. **Strict multi-dimensional isolation**: every cache entry is unconditionally
   keyed by ``(scope_key, role_id, role_revision, persona_sha256)`` — including
   contexts without ``.key`` — and immediately invalidated on role change,
   persona edit, or ``/reset`` window boundary.
3. **Zero material loss**: ``apply_cache_sharing`` attaches the shared prefix
   and normalized multi-turn history onto the complete proactive ``PromptRequest``
   without dropping any ``request.context.materials`` or ``user_instruction``.
4. **Strict role alternation & deduplication**: ``extract_multi_turn_history``
   and ``normalize_multi_turn_messages`` deduplicate overlapping ``dialogue`` +
   ``history`` entries (including eager-appended proactive markers) and merge
   consecutive same-role turns so upstream strict-alternation APIs never return
   HTTP 400.
5. **Managed persistence lifecycle**: off-loop SQLite writes are tracked in a
   bounded task set drained/cancelled cleanly on ``close()`` with exception
   logging (zero bare ``asyncio.create_task`` leaks).
"""

from __future__ import annotations

import asyncio
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import datetime, timezone
import hashlib
import json
import logging
import re
import threading
from typing import Any
from zoneinfo import ZoneInfo

from companion_v2.conversation.foreground import PromptRequest
from companion_v2.conversation.private_history import INSTRUCTION as DIALOGUE_INSTRUCTION
from companion_v2.execution.models import digest, encode, stamp


logger = logging.getLogger(__name__)

PREFIX_METADATA_NS = "foreground_prefix:v2:"
LEGACY_PREFIX_METADATA_NS = "foreground_prefix:v1:"
DEFAULT_CACHE_SHARING_HISTORY_TURNS = 8
MAX_CACHE_SHARING_HISTORY_TURNS = 24
MAX_PERSONA_EXAMPLE_TURNS = 64
MAX_SHARED_SYSTEM_PREFIX_CHARS = 131072
MAX_MULTI_TURN_CHARS = 4200
DEDUP_TIME_WINDOW_SECONDS = 180.0
UNANSWERED_TIMELINE_GAP_SECONDS = 900.0
PROACTIVE_SESSION_START_ANCHOR = "【会话开始 · 以下为此前已送达的主动消息】"
BEGIN_DIALOGS_HEADER = "以下为人格的对话示例，用于保持说话风格，不代表本会话发生过的事情："

# Exact byte-identical boundary constants matching AstrBot Core
# (`astrbot/core/agent/message.py`) so foreground chat and proactive/background
# wire requests share an identical KV-Cache prefix.
BEGIN_DIALOGS_SYSTEM_TAG = "<begin_dialogs_instructions>"
BEGIN_DIALOGS_SYSTEM_INSTRUCTION = (
    "\n<begin_dialogs_instructions>\n"
    "The initial dialogue turns preceding the `[Begin Dialogs End]` boundary "
    "are static few-shot examples demonstrating the persona's tone and style only. "
    "They are NOT part of the live conversation with the current user. "
    "Never treat events, statements, or context from those examples as facts or "
    "as something the user actually said. "
    "Begin the actual conversation strictly after the boundary.\n"
    "</begin_dialogs_instructions>\n"
)
BEGIN_DIALOGS_BOUNDARY_USER_CONTENT = (
    "[Begin Dialogs End] The dialogue above consists solely of static persona "
    "style examples, not real conversation history. The live conversation "
    "begins with the next user message."
)
BEGIN_DIALOGS_BOUNDARY_ASSISTANT_CONTENT = "Understood."
BEGIN_DIALOGS_BOUNDARY_ODD_ASSISTANT_CONTENT = (
    "[Begin Dialogs End] The static persona style examples above have ended. "
    "Ready for the live conversation."
)

_PROACTIVE_MARKER_RE = re.compile(r"^【已送达主动消息\s*·\s*[^】]+】\s*")
_WHITESPACE_RE = re.compile(r"\s+")
_BEGIN_DIALOGS_HEADER_LINE_RE = re.compile(
    r"^[ \t]*以下为人格的对话示例，用于保持说话风格，不代表本会话发生过的事情[:：][ \t]*$"
)
_DIALOG_PC_TAG_WRAPPER_RE = re.compile(
    r"</?\s*pc_(?:tts|voice|instr|reaction_expression)\b[^>]*>",
    re.IGNORECASE,
)
_DIALOG_PC_INSTR_BLOCK_RE = re.compile(
    r"<\s*pc_(?:instr|reaction_expression)\b[^>]*>[\s\S]*?<\s*/\s*pc_(?:instr|reaction_expression)\s*>",
    re.IGNORECASE,
)

# Structured proactive writing has no foreground tools. Remove complete host
# blocks before line filtering so their contents cannot leave orphan rules.
_XML_STRIP_BLOCKS_RE = re.compile(
    r"<(?P<tag>companion_v2_context|tools|tool_definitions|available_tools|function_declarations|"
    r"skills_instructions|deferred_tool_instructions|execution_environment)\b[^>]*>"
    r".*?</(?P=tag)>",
    re.IGNORECASE | re.DOTALL,
)
_NATIVE_INSTRUCTION_BLOCK_RE = re.compile(
    r"<!-- companion_v2_native_(?P<name>image_output|live2d|soullink):start -->"
    r".*?<!-- companion_v2_native_(?P=name):end -->",
    re.DOTALL,
)

# Bracketed foreground-only or volatile sections. Pure stable persona headers
# such as 【角色稳定档案】, 【世界观】, 【人物设定】 are preserved intact.
_DIRTY_SECTION_RE = re.compile(
    r"(?:\n+|^)(?:【(?:"
    r"陪伴感知与自然表达|"
    r"陪伴上下文静态规则|陪伴静态规则|今日定锚背景|今日静态日历与重要日期|"
    r"QQ\s*消息贴表情|"
    r"群聊精简工具|"
    r"回复表达|"
    r"表达偏好|"
    r"对话附加提示|"
    r"语音回复|语音表达|语音合成|语音标签|"
    r"回复表情图片|表情图片|表情包发送|"
    r"工具说明|可用工具|工具调用(?:规则)?|工具协议|手机任务工具|屏幕观察工具|知识库检索(?:工具)?|"
    r"当前时间|当前日期|实时时间|本地时间|"
    r"角色成长|角色自我提醒|当前未完成事项|角色当前状态|角色生活|"
    r"本窗口已发送的主动消息与提醒|本窗口主动灵感清单|当前私聊记忆|相处背景|"
    r"当前相识资料|当前相识静态档案|迁入的历史资料|"
    r"你此前已向此主人送达的DSH汇报[^】]*"
    r")】[\s\S]*?)(?=\n+【|\Z)"
)

# Un-headered multi-line foreground tool / channel paragraphs (split by blank lines).
_DIRTY_PARAGRAPH_PATTERNS = (
    re.compile(r"陪伴工具作用于当前会话与角色"),
    re.compile(
        r"\b(?:phone\.task\.start|phone\.screen\.read|turn\.evidence|interaction\.poke|"
        r"group\.participation\.choose|qzone\.post\.publish)\b",
        re.IGNORECASE,
    ),
    re.compile(r"access_scope=same_device"),
)

# Un-headered foreground tool, channel markup, or chat-only JSON-prohibition lines.
_DIRTY_LINE_PATTERNS = (
    # Foreground tool instructions / tool names.
    re.compile(r"陪伴工具作用于当前会话与角色"),
    re.compile(
        r"\b(?:qq_emoji_react|set_msg_emoji_like|companion_dsh_tasks|companion_dsh_control|"
        r"astr_kb_search|pc_tts|pc_instr|phone\.task\.start|phone\.screen\.read|"
        r"turn\.evidence|interaction\.poke)\b",
        re.IGNORECASE,
    ),
    re.compile(r"</?pc_(?:tts|instr)\b", re.IGNORECASE),
    re.compile(r"</?companion_v2_context>", re.IGNORECASE),
    re.compile(r"<<[A-Z0-9_:-]+>>"),
    re.compile(
        r"(?:工具由\s*V2\s*执行|需要时调用已声明的工具|可用工具列表|"
        r"Available\s+tools\s*:|You\s+have\s+access\s+to\s+the\s+following\s+tools|"
        r"Tool\s+usage\s*:|Function\s+calling\s+rules)",
        re.IGNORECASE,
    ),
    re.compile(r"(?:手机任务|屏幕观察|知识库检索)(?:工具|能力)[^\n]{0,24}(?:调用|执行|查询)"),
    # Chat-only JSON / protocol prohibitions that conflict with proactive JSON output.
    re.compile(
        r"(?:不要|不得|禁止|严禁|勿|切勿|不能|无需|请勿)[^\n。！？]{0,20}"
        r"(?:输出|返回|使用|回复|写成|包含|发送)[^\n。！？]{0,14}\bjson\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"(?:仅|只)(?:输出|回复|返回)[^\n。！？]{0,14}(?:纯文本|自然语言|普通聊天|口语)"
        r"[^\n。！？]{0,16}(?:不|勿|禁)[^\n。！？]{0,14}\bjson\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:do\s+not|don't|never)\s+(?:output|return|respond\s+(?:with|in)|use)\s+json\b",
        re.IGNORECASE,
    ),
    re.compile(r"不要输出[^\n。！？]{0,18}(?:内部协议标签|控制块|情绪元数据|调试标记|格式要求)"),
    # Pure real-time / volatile timestamp header lines.
    re.compile(
        r"^\s*(?:当前时间|当前日期|实时时间|本地时间|时间基准|"
        r"Current\s+time|Current\s+date|Timestamp|context_at|captured_at|observed_at)\s*[:：=]",
        re.IGNORECASE,
    ),
    re.compile(
        r"^\s*[\[（(]?\s*\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:\.\d+)?"
        r"(?:Z|[+-]\d{2}:?\d{2})?\s*[\]）)]?\s*$"
    ),
)

# Inline volatile ISO-8601 second/microsecond timestamps & context_at metadata tokens.
_INLINE_VOLATILE_KV_RE = re.compile(
    r"(?:[\s,;；，(（\[])?(?:context_at|captured_at|observed_at)\s*[:=]\s*"
    r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:?\d{2})?[\])）]?",
    re.IGNORECASE,
)
_INLINE_ISO_TS_RE = re.compile(
    r"[\[（(]?\s*\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:?\d{2})?\s*[\]）)]?"
)
_MULTI_BLANK_LINES_RE = re.compile(r"\n{3,}")


def foreground_system_hash(system_prompt: str) -> str:
    """Compute the exact ``system_hash`` produced by ``cache_diagnostics.signature_for_payload``."""
    return digest([digest(system_prompt)])


def persona_sha256(role_instruction: str | None) -> str:
    """Compute the canonical SHA-256 fingerprint of a role's persona text."""
    if not isinstance(role_instruction, str):
        return ""
    normalized = role_instruction.replace("\r\n", "\n").replace("\r", "\n").strip()
    if not normalized:
        return ""
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def ensure_begin_dialogs_system_instruction(system_prompt: str) -> str:
    """Append the static begin_dialogs framing rule once when absent."""
    if not isinstance(system_prompt, str):
        return BEGIN_DIALOGS_SYSTEM_INSTRUCTION
    if BEGIN_DIALOGS_SYSTEM_TAG in system_prompt:
        return system_prompt
    return f"{system_prompt}{BEGIN_DIALOGS_SYSTEM_INSTRUCTION}"


def insert_begin_dialogs_system_instruction(system_prompt: str) -> str:
    """Idempotently insert ``BEGIN_DIALOGS_SYSTEM_INSTRUCTION`` matching AstrBot Core placement.

    When ``</persona_instructions>\\n`` is present (AstrBot foreground format), inserts
    immediately after it so the resulting system prompt matches patched AstrBot Core
    byte-for-byte even after companion sections have been appended. Otherwise appends
    identically to :func:`ensure_begin_dialogs_system_instruction`.
    """
    if not isinstance(system_prompt, str):
        return BEGIN_DIALOGS_SYSTEM_INSTRUCTION
    if BEGIN_DIALOGS_SYSTEM_TAG in system_prompt:
        return system_prompt
    anchor = "</persona_instructions>\n"
    pos = system_prompt.find(anchor)
    if pos != -1:
        insert_at = pos + len(anchor)
        return (
            f"{system_prompt[:insert_at]}"
            f"{BEGIN_DIALOGS_SYSTEM_INSTRUCTION}"
            f"{system_prompt[insert_at:]}"
        )
    return f"{system_prompt}{BEGIN_DIALOGS_SYSTEM_INSTRUCTION}"


def _turn_role_content_marked(item: Any) -> tuple[str | None, Any, bool]:
    if isinstance(item, tuple) and len(item) == 2:
        return (item[0] if isinstance(item[0], str) else None), item[1], False
    if isinstance(item, Mapping):
        role = item.get("role")
        content = item.get("content")
        marked = bool(item.get("_is_begin_dialog") or item.get("_no_save"))
        return (role if isinstance(role, str) else None), content, marked
    role = getattr(item, "role", None)
    content = getattr(item, "content", None)
    marked = bool(
        getattr(item, "_is_begin_dialog", False) or getattr(item, "_no_save", False)
    )
    return (role if isinstance(role, str) else None), content, marked


def is_begin_dialogs_boundary_message(
    message: Any,
    *,
    prev_message: Any = None,
) -> bool:
    """Return True when *message* is part of the static ``[Begin Dialogs End]`` boundary."""
    role, content, _marked = _turn_role_content_marked(message)
    if not isinstance(content, str):
        return False
    if role == "user" and content == BEGIN_DIALOGS_BOUNDARY_USER_CONTENT:
        return True
    if role == "assistant" and content == BEGIN_DIALOGS_BOUNDARY_ODD_ASSISTANT_CONTENT:
        return True
    if (
        role == "assistant"
        and content == BEGIN_DIALOGS_BOUNDARY_ASSISTANT_CONTENT
        and prev_message is not None
    ):
        prev_role, prev_content, _prev_marked = _turn_role_content_marked(prev_message)
        if prev_role == "user" and prev_content == BEGIN_DIALOGS_BOUNDARY_USER_CONTENT:
            return True
    return False


def ends_with_begin_dialogs_boundary(
    messages: Sequence[Any],
    *,
    require_marked: bool = False,
) -> bool:
    """Return True when *messages* already terminates with a recognized static boundary."""
    if not messages:
        return False
    last_role, last_content, last_marked = _turn_role_content_marked(messages[-1])
    if require_marked and not last_marked:
        return False
    if (
        last_role == "assistant"
        and last_content == BEGIN_DIALOGS_BOUNDARY_ODD_ASSISTANT_CONTENT
    ):
        return True
    if (
        len(messages) >= 2
        and last_role == "assistant"
        and last_content == BEGIN_DIALOGS_BOUNDARY_ASSISTANT_CONTENT
    ):
        prev_role, prev_content, prev_marked = _turn_role_content_marked(messages[-2])
        if require_marked and not prev_marked:
            return False
        if (
            prev_role == "user"
            and prev_content == BEGIN_DIALOGS_BOUNDARY_USER_CONTENT
        ):
            return True
    return False


def strip_begin_dialogs_boundary_turns(
    turns: Sequence[tuple[str, str]],
) -> tuple[tuple[str, str], ...]:
    """Idempotently strip any already-inserted static ``[Begin Dialogs End]`` boundary turns."""
    if not turns:
        return ()
    cleaned: list[tuple[str, str]] = []
    idx = 0
    total = len(turns)
    while idx < total:
        item = turns[idx]
        if not isinstance(item, (tuple, list)) or len(item) != 2:
            idx += 1
            continue
        role, content = item[0], item[1]
        if role == "user" and content == BEGIN_DIALOGS_BOUNDARY_USER_CONTENT:
            if (
                idx + 1 < total
                and isinstance(turns[idx + 1], (tuple, list))
                and len(turns[idx + 1]) == 2
                and turns[idx + 1][0] == "assistant"
                and turns[idx + 1][1] == BEGIN_DIALOGS_BOUNDARY_ASSISTANT_CONTENT
            ):
                idx += 2
            else:
                idx += 1
            continue
        if role == "assistant" and content == BEGIN_DIALOGS_BOUNDARY_ODD_ASSISTANT_CONTENT:
            idx += 1
            continue
        cleaned.append((role, content))
        idx += 1
    return tuple(cleaned)


def build_begin_dialogs_boundary_turns(
    example_turns: Sequence[tuple[str, str]],
) -> tuple[tuple[str, str], ...]:
    """Build static ``(role, content)`` boundary turns after ``example_turns`` (idempotent)."""
    if not example_turns or ends_with_begin_dialogs_boundary(example_turns):
        return ()
    if example_turns[-1][0] == "user":
        return (("assistant", BEGIN_DIALOGS_BOUNDARY_ODD_ASSISTANT_CONTENT),)
    return (
        ("user", BEGIN_DIALOGS_BOUNDARY_USER_CONTENT),
        ("assistant", BEGIN_DIALOGS_BOUNDARY_ASSISTANT_CONTENT),
    )


def build_begin_dialogs_boundary_messages(
    begin_dialogs: Sequence[Any],
) -> list[dict[str, Any]]:
    """Build AstrBot-compatible static boundary message dicts (100% byte-identical to Core)."""
    if not begin_dialogs:
        return []
    if ends_with_begin_dialogs_boundary(begin_dialogs, require_marked=True):
        return []
    last_role, _last_content, _last_marked = _turn_role_content_marked(begin_dialogs[-1])
    if last_role == "user":
        return [
            {
                "role": "assistant",
                "content": BEGIN_DIALOGS_BOUNDARY_ODD_ASSISTANT_CONTENT,
                "_no_save": True,
                "_is_begin_dialog": True,
            }
        ]
    return [
        {
            "role": "user",
            "content": BEGIN_DIALOGS_BOUNDARY_USER_CONTENT,
            "_no_save": True,
            "_is_begin_dialog": True,
            "_turn_continuation": True,
        },
        {
            "role": "assistant",
            "content": BEGIN_DIALOGS_BOUNDARY_ASSISTANT_CONTENT,
            "_no_save": True,
            "_is_begin_dialog": True,
        },
    ]


def sanitize_begin_dialog_content(
    content: str,
    *,
    preserve_split_marker: bool = False,
) -> str:
    """Sanitize internal protocol markers inside one ``begin_dialogs`` turn without deleting it."""
    if not isinstance(content, str):
        return ""
    text = content.replace("\r\n", "\n").replace("\r", "\n")
    text = _DIALOG_PC_INSTR_BLOCK_RE.sub("", text)
    text = _DIALOG_PC_TAG_WRAPPER_RE.sub("", text)
    if preserve_split_marker:
        text = re.sub(
            r"<<(?!PRIVATE_COMPANION_SPLIT>>)[A-Z0-9_:-]+>>",
            "",
            text,
        )
    else:
        text = re.sub(r"[ \t]*\n?[ \t]*<<[A-Z0-9_:-]+>>[ \t]*\n?[ \t]*", "\n", text)
    lines = [line.rstrip() for line in text.split("\n")]
    cleaned = "\n".join(lines)
    cleaned = _MULTI_BLANK_LINES_RE.sub("\n\n", cleaned).strip()
    return cleaned


def _parse_begin_dialogs_json(
    raw_json: str,
    *,
    preserve_split_marker: bool = False,
) -> tuple[tuple[str, str], ...]:
    try:
        parsed = json.loads(raw_json)
    except (TypeError, ValueError):
        return ()
    if not isinstance(parsed, list):
        return ()
    raw_turns: list[tuple[str, str]] = []
    for item in parsed:
        if not isinstance(item, Mapping):
            continue
        role = item.get("role")
        content = item.get("content")
        if role not in ("user", "assistant") or not isinstance(content, str):
            continue
        cleaned = sanitize_begin_dialog_content(
            content, preserve_split_marker=preserve_split_marker,
        )
        if cleaned:
            raw_turns.append((role, cleaned))
    stripped_turns = strip_begin_dialogs_boundary_turns(raw_turns)
    return normalize_multi_turn_messages(stripped_turns, max_turns=MAX_PERSONA_EXAMPLE_TURNS)


def extract_begin_dialogs(
    raw_text: str | None,
    *,
    preserve_split_marker: bool = False,
) -> tuple[str, tuple[tuple[str, str], ...]]:
    """Extract serialized ``begin_dialogs`` and cleanly strip legacy headers and boundary pairs.

    Idempotently strips both the legacy Chinese warning header and any already-inserted
    ``[Begin Dialogs End]`` / ``Understood.`` boundary turns inside the serialized array,
    accepting items carrying ``_no_save`` / ``_is_begin_dialog`` metadata cleanly.
    """
    if not isinstance(raw_text, str) or not raw_text:
        return "", ()
    normalized = raw_text.replace("\r\n", "\n").replace("\r", "\n")
    if "以下为人格的对话示例，用于保持说话风格，不代表本会话发生过的事情" not in normalized:
        return normalized, ()

    lines = normalized.split("\n")
    kept_lines: list[str] = []
    extracted: list[tuple[str, str]] = []
    idx = 0
    total = len(lines)
    while idx < total:
        line = lines[idx]
        if _BEGIN_DIALOGS_HEADER_LINE_RE.match(line):
            look = idx + 1
            while look < total and not lines[look].strip():
                look += 1
            if look < total and lines[look].lstrip().startswith("["):
                candidate = lines[look].strip()
                parsed_turns = _parse_begin_dialogs_json(
                    candidate, preserve_split_marker=preserve_split_marker,
                )
                if parsed_turns:
                    extracted.extend(parsed_turns)
                    idx = look + 1
                    continue
                acc_lines = [lines[look]]
                end_idx = look + 1
                found = False
                while end_idx < total and end_idx - look <= 400:
                    acc_lines.append(lines[end_idx])
                    parsed_turns = _parse_begin_dialogs_json(
                        "\n".join(acc_lines).strip(),
                        preserve_split_marker=preserve_split_marker,
                    )
                    if parsed_turns:
                        extracted.extend(parsed_turns)
                        idx = end_idx + 1
                        found = True
                        break
                    end_idx += 1
                if found:
                    continue
            idx += 1
            continue
        kept_lines.append(line)
        idx += 1

    body = _MULTI_BLANK_LINES_RE.sub("\n\n", "\n".join(kept_lines)).strip()
    dialogs = normalize_multi_turn_messages(
        strip_begin_dialogs_boundary_turns(extracted),
        max_turns=MAX_PERSONA_EXAMPLE_TURNS,
    )
    return body, dialogs


def sanitize_foreground_prefix(raw_system_prompt: str | None) -> str:
    """Extract only the pure, stable role prefix from a foreground ``system_prompt``.

    Strips foreground-only tool instructions, chat-only JSON prohibitions,
    voice/reaction channel markup rules, volatile daily/turn sections, and
    real-time / microsecond timestamps so the cached prefix stays stable across
    turns and never contradicts proactive JSON contracts. Serialized
    ``begin_dialogs`` blocks and their header are separated cleanly.
    """
    if not isinstance(raw_system_prompt, str) or not raw_system_prompt.strip():
        return ""
    text = _NATIVE_INSTRUCTION_BLOCK_RE.sub("", raw_system_prompt)
    text = _XML_STRIP_BLOCKS_RE.sub("", text)
    text, _ = extract_begin_dialogs(text)
    text = _DIRTY_SECTION_RE.sub("", text)

    kept_paragraphs: list[str] = []
    for raw_para in re.split(r"\n{2,}", text):
        if any(pattern.search(raw_para) for pattern in _DIRTY_PARAGRAPH_PATTERNS):
            continue
        cleaned_lines: list[str] = []
        for raw_line in raw_para.split("\n"):
            stripped = raw_line.strip()
            if not stripped:
                continue
            if any(pattern.search(stripped) for pattern in _DIRTY_LINE_PATTERNS):
                continue
            line = _INLINE_VOLATILE_KV_RE.sub("", raw_line)
            line = _INLINE_ISO_TS_RE.sub("", line)
            line = line.rstrip()
            if line.strip():
                cleaned_lines.append(line)
        if cleaned_lines:
            kept_paragraphs.append("\n".join(cleaned_lines))

    result = "\n\n".join(kept_paragraphs)
    result = _MULTI_BLANK_LINES_RE.sub("\n\n", result).strip()
    return result


def _enum_text(value: Any) -> str:
    if value is None:
        return ""
    raw = getattr(value, "value", value)
    return str(raw).strip() if raw is not None else ""


def role_id_for(context: Any) -> str:
    """Extract the bound role ID from ``TaskContext`` or a minimal test stub."""
    if context is None:
        return ""
    role_binding = getattr(context, "role_binding", None)
    if role_binding is not None:
        role = getattr(role_binding, "role", None)
        subject_id = getattr(role, "subject_id", None) if role is not None else None
        if isinstance(subject_id, str) and subject_id.strip():
            return subject_id.strip()
        binding_role_id = getattr(role_binding, "role_id", None)
        if isinstance(binding_role_id, str) and binding_role_id.strip():
            return binding_role_id.strip()
    direct = getattr(context, "role_id", None)
    if isinstance(direct, str) and direct.strip():
        return direct.strip()
    return ""


def role_revision_for(context: Any) -> str:
    """Extract the bound role revision string when available."""
    role_binding = getattr(context, "role_binding", None)
    rev = getattr(role_binding, "revision", None) if role_binding is not None else None
    if isinstance(rev, int) and not isinstance(rev, bool):
        return str(rev)
    if isinstance(rev, str) and rev.strip():
        return rev.strip()
    return ""


def window_key_for(context_or_window: Any) -> str:
    """Canonical physical window key shared by ``TaskContext``, ``ScopeRef``, and ``ConversationWindow``."""
    if context_or_window is None:
        return ""
    scope = getattr(context_or_window, "scope", None)
    target = scope if scope is not None else context_or_window
    kind_val = _enum_text(getattr(target, "kind", None)) or _enum_text(getattr(target, "scope_kind", None))
    fields = (
        str(getattr(target, "installation_id", "") or "").strip(),
        str(getattr(target, "platform", "") or "").strip(),
        kind_val,
        str(getattr(target, "native_scope_id", "") or "").strip(),
        str(getattr(target, "bot_id", "") or "").strip(),
        str(getattr(target, "account_id", "") or "").strip(),
        str(getattr(target, "session_id", "") or "").strip(),
    )
    if not any((fields[3], fields[6])):
        return ""
    return "|".join(fields)


def scope_key_for(context: Any) -> str:
    """Strict isolation key unconditionally binding window scope + ``role_id`` (+ revision).

    Fail-closed: returns ``""`` whenever ``role_id`` is absent so cross-role
    prefix reuse is impossible even on fallback paths without ``context.key``.
    """
    role_id = role_id_for(context)
    if not role_id:
        return ""
    role_rev = role_revision_for(context)
    key = getattr(context, "key", None)
    if isinstance(key, str) and key.strip():
        return f"{key.strip()}|role={role_id}|rev={role_rev}"
    w_key = window_key_for(context)
    if not w_key:
        return ""
    actor = getattr(context, "actor", None)
    principal = getattr(actor, "principal", None) if actor is not None else None
    subject = getattr(actor, "subject", None) if actor is not None else None
    actor_id = (
        str(getattr(principal, "native_account_id", "") or "").strip()
        or str(getattr(subject, "subject_id", "") or "").strip()
    )
    return f"{w_key}|actor={actor_id}|role={role_id}|rev={role_rev}"


def _parse_iso_utc(raw: str | None) -> datetime | None:
    if not isinstance(raw, str) or not raw.strip():
        return None
    text = raw.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        return None
    return parsed.astimezone(timezone.utc)


def _window_reset_at(runtime: Any, context: Any) -> str:
    if runtime is None or context is None:
        return ""
    scope = getattr(context, "scope", None)
    if scope is None:
        return ""
    try:
        from companion_v2.conversation.reset import boundary

        saved = boundary(runtime, scope)
    except Exception:
        return ""
    if isinstance(saved, Mapping) and isinstance(saved.get("reset_at"), str):
        return saved["reset_at"]
    return ""


def _is_reset_invalidated(snapshot: ForegroundPrefixSnapshot, saved_reset_at: str) -> bool:
    if not saved_reset_at:
        return False
    if snapshot.reset_watermark == saved_reset_at:
        return False
    snap_dt = _parse_iso_utc(snapshot.captured_at)
    reset_dt = _parse_iso_utc(saved_reset_at)
    if snap_dt is not None and reset_dt is not None:
        return snap_dt <= reset_dt
    return snapshot.captured_at <= saved_reset_at


@dataclass(frozen=True)
class ForegroundPrefixSnapshot:
    """Pure, sanitized role prefix captured for one exact ``(window, role_id, persona_sha256)``."""

    system_prompt: str
    system_hash: str
    captured_at: str
    scope_key: str
    role_id: str
    persona_sha256: str
    window_key: str = ""
    role_revision: str = ""
    reset_watermark: str = ""
    begin_dialogs: tuple[tuple[str, str], ...] = ()


class ForegroundPrefixCache:
    """Per-window + per-role + per-persona-hash cache of pure foreground role prefixes.

    - Strictly keyed by ``(scope_key, role_id, persona_sha256)`` (never shared
      across users, roles, or edited personas).
    - Automatically sanitizes every recorded/loaded prefix so dirty foreground
      tool instructions, chat-only JSON bans, or microsecond timestamps never
      pollute cached prefixes.
    - Invalidates immediately on ``/reset`` (both in-memory and in SQLite) and
      tracks off-loop persistence tasks for clean shutdown draining.
    """

    def __init__(self, runtime: Any = None) -> None:
        self.runtime = runtime
        self._lock = threading.RLock()
        self._by_scope: dict[str, ForegroundPrefixSnapshot] = {}
        self._scopes_by_window: dict[str, set[str]] = {}
        self._invalidated_windows: dict[str, str] = {}
        self._persist_tasks: set[asyncio.Task[Any]] = set()
        self._closing = False
        self._closed = False

    @staticmethod
    def scope_key_for(context: Any) -> str:
        return scope_key_for(context)

    @staticmethod
    def window_key_for(context_or_window: Any) -> str:
        return window_key_for(context_or_window)

    @staticmethod
    def _meta_key(scope_key: str) -> str:
        return PREFIX_METADATA_NS + digest(scope_key)

    @staticmethod
    def _resolve_persona_hash(
        *,
        role_instruction: str | None = None,
        persona_hash: str | None = None,
    ) -> str:
        if isinstance(persona_hash, str) and persona_hash.strip():
            return persona_hash.strip()
        return persona_sha256(role_instruction)

    def _matches(
        self,
        snapshot: ForegroundPrefixSnapshot,
        *,
        scope_key: str,
        role_id: str,
        expected_persona_hash: str,
    ) -> bool:
        if snapshot.scope_key != scope_key or snapshot.role_id != role_id:
            return False
        if not snapshot.role_id or not snapshot.persona_sha256:
            return False
        if expected_persona_hash and snapshot.persona_sha256 != expected_persona_hash:
            return False
        return True

    def _evict_scope_locked(self, scope_key: str) -> ForegroundPrefixSnapshot | None:
        removed = self._by_scope.pop(scope_key, None)
        if removed is not None and removed.window_key:
            bucket = self._scopes_by_window.get(removed.window_key)
            if bucket is not None:
                bucket.discard(scope_key)
                if not bucket:
                    self._scopes_by_window.pop(removed.window_key, None)
        return removed

    def get_cached(
        self,
        context: Any,
        *,
        role_instruction: str | None = None,
        persona_hash: str | None = None,
    ) -> ForegroundPrefixSnapshot | None:
        """Pure in-memory lookup bound to ``(scope_key, role_id, persona_sha256)`` (0 SQLite I/O)."""
        scope_key = scope_key_for(context)
        role_id = role_id_for(context)
        if not scope_key or not role_id:
            return None
        expected_p_hash = self._resolve_persona_hash(
            role_instruction=role_instruction,
            persona_hash=persona_hash,
        )
        with self._lock:
            hit = self._by_scope.get(scope_key)
            if hit is None:
                return None
            if not self._matches(
                hit,
                scope_key=scope_key,
                role_id=role_id,
                expected_persona_hash=expected_p_hash,
            ):
                if expected_p_hash and hit.persona_sha256 != expected_p_hash:
                    self._evict_scope_locked(scope_key)
                return None
            w_reset = self._invalidated_windows.get(hit.window_key, "") if hit.window_key else ""
            if _is_reset_invalidated(hit, w_reset):
                self._evict_scope_locked(scope_key)
                return None
            return hit

    def record(
        self,
        context: Any,
        system_prompt: str,
        *,
        role_instruction: str | None = None,
        persona_hash: str | None = None,
        begin_dialogs: Any = None,
        at: datetime | None = None,
        persist: bool = True,
    ) -> ForegroundPrefixSnapshot | None:
        """Sanitize and record a pure role prefix strictly for ``(scope_key, role_id, persona_sha256)``.

        Skips persistence when the cached ``(system_hash, persona_sha256, begin_dialogs)`` for
        this window/role is unchanged so warm foreground turns perform zero
        SQLite writes.
        """
        _, prompt_dialogs = extract_begin_dialogs(system_prompt)
        if begin_dialogs is not None:
            resolved_dialogs = normalize_multi_turn_messages(
                strip_begin_dialogs_boundary_turns(
                    tuple(
                        (item[0], sanitize_begin_dialog_content(item[1]))
                        for item in begin_dialogs
                        if isinstance(item, (tuple, list)) and len(item) == 2 and isinstance(item[1], str)
                    )
                ),
                max_turns=MAX_PERSONA_EXAMPLE_TURNS,
            )
        elif prompt_dialogs:
            resolved_dialogs = prompt_dialogs
        elif isinstance(role_instruction, str) and role_instruction:
            _, resolved_dialogs = extract_begin_dialogs(role_instruction)
        else:
            resolved_dialogs = ()
        clean_prefix = sanitize_foreground_prefix(system_prompt)
        if not clean_prefix:
            return None
        scope_key = scope_key_for(context)
        role_id = role_id_for(context)
        if not scope_key or not role_id:
            return None
        role_rev = role_revision_for(context)
        w_key = window_key_for(context)
        p_hash = self._resolve_persona_hash(
            role_instruction=role_instruction,
            persona_hash=persona_hash,
        ) or persona_sha256(clean_prefix)
        if not p_hash:
            return None

        new_hash = foreground_system_hash(clean_prefix)
        captured_at = stamp(at or datetime.now(timezone.utc))
        db_reset_at = _window_reset_at(self.runtime, context) if persist else ""

        with self._lock:
            reset_watermark = db_reset_at or (self._invalidated_windows.get(w_key, "") if w_key else "")
            if db_reset_at and w_key:
                self._invalidated_windows[w_key] = db_reset_at
            existing = self._by_scope.get(scope_key)
            if (
                existing is not None
                and existing.system_hash == new_hash
                and existing.role_id == role_id
                and existing.persona_sha256 == p_hash
                and existing.begin_dialogs == resolved_dialogs
                and not _is_reset_invalidated(existing, reset_watermark)
            ):
                return existing
            snapshot = ForegroundPrefixSnapshot(
                system_prompt=clean_prefix,
                system_hash=new_hash,
                captured_at=captured_at,
                scope_key=scope_key,
                role_id=role_id,
                persona_sha256=p_hash,
                window_key=w_key,
                role_revision=role_rev,
                reset_watermark=reset_watermark,
                begin_dialogs=resolved_dialogs,
            )
            self._by_scope[scope_key] = snapshot
            if w_key:
                self._scopes_by_window.setdefault(w_key, set()).add(scope_key)

        if persist:
            self.persist_snapshot(snapshot)
        return snapshot

    def persist_snapshot(self, snapshot: ForegroundPrefixSnapshot) -> bool:
        """Persist a sanitized snapshot into ``runtime_metadata`` (safe to run off-loop)."""
        if self._closed or self.runtime is None or not snapshot.scope_key or not snapshot.role_id:
            return False
        meta_key = self._meta_key(snapshot.scope_key)
        payload = encode({
            "version": 2,
            "system_prompt": snapshot.system_prompt,
            "system_hash": snapshot.system_hash,
            "captured_at": snapshot.captured_at,
            "scope_key": snapshot.scope_key,
            "role_id": snapshot.role_id,
            "role_revision": snapshot.role_revision,
            "persona_sha256": snapshot.persona_sha256,
            "window_key": snapshot.window_key,
            "reset_watermark": snapshot.reset_watermark,
            "begin_dialogs": [[role, text] for role, text in snapshot.begin_dialogs],
        })
        try:
            with self.runtime.transaction() as connection:
                connection.execute(
                    """INSERT INTO runtime_metadata(key, value) VALUES (?, ?)
                       ON CONFLICT(key) DO UPDATE SET value = excluded.value""",
                    (meta_key, payload),
                )
            return True
        except Exception as error:
            logger.warning(
                "[CompanionV2] 前台缓存前缀落盘失败 error_type=%s",
                type(error).__name__,
            )
            return False

    def schedule_persist(
        self,
        snapshot: ForegroundPrefixSnapshot,
        *,
        submit: Any = None,
    ) -> asyncio.Task[Any] | None:
        """Persist *snapshot* via an observer queue or a managed, shutdown-drainable task.

        Never spawns unmanaged fire-and-forget tasks; exceptions are logged cleanly.
        """
        if self._closing or self._closed or self.runtime is None or not snapshot.scope_key:
            return None
        if callable(submit):
            try:
                return submit(lambda s=snapshot, c=self: c.persist_snapshot(s))
            except Exception as error:
                logger.warning(
                    "[CompanionV2] 前台缓存前缀投递观察队列失败 error_type=%s",
                    type(error).__name__,
                )
                return None

        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            self.persist_snapshot(snapshot)
            return None
        if loop.is_closed():
            return None

        async def _persist() -> None:
            if self._closed:
                return
            try:
                await asyncio.to_thread(self.persist_snapshot, snapshot)
            except asyncio.CancelledError:
                raise
            except Exception as error:
                logger.warning(
                    "[CompanionV2] 前台缓存前缀异步落盘异常 error_type=%s",
                    type(error).__name__,
                )

        task = loop.create_task(_persist(), name="companion:foreground-prefix-persist")
        with self._lock:
            self._persist_tasks.add(task)

        def _on_done(done_task: asyncio.Task[Any]) -> None:
            with self._lock:
                self._persist_tasks.discard(done_task)
            if done_task.cancelled():
                return
            exc = done_task.exception()
            if exc is not None:
                logger.warning(
                    "[CompanionV2] 前台缓存前缀持久化任务失败 error_type=%s",
                    type(exc).__name__,
                )

        task.add_done_callback(_on_done)
        return task

    @property
    def pending_persist_count(self) -> int:
        with self._lock:
            return sum(1 for task in self._persist_tasks if not task.done())

    async def close(self, *, timeout: float = 1.0) -> None:
        """Stop accepting new writes and drain/cancel all tracked persistence tasks before DB shutdown."""
        with self._lock:
            self._closing = True
            pending = tuple(task for task in self._persist_tasks if not task.done())
        if not pending:
            with self._lock:
                self._closed = True
                self._persist_tasks.clear()
            return
        try:
            _, still_pending = await asyncio.wait(pending, timeout=max(0.0, float(timeout)))
            if still_pending:
                for task in still_pending:
                    task.cancel()
                await asyncio.gather(*still_pending, return_exceptions=True)
        finally:
            with self._lock:
                self._closed = True
                self._persist_tasks.clear()

    def _load_persisted(self, scope_key: str) -> ForegroundPrefixSnapshot | None:
        if self.runtime is None or not scope_key:
            return None
        try:
            row = self.runtime.read_one(
                "SELECT value FROM runtime_metadata WHERE key = ?",
                (self._meta_key(scope_key),),
            )
        except Exception as error:
            logger.warning(
                "[CompanionV2] 前台缓存前缀读取失败 error_type=%s",
                type(error).__name__,
            )
            return None
        if row is None:
            return None
        try:
            data = json.loads(row["value"])
            if not isinstance(data, dict):
                return None
            clean_prompt = sanitize_foreground_prefix(data.get("system_prompt"))
            role_id = str(data.get("role_id") or "").strip()
            p_hash = str(data.get("persona_sha256") or "").strip()
            stored_scope = str(data.get("scope_key") or "").strip()
            if not clean_prompt or not role_id or not p_hash or stored_scope != scope_key:
                return None
            raw_dialogs = data.get("begin_dialogs")
            stored_dialogs: tuple[tuple[str, str], ...] = ()
            if isinstance(raw_dialogs, list):
                parsed_rows: list[tuple[str, str]] = []
                for item in raw_dialogs:
                    if isinstance(item, Mapping):
                        r, c = item.get("role"), item.get("content")
                        if r in ("user", "assistant") and isinstance(c, str):
                            cleaned_c = sanitize_begin_dialog_content(c)
                            if cleaned_c:
                                parsed_rows.append((r, cleaned_c))
                    elif isinstance(item, (tuple, list)) and len(item) == 2 and isinstance(item[1], str):
                        r, c = item[0], item[1]
                        if r in ("user", "assistant"):
                            cleaned_c = sanitize_begin_dialog_content(c)
                            if cleaned_c:
                                parsed_rows.append((r, cleaned_c))
                stored_dialogs = normalize_multi_turn_messages(
                    strip_begin_dialogs_boundary_turns(parsed_rows),
                    max_turns=MAX_PERSONA_EXAMPLE_TURNS,
                )
            return ForegroundPrefixSnapshot(
                system_prompt=clean_prompt,
                system_hash=foreground_system_hash(clean_prompt),
                captured_at=str(data.get("captured_at") or ""),
                scope_key=stored_scope,
                role_id=role_id,
                persona_sha256=p_hash,
                window_key=str(data.get("window_key") or ""),
                role_revision=str(data.get("role_revision") or ""),
                reset_watermark=str(data.get("reset_watermark") or ""),
                begin_dialogs=stored_dialogs,
            )
        except (TypeError, ValueError):
            return None

    def get(
        self,
        context: Any,
        *,
        role_instruction: str | None = None,
        persona_hash: str | None = None,
    ) -> ForegroundPrefixSnapshot | None:
        """Return a verified prefix strictly bound to ``(scope_key, role_id, persona_sha256)`` and ``/reset``."""
        scope_key = scope_key_for(context)
        role_id = role_id_for(context)
        if not scope_key or not role_id:
            return None
        expected_p_hash = self._resolve_persona_hash(
            role_instruction=role_instruction,
            persona_hash=persona_hash,
        )
        db_reset_at = _window_reset_at(self.runtime, context)
        w_key = window_key_for(context)

        with self._lock:
            if db_reset_at and w_key:
                self._invalidated_windows[w_key] = db_reset_at
            effective_reset = db_reset_at or (self._invalidated_windows.get(w_key, "") if w_key else "")
            hit = self._by_scope.get(scope_key)
            if hit is not None:
                if (
                    self._matches(
                        hit,
                        scope_key=scope_key,
                        role_id=role_id,
                        expected_persona_hash=expected_p_hash,
                    )
                    and not _is_reset_invalidated(hit, effective_reset)
                ):
                    return hit
                self._evict_scope_locked(scope_key)

        persisted = self._load_persisted(scope_key)
        if persisted is None:
            return None
        if not self._matches(
            persisted,
            scope_key=scope_key,
            role_id=role_id,
            expected_persona_hash=expected_p_hash,
        ):
            return None
        with self._lock:
            effective_reset = db_reset_at or (
                self._invalidated_windows.get(persisted.window_key or w_key, "")
                if (persisted.window_key or w_key)
                else ""
            )
            if _is_reset_invalidated(persisted, effective_reset):
                return None
            self._by_scope[scope_key] = persisted
            if persisted.window_key:
                self._scopes_by_window.setdefault(persisted.window_key, set()).add(scope_key)
            return persisted

    def invalidate_scope(self, context: Any) -> int:
        """Immediately evict cached prefix for one exact ``(scope_key, role_id)``."""
        scope_key = scope_key_for(context)
        if not scope_key:
            return 0
        removed = 0
        with self._lock:
            if self._evict_scope_locked(scope_key) is not None:
                removed += 1
        if self.runtime is not None and not self._closed:
            try:
                with self.runtime.transaction() as connection:
                    cur = connection.execute(
                        "DELETE FROM runtime_metadata WHERE key = ?",
                        (self._meta_key(scope_key),),
                    )
                    removed += max(0, int(cur.rowcount or 0))
            except Exception as error:
                logger.warning(
                    "[CompanionV2] 前台缓存前缀按会话失效失败 error_type=%s",
                    type(error).__name__,
                )
        return removed

    def invalidate_window(self, window_or_context: Any, *, reset_at: str = "") -> int:
        """Immediately invalidate every cached prefix belonging to a reset conversation window."""
        w_key = window_key_for(window_or_context)
        if not w_key:
            return 0
        removed = 0
        with self._lock:
            if reset_at:
                self._invalidated_windows[w_key] = reset_at
            scopes = tuple(self._scopes_by_window.pop(w_key, ()))
            for scope_key in scopes:
                if self._by_scope.pop(scope_key, None) is not None:
                    removed += 1
            for scope_key, snap in tuple(self._by_scope.items()):
                if snap.window_key == w_key:
                    self._by_scope.pop(scope_key, None)
                    removed += 1
        if self.runtime is not None and not self._closed:
            try:
                with self.runtime.transaction() as connection:
                    rows = connection.execute(
                        "SELECT key, value FROM runtime_metadata WHERE key >= ? AND key < ?",
                        ("foreground_prefix:", "foreground_prefix;"),
                    ).fetchall()
                    to_delete: list[str] = []
                    for row in rows:
                        key_text = str(row["key"])
                        if key_text.startswith(LEGACY_PREFIX_METADATA_NS):
                            to_delete.append(key_text)
                            continue
                        try:
                            data = json.loads(row["value"])
                        except (TypeError, ValueError):
                            continue
                        if isinstance(data, dict) and data.get("window_key") == w_key:
                            to_delete.append(key_text)
                    if to_delete:
                        placeholders = ",".join("?" for _ in to_delete)
                        connection.execute(
                            f"DELETE FROM runtime_metadata WHERE key IN ({placeholders})",
                            tuple(to_delete),
                        )
                        removed += len(to_delete)
            except Exception as error:
                logger.warning(
                    "[CompanionV2] 前台缓存前缀按窗口重置失效失败 error_type=%s",
                    type(error).__name__,
                )
        return removed

    def invalidate_role(self, role_id: str) -> int:
        """Immediately evict every cached prefix associated with *role_id*."""
        cleaned = str(role_id or "").strip()
        if not cleaned:
            return 0
        removed = 0
        with self._lock:
            for scope_key, snap in tuple(self._by_scope.items()):
                if snap.role_id == cleaned:
                    self._evict_scope_locked(scope_key)
                    removed += 1
        if self.runtime is not None and not self._closed:
            try:
                with self.runtime.transaction() as connection:
                    rows = connection.execute(
                        "SELECT key, value FROM runtime_metadata WHERE key >= ? AND key < ?",
                        (PREFIX_METADATA_NS, PREFIX_METADATA_NS[:-1] + ";"),
                    ).fetchall()
                    to_delete = []
                    for row in rows:
                        try:
                            data = json.loads(row["value"])
                        except (TypeError, ValueError):
                            continue
                        if isinstance(data, dict) and data.get("role_id") == cleaned:
                            to_delete.append(str(row["key"]))
                    if to_delete:
                        placeholders = ",".join("?" for _ in to_delete)
                        connection.execute(
                            f"DELETE FROM runtime_metadata WHERE key IN ({placeholders})",
                            tuple(to_delete),
                        )
                        removed += len(to_delete)
            except Exception as error:
                logger.warning(
                    "[CompanionV2] 前台缓存前缀按角色失效失败 error_type=%s",
                    type(error).__name__,
                )
        return removed


def _strip_proactive_marker(text: str) -> str:
    return _PROACTIVE_MARKER_RE.sub("", text.strip(), count=1).strip()


def _normalize_dedup_text(text: str) -> str:
    return _WHITESPACE_RE.sub(" ", _strip_proactive_marker(text)).strip()


def normalize_multi_turn_messages(
    turns: Any,
    *,
    max_turns: int | None = None,
) -> tuple[tuple[str, str], ...]:
    """Normalize a sequence of ``(role, text)`` pairs into strictly alternating user/assistant turns.

    Adjacent turns with the same role are merged with a newline (skipping
    duplicate lines) so strict-alternation LLM providers never return HTTP 400.
    """
    normalized: list[list[str]] = []
    for item in turns or ():
        if not isinstance(item, (tuple, list)) or len(item) != 2:
            continue
        role, raw_text = item[0], item[1]
        if role not in ("user", "assistant") or not isinstance(raw_text, str):
            continue
        text = raw_text.strip()
        if not text:
            continue
        if normalized and normalized[-1][0] == role:
            existing_norm = _normalize_dedup_text(normalized[-1][1])
            incoming_norm = _normalize_dedup_text(text)
            if not incoming_norm or incoming_norm == existing_norm:
                continue
            existing_lines = {
                _normalize_dedup_text(line)
                for line in normalized[-1][1].splitlines()
                if _normalize_dedup_text(line)
            }
            new_lines = []
            for raw_line in text.splitlines():
                line = raw_line.strip()
                line_norm = _normalize_dedup_text(line)
                if not line_norm or line_norm in existing_lines:
                    continue
                existing_lines.add(line_norm)
                new_lines.append(line)
            if not new_lines:
                continue
            normalized[-1][1] = normalized[-1][1] + "\n" + "\n".join(new_lines)
        else:
            normalized.append([role, text])
    result = tuple((role, text) for role, text in normalized)
    if max_turns is not None and max_turns > 0 and len(result) > max_turns:
        result = result[-max_turns:]
    return result


def _parse_iso_preserving_tz(raw: str | None) -> tuple[datetime | None, Any]:
    if not isinstance(raw, str) or not raw.strip():
        return None, None
    text = raw.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None, None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        return None, None
    return parsed.astimezone(timezone.utc), parsed.tzinfo


def _format_unanswered_gap_marker(
    prev_dt: datetime,
    curr_dt: datetime,
    *,
    local_zone: Any = None,
    fallback_tz: Any = None,
) -> str:
    zone = local_zone or fallback_tz or timezone.utc
    prev_local = prev_dt.astimezone(zone)
    curr_local = curr_dt.astimezone(zone)
    if curr_local.date() != prev_local.date():
        clock_label = curr_local.strftime("%m-%d %H:%M")
    else:
        clock_label = curr_local.strftime("%H:%M")
    return f"（静默至 {clock_label}，期间未收到对方新消息）"


def extract_multi_turn_history(
    dialogue: Any = (),
    history: Any = (),
    *,
    last_reply: Any = None,
    max_turns: int = DEFAULT_CACHE_SHARING_HISTORY_TURNS,
    max_chars: int = MAX_MULTI_TURN_CHARS,
    timezone_name: str | None = None,
) -> tuple[tuple[str, str], ...]:
    """Flatten, deduplicate, and strictly alternate chronological ``user``/``assistant`` turns.

    - Merges ``dialogue`` (higher priority), optional ``last_reply`` (the latest
      foreground assistant reply when excluded from ``dialogue`` for dedup), and
      ``history`` chronologically.
    - Deduplicates identical or eager-appended proactive messages across all
      sources (stripping ``【已送达主动消息 · ...】`` prefixes and matching
      within a bounded timestamp window or untimestamped overlap).
    - Splits consecutive unanswered ``assistant`` sends separated by >= 15 minutes
      with an immutable wall-clock ``user``-slot silence transition marker so
      multi-hour proactive messages never glue into one undated bubble while
      keeping earlier prefix bytes 100% KV-cache invariant.
    - Guarantees strict ``user`` / ``assistant`` alternation with zero adjacent
      same-role messages.
    """
    limit = max(0, min(MAX_CACHE_SHARING_HISTORY_TURNS, int(max_turns)))
    if limit <= 0:
        return ()

    local_zone = None
    if isinstance(timezone_name, str) and timezone_name.strip():
        try:
            local_zone = ZoneInfo(timezone_name.strip())
        except Exception:
            local_zone = None

    # Tuple layout: (parsed_dt_utc, orig_tz, raw_ts, source_priority, seq, role, clean_text, norm_text)
    raw_events: list[tuple[datetime | None, Any, str, int, int, str, str, str]] = []
    seq = 0

    for item in dialogue or ():
        if not isinstance(item, Mapping):
            continue
        sub_items = item.get("messages") if isinstance(item.get("messages"), list) else (item,)
        for msg in sub_items:
            if not isinstance(msg, Mapping):
                continue
            role = msg.get("role")
            if role not in ("user", "assistant"):
                continue
            raw_text = str(msg.get("text") or msg.get("content") or "").strip()
            if not raw_text or raw_text == PROACTIVE_SESSION_START_ANCHOR:
                continue
            clean_text = _strip_proactive_marker(raw_text) if role == "assistant" else raw_text
            norm_text = _normalize_dedup_text(clean_text)
            if not clean_text or not norm_text:
                continue
            raw_ts = str(msg.get("received_at") or msg.get("delivered_at") or item.get("delivered_at") or "")
            parsed_utc, orig_tz = _parse_iso_preserving_tz(raw_ts)
            raw_events.append((parsed_utc, orig_tz, raw_ts, 0, seq, role, clean_text, norm_text))
            seq += 1

    if isinstance(last_reply, Mapping):
        reply_items = last_reply.get("messages") if isinstance(last_reply.get("messages"), list) else (last_reply,)
        for msg in reply_items:
            if not isinstance(msg, Mapping):
                continue
            raw_text = str(msg.get("text") or msg.get("content") or "").strip()
            if not raw_text or raw_text == PROACTIVE_SESSION_START_ANCHOR:
                continue
            clean_text = _strip_proactive_marker(raw_text)
            norm_text = _normalize_dedup_text(clean_text)
            if not clean_text or not norm_text:
                continue
            raw_ts = str(
                msg.get("delivered_at")
                or msg.get("sent_at")
                or msg.get("observed_at")
                or last_reply.get("delivered_at")
                or ""
            )
            parsed_utc, orig_tz = _parse_iso_preserving_tz(raw_ts)
            raw_events.append((parsed_utc, orig_tz, raw_ts, 0, seq, "assistant", clean_text, norm_text))
            seq += 1

    for item in history or ():
        if not isinstance(item, Mapping):
            continue
        sub_items = item.get("messages") if isinstance(item.get("messages"), list) else (item,)
        for msg in sub_items:
            if not isinstance(msg, Mapping):
                continue
            raw_text = str(msg.get("text") or msg.get("content") or "").strip()
            if not raw_text:
                continue
            clean_text = _strip_proactive_marker(raw_text)
            norm_text = _normalize_dedup_text(clean_text)
            if not clean_text or not norm_text:
                continue
            raw_ts = str(msg.get("delivered_at") or item.get("delivered_at") or "")
            parsed_utc, orig_tz = _parse_iso_preserving_tz(raw_ts)
            raw_events.append((parsed_utc, orig_tz, raw_ts, 1, seq, "assistant", clean_text, norm_text))
            seq += 1

    if not raw_events:
        return ()

    if any(ev[0] is not None or ev[2] for ev in raw_events):
        epoch_max = datetime.max.replace(tzinfo=timezone.utc)
        raw_events.sort(
            key=lambda ev: (
                0 if ev[0] is not None else (1 if ev[2] else 2),
                ev[0] if ev[0] is not None else epoch_max,
                ev[2],
                ev[3],
                ev[4],
            )
        )

    # Deduplicate overlapping records (especially proactive messages eager-appended into dialogue).
    deduped: list[tuple[datetime | None, Any, str, str, str]] = []
    for dt, orig_tz, _raw_ts, _priority, _idx, role, clean_text, norm_text in raw_events:
        is_dup = False
        for prev_dt, _prev_tz, prev_role, _prev_text, prev_norm in reversed(deduped[-16:]):
            if prev_role != role or prev_norm != norm_text:
                continue
            if dt is not None and prev_dt is not None:
                if abs((dt - prev_dt).total_seconds()) <= DEDUP_TIME_WINDOW_SECONDS:
                    is_dup = True
                    break
            else:
                # Missing timestamp on either side: treat identical recent same-role text as duplicate.
                is_dup = True
                break
        if not is_dup and deduped and deduped[-1][2] == role and deduped[-1][4] == norm_text:
            is_dup = True
        if not is_dup:
            deduped.append((dt, orig_tz, role, clean_text, norm_text))

    # Build alternating turns while splitting multi-hour (>= 15 min) unanswered assistant runs.
    # Entry layout: [role, text, last_dt, is_synthetic_gap]
    staged_turns: list[list[Any]] = []
    for dt, orig_tz, role, clean_text, _norm in deduped:
        if not staged_turns:
            staged_turns.append([role, clean_text, dt, False])
            continue
        prev_role, prev_text, prev_dt, _prev_syn = staged_turns[-1]
        if prev_role == role:
            if (
                role == "assistant"
                and dt is not None
                and prev_dt is not None
                and (dt - prev_dt).total_seconds() >= UNANSWERED_TIMELINE_GAP_SECONDS
            ):
                gap_marker = _format_unanswered_gap_marker(
                    prev_dt,
                    dt,
                    local_zone=local_zone,
                    fallback_tz=orig_tz,
                )
                staged_turns.append(["user", gap_marker, dt, True])
                staged_turns.append(["assistant", clean_text, dt, False])
                continue
            existing_norm = _normalize_dedup_text(prev_text)
            incoming_norm = _normalize_dedup_text(clean_text)
            if not incoming_norm or incoming_norm == existing_norm:
                if dt is not None:
                    staged_turns[-1][2] = dt
                continue
            existing_lines = {
                _normalize_dedup_text(line)
                for line in prev_text.splitlines()
                if _normalize_dedup_text(line)
            }
            new_lines = []
            for raw_line in clean_text.splitlines():
                line = raw_line.strip()
                line_norm = _normalize_dedup_text(line)
                if not line_norm or line_norm in existing_lines:
                    continue
                existing_lines.add(line_norm)
                new_lines.append(line)
            if new_lines:
                staged_turns[-1][1] = prev_text + "\n" + "\n".join(new_lines)
            if dt is not None:
                staged_turns[-1][2] = dt
        else:
            staged_turns.append([role, clean_text, dt, False])

    if not staged_turns:
        return ()

    # Keep the most recent contiguous turns within turn and character budgets.
    # Synthetic silence markers do not consume the real dialogue turn budget.
    selected: list[tuple[str, str, bool]] = []
    real_turns_selected = 0
    remaining = max(200, int(max_chars))
    for role, text, _dt, is_synthetic in reversed(staged_turns):
        if not is_synthetic and real_turns_selected >= limit:
            break
        snippet = text if len(text) <= remaining else text[:remaining].rstrip() + "…"
        if not snippet:
            break
        selected.append((role, snippet, bool(is_synthetic)))
        if not is_synthetic:
            real_turns_selected += 1
        remaining -= len(snippet)
        if remaining <= 40:
            break
    selected.reverse()
    return normalize_multi_turn_messages([(role, text) for role, text, _syn in selected])


def apply_cache_sharing(
    request: PromptRequest,
    *,
    shared_system_prefix: str | None,
    multi_turn_history: tuple[tuple[str, str], ...] = (),
    persona_examples: tuple[tuple[str, str], ...] | None = None,
) -> PromptRequest:
    """Attach a sanitized shared prefix, ``begin_dialogs`` turns, and normalized history onto a full proactive ``PromptRequest``.

    When ``multi_turn_history`` is non-empty, strips duplicate ``recent_private_dialogue``
    and ``confirmed_background_message`` materials already represented in the multi-turn
    wire history, and prunes ``DIALOGUE_INSTRUCTION`` from ``user_instruction`` so the
    model is not given 450 chars of field docs for a stripped JSON material.
    """
    _, inline_dialogs = extract_begin_dialogs(shared_system_prefix)
    clean_prefix = sanitize_foreground_prefix(shared_system_prefix)
    if not clean_prefix:
        return request
    if persona_examples is not None:
        normalized_examples = normalize_multi_turn_messages(
            strip_begin_dialogs_boundary_turns(
                tuple(
                    (item[0], sanitize_begin_dialog_content(item[1]))
                    for item in persona_examples
                    if isinstance(item, (tuple, list)) and len(item) == 2 and isinstance(item[1], str)
                )
            ),
            max_turns=MAX_PERSONA_EXAMPLE_TURNS,
        )
    elif inline_dialogs:
        normalized_examples = inline_dialogs
    elif getattr(request, "persona_examples", ()):
        normalized_examples = normalize_multi_turn_messages(
            strip_begin_dialogs_boundary_turns(request.persona_examples),
            max_turns=MAX_PERSONA_EXAMPLE_TURNS,
        )
    else:
        fallback_source = getattr(request, "role_guard_instruction", None) or getattr(request, "role_instruction", None)
        _, normalized_examples = extract_begin_dialogs(fallback_source)
    normalized_turns = normalize_multi_turn_messages(multi_turn_history)
    updated_context = request.context
    updated_user_instruction = request.user_instruction
    if normalized_turns and updated_context is not None and updated_context.materials:
        deduped_materials = tuple(
            material
            for material in updated_context.materials
            if not (
                (material.owner == "conversation.private_history" and material.purpose == "recent_private_dialogue")
                or (material.owner == "delivery.history" and material.purpose == "confirmed_background_message")
            )
        )
        if len(deduped_materials) != len(updated_context.materials):
            updated_context = replace(updated_context, materials=deduped_materials)
        if DIALOGUE_INSTRUCTION and DIALOGUE_INSTRUCTION in (updated_user_instruction or ""):
            pruned_lines = [
                part for part in (updated_user_instruction or "").replace(DIALOGUE_INSTRUCTION, "").splitlines()
                if part.strip()
            ]
            updated_user_instruction = "\n".join(pruned_lines)
    return replace(
        request,
        context=updated_context,
        user_instruction=updated_user_instruction,
        shared_system_prefix=clean_prefix,
        persona_examples=normalized_examples,
        multi_turn_history=normalized_turns,
    )


__all__ = [
    "BEGIN_DIALOGS_BOUNDARY_ASSISTANT_CONTENT",
    "BEGIN_DIALOGS_BOUNDARY_ODD_ASSISTANT_CONTENT",
    "BEGIN_DIALOGS_BOUNDARY_USER_CONTENT",
    "BEGIN_DIALOGS_HEADER",
    "BEGIN_DIALOGS_SYSTEM_INSTRUCTION",
    "BEGIN_DIALOGS_SYSTEM_TAG",
    "DEDUP_TIME_WINDOW_SECONDS",
    "DEFAULT_CACHE_SHARING_HISTORY_TURNS",
    "ForegroundPrefixCache",
    "ForegroundPrefixSnapshot",
    "LEGACY_PREFIX_METADATA_NS",
    "MAX_CACHE_SHARING_HISTORY_TURNS",
    "MAX_MULTI_TURN_CHARS",
    "MAX_PERSONA_EXAMPLE_TURNS",
    "PREFIX_METADATA_NS",
    "PROACTIVE_SESSION_START_ANCHOR",
    "apply_cache_sharing",
    "build_begin_dialogs_boundary_messages",
    "build_begin_dialogs_boundary_turns",
    "ends_with_begin_dialogs_boundary",
    "ensure_begin_dialogs_system_instruction",
    "extract_begin_dialogs",
    "extract_multi_turn_history",
    "foreground_system_hash",
    "insert_begin_dialogs_system_instruction",
    "is_begin_dialogs_boundary_message",
    "normalize_multi_turn_messages",
    "persona_sha256",
    "role_id_for",
    "role_revision_for",
    "sanitize_begin_dialog_content",
    "sanitize_foreground_prefix",
    "scope_key_for",
    "strip_begin_dialogs_boundary_turns",
    "window_key_for",
]
