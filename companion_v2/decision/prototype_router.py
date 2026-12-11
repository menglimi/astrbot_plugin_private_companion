"""Zero-LLM sub-millisecond Embedding Semantic Prototype Router.

Pure domain module (zero host / AstrBot imports, zero new dependencies — uses
existing ``numpy`` when available with a pure-Python fallback).

Design lineage:
- Inspired conceptually by normalized route prototypes (MIT ``semantic-router``)
  and few-shot prototypical centroids (Apache-2.0 ``SetFit``), implemented from
  scratch as a minimal L2-normalized centroid matrix matcher.

Key invariants:
- One matrix-vector dot product (``C @ q_norm``) runs in ``< 0.3 ms`` for typical
  10–30 routes × 384–1536 dims.
- Strict Fail-Open safety gate: any similarity below ``tau`` (default ``0.62``),
  or any missing/invalid/zero/mismatched vector, returns ``matched=False`` and
  ``route=None`` rather than guessing.
- Never stores or falls back to hand-written keyword lexicons.
"""

from __future__ import annotations

import asyncio
from collections import OrderedDict
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass
import hashlib
import json
import math
from pathlib import Path
import sqlite3
import struct
import threading
import time
from time import perf_counter
from typing import Any

try:
    import numpy as _np
except Exception:  # pragma: no cover - stdlib fallback when numpy is absent
    _np = None


DEFAULT_PROTOTYPE_THRESHOLD: float = 0.62
DEFAULT_EMBED_BATCH_SIZE: int = 32
DEFAULT_EMBED_MAX_CONCURRENCY: int = 3
_MAX_EMBED_BATCH_SIZE: int = 64
_MAX_EMBED_CONCURRENCY: int = 8
_DEFAULT_CACHE_SIZE: int = 32
_CENTROID_BLOB_MAGIC: bytes = b"F32C\x01"
_CENTROID_TABLE_NAME: str = "prototype_router_centroids"


@dataclass(frozen=True)
class PrototypeRoute:
    """One semantic intent prototype defined by natural-language anchor utterances."""

    name: str
    anchors: tuple[str, ...]
    threshold: float | None = None
    description: str = ""
    abstain_route: bool = False

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not self.name.strip():
            raise ValueError("prototype route name must be a non-empty string")
        if not self.anchors or any(not isinstance(a, str) or not a.strip() for a in self.anchors):
            raise ValueError(f"prototype route {self.name!r} requires non-empty anchor utterances")
        if self.threshold is not None:
            if isinstance(self.threshold, bool) or not isinstance(self.threshold, (int, float)):
                raise ValueError("prototype threshold must be a float")
            if not math.isfinite(self.threshold) or not -1.0 <= float(self.threshold) <= 1.0:
                raise ValueError("prototype threshold must be finite and within [-1.0, 1.0]")


@dataclass(frozen=True)
class PrototypeMatch:
    """Result of one sub-millisecond centroid routing decision."""

    route: str | None
    score: float
    margin: float
    matched: bool
    elapsed_ms: float
    scores: dict[str, float]


def _extract_embedding_vector(item: Any) -> list[float] | None:
    """Normalize provider embedding item (list/ndarray/dict/object) to finite floats."""
    raw = item
    if isinstance(raw, Mapping):
        raw = raw.get("embedding", raw.get("vector", raw.get("values")))
    elif hasattr(raw, "embedding"):
        raw = getattr(raw, "embedding")
    if _np is not None and isinstance(raw, _np.ndarray):
        if raw.ndim != 1 or raw.size == 0:
            return None
        if not bool(_np.all(_np.isfinite(raw))):
            return None
        return raw.astype(_np.float32, copy=False).tolist()
    if not isinstance(raw, Sequence) or isinstance(raw, (str, bytes, bytearray)):
        return None
    if not raw:
        return None
    out: list[float] = []
    for val in raw:
        if isinstance(val, bool) or not isinstance(val, (int, float)):
            return None
        fval = float(val)
        if not math.isfinite(fval):
            return None
        out.append(fval)
    return out


def _normalize_vector_py(vec: Sequence[float]) -> list[float] | None:
    norm_sq = sum(v * v for v in vec)
    if not math.isfinite(norm_sq) or norm_sq <= 1e-12:
        return None
    inv = 1.0 / math.sqrt(norm_sq)
    return [v * inv for v in vec]


