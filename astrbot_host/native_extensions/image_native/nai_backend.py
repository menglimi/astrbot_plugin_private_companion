"""Bridge the installed NAI plugin into the bundled image owner's routes."""

from __future__ import annotations

import asyncio
import logging
import re
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Mapping

from .owner import checked
from .types import BackendResult, NativeImageError, inspect_image, normalize_characters

logger = logging.getLogger(__name__)
PLUGIN_NAME = "astrbot_plugin_nai_image"
_NAI_HTTP_STATUS_RE = re.compile(r"\bHTTP\s+(\d{3})\b|\bhttp_(\d{3})\b", re.IGNORECASE)
_NAI_SECRET_RE = re.compile(
    r"(?:Bearer\s+[A-Za-z0-9._~+/=-]{6,}|(?:sk|pk|pst|key|token)[_-][A-Za-z0-9._-]{8,}|https?://\S+)",
    re.IGNORECASE,
)
_NAI_NOTE_PREFIXES = ("🚫", "❌", "⏱", "📭", "🖼", "💥", "🔥", "⚠️", "❓", "NAI ", "提示词为空", "图片已生成但保存失败")
_MAYBE_BILLED_MARKERS = ("可能计费", "可能已计费", "可能已扣费")
_UPSTREAM_POLICY_REASONS = frozenset({
    "http_402",
    "policy_blocked",
    "quota_exceeded",
    "insufficient_balance",
    "anlas_disabled",
    "billing_restricted",
})
_UPSTREAM_POLICY_MARKERS = (
    "anlas",
    "禁止消耗",
    "收费参考图",
    "余额不足",
    "点数不足",
    "额度不足",
    "insufficient balance",
    "payment required",
    "quota exceeded",
    "insufficient credit",
)
_SUBJECT_MODES = frozenset(("character", "scene_only", "edit_preserve"))
_NAI_EDIT_ROLE_PRIORITY = {
    "edit_source": 0,
    "identity": 1,
    "continuity": 2,
    "outfit": 3,
    "pose": 4,
    "scene": 5,
    "style": 6,
    "background": 7,
}


