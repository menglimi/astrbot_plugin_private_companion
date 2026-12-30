"""Read-only cross-plugin Laya decision bus facade (LayaDecisionPort).

Exposes a secret-free, zero-config-mutation decision port that sibling AstrBot
plugins can consume via ``getattr(context, "_companion_v2_laya_decision_port", None)``
or ``get_registered_laya_decision_port()``, reusing the companion plugin's
pooled HTTP transport, sliding circuit breaker, float32 tolerance, and ledger.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Mapping
import math
import numbers
import threading
from time import perf_counter
from typing import Any

from .client import (
    LANE_BACKGROUND_MEMORY,
    LANE_REALTIME_CHAT,
    coerce_positive_timeout,
    infer_laya_lane,
    normalize_laya_lane,
    resolve_effective_timeout,
)
from .service import _default_breaker_snapshot, _default_health_24h
from .store import resolve_decision_context_limits


LAYA_DECISION_PORT_ATTR = "_companion_v2_laya_decision_port"

_PORT_LOCK = threading.RLock()
_REGISTERED_PORT: "LayaDecisionPort | None" = None


def _coerce_confidence(raw: Any) -> float | None:
    if isinstance(raw, bool) or not isinstance(raw, numbers.Real):
        return None
    val = float(raw)
    if not math.isfinite(val):
        return None
    if -1e-9 <= val <= 1.0 + 1e-9:
        return min(1.0, max(0.0, val))
    return None


def _coerce_timeout_seconds(raw: Any) -> float | None:
    return coerce_positive_timeout(raw)


class LayaDecisionPort:
    """Read-only facade exposing shared Laya decision inference to sibling plugins."""

    def __init__(self, service_resolver: Callable[[], Any]):
        self._service_resolver = service_resolver

    def _resolve_service(self):
        resolver = self._service_resolver
        if not callable(resolver):
            return None
        try:
            return resolver()
        except Exception:
            return None

    def breaker_state(self, *, lane: str | None = None) -> dict[str, Any]:
        """Return a secret-free snapshot of the active endpoint+lane circuit breaker."""
        service = self._resolve_service()
        if service is None:
            return _default_breaker_snapshot()
        getter = getattr(service, "breaker_state", None)
        if callable(getter):
            try:
                if lane is not None:
                    try:
                        snap = getter(lane=lane)
                    except TypeError:
                        snap = getter()
                else:
                    snap = getter()
                if isinstance(snap, Mapping):
                    return {
                        "state": str(snap.get("state") or "closed"),
                        "cooldown_remaining_seconds": round(
                            max(0.0, float(snap.get("cooldown_remaining_seconds") or 0.0)), 2
                        ),
                        "consecutive_failures": int(snap.get("consecutive_failures") or 0),
                        "last_error_code": str(snap.get("last_error_code") or ""),
                    }
            except Exception:
                pass
        return _default_breaker_snapshot()

    def status(self) -> dict[str, Any]:
        """Return a secret-free status snapshot from the underlying LayaDecisionService."""
        service = self._resolve_service()
        if service is None:
            default_limits = resolve_decision_context_limits({})
            return {
                "enabled": False,
                "mode": "",
                "endpoint_configured": False,
                "supports_multimodal": False,
                "capability_tier": default_limits["tier"],
                "context_limits": default_limits,
                "onnx_available": False,
                "breaker": _default_breaker_snapshot(),
                "health_24h": _default_health_24h(),
            }
        try:
            raw = service.status()
            if isinstance(raw, Mapping):
                cleaned = dict(raw)
                cleaned.pop("api_key", None)
                if "context_limits" not in cleaned or "capability_tier" not in cleaned:
                    limits = self.context_limits()
                    cleaned.setdefault("capability_tier", limits["tier"])
                    cleaned.setdefault("context_limits", limits)
                return cleaned
        except Exception:
            pass
        default_limits = resolve_decision_context_limits({})
        return {
            "enabled": False,
            "mode": "",
            "endpoint_configured": False,
            "supports_multimodal": False,
            "capability_tier": default_limits["tier"],
            "context_limits": default_limits,
            "onnx_available": False,
            "breaker": self.breaker_state(),
            "health_24h": _default_health_24h(),
        }

    def capability_tier(self) -> str:
        """Return the active 3-tier decision capability profile for sibling plugins."""
        return str(self.context_limits().get("tier") or "compact_4b")

    def context_limits(self) -> dict[str, Any]:
        """Return effective 3-tier + manual override decision context limits (zero I/O fast path)."""
        service = self._resolve_service()
        if service is None:
            return resolve_decision_context_limits({})
        getter = getattr(service, "context_limits", None)
        if callable(getter):
            try:
                res = getter()
                if isinstance(res, Mapping):
                    return dict(res)
            except Exception:
                pass
        raw_store = getattr(service, "store", None)
        raw_reader = getattr(raw_store, "raw", None)
        if callable(raw_reader):
            try:
                cfg = raw_reader()
                if isinstance(cfg, Mapping):
                    return resolve_decision_context_limits(
                        cfg, astrbot_context=getattr(service, "astrbot_context", None)
                    )
            except Exception:
                pass
        return resolve_decision_context_limits({})

    def is_ready(self, *, lane: str | None = None) -> bool:
        """Return True iff Laya is enabled, backend-ready, and the requested lane breaker is not open.

        Uses the pure-memory ``service.is_ready_fast()`` path so hot-path callers
        (such as sibling plugins on every turn) never trigger ``health_24h()``,
        ``flush_laya_ledger()``, SQLite scans, or disk/package metadata traversal.
        """
        service = self._resolve_service()
        if service is None:
            return False
        resolved_lane = normalize_laya_lane(lane) if lane is not None else None
        fast_fn = getattr(service, "is_ready_fast", None)
        if callable(fast_fn):
            try:
                if resolved_lane is not None:
                    try:
                        return bool(fast_fn(lane=resolved_lane))
                    except TypeError:
                        return bool(fast_fn())
                return bool(fast_fn())
            except Exception:
                return False
        st = self.status()
        if st.get("enabled") is not True:
            return False
        if st.get("endpoint_configured") is False:
            return False
        if st.get("mode") == "local" and st.get("local_runtime_state") in {"gpu_unavailable", "warming"}:
            return False
        lane_breakers = st.get("lane_breakers")
        if resolved_lane is not None and isinstance(lane_breakers, Mapping) and isinstance(lane_breakers.get(resolved_lane), Mapping):
            breaker = lane_breakers[resolved_lane]
        elif resolved_lane is not None:
            breaker = self.breaker_state(lane=resolved_lane)
        else:
            breaker = st.get("breaker") if isinstance(st.get("breaker"), Mapping) else self.breaker_state()
        if str(breaker.get("state") or "closed") == "open":
            return False
        return True

    async def classify_questions(
        self,
        state: str,
        questions: dict[str, dict[str, Any]],
        *,
        logical_source: str = "external_plugin",
        timeout_seconds: float | None = None,
        images=None,
        image_resolution: str | None = None,
        lane: str | None = None,
    ) -> dict[str, Any]:
        """Run bounded custom decision heads through the shared Laya service."""
        if isinstance(timeout_seconds, bool):
            return {"status": "failed", "reason": "laya_timeout_invalid"}
        effective_timeout = _coerce_timeout_seconds(timeout_seconds)
        service = self._resolve_service()
        if service is None:
            return {"status": "skipped", "reason": "laya_unavailable"}
        resolved_lane = infer_laya_lane(
            logical_source=logical_source,
            lane=lane,
            default_lane=LANE_BACKGROUND_MEMORY,
        )
        breaker = self.breaker_state(lane=resolved_lane)
        if breaker.get("state") == "open":
            return {"status": "skipped", "reason": "laya_circuit_open"}
        classify_fn = getattr(service, "classify_questions", None)
        if not callable(classify_fn):
            return {"status": "skipped", "reason": "laya_custom_questions_unsupported"}
        outer_timeout = effective_timeout
        if effective_timeout is not None:
            raw_store = getattr(service, "store", None)
            raw_reader = getattr(raw_store, "raw", None)
            if callable(raw_reader):
                try:
                    raw_cfg = raw_reader()
                    if isinstance(raw_cfg, Mapping):
                        from .store import resolve_decision_wait_budget

                        parent_t = coerce_positive_timeout(raw_cfg.get("timeout_seconds"))
                        if parent_t is not None:
                            outer_timeout = max(
                                effective_timeout,
                                resolve_decision_wait_budget(
                                    raw_cfg,
                                    effective_timeout,
                                    astrbot_context=getattr(service, "astrbot_context", None),
                                    margin=0.0,
                                ),
                            )
                except Exception:
                    pass
        try:
            call_kwargs: dict[str, Any] = {
                "logical_source": str(logical_source or "external_plugin")[:64],
                "timeout_seconds": effective_timeout,
                "images": images,
                "lane": resolved_lane,
            }
            if image_resolution is not None:
                call_kwargs["image_resolution"] = image_resolution
            try:
                coro = classify_fn(state, questions, **call_kwargs)
            except TypeError:
                call_kwargs.pop("image_resolution", None)
                try:
                    coro = classify_fn(state, questions, **call_kwargs)
                except TypeError:
                    call_kwargs.pop("lane", None)
                    coro = classify_fn(state, questions, **call_kwargs)
            if outer_timeout is not None:
                result = await asyncio.wait_for(coro, timeout=outer_timeout + 0.50)
            else:
                result = await coro
        except asyncio.CancelledError:
            raise
        except asyncio.TimeoutError:
            return {"status": "failed", "reason": "laya_inference_timeout"}
        except Exception as error:
            return {"status": "failed", "reason": str(getattr(error, "code", None) or type(error).__name__)}
        if not isinstance(result, Mapping):
            return {"status": "failed", "reason": "laya_response_invalid"}
        return dict(result)

    def _prefers_native_noul(self, service: object) -> bool:
        """Return True when the active backend natively supports ``noul`` boolean questions."""
        if service is None:
            return False
        raw_cfg: Mapping[str, Any] | None = None
        raw_store = getattr(service, "store", None)
        raw_reader = getattr(raw_store, "raw", None)
        if callable(raw_reader):
            try:
                candidate = raw_reader()
                if isinstance(candidate, Mapping):
                    raw_cfg = candidate
            except Exception:
                raw_cfg = None
        if raw_cfg is None:
            status_fn = getattr(service, "status", None)
            if callable(status_fn):
                try:
                    candidate = status_fn()
                    if isinstance(candidate, Mapping):
                        raw_cfg = candidate
                except Exception:
                    raw_cfg = None
        if not isinstance(raw_cfg, Mapping):
            return False
        mode = str(raw_cfg.get("mode") or "").strip().lower()
        if mode == "gemini_decision":
            return True
        if mode == "remote":
            return str(raw_cfg.get("request_format") or "native").strip().lower() != "cloudflare"
        if mode == "astrbot":
            astrbot_ctx = getattr(service, "astrbot_context", None)
            if astrbot_ctx is not None:
                try:
                    from .store import _resolve_astrbot_provider_duck

                    pid = str(raw_cfg.get("astrbot_provider_id") or "").strip() or None
                    provider = _resolve_astrbot_provider_duck(astrbot_ctx, pid)
                    if provider is None:
                        get_all = getattr(astrbot_ctx, "get_all_decision_providers", None)
                        providers = list(get_all() or ()) if callable(get_all) else []
                        if pid:
                            for cand in providers:
                                cfg = getattr(cand, "provider_config", None)
                                cfg_id = str(cfg.get("id") or "").strip() if isinstance(cfg, Mapping) else ""
                                meta_fn = getattr(cand, "meta", None)
                                meta = meta_fn() if callable(meta_fn) else None
                                cid = cfg_id or getattr(meta, "id", None) or getattr(cand, "id", None)
                                if cid == pid:
                                    provider = cand
                                    break
                        elif providers:
                            using_fn = getattr(astrbot_ctx, "get_using_decision_provider", None)
                            provider = using_fn() if callable(using_fn) else providers[0]
                    if provider is not None:
                        p_cfg = getattr(provider, "provider_config", None)
                        p_type = str(
                            (p_cfg.get("type") if isinstance(p_cfg, Mapping) else "")
                            or getattr(provider, "provider_type", "")
                            or type(provider).__name__
                        ).strip().lower()
                        if any(tag in p_type for tag in ("gemini_decision", "system_one", "systemone")):
                            return True
                except Exception:
                    pass
        return False

    async def ask_boolean(
        self,
        question_name: str,
        instructions: str,
        state: str,
        *,
        logical_source: str = "external_plugin",
        timeout_seconds: float | None = None,
        true_criteria: str = "",
        false_criteria: str = "",
        lane: str | None = None,
    ) -> dict[str, Any]:
        """Ask one boolean decision question across any configured Laya backend.

        Never raises unhandled exceptions to external plugins. Returns:
        - ``{"status": "ok", "answer": bool, "confidence": float | None, "mode": str, "elapsed_ms": int}``
        - ``{"status": "skipped", "answer": None, "reason": str}``
        - ``{"status": "failed", "answer": None, "reason": str}``
        """
        head = str(question_name or "").strip()
        instr = str(instructions or "").strip()
        state_text = str(state or "").strip()
        if not head or not instr or not state_text:
            return {"status": "failed", "answer": None, "reason": "laya_facts_invalid"}
        started = perf_counter()
        true_desc = str(true_criteria or "").strip() or "是 / 满足该条件。"
        false_desc = str(false_criteria or "").strip() or "否 / 不满足该条件。"
        service = self._resolve_service()
        if self._prefers_native_noul(service):
            questions = {
                head: {
                    "type": "noul",
                    "instructions": instr,
                    "criteria": {
                        "true": true_desc,
                        "false": false_desc,
                    },
                }
            }
        else:
            questions = {
                head: {
                    "type": "choice",
                    "instructions": instr,
                    "criteria": {
                        "yes": true_desc,
                        "no": false_desc,
                    },
                }
            }
        result = await self.classify_questions(
            state_text,
            questions,
            logical_source=logical_source,
            timeout_seconds=timeout_seconds,
            lane=lane,
        )
        status = result.get("status")
        if status == "skipped":
            return {"status": "skipped", "answer": None, "reason": str(result.get("reason") or "laya_skipped")}
        if status != "ok":
            return {"status": "failed", "answer": None, "reason": str(result.get("reason") or "laya_failed")}
        answers = result.get("answers")
        raw_answer = answers.get(head) if isinstance(answers, Mapping) else None
        parsed_bool: bool | None = None
        confidence: float | None = None
        if isinstance(raw_answer, Mapping):
            confidence = _coerce_confidence(
                raw_answer.get("answer_confidence")
                if raw_answer.get("answer_confidence") is not None
                else raw_answer.get("confidence")
            )
            if isinstance(raw_answer.get("value"), bool):
                parsed_bool = raw_answer["value"]
            elif isinstance(raw_answer.get("choice"), str):
                norm = raw_answer["choice"].strip().lower()
                if norm in {"yes", "true", "1"}:
                    parsed_bool = True
                elif norm in {"no", "false", "0"}:
                    parsed_bool = False
                if confidence is None and isinstance(raw_answer.get("probabilities"), Mapping):
                    confidence = _coerce_confidence(raw_answer["probabilities"].get(raw_answer["choice"]))
            if parsed_bool is None:
                raw_prob = _coerce_confidence(
                    raw_answer.get("probability")
                    if raw_answer.get("probability") is not None
                    else raw_answer.get("noul")
                )
                if raw_prob is not None:
                    parsed_bool = raw_prob >= 0.5
                    if confidence is None:
                        confidence = max(raw_prob, 1.0 - raw_prob)
        if parsed_bool is None:
            return {"status": "failed", "answer": None, "reason": "laya_response_invalid"}
        elapsed_ms = result.get("elapsed_ms")
        if not isinstance(elapsed_ms, int):
            elapsed_ms = round((perf_counter() - started) * 1000)
        return {
            "status": "ok",
            "answer": parsed_bool,
            "confidence": confidence,
            "mode": str(result.get("mode") or ""),
            "elapsed_ms": elapsed_ms,
        }


def register_laya_decision_port(
    port: LayaDecisionPort,
    *,
    host_context: object | None = None,
) -> LayaDecisionPort:
    """Register the shared ``LayaDecisionPort`` globally and on AstrBot's context."""
    global _REGISTERED_PORT
    with _PORT_LOCK:
        _REGISTERED_PORT = port
    if host_context is not None:
        try:
            setattr(host_context, LAYA_DECISION_PORT_ATTR, port)
        except Exception:
            pass
    return port


