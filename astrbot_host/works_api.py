"""Dashboard access to role-authored Content works and candidate versions.

The Content extension owns its database.  This endpoint only exposes the
legacy catalogue plus scoped previews, version-bound cover assets and version
adoption to authenticated Dashboard operators.
"""

from __future__ import annotations

import asyncio
import base64
from collections import OrderedDict
import hashlib
from io import BytesIO
import json
import logging
from pathlib import Path
import re
import sqlite3
from threading import Lock
from urllib.parse import urlencode

from astrbot.api.web import request

from companion_v2.content.catalogue import content_database, read_works
from companion_v2.content.models import ContentError
from companion_v2.conversation.content.access import ContentAccess
from companion_v2.conversation.content.cover_assets import ContentCoverService, is_safe_asset_id
from companion_v2.conversation.content.library import catalogue, manuscript
from companion_v2.execution.models import TaskError, digest
from companion_v2.foundation.outcome import Outcome
from companion_v2.role_work.life.management import RoleLifeManagement
from companion_v2.storage.image_payloads import MARKER_PREFIX, image_root, is_marker

from .brand_icon_api import detect_image_magic
from .management_identity import current_request_username, dashboard_operator, require_management_operator

PREFIX = "/astrbot_plugin_private_companion/works"
MAX_COVER_BYTES = 16 * 1024 * 1024
MAX_COVER_JSON_BYTES = 4 * 1024 * 1024
COVER_JSON_MAX_EDGE = 1280
COVER_JSON_QUALITY = 86
COVER_THUMBNAIL_MAX_EDGE = (280, 380)
COVER_THUMBNAIL_QUALITY = 78
COVER_THUMBNAIL_INLINE_THRESHOLD = 32 * 1024
COVER_THUMBNAIL_CACHE_CAP = 128
_HEX64_RE = re.compile(r"^[0-9a-f]{64}$")
_SAFE_MARKER_NAME_RE = re.compile(r"^[0-9a-f]{64}\.(?:png|jpg|webp|gif)$")
_COVER_THUMBNAIL_LOCK = Lock()
_COVER_THUMBNAIL_CACHE: OrderedDict[tuple[str, int, int], tuple[str, str, int, int]] = OrderedDict()
logger = logging.getLogger(__name__)


def _safe_work_token(value: object) -> bool:
    return (
        type(value) is str
        and 0 < len(value) <= 512
        and value == value.strip()
        and "\x00" not in value
        and "/" not in value
        and "\\" not in value
        and ".." not in value
    )


def _image_dimensions(raw: bytes, asset: dict) -> tuple[int, int]:
    width = asset.get("width")
    height = asset.get("height")
    if type(width) is int and type(height) is int and 1 <= width <= 16384 and 1 <= height <= 16384:
        return width, height
    try:
        from PIL import Image

        with Image.open(BytesIO(raw)) as opened:
            w, h = opened.size
            if type(w) is int and type(h) is int and w > 0 and h > 0:
                return w, h
    except Exception:  # noqa: BLE001 - dimensions are optional metadata
        pass
    return 0, 0


def _safe_image_root(data_root) -> Path | None:
    """Resolve ``<data_root>/media/conversation-images`` while rejecting symlinks at every level."""
    if data_root is None:
        return None
    try:
        base = Path(data_root)
        media_dir = base / "media"
        candidate_root = image_root(base)
        if base.is_symlink() or media_dir.is_symlink() or candidate_root.is_symlink():
            return None
        if not candidate_root.is_dir():
            return None
        resolved_base = base.resolve()
        resolved_root = candidate_root.resolve()
        if not resolved_root.is_relative_to(resolved_base):
            return None
        if resolved_root != resolved_base / "media" / "conversation-images":
            return None
        return resolved_root
    except OSError:
        return None


def _stat_contained_image(root: Path, filename: str):
    if _SAFE_MARKER_NAME_RE.fullmatch(filename) is None:
        return None
    candidate = root / filename
    try:
        if candidate.is_symlink():
            return None
        resolved = candidate.resolve()
        if resolved.parent != root or not resolved.is_relative_to(root) or not resolved.is_file():
            return None
        stat = resolved.stat()
        if stat.st_size <= 0 or stat.st_size > MAX_COVER_BYTES:
            return None
        return resolved, stat
    except OSError:
        return None


