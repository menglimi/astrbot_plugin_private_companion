"""Single unbypassable egress gate enforcing group image safety review across all native send paths.

Every outbound ``Image`` component, image-bearing ``File`` component, and nested
``Node`` / ``Nodes`` forward container targeting a ``ScopeKind.GROUP`` turn with
``conversation.image_review.enable_group_nsfw_private_fallback`` enabled MUST pass
through :func:`enforce_group_image_review_gate` before reaching the platform wire:

1. ``send_message_to_user`` (``astrbot_host/core_reply_native_send.py``)
2. Direct external tool ``event.send(...)`` & ``event.send_streaming(...)`` (``astrbot_host/core_reply.py``)
3. Final assistant replies & managed/unmanaged streaming chunks (``astrbot_host/core_reply.py``)
4. Optional/future direct image-delivery callers via :func:`enforce_group_image_review_gate`

Design invariants:
- **Fail-closed**: Any NSFW/disallowed verdict, uncertain verdict, non-finite or
  below-threshold confidence, timeout, unreadable image payload, missing/stale
  vision provider, excessive forward-node nesting, or unexpected error blocks
  group delivery. Raw pixels never reach the group wire.
- **No split-brain trust**: Different AstrBot platform adapters disagree on
  ``Image``/``File`` field precedence (some transmit ``url`` first, others
  transmit ``file``/``file_`` first). This gate inspects EVERY distinct non-empty
  source field on ``Image`` (``url``/``file``/``path``) and ``File``
  (``url``/``file_``) and blocks the component if ANY distinct source is unsafe
  or unreadable. Receipts are computed solely inside this gate keyed by
  ``(context_key, sha256, mode, sensitivity, min_confidence, custom_prompt_hash)``.
- **Scoped exemptions**: Only owned reaction stickers
  (``_companion_v2_reaction_attachment``) and deferred T2I text cards
  (``_companion_v2_t2i_card``) bypass photo review.
- **Zero overhead on text-only & private turns**: Chains without ``Image``,
  ``File``, ``Node``, or ``Nodes`` short-circuit before touching SQLite config.
"""

from __future__ import annotations

import asyncio
import base64
import binascii
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
import hashlib
import inspect
import io
import logging
import math
import os
from pathlib import Path
import re
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

from astrbot.core.message.components import File, Image, Node, Nodes
from astrbot.core.message.message_event_result import MessageChain

from companion_v2.conversation.media.review import (
    ALLOW,
    BLOCK,
    DEFAULTS,
    DUAL_PROVIDER_FIELD,
    GROUP,
    PROVIDER_FIELD,
    WITHHOLD,
    GroupImageReview,
    ImageReviewConfigurationOwner,
    configuration_fields,
    decide,
    merge_answers,
    parse_answer,
    review_prompt,
    review_settings,
)
from companion_v2.configuration.models import ConfigLayer, ConfigTarget
from companion_v2.conversation.media.models import (
    ImageDecodeBoundsError,
    open_bounded_image,
)
from companion_v2.decision.prompt import (
    IMAGE_REVIEW_RUBRIC_CHOICES,
    image_review_rubric_question,
    render_image_review_rubric_state,
)
from companion_v2.execution.models import TaskContext, digest
from companion_v2.foundation.refs import ScopeKind

from .core_reply import CORE_REPLY_CONTEXT_EXTRA
from .core_reply_media_delivery import _renders


logger = logging.getLogger(__name__)

T2I_CARD_ATTR = "_companion_v2_t2i_card"
REVIEW_RECEIPT_ATTR = "_companion_v2_image_review_verdict"
_MAX_IMAGE_BYTES = 20 * 1024 * 1024
_MAX_CONTAINER_DEPTH = 8
_SNIFF_HEAD_BYTES = 64
_INVALID_PROVIDER_PLACEHOLDERS = frozenset({"astrbot_first", "auto", "default", "none", "null"})
_CODE_FENCE_RE = re.compile(r"\A```[A-Za-z0-9_+.-]*[ \t]*\r?\n?(.*?)\r?\n?```[ \t]*\Z", re.S)
_WINDOWS_DRIVE_NETLOC_RE = re.compile(r"^[A-Za-z]:$")

_IMAGE_FILE_EXTENSIONS = frozenset({
    ".png", ".jpg", ".jpeg", ".jfif", ".jpe", ".webp", ".gif",
    ".bmp", ".avif", ".tiff", ".tif", ".heic", ".heif", ".ico", ".svg",
})
_NON_IMAGE_SAFE_EXTENSIONS = frozenset({
    ".txt", ".md", ".json", ".yaml", ".yml", ".csv", ".log", ".pdf",
    ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".zip", ".tar",
    ".gz", ".7z", ".rar", ".mp3", ".wav", ".ogg", ".flac", ".m4a",
    ".mp4", ".mkv", ".mov", ".avi", ".py", ".js", ".ts", ".css", ".html",
})
_ISO_IMAGE_BRANDS = (b"avif", b"avis", b"heic", b"heix", b"hevc", b"hevx", b"mif1", b"msf1")


def _windows_extended_path(path: Path) -> str:
    resolved = os.path.abspath(os.fspath(path))
    if os.name == "nt" and not resolved.startswith("\\\\?\\"):
        if resolved.startswith("\\\\"):
            return "\\\\?\\UNC\\" + resolved[2:]
        return "\\\\?\\" + resolved
    return resolved


def _read_local_bytes_bounded(path: Path, *, max_bytes: int = _MAX_IMAGE_BYTES) -> bytes | None:
    """Read a local file with Windows ``\\\\?\\`` long-path safety and a strict size ceiling."""
    try:
        from companion_v2.storage.fs_paths import fs_path
        target: Any = fs_path(path)
    except ImportError:
        target = _windows_extended_path(path)
    with open(target, "rb") as fh:
        data = fh.read(max_bytes + 1)
    if not data or len(data) > max_bytes:
        return None
    return data


def _read_local_head(path: Path, length: int = _SNIFF_HEAD_BYTES) -> bytes | None:
    """Read only the leading magic bytes of a local file (long-path safe)."""
    try:
        from companion_v2.storage.fs_paths import fs_path
        target: Any = fs_path(path)
    except ImportError:
        target = _windows_extended_path(path)
    with open(target, "rb") as fh:
        return fh.read(length)


@dataclass(frozen=True)
class ImageReviewGateVerdict:
    """Immutable audit record for one outbound image evaluated by the group gate."""

    allowed: bool
    decision: str
    label: str
    reason: str
    confidence: float | None = None
    provider_ids: tuple[str, ...] = ()
    sha256: str = ""
    cached: bool = False
    fallback_eligible: bool = False
    private_fallback_sent: bool = False


