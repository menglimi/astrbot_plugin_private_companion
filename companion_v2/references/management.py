"""Dashboard management for role-owned image references and wardrobe records."""

from __future__ import annotations

import base64
from collections import OrderedDict
from hashlib import sha256
import inspect
from io import BytesIO
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
import tempfile
from threading import Lock
import zipfile
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from PIL import Image, ImageOps

from companion_v2.conversation.media.external_generated_album import ExternalImageDescriptor
from companion_v2.conversation.media.models import (
    MAX_IMAGE_BYTES,
    ImageDecodeBoundsError,
    ImageDescriptor,
    open_bounded_image,
)
from companion_v2.conversation.media.output_settings import effective_settings as image_settings, parse_scene_presets
from companion_v2.conversation.media.qzone_generated_album import QzoneLifeImageDescriptor
from companion_v2.execution.models import TaskContext, TaskError, digest, require
from companion_v2.foundation.refs import ReferenceValidationError, ScopeKind, ScopeRef
from companion_v2.identity_policy.object_access import ObjectAccessPolicy
from companion_v2.identity_policy.personas import PersonaDirectory
from companion_v2.identity_policy.repository import PersistentIdentityDirectory
from companion_v2.references.configuration import (
    GROUP as REFERENCE_GROUP,
    ReferenceConfigurationOwner,
    configuration_fields as reference_fields,
)
from companion_v2.references.daily_outfit import (
    DAILY_OUTFIT_ACTION,
    DAILY_OUTFIT_IMAGE_PREFIX,
    list_daily_outfit_records,
    load_daily_outfit_record,
)
from companion_v2.references.models import (
    MAX_ASSET_BYTES,
    ContentDigest,
    ReferenceAsset,
    ReferenceKind,
    ReferenceRole,
    ReferenceSource,
    ReferenceState,
    WardrobeItem,
    WardrobeOutfit,
    WardrobeSlot,
)
from companion_v2.references.repositories import ReferenceAssetRepository
from companion_v2.references.service import OWNED_REFERENCE_PREFIX
from companion_v2.references.wardrobe import (
    GROUP as WARDROBE_GROUP,
    WardrobeConfigurationOwner,
    configuration_fields as wardrobe_fields,
    seed_starter_wardrobe,
)
from companion_v2.storage.generated_album import (
    ALBUM_HIDDEN_KEY_PREFIX, album_filename, cleanup_generated_album_copies,
    copy_retention_policy, expired_copy_ids, hidden_album_ids, prepare_album_folder,
    read_copy_retention, sync_generated_album_folder,
)
from companion_v2.storage.local_folder import FolderOpenResult, clean_windows_path, open_local_folder
from companion_v2.storage.reference_asset_schema import MAX_REFERENCE_LIMIT
from companion_v2.storage.runtime import StorageRuntime


MANAGEMENT_SCOPE = "page.management"
MANAGEMENT_ACTION = "memory.manage"
ALBUM_LIMIT = 24
ALBUM_MAX_LIMIT = 60
ALBUM_SYNC_PAGE_LIMIT = 60
ALBUM_SELECTION_LIMIT = 24
ALBUM_EXPORT_BYTES = 32 * 1024 * 1024
ALBUM_THUMBNAIL_SIZE = 360
ALBUM_THUMBNAIL_QUALITY = 74
ALBUM_THUMBNAIL_MEMORY_CAP = 512
ALBUM_THUMBNAIL_DISK_CAP = 1024
ALBUM_THUMBNAIL_DIRNAME = "album-thumbnails"
THUMBNAIL_BYTES = 160 * 1024
REFERENCE_THUMBNAIL_BYTES = 96 * 1024
REFERENCE_THUMBNAIL_SIZE = 360
REFERENCE_THUMBNAIL_QUALITY = 76
THUMBNAIL_CACHE_MAX_ENTRIES = 256
UPLOAD_MAX_BYTES = 12 * 1024 * 1024
IMAGE_ROLES = tuple(role.value for role in ReferenceRole)
_HEX64_RE = re.compile(r"^[0-9a-f]{64}$")
_SAFE_IMAGE_MIMES = frozenset({"image/png", "image/jpeg", "image/webp", "image/gif"})
_MERGED_CURSOR_PREFIX = "v2m:"
_ALBUM_THUMBNAIL_LOCK = Lock()
_ALBUM_THUMBNAIL_MEMORY: OrderedDict[tuple[str, int], bytes] = OrderedDict()


class _DailyOutfitDescriptor:
    __slots__ = ("position", "mime_type", "width", "height", "byte_count", "content_hash")

    def __init__(self, *, mime_type: str, width: int, height: int, byte_count: int, content_hash: str):
        self.position = 0
        self.mime_type = mime_type
        self.width = width
        self.height = height
        self.byte_count = byte_count
        self.content_hash = content_hash


class _DailyOutfitAlbumItem:
    __slots__ = ("image_id", "created_at", "action", "descriptor", "content",
                 "local_date", "weather", "activities", "generation_prompt",
                 "origin_kind", "origin_scope_id")

    def __init__(self, *, image_id: str, created_at: str, action: str, descriptor, content: bytes,
                 local_date: str = "", weather=None, activities=(), generation_prompt=None):
        self.image_id = image_id
        self.created_at = created_at
        self.action = action
        self.descriptor = descriptor
        self.content = content
        self.local_date = local_date
        self.weather = weather
        self.activities = list(activities or ())
        self.generation_prompt = generation_prompt
        self.origin_kind = "daily_outfit"
        self.origin_scope_id = ""


ALBUM_ORIGIN_KINDS = frozenset({"all", "private", "group", "proactive", "qzone", "daily_outfit"})


def _call_with_supported_kwargs(func, *args, **kwargs):
    side_effect = getattr(func, "side_effect", None)
    sig_target = side_effect if callable(side_effect) else func
    try:
        params = inspect.signature(sig_target).parameters
    except (TypeError, ValueError):
        return func(*args, **kwargs)
    if any(param.kind == inspect.Parameter.VAR_KEYWORD for param in params.values()):
        return func(*args, **kwargs)
    filtered = {key: value for key, value in kwargs.items() if key in params}
    return func(*args, **filtered)


def _build_daily_outfit_album_item(loaded: dict) -> _DailyOutfitAlbumItem:
    content = loaded["content"]
    mime_type = loaded["mime_type"]
    width = loaded["width"]
    height = loaded["height"]
    content_hash = loaded["content_hash"]
    byte_count = len(content)
    descriptor = None
    if (mime_type in {"image/png", "image/jpeg", "image/webp"}
            and 1 <= width <= 8192 and 1 <= height <= 8192
            and 0 < byte_count <= MAX_IMAGE_BYTES):
        try:
            descriptor = ImageDescriptor(
                position=0, mime_type=mime_type, width=width, height=height,
                byte_count=byte_count, content_hash=content_hash)
        except TaskError:
            descriptor = None
    if descriptor is None:
        descriptor = _DailyOutfitDescriptor(
            mime_type=mime_type, width=width, height=height,
            byte_count=byte_count, content_hash=content_hash)
    return _DailyOutfitAlbumItem(
        image_id=loaded["image_id"],
        created_at=loaded["created_at"],
        action=loaded.get("action") or DAILY_OUTFIT_ACTION,
        descriptor=descriptor,
        content=content,
        local_date=loaded.get("local_date") or "",
        weather=loaded.get("weather"),
        activities=loaded.get("activities") or (),
        generation_prompt=loaded.get("generation_prompt"),
    )


def _encode_merged_album_cursor(gen_cursor, gen_done: bool, outfit_offset: int,
                                gen_skip: int, gen_limit: int) -> str:
    payload = json.dumps(
        {"gc": gen_cursor, "gd": bool(gen_done), "o": int(outfit_offset),
         "gs": int(gen_skip), "gl": int(gen_limit)},
        ensure_ascii=True, sort_keys=True, separators=(",", ":"),
    ).encode("utf-8")
    encoded = _MERGED_CURSOR_PREFIX + base64.urlsafe_b64encode(payload).decode("ascii").rstrip("=")
    if len(encoded) > 1024:
        raise TaskError("generated_album_cursor_invalid", "the album cursor is invalid")
    return encoded


def _decode_merged_album_cursor(cursor):
    if cursor is None:
        return None, False, 0, 0, None, False
    if type(cursor) is not str or not 8 <= len(cursor) <= 1024:
        raise TaskError("generated_album_cursor_invalid", "the album cursor is invalid")
    if not cursor.startswith(_MERGED_CURSOR_PREFIX):
        return cursor, False, 0, 0, None, False
    raw = cursor[len(_MERGED_CURSOR_PREFIX):]
    try:
        padding = "=" * (-len(raw) % 4)
        doc = json.loads(base64.urlsafe_b64decode(raw + padding).decode("utf-8"))
        if type(doc) is not dict or set(doc) != {"gc", "gd", "o", "gs", "gl"}:
            raise ValueError("unexpected merged cursor keys")
        gc = doc["gc"]
        if gc is not None and (type(gc) is not str or not 8 <= len(gc) <= 1024):
            raise ValueError("invalid generated cursor")
        if (type(doc["gd"]) is not bool
                or type(doc["o"]) is not int or isinstance(doc["o"], bool) or doc["o"] < 0
                or type(doc["gs"]) is not int or isinstance(doc["gs"], bool) or doc["gs"] < 0
                or type(doc["gl"]) is not int or isinstance(doc["gl"], bool)
                or not 1 <= doc["gl"] <= ALBUM_MAX_LIMIT):
            raise ValueError("invalid merged cursor values")
        return gc, doc["gd"], doc["o"], doc["gs"], doc["gl"], True
    except (ValueError, TypeError, UnicodeError, json.JSONDecodeError):
        raise TaskError("generated_album_cursor_invalid", "the album cursor is invalid") from None