def _read_contained_image(root: Path, filename: str, *, expected_hash: str | None) -> tuple[Path, bytes, str, str] | None:
    if expected_hash is not None and not filename.startswith(expected_hash + "."):
        return None
    located = _stat_contained_image(root, filename)
    if located is None:
        return None
    resolved, _stat = located
    try:
        raw = resolved.read_bytes()
    except OSError:
        return None
    if not raw or len(raw) > MAX_COVER_BYTES:
        return None
    detected = detect_image_magic(raw)
    if detected is None:
        return None
    mime_type, _ext = detected
    actual_hash = hashlib.sha256(raw).hexdigest()
    if expected_hash is not None and actual_hash != expected_hash:
        return None
    return resolved, raw, mime_type, actual_hash


def _locate_cover_source(runtime, context, association):
    """Locate an authorized cover backing without reading full file bytes up front."""
    asset = getattr(association, "asset", None)
    if not isinstance(asset, dict):
        return None
    asset_id = asset.get("asset_id")
    if not is_safe_asset_id(asset_id):
        return None
    raw_expected = asset.get("content_hash")
    expected_hash = (
        raw_expected.strip().lower()
        if type(raw_expected) is str and _HEX64_RE.fullmatch(raw_expected.strip().lower()) is not None
        else None
    )
    if expected_hash is None:
        return None
    data_root = getattr(runtime, "data_root", None)
    root = _safe_image_root(data_root)

    # 1. Host-trusted WorkCoverGenerator marker branch
    marker = asset.get("marker")
    if (
        root is not None
        and asset.get("owner") == "image.native"
        and type(marker) is str
        and marker
    ):
        try:
            marker_bytes = marker.encode("ascii")
        except UnicodeEncodeError:
            marker_bytes = b""
        if is_marker(marker_bytes):
            filename = marker_bytes[len(MARKER_PREFIX):].decode("ascii", errors="ignore")
            if filename.startswith(expected_hash + "."):
                located = _stat_contained_image(root, filename)
                if located is not None:
                    resolved, stat = located
                    return ("file", root, filename, resolved, stat, expected_hash, None)

    # 2. Strictly same-scope conversation_image_payloads JOIN sources (+ active assets)
    read_one = getattr(runtime, "read_one", None)
    scope = getattr(context, "scope", None)
    if callable(read_one) and scope is not None:
        try:
            row = read_one(
                """SELECT p.content
                   FROM conversation_image_payloads p
                   JOIN sources s
                     ON s.source_id = p.source_id
                    AND s.lineage_id = p.source_lineage
                    AND s.source_revision = p.source_revision
                   JOIN sources ps
                     ON ps.source_id = p.parent_id
                    AND ps.lineage_id = p.parent_lineage
                    AND ps.source_revision = p.parent_revision
                   JOIN assets a
                     ON a.asset_id = p.asset_id
                    AND a.lineage_id = p.asset_lineage
                    AND a.asset_revision = p.asset_revision
                   WHERE s.state = 'active'
                     AND ps.state = 'active'
                     AND a.state = 'active'
                     AND s.installation_id = ?
                     AND s.platform = ?
                     AND s.scope_kind = ?
                     AND s.bot_id = ?
                     AND s.account_id = ?
                     AND s.native_scope_id = ?
                     AND ps.installation_id = ?
                     AND ps.bot_id = ?
                     AND ps.account_id = ?
                     AND ps.native_scope_id = ?
                     AND lower(json_extract(p.descriptor_json, '$.content_hash')) = ?
                   ORDER BY p.rowid DESC
                   LIMIT 1""",
                (
                    scope.installation_id,
                    scope.platform,
                    scope.kind.value,
                    scope.bot_id or "",
                    scope.account_id or "",
                    scope.native_scope_id,
                    scope.installation_id,
                    scope.bot_id or "",
                    scope.account_id or "",
                    scope.native_scope_id,
                    expected_hash,
                ),
            )
        except sqlite3.Error:
            row = None
        if row is not None:
            raw_content = row["content"]
            if isinstance(raw_content, memoryview):
                if len(raw_content) > MAX_COVER_BYTES:
                    return None
                raw_content = raw_content.tobytes()
            elif isinstance(raw_content, bytearray):
                if len(raw_content) > MAX_COVER_BYTES:
                    return None
                raw_content = bytes(raw_content)
            if not isinstance(raw_content, bytes) or not raw_content:
                return None
            if is_marker(raw_content):
                if root is None:
                    return None
                try:
                    filename = raw_content[len(MARKER_PREFIX):].decode("ascii", errors="strict")
                except UnicodeDecodeError:
                    return None
                if not filename.startswith(expected_hash + "."):
                    return None
                located = _stat_contained_image(root, filename)
                if located is None:
                    return None
                resolved, stat = located
                return ("file", root, filename, resolved, stat, expected_hash, None)
            if len(raw_content) > MAX_COVER_BYTES:
                return None
            return ("blob", None, "", None, None, expected_hash, raw_content)
    return None