def _routes_digest(routes: Sequence[PrototypeRoute]) -> str:
    payload = [
        {
            "name": r.name,
            "anchors": list(r.anchors),
            "threshold": r.threshold,
            "abstain_route": r.abstain_route,
        }
        for r in routes
    ]
    encoded = json.dumps(payload, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()[:24]


def _encode_centroids_blob(centroids: Mapping[str, Sequence[float]]) -> tuple[int, bytes] | None:
    """Pack route centroids into a compact little-endian float32 binary envelope."""
    route_names: list[str] = []
    rows: list[list[float]] = []
    dims: int | None = None
    for name in sorted(centroids):
        vec = _extract_embedding_vector(centroids[name])
        if vec is None:
            continue
        if dims is None:
            dims = len(vec)
        elif len(vec) != dims:
            return None
        route_names.append(str(name))
        rows.append(vec)
    if not rows or not dims:
        return None
    header = json.dumps(
        {"routes": route_names, "dims": dims},
        ensure_ascii=False,
        separators=(",", ":"),
    ).encode("utf-8")
    if _np is not None:
        matrix_bytes = _np.asarray(rows, dtype="<f4").tobytes()
    else:
        flat: list[float] = []
        for row in rows:
            flat.extend(row)
        matrix_bytes = struct.pack("<" + "f" * len(flat), *flat)
    blob = _CENTROID_BLOB_MAGIC + struct.pack("<I", len(header)) + header + matrix_bytes
    return dims, blob


def _decode_centroids_blob(blob: Any) -> dict[str, list[float]] | None:
    """Decode a compact float32 binary centroid blob with strict validation."""
    if not isinstance(blob, (bytes, bytearray, memoryview)):
        return None
    mv = memoryview(blob)
    magic_len = len(_CENTROID_BLOB_MAGIC)
    if len(mv) < magic_len + 4 or mv[:magic_len].tobytes() != _CENTROID_BLOB_MAGIC:
        return None
    header_len = struct.unpack("<I", mv[magic_len : magic_len + 4])[0]
    body_start = magic_len + 4 + header_len
    if header_len == 0 or body_start > len(mv):
        return None
    try:
        meta = json.loads(bytes(mv[magic_len + 4 : body_start]).decode("utf-8"))
    except (TypeError, ValueError, UnicodeDecodeError):
        return None
    if not isinstance(meta, dict):
        return None
    routes = meta.get("routes")
    dims = meta.get("dims")
    if (
        not isinstance(routes, list)
        or not routes
        or not all(isinstance(r, str) and r for r in routes)
        or type(dims) is not int
        or dims <= 0
    ):
        return None
    expected_bytes = len(routes) * dims * 4
    payload = mv[body_start:]
    if len(payload) != expected_bytes:
        return None
    if _np is not None:
        arr = _np.frombuffer(payload, dtype="<f4").reshape(len(routes), dims)
        if not bool(_np.all(_np.isfinite(arr))):
            return None
        return {name: arr[idx].tolist() for idx, name in enumerate(routes)}
    values = struct.unpack("<" + "f" * (len(routes) * dims), payload)
    if any(not math.isfinite(v) for v in values):
        return None
    out: dict[str, list[float]] = {}
    for idx, name in enumerate(routes):
        offset = idx * dims
        out[name] = list(values[offset : offset + dims])
    return out


class SQLitePrototypeCentroidStore:
    """Lightweight atomic SQLite persistence for precomputed prototype centroids.

    Keyed by ``(router_namespace, model_fingerprint, prototype_schema_hash)`` so
    restarts never recompute 132+ anchor embeddings while automatically invalidating
    whenever the embedding model or prototype route schema changes.
    """

    def __init__(
        self,
        db_path: str | Path,
        *,
        table_name: str = _CENTROID_TABLE_NAME,
        timeout_seconds: float = 5.0,
    ) -> None:
        self.db_path = Path(db_path)
        self.table_name = str(table_name or _CENTROID_TABLE_NAME)
        if not self.table_name.replace("_", "").isalnum():
            raise ValueError("invalid SQLite centroid table name")
        self.timeout_seconds = max(0.5, float(timeout_seconds))
        self._lock = threading.Lock()
        self._initialized = False

    def _connect(self) -> sqlite3.Connection:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(self.db_path), timeout=self.timeout_seconds)
        conn.execute("PRAGMA busy_timeout = 5000")
        try:
            conn.execute("PRAGMA journal_mode = WAL")
        except sqlite3.Error:
            pass
        return conn

    def _ensure_table(self, conn: sqlite3.Connection) -> None:
        if self._initialized:
            return
        conn.execute(
            f"""CREATE TABLE IF NOT EXISTS {self.table_name} (
                router_namespace TEXT NOT NULL,
                model_fingerprint TEXT NOT NULL,
                prototype_schema_hash TEXT NOT NULL,
                dims INTEGER NOT NULL,
                payload BLOB NOT NULL,
                updated_at REAL NOT NULL,
                PRIMARY KEY (router_namespace, model_fingerprint, prototype_schema_hash)
            )"""
        )
        self._initialized = True

    def load(
        self,
        *,
        router_namespace: str,
        model_fingerprint: str,
        schema_hash: str,
        expected_routes: Sequence[str] | None = None,
    ) -> dict[str, list[float]] | None:
        ns = str(router_namespace or "default").strip()
        fp = str(model_fingerprint or "").strip()
        sh = str(schema_hash or "").strip()
        if not ns or not fp or not sh:
            return None
        try:
            with self._lock:
                if not self.db_path.exists():
                    return None
                conn = self._connect()
                try:
                    with conn:
                        self._ensure_table(conn)
                        row = conn.execute(
                            f"SELECT dims, payload FROM {self.table_name} "
                            "WHERE router_namespace = ? AND model_fingerprint = ? AND prototype_schema_hash = ?",
                            (ns, fp, sh),
                        ).fetchone()
                finally:
                    conn.close()
            if row is None:
                return None
            stored_dims, payload = row
            decoded = _decode_centroids_blob(payload)
            if not decoded:
                return None
            if any(len(vec) != int(stored_dims) for vec in decoded.values()):
                return None
            if expected_routes is not None:
                expected_set = {str(r) for r in expected_routes}
                if not expected_set.issubset(decoded.keys()):
                    return None
            return decoded
        except Exception:
            return None

    def save(
        self,
        *,
        router_namespace: str,
        model_fingerprint: str,
        schema_hash: str,
        centroids: Mapping[str, Sequence[float]],
    ) -> bool:
        ns = str(router_namespace or "default").strip()
        fp = str(model_fingerprint or "").strip()
        sh = str(schema_hash or "").strip()
        if not ns or not fp or not sh or not centroids:
            return False
        packed = _encode_centroids_blob(centroids)
        if packed is None:
            return False
        dims, blob = packed
        try:
            with self._lock:
                conn = self._connect()
                try:
                    with conn:
                        self._ensure_table(conn)
                        conn.execute(
                            f"""INSERT OR REPLACE INTO {self.table_name}
                                (router_namespace, model_fingerprint, prototype_schema_hash, dims, payload, updated_at)
                                VALUES (?, ?, ?, ?, ?, ?)""",
                            (ns, fp, sh, dims, sqlite3.Binary(blob), time.time()),
                        )
                finally:
                    conn.close()
            return True
        except Exception:
            return False


