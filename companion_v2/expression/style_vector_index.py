"""In-memory semantic vector recall index for adopted expression style rules.

Clean-room pure domain module (zero host / AstrBot imports, zero hardcoded NLP
wordlists). Reuses the shared ``EmbeddingGateway`` and its process-wide
``shared_query_embedding_cache`` so turns that already embedded the recent
utterance incur zero extra embedding API calls.

Retrieval semantics:
1. Each adopted expression rule is indexed by its ``situation + pattern``
   (falling back to ``proposal`` when no concrete form is stored).
2. A normalized float32 matrix is maintained per owner and atomically rebuilt
   whenever the sorted rule-content version fingerprint or embedding model
   binding changes.
3. At query time, cosine similarity is computed against the unit query vector.
   **Fail-Empty** is strictly enforced: any rule below ``min_similarity``
   (default ``0.52``) is discarded; if no rule clears the threshold, an empty
   tuple is returned instead of forcing irrelevant style rules into the turn.
4. Surviving candidates are re-scored by ``cosine * rotation_factor`` (damping
   recently over-injected rules smoothly via ``style_rotation``) and returned
   as Top-K (default 6) for optional Laya selection and final Top-2 injection.
"""

from __future__ import annotations

from collections import OrderedDict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
import asyncio
import base64
import json
import math
import os
from pathlib import Path
import struct
import tempfile
import threading
import time
from typing import Any

try:
    import numpy as _np
except Exception:  # pragma: no cover - pure-Python fallback
    _np = None

from companion_v2.execution.models import digest
from companion_v2.expression import style_rotation
from companion_v2.model_gateway.embedding import unit as normalize_unit_vector


DEFAULT_STYLE_MIN_SIMILARITY = 0.52
DEFAULT_STYLE_TOP_K = 6
DEFAULT_STYLE_FINAL_LIMIT = 2
DEFAULT_STYLE_MMR_LAMBDA = 0.72
DEFAULT_CENTROID_SMOOTHING_WEIGHT = 0.125
DEFAULT_INTENT_BLEND_WEIGHT = 0.65
STYLE_PREFER_MULTIPLIER = 1.18
STYLE_AVOID_MULTIPLIER = 0.55
MAX_INDEXED_OWNERS = 128
MAX_RULE_INDEX_CHARS = 600
EMBED_BATCH_SIZE = 64
MIN_ROTATION_FACTOR = 0.15
STYLE_VECTOR_PERSIST_PREFIX = "expression.style_vector_index.v1:"
DRIFT_PROBE_COUNT = 3
DRIFT_MIN_COSINE = 0.999
DRIFT_CONFIRM_STREAK = 3
POISON_FAILURE_THRESHOLD = 3
POISON_TTL_SECONDS = 86400.0


@dataclass(frozen=True)
class StyleRuleDescriptor:
    """Normalized text representation of one adopted expression rule."""

    signal_id: str
    run_id: str
    index_text: str
    scope_key: str = ""


@dataclass(frozen=True)
class StyleVectorMatch:
    """One semantically recalled expression rule candidate."""

    signal_id: str
    run_id: str
    similarity: float
    rotation_factor: float
    combined_score: float


@dataclass(frozen=True)
class _OwnerVectorBucket:
    fingerprint: str
    binding: str
    signal_ids: tuple[str, ...]
    run_ids: tuple[str, ...]
    dimension: int
    matrix: Any  # numpy.ndarray[float32] | tuple[tuple[float, ...], ...]
    probe_texts: tuple[str, ...] = ()
    probe_vectors: tuple[tuple[float, ...], ...] = ()
    cluster_ids: tuple[int, ...] = ()
    centroids: Any = ()  # numpy.ndarray[float32] | tuple[tuple[float, ...], ...]


def _encode_float32_matrix(matrix: Any, rows: int, dim: int) -> str:
    """Serialize a normalized float32 matrix into a compact base64 little-endian blob."""
    if _np is not None and isinstance(matrix, _np.ndarray):
        arr = _np.asarray(matrix, dtype="<f4")
        raw = arr.tobytes()
    else:
        flat: list[float] = []
        for row in matrix:
            flat.extend(float(x) for x in row)
        raw = struct.pack(f"<{rows * dim}f", *flat)
    return base64.b64encode(raw).decode("ascii")


def _decode_float32_matrix(blob: str, rows: int, dim: int):
    """Restore a float32 matrix from a base64 little-endian blob."""
    raw = base64.b64decode(blob.encode("ascii"), validate=True)
    expected = rows * dim * 4
    if len(raw) != expected:
        raise ValueError("corrupted float32 vector blob length")
    if _np is not None:
        return _np.frombuffer(raw, dtype="<f4").astype(_np.float32, copy=True).reshape((rows, dim))
    flat = struct.unpack(f"<{rows * dim}f", raw)
    return tuple(tuple(flat[i * dim : (i + 1) * dim]) for i in range(rows))


def rule_index_text(
    *,
    form: Mapping[str, Any] | None = None,
    proposal: str = "",
    applicability: Mapping[str, Any] | None = None,
) -> str:
    """Build canonical ``situation + pattern`` text used to embed an expression rule."""
    parts: list[str] = []
    if isinstance(form, Mapping):
        situation = " ".join(str(form.get("situation") or "").split())
        pattern = " ".join(str(form.get("pattern") or "").split())
        if situation:
            parts.append(f"situation: {situation}")
        if pattern:
            parts.append(f"pattern: {pattern}")
    if not parts:
        cleaned_proposal = " ".join(str(proposal or "").split())
        if cleaned_proposal:
            parts.append(cleaned_proposal)
    if isinstance(applicability, Mapping):
        intent = str(applicability.get("intent") or "").strip()
        if intent and intent != "any":
            parts.append(f"intent: {intent}")
    joined = " | ".join(parts).strip()
    return joined[:MAX_RULE_INDEX_CHARS]