@dataclass(frozen=True)
class ImageGateOutcome:
    """Result of filtering one outbound MessageChain through the group image gate."""

    message: Any | None
    verdicts: tuple[ImageReviewGateVerdict, ...] = ()
    blocked_count: int = 0
    allowed_count: int = 0
    notice: str = ""

    @property
    def all_blocked(self) -> bool:
        return self.blocked_count > 0 and self.message is None


def _derive_chain(message: Any, parts: list[Any]) -> Any:
    derive = getattr(message, "derive", None)
    return derive(parts) if callable(derive) else MessageChain(chain=parts)


def _is_exempt_image(part: Any) -> bool:
    """Return True only for owned reaction stickers and deferred T2I text cards."""
    if not isinstance(part, Image):
        return True
    if isinstance(getattr(part, "_companion_v2_reaction_attachment", None), Mapping):
        return True
    if bool(getattr(part, T2I_CARD_ATTR, False)):
        return True
    return False


def chain_has_potential_group_review_media(chain: Any, *, _depth: int = 0) -> bool:
    """Fast recursive check (zero I/O) for any non-exempt Image, File, or Node container."""
    if not isinstance(chain, (list, tuple)) or not chain:
        return False
    if _depth > _MAX_CONTAINER_DEPTH:
        return True
    for part in chain:
        if isinstance(part, Image):
            if not _is_exempt_image(part):
                return True
        elif isinstance(part, File):
            return True
        elif isinstance(part, Node):
            if _depth >= _MAX_CONTAINER_DEPTH:
                return True
            if chain_has_potential_group_review_media(getattr(part, "content", None), _depth=_depth + 1):
                return True
        elif isinstance(part, Nodes):
            if _depth >= _MAX_CONTAINER_DEPTH:
                return True
            for child in getattr(part, "nodes", ()) or ():
                if isinstance(child, Node):
                    if chain_has_potential_group_review_media(getattr(child, "content", None), _depth=_depth + 1):
                        return True
                elif chain_has_potential_group_review_media((child,), _depth=_depth + 1):
                    return True
    return False


def _raw_file_path_field(part: File) -> str:
    """Read raw ``File.file_`` directly without invoking AstrBot's blocking ``File.file`` property."""
    raw = getattr(part, "file_", None)
    return raw.strip() if isinstance(raw, str) else ""


def _string_has_image_extension(value: str) -> bool:
    text = value.strip()
    if not text:
        return False
    # Inspect URL path and every query parameter value (catches ?file=nsfw.png).
    lowered = text.casefold()
    base = lowered.split("?", 1)[0].split("#", 1)[0]
    if any(base.endswith(ext) for ext in _IMAGE_FILE_EXTENSIONS):
        return True
    if "?" in text:
        try:
            parsed = urlparse(text)
            path_part = unquote(parsed.path or "").casefold()
            if any(path_part.endswith(ext) for ext in _IMAGE_FILE_EXTENSIONS):
                return True
            for vals in parse_qs(parsed.query, keep_blank_values=False).values():
                for item in vals:
                    cleaned = unquote(item).strip().casefold()
                    if any(cleaned.endswith(ext) for ext in _IMAGE_FILE_EXTENSIONS):
                        return True
        except Exception:
            pass
    return False


def _string_has_known_non_image_extension(value: str) -> bool:
    text = value.strip()
    if not text:
        return False
    base = unquote(text.split("?", 1)[0].split("#", 1)[0]).casefold()
    return any(base.endswith(ext) for ext in _NON_IMAGE_SAFE_EXTENSIONS)


def _magic_looks_like_image(head: bytes | None) -> bool:
    if not head or len(head) < 4:
        return False
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return True
    if head.startswith(b"\xff\xd8\xff"):
        return True
    if head.startswith((b"GIF87a", b"GIF89a")):
        return True
    if len(head) >= 12 and head.startswith(b"RIFF") and head[8:12] == b"WEBP":
        return True
    if head.startswith(b"BM"):
        return True
    if head.startswith((b"II*\x00", b"MM\x00*")):
        return True
    if head.startswith(b"\x00\x00\x01\x00"):
        return True
    if len(head) >= 12 and head[4:8] == b"ftyp" and any(brand in head[8:24] for brand in _ISO_IMAGE_BRANDS):
        return True
    stripped = head.lstrip()
    if stripped.startswith(b"<svg") or (stripped.startswith(b"<?xml") and b"<svg" in head.lower()):
        return True
    return False


def _file_declared_as_image(part: File) -> bool:
    """Return True if File name, raw file_ path, or url declares an image extension."""
    for candidate in (
        getattr(part, "name", None),
        _raw_file_path_field(part),
        getattr(part, "url", None),
    ):
        if isinstance(candidate, str) and _string_has_image_extension(candidate):
            return True
    return False


def _resolve_core_and_context(event: Any) -> tuple[dict | None, Any | None, TaskContext | None]:
    getter = getattr(event, "get_extra", None)
    core = getter(CORE_REPLY_CONTEXT_EXTRA) if callable(getter) else None
    if not isinstance(core, dict):
        return None, None, None
    prepared = core.get("prepared")
    context = prepared.get("context") if isinstance(prepared, Mapping) else None
    if not isinstance(context, TaskContext):
        return core, None, None
    application = core.get("application")
    if application is None:
        tool_session = core.get("_tool_session")
        application = getattr(tool_session, "application", None)
    return core, application, context


def _read_review_config(
    application: Any,
    context: TaskContext,
    core: dict,
) -> tuple[dict[str, Any], tuple[str, str]]:
    """Read effective group image review settings and configured provider IDs."""
    override = core.get("_group_image_review_settings")
    if isinstance(override, Mapping):
        settings = review_settings(override)
        primary = str(override.get("review_provider") or "").strip()
        secondary = str(override.get("review_dual_provider") or "").strip()
        return settings, (primary, secondary)

    messages = getattr(application, "messages", None)
    review = getattr(messages, "image_review", None) if messages is not None else None
    if isinstance(review, GroupImageReview) or (
        review is not None and callable(getattr(review, "settings_for", None))
    ):
        settings = review.settings_for(context)
        providers_fn = getattr(review, "providers", None)
        providers = providers_fn(context) if callable(providers_fn) else ("", "")
        return settings, (str(providers[0] or "").strip(), str(providers[1] or "").strip())

    runtime = getattr(application, "runtime", None)
    if runtime is not None:
        owner = ImageReviewConfigurationOwner(runtime)
        target = ConfigTarget(
            context.scope.installation_id,
            ConfigLayer.WINDOW,
            context.role_binding.role,
            context.scope,
        )
        fields = configuration_fields()
        snapshot = owner.read(target, fields)
        values = {
            key.removeprefix(GROUP + "."): item.value
            for key, item in snapshot.fields.items()
            if key.removeprefix(GROUP + ".") in DEFAULTS
        }
        primary = str(snapshot.fields[PROVIDER_FIELD].value or "").strip()
        secondary = str(snapshot.fields[DUAL_PROVIDER_FIELD].value or "").strip()
        return review_settings(values), (primary, secondary)

    return review_settings({}), ("", "")