class SemanticPrototypeRouter:
    """Normalized centroid router with strict Fail-Open safety threshold ``tau``."""

    def __init__(
        self,
        *,
        routes: Sequence[PrototypeRoute],
        centroids: Mapping[str, Sequence[float]],
        threshold: float = DEFAULT_PROTOTYPE_THRESHOLD,
        model_id: str = "",
        min_margin: float = 0.0,
    ) -> None:
        if isinstance(threshold, bool) or not isinstance(threshold, (int, float)) or not math.isfinite(threshold):
            raise ValueError("threshold must be a finite float")
        self.threshold = float(threshold)
        self.min_margin = max(0.0, float(min_margin))
        self.model_id = str(model_id or "")
        self.routes: tuple[PrototypeRoute, ...] = tuple(routes)
        self._route_names: list[str] = []
        self._route_thresholds: list[float] = []
        self._abstain_flags: list[bool] = []
        normalized_rows: list[list[float]] = []
        dims: int | None = None

        for spec in self.routes:
            raw_vec = centroids.get(spec.name)
            if raw_vec is None:
                continue
            extracted = _extract_embedding_vector(raw_vec)
            if extracted is None:
                continue
            normed = _normalize_vector_py(extracted)
            if normed is None:
                continue
            if dims is None:
                dims = len(normed)
            elif len(normed) != dims:
                raise ValueError(f"centroid dimension mismatch for route {spec.name!r}")
            self._route_names.append(spec.name)
            self._route_thresholds.append(
                self.threshold if spec.threshold is None else float(spec.threshold)
            )
            self._abstain_flags.append(bool(spec.abstain_route))
            normalized_rows.append(normed)

        self.dims: int = dims or 0
        self._centroids_py: tuple[tuple[float, ...], ...] = tuple(tuple(row) for row in normalized_rows)
        if _np is not None and normalized_rows:
            self._matrix = _np.asarray(normalized_rows, dtype=_np.float32)
        else:
            self._matrix = None

    @property
    def is_ready(self) -> bool:
        return self.dims > 0 and bool(self._route_names)

    @property
    def route_names(self) -> tuple[str, ...]:
        return tuple(self._route_names)

    @property
    def abstain_route_names(self) -> frozenset[str]:
        return frozenset(
            name for name, is_abstain in zip(self._route_names, self._abstain_flags) if is_abstain
        )

    def export_centroids(self) -> dict[str, list[float]]:
        """Export unit-normalized route centroids as plain float lists."""
        return {
            name: list(row)
            for name, row in zip(self._route_names, self._centroids_py)
        }

    @classmethod
    def from_anchor_vectors(
        cls,
        routes: Sequence[PrototypeRoute],
        anchor_vectors: Mapping[str, Sequence[Sequence[float]]],
        *,
        threshold: float = DEFAULT_PROTOTYPE_THRESHOLD,
        model_id: str = "",
        min_margin: float = 0.0,
    ) -> "SemanticPrototypeRouter":
        """Build normalized centroids by averaging unit-normalized anchor embeddings."""
        centroids: dict[str, list[float]] = {}
        for spec in routes:
            vectors = anchor_vectors.get(spec.name)
            if not vectors:
                continue
            unit_vecs: list[list[float]] = []
            for raw in vectors:
                extracted = _extract_embedding_vector(raw)
                if extracted is None:
                    continue
                unit = _normalize_vector_py(extracted)
                if unit is not None:
                    unit_vecs.append(unit)
            if not unit_vecs:
                continue
            dim = len(unit_vecs[0])
            if any(len(v) != dim for v in unit_vecs):
                raise ValueError(f"inconsistent anchor vector dims for route {spec.name!r}")
            if _np is not None:
                arr = _np.asarray(unit_vecs, dtype=_np.float32)
                mean_vec = arr.mean(axis=0)
                norm = float(_np.linalg.norm(mean_vec))
                if math.isfinite(norm) and norm > 1e-12:
                    centroids[spec.name] = (mean_vec / norm).tolist()
            else:
                acc = [0.0] * dim
                for v in unit_vecs:
                    for idx, val in enumerate(v):
                        acc[idx] += val
                normed = _normalize_vector_py([val / len(unit_vecs) for val in acc])
                if normed is not None:
                    centroids[spec.name] = normed
        return cls(
            routes=routes,
            centroids=centroids,
            threshold=threshold,
            model_id=model_id,
            min_margin=min_margin,
        )

    @classmethod
    async def build_from_embedder(
        cls,
        routes: Sequence[PrototypeRoute],
        embed_fn: Callable[[list[str]], Awaitable[Sequence[Any]]],
        *,
        threshold: float = DEFAULT_PROTOTYPE_THRESHOLD,
        model_id: str = "",
        min_margin: float = 0.0,
        batch_size: int = DEFAULT_EMBED_BATCH_SIZE,
        max_concurrency: int = DEFAULT_EMBED_MAX_CONCURRENCY,
    ) -> "SemanticPrototypeRouter":
        """Embed all route anchors in bounded chunks (``<=32`` default) with bounded concurrency."""
        texts: list[str] = []
        slices: list[tuple[str, int, int]] = []
        for spec in routes:
            start = len(texts)
            texts.extend(spec.anchors)
            slices.append((spec.name, start, len(texts)))
        if not texts:
            return cls(routes=routes, centroids={}, threshold=threshold, model_id=model_id, min_margin=min_margin)
        chunk_size = max(1, min(_MAX_EMBED_BATCH_SIZE, int(batch_size or DEFAULT_EMBED_BATCH_SIZE)))
        eff_concurrency = max(1, min(_MAX_EMBED_CONCURRENCY, int(max_concurrency or DEFAULT_EMBED_MAX_CONCURRENCY)))
        chunks: list[list[str]] = [
            texts[offset : offset + chunk_size]
            for offset in range(0, len(texts), chunk_size)
        ]
        if len(chunks) <= 1 or eff_concurrency <= 1:
            chunk_results: list[Sequence[Any]] = []
            for chunk in chunks:
                chunk_vectors = await embed_fn(chunk)
                if not isinstance(chunk_vectors, Sequence) or len(chunk_vectors) != len(chunk):
                    return cls(routes=routes, centroids={}, threshold=threshold, model_id=model_id, min_margin=min_margin)
                chunk_results.append(chunk_vectors)
        else:
            semaphore = asyncio.Semaphore(eff_concurrency)

            async def _embed_chunk(chunk: list[str]) -> Sequence[Any]:
                async with semaphore:
                    return await embed_fn(chunk)

            tasks = [asyncio.create_task(_embed_chunk(chunk)) for chunk in chunks]
            try:
                chunk_results = list(await asyncio.gather(*tasks))
            except BaseException:
                for task in tasks:
                    if not task.done():
                        task.cancel()
                await asyncio.gather(*tasks, return_exceptions=True)
                raise
            for chunk, chunk_vectors in zip(chunks, chunk_results):
                if not isinstance(chunk_vectors, Sequence) or len(chunk_vectors) != len(chunk):
                    return cls(routes=routes, centroids={}, threshold=threshold, model_id=model_id, min_margin=min_margin)

        raw_vectors: list[Any] = []
        for chunk_vectors in chunk_results:
            raw_vectors.extend(chunk_vectors)
        grouped: dict[str, list[Any]] = {}
        for name, start, end in slices:
            grouped[name] = list(raw_vectors[start:end])
        return cls.from_anchor_vectors(
            routes,
            grouped,
            threshold=threshold,
            model_id=model_id,
            min_margin=min_margin,
        )

    def route_vector(
        self,
        query_vector: Any,
        *,
        threshold: float | None = None,
    ) -> PrototypeMatch:
        """Route one query embedding in ``< 0.3 ms`` with strict Fail-Open below ``tau``."""
        started = perf_counter()
        if not self.is_ready or query_vector is None:
            return PrototypeMatch(None, 0.0, 0.0, False, round((perf_counter() - started) * 1000.0, 4), {})

        if self._matrix is not None and _np is not None:
            try:
                q = _np.asarray(query_vector, dtype=_np.float32)
                if q.ndim != 1 or q.shape[0] != self.dims:
                    return PrototypeMatch(None, 0.0, 0.0, False, round((perf_counter() - started) * 1000.0, 4), {})
                norm = float(_np.linalg.norm(q))
                if not math.isfinite(norm) or norm <= 1e-12:
                    return PrototypeMatch(None, 0.0, 0.0, False, round((perf_counter() - started) * 1000.0, 4), {})
                sims_arr = self._matrix @ (q / norm)
                if not bool(_np.all(_np.isfinite(sims_arr))):
                    return PrototypeMatch(None, 0.0, 0.0, False, round((perf_counter() - started) * 1000.0, 4), {})
                sims = sims_arr.tolist()
            except Exception:
                return PrototypeMatch(None, 0.0, 0.0, False, round((perf_counter() - started) * 1000.0, 4), {})
        else:
            extracted = _extract_embedding_vector(query_vector)
            if extracted is None or len(extracted) != self.dims:
                return PrototypeMatch(None, 0.0, 0.0, False, round((perf_counter() - started) * 1000.0, 4), {})
            q_norm = _normalize_vector_py(extracted)
            if q_norm is None:
                return PrototypeMatch(None, 0.0, 0.0, False, round((perf_counter() - started) * 1000.0, 4), {})
            sims = [
                sum(a * b for a, b in zip(centroid, q_norm))
                for centroid in self._centroids_py
            ]

        best_idx = 0
        best_score = sims[0]
        second_score = -1.0
        for idx in range(1, len(sims)):
            val = sims[idx]
            if val > best_score:
                second_score = best_score
                best_score = val
                best_idx = idx
            elif val > second_score:
                second_score = val

        margin = best_score - second_score if len(sims) > 1 else best_score
        eff_threshold = self._route_thresholds[best_idx] if threshold is None else float(threshold)
        scores_map = {name: round(float(score), 4) for name, score in zip(self._route_names, sims)}
        elapsed_ms = round((perf_counter() - started) * 1000.0, 4)

        if self._abstain_flags[best_idx]:
            return PrototypeMatch(
                route=None,
                score=round(float(best_score), 4),
                margin=round(float(margin), 4),
                matched=False,
                elapsed_ms=elapsed_ms,
                scores=scores_map,
            )

        if best_score < eff_threshold or margin < self.min_margin:
            return PrototypeMatch(
                route=None,
                score=round(float(best_score), 4),
                margin=round(float(margin), 4),
                matched=False,
                elapsed_ms=elapsed_ms,
                scores=scores_map,
            )

        return PrototypeMatch(
            route=self._route_names[best_idx],
            score=round(float(best_score), 4),
            margin=round(float(margin), 4),
            matched=True,
            elapsed_ms=elapsed_ms,
            scores=scores_map,
        )

    def top_k_vectors(
        self,
        query_vector: Any,
        *,
        k: int = 2,
        threshold: float | None = None,
    ) -> list[tuple[str, float]]:
        """Return up to ``k`` non-abstain routes clearing ``threshold``, sorted descending."""
        match = self.route_vector(query_vector, threshold=threshold)
        eff_threshold = self.threshold if threshold is None else float(threshold)
        abstain = {name for name, flag in zip(self._route_names, self._abstain_flags) if flag}
        ranked = [
            (name, score)
            for name, score in match.scores.items()
            if name not in abstain and score >= eff_threshold
        ]
        ranked.sort(key=lambda pair: (-pair[1], pair[0]))
        return ranked[: max(0, int(k))]


