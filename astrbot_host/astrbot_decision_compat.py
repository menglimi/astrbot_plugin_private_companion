"""Plugin-side float32 softmax compatibility bridge for AstrBot System-One DecisionProvider.

Unpatched AstrBot (v4.29.4 / v4.30.0) validates System-One ``choice`` and ``score``
probability sums with ``math.isclose(sum(probs), 1.0)`` (default ``rel_tol=1e-9``),
which rejects valid float32 softmax outputs such as ``0.999999985``.

This module NEVER monkeypatches AstrBot core classes. Callers always try AstrBot's
native ``context.decision.ask(...)`` first; only when an unpatched System-One
provider raises the exact float32 softmax validation error do we fall back to a
strictly validated tolerant (``rel_tol=1e-3, abs_tol=1e-3``) System-One HTTP call
and cache that provider's config fingerprint for the session so subsequent turns
incur zero double-request overhead.
"""

from __future__ import annotations

import asyncio
from collections import OrderedDict
from collections.abc import Mapping
import hashlib
import json
import logging
import math
import numbers
import re
import threading
from typing import Any
from urllib.parse import urlsplit

from companion_v2.decision.client import LayaClientError, coerce_positive_timeout
from companion_v2.decision.schemas import (
    PROBABILITY_TOLERANCE,
    is_finite_unit_float,
    validate_probability_distribution,
)
from companion_v2.sources.privacy import redact_secret_text

logger = logging.getLogger(__name__)

SYSTEM_ONE_PROBABILITY_REL_TOL = PROBABILITY_TOLERANCE
SYSTEM_ONE_PROBABILITY_ABS_TOL = PROBABILITY_TOLERANCE
_MAX_RESPONSE_BYTES = 1024 * 1024
_STREAM_CHUNK_BYTES = 65536
_MIN_CALLER_TIMEOUT_SECONDS = 0.1
_MAX_COMPAT_CACHE_ENTRIES = 64

_SYSTEM_ONE_ERROR_PREFIX = "system one endpoint returned an invalid "
_SYSTEM_ONE_PROVIDER_TYPES = frozenset({"system_one_decision", "systemone", "system_one"})

_COMPAT_CACHE_LOCK = threading.Lock()
_COMPAT_FINGERPRINTS: OrderedDict[tuple[Any, ...], bool] = OrderedDict()


def _redact_error_text(text: str) -> str:
    return redact_secret_text(text, placeholder="<hidden>", redact_urls=True)[:400]


_PROB_EDGE_TOL = 1e-9


def _is_finite_unit_number(value: Any) -> bool:
    return is_finite_unit_float(value) is not None


def _clamp_unit_float(value: Any) -> float:
    return min(1.0, max(0.0, float(value)))


def _provider_id_of(inst: object) -> str:
    if inst is None:
        return ""
    meta_fn = getattr(inst, "meta", None)
    if callable(meta_fn):
        try:
            meta = meta_fn()
            ident = getattr(meta, "id", "")
            if isinstance(ident, str) and ident.strip():
                return ident.strip()
        except Exception:
            pass
    for attr in ("id", "provider_id"):
        val = getattr(inst, attr, None)
        if isinstance(val, str) and val.strip():
            return val.strip()
    cfg = getattr(inst, "provider_config", None)
    if isinstance(cfg, Mapping):
        ident = cfg.get("id")
        if isinstance(ident, str) and ident.strip():
            return ident.strip()
    return ""


def resolve_astrbot_decision_provider(context: object, provider_id: str | None = None) -> object | None:
    """Resolve the active AstrBot DecisionProvider instance without triggering Core warnings."""
    if context is None:
        return None
    pm = getattr(context, "provider_manager", None)
    if pm is None:
        return None
    wanted = str(provider_id or "").strip()
    try:
        insts = list(getattr(pm, "decision_provider_insts", None) or ())
    except Exception:
        insts = []
    if wanted:
        for inst in insts:
            if _provider_id_of(inst) == wanted:
                return inst
        curr = getattr(pm, "curr_decision_provider_inst", None)
        if curr is not None and _provider_id_of(curr) == wanted:
            return curr
        return None
    curr = getattr(pm, "curr_decision_provider_inst", None)
    if curr is not None:
        return curr
    curr_id = str(getattr(pm, "curr_decision_provider_id", "") or "").strip()
    if curr_id:
        for inst in insts:
            if _provider_id_of(inst) == curr_id:
                return inst
    return insts[0] if insts else None


