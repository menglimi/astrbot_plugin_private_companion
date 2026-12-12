"""Shared live-fence and thinking-model timeout helpers for lightweight auxiliary LLM calls."""

from __future__ import annotations

from collections.abc import Mapping
import re
from types import SimpleNamespace
from typing import Any

from companion_v2.execution.models import Lane, TaskError
from companion_v2.model_gateway.models import DEFAULT_BACKGROUND_REASONING_POLICY, REASONING_POLICIES

_REASONING_CUSTOM_KEYS = frozenset({
    "thinking", "enable_thinking", "thinking_budget", "thinking_config",
    "reasoning_effort", "reasoning",
})

_THINKING_MODEL_RE = re.compile(
    r"(?:^|[/_\-\s:])(?:o1|o3|o4|r1|qwq|thinking|reasoner|deepseek-r1)(?:$|[/_\-\s:.])"
    r"|-(?:thinking|reasoning|high)\b",
    re.IGNORECASE,
)

DEFAULT_THINKING_OUTPUT_FLOOR = 2048
HIGH_EFFORT_THINKING_OUTPUT_FLOOR = 4096
_HIGH_EFFORT_VALUES = frozenset({"high", "xhigh", "max"})
_DISABLED_EFFORT_VALUES = frozenset({"none", "off", "0", "false", "disabled"})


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


def _explicit_reasoning_effort(provider: Any) -> str:
    cfg = _provider_config(provider)
    effort = str(cfg.get("reasoning_effort") or "").strip().lower()
    if effort:
        return effort
    extra = cfg.get("custom_extra_body")
    if isinstance(extra, Mapping):
        extra_effort = str(extra.get("reasoning_effort") or "").strip().lower()
        if extra_effort:
            return extra_effort
        reasoning_obj = extra.get("reasoning")
        if isinstance(reasoning_obj, Mapping):
            nested = str(reasoning_obj.get("effort") or "").strip().lower()
            if nested:
                return nested
    gm_thinking = cfg.get("gm_thinking_config")
    if isinstance(gm_thinking, Mapping):
        level = str(gm_thinking.get("thinking_level") or gm_thinking.get("level") or "").strip().lower()
        if level:
            return level
    return ""


def is_thinking_model_provider(provider: Any, model_name: str = "") -> bool:
    """Return True when *provider* or *model_name* targets a reasoning/thinking model."""
    cfg = _provider_config(provider)
    effort = _explicit_reasoning_effort(provider)
    if effort and effort not in _DISABLED_EFFORT_VALUES:
        return True
    extra = cfg.get("custom_extra_body")
    if isinstance(extra, Mapping):
        thinking_cfg = extra.get("thinking")
        if isinstance(thinking_cfg, Mapping) and str(thinking_cfg.get("type") or "").lower() == "enabled":
            return True
        if extra.get("enable_thinking") is True:
            return True
        budget = extra.get("thinking_budget")
        if isinstance(budget, (int, float)) and not isinstance(budget, bool) and budget > 0:
            return True
    gm_thinking = cfg.get("gm_thinking_config")
    if isinstance(gm_thinking, Mapping):
        for budget_key in ("budget", "thinking_budget"):
            budget = gm_thinking.get(budget_key)
            if isinstance(budget, (int, float)) and not isinstance(budget, bool) and budget > 0:
                return True
    anth_thinking = cfg.get("anth_thinking_config")
    if isinstance(anth_thinking, Mapping):
        if str(anth_thinking.get("type") or "").lower() == "enabled":
            return True
        budget = anth_thinking.get("budget_tokens")
        if isinstance(budget, (int, float)) and not isinstance(budget, bool) and budget > 0:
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


def has_explicit_provider_thinking_config(provider: Any) -> bool:
    """Return True when the provider explicitly configures thinking/reasoning on the Provider page."""
    cfg = _provider_config(provider)
    effort = str(cfg.get("reasoning_effort") or "").strip()
    if effort:
        return True
    if cfg.get("ollama_disable_thinking") is True:
        return True
    extra = cfg.get("custom_extra_body")
    if isinstance(extra, Mapping):
        for key in _REASONING_CUSTOM_KEYS:
            if key in extra and extra[key] not in (None, ""):
                return True
    gm_thinking = cfg.get("gm_thinking_config")
    if isinstance(gm_thinking, Mapping):
        if any(val not in (None, "") for val in gm_thinking.values()):
            return True
    anth_thinking = cfg.get("anth_thinking_config")
    if isinstance(anth_thinking, Mapping):
        if any(val not in (None, "") for val in anth_thinking.values()):
            return True
    return False


