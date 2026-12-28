"""Thin host wiring & authenticated Maintenance API for Token/KV-Cache Telemetry.

Exposes three read-only Companion House endpoints under
``/astrbot_plugin_private_companion/maintenance/token-cache``:
- ``GET maintenance/token-cache/summary?range=24h|7d|30d``
- ``GET maintenance/token-cache/diagnose?limit=30``
- ``GET maintenance/token-cache/recent?limit=40&task=...``

All heavy protocol extraction, binary folding, rolling JSONL persistence, and
root-cause diagnosis live in the pure-domain module
``companion_v2.telemetry.token_cache_telemetry``.
"""

from __future__ import annotations

import asyncio
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from contextvars import ContextVar
import logging
from pathlib import Path
import threading
from typing import Any

try:
    from astrbot.api.web import request
except ImportError:  # pragma: no cover - allows bare-Python tests without astrbot runtime
    request = None
from companion_v2.execution.models import TaskError
from companion_v2.foundation.outcome import Outcome
from companion_v2.telemetry.token_cache_telemetry import (
    DEFAULT_CACHE_TTL_SECONDS,
    TASK_KIND_LABELS,
    VALID_RANGES,
    TokenCacheEvent,
    TokenCacheTelemetryStore,
    compute_prompt_fingerprints,
    extract_protocol_usage,
    get_store_for_directory,
    normalize_task_kind,
    resolve_known_task_kind,
)

from .management_identity import (
    current_request_username,
    require_controller_management_operator,
)

logger = logging.getLogger(__name__)

PREFIX = "/astrbot_plugin_private_companion/maintenance/token-cache"
DEFAULT_DIAGNOSE_LIMIT = 30
DEFAULT_RECENT_LIMIT = 40
MAX_LIMIT = 200

_DEFAULT_STORAGE_LOCK = threading.Lock()
_DEFAULT_STORAGE_DIR: Path | None = None
_SCOPED_STORAGE_DIR: ContextVar[Path | None] = ContextVar(
    "companion_token_cache_storage_dir",
    default=None,
)


def register_default_telemetry_storage_dir(storage_dir: Path | str | None) -> Path | None:
    """Remember the canonical active runtime dir for passive aux/vision callers."""
    if storage_dir is None:
        return None
    text = str(storage_dir).strip()
    if not text:
        return None
    resolved = Path(text).resolve()
    with _DEFAULT_STORAGE_LOCK:
        global _DEFAULT_STORAGE_DIR
        _DEFAULT_STORAGE_DIR = resolved
    return resolved


def reset_default_telemetry_storage_dir() -> None:
    """Clear the process-global fallback directory (for clean teardown/test isolation)."""
    with _DEFAULT_STORAGE_LOCK:
        global _DEFAULT_STORAGE_DIR
        _DEFAULT_STORAGE_DIR = None


def get_default_telemetry_storage_dir() -> Path | None:
    scoped = _SCOPED_STORAGE_DIR.get()
    if scoped is not None:
        return scoped
    with _DEFAULT_STORAGE_LOCK:
        return _DEFAULT_STORAGE_DIR


@contextmanager
def telemetry_storage_scope(
    *,
    controller: Any = None,
    runtime: Any = None,
    storage_dir: Path | str | None = None,
) -> Iterator[Path | None]:
    """Bind one canonical runtime telemetry storage directory to the active async/thread task."""
    resolved = resolve_telemetry_storage_dir(
        controller=controller,
        runtime=runtime,
        storage_dir=storage_dir,
        use_default_fallback=False,
    )
    if resolved is None:
        yield None
        return
    token = _SCOPED_STORAGE_DIR.set(resolved)
    try:
        yield resolved
    finally:
        _SCOPED_STORAGE_DIR.reset(token)


def _outcome_response(outcome: Outcome) -> dict[str, Any]:
    try:
        from .web_api import outcome_response
        return outcome_response(outcome)
    except ImportError:
        if outcome.is_success:
            return {"status": "ok", "message": "", "data": outcome.unwrap()}
        return {
            "status": "error",
            "message": outcome.failure.code,
            "reason": outcome.failure.reason,
            "data": {"code": outcome.failure.code},
        }


def _extract_runtime_storage_dir(rt: Any) -> Path | None:
    if rt is None:
        return None
    for attr in ("data_root", "_data_root"):
        cand = getattr(rt, attr, None)
        if isinstance(cand, (str, Path)) and str(cand).strip():
            return Path(cand).resolve()
    for attr in ("database_path", "_database_path"):
        cand = getattr(rt, attr, None)
        if isinstance(cand, (str, Path)) and str(cand).strip():
            return Path(cand).resolve().parent
    return None


