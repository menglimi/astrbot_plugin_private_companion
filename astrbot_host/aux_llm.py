"""Shared thinking-safe wrapper for direct AstrBot ``provider.text_chat()`` auxiliary calls."""

from __future__ import annotations

from collections.abc import Mapping
import inspect
from typing import Any

from companion_v2.model_gateway.aux_dispatch import (
    resolve_aux_text_chat_max_tokens,
    safe_aux_text_chat as _core_safe_aux_text_chat,
)

from .model_settings import normalize_background_thinking_max_output_tokens


THINKING_EFFORT_CHOICES = ("follow", "off", "minimal", "low", "medium", "high")
_EXPLICIT_THINKING_EFFORTS = frozenset({"off", "minimal", "low", "medium", "high"})


def provider_accepts_reasoning_effort(provider: Any) -> bool:
    """Return True when ``provider.text_chat`` accepts a ``reasoning_effort`` kwarg."""
    fn = getattr(provider, "text_chat", None)
    if not callable(fn):
        return False
    try:
        sig = inspect.signature(fn)
    except (TypeError, ValueError):
        return False
    for param in sig.parameters.values():
        if param.kind is inspect.Parameter.VAR_KEYWORD or param.name == "reasoning_effort":
            return True
    return False


def resolve_thinking_effort_kwargs(
    provider: Any,
    thinking_effort: str | None,
    *,
    default_reasoning_policy: str = "inherit",
) -> tuple[str, dict[str, Any]]:
    """Map user-selected ``thinking_effort`` to ``(reasoning_policy, extra_kwargs)``.

    Strictly respects ``"follow"`` (default): sends ZERO thinking overrides so
    the provider's own configuration stays untouched. Explicit ``"off"`` maps to
    ``reasoning_policy="off"`` + ``reasoning_effort="none"`` (when supported);
    explicit ``"minimal"``/``"low"``/``"medium"``/``"high"`` keeps
    ``reasoning_policy="inherit"`` and forwards ``reasoning_effort=<effort>``.
    """
    normalized = str(thinking_effort or "follow").strip().lower()
    if not normalized or normalized == "follow" or normalized not in _EXPLICIT_THINKING_EFFORTS:
        return default_reasoning_policy, {}
    extra: dict[str, Any] = {}
    if provider_accepts_reasoning_effort(provider):
        extra["reasoning_effort"] = "none" if normalized == "off" else normalized
    if normalized == "off":
        return "off", extra
    return "inherit", extra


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
    thinking_effort: str | None = None,
    thinking_output_cap: int | None = None,
    controller: Any = None,
    config: Any = None,
    **kwargs: Any,
) -> Any:
    """Invoke ``provider.text_chat(...)`` with Option B thinking-safe output token handling.

    When ``thinking_effort`` is omitted or ``"follow"``, strictly preserves
    provider reasoning settings (never mutates thinking effort). When the user
    explicitly selects ``"off"`` / ``"minimal"`` / ``"low"`` / ``"medium"`` /
    ``"high"``, forwards the corresponding ``reasoning_effort`` kwarg if the
    provider supports it.
    """
    resolved_cap = thinking_output_cap
    if resolved_cap is None and (controller is not None or config is not None):
        resolved_cap = configured_thinking_output_cap(controller=controller, config=config)
    effective_policy, effort_kwargs = resolve_thinking_effort_kwargs(
        provider,
        thinking_effort,
        default_reasoning_policy=reasoning_policy,
    )
    merged_kwargs = dict(kwargs)
    injected_effort = False
    if "reasoning_effort" in effort_kwargs and "reasoning_effort" not in merged_kwargs:
        merged_kwargs["reasoning_effort"] = effort_kwargs["reasoning_effort"]
        injected_effort = True
    try:
        return await _core_safe_aux_text_chat(
            provider,
            max_tokens=max_tokens,
            model_name=model_name,
            reasoning_policy=effective_policy,
            thinking_output_cap=resolved_cap,
            **merged_kwargs,
        )
    except TypeError as error:
        if injected_effort and "reasoning_effort" in str(error):
            merged_kwargs.pop("reasoning_effort", None)
            return await _core_safe_aux_text_chat(
                provider,
                max_tokens=max_tokens,
                model_name=model_name,
                reasoning_policy=effective_policy,
                thinking_output_cap=resolved_cap,
                **merged_kwargs,
            )
        raise


__all__ = [
    "THINKING_EFFORT_CHOICES",
    "configured_thinking_output_cap",
    "provider_accepts_reasoning_effort",
    "resolve_aux_text_chat_max_tokens",
    "resolve_thinking_effort_kwargs",
    "safe_aux_text_chat",
]
