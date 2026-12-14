"""Shared fast ToolSet assembly and JSON-schema cloning helpers.

Avoids per-turn Pydantic validation across large tool lists (~60+ tools) when
every item is already a validated ``FunctionTool`` instance.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

from astrbot.core.agent.tool import FunctionTool, ToolSet


def clone_json_value(value: Any) -> Any:
    """Fast deep copy for JSON-like tool schemas so callers cannot mutate cached prototypes."""
    value_type = type(value)
    if value_type is dict:
        return {k: clone_json_value(v) for k, v in value.items()}
    if value_type is list:
        return [clone_json_value(item) for item in value]
    if value_type is tuple:
        return tuple(clone_json_value(item) for item in value)
    if isinstance(value, Mapping):
        return {k: clone_json_value(v) for k, v in value.items()}
    return value


def build_fast_toolset(tools: Iterable[Any]) -> ToolSet:
    """Build a fresh ToolSet without re-running Pydantic validation on validated FunctionTools."""
    items = list(tools)
    if all(isinstance(tool, FunctionTool) for tool in items):
        toolset = object.__new__(ToolSet)
        object.__setattr__(toolset, "tools", items)
        return toolset
    return ToolSet(tools=items)


__all__ = ["build_fast_toolset", "clone_json_value"]