def resolve_telemetry_storage_dir(
    *,
    controller: Any = None,
    runtime: Any = None,
    storage_dir: Path | str | None = None,
    use_default_fallback: bool = False,
) -> Path | None:
    """Resolve one canonical runtime storage directory shared by LLM hooks and Web API.

    Never overwrites the process-global default with a parent ``controller.data_root``
    when a runtime subdirectory (``runtime._data_root`` or ``<profile_root>/runtime``)
    is expected, eliminating split-brain writes between parent and runtime directories.
    """
    if storage_dir is not None and str(storage_dir).strip():
        return Path(storage_dir).resolve()

    base = getattr(controller, "controller", controller) if controller is not None else None
    rt = runtime
    if rt is None and base is not None:
        rt = (
            getattr(base, "runtime", None)
            or getattr(getattr(getattr(base, "session", None), "application", None), "runtime", None)
            or getattr(getattr(getattr(base, "last_session", None), "application", None), "runtime", None)
        )
    rt_dir = _extract_runtime_storage_dir(rt)
    if rt_dir is not None:
        return register_default_telemetry_storage_dir(rt_dir)

    if base is not None:
        # Real StagingController / AstrBotMultiController keep the SQLite runtime under
        # <profile_root>/runtime or <_storage_profile_root>/runtime, never directly under
        # controller.data_root. Resolve that exact runtime dir even before runtime opens.
        for attr in ("profile_root", "_storage_profile_root"):
            prof = getattr(base, attr, None)
            if isinstance(prof, (str, Path)) and str(prof).strip():
                return register_default_telemetry_storage_dir(Path(prof).resolve() / "runtime")
        # Bare/test controller without profile_root or runtime: return its data_root
        # WITHOUT clobbering the process-global default directory.
        for attr in ("data_root", "_data_root"):
            cand = getattr(base, attr, None)
            if isinstance(cand, (str, Path)) and str(cand).strip():
                return Path(cand).resolve()

    if use_default_fallback:
        return get_default_telemetry_storage_dir()
    return None


def get_token_cache_store(
    *,
    controller: Any = None,
    runtime: Any = None,
    storage_dir: Path | str | None = None,
    use_default_fallback: bool = False,
) -> TokenCacheTelemetryStore | None:
    root = resolve_telemetry_storage_dir(
        controller=controller,
        runtime=runtime,
        storage_dir=storage_dir,
        use_default_fallback=use_default_fallback,
    )
    if root is None:
        return None
    return get_store_for_directory(root)


def observe_llm_token_cache(
    *,
    response: Any = None,
    usage: Any = None,
    signature: Mapping[str, Any] | None = None,
    system_prompt: Any = None,
    tools: Any = None,
    history_head: Any = None,
    session_key: str = "default",
    provider_id: str = "",
    model_id: str = "",
    task_kind: str = "main_chat",
    prompt_cache_key_present: bool = False,
    ttft_ms: int | None = None,
    latency_ms: int | None = None,
    status: str = "ok",
    timestamp: Any = None,
    controller: Any = None,
    runtime: Any = None,
    storage_dir: Path | str | None = None,
    use_default_fallback: bool = False,
) -> TokenCacheEvent | None:
    """Passive, <0.5ms zero-config hook recording one LLM call's token/cache telemetry."""
    try:
        store = get_token_cache_store(
            controller=controller,
            runtime=runtime,
            storage_dir=storage_dir,
            use_default_fallback=use_default_fallback,
        )
        if store is None:
            return None
        extracted = extract_protocol_usage(response if response is not None else usage)
        if extracted.protocol == "unknown" and usage is not None and response is not None:
            extracted = extract_protocol_usage(usage)
        fp = compute_prompt_fingerprints(
            system_prompt=system_prompt,
            tools=tools,
            history_head=history_head,
            existing_signature=signature,
        )
        return store.record_call(
            usage=extracted,
            fingerprints=fp,
            session_key=session_key,
            provider_id=provider_id,
            model_id=model_id,
            task_kind=task_kind,
            prompt_cache_key_present=prompt_cache_key_present,
            ttft_ms=ttft_ms,
            latency_ms=latency_ms,
            status=status,
            timestamp=timestamp,
        )
    except Exception as error:
        logger.debug("[CompanionV2] token_cache_telemetry 观测跳过 error_type=%s", type(error).__name__)
        return None