def _thumbnail_cache_dir(data_root) -> Path | None:
    if data_root is None:
        return None
    try:
        root = Path(data_root).resolve()
        if not root.is_dir():
            return None
        media_dir = root / "media"
        if media_dir.is_symlink():
            return None
        cache_dir = media_dir / ALBUM_THUMBNAIL_DIRNAME
        if cache_dir.is_symlink():
            return None
        resolved = cache_dir.resolve()
        if not resolved.is_relative_to(root):
            return None
        return resolved
    except (OSError, ValueError):
        return None


def _prune_thumbnail_disk_cache(cache_dir: Path, *, cap: int = ALBUM_THUMBNAIL_DISK_CAP) -> None:
    try:
        entries = []
        with os.scandir(cache_dir) as scan:
            for entry in scan:
                if entry.name.startswith(".") or not entry.name.endswith(".jpg"):
                    continue
                try:
                    if not entry.is_file(follow_symlinks=False):
                        continue
                    entries.append((entry.stat(follow_symlinks=False).st_mtime, Path(entry.path)))
                except OSError:
                    continue
        if len(entries) <= cap:
            return
        target_keep = max(1, int(cap * 0.8))
        entries.sort(key=lambda pair: pair[0])
        for _, victim in entries[:len(entries) - target_keep]:
            try:
                victim.unlink()
            except OSError:
                pass
    except OSError:
        pass


def _read_disk_thumbnail(cache_dir: Path | None, content_hash: str, size: int) -> bytes | None:
    if cache_dir is None or _HEX64_RE.fullmatch(content_hash) is None:
        return None
    target = cache_dir / f"{content_hash}-{size}.jpg"
    try:
        if target.is_symlink() or not target.is_file():
            return None
        if target.resolve().parent != cache_dir:
            return None
        data = target.read_bytes()
        if 0 < len(data) <= THUMBNAIL_BYTES and data.startswith(b"\xff\xd8\xff"):
            return data
    except OSError:
        return None
    return None


def _write_disk_thumbnail(cache_dir: Path | None, content_hash: str, size: int, data: bytes) -> None:
    if cache_dir is None or _HEX64_RE.fullmatch(content_hash) is None or not data:
        return
    try:
        cache_dir.mkdir(parents=True, exist_ok=True)
        resolved_dir = cache_dir.resolve()
        target = resolved_dir / f"{content_hash}-{size}.jpg"
        if target.parent != resolved_dir or target.is_symlink() or target.exists():
            return
        handle, temporary = tempfile.mkstemp(prefix=".thumb-", suffix=".tmp", dir=resolved_dir)
        try:
            with os.fdopen(handle, "wb") as stream:
                stream.write(data)
            if not target.exists() and not target.is_symlink():
                os.replace(temporary, target)
        finally:
            if os.path.exists(temporary):
                try:
                    os.unlink(temporary)
                except OSError:
                    pass
        _prune_thumbnail_disk_cache(resolved_dir)
    except OSError:
        pass


def _clear_album_thumbnail_memory_cache() -> None:
    with _ALBUM_THUMBNAIL_LOCK:
        _ALBUM_THUMBNAIL_MEMORY.clear()


_THUMBNAIL_CACHE_LOCK = Lock()
_THUMBNAIL_CACHE: OrderedDict[tuple[bytes, int, int, int, str | None], str] = OrderedDict()
_DIMENSION_CACHE: OrderedDict[bytes, tuple[int, int]] = OrderedDict()


def _image_dimensions(payload: bytes) -> tuple[int | None, int | None]:
    """Return EXIF-oriented (width, height) for an image payload, LRU-cached by SHA-256."""
    digest_bytes = sha256(payload).digest()
    with _THUMBNAIL_CACHE_LOCK:
        cached = _DIMENSION_CACHE.get(digest_bytes)
        if cached is not None:
            _DIMENSION_CACHE.move_to_end(digest_bytes)
            return cached
    try:
        with open_bounded_image(payload, image_module=Image) as source:
            oriented = ImageOps.exif_transpose(source)
            width, height = int(oriented.width), int(oriented.height)
    except (Image.DecompressionBombError, Image.DecompressionBombWarning, OSError, ValueError):
        return (None, None)
    with _THUMBNAIL_CACHE_LOCK:
        _DIMENSION_CACHE[digest_bytes] = (width, height)
        _DIMENSION_CACHE.move_to_end(digest_bytes)
        while len(_DIMENSION_CACHE) > THUMBNAIL_CACHE_MAX_ENTRIES:
            _DIMENSION_CACHE.popitem(last=False)
    return (width, height)


def _cached_thumbnail(
    payload: bytes,
    *,
    size: int,
    quality: int,
    byte_limit: int,
    alpha_bg: str | None,
    error_code: str,
    error_message: str,
) -> str:
    """Encode and LRU-cache a JPEG data-URL thumbnail keyed by content SHA-256."""
    cache_key = (sha256(payload).digest(), size, quality, byte_limit, alpha_bg)
    with _THUMBNAIL_CACHE_LOCK:
        cached = _THUMBNAIL_CACHE.get(cache_key)
        if cached is not None:
            _THUMBNAIL_CACHE.move_to_end(cache_key)
            return cached
    try:
        with open_bounded_image(payload, image_module=Image) as source:
            source.load()
            if alpha_bg is not None:
                preview = ImageOps.exif_transpose(source)
                preview.thumbnail((size, size), Image.Resampling.LANCZOS)
                rgba = preview.convert("RGBA")
                canvas = Image.new("RGB", rgba.size, alpha_bg)
                canvas.paste(rgba, mask=rgba.getchannel("A"))
                thumbnail = BytesIO()
                canvas.save(thumbnail, format="JPEG", quality=quality, optimize=True)
            else:
                source.thumbnail((size, size), Image.Resampling.LANCZOS)
                thumbnail = BytesIO()
                source.convert("RGB").save(thumbnail, format="JPEG", quality=quality, optimize=True)
    except Exception as error:
        raise TaskError(error_code, error_message) from error
    data = thumbnail.getvalue()
    if not data or len(data) > byte_limit:
        raise TaskError(error_code, error_message)
    encoded = "data:image/jpeg;base64," + base64.b64encode(data).decode("ascii")
    with _THUMBNAIL_CACHE_LOCK:
        _THUMBNAIL_CACHE[cache_key] = encoded
        _THUMBNAIL_CACHE.move_to_end(cache_key)
        while len(_THUMBNAIL_CACHE) > THUMBNAIL_CACHE_MAX_ENTRIES:
            _THUMBNAIL_CACHE.popitem(last=False)
    return encoded


def _asset_view(repository, owner, asset):
    return {
        "asset_id": asset.asset_id,
        "label": asset.label,
        "roles": repository.roles_of(owner, asset.asset_id),
        "usage": repository.usage_of(owner, asset.asset_id),
        "state": asset.state.value,
        "mime_type": asset.mime_type,
        "size_bytes": asset.size_bytes,
        "revision": asset.revision,
        "created_at": asset.created_at.isoformat() if asset.created_at else None,
        "updated_at": asset.updated_at.isoformat() if asset.updated_at else None,
    }


def _wardrobe_item_view(item: WardrobeItem) -> dict:
    return {
        "item_id": item.item_id,
        "name": item.name,
        "description": item.description,
        "tags": item.tags,
        "asset_id": item.asset_id,
        "state": item.state.value,
        "revision": item.revision,
        "slot": item.slot.value,
        "style_tags": item.style_tags,
        "season_tags": item.season_tags,
        "last_worn_at": item.last_worn_at,
        "rotation_cooldown_days": item.rotation_cooldown_days,
    }


def _wardrobe_outfit_view(outfit: WardrobeOutfit) -> dict:
    return {
        "outfit_id": outfit.outfit_id,
        "name": outfit.name,
        "description": outfit.description,
        "slot_items": outfit.slots_dict(),
        "style_tags": outfit.style_tags,
        "season_tags": outfit.season_tags,
        "weather_tags": outfit.weather_tags,
        "last_worn_at": outfit.last_worn_at,
        "rotation_cooldown_days": outfit.rotation_cooldown_days,
        "is_preset": outfit.is_preset,
        "state": outfit.state.value,
        "revision": outfit.revision,
    }


_VALID_SEASONS = frozenset({"spring", "summer", "autumn", "winter"})


