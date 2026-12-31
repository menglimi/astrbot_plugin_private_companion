"""Role-scoped graphical interrupt image gallery & sticker library helpers for group repeat v2."""

from __future__ import annotations

import base64
import binascii
import io
import os
from pathlib import Path
import re
from typing import Any
from uuid import uuid4

from PIL import Image, UnidentifiedImageError

from companion_v2.conversation.media.models import (
    MAX_SOURCE_IMAGE_PIXELS,
    ImageDecodeBoundsError,
    open_bounded_image,
)
from companion_v2.conversation.participation import (
    MAX_INTERRUPT_IMAGE_LABEL,
    parse_interrupt_images,
)
from companion_v2.execution.models import TaskError, digest
from companion_v2.foundation.subprocess_kit import atomic_replace_win_safe, unlink_win_safe


MAX_UPLOAD_BYTES = 12 * 1024 * 1024
MAX_UPLOAD_BODY = ((MAX_UPLOAD_BYTES + 2) // 3) * 4 + 16 * 1024
MAX_IMAGE_PIXELS = MAX_SOURCE_IMAGE_PIXELS
MAX_STICKER_CANDIDATES = 60

MIME_TO_EXT = {
    "image/png": "png",
    "image/jpeg": "jpg",
    "image/jpg": "jpg",
    "image/webp": "webp",
    "image/gif": "gif",
}
EXT_TO_MIME = {
    "png": "image/png",
    "jpg": "image/jpeg",
    "jpeg": "image/jpeg",
    "webp": "image/webp",
    "gif": "image/gif",
}
_FORBIDDEN_SNIFF_TOKENS = (
    b"<svg",
    b"<!doctype html",
    b"<html",
    b"<script",
    b"javascript:",
)
_SAFE_FILENAME_RE = re.compile(r"^[a-f0-9-]{8,64}\.(?:png|jpg|jpeg|webp|gif)$")
_SAFE_UPLOAD_ID_RE = re.compile(r"^(?:upload:)?([a-f0-9-]{8,64}(?:\.(?:png|jpg|jpeg|webp|gif))?)$")


def detect_interrupt_image_magic(raw: bytes) -> tuple[str, str] | None:
    """Verify real image magic bytes: strictly PNG, JPEG, WEBP, or GIF."""
    if not isinstance(raw, (bytes, bytearray)) or len(raw) < 12:
        return None
    head = bytes(raw[:512]).lstrip().lower()
    if head.startswith((b"<", b"<?xml")) or any(token in head for token in _FORBIDDEN_SNIFF_TOKENS):
        return None
    if raw.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png", "png"
    if raw.startswith(b"\xff\xd8\xff"):
        return "image/jpeg", "jpg"
    if raw.startswith((b"GIF87a", b"GIF89a")):
        return "image/gif", "gif"
    if raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        return "image/webp", "webp"
    return None


def decode_interrupt_image_data_url(data_url: object) -> tuple[bytes, str, str]:
    """Decode & validate a base64 data URL (PNG/JPG/WEBP/GIF, <= 12 MiB, magic-byte & Pillow verified)."""
    if type(data_url) is not str or not data_url.startswith("data:"):
        raise TaskError("group_repeat_image_invalid", "请选择 PNG、JPG、WebP 或 GIF 图片。")
    header, separator, encoded = data_url.partition(",")
    if not separator or not header.endswith(";base64"):
        raise TaskError("group_repeat_image_invalid", "图片数据格式无效，请重新选择图片。")
    declared_mime = header[5:].removesuffix(";base64").strip().lower()
    if declared_mime not in MIME_TO_EXT:
        raise TaskError(
            "group_repeat_image_type_invalid",
            "仅支持 PNG、JPG、WebP 或 GIF 图片格式。",
        )
    if not encoded or len(encoded) > ((MAX_UPLOAD_BYTES + 2) // 3) * 4:
        raise TaskError("group_repeat_image_too_large", "打断图单张不能超过 12 MiB。")
    try:
        raw = base64.b64decode(encoded, validate=True)
    except (binascii.Error, ValueError) as error:
        raise TaskError("group_repeat_image_invalid", "图片 Base64 数据无效或不完整。") from error
    if not raw:
        raise TaskError("group_repeat_image_invalid", "上传图片内容为空。")
    if len(raw) > MAX_UPLOAD_BYTES:
        raise TaskError("group_repeat_image_too_large", "打断图单张不能超过 12 MiB。")
    detected = detect_interrupt_image_magic(raw)
    if detected is None:
        raise TaskError(
            "group_repeat_image_type_invalid",
            "文件头校验未通过：仅允许真实 PNG、JPG、WebP 或 GIF 图片。",
        )
    detected_mime, ext = detected
    if MIME_TO_EXT[declared_mime] != ext:
        raise TaskError(
            "group_repeat_image_type_invalid",
            "图片声明类型与真实文件头不一致。",
        )
    try:
        with open_bounded_image(raw, image_module=Image) as probe:
            if probe.format not in {"PNG", "JPEG", "WEBP", "GIF"}:
                raise TaskError("group_repeat_image_type_invalid", "仅支持 PNG、JPG、WebP 或 GIF 图片格式。")
            probe.verify()
    except TaskError:
        raise
    except ImageDecodeBoundsError as error:
        raise TaskError("group_repeat_image_invalid", "图片分辨率超出安全限制。") from error
    except (OSError, ValueError, SyntaxError, UnidentifiedImageError, Image.DecompressionBombError) as error:
        raise TaskError("group_repeat_image_invalid", "图片内容损坏或无法解析。") from error
    return raw, detected_mime, ext


def build_thumbnail_data_url(raw: bytes, *, max_edge: int = 160) -> str:
    """Create a crisp LAN-friendly data URL thumbnail (<= 160px) for desktop & mobile browsers."""
    if not raw:
        return ""
    try:
        with open_bounded_image(raw, image_module=Image) as source:
            source.seek(0)
            has_alpha = "A" in source.getbands() or "transparency" in source.info
            preview = source.convert("RGBA" if has_alpha else "RGB")
            preview.thumbnail((max_edge, max_edge), Image.Resampling.LANCZOS)
            out = io.BytesIO()
            if has_alpha:
                preview.save(out, format="PNG", optimize=True)
                mime_type = "image/png"
            else:
                preview.save(out, format="JPEG", quality=80, optimize=True)
                mime_type = "image/jpeg"
        return f"data:{mime_type};base64,{base64.b64encode(out.getvalue()).decode('ascii')}"
    except Exception:
        return ""


def role_interrupt_images_dir(runtime: Any, role_id: str) -> Path:
    """Return the strictly role-isolated upload directory ``repeat_interrupt_images``."""
    cleaned_role = str(role_id or "").strip()
    if not cleaned_role or len(cleaned_role) > 256 or any(ord(ch) < 32 or ord(ch) == 127 for ch in cleaned_role):
        raise TaskError("group_repeat_role_invalid", "缺少有效的角色标识。")
    install_id = str(getattr(runtime, "installation_id", "") or "default")
    token = digest([install_id, cleaned_role])[:32]
    data_root = Path(getattr(runtime, "data_root"))
    return data_root / "roles" / token / "repeat_interrupt_images"


def _validate_safe_filename(filename: object) -> str:
    if type(filename) is not str:
        raise TaskError("group_repeat_image_path_invalid", "图片文件名无效。")
    cleaned = filename.strip()
    if (
        not cleaned
        or "/" in cleaned
        or "\\" in cleaned
        or ".." in cleaned
        or "\x00" in cleaned
        or not _SAFE_FILENAME_RE.fullmatch(cleaned)
    ):
        raise TaskError("group_repeat_image_path_invalid", "图片文件名不符合安全规范。")
    return cleaned


def _resolve_contained_file(upload_dir: Path, filename: str) -> Path:
    safe_name = _validate_safe_filename(filename)
    root = upload_dir.resolve()
    candidate = upload_dir / safe_name
    if candidate.is_symlink():
        raise TaskError("group_repeat_image_path_invalid", "禁止访问符号链接路径。")
    resolved = candidate.resolve()
    try:
        resolved.relative_to(root)
    except ValueError as error:
        raise TaskError("group_repeat_image_path_invalid", "检测到越界路径访问，已拦截。") from error
    if resolved.parent != root:
        raise TaskError("group_repeat_image_path_invalid", "检测到越界路径访问，已拦截。")
    return resolved


def validate_label(label: object) -> str:
    if label is None:
        return ""
    if type(label) is not str:
        raise TaskError("group_repeat_image_invalid", "图片备注必须为文本。")
    cleaned = label.strip()
    if len(cleaned) > MAX_INTERRUPT_IMAGE_LABEL or any(ord(ch) < 32 or ord(ch) == 127 for ch in cleaned):
        raise TaskError(
            "group_repeat_image_invalid",
            f"图片备注不能超过 {MAX_INTERRUPT_IMAGE_LABEL} 字且不能含控制字符。",
        )
    return cleaned


def upload_interrupt_image(
    runtime: Any,
    role_id: str,
    *,
    data_url: object,
    label: object = "",
) -> dict[str, Any]:
    """Validate and atomically store one uploaded interrupt image in the role's private directory."""
    raw, mime_type, ext = decode_interrupt_image_data_url(data_url)
    clean_label = validate_label(label)
    upload_dir = role_interrupt_images_dir(runtime, role_id)
    upload_dir.mkdir(parents=True, exist_ok=True)
    if upload_dir.is_symlink():
        raise TaskError("group_repeat_image_path_invalid", "上传目录路径不安全。")
    image_uuid = uuid4().hex
    filename = f"{image_uuid}.{ext}"
    target = _resolve_contained_file(upload_dir, filename)
    tmp = upload_dir / f".{image_uuid}.{os.getpid()}.tmp"
    try:
        tmp.write_bytes(raw)
        atomic_replace_win_safe(tmp, target)
    finally:
        if tmp.exists():
            try:
                unlink_win_safe(tmp)
            except OSError:
                pass
    preview_url = build_thumbnail_data_url(raw)
    return {
        "id": f"upload:{filename}",
        "filename": filename,
        "path": str(target),
        "source": "upload",
        "label": clean_label,
        "mime_type": mime_type,
        "preview_url": preview_url,
    }


def read_interrupt_image_file(runtime: Any, role_id: str, filename: str) -> dict[str, Any]:
    """Read one role-owned uploaded interrupt image safely (strict path-traversal guard)."""
    upload_dir = role_interrupt_images_dir(runtime, role_id)
    resolved = _resolve_contained_file(upload_dir, filename)
    if not resolved.is_file():
        raise TaskError("group_repeat_image_missing", "找不到对应的打断图文件。")
    raw = resolved.read_bytes()
    detected = detect_interrupt_image_magic(raw)
    ext = resolved.suffix.lstrip(".").lower()
    mime_type = detected[0] if detected else EXT_TO_MIME.get(ext, "application/octet-stream")
    preview_url = build_thumbnail_data_url(raw)
    data_url = f"data:{mime_type};base64,{base64.b64encode(raw).decode('ascii')}"
    return {
        "filename": resolved.name,
        "path": str(resolved),
        "mime_type": mime_type,
        "preview_url": preview_url or data_url,
        "data_url": data_url,
        "raw_bytes": raw,
    }


def delete_interrupt_image(
    runtime: Any,
    role_id: str,
    image_id: str,
    *,
    source: str = "",
    path: str = "",
) -> dict[str, Any]:
    """Delete an uploaded interrupt image OR unlink a sticker/manual entry safely.

    CRITICAL INVARIANT:
    - Original sticker library files and any files outside the role's
      ``repeat_interrupt_images/`` directory are NEVER deleted.
    - Any path traversal attempt is strictly rejected.
    """
    if type(image_id) is not str or not image_id.strip() or len(image_id) > 180:
        raise TaskError("group_repeat_image_path_invalid", "图片标识无效。")
    cleaned_id = image_id.strip()
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in cleaned_id):
        raise TaskError("group_repeat_image_path_invalid", "图片标识含非法字符。")
    if ".." in cleaned_id or "/" in cleaned_id or "\\" in cleaned_id:
        raise TaskError("group_repeat_image_path_invalid", "检测到非法路径字符，已拒绝。")

    cleaned_source = str(source or "").strip().lower()
    if cleaned_source == "sticker" or cleaned_id.startswith("sticker:"):
        return {"id": cleaned_id, "source": "sticker", "unlinked": True, "deleted_file": False}
    if cleaned_source == "manual" or cleaned_id == "legacy":
        return {"id": cleaned_id, "source": "manual", "unlinked": True, "deleted_file": False}

    # Upload deletion: derive safe filename strictly from id (or path basename validated inside upload_dir).
    upload_dir = role_interrupt_images_dir(runtime, role_id)
    filename = ""
    match = _SAFE_UPLOAD_ID_RE.fullmatch(cleaned_id)
    if match:
        candidate_token = match.group(1)
        if "." in candidate_token:
            filename = _validate_safe_filename(candidate_token)
        elif upload_dir.is_dir():
            for ext in ("png", "jpg", "jpeg", "webp", "gif"):
                probe = upload_dir / f"{candidate_token}.{ext}"
                if probe.exists():
                    filename = probe.name
                    break
    elif path:
        if ".." in str(path):
            raise TaskError("group_repeat_image_path_invalid", "检测到越界路径，已拒绝。")
        candidate_path = Path(str(path).strip())
        if upload_dir.exists():
            root = upload_dir.resolve()
            try:
                resolved = candidate_path.resolve()
                resolved.relative_to(root)
                if resolved.parent == root:
                    filename = _validate_safe_filename(resolved.name)
            except (OSError, ValueError):
                raise TaskError("group_repeat_image_path_invalid", "仅允许删除本角色上传目录内的图片。") from None
    else:
        raise TaskError("group_repeat_image_path_invalid", "上传图片标识格式无效。")

    if not filename:
        return {"id": cleaned_id, "source": "upload", "unlinked": True, "deleted_file": False}

    resolved_target = _resolve_contained_file(upload_dir, filename)
    deleted = False
    if resolved_target.is_file():
        unlink_win_safe(resolved_target)
        deleted = True
    return {"id": cleaned_id, "source": "upload", "unlinked": True, "deleted_file": deleted}


def _reaction_file_path(service: Any, owner: str, item_id: str) -> str:
    """Return the on-disk file path of a file-backed reaction, or ``sticker:<id>`` if inline BLOB."""
    try:
        store = getattr(service, "store", None)
        if store is None:
            return f"sticker:{item_id}"
        with store.db() as db:
            row = db.execute(
                "SELECT content FROM items WHERE owner=? AND kind='reaction' AND id=?",
                (owner, item_id),
            ).fetchone()
        if row is not None:
            raw = row[0] if not hasattr(row, "keys") else row["content"]
            if store.is_reaction_file_marker(raw):
                from companion_v2.storage.semantic import REACTION_FILE_MARKER

                rel = bytes(raw)[len(REACTION_FILE_MARKER):].decode("ascii", errors="strict")
                candidate = (store.reaction_media_root / rel).resolve()
                if candidate.is_file():
                    return str(candidate)
    except Exception:
        pass
    return f"sticker:{item_id}"


def list_sticker_candidates(
    application: Any,
    context: Any,
    *,
    role_id: str = "",
    bot_id: str = "",
    limit: int = MAX_STICKER_CANDIDATES,
) -> list[dict[str, Any]]:
    """List role sticker library thumbnails for 1-click selection without re-uploading."""
    service = getattr(application, "semantics", None)
    if service is None or getattr(service, "closed", False):
        return []
    owner = None
    try:
        if context is not None:
            owner = service.ensure_reaction_catalog(context)
        elif role_id and bot_id:
            install_id = str(getattr(application.runtime, "installation_id", "") or "")
            owner = service.ensure_reaction_catalog_for_role(install_id, bot_id, role_id)
    except Exception:
        owner = None
    if not owner:
        return []
    try:
        page, _ = service.store.list_recent_page(
            owner, "reaction", after="", limit=max(1, min(MAX_STICKER_CANDIDATES, int(limit))),
            collection_filter="enabled",
        )
    except Exception:
        return []
    candidates: list[dict[str, Any]] = []
    for item in page or ():
        if not item.get("enabled", True):
            continue
        item_id = str(item.get("id") or "").strip()
        if not item_id:
            continue
        payload = item.get("payload") if isinstance(item.get("payload"), dict) else {}
        label = str(payload.get("name") or payload.get("description") or "").strip()[:MAX_INTERRUPT_IMAGE_LABEL]
        preview_url = ""
        try:
            captured = service.reactions.captured(item)
            frame = captured.frames[0] if getattr(captured, "frames", ()) else captured
            preview_url = build_thumbnail_data_url(frame.content)
        except Exception:
            preview_url = ""
        path = _reaction_file_path(service, owner, item_id)
        candidates.append({
            "id": f"sticker:{item_id}",
            "path": path,
            "source": "sticker",
            "label": label,
            "preview_url": preview_url,
        })
    return candidates


def load_sticker_image_bytes(application: Any, context: Any, sticker_ref: str) -> bytes | None:
    """Load raw bytes for a ``sticker:<id>`` reference without modifying the sticker library."""
    if not isinstance(sticker_ref, str) or not sticker_ref.startswith("sticker:"):
        return None
    item_id = sticker_ref.removeprefix("sticker:").strip()
    if not item_id:
        return None
    service = getattr(application, "semantics", None)
    if service is None or getattr(service, "closed", False):
        return None
    try:
        owner = service.ensure_reaction_catalog(context) if context is not None else None
        if not owner:
            return None
        item = service.store.get(owner, "reaction", item_id)
        captured = service.reactions.captured(item)
        return bytes(captured.content)
    except Exception:
        return None


def build_preview_map(
    raw_images: object,
    *,
    runtime: Any = None,
    role_id: str = "",
    application: Any = None,
    context: Any = None,
) -> dict[str, str]:
    """Generate crisp thumbnail data URLs for the currently configured gallery entries (<= 10)."""
    try:
        entries = parse_interrupt_images(raw_images)
    except Exception:
        return {}
    previews: dict[str, str] = {}
    for entry in entries:
        item_id = str(entry.get("id") or "").strip()
        item_path = str(entry.get("path") or "").strip()
        if not item_id or not item_path:
            continue
        raw_bytes: bytes | None = None
        if item_path.startswith("sticker:"):
            raw_bytes = load_sticker_image_bytes(application, context, item_path)
        else:
            try:
                p = Path(item_path).expanduser()
                if p.is_file() and p.stat().st_size <= MAX_UPLOAD_BYTES:
                    raw_bytes = p.read_bytes()
            except OSError:
                raw_bytes = None
        if raw_bytes:
            thumb = build_thumbnail_data_url(raw_bytes)
            if thumb:
                previews[item_id] = thumb
    return previews