def build_query_text(current_text: str, recent_turns: Sequence[str] = (), *, max_chars: int = 480) -> str:
    """Build a bounded semantic query string from current text plus up to 2 recent turns."""
    pieces: list[str] = []
    for turn in tuple(recent_turns or ())[-2:]:
        cleaned = " ".join(str(turn or "").split())
        if cleaned:
            pieces.append(cleaned)
    cleaned_current = " ".join(str(current_text or "").split())
    if cleaned_current:
        if not pieces or pieces[-1] != cleaned_current:
            pieces.append(cleaned_current)
    joined = "\n".join(pieces).strip()
    return joined[-max_chars:] if len(joined) > max_chars else joined


def build_intent_aware_query_text(
    current_text: str,
    *,
    expression_intent: Any = None,
    recent_turns: Sequence[str] = (),
    max_chars: int = 560,
) -> str:
    """Compose an expression-intent-steered semantic query string (zero extra LLM calls)."""
    intent_text = ""
    if expression_intent is not None:
        to_query = getattr(expression_intent, "to_query_text", None)
        if callable(to_query):
            intent_text = str(to_query() or "").strip()
        elif isinstance(expression_intent, Mapping):
            parts = [
                f"{k}: {v}"
                for k, v in expression_intent.items()
                if k in ("reply_act", "tone", "scene", "focus", "intent_key") and str(v or "").strip()
            ]
            intent_text = " | ".join(parts)
        elif isinstance(expression_intent, str):
            intent_text = expression_intent.strip()
    utterance = build_query_text(current_text, recent_turns, max_chars=max(120, max_chars - 160))
    if not intent_text:
        return utterance
    if not utterance:
        return intent_text[:max_chars]
    combined = f"{intent_text}\n{utterance}"
    return combined[:max_chars]


def blend_intent_query_vectors(
    utterance_vector: Sequence[float] | None,
    intent_vector: Sequence[float] | None,
    *,
    intent_weight: float = DEFAULT_INTENT_BLEND_WEIGHT,
) -> tuple[float, ...] | None:
    """L2-normalized convex blend of utterance and structured expression_intent vectors."""
    if utterance_vector is None and intent_vector is None:
        return None
    if intent_vector is None:
        return _coerce_unit_vector(utterance_vector)  # type: ignore[arg-type]
    if utterance_vector is None:
        return _coerce_unit_vector(intent_vector)
    u = _coerce_unit_vector(utterance_vector)
    i = _coerce_unit_vector(intent_vector)
    if len(u) != len(i):
        return i
    w = min(1.0, max(0.0, float(intent_weight)))
    blended = [(1.0 - w) * a + w * b for a, b in zip(u, i)]
    return normalize_unit_vector(blended)


