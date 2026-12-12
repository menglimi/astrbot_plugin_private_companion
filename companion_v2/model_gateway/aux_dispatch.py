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
    r"(?:^|[/_\-\s:])(?:o1|o3|o4|r1|qwq|thinking|reasoner|deepseek-r1|deepseek-v4"
    r"|gemini-(?:2\.5|3|4)|gpt-(?:5|6)|qwen3|glm-(?:4\.[5-9]|5|z\d*)|mimo-v2)(?:$|[/_\-\s:.])"
    r"|-(?:thinking|reasoning|high)\b",
    re.IGNORECASE,
)

DEFAULT_THINKING_OUTPUT_FALLBACK_CAP = 16384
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
        for attr in ("provider_config", "config"):
            cfg = getattr(native, attr, None)
            if isinstance(cfg, Mapping):
                return cfg
    gen = getattr(provider, "generate", None)
    owner = getattr(gen, "__self__", None)
    if owner is not None and owner is not provider:
        for attr in ("provider_config", "config"):
            cfg = getattr(owner, attr, None)
            if isinstance(cfg, Mapping):
                return cfg
        owner_native = getattr(owner, "_native", None) or getattr(owner, "native", None)
        if owner_native is not None:
            for attr in ("provider_config", "config"):
                cfg = getattr(owner_native, attr, None)
                if isinstance(cfg, Mapping):
                    return cfg
    return {}


def _positive_int(raw: Any) -> int:
    if isinstance(raw, bool) or raw is None:
        return 0
    if isinstance(raw, (int, float)):
        return int(raw) if raw > 0 else 0
    if isinstance(raw, str):
        text = raw.strip()
        if text.isdigit():
            val = int(text)
            return val if val > 0 else 0
    return 0


def _explicit_thinking_budget(provider: Any) -> int:
    """Return configured positive thinking token budget on *provider*, or 0 if unset."""
    cfg = _provider_config(provider)
    budgets: list[int] = []
    gm_thinking = cfg.get("gm_thinking_config")
    if isinstance(gm_thinking, Mapping):
        for key in ("thinking_budget", "budget"):
            val = _positive_int(gm_thinking.get(key))
            if val > 0:
                budgets.append(val)
    anth_thinking = cfg.get("anth_thinking_config")
    if isinstance(anth_thinking, Mapping):
        if str(anth_thinking.get("type") or "").strip().lower() != "disabled":
            val = _positive_int(anth_thinking.get("budget_tokens"))
            if val > 0:
                budgets.append(val)
    extra = cfg.get("custom_extra_body")
    if isinstance(extra, Mapping):
        val = _positive_int(extra.get("thinking_budget"))
        if val > 0:
            budgets.append(val)
        thinking_obj = extra.get("thinking")
        if isinstance(thinking_obj, Mapping):
            if str(thinking_obj.get("type") or "").strip().lower() != "disabled":
                val = _positive_int(thinking_obj.get("budget_tokens"))
                if val > 0:
                    budgets.append(val)
        thinking_cfg = extra.get("thinking_config")
        if isinstance(thinking_cfg, Mapping):
            for key in ("thinking_budget", "budget"):
                val = _positive_int(thinking_cfg.get(key))
                if val > 0:
                    budgets.append(val)
    return max(budgets) if budgets else 0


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


def _is_explicit_zero(raw: Any) -> bool:
    if isinstance(raw, bool) or raw is None:
        return False
    if isinstance(raw, (int, float)):
        return raw == 0
    if isinstance(raw, str):
        return raw.strip() == "0"
    return False


