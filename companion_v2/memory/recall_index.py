"""Paged object-change projection shared by source, experience and mixed recall."""

from collections import Counter
from contextlib import closing
import json
import sqlite3
from uuid import uuid4

from companion_v2.conversation.reset import batch_current
from companion_v2.execution.models import TaskContext, TaskError, digest, encode, stamp
from companion_v2.foundation.refs import ScopeKind, SourceRef, VersionRef
from companion_v2.storage.codec import decode_timestamp
from companion_v2.storage.runtime import table_exists

from . import codec
from .models import owner_key, timestamp
from .search import terms

_RECALL_KINDS = ("facts", "experiences", "sources", "all")
_PERMANENT_UNAVAILABLE_CODES = frozenset({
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
_TEMPORARY_UNAVAILABLE_CODES = frozenset({
    "memory_index_busy",
    "memory_index_unavailable",
    "memory_storage_unavailable",
    "memory_access_revoked",
    "memory_disabled",
    "memory_audience_denied",
    "memory_source_scope",
    "memory_private_context_required",
    "memory_revision_conflict",
    "memory_view_conflict",
    "memory_evidence_changed",
    "source_audience_denied",
    "source_not_active",
})


CACHE_STATEMENTS = (
    """CREATE TABLE IF NOT EXISTS recall_documents (
        owner TEXT NOT NULL, id TEXT NOT NULL, producer TEXT NOT NULL, object_id TEXT NOT NULL,
        revision INTEGER NOT NULL, hash TEXT NOT NULL, document_json TEXT NOT NULL,
        metadata_json TEXT NOT NULL, UNIQUE(owner, id))""",
    "CREATE INDEX IF NOT EXISTS recall_object_idx ON recall_documents(owner, producer, object_id)",
    "CREATE INDEX IF NOT EXISTS recall_reflection_time_idx ON recall_documents(owner, json_extract(metadata_json, '$.message_time'), json_extract(metadata_json, '$.source_id'), json_extract(metadata_json, '$.start'), id)",
    "CREATE VIRTUAL TABLE IF NOT EXISTS recall_lexical USING fts5(tokens)",
    "CREATE TABLE IF NOT EXISTS recall_sync (partition TEXT PRIMARY KEY, state_json TEXT NOT NULL)",
    "CREATE TABLE IF NOT EXISTS recall_epoch (singleton INTEGER PRIMARY KEY, revision INTEGER NOT NULL)",
    "INSERT OR IGNORE INTO recall_epoch VALUES (1, 0)",
    """CREATE TABLE IF NOT EXISTS recall_vectors (
        id TEXT NOT NULL, owner TEXT NOT NULL, model TEXT NOT NULL, hash TEXT NOT NULL,
        dimensions INTEGER NOT NULL, vector BLOB NOT NULL, PRIMARY KEY(owner, model, id))""",
    """CREATE TABLE IF NOT EXISTS recall_vector_jobs (
        job TEXT PRIMARY KEY, owner TEXT NOT NULL, expires_at TEXT NOT NULL, state_json TEXT NOT NULL)""",
    "CREATE INDEX IF NOT EXISTS recall_vector_expiry_idx ON recall_vector_jobs(expires_at)",
    """CREATE TABLE IF NOT EXISTS recall_vector_scores (
        job TEXT NOT NULL, id TEXT NOT NULL, score REAL NOT NULL, PRIMARY KEY(job, id))""",
    "CREATE INDEX IF NOT EXISTS recall_vector_rank_idx ON recall_vector_scores(job, score DESC, id)",
)


class RecallIndex:
    # Bound owner objects and chunks separately: even a long message resumes at
    # its next span instead of bypassing the materialization budget.
    sync_items = 256
    candidate_items = 128
    vector_items = 256
    projection_version = 4

    def __init__(self, query, objects):
        self.query, self.runtime, self.index, self.objects = query, query.runtime, query.index, objects

    def _anchor(self, feeds, sequence=None):
        if sequence == 0:
            return {"sequence": 0, "token": "empty"}
        if sequence is not None:
            row = self.runtime.read_one("SELECT * FROM memory_recall_changes WHERE sequence = ?", (sequence,))
            if row is None or (row["owner"], row["kind"]) not in feeds:
                return None
        else:
            rows = [self.runtime.read_one("""SELECT sequence, token FROM memory_recall_changes
                WHERE owner = ? AND kind = ? ORDER BY sequence DESC LIMIT 1""", feed) for feed in feeds]
            row = max((row for row in rows if row is not None), key=lambda row: row["sequence"], default=None)
            if row is None:
                return {"sequence": 0, "token": "empty"}
        return {"sequence": row["sequence"], "token": row["token"]}

    def _changes(self, feeds, after, until):
        # Independent indexed feeds avoid sorting the whole relationship log
        # to merge human/reply/fact/experience streams before applying LIMIT.
        rows = []
        for feed in feeds:
            rows.extend(self.runtime.read_all("""SELECT sequence, kind, object_id FROM memory_recall_changes
                WHERE owner = ? AND kind = ? AND sequence > ? AND sequence <= ?
                ORDER BY sequence LIMIT ?""", (*feed, after, until, self.sync_items + 1)))
        return sorted(rows, key=lambda row: row["sequence"])[:self.sync_items + 1]

    @staticmethod
    def _remove(db, partition, producer=None, identifier=None, *, retain_vectors=False):
        condition, parameters = "owner = ?", [partition]
        if producer is not None:
            condition += " AND producer = ? AND object_id = ?"
            parameters.extend((producer, identifier))
        db.execute(f"DELETE FROM recall_lexical WHERE rowid IN (SELECT rowid FROM recall_documents WHERE {condition})", parameters)
        if not retain_vectors:
            if producer is None:
                db.execute("DELETE FROM recall_vectors WHERE owner = ?", (partition,))
            else:
                db.execute(f"DELETE FROM recall_vectors WHERE owner = ? AND id IN (SELECT id FROM recall_documents WHERE {condition})",
                           (partition, *parameters))
        return bool(db.execute(f"DELETE FROM recall_documents WHERE {condition}", parameters).rowcount)

    @staticmethod
    def _put(db, partition, producer, identifier, document, metadata):
        inserted = db.execute("""INSERT INTO recall_documents
            (owner, id, producer, object_id, revision, hash, document_json, metadata_json)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)""", (partition, document["id"], producer, identifier,
            document["revision"], digest(document), encode(document), encode(metadata)))
        db.execute("INSERT INTO recall_lexical(rowid, tokens) VALUES (?, ?)",
                   (inserted.lastrowid, " ".join(terms(document["text"]))))

    def _bootstrap_experiences(self, db, partition, context, namespace, state, remaining):
        """Reconcile active experience views missing from the derived recall index.

        Runs once per cold build after change-log replay catches up, bounded per
        page so hot queries never scan ``memory_views``.
        """
        scan_limit = max(self.sync_items, 256)
        view_rows = self.runtime.read_all(
            """SELECT view_id, revision FROM memory_views
            WHERE owner_key = ? AND kind = 'experience' AND state = 'active' AND view_id > ?
            ORDER BY view_id LIMIT ?""",
            (owner_key(context), state["experience_bootstrap"], scan_limit + 1),
        )
        existing = {
            row[0]: row[1]
            for row in db.execute(
                "SELECT object_id, revision FROM recall_documents WHERE owner = ? AND producer = 'experience'",
                (partition,),
            )
        }
        changed = False
        scanned = 0
        exhausted = True
        for view_row in view_rows[:scan_limit]:
            view_id = view_row["view_id"]
            if existing.get(view_id) == view_row["revision"]:
                scanned += 1
                continue
            if not remaining:
                exhausted = False
                break
            changed = self._remove(db, partition, "experience", view_id,
                                   retain_vectors=state.get("retain_vectors", False)) or changed
            used = 0
            try:
                for document, metadata in self.objects.project(context, namespace, "experience", view_id, offset=0):
                    self._put(db, partition, "experience", view_id, document, metadata)
                    changed = True
                    used += 1
            except TaskError as error:
                if error.code != "memory_source_unavailable":
                    raise
                state["unavailable"] = True
            remaining -= max(1, used)
            scanned += 1
        if exhausted and len(view_rows) <= scan_limit:
            state["experience_bootstrap"] = None
        elif scanned:
            state["experience_bootstrap"] = view_rows[scanned - 1]["view_id"]
        return changed

    def advance(self, context, namespace, kind):
        feeds = self.objects.feeds(context, kind)
        has_experience_feed = any(feed_kind == "experience" for _, feed_kind in feeds)
        current = self._anchor(feeds)
        partition = digest([owner_key(context), namespace, kind, "incremental-recall.v1"])
        with closing(self.index._open()) as db, db:
            db.execute("BEGIN")
            row = db.execute("SELECT state_json FROM recall_sync WHERE partition = ?", (partition,)).fetchone()
            state = json.loads(row[0]) if row else None
            if (state and state.get("projection_version") == self.projection_version
                    and state.get("experience_bootstrap") is None
                    and state["after"] == current["sequence"] and state["anchor"] == current):
                return self._snapshot(db, partition, state, current)
            db.rollback()
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT state_json FROM recall_sync WHERE partition = ?", (partition,)).fetchone()
            state = json.loads(row[0]) if row else None
            anchor = state.get("anchor") if state else None
            if not anchor or self._anchor(feeds, anchor["sequence"]) != anchor:
                state = None
            changed = False
            if state is None or state.get("projection_version") != self.projection_version:
                # v4 changes attribution. Vector lookup always joins on partition,
                # model, document ID and hash, even across a restart mid-replay.
                retain = bool(state and state.get("projection_version") == 3 and self.projection_version == 4)
                changed = self._remove(db, partition, retain_vectors=retain)
                state = {"generation": uuid4().hex, "after": 0, "pending": 0, "anchor": current,
                         "unavailable": False, "unavailable_pruned_count": 0,
                         "projection_version": self.projection_version,
                         "experience_bootstrap": "" if has_experience_feed else None}
                if retain:
                    state["retain_vectors"] = True
            db.execute("INSERT OR REPLACE INTO partition_owners VALUES (?, ?)", (partition, owner_key(context)))
            rows = self._changes(feeds, state["after"], current["sequence"])
            remaining = self.sync_items
            for row in rows[:self.sync_items]:
                if not remaining:
                    break
                if not state["pending"]:
                    changed = self._remove(db, partition, row["kind"], row["object_id"],
                                           retain_vectors=state.get("retain_vectors", False)) or changed
                documents = iter(self.objects.project(context, namespace, row["kind"], row["object_id"], offset=state["pending"]))
                used = 0
                exhausted = True
                try:
                    for document, metadata in documents:
                        if used == remaining:
                            exhausted = False
                            break
                        self._put(db, partition, row["kind"], row["object_id"], document, metadata)
                        changed = True
                        used += 1
                except TaskError as error:
                    if error.code != "memory_source_unavailable":
                        raise
                    # Retain a conservative gap marker across pages/restarts.
                    # Missing originals are not evidence that no event occurred.
                    state["unavailable"] = True
                if exhausted:
                    state["after"], state["pending"] = row["sequence"], 0
                    remaining -= max(1, used)
                    continue
                state["pending"] += used
                break
            if state["after"] == current["sequence"] and state.get("experience_bootstrap") is not None:
                changed = self._bootstrap_experiences(
                    db, partition, context, namespace, state, remaining
                ) or changed
            if (state.get("retain_vectors") and state["after"] == current["sequence"]
                    and state.get("experience_bootstrap") is None):
                db.execute("""DELETE FROM recall_vectors WHERE owner = ? AND NOT EXISTS (
                    SELECT 1 FROM recall_documents d WHERE d.owner = recall_vectors.owner
                    AND d.id = recall_vectors.id AND d.hash = recall_vectors.hash)""", (partition,))
                del state["retain_vectors"]
            state["anchor"] = current
            db.execute("INSERT OR REPLACE INTO recall_sync VALUES (?, ?)", (partition, encode(state)))
            if changed:
                db.execute("UPDATE recall_epoch SET revision = revision + 1 WHERE singleton = 1")
            return self._snapshot(db, partition, state, current)

    @staticmethod
    def _snapshot(db, partition, state, current):
        epoch = db.execute("SELECT revision FROM recall_epoch WHERE singleton = 1").fetchone()[0]
        return {**state, "partition": partition, "epoch": epoch,
                "ready": state["after"] == current["sequence"] and state.get("experience_bootstrap") is None,
                "fingerprint": digest([state["generation"], current, epoch])}

    @staticmethod
    def check(db, snapshot):
        row = db.execute("SELECT state_json FROM recall_sync WHERE partition = ?", (snapshot["partition"],)).fetchone()
        epoch = db.execute("SELECT revision FROM recall_epoch WHERE singleton = 1").fetchone()[0]
        if row is None or json.loads(row[0])["generation"] != snapshot["generation"] or epoch != snapshot["epoch"]:
            raise TaskError("memory_cursor_stale", "memory search changed; start a fresh query")

    @staticmethod
    def filters(snapshot, *, context, start, end, at, subjects, retention, confidence):
        where, parameters = ["d.owner = ?"], [snapshot["partition"]]
        for operator, value in ((">=", start), ("<", end)):
            if value is not None:
                where.append(f"json_extract(d.metadata_json, '$.observed_at') {operator} ?")
                parameters.append(stamp(value))
        if subjects:
            marks = ','.join('?' for _ in subjects)
            where.append(f"(json_extract(d.metadata_json, '$.subject') IN ({marks}) OR EXISTS "
                         f"(SELECT 1 FROM json_each(d.metadata_json, '$.entities') WHERE value IN ({marks})))")
            parameters.extend((*subjects, *subjects))
        if retention:
            where.append(f"(d.producer != 'fact' OR json_extract(d.metadata_json, '$.retention') IN ({','.join('?' for _ in retention)}))")
            parameters.extend(retention)
        if confidence is not None:
            where.append("(d.producer != 'fact' OR json_extract(d.metadata_json, '$.confidence') >= ?)")
            parameters.append(confidence)
        where.append("(d.producer != 'fact' OR json_extract(d.metadata_json, '$.retention') != 'session' OR json_extract(d.metadata_json, '$.scope') = ?)")
        parameters.append(encode(context.scope))
        for field, operator in (("valid_from", "<="), ("valid_to", ">")):
            where.append(f"(d.producer != 'fact' OR json_extract(d.metadata_json, '$.{field}') IS NULL OR json_extract(d.metadata_json, '$.{field}') {operator} ?)")
            parameters.append(stamp(at))
        return " AND ".join(where), parameters

    def candidates(self, snapshot, expression, *, filters, offset, limit, vector_job=None):
        where, parameters = filters
        with closing(self.index._open()) as db, db:
            db.execute("BEGIN")
            self.check(db, snapshot)
            if vector_job is not None:
                from .recall_vectors import candidates
                rows = candidates(db, expression, where, parameters, vector_job, offset, limit + 1)
            elif expression:
                rows = db.execute("SELECT d.* FROM recall_lexical JOIN recall_documents d ON d.rowid = recall_lexical.rowid "
                    "WHERE recall_lexical MATCH ? AND " + where + " ORDER BY bm25(recall_lexical), d.id LIMIT ? OFFSET ?",
                    (expression, *parameters, limit + 1, offset)).fetchall()
            else:
                rows = db.execute("SELECT d.* FROM recall_documents d WHERE " + where + " ORDER BY d.id LIMIT ? OFFSET ?",
                                  (*parameters, limit + 1, offset)).fetchall()
        return rows[:limit], len(rows) > limit

    def candidates_for_ids(self, snapshot, identifiers):
        """Reload a previously ordered page without changing its order."""
        identifiers = tuple(identifiers)
        if not identifiers:
            return []
        if (len(identifiers) > self.candidate_items
                or any(type(identifier) is not str or not identifier for identifier in identifiers)):
            raise TaskError("memory_cursor_stale", "memory cursor contains an invalid candidate page")
        marks = ",".join("?" for _ in identifiers)
        with closing(self.index._open()) as db, db:
            db.execute("BEGIN")
            self.check(db, snapshot)
            rows = db.execute(
                "SELECT * FROM recall_documents WHERE owner = ? AND id IN (" + marks + ")",
                (snapshot["partition"], *identifiers),
            ).fetchall()
        by_id = {row["id"]: row for row in rows}
        if len(by_id) != len(set(identifiers)):
            raise TaskError("memory_cursor_stale", "memory cursor candidates are no longer available")
        return [by_id[identifier] for identifier in identifiers]

    def _source_permanent_reason(self, reference, *, now, allow_unmaterialized=False):
        """Return a permanent unavailability code only when the authoritative source row is gone/revoked/expired."""
        row = self.runtime.read_one(
            """SELECT state, expires_at FROM sources
               WHERE source_id = ? AND lineage_id = ? AND source_revision = ?""",
            (reference.source_id, reference.version.lineage_id, reference.version.revision),
        )
        if row is None:
            return None if allow_unmaterialized else "source_missing"
        state = str(row["state"] or "")
        if state == "revoked":
            return "source_revoked"
        if state == "expired":
            return "source_expired"
        if state != "active":
            return "source_inactive"
        if row["expires_at"] and decode_timestamp(row["expires_at"]) <= now:
            return "source_expired"
        return None

    def _is_forgotten(self, context, reference):
        return self.runtime.read_one(
            """SELECT 1 FROM memory_guards
               WHERE owner_key = ? AND evidence_key = ? AND reason = 'forgotten' LIMIT 1""",
            (owner_key(context), digest(reference)),
        ) is not None

    def permanent_unavailable_reason(self, context, candidate, *, now=None):
        """Deterministically verify permanent source loss against authoritative tables.

        Returns a stable reason string only when the backing source is permanently
        revoked/expired/forgotten or its authoritative primary row is physically gone.
        Returns ``None`` for active sources, permission/scope denials, locks, or
        any transient/ambiguous state so recoverable projections are never pruned.
        """
        producer = candidate["producer"] if "producer" in candidate.keys() else None
        identifier = candidate["object_id"] if "object_id" in candidate.keys() else None
        if not producer or not identifier:
            return None
        at = now or self.query.tasks.now()
        owner = owner_key(context)
        try:
            if producer == "human":
                row = self.runtime.read_one(
                    """SELECT i.batch_id, i.withdrawn, i.event_json, b.context_json
                       FROM conversation_inputs i
                       LEFT JOIN conversation_batches b ON b.batch_id = i.batch_id
                       WHERE i.event_key = ?""",
                    (identifier,),
                )
                if row is None:
                    return "input_missing"
                if row["withdrawn"]:
                    return "input_withdrawn"
                if row["context_json"] is None:
                    return "batch_missing"
                original_context = TaskContext.restore(json.loads(row["context_json"]))
                if original_context.scope.kind is not ScopeKind.PRIVATE or owner_key(original_context) != owner:
                    return None
                event = json.loads(row["event_json"])
                reference = codec.source(event["source"])
                if self._is_forgotten(context, reference):
                    return "source_forgotten"
                if not batch_current(self.runtime, row["batch_id"], original_context.scope):
                    return "conversation_reset"
                return self._source_permanent_reason(reference, now=at)

            if producer == "reply":
                row = self.runtime.read_one(
                    """SELECT h.batch_id, h.delivered_at, b.context_json, p.state AS part_state
                       FROM conversation_sent_history h
                       LEFT JOIN conversation_batches b ON b.batch_id = h.batch_id
                       LEFT JOIN conversation_parts p ON p.part_id = h.part_id
                       WHERE h.part_id = ?""",
                    (identifier,),
                )
                if row is None:
                    return "reply_missing"
                if row["context_json"] is None or row["part_state"] != "delivered":
                    return "reply_not_delivered"
                original_context = TaskContext.restore(json.loads(row["context_json"]))
                if original_context.scope.kind is not ScopeKind.PRIVATE or owner_key(original_context) != owner:
                    return None
                from .sent_sources import OWNER as SENT_OWNER
                reference = SourceRef("sent:" + identifier, SENT_OWNER, original_context.scope,
                                      VersionRef(identifier, 1), timestamp(row["delivered_at"]))
                if self._is_forgotten(context, reference):
                    return "source_forgotten"
                if not batch_current(self.runtime, row["batch_id"], original_context.scope):
                    return "conversation_reset"
                return self._source_permanent_reason(reference, now=at, allow_unmaterialized=True)

            if producer in ("native_human", "native_reply"):
                if not table_exists(self.runtime, "conversation_native_observations"):
                    return "native_observation_missing"
                row = self.runtime.read_one(
                    "SELECT * FROM conversation_native_observations WHERE observation_id = ?",
                    (identifier,),
                )
                if row is None:
                    return "native_observation_missing"
                if row["delivery_state"] not in ("input_observed", "send_returned"):
                    return "native_observation_inactive"
                reference = codec.source(json.loads(row["source_json"]))
                if self._is_forgotten(context, reference):
                    return "source_forgotten"
                if row["kind"] == "input":
                    from companion_v2.conversation.recalls import CONSUMER as RECALL_CONSUMER, MessageRecall
                    from companion_v2.storage.native_dedup import resolve_context_json
                    original = TaskContext.restore(json.loads(resolve_context_json(self.runtime, row["context_json"])))
                    marker = MessageRecall.from_scope(
                        original.scope, row["event_id"], original.actor.principal.native_account_id,
                    )
                    if self.runtime.read_one(
                        "SELECT 1 FROM inbox WHERE consumer = ? AND event_id IN (?, ?) LIMIT 1",
                        (RECALL_CONSUMER, marker.key, marker.legacy_key),
                    ) is not None:
                        return "message_withdrawn"
                return self._source_permanent_reason(reference, now=at)

            if producer == "fact":
                row = self.runtime.read_one(
                    "SELECT state, revision, record_json, source_json FROM memory_atoms WHERE atom_id = ? AND owner_key = ?",
                    (identifier, owner),
                )
                if row is None:
                    return "fact_missing"
                if row["state"] != "active":
                    return "fact_inactive"
                record = json.loads(row["record_json"])
                if record.get("forgotten"):
                    return "fact_forgotten"
                proposal = codec.proposal(record["proposal"])
                if proposal.valid_to and at >= proposal.valid_to:
                    return "fact_expired"
                src_reason = self._source_permanent_reason(codec.source(json.loads(row["source_json"])), now=at)
                if src_reason is not None:
                    return src_reason
                for evidence in proposal.evidence:
                    if self._is_forgotten(context, evidence.source):
                        return "source_forgotten"
                    ev_reason = self._source_permanent_reason(evidence.source, now=at)
                    if ev_reason is not None:
                        return ev_reason
                return None

            if producer == "experience":
                row = self.runtime.read_one(
                    """SELECT state, revision, document_json, source_json FROM memory_views
                       WHERE view_id = ? AND owner_key = ? AND kind = 'experience'""",
                    (identifier, owner),
                )
                if row is None:
                    return "experience_missing"
                if row["state"] != "active":
                    return "experience_inactive"
                src_reason = self._source_permanent_reason(codec.source(json.loads(row["source_json"])), now=at)
                if src_reason is not None:
                    return src_reason
                document = json.loads(row["document_json"])
                for statement in document.get("statements", ()):
                    for raw_ev in statement.get("evidence", ()):
                        ev = codec.evidence(raw_ev)
                        if self._is_forgotten(context, ev.source):
                            return "source_forgotten"
                        ev_reason = self._source_permanent_reason(ev.source, now=at)
                        if ev_reason is not None:
                            return ev_reason
                    for raw_atom in statement.get("atoms", ()):
                        atom_row = self.runtime.read_one(
                            "SELECT state, record_json FROM memory_atoms WHERE atom_id = ? AND owner_key = ?",
                            (raw_atom["atom_id"], owner),
                        )
                        if atom_row is None:
                            return "fact_missing"
                        if atom_row["state"] != "active":
                            return "fact_inactive"
                        if json.loads(atom_row["record_json"]).get("forgotten"):
                            return "fact_forgotten"
                return None
        except (sqlite3.Error, TaskError, KeyError, TypeError, ValueError):
            return None
        return None

    def classify_unavailable(self, context, candidate, error=None):
        """Return a permanent reason string if ``error`` + authoritative state prove permanent loss."""
        if error is not None:
            code = getattr(error, "code", None)
            if code in _TEMPORARY_UNAVAILABLE_CODES or code not in _PERMANENT_UNAVAILABLE_CODES:
                return None
        return self.permanent_unavailable_reason(context, candidate)

    def prune_unavailable(self, partition, candidates):
        """Safely remove deterministically sourceless projection rows inside one write transaction.

        Preserves ``recall_sync.state_json["unavailable"] = True`` and increments
        ``unavailable_pruned_count`` so search responses keep honest coverage-gap markers.
        """
        targets = []
        seen = set()
        for item in candidates:
            if isinstance(item, tuple) and len(item) == 2:
                doc_id, doc_hash = item
            else:
                doc_id, doc_hash = item["id"], item["hash"]
            pair = (doc_id, doc_hash)
            if pair not in seen:
                seen.add(pair)
                targets.append(pair)
        if not targets:
            return 0
        pruned = 0
        with closing(self.index._open()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            for doc_id, doc_hash in targets:
                found = db.execute(
                    "SELECT rowid FROM recall_documents WHERE owner = ? AND id = ? AND hash = ?",
                    (partition, doc_id, doc_hash),
                ).fetchone()
                if found is None:
                    continue
                rowid = found[0]
                db.execute("DELETE FROM recall_lexical WHERE rowid = ?", (rowid,))
                db.execute("DELETE FROM recall_vectors WHERE owner = ? AND id = ?", (partition, doc_id))
                deleted = db.execute("DELETE FROM recall_documents WHERE rowid = ?", (rowid,)).rowcount
                if deleted:
                    pruned += deleted
            if pruned:
                sync_row = db.execute(
                    "SELECT state_json FROM recall_sync WHERE partition = ?",
                    (partition,),
                ).fetchone()
                if sync_row is not None:
                    state = json.loads(sync_row[0])
                    state["unavailable"] = True
                    state["unavailable_pruned_count"] = int(state.get("unavailable_pruned_count") or 0) + pruned
                    db.execute(
                        "UPDATE recall_sync SET state_json = ? WHERE partition = ?",
                        (encode(state), partition),
                    )
                db.execute("UPDATE recall_epoch SET revision = revision + 1 WHERE singleton = 1")
        return pruned

    def _owner_partitions(self, db, context, *, namespace="personal", kinds=_RECALL_KINDS):
        owner = owner_key(context)
        partitions = [digest([owner, namespace, kind, "incremental-recall.v1"]) for kind in kinds]
        extra = db.execute(
            "SELECT partition FROM partition_owners WHERE owner = ?",
            (owner,),
        ).fetchall()
        for row in extra:
            if row[0] not in partitions:
                partitions.append(row[0])
        return tuple(partitions)

    def _inspect_owner_partitions(self, context, *, namespace="personal", kinds=_RECALL_KINDS, max_scan=50000):
        self.query.access.check(context)
        at = self.query.tasks.now()
        with closing(self.index._open()) as db:
            partitions = self._owner_partitions(db, context, namespace=namespace, kinds=kinds)
            if not partitions:
                return {
                    "unavailable_source_docs": 0,
                    "unavailable_pruned_count": 0,
                    "total_documents": 0,
                    "partitions_with_unavailable": 0,
                    "truncated": False,
                    "by_producer": {},
                    "by_reason": {},
                    "preview_token": digest(["recall-prune-preview.v1", owner_key(context),
                                             self.query.access.access.revision, ()]),
                    "preview_only": True,
                }, {}
            marks = ",".join("?" for _ in partitions)
            sync_rows = db.execute(
                f"SELECT partition, state_json FROM recall_sync WHERE partition IN ({marks})",
                partitions,
            ).fetchall()
            previously_pruned = 0
            partitions_with_unavailable = 0
            for srow in sync_rows:
                state = json.loads(srow["state_json"])
                if state.get("unavailable"):
                    partitions_with_unavailable += 1
                previously_pruned += int(state.get("unavailable_pruned_count") or 0)
            total_documents = int(db.execute(
                f"SELECT COUNT(*) FROM recall_documents WHERE owner IN ({marks})",
                partitions,
            ).fetchone()[0])
            doc_rows = db.execute(
                f"""SELECT owner, id, producer, object_id, revision, hash
                    FROM recall_documents WHERE owner IN ({marks})
                    ORDER BY owner, id LIMIT ?""",
                (*partitions, max_scan + 1),
            ).fetchall()
        truncated = len(doc_rows) > max_scan
        doc_rows = doc_rows[:max_scan]
        dead_by_partition = {}
        by_producer = Counter()
        by_reason = Counter()
        fingerprint_items = []
        with self.runtime.read_snapshot():
            # Projections can share one authoritative object across partitions. Keep
            # even None local to this snapshot; pruning must recheck the preview.
            reasons = {}
            for row in doc_rows:
                key = (row["producer"], row["object_id"])
                if key not in reasons:
                    reasons[key] = self.permanent_unavailable_reason(context, row, now=at)
                reason = reasons[key]
                if reason is None:
                    continue
                partition = row["owner"]
                pair = (row["id"], row["hash"])
                dead_by_partition.setdefault(partition, []).append(pair)
                by_producer[row["producer"]] += 1
                by_reason[reason] += 1
                fingerprint_items.append((partition, row["id"], row["hash"]))
        preview_token = digest([
            "recall-prune-preview.v1",
            owner_key(context),
            self.query.access.access.revision,
            fingerprint_items,
        ])
        summary = {
            "unavailable_source_docs": len(fingerprint_items),
            "unavailable_pruned_count": previously_pruned,
            "total_documents": total_documents,
            "partitions_with_unavailable": partitions_with_unavailable,
            "truncated": truncated,
            "by_producer": dict(by_producer),
            "by_reason": dict(by_reason),
            "preview_token": preview_token,
            "preview_only": True,
        }
        return summary, dead_by_partition

    def inspect_unavailable(self, context, *, namespace="personal", kinds=_RECALL_KINDS, max_scan=50000):
        """Read-only diagnostic preview of permanently sourceless recall projection docs."""
        summary, _ = self._inspect_owner_partitions(
            context, namespace=namespace, kinds=kinds, max_scan=max_scan,
        )
        return summary

    def prune_unavailable_for_context(
        self,
        context,
        *,
        expected_preview_token,
        namespace="personal",
        kinds=_RECALL_KINDS,
        max_scan=50000,
    ):
        """Prune previewed permanently sourceless docs after checking the preview token."""
        summary, dead_by_partition = self._inspect_owner_partitions(
            context, namespace=namespace, kinds=kinds, max_scan=max_scan,
        )
        if expected_preview_token != summary["preview_token"]:
            raise TaskError(
                "memory_recall_prune_stale",
                "refresh the recall-index cleanup preview before confirming",
            )
        total_pruned = 0
        partitions_updated = 0
        for partition, pairs in dead_by_partition.items():
            pruned = self.prune_unavailable(partition, pairs)
            if pruned:
                total_pruned += pruned
                partitions_updated += 1
        return {
            "pruned_count": total_pruned,
            "unavailable_source_docs": max(0, summary["unavailable_source_docs"] - total_pruned),
            "unavailable_pruned_count": summary["unavailable_pruned_count"] + total_pruned,
            "partitions_updated": partitions_updated,
            "partitions_with_unavailable": max(summary["partitions_with_unavailable"], partitions_updated),
            "by_producer": summary["by_producer"],
            "by_reason": summary["by_reason"],
            "unavailable": bool(summary["partitions_with_unavailable"] or total_pruned > 0),
        }