def _resolve_cover_file(runtime, context, association) -> tuple[Path | None, bytes, str, str, int, int] | None:
    """Resolve verified image bytes strictly from a work-owned CoverAssociation."""
    located = _locate_cover_source(runtime, context, association)
    if located is None:
        return None
    kind, root, filename, _resolved, _stat, expected_hash, blob = located
    asset = association.asset
    if kind == "file":
        found = _read_contained_image(root, filename, expected_hash=expected_hash)
        if found is None:
            return None
        path, raw, mime_type, actual_hash = found
        width, height = _image_dimensions(raw, asset)
        return path, raw, mime_type, actual_hash, width, height
    if not blob or len(blob) > MAX_COVER_BYTES:
        return None
    detected = detect_image_magic(blob)
    if detected is None or hashlib.sha256(blob).hexdigest() != expected_hash:
        return None
    mime_type, _ext = detected
    width, height = _image_dimensions(blob, asset)
    return None, blob, mime_type, expected_hash, width, height


def _build_cover_thumbnail_data_url(raw: bytes, mime_type: str) -> str:
    data_url = ""
    if len(raw) <= COVER_THUMBNAIL_INLINE_THRESHOLD:
        data_url = f"data:{mime_type};base64,{base64.b64encode(raw).decode('ascii')}"
    else:
        try:
            from PIL import Image, ImageOps

            with Image.open(BytesIO(raw)) as opened:
                image = ImageOps.exif_transpose(opened)
                resample = getattr(getattr(Image, "Resampling", Image), "LANCZOS")
                image.thumbnail(COVER_THUMBNAIL_MAX_EDGE, resample)
                out = BytesIO()
                if image.mode in ("RGBA", "LA", "PA", "P"):
                    bg = Image.new("RGB", image.size, (255, 255, 255))
                    rgba = image.convert("RGBA")
                    bg.paste(rgba, mask=rgba.split()[-1])
                    bg.save(out, format="JPEG", quality=COVER_THUMBNAIL_QUALITY, optimize=True)
                else:
                    image.convert("RGB").save(out, format="JPEG", quality=COVER_THUMBNAIL_QUALITY, optimize=True)
                thumb = out.getvalue()
                if thumb:
                    data_url = f"data:image/jpeg;base64,{base64.b64encode(thumb).decode('ascii')}"
        except Exception:  # noqa: BLE001 - fallback to raw only when bounded
            if len(raw) <= 256 * 1024:
                data_url = f"data:{mime_type};base64,{base64.b64encode(raw).decode('ascii')}"
    return data_url


def _cache_get_cover_thumbnail(cache_key: tuple[str, int, int]) -> tuple[str, str, int, int] | None:
    with _COVER_THUMBNAIL_LOCK:
        cached = _COVER_THUMBNAIL_CACHE.get(cache_key)
        if cached is not None:
            _COVER_THUMBNAIL_CACHE.move_to_end(cache_key)
        return cached


