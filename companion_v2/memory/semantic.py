"""Generate real query vectors and incrementally fill authorized memory documents."""

import asyncio
from collections import Counter
from contextlib import closing
import json
import logging
import threading

from companion_v2.execution.models import TaskError
from .models import owner_key

logger = logging.getLogger(__name__)


_UNAVAILABLE_SOURCE_CODES = frozenset({
    "memory_inactive",
    "memory_forgotten",
    "memory_expired",
    "memory_unavailable",
    "memory_source_unavailable",
    "memory_view_unavailable",
    "memory_evidence_forgotten",
    "source_revoked",
    "source_expired",
    "source_not_found",
    "conversation_context_reset",
    "message_withdrawn",
})


def _source_available(query, context, row, counts, *, permanent=None):
    """Verify live source readability and classify deterministic permanent source loss."""
    try:
        query.objects.read(context, row)
        return True
    except TaskError as error:
        # A revoked window ends the entire pass, even on its last document.
        query.access.check(context)
        if error.code in {"memory_revision_conflict", "memory_view_conflict", "memory_evidence_changed"}:
            reason = "changed"
        elif error.code in _UNAVAILABLE_SOURCE_CODES:
            reason = "unavailable"
            if permanent is not None:
                classifier = getattr(getattr(query, "recall_index", None), "classify_unavailable", None)
                if callable(classifier) and classifier(context, row, error) is not None:
                    permanent.append(row)
        else:
            reason = "deferred"
        if counts is not None:
            counts[reason] += 1
        return False