def _normalize_system_one_base_url(raw_url: str) -> str:
    raw = str(raw_url or "").strip()
    if not raw:
        return ""
    exact_endpoint = raw.endswith("/")
    base_url = raw.rstrip("/")
    if not base_url:
        return ""
    try:
        parsed = urlsplit(base_url)
    except ValueError:
        return ""
    if parsed.scheme.lower() not in {"http", "https"} or not parsed.netloc:
        return ""
    if exact_endpoint or base_url.endswith("/systemone"):
        return base_url
    return f"{base_url}/systemone"


def _extract_provider_connection(provider: object) -> dict[str, Any]:
    """Read live connection configuration from an AstrBot SystemOneDecisionProvider."""
    cfg_raw = getattr(provider, "provider_config", None)
    cfg = cfg_raw if isinstance(cfg_raw, Mapping) else {}

    cfg_api_base = str(cfg.get("api_base") or "").strip()
    attr_base_url = str(getattr(provider, "base_url", "") or "").strip()
    if cfg_api_base:
        base_url = _normalize_system_one_base_url(cfg_api_base)
    elif attr_base_url:
        base_url = _normalize_system_one_base_url(attr_base_url)
    else:
        base_url = ""

    cfg_model = str(cfg.get("model") or "").strip()
    attr_model = str(getattr(provider, "model", "") or getattr(provider, "model_name", "") or "").strip()
    model = cfg_model or attr_model or "jev-latest"

    cfg_key = cfg.get("key")
    if not isinstance(cfg_key, str) or not cfg_key:
        cfg_key = cfg.get("api_key")
    attr_key = getattr(provider, "api_key", "")
    if isinstance(cfg_key, str) and cfg_key:
        api_key = cfg_key
    elif isinstance(attr_key, str) and attr_key:
        api_key = attr_key
    else:
        api_key = ""

    cfg_proxy = cfg.get("proxy")
    if isinstance(cfg_proxy, str):
        proxy = cfg_proxy.strip() or None
    else:
        attr_proxy = getattr(provider, "proxy", None)
        proxy = attr_proxy.strip() if isinstance(attr_proxy, str) and attr_proxy.strip() else None

    raw_timeout = cfg.get("timeout", getattr(provider, "timeout", 2.0))
    try:
        timeout = float(raw_timeout)
        if not math.isfinite(timeout) or timeout <= 0:
            timeout = 2.0
    except (TypeError, ValueError):
        timeout = 2.0

    raw_total_timeout = cfg.get("total_timeout", getattr(provider, "total_timeout", 5.0))
    try:
        total_timeout = float(raw_total_timeout)
        if not math.isfinite(total_timeout) or total_timeout <= 0:
            total_timeout = 5.0
    except (TypeError, ValueError):
        total_timeout = 5.0

    headers: dict[str, str] = {}
    req_headers = getattr(provider, "request_headers", None)
    if isinstance(req_headers, Mapping):
        for k, v in req_headers.items():
            if isinstance(k, str) and isinstance(v, str) and k.strip():
                headers[k.strip()] = v
    custom_headers = cfg.get("custom_headers")
    if isinstance(custom_headers, Mapping):
        for k, v in custom_headers.items():
            if isinstance(k, str) and isinstance(v, str) and k.strip():
                headers[k.strip()] = v
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    return {
        "provider_id": _provider_id_of(provider),
        "provider_type": str(cfg.get("type") or cfg.get("provider") or "").strip().lower(),
        "base_url": base_url,
        "attr_base_url": attr_base_url,
        "model": model,
        "attr_model": attr_model,
        "api_key": api_key,
        "attr_api_key": attr_key if isinstance(attr_key, str) else "",
        "proxy": proxy,
        "attr_proxy": getattr(provider, "proxy", None),
        "timeout": timeout,
        "total_timeout": total_timeout,
        "headers": headers,
    }


def is_system_one_decision_provider(provider: object) -> bool:
    """Return True when ``provider`` is an AstrBot System-One DecisionProvider."""
    if provider is None:
        return False
    conn = _extract_provider_connection(provider)
    if not conn["base_url"]:
        return False
    ptype = conn["provider_type"]
    if ptype:
        return ptype in _SYSTEM_ONE_PROVIDER_TYPES
    cls_name = type(provider).__name__
    mod_name = getattr(type(provider), "__module__", "") or ""
    return cls_name == "SystemOneDecisionProvider" or "system_one_decision" in mod_name