def _decode_inline_base64(text: str) -> bytes | None:
    lowered = text.casefold()
    if lowered.startswith("base64://"):
        try:
            raw = base64.b64decode(text[len("base64://"):], validate=False)
            return raw if 0 < len(raw) <= _MAX_IMAGE_BYTES else None
        except (binascii.Error, ValueError):
            return None
    if lowered.startswith("data:") and ";base64," in lowered:
        try:
            idx = lowered.index(";base64,") + len(";base64,")
            raw = base64.b64decode(text[idx:], validate=False)
            return raw if 0 < len(raw) <= _MAX_IMAGE_BYTES else None
        except (binascii.Error, ValueError):
            return None
    return None


def _is_remote_or_inline_uri(text: str) -> bool:
    lowered = text.casefold()
    return lowered.startswith(("base64://", "http://", "https://", "data:"))


def _resolve_local_path(value: object) -> Path | None:
    if not isinstance(value, str):
        return None
    text = value.strip()
    if not text or _is_remote_or_inline_uri(text):
        return None
    if text.casefold().startswith("file://"):
        parsed = urlparse(text)
        raw_path = unquote(parsed.path or "")
        netloc = unquote(parsed.netloc or "")
        if _WINDOWS_DRIVE_NETLOC_RE.match(netloc):
            # Handle 2-slash Windows URI: file://C:/path/to/img.png
            raw_path = f"{netloc}{raw_path}"
        elif netloc and netloc.casefold() != "localhost":
            raw_path = f"//{netloc}{raw_path}"
        elif re.match(r"^/[A-Za-z]:/", raw_path):
            raw_path = raw_path[1:]
        return Path(raw_path) if raw_path else None
    return Path(text)


def _detect_mime(raw: bytes) -> str:
    if raw.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if raw.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if len(raw) >= 12 and raw.startswith(b"RIFF") and raw[8:12] == b"WEBP":
        return "image/webp"
    if raw.startswith((b"GIF87a", b"GIF89a")):
        return "image/gif"
    if raw.startswith(b"BM"):
        return "image/bmp"
    return "image/png"


def _maybe_downscale(raw: bytes, max_dimension: int) -> tuple[bytes, str]:
    mime = _detect_mime(raw)
    try:
        from PIL import Image as PILImage
    except Exception:
        return raw, mime
    try:
        with open_bounded_image(raw, image_module=PILImage) as img:
            width, height = img.size
            if max_dimension <= 0 or max(width, height) <= max_dimension:
                return raw, mime
            resized = img.copy()
            resized.thumbnail((max_dimension, max_dimension))
            out = io.BytesIO()
            fmt = "PNG" if resized.mode in ("RGBA", "LA", "P") else "JPEG"
            if fmt == "JPEG" and resized.mode != "RGB":
                resized = resized.convert("RGB")
            resized.save(out, format=fmt)
            data = out.getvalue()
            if data:
                return data, ("image/png" if fmt == "PNG" else "image/jpeg")
    except ImageDecodeBoundsError:
        raise
    except Exception:
        pass
    return raw, mime


async def _convert_image_via_astrbot(part: Image, *, timeout_seconds: float) -> bytes | None:
    converter = getattr(part, "convert_to_base64", None)
    if not callable(converter):
        return None
    try:
        b64 = await asyncio.wait_for(converter(), timeout=max(2.0, min(timeout_seconds, 10.0)))
        if isinstance(b64, str) and b64.strip():
            encoded = b64.strip()
            if encoded.casefold().startswith("base64://"):
                encoded = encoded[len("base64://"):]
            raw = base64.b64decode(encoded, validate=False)
            if 0 < len(raw) <= _MAX_IMAGE_BYTES:
                return raw
    except Exception:
        return None
    return None


def _canonical_local_key(path: Path) -> str:
    return "path:" + os.path.normcase(os.path.abspath(os.fspath(path)))


async def _extract_all_image_payloads(part: Image, *, timeout_seconds: float) -> list[bytes | None]:
    """Inspect every distinct non-empty source field on ``Image`` (``url``, ``file``, ``path``).

    Different AstrBot platform adapters disagree on precedence (``convert_to_base64``
    uses ``url or file``, while Discord/DingTalk adapters read ``file`` first). Inspecting
    every distinct canonical source closes both forward and reverse split-brain attacks,
    while deduplicating identical local paths (such as ``Image.fromFileSystem`` setting
    both ``file=file:///...`` and ``path=...``) so normal images are only reviewed once.
    """
    raw_url = getattr(part, "url", None)
    url_text = raw_url.strip() if isinstance(raw_url, str) else ""
    raw_file = getattr(part, "file", None)
    file_text = raw_file.strip() if isinstance(raw_file, str) else ""
    raw_path = getattr(part, "path", None)
    path_text = raw_path.strip() if isinstance(raw_path, str) else ""

    sources: list[tuple[str, str]] = []
    for attr, text in (("url", url_text), ("file", file_text), ("path", path_text)):
        if text:
            sources.append((attr, text))

    if not sources:
        return [await _convert_image_via_astrbot(part, timeout_seconds=timeout_seconds)]

    seen_keys: set[str] = set()
    payloads: list[bytes | None] = []
    for attr, text in sources:
        inline = _decode_inline_base64(text)
        if inline is not None:
            key = "b64:" + hashlib.sha256(inline).hexdigest()
            if key in seen_keys:
                continue
            seen_keys.add(key)
            payloads.append(inline)
            continue

        if _is_remote_or_inline_uri(text):
            key = "uri:" + text
            if key in seen_keys:
                continue
            seen_keys.add(key)
            target_part = (
                part
                if (attr == "url" or (attr == "file" and not url_text))
                else Image(file=text, url="")
            )
            payloads.append(await _convert_image_via_astrbot(target_part, timeout_seconds=timeout_seconds))
            continue

        local = _resolve_local_path(text)
        if local is not None:
            key = _canonical_local_key(local)
            if key in seen_keys:
                continue
            seen_keys.add(key)
            try:
                raw = await asyncio.to_thread(_read_local_bytes_bounded, local)
                if raw is not None:
                    payloads.append(raw)
                    continue
            except OSError:
                pass
            target_part = (
                part
                if (attr == "url" or (attr == "file" and not url_text))
                else Image(file=text, url="")
            )
            payloads.append(await _convert_image_via_astrbot(target_part, timeout_seconds=timeout_seconds))
            continue

        key = "raw:" + text
        if key in seen_keys:
            continue
        seen_keys.add(key)
        target_part = (
            part
            if (attr == "url" or (attr == "file" and not url_text))
            else Image(file=text, url="")
        )
        payloads.append(await _convert_image_via_astrbot(target_part, timeout_seconds=timeout_seconds))

    return payloads or [None]