_OFFICIAL_OPENAI_CACHE_HOSTS = frozenset({"api.openai.com"})
_NON_OPENAI_PROVIDER_HINTS = (
    "anthropic",
    "claude",
    "googlegenai",
    "gemini",
    "vertex",
    "deepseek",
    "ollama",
    "bedrock",
    "azure",
    "cohere",
    "mistral",
    "zhipu",
    "dashscope",
    "qianfan",
)


def _provider_family_tokens(provider: Any, prov_cfg: Mapping[str, Any]) -> str:
    parts = (
        str(prov_cfg.get("type") or ""),
        str(prov_cfg.get("provider_type") or ""),
        str(prov_cfg.get("provider") or ""),
        type(provider).__name__,
        getattr(type(provider), "__module__", "") or "",
    )
    return " ".join(parts).lower()


def _has_explicit_prompt_cache_key(obj: Any) -> bool:
    if obj is None:
        return False
    if isinstance(obj, Mapping):
        cur: Any = obj
        for _ in range(8):
            val = cur.get("prompt_cache_key")
            if isinstance(val, str) and val.strip():
                return True
            nested = cur.get("extra_body")
            if isinstance(nested, Mapping):
                cur = nested
            else:
                break
        return False
    for attr in ("prompt_cache_key", "_prompt_cache_key"):
        val = getattr(obj, attr, None)
        if isinstance(val, str) and val.strip():
            return True
    extra = getattr(obj, "extra_body", None)
    if isinstance(extra, Mapping) and _has_explicit_prompt_cache_key(extra):
        return True
    return False


def _has_conversation_identifier(state: Mapping[str, Any], runner_req: Any) -> bool:
    if state.get("_has_conversation_id"):
        return True
    if runner_req is not None:
        for attr in ("session_id", "conversation_id"):
            val = getattr(runner_req, attr, None)
            if isinstance(val, str) and val.strip():
                return True
        conv = getattr(runner_req, "conversation", None)
        cid = getattr(conv, "cid", None) if conv is not None else None
        if isinstance(cid, str) and cid.strip():
            return True
    return False


def _provider_emits_prompt_cache_key(provider: Any, *, has_conv_id: bool) -> bool:
    """Match AstrBot core's OpenAI wire emission rules for prompt_cache_key."""
    if provider is None:
        return False
    prov_cfg = getattr(provider, "provider_config", None)
    if not isinstance(prov_cfg, Mapping):
        return False
    if _has_explicit_prompt_cache_key(prov_cfg.get("custom_extra_body")):
        return True

    family = _provider_family_tokens(provider, prov_cfg)
    is_explicit_openai = ("openai" in family) and ("azure" not in family)
    is_non_openai = any(tok in family for tok in _NON_OPENAI_PROVIDER_HINTS) and not is_explicit_openai
    if is_non_openai:
        return False

    explicit = prov_cfg.get("enable_prompt_cache_key")
    if explicit is not None and explicit != "":
        if isinstance(explicit, str):
            norm = explicit.strip().lower()
            if norm != "auto":
                return has_conv_id and norm in {"1", "true", "yes", "on"}
        else:
            return has_conv_id and bool(explicit)
    # "auto" or omitted: only official OpenAI endpoints (excluding Azure) auto-emit.
    if prov_cfg.get("api_version"):
        return False
    api_base = str(prov_cfg.get("api_base") or "").strip()
    if not api_base:
        client_base_url = getattr(getattr(provider, "client", None), "base_url", None)
        api_base = str(client_base_url).strip() if client_base_url is not None else ""
    if not api_base:
        # Only default blank api_base to official OpenAI when the provider is positively OpenAI.
        return has_conv_id and is_explicit_openai
    try:
        from urllib.parse import urlparse
        parsed = urlparse(api_base)
        return has_conv_id and parsed.scheme in {"https", "http"} and (
            (parsed.hostname or "").lower() in _OFFICIAL_OPENAI_CACHE_HOSTS
        )
    except Exception:
        return False


