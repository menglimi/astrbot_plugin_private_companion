"""Thin host bridge for CEP v2.5 first-class unified capabilities.

Bridges pure-domain contracts from ``companion_v2.cep.capabilities`` onto the
host's live runtime services without duplicating credentials, pools, or logic:

1. ``decision.infer``: Reuses ``private_companion``'s configured Laya / JEV / GD2
   decision service pool (``LayaDecisionPort`` / ``LayaDecisionService`` /
   ``laya_client.py``), including adaptive timeout, circuit breaker, and
   progressive HTTP 413 image payload compression + retry.
2. ``media.vision.read``: Delegates cleanly to the host's ``vision_cache`` /
   ``vision.caption.lookup`` / ``vision.caption.ready`` bridge (plus an in-host
   shared dedup cache when the SQLite vision cache is absent or disabled) so sibling
   extensions never re-caption identical images.
3. ``media.image.generate``: Unifies ``base_identity`` + ``daily_outfit``
   reference anchoring and ``preferred_route`` (``auto`` / ``nai`` / ``official``
   / explicit route ID) over the host's native image owner, compatible with
   legacy CEP v2 callers.
"""

from __future__ import annotations

import asyncio
import base64
from collections import OrderedDict
from collections.abc import Callable, Mapping, Sequence
from datetime import datetime, timezone
import hashlib
import inspect
import io
import json
import logging
from pathlib import Path
import re
import sqlite3
import threading
import time
from time import monotonic, perf_counter
from typing import Any
from uuid import uuid4

from companion_v2.cep.capabilities import (
    ALLOWED_DECISION_IMAGE_MIMES,
    CEP_CAPABILITIES_PROTOCOL_VERSION,
    CapabilityValidationError,
    DECISION_INFER_SCHEMA_VERSION,
    DecisionInferRequest,
    DecisionInferResult,
    ERROR_CIRCUIT_OPEN,
    ERROR_DECISION_FAILED,
    ERROR_DECISION_TIMEOUT,
    ERROR_IMAGE_GENERATION_FAILED,
    ERROR_IMAGE_PROVIDER_UNAVAILABLE,
    ERROR_INVALID_REQUEST,
    ERROR_LAYA_AUTH_FAILED,
    ERROR_LAYA_NOT_CONFIGURED,
    ERROR_MULTIMODAL_UNSUPPORTED,
    ERROR_PAYLOAD_TOO_LARGE,
    ERROR_UNAUTHORIZED,
    EXTENSION_CAPABILITY_DECISION_INFER,
    EXTENSION_CAPABILITY_MEDIA_IMAGE_GENERATE,
    EXTENSION_CAPABILITY_MEDIA_VISION_READ,
    EXTENSION_CAPABILITY_MEDIA_VISION_WRITE,
    ImageRouteDescriptor,
    MAX_DECISION_IMAGE_BYTES,
    MAX_DECISION_IMAGE_PIXELS,
    MAX_ROLE_IMAGE_EXTRA_REFS,
    ROLE_IMAGE_GENERATE_SCHEMA_VERSION,
    RoleImageGenerateRequest,
    RoleImageGenerateResult,
    VISION_CAPTION_SCHEMA_VERSION,
    VisionCaptionLookupRequest,
    VisionCaptionPublishRequest,
    VisionCaptionResult,
    build_laya_questions_from_request,
    is_payload_too_large_error,
    normalize_preferred_image_route,
    parse_laya_answers_for_request,
    select_role_image_route,
    trim_state_for_payload_retry,
)
from companion_v2.conversation.media.output_settings import (
    apply_prompts,
    effective_settings,
    image_request_denial,
    resolve_image_subject_intent,
    resolve_nai_negative_prompt,
)
from companion_v2.decision import (
    LANE_BACKGROUND_MEMORY,
    coerce_positive_timeout,
    get_registered_laya_decision_port,
    infer_laya_lane,
    normalize_laya_lane,
    resolve_effective_timeout,
)
from companion_v2.decision.client import LayaClientError, error_http_status
from companion_v2.execution.models import TaskError, digest, encode
from companion_v2.foundation.refs import ScopeKind
from companion_v2.references.models import ReferenceRole
from companion_v2.references.prompt_authoring import _classify_route_name
from companion_v2.sources.privacy import redact_secret_text
from companion_v2.storage.fs_paths import atomic_write_bytes
from companion_v2.storage.image_payloads import image_extension

from .extension_access import (
    WINDOW_CAPABILITIES,
    WindowGrants,
    canonical_window_capability,
    plugin_active,
    private_window,
)
from .extension_bus import EXTENSION_CAPABILITY_IMAGE_GENERATE, _safe_token_equal
from .native_extensions.image_native.adapter import scope_key as native_image_scope_key
from .native_extensions.image_native.output_routing import resolve_preferred_route
from .native_extensions.image_native.types import (
    ImageInvocation,
    MAX_REFERENCE_IMAGES,
    NativeImageError,
    ReferenceImage,
    _VALID_REFERENCE_ROLES,
    normalize_preferred_route,
)

_ALLOWED_EXTRA_REF_ROLES: frozenset[str] = _VALID_REFERENCE_ROLES - {"identity", "edit_mask"}


logger = logging.getLogger(__name__)

_VISION_CACHE_MAX_ENTRIES = 512
_IMAGE_413_RETRY_STAGES: tuple[tuple[int, int], ...] = (
    (640, 72),
    (384, 60),
)
_SAFE_CODE_RE = re.compile(r"^[a-z0-9_]{1,96}$")


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _safe_redact(text: Any, *, secret: str = "") -> str:
    raw = str(text or "").strip()
    if not raw:
        return ""
    try:
        cleaned = redact_secret_text(raw, api_key=secret, placeholder="<hidden>")
    except Exception:
        cleaned = raw
    return cleaned[:240]