class MemorySemanticRecall:
    _PREPARE_CURSOR_LIMIT = 256
    _PREPARE_MAX_SKIP_PAGES = 4

    def __init__(self, memory, gateway, settings):
        self.memory, self.gateway, self.settings = memory, gateway, settings
        self.continuations = {}
        self._prepare_cursors: dict[tuple[str, str, str, str], str] = {}

    def _remember_prepare_cursor(self, key: tuple[str, str, str, str], after: str) -> None:
        self._prepare_cursors.pop(key, None)
        self._prepare_cursors[key] = after
        while len(self._prepare_cursors) > self._PREPARE_CURSOR_LIMIT:
            self._prepare_cursors.pop(next(iter(self._prepare_cursors)))

    @staticmethod
    def _backfill_batch_delay_seconds(cfg) -> float:
        raw = cfg.get("backfill_batch_delay_ms", 0) if isinstance(cfg, dict) else 0
        if isinstance(raw, bool) or not isinstance(raw, (int, float)) or raw <= 0:
            return 0.0
        return float(raw) / 1000.0

    async def prepare_query(self, context, arguments):
        """Embed the current intent once without filling document indexes."""
        cfg = self.settings()
        if not cfg["enabled"] or not cfg["memory_enabled"]:
            return {}
        query = self.memory.query
        query.access.check(context)
        owner = owner_key(context)
        text = arguments.get("query_intent", "")
        if not isinstance(text, str) or not text.strip():
            return {}
        cursor = arguments.get("cursor")
        if cursor:
            return self.continuations.get((context.key, cursor), {})
        try:
            model, vectors = await self.gateway.embed(owner, [text], cfg["embedding_provider"])
            query.access.check(context)
            return {"vector": vectors[0], "model": model}
        except Exception:
            query.access.check(context)
            return {}

    async def prepare(self, context, arguments):
        prepared = await self.prepare_query(context, arguments)
        if not prepared or arguments.get("cursor"):
            return prepared
        cfg, query = self.settings(), self.memory.query
        owner, model = owner_key(context), prepared["model"]
        namespace, kind = arguments.get("namespace", "personal"), arguments.get("kind", "facts")
        cursor_key = (owner, namespace, kind, model)
        after = self._prepare_cursors.get(cursor_key, "")
        batch_size = cfg["batch_size"]
        try:
            eligible = []
            wrapped = False
            for _ in range(self._PREPARE_MAX_SKIP_PAGES):
                snapshot, rows, eligible = await self._offload(
                    self._scan_batch, context, namespace, kind, model, after, batch_size)
                query.access.check(context)
                if not snapshot or not snapshot["ready"]:
                    break
                if rows:
                    if len(rows) >= batch_size:
                        after = rows[-1]["id"]
                        self._remember_prepare_cursor(cursor_key, after)
                    else:
                        self._prepare_cursors.pop(cursor_key, None)
                        after = ""
                    if eligible or not after:
                        break
                elif after and not wrapped:
                    self._prepare_cursors.pop(cursor_key, None)
                    after = ""
                    wrapped = True
                else:
                    self._prepare_cursors.pop(cursor_key, None)
                    break
            if eligible:
                binding, embedded = await self.gateway.embed(owner,
                    [json.loads(r["document_json"])["text"][:8000] for r in eligible], cfg["embedding_provider"])
                query.access.check(context)
                if binding == model:
                    await self._offload(self._write_batch, context, eligible, embedded, model)
            return prepared
        except Exception:
            query.access.check(context)
            return {}

    async def backfill(self, context, kind, namespace="personal"):
        cfg, query = self.settings(), self.memory.query
        if not cfg["enabled"] or not cfg["memory_enabled"]:
            return
        model = self.gateway.port.binding(cfg["embedding_provider"], "embedding")
        batch_delay = self._backfill_batch_delay_seconds(cfg)
        after = ""
        counts = Counter(checked=0)
        while True:
            snapshot, rows, eligible = await self._offload(
                self._scan_batch, context, namespace, kind, model, after, cfg["batch_size"], counts)
            query.access.check(context)
            counts["checked"] += len(rows)
            if eligible:
                binding, vectors = await self.gateway.embed(owner_key(context),
                    [json.loads(r["document_json"])["text"][:8000] for r in eligible], cfg["embedding_provider"])
                query.access.check(context)
                if binding != model:
                    raise TaskError("embedding_provider_changed", "memory model changed while indexing")
                await self._offload(self._write_batch, context, eligible, vectors, model, counts)
            if rows:
                after = rows[-1]["id"]
            elif snapshot["ready"]:
                if counts.get("pruned"):
                    logger.info("记忆召回索引回收永久失源投影 kind=%s pruned=%d checked=%d unavailable=%d",
                                kind, counts["pruned"], counts["checked"], counts.get("unavailable", 0))
                if counts["checked"]:
                    logger.debug("记忆向量补齐 kind=%s counts=%s", kind, dict(counts))
                return dict(counts)
            else:
                after = ""
            # Always yield between backfill batches; optional pacing avoids saturating local CPU.
            await asyncio.sleep(batch_delay)

    async def _offload(self, operation, *args):
        cancelled = threading.Event()
        try:
            return await asyncio.to_thread(operation, *args, cancelled=cancelled)
        except asyncio.CancelledError:
            cancelled.set()
            raise

    def _scan_batch(self, context, namespace, kind, model, after, batch_size, counts=None, *, cancelled):
        query = self.memory.query
        if cancelled.is_set():
            return None, (), ()
        query.access.check(context)
        snapshot = query.recall_index.advance(context, namespace, kind)
        # Replay is in change sequence order, while the scan cursor is a document
        # ID. Advancing it before catch-up can permanently miss lower IDs.
        if cancelled.is_set() or not snapshot["ready"]:
            return snapshot, (), ()
        with closing(query.index._open()) as db:
            rows = db.execute("""SELECT d.* FROM recall_documents d LEFT JOIN recall_vectors v
                ON v.owner=d.owner AND v.id=d.id AND v.model=? AND v.hash=d.hash
                WHERE d.owner=? AND d.id>? AND v.id IS NULL ORDER BY d.id LIMIT ?""",
                (model, snapshot["partition"], after, batch_size)).fetchall()
        eligible = []
        permanent = []
        for row in rows:
            if cancelled.is_set():
                break
            query.access.check(context)
            if _source_available(query, context, row, counts, permanent=permanent):
                eligible.append(row)
        if permanent and not cancelled.is_set():
            query.access.check(context)
            pruner = getattr(query.recall_index, "prune_unavailable", None)
            if callable(pruner):
                pruned = pruner(snapshot["partition"], permanent)
                if counts is not None and pruned:
                    counts["pruned"] += pruned
        return snapshot, rows, eligible

    def _write_batch(self, context, rows, vectors, model, counts=None, *, cancelled):
        if len(vectors) != len(rows):
            raise TaskError("embedding_count_mismatch", "the embedding batch did not match the requested documents")
        query = self.memory.query
        query.access.check(context)
        for row, vector in zip(rows, vectors):
            if cancelled.is_set():
                return
            query.access.check(context)
            if not _source_available(query, context, row, counts):
                continue
            if cancelled.is_set():
                return
            try:
                query.index.put_vector(row["owner"], row["id"], model=model, values=vector,
                                       expected_hash=row["hash"])
            except ValueError:
                if counts is not None:
                    counts["changed"] += 1
            else:
                if counts is not None:
                    counts["written"] += 1

    def remember_cursor(self, context, result, prepared):
        cursor = result.get("next_cursor")
        if cursor:
            self.continuations[(context.key, cursor)] = prepared
            if len(self.continuations) > 512:
                self.continuations.pop(next(iter(self.continuations)))

    async def rerank(self, context, intent, payload):
        """Reorder only this authorized page; pagination and evidence stay intact."""
        items = payload.get("items", [])
        cfg = self.settings()
        if not cfg["enabled"] or not cfg["memory_enabled"] or not cfg["rerank_provider"] or len(items) < 2:
            return payload
        self.memory.query.access.check(context)
        try:
            texts = [json.dumps(item, ensure_ascii=False)[:8000] for item in items]
            scores = await self.gateway.rerank(cfg["rerank_provider"], intent, texts)
            self.memory.query.access.check(context)
            return {**payload, "items": [item for _, item in sorted(zip(scores, items), key=lambda v: v[0], reverse=True)],
                    "rerank_state": "ranked_current_page"}
        except Exception:
            self.memory.query.access.check(context)
            return {**payload, "rerank_state": "unavailable_kept_retrieval_order"}