class NAIImageBackend:
    def __init__(self, context, directory):
        self.context = context
        self.directory = Path(directory)
        self.config = {"id": "nai"}

    def _metadata(self):
        getter = getattr(self.context, "get_registered_star", None)
        return getter(PLUGIN_NAME) if callable(getter) else None

    def _api(self):
        metadata = self._metadata()
        if metadata is None or getattr(metadata, "activated", True) is not True:
            return None
        api = getattr(getattr(metadata, "star_cls", None), "extension_api", None)
        if not all(callable(getattr(api, name, None)) for name in
                   ("status", "capability_status", "generate_for_companion")):
            return None
        return api

    def status(self):
        """Return connection state and defaults without copying plugin credentials."""
        result = {"installed": False, "available": False, "reason": "nai_plugin_unavailable",
                  "call_mode": "", "api_profile": "", "default_model": "",
                  "default_style": "", "default_size": "", "prompt_format": "",
                  "artist_slot_name": "", "reference_mode": "",
                  "characters_supported": False, "supports_multi_char": False, "operations": []}
        try:
            metadata = self._metadata()
            if metadata is None:
                return result
            result["installed"] = True
            if getattr(metadata, "activated", True) is not True:
                result["reason"] = "nai_plugin_disabled"
                return result
            api = self._api()
            if api is None:
                result["reason"] = "nai_plugin_incompatible"
                return result
            status = api.status()
            capability = api.capability_status(self)
            available = capability.get("available") is True
            call_mode = str(status.get("call_mode", "direct"))
            declared = capability.get("operations", status.get("operations"))
            if isinstance(declared, (list, tuple)):
                declared_set = set(declared)
                operations = [operation for operation in ("generate", "edit", "mask_edit")
                              if available and operation in declared_set]
                if available and "mask_edit" not in operations and "infill" in declared_set:
                    operations.append("mask_edit")
            else:
                # Older NAI APIs do not declare operations. Both transports can
                # carry references; model-specific validation remains in NAI.
                operations = ["generate"] if available else []
                if (available and call_mode in ("openai", "novelai")
                        and status.get("reference_supported") is True):
                    operations.append("edit")
            supports_multi_char = bool(
                available
                and "generate" in operations
                and (
                    capability.get("supports_multi_char") is True
                    or capability.get("characters_supported") is True
                    or status.get("supports_multi_char") is True
                    or status.get("characters_supported") is True
                )
            )
            result.update(available=available, reason=str(capability.get("reason", ""))[:80],
                          call_mode=call_mode,
                          api_profile=str(status.get("api_profile", ""))[:40],
                          default_model=str(status.get("default_model", ""))[:160],
                          default_style=str(status.get("default_style", ""))[:80],
                          default_size=str(status.get("default_size", ""))[:80],
                          prompt_format=("nai" if "nai" in str(status.get("prompt_format", "")).casefold()
                                         else "natural" if status.get("prompt_format") else ""),
                          artist_slot_name=str(status.get("artist_slot_name", ""))[:80],
                          reference_mode=str(status.get("reference_mode", ""))[:40],
                          characters_supported=supports_multi_char,
                          supports_multi_char=supports_multi_char,
                          operations=operations)
        except Exception:
            result.update(available=False, reason="nai_status_unavailable",
                          characters_supported=False, supports_multi_char=False, operations=[])
        return result

    @property
    def operations(self):
        return tuple(self.status()["operations"])

    async def execute(self, invocation, references, before_dispatch):
        if invocation.model_call is not None:
            return await invocation.model_call("nai", invocation.operation,
                lambda dispatch: self._execute(invocation, references, dispatch), before_dispatch)
        return await self._execute(invocation, references, before_dispatch)

    @staticmethod
    def _select_edit_references(operation, references):
        """NAI edit carries one core reference; prioritize edit_source/identity when trimming."""
        if operation != "edit" or len(references) <= 1:
            return tuple(references), None
        kept = min(
            references,
            key=lambda ref: _NAI_EDIT_ROLE_PRIORITY.get(getattr(ref, "role", ""), 99),
        )
        dropped_roles = [getattr(ref, "role", "") for ref in references if ref is not kept]
        logger.info(
            "[CompanionV2][nai] edit reference limit trimmed references provided=%d kept=1 kept_role=%s dropped_roles=%s",
            len(references),
            getattr(kept, "role", ""),
            dropped_roles,
        )
        return (kept,), {
            "provided": len(references),
            "kept": 1,
            "kept_role": getattr(kept, "role", ""),
        }

    async def _execute(self, invocation, references, before_dispatch):
        api = self._api()
        status = self.status()
        if api is None or invocation.operation not in status["operations"]:
            raise NativeImageError("nai_plugin_unavailable", unconfirmed=False)
        if invocation.parameters.keys() - {"width", "height", "aspect_ratio", "denoising_strength", "characters"}:
            raise NativeImageError("unsupported_image_parameter", unconfirmed=False)
        if "characters" in invocation.parameters and invocation.operation != "generate":
            raise NativeImageError("unsupported_image_parameter", unconfirmed=False)
        effective_references, trimmed_info = self._select_edit_references(invocation.operation, references)
        dropped_roles = (
            tuple(
                getattr(ref, "role", "")
                for ref in references
                if not any(ref is kept for kept in effective_references)
            )
            if trimmed_info is not None else ()
        )
        prepared = invocation.envelope.get("nai_prompt") or {}
        prompt = self._sanitize_nai_prompt(prepared.get("positive", invocation.prompt))
        negative = prepared.get("negative", invocation.negative_prompt)
        negative_mode = prepared.get("negative_mode")
        if negative_mode not in ("merge", "replace"):
            negative_mode = "merge" if "negative_mode" not in prepared and not negative else "replace"
        if trimmed_info is not None or (
            invocation.operation == "edit" and len(effective_references) == 1
        ):
            prompt, negative, adapted = self._adapt_single_reference_prompt(
                prompt,
                negative,
                references_trimmed=trimmed_info is not None,
            )
            if adapted:
                logger.info(
                    "[CompanionV2][nai] adapted multi-reference prompt for single-reference dispatch "
                    "trimmed=%s kept_role=%s dropped_roles=%s",
                    trimmed_info is not None,
                    trimmed_info.get("kept_role", "") if isinstance(trimmed_info, dict) else "",
                    list(dropped_roles),
                )
        roles = [reference.role for reference in effective_references]
        image_intent = invocation.envelope.get("image_intent")
        if not isinstance(image_intent, dict):
            image_intent = {}
        arguments = invocation.envelope.get("arguments")
        raw_subject_mode = image_intent.get("subject_mode")
        if not raw_subject_mode and isinstance(arguments, dict):
            raw_subject_mode = arguments.get("subject_mode")
        if isinstance(raw_subject_mode, str) and raw_subject_mode in _SUBJECT_MODES:
            subject_mode = raw_subject_mode
        elif invocation.operation in {"edit", "mask_edit"} and "identity" not in roles and "character" not in roles:
            subject_mode = "edit_preserve"
        else:
            subject_mode = "character"
        preserve_source_style = image_intent.get("preserve_source_style")
        if type(preserve_source_style) is not bool:
            preserve_source_style = subject_mode == "edit_preserve"
        allow_fallback_references = image_intent.get("allow_fallback_references")
        if type(allow_fallback_references) is not bool:
            allow_fallback_references = subject_mode == "character"
        characters_payload = []
        raw_characters = invocation.parameters.get("characters")
        if raw_characters is None and invocation.operation == "generate" and isinstance(arguments, Mapping):
            raw_characters = arguments.get("characters")
        if raw_characters is not None:
            normalized_characters = normalize_characters(raw_characters, allow_tuple=True)
            if normalized_characters:
                if not status["characters_supported"]:
                    raise NativeImageError("unsupported_image_characters", unconfirmed=False)
                for entry in normalized_characters:
                    clean_cap = self._sanitize_nai_prompt(entry["prompt"])
                    clean_cap = clean_cap.strip() if isinstance(clean_cap, str) else ""
                    if not clean_cap:
                        raise NativeImageError("invalid_image_characters", unconfirmed=False)
                    characters_payload.append({
                        "prompt": clean_cap,
                        "x": entry["x"],
                        "y": entry["y"],
                    })
        request = {"prompt_text": prompt, "negative": negative,
                   "negative_mode": negative_mode,
                   "workflow_kind": invocation.operation,
                   "session_key": invocation.scope_key, "reference_roles": roles,
                   "character_source": "companion",
                   "subject_mode": subject_mode,
                   "preserve_source_style": preserve_source_style,
                   "allow_fallback_references": allow_fallback_references}
        if characters_payload:
            request["characters"] = characters_payload
        from ..image_prompt_capture import write_submission
        captured_prompts = {"prompt_text": prompt, "negative": negative}
        if characters_payload:
            captured_prompts["characters"] = characters_payload
        write_submission("nai", captured_prompts,
                         reference_roles=roles, boundary="nai_plugin_input")
        parameters = invocation.parameters
        if "width" in parameters or "height" in parameters:
            if "width" not in parameters or "height" not in parameters:
                raise NativeImageError("invalid_image_parameter", unconfirmed=False)
            request["size"] = f"{parameters['width']}x{parameters['height']}"
        elif "aspect_ratio" in parameters:
            request["ratio"] = parameters["aspect_ratio"]
        if "denoising_strength" in parameters:
            if not 0 < parameters["denoising_strength"] <= 1:
                raise NativeImageError("invalid_image_parameter", unconfirmed=False)
            request["strength"] = parameters["denoising_strength"]
        from ...subprocess_kit import SafeTemporaryDirectory

        self.directory.mkdir(parents=True, exist_ok=True)
        with SafeTemporaryDirectory(prefix="nai-", dir=self.directory) as temporary:
            paths = []
            for index, reference in enumerate(effective_references):
                info = await asyncio.to_thread(inspect_image, reference.data)
                path = Path(temporary) / f"reference-{index}.{info['media_type'].split('/')[1]}"
                await asyncio.to_thread(path.write_bytes, reference.data)
                paths.append(str(path))
            if paths:
                request["reference_image_paths"] = paths
            if api is not self._api() or invocation.operation not in self.operations:
                raise NativeImageError("nai_plugin_unavailable", unconfirmed=False)
            # The existing owner fence must run before NAI can incur any charge.
            await checked(before_dispatch)
            try:
                result = await api.generate_for_companion(self, request)
            except asyncio.CancelledError:
                raise
            except TimeoutError:
                raise NativeImageError("nai_generation_timed_out", diagnostics=self._diagnostic(
                    "nai_generation_timed_out")) from None
            except Exception:
                raise NativeImageError("nai_generation_failed", diagnostics=self._diagnostic(
                    "nai_generation_failed")) from None
        if isinstance(result, dict) and result.get("handled") is False and result.get("reason") == "disabled":
            raise NativeImageError("nai_plugin_unavailable", unconfirmed=False,
                                   diagnostics=self._diagnostic("nai_plugin_unavailable", confirmed=True))
        if not isinstance(result, dict) or result.get("handled") is not True or not result.get("image_path"):
            code, status, detail, confirmed, retryable = self._classify_failure(result)
            raise NativeImageError(
                code,
                unconfirmed=not confirmed,
                diagnostics=self._diagnostic(
                    code, confirmed=confirmed, status=status, detail=detail, retryable=retryable,
                ),
            )
        path = Path(result["image_path"])
        if not path.is_file() or not 0 < path.stat().st_size <= 50 * 1024 * 1024:
            raise NativeImageError("nai_output_unavailable", diagnostics=self._diagnostic("nai_output_unavailable"))
        image = await asyncio.to_thread(path.read_bytes)
        await asyncio.to_thread(inspect_image, image)
        result_meta = result.get("metadata") if isinstance(result.get("metadata"), dict) else {}
        effective_negative = result_meta.get("effective_negative")
        receipt_negative = effective_negative if isinstance(effective_negative, str) else negative
        model_name = str(result_meta.get("model") or status.get("default_model") or "").strip()
        receipt = {"backend": "nai", "plugin": PLUGIN_NAME,
                   "response_received": True,
                   "negative_mode": negative_mode,
                   **invocation.outfit_prompt_receipt(prompt, receipt_negative)}
        if model_name:
            receipt["model"] = model_name
        if trimmed_info is not None:
            receipt["references_trimmed"] = trimmed_info
        return BackendResult(images=(image,), receipt=receipt)

    @staticmethod
    def _adapt_single_reference_prompt(
        prompt,
        negative,
        *,
        references_trimmed: bool = False,
    ):
        """Strip multi-reference pointers and enforce single-frame framing on single-ref NAI dispatch."""
        if not isinstance(prompt, str) or not prompt.strip():
            return prompt, negative, False
        try:
            from companion_v2.references.prompt_authoring import adapt_prompt_for_single_reference_fallback
            return adapt_prompt_for_single_reference_fallback(
                prompt,
                negative if isinstance(negative, str) else "",
                references_trimmed=references_trimmed,
            )
        except Exception:
            return prompt, negative, False

    @staticmethod
    def _sanitize_nai_prompt(prompt):
        """Guard NovelAI against accidental raw JSON blobs or oversized CJK instruction dumps."""
        if not isinstance(prompt, str) or not prompt.strip():
            return prompt
        try:
            from companion_v2.references.prompt_authoring import sanitize_polluted_nai_prompt
            sanitized, reason = sanitize_polluted_nai_prompt(prompt)
        except Exception:
            # Minimal zero-dependency fallback if companion_v2 helper is unavailable.
            raw = prompt.strip()
            has_json = bool(re.search(r'\{\s*"[^"\r\n]{1,64}"\s*:', raw))
            cjk_count = len(re.findall(r"[\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff]", raw))
            if not has_json and not (len(raw) > 1500 and cjk_count / max(1, len(raw)) >= 0.15):
                return prompt
            reason = "raw_json_blob" if has_json else "oversized_cjk_or_meta_dump"
            stripped = re.sub(r'\{[^{}]{0,4000}\}', " ", raw)
            tags = [
                part.strip() for part in re.split(r"[,，\n;]+", stripped)
                if part.strip() and len(part.strip()) <= 50
                and not re.search(r"[\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff{}\"]", part)
            ]
            sanitized = ", ".join(tags[:30])[:600] or "1girl, solo, casual outfit, natural lighting, clean composition, no text"
        if reason:
            logger.warning(
                "[CompanionV2][nai] sanitized polluted NAI prompt reason=%s raw_chars=%d sanitized_chars=%d",
                reason, len(prompt), len(sanitized),
            )
            return sanitized
        return prompt

    @staticmethod
    def _sanitize_note(note):
        if not isinstance(note, str):
            return ""
        cleaned = _NAI_SECRET_RE.sub("[redacted]", note)
        cleaned = " ".join(cleaned.split()).strip()
        return cleaned[:200]

    @classmethod
    def _classify_failure(cls, result):
        """Map structured NAI failure fields and recognized notes while keeping opaque text sealed."""
        if not isinstance(result, dict):
            return "nai_generation_unconfirmed", 0, "", False, None
        raw_reason = str(result.get("reason") or "").strip()
        raw_note = str(result.get("note") or "").strip()
        raw_status = result.get("http_status")
        explicit_status = raw_status if type(raw_status) is int and 100 <= raw_status <= 599 else 0
        raw_retryable = result.get("retryable")
        explicit_retryable = raw_retryable if type(raw_retryable) is bool else None

        recognized = (
            bool(raw_reason)
            or explicit_status > 0
            or explicit_retryable is not None
            or raw_note.startswith(_NAI_NOTE_PREFIXES)
        )
        if not recognized:
            return "nai_generation_unconfirmed", 0, "", False, None
        detail = cls._sanitize_note(raw_note)
        status_match = _NAI_HTTP_STATUS_RE.search(f"{raw_reason} {raw_note}")
        status = explicit_status or (
            int(status_match.group(1) or status_match.group(2)) if status_match else 0
        )

        if (
            raw_reason in {"no_token", "no_session", "openai_not_configured", "openai_key_missing"}
            or (raw_note.startswith("❌") and any(k in raw_note for k in ("未配置", "未初始化")))
            or explicit_status in (401, 403)
            or raw_reason.startswith(("http_401", "http_403"))
        ):
            return "nai_plugin_unavailable", status, detail, True, False

        if raw_reason == "timeout" or raw_note.startswith("⏱"):
            return "nai_generation_timed_out", status, detail, False, explicit_retryable

        # Partial-billing guard (e.g., multi-reference Vibe encoding that may
        # already have billed earlier steps before a 429/503 failure): never
        # classify as confirmed-unbilled or retryable.
        if any(marker in raw_note for marker in _MAYBE_BILLED_MARKERS):
            return "nai_generation_unconfirmed", status, detail, False, False

        if explicit_retryable is not False and (
            status == 429 or raw_reason in {"rate_limited", "http_429"} or raw_reason.startswith("http_429")
        ):
            return "backend_rate_limited", 429, detail, True, True

        # Definitive pre-billing rejections: empty prompt, missing reference,
        # unsupported reference/director mode, upstream billing/policy blocks,
        # or confirmed HTTP 400/402/422 refusal.
        is_policy_reason = (
            status == 402
            or raw_reason in _UPSTREAM_POLICY_REASONS
            or raw_reason.startswith("http_402")
        )
        is_confirmed_rejection = (
            is_policy_reason
            or raw_reason == "no_reference_image"
            or raw_reason.startswith(("reference_model_unsupported", "director_ref_rejected", "http_400", "http_422"))
            or "提示词为空，未发起生图" in raw_note
            or "需要输入一张源图片" in raw_note
            or "精准参考（director）被上游拒绝" in raw_note
            or ("参考" in raw_note and "不支持" in raw_note and raw_note.startswith("🚫"))
            or (status in (400, 422) and (raw_note.startswith("🚫") or explicit_status in (400, 422)))
        )
        if is_confirmed_rejection:
            folded = f"{raw_reason} {raw_note}".casefold()
            if is_policy_reason or any(marker in folded for marker in _UPSTREAM_POLICY_MARKERS):
                return "nai_upstream_policy_blocked", status or 400, detail, True, False
            return "nai_request_rejected", status or 400, detail, True, False

        # Confirmed transient upstream errors (HTTP 502/503/504, gateway/network
        # failures, or explicit retryable=True non-timeout errors): NAI finished
        # a synchronous exchange with a definite failure rather than timing out,
        # so nothing was committed and the turn can end cleanly instead of
        # locking in an unconfirmed wait state.  Respect explicit retryable=False
        # (for example partially-billed failures) by leaving them unconfirmed.
        if explicit_retryable is not False and (
            status in (502, 503, 504)
            or raw_reason in {
                "upstream_unavailable", "bad_gateway", "service_unavailable",
                "gateway_timeout", "network_error", "connection_error",
                "http_502", "http_503", "http_504",
            }
            or raw_reason.startswith(("http_502", "http_503", "http_504"))
            or explicit_retryable is True
        ):
            return "nai_upstream_unavailable", status, detail, True, True

        return "nai_generation_unconfirmed", status, detail, False, explicit_retryable

    @staticmethod
    def _diagnostic(code, *, confirmed=False, status=0, detail="", retryable=None):
        entry = {"endpoint_id": "nai", "status": status, "reason": code, "detail": detail,
                 "scope": "endpoint" if confirmed else "unconfirmed", "retry_after": ""}
        if type(retryable) is bool:
            entry["retryable"] = retryable
        return (entry,)