def system_one_provider_fingerprint(
    provider: object,
    provider_id: str = "",
    *,
    decision_service: object | None = None,
) -> tuple[Any, ...]:
    """Compute a secret-free session fingerprint that changes on any provider/config update."""
    conn = _extract_provider_connection(provider)
    key_digest = hashlib.sha256(conn["api_key"].encode("utf-8")).hexdigest()[:16] if conn["api_key"] else ""
    attr_key_digest = (
        hashlib.sha256(conn["attr_api_key"].encode("utf-8")).hexdigest()[:16] if conn["attr_api_key"] else ""
    )
    non_auth_headers = tuple(
        sorted(
            (k.lower(), v)
            for k, v in conn["headers"].items()
            if k.lower() != "authorization"
        )
    )
    return (
        id(decision_service) if decision_service is not None else 0,
        id(provider),
        str(provider_id or conn["provider_id"]),
        conn["provider_type"],
        conn["base_url"],
        conn["attr_base_url"],
        conn["model"],
        conn["attr_model"],
        key_digest,
        attr_key_digest,
        conn["proxy"],
        conn["attr_proxy"],
        conn["timeout"],
        conn["total_timeout"],
        non_auth_headers,
    )


def is_system_one_compat_cached(
    provider: object,
    provider_id: str = "",
    *,
    decision_service: object | None = None,
) -> bool:
    """Return True if this exact provider instance + config fingerprint already triggered compat mode."""
    if not is_system_one_decision_provider(provider):
        return False
    fp = system_one_provider_fingerprint(provider, provider_id, decision_service=decision_service)
    with _COMPAT_CACHE_LOCK:
        if fp in _COMPAT_FINGERPRINTS:
            _COMPAT_FINGERPRINTS.move_to_end(fp)
            return True
    return False


def mark_system_one_compat_cached(
    provider: object,
    provider_id: str = "",
    *,
    decision_service: object | None = None,
) -> None:
    """Remember compat mode for this provider instance + config fingerprint."""
    if not is_system_one_decision_provider(provider):
        return
    fp = system_one_provider_fingerprint(provider, provider_id, decision_service=decision_service)
    with _COMPAT_CACHE_LOCK:
        _COMPAT_FINGERPRINTS[fp] = True
        _COMPAT_FINGERPRINTS.move_to_end(fp)
        while len(_COMPAT_FINGERPRINTS) > _MAX_COMPAT_CACHE_ENTRIES:
            _COMPAT_FINGERPRINTS.popitem(last=False)


def clear_system_one_compat_cache() -> None:
    """Clear all cached compat fingerprints (e.g. plugin shutdown or test isolation)."""
    with _COMPAT_CACHE_LOCK:
        _COMPAT_FINGERPRINTS.clear()


def _extract_embedded_json_answer(message: str) -> tuple[dict[str, Any] | None, bool]:
    """Extract the JSON summary appended by SystemOneDecisionProvider, returning ``(doc, truncated)``."""
    brace_idx = message.find("{")
    if brace_idx < 0:
        return None, False
    candidate = message[brace_idx:].strip()
    if candidate.endswith("..."):
        return None, True
    try:
        parsed = json.loads(candidate)
    except (TypeError, ValueError):
        return None, False
    return (parsed if isinstance(parsed, dict) else None), False