def resolve_aux_reasoning_policy(
    router: Any,
    context: Any,
    task_kind: str,
    *,
    selected_provider_id: str = "",
    at: Any = None,
) -> str:
    """Resolve background reasoning policy for auxiliary routed LLM calls.

    Honors ``router.reasoning_policy_resolver`` (plugin ``background_reasoning_policy``
    and per-task ``reasoning_policies``) instead of hardcoding ``"off"``, and preserves
    ``"inherit"`` when the task is pinned to a dedicated background provider under ``"smart"``.
    """
    if router is None:
        return DEFAULT_BACKGROUND_REASONING_POLICY
    resolver = getattr(router, "reasoning_policy_resolver", None)
    if not callable(resolver):
        return DEFAULT_BACKGROUND_REASONING_POLICY
    probe = SimpleNamespace(kind=str(task_kind or ""), lane=Lane.BACKGROUND, reasoning_policy="off")
    try:
        resolved = resolver(context, probe)
    except Exception:
        resolved = None
    policy = (
        resolved.strip().lower()
        if isinstance(resolved, str) and resolved.strip().lower() in REASONING_POLICIES
        else DEFAULT_BACKGROUND_REASONING_POLICY
    )
    if policy == "smart":
        checker = getattr(router, "is_dedicated_background_route", None)
        if callable(checker):
            try:
                if checker(context, task_kind, selected_provider_id=selected_provider_id, at=at):
                    return "inherit"
            except Exception:
                pass
    return policy


def prefer_fast_non_thinking_providers(
    providers: list[Any] | tuple[Any, ...],
    *,
    primary_model: str = "",
    reasoning_policy: str | None = None,
) -> list[tuple[Any, str]]:
    """Order *(provider, model_override)* pairs; respect user order under ``inherit`` or explicit ``smart``."""
    pairs = [
        (provider, primary_model if index == 0 else str(getattr(provider, "model", "") or ""))
        for index, provider in enumerate(providers or ())
    ]
    normalized = reasoning_policy.strip().lower() if isinstance(reasoning_policy, str) else ""
    if normalized == "inherit":
        return pairs
    if normalized == "smart" and pairs and has_explicit_provider_thinking_config(pairs[0][0]):
        return pairs
    fast: list[tuple[Any, str]] = []
    thinking: list[tuple[Any, str]] = []
    for provider, model_override in pairs:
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


def adapt_aux_llm_output_tokens(
    base_max_output_tokens: int,
    provider: Any,
    *,
    model_name: str = "",
    reasoning_policy: str = "inherit",
    thinking_floor: int = DEFAULT_THINKING_OUTPUT_FLOOR,
    high_effort_floor: int = HIGH_EFFORT_THINKING_OUTPUT_FLOOR,
) -> int:
    """Provide output headroom beyond hidden reasoning tokens for tiny auxiliary calls.

    Strictly preserves *reasoning_policy* (never overrides ``"inherit"``): when
    reasoning stays active on a thinking-capable provider/model, lifts tiny caps
    (e.g. 120/256) so hidden thoughts do not starve visible JSON output into
    ``EmptyModelOutputError`` or HTTP 400. Non-thinking providers keep the exact
    requested cap.
    """
    requested = max(1, int(base_max_output_tokens))
    provider_limit_raw = getattr(provider, "maximum_output_tokens", None)
    provider_limit = (
        int(provider_limit_raw)
        if type(provider_limit_raw) is int and provider_limit_raw > 0
        else None
    )
    policy = reasoning_policy.strip().lower() if isinstance(reasoning_policy, str) else "inherit"
    if policy != "off" and is_thinking_model_provider(provider, model_name):
        effort = _explicit_reasoning_effort(provider)
        floor = (
            max(1, int(high_effort_floor))
            if policy == "inherit" and effort in _HIGH_EFFORT_VALUES
            else max(1, int(thinking_floor))
        )
        requested = max(requested, floor)
    if provider_limit is not None:
        return max(1, min(requested, provider_limit))
    return requested
