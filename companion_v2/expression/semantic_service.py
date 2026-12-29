"""Composition of shared semantic ports with memory, vocabulary and reactions."""

import asyncio
from dataclasses import replace
import json
import logging
import math
import time
from typing import Any

from companion_v2.decision.prototype_router import PrototypeRouterCache, REACTION_EMOTION_ROUTES
from companion_v2.decision.qq_emoji_prototypes import QQ_EMOJI_FOR_ROUTE, QQ_REACTION_ROUTES
from companion_v2.execution.models import encode_prompt
from companion_v2.execution.models import TaskContext, TaskError, digest, encode, require
from companion_v2.foundation.refs import RoleOwnerRef, ScopeKind
from companion_v2.model_gateway.embedding import EmbeddingGateway, shared_query_embedding_cache
from companion_v2.model_gateway.semantic_search import CatalogSearch
from companion_v2.model_gateway.models import ToolSpec
from companion_v2.storage.semantic import SemanticStore, sanitize_collection_detail
from companion_v2.memory.semantic import MemorySemanticRecall
from companion_v2.memory.group.slang import GroupSlang, INSTRUCTION as SLANG_INSTRUCTION
from companion_v2.proactive.news_context import (INSTRUCTION as NEWS_INSTRUCTION,
                                                 UNAVAILABLE_INSTRUCTION,
                                                 ConversationNewsContext)
from .reaction_configuration import read_settings as read_reaction_settings
from .reaction_configuration import read_snapshot as read_reaction_configuration
from .reactions import ReactionLibrary, INSTRUCTION
from .reaction_preferences import ReactionPreferences
from .style_vector_index import EMBED_BATCH_SIZE, StyleVectorIndex
logger = logging.getLogger(__name__)


FIELDS = {"reaction.search": (("intent",), ()), "slang.search": (("query",), ()),
          "slang.learn": (("term", "meaning", "input_handle"), ("usage", "correction"))}
# Reaction vector backfill shares the one background registry with memory, under
# a namespaced key so ``prepare_memory`` still finds the memory job by owner.
REACTION_BACKFILL_KEY = "reaction-backfill:"
REACTION_CAPTURE_KEY = "reaction-capture:"
REACTION_COLLECTION_CIRCUIT_THRESHOLD = 5
REACTION_COLLECTION_BASE_COOLDOWN_SECONDS = 300.0
REACTION_COLLECTION_MAX_COOLDOWN_SECONDS = 1800.0
REACTION_WITHDRAW_CODES = frozenset({"message_withdrawn", "source_revoked", "source_expired"})
REACTION_CANCEL_CODES = frozenset({"reaction_capture_disabled"}) | REACTION_WITHDRAW_CODES


def _classify_reaction_error(error, *, timeout_seconds=None):
    """Return a bounded (code, safe_detail) pair without leaking provider secrets or user text."""
    if isinstance(error, (asyncio.TimeoutError, TimeoutError)):
        detail = f"视觉分析超时（>{timeout_seconds}s）" if timeout_seconds else "视觉分析超时"
        return "TimeoutError", detail
    if isinstance(error, json.JSONDecodeError):
        return "JSONDecodeError", "模型未返回有效 JSON 格式"
    if isinstance(error, TaskError):
        detail_map = {
            "semantic_vision_provider_unavailable": "未配置支持识图的视觉模型",
            "semantic_provider_unavailable": "语义分析模型暂不可用",
            "reaction_capture_review_invalid": "视觉审核未返回有效结论",
        }
        return error.code, detail_map.get(error.code, f"处理失败（{error.code}）")
    status_code = getattr(error, "status_code", None)
    if status_code is None:
        status_code = getattr(getattr(error, "response", None), "status_code", None)
    if type(status_code) is int and 400 <= status_code <= 599:
        if status_code == 429:
            return "http_429", "上游模型触发限流（HTTP 429）"
        return f"http_{status_code}", f"上游模型服务返回 HTTP {status_code}"
    if isinstance(error, ValueError):
        return "ValueError", "模型返回内容不符合预期格式"
    code = getattr(error, "code", None)
    if type(code) is not str or not code.strip():
        code = type(error).__name__
    return code[:80], sanitize_collection_detail(f"处理异常（{code}）") or "处理异常"


