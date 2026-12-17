"""KV-cache-safe dynamic tool discovery (`companion_tool_search`).

Clean-room pure domain module (zero host / AstrBot imports, zero natural-language
wordlists).

Why this preserves 100% prompt KV-cache prefix stability:
- In standard multi-tool setups, registering 12-30+ tool schemas on every turn
  inflates the tool prefix by thousands of tokens, while dynamically splicing
  tools in/out mid-session mutates ``tools_hash`` and invalidates the entire
  KV cache on every turn.
- This module partitions a session's toolset statically at window level into:
  1. ``core_tools`` (small fixed set of frequently used tools) + ONE constant
     ``companion_tool_search(query, limit)`` tool.
  2. ``deferred_tools`` (all remaining low-frequency tools, kept off the wire).
- When the model needs a deferred tool, it calls ``companion_tool_search(query)``.
  Matching tool definitions are returned inside the **tool result message**
  (never mutating ``request.func_tool``!), so ``tools_hash`` and
  ``system_prompt_hash`` stay 100% byte-identical across 10+ turns while cutting
  group tool schema size by >= 40%.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
import hashlib
import json
import math
import re
from typing import Any


TOOL_SEARCH_NAME = "companion_tool_search"
TOOL_SEARCH_DESCRIPTION = (
    "按需检索并可代理执行当前会话未默认展开的扩展工具（传 query 检索定义；"
    "传 invoke_name 与 invoke_arguments 直接执行已发现工具），不改变工具列表以保护 KV 缓存。"
)
TOOL_SEARCH_PARAMETERS: dict[str, Any] = {
    "type": "object",
    "properties": {
        "query": {
            "type": "string",
            "description": "工具名称、动作关键词或要完成的任务简述。",
        },
        "limit": {
            "type": "integer",
            "minimum": 1,
            "maximum": 8,
            "description": "最多返回的匹配工具数量（默认 5，上限 8）。",
        },
        "invoke_name": {
            "type": "string",
            "description": "可选：直接执行某个已发现延迟工具的准确名称。",
        },
        "invoke_arguments": {
            "type": "object",
            "description": "可选：传给 invoke_name 工具的参数对象。",
        },
    },
    "required": [],
    "additionalProperties": False,
}

# Static window-level core group actions kept always-on in the wire schema.
CORE_GROUP_ACTIONS: frozenset[str] = frozenset({
    "group.memory.query",
    "group.memory.remember",
    "reaction.search",
    "slang.search",
})
CORE_GROUP_NATIVE_NAMES: frozenset[str] = frozenset({
    "companion_v2_group_memory_query",
    "companion_v2_group_memory_remember",
    "companion_v2_reaction_search",
    "companion_v2_slang_search",
    "companion_v2_read_tool_result",
    "astr_kb_search",
    TOOL_SEARCH_NAME,
})

_ASCII_TOKEN_RE = re.compile(r"[a-z0-9_]+")
_CJK_RUN_RE = re.compile(r"[\u3400-\u9fff]+")


@dataclass(frozen=True)
class ToolSchemaEntry:
    """Canonical immutable representation of one tool schema."""

    name: str
    description: str
    parameters: Mapping[str, Any]
    action: str = ""

    def canonical_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "parameters": dict(self.parameters),
        }

    def serialized_json(self) -> str:
        return json.dumps(
            self.canonical_dict(),
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )


def extract_tool_schema_entry(tool: Any) -> ToolSchemaEntry:
    """Extract canonical ``ToolSchemaEntry`` from a FunctionTool, ToolSpec, or Mapping."""
    if isinstance(tool, ToolSchemaEntry):
        return tool
    if isinstance(tool, Mapping):
        name = str(tool.get("name") or tool.get("action") or "").strip()
        desc = str(tool.get("description") or "").strip()
        raw_params = tool.get("parameters")
        if isinstance(raw_params, str):
            try:
                raw_params = json.loads(raw_params)
            except (TypeError, ValueError):
                raw_params = {}
        params = dict(raw_params) if isinstance(raw_params, Mapping) else {}
        action = str(tool.get("action") or "").strip()
        return ToolSchemaEntry(name=name, description=desc, parameters=params, action=action)
    name = str(getattr(tool, "name", "") or getattr(tool, "action", "") or "").strip()
    desc = str(getattr(tool, "description", "") or "").strip()
    raw_params = getattr(tool, "parameters", None)
    if raw_params is None:
        raw_json = getattr(tool, "parameters_json", None)
        if isinstance(raw_json, str):
            try:
                raw_params = json.loads(raw_json)
            except (TypeError, ValueError):
                raw_params = {}
    params = dict(raw_params) if isinstance(raw_params, Mapping) else {}
    action = str(getattr(tool, "_action", "") or getattr(tool, "action", "") or "").strip()
    return ToolSchemaEntry(name=name, description=desc, parameters=params, action=action)


def tool_search_schema_entry() -> ToolSchemaEntry:
    """Return the immutable schema entry for ``companion_tool_search``."""
    return ToolSchemaEntry(
        name=TOOL_SEARCH_NAME,
        description=TOOL_SEARCH_DESCRIPTION,
        parameters=TOOL_SEARCH_PARAMETERS,
        action=TOOL_SEARCH_NAME,
    )


def tools_schema_hash(tools: Sequence[Any]) -> str:
    """Deterministic SHA-256 digest over declared tool schemas (KV-cache invariance probe)."""
    entries = [extract_tool_schema_entry(tool).canonical_dict() for tool in tools]
    encoded = json.dumps(entries, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def schema_char_size(tools: Sequence[Any]) -> int:
    """Total serialized JSON character count across all declared tool schemas."""
    return sum(len(extract_tool_schema_entry(tool).serialized_json()) for tool in tools)


def _structural_features(text: str) -> frozenset[str]:
    """Extract zero-wordlist lexical tokens (ASCII words/subtokens + CJK unigrams/bigrams)."""
    folded = str(text or "").casefold()
    features: set[str] = set()
    for token in _ASCII_TOKEN_RE.findall(folded):
        if len(token) >= 2:
            features.add(token)
        for sub in token.split("_"):
            if len(sub) >= 2:
                features.add(sub)
    for run in _CJK_RUN_RE.findall(folded):
        if len(run) == 1:
            features.add(run)
        else:
            for idx in range(len(run)):
                features.add(run[idx])
                if idx + 1 < len(run):
                    features.add(run[idx : idx + 2])
    return frozenset(features)


def _entry_feature_bag(entry: ToolSchemaEntry) -> frozenset[str]:
    prop_names = ()
    props = entry.parameters.get("properties") if isinstance(entry.parameters, Mapping) else None
    if isinstance(props, Mapping):
        prop_names = tuple(str(k) for k in props.keys())
    combined = " ".join((entry.name, entry.action, entry.description, *prop_names))
    return _structural_features(combined)


def _cosine_similarity(vec_a: Sequence[float], vec_b: Sequence[float]) -> float:
    if len(vec_a) != len(vec_b) or not vec_a:
        return 0.0
    dot = sum(float(a) * float(b) for a, b in zip(vec_a, vec_b))
    na = math.sqrt(sum(float(a) * float(a) for a in vec_a))
    nb = math.sqrt(sum(float(b) * float(b) for b in vec_b))
    if na <= 1e-12 or nb <= 1e-12:
        return 0.0
    return dot / (na * nb)


class DeferredToolRegistry:
    """Immutable partition of core wire tools vs deferred searchable tools."""

    def __init__(
        self,
        all_tools: Sequence[Any],
        *,
        core_names: frozenset[str] | set[str] | Sequence[str] | None = None,
        core_actions: frozenset[str] | set[str] | Sequence[str] | None = None,
    ) -> None:
        resolved_core_names = (
            frozenset(core_names) if core_names is not None else CORE_GROUP_NATIVE_NAMES
        )
        resolved_core_actions = (
            frozenset(core_actions) if core_actions is not None else CORE_GROUP_ACTIONS
        )
        core_list: list[Any] = []
        core_entries: list[ToolSchemaEntry] = []
        deferred_list: list[Any] = []
        deferred_entries: list[ToolSchemaEntry] = []
        seen_names: set[str] = set()

        for tool in all_tools:
            entry = extract_tool_schema_entry(tool)
            if not entry.name or entry.name == TOOL_SEARCH_NAME or entry.name in seen_names:
                continue
            seen_names.add(entry.name)
            is_core = (
                entry.name in resolved_core_names
                or (entry.action and entry.action in resolved_core_actions)
            )
            if is_core:
                core_list.append(tool)
                core_entries.append(entry)
            else:
                deferred_list.append(tool)
                deferred_entries.append(entry)

        self.core_tools: tuple[Any, ...] = tuple(core_list)
        self.core_entries: tuple[ToolSchemaEntry, ...] = tuple(core_entries)
        self.deferred_tools: tuple[Any, ...] = tuple(deferred_list)
        self.deferred_entries: tuple[ToolSchemaEntry, ...] = tuple(deferred_entries)
        self.deferred_by_name: Mapping[str, Any] = {
            entry.name: tool for entry, tool in zip(self.deferred_entries, self.deferred_tools)
        }
        self._deferred_features: tuple[frozenset[str], ...] = tuple(
            _entry_feature_bag(entry) for entry in self.deferred_entries
        )
        self._search_entry = tool_search_schema_entry()

    @property
    def wire_entries(self) -> tuple[ToolSchemaEntry, ...]:
        """Static wire tool schemas: core tools + constant ``companion_tool_search``."""
        if not self.deferred_entries:
            return self.core_entries
        return (*self.core_entries, self._search_entry)

    @property
    def full_entries(self) -> tuple[ToolSchemaEntry, ...]:
        return (*self.core_entries, *self.deferred_entries)

    @property
    def wire_tools_hash(self) -> str:
        """Constant hash of wire-declared tools; NEVER changes after ``search()`` calls."""
        return tools_schema_hash(self.wire_entries)

    def schema_reduction_ratio(self) -> float:
        """Fraction of serialized tool schema characters saved vs declaring all tools."""
        full_size = schema_char_size(self.full_entries)
        if full_size <= 0:
            return 0.0
        wire_size = schema_char_size(self.wire_entries)
        return max(0.0, (full_size - wire_size) / float(full_size))

    def search(
        self,
        query: str,
        *,
        limit: int = 5,
        query_vector: Sequence[float] | None = None,
        tool_vectors: Mapping[str, Sequence[float]] | None = None,
    ) -> dict[str, Any]:
        """Search deferred tools without mutating wire declarations (100% KV-cache safe)."""
        cleaned = str(query or "").strip()
        safe_limit = max(1, min(8, int(limit) if isinstance(limit, int) and not isinstance(limit, bool) else 5))
        if not self.deferred_entries:
            return {
                "ok": True,
                "query": cleaned,
                "tools_hash_unchanged": True,
                "total_deferred": 0,
                "matches": [],
            }
        q_features = _structural_features(cleaned)
        q_folded = cleaned.casefold()
        scored: list[tuple[float, str, ToolSchemaEntry]] = []
        for entry, bag in zip(self.deferred_entries, self._deferred_features):
            score = 0.0
            if query_vector is not None and tool_vectors and entry.name in tool_vectors:
                score = max(score, _cosine_similarity(query_vector, tool_vectors[entry.name]))
            if q_folded:
                if q_folded in entry.name.casefold() or (entry.action and q_folded in entry.action.casefold()):
                    score = max(score, 0.95)
                elif q_folded in entry.description.casefold():
                    score = max(score, 0.85)
                if q_features and bag:
                    overlap = len(q_features & bag)
                    if overlap > 0:
                        lexical = overlap / math.sqrt(len(q_features) * len(bag))
                        score = max(score, lexical)
            else:
                score = 0.1
            if score > 0.0:
                scored.append((score, entry.name, entry))
        scored.sort(key=lambda item: (-item[0], item[1]))
        top = scored[:safe_limit]
        return {
            "ok": True,
            "query": cleaned,
            "tools_hash_unchanged": True,
            "total_deferred": len(self.deferred_entries),
            "matches": [
                {
                    "name": entry.name,
                    "action": entry.action or entry.name,
                    "description": entry.description,
                    "parameters": dict(entry.parameters),
                    "score": round(float(score), 4),
                }
                for score, _, entry in top
            ],
        }


__all__ = [
    "CORE_GROUP_ACTIONS",
    "CORE_GROUP_NATIVE_NAMES",
    "DeferredToolRegistry",
    "TOOL_SEARCH_DESCRIPTION",
    "TOOL_SEARCH_NAME",
    "TOOL_SEARCH_PARAMETERS",
    "ToolSchemaEntry",
    "extract_tool_schema_entry",
    "schema_char_size",
    "tool_search_schema_entry",
    "tools_schema_hash",
]