def _resolve_core_session_key(state: Mapping[str, Any], runner_req: Any) -> str:
    """Resolve one conversation-window session key shared across all speakers in a group."""
    if runner_req is not None:
        conv = getattr(runner_req, "conversation", None)
        cid = getattr(conv, "cid", None) if conv is not None else None
        if isinstance(cid, str) and cid.strip():
            return cid.strip()
        for attr in ("session_id", "conversation_id"):
            val = getattr(runner_req, attr, None)
            if isinstance(val, str) and val.strip():
                return val.strip()
    cached_sk = state.get("_cache_session_key")
    if isinstance(cached_sk, str) and cached_sk.strip():
        return cached_sk.strip()
    context = state.get("context")
    scope = getattr(context, "scope", None)
    if scope is not None:
        raw_scope_key = getattr(scope, "key", None)
        scope_key = raw_scope_key() if callable(raw_scope_key) else raw_scope_key
        if isinstance(scope_key, str) and scope_key.strip():
            return scope_key.strip()
    return str(getattr(context, "key", None) or "core-reply")


def observe_core_reply_request(
    state: Mapping[str, Any],
    request_entry: Mapping[str, Any],
    *,
    response: Any = None,
    req: Any = None,
    runner: Any = None,
) -> TokenCacheEvent | None:
    """Bridge one completed AstrBot core reply request into TokenCacheTelemetryStore."""
    try:
        runtime = state.get("runtime")
        runner_req = req if req is not None else getattr(runner, "req", None)
        pos = request_entry.get("position")
        req_meta_map = state.get("_token_cache_request_meta")
        req_meta = req_meta_map.get(pos) if isinstance(req_meta_map, Mapping) else None
        if not isinstance(req_meta, Mapping):
            req_meta = {}
        is_stateless = bool(request_entry.get("stateless") or req_meta.get("stateless"))
        raw_task_kind = str(
            request_entry.get("task_kind")
            or req_meta.get("task_kind")
            or ("background" if is_stateless else "main_chat")
        )
        norm_task_kind = normalize_task_kind(raw_task_kind)
        base_session_key = _resolve_core_session_key(state, runner_req)
        if is_stateless or norm_task_kind != "main_chat":
            session_key = f"stateless:{norm_task_kind}:{base_session_key}"
            pck = False
        else:
            session_key = base_session_key
            active_provider = getattr(runner, "active_provider", None) or getattr(runner, "provider", None)
            has_conv_id = _has_conversation_identifier(state, runner_req)
            pck = (
                bool(state.get("_prompt_cache_key_present"))
                or _has_explicit_prompt_cache_key(runner_req)
                or _provider_emits_prompt_cache_key(active_provider, has_conv_id=has_conv_id)
            )
        signature = request_entry.get("signature")
        if not isinstance(signature, Mapping):
            hook_sig = (state.get("record") or {}).get("request_hook_signature")
            signature = hook_sig if isinstance(hook_sig, Mapping) else None
        zb_head = str(
            req_meta.get("zone_b_prefix_hash")
            or ("" if is_stateless else state.get("_hook_zone_b_prefix_hash") or "")
        ).strip()
        if zb_head:
            signature = {**(signature or {}), "zone_b_prefix_hash": zb_head}
        provider_id = str(request_entry.get("provider") or "")
        model_id = str(
            request_entry.get("provider_model")
            or req_meta.get("provider_model")
            or ""
        ).strip()
        if not model_id and runner_req is not None:
            cand = getattr(runner_req, "model", None)
            if isinstance(cand, str) and cand.strip():
                model_id = cand.strip()
        if not model_id and runner is not None:
            active_provider = getattr(runner, "active_provider", None) or getattr(runner, "provider", None)
            getter = getattr(active_provider, "get_model", None)
            if callable(getter):
                try:
                    cand = getter()
                    if isinstance(cand, str) and cand.strip():
                        model_id = cand.strip()
                except Exception:
                    pass
        if not model_id and "/" in provider_id:
            model_id = provider_id.rsplit("/", 1)[1].strip()
        req_state = str(request_entry.get("state") or "returned").strip().lower()
        has_failure_code = bool(str(request_entry.get("failure_code") or "").strip())
        status = "error" if (req_state in ("failed", "error", "unknown") or has_failure_code) else "ok"
        usage_payload = request_entry.get("usage")
        ttft = request_entry.get("ttft_ms")
        if ttft is None and not is_stateless:
            ttft = (state.get("record") or {}).get("ttft_ms")
        return observe_llm_token_cache(
            response=response,
            usage=usage_payload,
            signature=signature,
            session_key=str(session_key),
            provider_id=provider_id,
            model_id=model_id,
            task_kind=raw_task_kind,
            prompt_cache_key_present=pck,
            ttft_ms=ttft,
            latency_ms=request_entry.get("latency_ms"),
            status=status,
            timestamp=request_entry.get("finished_at") or request_entry.get("started_at"),
            runtime=runtime,
        )
    except Exception:
        return None