class PrototypeRouterCache:
    """Bounded LRU cache with optional SQLite centroid persistence per embedding model."""

    def __init__(
        self,
        *,
        max_entries: int = _DEFAULT_CACHE_SIZE,
        db_path: str | Path | None = None,
        router_namespace: str = "default",
        batch_size: int = DEFAULT_EMBED_BATCH_SIZE,
        max_concurrency: int = DEFAULT_EMBED_MAX_CONCURRENCY,
    ) -> None:
        self._max_entries = max(4, int(max_entries))
        self._entries: OrderedDict[tuple[str, str, str], SemanticPrototypeRouter] = OrderedDict()
        self._db_path: Path | None = Path(db_path) if db_path else None
        self._router_namespace: str = str(router_namespace or "default").strip() or "default"
        self._batch_size: int = max(1, min(_MAX_EMBED_BATCH_SIZE, int(batch_size or DEFAULT_EMBED_BATCH_SIZE)))
        self._max_concurrency: int = max(
            1,
            min(_MAX_EMBED_CONCURRENCY, int(max_concurrency or DEFAULT_EMBED_MAX_CONCURRENCY)),
        )
        self._stores: dict[str, SQLitePrototypeCentroidStore] = {}
        self._inflight_builds: dict[tuple[int, str, str, str], asyncio.Task[SemanticPrototypeRouter]] = {}
        self._inflight = self._inflight_builds

    def configure_persistence(
        self,
        db_path: str | Path | None,
        *,
        router_namespace: str | None = None,
    ) -> None:
        """Configure or clear optional SQLite centroid persistence path."""
        self._db_path = Path(db_path) if db_path else None
        if router_namespace is not None:
            self._router_namespace = str(router_namespace or "default").strip() or "default"

    def _store_for(self, db_path: str | Path | None) -> SQLitePrototypeCentroidStore | None:
        resolved = Path(db_path) if db_path else self._db_path
        if resolved is None:
            return None
        key = str(resolved)
        store = self._stores.get(key)
        if store is None:
            store = SQLitePrototypeCentroidStore(resolved)
            self._stores[key] = store
        return store

    @staticmethod
    def _with_thresholds(
        router: SemanticPrototypeRouter,
        *,
        routes: Sequence[PrototypeRoute],
        threshold: float,
        min_margin: float,
    ) -> SemanticPrototypeRouter:
        if (
            abs(router.threshold - float(threshold)) <= 1e-9
            and abs(router.min_margin - max(0.0, float(min_margin))) <= 1e-9
        ):
            return router
        return SemanticPrototypeRouter(
            routes=routes,
            centroids=router.export_centroids(),
            threshold=threshold,
            model_id=router.model_id,
            min_margin=min_margin,
        )

    def _remember(self, key: tuple[str, str, str], router: SemanticPrototypeRouter) -> None:
        if not router.is_ready:
            return
        self._entries[key] = router
        self._entries.move_to_end(key)
        while len(self._entries) > self._max_entries:
            self._entries.popitem(last=False)

    async def get_or_build(
        self,
        *,
        model_id: str,
        routes: Sequence[PrototypeRoute],
        embed_fn: Callable[[list[str]], Awaitable[Sequence[Any]]],
        threshold: float = DEFAULT_PROTOTYPE_THRESHOLD,
        min_margin: float = 0.0,
        db_path: str | Path | None = None,
        router_namespace: str | None = None,
        batch_size: int | None = None,
        max_concurrency: int | None = None,
    ) -> SemanticPrototypeRouter:
        ns = str(router_namespace or self._router_namespace or "default").strip() or "default"
        model_fp = str(model_id or "").strip()
        schema_hash = _routes_digest(routes)
        key = (ns, model_fp, schema_hash)

        cached = self._entries.get(key)
        if cached is not None:
            self._entries.move_to_end(key)
            return self._with_thresholds(cached, routes=routes, threshold=threshold, min_margin=min_margin)

        store = self._store_for(db_path)
        if store is not None and model_fp:
            persisted = store.load(
                router_namespace=ns,
                model_fingerprint=model_fp,
                schema_hash=schema_hash,
                expected_routes=[r.name for r in routes],
            )
            if persisted is not None:
                loaded_router = SemanticPrototypeRouter(
                    routes=routes,
                    centroids=persisted,
                    threshold=threshold,
                    model_id=model_fp,
                    min_margin=min_margin,
                )
                if loaded_router.is_ready:
                    self._remember(key, loaded_router)
                    return loaded_router

        loop = asyncio.get_running_loop()
        inflight_key = (id(loop), ns, model_fp, schema_hash)
        build_task = self._inflight_builds.get(inflight_key)
        if build_task is None or build_task.done():
            eff_batch = self._batch_size if batch_size is None else max(1, min(_MAX_EMBED_BATCH_SIZE, int(batch_size)))
            eff_concurrency = (
                self._max_concurrency
                if max_concurrency is None
                else max(1, min(_MAX_EMBED_CONCURRENCY, int(max_concurrency)))
            )
            routes_snapshot = tuple(routes)

            async def _run_detached_build() -> SemanticPrototypeRouter:
                try:
                    router = await SemanticPrototypeRouter.build_from_embedder(
                        routes_snapshot,
                        embed_fn,
                        threshold=threshold,
                        model_id=model_fp,
                        min_margin=min_margin,
                        batch_size=eff_batch,
                        max_concurrency=eff_concurrency,
                    )
                    if router.is_ready:
                        self._remember(key, router)
                        if store is not None and model_fp:
                            store.save(
                                router_namespace=ns,
                                model_fingerprint=model_fp,
                                schema_hash=schema_hash,
                                centroids=router.export_centroids(),
                            )
                    return router
                finally:
                    if self._inflight_builds.get(inflight_key) is build_task:
                        self._inflight_builds.pop(inflight_key, None)

            build_task = loop.create_task(_run_detached_build())
            self._inflight_builds[inflight_key] = build_task

            def _on_build_done(done_task: asyncio.Task[SemanticPrototypeRouter]) -> None:
                if self._inflight_builds.get(inflight_key) is done_task:
                    self._inflight_builds.pop(inflight_key, None)
                if not done_task.cancelled():
                    try:
                        done_task.exception()
                    except Exception:
                        pass

            build_task.add_done_callback(_on_build_done)

        shared_router = await asyncio.shield(build_task)
        return self._with_thresholds(shared_router, routes=routes, threshold=threshold, min_margin=min_margin)

    def clear(self) -> None:
        self._entries.clear()