class SemanticService:
    actions = frozenset(FIELDS)

    def __init__(self, app, port, *, reaction_role_count=0):
        if type(reaction_role_count) is not int or not 0 <= reaction_role_count <= 10000:
            raise ValueError("reaction role count must be a bounded non-negative integer")
        self.app = app
        self.reaction_role_count = reaction_role_count
        self.store = SemanticStore(app.runtime.data_root, persistent_reader=True)
        cache_namespace = str(app.runtime.data_root.resolve())
        self.gateway = EmbeddingGateway(
            port,
            timeout=self.store.settings()["timeout_seconds"],
            cache=shared_query_embedding_cache(cache_namespace),
        )
        self._qq_reaction_routers = PrototypeRouterCache()
        self._reaction_emotion_routers = PrototypeRouterCache()
        self.style_index = StyleVectorIndex()
        self.memory = MemorySemanticRecall(app.memory, self.gateway, self.store.settings)
        self.slang = GroupSlang(self)
        self.reactions = ReactionLibrary(self)
        self.reaction_preferences = ReactionPreferences(self)
        self.news_context = ConversationNewsContext(app)
        self.search = CatalogSearch(self.store, self.gateway, self.validate_item)
        self.locks, self.background, self.errors = {}, {}, {}
        self.backfill_runs = {}
        self.reaction_capture_runs = {}
        self.inflight_fingerprints = self.reactions._inflight_fingerprints
        self._reaction_collection_failures = 0
        self._reaction_collection_cooldown_until = 0.0
        self._reaction_collection_last_error_code = ""
        self._reaction_collection_last_error_detail = ""
        self._provider_circuit_log_ts = {}
        self._local_provider_circuit = None
        self._reaction_catalog_ready = set()
        self._reaction_promoted_windows = set()
        self.prepared = set()
        self.closed = False
        self._config_generation = 0
        descriptions = {"reaction.search": "按角色想怎样回应检索表情原图，可提供安慰、吐槽等用途及否定语境；找不到可不发。",
                        "slang.search": "按当前原句查询本群梗与词义，结果仅作有证据的语义参考。",
                        "slang.learn": "根据本轮原始群发言学习词义；明确纠正时设 correction=true。"}
        self.catalog = tuple(ToolSpec(action, descriptions[action], encode({"type": "object",
            "properties": {k: {"type": "boolean" if k == "correction" else "string"} for k in (*required, *optional)},
            "required": list(required), "additionalProperties": False})) for action,(required,optional) in FIELDS.items())

    @staticmethod
    def owner(context):
        s = context.scope
        return digest(["semantic-owner.v1", s.installation_id, s.platform, s.bot_id, s.account_id,
                       s.kind, s.native_scope_id, s.session_id if s.kind is ScopeKind.GROUP else "", context.role_binding.role])

    @staticmethod
    def reaction_owner_for_role(installation_id, bot_id, role_id):
        owner = RoleOwnerRef(installation_id, bot_id, role_id)
        return digest(["semantic-reaction-role.v1", owner])

    @staticmethod
    def reaction_owner(context):
        scope = context.scope
        return SemanticService.reaction_owner_for_role(
            scope.installation_id, scope.bot_id, context.role_binding.role.subject_id)

    def ensure_reaction_catalog_for_role(self, installation_id, bot_id, role_id):
        """Promote old window catalogs for this role, preserving every source row."""
        target_owner = self.reaction_owner_for_role(installation_id, bot_id, role_id)
        if target_owner in self._reaction_catalog_ready:
            return target_owner
        rows = self.app.runtime.read_all("""SELECT DISTINCT context_json FROM conversation_batches
            WHERE json_extract(context_json,'$.role_binding.scope.installation_id')=?
            AND json_extract(context_json,'$.role_binding.scope.bot_id')=?
            AND json_extract(context_json,'$.role_binding.role.subject_id')=?""",
            (installation_id, bot_id, role_id))
        for row in rows:
            try:
                candidate = TaskContext.restore(json.loads(row["context_json"]))
            except (KeyError, TypeError, ValueError):
                continue
            candidate_scope = candidate.scope
            if (candidate_scope.installation_id != installation_id
                    or candidate_scope.bot_id != bot_id
                    or candidate.role_binding.role.subject_id != role_id):
                continue
            source_owner = self.owner(candidate)
            self.store.promote_reaction_owner(source_owner, target_owner)
            self._reaction_promoted_windows.add((source_owner, target_owner))
        if self.reaction_role_count == 1:
            for source_owner in self.store.unclaimed_legacy_reaction_owners(target_owner):
                self.store.promote_reaction_owner(source_owner, target_owner)
        self._reaction_catalog_ready.add(target_owner)
        return target_owner

    def ensure_reaction_catalog(self, context):
        """Promote old window catalogs for this role, preserving every source row."""
        scope, role_id = context.scope, context.role_binding.role.subject_id
        target_owner = self.ensure_reaction_catalog_for_role(
            scope.installation_id, scope.bot_id, role_id)
        source_owner = self.owner(context)
        pair = (source_owner, target_owner)
        if pair not in self._reaction_promoted_windows:
            self.store.promote_reaction_owner(source_owner, target_owner)
            self._reaction_promoted_windows.add(pair)
        return target_owner

    def check(self, context, *, action="conversation.reply"):
        if self.closed:
            raise TaskError("semantic_stopped", "semantic service is stopped")
        require(self.app.tasks.authorize_context(context, action=action, observed_at=self.app.now()))

    async def route_qq_pre_reply_reaction(self, context, text: str, *, strict: bool):
        """Match the authorized current message against public QQ reaction prototypes."""
        self.check(context)
        cfg = self.store.settings()
        if not cfg["enabled"]:
            raise TaskError("semantic_disabled", "semantic retrieval is disabled")
        provider_id = cfg["embedding_provider"]
        gateway = self.gateway
        model_id = gateway.port.binding(provider_id, "embedding")
        batch_size = min(32, cfg["batch_size"])

        async def embed_anchors(texts):
            async def embed_chunk(chunk):
                binding, vectors = await gateway.embed("qq-reaction-prototypes", chunk, provider_id)
                if binding != model_id:
                    raise TaskError("embedding_provider_changed", "QQ reaction embedding provider changed")
                return vectors

            # The gateway bounds actual provider concurrency for all semantic callers.
            tasks = [
                asyncio.create_task(embed_chunk(texts[start:start + batch_size]))
                for start in range(0, len(texts), batch_size)
            ]
            try:
                batches = await asyncio.gather(*tasks)
            finally:
                for task in tasks:
                    if not task.done():
                        task.cancel()
                await asyncio.gather(*tasks, return_exceptions=True)
            return [vector for batch in batches for vector in batch]

        router = await self._qq_reaction_routers.get_or_build(
            model_id=model_id, routes=QQ_REACTION_ROUTES, embed_fn=embed_anchors, min_margin=0.02,
        )
        if len(router.route_names) != len(QQ_REACTION_ROUTES):
            raise TaskError("qq_reaction_prototypes_unavailable", "QQ reaction prototypes are incomplete")
        self.check(context)
        binding, (vector,) = await gateway.embed(context.key, [text[:8000]], provider_id)
        if binding != model_id or len(vector) != router.dims:
            raise TaskError("embedding_provider_changed", "QQ reaction embedding provider changed")
        match = router.route_vector(vector, threshold=0.64 if strict else 0.60)
        if not match.matched:
            return None
        abstain_score = max(match.scores[route.name] for route in QQ_REACTION_ROUTES if route.abstain_route)
        if match.score - abstain_score < (0.06 if strict else 0.03):
            return None
        return QQ_EMOJI_FOR_ROUTE[match.route], match.route

    async def resolve_reaction_emotion_router(self, context=None):
        """Lazily build/fetch the scoped embedding prototype router for reaction emotions.

        Keyed by active embedding model fingerprint via ``PrototypeRouterCache`` so model
        switches automatically invalidate stale centroids. Strictly Fails Open to ``None``
        when semantic retrieval or the embedding provider is unavailable.
        """
        if self.closed:
            return None
        cfg = self.store.settings()
        if not cfg["enabled"]:
            return None
        provider_id = cfg["embedding_provider"]
        gateway = self.gateway
        try:
            model_id = gateway.port.binding(provider_id, "embedding")
        except Exception:
            return None
        if not model_id:
            return None
        batch_size = min(32, max(1, int(cfg.get("batch_size", 24))))

        async def embed_anchors(texts):
            async def embed_chunk(chunk):
                binding, vectors = await gateway.embed("reaction-emotion-prototypes", chunk, provider_id)
                if binding != model_id:
                    raise TaskError("embedding_provider_changed", "reaction emotion embedding provider changed")
                return vectors

            tasks = [
                asyncio.create_task(embed_chunk(texts[start:start + batch_size]))
                for start in range(0, len(texts), batch_size)
            ]
            try:
                batches = await asyncio.gather(*tasks)
            finally:
                for task in tasks:
                    if not task.done():
                        task.cancel()
                await asyncio.gather(*tasks, return_exceptions=True)
            return [vector for batch in batches for vector in batch]

        try:
            router = await self._reaction_emotion_routers.get_or_build(
                model_id=model_id,
                routes=REACTION_EMOTION_ROUTES,
                embed_fn=embed_anchors,
            )
        except Exception as exc:
            logger.debug(
                "[CompanionV2] reaction_emotion_router_ready=false reason=%s",
                getattr(exc, "code", type(exc).__name__),
            )
            return None
        if router is None or not router.is_ready:
            return None
        if context is not None:
            self.check(context)
        return router

    @staticmethod
    def reaction_enabled(context, cfg):
        scope_setting = "reactions_group_enabled" if context.scope.kind is ScopeKind.GROUP else "reactions_private_enabled"
        return cfg["reactions_enabled"] and cfg[scope_setting]

    def reaction_capable(self, context, cfg=None):
        """Return whether this role may ever use the reaction library.

        Mount-time capability only. Per-turn eligibility stays in
        ``reaction_available``; keeping the per-turn roll out of the tool
        catalog stops the model-facing tool list from flipping between turns
        and invalidating the provider prefix cache.
        """
        cfg = cfg or self.store.settings()
        return (cfg["enabled"] and not self.closed and self.reaction_enabled(context, cfg)
                and self.app.messages.reply_images.enabled)

    def reaction_available(self, context, batch_id, cfg=None):
        cfg = cfg or self.store.settings()
        return (self.reaction_capable(context, cfg)
                and self.reaction_preferences.available(context, batch_id, cfg))

    def proactive_reaction_available(self, context, contact_id, *, diagnostic=False):
        cfg = self.store.settings()
        if diagnostic:
            if (not cfg["enabled"] or not self.reaction_enabled(context, cfg)
                    or not self.app.messages.reply_images.enabled):
                return False
            self.check(context, action="proactive.contact")
            return self.reaction_preferences.allowed(context, contact_id)
        if not cfg["reactions_proactive_enabled"] or not self.reaction_available(context, contact_id, cfg):
            return False
        self.check(context, action="proactive.contact")
        return True

    def validate_item(self, item, context, *, action="conversation.reply", read_only=False):
        cfg = self.store.settings()
        if not cfg["enabled"] or not cfg["slang_enabled" if item["kind"] == "slang" else "reactions_enabled"]:
            return False
        if context is not None:
            self.check(context, action=action)
            if item["kind"] == "reaction":
                expected_owner = (
                    self.reaction_owner(context)
                    if read_only
                    else self.ensure_reaction_catalog(context)
                )
            else:
                expected_owner = self.owner(context)
            if item["owner"] != expected_owner:
                return False
            if item["kind"] == "reaction" and not self.reaction_enabled(context, cfg):
                return False
        try:
            current = self.store.get(item["owner"], item["kind"], item["id"], include_content=False)
        except TypeError:
            current = self.store.get(item["owner"], item["kind"], item["id"])
        if not current["enabled"] or current["revision"] != item["revision"]:
            return False
        return self.slang.validate(item, context) if item["kind"] == "slang" else True

    def catalog_for(self, context, batch_id=None, *, mount_stable=False):
        cfg = self.store.settings()
        if not cfg["enabled"] or self.closed:
            return ()
        self.check(context)
        available = []
        for tool in self.catalog:
            if tool.action == "reaction.search":
                # The native core reply mounts a stable catalog and lets the
                # per-turn check deny the call, so the tool list does not churn.
                permitted = (self.reaction_capable(context, cfg) if mount_stable
                             else self.reaction_available(context, batch_id, cfg))
                if permitted:
                    available.append(tool)
            elif cfg["slang_enabled"] and context.scope.kind is ScopeKind.GROUP:
                try:
                    self.slang.memory.access.check(context, "group.memory.write" if tool.action == "slang.learn" else "group.memory.read")
                    available.append(tool)
                except TaskError:
                    pass
        return tuple(available)

    def catalog_filter_reason(self, context, action):
        """Return a content-free reason code for one omitted semantic action."""
        cfg = self.store.settings()
        if self.closed:
            return "semantic_stopped"
        if not cfg["enabled"]:
            return "semantic_disabled"
        if action == "reaction.search":
            if not cfg["reactions_enabled"]:
                return "reactions_disabled"
            if not self.reaction_enabled(context, cfg):
                return "reactions_disabled_for_scope"
            if not self.app.messages.reply_images.enabled:
                return "reply_images_unavailable"
            return "reaction_preferences_or_media_unavailable"
        if not cfg["slang_enabled"]:
            return "slang_disabled"
        try:
            self.slang.memory.access.check(context,
                "group.memory.write" if action == "slang.learn" else "group.memory.read")
        except TaskError as error:
            return error.code
        return "semantic_action_unavailable"

    def validate_arguments(self, action, args):
        required, optional = FIELDS[action]
        if type(args) is not dict or set(required) - set(args) or set(args) - set(required) - set(optional):
            raise ValueError("invalid semantic tool arguments")
        if any(type(v) is not (bool if k == "correction" else str) or isinstance(v, str) and len(v) > 2000 for k,v in args.items()):
            raise ValueError("invalid semantic argument value")

    async def execute(self, run, call):
        context, batch_id = run.task.spec.context, run.task.spec.request_ref
        if call.action not in {t.action for t in self.catalog_for(context, batch_id)}:
            raise TaskError("semantic_action_unavailable", "semantic action is disabled or unauthorized")
        args = json.loads(call.arguments_json)
        self.validate_arguments(call.action, args)
        if call.action == "reaction.search":
            payload = await self.reactions.search(context, batch_id, call.call_id, args["intent"])
        elif call.action == "slang.search":
            _, historical = self._slang_context_texts(context, batch_id)
            payload = {"kind": "slang", **await self.slang.search(context, args["query"], recent_texts=historical)}
            self.store.offer(batch_id, call.call_id, self.owner(context), payload)
        else:
            item = self.slang.learn(context, batch_id, **args)
            payload = {"kind": "slang", "items": [{k: item[k] for k in ("id", "revision", "payload")}]}
            self.store.offer(batch_id, call.call_id, self.owner(context), payload)
        run.validate()
        return {"state": "succeeded", "effect": "committed" if call.action == "slang.learn" else "none", "payload": payload}

    async def execute_native(
        self,
        context,
        turn_id,
        call_id,
        action,
        args,
        *,
        read_only=False,
        explicit_request=False,
    ):
        if read_only and action not in ("reaction.search", "slang.search"):
            raise TaskError("semantic_action_unavailable", "write semantic actions are disabled in read-only mode")
        if action not in {tool.action for tool in self.catalog_for(context, turn_id, mount_stable=True)}:
            raise TaskError("semantic_action_unavailable", "semantic action is disabled or unauthorized")
        self.validate_arguments(action, args)
        if action == "reaction.search":
            payload = await self.reactions.search_native(
                context,
                turn_id,
                call_id,
                args["intent"],
                explicit_request=explicit_request,
                persist_offer=not read_only,
            )
        elif action == "slang.search":
            payload = {"kind": "slang", **await self.slang.search(context, args["query"], read_only=read_only)}
            if not read_only:
                self.store.offer(turn_id, call_id, self.owner(context), payload)
        elif action == "slang.learn":
            item = self.slang.learn(context, turn_id, **args)
            payload = {"kind": "slang", "items": [{key: item[key] for key in ("id", "revision", "payload")}]}
            self.store.offer(turn_id, call_id, self.owner(context), payload)
        else:
            raise TaskError("semantic_action_unavailable", "unknown semantic action")
        self.check(context)
        return {"state": "succeeded", "effect": "committed" if action == "slang.learn" else "none", "payload": payload}

    def validate_native(self, context, turn_id, call_id, action, result, *, read_only=False):
        validated, _ = self.validate({"state": result["state"], "action": action,
            "batch_id": turn_id, "tool_call_id": call_id}, context, result, read_only=read_only)
        return validated

    def validate(self, row, context, result, *, read_only=False):
        self.check(context)
        if row["state"] != "succeeded":
            return result, None
        if row["action"] == "reaction.search":
            offer_owner = (
                self.reaction_owner(context)
                if read_only
                else self.ensure_reaction_catalog(context)
            )
        else:
            offer_owner = self.owner(context)
        if read_only:
            saved = result.get("payload")
            if not isinstance(saved, dict) or "kind" not in saved:
                raise TaskError("semantic_result_changed", "original semantic result is unavailable")
        else:
            saved = dict(self.store.offers(row["batch_id"], offer_owner)).get(row["tool_call_id"])
            if saved != result.get("payload"):
                raise TaskError("semantic_result_changed", "original semantic result is unavailable")
        kind = saved["kind"]
        changed = self.changed_slang(row["batch_id"])
        for offered in saved.get("items", []):
            item = self.store.get(offer_owner, kind, offered["id"])
            if kind == "slang" and item["revision"] != offered["revision"] and offered["id"] in changed:
                if not self.validate_item(item, context, read_only=read_only):
                    raise TaskError("semantic_result_changed", "updated vocabulary evidence is unavailable")
                return {"state": "superseded", "effect": result["effect"], "reason": "changed_by_this_turn"}, None
            if item["revision"] != offered["revision"] or not self.validate_item(item, context, read_only=read_only):
                raise TaskError("semantic_result_changed", "original semantic evidence changed")
        return result, None

    def changed_slang(self, batch_id):
        from companion_v2.conversation.native_tool_sources import native_turn
        if native_turn(batch_id):
            rows = self.app.runtime.read_all("""SELECT value FROM runtime_metadata WHERE key LIKE ?
                AND json_extract(value,'$.turn_id')=? AND json_extract(value,'$.action')='slang.learn'
                AND json_extract(value,'$.state')='succeeded'""", ("astrbot.core-tool.%", batch_id))
            return {item["id"] for row in rows
                    for item in json.loads(row["value"])["result"]["payload"]["items"]}
        rows = self.app.runtime.read_all("SELECT result_json FROM conversation_tool_calls WHERE batch_id=? AND action='slang.learn' AND state='succeeded'", (batch_id,))
        return {item["id"] for row in rows for item in json.loads(row["result_json"])["payload"]["items"]}

    def _slang_context_texts(self, context, batch_id):
        from companion_v2.conversation.messages import source_from_document
        rows = self.app.runtime.read_all("SELECT event_json FROM conversation_inputs WHERE batch_id=? AND withdrawn=0 ORDER BY position",
                                        (batch_id,))
        texts = [self.app.messages._read_source(source_from_document(json.loads(row["event_json"])["source"]),
                    context, "text", self.app.now()).payload for row in rows]
        historical = []
        try:
            batch = self.app.messages.batch(batch_id)
            snapshot = json.loads(batch["contributions_json"]).get("group_context")
            if snapshot is not None:
                items = self.app.messages.group_context.read(snapshot, context, batch_id, self.app.now())
                historical = [item["text"] for item, _ in items if item.get("type") == "group_member_message"
                              and type(item.get("text")) is str and item["text"].strip()][-4:]
        except Exception as error:
            logger.debug("V2 group slang history unavailable: %s", type(error).__name__)
        return [text for text in texts if type(text) is str], historical

    async def prepare_turn(self, run):
        cfg = self.store.settings()
        if run.task.task_id in self.prepared:
            return
        self.prepared.add(run.task.task_id)
        context = run.task.spec.context
        self.check(context)
        try:
            if await self.news_context.prepare_turn(run, self.app.now()):
                self.errors.pop("news_recall", None)
        except Exception as exc:
            self.errors["news_recall"] = getattr(exc, "code", type(exc).__name__)
        if not cfg["enabled"]:
            if len(self.prepared) > 1024:
                self.prepared = {run.task.task_id}
            return
        self.gateway.timeout = cfg["timeout_seconds"]
        self.reaction_preferences.prepare(context, run.task.spec.request_ref)
        # Learning runs before opening the model session, so its material is stable.
        if context.scope.kind is ScopeKind.GROUP and cfg["slang_enabled"]:
            try:
                async with self.locks.setdefault(self.owner(context), asyncio.Lock()):
                    try:
                        await self.slang.observe(context, run.task.spec.request_ref)
                        self.errors.pop("slang_learning", None)
                    except Exception as exc:
                        self.errors["slang_learning"] = getattr(exc, "code", type(exc).__name__)
                    texts, historical = self._slang_context_texts(context, run.task.spec.request_ref)
                    result = await self.slang.search(context, "\n".join(texts), recent_texts=historical, limit=2)
                    self.store.offer(run.task.spec.request_ref, "__slang_context", self.owner(context), {"kind": "slang", **result})
            except Exception as exc:
                self.errors["slang_recall"] = getattr(exc, "code", type(exc).__name__)
        else:
            # Only the current query belongs on the reply path. Both memory
            # kinds use the same vector; document indexing uses the background
            # owner lock, so a previous fill cannot hold up this turn.
            if cfg["memory_enabled"]:
                try:
                    # Reply-path reads must never run synchronously on the
                    # event-loop thread when the shared reader pool is busy.
                    rows = await self.app.runtime.read_all_async(
                        "SELECT event_json FROM conversation_inputs "
                        "WHERE batch_id=? AND withdrawn=0 ORDER BY position",
                        (run.task.spec.request_ref,),
                    )
                    from companion_v2.conversation.messages import source_from_document
                    texts = []
                    for row in rows:
                        event = json.loads(row["event_json"])
                        source = source_from_document(event["source"])
                        try:
                            record = self.app.messages._read_source(source, context, "text", self.app.now())
                        except Exception as error:
                            logger.warning("V2 semantic batch source read failed: %s", type(error).__name__)
                            continue
                        if isinstance(record.payload, str) and record.payload.strip():
                            texts.append(record.payload)
                    intent = "\n".join(texts)[-2000:]
                    if intent:
                        prepared = await self.memory.prepare_query(context, {"query_intent": intent})
                        if prepared.get("vector") and prepared.get("model"):
                            self.app.memory.context.enrich_semantic(
                                context, run.task.spec.request_ref, intent,
                                prepared["vector"], prepared["model"],
                            )
                            self.errors.pop("memory_recall", None)
                except Exception as exc:
                    # Source expiry, indexing, and provider failures are
                    # optional enrichment; the sealed lexical context remains
                    # authoritative for this turn.
                    self.errors["memory_recall"] = getattr(exc, "code", type(exc).__name__)
            self.schedule_memory(context)
        if len(self.prepared) > 1024:
            self.prepared = {run.task.task_id}

    def schedule_memory(self, context):
        cfg = self.store.settings()
        if self.closed or not cfg["enabled"] or not cfg["memory_enabled"] or context.scope.kind is ScopeKind.GROUP:
            return
        key = self.owner(context)
        if key in self.background:
            return
        async def fill():
            try:
                async with self.locks.setdefault(key, asyncio.Lock()):
                    for kind in ("facts", "sources", "experiences", "all"):
                        await self.memory.backfill(context, kind)
            except Exception as exc:
                self.errors["memory_backfill"] = getattr(exc, "code", type(exc).__name__)
            finally:
                self.background.pop(key, None)
        self.background[key] = asyncio.create_task(fill(), name="v2-semantic-backfill")

    def schedule_native_input(self, context, turn_id):
        """Learn/index core input in the background, outside its native model turn."""
        cfg = self.store.settings()
        if self.closed or not cfg["enabled"]:
            return
        if context.scope.kind is ScopeKind.PRIVATE:
            if cfg["memory_enabled"]:
                self.schedule_memory(context)
            return
        if context.scope.kind is not ScopeKind.GROUP or not cfg["slang_enabled"] or not cfg["slang_learning"]:
            return
        key = "native-slang:" + self.owner(context)
        if key in self.background:
            return

        async def learn():
            try:
                async with self.locks.setdefault(self.owner(context), asyncio.Lock()):
                    self.check(context)
                    await self.slang.observe(context, turn_id)
                    self.errors.pop("slang_learning", None)
            except Exception as error:
                if not self.closed:
                    self.errors["slang_learning"] = getattr(error, "code", type(error).__name__)
            finally:
                self.background.pop(key, None)

        self.background[key] = asyncio.create_task(learn(), name="v2-native-slang-learning")

    def reaction_settings(self, context):
        """Installation-wide reaction bounds and their revision; never blocks a turn."""
        return read_reaction_configuration(self.app.runtime, context)

    def schedule_reaction_backfill(self, context, settings=None):
        """Fill a bounded batch of reaction vectors for one owner, off the reply path.

        V1 did this from its lifecycle background tasks with an enable switch, a
        batch size, a per-provider minimum interval and an in-flight set
        (``llm_tool_actions.py:5789-5837``).  The same shape is reused here with
        the one background registry memory already uses: one task per owner, so two
        runs cannot write the same vectors at once, cancelled on reconfigure and
        on shutdown.  The retrieval path only pays a dictionary lookup when the
        interval has not elapsed.
        """
        cfg = self.store.settings()
        if settings is None:
            settings = read_reaction_settings(self.app.runtime, context)
        if self.closed or not cfg["enabled"] or not settings.embedding_backfill_enabled:
            return
        owner = self.ensure_reaction_catalog(context)
        key = REACTION_BACKFILL_KEY + owner
        if key in self.background:
            return
        now = time.monotonic()
        interval = settings.embedding_backfill_interval_seconds
        if interval and now - self.backfill_runs.get(key, 0.0) < interval:
            return
        self.backfill_runs[key] = now
        limit = settings.embedding_backfill_batch_size

        async def fill():
            try:
                async with self.locks.setdefault(owner, asyncio.Lock()):
                    await self.search.backfill(owner, "reaction", limit=limit,
                                               validate=lambda item: self.validate_item(item, None))
                self.errors.pop("reaction_backfill", None)
            except Exception as exc:
                self.errors["reaction_backfill"] = getattr(exc, "code", type(exc).__name__)
            finally:
                self.background.pop(key, None)

        self.background[key] = asyncio.create_task(fill(), name="v2-reaction-backfill")

    async def prepare_memory(self, context, args):
        pending = self.background.get(self.owner(context))
        if pending:
            pending.cancel()
            await asyncio.gather(pending, return_exceptions=True)
        async with self.locks.setdefault(self.owner(context), asyncio.Lock()):
            return await self.memory.prepare(context, args)

    def augment(self, batch, context, request):
        news_material = self.news_context.material(batch["generation_task_id"], context, self.app.now())
        if news_material is not None:
            request = replace(request, context=replace(request.context,
                materials=request.context.materials + (news_material,)),
                instruction=request.instruction + "\n" + NEWS_INSTRUCTION)
        elif self.news_context.unavailable(batch["generation_task_id"]):
            request = replace(request, instruction=request.instruction + "\n" + UNAVAILABLE_INSTRUCTION)
        self.schedule_reaction_collection(batch["batch_id"], context, request)
        request = self.reactions.augment(batch, context, request)
        if context.scope.kind is ScopeKind.GROUP:
            from companion_v2.conversation.foreground import PromptMaterial
            payload = dict(self.store.offers(batch["batch_id"], self.owner(context))).get("__slang_context")
            if payload and payload["items"]:
                changed = self.changed_slang(batch["batch_id"])
                current_items = []
                for item in payload["items"]:
                    if item["id"] in changed:
                        continue
                    current = self.store.get(self.owner(context), "slang", item["id"])
                    if current["revision"] != item["revision"] or not self.validate_item(current, context):
                        raise TaskError("slang_context_changed", "group vocabulary evidence changed during this reply")
                    current_items.append(item)
                if current_items:
                    request = replace(request, context=replace(request.context, materials=request.context.materials + (
                        PromptMaterial("group.slang", "contextual_word_meanings", encode_prompt({**payload, "items": current_items})),)))
            request = replace(request, instruction=request.instruction + "\n" + SLANG_INSTRUCTION)
        return request

    @staticmethod
    def _reaction_collection_fields(context):
        if context.scope.kind is ScopeKind.PRIVATE:
            return "reactions_collection_private_enabled", "reactions_collection_private_probability", "private_capture"
        if context.scope.kind is ScopeKind.GROUP:
            return "reactions_collection_group_enabled", "reactions_collection_group_probability", "group_capture"
        return None

    def reaction_collection_circuit_state(self, now_ts=None):
        """Return current exponential-backoff circuit-breaker state for automatic collection."""
        now = self.app.now().timestamp() if now_ts is None else float(now_ts)
        remaining = max(0.0, self._reaction_collection_cooldown_until - now)
        is_open = remaining > 0.0
        return {
            "open": is_open,
            "consecutive_failures": self._reaction_collection_failures,
            "threshold": REACTION_COLLECTION_CIRCUIT_THRESHOLD,
            "cooldown_remaining_seconds": int(math.ceil(remaining)) if is_open else 0,
            "cooldown_until": self._reaction_collection_cooldown_until if is_open else None,
            "reason": self._reaction_collection_last_error_code if is_open else "",
            "detail": self._reaction_collection_last_error_detail if is_open else "",
        }

    def _record_reaction_collection_success(self):
        self._reaction_collection_failures = 0
        self._reaction_collection_cooldown_until = 0.0
        self._reaction_collection_last_error_code = ""
        self._reaction_collection_last_error_detail = ""
        self.errors.pop("reaction_collection", None)

    def _record_reaction_collection_failure(self, code, detail="", *, provider="", timeout_seconds=None):
        self._reaction_collection_failures += 1
        self._reaction_collection_last_error_code = str(code or "unknown")[:80]
        self._reaction_collection_last_error_detail = sanitize_collection_detail(detail) or ""
        tripped = self._reaction_collection_failures >= REACTION_COLLECTION_CIRCUIT_THRESHOLD
        if tripped:
            exponent = self._reaction_collection_failures - REACTION_COLLECTION_CIRCUIT_THRESHOLD
            cooldown = min(
                REACTION_COLLECTION_MAX_COOLDOWN_SECONDS,
                REACTION_COLLECTION_BASE_COOLDOWN_SECONDS * (2 ** exponent),
            )
            self._reaction_collection_cooldown_until = self.app.now().timestamp() + cooldown
            self.errors["reaction_collection"] = "reaction_collection_circuit_open"
        else:
            self.errors["reaction_collection"] = self._reaction_collection_last_error_code
        logger.warning(
            "[CompanionV2] 表情自动收录失败 code=%s provider=%s analysis_timeout_seconds=%s consecutive_failures=%d circuit_open=%s detail=%s",
            self._reaction_collection_last_error_code,
            provider or "<default>",
            timeout_seconds,
            self._reaction_collection_failures,
            tripped,
            self._reaction_collection_last_error_detail or "<none>",
        )

    def _background_circuit(self):
        """Return the single shared BackgroundProviderCircuitBreaker (gateway-owned when attached)."""
        from companion_v2.model_gateway.background_circuit import BackgroundProviderCircuitBreaker

        app = getattr(self, "app", None)
        gateway = getattr(app, "gateway", None)
        shared = getattr(gateway, "background_circuit", None)
        if isinstance(shared, BackgroundProviderCircuitBreaker):
            return shared
        local = getattr(self, "_local_provider_circuit", None)
        if not isinstance(local, BackgroundProviderCircuitBreaker):
            local = BackgroundProviderCircuitBreaker(
                failure_threshold=REACTION_COLLECTION_CIRCUIT_THRESHOLD,
                cooldown_seconds=float(REACTION_COLLECTION_BASE_COOLDOWN_SECONDS),
                permanent_base_cooldown_seconds=float(REACTION_COLLECTION_BASE_COOLDOWN_SECONDS),
                permanent_max_cooldown_seconds=float(REACTION_COLLECTION_MAX_COOLDOWN_SECONDS),
            )
            self._local_provider_circuit = local
        return local

    @staticmethod
    def _semantic_circuit_key(scope_name, provider_id):
        return f"semantic:{str(scope_name or '')}:{str(provider_id or '').strip() or '<default>'}"

    def _now_datetime(self, now_ts=None):
        from datetime import datetime, timezone

        if now_ts is not None:
            return datetime.fromtimestamp(float(now_ts), tz=timezone.utc)
        now = self.app.now()
        return now if now.tzinfo is not None else now.replace(tzinfo=timezone.utc)

    def _provider_circuit_signature(self):
        from companion_v2.model_gateway.failures import routing_change_signature

        return routing_change_signature(self.app)

    def _provider_circuit_consumer_signature(self):
        parts = []
        store = getattr(self, "store", None)
        settings_fn = getattr(store, "settings", None)
        if callable(settings_fn):
            try:
                cfg = settings_fn() or {}
                if isinstance(cfg, dict):
                    parts.append(
                        f"sem:{cfg.get('revision', '')}:"
                        f"{cfg.get('analysis_provider', '')}:"
                        f"{cfg.get('vision_review_engine', 'auto')}:"
                        f"{cfg.get('vision_review_provider', '')}:"
                        f"{cfg.get('vision_review_fallback_provider', '')}"
                    )
            except Exception:
                pass
        return "|".join(parts)

    def provider_circuit_open(self, scope_name, provider_id, *, now_ts=None):
        """Return True when the shared provider circuit breaker is open for this scope/provider."""
        pid = str(provider_id or "").strip() or "<default>"
        circuit = self._background_circuit()
        at = self._now_datetime(now_ts)
        signatures = {
            "signature": self._provider_circuit_signature(),
            "consumer_signature": self._provider_circuit_consumer_signature(),
        }
        scoped_key = self._semantic_circuit_key(scope_name, pid)
        return (circuit.is_open(scoped_key, at=at, **signatures)
                or pid != "<default>" and circuit.is_open(pid, at=at, **signatures))

    def record_provider_success(self, scope_name, provider_id):
        pid = str(provider_id or "").strip() or "<default>"
        circuit = self._background_circuit()
        at = self._now_datetime()
        circuit.record_success(self._semantic_circuit_key(scope_name, pid), at=at)
        if pid != "<default>":
            circuit.record_success(pid, at=at)

    def record_provider_failure(self, scope_name, provider_id, error, *, now_ts=None):
        """Record a semantic provider failure into the single shared BackgroundProviderCircuitBreaker."""
        from companion_v2.model_gateway.failures import is_permanent_model_config_error

        pid = str(provider_id or "").strip() or "<default>"
        at = self._now_datetime(now_ts)
        now = at.timestamp()
        code, detail = _classify_reaction_error(error)
        lowered = str(error or "").casefold()
        permanent = is_permanent_model_config_error(error) or is_permanent_model_config_error(code) or (
            isinstance(error, ValueError) and any(
                marker in lowered for marker in ("not found", "unavailable", "no text provider", "no image", "not loaded")
            )
        )
        circuit = self._background_circuit()
        sig = self._provider_circuit_signature()
        # Permanent config errors (401/403/404, missing provider) trip the canonical provider key
        # on the shared breaker immediately so both gateway and semantic callers see the same state.
        # Transient errors track per-scope failures on the same breaker with the semantic threshold.
        target_key = pid if (permanent and pid != "<default>") else self._semantic_circuit_key(scope_name, pid)
        tripped = circuit.record_failure(
            target_key,
            at=at,
            immediate=permanent,
            reason=code,
            signature=sig,
            consumer_signature=self._provider_circuit_consumer_signature(),
            failure_threshold=None if permanent else REACTION_COLLECTION_CIRCUIT_THRESHOLD,
        )
        if tripped:
            snap = circuit.snapshot(target_key, at=at)
            log_ts = getattr(self, "_provider_circuit_log_ts", None)
            if not isinstance(log_ts, dict):
                log_ts = {}
                self._provider_circuit_log_ts = log_ts
            log_key = (str(scope_name or ""), pid)
            if now - log_ts.get(log_key, 0.0) >= 3600.0:
                log_ts[log_key] = now
                logger.warning(
                    "[CompanionV2] 语义任务触发熔断退避 scope=%s provider=%s code=%s "
                    "failures=%d permanent=%s detail=%s",
                    scope_name, pid, code, int(snap.get("consecutive_failures") or 1), permanent, detail or "<none>",
                )
        return tripped

    def _clear_provider_circuits(self):
        circuit = self._background_circuit()
        if circuit is getattr(self, "_local_provider_circuit", None):
            circuit.reset()
        else:
            with circuit._lock:
                for key in tuple(circuit._states):
                    state = circuit._states.get(key)
                    if key.startswith("semantic:") or (state is not None and state.permanent):
                        circuit._states.pop(key, None)
        log_ts = getattr(self, "_provider_circuit_log_ts", None)
        if isinstance(log_ts, dict):
            log_ts.clear()

    def reset_collection_failures(self, owner=None):
        """Clear in-memory circuit breaker and optionally reset persisted failed statistics."""
        self._record_reaction_collection_success()
        self._clear_provider_circuits()
        cleared = {"cleared_totals": 0, "cleared_runs": 0}
        if owner is not None:
            cleared = self.store.reset_reaction_collection_failures(owner)
        return {"reset": True, "circuit": self.reaction_collection_circuit_state(), **cleared}

    def reaction_collection_allowed(self, context, turn_id):
        fields = self._reaction_collection_fields(context)
        settings = self.store.settings()
        if fields is None or self.closed or not settings["enabled"] or not settings[fields[0]]:
            return False
        if self.reaction_collection_circuit_state()["open"]:
            return False
        sample = int(digest(["reaction-capture-sample.v1", self.reaction_owner(context), turn_id])[:16], 16) / 2**64
        return sample < settings[fields[1]]

    def schedule_native_reaction_collection(self, context, turn_id, event):
        """Read captured originals on a worker before the existing collection flow."""
        if not self.reaction_collection_allowed(context, turn_id):
            return
        key = "native-reaction-prepare:" + digest(turn_id)
        if key in self.background:
            return

        async def prepare():
            try:
                def read():
                    self.app.messages.recalls.check(context.scope, event.event_id, event.principal.native_account_id)
                    return self.app.messages.images.read(context, (event,), self.app.now())
                images = await asyncio.to_thread(read)
                if not self.closed:
                    self.schedule_reaction_collection(turn_id, context, native_images=images, native_event=event)
            except Exception as error:
                if not self.closed:
                    self.errors["reaction_collection"] = getattr(error, "code", type(error).__name__)
            finally:
                self.background.pop(key, None)

        self.background[key] = asyncio.create_task(prepare(), name="v2-native-reaction-prepare")

    def schedule_reaction_collection(self, batch_id, context, request=None, *, native_images=None, native_event=None):
        fields = self._reaction_collection_fields(context)
        if fields is None:
            return
        enabled_field, probability_field, source = fields
        if not self.reaction_collection_allowed(context, batch_id):
            return
        direct_sources = ({image.source for image in native_images} if native_images is not None else
            {material.source for material in request.context.materials
             if material.purpose.startswith("input_image:") and material.source is not None})
        original_event = native_event if native_event is not None else request.event
        if not direct_sources or not getattr(original_event, "images", ()):
            return
        owner = self.ensure_reaction_catalog(context)
        run_key = digest(["reaction-capture.v1", owner, batch_id])
        key = REACTION_CAPTURE_KEY + run_key
        now = time.monotonic()
        self.reaction_capture_runs = {key: at for key, at in self.reaction_capture_runs.items()
                                      if now - at < 600}
        if run_key in self.reaction_capture_runs or key in self.background:
            return
        try:
            images = (native_images if native_images is not None else
                      self.app.messages.images.read(context, (original_event,), self.app.now()))
        except TaskError as error:
            self.errors["reaction_collection"] = error.code
            if error.code in REACTION_WITHDRAW_CODES:
                self._record_reaction_collection(owner, run_key, source, "cancelled",
                                                 code=error.code, detail="原消息已撤回或失效，已取消收录")
            else:
                self._record_reaction_collection(owner, run_key, source, "failed", code=error.code)
            return
        except Exception as error:
            self.errors["reaction_collection"] = getattr(error, "code", type(error).__name__)
            self._record_reaction_collection(owner, run_key, source, "failed",
                                             code=getattr(error, "code", type(error).__name__))
            return
        images = tuple(image for image in images if image.source in direct_sources)
        if not images:
            return
        self.reaction_capture_runs[run_key] = now
        if len(self.reaction_capture_runs) > 512:
            oldest = min(self.reaction_capture_runs, key=self.reaction_capture_runs.get)
            self.reaction_capture_runs.pop(oldest, None)
        index = int(digest(["reaction-capture-image.v1", owner, batch_id])[:16], 16) % len(images)
        try:
            candidate = self.reactions.capture_prompt_image(images[index])
        except Exception as error:
            self.errors["reaction_collection"] = getattr(error, "code", type(error).__name__)
            self._record_reaction_collection(owner, run_key, source, "failed",
                                             code=getattr(error, "code", type(error).__name__))
            return
        self._record_reaction_collection(owner, run_key, source, "checking")
        def validate_capture():
            self.check(context)
            current = self.store.settings()
            if self.closed or not current["enabled"] or not current[enabled_field]:
                raise TaskError("reaction_capture_disabled", "automatic reaction collection was disabled")
            if native_event is not None:
                from companion_v2.conversation.native_tool_sources import native_input_images
                native_input_images(self.app.messages, context, batch_id)

        async def collect():
            cfg_snapshot = self.store.settings()
            provider_id = str(cfg_snapshot.get("analysis_provider") or "").strip()
            timeout_seconds = cfg_snapshot.get("analysis_timeout_seconds", cfg_snapshot["timeout_seconds"])
            try:
                report = {}
                status, item = await self.reactions.collect_candidate(
                    owner, candidate, source, validate_capture, report=report)
                self._record_reaction_collection(
                    owner,
                    run_key,
                    source,
                    status,
                    code=report.get("code"),
                    item_id=item["id"] if item else report.get("matched_item_id"),
                    detail=report.get("detail"),
                )
                if not report.get("skipped_vlm"):
                    self._record_reaction_collection_success()
            except TaskError as error:
                if error.code in REACTION_CANCEL_CODES or self.closed:
                    if error.code in REACTION_WITHDRAW_CODES:
                        self.errors["reaction_collection"] = error.code
                    cancel_detail = "原消息已撤回或失效，已取消收录" if error.code in REACTION_WITHDRAW_CODES else None
                    self._record_reaction_collection(owner, run_key, source, "cancelled",
                                                     code=error.code, detail=cancel_detail)
                else:
                    code, detail = _classify_reaction_error(error, timeout_seconds=timeout_seconds)
                    self._record_reaction_collection_failure(
                        code, detail, provider=provider_id, timeout_seconds=timeout_seconds)
                    self._record_reaction_collection(owner, run_key, source, "failed",
                                                     code=code, detail=detail)
            except Exception as error:
                if not self.closed:
                    code, detail = _classify_reaction_error(error, timeout_seconds=timeout_seconds)
                    self._record_reaction_collection_failure(
                        code, detail, provider=provider_id, timeout_seconds=timeout_seconds)
                    self._record_reaction_collection(owner, run_key, source, "failed",
                                                     code=code, detail=detail)
            finally:
                self.background.pop(key, None)

        self.background[key] = asyncio.create_task(collect(), name="v2-reaction-collection")

    def _record_reaction_collection(self, owner, run_key, scope, status, *, code=None, item_id=None, detail=None):
        try:
            self.store.record_reaction_collection(owner, run_key, scope, status,
                at=self.app.now().timestamp(), code=code, item_id=item_id, detail=detail)
        except Exception as error:
            self.errors["reaction_collection_log"] = getattr(error, "code", type(error).__name__)

    @property
    def active_handles(self):
        return tuple("semantic:" + k for k,t in self.background.items() if not t.done())

    async def close(self):
        self.closed = True
        self._config_generation = getattr(self, "_config_generation", 0) + 1
        self.style_index.invalidate()
        tasks = tuple(self.background.values())
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        await self._qq_reaction_routers.cancel_pending()
        self._qq_reaction_routers.clear()
        await self._reaction_emotion_routers.cancel_pending()
        self._reaction_emotion_routers.clear()
        self.style_index.invalidate()
        self.reactions.clear_lookups()
        self.news_context.close()
        self.gateway.clear()
        self.store.close()

    async def configure(self, changes, revision):
        result = self.store.configure(changes, revision)
        self._config_generation = getattr(self, "_config_generation", 0) + 1
        self.style_index.invalidate()
        tasks = tuple(self.background.values())
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        await self._qq_reaction_routers.cancel_pending()
        await self._reaction_emotion_routers.cancel_pending()
        self._reaction_emotion_routers.clear()
        self.gateway.clear()
        self.gateway.timeout = result["timeout_seconds"]
        self.memory.continuations.clear()
        # A settings change changes the lookup identity; drop both the cached
        # results and the backfill throttle so the new interval applies at once.
        self.reactions.clear_lookups()
        self.backfill_runs.clear()
        self._record_reaction_collection_success()
        self._clear_provider_circuits()
        return result

    def peek_style_query_vector(self, context, query_text, *, owner_key=None):
        """Synchronously read a cached query embedding for style recall with zero API calls."""
        if not isinstance(query_text, str) or not query_text.strip():
            return None
        cfg = self.store.settings()
        if not cfg.get("enabled"):
            return None
        provider_id = str(cfg.get("embedding_provider") or "").strip()
        primary_owner = owner_key or self.owner(context)
        alternates = _style_alternate_owners(self, context, primary_owner)
        return self.style_index.peek_cached_query_vector(
            self.gateway,
            primary_owner,
            query_text,
            provider_id=provider_id,
            alternate_owners=alternates,
        )

    async def prepare_style_recall(
        self,
        context,
        rules,
        *,
        owner_key=None,
        query_text="",
        wait_budget: float | None = None,
    ):
        """Load persisted style vectors or warm in background, reusing the shared query cache."""
        if getattr(self, "closed", False):
            return None
        gen = getattr(self, "_config_generation", 0)
        cfg = self.store.settings()
        if not cfg.get("enabled"):
            return None
        provider_id = str(cfg.get("embedding_provider") or "").strip()
        primary_owner = owner_key or self.owner(context)
        runtime = _style_runtime(self)
        rule_items = tuple(rules or ())
        if not rule_items:
            self.style_index.invalidate(primary_owner)
            return None

        # Fast path: in-memory or SQLite persisted float32 matrix (0 embedding API calls).
        index_gen_fn = getattr(self.style_index, "generation_for", None)
        expected_index_gen = index_gen_fn(primary_owner) if callable(index_gen_fn) else None
        commit_guard = (
            lambda _svc=self, _gen=gen: (
                not getattr(_svc, "closed", False)
                and getattr(_svc, "_config_generation", 0) == _gen
            )
        )
        load_kwargs: dict[str, Any] = {
            "gateway": self.gateway,
            "provider_id": provider_id,
            "runtime": runtime,
        }
        if expected_index_gen is not None:
            load_kwargs["expected_generation"] = expected_index_gen
            load_kwargs["commit_guard"] = commit_guard
        if runtime is not None:
            cached_ready = await asyncio.to_thread(
                self.style_index.try_load_cached,
                primary_owner,
                rule_items,
                **load_kwargs,
            )
        else:
            cached_ready = self.style_index.try_load_cached(
                primary_owner,
                rule_items,
                **load_kwargs,
            )
        if not commit_guard():
            return None
        if not cached_ready:
            if (
                expected_index_gen is not None
                and callable(index_gen_fn)
                and index_gen_fn(primary_owner) != expected_index_gen
            ):
                return None
            if not _has_active_style_embedding_binding(self, cfg):
                return None
            registry = _style_warmup_registry(self)
            task_key = _style_warmup_key(primary_owner)
            existing = registry.get(task_key)
            if existing is not None and not existing.done():
                # Background warmup already in flight for this owner: 0ms reply block.
                return None
            task = _schedule_style_index_warmup(
                self,
                primary_owner,
                rule_items,
                provider_id=provider_id,
                runtime=runtime,
                expected_generation=gen,
                expected_index_generation=expected_index_gen,
                check_runtime_cache=False,
            )
            if task is None:
                return None
            # Large unindexed batches (> EMBED_BATCH_SIZE) or zero wait budget warm
            # asynchronously in the background without blocking the live reply hot path.
            if len(rule_items) > EMBED_BATCH_SIZE or (
                wait_budget is not None and wait_budget <= 0
            ):
                return None
            # Wait for small-batch warmup via asyncio.wait (Python 3.10+ native):
            # caller timeouts never cancel the background task, background-only
            # cancellation (e.g. configure()/close()) fails open cleanly, and
            # caller cancellation always propagates without being swallowed.
            done, _pending = await asyncio.wait({task}, timeout=wait_budget)
            if task not in done or task.cancelled():
                return None
            try:
                indexed = bool(task.result())
            except Exception:
                return None
            if not commit_guard() or not indexed:
                return None

        if not isinstance(query_text, str) or not query_text.strip():
            return None
        alternates = _style_alternate_owners(self, context, primary_owner)
        vector = await self.style_index.embed_query_reusing_cache(
            self.gateway,
            primary_owner,
            query_text,
            provider_id=provider_id,
            alternate_owners=alternates,
        )
        if not commit_guard():
            return None
        return vector

    def status(self):
        cfg = self.store.settings()
        try:
            binding = self.gateway.port.binding(cfg["embedding_provider"], "embedding")
            state = "ready" if cfg["enabled"] else "disabled"
        except Exception:
            binding, state = None, "lexical_fallback" if cfg["enabled"] else "disabled"
        return {"state": state, "settings": cfg, "model_binding": binding,
                "metrics": dict(self.gateway.metrics), "errors": dict(self.errors),
                "reaction_collection_circuit": self.reaction_collection_circuit_state(),
                "background_jobs": len(self.active_handles), "providers": self.gateway.port.inventory()}