class ReferenceMaterialManagement:
    """Control-plane facade; its caller must supply the host-pinned role context."""

    def __init__(self, application):
        self.application = application
        self.runtime: StorageRuntime = application.runtime
        self.repository = ReferenceAssetRepository(self.runtime)

    def _admit(self, operator, context, at):
        if not isinstance(context, TaskContext) or context.scope.kind is not ScopeKind.PRIVATE:
            raise TaskError("reference_scope_invalid", "image materials are managed for a configured private role")
        if context.audience.recipients != (context.actor.subject,):
            raise TaskError("reference_context_invalid", "the selected role context is not a private audience")
        scope = ScopeRef(self.runtime.installation_id, "companion", ScopeKind.SYSTEM, MANAGEMENT_SCOPE)
        require(ObjectAccessPolicy(self.runtime).feature_access(
            operator, scope=scope, action=MANAGEMENT_ACTION, observed_at=at))
        current = require(PersistentIdentityDirectory(self.runtime).resolve_authenticated(
            context.actor.principal, observed_at=at))
        if (current.subject, current.binding_id, current.binding_revision) != (
                context.actor.subject, context.actor.binding_id, context.actor.binding_revision):
            raise TaskError("binding_rebound", "the selected private identity has changed")
        directory = PersonaDirectory(self.runtime)
        route = directory.route(context.scope)
        binding = require(PersistentIdentityDirectory(self.runtime).resolve_role(
            context.scope, observed_at=at))
        if (route is None or route.scene_kind is not ScopeKind.PRIVATE
                or route.user != context.actor.subject or binding != context.role_binding):
            raise TaskError("reference_target_changed", "the configured role or private target has changed")
        return self.application.references.owner(context)

    def _settings(self, context):
        references = ReferenceConfigurationOwner(self.runtime).read(
            self.application.reference_settings.target(context), reference_fields())
        wardrobe = WardrobeConfigurationOwner(self.runtime).read(
            self.application.wardrobe_settings.target(context), wardrobe_fields())
        return (
            {key.removeprefix(REFERENCE_GROUP + "."): item.value for key, item in references.fields.items()},
            {key.removeprefix(WARDROBE_GROUP + "."): item.value for key, item in wardrobe.fields.items()},
        )

    @staticmethod
    def _local_date(application, context, at):
        timezone_name = application.messages.timezone_name
        try:
            snapshot = application.perception_settings.capture(context, at)
            timezone_name = snapshot["settings"]["calendar_timezone"]
        except (TaskError, KeyError, TypeError, ValueError):
            pass
        try:
            from companion_v2.role_work.life.timezone_policy import effective_conversation_timezone
            timezone_name = effective_conversation_timezone(
                getattr(application, "runtime", None), timezone_name, context=context)
        except Exception:
            pass
        try:
            return at.astimezone(ZoneInfo(timezone_name)).date().isoformat()
        except (KeyError, TypeError, ValueError, ZoneInfoNotFoundError):
            return at.astimezone(ZoneInfo("Asia/Shanghai")).date().isoformat()

    def inventory(self, operator, context, *, at):
        owner = self._admit(operator, context, at)
        reference_options, wardrobe_options = self._settings(context)
        assets = (*self.repository.list(owner, state=ReferenceState.ACTIVE),
                  *self.repository.list(owner, state=ReferenceState.WITHDRAWN))
        active_items = self.repository.list_items(owner, state=ReferenceState.ACTIVE)
        withdrawn_items = self.repository.list_items(owner, state=ReferenceState.WITHDRAWN, order_by_updated=True)
        items = (*active_items, *withdrawn_items)
        withdrawn_total = self.repository.count_items(owner, state=ReferenceState.WITHDRAWN)
        active_outfits = self.repository.list_outfits(owner, state=ReferenceState.ACTIVE)
        withdrawn_outfits = self.repository.list_outfits(owner, state=ReferenceState.WITHDRAWN)
        outfits = (*active_outfits, *withdrawn_outfits)
        withdrawn_outfits_total = self.repository.count_outfits(owner, state=ReferenceState.WITHDRAWN)
        reference_views = []
        for asset in assets:
            view = _asset_view(self.repository, owner, asset)
            if asset.state is ReferenceState.ACTIVE:
                payload = self.repository.get_payload(owner, asset.asset_id)
                if payload is not None:
                    width, height = _image_dimensions(payload)
                    if width is not None and height is not None:
                        view["width"] = width
                        view["height"] = height
                    try:
                        view["thumbnail"] = self._thumbnail(payload, byte_limit=REFERENCE_THUMBNAIL_BYTES)
                    except TaskError as error:
                        if error.code != "reference_thumbnail_invalid":
                            raise
                        view["thumbnail"] = ""
                    except (Image.DecompressionBombError, Image.DecompressionBombWarning, OSError, ValueError):
                        view["thumbnail"] = ""
            reference_views.append(view)
        local_date = self._local_date(self.application, context, at)
        selected = self.repository.daily_outfit_item(owner, local_date)
        daily = None if selected is None else {
            "local_date": local_date, "item_id": selected.item_id, "name": selected.name,
            "asset_id": selected.asset_id, "revision": selected.revision,
        }
        return {
            "settings": {"references": reference_options, "wardrobe": wardrobe_options},
            "reference_asset_limit": self.repository.capacity,
            "album_capabilities": {"retention": True, "scheduled_retention": True, "purge": True, "orphans": True},
            "scene_presets": parse_scene_presets(image_settings(self.runtime, context)["scene_presets_json"]),
            "references": reference_views,
            "wardrobe": [_wardrobe_item_view(item) for item in items],
            "wardrobe_counts": {"active": len(active_items), "withdrawn": withdrawn_total},
            "wardrobe_outfits": [_wardrobe_outfit_view(outfit) for outfit in outfits],
            "wardrobe_outfit_counts": {"active": len(active_outfits), "withdrawn": withdrawn_outfits_total},
            "daily_outfit": daily,
        }

    @staticmethod
    def _thumbnail(payload, *, byte_limit, size=REFERENCE_THUMBNAIL_SIZE):
        try:
            return _cached_thumbnail(
                payload,
                size=size,
                quality=REFERENCE_THUMBNAIL_QUALITY,
                byte_limit=byte_limit,
                alpha_bg="#f3f4f4",
                error_code="reference_thumbnail_invalid",
                error_message="a reference preview exceeds its image budget",
            )
        except TaskError as error:
            if error.code != "reference_thumbnail_invalid" or size <= 256:
                raise
            return _cached_thumbnail(
                payload,
                size=256,
                quality=68,
                byte_limit=byte_limit,
                alpha_bg="#f3f4f4",
                error_code="reference_thumbnail_invalid",
                error_message="a reference preview exceeds its image budget",
            )

    @staticmethod
    def _validate_upload(payload, declared_mime):
        expected_format = {"image/png": "PNG", "image/jpeg": "JPEG", "image/webp": "WEBP"}.get(declared_mime)
        if not expected_format:
            raise TaskError("reference_image_type_invalid", "reference images support PNG, JPEG and WebP")
        if not isinstance(payload, bytes) or not payload or len(payload) > UPLOAD_MAX_BYTES:
            raise TaskError("reference_upload_too_large", "reference images must be 12 MiB or smaller")
        try:
            with open_bounded_image(payload, image_module=Image) as source:
                if source.format != expected_format:
                    raise TaskError("reference_image_type_mismatch", "the declared image type does not match its contents")
                if getattr(source, "n_frames", 1) != 1:
                    raise TaskError("reference_image_animated", "animated images cannot be registered as reference material")
                source.verify()
            with open_bounded_image(payload, image_module=Image) as source:
                if source.format != expected_format:
                    raise TaskError("reference_image_type_mismatch", "the declared image type does not match its contents")
                source.load()
        except TaskError:
            raise
        except ImageDecodeBoundsError as error:
            raise TaskError("reference_image_invalid", "the image dimensions exceed safe decoding limits") from error
        except Exception as error:
            raise TaskError("reference_image_invalid", "the image is damaged or cannot be decoded") from error
        return declared_mime

    def register_uploaded_reference(self, operator, context, *, at, payload, mime_type,
                                    label, roles, operation_key):
        owner = self._admit(operator, context, at)
        reference_options, _wardrobe_options = self._settings(context)
        if not reference_options["enabled"]:
            raise TaskError("photo_reference_disabled", "turn on reference images for this role before registering one")
        if type(label) is not str or label != label.strip() or len(label) > 120:
            raise TaskError("reference_label_invalid", "the image label must be trimmed and under 120 characters")
        operation_key = self._operation_key(operation_key)
        selected_roles = self._roles(roles)
        mime_type = self._validate_upload(payload, mime_type)
        identifier = self._asset_id(owner, operation_key)
        asset = ReferenceAsset(
            asset_id=identifier, kind=ReferenceKind.REFERENCE_IMAGE, role=selected_roles[0],
            content_hash=ContentDigest(sha256(payload).hexdigest()), size_bytes=len(payload),
            mime_type=mime_type, media_ref=OWNED_REFERENCE_PREFIX + "upload:" + identifier,
            source=ReferenceSource.OPERATOR, label=label)
        existing = self.repository.get(owner, identifier)
        expected_roles = tuple(role.value for role in selected_roles)
        if existing is not None:
            if (any(getattr(existing, field) != getattr(asset, field) for field in (
                        "asset_id", "kind", "role", "content_hash", "size_bytes", "mime_type",
                        "media_ref", "source", "label"))
                    or existing.state is not ReferenceState.ACTIVE
                    or self.repository.roles_of(owner, identifier) != expected_roles
                    or self.repository.get_payload(owner, identifier) != payload):
                raise TaskError("reference_operation_conflict", "this upload key already names different material")
            return _asset_view(self.repository, owner, existing)
        with self.runtime.transaction():
            stored = self.repository.put(owner, asset, created_at=at, payload=payload)
            for role in selected_roles[1:]:
                self.repository.add_role(owner, identifier, role, created_at=at)
        return _asset_view(self.repository, owner, stored)

    def update_reference(self, operator, context, asset_id, *, at, label, roles, expected_revision, usage=None):
        owner = self._admit(operator, context, at)
        if type(asset_id) is not str or not asset_id:
            raise TaskError("reference_asset_missing", "select one registered reference image")
        if type(label) is not str or label != label.strip() or len(label) > 120:
            raise TaskError("reference_label_invalid", "the image label must be trimmed and under 120 characters")
        if type(expected_revision) is not int or expected_revision < 1:
            raise TaskError("reference_revision_invalid", "reload the reference material before editing")
        selected_roles = self._roles(roles)
        asset = self.repository.update_registration(
            owner, asset_id, label=label, roles=selected_roles,
            expected_revision=expected_revision, updated_at=at, usage=usage)
        return _asset_view(self.repository, owner, asset)

    def reorder_references(self, operator, context, *, expected_asset_ids, asset_ids, at):
        owner = self._admit(operator, context, at)
        for value in (expected_asset_ids, asset_ids):
            if (type(value) is not list or len(value) > MAX_REFERENCE_LIMIT
                    or any(type(item) is not str or not item or len(item) > 128 for item in value)
                    or len(set(value)) != len(value)):
                raise TaskError("reference_order_invalid", "the gallery order must contain unique reference IDs")
        ordered = self.repository.reorder_active(
            owner, expected_asset_ids=expected_asset_ids, asset_ids=asset_ids)
        return {"asset_ids": list(ordered)}

    @staticmethod
    def _album_selection(image_ids):
        if (type(image_ids) is not list or not 1 <= len(image_ids) <= ALBUM_SELECTION_LIMIT
                or any(type(item) is not str or not item or len(item) > 180 for item in image_ids)
                or len(set(image_ids)) != len(image_ids)):
            raise TaskError("generated_album_selection_invalid", "select between 1 and 24 unique album images")
        return list(image_ids)

    def _hidden_album_ids(self, context):
        return hidden_album_ids(self.runtime, context)

    def _hide_album_ids(self, context, image_ids):
        key = ALBUM_HIDDEN_KEY_PREFIX + context.key
        with self.runtime.transaction() as connection:
            row = connection.execute("SELECT value FROM runtime_metadata WHERE key=?", (key,)).fetchone()
            try:
                hidden = set(json.loads(row["value"])) if row is not None else set()
            except (TypeError, ValueError):
                hidden = set()
            hidden.update(image_ids)
            payload = json.dumps(sorted(hidden), ensure_ascii=True, separators=(",", ":"))
            connection.execute(
                "INSERT INTO runtime_metadata(key,value) VALUES(?,?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, payload))
        return hidden

    def _resolve_album_item(self, owner, context, at, image_id):
        if isinstance(image_id, str) and image_id.startswith(DAILY_OUTFIT_IMAGE_PREFIX):
            loaded = load_daily_outfit_record(self.runtime, owner, image_id)
            if loaded is None:
                raise TaskError("generated_image_missing", "the selected album image is unavailable")
            return _build_daily_outfit_album_item(loaded)
        return _call_with_supported_kwargs(
            self.application.messages.generated_images.album_image,
            context, at, image_id, include_groups=True,
        )

    def export_album(self, operator, context, *, at, image_ids):
        identifiers = self._album_selection(image_ids)
        owner = self._admit(operator, context, at)
        archive = BytesIO()
        total = 0
        with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as bundle:
            for index, image_id in enumerate(identifiers, 1):
                item = self._resolve_album_item(owner, context, at, image_id)
                total += len(item.content)
                if total > ALBUM_EXPORT_BYTES:
                    raise TaskError("generated_album_export_too_large",
                                    "the selected album export exceeds the size limit")
                extension = {"image/png": "png", "image/jpeg": "jpg", "image/webp": "webp"}.get(
                    getattr(item.descriptor, "mime_type", ""), "bin")
                stem = str(item.created_at).replace(":", "").replace("-", "").replace("+", "")[:18]
                bundle.writestr(f"album-{index:02d}-{stem}.{extension}", item.content)
        data = archive.getvalue()
        return {"filename": "companion-album-" + at.strftime("%Y%m%d-%H%M%S") + ".zip",
                "mime_type": "application/zip",
                "data_url": "data:application/zip;base64," + base64.b64encode(data).decode("ascii"),
                "count": len(identifiers)}

    def hide_album_images(self, operator, context, *, at, image_ids):
        identifiers = self._album_selection(image_ids)
        owner = self._admit(operator, context, at)
        for image_id in identifiers:
            # Hiding is a non-destructive gallery projection.  A stale native
            # item may no longer be readable (expired source, changed batch),
            # but the operator must still be able to remove its card.  Do not
            # let one unreadable image abort the whole selection.
            try:
                self._resolve_album_item(owner, context, at, image_id)
            except TaskError:
                pass
        hidden = self._hide_album_ids(context, identifiers)
        return {"hidden": len(identifiers), "hidden_total": len(hidden)}

    def album_copy_cleanup(self, operator, context, *, at, image_ids, confirmation_token=None):
        identifiers = self._album_selection(image_ids)
        owner = self._admit(operator, context, at)
        if confirmation_token is not None and (
            type(confirmation_token) is not str or not _HEX64_RE.fullmatch(confirmation_token)
        ):
            raise TaskError("generated_album_copy_preview_stale", "preview the album copies before removing them")
        scope_key = digest([context.key, operator.principal, operator.binding_id,
                            operator.binding_revision, sorted(identifiers)])

        def entries():
            for image_id in identifiers:
                item = self._resolve_album_item(owner, context, at, image_id)
                if item.image_id != image_id or not item.content:
                    raise TaskError("generated_image_missing", "the selected album image is unavailable")
                yield item

        try:
            result = cleanup_generated_album_copies(
                Path(self.runtime.data_root), entries(), role_id=context.role_binding.role.subject_id,
                owner=owner, scope_key=scope_key, confirmation_token=confirmation_token,
            )
        except TaskError:
            raise
        except (OSError, ValueError) as error:
            raise TaskError("generated_album_folder_unavailable", "the generated album folder could not be read") from error
        if result is None:
            raise TaskError("generated_album_copy_preview_stale", "the album copies changed since they were previewed")
        return result

    @staticmethod
    def _purge_scope(operator, context):
        return digest([context.key, operator.principal, operator.binding_id, operator.binding_revision])

    def purge_album_images(self, operator, context, *, at, image_ids, confirmation_token=None, native=None):
        """Two-step confirmed physical deletion across all 3 image stores with ref-count GC."""
        from companion_v2.storage.album_gc import preview_or_purge_album_images

        identifiers = self._album_selection(image_ids)
        owner = self._admit(operator, context, at)
        if confirmation_token is not None and (
            type(confirmation_token) is not str or not _HEX64_RE.fullmatch(confirmation_token)
        ):
            raise TaskError("generated_album_purge_preview_stale", "preview the album purge before deleting files")
        scope_key = self._purge_scope(operator, context)
        role_id = getattr(getattr(getattr(context, "role_binding", None), "role", None), "subject_id", None)
        try:
            result = preview_or_purge_album_images(
                self.runtime,
                context,
                owner=owner,
                role_id=role_id,
                scope_key=scope_key,
                image_ids=identifiers,
                resolver=lambda img_id: self._resolve_album_item(owner, context, at, img_id),
                native=native,
                authorize=lambda: self._admit(operator, context, self.application.now()),
                at=at, today_iso=self._local_date(self.application, context, at),
                confirmation_token=confirmation_token,
            )
        except TaskError:
            raise
        except (OSError, ValueError, TypeError, KeyError, sqlite3.Error) as error:
            raise TaskError("generated_album_purge_failed", "the album image stores could not be updated") from error
        if result is None:
            raise TaskError("generated_album_purge_preview_stale", "the selected album images changed since preview")
        return result

    def album_storage_audit(self, operator, context, *, at, native=None):
        """Read-only 3-store disk usage, duplicate-copy, and orphan audit diagnostics."""
        from companion_v2.storage.album_retention import (
            audit_three_image_stores,
            read_album_retention_policy,
        )

        owner = self._admit(operator, context, at)
        audit = audit_three_image_stores(self.runtime, owner=owner, role_id=context.role_binding.role.subject_id,
                                         native=native, today=self._local_date(self.application, context, at))
        from companion_v2.storage.album_gc import pending_purges
        audit["pending_purges"] = pending_purges(
            self.runtime, owner=owner, role_id=context.role_binding.role.subject_id,
            scope_key=self._purge_scope(operator, context),
        )
        audit["retention_policy"] = read_album_retention_policy(self.runtime, owner).to_dict()
        return audit

    def album_retention_settings(self, operator, context, *, at, updates=None, apply_now=False, confirmation_token=None):
        """Read, update, preview, or apply the opt-in album retention policy."""
        from companion_v2.storage.album_retention import (
            AlbumRetentionPolicy,
            evaluate_album_retention,
            read_album_retention_policy,
            save_album_retention_policy,
        )

        owner = self._admit(operator, context, at)
        if type(apply_now) is not bool or (apply_now and (
                updates is not None or type(confirmation_token) is not str or not _HEX64_RE.fullmatch(confirmation_token))):
            raise TaskError("album_retention_preview_stale", "save and preview before confirming retention")
        if updates is not None:
            try:
                current = read_album_retention_policy(self.runtime, owner).to_dict()
                merged = {**current, **updates} if type(updates) is dict else updates
                from .album_schedule import set_schedule
                with self.runtime.transaction() as db:
                    self._admit(operator, context, at)
                    policy = save_album_retention_policy(self.runtime, owner, AlbumRetentionPolicy.parse(merged))
                    set_schedule(db, owner, context=context, operator=operator, at=at, policy=policy,
                                 scope_key=self._purge_scope(operator, context))
            except ValueError as error:
                raise TaskError("album_retention_policy_invalid", str(error)) from error
        else:
            policy = read_album_retention_policy(self.runtime, owner)
        role_id = getattr(getattr(getattr(context, "role_binding", None), "role", None), "subject_id", None)
        try:
            evaluation = evaluate_album_retention(
                self.runtime, owner=owner, role_id=role_id, policy=policy, now=at, apply=apply_now,
                confirmation_token=confirmation_token, today_iso=self._local_date(self.application, context, at),
                scope_key=self._purge_scope(operator, context),
                authorize=lambda: self._admit(operator, context, self.application.now()),
            )
        except (OSError, ValueError, KeyError, sqlite3.Error) as error:
            raise TaskError("album_retention_preview_stale", "verify the current retention preview") from error
        return {"policy": policy.to_dict(), "evaluation": evaluation}

    def album_orphan_cleanup(self, operator, context, *, at, confirmation_token=None, native=None):
        """Two-step confirmed orphan sweep across all 3 image stores."""
        from companion_v2.storage.album_retention import sweep_image_store_orphans

        owner = self._admit(operator, context, at)
        if confirmation_token is not None and (
            type(confirmation_token) is not str or not _HEX64_RE.fullmatch(confirmation_token)
        ):
            raise TaskError("album_orphan_preview_stale", "preview orphan files before cleaning them")
        scope_key = digest([context.key, operator.principal, operator.binding_id, operator.binding_revision, "orphans"])
        result = sweep_image_store_orphans(
            self.runtime, scope_key=scope_key, confirmation_token=confirmation_token, native=native,
            owner=owner, role_id=context.role_binding.role.subject_id, today=self._local_date(self.application, context, at),
            authorize=lambda: self._admit(operator, context, self.application.now()),
        )
        if result is None:
            raise TaskError("album_orphan_preview_stale", "orphan files changed since they were previewed")
        return result

    def album_retention(self, operator, context, *, at, changes=None):
        owner = self._admit(operator, context, at)
        if changes is None:
            return read_copy_retention(self.runtime, owner)
        policy = copy_retention_policy(**changes)
        self.album_retention_settings(operator, context, at=at, updates=policy)
        return policy

    def cleanup_retention_copies(self, operator, context, *, at, confirmation_token=None):
        owner = self._admit(operator, context, at)
        policy = read_copy_retention(self.runtime, owner)
        expired = expired_copy_ids(self._iter_album_items(context, at, owner=owner), policy, at=at)
        candidates = expired | self._hidden_album_ids(context)
        scope_key = digest(["copy-retention", context.key, owner, operator.principal, operator.binding_id,
                            operator.binding_revision, policy, sorted(candidates)])

        def entries():
            for image_id in sorted(candidates):
                try:
                    item = self._resolve_album_item(owner, context, at, image_id)
                except TaskError as error:
                    if error.code == "generated_image_missing":
                        continue
                    raise
                if item.image_id == image_id and item.content:
                    yield item

        result = cleanup_generated_album_copies(
            Path(self.runtime.data_root), entries(), role_id=context.role_binding.role.subject_id,
            owner=owner, scope_key=scope_key, confirmation_token=confirmation_token,
        )
        if result is None:
            raise TaskError("generated_album_copy_preview_stale", "preview the current copies again")
        return result

    def _iter_album_items(self, context, at, *, owner=None):
        hidden = self._hidden_album_ids(context)
        cursor = None
        seen_cursors = set()
        seen_ids = set()
        while True:
            page = _call_with_supported_kwargs(
                self.application.messages.generated_images.album_page,
                context, at, limit=ALBUM_SYNC_PAGE_LIMIT, cursor=cursor, include_groups=True,
            )
            for item in page.get("items") or ():
                image_id = getattr(item, "image_id", None)
                if not image_id or image_id in hidden or image_id in seen_ids:
                    continue
                seen_ids.add(image_id)
                yield item
            next_cursor = page.get("next_cursor")
            if not next_cursor or next_cursor in seen_cursors:
                break
            seen_cursors.add(next_cursor)
            cursor = next_cursor
        if owner:
            for record in list_daily_outfit_records(self.runtime, owner, hidden_ids=hidden):
                image_id = record["image_id"]
                if image_id in seen_ids:
                    continue
                loaded = load_daily_outfit_record(self.runtime, owner, image_id)
                if loaded is None:
                    continue
                seen_ids.add(image_id)
                yield _build_daily_outfit_album_item(loaded)

    def open_album_folder(self, operator, context, *, at, role_id=None, sync=True):
        owner = self._admit(operator, context, at)
        if type(sync) is not bool:
            raise TaskError("image_material_request_invalid", "album folder sync must be a boolean")
        from pathlib import Path
        root = Path(self.runtime.data_root).resolve()
        if not root.is_dir():
            raise TaskError("generated_album_folder_unavailable", "the generated album folder is unavailable")
        bound_role = getattr(getattr(getattr(context, "role_binding", None), "role", None), "subject_id", None)
        if role_id is not None:
            if type(role_id) is not str:
                raise TaskError("generated_album_folder_unavailable", "the requested role identifier is invalid")
            if not role_id.strip():
                effective_role_id = None
            elif role_id != bound_role:
                raise TaskError("reference_target_changed", "the requested role does not match the active role context")
            else:
                effective_role_id = role_id
        else:
            effective_role_id = bound_role if isinstance(bound_role, str) and bound_role.strip() else None
        try:
            if sync:
                entries = self._iter_album_items(context, at, owner=owner) if effective_role_id is not None else ()
                if effective_role_id is not None:
                    policy = read_copy_retention(self.runtime, owner)
                    if policy["enabled"]:
                        expired = expired_copy_ids(entries, policy, at=at)
                        entries = (entry for entry in self._iter_album_items(context, at, owner=owner)
                                   if entry.image_id not in expired)
                result = sync_generated_album_folder(
                    root, entries, role_id=effective_role_id, owner=owner, runtime=self.runtime,
                )
            else:
                folder = prepare_album_folder(root, effective_role_id, owner=owner)
                result = {"path": str(folder), "synced_count": 0, "total_count": None}
        except (OSError, ValueError) as error:
            raise TaskError("generated_album_folder_unavailable", "the generated album folder could not be prepared") from error
        target = Path(clean_windows_path(result["path"]) if os.name == "nt" else result["path"])
        if not target.is_dir():
            raise TaskError("generated_album_folder_unavailable", "the generated album folder is unavailable")
        try:
            outcome = open_local_folder(target)
        except (OSError, AttributeError, ValueError) as error:
            raise TaskError("generated_album_open_failed", "the generated album folder could not be opened") from error
        if isinstance(outcome, FolderOpenResult):
            opened_path = outcome.path or str(target)
            opened = bool(outcome.opened)
            reason = outcome.reason
        else:
            opened_path = outcome if isinstance(outcome, str) and outcome else str(target)
            opened = True
            reason = ""
        payload = {
            "path": opened_path,
            "opened": opened,
            "synced_count": result["synced_count"],
            "total_count": result["total_count"],
        }
        if not opened and reason:
            payload["reason"] = reason
        return payload

    @staticmethod
    def _resolve_album_mime_type(content: bytes, declared: str = "") -> str:
        normalized = (declared or "").strip().lower()
        if normalized in _SAFE_IMAGE_MIMES:
            return normalized
        if content.startswith(b"\x89PNG\r\n\x1a\n"):
            return "image/png"
        if content.startswith(b"\xff\xd8\xff"):
            return "image/jpeg"
        if content[:4] == b"RIFF" and content[8:12] == b"WEBP":
            return "image/webp"
        if content[:6] in {b"GIF87a", b"GIF89a"}:
            return "image/gif"
        return "application/octet-stream"

    @staticmethod
    def _render_album_thumbnail(payload: bytes, *, size: int = ALBUM_THUMBNAIL_SIZE) -> bytes:
        try:
            with open_bounded_image(payload, image_module=Image) as source:
                source.load()
                preview = ImageOps.exif_transpose(source)
                preview.thumbnail((size, size), Image.Resampling.LANCZOS)
                if preview.mode in ("RGBA", "LA") or (preview.mode == "P" and "transparency" in preview.info):
                    rgba = preview.convert("RGBA")
                    canvas = Image.new("RGB", rgba.size, "#f3f4f4")
                    canvas.paste(rgba, mask=rgba.getchannel("A"))
                else:
                    canvas = preview.convert("RGB")
                thumbnail = BytesIO()
                canvas.save(thumbnail, format="JPEG", quality=ALBUM_THUMBNAIL_QUALITY, optimize=True)
        except (ImageDecodeBoundsError, OSError, ValueError) as error:
            raise TaskError("generated_album_thumbnail_invalid", "an album preview cannot be safely decoded") from error
        data = thumbnail.getvalue()
        if not data or len(data) > THUMBNAIL_BYTES:
            raise TaskError("generated_album_thumbnail_invalid", "an album preview exceeds its image budget")
        return data

    def _album_thumbnail_bytes(self, item) -> bytes:
        raw_hash = getattr(getattr(item, "descriptor", None), "content_hash", "")
        if isinstance(raw_hash, str) and _HEX64_RE.fullmatch(raw_hash.lower()):
            content_hash = raw_hash.lower()
        else:
            content_hash = sha256(item.content).hexdigest()
        cache_key = (content_hash, ALBUM_THUMBNAIL_SIZE)
        with _ALBUM_THUMBNAIL_LOCK:
            cached = _ALBUM_THUMBNAIL_MEMORY.get(cache_key)
            if cached is not None:
                _ALBUM_THUMBNAIL_MEMORY.move_to_end(cache_key)
                return cached
        cache_dir = _thumbnail_cache_dir(getattr(self.runtime, "data_root", None))
        disk_hit = _read_disk_thumbnail(cache_dir, content_hash, ALBUM_THUMBNAIL_SIZE)
        if disk_hit is not None:
            with _ALBUM_THUMBNAIL_LOCK:
                _ALBUM_THUMBNAIL_MEMORY[cache_key] = disk_hit
                _ALBUM_THUMBNAIL_MEMORY.move_to_end(cache_key)
                while len(_ALBUM_THUMBNAIL_MEMORY) > ALBUM_THUMBNAIL_MEMORY_CAP:
                    _ALBUM_THUMBNAIL_MEMORY.popitem(last=False)
            return disk_hit
        data = self._render_album_thumbnail(item.content, size=ALBUM_THUMBNAIL_SIZE)
        _write_disk_thumbnail(cache_dir, content_hash, ALBUM_THUMBNAIL_SIZE, data)
        with _ALBUM_THUMBNAIL_LOCK:
            _ALBUM_THUMBNAIL_MEMORY[cache_key] = data
            _ALBUM_THUMBNAIL_MEMORY.move_to_end(cache_key)
            while len(_ALBUM_THUMBNAIL_MEMORY) > ALBUM_THUMBNAIL_MEMORY_CAP:
                _ALBUM_THUMBNAIL_MEMORY.popitem(last=False)
        return data

    def _format_album_entry(self, item) -> dict:
        mime_type = self._resolve_album_mime_type(
            item.content, getattr(item.descriptor, "mime_type", ""))
        filename = album_filename(
            item.image_id, item.created_at, item.action, item.content, mime_type=mime_type)
        data = self._album_thumbnail_bytes(item)
        entry = {
            "image_id": item.image_id,
            "filename": filename,
            "mime_type": mime_type,
            "size_bytes": len(item.content),
            "created_at": item.created_at,
            "action": item.action,
            "origin_kind": getattr(item, "origin_kind", "private") or "private",
            "origin_scope_id": getattr(item, "origin_scope_id", "") or "",
            "width": item.descriptor.width,
            "height": item.descriptor.height,
            "thumbnail": "data:image/jpeg;base64," + base64.b64encode(data).decode("ascii"),
        }
        local_date = getattr(item, "local_date", "")
        if isinstance(local_date, str) and local_date:
            entry["local_date"] = local_date
        weather = getattr(item, "weather", None)
        if isinstance(weather, dict):
            entry["weather"] = weather
        activities = getattr(item, "activities", None)
        if isinstance(activities, list) and activities:
            entry["activities"] = list(activities)
        return entry

    def _fetch_generated_album_visible(self, context, at, *, start_cursor, limit, hidden,
                                       origin_kind=None, origin_scope_id=None):
        current_cursor = start_cursor
        seen_cursors = set()
        visible = []
        next_cursor = None
        for _ in range(8):
            page = _call_with_supported_kwargs(
                self.application.messages.generated_images.album_page,
                context, at, limit=limit, cursor=current_cursor,
                include_groups=True, origin_kind=origin_kind, origin_scope_id=origin_scope_id,
            )
            next_cursor = page.get("next_cursor")
            visible = [item for item in page["items"] if item.image_id not in hidden]
            if visible or not next_cursor or next_cursor in seen_cursors:
                break
            seen_cursors.add(next_cursor)
            current_cursor = next_cursor
        return visible, next_cursor

    def album(self, operator, context, *, at, cursor=None, limit=ALBUM_LIMIT,
              origin_kind=None, origin_scope_id=None):
        owner = self._admit(operator, context, at)
        if type(limit) is not int or isinstance(limit, bool) or not 1 <= limit <= ALBUM_MAX_LIMIT:
            raise TaskError("generated_album_limit_invalid", "the album page size is outside its bounds")
        if origin_kind is not None:
            if type(origin_kind) is not str or origin_kind not in ALBUM_ORIGIN_KINDS:
                raise TaskError("generated_album_filter_invalid", "unsupported album origin filter")
            normalized_kind = None if origin_kind == "all" else origin_kind
        else:
            normalized_kind = None
        if origin_scope_id is not None:
            if (type(origin_scope_id) is not str or len(origin_scope_id) > 128
                    or origin_scope_id != origin_scope_id.strip()
                    or any(ord(ch) < 32 for ch in origin_scope_id)):
                raise TaskError("generated_album_filter_invalid", "invalid album origin scope filter")
            normalized_scope = origin_scope_id or None
        else:
            normalized_scope = None
        hidden = self._hidden_album_ids(context)
        include_outfits = normalized_kind in (None, "daily_outfit") and normalized_scope is None
        outfit_records = list_daily_outfit_records(self.runtime, owner, hidden_ids=hidden) if include_outfits else []
        gen_cursor, gen_done, outfit_offset, gen_skip, saved_gen_limit, is_merged = _decode_merged_album_cursor(cursor)

        if not outfit_records and not is_merged:
            visible, next_cursor = self._fetch_generated_album_visible(
                context, at, start_cursor=cursor, limit=limit, hidden=hidden,
                origin_kind=normalized_kind, origin_scope_id=normalized_scope,
            )
            items = [self._format_album_entry(item) for item in visible]
            counter = getattr(self.application.messages.generated_images, "album_count", None)
            if callable(counter):
                counted = _call_with_supported_kwargs(
                    counter, context, at, hidden_ids=hidden,
                    include_groups=True, origin_kind=normalized_kind, origin_scope_id=normalized_scope,
                )
                total = max(counted, len(items)) if (type(counted) is int and counted >= 0) else None
            else:
                total = len(items) if (cursor is None and next_cursor is None) else None
            return {"items": items, "next_cursor": next_cursor, "total": total}

        fetch_limit = saved_gen_limit if (gen_skip > 0 and saved_gen_limit is not None) else limit
        gen_raw = []
        gen_next = None
        seen_refill = set()
        if not gen_done:
            gen_raw, gen_next = self._fetch_generated_album_visible(
                context, at, start_cursor=gen_cursor, limit=fetch_limit, hidden=hidden,
                origin_kind=normalized_kind, origin_scope_id=normalized_scope,
            )
            if gen_skip >= len(gen_raw):
                if gen_next and gen_next not in seen_refill:
                    seen_refill.add(gen_next)
                    gen_cursor = gen_next
                    gen_skip = 0
                    fetch_limit = limit
                    gen_raw, gen_next = self._fetch_generated_album_visible(
                        context, at, start_cursor=gen_cursor, limit=fetch_limit, hidden=hidden,
                        origin_kind=normalized_kind, origin_scope_id=normalized_scope,
                    )
                else:
                    gen_done = True
                    gen_raw = []
                    gen_next = None
                    gen_skip = 0

        gi = gen_skip
        oi = outfit_offset
        items = []
        while len(items) < limit:
            if not gen_done and gi >= len(gen_raw):
                if gen_next and gen_next not in seen_refill:
                    seen_refill.add(gen_next)
                    gen_cursor = gen_next
                    gen_skip = 0
                    fetch_limit = limit
                    gen_raw, gen_next = self._fetch_generated_album_visible(
                        context, at, start_cursor=gen_cursor, limit=fetch_limit, hidden=hidden,
                        origin_kind=normalized_kind, origin_scope_id=normalized_scope,
                    )
                    gi = 0
                else:
                    gen_done = True
                    gen_raw = []
                    gen_next = None
                    gen_skip = 0
                    gi = 0
            has_g = (not gen_done) and gi < len(gen_raw)
            has_o = oi < len(outfit_records)
            if not has_g and not has_o:
                break
            if has_g and not has_o:
                items.append(self._format_album_entry(gen_raw[gi]))
                gi += 1
                continue
            if not has_g and has_o:
                loaded = load_daily_outfit_record(self.runtime, owner, outfit_records[oi]["image_id"])
                oi += 1
                if loaded is not None:
                    items.append(self._format_album_entry(_build_daily_outfit_album_item(loaded)))
                continue
            g_item = gen_raw[gi]
            o_rec = outfit_records[oi]
            g_key = (str(g_item.created_at or ""), str(g_item.image_id or ""))
            o_key = (str(o_rec["created_at"] or ""), str(o_rec["image_id"] or ""))
            if o_key >= g_key:
                loaded = load_daily_outfit_record(self.runtime, owner, o_rec["image_id"])
                oi += 1
                if loaded is not None:
                    items.append(self._format_album_entry(_build_daily_outfit_album_item(loaded)))
            else:
                items.append(self._format_album_entry(g_item))
                gi += 1

        if gen_done:
            next_gc, next_gd, next_gs, next_gl = None, True, 0, limit
        elif gi < len(gen_raw):
            encoded_tail = None
            if gi > 0:
                encoder = getattr(self.application.messages.generated_images, "_encode_album_cursor", None)
                if callable(encoder):
                    try:
                        candidate = encoder(gen_raw[gi - 1])
                        if type(candidate) is str and 8 <= len(candidate) <= 1024:
                            encoded_tail = candidate
                    except (AttributeError, IndexError, TypeError, ValueError):
                        encoded_tail = None
            if encoded_tail is not None:
                next_gc, next_gd, next_gs, next_gl = encoded_tail, False, 0, limit
            else:
                next_gc, next_gd, next_gs, next_gl = gen_cursor, False, gi, fetch_limit
        elif gen_next:
            next_gc, next_gd, next_gs, next_gl = gen_next, False, 0, limit
        else:
            next_gc, next_gd, next_gs, next_gl = None, True, 0, limit

        has_more = (not next_gd) or (oi < len(outfit_records))
        next_cursor = (
            _encode_merged_album_cursor(next_gc, next_gd, oi, next_gs, next_gl)
            if has_more else None
        )
        counter = getattr(self.application.messages.generated_images, "album_count", None)
        if callable(counter):
            counted = _call_with_supported_kwargs(
                counter, context, at, hidden_ids=hidden,
                include_groups=True, origin_kind=normalized_kind, origin_scope_id=normalized_scope,
            )
            if type(counted) is int and counted >= 0:
                total = max(counted + len(outfit_records), len(items))
            else:
                total = None
        else:
            total = len(items) if (cursor is None and next_cursor is None) else None
        return {"items": items, "next_cursor": next_cursor, "total": total}

    def album_image(self, operator, context, *, at, image_id):
        owner = self._admit(operator, context, at)
        if type(image_id) is not str or not 1 <= len(image_id) <= 180:
            raise TaskError("generated_image_missing", "select one image from this role's album")
        if image_id in self._hidden_album_ids(context):
            raise TaskError("generated_image_missing", "the selected album image is unavailable")
        item = self._resolve_album_item(owner, context, at, image_id)
        payload = item.content
        if not isinstance(payload, bytes) or not payload or len(payload) > MAX_ASSET_BYTES:
            raise TaskError("generated_image_missing", "the selected album image is unavailable")
        mime_type = self._resolve_album_mime_type(
            payload, getattr(item.descriptor, "mime_type", ""))
        filename = album_filename(
            item.image_id, item.created_at, item.action, payload, mime_type=mime_type)
        response = {
            "image_id": item.image_id,
            "filename": filename,
            "mime_type": mime_type,
            "width": item.descriptor.width,
            "height": item.descriptor.height,
            "size_bytes": len(payload),
            "created_at": item.created_at,
            "action": item.action,
            "origin_kind": getattr(item, "origin_kind", "private") or "private",
            "origin_scope_id": getattr(item, "origin_scope_id", "") or "",
            "data_url": f"data:{mime_type};base64," + base64.b64encode(payload).decode("ascii"),
        }
        local_date = getattr(item, "local_date", "")
        if isinstance(local_date, str) and local_date:
            response["local_date"] = local_date
        weather = getattr(item, "weather", None)
        if isinstance(weather, dict):
            response["weather"] = weather
        activities = getattr(item, "activities", None)
        if isinstance(activities, list) and activities:
            response["activities"] = list(activities)
        generation_prompt = getattr(item, "generation_prompt", None)
        if isinstance(generation_prompt, dict):
            response["generation_prompt"] = generation_prompt
        return response

    def reference_image(self, operator, context, *, at, asset_id):
        """Read one full-resolution role-owned reference image for the Lightbox viewer."""
        owner = self._admit(operator, context, at)
        if type(asset_id) is not str or not 1 <= len(asset_id) <= 180:
            raise TaskError("reference_asset_missing", "select one active reference image from this role")
        asset = self.repository.get(owner, asset_id)
        if asset is None or asset.state is not ReferenceState.ACTIVE:
            raise TaskError("reference_asset_missing", "the selected reference image is unavailable")
        payload = self.repository.get_payload(owner, asset.asset_id)
        if not isinstance(payload, bytes) or not payload or len(payload) > MAX_ASSET_BYTES:
            raise TaskError("reference_asset_missing", "the selected reference image is unavailable")
        mime_type = self._resolve_album_mime_type(payload, asset.mime_type)
        width, height = _image_dimensions(payload)
        ext = {
            "image/png": ".png",
            "image/jpeg": ".jpg",
            "image/webp": ".webp",
            "image/gif": ".gif",
        }.get(mime_type, ".png")
        safe_label = re.sub(r'[\\/:*?"<>|\x00-\x1f]+', "_", (asset.label or "").strip()).strip(" .")[:80]
        filename = f"{safe_label or asset.asset_id}{ext}"
        return {
            "asset_id": asset.asset_id,
            "label": asset.label,
            "filename": filename,
            "mime_type": mime_type,
            "width": width,
            "height": height,
            "size_bytes": len(payload),
            "roles": self.repository.roles_of(owner, asset.asset_id),
            "usage": self.repository.usage_of(owner, asset.asset_id),
            "revision": asset.revision,
            "created_at": asset.created_at.isoformat() if asset.created_at else None,
            "updated_at": asset.updated_at.isoformat() if asset.updated_at else None,
            "data_url": f"data:{mime_type};base64," + base64.b64encode(payload).decode("ascii"),
        }

    @staticmethod
    def _operation_key(value):
        if (type(value) is not str or not 16 <= len(value) <= 128
                or value != value.strip() or any(ord(char) < 33 for char in value)):
            raise TaskError("reference_operation_invalid", "a bounded operation key is required")
        return value

    @staticmethod
    def _roles(values):
        if (type(values) is not list or not 1 <= len(values) <= len(IMAGE_ROLES)
                or any(type(value) is not str or value not in IMAGE_ROLES for value in values)
                or len(set(values)) != len(values)):
            raise TaskError("reference_roles_invalid", "choose one or more supported image uses")
        return tuple(sorted((ReferenceRole(value) for value in values), key=lambda role: role.value))

    @staticmethod
    def _asset_id(owner, operation_key):
        return "ref_" + digest(["role-reference-registration.v1", owner, operation_key])[:48]

    def register_from_album(self, operator, context, *, at, image_id, label, roles, operation_key):
        owner = self._admit(operator, context, at)
        reference_options, _wardrobe_options = self._settings(context)
        if not reference_options["enabled"]:
            raise TaskError("photo_reference_disabled", "turn on reference images for this role before registering one")
        if type(image_id) is not str or not 1 <= len(image_id) <= 180:
            raise TaskError("generated_image_missing", "select one image from this role's album")
        if type(label) is not str or label != label.strip() or len(label) > 120:
            raise TaskError("reference_label_invalid", "the image label must be trimmed and under 120 characters")
        operation_key = self._operation_key(operation_key)
        selected_roles = self._roles(roles)
        original = self._resolve_album_item(owner, context, at, image_id)
        payload = original.content
        if len(payload) > MAX_ASSET_BYTES:
            raise TaskError("reference_asset_too_large", "this image exceeds the 20 MiB reference limit")
        descriptor = original.descriptor
        if type(descriptor) not in (ImageDescriptor, ExternalImageDescriptor, QzoneLifeImageDescriptor):
            raise TaskError("reference_image_animated", "animated images cannot be registered as reference material")
        identifier = self._asset_id(owner, operation_key)
        media_ref = OWNED_REFERENCE_PREFIX + "album:" + sha256(image_id.encode("utf-8")).hexdigest() + ":" + identifier
        asset = ReferenceAsset(
            asset_id=identifier, kind=ReferenceKind.REFERENCE_IMAGE, role=selected_roles[0],
            content_hash=ContentDigest(descriptor.content_hash), size_bytes=len(payload),
            mime_type=descriptor.mime_type, media_ref=media_ref,
            source=ReferenceSource.OPERATOR, label=label)
        existing = self.repository.get(owner, identifier)
        expected_roles = tuple(role.value for role in selected_roles)
        if existing is not None:
            if (any(getattr(existing, field) != getattr(asset, field) for field in (
                        "asset_id", "kind", "role", "content_hash", "size_bytes", "mime_type",
                        "media_ref", "source", "label"))
                    or existing.state is not ReferenceState.ACTIVE
                    or self.repository.roles_of(owner, identifier) != expected_roles
                    or self.repository.get_payload(owner, identifier) != payload):
                raise TaskError("reference_operation_conflict", "this registration key already names different material")
            return _asset_view(self.repository, owner, existing)
        with self.runtime.transaction():
            stored = self.repository.put(owner, asset, created_at=at, payload=payload)
            for role in selected_roles[1:]:
                self.repository.add_role(owner, identifier, role, created_at=at)
        return _asset_view(self.repository, owner, stored)

    def withdraw_reference(self, operator, context, asset_id, *, at, expected_revision=None):
        owner = self._admit(operator, context, at)
        if type(asset_id) is not str or not asset_id:
            raise TaskError("reference_asset_missing", "select one registered reference image")
        return {"withdrawn": bool(self.repository.withdraw(
            owner, asset_id, updated_at=at, expected_revision=expected_revision))}

    @staticmethod
    def _tag_list(values, *, code, label):
        if type(values) is not list or any(type(tag) is not str for tag in values):
            raise TaskError(code, f"{label} must be a list of text labels")
        return tuple(sorted(values))

    @staticmethod
    def _cooldown(value):
        if type(value) is not int or isinstance(value, bool) or not 0 <= value <= 365:
            raise TaskError("wardrobe_cooldown_invalid", "rotation_cooldown_days must be an integer from 0 to 365")
        return value

    def register_wardrobe_item(self, operator, context, *, at, operation_key, name,
                               description="", tags=(), asset_id=None, slot=WardrobeSlot.WHOLE.value,
                               style_tags=None, season_tags=None, rotation_cooldown_days=0):
        owner = self._admit(operator, context, at)
        _reference_options, wardrobe_options = self._settings(context)
        if not wardrobe_options["enabled"]:
            raise TaskError("wardrobe_disabled", "turn on the wardrobe before adding entries")
        operation_key = self._operation_key(operation_key)
        clean_tags = self._tag_list(tags, code="wardrobe_tags_invalid", label="wardrobe tags")
        clean_style = (() if style_tags is None
                       else self._tag_list(style_tags, code="wardrobe_tags_invalid", label="style_tags"))
        clean_season = (() if season_tags is None
                        else self._tag_list(season_tags, code="wardrobe_tags_invalid", label="season_tags"))
        if type(slot) is not str:
            raise TaskError("wardrobe_slot_invalid", "wardrobe slot must be a supported slot name")
        try:
            coerced_slot = WardrobeSlot(slot.strip().lower())
        except ValueError as error:
            raise TaskError("wardrobe_slot_invalid", "wardrobe slot is unsupported") from error
        cooldown = self._cooldown(rotation_cooldown_days)
        if asset_id is not None:
            linked = self.repository.get(owner, asset_id) if type(asset_id) is str else None
            if (linked is None or linked.state is not ReferenceState.ACTIVE
                    or ReferenceRole.OUTFIT.value not in self.repository.roles_of(owner, asset_id)):
                raise TaskError("wardrobe_reference_invalid", "a wardrobe picture must be an active outfit reference")
        identifier = "wardrobe_" + digest(["role-wardrobe-registration.v1", owner, operation_key])[:48]
        try:
            item = WardrobeItem(
                item_id=identifier, name=name, description=description,
                tags=clean_tags, asset_id=asset_id, source=ReferenceSource.OPERATOR,
                slot=coerced_slot, style_tags=clean_style, season_tags=clean_season,
                rotation_cooldown_days=cooldown,
            )
        except ReferenceValidationError as error:
            raise TaskError("wardrobe_item_invalid", str(error)) from error
        existing = self.repository.get_item(owner, identifier)
        if existing is not None:
            if any(getattr(existing, field) != getattr(item, field) for field in (
                    "item_id", "name", "description", "tags", "asset_id", "source",
                    "slot", "style_tags", "season_tags", "rotation_cooldown_days")):
                raise TaskError("wardrobe_operation_conflict", "this wardrobe operation key already names another item")
            return _wardrobe_item_view(existing)
        stored = self.repository.put_item(owner, item, created_at=at)
        return _wardrobe_item_view(stored)

    def withdraw_wardrobe_item(self, operator, context, item_id, *, at):
        owner = self._admit(operator, context, at)
        if type(item_id) is not str or not item_id:
            raise TaskError("wardrobe_item_missing", "select one wardrobe item")
        return {"withdrawn": bool(self.repository.withdraw_item(owner, item_id, updated_at=at))}

    def list_wardrobe_outfits(self, operator, context, *, at):
        owner = self._admit(operator, context, at)
        active = self.repository.list_outfits(owner, state=ReferenceState.ACTIVE)
        withdrawn = self.repository.list_outfits(owner, state=ReferenceState.WITHDRAWN)
        return {
            "outfits": [_wardrobe_outfit_view(outfit) for outfit in (*active, *withdrawn)],
            "counts": {
                "active": len(active),
                "withdrawn": self.repository.count_outfits(owner, state=ReferenceState.WITHDRAWN),
            },
        }

    def register_wardrobe_outfit(self, operator, context, *, at, operation_key, name, slot_items,
                                 description="", style_tags=None, season_tags=None,
                                 weather_tags=None, rotation_cooldown_days=3):
        owner = self._admit(operator, context, at)
        _reference_options, wardrobe_options = self._settings(context)
        if not wardrobe_options["enabled"]:
            raise TaskError("wardrobe_disabled", "turn on the wardrobe before adding outfits")
        operation_key = self._operation_key(operation_key)
        if (type(slot_items) is not dict or not slot_items
                or any(type(slot) is not str or type(item_id) is not str for slot, item_id in slot_items.items())):
            raise TaskError("wardrobe_outfit_slots_invalid", "slot_items must map slot names to wardrobe item IDs")
        clean_style = (() if style_tags is None
                       else self._tag_list(style_tags, code="wardrobe_tags_invalid", label="style_tags"))
        clean_season = (() if season_tags is None
                        else self._tag_list(season_tags, code="wardrobe_tags_invalid", label="season_tags"))
        clean_weather = (() if weather_tags is None
                         else self._tag_list(weather_tags, code="wardrobe_tags_invalid", label="weather_tags"))
        cooldown = self._cooldown(rotation_cooldown_days)
        identifier = "outfit_" + digest(["role-wardrobe-outfit-registration.v1", owner, operation_key])[:48]
        try:
            outfit = WardrobeOutfit(
                outfit_id=identifier,
                name=name,
                description=description,
                slot_items=tuple(sorted((slot.strip().lower(), item_id.strip()) for slot, item_id in slot_items.items())),
                style_tags=clean_style,
                season_tags=clean_season,
                weather_tags=clean_weather,
                rotation_cooldown_days=cooldown,
                source=ReferenceSource.OPERATOR,
            )
        except ReferenceValidationError as error:
            raise TaskError("wardrobe_outfit_invalid", str(error)) from error
        existing = self.repository.get_outfit(owner, identifier)
        if existing is not None:
            if any(getattr(existing, field) != getattr(outfit, field) for field in (
                    "outfit_id", "name", "description", "slot_items",
                    "style_tags", "season_tags", "weather_tags", "rotation_cooldown_days", "source")):
                raise TaskError("wardrobe_operation_conflict", "this outfit operation key already names another outfit")
            return _wardrobe_outfit_view(existing)
        stored = self.repository.put_outfit(owner, outfit, created_at=at)
        return _wardrobe_outfit_view(stored)

    def withdraw_wardrobe_outfit(self, operator, context, outfit_id, *, at):
        owner = self._admit(operator, context, at)
        if type(outfit_id) is not str or not outfit_id:
            raise TaskError("wardrobe_outfit_missing", "select one wardrobe outfit")
        return {"withdrawn": bool(self.repository.withdraw_outfit(owner, outfit_id, updated_at=at))}

    def install_starter_wardrobe(self, operator, context, *, at, season=None):
        owner = self._admit(operator, context, at)
        _reference_options, wardrobe_options = self._settings(context)
        if not wardrobe_options["enabled"]:
            raise TaskError("wardrobe_disabled", "turn on the wardrobe before installing starter presets")
        clean_season = None
        if season is not None and season != "":
            if type(season) is not str or season.strip().lower() not in _VALID_SEASONS:
                raise TaskError("wardrobe_season_invalid", "season must be spring, summer, autumn, or winter")
            clean_season = season.strip().lower()
        return seed_starter_wardrobe(self.repository, owner, created_at=at, season=clean_season)

    def select_daily_outfit(self, operator, context, item_id, *, at):
        owner = self._admit(operator, context, at)
        reference_options, wardrobe_options = self._settings(context)
        if not reference_options["enabled"]:
            raise TaskError("photo_reference_disabled", "turn on reference images before choosing a daily outfit")
        if not reference_options["daily_outfit_enabled"]:
            raise TaskError("daily_outfit_disabled", "turn on daily outfit selection for this role")
        if not wardrobe_options["enabled"]:
            raise TaskError("wardrobe_disabled", "turn on the wardrobe before choosing a daily outfit")
        if type(item_id) is not str or not item_id:
            raise TaskError("wardrobe_item_missing", "select one active wardrobe item")
        local_date = self._local_date(self.application, context, at)
        selected = self.repository.select_daily_item(owner, local_date, item_id, created_at=at)
        return {"local_date": local_date, "item_id": selected.item_id, "name": selected.name,
                "asset_id": selected.asset_id, "revision": selected.revision}

    def daily_outfit_photo(self, operator, context, *, at):
        self._admit(operator, context, at)
        return self.application.daily_outfit.status(context, at=at,
            preview=lambda content: self._thumbnail(content, byte_limit=THUMBNAIL_BYTES, size=512))

    def generate_daily_outfit_photo(self, operator, context, *, at, operation_key):
        self._admit(operator, context, at)
        return self.application.daily_outfit.request(context, operation_key=self._operation_key(operation_key))

    def prepare_daily_outfit_photo(self, operator, context, *, at, operation_key):
        self._admit(operator, context, at)
        operation_key = self._operation_key(operation_key)
        outfit = self.application.daily_outfit
        requested_at = self.application.now()
        prepared = outfit.prepare_request(context, at=requested_at, operation_key=operation_key)
        return prepared, outfit.status(context, at=requested_at)