async def _inspect_all_file_payloads(
    part: File,
    *,
    timeout_seconds: float,
) -> list[bytes | None]:
    """Inspect every distinct source field on ``File`` (``url`` AND ``file_``) for image payloads.

    Returns an empty list only when every present source is verified non-image and no
    image extension is declared. Otherwise returns all image-bearing payloads (with
    ``None`` entries representing unreadable/failed image-like sources so the caller
    enforces fail-closed). Never touches AstrBot's blocking ``File.file`` property.

    Different AstrBot adapters disagree on ``File`` precedence (``File.to_dict()`` sends
    ``url`` first, while 9+ adapters call ``await get_file()`` which returns ``file_``
    first), so BOTH ``part.url`` and ``part.file_`` are always inspected independently.
    """
    declared_image = _file_declared_as_image(part)
    raw_url = getattr(part, "url", None)
    url_text = raw_url.strip() if isinstance(raw_url, str) else ""
    raw_local_str = _raw_file_path_field(part)
    name_str = str(getattr(part, "name", "") or "")
    name_declares_image = _string_has_image_extension(name_str)

    seen_keys: set[str] = set()
    payloads: list[bytes | None] = []

    async def _inspect_single_source(text: str, *, is_url_field: bool) -> None:
        if not text:
            return
        source_declares_image = name_declares_image or _string_has_image_extension(text)

        inline = _decode_inline_base64(text)
        if inline is not None:
            key = "b64:" + hashlib.sha256(inline).hexdigest()
            if key in seen_keys:
                return
            seen_keys.add(key)
            if source_declares_image or _magic_looks_like_image(inline[:_SNIFF_HEAD_BYTES]):
                payloads.append(inline)
            return

        if _is_remote_or_inline_uri(text):
            key = "uri:" + text
            if key in seen_keys:
                return
            seen_keys.add(key)
            safe_remote_non_image = (
                not source_declares_image
                and _string_has_known_non_image_extension(text)
                and (not name_str or _string_has_known_non_image_extension(name_str))
            )
            if safe_remote_non_image:
                return
            # Avoid File.get_file(allow_return_url=False) returning part.file_ when both
            # file_ and url are present by using a clean URL-only shadow File.
            use_shadow = (not is_url_field) or bool(raw_local_str)
            target_file = File(name=name_str, file="", url=text) if use_shadow else part
            getter = getattr(target_file, "get_file", None)
            if callable(getter):
                try:
                    resolved_path = await asyncio.wait_for(
                        getter(allow_return_url=False),
                        timeout=max(2.0, min(timeout_seconds, 10.0)),
                    )
                    if isinstance(resolved_path, str) and resolved_path.strip():
                        local = _resolve_local_path(resolved_path)
                        if local is not None:
                            head = await asyncio.to_thread(_read_local_head, local, _SNIFF_HEAD_BYTES)
                            if source_declares_image or _magic_looks_like_image(head):
                                raw = await asyncio.to_thread(_read_local_bytes_bounded, local)
                                payloads.append(raw)
                            return
                except Exception:
                    payloads.append(None)
                    return
            payloads.append(None)
            return

        local = _resolve_local_path(text)
        if local is not None:
            key = _canonical_local_key(local)
            if key in seen_keys:
                return
            seen_keys.add(key)
            try:
                head = await asyncio.to_thread(_read_local_head, local, _SNIFF_HEAD_BYTES)
            except OSError:
                if source_declares_image or declared_image:
                    payloads.append(None)
                return
            if source_declares_image or declared_image or _magic_looks_like_image(head):
                try:
                    raw = await asyncio.to_thread(_read_local_bytes_bounded, local)
                except OSError:
                    raw = None
                payloads.append(raw)
            return

        if source_declares_image or declared_image:
            payloads.append(None)

    await _inspect_single_source(url_text, is_url_field=True)
    await _inspect_single_source(raw_local_str, is_url_field=False)

    if declared_image and not payloads:
        payloads.append(None)
    return payloads


def _provider_id(provider: Any) -> str:
    cfg = getattr(provider, "provider_config", None)
    if isinstance(cfg, Mapping):
        ident = str(cfg.get("id") or "").strip()
        if ident:
            return ident
    meta_fn = getattr(provider, "meta", None)
    if callable(meta_fn):
        try:
            meta = meta_fn()
            ident = meta.get("id") if isinstance(meta, Mapping) else getattr(meta, "id", None)
            if isinstance(ident, str) and ident.strip():
                return ident.strip()
        except Exception:
            pass
    binding = getattr(provider, "binding", None)
    binding_pid = getattr(binding, "provider", None)
    if isinstance(binding_pid, str) and binding_pid.strip():
        return binding_pid.strip()
    for attr in ("provider_id", "identifier", "id"):
        val = getattr(provider, attr, None)
        if isinstance(val, str) and val.strip():
            return val.strip()
    return ""


def _provider_supports_image(provider: Any) -> bool:
    """Empty or unset modalities in AstrBot means the provider supports all modalities."""
    caps = getattr(provider, "capabilities", None)
    if isinstance(caps, (set, frozenset, list, tuple)):
        return "image" in caps
    cfg = getattr(provider, "provider_config", None)
    if isinstance(cfg, Mapping):
        modalities = cfg.get("modalities")
        if modalities is None:
            return True
        if isinstance(modalities, (list, tuple, set, frozenset)):
            return len(modalities) == 0 or "image" in modalities
    return callable(getattr(provider, "text_chat", None))


def _unwrap_router_provider(provider: Any) -> tuple[Any, Any]:
    """Unwrap a V2 ``LocalProvider`` back to ``(astrbot_native_provider, astrbot_context)``."""
    if provider is None:
        return None, None
    native = getattr(provider, "native", None)
    ctx = getattr(provider, "context", None)
    if native is not None and callable(getattr(native, "text_chat", None)):
        return native, ctx
    gen = getattr(provider, "generate", None)
    owner = getattr(gen, "__self__", None)
    if owner is not None:
        owner_native = getattr(owner, "native", None)
        owner_ctx = getattr(owner, "context", None)
        if owner_native is not None and callable(getattr(owner_native, "text_chat", None)):
            return owner_native, owner_ctx or ctx
        if owner_ctx is not None:
            ctx = owner_ctx
    return provider, ctx