def is_float32_softmax_validation_error(
    error: BaseException,
    provider: object | None = None,
    *,
    rel_tol: float = SYSTEM_ONE_PROBABILITY_REL_TOL,
    abs_tol: float = SYSTEM_ONE_PROBABILITY_ABS_TOL,
) -> bool:
    """Return True only when ``error`` matches AstrBot's strict System-One float32 softmax rejection."""
    message = str(error or "")
    lowered = message.lower()
    if _SYSTEM_ONE_ERROR_PREFIX not in lowered:
        return False
    is_choice_err = "invalid choice answer" in lowered
    is_score_err = "invalid score answer" in lowered
    if not (is_choice_err or is_score_err):
        return False

    embedded, truncated = _extract_embedded_json_answer(message)
    if embedded is None:
        # When AstrBot truncated a large answer JSON at 500 chars, allow a single
        # tolerant re-check only for a confirmed System-One provider when probabilities
        # were present in the response; the tolerant validator still strictly rejects
        # genuinely malformed responses.
        return bool(truncated and '"probabilities"' in message and is_system_one_decision_provider(provider))

    probs = embedded.get("probabilities")
    confidence = embedded.get("confidence")
    if not isinstance(probs, Mapping) or not probs:
        return False
    if not _is_finite_unit_number(confidence):
        return False
    if not all(_is_finite_unit_number(v) for v in probs.values()):
        return False
    prob_values = [float(v) for v in probs.values()]
    total = sum(prob_values)
    if not math.isclose(total, 1.0, rel_tol=rel_tol, abs_tol=abs_tol):
        return False
    if is_choice_err:
        choice = embedded.get("choice")
        if not isinstance(choice, str) or choice not in probs:
            return False
        if not math.isclose(float(probs[choice]), max(prob_values), rel_tol=rel_tol, abs_tol=abs_tol):
            return False
    return True


def validate_system_one_answers(
    body: Any,
    questions: Mapping[str, Any],
    *,
    rel_tol: float = SYSTEM_ONE_PROBABILITY_REL_TOL,
    abs_tol: float = SYSTEM_ONE_PROBABILITY_ABS_TOL,
    allow_partial: bool = False,
) -> dict[str, Any]:
    """Validate a System-One JSON response with float32-safe probability tolerance."""
    raw_answers = body.get("answers") if isinstance(body, Mapping) else None
    if not isinstance(raw_answers, Mapping):
        raise LayaClientError("laya_response_invalid", "AstrBot System-One 判断返回缺少 answers 对象")

    answers: dict[str, Any] = {}
    first_error: LayaClientError | None = None
    for head, spec in questions.items():
        raw_answer = raw_answers.get(head)
        if not isinstance(raw_answer, Mapping):
            err = LayaClientError(
                "laya_astrbot_provider_error",
                f"AstrBot System-One 判断缺少问题 {head} 的答案",
            )
            if allow_partial:
                first_error = first_error or err
                continue
            raise err
        qtype = spec.get("type") if isinstance(spec, Mapping) else getattr(spec, "type", "choice")
        if qtype == "choice":
            criteria = spec.get("criteria") if isinstance(spec, Mapping) else getattr(spec, "criteria", None)
            if not isinstance(criteria, Mapping) or len(criteria) < 2:
                raise LayaClientError("laya_contract_invalid", f"判断问题选项无效：{head}")
            choice = raw_answer.get("choice")
            probs = raw_answer.get("probabilities")
            confidence = raw_answer.get("confidence")
            if (
                not isinstance(choice, str)
                or choice not in criteria
                or not _is_finite_unit_number(confidence)
            ):
                err = LayaClientError(
                    "laya_astrbot_provider_error",
                    f"AstrBot System-One 判断返回了非法选项概率（{head}）",
                )
                if allow_partial:
                    first_error = first_error or err
                    continue
                raise err
            try:
                prob_map = validate_probability_distribution(
                    probs,
                    head=str(head),
                    allowed_choices=criteria.keys(),
                    choice=choice,
                    require_nonempty=True,
                    require_exact_keys=True,
                    check_choice_is_argmax=True,
                    rel_tol=rel_tol,
                    abs_tol=abs_tol,
                    error_code="laya_astrbot_provider_error",
                )
            except LayaClientError as err:
                if allow_partial:
                    first_error = first_error or err
                    continue
                raise
            answers[str(head)] = {
                "type": "choice",
                "choice": choice,
                "probabilities": prob_map,
                "answer_confidence": prob_map[choice],
                "confidence": _clamp_unit_float(confidence),
            }
        elif qtype == "score":
            criteria = spec.get("criteria") if isinstance(spec, Mapping) else getattr(spec, "criteria", None)
            if not isinstance(criteria, list) or not (2 <= len(criteria) <= 10):
                raise LayaClientError("laya_contract_invalid", f"判断评分问题无效：{head}")
            score = raw_answer.get("score")
            probs = raw_answer.get("probabilities")
            confidence = raw_answer.get("confidence")
            legend = raw_answer.get("legend")
            expected_legend = {str(idx): level for idx, level in enumerate(criteria)}
            valid_score = (
                isinstance(score, numbers.Real)
                and not isinstance(score, bool)
                and math.isfinite(float(score))
                and -_PROB_EDGE_TOL <= float(score) <= len(criteria) - 1 + _PROB_EDGE_TOL
            )
            if (
                not valid_score
                or not isinstance(legend, Mapping)
                or dict(legend) != expected_legend
                or not _is_finite_unit_number(confidence)
            ):
                err = LayaClientError(
                    "laya_astrbot_provider_error",
                    f"AstrBot System-One 判断返回了非法评分概率（{head}）",
                )
                if allow_partial:
                    first_error = first_error or err
                    continue
                raise err
            try:
                prob_map = validate_probability_distribution(
                    probs,
                    head=str(head),
                    allowed_choices=expected_legend.keys(),
                    require_nonempty=True,
                    require_exact_keys=True,
                    rel_tol=rel_tol,
                    abs_tol=abs_tol,
                    error_code="laya_astrbot_provider_error",
                )
            except LayaClientError as err:
                if allow_partial:
                    first_error = first_error or err
                    continue
                raise
            answers[str(head)] = {
                "type": "score",
                "score": float(score),
                "probabilities": prob_map,
                "confidence": _clamp_unit_float(confidence),
                "legend": dict(legend),
            }
        elif qtype in {"noul", "boolean"}:
            raw_prob = raw_answer.get("noul")
            if raw_prob is None:
                raw_prob = raw_answer.get("probability")
            if raw_prob is None:
                raw_prob = raw_answer.get("value")
            if raw_prob is None:
                probs = raw_answer.get("probabilities")
                if isinstance(probs, Mapping) and "true" in probs:
                    raw_prob = probs.get("true")
            if not _is_finite_unit_number(raw_prob):
                err = LayaClientError(
                    "laya_astrbot_provider_error",
                    f"AstrBot System-One 判断返回了非法布尔概率（{head}）",
                )
                if allow_partial:
                    first_error = first_error or err
                    continue
                raise err
            prob = _clamp_unit_float(raw_prob)
            answers[str(head)] = {
                "type": "noul",
                "noul": prob,
                "probability": prob,
                "value": prob >= 0.5,
                "probabilities": {"true": prob, "false": _clamp_unit_float(1.0 - prob)},
                "confidence": max(prob, _clamp_unit_float(1.0 - prob)),
            }
        else:
            raise LayaClientError("laya_contract_invalid", f"不支持的判断问题类型：{head}")
    if allow_partial and questions and not answers:
        raise first_error or LayaClientError("laya_astrbot_provider_error", "AstrBot System-One 判断未返回任何有效答案")
    return {"answers": answers}