class TokenCacheWebAPI:
    """Authenticated read-only Dashboard API for the Token & KV-Cache Dashboard."""

    def __init__(self, controller: Any) -> None:
        self.controller = controller

    def routes(self):
        return [
            (PREFIX + "/summary", self.summary, ["GET"], "Read 24h/7d/30d token and real KV-cache summary"),
            (PREFIX + "/diagnose", self.diagnose, ["GET"], "Run one-click Chinese cache-miss root-cause diagnostics"),
            (PREFIX + "/recent", self.recent, ["GET"], "Read recent token and KV-cache telemetry records"),
        ]

    def _require_operator_sync(self, username: Any) -> TokenCacheTelemetryStore:
        require_controller_management_operator(self.controller, username, require_runtime=False)
        if getattr(self.controller, "_terminated", False):
            raise TaskError("staging_host_terminated", "plugin is stopped")
        store = get_token_cache_store(controller=self.controller)
        if store is None:
            raise TaskError("token_cache_unavailable", "telemetry storage directory is unavailable")
        return store

    async def _require_store(self) -> TokenCacheTelemetryStore:
        username = current_request_username(request)
        return await asyncio.to_thread(self._require_operator_sync, username)

    def _now(self):
        clock = getattr(self.controller, "now", None)
        return clock() if callable(clock) else None

    async def summary(self) -> dict[str, Any]:
        try:
            store = await self._require_store()
            range_key = str(request.query.get("range") or "24h").strip().lower()
            if range_key not in VALID_RANGES:
                raise ValueError("invalid range")
            data = await asyncio.to_thread(store.summary, range_key=range_key, now=self._now())
            return {"status": "ok", "message": "", "data": data}
        except TaskError as error:
            return _outcome_response(Outcome.failed(error.code, str(error)))
        except (ValueError, TypeError):
            return _outcome_response(
                Outcome.failed("token_cache_request_invalid", "invalid token-cache summary query")
            )

    async def diagnose(self) -> dict[str, Any]:
        try:
            store = await self._require_store()
            raw_limit = request.query.get("limit")
            limit = int(raw_limit) if raw_limit not in (None, "") else DEFAULT_DIAGNOSE_LIMIT
            if limit < 1 or limit > MAX_LIMIT:
                raise ValueError("limit out of bounds")
            raw_ttl = request.query.get("ttl_seconds")
            ttl = int(raw_ttl) if raw_ttl not in (None, "") else DEFAULT_CACHE_TTL_SECONDS
            if ttl < 10 or ttl > 86400:
                raise ValueError("ttl out of bounds")
            data = await asyncio.to_thread(
                store.diagnose,
                limit=limit,
                ttl_seconds=ttl,
                now=self._now(),
            )
            return {"status": "ok", "message": "", "data": data}
        except TaskError as error:
            return _outcome_response(Outcome.failed(error.code, str(error)))
        except (ValueError, TypeError):
            return _outcome_response(
                Outcome.failed("token_cache_request_invalid", "invalid token-cache diagnose query")
            )

    async def recent(self) -> dict[str, Any]:
        try:
            store = await self._require_store()
            raw_limit = request.query.get("limit")
            limit = int(raw_limit) if raw_limit not in (None, "") else DEFAULT_RECENT_LIMIT
            if limit < 1 or limit > MAX_LIMIT:
                raise ValueError("limit out of bounds")
            raw_range = str(request.query.get("range") or "").strip().lower()
            if raw_range and raw_range not in VALID_RANGES:
                raise ValueError("invalid range")
            raw_task = str(request.query.get("task") or "").strip().lower()
            if raw_task in ("", "all"):
                resolved_task: str | None = None
            else:
                if len(raw_task) > 80:
                    raise ValueError("invalid task")
                resolved_task = resolve_known_task_kind(raw_task)
                if resolved_task is None:
                    raise ValueError("invalid task")
            data = await asyncio.to_thread(
                store.recent,
                limit=limit,
                task=resolved_task,
                range_key=raw_range or None,
                now=self._now(),
            )
            return {"status": "ok", "message": "", "data": data}
        except TaskError as error:
            return _outcome_response(Outcome.failed(error.code, str(error)))
        except (ValueError, TypeError):
            return _outcome_response(
                Outcome.failed("token_cache_request_invalid", "invalid token-cache recent query")
            )