def _collect_live_vision_providers(
    application: Any,
    core: dict,
    sender_context: Any,
) -> tuple[dict[str, Any], list[str]]:
    """Discover live vision-capable AstrBot providers across host contexts and V2 router adapters."""
    found: dict[str, Any] = {}
    preferred_order: list[str] = []
    discovered_contexts: list[Any] = []

    def _add(provider: Any, *, pid: str = "") -> None:
        if provider is None:
            return
        unwrapped, ctx = _unwrap_router_provider(provider)
        if ctx is not None:
            discovered_contexts.append(ctx)
        target = unwrapped if callable(getattr(unwrapped, "text_chat", None)) else provider
        if not callable(getattr(target, "text_chat", None)):
            return
        if not _provider_supports_image(provider) and not _provider_supports_image(target):
            return
        ident = (pid or _provider_id(target) or _provider_id(provider)).strip()
        if not ident or ident in found:
            return
        found[ident] = target
        preferred_order.append(ident)

    def _scan_context(ctx: Any) -> None:
        if ctx is None:
            return
        getter = getattr(ctx, "get_all_providers", None)
        providers: Any = ()
        if callable(getter):
            try:
                providers = getter() or ()
            except Exception:
                providers = ()
        if not providers:
            pm = getattr(ctx, "provider_manager", None)
            providers = getattr(pm, "provider_insts", ()) or ()
        if isinstance(providers, Mapping):
            providers = providers.values()
        for inst in providers:
            _add(inst)

    host_contexts = [
        sender_context,
        core.get("astrbot_context"),
        getattr(application, "astrbot_context", None),
        getattr(application, "context", None),
        getattr(getattr(application, "semantic_models", None), "context", None),
    ]
    seen_ctx_ids: set[int] = set()
    for ctx in host_contexts:
        if ctx is None or id(ctx) in seen_ctx_ids:
            continue
        seen_ctx_ids.add(id(ctx))
        _scan_context(ctx)

    router = getattr(application, "router", None) or getattr(getattr(application, "gateway", None), "router", None)
    router_providers = getattr(router, "providers", None)
    if isinstance(router_providers, Mapping):
        for pid, inst in router_providers.items():
            _add(inst, pid=str(pid))

    # Harvest any AstrBot Context discovered from LocalProvider -> AstrBotTextProvider.context
    # so configured review providers not yet in router.providers are still discovered live.
    for ctx in discovered_contexts:
        if ctx is None or id(ctx) in seen_ctx_ids:
            continue
        seen_ctx_ids.add(id(ctx))
        _scan_context(ctx)

    return found, preferred_order


def _resolve_selected_providers(
    application: Any,
    core: dict,
    sender_context: Any,
    context: TaskContext,
    configured_primary: str,
    configured_secondary: str,
    mode: str,
) -> tuple[list[tuple[str, Any]], str | None]:
    """Resolve 1 (single) or 2 (dual) distinct live vision providers; fail-closed if missing."""
    del context
    live_map, live_order = _collect_live_vision_providers(application, core, sender_context)
    if not live_map:
        return [], "未找到可用的在线图片审核视觉模型"

    def _sanitize(raw_id: str, slot_label: str) -> str:
        ident = str(raw_id or "").strip()
        if not ident:
            return ""
        if ident.casefold() in _INVALID_PROVIDER_PLACEHOLDERS:
            logger.warning(
                "[CompanionV2][image_review_gate] 忽略占位符审核模型配置 slot=%s value=%s，回退至在线视觉模型",
                slot_label,
                ident,
            )
            return ""
        if ident not in live_map:
            logger.warning(
                "[CompanionV2][image_review_gate] 审核模型已离线或不存在 slot=%s provider=%s，尝试回退",
                slot_label,
                ident[:120],
            )
            return ""
        return ident

    primary_id = _sanitize(configured_primary, "primary")
    secondary_id = _sanitize(configured_secondary, "secondary")

    # Fallback order for primary: V2 router profile default for conversation.image_review -> first live vision provider.
    if not primary_id:
        router = getattr(application, "router", None) or getattr(getattr(application, "gateway", None), "router", None)
        profiles = getattr(router, "profiles", None)
        if isinstance(profiles, Mapping):
            profile = profiles.get("conversation.image_review")
            cand = str(
                getattr(profile, "default_provider", "")
                or getattr(profile, "provider", "")
                or ""
            ).strip()
            if cand and cand in live_map:
                primary_id = cand
        if not primary_id and live_order:
            primary_id = live_order[0]

    if not primary_id or primary_id not in live_map:
        return [], "未找到可用的图片审核视觉模型"

    selected: list[tuple[str, Any]] = [(primary_id, live_map[primary_id])]
    if mode == "dual":
        if secondary_id and secondary_id != primary_id and secondary_id in live_map:
            selected.append((secondary_id, live_map[secondary_id]))
        else:
            return [], "双模型审核缺少有效的第二视觉审核模型"
    return selected, None


_IMAGE_REVIEW_RUBRIC_TO_LABEL = {
    "pass": "safe",
    "reject_nsfw": "adult_nsfw",
    "reject_artifact": "quality_reject",
    "reject_mismatch": "quality_reject",
}


def _resolve_multimodal_decision_service(application: Any, core: dict, context: TaskContext) -> Any | None:
    """Resolve an enabled multimodal decision service (e.g. gemini_decision) when available."""
    injected = core.get("_group_image_review_decision_service")
    service = injected
    if service is None and application is not None:
        resolver = getattr(application, "laya_decision_resolver", None)
        if callable(resolver):
            try:
                service = resolver(context)
            except Exception:
                service = None
    if service is None:
        return None
    checker = getattr(service, "supports_multimodal_images", None)
    try:
        supported = checker() if callable(checker) else bool(checker)
    except Exception:
        supported = False
    return service if supported else None


async def evaluate_multimodal_image_decision(
    decision_service: Any,
    *,
    image_bytes: bytes,
    mime: str,
    settings: Mapping[str, Any],
    prompt_hint: str = "",
    timeout_seconds: float = 4.0,
) -> dict[str, Any] | None:
    """Run a zero-output-token native-image rubric decision via gemini-decision-1.

    Returns ``{"provider_id", "verdict", "label", "confidence"}`` when confident,
    or ``None`` to fall back silently to the configured VLM review pipeline.
    """
    classify_fn = getattr(decision_service, "classify_questions", None)
    if not callable(classify_fn):
        return None
    sensitivity = str(settings.get("group_nsfw_image_review_sensitivity") or "balanced")
    custom_prompt = str(settings.get("group_nsfw_image_review_custom_prompt") or "")
    threshold = float(settings.get("group_nsfw_image_review_min_confidence", 0.7))
    b64 = base64.b64encode(image_bytes).decode("ascii")
    state = render_image_review_rubric_state(
        sensitivity=sensitivity,
        prompt_hint=prompt_hint,
        custom_prompt=custom_prompt,
    )
    questions = image_review_rubric_question(sensitivity=sensitivity, custom_prompt=custom_prompt)
    try:
        result = await asyncio.wait_for(
            classify_fn(
                state,
                questions,
                logical_source="image_review_gate",
                timeout_seconds=timeout_seconds,
                images=[{"mime_type": mime, "data": b64}],
            ),
            timeout=max(0.5, float(timeout_seconds) + 0.3),
        )
    except asyncio.CancelledError:
        raise
    except Exception as error:
        logger.debug(
            "[CompanionV2][image_review_gate] 多模态判断预审降级至 VLM error_type=%s",
            type(error).__name__,
        )
        return None
    if not isinstance(result, Mapping) or result.get("status") != "ok":
        return None
    answer = (result.get("answers") or {}).get("image_review_verdict")
    if not isinstance(answer, Mapping):
        return None
    verdict = str(answer.get("choice") or "").strip()
    if verdict not in IMAGE_REVIEW_RUBRIC_CHOICES:
        return None
    raw_conf = answer.get("answer_confidence")
    if type(raw_conf) not in (int, float) or isinstance(raw_conf, bool) or not math.isfinite(raw_conf):
        return None
    conf = float(raw_conf)
    if conf < threshold:
        return None
    model_name = str(result.get("model") or "gemini-decision-2").strip()
    mode_name = str(result.get("mode") or "gemini_decision").strip()
    return {
        "provider_id": f"{mode_name}:{model_name}",
        "verdict": verdict,
        "label": _IMAGE_REVIEW_RUBRIC_TO_LABEL[verdict],
        "confidence": conf,
        "used_decision_api": True,
    }