def _build_system_one_payload(
    model: str,
    state: Any,
    questions: Mapping[str, Any],
    *,
    image: str | None = None,
) -> dict[str, Any]:
    if image and len(questions) != 1:
        raise LayaClientError("laya_contract_invalid", "System-One 图片判断请求只能包含一个问题")
    payload_questions: dict[str, dict[str, Any]] = {}
    for head, spec in questions.items():
        if not isinstance(spec, Mapping):
            raise LayaClientError("laya_contract_invalid", f"不支持的判断问题类型：{head}")
        qtype = str(spec.get("type") or "choice").strip().lower()
        instructions = str(spec.get("instructions") or "").strip()
        if not instructions:
            raise LayaClientError("laya_contract_invalid", f"判断问题说明为空：{head}")
        if qtype == "choice":
            criteria = spec.get("criteria")
            if not isinstance(criteria, Mapping) or len(criteria) < 2:
                raise LayaClientError("laya_contract_invalid", f"判断问题选项无效：{head}")
            payload_questions[str(head)] = {
                "type": "choice",
                "instructions": instructions,
                "criteria": {str(k): str(v) for k, v in criteria.items()},
            }
        elif qtype in {"noul", "boolean"}:
            entry: dict[str, Any] = {
                "type": "noul",
                "instructions": instructions,
            }
            criteria = spec.get("criteria")
            if isinstance(criteria, Mapping) and criteria:
                allowed_noul_keys = {"true", "false", "true_description", "false_description"}
                if any(str(k) not in allowed_noul_keys for k in criteria):
                    raise LayaClientError("laya_contract_invalid", f"noul 问题 criteria 仅支持 true/false：{head}")
                normalized_noul: dict[str, str] = {}
                true_val = criteria.get("true") if criteria.get("true") is not None else criteria.get("true_description")
                false_val = criteria.get("false") if criteria.get("false") is not None else criteria.get("false_description")
                if true_val is not None and str(true_val).strip():
                    normalized_noul["true"] = str(true_val).strip()
                if false_val is not None and str(false_val).strip():
                    normalized_noul["false"] = str(false_val).strip()
                if normalized_noul:
                    entry["criteria"] = normalized_noul
            payload_questions[str(head)] = entry
        elif qtype == "score":
            criteria = spec.get("criteria")
            if (
                not isinstance(criteria, (list, tuple))
                or not (2 <= len(criteria) <= 255)
                or not all(isinstance(level, str) and level.strip() for level in criteria)
            ):
                raise LayaClientError("laya_contract_invalid", f"判断评分问题无效：{head}")
            payload_questions[str(head)] = {
                "type": "score",
                "instructions": instructions,
                "criteria": [str(level).strip() for level in criteria],
            }
        else:
            raise LayaClientError("laya_contract_invalid", f"不支持的判断问题类型：{head}")
    payload: dict[str, Any] = {
        "model": model,
        "state": {} if state is None else state,
        "questions": payload_questions,
    }
    if image:
        payload["image"] = image
    return payload


