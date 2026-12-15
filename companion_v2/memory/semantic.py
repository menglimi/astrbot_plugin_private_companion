"""Generate real query vectors and incrementally fill authorized memory documents."""

import asyncio
from contextlib import closing
import json
import logging
import threading

from companion_v2.execution.models import TaskError
from .models import owner_key

logger = logging.getLogger(__name__)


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
        checked = skipped = 0
        while True:
            snapshot, rows, eligible = await self._offload(
                self._scan_batch, context, namespace, kind, model, after, cfg["batch_size"])
            query.access.check(context)
            checked += len(rows)
            skipped += len(rows) - len(eligible)
            if eligible:
                binding, vectors = await self.gateway.embed(owner_key(context),
                    [json.loads(r["document_json"])["text"][:8000] for r in eligible], cfg["embedding_provider"])
                query.access.check(context)
                if binding != model:
                    raise TaskError("embedding_provider_changed", "memory model changed while indexing")
                await self._offload(self._write_batch, context, eligible, vectors, model)
            if rows:
                after = rows[-1]["id"]
            elif snapshot["ready"]:
                if skipped:
                    logger.debug("记忆向量补齐 kind=%s checked=%d source_validation_skipped=%d",
                                 kind, checked, skipped)
                break
            else:
                after = ""
            # Always yield between backfill batches; optional pacing avoids saturating local CPU.
            await asyncio.sleep(batch_delay)

    async def _offload(self, operation, *args):
        cancelled = threading.Event()
        try:
            return await asyncio.to_thread(operation, *args, cancelled)
        except asyncio.CancelledError:
            cancelled.set()
            raise

    def _scan_batch(self, context, namespace, kind, model, after, batch_size, cancelled):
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
        for row in rows:
            if cancelled.is_set():
                break
            query.access.check(context)
            try:
                query.objects.read(context, row)
                eligible.append(row)
            except TaskError:
                continue
        return snapshot, rows, eligible

    def _write_batch(self, context, rows, vectors, model, cancelled):
        query = self.memory.query
        query.access.check(context)
        for row, vector in zip(rows, vectors):
            if cancelled.is_set():
                return
            query.access.check(context)
            try:
                query.objects.read(context, row)
                if cancelled.is_set():
                    return
                query.index.put_vector(row["owner"], row["id"], model=model, values=vector,
                                       expected_hash=row["hash"])
            except (TaskError, ValueError):
                continue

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
