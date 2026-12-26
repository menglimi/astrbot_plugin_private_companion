"""Authenticated V2 semantic settings and owned reaction/vocabulary catalog."""

import asyncio
import base64
import binascii
from collections import OrderedDict
import hmac
import io
import json
import logging
import sqlite3
import threading
from PIL import Image
from astrbot.api.web import request
from companion_v2.conversation.media.models import MAX_IMAGE_BYTES
from companion_v2.execution.models import TaskContext, TaskError, require
from companion_v2.expression.reaction_dedup import (
    TOMBSTONE_REASONS,
    TOMBSTONE_TTL_MANUAL_DELETE,
    TOMBSTONE_TTL_MANUAL_REJECT,
    scan_catalog_duplicates,
)
from companion_v2.foundation.outcome import Outcome
from companion_v2.foundation.refs import ScopeKind, ScopeRef
from companion_v2.identity_policy.object_access import ObjectAccessPolicy
from companion_v2.storage.semantic import COLLECTION_FILTERS
from .group_settings import GroupTarget
from .management_identity import dashboard_operator
from .media import inspect_image
from .perception_summary_cache import cache_get, cache_set, invalidate_perception_cache

PREFIX = "/astrbot_plugin_private_companion/semantic"
FIELDS = ("name", "description", "visible_text", "tags", "emotions", "intents")
logger = logging.getLogger(__name__)