def _cache_put_cover_thumbnail(cache_key: tuple[str, int, int], value: tuple[str, str, int, int]) -> None:
    with _COVER_THUMBNAIL_LOCK:
        _COVER_THUMBNAIL_CACHE[cache_key] = value
        _COVER_THUMBNAIL_CACHE.move_to_end(cache_key)
        while len(_COVER_THUMBNAIL_CACHE) > COVER_THUMBNAIL_CACHE_CAP:
            _COVER_THUMBNAIL_CACHE.popitem(last=False)


def _encode_cover_json_payload(raw: bytes, mime_type: str, width: int, height: int) -> tuple[str, str, int, int, int]:
    """Encode a cover for the JSON iframe bridge, downscaling oversized images off-loop."""
    payload_bytes = raw
    out_mime = mime_type
    out_width = width
    out_height = height
    if len(payload_bytes) > MAX_COVER_JSON_BYTES:
        encoded = None
        try:
            from PIL import Image, ImageOps

            with Image.open(BytesIO(raw)) as opened:
                image = ImageOps.exif_transpose(opened)
                resample = getattr(getattr(Image, "Resampling", Image), "LANCZOS")
                image.thumbnail((COVER_JSON_MAX_EDGE, COVER_JSON_MAX_EDGE), resample)
                resized_w, resized_h = image.size
                for fmt, target_mime in (("WEBP", "image/webp"), ("JPEG", "image/jpeg")):
                    out = BytesIO()
                    try:
                        if fmt == "JPEG" and image.mode in ("RGBA", "LA", "PA", "P"):
                            bg = Image.new("RGB", image.size, (255, 255, 255))
                            rgba = image.convert("RGBA")
                            bg.paste(rgba, mask=rgba.split()[-1])
                            bg.save(out, format=fmt, quality=COVER_JSON_QUALITY, optimize=True)
                        elif fmt == "JPEG":
                            image.convert("RGB").save(out, format=fmt, quality=COVER_JSON_QUALITY, optimize=True)
                        else:
                            image.save(out, format=fmt, quality=COVER_JSON_QUALITY, method=4)
                    except Exception:  # noqa: BLE001 - fall back to JPEG when WebP codec is absent
                        continue
                    candidate = out.getvalue()
                    if candidate and len(candidate) <= MAX_COVER_JSON_BYTES:
                        encoded = (candidate, target_mime, resized_w, resized_h)
                        break
        except Exception:  # noqa: BLE001 - handled below with controlled rejection
            encoded = None
        if encoded is None:
            raise TaskError("work_cover_too_large", "the cover image exceeds the JSON bridge size limit")
        payload_bytes, out_mime, out_width, out_height = encoded
    data_url = f"data:{out_mime};base64,{base64.b64encode(payload_bytes).decode('ascii')}"
    return data_url, out_mime, out_width, out_height, len(payload_bytes)


def _cover_url(*, target_id: str, role_id: str, work_id: str, version_id: str, asset_id: str) -> str:
    query = urlencode({
        "target_id": target_id,
        "role_id": role_id,
        "work_id": work_id,
        "version_id": version_id,
        "asset_id": asset_id,
    })
    return f"{PREFIX}/cover?{query}"


