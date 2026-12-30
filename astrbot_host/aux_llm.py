"""Shared thinking-safe wrapper for direct AstrBot ``provider.text_chat()`` auxiliary calls."""

from __future__ import annotations

from collections.abc import Mapping
import inspect
import threading
import time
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


# Per-(provider_id, model_id) downgrade map for reasoning_effort compatibility:
#   "low" -> provider rejected "minimal", try "low" next
#   None  -> provider rejected "low" / reasoning_effort entirely, omit kwarg
_REASONING_EFFORT_DOWNGRADE_CACHE: dict[tuple[str, str], str | None] = {}
# Backwards-compatible alias cleared by tests.
_UNSUPPORTED_MINIMAL_EFFORT_KEYS = _REASONING_EFFORT_DOWNGRADE_CACHE
_EFFORT_FALLBACK_LOCK = threading.Lock()


def _provider_model_key(provider: Any, model_name: str = "") -> tuple[str, str]:
    prov_cfg = getattr(provider, "provider_config", None)
    pid = str(prov_cfg.get("id", "") if isinstance(prov_cfg, Mapping) else "").strip()
    mid = str(
        model_name
        or (provider.get_model() if callable(getattr(provider, "get_model", None)) else "")
        or (prov_cfg.get("model", "") if isinstance(prov_cfg, Mapping) else "")
        or ""
    ).strip()
    return pid, mid


def _is_reasoning_effort_rejected_error(error: BaseException) -> bool:
    status = getattr(error, "status_code", None) or getattr(error, "status", None)
    msg = str(error or "").lower()
    has_effort_term = any(
        tok in msg for tok in ("reasoning_effort", "reasoning effort", "reasoning", "effort", "thinking", "minimal")
    )
    if not has_effort_term:
        return False
    if status in (400, 422):
        return True
    return any(
        tok in msg
        for tok in (
            "400",
            "422",
            "invalid",
            "unsupported",
            "not supported",
            "unknown",
            "allowed",
            "unrecognized",
            "literal_error",
            "enum",
        )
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
    task_kind: str | None = None,
    session_key: str | None = None,
    runtime: Any = None,
    storage_dir: Any = None,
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
    pm_key = _provider_model_key(provider, model_name)
    cacheable_pm_key = pm_key != ("", "")
    if "reasoning_effort" in effort_kwargs and "reasoning_effort" not in merged_kwargs:
        eff_val: str | None = effort_kwargs["reasoning_effort"]
        if cacheable_pm_key:
            with _EFFORT_FALLBACK_LOCK:
                if pm_key in _REASONING_EFFORT_DOWNGRADE_CACHE:
                    cached_target = _REASONING_EFFORT_DOWNGRADE_CACHE[pm_key]
                    if cached_target is None:
                        eff_val = None
                    elif eff_val == "minimal":
                        eff_val = cached_target
        if eff_val is not None:
            merged_kwargs["reasoning_effort"] = eff_val
            injected_effort = True
    started = time.monotonic()
    try:
        resp = await _core_safe_aux_text_chat(
            provider,
            max_tokens=max_tokens,
            model_name=model_name,
            reasoning_policy=effective_policy,
            thinking_output_cap=resolved_cap,
            **merged_kwargs,
        )
    except Exception as error:
        is_kwarg_type_error = isinstance(error, TypeError) and "reasoning_effort" in str(error)
        if injected_effort and (is_kwarg_type_error or _is_reasoning_effort_rejected_error(error)):
            failed_effort = merged_kwargs.pop("reasoning_effort", None)
            if cacheable_pm_key:
                with _EFFORT_FALLBACK_LOCK:
                    if len(_REASONING_EFFORT_DOWNGRADE_CACHE) < 256 or pm_key in _REASONING_EFFORT_DOWNGRADE_CACHE:
                        if is_kwarg_type_error:
                            _REASONING_EFFORT_DOWNGRADE_CACHE[pm_key] = None
                        elif failed_effort == "minimal" and pm_key not in _REASONING_EFFORT_DOWNGRADE_CACHE:
                            _REASONING_EFFORT_DOWNGRADE_CACHE[pm_key] = "low"
                        else:
                            _REASONING_EFFORT_DOWNGRADE_CACHE[pm_key] = None
            resp = await _core_safe_aux_text_chat(
                provider,
                max_tokens=max_tokens,
                model_name=model_name,
                reasoning_policy=effective_policy,
                thinking_output_cap=resolved_cap,
                **merged_kwargs,
            )
        else:
            raise
    try:
        from .token_cache_api import observe_llm_token_cache
        from companion_v2.telemetry.token_cache_telemetry import normalize_task_kind

        prov_cfg = getattr(provider, "provider_config", None)
        pid = str(prov_cfg.get("id", "") if isinstance(prov_cfg, Mapping) else "")
        mid = str(
            model_name
            or (provider.get_model() if callable(getattr(provider, "get_model", None)) else "")
            or (prov_cfg.get("model", "") if isinstance(prov_cfg, Mapping) else "")
            or ""
        ).strip()
        if not mid and "/" in pid:
            mid = pid.rsplit("/", 1)[1].strip()
        inferred_kind = (
            str(task_kind).strip()
            if isinstance(task_kind, str) and task_kind.strip()
            else ("vision" if merged_kwargs.get("image_urls") else "background")
        )
        norm_kind = normalize_task_kind(inferred_kind)
        raw_sk = str(
            session_key
            or merged_kwargs.get("session_id")
            or merged_kwargs.get("conversation_id")
            or "default"
        ).strip()
        isolated_sk = f"aux:{norm_kind}:{raw_sk}"
        pck = bool(
            merged_kwargs.get("prompt_cache_key")
            or (
                isinstance(merged_kwargs.get("extra_body"), Mapping)
                and merged_kwargs["extra_body"].get("prompt_cache_key")
            )
        )
        observe_llm_token_cache(
            response=resp,
            system_prompt=merged_kwargs.get("system_prompt"),
            session_key=isolated_sk,
            provider_id=pid,
            model_id=mid,
            task_kind=inferred_kind,
            prompt_cache_key_present=pck,
            latency_ms=int(round((time.monotonic() - started) * 1000)),
            status="error" if getattr(resp, "role", None) == "err" else "ok",
            controller=controller,
            runtime=runtime,
            storage_dir=storage_dir,
            use_default_fallback=True,
        )
    except Exception:
        pass
    return resp


__all__ = [
    "THINKING_EFFORT_CHOICES",
    "configured_thinking_output_cap",
    "provider_accepts_reasoning_effort",
    "resolve_aux_text_chat_max_tokens",
    "resolve_thinking_effort_kwargs",
    "safe_aux_text_chat",
]
