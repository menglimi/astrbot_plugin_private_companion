"""Static low-frequency private capability dispatch facade for KV-cache stability."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from companion_v2.execution.models import TaskError, encode
from companion_v2.model_gateway.models import ToolSpec


CAPABILITY_DISPATCH_ACTION = "capability.dispatch"
LOW_FREQ_PRIVATE_CAPABILITY_PREFIXES: tuple[str, ...] = (
    "diagnostics.",
    "authoring.",
    "reality.device.",
)


def is_low_freq_private_capability(
    action: str,
    *,
    prefixes: tuple[str, ...] = LOW_FREQ_PRIVATE_CAPABILITY_PREFIXES,
) -> bool:
    """Whether ``action`` belongs to a low-frequency private tool family eligible for facade folding."""
    if not isinstance(action, str) or not action or action == CAPABILITY_DISPATCH_ACTION:
        return False
    return action.startswith(prefixes)


def capability_dispatch_spec(actions: tuple[str, ...]) -> ToolSpec:
    """Build one compact static capability facade tool for folded low-frequency private actions."""
    ordered = tuple(sorted({a for a in actions if isinstance(a, str) and a}))
    description = (
        "统一调用低频扩展/诊断/创作/设备能力（将多组低频工具收敛为单一静态入口以保持会话前缀稳定）。"
        f"可用 action：{', '.join(ordered)}。"
    )
    schema = {
        "type": "object",
        "properties": {
            "action": {
                "type": "string",
                "enum": list(ordered),
                "description": "要执行的底层能力动作标识。",
            },
            "arguments": {
                "type": "object",
                "description": "传递给目标动作的参数对象。",
                "additionalProperties": True,
            },
        },
        "required": ["action"],
        "additionalProperties": False,
    }
    return ToolSpec(CAPABILITY_DISPATCH_ACTION, description, encode(schema))


def consolidate_low_freq_private_tools(
    offered,
    *,
    wrap_offered,
    prefixes: tuple[str, ...] = LOW_FREQ_PRIVATE_CAPABILITY_PREFIXES,
    min_fold_count: int = 2,
) -> tuple[list[Any], tuple[str, ...]]:
    """Fold low-frequency private tools into one static ``capability.dispatch`` facade.

    Preserves 100% tool executability while collapsing repetitive diagnostic,
    authoring, and unattached device schemas into a single static tool entry.
    """
    matched = [item for item in offered if is_low_freq_private_capability(item.spec.action, prefixes=prefixes)]
    if len(matched) < max(1, int(min_fold_count)):
        return list(offered), ()
    folded_actions = tuple(sorted({item.spec.action for item in matched}))
    folded_set = frozenset(folded_actions)
    result = []
    inserted = False
    for item in offered:
        if item.spec.action not in folded_set:
            result.append(item)
            continue
        if not inserted:
            result.append(wrap_offered(capability_dispatch_spec(folded_actions), "capability_dispatch"))
            inserted = True
    return result, folded_actions


def resolve_capability_dispatch_call(
    arguments: Mapping[str, Any],
    *,
    allowed_actions: frozenset[str],
) -> tuple[str, dict[str, Any]]:
    """Validate and unwrap a ``capability.dispatch`` invocation to ``(target_action, target_args)``."""
    if not isinstance(arguments, Mapping):
        raise TaskError("invalid_tool_arguments", "capability.dispatch arguments must be an object")
    extra_keys = set(arguments) - {"action", "arguments"}
    if extra_keys:
        raise TaskError("invalid_tool_arguments", "capability.dispatch received unsupported parameters")
    target_action = arguments.get("action")
    if not isinstance(target_action, str) or not target_action.strip():
        raise TaskError("invalid_tool_arguments", "capability.dispatch requires a non-empty action")
    if target_action not in allowed_actions:
        raise TaskError("core_tool_unavailable", "the requested capability action is not authorized for this conversation")
    raw_args = arguments.get("arguments")
    if raw_args is None:
        return target_action, {}
    if not isinstance(raw_args, Mapping):
        raise TaskError("invalid_tool_arguments", "capability.dispatch arguments field must be an object")
    return target_action, dict(raw_args)


__all__ = [
    "CAPABILITY_DISPATCH_ACTION",
    "LOW_FREQ_PRIVATE_CAPABILITY_PREFIXES",
    "capability_dispatch_spec",
    "consolidate_low_freq_private_tools",
    "is_low_freq_private_capability",
    "resolve_capability_dispatch_call",
]