def _explicit_thinking_disabled(cfg: Mapping[str, Any]) -> bool:
    """Return True when *cfg* explicitly disables thinking (e.g. ``thinking_budget == 0``)."""
    if cfg.get("ollama_disable_thinking") is True:
        return True
    gm_thinking = cfg.get("gm_thinking_config")
    if isinstance(gm_thinking, Mapping):
        for key in ("thinking_budget", "budget"):
            if key in gm_thinking and _is_explicit_zero(gm_thinking.get(key)):
                return True
    anth_thinking = cfg.get("anth_thinking_config")
    if isinstance(anth_thinking, Mapping):
        if str(anth_thinking.get("type") or "").strip().lower() == "disabled":
            return True
        if "budget_tokens" in anth_thinking and _is_explicit_zero(anth_thinking.get("budget_tokens")):
            return True
    extra = cfg.get("custom_extra_body")
    if isinstance(extra, Mapping):
        if extra.get("enable_thinking") is False:
            return True
        if "thinking_budget" in extra and _is_explicit_zero(extra.get("thinking_budget")):
            return True
        thinking_obj = extra.get("thinking")
        if isinstance(thinking_obj, Mapping):
            if str(thinking_obj.get("type") or "").strip().lower() == "disabled":
                return True
            if "budget_tokens" in thinking_obj and _is_explicit_zero(thinking_obj.get("budget_tokens")):
                return True
        thinking_cfg = extra.get("thinking_config")
        if isinstance(thinking_cfg, Mapping):
            for key in ("thinking_budget", "budget"):
                if key in thinking_cfg and _is_explicit_zero(thinking_cfg.get(key)):
                    return True
    return False


def is_thinking_model_provider(provider: Any, model_name: str = "") -> bool:
    """Return True when *provider* or *model_name* targets a reasoning/thinking model."""
    cfg = _provider_config(provider)
    effort = _explicit_reasoning_effort(provider)
    if effort in _DISABLED_EFFORT_VALUES:
        return False
    if _explicit_thinking_disabled(cfg):
        return False
    if effort:
        return True
    extra = cfg.get("custom_extra_body")
    if isinstance(extra, Mapping):
        thinking_cfg = extra.get("thinking")
        if isinstance(thinking_cfg, Mapping):
            t_type = str(thinking_cfg.get("type") or "").strip().lower()
            if t_type in ("enabled", "adaptive"):
                return True
        if extra.get("enable_thinking") is True:
            return True
    anth_thinking = cfg.get("anth_thinking_config")
    if isinstance(anth_thinking, Mapping):
        a_type = str(anth_thinking.get("type") or "").strip().lower()
        if a_type in ("enabled", "adaptive"):
            return True
    if _explicit_thinking_budget(provider) > 0:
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


def resolve_aux_thinking_output_cap(
    router: Any,
    context: Any,
    task_kind: str,
) -> int | None:
    """Resolve optional plugin-level thinking output cap override for auxiliary calls.

    Returns a positive integer when the user explicitly configured
    ``model.background_thinking_max_output_tokens`` (> 0), or ``None`` (default:
    auto / follow provider ceiling without artificial truncation).
    """
    if router is None:
        return None
    resolver = getattr(router, "thinking_output_cap_resolver", None)
    if not callable(resolver):
        return None
    probe = SimpleNamespace(kind=str(task_kind or ""), lane=Lane.BACKGROUND)
    try:
        resolved = resolver(context, probe)
    except Exception:
        return None
    if type(resolved) is int and resolved > 0:
        return resolved
    return None