def _style_runtime(service):
    """Resolve the SQLite runtime for ``SemanticService`` or test stubs."""
    runtime = getattr(service, "runtime", None)
    if runtime is not None:
        return runtime
    return getattr(getattr(service, "app", None), "runtime", None)


def _style_warmup_key(owner_key: str) -> str:
    return f"style-index:{owner_key}"


def _style_warmup_registry(service) -> dict:
    background = getattr(service, "background", None)
    if isinstance(background, dict):
        return background
    registry = getattr(service, "_style_warmup_tasks", None)
    if isinstance(registry, dict):
        return registry
    registry = {}
    try:
        setattr(service, "_style_warmup_tasks", registry)
    except Exception:
        pass
    return registry


def _has_active_style_embedding_binding(service, cfg=None) -> bool:
    """Return True when semantic recall is enabled and an embedding model binding resolves."""
    if service is None or getattr(service, "closed", False):
        return False
    if cfg is None:
        store = getattr(service, "store", None)
        settings_fn = getattr(store, "settings", None)
        if not callable(settings_fn):
            return False
        try:
            cfg = settings_fn()
        except Exception:
            return False
    if not isinstance(cfg, dict) and not hasattr(cfg, "get"):
        return False
    if not cfg.get("enabled"):
        return False
    gateway = getattr(service, "gateway", None)
    port = getattr(gateway, "port", None)
    binding_fn = getattr(port, "binding", None)
    if not callable(binding_fn):
        return False
    provider_id = str(cfg.get("embedding_provider") or "").strip()
    try:
        return bool(binding_fn(provider_id, "embedding"))
    except Exception:
        return False