# ---- Built-in Natural-Sentence Prototype Route Banks -----------------------
# Each route uses full descriptive sentences (never keyword lists) so embedding
# models capture negation, subject targeting, and conversational nuance.

OFFLINE_WAKE_URGENCY_ROUTES: tuple[PrototypeRoute, ...] = (
    PrototypeRoute(
        name="urgent",
        anchors=(
            "我现在遇到很紧急的事情，需要你马上醒来帮我处理一下。",
            "我这边突发状况非常不舒服，拜托快点回我一条消息。",
            "别睡了快醒醒，有件特别重要的急事必须立刻告诉你。",
            "我现在很害怕也很慌张，能不能马上出来陪我说两句话。",
        ),
        description="Urgent real-world request or explicit wakeup plea",
    ),
    PrototypeRoute(
        name="quiet_respect",
        anchors=(
            "你先继续好好睡觉吧，不用管我，今晚别回复这条消息。",
            "我只是随手留个言，你不用醒来也不用理我，安心休息。",
            "别起来回话了，安静继续睡吧，明天白天有空再聊。",
            "不用回复我啦，现在先保持安静好好休息最重要。",
        ),
        description="User explicitly asks the companion to stay asleep/quiet",
    ),
    PrototypeRoute(
        name="normal",
        abstain_route=True,
        anchors=(
            "今天路过奶茶店急着买一杯热奶茶，结果排了半天队。",
            "刚才我妈叫我别说话认真吃饭，其实根本不是在说你。",
            "白天分享一点日常琐事，并没有什么着急需要叫醒你的事。",
            "刚看完一部很有意思的电影，随便发条消息记录一下心情。",
        ),
        description="Ordinary chat, colloquial idioms, or third-party quotes",
    ),
)