def adapt_aux_llm_output_tokens(
    base_max_output_tokens: int,
    provider: Any,
    *,
    model_name: str = "",
    reasoning_policy: str = "inherit",
    thinking_output_cap: int | None = None,
    thinking_fallback_cap: int = DEFAULT_THINKING_OUTPUT_FALLBACK_CAP,
) -> int:
    """Resolve safe output token limit for lightweight auxiliary LLM calls.

    Strictly preserves *reasoning_policy* (never overrides ``"inherit"``):
    - Non-thinking providers or ``reasoning_policy == "off"`` keep the exact
      ``base_max_output_tokens`` (clamped by ``provider.maximum_output_tokens`` if set).
    - Thinking-capable providers with reasoning active (``reasoning_policy != "off"``):
      - If ``thinking_output_cap`` is a positive int, honors
        ``max(requested, thinking_output_cap)`` (clamped by ``provider_limit`` if set).
      - Otherwise (default ``None`` / ``<= 0``), follows ``provider.maximum_output_tokens``
        directly so hidden reasoning is never artificially truncated; when the provider
        does not declare a limit, ensures at least ``thinking_fallback_cap`` (16384) and
        ``explicit_budget + max(requested, 1024)`` when a thinking budget is configured.
    """
    requested = max(1, int(base_max_output_tokens))
    provider_limit_raw = getattr(provider, "maximum_output_tokens", None)
    provider_limit = (
        int(provider_limit_raw)
        if type(provider_limit_raw) is int and provider_limit_raw > 0
        else None
    )
    policy = reasoning_policy.strip().lower() if isinstance(reasoning_policy, str) else "inherit"
    if policy == "off" or not is_thinking_model_provider(provider, model_name):
        return max(1, min(requested, provider_limit)) if provider_limit is not None else requested

    override_cap = (
        int(thinking_output_cap)
        if type(thinking_output_cap) is int and thinking_output_cap > 0
        else None
    )
    if override_cap is not None:
        effective = max(requested, override_cap)
        return max(1, min(effective, provider_limit)) if provider_limit is not None else effective

    if provider_limit is not None:
        return provider_limit

    explicit_budget = _explicit_thinking_budget(provider)
    min_safe = (
        max(requested, explicit_budget + max(requested, 1024))
        if explicit_budget > 0
        else requested
    )
    return max(min_safe, max(1, int(thinking_fallback_cap)))


def resolve_aux_text_chat_max_tokens(
    provider: Any,
    max_tokens: int | None,
    *,
    model_name: str = "",
    reasoning_policy: str = "inherit",
    thinking_output_cap: int | None = None,
) -> int | None:
    """Return a thinking-safe ``max_tokens`` for direct ``provider.text_chat()`` calls, or ``None`` to omit.

    - ``max_tokens is None`` -> ``None``.
    - Non-thinking provider or ``reasoning_policy == "off"`` -> exact ``max(1, int(max_tokens))``.
    - Thinking-capable provider with reasoning active:
      - Positive ``thinking_output_cap`` -> adapted cap via ``adapt_aux_llm_output_tokens``.
      - Default auto (``thinking_output_cap`` unset / ``<= 0``): if the provider declares
        ``maximum_output_tokens``, returns that limit; otherwise returns ``None`` so
        ``provider.text_chat()`` omits any artificial low cap and respects the provider's
        native output ceiling.
    """
    if max_tokens is None:
        return None
    requested = max(1, int(max_tokens))
    policy = reasoning_policy.strip().lower() if isinstance(reasoning_policy, str) else "inherit"
    if policy == "off" or not is_thinking_model_provider(provider, model_name):
        return requested
    if type(thinking_output_cap) is int and thinking_output_cap > 0:
        return adapt_aux_llm_output_tokens(
            requested,
            provider,
            model_name=model_name,
            reasoning_policy=policy,
            thinking_output_cap=thinking_output_cap,
        )
    provider_limit = getattr(provider, "maximum_output_tokens", None)
    if type(provider_limit) is int and provider_limit > 0:
        return adapt_aux_llm_output_tokens(
            requested,
            provider,
            model_name=model_name,
            reasoning_policy=policy,
            thinking_output_cap=None,
        )
    return None


async def safe_aux_text_chat(
    provider: Any,
    *,
    max_tokens: int | None = None,
    model_name: str = "",
    reasoning_policy: str = "inherit",
    thinking_output_cap: int | None = None,
    **kwargs: Any,
) -> Any:
    """Invoke ``provider.text_chat(...)`` without truncating thinking models on tiny caps.

    Strictly preserves provider reasoning intensity (never injects thinking overrides).
    """
    effective_model = model_name or str(kwargs.get("model") or "")
    effective_tokens = resolve_aux_text_chat_max_tokens(
        provider,
        max_tokens,
        model_name=effective_model,
        reasoning_policy=reasoning_policy,
        thinking_output_cap=thinking_output_cap,
    )
    if effective_tokens is not None:
        return await provider.text_chat(**kwargs, max_tokens=effective_tokens)
    return await provider.text_chat(**kwargs)