class SemanticWebAPI:
    def __init__(self, controller):
        self.controller = controller
        self._preview_cache = OrderedDict()
        self._preview_cache_lock = threading.Lock()

    def routes(self):
        return [(PREFIX, self.get, ["GET"], "Read semantic catalog and actual model status"),
                (PREFIX, self.post, ["POST"], "Manage semantic models, reactions and group vocabulary")]

    def group_sessions(self, target, role_id, service):
        rows = self.controller.runtime.read_all("""SELECT context_json FROM conversation_batches
            WHERE json_extract(context_json,'$.role_binding.scope.native_scope_id')=?
            AND json_extract(context_json,'$.role_binding.scope.platform')=?
            AND json_extract(context_json,'$.role_binding.scope.bot_id')=?
            AND json_extract(context_json,'$.role_binding.scope.account_id')=?
            AND json_extract(context_json,'$.role_binding.role.subject_id')=?
            ORDER BY rowid DESC LIMIT 1000""",
            (target.group_id, target.platform_id, target.bot_id, target.account_id, role_id))
        sessions = {}
        for row in rows:
            candidate = TaskContext.restore(json.loads(row["context_json"]))
            if candidate.scope.kind is not ScopeKind.GROUP:
                continue
            session_id = candidate.scope.session_id
            if session_id in sessions:
                continue
            try:
                service.slang.memory.access.check(candidate)
                service.check(candidate)
            except TaskError:
                continue
            sessions[session_id] = candidate
            if len(sessions) == 50:
                break
        return sessions

    def group_context(self, target, role_id, session_id, service):
        rows = self.controller.runtime.read_all("""SELECT context_json FROM conversation_batches
            WHERE json_extract(context_json,'$.role_binding.scope.native_scope_id')=?
            AND json_extract(context_json,'$.role_binding.scope.platform')=?
            AND json_extract(context_json,'$.role_binding.scope.bot_id')=?
            AND json_extract(context_json,'$.role_binding.scope.account_id')=?
            AND json_extract(context_json,'$.role_binding.role.subject_id')=?
            AND json_extract(context_json,'$.role_binding.scope.session_id')=?
            ORDER BY rowid DESC LIMIT 100""",
            (target.group_id, target.platform_id, target.bot_id, target.account_id, role_id, session_id))
        for row in rows:
            candidate = TaskContext.restore(json.loads(row["context_json"]))
            if candidate.scope.kind is not ScopeKind.GROUP:
                continue
            try:
                service.slang.memory.access.check(candidate)
                service.check(candidate)
            except TaskError:
                continue
            return candidate
        return None

    def resolve(self, selection, *, username=None):
        c = self.controller
        if c._terminated:
            raise TaskError("staging_host_terminated", "plugin is stopped")
        resolved_username = request.username if username is None else username
        if type(resolved_username) is not str or not resolved_username.strip() or resolved_username.startswith("api_key:"):
            raise TaskError("dashboard_identity_required", "sign in to the AstrBot Dashboard")
        session = c.session or c.last_session
        if session is None or c.runtime is None or c.settings is None:
            raise TaskError("staging_not_initialized", "load the V2 profile first")
        operator = dashboard_operator(c.runtime, resolved_username, at=c.now())
        require(ObjectAccessPolicy(c.runtime).feature_access(operator,
            scope=ScopeRef(c.runtime.installation_id, "companion", ScopeKind.SYSTEM, "page.management"),
            action="memory.manage", observed_at=c.now()))
        service = session.application.semantics
        if service is None or service.closed:
            raise TaskError("semantic_stopped", "start V2 to manage semantic resources")
        global_value = selection.get("global")
        is_global = global_value is True or (type(global_value) is str and global_value.lower() in {"1", "true"})
        if is_global:
            if set(selection) != {"global"}:
                raise ValueError("global semantic settings cannot include a chat selection")
            return service, None
        target_id, role_id = selection.get("target_id"), selection.get("role_id")
        if not all(type(v) is str and 0 < len(v) <= 200 for v in (target_id, role_id)):
            raise ValueError("select a configured target and role")
        context = None
        if hasattr(c.settings, "all_targets"):
            target = c.settings.target(target_id)
            if not any(p.bot_id == target.bot_id and p.role_id == role_id for p in c.settings.personas):
                raise TaskError("semantic_target_unavailable", "configured role is unavailable")
            if isinstance(target, GroupTarget):
                session_id = selection.get("session_id") or target.group_id
                if type(session_id) is not str or not 0 < len(session_id) <= 200:
                    raise ValueError("invalid group session")
                context = self.group_context(target, role_id, session_id, service)
            else:
                if selection.get("session_id"):
                    raise ValueError("private selection has no group session")
                context = c.authority.context(target_id, role_id)
        else:
            if (target_id,role_id)!=(c.settings.profile_id,c.settings.role_id) or selection.get("session_id"):
                raise TaskError("semantic_target_unavailable", "select the configured private target")
            context = session.profile.target
        if context:
            service.check(context)
        return service, context

    def role_reaction_owner(self, selection, service, context):
        """Return the role-owned reaction catalog key for a validated chat selection."""
        if context is not None:
            return service.ensure_reaction_catalog(context)
        target_id, role_id = selection.get("target_id"), selection.get("role_id")
        if not target_id or not role_id:
            return None
        settings = self.controller.settings
        if not hasattr(settings, "all_targets"):
            return None
        target = settings.target(target_id)
        if not isinstance(target, GroupTarget):
            return None
        if not any(p.bot_id == target.bot_id and p.role_id == role_id for p in settings.personas):
            return None
        return service.ensure_reaction_catalog_for_role(
            self.controller.runtime.installation_id, target.bot_id, role_id)

    def recheck(self, selection, service, context, *, reaction_owner=None, username=None):
        current, target = self.resolve(selection, username=username)
        if current is not service:
            raise TaskError("semantic_scope_changed", "target changed during this operation")
        if reaction_owner is not None:
            if self.role_reaction_owner(selection, current, target) != reaction_owner:
                raise TaskError("semantic_scope_changed", "target changed during this operation")
            if target:
                service.check(target)
            return
        if (service.owner(target) if target else None)!=(service.owner(context) if context else None):
            raise TaskError("semantic_scope_changed", "target changed during this operation")
        if context:
            service.check(context)

    @staticmethod
    def public(item):
        fields = ("id", "kind", "revision", "enabled", "payload")
        result = {key: item[key] for key in fields}
        if "vector_ready" in item:
            result["vector_ready"] = item["vector_ready"]
        return result

    def reaction_thumbnail(self, service, item):
        key = (item["owner"], item["id"])
        with self._preview_cache_lock:
            cached = self._preview_cache.get(key)
            if cached is not None:
                self._preview_cache.move_to_end(key)
                return cached
        try:
            captured = service.reactions.captured(item)
            frame = captured.frames[0] if getattr(captured, "frames", ()) else captured
            with Image.open(io.BytesIO(frame.content)) as source:
                source.seek(0)
                has_alpha = "A" in source.getbands() or "transparency" in source.info
                preview = source.convert("RGBA" if has_alpha else "RGB")
                preview.thumbnail((160, 160), Image.Resampling.LANCZOS)
                output = io.BytesIO()
                if has_alpha:
                    preview.save(output, format="PNG", optimize=True)
                    mime_type = "image/png"
                else:
                    preview.save(output, format="JPEG", quality=78, optimize=True)
                    mime_type = "image/jpeg"
            value = "data:" + mime_type + ";base64," + base64.b64encode(output.getvalue()).decode("ascii")
        except Exception:
            return ""
        with self._preview_cache_lock:
            self._preview_cache[key] = value
            self._preview_cache.move_to_end(key)
            if len(self._preview_cache) > 96:
                self._preview_cache.popitem(last=False)
        return value

    def status(self, service, context, *, reaction_owner=None):
        result = service.status()
        effective_reaction_owner = service.ensure_reaction_catalog(context) if context else reaction_owner
        scope_kind = (context.scope.kind.value if context
                      else "group" if effective_reaction_owner is not None else "global")
        result.update(selection_ready=context is not None,
                      reaction_ready=effective_reaction_owner is not None,
                      scope_kind=scope_kind,
                      settings_scope="installation", catalog={})
        if effective_reaction_owner is not None or context is not None:
            slang_owner = service.owner(context) if context is not None else None
            with service.store.db() as db:
                for kind, owner in (("reaction", effective_reaction_owner), ("slang", slang_owner)):
                    if owner is None:
                        continue
                    counts = {str(r[0]):r[1] for r in db.execute("SELECT enabled,COUNT(*) FROM items WHERE owner=? AND kind=? GROUP BY enabled",(owner,kind))}
                    embedded = db.execute("""SELECT COUNT(*) FROM vectors v JOIN items i ON i.owner=v.owner AND i.kind=v.kind AND i.id=v.id
                        WHERE v.owner=? AND v.kind=? AND v.model=? AND v.revision=i.revision AND i.enabled=1""",(owner,kind,result["model_binding"])).fetchone()[0]
                    result["catalog"][kind] = {"enabled":counts.get("1",0),"disabled":counts.get("0",0),
                                               "total":sum(counts.values()),"embedded":embedded}
                    if kind == "reaction":
                        # Compute live pending/recognized/awaiting-confirmation counts across
                        # the whole catalog so progress never drifts from lifetime totals.
                        stats = db.execute(
                            """SELECT
                                 COALESCE(SUM(CASE WHEN json_extract(payload, '$.analysis')='pending' THEN 1 ELSE 0 END), 0),
                                 COALESCE(SUM(CASE WHEN json_extract(payload, '$.analysis') IN ('analyzed','auto_reviewed','manual','legacy_imported') THEN 1 ELSE 0 END), 0),
                                 COALESCE(SUM(CASE WHEN json_extract(payload, '$.collection_state')='awaiting_confirmation' AND enabled=0 THEN 1 ELSE 0 END), 0)
                               FROM items WHERE owner=? AND kind='reaction'""",
                            (owner,),
                        ).fetchone()
                        result["catalog"][kind]["pending"] = stats[0]
                        result["catalog"][kind]["recognized"] = stats[1]
                        result["catalog"][kind]["awaiting_confirmation"] = stats[2]
                        result["catalog"][kind]["manually_disabled"] = max(0, counts.get("0", 0) - stats[2])
            if effective_reaction_owner is not None and "reaction" in result["catalog"]:
                tomb_stats = service.store.count_reaction_tombstones(
                    effective_reaction_owner, now=service.reactions._now_timestamp())
                result["catalog"]["reaction"]["tombstone_count"] = tomb_stats["total"]
                result["catalog"]["reaction"]["tombstone_reasons"] = tomb_stats["by_reason"]
                result["catalog"]["reaction"]["dedup_edit_token"] = service.store.reaction_dedup_state_token(
                    effective_reaction_owner)
            result["reaction_collection"] = (service.store.reaction_collection_summary(effective_reaction_owner)
                                             if effective_reaction_owner is not None else {"totals": {}, "recent": []})
        return result

    def summary_status(self, service, context, *, reaction_owner=None):
        """Fast indexed-SQL overview summary without loading reaction blobs or thumbnails."""
        result = service.status()
        effective_reaction_owner = service.ensure_reaction_catalog(context) if context else reaction_owner
        scope_kind = (context.scope.kind.value if context
                      else "group" if effective_reaction_owner is not None else "global")
        result.update(selection_ready=context is not None,
                      reaction_ready=effective_reaction_owner is not None,
                      scope_kind=scope_kind,
                      settings_scope="installation", catalog={})
        if effective_reaction_owner is not None or context is not None:
            slang_owner = service.owner(context) if context is not None else None
            with service.store.db() as db:
                for kind, owner in (("reaction", effective_reaction_owner), ("slang", slang_owner)):
                    if owner is None:
                        continue
                    counts = {str(r[0]): r[1] for r in db.execute(
                        "SELECT enabled, COUNT(*) FROM items WHERE owner=? AND kind=? GROUP BY enabled",
                        (owner, kind),
                    )}
                    embedded = db.execute(
                        """SELECT COUNT(*) FROM vectors v JOIN items i
                           ON i.owner=v.owner AND i.kind=v.kind AND i.id=v.id
                           WHERE v.owner=? AND v.kind=? AND v.model=?
                           AND v.revision=i.revision AND i.enabled=1""",
                        (owner, kind, result["model_binding"]),
                    ).fetchone()[0]
                    result["catalog"][kind] = {
                        "enabled": counts.get("1", 0),
                        "disabled": counts.get("0", 0),
                        "total": sum(counts.values()),
                        "embedded": embedded,
                    }
                    if kind == "reaction":
                        stats = db.execute(
                            """SELECT
                                 COALESCE(SUM(CASE WHEN json_extract(payload, '$.analysis')='pending' THEN 1 ELSE 0 END), 0),
                                 COALESCE(SUM(CASE WHEN json_extract(payload, '$.analysis') IN ('analyzed','auto_reviewed','manual','legacy_imported') THEN 1 ELSE 0 END), 0),
                                 COALESCE(SUM(CASE WHEN json_extract(payload, '$.collection_state')='awaiting_confirmation' AND enabled=0 THEN 1 ELSE 0 END), 0)
                               FROM items WHERE owner=? AND kind='reaction'""",
                            (owner,),
                        ).fetchone()
                        result["catalog"][kind]["pending"] = stats[0]
                        result["catalog"][kind]["recognized"] = stats[1]
                        result["catalog"][kind]["awaiting_confirmation"] = stats[2]
                        result["catalog"][kind]["manually_disabled"] = max(0, counts.get("0", 0) - stats[2])
        return result

    def _get_sync(self, query_map, username):
        selection = {key: query_map[key] for key in ("target_id", "role_id", "session_id", "global") if key in query_map}
        summary_only = query_map.get("summary") in ("1", "true")
        service, context = self.resolve(selection, username=username)
        reaction_owner = self.role_reaction_owner(selection, service, context)
        if summary_only:
            cache_key = (reaction_owner or "", context.key if context is not None else "global")
            hit, cached = cache_get(self.controller, "semantic", cache_key)
            if hit:
                return cached
            result = self.summary_status(service, context, reaction_owner=reaction_owner)
            cache_set(self.controller, "semantic", cache_key, result)
            return result
        result = self.status(service, context, reaction_owner=reaction_owner)
        if context is not None and hasattr(self.controller.settings, "all_targets"):
            # Global settings requests intentionally carry no target/role.
            # Resolve target-specific group sessions only for a chat scope.
            target = self.controller.settings.target(query_map["target_id"])
            if isinstance(target, GroupTarget):
                result["sessions"] = list(self.group_sessions(target, query_map["role_id"], service))
                result["session_id"] = query_map.get("session_id") or target.group_id
        kind = query_map.get("kind", "reaction")
        if kind not in ("reaction", "slang"):
            raise ValueError("unknown catalog")
        collection_filter = query_map.get("collection_filter", "all")
        if type(collection_filter) is not str or collection_filter not in COLLECTION_FILTERS:
            raise ValueError("invalid collection filter")
        if kind != "reaction" and collection_filter != "all":
            raise ValueError("collection filter requires reaction catalog")
        result.update(items=[], next_after=None)
        if kind == "reaction":
            result["collection_filter"] = collection_filter
        owner = reaction_owner if kind == "reaction" else (service.owner(context) if context else None)
        if owner is not None:
            if query_map.get("id"):
                item = service.store.get(owner, kind, query_map["id"])
                result["item"] = self.public(item)
                if kind == "reaction":
                    image = service.reactions.captured(item)
                    result["image_url"] = "data:" + image.descriptor.mime_type + ";base64," + base64.b64encode(image.content).decode("ascii")
            else:
                page, next_after = service.store.list_recent_page(
                    owner, kind, after=query_map.get("after", ""), limit=24,
                    collection_filter=collection_filter if kind == "reaction" else "all")
                with service.store.db() as db:
                    items = []
                    for item in page:
                        vector = db.execute("""SELECT 1 FROM vectors WHERE owner=? AND kind=? AND id=?
                            AND model=? AND revision=?""",
                            (owner, kind, item["id"], result["model_binding"], item["revision"])
                            if result["model_binding"] else (owner, kind, item["id"], "", item["revision"])).fetchone()
                        public_item = self.public({**item, "vector_ready": vector is not None})
                        if kind == "reaction":
                            public_item["thumbnail_url"] = self.reaction_thumbnail(service, item)
                        items.append({**public_item,
                            "source_valid": service.slang.validate(item, context) if kind == "slang" else True})
                result["items"] = items
                result["next_after"] = next_after
        return result

    async def get(self):
        try:
            username = request.username
            query = request.query
            if set(query.keys()) - {"target_id", "role_id", "session_id", "kind", "after", "id", "global", "collection_filter", "summary"} or any(len(query.getlist(k)) != 1 for k in query.keys()):
                raise ValueError("unexpected or duplicate fields")
            query_map = {key: query[key] for key in query.keys()}
            result = await asyncio.to_thread(self._get_sync, query_map, username)
            return self.response(result)
        except (TaskError, ValueError, TypeError, KeyError) as error:
            return self.error(error)
        except sqlite3.Error as error:
            # The catalog is one SQLite file with a short busy timeout; a
            # background backfill can hold it past that. Report the real
            # condition instead of blaming the embedding model.
            logger.warning("[CompanionV2] 语义素材读取失败 error_type=%s", type(error).__name__)
            return self.error(TaskError("semantic_store_busy", "semantic catalog is busy"))
        except Exception as error:
            logger.warning("[CompanionV2] 语义素材读取异常 error_type=%s", type(error).__name__)
            return self.error(TaskError("semantic_operation_failed", "semantic catalog read did not complete"))

    def _prepare_post_sync(self, raw, username, action_box):
        def unique(pairs):
            value = {}
            for key, item in pairs:
                if key in value:
                    raise ValueError("duplicate field")
                value[key] = item
            return value
        data = json.loads(raw.decode("utf-8"), object_pairs_hook=unique)
        if type(data) is not dict:
            raise ValueError("JSON object required")
        action = data.get("action")
        action_box[0] = action
        fields = {"configure": ("changes", "revision"), "import": ("content", "metadata", "allow_similar"), "analyze": ("id",),
                  "edit": ("id", "kind", "revision", "values", "enabled"), "delete": ("id", "kind", "revision", "record_tombstone"),
                  "search": ("kind", "query"), "reindex": (),
                  "confirm_reaction": ("id", "revision"),
                  "reject_reaction": ("id", "revision"),
                  "batch_confirm_reactions": ("items", "ids", "all_awaiting"),
                  "batch_reject_reactions": ("items", "ids", "all_awaiting"),
                  "batch_delete_reactions": ("items",),
                  "reset_collection_failures": (),
                  "scan_reaction_duplicates": ("include_similar",),
                  "cleanup_reaction_duplicates": ("edit_token", "mode", "remove_awaiting_ids", "merge_pairs"),
                  "ignore_reaction_similar_pair": ("edit_token", "left_id", "right_id"),
                  "clear_reaction_tombstones": ("edit_token", "reason")}
        if action not in fields or set(data) - {"target_id", "role_id", "session_id", "global", "action", *fields[action]}:
            raise ValueError("unsupported action or fields")
        selection = {k: data[k] for k in ("target_id", "role_id", "session_id", "global") if k in data}
        service, context = self.resolve(selection, username=username)
        reaction_owner = self.role_reaction_owner(selection, service, context)
        return action, data, selection, service, context, reaction_owner

    def _import_sync(self, service, owner, data):
        metadata = data.get("metadata", {})
        if type(metadata) is not dict:
            raise ValueError("image and metadata required")
        if ("source_filename" in metadata and metadata["source_filename"] is not None
                and type(metadata["source_filename"]) is not str):
            raise ValueError("invalid source filename")
        raw_content = data.get("content")
        if raw_content is None:
            raise TaskError("host_image_invalid", "image content is empty")
        if type(raw_content) is not str:
            raise ValueError("image and metadata required")
        encoded = raw_content.strip()
        if not encoded:
            raise TaskError("host_image_invalid", "image content is empty")
        if len(encoded) > (MAX_IMAGE_BYTES + 2) // 3 * 4:
            raise TaskError("host_image_limit", "image exceeds the intake byte budget")
        try:
            decoded = base64.b64decode(encoded, validate=True)
        except (binascii.Error, ValueError):
            raise TaskError("host_image_invalid", "image base64 content is invalid") from None
        if not decoded:
            raise TaskError("host_image_invalid", "image content is empty")
        allow_similar = data.get("allow_similar", False)
        if type(allow_similar) is not bool:
            raise ValueError("allow_similar must be boolean")
        image = inspect_image(decoded, 0)
        dedup_report = {}
        item, created = service.reactions.import_image_with_status(
            owner, image, metadata, allow_similar=allow_similar, dedup_report=dedup_report)
        response = {"item": self.public(item), "created": created}
        if dedup_report:
            response["dedup"] = dedup_report
        return response

    def _edit_sync(self, service, owner, context, data):
        kind, values = data["kind"], data["values"]
        allowed = FIELDS if kind == "reaction" else ("term", "meaning", "usage") if kind == "slang" else ()
        if (not allowed or type(values) is not dict or set(values) - set(allowed) or type(data["enabled"]) is not bool
                or any(type(v) is not str or len(v) > 1500 for v in values.values()) or type(data["revision"]) is not int):
            raise ValueError("invalid metadata fields")
        item = service.store.get(owner, kind, data["id"])
        payload = {**item["payload"], **values}
        if kind == "slang":
            if context.scope.kind is not ScopeKind.GROUP or not service.slang.validate(item, context):
                raise TaskError("slang_evidence_unavailable", "original group evidence is unavailable")
            if payload["term"] != item["payload"]["term"] or not payload["meaning"].strip() or len(payload["meaning"]) > 500 or len(payload["usage"]) > 500:
                raise ValueError("revise the bounded meaning of this exact term")
            payload["source"] = "manual"
        else:
            # Saving an editor with untouched empty fields must not mark
            # those fields as human-authored. Otherwise a user who saves
            # before pressing "complete blank fields" permanently pins
            # every empty field and the vision model can never fill it.
            changed_fields = {name for name, value in values.items()
                              if value != item["payload"].get(name, "")}
            if changed_fields and (payload.get("description", "").strip()
                                   or payload.get("analysis") != "pending"):
                payload["analysis"] = "manual"
            payload["manual_fields"] = sorted(set(payload.get("manual_fields", ())) | changed_fields)
            if data["enabled"] and payload.get("collection_state") == "awaiting_confirmation":
                payload["collection_state"] = "confirmed"
        payload["text"] = "；".join(payload.get(k, "") for k in allowed)
        return {"item": self.public(service.store.put(owner, kind, item["id"], payload, expected=data["revision"], enabled=data["enabled"]))}

    @staticmethod
    def _clear_reindex_sync(service, context):
        reaction_owner = service.ensure_reaction_catalog(context)
        slang_owner = service.owner(context)
        with service.store.db() as db:
            db.execute("DELETE FROM vectors WHERE owner=? AND kind='reaction'", (reaction_owner,))
            db.execute("DELETE FROM vectors WHERE owner=? AND kind='slang'", (slang_owner,))
        service.gateway.clear()

    @staticmethod
    def _is_awaiting_confirmation(item):
        payload = item.get("payload") if isinstance(item, dict) else None
        return (isinstance(payload, dict)
                and payload.get("collection_state") == "awaiting_confirmation"
                and not item.get("enabled"))

    def _confirm_reaction_sync(self, service, owner, data, validate):
        item_id, revision = data.get("id"), data.get("revision")
        if type(item_id) is not str or not 0 < len(item_id) <= 200 or type(revision) is not int:
            raise ValueError("reaction ID and revision required")
        validate()
        item = service.store.get(owner, "reaction", item_id)
        if item["revision"] != revision or not self._is_awaiting_confirmation(item):
            raise TaskError("semantic_conflict", "reaction is not awaiting confirmation")
        payload = dict(item["payload"])
        payload["collection_state"] = "confirmed"
        updated = service.store.put(owner, "reaction", item["id"], payload, expected=revision, enabled=True)
        return {"item": self.public(updated), "confirmed": True}

    def _reject_reaction_sync(self, service, owner, data, validate):
        item_id, revision = data.get("id"), data.get("revision")
        if type(item_id) is not str or not 0 < len(item_id) <= 200 or type(revision) is not int:
            raise ValueError("reaction ID and revision required")
        validate()
        item = service.store.get(owner, "reaction", item_id)
        if item["revision"] != revision or not self._is_awaiting_confirmation(item):
            raise TaskError("semantic_conflict", "reaction is not awaiting confirmation")
        fp = service.reactions.compute_item_fingerprint(item)
        result = service.store.delete(owner, "reaction", item_id, expected=revision)
        if fp is not None:
            service.store.put_reaction_tombstone(
                owner,
                fp,
                reason="manual_reject",
                ttl_seconds=TOMBSTONE_TTL_MANUAL_REJECT,
                now=service.reactions._now_timestamp(),
            )
        return {**result, "rejected": True, "id": item_id, "tombstone_recorded": fp is not None}

    @staticmethod
    def _parse_batch_targets(data):
        has_items = "items" in data and data["items"] is not None
        has_ids = "ids" in data and data["ids"] is not None
        all_awaiting = data.get("all_awaiting") is True
        if "all_awaiting" in data and type(data["all_awaiting"]) is not bool:
            raise ValueError("all_awaiting must be boolean")
        mode_count = int(has_items) + int(has_ids) + int(all_awaiting)
        if mode_count != 1:
            raise ValueError("specify exactly one of items, ids, or all_awaiting")
        if all_awaiting:
            return "all_awaiting", ()
        if has_items:
            raw = data["items"]
            if type(raw) is not list or not 1 <= len(raw) <= 200:
                raise ValueError("items must be a bounded non-empty list")
            targets, seen = [], set()
            for entry in raw:
                if (type(entry) is not dict or set(entry) != {"id", "revision"}
                        or type(entry["id"]) is not str or not 0 < len(entry["id"]) <= 200
                        or type(entry["revision"]) is not int or entry["id"] in seen):
                    raise ValueError("invalid batch reaction item")
                seen.add(entry["id"])
                targets.append((entry["id"], entry["revision"]))
            return "items", tuple(targets)
        raw_ids = data["ids"]
        if type(raw_ids) is not list or not 1 <= len(raw_ids) <= 200:
            raise ValueError("ids must be a bounded non-empty list")
        ids, seen = [], set()
        for item_id in raw_ids:
            if type(item_id) is not str or not 0 < len(item_id) <= 200 or item_id in seen:
                raise ValueError("invalid batch reaction id")
            seen.add(item_id)
            ids.append(item_id)
        return "ids", tuple(ids)

    def _batch_confirm_reactions_sync(self, service, owner, data, validate):
        mode, targets = self._parse_batch_targets(data)
        validate()
        confirmed_ids, conflicts, missing = [], [], []
        if mode == "all_awaiting":
            candidates = [(item["id"], item["revision"])
                          for item in service.store.list_awaiting_confirmation_reactions(owner)]
        elif mode == "items":
            candidates = list(targets)
        else:
            candidates = []
            for item_id in targets:
                try:
                    current = service.store.get(owner, "reaction", item_id)
                except TaskError as error:
                    if error.code == "semantic_item_missing":
                        missing.append(item_id)
                        continue
                    raise
                if not self._is_awaiting_confirmation(current):
                    conflicts.append(item_id)
                    continue
                candidates.append((current["id"], current["revision"]))
        for item_id, revision in candidates:
            try:
                item = service.store.get(owner, "reaction", item_id)
                if item["revision"] != revision or not self._is_awaiting_confirmation(item):
                    conflicts.append(item_id)
                    continue
                payload = dict(item["payload"])
                payload["collection_state"] = "confirmed"
                service.store.put(owner, "reaction", item["id"], payload, expected=revision, enabled=True)
                confirmed_ids.append(item_id)
            except TaskError as error:
                if error.code == "semantic_conflict":
                    conflicts.append(item_id)
                elif error.code == "semantic_item_missing":
                    missing.append(item_id)
                else:
                    raise
        return {
            "confirmed_ids": confirmed_ids,
            "confirmed_count": len(confirmed_ids),
            "conflicts": conflicts,
            "missing": missing,
        }

    def _batch_reject_reactions_sync(self, service, owner, data, validate):
        mode, targets = self._parse_batch_targets(data)
        validate()
        rejected_ids, conflicts, missing = [], [], []
        if mode == "all_awaiting":
            candidates = [(item["id"], item["revision"])
                          for item in service.store.list_awaiting_confirmation_reactions(owner)]
        elif mode == "items":
            candidates = list(targets)
        else:
            candidates = []
            for item_id in targets:
                try:
                    current = service.store.get(owner, "reaction", item_id)
                except TaskError as error:
                    if error.code == "semantic_item_missing":
                        missing.append(item_id)
                        continue
                    raise
                if not self._is_awaiting_confirmation(current):
                    conflicts.append(item_id)
                    continue
                candidates.append((current["id"], current["revision"]))
        for item_id, revision in candidates:
            try:
                item = service.store.get(owner, "reaction", item_id)
                if item["revision"] != revision or not self._is_awaiting_confirmation(item):
                    conflicts.append(item_id)
                    continue
                fp = service.reactions.compute_item_fingerprint(item)
                service.store.delete(owner, "reaction", item_id, expected=revision)
                if fp is not None:
                    service.store.put_reaction_tombstone(
                        owner,
                        fp,
                        reason="manual_reject",
                        ttl_seconds=TOMBSTONE_TTL_MANUAL_REJECT,
                        now=service.reactions._now_timestamp(),
                    )
                rejected_ids.append(item_id)
            except TaskError as error:
                if error.code == "semantic_conflict":
                    conflicts.append(item_id)
                elif error.code == "semantic_item_missing":
                    missing.append(item_id)
                else:
                    raise
        return {
            "rejected_ids": rejected_ids,
            "rejected_count": len(rejected_ids),
            "conflicts": conflicts,
            "missing": missing,
        }

    def _batch_delete_reactions_sync(self, service, owner, data, validate):
        mode, targets = self._parse_batch_targets(data)
        if mode != "items":
            raise ValueError("batch deletion requires versioned items")
        validate()
        deleted_ids, conflicts, missing, failed, tombstone_failed = [], [], [], [], []
        for item_id, revision in targets:
            try:
                item = service.store.get(owner, "reaction", item_id)
            except TaskError as error:
                if error.code == "semantic_item_missing":
                    missing.append(item_id)
                    continue
                raise
            except sqlite3.Error:
                failed.append(item_id)
                continue
            if item["revision"] != revision:
                conflicts.append(item_id)
                continue
            fingerprint = service.reactions.compute_item_fingerprint(item)
            try:
                service.store.delete(owner, "reaction", item_id, expected=revision)
            except TaskError as error:
                if error.code == "semantic_conflict":
                    conflicts.append(item_id)
                    continue
                if error.code == "semantic_item_missing":
                    missing.append(item_id)
                    continue
                raise
            except sqlite3.Error:
                failed.append(item_id)
                continue
            deleted_ids.append(item_id)
            if fingerprint is not None:
                try:
                    service.store.put_reaction_tombstone(
                        owner,
                        fingerprint,
                        reason="manual_delete",
                        ttl_seconds=TOMBSTONE_TTL_MANUAL_DELETE,
                        now=service.reactions._now_timestamp(),
                    )
                except sqlite3.Error:
                    tombstone_failed.append(item_id)
        return {
            "deleted_ids": deleted_ids,
            "deleted_count": len(deleted_ids),
            "conflicts": conflicts,
            "missing": missing,
            "failed_ids": failed,
            "tombstone_failed_ids": tombstone_failed,
        }

    @staticmethod
    def _verify_dedup_edit_token(service, owner, data):
        token = data.get("edit_token")
        if type(token) is not str or len(token) != 64:
            raise ValueError("valid edit_token required")
        expected = service.store.reaction_dedup_state_token(owner)
        if not hmac.compare_digest(token, expected):
            raise TaskError("semantic_conflict", "reaction catalog changed; rescan duplicates before applying")

    def _attach_scan_thumbnails(self, service, owner, scan_result):
        item_ids = set()
        for pair in scan_result["awaiting_duplicates"]:
            item_ids.add(pair["awaiting"]["id"])
            item_ids.add(pair["matched"]["id"])
        for group in scan_result["library_duplicate_groups"]:
            item_ids.add(group["keep"]["id"])
            for dup in group["remove"]:
                item_ids.add(dup["id"])
        for pair in scan_result["similar_pairs"]:
            item_ids.add(pair["left"]["id"])
            item_ids.add(pair["right"]["id"])
        thumbs = {}
        for item_id in item_ids:
            try:
                item = service.store.get(owner, "reaction", item_id)
                thumbs[item_id] = self.reaction_thumbnail(service, item)
            except Exception:
                thumbs[item_id] = ""
        for pair in scan_result["awaiting_duplicates"]:
            pair["awaiting"]["thumbnail_url"] = thumbs.get(pair["awaiting"]["id"], "")
            pair["matched"]["thumbnail_url"] = thumbs.get(pair["matched"]["id"], "")
        for group in scan_result["library_duplicate_groups"]:
            group["keep"]["thumbnail_url"] = thumbs.get(group["keep"]["id"], "")
            for dup in group["remove"]:
                dup["thumbnail_url"] = thumbs.get(dup["id"], "")
        for pair in scan_result["similar_pairs"]:
            pair["left"]["thumbnail_url"] = thumbs.get(pair["left"]["id"], "")
            pair["right"]["thumbnail_url"] = thumbs.get(pair["right"]["id"], "")

    def _scan_reaction_duplicates_sync(self, service, owner, data, validate):
        include_similar = data.get("include_similar", True)
        if type(include_similar) is not bool:
            raise ValueError("include_similar must be boolean")
        validate()
        now = service.reactions._now_timestamp()
        backfill = service.store.backfill_reaction_fingerprints(owner, now=now)
        entries = service.store.list_reactions_with_fingerprints(owner)
        usage_counts, affinity_scores = service.store.reaction_usage_and_affinity_stats(owner)
        ignored_pairs = service.store.list_ignored_reaction_pairs(owner) if include_similar else ()
        scan = scan_catalog_duplicates(
            entries,
            usage_counts=usage_counts,
            affinity_scores=affinity_scores,
            include_similar=include_similar,
            ignored_pairs=ignored_pairs,
        )
        self._attach_scan_thumbnails(service, owner, scan)
        return {
            "edit_token": service.store.reaction_dedup_state_token(owner),
            "backfilled": backfill["backfilled"],
            "total_scanned": scan["total_scanned"],
            "awaiting_duplicates": scan["awaiting_duplicates"],
            "library_duplicate_groups": scan["library_duplicate_groups"],
            "similar_pairs": scan["similar_pairs"],
            "tombstone_stats": service.store.count_reaction_tombstones(owner, now=now),
        }

    def _cleanup_reaction_duplicates_sync(self, service, owner, data, validate):
        mode = data.get("mode")
        if mode not in ("awaiting_duplicates", "merge_library", "both"):
            raise ValueError("invalid duplicate cleanup mode")
        validate()
        self._verify_dedup_edit_token(service, owner, data)
        now = service.reactions._now_timestamp()
        service.store.backfill_reaction_fingerprints(owner, now=now)

        removed_awaiting_ids = []
        merged_pairs = []
        skipped = []

        if mode in ("awaiting_duplicates", "both"):
            raw_ids = data.get("remove_awaiting_ids")
            requested_ids = None
            if raw_ids is not None:
                if type(raw_ids) is not list or len(raw_ids) > 200:
                    raise ValueError("remove_awaiting_ids must be a bounded list")
                seen_ids = set()
                requested_ids = []
                for item_id in raw_ids:
                    if type(item_id) is not str or not 0 < len(item_id) <= 200 or item_id in seen_ids:
                        raise ValueError("invalid awaiting duplicate id")
                    seen_ids.add(item_id)
                    requested_ids.append(item_id)
            entries = service.store.list_reactions_with_fingerprints(owner)
            usage_counts, affinity_scores = service.store.reaction_usage_and_affinity_stats(owner)
            verified_scan = scan_catalog_duplicates(
                entries,
                usage_counts=usage_counts,
                affinity_scores=affinity_scores,
                include_similar=False,
            )
            verified_map = {
                pair["awaiting"]["id"]: pair["awaiting"]["revision"]
                for pair in verified_scan["awaiting_duplicates"]
            }
            target_ids = list(verified_map) if requested_ids is None else requested_ids
            for item_id in target_ids:
                expected_rev = verified_map.get(item_id)
                if expected_rev is None:
                    skipped.append({"id": item_id, "reason": "not_verified_awaiting_duplicate"})
                    continue
                try:
                    service.store.delete(owner, "reaction", item_id, expected=expected_rev)
                    removed_awaiting_ids.append(item_id)
                except TaskError as error:
                    if error.code in ("semantic_conflict", "semantic_item_missing"):
                        skipped.append({"id": item_id, "reason": error.code})
                    else:
                        raise

        if mode in ("merge_library", "both"):
            raw_pairs = data.get("merge_pairs")
            if raw_pairs is None:
                if mode == "merge_library":
                    raise ValueError("merge_pairs required for merge_library mode")
                raw_pairs = []
            if type(raw_pairs) is not list or len(raw_pairs) > 200:
                raise ValueError("merge_pairs must be a bounded list")
            parsed_pairs = []
            keep_set = set()
            remove_set = set()
            for entry in raw_pairs:
                if type(entry) is not dict or set(entry) - {"keep_id", "remove_id", "keep_revision", "remove_revision"}:
                    raise ValueError("invalid merge pair entry")
                keep_id = entry.get("keep_id")
                remove_id = entry.get("remove_id")
                if (type(keep_id) is not str or not 0 < len(keep_id) <= 200
                        or type(remove_id) is not str or not 0 < len(remove_id) <= 200
                        or keep_id == remove_id or remove_id in remove_set):
                    raise ValueError("invalid merge pair ids")
                keep_rev = entry.get("keep_revision")
                remove_rev = entry.get("remove_revision")
                if keep_rev is not None and type(keep_rev) is not int:
                    raise ValueError("invalid keep_revision")
                if remove_rev is not None and type(remove_rev) is not int:
                    raise ValueError("invalid remove_revision")
                keep_set.add(keep_id)
                remove_set.add(remove_id)
                parsed_pairs.append((keep_id, remove_id, keep_rev, remove_rev))
            if keep_set & remove_set:
                raise ValueError("merge_pairs cannot both keep and remove the same reaction")
            # Track live revision per keep_id when multiple duplicates merge into the same keeper.
            live_keep_revisions = {}
            for keep_id, remove_id, keep_rev, remove_rev in parsed_pairs:
                effective_keep_rev = live_keep_revisions.get(keep_id, keep_rev)
                try:
                    merged = service.store.merge_reaction_duplicate(
                        owner,
                        keep_id,
                        remove_id,
                        expected_keep_revision=effective_keep_rev,
                        expected_remove_revision=remove_rev,
                    )
                    live_keep_revisions[keep_id] = merged["keep_revision"]
                    merged_pairs.append(merged)
                except TaskError as error:
                    if error.code in ("semantic_conflict", "semantic_item_missing"):
                        skipped.append({"keep_id": keep_id, "remove_id": remove_id, "reason": error.code})
                    else:
                        raise

        if removed_awaiting_ids or merged_pairs:
            service.reactions.clear_lookups()

        return {
            "removed_awaiting_ids": removed_awaiting_ids,
            "removed_awaiting_count": len(removed_awaiting_ids),
            "merged_pairs": merged_pairs,
            "merged_count": len(merged_pairs),
            "skipped": skipped,
            "edit_token": service.store.reaction_dedup_state_token(owner),
        }

    def _ignore_reaction_similar_pair_sync(self, service, owner, data, validate):
        left_id = data.get("left_id")
        right_id = data.get("right_id")
        if (type(left_id) is not str or not 0 < len(left_id) <= 200
                or type(right_id) is not str or not 0 < len(right_id) <= 200
                or left_id == right_id):
            raise ValueError("distinct reaction IDs required")
        validate()
        self._verify_dedup_edit_token(service, owner, data)
        # Ensure both reactions belong to this owner's catalog before recording the pair.
        service.store.get(owner, "reaction", left_id)
        service.store.get(owner, "reaction", right_id)
        a, b = service.store.add_ignored_reaction_pair(
            owner,
            left_id,
            right_id,
            now=service.reactions._now_timestamp(),
        )
        return {
            "ignored": True,
            "left_id": a,
            "right_id": b,
            "edit_token": service.store.reaction_dedup_state_token(owner),
        }

    def _clear_reaction_tombstones_sync(self, service, owner, data, validate):
        reason = data.get("reason")
        if reason is not None and (type(reason) is not str or reason not in TOMBSTONE_REASONS):
            raise ValueError("invalid tombstone reason")
        validate()
        self._verify_dedup_edit_token(service, owner, data)
        cleared = service.store.clear_reaction_tombstones(owner, reason=reason)
        return {
            "cleared": cleared,
            "tombstone_stats": service.store.count_reaction_tombstones(
                owner, now=service.reactions._now_timestamp()),
            "edit_token": service.store.reaction_dedup_state_token(owner),
        }

    async def post(self):
        action_box = [""]
        try:
            username = request.username
            raw = await request.body()
            if request.query or len(raw) > 7 * 1024 * 1024:
                raise ValueError("bounded JSON body required")
            action, data, selection, service, context, reaction_owner = await asyncio.to_thread(
                self._prepare_post_sync, raw, username, action_box
            )
            if action == "configure":
                result = await service.configure(data["changes"], data["revision"])
                from .core_reply_tools import clear_core_reply_tool_caches
                clear_core_reply_tool_caches()
                await asyncio.to_thread(self.recheck, selection, service, context, username=username)
                invalidate_perception_cache(self.controller, "semantic")
                return self.response({"settings": result})
            if action == "reset_collection_failures":
                def _reset_sync():
                    self.recheck(selection, service, context,
                                 reaction_owner=reaction_owner if reaction_owner is not None else None,
                                 username=username)
                    return service.reset_collection_failures(reaction_owner)
                result = await asyncio.to_thread(_reset_sync)
                invalidate_perception_cache(self.controller, "semantic")
                return self.response(result)
            is_reaction_action = (action in ("import", "analyze", "confirm_reaction", "reject_reaction",
                                             "batch_confirm_reactions", "batch_reject_reactions",
                                             "batch_delete_reactions",
                                             "scan_reaction_duplicates", "cleanup_reaction_duplicates",
                                             "ignore_reaction_similar_pair", "clear_reaction_tombstones")
                                  or (action in ("edit", "delete", "search") and data.get("kind") == "reaction"))
            if context is None and not (is_reaction_action and reaction_owner is not None):
                settings = self.controller.settings
                target_id = selection.get("target_id")
                if (target_id and hasattr(settings, "all_targets")
                        and isinstance(settings.target(target_id), GroupTarget)):
                    raise TaskError("semantic_group_input_required",
                                    "the selected group session has no verified member input")
                raise TaskError("semantic_target_unavailable", "select a chat scope for semantic catalog data")
            owner = reaction_owner if is_reaction_action else service.owner(context)
            validate = lambda: self.recheck(selection, service, context,
                                            reaction_owner=reaction_owner if is_reaction_action else None,
                                            username=username)
            if action == "import":
                result = await asyncio.to_thread(self._import_sync, service, owner, data)
            elif action == "analyze":
                result = {"item": self.public(await service.reactions.analyze(owner, data["id"], validate))}
            elif action == "edit":
                result = await asyncio.to_thread(self._edit_sync, service, owner, context, data)
            elif action == "confirm_reaction":
                result = await asyncio.to_thread(self._confirm_reaction_sync, service, owner, data, validate)
            elif action == "reject_reaction":
                result = await asyncio.to_thread(self._reject_reaction_sync, service, owner, data, validate)
            elif action == "batch_confirm_reactions":
                result = await asyncio.to_thread(self._batch_confirm_reactions_sync, service, owner, data, validate)
            elif action == "batch_reject_reactions":
                result = await asyncio.to_thread(self._batch_reject_reactions_sync, service, owner, data, validate)
            elif action == "batch_delete_reactions":
                result = await asyncio.to_thread(self._batch_delete_reactions_sync, service, owner, data, validate)
            elif action == "scan_reaction_duplicates":
                result = await asyncio.to_thread(self._scan_reaction_duplicates_sync, service, owner, data, validate)
            elif action == "cleanup_reaction_duplicates":
                result = await asyncio.to_thread(self._cleanup_reaction_duplicates_sync, service, owner, data, validate)
            elif action == "ignore_reaction_similar_pair":
                result = await asyncio.to_thread(self._ignore_reaction_similar_pair_sync, service, owner, data, validate)
            elif action == "clear_reaction_tombstones":
                result = await asyncio.to_thread(self._clear_reaction_tombstones_sync, service, owner, data, validate)
            elif action == "search":
                kind, text = data["kind"], data["query"]
                if kind not in ("reaction", "slang") or type(text) is not str or not 0 < len(text.strip()) <= 2000:
                    raise ValueError("bounded search query required")
                if kind == "slang" and context.scope.kind is not ScopeKind.GROUP:
                    raise ValueError("group vocabulary requires a group")
                result = await service.search.search(owner, kind, text, context=context)
                await asyncio.to_thread(validate)
            elif action == "delete":
                if (data["kind"] != "reaction" or type(data["id"]) is not str or not data["id"]
                        or type(data["revision"]) is not int):
                    raise ValueError("reaction ID and revision required")
                record_tombstone = data.get("record_tombstone", True)
                if type(record_tombstone) is not bool:
                    raise ValueError("record_tombstone must be boolean")
                def _delete_sync():
                    validate()
                    fp = None
                    if record_tombstone:
                        try:
                            existing = service.store.get(owner, "reaction", data["id"])
                            if existing["revision"] == data["revision"]:
                                fp = service.reactions.compute_item_fingerprint(existing)
                        except TaskError:
                            fp = None
                    deleted = service.store.delete(owner, "reaction", data["id"], expected=data["revision"])
                    if record_tombstone and fp is not None:
                        service.store.put_reaction_tombstone(
                            owner,
                            fp,
                            reason="manual_delete",
                            ttl_seconds=TOMBSTONE_TTL_MANUAL_DELETE,
                            now=service.reactions._now_timestamp(),
                        )
                    return {**deleted, "tombstone_recorded": bool(record_tombstone and fp is not None)}
                result = await asyncio.to_thread(_delete_sync)
            else:
                await asyncio.to_thread(self._clear_reindex_sync, service, context)
                service.schedule_memory(context)
                result = {"state": "scheduled", "note": "catalog rebuilds on search; private memory fills in background"}
            if action != "search":
                invalidate_perception_cache(self.controller, "semantic")
            return self.response(result)
        except (TaskError, ValueError, TypeError, KeyError, UnicodeError, RecursionError) as error:
            return self.error(error)
        except sqlite3.Error as error:
            # Same short-timeout catalog as the read path. "语义模型调用失败"
            # made operators check the embedding provider even when the file was
            # merely locked by the vector backfill.
            logger.warning("[CompanionV2] 语义素材操作失败 action=%s error_type=%s",
                           action_box[0], type(error).__name__)
            return self.error(TaskError("semantic_store_busy", "semantic catalog is busy"))
        except Exception as error:
            logger.warning("[CompanionV2] 语义素材操作异常 action=%s error_type=%s",
                           action_box[0], type(error).__name__)
            return self.error(TaskError("semantic_operation_failed", "semantic catalog operation did not complete"))

    @staticmethod
    def response(value):
        from .web_api import outcome_response
        return outcome_response(Outcome.success(value))

    @staticmethod
    def error(error):
        from .web_api import outcome_response
        return outcome_response(Outcome.failed(getattr(error,"code","semantic_request_invalid"),
            str(error) if isinstance(error,TaskError) else "invalid semantic request"))
