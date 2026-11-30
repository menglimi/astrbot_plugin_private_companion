"""Authenticated host API and safe persistence for the custom panel brand icon."""

from __future__ import annotations

import asyncio
import base64
import binascii
from datetime import datetime, timezone
import hashlib
import io
import json
import os
from pathlib import Path
from typing import Any
from uuid import uuid4

from astrbot.api.web import file_response, json_response, request

from companion_v2.execution.models import TaskError
from companion_v2.foundation.outcome import Outcome


PREFIX = "/astrbot_plugin_private_companion"
ICON_ENDPOINT = PREFIX + "/brand-icon"
ICON_META_ENDPOINT = ICON_ENDPOINT + "/meta"
ICON_RESET_ENDPOINT = ICON_ENDPOINT + "/reset"

MAX_ICON_BYTES = 2 * 1024 * 1024
MAX_REQUEST_BODY = ((MAX_ICON_BYTES + 2) // 3) * 4 + 8192
MAX_ICON_DIMENSION = 256
MAX_IMAGE_PIXELS = 25_000_000

ICON_BASE_NAME = "panel_brand_icon"
ICON_META_FILE = "panel_brand_icon.meta.json"
ALLOWED_EXTENSIONS = ("png", "jpg", "webp", "gif")
MIME_TO_EXT = {
    "image/png": "png",
    "image/jpeg": "jpg",
    "image/jpg": "jpg",
    "image/webp": "webp",
    "image/gif": "gif",
}
CANONICAL_MIME = {
    "png": "image/png",
    "jpg": "image/jpeg",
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


def detect_image_magic(raw: bytes) -> tuple[str, str] | None:
    """Inspect real file magic bytes and allow only PNG, JPEG, WEBP, or GIF."""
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


def decode_icon_data_url(data_url: object) -> tuple[bytes, str, str]:
    """Validate and decode a base64 image data URL with real magic-byte verification."""
    if type(data_url) is not str or not data_url.startswith("data:"):
        raise TaskError("brand_icon_invalid", "请选择 PNG、JPG、WebP 或 GIF 图片。")
    header, separator, encoded = data_url.partition(",")
    if not separator or not header.endswith(";base64"):
        raise TaskError("brand_icon_invalid", "图片数据格式无效，请重新选择图片。")
    declared_mime = header[5:].removesuffix(";base64").strip().lower()
    if declared_mime not in MIME_TO_EXT:
        raise TaskError("brand_icon_type_invalid", "仅支持 PNG、JPG、WebP 或 GIF 格式，不支持 SVG 或脚本文件。")
    if not encoded or len(encoded) > ((MAX_ICON_BYTES + 2) // 3) * 4:
        raise TaskError("brand_icon_too_large", "图标文件不能超过 2 MiB。")
    try:
        raw = base64.b64decode(encoded, validate=True)
    except (binascii.Error, ValueError) as error:
        raise TaskError("brand_icon_invalid", "图片 Base64 数据损坏或不完整。") from error
    if not raw:
        raise TaskError("brand_icon_invalid", "图标文件内容为空。")
    if len(raw) > MAX_ICON_BYTES:
        raise TaskError("brand_icon_too_large", "图标文件不能超过 2 MiB。")
    detected = detect_image_magic(raw)
    if detected is None:
        raise TaskError("brand_icon_type_invalid", "文件头校验失败：仅接受真实 PNG、JPG、WebP 或 GIF 图片。")
    detected_mime, ext = detected
    expected_ext = MIME_TO_EXT[declared_mime]
    if ext != expected_ext:
        raise TaskError("brand_icon_type_invalid", "声明的图片格式与文件真实内容不一致。")
    return raw, detected_mime, ext


def process_icon_bytes(raw: bytes, mime: str, ext: str) -> tuple[bytes, str, str]:
    """Verify, optionally resize to <=256x256, and strip EXIF/metadata with Pillow."""
    try:
        from PIL import Image, ImageOps, UnidentifiedImageError  # type: ignore[import-not-found]
    except ImportError:
        return raw, mime, ext

    previous_limit = Image.MAX_IMAGE_PIXELS
    Image.MAX_IMAGE_PIXELS = MAX_IMAGE_PIXELS
    try:
        try:
            with Image.open(io.BytesIO(raw)) as probe:
                probe.verify()
        except (UnidentifiedImageError, Image.DecompressionBombError, OSError, ValueError) as error:
            raise TaskError("brand_icon_invalid", "图片无法解析或已损坏，请更换其他图片。") from error

        with Image.open(io.BytesIO(raw)) as image:
            width, height = image.size
            if width <= 0 or height <= 0 or width * height > MAX_IMAGE_PIXELS:
                raise TaskError("brand_icon_invalid", "图片尺寸超出安全限制。")
            is_animated = bool(getattr(image, "is_animated", False) and getattr(image, "n_frames", 1) > 1)
            if ext == "gif" and is_animated:
                if max(width, height) <= MAX_ICON_DIMENSION:
                    return raw, "image/gif", "gif"
                # Resize animated GIF safely while keeping animation timing.
                frames = []
                durations = []
                frame_count = min(int(getattr(image, "n_frames", 1)), 120)
                resample = getattr(getattr(Image, "Resampling", Image), "LANCZOS")
                for idx in range(frame_count):
                    image.seek(idx)
                    frame = image.convert("RGBA")
                    frame.thumbnail((MAX_ICON_DIMENSION, MAX_ICON_DIMENSION), resample)
                    frames.append(frame)
                    durations.append(int(image.info.get("duration", 80)))
                output = io.BytesIO()
                frames[0].save(
                    output,
                    format="GIF",
                    save_all=True,
                    append_images=frames[1:],
                    duration=durations,
                    loop=int(image.info.get("loop", 0)),
                    optimize=True,
                )
                processed = output.getvalue()
                if processed and len(processed) <= MAX_ICON_BYTES:
                    return processed, "image/gif", "gif"
                return raw, "image/gif", "gif"

            image = ImageOps.exif_transpose(image)
            resample = getattr(getattr(Image, "Resampling", Image), "LANCZOS")
            if max(image.size) > MAX_ICON_DIMENSION:
                image.thumbnail((MAX_ICON_DIMENSION, MAX_ICON_DIMENSION), resample)

            output = io.BytesIO()
            if ext == "jpg":
                clean = image.convert("RGB")
                clean.save(output, format="JPEG", quality=92, optimize=True)
                processed = output.getvalue()
                out_mime, out_ext = "image/jpeg", "jpg"
            elif ext == "webp":
                clean = image.convert("RGBA") if image.mode in ("RGBA", "LA", "PA", "P") else image.convert("RGB")
                clean.save(output, format="WEBP", quality=92, method=4)
                processed = output.getvalue()
                out_mime, out_ext = "image/webp", "webp"
            else:
                clean = image.convert("RGBA") if image.mode in ("RGBA", "LA", "PA", "P") else image.convert("RGB")
                clean.save(output, format="PNG", optimize=True)
                processed = output.getvalue()
                out_mime, out_ext = "image/png", "png"

            if not processed or len(processed) > MAX_ICON_BYTES:
                raise TaskError("brand_icon_too_large", "处理后的图标文件超出 2 MiB 限制。")
            return processed, out_mime, out_ext
    finally:
        Image.MAX_IMAGE_PIXELS = previous_limit


def _atomic_write_bytes(target: Path, payload: bytes) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(f".{target.name}.{uuid4().hex}.tmp")
    try:
        with temporary.open("xb") as stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, target)
    finally:
        try:
            temporary.unlink(missing_ok=True)
        except OSError:
            pass


def _default_meta() -> dict[str, Any]:
    return {
        "custom": False,
        "updated_at": "",
        "mime": "",
        "size": 0,
        "url": "",
        "data_url": "",
    }


class BrandIconStore:
    """Manages atomic icon persistence strictly inside the plugin data directory."""

    def __init__(self, data_root: Path | str):
        self.root = Path(data_root).resolve()

    def _safe_path(self, filename: str) -> Path:
        candidate = (self.root / filename).resolve()
        if candidate.parent != self.root or not candidate.is_relative_to(self.root):
            raise TaskError("brand_icon_unavailable", "invalid brand icon storage path")
        return candidate

    def _icon_path(self, ext: str) -> Path:
        if ext not in ALLOWED_EXTENSIONS:
            raise TaskError("brand_icon_type_invalid", "unsupported icon extension")
        return self._safe_path(f"{ICON_BASE_NAME}.{ext}")

    def _meta_path(self) -> Path:
        return self._safe_path(ICON_META_FILE)

    def _find_existing(self) -> tuple[Path, str, str, dict[str, Any]] | None:
        meta_doc: dict[str, Any] = {}
        meta_path = self._meta_path()
        try:
            raw_meta = meta_path.read_bytes()
            if len(raw_meta) <= 4096:
                parsed = json.loads(raw_meta.decode("utf-8"))
                if type(parsed) is dict:
                    meta_doc = parsed
        except (OSError, UnicodeError, ValueError):
            meta_doc = {}

        candidates: list[str] = []
        recorded_ext = meta_doc.get("ext")
        if type(recorded_ext) is str and recorded_ext in ALLOWED_EXTENSIONS:
            candidates.append(recorded_ext)
        for ext in ALLOWED_EXTENSIONS:
            if ext not in candidates:
                candidates.append(ext)

        for ext in candidates:
            path = self._icon_path(ext)
            try:
                if path.is_file() and not path.is_symlink():
                    raw = path.read_bytes()
                    detected = detect_image_magic(raw)
                    if detected is None or detected[1] != ext or len(raw) > MAX_ICON_BYTES:
                        continue
                    return path, detected[0], ext, meta_doc
            except OSError:
                continue
        return None

    def read_meta(self, *, include_data_url: bool = True) -> dict[str, Any]:
        found = self._find_existing()
        if found is None:
            return _default_meta()
        path, mime, _ext, meta_doc = found
        try:
            raw = path.read_bytes()
            stat = path.stat()
        except OSError:
            return _default_meta()
        updated_at = meta_doc.get("updated_at")
        if type(updated_at) is not str or not updated_at.strip():
            updated_at = datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc).isoformat()
        digest = hashlib.sha256(raw).hexdigest()[:16]
        data_url = f"data:{mime};base64,{base64.b64encode(raw).decode('ascii')}" if include_data_url else ""
        return {
            "custom": True,
            "updated_at": updated_at,
            "mime": mime,
            "size": len(raw),
            "etag": digest,
            "url": f"{ICON_ENDPOINT}?v={digest}",
            "data_url": data_url,
        }

    def read_file(self) -> tuple[Path, str, str] | None:
        found = self._find_existing()
        if found is None:
            return None
        path, mime, _ext, _meta_doc = found
        try:
            raw = path.read_bytes()
        except OSError:
            return None
        etag = hashlib.sha256(raw).hexdigest()[:24]
        return path, mime, etag

    def save_data_url(self, data_url: object) -> dict[str, Any]:
        raw, mime, ext = decode_icon_data_url(data_url)
        processed, out_mime, out_ext = process_icon_bytes(raw, mime, ext)
        target = self._icon_path(out_ext)
        _atomic_write_bytes(target, processed)
        for other_ext in ALLOWED_EXTENSIONS:
            if other_ext == out_ext:
                continue
            try:
                self._icon_path(other_ext).unlink(missing_ok=True)
            except OSError:
                pass
        updated_at = datetime.now(timezone.utc).isoformat()
        digest = hashlib.sha256(processed).hexdigest()[:16]
        meta_payload = (
            json.dumps(
                {
                    "version": 1,
                    "ext": out_ext,
                    "mime": out_mime,
                    "size": len(processed),
                    "updated_at": updated_at,
                    "etag": digest,
                },
                ensure_ascii=False,
                allow_nan=False,
                sort_keys=True,
                separators=(",", ":"),
            )
            + "\n"
        ).encode("utf-8")
        _atomic_write_bytes(self._meta_path(), meta_payload)
        return {
            "ok": True,
            "custom": True,
            "updated_at": updated_at,
            "mime": out_mime,
            "size": len(processed),
            "etag": digest,
            "url": f"{ICON_ENDPOINT}?v={digest}",
            "data_url": f"data:{out_mime};base64,{base64.b64encode(processed).decode('ascii')}",
        }

    def delete(self) -> dict[str, Any]:
        for ext in ALLOWED_EXTENSIONS:
            try:
                self._icon_path(ext).unlink(missing_ok=True)
            except OSError:
                pass
        try:
            self._meta_path().unlink(missing_ok=True)
        except OSError:
            pass
        return {"ok": True, **_default_meta()}


class BrandIconWebAPI:
    """Authenticated Dashboard Web API for customizing the top-left panel brand icon."""

    def __init__(self, controller):
        self.controller = controller
        self._lock = asyncio.Lock()

    def routes(self):
        return [
            (ICON_META_ENDPOINT, self.meta, ["GET"], "Read custom panel brand icon metadata"),
            (ICON_ENDPOINT, self.image, ["GET"], "Read custom panel brand icon binary"),
            (ICON_ENDPOINT, self.upload, ["POST"], "Upload and persist a custom panel brand icon"),
            (ICON_ENDPOINT, self.reset, ["DELETE"], "Restore the default panel brand icon"),
            (ICON_RESET_ENDPOINT, self.reset, ["POST"], "Restore the default panel brand icon via bridge POST"),
        ]

    def _require_identity(self, *, allow_cache_query: bool = False) -> str:
        username = getattr(request, "username", None)
        if (
            type(username) is not str
            or not username.strip()
            or username.startswith("api_key:")
            or len(username.strip()) > 128
        ):
            raise TaskError("dashboard_identity_required", "sign in to the AstrBot Dashboard")
        plugin_name = getattr(request, "plugin_name", None)
        if plugin_name and plugin_name != PREFIX.lstrip("/"):
            raise TaskError("brand_icon_request_invalid", "brand icon endpoint is only available to this plugin")
        query = getattr(request, "query", {}) or {}
        allowed = {"v"} if allow_cache_query else set()
        if set(query.keys()) - allowed:
            raise TaskError("brand_icon_request_invalid", "unexpected query parameters")
        if getattr(self.controller, "_terminated", False):
            raise TaskError("staging_host_terminated", "plugin is stopped")
        return username.strip()

    def _store(self) -> BrandIconStore:
        root = getattr(self.controller, "data_root", None)
        if root is None:
            raise TaskError("brand_icon_unavailable", "the plugin data directory is unavailable")
        return BrandIconStore(root)

    @staticmethod
    def _parse_json_body(raw: bytes) -> dict[str, Any]:
        if len(raw) > MAX_REQUEST_BODY:
            raise TaskError("brand_icon_too_large", "图标请求体超过 2 MiB 限制。")

        def unique(pairs):
            result = {}
            for key, value in pairs:
                if key in result:
                    raise ValueError("duplicate field")
                result[key] = value
            return result

        try:
            doc = json.loads(
                raw.decode("utf-8"),
                object_pairs_hook=unique,
                parse_constant=lambda _: (_ for _ in ()).throw(ValueError("nonfinite value")),
            )
        except (UnicodeError, ValueError, RecursionError) as error:
            raise TaskError("brand_icon_request_invalid", "请求 JSON 格式无效。") from error
        if type(doc) is not dict:
            raise TaskError("brand_icon_request_invalid", "请求内容必须是 JSON 对象。")
        return doc

    async def meta(self):
        from .web_api import outcome_response

        try:
            self._require_identity()
            store = self._store()
            async with self._lock:
                payload = await asyncio.to_thread(store.read_meta, include_data_url=True)
            return json_response(
                outcome_response(Outcome.success(payload)),
                headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"},
            )
        except TaskError as error:
            return outcome_response(Outcome.failed(error.code, str(error)))
        except OSError:
            return outcome_response(Outcome.failed("brand_icon_unavailable", "无法读取自定义图标状态。"))

    async def image(self):
        from .web_api import outcome_response

        try:
            self._require_identity(allow_cache_query=True)
            store = self._store()
            async with self._lock:
                found = await asyncio.to_thread(store.read_file)
            if found is None:
                return json_response(
                    outcome_response(Outcome.failed("brand_icon_not_found", "尚未设置自定义图标。")),
                    status_code=404,
                    headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"},
                )
            path, mime, etag = found
            quoted = f'"{etag}"'
            headers_obj = getattr(request, "headers", None) or {}
            if_none_match = headers_obj.get("if-none-match") or headers_obj.get("If-None-Match") or ""
            resp_headers = {
                "X-Content-Type-Options": "nosniff",
                "Cache-Control": "private, max-age=0, must-revalidate",
                "ETag": quoted,
            }
            if quoted in str(if_none_match):
                return json_response({}, status_code=304, headers=resp_headers)
            return file_response(path, content_type=mime, headers=resp_headers)
        except TaskError as error:
            return outcome_response(Outcome.failed(error.code, str(error)))
        except OSError:
            return outcome_response(Outcome.failed("brand_icon_unavailable", "无法读取自定义图标文件。"))

    async def upload(self):
        from .web_api import outcome_response

        try:
            self._require_identity()
            raw = await request.body()
            doc = self._parse_json_body(raw)
            store = self._store()
            if doc.get("action") == "reset" and set(doc.keys()) == {"action"}:
                async with self._lock:
                    result = await asyncio.to_thread(store.delete)
                return json_response(
                    outcome_response(Outcome.success(result)),
                    headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"},
                )
            if set(doc.keys()) != {"data_url"}:
                raise TaskError("brand_icon_request_invalid", "请求仅接受 data_url 字段。")
            async with self._lock:
                result = await asyncio.to_thread(store.save_data_url, doc["data_url"])
            return json_response(
                outcome_response(Outcome.success(result)),
                headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"},
            )
        except TaskError as error:
            return outcome_response(Outcome.failed(error.code, str(error)))
        except OSError:
            return outcome_response(Outcome.failed("brand_icon_unavailable", "自定义图标保存失败，请检查数据目录权限。"))

    async def reset(self):
        from .web_api import outcome_response

        try:
            self._require_identity()
            store = self._store()
            async with self._lock:
                result = await asyncio.to_thread(store.delete)
            return json_response(
                outcome_response(Outcome.success(result)),
                headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"},
            )
        except TaskError as error:
            return outcome_response(Outcome.failed(error.code, str(error)))
        except OSError:
            return outcome_response(Outcome.failed("brand_icon_unavailable", "恢复默认图标失败，请重试。"))