async def _invoke_vision_classifier(
    provider_id: str,
    provider: Any,
    prompt: str,
    data_url: str,
    *,
    timeout_seconds: float,
) -> dict[str, Any]:
    async def _call() -> Any:
        from .aux_llm import safe_aux_text_chat

        try:
            return await safe_aux_text_chat(provider, prompt=prompt, image_urls=[data_url], max_tokens=80)
        except TypeError:
            return await provider.text_chat(prompt=prompt, image_urls=[data_url])

    response = await asyncio.wait_for(_call(), timeout=timeout_seconds)
    raw_text = getattr(response, "completion_text", response)
    if inspect.isawaitable(raw_text):
        raw_text = await raw_text
    text = str(raw_text or "").strip()
    fence = _CODE_FENCE_RE.match(text)
    if fence is not None:
        text = fence.group(1).strip()
    label, confidence = parse_answer(text)
    return {"provider_id": provider_id, "label": label, "confidence": confidence}


async def review_image_bytes_for_group_gate(
    event: Any,
    raw_bytes: bytes | None,
    *,
    source: str,
    sender_context: Any = None,
) -> ImageReviewGateVerdict:
    """Evaluate raw image bytes against the active group image review policy (fail-closed)."""
    core, application, context = _resolve_core_and_context(event)
    if core is None or context is None or context.scope.kind is not ScopeKind.GROUP:
        return ImageReviewGateVerdict(
            allowed=True, decision=ALLOW, label="safe", reason="not_group_scope",
        )

    settings, (primary_id, secondary_id) = _read_review_config(application, context, core)
    if not settings.get("enable_group_nsfw_private_fallback"):
        return ImageReviewGateVerdict(
            allowed=True, decision=ALLOW, label="safe", reason="review_disabled",
        )

    failure_action = settings["group_nsfw_image_review_failure_action"]
    if not raw_bytes:
        decision, _ = decide("unavailable", settings, ran=False)
        return ImageReviewGateVerdict(
            allowed=False,
            decision=decision,
            label="unavailable",
            reason="无法读取待发送图片内容，已按安全策略拦截群聊发送",
            fallback_eligible=(decision == WITHHOLD),
        )

    sha = hashlib.sha256(raw_bytes).hexdigest()
    mode = settings["group_nsfw_image_review_mode"]
    sensitivity = settings["group_nsfw_image_review_sensitivity"]
    threshold = float(settings["group_nsfw_image_review_min_confidence"])
    timeout_seconds = float(settings["group_nsfw_image_review_timeout_seconds"])
    max_dim = int(settings["group_nsfw_image_review_max_dimension"])
    prompt_text = review_prompt(settings)
    receipt_key = (
        context.key,
        sha,
        mode,
        sensitivity,
        f"{threshold:.4f}",
        digest(prompt_text)[:16],
    )
    receipts = core.setdefault("_group_image_review_receipts", {})
    cached = receipts.get(receipt_key)
    if isinstance(cached, ImageReviewGateVerdict):
        return ImageReviewGateVerdict(
            allowed=cached.allowed,
            decision=cached.decision,
            label=cached.label,
            reason=cached.reason,
            confidence=cached.confidence,
            provider_ids=cached.provider_ids,
            sha256=cached.sha256,
            cached=True,
            fallback_eligible=cached.fallback_eligible,
            private_fallback_sent=cached.private_fallback_sent,
        )

    try:
        scaled_bytes, mime = await asyncio.to_thread(_maybe_downscale, raw_bytes, max_dim)
    except ImageDecodeBoundsError:
        decision, _ = decide("unavailable", settings, ran=False)
        return ImageReviewGateVerdict(
            allowed=False,
            decision=decision,
            label="unavailable",
            reason="图片尺寸超出安全审核范围，已按安全策略拦截群聊发送",
            sha256=sha,
            fallback_eligible=(decision == WITHHOLD),
        )
    data_url = f"data:{mime};base64,{base64.b64encode(scaled_bytes).decode('ascii')}"

    custom_classifier = core.get("_group_image_review_classifier")
    answers: list[dict[str, Any]] = []
    providers_used: list[str] = []
    reason = ""

    if callable(custom_classifier):
        try:
            raw_ans = await asyncio.wait_for(
                custom_classifier(
                    prompt=prompt_text,
                    image_bytes=scaled_bytes,
                    data_url=data_url,
                    settings=settings,
                    context=context,
                    source=source,
                ),
                timeout=timeout_seconds,
            )
            ans_list = raw_ans if isinstance(raw_ans, list) else [raw_ans]
            for idx, item in enumerate(ans_list):
                if isinstance(item, Mapping):
                    lbl = str(item.get("label") or "uncertain")
                    conf = float(item.get("confidence", 0.0))
                    pid = str(item.get("provider_id") or f"custom:{idx + 1}")
                else:
                    lbl, conf = parse_answer(str(item or ""))
                    pid = f"custom:{idx + 1}"
                if lbl == "uncertain":
                    reason = "审核模型未能确认画面"
                    break
                if not math.isfinite(conf) or conf < threshold:
                    reason = f"审核置信度 {conf:.2f} 低于阈值 {threshold:.2f}"
                    break
                answers.append({"provider_id": pid, "label": lbl, "confidence": conf})
                providers_used.append(pid)
                if mode == "single" or lbl == "disallowed":
                    break
        except asyncio.CancelledError:
            raise
        except TimeoutError:
            reason = f"审核模型响应超过 {timeout_seconds:g} 秒，已按安全策略拦截"
        except Exception as error:
            reason = f"审核调用异常（{type(error).__name__}），已按安全策略拦截"
    else:
        multimodal_service = _resolve_multimodal_decision_service(application, core, context)
        decision_hit = None
        if multimodal_service is not None:
            prompt_hint = str(core.get("_group_image_review_prompt_hint") or "")
            decision_hit = await evaluate_multimodal_image_decision(
                multimodal_service,
                image_bytes=scaled_bytes,
                mime=mime,
                settings=settings,
                prompt_hint=prompt_hint,
                timeout_seconds=timeout_seconds,
            )
            if decision_hit is not None:
                if decision_hit["label"] == "quality_reject":
                    # Image quality artifacts or prompt mismatches are NOT safety/NSFW
                    # violations and must never be conflated with illegal "disallowed"
                    # labels or short-circuit VLM safety verification.
                    logger.debug(
                        "[CompanionV2][image_review_gate] 多模态预审仅标注画质/匹配项 (%s)，交由安全审图复核",
                        decision_hit.get("verdict"),
                    )
                    decision_hit = None
                else:
                    answers.append({
                        "provider_id": decision_hit["provider_id"],
                        "label": decision_hit["label"],
                        "confidence": decision_hit["confidence"],
                    })
                    providers_used.append(decision_hit["provider_id"])

        need_vlm = (
            decision_hit is None
            or (mode == "dual" and decision_hit["label"] != "disallowed")
        )
        if need_vlm:
            selected, resolve_error = _resolve_selected_providers(
                application, core, sender_context, context, primary_id, secondary_id,
                "single" if (decision_hit is not None and mode == "dual") else mode,
            )
            if resolve_error or not selected:
                reason = resolve_error or "未找到可用的图片审核视觉模型"
            else:
                try:
                    from .token_cache_api import telemetry_storage_scope

                    with telemetry_storage_scope(runtime=getattr(application, "runtime", None)):
                        for pid, inst in selected:
                            answer = await _invoke_vision_classifier(
                                pid, inst, prompt_text, data_url, timeout_seconds=timeout_seconds
                            )
                            conf = float(answer["confidence"])
                            if answer["label"] == "uncertain":
                                reason = "审核模型未能确认画面"
                                break
                            if not math.isfinite(conf) or conf < threshold:
                                reason = f"审核置信度 {conf:.2f} 低于阈值 {threshold:.2f}"
                                break
                            answers.append(answer)
                            providers_used.append(pid)
                            if mode == "single" or answer["label"] == "disallowed":
                                break
                except asyncio.CancelledError:
                    raise
                except TimeoutError:
                    reason = f"审核模型响应超过 {timeout_seconds:g} 秒，已按安全策略拦截"
                except Exception as error:
                    reason = f"审核调用异常（{type(error).__name__}），已按安全策略拦截"

    ran = False
    final_label = "unavailable"
    final_confidence: float | None = None
    final_providers: tuple[str, ...] = tuple(providers_used)

    if mode == "dual" and len(answers) >= 2:
        merged = merge_answers(answers)
        if merged is not None:
            ran = True
            final_label = merged["label"]
            final_confidence = merged["confidence"]
            final_providers = tuple(merged["provider_ids"])
    elif answers and (mode == "single" or answers[0]["label"] in ("adult_nsfw", "disallowed")):
        ran = True
        final_label = answers[0]["label"]
        final_confidence = answers[0]["confidence"]
        final_providers = (answers[0]["provider_id"],)

    decision, decision_reason = decide(final_label, settings, ran=ran)
    allowed = decision == ALLOW
    if not allowed and not reason:
        if final_label in ("adult_nsfw", "disallowed"):
            reason = f"群聊图片审核拦截（{final_label}）"
        else:
            reason = f"群聊图片审核未取得可放行结论（{decision_reason}/{failure_action}）"
    elif allowed:
        reason = "safe"

    verdict = ImageReviewGateVerdict(
        allowed=allowed,
        decision=decision,
        label=final_label,
        reason=reason,
        confidence=final_confidence,
        provider_ids=final_providers,
        sha256=sha,
        cached=False,
        fallback_eligible=(decision == WITHHOLD),
    )
    receipts[receipt_key] = verdict
    return verdict