def _cover_document(
    runtime,
    context,
    association,
    *,
    target_id: str,
    role_id: str,
    include_thumbnail: bool = True,
) -> dict | None:
    asset = getattr(association, "asset", None)
    if not isinstance(asset, dict):
        return None
    asset_id = asset.get("asset_id")
    if not is_safe_asset_id(asset_id):
        return None
    url = _cover_url(
        target_id=target_id,
        role_id=role_id,
        work_id=association.work_id,
        version_id=association.version_id,
        asset_id=asset_id,
    )
    located = _locate_cover_source(runtime, context, association)
    doc = {
        "association_id": association.association_id,
        "asset_id": asset_id,
        "version_id": association.version_id,
        "purpose": association.purpose,
        "state": association.state,
        "attached_at": association.attached_at,
        "cover_url": url,
        "available": False,
        "mime_type": "",
        "width": 0,
        "height": 0,
        "thumbnail": "",
    }
    if located is None:
        return doc
    kind, root, filename, _resolved, stat, expected_hash, blob = located
    if kind == "file":
        cache_key = (expected_hash, stat.st_mtime_ns, stat.st_size)
        cached = _cache_get_cover_thumbnail(cache_key)
        if cached is not None:
            thumb, mime_type, width, height = cached
            doc["available"] = True
            doc["mime_type"] = mime_type
            doc["width"] = width
            doc["height"] = height
            if include_thumbnail:
                doc["thumbnail"] = thumb
            return doc
        found = _read_contained_image(root, filename, expected_hash=expected_hash)
        if found is None:
            return doc
        _path, raw, mime_type, _actual_hash = found
        width, height = _image_dimensions(raw, asset)
        thumb = _build_cover_thumbnail_data_url(raw, mime_type) if include_thumbnail else ""
        if include_thumbnail and thumb:
            _cache_put_cover_thumbnail(cache_key, (thumb, mime_type, width, height))
    else:
        if not blob or len(blob) > MAX_COVER_BYTES:
            return doc
        detected = detect_image_magic(blob)
        if detected is None or hashlib.sha256(blob).hexdigest() != expected_hash:
            return doc
        mime_type, _ext = detected
        cache_key = (expected_hash, 0, len(blob))
        cached = _cache_get_cover_thumbnail(cache_key)
        if cached is not None:
            thumb, cached_mime, width, height = cached
            mime_type = cached_mime
        else:
            width, height = _image_dimensions(blob, asset)
            thumb = _build_cover_thumbnail_data_url(blob, mime_type) if include_thumbnail else ""
            if include_thumbnail and thumb:
                _cache_put_cover_thumbnail(cache_key, (thumb, mime_type, width, height))
    doc["available"] = True
    doc["mime_type"] = mime_type
    doc["width"] = width
    doc["height"] = height
    if include_thumbnail:
        doc["thumbnail"] = thumb
    return doc


def _version_covers(
    runtime,
    context,
    *,
    work_id: str,
    version_id: str,
    target_id: str,
    role_id: str,
    include_thumbnail: bool = True,
) -> tuple[dict | None, list[dict]]:
    service = ContentCoverService(runtime, context=context)
    associations = service.list_for_version(work_id, version_id)
    if not associations:
        return None, []
    primary_assoc = service.for_version(work_id, version_id)
    docs = []
    primary_doc = None
    for item in associations:
        doc = _cover_document(
            runtime,
            context,
            item,
            target_id=target_id,
            role_id=role_id,
            include_thumbnail=include_thumbnail,
        )
        if doc is None:
            continue
        docs.append(doc)
        if primary_assoc is not None and item.association_id == primary_assoc.association_id:
            primary_doc = doc
    if primary_doc is None and docs:
        primary_doc = docs[-1]
    return primary_doc, docs


def _attach_library_covers(runtime, context, works: list[dict], *, target_id: str, role_id: str) -> list[dict]:
    for work in works:
        primary, items = _version_covers(
            runtime,
            context,
            work_id=work["work_id"],
            version_id=work["head_version"],
            target_id=target_id,
            role_id=role_id,
            include_thumbnail=True,
        )
        work["cover"] = primary
        work["cover_url"] = primary["cover_url"] if primary is not None else None
        work["covers"] = items
        candidate_version = work.get("candidate_version")
        if candidate_version:
            cand_primary, _ = _version_covers(
                runtime,
                context,
                work_id=work["work_id"],
                version_id=candidate_version,
                target_id=target_id,
                role_id=role_id,
                include_thumbnail=True,
            )
            work["candidate_cover"] = cand_primary
        else:
            work["candidate_cover"] = None
    return works