OFFLINE_PRIVATE_CLOSING_ROUTES: tuple[PrototypeRoute, ...] = (
    PrototypeRoute(
        name="closing",
        anchors=(
            "好啦今天聊到这里吧，你也早点休息，晚安好梦。",
            "嗯嗯明白啦，我先去睡觉了，明天有空再接着聊，拜拜。",
            "谢谢你陪我聊这么久，你也早点睡吧，先不打扰你了。",
            "好的收到啦，我这就关灯上床休息，晚安啦。",
        ),
        description="Pure closing / farewell without follow-up questions",
    ),
    PrototypeRoute(
        name="playful_goodnight",
        anchors=(
            "快去睡觉吧小懒虫哈哈，再熬夜明天又要起不来啦。",
            "嘴上说着晚安其实还不想睡对不对，快盖好被子吧。",
            "好啦好啦催你去睡了，梦里见咯哈哈。",
            "再不睡我就要监督你啦，快去躺平吧。",
        ),
        description="Playful teasing goodnight that welcomes one light reply",
    ),
    PrototypeRoute(
        name="continue",
        abstain_route=True,
        anchors=(
            "晚安之前对了顺便问一下，明天早上咱们几点出发比较合适？",
            "刚才那件事我还有个新想法想继续跟你仔细讨论一下。",
            "先别睡，我刚想到一个很好玩的话题一定要跟你说说。",
            "顺便帮我查一下明天的天气和行程安排好不好？",
        ),
        description="Substantive follow-up question or ongoing topic",
    ),
)

OFFLINE_AFFECT_CUE_ROUTES: tuple[PrototypeRoute, ...] = (
    PrototypeRoute(
        name="apology",
        anchors=(
            "真的很对不起，刚才是我语气太冲说重了，希望你能原谅我。",
            "抱歉刚刚是我太着急误会你了，真心向你赔个不是。",
            "是我做得不对惹你难过了，真诚地跟你说声对不起。",
            "刚才态度不好是我的错，别生我的气了好不好。",
        ),
        description="Sincere companion-directed apology",
    ),
    PrototypeRoute(
        name="comfort",
        anchors=(
            "抱抱你摸摸头，别难过也别委屈了，我会一直陪在你身边的。",
            "辛苦你啦受委屈了，没事的慢慢来，我就在这里听你倾诉。",
            "不要伤心啦，给你顺顺毛哄哄你，一切都会慢慢好起来的。",
            "别自己一个人扛着了，过来抱一下，我会一直陪着你。",
        ),
        description="Warm comforting / coaxing directed at the companion",
    ),
    PrototypeRoute(
        name="warm_affection",
        anchors=(
            "有你在真好，每次跟你聊天都觉得特别安心又温暖。",
            "今天好想你呀，一直惦记着你，最喜欢跟你分享生活里的点滴。",
            "谢谢你总是这么贴心懂我，幸好有你一直陪在我身边。",
            "跟你待在一起总觉得很踏实开心，真的很喜欢你。",
        ),
        description="Warm affection or gratitude toward the companion",
    ),
    PrototypeRoute(
        name="playful_banter",
        anchors=(
            "哈哈哈你也太逗了吧，笑死我了今天这波操作绝了。",
            "嘿嘿开个玩笑逗逗你嘛，别这么较真呀一起来玩梗。",
            "哇塞这也太好笑了吧，跟你互相调侃真的超级开心。",
            "哈哈别装严肃啦，看你这样我就忍不住想打趣两句。",
        ),
        description="Lighthearted playful banter and teasing",
    ),
    PrototypeRoute(
        name="avoidant_cool",
        anchors=(
            "算了吧没什么好聊的，我现在不想跟你继续说话了。",
            "随你怎么想吧，懒得再多解释了，以后别再提这件事。",
            "嗯，行吧，我不想继续这个话题了，先这样分开待会儿。",
            "没什么好说的，我现在只想一个人静静不想搭理你。",
        ),
        description="Explicit emotional withdrawal or cold dismissal",
    ),
    PrototypeRoute(
        name="hurt_directed",
        anchors=(
            "你真的太烦人了，我现在很讨厌你，别再跟我说话了。",
            "被你气死了，你怎么总是这么没用，离我远点别烦我。",
            "我受够你了，闭嘴别再打扰我，我现在不想理你。",
            "你说话真的让我很不舒服，别再管我的事了。",
        ),
        description="Direct hostility or hurtful phrasing aimed at the companion",
    ),
    PrototypeRoute(
        name="neutral",
        abstain_route=True,
        anchors=(
            "不好意思打扰问一下，这道数学题或者代码逻辑应该怎么解决？",
            "今天去试了那家新开的餐厅，结果发现菜品一点都不好吃。",
            "今天上班老板提的需求实在太让人头疼了，同事也都觉得很累。",
            "中午吃什么都可以随便吧，你帮我随便挑一个附近的就行。",
        ),
        description="Neutral inquiries, negated food comments, casual choices, or third-party venting",
    ),
)