def unregister_laya_decision_port(
    port: LayaDecisionPort | None = None,
    *,
    host_context: object | None = None,
) -> None:
    """Clear the shared ``LayaDecisionPort`` on plugin unload/termination."""
    global _REGISTERED_PORT
    with _PORT_LOCK:
        if port is None or _REGISTERED_PORT is port:
            _REGISTERED_PORT = None
    if host_context is not None:
        try:
            current = getattr(host_context, LAYA_DECISION_PORT_ATTR, None)
            if port is None or current is port:
                if hasattr(host_context, LAYA_DECISION_PORT_ATTR):
                    delattr(host_context, LAYA_DECISION_PORT_ATTR)
        except Exception:
            try:
                setattr(host_context, LAYA_DECISION_PORT_ATTR, None)
            except Exception:
                pass


def get_registered_laya_decision_port(host_context: object | None = None) -> LayaDecisionPort | None:
    """Resolve the active ``LayaDecisionPort`` from AstrBot context or module registry."""
    if host_context is not None:
        attached = getattr(host_context, LAYA_DECISION_PORT_ATTR, None)
        if attached is not None:
            return attached
    with _PORT_LOCK:
        return _REGISTERED_PORT


__all__ = [
    "LAYA_DECISION_PORT_ATTR",
    "LayaDecisionPort",
    "get_registered_laya_decision_port",
    "register_laya_decision_port",
    "unregister_laya_decision_port",
]