def _clone_node_with_content(node: Node, kept_content: list[Any]) -> Node:
    model_copy = getattr(node, "model_copy", None)
    if callable(model_copy):
        return model_copy(update={"content": kept_content})
    return Node(
        content=kept_content,
        id=getattr(node, "id", 0),
        name=getattr(node, "name", ""),
        uin=getattr(node, "uin", "0"),
        seq=getattr(node, "seq", ""),
        time=getattr(node, "time", 0),
    )


def _clone_nodes_with_items(nodes_comp: Nodes, kept_nodes: list[Node]) -> Nodes:
    model_copy = getattr(nodes_comp, "model_copy", None)
    if callable(model_copy):
        return model_copy(update={"nodes": kept_nodes})
    return Nodes(nodes=kept_nodes)


def _node_has_renderable_content(content: list[Any]) -> bool:
    if not content:
        return False
    for item in content:
        if isinstance(item, Node):
            if _node_has_renderable_content(list(getattr(item, "content", ()) or ())):
                return True
        elif isinstance(item, Nodes):
            if any(
                _node_has_renderable_content(list(getattr(child, "content", ()) or ()))
                for child in (getattr(item, "nodes", ()) or ())
            ):
                return True
        elif _renders([item]):
            return True
    return False


async def enforce_group_image_review_gate(
    event: Any,
    message: Any,
    *,
    source: str,
    sender_context: Any = None,
    private_fallback_sender: Callable[[Any, ImageReviewGateVerdict], Awaitable[bool]] | None = None,
) -> ImageGateOutcome:
    """Gate all non-exempt Images, image-bearing Files, and nested Node/Nodes before group send."""
    if message is None:
        return ImageGateOutcome(message=None)
    chain = getattr(message, "chain", None)
    if not isinstance(chain, (list, tuple)) or not chain:
        return ImageGateOutcome(message=message)

    core, application, context = _resolve_core_and_context(event)
    if core is None or context is None or context.scope.kind is not ScopeKind.GROUP:
        return ImageGateOutcome(message=message)

    # Zero SQLite overhead for text-only group messages.
    if not chain_has_potential_group_review_media(chain):
        return ImageGateOutcome(message=message)

    settings, _ = _read_review_config(application, context, core)
    if not settings.get("enable_group_nsfw_private_fallback"):
        return ImageGateOutcome(message=message)

    timeout_seconds = float(settings["group_nsfw_image_review_timeout_seconds"])
    max_images = int(settings["group_nsfw_image_review_max_images"])
    audit_log = core.setdefault("_group_image_review_audit", [])

    verdicts: list[ImageReviewGateVerdict] = []
    counters = {"blocked": 0, "allowed": 0, "reviewed": 0}
    first_block_reason = ""

    def _record_verdict(verdict: ImageReviewGateVerdict) -> None:
        nonlocal first_block_reason
        verdicts.append(verdict)
        audit_log.append({
            "source": source,
            "sha256": verdict.sha256[:16],
            "allowed": verdict.allowed,
            "decision": verdict.decision,
            "label": verdict.label,
            "confidence": verdict.confidence,
            "provider_ids": list(verdict.provider_ids),
            "cached": verdict.cached,
            "private_fallback_sent": verdict.private_fallback_sent,
            "reason": verdict.reason,
        })
        logger.info(
            "[CompanionV2][image_review_gate] source=%s decision=%s label=%s confidence=%s allowed=%s cached=%s sha=%s reason=%s",
            source,
            verdict.decision,
            verdict.label,
            f"{verdict.confidence:.2f}" if verdict.confidence is not None else "none",
            verdict.allowed,
            verdict.cached,
            verdict.sha256[:12] or "none",
            verdict.reason,
        )
        if verdict.allowed:
            counters["allowed"] += 1
        else:
            counters["blocked"] += 1
            if not first_block_reason:
                first_block_reason = verdict.reason

    async def _evaluate_media_part(part: Any, raw_bytes: bytes | None) -> ImageReviewGateVerdict:
        counters["reviewed"] += 1
        if counters["reviewed"] > max_images:
            decision, _ = decide("unavailable", settings, ran=False)
            verdict = ImageReviewGateVerdict(
                allowed=False,
                decision=decision,
                label="unavailable",
                reason=f"单次群聊图片数量超过审核上限（{max_images}）",
                fallback_eligible=(decision == WITHHOLD),
            )
        else:
            verdict = await review_image_bytes_for_group_gate(
                event, raw_bytes, source=source, sender_context=sender_context
            )

        if not verdict.allowed and verdict.fallback_eligible and callable(private_fallback_sender):
            private_sent = False
            try:
                private_sent = bool(await private_fallback_sender(part, verdict))
            except Exception as error:
                logger.warning(
                    "[CompanionV2][image_review_gate] 私聊兜底发送失败 source=%s error_type=%s",
                    source,
                    type(error).__name__,
                )
            if private_sent:
                verdict = ImageReviewGateVerdict(
                    allowed=False,
                    decision=verdict.decision,
                    label=verdict.label,
                    reason=verdict.reason,
                    confidence=verdict.confidence,
                    provider_ids=verdict.provider_ids,
                    sha256=verdict.sha256,
                    cached=verdict.cached,
                    fallback_eligible=verdict.fallback_eligible,
                    private_fallback_sent=True,
                )

        _record_verdict(verdict)
        return verdict

    async def _evaluate_all_payloads(part: Any, payloads: list[bytes | None]) -> bool:
        last_verdict: ImageReviewGateVerdict | None = None
        for raw_bytes in payloads:
            verdict = await _evaluate_media_part(part, raw_bytes)
            if not verdict.allowed:
                return False
            last_verdict = verdict
        if last_verdict is not None:
            try:
                object.__setattr__(part, REVIEW_RECEIPT_ATTR, last_verdict)
            except Exception:
                pass
        return True

    async def _filter_parts(parts: list[Any] | tuple[Any, ...], depth: int) -> list[Any]:
        kept: list[Any] = []
        for part in parts:
            if isinstance(part, Image):
                if _is_exempt_image(part):
                    kept.append(part)
                    continue
                payloads = await _extract_all_image_payloads(part, timeout_seconds=timeout_seconds)
                if await _evaluate_all_payloads(part, payloads):
                    kept.append(part)
            elif isinstance(part, File):
                payloads = await _inspect_all_file_payloads(part, timeout_seconds=timeout_seconds)
                if not payloads:
                    kept.append(part)
                    continue
                if await _evaluate_all_payloads(part, payloads):
                    kept.append(part)
            elif isinstance(part, Node):
                if depth >= _MAX_CONTAINER_DEPTH:
                    decision, _ = decide("unavailable", settings, ran=False)
                    _record_verdict(ImageReviewGateVerdict(
                        allowed=False,
                        decision=decision,
                        label="unavailable",
                        reason="转发消息嵌套层级超过安全审核上限，已按安全策略拦截",
                        fallback_eligible=(decision == WITHHOLD),
                    ))
                    continue
                children = list(getattr(part, "content", ()) or ())
                filtered_children = await _filter_parts(children, depth + 1)
                if _node_has_renderable_content(filtered_children):
                    kept.append(_clone_node_with_content(part, filtered_children))
            elif isinstance(part, Nodes):
                if depth >= _MAX_CONTAINER_DEPTH:
                    decision, _ = decide("unavailable", settings, ran=False)
                    _record_verdict(ImageReviewGateVerdict(
                        allowed=False,
                        decision=decision,
                        label="unavailable",
                        reason="转发消息嵌套层级超过安全审核上限，已按安全策略拦截",
                        fallback_eligible=(decision == WITHHOLD),
                    ))
                    continue
                kept_nodes: list[Any] = []
                for child_node in getattr(part, "nodes", ()) or ():
                    if isinstance(child_node, Node):
                        child_content = list(getattr(child_node, "content", ()) or ())
                        filtered_child_content = await _filter_parts(child_content, depth + 1)
                        if _node_has_renderable_content(filtered_child_content):
                            kept_nodes.append(_clone_node_with_content(child_node, filtered_child_content))
                    else:
                        filtered_other = await _filter_parts([child_node], depth + 1)
                        kept_nodes.extend(filtered_other)
                if kept_nodes:
                    kept.append(_clone_nodes_with_items(part, kept_nodes))
            else:
                kept.append(part)
        return kept

    kept_parts = await _filter_parts(chain, 0)

    if counters["blocked"] == 0:
        return ImageGateOutcome(
            message=message,
            verdicts=tuple(verdicts),
            blocked_count=0,
            allowed_count=counters["allowed"],
        )

    notice = first_block_reason or "群聊图片安全审核未通过，已拦截群聊发送。"
    if not _node_has_renderable_content(kept_parts):
        return ImageGateOutcome(
            message=None,
            verdicts=tuple(verdicts),
            blocked_count=counters["blocked"],
            allowed_count=counters["allowed"],
            notice=notice,
        )

    return ImageGateOutcome(
        message=_derive_chain(message, kept_parts),
        verdicts=tuple(verdicts),
        blocked_count=counters["blocked"],
        allowed_count=counters["allowed"],
        notice=notice,
    )


__all__ = [
    "ImageGateOutcome",
    "ImageReviewGateVerdict",
    "REVIEW_RECEIPT_ATTR",
    "T2I_CARD_ATTR",
    "chain_has_potential_group_review_media",
    "enforce_group_image_review_gate",
    "review_image_bytes_for_group_gate",
]