REACTION_EMOTION_ROUTES: tuple[PrototypeRoute, ...] = (
    PrototypeRoute(
        name="开心喜悦",
        anchors=(
            "今天发生了一件超级让人开心高兴、值得欢呼庆祝的好事情。",
            "心情特别愉快兴奋，忍不住露出灿烂的笑容鼓掌叫好。",
            "感觉太棒太幸福了，满心都是轻松雀跃的喜悦感。",
        ),
    ),
    PrototypeRoute(
        name="安慰陪伴",
        anchors=(
            "温柔地抱抱对方摸摸头，轻声安慰陪伴并鼓励对方振作起来。",
            "心疼对方的辛苦和委屈，想要安抚情绪告诉对方没关系有我在。",
            "给对方加油打气、温柔哄一哄，陪伴渡过难熬的低谷。",
        ),
    ),
    PrototypeRoute(
        name="无语无奈",
        anchors=(
            "遇到离谱状况彻底无语扶额，只好无奈地叹口气摊手沉默。",
            "真的服了完全说不出话来，心里满是哭笑不得的无奈感。",
            "对着眼前的尴尬局面无言以对，只能默默翻个白眼。",
        ),
    ),
    PrototypeRoute(
        name="害羞脸红",
        anchors=(
            "被突然夸奖或亲近后觉得很害羞腼腆，脸上忍不住泛红扭捏。",
            "有点不好意思地低下头躲闪视线，露出羞涩可爱的小表情。",
            "心里小鹿乱撞红着脸不好意思直视对方。",
        ),
    ),
    PrototypeRoute(
        name="难过委屈",
        anchors=(
            "心里感到非常难过伤心、情绪低落委屈，眼眶发酸想要哭出来。",
            "遇到受挫和不顺心的事觉得一点也不开心，整个人失落沮丧。",
            "委屈巴巴地垂下头，心情沉重难受想找人倾诉。",
        ),
    ),
    PrototypeRoute(
        name="惊讶意外",
        anchors=(
            "听到完全意料之外的消息感到十分惊讶震惊，瞪大眼睛不敢相信。",
            "突然发生出乎意料的反转让人大吃一惊，愣在原地反应不过来。",
            "哇居然还有这种操作，真是让人意外又震撼。",
        ),
    ),
    PrototypeRoute(
        name="生气恼火",
        anchors=(
            "对无理冒犯的行为感到非常生气恼火、气愤发火难以忍受。",
            "情绪彻底被点燃变得愤怒不满，气鼓鼓地想要反驳。",
            "心里憋着一团火气觉得特别气人，板起脸表示强烈抗议。",
        ),
    ),
    PrototypeRoute(
        name="吐槽接梗",
        anchors=(
            "带着幽默调侃的语气吐槽接梗，半开玩笑地表达轻松嫌弃。",
            "顺着搞笑的段子玩梗互动，用俏皮吐槽把气氛逗乐。",
            "用机智风趣的吐槽回应离谱细节，轻松愉快地互相打趣。",
        ),
    ),
    PrototypeRoute(
        name="赞同回应",
        anchors=(
            "完全赞同认可对方的提议，干脆地点头答应表示收到可以。",
            "非常同意这个靠谱的想法，竖起大拇指给出肯定支持。",
            "爽快地回应没问题就这么办，表示全力配合赞成。",
        ),
    ),
    PrototypeRoute(
        name="拒绝摇头",
        anchors=(
            "明确摇头拒绝这个提议，坚决表示不要不行、才不要这样做。",
            "果断摆手婉拒并划清界限，态度清晰地表示不接受。",
            "毫不犹豫地回绝不合理的请求，转身离开不想参与。",
        ),
    ),
)

OFFLINE_VISUAL_SALIENCE_ROUTES: tuple[PrototypeRoute, ...] = (
    PrototypeRoute(
        name="visual_concrete",
        threshold=0.60,
        anchors=(
            "夕阳柔和地照在靠窗的木桌上，桌角放着一杯冒热气的茶和一本摊开的书。",
            "雨后的街巷灯光倒映在湿润石板路上，一只慵懒的小猫正蜷缩在咖啡馆窗台边。",
            "刚搭配好今天出门的浅色针织穿搭，站在温暖自然光下想拍一张静物或风景照分享。",
            "A cozy sunlit desk by the window with warm afternoon light, a steaming cup of coffee, and blooming flowers.",
            "Concrete visual scenery, lighting, food, outfit, pet, or physical still-life moment worth illustrating as an image.",
        ),
        description="Concrete visual scene/object/lighting worth generating a proactive image",
    ),
    PrototypeRoute(
        name="abstract_logistical",
        threshold=0.60,
        anchors=(
            "只是提醒对方按时休息、吃药喝水，或者核对一下明天的待办日程、会议和账单余额。",
            "梳理最近的沟通方式、关系边界、情绪调节思路或抽象的复盘总结与计划安排。",
            "随口打个招呼问一句在不在、忙不忙、起床了吗或睡了吗，没有任何具体的画面场景。",
            "A purely logistical reminder, schedule check-in, account status, abstract reflection, or casual ping with no visual scene.",
            "Abstract reasoning, workflow planning, settings discussion, or administrative notification without tangible imagery.",
        ),
        description="Abstract, logistical, or administrative thought without concrete visual imagery",
    ),
)