class WorksWebAPI:
    def __init__(self, controller):
        self.controller = controller

    def routes(self, prefix=PREFIX):
        return [(prefix, self.list_works, ["GET"], "List this role's authored works"),
                (prefix + "/library", self.library, ["GET"], "List works in the selected private relationship"),
                (prefix + "/preview", self.preview, ["GET"], "Read a fixed work version"),
                (prefix + "/cover", self.cover, ["GET"], "Read one work version's cover image"),
                (prefix + "/adopt", self.adopt, ["POST"], "Adopt a candidate at its original revision")]

    def _selected(self, *, fields=(), target_values=None):
        query = request.query
        allowed = {"target_id", "role_id", *fields}
        if (set(query.keys()) - allowed
                or any(len(query.getlist(key)) != 1 for key in query.keys())):
            raise TaskError("works_request_invalid", "unexpected works query")
        selection = query if target_values is None else target_values
        target_id = selection.get("target_id", "")
        role_id = selection.get("role_id", "")
        if not all(isinstance(value, str) and 0 < len(value) <= 512 for value in (target_id, role_id)):
            raise TaskError("works_request_invalid", "select a target and role")
        settings = getattr(self.controller, "settings", None)
        if settings is None:
            raise TaskError("staging_not_initialized", "load the V2 profile first")
        try:
            target = settings.target(target_id)
        except KeyError:
            raise TaskError("works_target_unavailable", "the selected target is unavailable") from None
        if target is None:
            raise TaskError("works_target_unavailable", "the selected target is unavailable")
        from .group_settings import GroupTarget
        if isinstance(target, GroupTarget):
            raise TaskError("works_scope_unavailable", "Content works belong to a private role")
        if not any(persona.bot_id == target.bot_id and persona.role_id == role_id
                   for persona in settings.personas):
            raise TaskError("works_target_unavailable", "the role is not assigned to this bot")
        return target, role_id

    def _private_context(self, *, write=False, fields=(), target_values=None):
        controller = self.controller
        if controller._terminated:
            raise TaskError("staging_host_terminated", "plugin is stopped")
        username = current_request_username(request)
        if type(username) is not str or not username.strip() or username.startswith("api_key:"):
            raise TaskError("dashboard_identity_required", "sign in to the AstrBot Dashboard")
        target, role_id = self._selected(fields=fields, target_values=target_values)
        session = controller.session or controller.last_session
        if session is None or controller.runtime is None:
            raise TaskError("staging_not_initialized", "load the V2 profile first")
        link = controller.settings.window_link_for_target(target.target_id)
        target_id = link.primary_target_id if link is not None else target.target_id
        context = controller.authority.context(target_id, role_id)
        app = session.application
        operator = dashboard_operator(controller.runtime, username, at=controller.now())
        RoleLifeManagement(app, context).authorize(operator)
        if write:
            app.require_running()
        return app, context, operator

    async def library(self):
        from .web_api import outcome_response
        try:
            async with self.controller._control_lock:
                app, context, _ = self._private_context()
                target_id = request.query["target_id"]
                role_id = request.query["role_id"]
            path = content_database(app.runtime.data_root)
            works = await asyncio.to_thread(catalogue, path, ContentAccess(app), context) if path.is_file() else []
            if works:
                works = await asyncio.to_thread(
                    _attach_library_covers,
                    app.runtime,
                    context,
                    works,
                    target_id=target_id,
                    role_id=role_id,
                )
            authoring_status = (
                await asyncio.to_thread(app.scheduled_authoring.last_run_status, context)
                if getattr(app, "scheduled_authoring", None) is not None else None
            )
            return outcome_response(Outcome.success({
                "works": works,
                "authoring_status": authoring_status,
            }))
        except TaskError as error:
            return outcome_response(Outcome.failed(error.code, str(error)))
        except (OSError, sqlite3.Error, ValueError, TypeError, KeyError):
            return outcome_response(Outcome.failed("works_unavailable", "the works catalogue is unavailable"))

    async def preview(self):
        from .web_api import outcome_response
        try:
            async with self.controller._control_lock:
                app, context, _ = self._private_context(fields=("work_id", "version_id"))
                target_id = request.query["target_id"]
                role_id = request.query["role_id"]
                work_id, version_id = request.query["work_id"], request.query["version_id"]
            result = await asyncio.to_thread(manuscript, content_database(app.runtime.data_root),
                                             ContentAccess(app), context, work_id, version_id)
            primary_cover, cover_items = await asyncio.to_thread(
                _version_covers,
                app.runtime,
                context,
                work_id=work_id,
                version_id=version_id,
                target_id=target_id,
                role_id=role_id,
                include_thumbnail=True,
            )
            return outcome_response(Outcome.success({
                "chapters": result["chapters"],
                "cover": primary_cover,
                "cover_url": primary_cover["cover_url"] if primary_cover is not None else None,
                "covers": cover_items,
            }))
        except TaskError as error:
            return outcome_response(Outcome.failed(error.code, str(error)))
        except (OSError, sqlite3.Error, ValueError, TypeError, KeyError):
            return outcome_response(Outcome.failed("works_unavailable", "the work version is unavailable"))

    async def cover(self):
        from astrbot.api.web import file_response, json_response, stream_response
        from .web_api import outcome_response
        try:
            async with self.controller._control_lock:
                app, context, _ = self._private_context(fields=("work_id", "version_id", "asset_id", "format"))
                work_id = request.query.get("work_id")
                version_id = request.query.get("version_id")
                asset_id = request.query.get("asset_id")
                fmt = request.query.get("format", "raw")
                headers_obj = getattr(request, "headers", None) or {}
                if_none_match = headers_obj.get("if-none-match") or headers_obj.get("If-None-Match") or ""
            if not _safe_work_token(work_id) or not _safe_work_token(version_id) or not is_safe_asset_id(asset_id):
                raise TaskError("work_cover_invalid", "invalid work cover request")
            if fmt not in ("raw", "json"):
                raise TaskError("work_cover_invalid", "unsupported cover response format")
            await asyncio.to_thread(
                manuscript,
                content_database(app.runtime.data_root),
                ContentAccess(app),
                context,
                work_id,
                version_id,
            )
            associations = await asyncio.to_thread(
                ContentCoverService(app.runtime, context=context).list_for_version,
                work_id,
                version_id,
            )
            matched = next(
                (
                    item for item in associations
                    if isinstance(item.asset, dict) and item.asset.get("asset_id") == asset_id
                ),
                None,
            )
            if matched is None:
                raise TaskError("work_cover_not_found", "the requested work cover is unavailable")
            resolved = await asyncio.to_thread(_resolve_cover_file, app.runtime, context, matched)
            if resolved is None:
                raise TaskError("work_cover_not_found", "the cover image file is unavailable")
            path, raw, mime_type, actual_hash, width, height = resolved
            etag = actual_hash[:24]
            if fmt == "json":
                data_url, out_mime, out_width, out_height, out_size = await asyncio.to_thread(
                    _encode_cover_json_payload,
                    raw,
                    mime_type,
                    width,
                    height,
                )
                return json_response(
                    outcome_response(Outcome.success({
                        "asset_id": asset_id,
                        "work_id": work_id,
                        "version_id": version_id,
                        "mime_type": out_mime,
                        "width": out_width,
                        "height": out_height,
                        "size_bytes": out_size,
                        "etag": etag,
                        "data_url": data_url,
                    })),
                    headers={
                        "Cache-Control": "private, no-store",
                        "X-Content-Type-Options": "nosniff",
                    },
                )

            quoted = f'"{etag}"'
            resp_headers = {
                "X-Content-Type-Options": "nosniff",
                "Cache-Control": "private, max-age=300",
                "ETag": quoted,
            }
            if quoted in str(if_none_match):
                return json_response({}, status_code=304, headers=resp_headers)
            if path is not None:
                return file_response(path, content_type=mime_type, headers=resp_headers)
            return stream_response(iter([raw]), content_type=mime_type, headers=resp_headers)
        except TaskError as error:
            return outcome_response(Outcome.failed(error.code, str(error)))
        except (OSError, sqlite3.Error, ValueError, TypeError, KeyError):
            return outcome_response(Outcome.failed("work_cover_unavailable", "the work cover is unavailable"))

    async def adopt(self):
        from .web_api import outcome_response
        try:
            raw = await request.body()
            if len(raw) > 8192:
                raise ValueError("request too large")
            data = json.loads(raw.decode("utf-8"))
            if (request.query or type(data) is not dict
                    or set(data) != {"target_id", "role_id", "work_id", "version_id", "expected_revision"}
                    or type(data["expected_revision"]) is not int or data["expected_revision"] < 1
                    or not all(isinstance(data[key], str) and 0 < len(data[key]) <= 512
                               for key in ("work_id", "version_id"))):
                raise ValueError("unexpected adoption request")
            target = {key: data.pop(key) for key in ("target_id", "role_id")}
            async with self.controller._control_lock:
                app, context, operator = self._private_context(write=True, target_values=target)
                if app.scheduled_authoring is None:
                    raise TaskError("content_provider_unavailable", "the native Content service is not running")
                manager = RoleLifeManagement(app, context)
                path = content_database(app.runtime.data_root)
                work = next((item for item in await asyncio.to_thread(catalogue, path, ContentAccess(app), context)
                             if item["work_id"] == data["work_id"]), None)
                already_adopted = (work is not None and work["head_version"] == data["version_id"]
                                   and work["revision"] == data["expected_revision"] + 1)
                if already_adopted:
                    return outcome_response(Outcome.success({"work_id": data["work_id"],
                                                             "version_id": data["version_id"]}))
                if (work is None or work["revision"] != data["expected_revision"]
                        or work["candidate_version"] != data["version_id"]):
                    raise TaskError("stale_candidate", "this candidate is no longer current")
                if work["candidate_append_only"]:
                    raise TaskError("content_append_only", "this legacy candidate contains only an appended fragment")
                key = "dashboard-adopt:" + digest([operator.subject, context.key, data])
                receipt = await asyncio.to_thread(app.scheduled_authoring.operation, context,
                    "adopt", key, {"operator": operator.subject.subject_id},
                    lambda: manager.authorize(operator), administrator=True, **data)
                try:
                    adopted_doc = await asyncio.to_thread(
                        manuscript, path, ContentAccess(app), context, receipt.work_id, receipt.version_id
                    )
                    await asyncio.to_thread(
                        ContentCoverService(app.runtime, context=context).on_head_adopted,
                        receipt.work_id,
                        head_version=receipt.version_id,
                        head_hash=adopted_doc["content_hash"],
                        at=app.now(),
                    )
                except Exception as error:  # noqa: BLE001 - cover state sync must not fail committed adoption
                    logger.warning(
                        "[CompanionV2] 作品采用后封面同步跳过 work_id=%s code=%s",
                        receipt.work_id,
                        getattr(error, "code", type(error).__name__),
                    )
                app.notify()
                return outcome_response(Outcome.success({"work_id": receipt.work_id, "version_id": receipt.version_id}))
        except (TaskError, ContentError) as error:
            return outcome_response(Outcome.failed(error.code, str(error)))
        except (OSError, sqlite3.Error, ValueError, TypeError, KeyError):
            return outcome_response(Outcome.failed("works_request_invalid", "invalid adoption request"))

    async def list_works(self):
        from .web_api import outcome_response
        try:
            username = current_request_username(request)
            async with self.controller._control_lock:
                if self.controller._terminated:
                    raise TaskError("staging_host_terminated", "plugin is stopped")
                runtime = self.controller.runtime
                if runtime is None:
                    raise TaskError("staging_not_initialized", "load the V2 profile first")
                require_management_operator(runtime, username, at=self.controller.now())
                target, role_id = self._selected()
            path = content_database(runtime.data_root)
            result = await asyncio.to_thread(read_works, path,
                installation_id=runtime.installation_id, bot_id=target.bot_id, role_id=role_id)
            return outcome_response(Outcome.success(result))
        except TaskError as error:
            return outcome_response(Outcome.failed(error.code, str(error)))
        except (OSError, sqlite3.Error, ValueError, TypeError, KeyError):
            return outcome_response(Outcome.failed(
                "works_unavailable", "the works catalogue is unavailable"))