def _decode_data_uri(uri: str) -> tuple[str, bytes] | None:
    if not isinstance(uri, str):
        return None
    lower = uri.lower()
    if not lower.startswith("data:") or ";base64," not in lower:
        return None
    split_idx = lower.index(";base64,")
    mime = uri[5:split_idx].strip().lower()
    if mime not in ALLOWED_DECISION_IMAGE_MIMES:
        return None
    b64_part = re.sub(r"\s+", "", uri[split_idx + len(";base64,"):])
    max_b64 = ((MAX_DECISION_IMAGE_BYTES + 2) // 3) * 4 + 256
    if not b64_part or len(b64_part) > max_b64:
        return None
    try:
        raw = base64.b64decode(b64_part, validate=True)
    except Exception:
        return None
    if not raw or len(raw) > MAX_DECISION_IMAGE_BYTES:
        return None
    return (mime, raw)


def _reencode_image_bytes(raw: bytes, *, max_edge: int, quality: int) -> tuple[bytes, str] | None:
    """Downscale and compress raw image bytes for HTTP 413 payload-limit retries.

    Tries WebP and JPEG and guarantees the returned candidate is strictly smaller
    than *raw* (stepping down dimensions/quality once if needed for compact PNGs).
    """
    if not raw or len(raw) > MAX_DECISION_IMAGE_BYTES:
        return None
    try:
        from PIL import Image as PILImage

        with PILImage.open(io.BytesIO(raw)) as img:
            orig_w, orig_h = int(img.size[0]), int(img.size[1])
            if orig_w <= 0 or orig_h <= 0 or (orig_w * orig_h) > MAX_DECISION_IMAGE_PIXELS:
                return None
            base_rgb = img.convert("RGB")
            resample = getattr(getattr(PILImage, "Resampling", PILImage), "LANCZOS", PILImage.BICUBIC)
            orig_len = len(raw)

            best: tuple[bytes, str] | None = None
            attempts = (
                (max(128, int(max_edge)), max(35, min(90, int(quality)))),
                (max(128, int(max_edge) // 2), max(35, min(60, int(quality) - 18))),
            )
            for cap, qual in attempts:
                longest = max(orig_w, orig_h)
                if longest > cap and longest > 0:
                    scale = cap / float(longest)
                    frame = base_rgb.resize((max(1, int(round(orig_w * scale))), max(1, int(round(orig_h * scale)))), resample)
                else:
                    frame = base_rgb
                candidates: list[tuple[bytes, str]] = []
                try:
                    buf = io.BytesIO()
                    frame.save(buf, format="WEBP", quality=qual, method=4)
                    data = buf.getvalue()
                    if data:
                        candidates.append((data, "image/webp"))
                except Exception:
                    pass
                try:
                    buf = io.BytesIO()
                    frame.save(buf, format="JPEG", quality=qual, optimize=True)
                    data = buf.getvalue()
                    if data:
                        candidates.append((data, "image/jpeg"))
                except Exception:
                    pass
                for cand in candidates:
                    if best is None or len(cand[0]) < len(best[0]):
                        best = cand
                if best is not None and len(best[0]) < orig_len:
                    return best
            if best is not None and len(best[0]) < orig_len:
                return best
            return None
    except Exception:
        return None


def _compress_decision_images(
    images: Sequence[Any],
    *,
    max_edge: int,
    quality: int,
) -> tuple[list[Any], bool]:
    """Compress inline image blocks (data URIs or dicts) to recover from HTTP 413."""
    if not images:
        return [], False
    compressed: list[Any] = []
    changed = False

    for item in images:
        if isinstance(item, str):
            decoded = _decode_data_uri(item)
            if decoded is not None:
                reencoded = _reencode_image_bytes(decoded[1], max_edge=max_edge, quality=quality)
                if reencoded is not None:
                    b64 = base64.b64encode(reencoded[0]).decode("ascii")
                    compressed.append(f"data:{reencoded[1]};base64,{b64}")
                    changed = True
                    continue
            compressed.append(item)
            continue

        if isinstance(item, Mapping):
            copy = dict(item)
            b64_src = ""
            container_mode = ""

            if isinstance(copy.get("data"), str) and copy["data"].strip():
                b64_src = copy["data"].strip()
                container_mode = "direct_data"
            elif isinstance(copy.get("base64"), str) and copy["base64"].strip():
                b64_src = copy["base64"].strip()
                container_mode = "direct_base64"
            elif isinstance(copy.get("data_url"), str) and ";base64," in copy["data_url"]:
                decoded = _decode_data_uri(copy["data_url"])
                if decoded is not None:
                    reencoded = _reencode_image_bytes(decoded[1], max_edge=max_edge, quality=quality)
                    if reencoded is not None:
                        b64 = base64.b64encode(reencoded[0]).decode("ascii")
                        copy["data_url"] = f"data:{reencoded[1]};base64,{b64}"
                        copy["resolution"] = "low"
                        compressed.append(copy)
                        changed = True
                        continue
            elif isinstance(copy.get("inline_data"), Mapping):
                inline = dict(copy["inline_data"])
                raw_b64 = str(inline.get("data") or "").strip()
                if raw_b64:
                    try:
                        raw_bytes = base64.b64decode(raw_b64, validate=False)
                    except Exception:
                        raw_bytes = b""
                    reencoded = _reencode_image_bytes(raw_bytes, max_edge=max_edge, quality=quality) if raw_bytes else None
                    if reencoded is not None:
                        inline["mime_type"] = reencoded[1]
                        inline["data"] = base64.b64encode(reencoded[0]).decode("ascii")
                        inline["resolution"] = "low"
                        copy["inline_data"] = inline
                        copy["resolution"] = "low"
                        compressed.append(copy)
                        changed = True
                        continue
            elif str(copy.get("type") or "").strip().lower() == "image_url":
                img_url = copy.get("image_url")
                url_str = img_url if isinstance(img_url, str) else (
                    str(img_url.get("url") or "") if isinstance(img_url, Mapping) else ""
                )
                decoded = _decode_data_uri(url_str)
                if decoded is not None:
                    reencoded = _reencode_image_bytes(decoded[1], max_edge=max_edge, quality=quality)
                    if reencoded is not None:
                        new_url = f"data:{reencoded[1]};base64,{base64.b64encode(reencoded[0]).decode('ascii')}"
                        copy["image_url"] = new_url if isinstance(img_url, str) else {**dict(img_url), "url": new_url}
                        copy["resolution"] = "low"
                        compressed.append(copy)
                        changed = True
                        continue

            if b64_src and container_mode:
                try:
                    raw_bytes = base64.b64decode(b64_src, validate=False)
                except Exception:
                    raw_bytes = b""
                reencoded = _reencode_image_bytes(raw_bytes, max_edge=max_edge, quality=quality) if raw_bytes else None
                if reencoded is not None:
                    new_b64 = base64.b64encode(reencoded[0]).decode("ascii")
                    copy["mime_type"] = reencoded[1]
                    if container_mode == "direct_data":
                        copy["data"] = new_b64
                    else:
                        copy["base64"] = new_b64
                    copy["resolution"] = "low"
                    compressed.append(copy)
                    changed = True
                    continue

            if copy.get("resolution") != "low":
                copy["resolution"] = "low"
                changed = True
            compressed.append(copy)
            continue

        compressed.append(item)

    return compressed, changed


def _is_online_edit_backend(route_id: str, backend: Any) -> bool:
    ops = tuple(getattr(backend, "operations", ()) or ())
    if "edit" not in ops:
        return False
    if isinstance(route_id, str) and route_id.startswith("online:"):
        return True
    return type(backend).__name__ == "OnlineImageBackend"


def _nonstar_grant_matches_vision_target(
    host_grant: Any,
    *,
    wanted_scopes: set[str],
    role_id: str = "",
    user_id: str = "",
) -> bool:
    """Strictly check Non-Star vision target authorization without cross-user/role leaks or empty wildcards."""
    if not wanted_scopes:
        return False
    clean_role = str(role_id or "").strip()
    clean_user = str(user_id or "").strip()
    if getattr(host_grant, "authorized_scopes", None):
        for scope_acct, scope_role, scope_win in host_grant.authorized_scopes:
            if scope_win and scope_win not in wanted_scopes:
                continue
            if scope_role and clean_role != scope_role:
                continue
            if scope_acct:
                if scope_win or scope_role:
                    if clean_user != scope_acct:
                        continue
                elif clean_user != scope_acct and scope_acct not in wanted_scopes:
                    continue
            if scope_win or scope_role or scope_acct:
                return True
        return False

    win_scopes = {
        str(v).strip()
        for v in (getattr(host_grant, "authorized_windows", ()) or ())
        if isinstance(v, str) and v.strip()
    }
    role_scopes = {
        str(v).strip()
        for v in (getattr(host_grant, "authorized_roles", ()) or ())
        if isinstance(v, str) and v.strip()
    }
    acct_scopes = {
        str(v).strip()
        for v in (getattr(host_grant, "authorized_accounts", ()) or ())
        if isinstance(v, str) and v.strip()
    }
    if not (win_scopes or role_scopes or acct_scopes):
        return False
    if win_scopes:
        if not (wanted_scopes & win_scopes):
            return False
        if role_scopes and (not clean_role or clean_role not in role_scopes):
            return False
        if acct_scopes and (not clean_user or clean_user not in acct_scopes):
            return False
        return True
    if role_scopes:
        if not clean_role or clean_role not in role_scopes:
            return False
        if acct_scopes and (not clean_user or clean_user not in acct_scopes):
            return False
        return True
    return bool(wanted_scopes & acct_scopes)


def _nonstar_host_scopes(grant: Any) -> set[str]:
    """Return strictly scoped Non-Star vision/target scopes without widening window/role grants to account-wide."""
    win_scopes = {
        str(v).strip()
        for v in (getattr(grant, "authorized_windows", ()) or ())
        if isinstance(v, str) and v.strip()
    }
    if win_scopes:
        return win_scopes
    role_scopes = {
        str(v).strip()
        for v in (getattr(grant, "authorized_roles", ()) or ())
        if isinstance(v, str) and v.strip()
    }
    if role_scopes:
        return set()
    return {
        str(v).strip()
        for v in (getattr(grant, "authorized_accounts", ()) or ())
        if isinstance(v, str) and v.strip()
    }


def _first_edit_route_id(owner: Any, routes_catalog: Sequence[Mapping[str, Any]]) -> str:
    """Resolve the default edit-capable route ID when ``preferred_route='auto'`` runs an ``edit``."""
    for item in routes_catalog:
        rid = str(item.get("route_id") or "").strip()
        if not rid:
            continue
        if item.get("supports_edit") is True or "edit" in (item.get("operations") or ()):
            return rid
    backend = getattr(owner, "backend", None)
    if backend is not None:
        ordered_fn = getattr(backend, "_ordered_route_entries", None)
        if callable(ordered_fn):
            try:
                edit_entries, _ = ordered_fn("edit", preferred_route=None)
                for rid, cand in edit_entries:
                    if _is_online_edit_backend(rid, cand):
                        return str(rid).strip()
            except Exception:
                pass
        available_fn = getattr(backend, "available_routes", None)
        if callable(available_fn):
            try:
                for rid, cand in (available_fn("edit") or ()):
                    if _is_online_edit_backend(rid, cand):
                        return str(rid).strip()
            except Exception:
                pass
    return ""


def _route_supports_edit(owner: Any, resolved_route: str, routes_catalog: Sequence[Mapping[str, Any]]) -> bool:
    """Return True when the effective route for this request supports character-ref ``edit``."""
    backend = getattr(owner, "backend", None)
    if resolved_route:
        for item in routes_catalog:
            if item.get("route_id") == resolved_route:
                if item.get("supports_edit") is True:
                    return True
                if item.get("operations") and "edit" not in item["operations"]:
                    return False
        if resolved_route in ("nai", "comfyui", "sd_webui"):
            return False

    if backend is None:
        if not resolved_route:
            return any(
                item.get("supports_edit") is True or "edit" in (item.get("operations") or ())
                for item in routes_catalog
            )
        return False

    ordered_fn = getattr(backend, "_ordered_route_entries", None)
    if callable(ordered_fn):
        if resolved_route:
            gen_entries, gen_matched = ordered_fn("generate", preferred_route=resolved_route)
            if gen_matched and not gen_matched.startswith("online:"):
                return False
            edit_entries, edit_matched = ordered_fn("edit", preferred_route=resolved_route)
            if edit_matched:
                for rid, cand in edit_entries:
                    if rid == edit_matched:
                        return "edit" in tuple(getattr(cand, "operations", ()) or ())
                return edit_matched.startswith("online:")
            if gen_matched:
                return False
        else:
            edit_entries, _ = ordered_fn("edit", preferred_route=None)
            for rid, cand in edit_entries:
                if "edit" in tuple(getattr(cand, "operations", ()) or ()):
                    return _is_online_edit_backend(rid, cand)
            return False

    available_fn = getattr(backend, "available_routes", None)
    if callable(available_fn):
        edit_routes = list(available_fn("edit") or ())
        if resolved_route:
            gen_ids = [rid for rid, _ in (available_fn("generate") or ())]
            edit_ids = [rid for rid, _ in edit_routes]
            edit_match = resolve_preferred_route(resolved_route, edit_ids)
            if edit_match:
                for rid, cand in edit_routes:
                    if rid == edit_match:
                        return "edit" in tuple(getattr(cand, "operations", ()) or ())
            gen_match = resolve_preferred_route(resolved_route, gen_ids)
            if gen_match and not gen_match.startswith("online:"):
                return False
        if edit_routes:
            return _is_online_edit_backend(*edit_routes[0])
        return False

    return _is_online_edit_backend(resolved_route, backend)


def _discover_available_image_routes(native_extensions: Any, owner: Any = None) -> dict[str, Any]:
    """Return redacted read-only metadata for configured image routes (zero credentials/URLs)."""
    config: Mapping[str, Any] | None = None
    if native_extensions is not None:
        api_fn = getattr(native_extensions, "image_extension_api", None)
        api_obj = api_fn() if callable(api_fn) else None
        out_fn = getattr(api_obj, "output_configuration", None) if api_obj is not None else None
        if callable(out_fn):
            try:
                raw = out_fn()
                if isinstance(raw, Mapping):
                    config = raw
            except Exception:
                config = None

    settings = (
        config.get("settings")
        if isinstance(config, Mapping) and isinstance(config.get("settings"), Mapping)
        else (config if isinstance(config, Mapping) else {})
    )
    nai = config.get("nai") if isinstance(config, Mapping) and isinstance(config.get("nai"), Mapping) else {}
    endpoints_by_id: dict[str, Mapping[str, Any]] = {}
    for item in settings.get("endpoints") or ():
        if isinstance(item, Mapping) and isinstance(item.get("id"), str) and item["id"]:
            endpoints_by_id[item["id"]] = item

    ops_by_route: dict[str, list[str]] = {}
    ordered_ids: list[str] = []

    def _record(route_id: str, op: str | None = None) -> None:
        if not isinstance(route_id, str) or not route_id:
            return
        if route_id not in ordered_ids:
            ordered_ids.append(route_id)
        ops = ops_by_route.setdefault(route_id, [])
        if op and op not in ops:
            ops.append(op)

    backend = getattr(owner, "backend", None) if owner is not None else None
    available_fn = getattr(backend, "available_routes", None) if backend is not None else None
    if callable(available_fn):
        for op in ("generate", "edit"):
            try:
                for route_id, _cand in (available_fn(op) or ()):
                    _record(route_id, op)
            except Exception:
                continue

    op_routes = settings.get("operation_routes") if isinstance(settings.get("operation_routes"), Mapping) else None
    if not ordered_ids:
        if op_routes is not None:
            for op in ("generate", "edit"):
                for route_id in op_routes.get(op) or ():
                    _record(route_id, op)
        else:
            selected = str(settings.get("backend") or "").strip().lower()
            if selected == "nai":
                _record("nai", "generate")
            if selected in ("auto", "online_api"):
                for item in settings.get("endpoints") or ():
                    if isinstance(item, Mapping) and item.get("enabled") is True and isinstance(item.get("id"), str) and item["id"]:
                        _record("online:" + item["id"], "generate")
                        _record("online:" + item["id"], "edit")
            for local in ("comfyui", "sd_webui"):
                if selected in ("auto", local) and isinstance(settings.get(local), Mapping) and settings[local].get("base_url"):
                    _record(local, "generate")

    routes: list[dict[str, Any]] = []
    for route_id in ordered_ids:
        ops = list(ops_by_route.get(route_id) or ())
        if route_id == "nai":
            if nai.get("available") is False:
                continue
            model = str(nai.get("default_model") or "").strip()
            label = f"NovelAI（{model}）" if model else "NovelAI"
            kind = "nai"
        elif route_id == "comfyui":
            if not (isinstance(settings.get("comfyui"), Mapping) and settings["comfyui"].get("base_url")) and settings.get("backend") != "comfyui" and not callable(available_fn):
                continue
            label = "ComfyUI 本地工作流"
            kind = "comfyui"
        elif route_id == "sd_webui":
            if not (isinstance(settings.get("sd_webui"), Mapping) and settings["sd_webui"].get("base_url")) and settings.get("backend") != "sd_webui" and not callable(available_fn):
                continue
            label = "Stable Diffusion WebUI 本地模型"
            kind = "sd_webui"
        elif route_id.startswith("online:"):
            ep_id = route_id[7:]
            ep = endpoints_by_id.get(ep_id)
            if ep is not None and ep.get("enabled") is not True:
                continue
            if ep is not None:
                title = str(ep.get("name") or ep.get("model") or ep_id).strip()
                model = str(ep.get("model") or "").strip()
                platform = str(ep.get("platform") or "").strip()
                parts = [title]
                if model and model != title:
                    parts.append(model)
                if platform and platform != "auto" and platform not in parts:
                    parts.append(platform)
                label = " · ".join(parts)
            else:
                label = ep_id
            kind = "online"
        else:
            continue

        profile = _classify_route_name(
            route_id,
            settings=settings,
            nai=nai,
            operation=("generate" if "generate" in ops or not ops else ops[0]),
        )
        prompt_mode = "tags" if (profile is not None and profile.is_tag_based) else "natural"
        desc = ImageRouteDescriptor(
            route_id=route_id,
            kind=kind,
            label=label[:160],
            operations=tuple(ops),
            supports_edit="edit" in ops,
            prompt_mode=prompt_mode,
        )
        routes.append(desc.to_dict())

    default_route = ""
    for item in routes:
        if "generate" in item["operations"] or not item["operations"]:
            default_route = item["route_id"]
            break
    if not default_route and routes:
        default_route = routes[0]["route_id"]
    return {"default_route": default_route, "routes": routes}


def _content_hash_hex(content_hash: Any) -> str:
    """Extract raw lowercase SHA-256 hex digest from ContentDigest or legacy wrappers."""
    for attr in ("sha256", "value"):
        candidate = getattr(content_hash, attr, None)
        if isinstance(candidate, str) and candidate.strip():
            return candidate.strip().lower()
    return str(content_hash or "").strip().lower()


def _load_role_character_references(
    target: Mapping[str, Any],
    *,
    include_identity_refs: bool,
    include_daily_outfit_ref: bool,
) -> tuple[tuple[ReferenceImage, ...], tuple[str, ...]]:
    """Load V2 ``base_identity`` and/or today's ``daily_outfit`` reference images cleanly."""
    if not include_identity_refs and not include_daily_outfit_ref:
        return (), ()
    application = target.get("application")
    context = target.get("context")
    if application is None or context is None:
        return (), ()
    references = getattr(application, "references", None)
    if references is None:
        return (), ()

    now_fn = getattr(application, "now", None)
    if callable(now_fn):
        at = now_fn()
    else:
        tasks = getattr(application, "tasks", None)
        tasks_now = getattr(tasks, "now", None) if tasks is not None else None
        at = tasks_now() if callable(tasks_now) else datetime.now(timezone.utc)

    ref_settings = getattr(application, "reference_settings", None)
    options: dict[str, Any] = {"enabled": True, "daily_outfit_enabled": True}
    if ref_settings is not None and callable(getattr(ref_settings, "read", None)):
        try:
            read_opts = ref_settings.read(context, at)
            if isinstance(read_opts, Mapping):
                options = dict(read_opts)
        except (TaskError, KeyError, TypeError, ValueError):
            return (), ()
    if not options.get("enabled", True):
        return (), ()

    loaded: list[ReferenceImage] = []
    tags: list[str] = []

    if include_identity_refs:
        identity_id = None
        try:
            assets = references.list_assets(context, role=ReferenceRole.IDENTITY)
            owner = references.owner(context)
            for asset in assets:
                usage_fn = getattr(getattr(references, "assets", None), "usage_of", None)
                if callable(usage_fn) and usage_fn(owner, asset.asset_id).get("base_identity"):
                    identity_id = asset.asset_id
                    break
            if identity_id is None and assets:
                identity_id = assets[0].asset_id
        except (TaskError, KeyError, TypeError, ValueError):
            identity_id = None
        if identity_id:
            try:
                identity_asset, identity_bytes, _roles = references.read_asset(context, identity_id)
                digest_hex = _content_hash_hex(identity_asset.content_hash)
                loaded.append(
                    ReferenceImage(
                        identity_asset.asset_id,
                        identity_bytes,
                        identity_asset.asset_id,
                        digest_hex,
                        "identity",
                    )
                )
                tags.append("base_identity")
            except (TaskError, KeyError, TypeError, ValueError):
                pass

    scope_kind = getattr(getattr(context, "scope", None), "kind", None)
    if (
        include_daily_outfit_ref
        and len(loaded) < MAX_REFERENCE_IMAGES
        and options.get("daily_outfit_enabled", True)
        and (scope_kind is ScopeKind.PRIVATE or scope_kind is None)
    ):
        daily_outfit = getattr(references, "daily_outfit", None)
        share_photo = getattr(daily_outfit, "share_photo", None) if daily_outfit is not None else None
        if callable(share_photo):
            try:
                photo = share_photo(context, at)
                photo_id = photo.get("image_id") if isinstance(photo, Mapping) else None
                if isinstance(photo_id, str) and photo_id:
                    outfit_asset, outfit_bytes, _ = references.read_asset(context, photo_id)
                    outfit_digest = _content_hash_hex(outfit_asset.content_hash)
                    loaded.append(
                        ReferenceImage(
                            outfit_asset.asset_id,
                            outfit_bytes,
                            outfit_asset.asset_id,
                            outfit_digest,
                            "outfit",
                        )
                    )
                    tags.append("daily_outfit")
            except (TaskError, KeyError, TypeError, ValueError):
                pass

    return tuple(loaded), tuple(tags)


class CepCapabilitiesBridge:
    """Host bridge exposing CEP v2.5 ``decision.infer``, ``media.vision.read``, ``media.image.generate``."""

    protocol_version = CEP_CAPABILITIES_PROTOCOL_VERSION

    def __init__(
        self,
        api: Any,
        *,
        decision_service_resolver: Callable[[], Any] | None = None,
        vision_cache_resolver: Callable[[], Any] | None = None,
        image_owner_resolver: Callable[[Any], Any] | None = None,
    ) -> None:
        self.api = api
        self._decision_service_resolver = decision_service_resolver
        self._vision_cache_resolver = vision_cache_resolver
        self._image_owner_resolver = image_owner_resolver
        bus = getattr(api, "_extension_bus", None)
        shared_store = getattr(bus, "_cep_shared_vision_cache", None) if bus is not None else None
        if not isinstance(shared_store, tuple) or len(shared_store) != 3:
            shared_store = (threading.RLock(), OrderedDict(), {})
            if bus is not None:
                try:
                    setattr(bus, "_cep_shared_vision_cache", shared_store)
                except Exception:
                    pass
        self._vision_lock, self._vision_lru, self._vision_index = shared_store

    @property
    def controller(self) -> Any:
        return getattr(self.api, "controller", None)

    def _default_application(self) -> Any:
        ctrl = self.controller
        if ctrl is None:
            return None
        session = getattr(ctrl, "session", None)
        app = getattr(session, "application", None) if session is not None else None
        if app is not None:
            return app
        sessions = getattr(ctrl, "sessions", None)
        if isinstance(sessions, Mapping):
            for sess in sessions.values():
                cand = getattr(sess, "application", None)
                if cand is not None:
                    return cand
        return getattr(ctrl, "application", None)

    def _record_optional_diagnostic(
        self,
        extension_id: str,
        *,
        status: str,
        code: str,
        message_zh: str,
        missing_capabilities: Sequence[str] = (),
        method_name: str = "",
    ) -> None:
        """Forward diagnostic state cleanly to the host extension diagnostics registry."""
        ext_id = str(extension_id or "").strip()
        if not ext_id:
            return
        host_recorder = getattr(self.api, "_record_host_diagnostic", None)
        if callable(host_recorder):
            try:
                host_recorder(
                    ext_id,
                    status=status,
                    code=code,
                    message_zh=message_zh,
                    missing_capabilities=tuple(missing_capabilities),
                    method_name=method_name,
                )
                return
            except Exception:
                pass
        recorder = getattr(self.api, "record_extension_diagnostic", None)
        if callable(recorder):
            try:
                authority = getattr(self.controller, "_cep_v2_grant_authority", None)
                recorder(
                    extension_id=ext_id,
                    status=status,
                    code=code,
                    message_zh=message_zh,
                    missing_capabilities=tuple(missing_capabilities),
                    method_name=method_name,
                    host_grant_authority=authority,
                )
                return
            except TypeError:
                try:
                    recorder(
                        extension_id=ext_id,
                        status=status,
                        code=code,
                        message_zh=message_zh,
                        missing_capabilities=tuple(missing_capabilities),
                        method_name=method_name,
                    )
                    return
                except Exception:
                    pass
            except Exception:
                pass
        reg = getattr(self.api, "contributions", None) or getattr(self.api, "_contributions", None)
        reg_recorder = getattr(reg, "record_diagnostic", None) if reg is not None else None
        if callable(reg_recorder):
            try:
                reg_recorder(
                    extension_id=ext_id,
                    status=status,
                    code=code,
                    message_zh=message_zh,
                    missing_capabilities=tuple(missing_capabilities),
                    method_name=method_name,
                )
            except Exception:
                pass

    def _clear_optional_diagnostic(self, extension_id: str, *, method_name: str = "") -> None:
        """Clear a prior method-scoped diagnostic once authorization succeeds."""
        ext_id = str(extension_id or "").strip()
        clean_method = str(method_name or "").strip()
        if not ext_id or not clean_method:
            return
        reg = getattr(self.api, "contributions", None) or getattr(self.api, "_contributions", None)
        clear_fn = getattr(reg, "clear_diagnostic", None) if reg is not None else None
        if callable(clear_fn):
            try:
                clear_fn(ext_id, method_name=clean_method)
            except Exception:
                pass

    def _authorize_capability(
        self,
        *,
        extension_id: Any,
        extension_token: Any = "",
        capability: str,
        authorization_version: str = "",
        user_id: str = "",
        account_id: str = "",
        role_id: str = "",
        window_id: str = "",
        require_window_target: bool = False,
        requested_scope: str = "",
        host_grant_authority: Any = None,
        method_name: str = "",
        record_diagnostics: bool = True,
    ) -> tuple[dict[str, Any] | None, str]:
        """Verify CEP v2 extension identity, token, capability declaration, and explicit consent.

        Strictly fail-closed:
        - Live Star plugins require explicit manual consent in 陪伴小屋 (``WindowGrants``).
        - Non-Star extensions require an explicit host grant (``authorized_accounts``,
          ``authorized_windows``, or ``authorized_roles``) or valid ``host_grant_authority``.
        - Any requested ``group_id`` / ``scope_key`` must match an explicitly authorized window or scope.
        """
        ctrl = self.controller
        if ctrl is None or getattr(ctrl, "_terminated", False):
            return None, "lifecycle_stopped"
        bus = getattr(self.api, "_extension_bus", None)
        if bus is None:
            return None, "extension_bus_unavailable"

        canon_cap = canonical_window_capability(capability)
        host_authorized = bool(
            host_grant_authority is not None
            and bus.extensions._is_host_authorized(host_grant_authority)
        )
        clean_req_scope = str(requested_scope or "").strip()

        if host_authorized:
            return {
                "entry": bus.extensions.get(str(extension_id or "").strip()),
                "application": self._default_application(),
                "context": None,
                "role_id": role_id,
                "window_id": window_id,
                "scope_key": clean_req_scope or window_id,
                "authorized_scopes": frozenset({clean_req_scope} if clean_req_scope else ()),
                "host_authorized": True,
            }, ""

        entry, auth_err = bus.extensions.validate_caller(
            extension_id,
            capability=canon_cap,
            extension_token=extension_token,
        )
        if entry is None:
            clean_ext = str(extension_id or "").strip()
            identity_verified = bool(
                clean_ext
                and extension_token
                and bus.extensions.authenticate(clean_ext, extension_token=extension_token)[0] is not None
            )
            ext_already_owned = bool(
                clean_ext
                and (
                    bus.extensions.get(clean_ext) is not None
                    or bus._has_extension_resources(clean_ext)
                )
            )
            if record_diagnostics and (identity_verified or not ext_already_owned):
                self._record_optional_diagnostic(
                    clean_ext,
                    status="needs_authorization",
                    code=auth_err,
                    message_zh=f"扩展未获得 {canon_cap} 能力授权（{auth_err}）。",
                    missing_capabilities=(canon_cap,) if auth_err == "capability_denied" else (),
                    method_name=method_name,
                )
            return None, auth_err

        has_target_hint = any(
            isinstance(val, str) and val.strip()
            for val in (authorization_version, user_id, account_id, role_id, window_id)
        )

        # Window-bound Star plugins or calls specifying window/target authorization MUST honor
        # explicit user consent in 陪伴小屋 (WindowGrants).
        if entry.plugin is not None or authorization_version or require_window_target:
            if has_target_hint or require_window_target:
                resolved, target_err = self.api._resolve_cep_v2_target(
                    extension_id=extension_id,
                    extension_token=extension_token,
                    authorization_version=authorization_version,
                    capability=canon_cap,
                    user_id=user_id,
                    account_id=account_id,
                    role_id=role_id,
                    window_id=window_id,
                    scope="private",
                )
                if target_err or not resolved:
                    code = target_err or "account_not_authorized"
                    if record_diagnostics:
                        self._record_optional_diagnostic(
                            entry.extension_id,
                            status="needs_authorization",
                            code=code,
                            message_zh=f"请在陪伴小屋为扩展授予 {canon_cap} 权限（{code}）。",
                            missing_capabilities=(canon_cap,),
                            method_name=method_name,
                        )
                    return None, code
                allowed_scopes = {
                    str(v).strip()
                    for v in (resolved.get("window_id"),)
                    if isinstance(v, str) and v.strip()
                }
                if clean_req_scope and clean_req_scope not in allowed_scopes:
                    return None, "account_not_authorized"
                if record_diagnostics:
                    self._clear_optional_diagnostic(entry.extension_id, method_name=method_name)
                resolved = dict(resolved)
                resolved["authorized_scopes"] = frozenset(allowed_scopes)
                return resolved, ""

            # Live Star plugin calling without a specific window ID: confirm explicit user consent
            # in at least one LIVE, matching private window and collect its strictly window-bound IDs.
            if not plugin_active(ctrl, entry.plugin_id, entry.plugin):
                return None, "unregistered_extension"
            consented_scopes: set[str] = set()
            consented_primary_windows: list[tuple[str, str, str]] = []
            seen_primary_windows: set[str] = set()
            has_consented_grant = False
            if canon_cap in entry.capabilities:
                try:
                    grants = WindowGrants(self.api)
                    rows = grants._rows(entry.extension_id)
                    for row in rows.values():
                        if not isinstance(row, Mapping):
                            continue
                        if row.get("grant_source") == "auto_default":
                            continue
                        if row.get("plugin_id") != entry.extension_id:
                            continue
                        row_caps = {canonical_window_capability(c) for c in (row.get("capabilities") or ())}
                        allowed_caps = entry.capabilities & WINDOW_CAPABILITIES & row_caps
                        if canon_cap not in allowed_caps:
                            continue
                        selection = row.get("selection")
                        if not isinstance(selection, Mapping):
                            continue
                        try:
                            identity, _resolved_win = private_window(self.api, dict(selection))
                        except TaskError:
                            continue
                        if row.get("identity") != digest(identity):
                            continue
                        has_consented_grant = True
                        win_id = str(identity.get("window_id") or "").strip()
                        if win_id:
                            consented_scopes.add(win_id)
                            if win_id not in seen_primary_windows:
                                seen_primary_windows.add(win_id)
                                consented_primary_windows.append((
                                    win_id,
                                    str(identity.get("role_id") or "").strip(),
                                    str(identity.get("user_id") or "").strip(),
                                ))
                except Exception:
                    has_consented_grant = False
            if not has_consented_grant:
                if record_diagnostics:
                    self._record_optional_diagnostic(
                        entry.extension_id,
                        status="needs_authorization",
                        code="account_not_authorized",
                        message_zh=f"扩展尚未在陪伴小屋获得 {canon_cap} 用户授权。",
                        missing_capabilities=(canon_cap,),
                        method_name=method_name,
                    )
                return None, "account_not_authorized"
            if clean_req_scope and clean_req_scope not in consented_scopes:
                return None, "account_not_authorized"
            inferred_win = ""
            inferred_role = role_id
            inferred_user = user_id
            if clean_req_scope:
                for w_id, r_id, u_id in consented_primary_windows:
                    if w_id == clean_req_scope:
                        inferred_win = w_id
                        inferred_role = inferred_role or r_id
                        inferred_user = inferred_user or u_id
                        break
            elif len(consented_primary_windows) == 1:
                inferred_win, r_id, u_id = consented_primary_windows[0]
                inferred_role = inferred_role or r_id
                inferred_user = inferred_user or u_id
            inferred_scope = clean_req_scope or inferred_win
            if record_diagnostics:
                self._clear_optional_diagnostic(entry.extension_id, method_name=method_name)
            return {
                "entry": entry,
                "application": self._default_application(),
                "context": None,
                "role_id": inferred_role,
                "user_id": inferred_user,
                "window_id": window_id or inferred_win,
                "scope_key": inferred_scope,
                "authorized_scopes": frozenset(consented_scopes),
            }, ""

        # Non-Star / host-managed extension: strictly fail-closed unless an explicit host grant exists.
        grant = bus.extensions.get_grant(entry.extension_id)
        has_explicit_host_grant = bool(
            grant is not None
            and (grant.granted_capabilities is None or canon_cap in grant.granted_capabilities)
            and (grant.authorized_accounts or grant.authorized_windows or grant.authorized_roles)
        )
        if not has_explicit_host_grant:
            if record_diagnostics:
                self._record_optional_diagnostic(
                    entry.extension_id,
                    status="needs_authorization",
                    code="account_not_authorized",
                    message_zh=f"非插件扩展调用 {canon_cap} 必须具备显式宿主授权（host_grant_authority）。",
                    missing_capabilities=(canon_cap,),
                    method_name=method_name,
                )
            return None, "account_not_authorized"

        granted_scopes = _nonstar_host_scopes(grant)
        if has_target_hint:
            resolved, target_err = self.api._resolve_cep_v2_target(
                extension_id=extension_id,
                extension_token=extension_token,
                authorization_version=authorization_version,
                capability=canon_cap,
                user_id=user_id,
                account_id=account_id,
                role_id=role_id,
                window_id=window_id,
                scope="private",
            )
            if target_err or not resolved:
                return None, target_err or "account_not_authorized"
            resolved_win = str(resolved.get("window_id") or "").strip()
            if resolved_win:
                target_scopes = {resolved_win}
            else:
                target_scopes = {
                    str(v).strip()
                    for v in (resolved.get("scope_key"),)
                    if isinstance(v, str) and v.strip()
                }
                if not target_scopes and not grant.authorized_windows and not grant.authorized_roles:
                    target_scopes = {
                        str(v).strip()
                        for v in (resolved.get("account_id"), resolved.get("user_id"))
                        if isinstance(v, str) and v.strip()
                    }
            if clean_req_scope and clean_req_scope not in target_scopes:
                return None, "account_not_authorized"
            if record_diagnostics:
                self._clear_optional_diagnostic(entry.extension_id, method_name=method_name)
            resolved = dict(resolved)
            resolved["authorized_scopes"] = frozenset(target_scopes)
            return resolved, ""

        if clean_req_scope and clean_req_scope not in granted_scopes:
            return None, "account_not_authorized"
        inferred_scope = clean_req_scope or (next(iter(sorted(granted_scopes))) if len(granted_scopes) == 1 else "")
        inferred_user = str(user_id or account_id or "").strip()
        inferred_role = str(role_id or "").strip()
        if getattr(grant, "authorized_scopes", None):
            matching_tuples = [
                (sa, sr, sw)
                for sa, sr, sw in grant.authorized_scopes
                if (not inferred_scope or not sw or sw == inferred_scope)
                and (not inferred_user or not sa or sa == inferred_user)
                and (not inferred_role or not sr or sr == inferred_role)
            ]
            if len(matching_tuples) == 1:
                sa, sr, _ = matching_tuples[0]
                inferred_user = inferred_user or sa
                inferred_role = inferred_role or sr
        if not inferred_user and len(grant.authorized_accounts) == 1:
            inferred_user = next(iter(grant.authorized_accounts))
        if not inferred_role and len(grant.authorized_roles) == 1:
            inferred_role = next(iter(grant.authorized_roles))
        if record_diagnostics:
            self._clear_optional_diagnostic(entry.extension_id, method_name=method_name)
        return {
            "entry": entry,
            "application": self._default_application(),
            "context": None,
            "role_id": inferred_role,
            "user_id": inferred_user,
            "window_id": window_id or inferred_scope,
            "scope_key": inferred_scope,
            "authorized_scopes": frozenset(granted_scopes),
        }, ""

    # -----------------------------------------------------------------------
    # Capability 1: decision.infer (Shared Laya / JEV / GD2 Broker)
    # -----------------------------------------------------------------------

    def _resolve_decision_backend(self, application: Any = None, context: Any = None) -> Any:
        def _unwrap_port(candidate: Any) -> Any:
            if candidate is None:
                return None
            resolver = getattr(candidate, "_resolve_service", None)
            if callable(resolver):
                try:
                    inner = resolver()
                    if inner is not None and callable(getattr(inner, "classify_questions", None)):
                        return inner
                except Exception:
                    pass
            return candidate

        if callable(self._decision_service_resolver):
            try:
                svc = _unwrap_port(self._decision_service_resolver())
                if svc is not None:
                    return svc
            except Exception:
                pass

        ctrl = self.controller
        if ctrl is not None:
            port = _unwrap_port(getattr(ctrl, "_laya_decision_port", None))
            if port is not None:
                return port
            host_ctx = getattr(ctrl, "context", None)
            if host_ctx is not None:
                reg_port = _unwrap_port(get_registered_laya_decision_port(host_ctx))
                if reg_port is not None:
                    return reg_port

        app = application or self._default_application()
        if app is not None:
            factory = getattr(app, "laya_decision_factory", None) or getattr(app, "_laya_decision_factory", None)
            if callable(factory):
                try:
                    svc = _unwrap_port(factory(context))
                    if svc is not None:
                        return svc
                except Exception:
                    pass
            svc = _unwrap_port(getattr(app, "laya_decision_service", None))
            if svc is not None:
                return svc

        global_port = _unwrap_port(get_registered_laya_decision_port(None))
        if global_port is not None:
            return global_port

        if ctrl is not None and getattr(ctrl, "data_root", None):
            try:
                from .laya_client import LayaDecisionClient, build_laya_decision_service

                return build_laya_decision_service(
                    ctrl.data_root,
                    runtime=getattr(app, "runtime", None) if app is not None else None,
                    origin_key="cep_decision_broker",
                    context=context,
                    client_factory=LayaDecisionClient,
                    astrbot_context=getattr(ctrl, "context", None),
                    config=lambda: getattr(ctrl, "config", None),
                    default_lane=LANE_BACKGROUND_MEMORY,
                )
            except Exception:
                return None
        return None

    @staticmethod
    def _inspect_decision_backend(backend: Any, *, lane: str) -> dict[str, Any]:
        """Inspect readiness, per-lane breaker state, and configured timeout without leaking secrets."""
        info: dict[str, Any] = {
            "configured": True,
            "breaker_open": False,
            "mode": "",
            "model": "",
            "prefer_noul": False,
            "parent_timeout": None,
        }
        lane_breaker_checked = False
        fallback_breaker_open = False
        status_fn = getattr(backend, "readiness_status", None)
        if not callable(status_fn):
            status_fn = getattr(backend, "status", None)
        if callable(status_fn):
            try:
                st = status_fn()
                if isinstance(st, Mapping):
                    info["mode"] = str(st.get("mode") or "")
                    info["model"] = str(st.get("remote_model") or st.get("model") or "")
                    if st.get("enabled") is False:
                        info["configured"] = False
                    if st.get("endpoint_configured") is False:
                        info["configured"] = False
                    parent_t = coerce_positive_timeout(st.get("timeout_seconds"))
                    if parent_t is not None:
                        info["parent_timeout"] = parent_t
                    lane_breakers = st.get("lane_breakers")
                    if isinstance(lane_breakers, Mapping) and lane in lane_breakers:
                        lane_snap = lane_breakers.get(lane)
                        if isinstance(lane_snap, Mapping):
                            lane_breaker_checked = True
                            if str(lane_snap.get("state") or "") == "open":
                                info["breaker_open"] = True
                    breaker = st.get("breaker")
                    if isinstance(breaker, Mapping) and str(breaker.get("state") or "") == "open":
                        fallback_breaker_open = True
            except Exception:
                pass

        breaker_fn = getattr(backend, "breaker_state", None)
        if callable(breaker_fn):
            try:
                try:
                    snap = breaker_fn(lane=lane)
                except TypeError:
                    snap = breaker_fn()
                if isinstance(snap, Mapping):
                    lane_breaker_checked = True
                    if str(snap.get("state") or "") == "open":
                        info["breaker_open"] = True
            except Exception:
                pass

        if not lane_breaker_checked and fallback_breaker_open:
            info["breaker_open"] = True

        prefers_fn = getattr(backend, "_prefers_native_noul", None)
        if callable(prefers_fn):
            try:
                resolver = getattr(backend, "_resolve_service", None)
                target_svc = resolver() if callable(resolver) else backend
                info["prefer_noul"] = bool(prefers_fn(target_svc))
            except Exception:
                pass
        elif info["mode"] == "gemini_decision":
            info["prefer_noul"] = True

        return info

    async def decision_infer(
        self,
        extension_id: str,
        extension_token: str,
        request: DecisionInferRequest | Mapping[str, Any],
        *,
        authorization_version: str = "",
        user_id: str = "",
        account_id: str = "",
        role_id: str = "",
        window_id: str = "",
    ) -> DecisionInferResult:
        """Execute a unified ``decision.infer`` request through private_companion's Laya/JEV/GD2 pool."""
        started = perf_counter()
        raw_head_id = str(request.get("head_id") or "") if isinstance(request, Mapping) else getattr(request, "head_id", "")
        try:
            req = DecisionInferRequest.from_mapping(request)
        except CapabilityValidationError as exc:
            return DecisionInferResult(
                ok=False,
                degraded=True,
                error_code=exc.code,
                error_detail=exc.message,
                head_id=str(raw_head_id or ""),
                latency_ms=round((perf_counter() - started) * 1000),
            )

        target, auth_err = self._authorize_capability(
            extension_id=extension_id,
            extension_token=extension_token,
            capability=EXTENSION_CAPABILITY_DECISION_INFER,
            authorization_version=authorization_version,
            user_id=user_id,
            account_id=account_id,
            role_id=role_id,
            window_id=window_id,
            require_window_target=False,
            method_name="decision_infer",
        )
        if auth_err or target is None:
            return DecisionInferResult(
                ok=False,
                degraded=True,
                error_code=ERROR_UNAUTHORIZED,
                error_detail=auth_err or ERROR_UNAUTHORIZED,
                head_id=req.head_id,
                latency_ms=round((perf_counter() - started) * 1000),
            )

        backend = self._resolve_decision_backend(
            application=target.get("application"),
            context=target.get("context"),
        )
        if backend is None or not callable(getattr(backend, "classify_questions", None)):
            return DecisionInferResult(
                ok=False,
                degraded=True,
                error_code=ERROR_LAYA_NOT_CONFIGURED,
                error_detail="laya_decision_service_unavailable",
                head_id=req.head_id,
                latency_ms=round((perf_counter() - started) * 1000),
            )

        logical_source = f"cep:{req.purpose}"[:64]
        resolved_lane = (
            normalize_laya_lane(req.lane)
            if req.lane
            else infer_laya_lane(logical_source=logical_source, default_lane=LANE_BACKGROUND_MEMORY)
        )
        meta = await asyncio.to_thread(self._inspect_decision_backend, backend, lane=resolved_lane)
        provider_hint = ":".join(p for p in (meta["mode"], meta["model"]) if p) or meta["mode"]

        if not meta["configured"]:
            return DecisionInferResult(
                ok=False,
                degraded=True,
                error_code=ERROR_LAYA_NOT_CONFIGURED,
                error_detail="laya_not_configured",
                provider_used=provider_hint,
                head_id=req.head_id,
                latency_ms=round((perf_counter() - started) * 1000),
            )
        if meta["breaker_open"]:
            return DecisionInferResult(
                ok=False,
                degraded=True,
                error_code=ERROR_CIRCUIT_OPEN,
                error_detail="laya_circuit_open",
                provider_used=provider_hint,
                head_id=req.head_id,
                latency_ms=round((perf_counter() - started) * 1000),
            )

        try:
            state_text, questions, mapping_mode = build_laya_questions_from_request(
                req,
                prefer_noul=bool(meta["prefer_noul"]),
            )
        except CapabilityValidationError as exc:
            return DecisionInferResult(
                ok=False,
                degraded=True,
                error_code=exc.code,
                error_detail=exc.message,
                provider_used=provider_hint,
                head_id=req.head_id,
                latency_ms=round((perf_counter() - started) * 1000),
            )

        effective_timeout = req.timeout_seconds
        if meta["parent_timeout"] is not None:
            try:
                effective_timeout = max(
                    req.timeout_seconds,
                    resolve_effective_timeout(meta["parent_timeout"], req.timeout_seconds, mode=meta["mode"]),
                )
            except Exception:
                effective_timeout = req.timeout_seconds

        deadline = monotonic() + effective_timeout
        current_state = state_text
        current_images: list[Any] | None = list(req.images) if req.images else None
        current_resolution = req.image_resolution
        retry_stage = 0
        text_trimmed = False
        classify_fn = backend.classify_questions

        while True:
            remaining = deadline - monotonic()
            if remaining <= 0.05:
                return DecisionInferResult(
                    ok=False,
                    degraded=True,
                    error_code=ERROR_DECISION_TIMEOUT,
                    error_detail="decision_timeout",
                    provider_used=provider_hint,
                    head_id=req.head_id,
                    latency_ms=round((perf_counter() - started) * 1000),
                )

            call_kwargs: dict[str, Any] = {
                "logical_source": logical_source,
                "timeout_seconds": round(remaining, 3),
                "images": current_images,
                "lane": resolved_lane,
            }
            if current_resolution is not None:
                call_kwargs["image_resolution"] = current_resolution

            try:
                try:
                    coro = classify_fn(current_state, questions, **call_kwargs)
                except TypeError:
                    call_kwargs.pop("image_resolution", None)
                    try:
                        coro = classify_fn(current_state, questions, **call_kwargs)
                    except TypeError:
                        call_kwargs.pop("lane", None)
                        coro = classify_fn(current_state, questions, **call_kwargs)
                raw_result = await asyncio.wait_for(coro, timeout=remaining + 0.5)
            except asyncio.CancelledError:
                raise
            except asyncio.TimeoutError:
                return DecisionInferResult(
                    ok=False,
                    degraded=True,
                    error_code=ERROR_DECISION_TIMEOUT,
                    error_detail="decision_timeout",
                    provider_used=provider_hint,
                    head_id=req.head_id,
                    latency_ms=round((perf_counter() - started) * 1000),
                )
            except LayaClientError as exc:
                http_status = error_http_status(exc)
                if is_payload_too_large_error(exc.code, exc.reason, http_status=http_status):
                    if current_images and retry_stage < len(_IMAGE_413_RETRY_STAGES):
                        max_edge, quality = _IMAGE_413_RETRY_STAGES[retry_stage]
                        retry_stage += 1
                        compressed_imgs, did_change = await asyncio.to_thread(
                            _compress_decision_images,
                            current_images,
                            max_edge=max_edge,
                            quality=quality,
                        )
                        current_images = compressed_imgs
                        current_resolution = "low"
                        if did_change or retry_stage == 1:
                            logger.info(
                                "[CEP v2.5] decision.infer HTTP 413: compressed %d image(s) to <=%dpx (q=%d), retrying",
                                len(current_images),
                                max_edge,
                                quality,
                            )
                            continue
                    if not text_trimmed and len(current_state) > 600:
                        text_trimmed = True
                        current_state = trim_state_for_payload_retry(current_state, factor=0.65)
                        logger.info("[CEP v2.5] decision.infer HTTP 413: trimmed prompt state and retrying")
                        continue
                    return DecisionInferResult(
                        ok=False,
                        degraded=True,
                        error_code=ERROR_PAYLOAD_TOO_LARGE,
                        error_detail=_safe_redact(exc.reason),
                        provider_used=provider_hint,
                        head_id=req.head_id,
                        latency_ms=round((perf_counter() - started) * 1000),
                    )
                mapped_code = self._map_laya_error_code(exc.code, detail=exc.reason)
                return DecisionInferResult(
                    ok=False,
                    degraded=True,
                    error_code=mapped_code,
                    error_detail=_safe_redact(exc.reason),
                    provider_used=provider_hint,
                    head_id=req.head_id,
                    latency_ms=round((perf_counter() - started) * 1000),
                )
            except Exception as exc:
                err_code = str(getattr(exc, "code", "") or "")
                http_status = getattr(exc, "http_status", None)
                if is_payload_too_large_error(err_code, str(exc), http_status=http_status):
                    if current_images and retry_stage < len(_IMAGE_413_RETRY_STAGES):
                        max_edge, quality = _IMAGE_413_RETRY_STAGES[retry_stage]
                        retry_stage += 1
                        compressed_imgs, did_change = await asyncio.to_thread(
                            _compress_decision_images,
                            current_images,
                            max_edge=max_edge,
                            quality=quality,
                        )
                        current_images = compressed_imgs
                        current_resolution = "low"
                        if did_change:
                            continue
                    if not text_trimmed and len(current_state) > 600:
                        text_trimmed = True
                        current_state = trim_state_for_payload_retry(current_state, factor=0.65)
                        logger.info("[CEP v2.5] decision.infer HTTP 413: trimmed prompt state and retrying")
                        continue
                    return DecisionInferResult(
                        ok=False,
                        degraded=True,
                        error_code=ERROR_PAYLOAD_TOO_LARGE,
                        error_detail=_safe_redact(exc),
                        provider_used=provider_hint,
                        head_id=req.head_id,
                        latency_ms=round((perf_counter() - started) * 1000),
                    )
                return DecisionInferResult(
                    ok=False,
                    degraded=True,
                    error_code=self._map_laya_error_code(err_code, detail=str(exc)),
                    error_detail=_safe_redact(exc),
                    provider_used=provider_hint,
                    head_id=req.head_id,
                    latency_ms=round((perf_counter() - started) * 1000),
                )

            if not isinstance(raw_result, Mapping):
                return DecisionInferResult(
                    ok=False,
                    degraded=True,
                    error_code=ERROR_DECISION_FAILED,
                    error_detail="laya_response_invalid",
                    provider_used=provider_hint,
                    head_id=req.head_id,
                    latency_ms=round((perf_counter() - started) * 1000),
                )

            status = str(raw_result.get("status") or "").strip().lower()
            reason = str(raw_result.get("reason") or "").strip()
            if status != "ok":
                if is_payload_too_large_error(reason, str(raw_result.get("error_detail") or ""), http_status=raw_result.get("http_status")):
                    if current_images and retry_stage < len(_IMAGE_413_RETRY_STAGES):
                        max_edge, quality = _IMAGE_413_RETRY_STAGES[retry_stage]
                        retry_stage += 1
                        compressed_imgs, did_change = await asyncio.to_thread(
                            _compress_decision_images,
                            current_images,
                            max_edge=max_edge,
                            quality=quality,
                        )
                        current_images = compressed_imgs
                        current_resolution = "low"
                        if did_change:
                            continue
                    if not text_trimmed and len(current_state) > 600:
                        text_trimmed = True
                        current_state = trim_state_for_payload_retry(current_state, factor=0.65)
                        continue
                    return DecisionInferResult(
                        ok=False,
                        degraded=True,
                        error_code=ERROR_PAYLOAD_TOO_LARGE,
                        error_detail=_safe_redact(reason),
                        provider_used=provider_hint,
                        head_id=req.head_id,
                        latency_ms=round((perf_counter() - started) * 1000),
                    )
                return DecisionInferResult(
                    ok=False,
                    degraded=True,
                    error_code=self._map_laya_error_code(reason),
                    error_detail=_safe_redact(reason),
                    provider_used=provider_hint,
                    head_id=req.head_id,
                    latency_ms=round((perf_counter() - started) * 1000),
                )

            answers = raw_result.get("answers")
            if not isinstance(answers, Mapping):
                return DecisionInferResult(
                    ok=False,
                    degraded=True,
                    error_code=ERROR_DECISION_FAILED,
                    error_detail="laya_answers_missing",
                    provider_used=provider_hint,
                    head_id=req.head_id,
                    latency_ms=round((perf_counter() - started) * 1000),
                )

            parsed = parse_laya_answers_for_request(req, answers, mapping_mode=mapping_mode)
            resp_mode = str(raw_result.get("mode") or meta["mode"] or "")
            resp_model = str(raw_result.get("model") or meta["model"] or "")
            provider_used = ":".join(p for p in (resp_mode, resp_model) if p) or provider_hint or "laya"
            try:
                raw_text = json.dumps(dict(answers), ensure_ascii=False, separators=(",", ":"))
            except (TypeError, ValueError):
                raw_text = str(answers)[:4096]
            elapsed_ms = raw_result.get("elapsed_ms")
            if type(elapsed_ms) is not int or elapsed_ms < 0:
                elapsed_ms = round((perf_counter() - started) * 1000)

            return DecisionInferResult(
                ok=True,
                parsed_json=parsed,
                raw_text=raw_text,
                provider_used=provider_used,
                latency_ms=elapsed_ms,
                degraded=False,
                error_code="",
                head_id=req.head_id,
            )

    @staticmethod
    def _map_laya_error_code(raw_code: str, *, detail: str = "") -> str:
        code = str(raw_code or "").strip().lower()
        if code in ("laya_circuit_open", "circuit_open"):
            return ERROR_CIRCUIT_OPEN
        if code in (
            "laya_disabled",
            "laya_unavailable",
            "laya_not_configured",
            "laya_astrbot_provider_unavailable",
            "laya_package_missing",
            "laya_gpu_unavailable",
            "laya_model_path_invalid",
        ):
            return ERROR_LAYA_NOT_CONFIGURED
        if code in ("laya_inference_timeout", "timeout", "timeouterror", "decision_timeout"):
            return ERROR_DECISION_TIMEOUT
        if code in ("laya_auth_failed",):
            return ERROR_LAYA_AUTH_FAILED
        if code in ("laya_multimodal_unsupported",):
            return ERROR_MULTIMODAL_UNSUPPORTED
        if is_payload_too_large_error(code, detail):
            return ERROR_PAYLOAD_TOO_LARGE
        return ERROR_DECISION_FAILED

    # -----------------------------------------------------------------------
    # Capability 2: media.vision.read (Shared Vision Caption Cache)
    # -----------------------------------------------------------------------

    def _resolve_vision_cache(self, application: Any = None) -> Any:
        if callable(self._vision_cache_resolver):
            try:
                cache = self._vision_cache_resolver()
                if cache is not None:
                    return cache
            except Exception:
                pass
        app = application or self._default_application()
        if app is not None:
            cache = getattr(app, "vision_cache", None)
            if cache is not None:
                return cache
        ctrl = self.controller
        if ctrl is not None:
            cache = getattr(ctrl, "vision_cache", None)
            if cache is not None:
                return cache
            sessions = getattr(ctrl, "sessions", None)
            if isinstance(sessions, Mapping):
                for sess in sessions.values():
                    sess_app = getattr(sess, "application", None)
                    cache = getattr(sess_app, "vision_cache", None) if sess_app is not None else None
                    if cache is not None:
                        return cache
        return None

    @staticmethod
    def _resolve_image_narration(application: Any = None) -> Any:
        if application is None:
            return None
        narration = getattr(application, "image_narration", None)
        if narration is not None and callable(getattr(narration, "lookup_window_caption", None)):
            return narration
        messages = getattr(application, "messages", None)
        narration = getattr(messages, "image_narration", None) if messages is not None else None
        if narration is not None and callable(getattr(narration, "lookup_window_caption", None)):
            return narration
        return None

    @staticmethod
    def _resolve_effective_vision_scope(
        *,
        scope_key: str = "",
        group_id: str = "",
        target: Mapping[str, Any] | None = None,
    ) -> str:
        """Resolve the single non-empty isolation scope key for vision cache reads & writes."""
        explicit = str(scope_key or group_id or "").strip()
        if explicit:
            return explicit
        if isinstance(target, Mapping):
            for field_name in ("window_id", "scope_key"):
                val = str(target.get(field_name) or "").strip()
                if val:
                    return val
        return ""

    @staticmethod
    def _observation_matches_scope(raw: Mapping[str, Any], effective_scope: str) -> bool:
        if not effective_scope:
            return False
        obs_scope = str(raw.get("scope_key") or raw.get("group_id") or raw.get("window_id") or "").strip()
        return bool(obs_scope) and obs_scope == effective_scope

    def _subscriber_authorized_for_vision(
        self,
        sub: Any,
        capability: str,
        *,
        effective_scope: str,
        window_id: str = "",
        role_id: str = "",
        user_id: str = "",
    ) -> bool:
        """Fail-closed authorization check for vision event-bus subscribers (ready & lookup)."""
        if not effective_scope:
            return False
        bus = getattr(self.api, "_extension_bus", None)
        if bus is None:
            return False
        from .extension_bus import _check_is_active

        if not _check_is_active(getattr(sub, "is_active", None)):
            return False
        sub_ext_id = str(
            getattr(sub, "owner_extension_id", "") or getattr(sub, "subscriber_id", "") or ""
        ).strip()
        if not sub_ext_id:
            return False
        verified_map = getattr(bus, "_cep_verified_vision_subs", None)
        sub_tok = str(getattr(sub, "token", "") or "").strip()
        if not isinstance(verified_map, Mapping) or not sub_tok:
            return False
        verified_rec = verified_map.get(sub_tok)
        if isinstance(verified_rec, tuple) and len(verified_rec) >= 3:
            rec_ext, bound_token, bound_plugin = verified_rec[0], verified_rec[1], verified_rec[2]
        else:
            rec_ext, bound_token, bound_plugin = verified_rec, "", None
        if rec_ext != sub_ext_id:
            return False
        entry, _ = bus.extensions._active_entry(sub_ext_id)
        if entry is None:
            return False
        if bound_token and not _safe_token_equal(entry.token, str(bound_token)):
            return False
        if bound_plugin is not None and entry.plugin is not bound_plugin:
            return False
        canon_cap = canonical_window_capability(capability)
        if canon_cap not in entry.capabilities:
            return False
        wanted_scopes = {s for s in (effective_scope, str(window_id or "").strip()) if s}
        if entry.plugin is not None:
            try:
                grants = WindowGrants(self.api)
                rows = grants._rows(entry.extension_id)
                for row in rows.values():
                    if not isinstance(row, Mapping):
                        continue
                    if row.get("grant_source") == "auto_default":
                        continue
                    if row.get("plugin_id") != entry.extension_id:
                        continue
                    row_caps = {canonical_window_capability(c) for c in (row.get("capabilities") or ())}
                    if canon_cap not in (entry.capabilities & WINDOW_CAPABILITIES & row_caps):
                        continue
                    selection = row.get("selection")
                    if not isinstance(selection, Mapping):
                        continue
                    try:
                        identity, resolved_win = private_window(self.api, dict(selection))
                    except TaskError:
                        continue
                    if row.get("identity") != digest(identity):
                        continue
                    if role_id and identity.get("role_id") and identity.get("role_id") != role_id:
                        continue
                    if user_id and identity.get("user_id") and identity.get("user_id") != user_id:
                        continue
                    win_id = str(identity.get("window_id") or "").strip()
                    if win_id and win_id in wanted_scopes:
                        return True
            except Exception:
                return False
            return False

        host_grant = bus.extensions.get_grant(entry.extension_id)
        if host_grant is None:
            return False
        if host_grant.granted_capabilities is not None and canon_cap not in host_grant.granted_capabilities:
            return False
        return _nonstar_grant_matches_vision_target(
            host_grant,
            wanted_scopes=wanted_scopes,
            role_id=role_id,
            user_id=user_id,
        )

    def _vision_cache_keys(
        self,
        *,
        effective_scope: str,
        sha256: str = "",
        md5: str = "",
        message_id: str = "",
    ) -> list[str]:
        scope = str(effective_scope or "").strip()
        if not scope:
            return []
        keys: list[str] = []
        if sha256:
            keys.append(f"scope:{scope}:sha256:{sha256.lower()}")
        if md5:
            keys.append(f"scope:{scope}:md5:{md5.lower()}")
        if message_id:
            keys.append(f"scope:{scope}:msg:{message_id}")
        return keys

    def _lookup_local_vision_lru(
        self,
        req: VisionCaptionLookupRequest,
        *,
        effective_scope: str,
    ) -> VisionCaptionResult | None:
        keys = self._vision_cache_keys(
            effective_scope=effective_scope,
            sha256=req.image_sha256,
            md5=req.md5,
            message_id=req.message_id,
        )
        with self._vision_lock:
            for key in keys:
                canonical = self._vision_index.get(key)
                if canonical and canonical in self._vision_lru:
                    self._vision_lru.move_to_end(canonical)
                    return self._vision_lru[canonical]
        return None

    def _store_local_vision_lru(
        self,
        result: VisionCaptionResult,
        *,
        effective_scope: str,
        message_id: str = "",
    ) -> None:
        scope = str(effective_scope or "").strip()
        if not scope:
            return
        canonical = (
            f"scope:{scope}:sha256:{result.sha256}"
            if result.sha256
            else f"scope:{scope}:md5:{result.md5}"
            if result.md5
            else f"scope:{scope}:asset:{result.asset_id or uuid4().hex}"
        )
        index_keys = self._vision_cache_keys(
            effective_scope=scope,
            sha256=result.sha256,
            md5=result.md5,
            message_id=message_id,
        )
        index_keys.append(canonical)
        with self._vision_lock:
            self._vision_lru[canonical] = result
            self._vision_lru.move_to_end(canonical)
            for k in index_keys:
                self._vision_index[k] = canonical
            while len(self._vision_lru) > _VISION_CACHE_MAX_ENTRIES:
                evicted_key, _ = self._vision_lru.popitem(last=False)
                stale_aliases = [alias for alias, target in self._vision_index.items() if target == evicted_key]
                for alias in stale_aliases:
                    self._vision_index.pop(alias, None)

    async def lookup_vision_caption(
        self,
        extension_id: str,
        extension_token: str,
        request: VisionCaptionLookupRequest | Mapping[str, Any],
        *,
        authorization_version: str = "",
        user_id: str = "",
        account_id: str = "",
        role_id: str = "",
        window_id: str = "",
        host_grant_authority: Any = None,
    ) -> VisionCaptionResult:
        """Look up a strictly scope-isolated image caption across host narration and shared CEP caches."""
        try:
            req = VisionCaptionLookupRequest.from_mapping(request)
        except CapabilityValidationError as exc:
            return VisionCaptionResult(hit=False, error_code=exc.code, error_detail=exc.message)

        if req.scope_key and req.group_id and req.scope_key != req.group_id:
            return VisionCaptionResult(
                hit=False,
                error_code=ERROR_INVALID_REQUEST,
                error_detail="conflicting_vision_scope",
            )
        requested_scope = str(req.scope_key or req.group_id or "").strip()
        target, auth_err = self._authorize_capability(
            extension_id=extension_id,
            extension_token=extension_token,
            capability=EXTENSION_CAPABILITY_MEDIA_VISION_READ,
            authorization_version=authorization_version,
            user_id=user_id,
            account_id=account_id,
            role_id=role_id,
            window_id=window_id,
            require_window_target=False,
            requested_scope=requested_scope,
            host_grant_authority=host_grant_authority,
            method_name="lookup_vision_caption",
        )
        if auth_err or target is None:
            return VisionCaptionResult(
                hit=False,
                error_code=ERROR_UNAUTHORIZED,
                error_detail=auth_err or ERROR_UNAUTHORIZED,
            )

        effective_scope = self._resolve_effective_vision_scope(
            scope_key=req.scope_key,
            group_id=req.group_id,
            target=target,
        )
        if not effective_scope:
            return VisionCaptionResult(
                hit=False,
                error_code=ERROR_INVALID_REQUEST,
                error_detail="vision_scope_required",
            )

        query = dict(req.to_cep_query())
        query["scope_key"] = effective_scope
        if req.group_id:
            query["group_id"] = effective_scope
        else:
            query.pop("group_id", None)

        # 1. Real private_companion PrivateImageNarrationService per-window cache (keyed by context.key / window_id).
        narration = self._resolve_image_narration(target.get("application"))
        if narration is not None:
            narration_keys = tuple(dict.fromkeys(
                k for k in (str(target.get("window_id") or window_id or "").strip(), effective_scope) if k
            ))
            for n_key in narration_keys:
                try:
                    nar_hit = await asyncio.to_thread(
                        narration.lookup_window_caption,
                        n_key,
                        sha256=req.image_sha256,
                        message_id=req.message_id,
                    )
                    if isinstance(nar_hit, Mapping) and self._observation_matches_scope(nar_hit, n_key):
                        parsed = VisionCaptionResult.from_cep_observation(nar_hit)
                        if parsed.hit:
                            return parsed
                except Exception as exc:
                    logger.debug("[CEP v2.5] image_narration.lookup_window_caption failed: %s", type(exc).__name__)

        # 2. Optional host vision_cache adapter when explicitly mounted.
        vision_cache = self._resolve_vision_cache(application=target.get("application"))
        if vision_cache is not None:
            lookup_cep = getattr(vision_cache, "lookup_for_cep", None)
            if callable(lookup_cep):
                try:
                    if inspect.iscoroutinefunction(lookup_cep):
                        raw = await lookup_cep(query)
                    else:
                        raw = await asyncio.to_thread(lookup_cep, query)
                        if inspect.isawaitable(raw):
                            raw = await raw
                    if isinstance(raw, Mapping) and self._observation_matches_scope(raw, effective_scope):
                        parsed = VisionCaptionResult.from_cep_observation(raw)
                        if parsed.hit:
                            self._store_local_vision_lru(
                                parsed,
                                effective_scope=effective_scope,
                                message_id=req.message_id,
                            )
                            return parsed
                except Exception as exc:
                    logger.debug("[CEP v2.5] vision_cache.lookup_for_cep failed: %s", type(exc).__name__)
            lookup_asset = getattr(vision_cache, "lookup_asset", None)
            if callable(lookup_asset) and (req.image_sha256 or req.md5):
                try:
                    sig = inspect.signature(lookup_asset)
                    if "scope_key" in sig.parameters or any(
                        p.kind is inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values()
                    ):
                        asset = await asyncio.to_thread(
                            lookup_asset,
                            sha256=req.image_sha256,
                            md5=req.md5,
                            scope_key=effective_scope,
                        )
                    else:
                        asset = await asyncio.to_thread(
                            lookup_asset,
                            sha256=req.image_sha256,
                            md5=req.md5,
                        )
                    if asset is not None:
                        obs = asset.to_observation_dict() if callable(getattr(asset, "to_observation_dict", None)) else None
                        if isinstance(obs, Mapping):
                            asset_scope = str(
                                obs.get("scope_key")
                                or obs.get("group_id")
                                or obs.get("window_id")
                                or getattr(asset, "scope_key", "")
                                or getattr(asset, "group_id", "")
                                or getattr(asset, "window_id", "")
                                or ""
                            ).strip()
                            if asset_scope and asset_scope == effective_scope:
                                merged = {
                                    "found": True,
                                    **obs,
                                    "caption_model_key": getattr(asset, "caption_model_key", ""),
                                    "cached_at": getattr(asset, "received_at", ""),
                                }
                                parsed = VisionCaptionResult.from_cep_observation(merged)
                                if parsed.hit:
                                    self._store_local_vision_lru(
                                        parsed,
                                        effective_scope=effective_scope,
                                        message_id=req.message_id,
                                    )
                                    return parsed
                except Exception:
                    pass

        # 3. Optional CEP v2 bus `vision.caption.lookup` subscribers (strictly gated by media.vision.write & is_active).
        bus = getattr(self.api, "_extension_bus", None)
        if bus is not None:
            events_bus = getattr(bus, "events", None)
            subs: list[Any] = []
            if events_bus is not None:
                by_topic = getattr(events_bus, "_by_topic", None)
                bus_lock = getattr(events_bus, "_lock", None)
                if isinstance(by_topic, Mapping):
                    if bus_lock is not None:
                        with bus_lock:
                            topic_map = by_topic.get("vision.caption.lookup")
                            subs = list(topic_map.values()) if isinstance(topic_map, Mapping) else list(topic_map or ())
                    else:
                        topic_map = by_topic.get("vision.caption.lookup")
                        subs = list(topic_map.values()) if isinstance(topic_map, Mapping) else list(topic_map or ())
            target_win = str(target.get("window_id") or window_id or "").strip()
            target_role = str(target.get("role_id") or role_id or "").strip()
            target_user = str(target.get("user_id") or user_id or "").strip()
            for sub in subs:
                cb = getattr(sub, "callback", None)
                if not callable(cb):
                    continue
                if not self._subscriber_authorized_for_vision(
                    sub,
                    EXTENSION_CAPABILITY_MEDIA_VISION_WRITE,
                    effective_scope=effective_scope,
                    window_id=target_win,
                    role_id=target_role,
                    user_id=target_user,
                ):
                    continue
                try:
                    from .extension_bus import _event_callback_arity, _invoke_with_timeout

                    arity = _event_callback_arity(cb)
                    cb_args = (
                        ("vision.caption.lookup", dict(query))
                        if arity >= 2
                        else (() if arity == 0 else (dict(query),))
                    )
                    raw = await _invoke_with_timeout(cb, *cb_args, timeout_seconds=3.0)
                    if isinstance(raw, Mapping) and self._observation_matches_scope(raw, effective_scope):
                        parsed = VisionCaptionResult.from_cep_observation(raw)
                        if parsed.hit:
                            self._store_local_vision_lru(
                                parsed,
                                effective_scope=effective_scope,
                                message_id=req.message_id,
                            )
                            return parsed
                except Exception:
                    continue

        # 4. Fallback to bridge's strictly scope-isolated shared LRU cache.
        local_hit = self._lookup_local_vision_lru(req, effective_scope=effective_scope)
        if local_hit is not None and local_hit.hit:
            return local_hit

        return VisionCaptionResult(hit=False)

    async def publish_vision_caption(
        self,
        extension_id: str,
        extension_token: str,
        payload: VisionCaptionPublishRequest | Mapping[str, Any],
        *,
        authorization_version: str = "",
        user_id: str = "",
        account_id: str = "",
        role_id: str = "",
        window_id: str = "",
        host_grant_authority: Any = None,
    ) -> dict[str, Any]:
        """Publish a scope-isolated image caption (requires ``media.vision.write`` or host authority)."""
        try:
            req = VisionCaptionPublishRequest.from_mapping(payload)
        except CapabilityValidationError as exc:
            return {
                "ok": False,
                "schema_version": VISION_CAPTION_SCHEMA_VERSION,
                "error_code": exc.code,
                "error_detail": exc.message,
                "deduped": False,
            }

        if req.scope_key and req.group_id and req.scope_key != req.group_id:
            return {
                "ok": False,
                "schema_version": VISION_CAPTION_SCHEMA_VERSION,
                "error_code": ERROR_INVALID_REQUEST,
                "error_detail": "conflicting_vision_scope",
                "deduped": False,
            }
        requested_scope = str(req.scope_key or req.group_id or "").strip()
        target, auth_err = self._authorize_capability(
            extension_id=extension_id,
            extension_token=extension_token,
            capability=EXTENSION_CAPABILITY_MEDIA_VISION_WRITE,
            authorization_version=authorization_version,
            user_id=user_id,
            account_id=account_id,
            role_id=role_id,
            window_id=window_id,
            require_window_target=False,
            requested_scope=requested_scope,
            host_grant_authority=host_grant_authority,
            method_name="publish_vision_caption",
        )
        if auth_err or target is None:
            return {
                "ok": False,
                "schema_version": VISION_CAPTION_SCHEMA_VERSION,
                "error_code": ERROR_UNAUTHORIZED,
                "error_detail": auth_err or ERROR_UNAUTHORIZED,
                "deduped": False,
            }

        effective_scope = self._resolve_effective_vision_scope(
            scope_key=req.scope_key,
            group_id=req.group_id,
            target=target,
        )
        if not effective_scope:
            return {
                "ok": False,
                "schema_version": VISION_CAPTION_SCHEMA_VERSION,
                "error_code": ERROR_INVALID_REQUEST,
                "error_detail": "vision_scope_required",
                "deduped": False,
            }

        # Zero-duplicate-caption guard within the SAME scope only.
        # Only return existing caption details when the caller is also authorized for `media.vision.read`
        # (closing the write-only dedupe read-oracle).
        if not req.overwrite:
            lookup_req = VisionCaptionLookupRequest(
                image_sha256=req.image_sha256,
                md5=req.md5,
                message_id=req.message_id,
                group_id=req.group_id,
                scope_key=effective_scope,
            )
            existing = self._lookup_local_vision_lru(lookup_req, effective_scope=effective_scope)
            if existing is not None and existing.hit and existing.caption:
                can_read_existing = bool(target.get("host_authorized"))
                if not can_read_existing:
                    entry_obj = target.get("entry")
                    if entry_obj is not None and EXTENSION_CAPABILITY_MEDIA_VISION_READ in entry_obj.capabilities:
                        if entry_obj.plugin is not None:
                            _, read_err = self._authorize_capability(
                                extension_id=extension_id,
                                extension_token=extension_token,
                                capability=EXTENSION_CAPABILITY_MEDIA_VISION_READ,
                                authorization_version=authorization_version,
                                user_id=user_id,
                                account_id=account_id,
                                role_id=role_id,
                                window_id=window_id,
                                require_window_target=False,
                                requested_scope=effective_scope,
                                method_name="publish_vision_caption",
                                record_diagnostics=False,
                            )
                            can_read_existing = not read_err
                        else:
                            bus_r = getattr(self.api, "_extension_bus", None)
                            grant_r = bus_r.extensions.get_grant(entry_obj.extension_id) if bus_r is not None else None
                            can_read_existing = bool(
                                grant_r is not None
                                and (
                                    grant_r.granted_capabilities is None
                                    or EXTENSION_CAPABILITY_MEDIA_VISION_READ in grant_r.granted_capabilities
                                )
                            )
                if not can_read_existing:
                    return {
                        "ok": True,
                        "schema_version": VISION_CAPTION_SCHEMA_VERSION,
                        "deduped": True,
                        "deduplicated": True,
                        "stored": False,
                    }
                return {
                    "ok": True,
                    "schema_version": VISION_CAPTION_SCHEMA_VERSION,
                    "deduped": True,
                    "deduplicated": True,
                    "stored": False,
                    "result": existing.to_dict(),
                }

        tags_list = list(req.tags)
        if req.is_sticker and "sticker" not in {t.casefold() for t in tags_list}:
            tags_list.append("sticker")
        if req.is_animated and "animated" not in {t.casefold() for t in tags_list}:
            tags_list.append("animated")

        result = VisionCaptionResult(
            hit=True,
            caption=req.caption,
            tags=tuple(tags_list),
            asset_id=req.asset_id,
            cached_at=_utc_now_iso(),
            source_model=req.source_model or str(extension_id),
            sha256=req.image_sha256,
            md5=req.md5,
            dhash64=req.dhash64,
            caption_status="ready",
        )
        self._store_local_vision_lru(
            result,
            effective_scope=effective_scope,
            message_id=req.message_id,
        )

        # Backfill optional mounted host vision_cache strictly with effective_scope.
        vision_cache = self._resolve_vision_cache(application=target.get("application"))
        if vision_cache is not None and req.image_sha256:
            save_fn = getattr(vision_cache, "save_caption", None)
            if callable(save_fn):
                try:
                    if inspect.iscoroutinefunction(save_fn):
                        await save_fn(
                            req.image_sha256,
                            caption=req.caption,
                            model_key=result.source_model,
                            status="ready",
                            scope_key=effective_scope,
                            message_id=req.message_id,
                        )
                    else:
                        outcome = await asyncio.to_thread(
                            save_fn,
                            req.image_sha256,
                            caption=req.caption,
                            model_key=result.source_model,
                            status="ready",
                            scope_key=effective_scope,
                            message_id=req.message_id,
                        )
                        if inspect.isawaitable(outcome):
                            await outcome
                except Exception:
                    pass

        # Dispatch scope-tagged `vision.caption.ready` strictly to active subscribers
        # authorized for `media.vision.read` on this scope (never leak to unprivileged listeners).
        bus = getattr(self.api, "_extension_bus", None)
        if bus is not None:
            from .extension_bus import _event_callback_arity, _invoke_with_timeout

            event_payload = result.to_image_observation(message_id=req.message_id)
            event_payload["scope_key"] = effective_scope
            target_win = str(target.get("window_id") or window_id or "").strip()
            target_role = str(target.get("role_id") or role_id or "").strip()
            target_user = str(target.get("user_id") or user_id or "").strip()
            if not target_win and not req.group_id and effective_scope:
                target_win = effective_scope
            if target_win:
                event_payload["window_id"] = target_win
            if target_role:
                event_payload["role_id"] = target_role
            if target_user:
                event_payload["user_id"] = target_user
            if req.group_id:
                event_payload["group_id"] = effective_scope
            events_bus = getattr(bus, "events", None)
            ready_subs: list[Any] = []
            if events_bus is not None:
                by_topic = getattr(events_bus, "_by_topic", None)
                bus_lock = getattr(events_bus, "_lock", None)
                if isinstance(by_topic, Mapping):
                    if bus_lock is not None:
                        with bus_lock:
                            topic_map = by_topic.get("vision.caption.ready")
                            ready_subs = list(topic_map.values()) if isinstance(topic_map, Mapping) else list(topic_map or ())
                    else:
                        topic_map = by_topic.get("vision.caption.ready")
                        ready_subs = list(topic_map.values()) if isinstance(topic_map, Mapping) else list(topic_map or ())
            for sub in ready_subs:
                cb = getattr(sub, "callback", None)
                if not callable(cb):
                    continue
                if not self._subscriber_authorized_for_vision(
                    sub,
                    EXTENSION_CAPABILITY_MEDIA_VISION_READ,
                    effective_scope=effective_scope,
                    window_id=target_win,
                    role_id=target_role,
                    user_id=target_user,
                ):
                    continue
                try:
                    arity = _event_callback_arity(cb)
                    cb_args = (
                        ("vision.caption.ready", dict(event_payload))
                        if arity >= 2
                        else (() if arity == 0 else (dict(event_payload),))
                    )
                    await _invoke_with_timeout(cb, *cb_args, timeout_seconds=3.0)
                except Exception:
                    continue

        return {
            "ok": True,
            "schema_version": VISION_CAPTION_SCHEMA_VERSION,
            "deduped": False,
            "deduplicated": False,
            "stored": True,
            "result": result.to_dict(),
        }

    # -----------------------------------------------------------------------
    # Capability 3: media.image.generate (Unified Role Image Routing)
    # -----------------------------------------------------------------------

    def _resolve_native_image_owner(self, application: Any) -> Any:
        if callable(self._image_owner_resolver):
            try:
                owner = self._image_owner_resolver(application)
                if owner is not None:
                    return owner
            except Exception:
                pass

        api_owner_fn = getattr(self.api, "_resolve_native_image_owner", None)
        if callable(api_owner_fn):
            try:
                owner = api_owner_fn(application)
                if owner is not None:
                    return owner
            except Exception:
                pass

        candidates: list[Any] = []
        native_ext = getattr(self.controller, "native_extensions", None)
        if native_ext is not None:
            candidates.append(native_ext)
        native_port = getattr(application, "native_tool_port", None) if application is not None else None
        if native_port is not None:
            candidates.append(native_port)
            candidates.extend(getattr(native_port, "ports", ()) or ())
        for port in candidates:
            for attr in ("image_extension_api", "active_service"):
                getter = getattr(port, attr, None)
                if not callable(getter):
                    continue
                try:
                    svc = getter() if attr == "image_extension_api" else getter("image")
                except Exception:
                    continue
                if svc is None:
                    continue
                provider = getattr(svc, "companion_v2_native", None)
                if callable(provider):
                    svc = provider()
                owner = getattr(svc, "owner", None) or svc
                if owner is not None and callable(getattr(owner, "execute", None)):
                    return owner
        return None

    def _check_image_action(
        self,
        target: Mapping[str, Any],
        owner: Any,
        action: str,
        *,
        check_quota: bool = True,
    ) -> dict[str, Any]:
        """Validate host image provider readiness, per-window output policy, and daily ImageQuotaGate."""
        application = target.get("application")
        context = target.get("context")
        native = getattr(self.controller, "native_extensions", None)
        external = getattr(application, "external", None) if application is not None else None

        if owner is None or not callable(getattr(owner, "execute", None)):
            raise NativeImageError(ERROR_IMAGE_PROVIDER_UNAVAILABLE, unconfirmed=False)

        now_fn = getattr(getattr(application, "tasks", None), "now", None)
        now_dt = now_fn() if callable(now_fn) else datetime.now(timezone.utc)

        if external is not None and context is not None and callable(getattr(external, "is_invokable", None)):
            if not external.is_invokable(action, context, now_dt):
                raise NativeImageError(ERROR_IMAGE_PROVIDER_UNAVAILABLE, unconfirmed=False)

        if native is not None and callable(getattr(native, "declarations", None)):
            declarations = tuple(native.declarations() or ())
            if declarations:
                current = any(
                    getattr(getattr(getattr(d, "descriptor", None), "tool", None), "action", None) == action
                    and native.current_declaration(d.host_tool_id) == d
                    for d in declarations
                )
                if not current:
                    raise NativeImageError("image_operation_disabled", unconfirmed=False)

        runtime = target.get("runtime") or (getattr(application, "runtime", None) if application is not None else None)
        if runtime is not None and context is not None:
            settings = effective_settings(runtime, context)
            denial = image_request_denial(runtime, context, settings)
            if denial:
                raise NativeImageError(str(denial[0]), unconfirmed=False)
            if check_quota:
                image_quota = getattr(getattr(application, "messages", None), "image_quota", None)
                if image_quota is not None and callable(getattr(image_quota, "admit_native", None)):
                    image_quota.admit_native(context, now_dt)
            return dict(settings)
        return {}

    def _can_invoke_image_action(
        self,
        target: Mapping[str, Any],
        owner: Any,
        action: str,
        *,
        check_quota: bool = True,
    ) -> bool:
        try:
            self._check_image_action(target, owner, action, check_quota=check_quota)
            return True
        except (NativeImageError, TaskError):
            return False

    @classmethod
    def _materialize_artifact_path(
        cls,
        owner: Any,
        scope_key: str,
        artifact_id: str,
        record: Mapping[str, Any],
    ) -> str:
        """Resolve a real local file path for a completed native image artifact (host-internal only)."""
        if not artifact_id:
            return ""
        # Support direct artifact_path in receipts from lightweight/custom owners.
        receipt = record.get("receipt") if isinstance(record, Mapping) else None
        if isinstance(receipt, Mapping):
            artifacts = receipt.get("artifacts") or ()
            if artifacts and isinstance(artifacts[0], Mapping):
                direct_path = str(artifacts[0].get("path") or artifacts[0].get("image_path") or "").strip()
                if direct_path:
                    return direct_path

        store = getattr(owner, "store", None)
        if store is None or not callable(getattr(store, "artifact", None)):
            return ""
        try:
            metadata, raw_bytes = store.artifact(scope_key, artifact_id, load_content=True)
        except Exception:
            return ""

        sha = str(metadata.get("sha256") or "").strip().lower()
        media_type = str(metadata.get("media_type") or "").strip()
        ext = image_extension(raw_bytes, media_type)

        media_root = getattr(store, "media_root", None)
        if isinstance(media_root, Path) and len(sha) == 64:
            candidate = media_root / sha[:2] / f"{sha}{ext}"
            if candidate.is_file():
                return str(candidate)

        store_dir = getattr(store, "directory", None)
        if isinstance(store_dir, (str, Path)) and raw_bytes:
            export_dir = Path(store_dir) / "cep_exports"
            export_dir.mkdir(parents=True, exist_ok=True)
            safe_id = re.sub(r"[^A-Za-z0-9_.-]", "_", artifact_id)[:96] or uuid4().hex
            dest = export_dir / f"{safe_id}{ext}"
            if not dest.is_file():
                atomic_write_bytes(dest, raw_bytes, prefix=".cepimg-", suffix=".tmp")
            cls._prune_cep_exports(export_dir, keep=dest)
            return str(dest)
        return ""

    @staticmethod
    def _prune_cep_exports(
        export_dir: Path,
        *,
        keep: Path | None = None,
        max_files: int = 128,
        max_age_seconds: float = 86400.0,
        now: float | None = None,
    ) -> int:
        """Keep ``cep_exports/`` bounded by TTL and file count so disk usage never grows unbounded."""
        if not export_dir.is_dir():
            return 0
        now_ts = time.time() if now is None else float(now)
        keep_name = keep.name if keep is not None else ""
        removed = 0
        survivors: list[tuple[float, Path]] = []
        try:
            entries = list(export_dir.iterdir())
        except OSError:
            return 0
        for item in entries:
            if not item.is_file() or item.name == keep_name:
                continue
            if item.name.startswith(".cepimg-") and item.name.endswith(".tmp"):
                continue
            try:
                mtime = item.stat().st_mtime
            except OSError:
                continue
            if max_age_seconds > 0 and (now_ts - mtime) > max_age_seconds:
                try:
                    item.unlink()
                    removed += 1
                except OSError:
                    pass
                continue
            survivors.append((mtime, item))
        limit = max(0, int(max_files) - (1 if keep_name else 0))
        if len(survivors) > limit:
            survivors.sort(key=lambda pair: (pair[0], pair[1].name))
            for _, victim in survivors[: len(survivors) - limit]:
                try:
                    victim.unlink()
                    removed += 1
                except OSError:
                    pass
        return removed

    @staticmethod
    def _parse_extra_references(raw_refs: Sequence[Mapping[str, Any]]) -> tuple[tuple[ReferenceImage, ...], tuple[str, ...]]:
        allowed_roles = _ALLOWED_EXTRA_REF_ROLES
        max_ref_bytes = 10 * 1024 * 1024
        refs: list[ReferenceImage] = []
        tags: list[str] = []
        for idx, row in enumerate(raw_refs):
            role = str(row.get("role") or "scene").strip().lower()
            if role == "reference":
                role = "scene"
            if role not in allowed_roles:
                raise NativeImageError("invalid_image_reference", unconfirmed=False)
            content = row.get("content")
            sha = str(row.get("sha256") or "").strip().lower()
            if (
                not isinstance(content, (bytes, bytearray))
                or not content
                or len(content) > max_ref_bytes
                or len(sha) != 64
                or hashlib.sha256(content).hexdigest() != sha
            ):
                raise NativeImageError("invalid_image_reference", unconfirmed=False)
            raw_bytes = bytes(content)
            ref = ReferenceImage(f"cep-ext-{idx}", raw_bytes, sha, sha, role)
            try:
                ref.metadata()
            except NativeImageError as exc:
                raise NativeImageError("invalid_image_reference", unconfirmed=False) from exc
            refs.append(ref)
            tags.append(f"extra:{role}")
        return tuple(refs), tuple(tags)

    def list_image_routes(
        self,
        extension_id: str,
        extension_token: str,
        *,
        authorization_version: str = "",
        user_id: str = "",
        account_id: str = "",
        role_id: str = "",
        window_id: str = "",
    ) -> dict[str, Any]:
        """Return redacted configured image routes for authorized ``image.generate`` callers."""
        target, auth_err = self._authorize_capability(
            extension_id=extension_id,
            extension_token=extension_token,
            capability=EXTENSION_CAPABILITY_IMAGE_GENERATE,
            authorization_version=authorization_version,
            user_id=user_id,
            account_id=account_id,
            role_id=role_id,
            window_id=window_id,
            require_window_target=False,
            method_name="list_image_routes",
        )
        if auth_err or target is None:
            return {
                "ok": False,
                "schema_version": ROLE_IMAGE_GENERATE_SCHEMA_VERSION,
                "error_code": ERROR_UNAUTHORIZED,
                "error_detail": auth_err or ERROR_UNAUTHORIZED,
                "default_route": "",
                "routes": [],
            }
        owner = self._resolve_native_image_owner(target.get("application"))
        native_ext = getattr(self.controller, "native_extensions", None)
        catalog = _discover_available_image_routes(native_ext, owner=owner)
        return {
            "ok": True,
            "schema_version": ROLE_IMAGE_GENERATE_SCHEMA_VERSION,
            "default_route": catalog["default_route"],
            "routes": catalog["routes"],
            "aliases": ["auto", "nai", "official"],
        }

    async def generate_role_image(
        self,
        extension_id: str,
        extension_token: str,
        request: RoleImageGenerateRequest | Mapping[str, Any],
        *,
        authorization_version: str = "",
        user_id: str = "",
        account_id: str = "",
        role_id: str = "",
        window_id: str = "",
        materialize_local_path: bool = False,
        host_grant_authority: Any = None,
    ) -> RoleImageGenerateResult:
        """Generate a role-consistent image with unified route selection & reference anchoring.

        Returns ``artifact_id`` as the storage-isolated handle (external extensions read bytes via
        ``read_extension_artifact``); raw host filesystem paths are never returned to extensions.
        """
        try:
            req = RoleImageGenerateRequest.from_mapping(request)
        except CapabilityValidationError as exc:
            return RoleImageGenerateResult(
                ok=False,
                error_code=exc.code,
                error_detail=exc.message,
            )

        clean_kw_role = str(role_id or "").strip()
        clean_req_role = str(req.role_id or "").strip()
        if clean_kw_role and clean_req_role and clean_kw_role != clean_req_role:
            return RoleImageGenerateResult(
                ok=False,
                error_code=ERROR_INVALID_REQUEST,
                error_detail="role_id_mismatch",
            )
        effective_role_id = clean_kw_role or clean_req_role
        target, auth_err = self._authorize_capability(
            extension_id=extension_id,
            extension_token=extension_token,
            capability=EXTENSION_CAPABILITY_IMAGE_GENERATE,
            authorization_version=authorization_version,
            user_id=user_id,
            account_id=account_id,
            role_id=effective_role_id,
            window_id=window_id,
            require_window_target=True,
            method_name="generate_role_image",
        )
        if auth_err or target is None:
            return RoleImageGenerateResult(
                ok=False,
                error_code=ERROR_UNAUTHORIZED,
                error_detail=auth_err or ERROR_UNAUTHORIZED,
            )

        application = target.get("application")
        context = target.get("context")
        owner = self._resolve_native_image_owner(application)
        if owner is None or not callable(getattr(owner, "execute", None)):
            return RoleImageGenerateResult(
                ok=False,
                error_code=ERROR_IMAGE_PROVIDER_UNAVAILABLE,
                error_detail="image_provider_unavailable",
                retryable=True,
            )

        native_ext = getattr(self.controller, "native_extensions", None)
        catalog = _discover_available_image_routes(native_ext, owner=owner)
        requested_route_norm = normalize_preferred_image_route(req.preferred_route)
        resolved_route = select_role_image_route(
            req.preferred_route,
            catalog["routes"],
            default_route=catalog["default_route"],
        )

        # Determine route string passed to ImageInvocation parameters (only set when caller asked for a specific route,
        # or when alias like "official" resolved to a concrete route ID).
        invocation_preferred_route = ""
        if requested_route_norm:
            invocation_preferred_route = resolved_route or requested_route_norm
            try:
                invocation_preferred_route = normalize_preferred_route(invocation_preferred_route)
            except NativeImageError as exc:
                return RoleImageGenerateResult(ok=False, error_code=ERROR_INVALID_REQUEST, error_detail=exc.code)

        origin_key = str(
            getattr(context, "key", "") or target.get("window_id") or f"cep-role:{req.role_id}"
        ).strip()
        if context is not None:
            scope_str = native_image_scope_key(json.loads(encode(context)))
        else:
            scope_str = "cep-scope-" + digest([str(extension_id), req.role_id, origin_key])

        req_id = req.request_id or f"req-{uuid4().hex[:16]}"
        op_key = "cep-role-img-" + digest([str(extension_id), origin_key, req_id, req.attempt])

        is_idempotent_replay = False
        owner_store = getattr(owner, "store", None)
        by_request_fn = getattr(owner_store, "by_request", None) if owner_store is not None else None
        if req.request_id and callable(by_request_fn):
            try:
                existing_op = by_request_fn(scope_str, op_key)
                if isinstance(existing_op, Mapping) and existing_op.get("id"):
                    is_idempotent_replay = True
            except Exception:
                is_idempotent_replay = False

        try:
            settings = self._check_image_action(
                target,
                owner,
                "image.generate",
                check_quota=not is_idempotent_replay,
            )
            extra_refs, extra_tags = self._parse_extra_references(req.extra_references)
            char_refs: tuple[ReferenceImage, ...] = ()
            char_tags: tuple[str, ...] = ()
            want_character = bool(req.include_identity_refs or req.include_daily_outfit_ref)
            supports_edit = _route_supports_edit(owner, invocation_preferred_route, catalog["routes"])

            if extra_refs and not supports_edit:
                raise NativeImageError("unsupported_image_operation", unconfirmed=False)

            if want_character:
                if supports_edit and self._can_invoke_image_action(target, owner, "image.edit", check_quota=not is_idempotent_replay):
                    char_refs, char_tags = await asyncio.to_thread(
                        _load_role_character_references,
                        target,
                        include_identity_refs=req.include_identity_refs,
                        include_daily_outfit_ref=req.include_daily_outfit_ref,
                    )

            merged_refs: list[ReferenceImage] = []
            merged_tags: list[str] = []
            seen_digests: set[str] = set()
            ref_cap = MAX_REFERENCE_IMAGES
            for ref_item, tag_item in ((*zip(char_refs, char_tags), *zip(extra_refs, extra_tags))):
                if len(merged_refs) >= ref_cap:
                    break
                raw_sha = getattr(ref_item, "sha256", "")
                if not raw_sha:
                    ref_digest = getattr(ref_item, "digest", None)
                    raw_sha = getattr(ref_digest, "sha256", "") if ref_digest is not None else ""
                sha = str(raw_sha or "").strip().lower()
                if sha and sha in seen_digests:
                    continue
                if sha:
                    seen_digests.add(sha)
                merged_refs.append(ref_item)
                merged_tags.append(tag_item)
            all_refs = tuple(merged_refs)
            refs_attached = tuple(merged_tags)
            auto_character_edit = bool(char_refs and not extra_refs)
            operation = "edit" if all_refs else "generate"
            if operation == "edit" and not invocation_preferred_route:
                edit_route = _first_edit_route_id(owner, catalog["routes"])
                if edit_route:
                    resolved_route = edit_route
            action = "image." + operation
            if operation == "edit":
                settings = self._check_image_action(
                    target,
                    owner,
                    action,
                    check_quota=not is_idempotent_replay,
                )

            ref_roles = tuple(item.role for item in all_refs)
            arguments: dict[str, Any] = {
                "prompt": req.scene_prompt,
                "negative_prompt": req.negative_prompt,
                "subject_mode": "character" if want_character else ("edit_preserve" if all_refs else "scene_only"),
            }
            params: dict[str, Any] = {}
            if req.aspect_ratio:
                params["aspect_ratio"] = req.aspect_ratio
            if invocation_preferred_route:
                params["preferred_route"] = invocation_preferred_route
                arguments["preferred_route"] = invocation_preferred_route

            intent = resolve_image_subject_intent(arguments, action, settings, reference_roles=ref_roles)
            prompts = apply_prompts(arguments, action, settings, reference_roles=ref_roles)
            nai_style = settings.get("style_prompt", "") if settings.get("apply_style_prompt_to_nai") else ""
            nai_prompts = apply_prompts(
                arguments,
                action,
                {**settings, "style": "custom", "style_prompt": nai_style},
                reference_roles=ref_roles,
            )
            nai_neg, nai_neg_mode = resolve_nai_negative_prompt(arguments, action, settings)

            envelope: dict[str, Any] = {
                "extension_request": True,
                "cep_capability": EXTENSION_CAPABILITY_IMAGE_GENERATE,
                "caller_tag": req.caller_tag or str(extension_id),
                "role_id": req.role_id,
                "extension_model": req.model,
                "action": action,
                "arguments": arguments,
                "image_intent": {
                    k: intent[k] for k in ("subject_mode", "preserve_source_style", "allow_fallback_references")
                },
                "image_prompt": {"positive": prompts["prompt"], "negative": prompts["negative_prompt"]},
                "nai_prompt": {"positive": nai_prompts["prompt"], "negative": nai_neg, "negative_mode": nai_neg_mode},
                "refs_attached": list(refs_attached),
            }
            if invocation_preferred_route:
                envelope["preferred_route"] = invocation_preferred_route
            if auto_character_edit:
                envelope["auto_character_edit"] = True

            invocation = ImageInvocation(
                scope_key=scope_str,
                request_id=op_key,
                invocation_id=op_key,
                origin_key=origin_key,
                operation=operation,
                prompt=req.scene_prompt,
                negative_prompt=req.negative_prompt,
                parameters=params,
                reference_ids=tuple(r.reference_id for r in all_refs),
                envelope=envelope,
            )
        except (NativeImageError, TaskError) as exc:
            code = getattr(exc, "code", ERROR_IMAGE_GENERATION_FAILED)
            return RoleImageGenerateResult(
                ok=False,
                route_used=resolved_route,
                refs_attached=(),
                error_code=code if _SAFE_CODE_RE.match(str(code)) else ERROR_IMAGE_GENERATION_FAILED,
                retryable=code in {ERROR_IMAGE_PROVIDER_UNAVAILABLE, "unsupported_image_operation"},
                error_detail=str(code),
            )

        image_quota = getattr(getattr(application, "messages", None), "image_quota", None)
        quota_state: dict[str, Any] = {"reserved": False, "reservation": None}

        def _reserve_quota_once() -> None:
            if quota_state["reserved"] or is_idempotent_replay:
                return
            if image_quota is None or context is None:
                return
            now_fn = getattr(getattr(application, "tasks", None), "now", None)
            now_dt = now_fn() if callable(now_fn) else datetime.now(timezone.utc)
            if callable(getattr(image_quota, "reserve_extension_image", None)):
                quota_state["reservation"] = image_quota.reserve_extension_image(context, now_dt)
            elif callable(getattr(image_quota, "admit_native", None)):
                image_quota.admit_native(context, now_dt)
            quota_state["reserved"] = True

        def _release_quota_slot() -> None:
            reservation = quota_state.get("reservation")
            if reservation is not None and image_quota is not None:
                release_fn = getattr(image_quota, "release_extension_image", None)
                if callable(release_fn):
                    try:
                        release_fn(reservation)
                    except Exception:
                        pass
                quota_state["reservation"] = None
                quota_state["reserved"] = False

        async def _before_dispatch() -> None:
            if context is not None and native_ext is not None:
                guard = getattr(native_ext, "role_guard", None)
                if callable(guard):
                    await guard(context.scope, context.role_binding)
            self._check_image_action(target, owner, action, check_quota=False)
            _reserve_quota_once()

        try:
            record = await owner.execute(invocation, references=all_refs, before_dispatch=_before_dispatch)
        except (NativeImageError, TaskError) as exc:
            if not getattr(exc, "unconfirmed", False):
                _release_quota_slot()
            code = getattr(exc, "code", ERROR_IMAGE_GENERATION_FAILED)
            return RoleImageGenerateResult(
                ok=False,
                route_used=resolved_route,
                refs_attached=refs_attached,
                error_code=code if _SAFE_CODE_RE.match(str(code)) else ERROR_IMAGE_GENERATION_FAILED,
                error_detail=str(code),
            )
        except (sqlite3.Error, OSError) as exc:
            _release_quota_slot()
            return RoleImageGenerateResult(
                ok=False,
                route_used=resolved_route,
                refs_attached=refs_attached,
                error_code="image_receipt_unavailable",
                error_detail=type(exc).__name__,
            )
        except Exception as exc:
            _release_quota_slot()
            return RoleImageGenerateResult(
                ok=False,
                route_used=resolved_route,
                refs_attached=refs_attached,
                error_code=ERROR_IMAGE_GENERATION_FAILED,
                error_detail=type(exc).__name__,
            )

        state = str(record.get("state") or "") if isinstance(record, Mapping) else ""
        # Keep the reserved quota slot for confirmed success, in-flight states, AND "unknown"
        # (possibly-billed post-dispatch errors). Only refund on definitively non-executed failures.
        if state in ("succeeded", "prepared", "dispatching", "pending", "unknown"):
            if not is_idempotent_replay and not quota_state["reserved"]:
                try:
                    _reserve_quota_once()
                except TaskError:
                    pass
        else:
            _release_quota_slot()
        receipt = record.get("receipt") if isinstance(record, Mapping) and isinstance(record.get("receipt"), Mapping) else {}
        backend_info = receipt.get("backend") if isinstance(receipt.get("backend"), Mapping) else {}
        route_used = str(
            backend_info.get("route_id")
            or backend_info.get("route")
            or backend_info.get("backend")
            or resolved_route
            or ""
        ).strip()
        model_used = str(backend_info.get("model") or "").strip()

        if state == "succeeded":
            artifacts = receipt.get("artifacts") or ()
            artifact_id = (
                str(artifacts[0].get("artifact_id") or "")
                if artifacts and isinstance(artifacts[0], Mapping)
                else ""
            )
            bus = getattr(self.api, "_extension_bus", None)
            allow_local_path = bool(
                materialize_local_path
                and host_grant_authority is not None
                and bus is not None
                and bus.extensions._is_host_authorized(host_grant_authority)
            )
            image_path = (
                await asyncio.to_thread(
                    self._materialize_artifact_path,
                    owner,
                    scope_str,
                    artifact_id,
                    record,
                )
                if allow_local_path
                else ""
            )
            return RoleImageGenerateResult(
                ok=True,
                image_path=image_path,
                route_used=route_used,
                refs_attached=refs_attached,
                error_code="",
                artifact_id=artifact_id,
                status="completed",
                model=model_used,
                retryable=False,
            )

        if state in ("prepared", "dispatching", "pending"):
            return RoleImageGenerateResult(
                ok=True,
                image_path="",
                route_used=route_used,
                refs_attached=refs_attached,
                error_code="",
                status="accepted",
                model=model_used,
                retryable=False,
            )

        raw_err = str(record.get("error") or "") if isinstance(record, Mapping) else ""
        safe_err = raw_err if _SAFE_CODE_RE.match(raw_err) else ERROR_IMAGE_GENERATION_FAILED
        return RoleImageGenerateResult(
            ok=False,
            image_path="",
            route_used=route_used,
            refs_attached=refs_attached,
            error_code=safe_err,
            status=state or "failed",
            model=model_used,
            retryable=state == "failed",
            error_detail=safe_err,
        )


class CepCapabilitiesBridgeMixin:
    """Zero-collision mixin binding CEP v2.5 capabilities onto ``UnifiedCompanionExtensionAPI``."""

    @property
    def cep_capabilities(self) -> CepCapabilitiesBridge:
        bridge = getattr(self, "_cep_capabilities_bridge", None)
        if bridge is None:
            bridge = CepCapabilitiesBridge(self)
            setattr(self, "_cep_capabilities_bridge", bridge)
        return bridge

    async def decision_infer(
        self,
        extension_id: str,
        extension_token: str,
        request: DecisionInferRequest | Mapping[str, Any],
        *,
        authorization_version: str = "",
        user_id: str = "",
        account_id: str = "",
        role_id: str = "",
        window_id: str = "",
    ) -> dict[str, Any]:
        return (
            await self.cep_capabilities.decision_infer(
                extension_id,
                extension_token,
                request,
                authorization_version=authorization_version,
                user_id=user_id,
                account_id=account_id,
                role_id=role_id,
                window_id=window_id,
            )
        ).to_dict()

    async def lookup_vision_caption(
        self,
        extension_id: str,
        extension_token: str,
        request: VisionCaptionLookupRequest | Mapping[str, Any],
        *,
        authorization_version: str = "",
        user_id: str = "",
        account_id: str = "",
        role_id: str = "",
        window_id: str = "",
        host_grant_authority: Any = None,
    ) -> dict[str, Any]:
        return (
            await self.cep_capabilities.lookup_vision_caption(
                extension_id,
                extension_token,
                request,
                authorization_version=authorization_version,
                user_id=user_id,
                account_id=account_id,
                role_id=role_id,
                window_id=window_id,
                host_grant_authority=host_grant_authority,
            )
        ).to_dict()

    async def publish_vision_caption(
        self,
        extension_id: str,
        extension_token: str,
        payload: VisionCaptionPublishRequest | Mapping[str, Any],
        *,
        authorization_version: str = "",
        user_id: str = "",
        account_id: str = "",
        role_id: str = "",
        window_id: str = "",
        host_grant_authority: Any = None,
    ) -> dict[str, Any]:
        return await self.cep_capabilities.publish_vision_caption(
            extension_id,
            extension_token,
            payload,
            authorization_version=authorization_version,
            user_id=user_id,
            account_id=account_id,
            role_id=role_id,
            window_id=window_id,
            host_grant_authority=host_grant_authority,
        )

    async def generate_role_image(
        self,
        extension_id: str,
        extension_token: str,
        request: RoleImageGenerateRequest | Mapping[str, Any],
        *,
        authorization_version: str = "",
        user_id: str = "",
        account_id: str = "",
        role_id: str = "",
        window_id: str = "",
        materialize_local_path: bool = False,
        host_grant_authority: Any = None,
    ) -> dict[str, Any]:
        return (
            await self.cep_capabilities.generate_role_image(
                extension_id,
                extension_token,
                request,
                authorization_version=authorization_version,
                user_id=user_id,
                account_id=account_id,
                role_id=role_id,
                window_id=window_id,
                materialize_local_path=materialize_local_path,
                host_grant_authority=host_grant_authority,
            )
        ).to_dict()

    def list_image_routes(
        self,
        extension_id: str,
        extension_token: str,
        *,
        authorization_version: str = "",
        user_id: str = "",
        account_id: str = "",
        role_id: str = "",
        window_id: str = "",
    ) -> dict[str, Any]:
        return self.cep_capabilities.list_image_routes(
            extension_id,
            extension_token,
            authorization_version=authorization_version,
            user_id=user_id,
            account_id=account_id,
            role_id=role_id,
            window_id=window_id,
        )


__all__ = [
    "CepCapabilitiesBridge",
    "CepCapabilitiesBridgeMixin",
]