OFFLINE_MULTIMODAL_INTENT_ROUTES: tuple[PrototypeRoute, ...] = (
    PrototypeRoute(
        name="text_only",
        anchors=(
            "我现在不方便听音频，这次请只用文字回复，不要发语音或附带图片表情。",
            "现在在开会或者安静场合，请纯文字说明清楚就好，别发语音消息。",
            "Please reply with text only this time, do not send any voice notes, audio, or stickers.",
            "只需要简洁的纯文本答复，不用发语音也不用配图或表情包。",
        ),
        description="User explicitly requests text-only response without voice or visual media",
    ),
    PrototypeRoute(
        name="voice_request",
        anchors=(
            "能不能发一条语音消息给我听呀，想直接听你用声音把这句话念出来。",
            "请用语音回复我，或者顺便清唱一小段歌给我听好不好。",
            "Please send a voice message or read this aloud to me with audio.",
            "用你温柔的声音发段语音说晚安，我想听你开口说话。",
        ),
        description="User explicitly asks for a voice message or singing",
    ),
    PrototypeRoute(
        name="sticker_request",
        anchors=(
            "快发一张搞笑的表情包或者梗图过来，咱们来斗图玩玩吧。",
            "请给我配一张贴合气氛的表情图或贴纸，想看看你图库里的表情包。",
            "Drop a funny reaction sticker or meme to match this vibe.",
            "帮我挑一张可爱的反应图发出来应景一下。",
        ),
        description="User explicitly asks for a sticker or reaction meme",
    ),
    PrototypeRoute(
        name="image_request",
        anchors=(
            "帮我画一张具体的插画或配图，把刚刚描述的画面生成图片给我看。",
            "能不能拍一张照片或者按这个要求重新画一张图，顺便改一下背景细节。",
            "Please draw or generate an illustration of this scene, or edit the attached picture for me.",
            "来生成一张符合这个场景设定的完整画面图片发给我。",
        ),
        description="User explicitly asks to generate or edit an image",
    ),
    PrototypeRoute(
        name="serious_conflict",
        anchors=(
            "我现在真的很生气也很认真，我们需要郑重谈谈这个问题，请不要敷衍或开玩笑。",
            "家里突发严重变故有人住院抢救或者离世了，我现在非常难受崩溃需要认真陪伴。",
            "We need to have a serious talk right now; I am genuinely upset and dealing with a painful real-life loss.",
            "这件事触碰到了我的严肃底线，请收起玩笑态度认真听我说完。",
        ),
        description="Serious conflict, real-life grief/emergency, or solemn discussion",
    ),
    PrototypeRoute(
        name="casual_chat",
        abstain_route=True,
        anchors=(
            "哈哈哈笑死我了，今晚下班要不要去吃碗热腾腾的拉面呀。",
            "早安呀，今天外面天气真舒服，顺手分享一件好玩的小日常。",
            "我朋友刚才跟我吐槽说他不想听语音，但那是在说他自己的事不是说你。",
            "Just chatting casually about dinner, movies, jokes, or everyday trivia with a relaxed mood.",
        ),
        description="Ordinary relaxed chat, playful banter, or third-party anecdotes",
    ),
)

OFFLINE_DEBOUNCE_HOLD_ROUTES: tuple[PrototypeRoute, ...] = (
    PrototypeRoute(
        name="deferral_hold",
        threshold=0.60,
        anchors=(
            "先等一下别急着回复，我马上翻一下相册截张图发给你看。",
            "稍等我一会儿，我话还没说完，紧接着还有几张图片和补充内容要发。",
            "Hold on a second before replying, I am grabbing a screenshot and typing the rest right now.",
            "先别动先听我把后面半句打完，我找一下刚才拍的照片立刻传上来。",
            "稍等片刻，我正在整理要发给你的截图和细节，马上就发过来。",
        ),
        description="User signals a pause, upcoming attachment/image, or unfinished multi-part turn",
    ),
    PrototypeRoute(
        name="complete_turn",
        abstain_route=True,
        anchors=(
            "明天上午十点我们在地铁口碰面吃早午饭好不好？",
            "我刚刚已经安全到家洗完澡准备休息了，今天玩得特别开心。",
            "刚才路过书店买了一本很喜欢的小说，晚上打算配着热茶慢慢看。",
            "Here is my complete question about tomorrow's schedule, let me know what you think.",
        ),
        description="Self-contained completed turn ready for immediate response",
    ),
)


_LAZY_QQ_EMOJI_EXPORTS = frozenset({
    "QQ_BUBBLE_EMOJI_ABSTAIN_ROUTE_NAMES",
    "QQ_BUBBLE_EMOJI_MIN_MARGIN",
    "QQ_BUBBLE_EMOJI_ROUTES",
    "QQ_BUBBLE_EMOJI_SPECS",
    "QQ_BUBBLE_EMOJI_THRESHOLD",
    "QQ_BUBBLE_EMOJI_UTTERANCE_ROUTES",
})


def __getattr__(name: str):
    if name in _LAZY_QQ_EMOJI_EXPORTS:
        from . import qq_emoji_prototypes as _qq_emoji_prototypes

        value = getattr(_qq_emoji_prototypes, name)
        globals()[name] = value
        return value
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


__all__ = [
    "DEFAULT_EMBED_BATCH_SIZE",
    "DEFAULT_EMBED_MAX_CONCURRENCY",
    "DEFAULT_PROTOTYPE_THRESHOLD",
    "OFFLINE_AFFECT_CUE_ROUTES",
    "OFFLINE_DEBOUNCE_HOLD_ROUTES",
    "OFFLINE_MULTIMODAL_INTENT_ROUTES",
    "OFFLINE_PRIVATE_CLOSING_ROUTES",
    "OFFLINE_VISUAL_SALIENCE_ROUTES",
    "OFFLINE_WAKE_URGENCY_ROUTES",
    "PrototypeMatch",
    "PrototypeRoute",
    "PrototypeRouterCache",
    "QQ_BUBBLE_EMOJI_ABSTAIN_ROUTE_NAMES",
    "QQ_BUBBLE_EMOJI_MIN_MARGIN",
    "QQ_BUBBLE_EMOJI_ROUTES",
    "QQ_BUBBLE_EMOJI_SPECS",
    "QQ_BUBBLE_EMOJI_THRESHOLD",
    "QQ_BUBBLE_EMOJI_UTTERANCE_ROUTES",
    "REACTION_EMOTION_ROUTES",
    "SQLitePrototypeCentroidStore",
    "SemanticPrototypeRouter",
]