def _compute_spherical_centroids(matrix: Any, rows: int, dim: int) -> tuple[tuple[int, ...], Any]:
    """Deterministic lightweight spherical micro-clustering for centroid smoothing.

    Uses evenly-spaced initial seeds + 3 cosine-assignment refinement iterations
    in O(N * K * D) (< 1 ms for typical adopted rule pools of <= 512 rules).
    """
    if rows <= 0 or dim <= 0:
        return (), ()
    k = min(8, max(1, rows // 4)) if rows >= 4 else 1

    if _np is not None and isinstance(matrix, _np.ndarray):
        mat = _np.asarray(matrix, dtype=_np.float32)
        if k == 1:
            mean = mat.mean(axis=0)
            norm = float(_np.linalg.norm(mean))
            centroid = (mean / norm) if norm > 1e-8 else mat[0]
            return tuple([0] * rows), centroid.reshape((1, dim)).astype(_np.float32)
        seed_indices = [min(rows - 1, (idx * rows) // k) for idx in range(k)]
        centroids = mat[seed_indices].copy()
        assignments = _np.zeros(rows, dtype=_np.int32)
        for _ in range(3):
            sims = mat @ centroids.T
            assignments = _np.argmax(sims, axis=1)
            for c_idx in range(k):
                members = mat[assignments == c_idx]
                if len(members) > 0:
                    mean = members.mean(axis=0)
                    norm = float(_np.linalg.norm(mean))
                    if norm > 1e-8:
                        centroids[c_idx] = mean / norm
        return tuple(int(c) for c in assignments.tolist()), centroids.astype(_np.float32)

    # Pure-Python fallback
    vecs = tuple(tuple(float(x) for x in row) for row in matrix)
    if k == 1:
        acc = [sum(vec[d] for vec in vecs) / rows for d in range(dim)]
        try:
            centroid = normalize_unit_vector(acc)
        except ValueError:
            centroid = vecs[0]
        return tuple([0] * rows), (centroid,)
    seed_indices = [min(rows - 1, (idx * rows) // k) for idx in range(k)]
    centroids_list = [vecs[idx] for idx in seed_indices]
    assign_list = [0] * rows
    for _ in range(3):
        for r_idx, vec in enumerate(vecs):
            best_c = 0
            best_s = -2.0
            for c_idx, c_vec in enumerate(centroids_list):
                s = sum(a * b for a, b in zip(vec, c_vec))
                if s > best_s:
                    best_s = s
                    best_c = c_idx
            assign_list[r_idx] = best_c
        for c_idx in range(k):
            group = [vecs[r_idx] for r_idx, cid in enumerate(assign_list) if cid == c_idx]
            if group:
                acc = [sum(v[d] for v in group) / len(group) for d in range(dim)]
                try:
                    centroids_list[c_idx] = normalize_unit_vector(acc)
                except ValueError:
                    pass
    return tuple(assign_list), tuple(centroids_list)


def rules_version_fingerprint(
    rules: Sequence[StyleRuleDescriptor],
    *,
    binding: str = "",
) -> str:
    """Deterministic fingerprint over sorted adopted rule contents and model binding."""
    canonical = sorted(
        (rule.signal_id, rule.run_id, rule.index_text)
        for rule in rules
        if rule.signal_id and rule.index_text
    )
    return digest(["style-vector-index.v1", str(binding or ""), canonical])


def rotation_penalty_factor(
    usage_entry: tuple[int, Any] | None,
    *,
    at,
    decay_hours: int | None = None,
) -> float:
    """Convert ``style_rotation`` usage into a smooth multiplicative factor in ``[0.15, 1.0]``."""
    if usage_entry is None:
        return 1.0
    injections, last = usage_entry
    if last is None or injections <= 0:
        return 1.0
    hours = decay_hours if type(decay_hours) is int and decay_hours >= 1 else style_rotation.DEFAULT_RECOVERY_HOURS
    weight = style_rotation.effective_weight((injections, last), at=at, decay_hours=hours)
    # Used rules in style_rotation have effective_weight in (0, 1.0]; unused is UNUSED_WEIGHT (5.0).
    normalized = min(1.0, max(0.0, float(weight)))
    return max(MIN_ROTATION_FACTOR, min(1.0, normalized))


def _coerce_unit_vector(raw: Sequence[float]) -> tuple[float, ...]:
    if _np is not None and isinstance(raw, _np.ndarray):
        values = [float(x) for x in raw.tolist()]
        return normalize_unit_vector(values)
    return normalize_unit_vector(tuple(float(x) for x in raw))


def _build_matrix(unit_vectors: Sequence[tuple[float, ...]]):
    if _np is not None:
        return _np.asarray(unit_vectors, dtype=_np.float32)
    return tuple(unit_vectors)


class StyleVectorIndex:
    """Thread-safe per-owner semantic vector index for adopted expression rules."""

    def __init__(self, *, max_owners: int = MAX_INDEXED_OWNERS) -> None:
        self._max_owners = max(1, int(max_owners))
        self._lock = threading.RLock()
        self._buckets: OrderedDict[str, _OwnerVectorBucket] = OrderedDict()
        self._drift_streaks: dict[str, int] = {}
        # Maps (owner_key, signal_id) -> (consecutive_failures, quarantined_until_ts)
        self._poison: dict[tuple[str, str], tuple[int, float]] = {}
        self._warming: set[str] = set()
        self._global_generation: int = 0
        self._owner_generations: dict[str, int] = {}

    def generation_for(self, owner_key: str) -> tuple[int, int]:
        """Return the current ``(global, owner)`` invalidation generation pair."""
        key = str(owner_key)
        with self._lock:
            return (self._global_generation, self._owner_generations.get(key, 0))

    def _is_generation_current(
        self,
        owner_key: str,
        *,
        expected_generation: tuple[int, int] | None = None,
        commit_guard: Any = None,
    ) -> bool:
        key = str(owner_key)
        if expected_generation is not None:
            current = (self._global_generation, self._owner_generations.get(key, 0))
            if current != expected_generation:
                return False
        if callable(commit_guard):
            try:
                if not commit_guard():
                    return False
            except Exception:
                return False
        return True

    def _commit_bucket(
        self,
        owner_key: str,
        bucket: _OwnerVectorBucket,
        *,
        expected_generation: tuple[int, int] | None = None,
        commit_guard: Any = None,
    ) -> bool:
        key = str(owner_key)
        with self._lock:
            if not self._is_generation_current(
                key,
                expected_generation=expected_generation,
                commit_guard=commit_guard,
            ):
                return False
            self._buckets[key] = bucket
            self._buckets.move_to_end(key)
            self._drift_streaks.pop(key, None)
            while len(self._buckets) > self._max_owners:
                self._buckets.popitem(last=False)
        return True

    def mark_warming(self, owner_key: str) -> None:
        """Mark an owner's vector index as currently building in the background."""
        with self._lock:
            self._warming.add(str(owner_key))

    def unmark_warming(self, owner_key: str) -> None:
        """Clear the background-warming marker for an owner."""
        with self._lock:
            self._warming.discard(str(owner_key))

    def is_warming(self, owner_key: str) -> bool:
        """Return True while an owner's vector index is actively warming up."""
        with self._lock:
            return str(owner_key) in self._warming

    def invalidate(self, owner_key: str | None = None) -> None:
        """Invalidate one owner's cached matrix or clear all owners."""
        with self._lock:
            if owner_key is None:
                self._global_generation += 1
                self._buckets.clear()
                self._drift_streaks.clear()
                self._warming.clear()
            else:
                key = str(owner_key)
                self._owner_generations[key] = self._owner_generations.get(key, 0) + 1
                self._buckets.pop(key, None)
                self._drift_streaks.pop(key, None)
                self._warming.discard(key)

    def record_embed_failure(self, owner_key: str, signal_id: str, *, now: float | None = None) -> bool:
        """Record an embedding failure for one rule; returns True once quarantined for 24h."""
        ts = float(now) if now is not None else time.time()
        key = (str(owner_key), str(signal_id))
        with self._lock:
            fails, until = self._poison.get(key, (0, 0.0))
            if until > 0.0 and ts >= until:
                fails = 0
                until = 0.0
            fails += 1
            if fails >= POISON_FAILURE_THRESHOLD:
                until = ts + POISON_TTL_SECONDS
            self._poison[key] = (fails, until)
            return until > ts

    def is_poison_quarantined(self, owner_key: str, signal_id: str, *, now: float | None = None) -> bool:
        """Return True while a repeatedly failing rule is isolated for its 24h quarantine window."""
        ts = float(now) if now is not None else time.time()
        key = (str(owner_key), str(signal_id))
        with self._lock:
            entry = self._poison.get(key)
            if entry is None:
                return False
            _fails, until = entry
            if until <= 0.0:
                return False
            if ts >= until:
                self._poison.pop(key, None)
                return False
            return True

    def clear_poison_state(self, owner_key: str, signal_id: str | None = None) -> None:
        """Clear poison tracking for one rule or all rules under an owner."""
        owner = str(owner_key)
        with self._lock:
            if signal_id is None:
                for key in [k for k in self._poison if k[0] == owner]:
                    self._poison.pop(key, None)
            else:
                self._poison.pop((owner, str(signal_id)), None)

    def probe_texts_for(self, owner_key: str) -> tuple[str, ...]:
        """Return up to 3 canonical probe texts stored for drift checks."""
        with self._lock:
            bucket = self._buckets.get(str(owner_key))
            return bucket.probe_texts if bucket is not None else ()

    def check_embedding_drift(
        self,
        owner_key: str,
        live_probe_vectors: Sequence[Sequence[float]],
        *,
        min_cosine: float = DRIFT_MIN_COSINE,
        confirm_streak: int = DRIFT_CONFIRM_STREAK,
    ) -> dict[str, Any]:
        """3-probe drift guard: confirms embedding model drift only after 3 consecutive checks."""
        key = str(owner_key)
        with self._lock:
            bucket = self._buckets.get(key)
            if bucket is None or not bucket.probe_vectors:
                return {"checked": False, "drifted": False, "confirmed": False, "streak": 0, "min_cosine": 1.0}
            stored = bucket.probe_vectors
            if len(live_probe_vectors) < len(stored):
                return {"checked": False, "drifted": False, "confirmed": False, "streak": self._drift_streaks.get(key, 0), "min_cosine": 1.0}
            cosines: list[float] = []
            for s_vec, raw_live in zip(stored, live_probe_vectors):
                try:
                    l_vec = _coerce_unit_vector(raw_live)
                except (TypeError, ValueError):
                    cosines.append(0.0)
                    continue
                if len(l_vec) != len(s_vec):
                    cosines.append(0.0)
                    continue
                cosines.append(float(sum(a * b for a, b in zip(s_vec, l_vec))))
            lowest = min(cosines) if cosines else 1.0
            drifted = lowest < float(min_cosine)
            if drifted:
                streak = self._drift_streaks.get(key, 0) + 1
                self._drift_streaks[key] = streak
                confirmed = streak >= max(1, int(confirm_streak))
                if confirmed:
                    # Confirmed drift triggers atomic invalidation so next ensure_indexed rebuilds.
                    self._buckets.pop(key, None)
                    self._drift_streaks.pop(key, None)
                return {
                    "checked": True,
                    "drifted": True,
                    "confirmed": confirmed,
                    "streak": streak,
                    "min_cosine": round(lowest, 6),
                }
            self._drift_streaks[key] = 0
            return {
                "checked": True,
                "drifted": False,
                "confirmed": False,
                "streak": 0,
                "min_cosine": round(lowest, 6),
            }

    def serialize_owner(self, owner_key: str) -> dict[str, Any] | None:
        """Serialize one owner's float32 matrix + 3-probe anchors into a JSON-safe payload."""
        with self._lock:
            bucket = self._buckets.get(str(owner_key))
            if bucket is None:
                return None
            rows = len(bucket.signal_ids)
            return {
                "schema": "style-vector-index.v1",
                "owner_key": str(owner_key),
                "fingerprint": bucket.fingerprint,
                "binding": bucket.binding,
                "dimension": bucket.dimension,
                "signal_ids": list(bucket.signal_ids),
                "run_ids": list(bucket.run_ids),
                "matrix_f32_b64": _encode_float32_matrix(bucket.matrix, rows, bucket.dimension),
                "probe_texts": list(bucket.probe_texts),
                "probe_vectors": [list(vec) for vec in bucket.probe_vectors],
            }

    def deserialize_owner(
        self,
        owner_key: str,
        payload: Mapping[str, Any],
        *,
        expected_fingerprint: str | None = None,
        expected_binding: str | None = None,
        expected_generation: tuple[int, int] | None = None,
        commit_guard: Any = None,
    ) -> bool:
        """Restore one owner's float32 matrix atomically if schema/binding/fingerprint match."""
        if not isinstance(payload, Mapping) or payload.get("schema") != "style-vector-index.v1":
            return False
        fp = str(payload.get("fingerprint") or "")
        binding = str(payload.get("binding") or "")
        if expected_fingerprint is not None and fp != expected_fingerprint:
            return False
        if expected_binding is not None and binding != expected_binding:
            return False
        signal_ids = tuple(str(x) for x in (payload.get("signal_ids") or ()) if str(x))
        run_ids = tuple(str(x) for x in (payload.get("run_ids") or ()))
        dim = int(payload.get("dimension") or 0)
        blob = payload.get("matrix_f32_b64")
        if not signal_ids or len(run_ids) != len(signal_ids) or dim <= 0 or not isinstance(blob, str):
            return False
        try:
            matrix = _decode_float32_matrix(blob, len(signal_ids), dim)
        except Exception:
            return False
        raw_probe_texts = tuple(str(t) for t in (payload.get("probe_texts") or ())[:DRIFT_PROBE_COUNT])
        raw_probe_vecs = []
        for vec in (payload.get("probe_vectors") or ())[:DRIFT_PROBE_COUNT]:
            try:
                coerced = _coerce_unit_vector(vec)
                if len(coerced) == dim:
                    raw_probe_vecs.append(coerced)
            except Exception:
                pass
        probe_count = min(len(raw_probe_texts), len(raw_probe_vecs))
        cluster_ids, centroids = _compute_spherical_centroids(matrix, len(signal_ids), dim)
        bucket = _OwnerVectorBucket(
            fingerprint=fp,
            binding=binding,
            signal_ids=signal_ids,
            run_ids=run_ids,
            dimension=dim,
            matrix=matrix,
            probe_texts=raw_probe_texts[:probe_count],
            probe_vectors=tuple(raw_probe_vecs[:probe_count]),
            cluster_ids=cluster_ids,
            centroids=centroids,
        )
        return self._commit_bucket(
            owner_key,
            bucket,
            expected_generation=expected_generation,
            commit_guard=commit_guard,
        )

    def save_to_file(self, path: str | Path, owner_key: str) -> bool:
        """Atomically persist one owner's float32 vector index to disk via temp+replace."""
        payload = self.serialize_owner(owner_key)
        if payload is None:
            return False
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        encoded = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        fd, tmp_name = tempfile.mkstemp(prefix=".stylevec-", suffix=".tmp", dir=str(target.parent))
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(encoded)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(tmp_name, target)
            return True
        except Exception:
            try:
                os.unlink(tmp_name)
            except OSError:
                pass
            return False

    def load_from_file(
        self,
        path: str | Path,
        owner_key: str,
        *,
        expected_fingerprint: str | None = None,
        expected_binding: str | None = None,
    ) -> bool:
        """Load one owner's persisted float32 vector index from disk if valid."""
        target = Path(path)
        if not target.is_file():
            return False
        try:
            payload = json.loads(target.read_text(encoding="utf-8"))
        except Exception:
            return False
        return self.deserialize_owner(
            owner_key,
            payload,
            expected_fingerprint=expected_fingerprint,
            expected_binding=expected_binding,
        )

    def save_to_runtime(
        self,
        runtime: Any,
        owner_key: str,
        *,
        expected_generation: tuple[int, int] | None = None,
        commit_guard: Any = None,
    ) -> bool:
        """Persist one owner's float32 vector index into SQLite ``runtime_metadata``."""
        if runtime is None:
            return False
        with self._lock:
            if not self._is_generation_current(
                owner_key,
                expected_generation=expected_generation,
                commit_guard=commit_guard,
            ):
                return False
            payload = self.serialize_owner(owner_key)
        if payload is None:
            return False
        meta_key = STYLE_VECTOR_PERSIST_PREFIX + digest(str(owner_key))
        raw = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
        with runtime.transaction() as connection:
            with self._lock:
                if not self._is_generation_current(
                    owner_key,
                    expected_generation=expected_generation,
                    commit_guard=commit_guard,
                ):
                    return False
            connection.execute(
                """INSERT INTO runtime_metadata(key, value) VALUES (?, ?)
                   ON CONFLICT(key) DO UPDATE SET value = excluded.value""",
                (meta_key, raw),
            )
        return True

    def load_from_runtime(
        self,
        runtime: Any,
        owner_key: str,
        *,
        expected_fingerprint: str | None = None,
        expected_binding: str | None = None,
        expected_generation: tuple[int, int] | None = None,
        commit_guard: Any = None,
    ) -> bool:
        """Load one owner's persisted float32 vector index from SQLite ``runtime_metadata``."""
        if runtime is None:
            return False
        meta_key = STYLE_VECTOR_PERSIST_PREFIX + digest(str(owner_key))
        try:
            row = runtime.read_one("SELECT value FROM runtime_metadata WHERE key = ?", (meta_key,))
        except Exception:
            return False
        if row is None:
            return False
        try:
            payload = json.loads(row["value"])
        except Exception:
            return False
        return self.deserialize_owner(
            owner_key,
            payload,
            expected_fingerprint=expected_fingerprint,
            expected_binding=expected_binding,
            expected_generation=expected_generation,
            commit_guard=commit_guard,
        )

    def has_index(self, owner_key: str, *, expected_fingerprint: str | None = None) -> bool:
        with self._lock:
            bucket = self._buckets.get(str(owner_key))
            if bucket is None:
                return False
            if expected_fingerprint is not None and bucket.fingerprint != expected_fingerprint:
                return False
            return True

    def fingerprint_for(self, owner_key: str) -> str | None:
        with self._lock:
            bucket = self._buckets.get(str(owner_key))
            return bucket.fingerprint if bucket is not None else None

    def put_vectors(
        self,
        owner_key: str,
        rules: Sequence[StyleRuleDescriptor],
        vectors: Sequence[Sequence[float]],
        *,
        binding: str = "",
        expected_generation: tuple[int, int] | None = None,
        commit_guard: Any = None,
    ) -> str:
        """Atomically store precomputed normalized rule vectors for ``owner_key``."""
        filtered = [rule for rule in rules if rule.signal_id and rule.index_text]
        if len(filtered) != len(vectors):
            raise ValueError("rules and vectors length mismatch")
        fp = rules_version_fingerprint(filtered, binding=binding)
        if not filtered:
            if expected_generation is None and commit_guard is None:
                self.invalidate(owner_key)
            else:
                with self._lock:
                    if self._is_generation_current(
                        owner_key,
                        expected_generation=expected_generation,
                        commit_guard=commit_guard,
                    ):
                        key = str(owner_key)
                        self._buckets.pop(key, None)
                        self._drift_streaks.pop(key, None)
            return fp
        unit_vecs = [_coerce_unit_vector(vec) for vec in vectors]
        dim = len(unit_vecs[0])
        if any(len(vec) != dim for vec in unit_vecs):
            raise ValueError("inconsistent style rule embedding dimensions")
        probe_indices: list[int] = []
        if len(filtered) <= DRIFT_PROBE_COUNT:
            probe_indices = list(range(len(filtered)))
        else:
            step = max(1, (len(filtered) - 1) // (DRIFT_PROBE_COUNT - 1))
            probe_indices = [min(len(filtered) - 1, idx * step) for idx in range(DRIFT_PROBE_COUNT)]
        built_matrix = _build_matrix(unit_vecs)
        cluster_ids, centroids = _compute_spherical_centroids(built_matrix, len(filtered), dim)
        bucket = _OwnerVectorBucket(
            fingerprint=fp,
            binding=str(binding or ""),
            signal_ids=tuple(rule.signal_id for rule in filtered),
            run_ids=tuple(rule.run_id for rule in filtered),
            dimension=dim,
            matrix=built_matrix,
            probe_texts=tuple(filtered[idx].index_text for idx in probe_indices),
            probe_vectors=tuple(unit_vecs[idx] for idx in probe_indices),
            cluster_ids=cluster_ids,
            centroids=centroids,
        )
        self._commit_bucket(
            owner_key,
            bucket,
            expected_generation=expected_generation,
            commit_guard=commit_guard,
        )
        return fp

    def try_load_cached(
        self,
        owner_key: str,
        rules: Sequence[StyleRuleDescriptor],
        *,
        gateway: Any,
        provider_id: str = "",
        runtime: Any = None,
        now: float | None = None,
        expected_generation: tuple[int, int] | None = None,
        commit_guard: Any = None,
    ) -> bool:
        """Check in-memory cache or persisted SQLite index without network embedding calls."""
        if gateway is None:
            return False
        with self._lock:
            if not self._is_generation_current(
                owner_key,
                expected_generation=expected_generation,
                commit_guard=commit_guard,
            ):
                return False
        filtered = [
            rule for rule in rules
            if rule.signal_id and rule.index_text
            and not self.is_poison_quarantined(owner_key, rule.signal_id, now=now)
        ]
        if not filtered:
            if expected_generation is None and commit_guard is None:
                self.invalidate(owner_key)
            else:
                with self._lock:
                    if self._is_generation_current(
                        owner_key,
                        expected_generation=expected_generation,
                        commit_guard=commit_guard,
                    ):
                        key = str(owner_key)
                        self._buckets.pop(key, None)
                        self._drift_streaks.pop(key, None)
            return False
        try:
            binding = str(gateway.port.binding(provider_id, "embedding") or "")
        except Exception:
            return False
        fp = rules_version_fingerprint(filtered, binding=binding)
        with self._lock:
            if not self._is_generation_current(
                owner_key,
                expected_generation=expected_generation,
                commit_guard=commit_guard,
            ):
                return False
            bucket = self._buckets.get(str(owner_key))
            if bucket is not None and bucket.fingerprint == fp:
                return True
        if runtime is not None and self.load_from_runtime(
            runtime,
            owner_key,
            expected_fingerprint=fp,
            expected_binding=binding,
            expected_generation=expected_generation,
            commit_guard=commit_guard,
        ):
            return True
        return False

    async def ensure_indexed(
        self,
        owner_key: str,
        rules: Sequence[StyleRuleDescriptor],
        *,
        gateway: Any,
        provider_id: str = "",
        runtime: Any = None,
        now: float | None = None,
        expected_generation: tuple[int, int] | None = None,
        commit_guard: Any = None,
        check_runtime_cache: bool = True,
    ) -> bool:
        """Build or refresh the owner's normalized vector matrix if rules changed."""
        if gateway is None:
            return False
        with self._lock:
            if not self._is_generation_current(
                owner_key,
                expected_generation=expected_generation,
                commit_guard=commit_guard,
            ):
                return False
        filtered = [
            rule for rule in rules
            if rule.signal_id and rule.index_text
            and not self.is_poison_quarantined(owner_key, rule.signal_id, now=now)
        ]
        if not filtered:
            if expected_generation is None and commit_guard is None:
                self.invalidate(owner_key)
            else:
                with self._lock:
                    if self._is_generation_current(
                        owner_key,
                        expected_generation=expected_generation,
                        commit_guard=commit_guard,
                    ):
                        key = str(owner_key)
                        self._buckets.pop(key, None)
                        self._drift_streaks.pop(key, None)
            return False
        try:
            binding = str(gateway.port.binding(provider_id, "embedding") or "")
        except Exception:
            return False
        fp = rules_version_fingerprint(filtered, binding=binding)
        with self._lock:
            if not self._is_generation_current(
                owner_key,
                expected_generation=expected_generation,
                commit_guard=commit_guard,
            ):
                return False
            bucket = self._buckets.get(str(owner_key))
            if bucket is not None and bucket.fingerprint == fp:
                return True
        if check_runtime_cache and runtime is not None and await asyncio.to_thread(
            self.load_from_runtime,
            runtime,
            owner_key,
            expected_fingerprint=fp,
            expected_binding=binding,
            expected_generation=expected_generation,
            commit_guard=commit_guard,
        ):
            return True
        indexed_rules: list[StyleRuleDescriptor] = []
        vectors: list[tuple[float, ...]] = []
        expected_dim: int | None = None
        for start in range(0, len(filtered), EMBED_BATCH_SIZE):
            with self._lock:
                if not self._is_generation_current(
                    owner_key,
                    expected_generation=expected_generation,
                    commit_guard=commit_guard,
                ):
                    return False
            batch_rules = filtered[start : start + EMBED_BATCH_SIZE]
            batch_texts = [rule.index_text for rule in batch_rules]
            try:
                _, batch_vectors = await gateway.embed(owner_key, batch_texts, provider_id=provider_id)
                if len(batch_vectors) != len(batch_rules):
                    raise ValueError("embedding_batch_length_mismatch")
                coerced_batch = [_coerce_unit_vector(vec) for vec in batch_vectors]
                batch_dim = expected_dim if expected_dim is not None else len(coerced_batch[0])
                if any(len(vec) != batch_dim for vec in coerced_batch):
                    raise ValueError("embedding_batch_dimension_mismatch")
                expected_dim = batch_dim
                indexed_rules.extend(batch_rules)
                vectors.extend(coerced_batch)
                for rule in batch_rules:
                    self.clear_poison_state(owner_key, rule.signal_id)
            except Exception:
                # Isolate poison items individually instead of failing the entire owner index.
                for rule in batch_rules:
                    with self._lock:
                        if not self._is_generation_current(
                            owner_key,
                            expected_generation=expected_generation,
                            commit_guard=commit_guard,
                        ):
                            return False
                    try:
                        _, single = await gateway.embed(owner_key, [rule.index_text], provider_id=provider_id)
                        if single and len(single) == 1:
                            coerced_one = _coerce_unit_vector(single[0])
                            if expected_dim is not None and len(coerced_one) != expected_dim:
                                self.record_embed_failure(owner_key, rule.signal_id, now=now)
                            else:
                                expected_dim = len(coerced_one)
                                indexed_rules.append(rule)
                                vectors.append(coerced_one)
                                self.clear_poison_state(owner_key, rule.signal_id)
                        else:
                            self.record_embed_failure(owner_key, rule.signal_id, now=now)
                    except Exception:
                        self.record_embed_failure(owner_key, rule.signal_id, now=now)
        if not indexed_rules:
            return False
        with self._lock:
            if not self._is_generation_current(
                owner_key,
                expected_generation=expected_generation,
                commit_guard=commit_guard,
            ):
                return False
        self.put_vectors(
            owner_key,
            indexed_rules,
            vectors,
            binding=binding,
            expected_generation=expected_generation,
            commit_guard=commit_guard,
        )
        with self._lock:
            if not self._is_generation_current(
                owner_key,
                expected_generation=expected_generation,
                commit_guard=commit_guard,
            ):
                return False
        if runtime is not None:
            saved = True
            try:
                saved = bool(
                    await asyncio.to_thread(
                        self.save_to_runtime,
                        runtime,
                        owner_key,
                        expected_generation=expected_generation,
                        commit_guard=commit_guard,
                    )
                )
            except Exception:
                saved = False
            if not saved:
                with self._lock:
                    if not self._is_generation_current(
                        owner_key,
                        expected_generation=expected_generation,
                        commit_guard=commit_guard,
                    ):
                        return False
        return True

    @staticmethod
    def peek_cached_query_vector(
        gateway: Any,
        owner_key: str,
        text: str,
        *,
        provider_id: str = "",
        alternate_owners: Sequence[str] = (),
    ) -> tuple[float, ...] | None:
        """Read a query vector synchronously from ``gateway.cache`` with zero API calls."""
        if gateway is None or not isinstance(text, str) or not text.strip():
            return None
        cache = getattr(gateway, "cache", None)
        port = getattr(gateway, "port", None)
        if cache is None or port is None:
            return None
        try:
            binding = port.binding(provider_id, "embedding")
        except Exception:
            return None
        text_digest = digest(text)
        seen_owners: set[str] = set()
        for candidate_owner in (owner_key, *alternate_owners):
            if not candidate_owner or candidate_owner in seen_owners:
                continue
            seen_owners.add(candidate_owner)
            cached = cache.get((candidate_owner, binding, text_digest))
            if cached is not None:
                return cached
        return None

    @staticmethod
    async def embed_query_reusing_cache(
        gateway: Any,
        owner_key: str,
        text: str,
        *,
        provider_id: str = "",
        alternate_owners: Sequence[str] = (),
    ) -> tuple[float, ...] | None:
        """Resolve a query vector, preferring cached entries so zero extra API calls run."""
        if gateway is None or not isinstance(text, str) or not text.strip():
            return None
        cached = StyleVectorIndex.peek_cached_query_vector(
            gateway,
            owner_key,
            text,
            provider_id=provider_id,
            alternate_owners=alternate_owners,
        )
        if cached is not None:
            return cached
        try:
            _, vectors = await gateway.embed(owner_key, [text], provider_id=provider_id)
            return vectors[0] if vectors else None
        except Exception:
            return None

    def rank_candidates(
        self,
        owner_key: str,
        query_vector: Sequence[float] | None,
        *,
        rotation_penalties: Mapping[str, float] | None = None,
        soft_weights: Mapping[str, float] | None = None,
        allowed_signal_ids: frozenset[str] | set[str] | None = None,
        top_k: int = DEFAULT_STYLE_TOP_K,
        min_similarity: float = DEFAULT_STYLE_MIN_SIMILARITY,
        mmr_enabled: bool = True,
        mmr_lambda: float = DEFAULT_STYLE_MMR_LAMBDA,
        centroid_weight: float = DEFAULT_CENTROID_SMOOTHING_WEIGHT,
    ) -> tuple[StyleVectorMatch, ...]:
        """Rank rules by centroid-smoothed ``cosine * rotation_factor * soft_weight`` with MMR."""
        if query_vector is None or top_k <= 0:
            return ()
        with self._lock:
            bucket = self._buckets.get(str(owner_key))
            if bucket is None:
                return ()
            self._buckets.move_to_end(str(owner_key))
        try:
            q_unit = _coerce_unit_vector(query_vector)
        except (TypeError, ValueError):
            return ()
        if len(q_unit) != bucket.dimension:
            return ()
        threshold = float(min_similarity)
        if not math.isfinite(threshold):
            threshold = DEFAULT_STYLE_MIN_SIMILARITY
        cw = float(centroid_weight) if math.isfinite(float(centroid_weight)) else DEFAULT_CENTROID_SMOOTHING_WEIGHT
        cw = min(0.5, max(0.0, cw))

        use_np = _np is not None and isinstance(bucket.matrix, _np.ndarray)
        if use_np:
            q_arr = _np.asarray(q_unit, dtype=_np.float32)
            raw_scores = bucket.matrix @ q_arr
            similarities = [float(value) for value in raw_scores.tolist()]
            centroid_sims: list[float] | None = None
            if cw > 0.0 and bucket.cluster_ids and isinstance(bucket.centroids, _np.ndarray) and len(bucket.centroids) > 0:
                c_scores = (bucket.centroids @ q_arr).tolist()
                centroid_sims = [float(c_scores[cid]) if 0 <= cid < len(c_scores) else 0.0 for cid in bucket.cluster_ids]
        else:
            similarities = [
                sum(a * b for a, b in zip(row, q_unit))
                for row in bucket.matrix
            ]
            centroid_sims = None
            if cw > 0.0 and bucket.cluster_ids and bucket.centroids:
                c_scores = [sum(a * b for a, b in zip(c_vec, q_unit)) for c_vec in bucket.centroids]
                centroid_sims = [float(c_scores[cid]) if 0 <= cid < len(c_scores) else 0.0 for cid in bucket.cluster_ids]

        if centroid_sims is not None and len(centroid_sims) == len(similarities):
            similarities = [
                ((1.0 - cw) * raw_sim + cw * c_sim)
                for raw_sim, c_sim in zip(similarities, centroid_sims)
            ]

        surviving_indices: list[int] = []
        matches: list[StyleVectorMatch] = []
        penalties = rotation_penalties or {}
        weights = soft_weights or {}
        for row_idx, (signal_id, run_id, sim) in enumerate(
            zip(bucket.signal_ids, bucket.run_ids, similarities)
        ):
            if allowed_signal_ids is not None and signal_id not in allowed_signal_ids:
                continue
            if not math.isfinite(sim) or sim < threshold:
                continue
            raw_penalty = penalties.get(signal_id, 1.0)
            factor = float(raw_penalty) if isinstance(raw_penalty, (int, float)) and math.isfinite(raw_penalty) else 1.0
            factor = max(0.05, min(1.0, factor))
            raw_weight = weights.get(signal_id, 1.0)
            weight = float(raw_weight) if isinstance(raw_weight, (int, float)) and math.isfinite(raw_weight) else 1.0
            weight = max(0.10, min(2.0, weight))
            surviving_indices.append(row_idx)
            matches.append(
                StyleVectorMatch(
                    signal_id=signal_id,
                    run_id=run_id,
                    similarity=sim,
                    rotation_factor=factor,
                    combined_score=sim * factor * weight,
                )
            )
        if not matches:
            return ()
        limit = min(int(top_k), len(matches))
        if not mmr_enabled or limit <= 1 or len(matches) <= 1:
            matches.sort(key=lambda item: (-item.combined_score, -item.similarity, item.signal_id))
            return tuple(matches[:limit])

        lam = float(mmr_lambda) if isinstance(mmr_lambda, (int, float)) and math.isfinite(mmr_lambda) else DEFAULT_STYLE_MMR_LAMBDA
        lam = max(0.0, min(1.0, lam))
        one_minus_lam = 1.0 - lam

        order = sorted(
            range(len(matches)),
            key=lambda i: (-matches[i].combined_score, -matches[i].similarity, matches[i].signal_id),
        )
        if use_np:
            sub_matrix = bucket.matrix[surviving_indices]
        else:
            sub_rows = [bucket.matrix[idx] for idx in surviving_indices]

        selected_pos: list[int] = [order[0]]
        remaining_pos: list[int] = order[1:]
        max_sim_to_selected = [0.0] * len(matches)

        while len(selected_pos) < limit and remaining_pos:
            last_p = selected_pos[-1]
            if use_np:
                sims_to_last = (sub_matrix @ sub_matrix[last_p]).tolist()
                for pos in remaining_pos:
                    val = float(sims_to_last[pos])
                    if val > max_sim_to_selected[pos]:
                        max_sim_to_selected[pos] = val
            else:
                last_vec = sub_rows[last_p]
                for pos in remaining_pos:
                    val = float(sum(a * b for a, b in zip(sub_rows[pos], last_vec)))
                    if val > max_sim_to_selected[pos]:
                        max_sim_to_selected[pos] = val

            best_idx_in_rem = 0
            best_pos = remaining_pos[0]
            best_mmr = lam * matches[best_pos].combined_score - one_minus_lam * max(0.0, max_sim_to_selected[best_pos])
            for rem_i in range(1, len(remaining_pos)):
                cand_pos = remaining_pos[rem_i]
                cand_mmr = lam * matches[cand_pos].combined_score - one_minus_lam * max(0.0, max_sim_to_selected[cand_pos])
                if cand_mmr > best_mmr + 1e-9 or (
                    abs(cand_mmr - best_mmr) <= 1e-9
                    and (
                        matches[cand_pos].combined_score,
                        matches[cand_pos].similarity,
                    )
                    > (
                        matches[best_pos].combined_score,
                        matches[best_pos].similarity,
                    )
                ):
                    best_mmr = cand_mmr
                    best_pos = cand_pos
                    best_idx_in_rem = rem_i
            selected_pos.append(best_pos)
            remaining_pos.pop(best_idx_in_rem)

        return tuple(matches[pos] for pos in selected_pos)


__all__ = [
    "DEFAULT_STYLE_FINAL_LIMIT",
    "DEFAULT_STYLE_MIN_SIMILARITY",
    "DEFAULT_STYLE_MMR_LAMBDA",
    "DEFAULT_STYLE_TOP_K",
    "DRIFT_CONFIRM_STREAK",
    "DRIFT_MIN_COSINE",
    "DRIFT_PROBE_COUNT",
    "POISON_FAILURE_THRESHOLD",
    "POISON_TTL_SECONDS",
    "STYLE_AVOID_MULTIPLIER",
    "STYLE_PREFER_MULTIPLIER",
    "STYLE_VECTOR_PERSIST_PREFIX",
    "StyleRuleDescriptor",
    "StyleVectorIndex",
    "StyleVectorMatch",
    "build_query_text",
    "rotation_penalty_factor",
    "rule_index_text",
    "rules_version_fingerprint",
]
