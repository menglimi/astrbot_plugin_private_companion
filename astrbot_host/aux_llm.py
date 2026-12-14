"""Shared thinking-safe wrapper for direct AstrBot ``provider.text_chat()`` auxiliary calls."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from companion_v2.model_gateway.aux_dispatch import (
    resolve_aux_text_chat_max_tokens,
    safe_aux_text_chat as _core_safe_aux_text_chat,
)

from .model_settings import normalize_background_thinking_max_output_tokens


def configured_thinking_output_cap(*, controller: Any = None, config: Any = None) -> int | None:
    """Read optional ``model.background_thinking_max_output_tokens`` override (``None`` = auto)."""
    cfg = config
    if cfg is None and controller is not None:
        base = getattr(controller, "controller", controller)
        cfg = getattr(base, "config", None)
    if not isinstance(cfg, Mapping):
        return None
    model_cfg = cfg.get("model")
    if not isinstance(model_cfg, Mapping):
        return None
    return normalize_background_thinking_max_output_tokens(
        model_cfg.get("background_thinking_max_output_tokens"),
        strict=False,
    )


async def safe_aux_text_chat(
    provider: Any,
    *,
    max_tokens: int | None = None,
    model_name: str = "",
    reasoning_policy: str = "inherit",
    thinking_output_cap: int | None = None,
    controller: Any = None,
    config: Any = None,
    **kwargs: Any,
) -> Any:
    """Invoke ``provider.text_chat(...)`` with Option B thinking-safe output token handling.

    Strictly preserves provider reasoning settings (never mutates thinking effort).
    On thinking-capable providers under default auto mode, lifts or omits tiny
    ``max_tokens`` caps so hidden reasoning is never truncated mid-thought; on
    non-thinking providers or ``reasoning_policy == "off"``, forwards the exact
    requested ``max_tokens``.
    """
    resolved_cap = thinking_output_cap
    if resolved_cap is None and (controller is not None or config is not None):
        resolved_cap = configured_thinking_output_cap(controller=controller, config=config)
    return await _core_safe_aux_text_chat(
        provider,
        max_tokens=max_tokens,
        model_name=model_name,
        reasoning_policy=reasoning_policy,
        thinking_output_cap=resolved_cap,
        **kwargs,
    )


__all__ = [
    "configured_thinking_output_cap",
    "resolve_aux_text_chat_max_tokens",
    "safe_aux_text_chat",
]
