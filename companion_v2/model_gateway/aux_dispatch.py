"""Shared live-fence and thinking-model timeout helpers for lightweight auxiliary LLM calls."""

from __future__ import annotations

from collections.abc import Mapping
import re
from typing import Any

from companion_v2.execution.models import TaskError

_THINKING_MODEL_RE = re.compile(
    r"(?:^|[/_\-\s:])(?:o1|o3|o4|r1|qwq|thinking|reasoner|deepseek-r1)(?:$|[/_\-\s:.])"
    r"|-(?:thinking|reasoning|high)\b",
    re.IGNORECASE,
)


def build_live_aux_fence(*, runtime: Any = None, tasks: Any = None) -> Any:
    """Return a ``before_dispatch`` fence verifying the runtime/supervisor is still live."""
    captured_generation = getattr(tasks, "generation", None)

    def _before_dispatch() -> None:
        if runtime is not None:
            closed = getattr(runtime, "_closed", False) or getattr(runtime, "closed", False)
            if closed:
                raise TaskError("aux_dispatch_fenced", "storage runtime is closed")
        if tasks is not None and captured_generation is not None:
            current_generation = getattr(tasks, "generation", None)
            if current_generation is not None and current_generation != captured_generation:
                raise TaskError("aux_dispatch_fenced", "supervisor generation rotated before dispatch")

    return _before_dispatch


def _provider_config(provider: Any) -> Mapping[str, Any]:
    for attr in ("provider_config", "config"):
        cfg = getattr(provider, attr, None)
        if isinstance(cfg, Mapping):
            return cfg
    native = getattr(provider, "_native", None) or getattr(provider, "native", None)
    if native is not None:
        cfg = getattr(native, "provider_config", None)
        if isinstance(cfg, Mapping):
            return cfg
    return {}


def is_thinking_model_provider(provider: Any, model_name: str = "") -> bool:
    """Return True when *provider* or *model_name* targets a reasoning/thinking model."""
    cfg = _provider_config(provider)
    effort = str(cfg.get("reasoning_effort") or "").strip().lower()
    if effort and effort not in ("none", "off", "0", "false", "disabled"):
        return True
    extra = cfg.get("custom_extra_body")
    if isinstance(extra, Mapping):
        extra_effort = str(extra.get("reasoning_effort") or "").strip().lower()
        if extra_effort and extra_effort not in ("none", "off", "0", "false", "disabled"):
            return True
        thinking_cfg = extra.get("thinking")
        if isinstance(thinking_cfg, Mapping) and str(thinking_cfg.get("type") or "").lower() == "enabled":
            return True
    candidates = (
        str(model_name or "").strip(),
        str(getattr(provider, "model", "") or "").strip(),
        str(cfg.get("model") or "").strip(),
        str(cfg.get("id") or "").strip(),
    )
    for name in candidates:
        if name and _THINKING_MODEL_RE.search(name):
            return True
    return False


def prefer_fast_non_thinking_providers(
    providers: list[Any] | tuple[Any, ...],
    *,
    primary_model: str = "",
) -> list[tuple[Any, str]]:
    """Order *(provider, model_override)* pairs so fast non-thinking models run first."""
    fast: list[tuple[Any, str]] = []
    thinking: list[tuple[Any, str]] = []
    for index, provider in enumerate(providers or ()):
        model_override = primary_model if index == 0 else str(getattr(provider, "model", "") or "")
        if is_thinking_model_provider(provider, model_override):
            thinking.append((provider, model_override))
        else:
            fast.append((provider, model_override))
    return fast + thinking


def adapt_aux_llm_timeout(
    base_timeout: float,
    provider: Any,
    *,
    model_name: str = "",
    thinking_floor: float = 25.0,
    max_timeout: float = 45.0,
) -> float:
    """Widen short auxiliary timeouts when calling a high-TTFT thinking model."""
    timeout = max(0.5, float(base_timeout))
    if is_thinking_model_provider(provider, model_name):
        return min(float(max_timeout), max(timeout, float(thinking_floor)))
    return timeout