def _can_reuse_provider_client(provider: object, conn: dict[str, Any]) -> bool:
    client = getattr(provider, "client", None)
    if client is None or not callable(getattr(client, "post", None)):
        return False
    if getattr(client, "is_closed", False):
        return False
    # Only reuse provider.client when live provider_config still matches the
    # attributes initialized on the provider; otherwise construct a fresh client
    # so updated api_base/key/proxy take effect immediately.
    if conn["attr_base_url"] and conn["attr_base_url"] != conn["base_url"]:
        return False
    if conn["attr_api_key"] != conn["api_key"]:
        return False
    if conn["attr_proxy"] != conn["proxy"]:
        return False
    client_headers = getattr(client, "headers", None)
    if client_headers is not None:
        for k, v in conn["headers"].items():
            if client_headers.get(k) != v:
                return False
    return True


async def _read_bounded_httpx_json(response: Any) -> Any:
    """Read an httpx response body with a strict 1 MiB streaming cap."""
    raw_len = ""
    headers = getattr(response, "headers", None)
    if headers is not None and hasattr(headers, "get"):
        raw_len = str(headers.get("content-length") or "").strip()
    if raw_len.isdigit() and int(raw_len) > _MAX_RESPONSE_BYTES:
        raise LayaClientError("laya_response_too_large", "AstrBot System-One 判断响应超过 1 MiB")
    aiter_bytes = getattr(response, "aiter_bytes", None)
    if callable(aiter_bytes):
        buf = bytearray()
        async for chunk in aiter_bytes(chunk_size=_STREAM_CHUNK_BYTES):
            if not chunk:
                continue
            if len(buf) + len(chunk) > _MAX_RESPONSE_BYTES:
                raise LayaClientError("laya_response_too_large", "AstrBot System-One 判断响应超过 1 MiB")
            buf.extend(chunk)
        return json.loads(bytes(buf).decode("utf-8"))
    content = getattr(response, "content", b"")
    if len(content) > _MAX_RESPONSE_BYTES:
        raise LayaClientError("laya_response_too_large", "AstrBot System-One 判断响应超过 1 MiB")
    return response.json()


async def _read_bounded_error_detail(response: Any, max_bytes: int = 4096) -> str:
    """Read at most ``max_bytes`` of an HTTP error body for redacted diagnostics."""
    aiter_bytes = getattr(response, "aiter_bytes", None)
    if callable(aiter_bytes):
        buf = bytearray()
        try:
            async for chunk in aiter_bytes(chunk_size=1024):
                if not chunk:
                    continue
                need = max_bytes - len(buf)
                if need <= 0:
                    break
                buf.extend(chunk[:need])
                if len(buf) >= max_bytes:
                    break
            raw_text = bytes(buf).decode("utf-8", errors="replace")
            if raw_text.strip():
                return _redact_error_text(" ".join(raw_text.strip().split())[:240])
            return ""
        except Exception:
            return ""
    try:
        raw_text = response.text
        if isinstance(raw_text, str) and raw_text.strip():
            return _redact_error_text(" ".join(raw_text.strip().split())[:240])
    except Exception:
        pass
    return ""


