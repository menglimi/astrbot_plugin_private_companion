"""Authenticated Dashboard API for the native image album, references and wardrobe."""

from __future__ import annotations

import asyncio
import base64
import binascii
import json
import logging

from astrbot.api.web import request

from companion_v2.configuration.models import ConfigurationError
from companion_v2.execution.models import TaskError, require
from companion_v2.foundation.outcome import Outcome
from companion_v2.foundation.refs import ScopeKind, ScopeRef
from companion_v2.identity_policy.object_access import ObjectAccessPolicy
from companion_v2.references.management import (
    ALBUM_LIMIT,
    ALBUM_MAX_LIMIT,
    ReferenceMaterialManagement,
)
from companion_v2.storage.runtime import StorageOpenError

from .management_identity import dashboard_operator


PREFIX = "/astrbot_plugin_private_companion/image-materials"
MAX_BODY = 8192
MAX_UPLOAD_BYTES = 12 * 1024 * 1024
MAX_UPLOAD_BODY = ((MAX_UPLOAD_BYTES + 2) // 3) * 4 + 16 * 1024
logger = logging.getLogger(__name__)


class ImageMaterialsWebAPI:
    def __init__(self, controller):
        self.controller = controller

    def routes(self):
        return [
            (PREFIX, self.inventory, ["GET"], "Read one role's native image materials"),
            (PREFIX + "/album", self.album, ["GET"], "Read the role-scoped generated image album"),
            (PREFIX + "/album/image", self.album_image, ["GET"], "Read one full-resolution generated album image"),
            (PREFIX + "/album/export", self.export_album, ["POST"], "Export selected generated images as a ZIP archive"),
            (PREFIX + "/album/hide", self.hide_album, ["POST"], "Remove selected generated images from the album"),
            (PREFIX + "/album/open-folder", self.open_album_folder, ["POST"], "Open the role-scoped generated album folder"),
            (PREFIX + "/album/copies/preview", self.preview_album_copies, ["POST"], "Preview removal of unchanged album copies"),
            (PREFIX + "/album/copies/cleanup", self.cleanup_album_copies, ["POST"], "Remove confirmed unchanged album copies"),
            (PREFIX + "/album/purge/preview", self.preview_album_purge, ["POST"], "Preview physical deletion of selected album images"),
            (PREFIX + "/album/purge", self.purge_album, ["POST"], "Physically purge confirmed album images across stores"),
            (PREFIX + "/album/storage-audit", self.album_storage_audit, ["GET"], "Audit disk usage and orphans across all 3 image stores"),
            (PREFIX + "/album/retention", self.album_retention, ["GET", "POST"], "Read or update opt-in album retention policy"),
            (PREFIX + "/album/orphans/preview", self.preview_album_orphans, ["POST"], "Preview orphan files across all 3 image stores"),
            (PREFIX + "/album/orphans/cleanup", self.cleanup_album_orphans, ["POST"], "Clean confirmed orphan files across all 3 image stores"),
            (PREFIX + "/album/retention/save", self.save_album_retention, ["POST"], "Set role album copy retention"),
            (PREFIX + "/album/retention/preview", self.preview_retention, ["POST"], "Preview eligible album copies"),
            (PREFIX + "/album/retention/cleanup", self.cleanup_retention, ["POST"], "Recycle confirmed album copies"),
            (PREFIX + "/references/image", self.reference_image, ["GET"], "Read one full-resolution reference image"),
            (PREFIX + "/references/upload", self.upload_reference, ["POST"], "Upload one role-owned reference image"),
            (PREFIX + "/references", self.register_reference, ["POST"], "Register one explicit album image reference"),
            (PREFIX + "/references/update", self.update_reference, ["POST"], "Update one role image reference"),
            (PREFIX + "/references/order", self.reorder_references, ["POST"], "Save one role's reference gallery order"),
            (PREFIX + "/references/withdraw", self.withdraw_reference, ["POST"], "Withdraw one role image reference"),
            (PREFIX + "/wardrobe", self.register_wardrobe, ["POST"], "Add one role wardrobe item"),
            (PREFIX + "/wardrobe/withdraw", self.withdraw_wardrobe, ["POST"], "Withdraw one role wardrobe item"),
            (PREFIX + "/wardrobe/outfits", self.wardrobe_outfits, ["GET"], "List one role's named multi-slot wardrobe outfits"),
            (PREFIX + "/wardrobe/outfits/register", self.register_wardrobe_outfit, ["POST"], "Add one named multi-slot wardrobe outfit"),
            (PREFIX + "/wardrobe/outfits/withdraw", self.withdraw_wardrobe_outfit, ["POST"], "Withdraw one named wardrobe outfit"),
            (PREFIX + "/wardrobe/starter", self.install_starter_wardrobe, ["POST"], "Install curated starter multi-slot wardrobe presets"),
            (PREFIX + "/daily-outfit", self.select_daily_outfit, ["POST"], "Choose today's role outfit"),
            (PREFIX + "/daily-outfit/photo", self.daily_outfit_photo, ["GET"], "Read today's generated outfit photo"),
            (PREFIX + "/daily-outfit/generate", self.generate_daily_outfit_photo, ["POST"], "Generate today's role outfit photo"),
        ]

    @staticmethod
    def _request_username(*, allowed_query=()):
        username = request.username
        if type(username) is not str or not username.strip() or username.startswith("api_key:"):
            raise TaskError("dashboard_identity_required", "sign in to the AstrBot Dashboard")
        query = request.query
        query_keys = tuple(query.keys())
        getlist = getattr(query, "getlist", None)
        if set(query_keys).difference(allowed_query) or (
                callable(getlist) and any(len(getlist(key)) != 1 for key in query_keys)):
            raise TaskError("image_material_request_invalid", "unexpected query fields")
        return username

    def _snapshot(self):
        controller = self.controller
        if controller._terminated:
            raise TaskError("staging_host_terminated", "the plugin has stopped")
        session = controller.session or controller.last_session
        runtime = controller.runtime
        if session is None or runtime is None:
            raise TaskError("staging_not_initialized", "load the V2 profile before managing image materials")
        context = session.profile.target
        if getattr(context, "scope", None) is None or context.scope.kind is not ScopeKind.PRIVATE:
            raise TaskError("reference_scope_invalid", "select a configured private target and role")
        if session.application.runtime is not runtime:
            raise TaskError("staging_profile_changed", "the selected profile no longer owns this V2 data root")
        return session, runtime, context, controller.now()

    @staticmethod
    def _authorize_material_access(username, session, runtime, context, at):
        operator = dashboard_operator(runtime, username, at=at)
        require(ObjectAccessPolicy(runtime).feature_access(
            operator,
            scope=ScopeRef(runtime.installation_id, "companion", ScopeKind.SYSTEM, "page.management"),
            action="memory.manage",
            observed_at=at,
        ))
        return operator, context, at, ReferenceMaterialManagement(session.application)

    @staticmethod
    def _document(raw, expected, optional=()):
        def unique(pairs):
            result = {}
            for key, value in pairs:
                if key in result:
                    raise ValueError("duplicate field")
                result[key] = value
            return result

        value = json.loads(raw.decode("utf-8"), object_pairs_hook=unique,
                           parse_constant=lambda _: (_ for _ in ()).throw(ValueError("nonfinite value")))
        if (type(value) is not dict or not set(expected).issubset(value)
                or set(value).difference(set(expected).union(optional))):
            raise ValueError("unexpected or missing fields")
        return value

    async def _run(self, action, *, query=None, body=None):
        from .web_api import outcome_response

        controller = self.controller
        try:
            username = self._request_username(allowed_query=query or ())
            async with controller._control_lock:
                session, runtime, context, at = await asyncio.to_thread(self._snapshot)

            resolved_ctx = context
            resolved_at = at

            def execute():
                nonlocal resolved_ctx, resolved_at
                operator, ctx, observed_at, manager = self._authorize_material_access(
                    username, session, runtime, context, at)
                resolved_ctx, resolved_at = ctx, observed_at
                if action == "inventory":
                    return manager.inventory(operator, ctx, at=observed_at)
                if action == "album":
                    return manager.album(operator, ctx, at=observed_at, **query)
                if action == "album_image":
                    return manager.album_image(operator, ctx, at=observed_at, **query)
                if action == "reference_image":
                    return manager.reference_image(operator, ctx, at=observed_at, **query)
                if action == "export_album":
                    return manager.export_album(operator, ctx, at=observed_at, image_ids=body["image_ids"])
                if action == "hide_album":
                    return manager.hide_album_images(operator, ctx, at=observed_at, image_ids=body["image_ids"])
                if action == "album_retention":
                    return manager.album_retention(operator, ctx, at=observed_at, changes=body)
                if action in {"preview_retention", "cleanup_retention"}:
                    if action == "cleanup_retention" and type(body["confirmation_token"]) is not str:
                        raise TaskError("generated_album_copy_preview_stale", "preview the current copies again")
                    return manager.cleanup_retention_copies(operator, ctx, at=observed_at, **body)
                if action == "open_album_folder":
                    return manager.open_album_folder(
                        operator, ctx, at=observed_at, role_id=body.get("role_id"), sync=body.get("sync", True))
                if action in {"preview_album_copies", "cleanup_album_copies"}:
                    if action == "cleanup_album_copies" and type(body["confirmation_token"]) is not str:
                        raise TaskError("generated_album_copy_preview_stale", "preview the album copies before removing them")
                    return manager.album_copy_cleanup(operator, ctx, at=observed_at, **body)
                if action in {"preview_album_purge", "purge_album", "album_storage_audit",
                              "preview_album_orphans", "cleanup_album_orphans"}:
                    from companion_v2.storage.album_gc import discover_native_image_dir
                    from .native_extensions.image_album_maintenance import NativeAlbumMaintenance

                    directory = discover_native_image_dir(runtime.data_root)
                    native = NativeAlbumMaintenance(directory) if directory else None
                if action in {"preview_album_purge", "purge_album"}:
                    if action == "purge_album" and type(body["confirmation_token"]) is not str:
                        raise TaskError("generated_album_purge_preview_stale", "preview the album purge before deleting files")
                    return manager.purge_album_images(operator, ctx, at=observed_at, native=native, **body)
                if action == "album_storage_audit":
                    return manager.album_storage_audit(operator, ctx, at=observed_at, native=native)
                if action == "album_retention_get":
                    settings = manager.album_retention_settings(operator, ctx, at=observed_at)
                    return {**settings, **manager.album_retention(operator, ctx, at=observed_at)}
                if action == "album_retention_save":
                    updates = {k: v for k, v in body.items() if k in {"enabled", "max_age_days", "max_images", "scheduled"}}
                    return manager.album_retention_settings(
                        operator, ctx, at=observed_at, updates=updates or None,
                        apply_now=body.get("apply_now", False), confirmation_token=body.get("confirmation_token"),
                    )
                if action in {"preview_album_orphans", "cleanup_album_orphans"}:
                    if action == "cleanup_album_orphans" and type(body["confirmation_token"]) is not str:
                        raise TaskError("album_orphan_preview_stale", "preview orphan files before cleaning them")
                    return manager.album_orphan_cleanup(
                        operator, ctx, at=observed_at, native=native, confirmation_token=body.get("confirmation_token"),
                    )
                if action == "register_reference":
                    return manager.register_from_album(operator, ctx, at=observed_at, **body)
                if action == "upload_reference":
                    payload, mime_type = self._decode_upload(body["data_url"])
                    return manager.register_uploaded_reference(
                        operator, ctx, at=observed_at, payload=payload, mime_type=mime_type,
                        label=body["label"], roles=body["roles"], operation_key=body["operation_key"])
                if action == "update_reference":
                    return manager.update_reference(operator, ctx, body["asset_id"], at=observed_at,
                                                    label=body["label"], roles=body["roles"],
                                                    expected_revision=body["expected_revision"],
                                                    usage=body.get("usage"))
                if action == "reorder_references":
                    return manager.reorder_references(
                        operator, ctx, expected_asset_ids=body["expected_asset_ids"],
                        asset_ids=body["asset_ids"], at=observed_at)
                if action == "withdraw_reference":
                    return manager.withdraw_reference(operator, ctx, body["asset_id"], at=observed_at,
                                                      expected_revision=body["expected_revision"])
                if action == "register_wardrobe":
                    return manager.register_wardrobe_item(operator, ctx, at=observed_at, **body)
                if action == "withdraw_wardrobe":
                    return manager.withdraw_wardrobe_item(operator, ctx, body["item_id"], at=observed_at)
                if action == "wardrobe_outfits":
                    return manager.list_wardrobe_outfits(operator, ctx, at=observed_at)
                if action == "register_wardrobe_outfit":
                    return manager.register_wardrobe_outfit(operator, ctx, at=observed_at, **body)
                if action == "withdraw_wardrobe_outfit":
                    return manager.withdraw_wardrobe_outfit(operator, ctx, body["outfit_id"], at=observed_at)
                if action == "install_starter_wardrobe":
                    return manager.install_starter_wardrobe(operator, ctx, at=observed_at, season=body.get("season"))
                if action == "daily_outfit_photo":
                    return manager.daily_outfit_photo(operator, ctx, at=observed_at)
                if action == "generate_daily_outfit_photo":
                    return manager.prepare_daily_outfit_photo(operator, ctx, at=observed_at, **body)
                return manager.select_daily_outfit(operator, ctx, body["item_id"], at=observed_at)

            value = await asyncio.to_thread(execute)
            if action == "generate_daily_outfit_photo":
                prepared, value = value
                if prepared is not None:
                    session.application.daily_outfit._launch(*prepared)
            elif action == "select_daily_outfit" and isinstance(value, dict):
                try:
                    from .external_memory import push_daily_outfit_memory
                    outfit_name = str(value.get("name") or value.get("description") or value.get("item_id") or "").strip()
                    local_day = str(value.get("local_date") or resolved_at.date().isoformat())
                    if outfit_name:
                        await push_daily_outfit_memory(
                            session.application,
                            resolved_ctx,
                            local_date=local_day,
                            outfit_summary=outfit_name,
                            image_id=str(value.get("asset_id") or value.get("item_id") or ""),
                            occurred_at=resolved_at.isoformat(),
                        )
                except (NameError, UnboundLocalError):
                    raise
                except Exception as error:  # noqa: BLE001 - side-channel memory push never fails selection
                    logger.warning(
                        "[ImageMaterialAPI] 推送每日穿搭记忆失败 error_type=%s",
                        type(error).__name__,
                        exc_info=True,
                    )
            return outcome_response(Outcome.success(value))
        except (TaskError, ConfigurationError) as error:
            return outcome_response(Outcome.failed(error.code, str(error)))
        except StorageOpenError:
            return outcome_response(Outcome.failed(
                "image_material_storage_unavailable",
                "image material storage is temporarily unavailable",
            ))
        except (ValueError, TypeError, KeyError):
            return outcome_response(Outcome.failed(
                "image_material_request_invalid",
                "image material values are invalid",
            ))

    async def inventory(self):
        if request.query:
            from .web_api import outcome_response
            return outcome_response(Outcome.failed("image_material_request_invalid", "unexpected query fields"))
        return await self._run("inventory")

    async def album(self):
        from .web_api import outcome_response
        from companion_v2.references.management import ALBUM_ORIGIN_KINDS

        query = request.query
        query_keys = tuple(query.keys())
        getlist = getattr(query, "getlist", None)
        if (set(query_keys) - {"cursor", "limit", "origin_kind", "origin_scope_id"}
                or (callable(getlist) and any(len(getlist(key)) != 1 for key in query_keys))):
            return outcome_response(Outcome.failed("image_material_request_invalid", "unknown or repeated album query fields"))
        cursor = query.get("cursor")
        if cursor is not None and (type(cursor) is not str or not 8 <= len(cursor) <= 1024):
            return outcome_response(Outcome.failed("generated_album_cursor_invalid", "the album cursor is invalid"))
        raw_limit = query.get("limit")
        if raw_limit is None:
            limit = ALBUM_LIMIT
        elif type(raw_limit) is str and raw_limit.isascii() and raw_limit.isdigit():
            digits = raw_limit.lstrip("0")
            limit = int(digits) if 0 < len(digits) <= len(str(ALBUM_MAX_LIMIT)) else 0
        else:
            limit = 0
        if not 1 <= limit <= ALBUM_MAX_LIMIT:
            return outcome_response(Outcome.failed(
                "generated_album_limit_invalid", "the album page size is outside its bounds"))
        album_query = {"cursor": cursor, "limit": limit}
        if "origin_kind" in query:
            origin_kind = query.get("origin_kind")
            if type(origin_kind) is not str or origin_kind not in ALBUM_ORIGIN_KINDS:
                return outcome_response(Outcome.failed(
                    "generated_album_filter_invalid", "unsupported album origin filter"))
            album_query["origin_kind"] = origin_kind
        if "origin_scope_id" in query:
            origin_scope_id = query.get("origin_scope_id")
            if (type(origin_scope_id) is not str or len(origin_scope_id) > 128
                    or origin_scope_id != origin_scope_id.strip()
                    or any(ord(ch) < 32 for ch in origin_scope_id)):
                return outcome_response(Outcome.failed(
                    "generated_album_filter_invalid", "invalid album origin scope filter"))
            album_query["origin_scope_id"] = origin_scope_id
        return await self._run("album", query=album_query)

    async def album_image(self):
        from .web_api import outcome_response

        query = request.query
        query_keys = tuple(query.keys())
        if set(query_keys) != {"image_id"} or any(len(query.getlist(key)) != 1 for key in query_keys):
            return outcome_response(Outcome.failed(
                "image_material_request_invalid", "image_id query parameter is required"))
        image_id = query.get("image_id")
        if type(image_id) is not str or not 1 <= len(image_id) <= 180:
            return outcome_response(Outcome.failed(
                "generated_image_missing", "the selected album image is unavailable"))
        return await self._run("album_image", query={"image_id": image_id})

    async def reference_image(self):
        from .web_api import outcome_response

        query = request.query
        query_keys = tuple(query.keys())
        getlist = getattr(query, "getlist", None)
        if set(query_keys) != {"asset_id"} or (callable(getlist) and any(len(getlist(key)) != 1 for key in query_keys)):
            return outcome_response(Outcome.failed(
                "image_material_request_invalid", "asset_id query parameter is required"))
        asset_id = query.get("asset_id")
        if type(asset_id) is not str or not 1 <= len(asset_id) <= 180:
            return outcome_response(Outcome.failed(
                "reference_asset_missing", "the selected reference image is unavailable"))
        return await self._run("reference_image", query={"asset_id": asset_id})

    @staticmethod
    def _decode_upload(data_url):
        if type(data_url) is not str or not data_url.startswith("data:"):
            raise TaskError("reference_image_invalid", "select a PNG, JPEG or WebP image")
        header, separator, encoded = data_url.partition(",")
        mime_type = header[5:].removesuffix(";base64").lower()
        if (not separator or not header.endswith(";base64")
                or mime_type not in {"image/png", "image/jpeg", "image/webp"}):
            raise TaskError("reference_image_type_invalid", "reference images support PNG, JPEG and WebP")
        if not encoded or len(encoded) > ((MAX_UPLOAD_BYTES + 2) // 3) * 4:
            raise TaskError("reference_upload_too_large", "reference images must be 12 MiB or smaller")
        try:
            payload = base64.b64decode(encoded, validate=True)
        except (binascii.Error, ValueError) as error:
            raise TaskError("reference_image_invalid", "the uploaded image data is incomplete") from error
        if not payload or len(payload) > MAX_UPLOAD_BYTES:
            raise TaskError("reference_upload_too_large", "reference images must be 12 MiB or smaller")
        return payload, mime_type

    async def _post(self, action, expected, *, max_body=MAX_BODY, optional=()):
        from .web_api import outcome_response

        try:
            raw = await request.body()
            if len(raw) > max_body or request.query:
                raise ValueError("request is too large or has query fields")
            body = self._document(raw, expected, optional)
        except (ValueError, TypeError, UnicodeError, RecursionError):
            return outcome_response(Outcome.failed("image_material_request_invalid", "invalid UTF-8 image material request"))
        return await self._run(action, body=body)

    async def export_album(self):
        return await self._post("export_album", {"image_ids"})

    async def hide_album(self):
        return await self._post("hide_album", {"image_ids"})

    async def open_album_folder(self):
        return await self._post("open_album_folder", set(), optional={"role_id", "sync"})

    async def preview_album_copies(self):
        return await self._post("preview_album_copies", {"image_ids"})

    async def save_album_retention(self):
        return await self._post("album_retention", {"enabled", "max_age_days", "max_images"})

    async def preview_retention(self):
        return await self._post("preview_retention", set())

    async def cleanup_retention(self):
        return await self._post("cleanup_retention", {"confirmation_token"})

    async def cleanup_album_copies(self):
        return await self._post("cleanup_album_copies", {"image_ids", "confirmation_token"})

    async def preview_album_purge(self):
        return await self._post("preview_album_purge", {"image_ids"})

    async def purge_album(self):
        return await self._post("purge_album", {"image_ids", "confirmation_token"})

    async def album_storage_audit(self):
        if request.query:
            from .web_api import outcome_response
            return outcome_response(Outcome.failed("image_material_request_invalid", "unexpected query fields"))
        return await self._run("album_storage_audit")

    async def album_retention(self):
        if getattr(request, "method", "GET").upper() == "GET":
            if request.query:
                from .web_api import outcome_response
                return outcome_response(Outcome.failed("image_material_request_invalid", "unexpected query fields"))
            return await self._run("album_retention_get")
        return await self._post(
            "album_retention_save",
            set(),
            optional={"enabled", "max_age_days", "max_images", "scheduled", "apply_now", "confirmation_token"},
        )

    async def preview_album_orphans(self):
        return await self._post("preview_album_orphans", set())

    async def cleanup_album_orphans(self):
        return await self._post("cleanup_album_orphans", {"confirmation_token"})

    async def register_reference(self):
        return await self._post("register_reference", {"image_id", "label", "roles", "operation_key"})

    async def upload_reference(self):
        return await self._post("upload_reference", {"data_url", "label", "roles", "operation_key"},
                                max_body=MAX_UPLOAD_BODY)

    async def update_reference(self):
        return await self._post("update_reference", {"asset_id", "label", "roles", "expected_revision"}, optional={"usage"})

    async def reorder_references(self):
        return await self._post("reorder_references", {"expected_asset_ids", "asset_ids"})

    async def withdraw_reference(self):
        return await self._post("withdraw_reference", {"asset_id", "expected_revision"})

    async def register_wardrobe(self):
        return await self._post(
            "register_wardrobe",
            {"operation_key", "name", "description", "tags", "asset_id"},
            optional={"slot", "style_tags", "season_tags", "rotation_cooldown_days"},
        )

    async def withdraw_wardrobe(self):
        return await self._post("withdraw_wardrobe", {"item_id"})

    async def wardrobe_outfits(self):
        if request.query:
            from .web_api import outcome_response
            return outcome_response(Outcome.failed("image_material_request_invalid", "unexpected query fields"))
        return await self._run("wardrobe_outfits")

    async def register_wardrobe_outfit(self):
        return await self._post(
            "register_wardrobe_outfit",
            {"operation_key", "name", "slot_items"},
            optional={"description", "style_tags", "season_tags", "weather_tags", "rotation_cooldown_days"},
        )

    async def withdraw_wardrobe_outfit(self):
        return await self._post("withdraw_wardrobe_outfit", {"outfit_id"})

    async def install_starter_wardrobe(self):
        return await self._post("install_starter_wardrobe", set(), optional={"season"})

    async def select_daily_outfit(self):
        return await self._post("select_daily_outfit", {"item_id"})

    async def daily_outfit_photo(self):
        return await self._run("daily_outfit_photo")

    async def generate_daily_outfit_photo(self):
        return await self._post("generate_daily_outfit_photo", {"operation_key"})
