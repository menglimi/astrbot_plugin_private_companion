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
import math
import threading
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
STYLE_PREFER_MULTIPLIER = 1.18
STYLE_AVOID_MULTIPLIER = 0.55
MAX_INDEXED_OWNERS = 128
MAX_RULE_INDEX_CHARS = 600
EMBED_BATCH_SIZE = 64
MIN_ROTATION_FACTOR = 0.15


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

    def invalidate(self, owner_key: str | None = None) -> None:
        """Invalidate one owner's cached matrix or clear all owners."""
        with self._lock:
            if owner_key is None:
                self._buckets.clear()
            else:
                self._buckets.pop(str(owner_key), None)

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
    ) -> str:
        """Atomically store precomputed normalized rule vectors for ``owner_key``."""
        filtered = [rule for rule in rules if rule.signal_id and rule.index_text]
        if len(filtered) != len(vectors):
            raise ValueError("rules and vectors length mismatch")
        fp = rules_version_fingerprint(filtered, binding=binding)
        if not filtered:
            self.invalidate(owner_key)
            return fp
        unit_vecs = [_coerce_unit_vector(vec) for vec in vectors]
        dim = len(unit_vecs[0])
        if any(len(vec) != dim for vec in unit_vecs):
            raise ValueError("inconsistent style rule embedding dimensions")
        bucket = _OwnerVectorBucket(
            fingerprint=fp,
            binding=str(binding or ""),
            signal_ids=tuple(rule.signal_id for rule in filtered),
            run_ids=tuple(rule.run_id for rule in filtered),
            dimension=dim,
            matrix=_build_matrix(unit_vecs),
        )
        key = str(owner_key)
        with self._lock:
            self._buckets[key] = bucket
            self._buckets.move_to_end(key)
            while len(self._buckets) > self._max_owners:
                self._buckets.popitem(last=False)
        return fp

    async def ensure_indexed(
        self,
        owner_key: str,
        rules: Sequence[StyleRuleDescriptor],
        *,
        gateway: Any,
        provider_id: str = "",
    ) -> bool:
        """Build or refresh the owner's normalized vector matrix if rules changed."""
        if gateway is None:
            return False
        filtered = [rule for rule in rules if rule.signal_id and rule.index_text]
        if not filtered:
            self.invalidate(owner_key)
            return False
        try:
            binding = str(gateway.port.binding(provider_id, "embedding") or "")
        except Exception:
            return False
        fp = rules_version_fingerprint(filtered, binding=binding)
        if self.has_index(owner_key, expected_fingerprint=fp):
            return True
        texts = [rule.index_text for rule in filtered]
        vectors: list[tuple[float, ...]] = []
        for start in range(0, len(texts), EMBED_BATCH_SIZE):
            batch = texts[start : start + EMBED_BATCH_SIZE]
            _, batch_vectors = await gateway.embed(owner_key, batch, provider_id=provider_id)
            vectors.extend(batch_vectors)
        self.put_vectors(owner_key, filtered, vectors, binding=binding)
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
    ) -> tuple[StyleVectorMatch, ...]:
        """Rank rules by ``cosine * rotation_factor * soft_weight`` with incremental MMR diversity."""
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

        use_np = _np is not None and isinstance(bucket.matrix, _np.ndarray)
        if use_np:
            q_arr = _np.asarray(q_unit, dtype=_np.float32)
            raw_scores = bucket.matrix @ q_arr
            similarities = [float(value) for value in raw_scores.tolist()]
        else:
            similarities = [
                sum(a * b for a, b in zip(row, q_unit))
                for row in bucket.matrix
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
    "STYLE_AVOID_MULTIPLIER",
    "STYLE_PREFER_MULTIPLIER",
    "StyleRuleDescriptor",
    "StyleVectorIndex",
    "StyleVectorMatch",
    "build_query_text",
    "rotation_penalty_factor",
    "rule_index_text",
    "rules_version_fingerprint",
]