async def _raise_if_http_error(response: Any) -> None:
    status = int(getattr(response, "status_code", 200))
    if status < 400:
        return
    detail = await _read_bounded_error_detail(response)
    code = "laya_auth_failed" if status in {401, 403} else "laya_http_error"
    raise LayaClientError(
        code,
        f"AstrBot 判断提供商返回 HTTP {status}" + (f"：{detail}" if detail else ""),
        http_status=status,
    )


async def ask_system_one_tolerant(
    provider: object,
    questions: Mapping[str, Any],
    state: Any,
    *,
    image: str | None = None,
    timeout_seconds: float | None = None,
    allow_partial: bool = False,
) -> dict[str, Any]:
    """Send one System-One request using ``provider``'s own config and validate with 1e-3 tolerance."""
    conn = _extract_provider_connection(provider)
    base_url = conn["base_url"]
    if not base_url:
        raise LayaClientError(
            "laya_astrbot_provider_unavailable",
            "AstrBot System-One 判断提供商缺少有效的 api_base 配置",
        )
    payload = _build_system_one_payload(conn["model"], state, questions, image=image)
    explicit_timeout = coerce_positive_timeout(timeout_seconds)
    if explicit_timeout is not None:
        effective_total_timeout = max(_MIN_CALLER_TIMEOUT_SECONDS, explicit_timeout)
        attempt_timeout = effective_total_timeout
    else:
        effective_total_timeout = conn["total_timeout"]
        attempt_timeout = min(conn["timeout"], effective_total_timeout) if conn["timeout"] > 0 else effective_total_timeout

    import httpx

    async def _send_with_client(client: Any, *, pass_timeout: bool) -> Any:
        stream_fn = getattr(client, "stream", None)
        if callable(stream_fn):
            kwargs = {"json": payload}
            if pass_timeout:
                kwargs["timeout"] = attempt_timeout
            async with stream_fn("POST", base_url, **kwargs) as response:
                await _raise_if_http_error(response)
                return await _read_bounded_httpx_json(response)
        kwargs = {"json": payload}
        if pass_timeout:
            kwargs["timeout"] = attempt_timeout
        response = await client.post(base_url, **kwargs)
        await _raise_if_http_error(response)
        return await _read_bounded_httpx_json(response)

    async def _post_once() -> Any:
        if _can_reuse_provider_client(provider, conn):
            return await _send_with_client(provider.client, pass_timeout=True)
        client_kwargs: dict[str, Any] = {
            "timeout": attempt_timeout,
            "headers": conn["headers"],
            "trust_env": False,
        }
        if conn["proxy"]:
            client_kwargs["proxy"] = conn["proxy"]
        async with httpx.AsyncClient(**client_kwargs) as temp_client:
            return await _send_with_client(temp_client, pass_timeout=False)

    semaphore = getattr(provider, "request_semaphore", None)

    async def _guarded_post() -> Any:
        if isinstance(semaphore, asyncio.Semaphore):
            async with semaphore:
                return await _post_once()
        return await _post_once()

    try:
        body = await asyncio.wait_for(_guarded_post(), timeout=effective_total_timeout)
    except LayaClientError:
        raise
    except (asyncio.TimeoutError, httpx.TimeoutException) as error:
        raise LayaClientError(
            "laya_inference_timeout",
            "AstrBot 判断提供商调用超时，本轮继续普通回复流程",
        ) from error
    except httpx.HTTPStatusError as error:
        status = int(error.response.status_code)
        detail = ""
        try:
            raw_text = error.response.text
            if isinstance(raw_text, str) and raw_text.strip():
                detail = _redact_error_text(" ".join(raw_text.strip().split())[:240])
        except Exception:
            detail = ""
        code = "laya_auth_failed" if status in {401, 403} else "laya_http_error"
        raise LayaClientError(
            code,
            f"AstrBot 判断提供商返回 HTTP {status}" + (f"：{detail}" if detail else ""),
            http_status=status,
        ) from error
    except httpx.RequestError as error:
        raise LayaClientError(
            "laya_transport_failed",
            f"AstrBot 判断提供商连接失败：{_redact_error_text(str(error)) or type(error).__name__}",
        ) from error
    except (json.JSONDecodeError, UnicodeDecodeError, ValueError) as error:
        raise LayaClientError(
            "laya_response_invalid",
            "AstrBot 判断提供商返回内容不是有效 JSON",
        ) from error

    return validate_system_one_answers(body, questions, allow_partial=allow_partial)