def _schedule_style_index_warmup(
    service,
    primary_owner: str,
    rules,
    *,
    provider_id: str,
    runtime,
    expected_generation: int | None = None,
    expected_index_generation: tuple[int, int] | None = None,
    check_runtime_cache: bool = True,
):
    """Spawn at most one deduplicated background build task per style-index owner."""
    if getattr(service, "closed", False):
        return None
    gen = (
        getattr(service, "_config_generation", 0)
        if expected_generation is None
        else expected_generation
    )
    if getattr(service, "_config_generation", 0) != gen:
        return None
    registry = _style_warmup_registry(service)
    task_key = _style_warmup_key(primary_owner)
    existing = registry.get(task_key)
    if existing is not None and not existing.done():
        return existing

    style_index = service.style_index
    index_gen_fn = getattr(style_index, "generation_for", None)
    idx_gen = (
        expected_index_generation
        if expected_index_generation is not None
        else (index_gen_fn(primary_owner) if callable(index_gen_fn) else None)
    )
    mark_fn = getattr(style_index, "mark_warming", None)
    unmark_fn = getattr(style_index, "unmark_warming", None)
    commit_guard = (
        lambda _svc=service, _gen=gen: (
            not getattr(_svc, "closed", False)
            and getattr(_svc, "_config_generation", 0) == _gen
        )
    )

    async def _build() -> bool:
        try:
            if not commit_guard():
                return False
            ensure_kwargs: dict[str, Any] = {
                "gateway": service.gateway,
                "provider_id": provider_id,
                "runtime": runtime,
            }
            if idx_gen is not None:
                ensure_kwargs["expected_generation"] = idx_gen
                ensure_kwargs["commit_guard"] = commit_guard
                ensure_kwargs["check_runtime_cache"] = check_runtime_cache
            built = bool(
                await style_index.ensure_indexed(
                    primary_owner,
                    rules,
                    **ensure_kwargs,
                )
            )
            if not commit_guard():
                return False
            return built
        except asyncio.CancelledError:
            raise
        except Exception as error:
            logger.debug(
                "[CompanionV2] 表达习惯向量索引后台预热降级 owner=%s error_type=%s",
                primary_owner,
                type(error).__name__,
            )
            return False

    task = asyncio.create_task(_build(), name="v2-style-index-warmup")
    registry[task_key] = task
    if callable(mark_fn):
        mark_fn(primary_owner)

    def _cleanup(finished_task: asyncio.Task) -> None:
        if not finished_task.cancelled():
            try:
                finished_task.exception()
            except Exception:
                pass
        current_registered = registry.get(task_key)
        if current_registered is finished_task:
            registry.pop(task_key, None)
            if callable(unmark_fn):
                unmark_fn(primary_owner)
        elif current_registered is None and callable(unmark_fn):
            unmark_fn(primary_owner)

    task.add_done_callback(_cleanup)
    return task


def _style_alternate_owners(service, context, primary_owner: str) -> tuple[str, ...]:
    """Resolve alternate query-embedding cache owners for ``SemanticService`` and stub namespaces."""
    owners: list[str] = []
    owner_fn = getattr(service, "owner", None)
    if callable(owner_fn):
        try:
            sem_owner = owner_fn(context)
            if sem_owner and sem_owner != primary_owner:
                owners.append(sem_owner)
        except Exception:
            pass
    try:
        from companion_v2.foundation.refs import RoleOwnerRef

        scope = getattr(context, "scope", None)
        role_id = getattr(getattr(getattr(context, "role_binding", None), "role", None), "subject_id", None)
        if scope is not None and role_id:
            role_digest = digest(RoleOwnerRef(scope.installation_id, scope.bot_id, role_id))
            if role_digest != primary_owner and role_digest not in owners:
                owners.append(role_digest)
    except Exception:
        pass
    return tuple(owners)
