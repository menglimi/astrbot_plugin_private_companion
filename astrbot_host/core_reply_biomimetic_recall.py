"""Pure mathematical, zero-wordlist biomimetic fuzzy recall for books and dreams.

Replaces full multi-paragraph book reflections and dream transcripts in private
reply context with 1-3 resonant memory fragments governed by:

1. **Ebbinghaus exponential forgetting decay**:
   ``R(dt, t_half) = exp(-ln(2) * max(0, dt) / t_half)`` with domain half-lives
   (books ~5.0 days, dreams ~1.8 days) determining natural clarity tier and
   fragment budget (1-3 fragments).
2. **Zero-wordlist lexical/vector resonance**:
   Character n-gram (2/3-gram) cosine + overlap similarity across any script
   (CJK, Latin, mixed) with optional embedding vector cosine similarity when
   precomputed vectors are supplied.
3. **Serial-position prior (primacy + recency)** and **habituation repeat decay**:
   Mild U-shaped opening/closing emphasis plus exponential down-weighting of
   recently surfaced fragments so consecutive turns naturally surface fresh
   impressions instead of repeating the same sentence verbatim.
4. **Temperature-scaled Softmax top-k / sampling**:
   Selects 1-3 highest-resonance fragments in < 1 ms with 0 LLM calls and
   0 hardcoded natural-language wordlists.
"""

from __future__ import annotations

from collections import Counter, OrderedDict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import datetime, timezone
import hashlib
import json
import math
import random
import re
import threading
from typing import Any

from companion_v2.conversation.foreground import ContextContribution, ContributionState
from companion_v2.execution.models import encode


LN2 = math.log(2.0)
BOOK_HALF_LIFE_DAYS = 5.0
DREAM_HALF_LIFE_DAYS = 1.8

DEFAULT_TEMPERATURE = 0.28
DEFAULT_REPEAT_DECAY_LAMBDA = 0.85
DEFAULT_MAX_FRAGMENT_CHARS = 160
_MAX_CANDIDATE_FRAGMENTS = 48

# Pure Unicode sentence boundary regex (punctuation / line breaks only,
# zero natural-language words).
_SENTENCE_SPLIT_RE = re.compile(r"[^。\n\r！？；….!?;]+[。\n\r！？；….!?;]*")

# Internal receipt/envelope fields trimmed when projecting biomimetic impressions.
_STRIPPED_READING_RECEIPT_KEYS = frozenset({
    "basis",
    "source_key",
    "reflection_basis",
    "start_offset",
    "end_offset",
    "text_length",
    "covers_source",
})
_STRIPPED_DREAM_ENVELOPE_KEYS = frozenset({
    "basis",
    "timezone",
    "origin",
    "form",
    "content_form",
    "body",
    "summary",
})


@dataclass(frozen=True)
class BiomimeticRecallResult:
    """Result of one zero-wordlist biomimetic fuzzy recall pass."""

    fragments: tuple[str, ...]
    clarity: str
    retention: float
    fragment_cap: int
    scores: tuple[float, ...]
    probabilities: tuple[float, ...]
    selected_indices: tuple[int, ...]


class BiomimeticRecallMemory:
    """Bounded in-memory LRU tracking recently surfaced fragments for repeat decay."""

    def __init__(self, *, max_scopes: int = 128, max_fragments_per_scope: int = 64) -> None:
        self._lock = threading.Lock()
        self._max_scopes = max(8, int(max_scopes))
        self._max_fragments = max(8, int(max_fragments_per_scope))
        self._counts: OrderedDict[str, OrderedDict[str, int]] = OrderedDict()

    @staticmethod
    def fragment_key(text: str) -> str:
        return hashlib.blake2b(text.encode("utf-8", errors="replace"), digest_size=8).hexdigest()

    def snapshot_counts(self, scope_key: str) -> dict[str, int]:
        if not scope_key:
            return {}
        with self._lock:
            bucket = self._counts.get(scope_key)
            if bucket is None:
                return {}
            self._counts.move_to_end(scope_key)
            return dict(bucket)

    def record_recalled(self, scope_key: str, fragments: Sequence[str]) -> None:
        if not scope_key or not fragments:
            return
        with self._lock:
            bucket = self._counts.get(scope_key)
            if bucket is None:
                bucket = OrderedDict()
                self._counts[scope_key] = bucket
            else:
                self._counts.move_to_end(scope_key)
            # Gentle decay of older counts so fragments eventually recover.
            for key in tuple(bucket):
                if bucket[key] > 1:
                    bucket[key] -= 1
            for text in fragments:
                fkey = self.fragment_key(text)
                bucket[fkey] = min(8, bucket.get(fkey, 0) + 1)
                bucket.move_to_end(fkey)
            while len(bucket) > self._max_fragments:
                bucket.popitem(last=False)
            while len(self._counts) > self._max_scopes:
                self._counts.popitem(last=False)

    def clear(self, scope_key: str | None = None) -> None:
        with self._lock:
            if scope_key is None:
                self._counts.clear()
            else:
                self._counts.pop(scope_key, None)


def ebbinghaus_retention(age_days: float, half_life_days: float) -> float:
    """Compute Ebbinghaus exponential retention ``R = exp(-ln(2) * age / half_life)``."""
    safe_half = max(1e-6, float(half_life_days))
    safe_age = max(0.0, float(age_days))
    return math.exp(-LN2 * safe_age / safe_half)


def clarity_and_cap_for_retention(retention: float) -> tuple[str, int]:
    """Map Ebbinghaus retention ``(0, 1]`` to natural clarity tier and fragment cap (1-3)."""
    if retention >= 0.65:
        return "vivid", 3
    if retention >= 0.30:
        return "hazy", 2
    if retention >= 0.10:
        return "faint", 1
    return "trace", 1


def _normalize_for_ngrams(text: str) -> str:
    if not isinstance(text, str) or not text:
        return ""
    return "".join(ch for ch in text.casefold() if ch.isalnum())


def _char_ngram_counts(text: str) -> Counter[str]:
    norm = _normalize_for_ngrams(text)
    length = len(norm)
    if length == 0:
        return Counter()
    if length == 1:
        return Counter((norm,))
    if length == 2:
        return Counter((norm,))
    grams = [norm[idx:idx + 2] for idx in range(length - 1)]
    grams.extend(norm[idx:idx + 3] for idx in range(length - 2))
    return Counter(grams)


def _ngram_norm(counts: Counter[str]) -> float:
    return math.sqrt(sum(v * v for v in counts.values())) if counts else 0.0


def _char_ngram_similarity_precomputed(
    q_counts: Counter[str],
    norm_q: float,
    candidate: str,
) -> float:
    if not q_counts or norm_q <= 0.0:
        return 0.0
    c_counts = _char_ngram_counts(candidate)
    if not c_counts:
        return 0.0
    if len(q_counts) > len(c_counts):
        small, large = c_counts, q_counts
    else:
        small, large = q_counts, c_counts
    dot = 0
    intersection = 0
    large_get = large.get
    for gram, val in small.items():
        other = large_get(gram)
        if other:
            dot += val * other
            intersection += 1
    if dot == 0:
        return 0.0
    norm_c = _ngram_norm(c_counts)
    cosine = dot / (norm_q * norm_c) if norm_c > 0.0 else 0.0
    overlap = intersection / min(len(q_counts), len(c_counts))
    return min(1.0, 0.75 * cosine + 0.25 * overlap)


def char_ngram_similarity(query: str, candidate: str) -> float:
    """Zero-wordlist char n-gram cosine + overlap similarity in ``[0.0, 1.0]``."""
    q_counts = _char_ngram_counts(query)
    if not q_counts:
        return 0.0
    return _char_ngram_similarity_precomputed(q_counts, _ngram_norm(q_counts), candidate)


def vector_cosine_similarity(vec_a: Sequence[float] | None, vec_b: Sequence[float] | None) -> float | None:
    """Clamped cosine similarity in ``[0.0, 1.0]`` for optional dense embeddings."""
    if not vec_a or not vec_b or len(vec_a) != len(vec_b):
        return None
    dot = 0.0
    norm_a = 0.0
    norm_b = 0.0
    for a, b in zip(vec_a, vec_b):
        fa = float(a)
        fb = float(b)
        dot += fa * fb
        norm_a += fa * fa
        norm_b += fb * fb
    if norm_a <= 0.0 or norm_b <= 0.0:
        return None
    cos = dot / math.sqrt(norm_a * norm_b)
    return max(0.0, min(1.0, cos))


def serial_position_prior(index: int, total: int) -> float:
    """U-shaped primacy/recency serial position prior in ``[0.35, 1.0]``."""
    if total <= 1:
        return 1.0
    u = max(0.0, min(1.0, index / (total - 1)))
    return 0.35 + 0.55 * ((1.0 - 2.0 * u) ** 2) + 0.10 * u


def repeat_habituation_decay(recent_count: int, *, decay_lambda: float = DEFAULT_REPEAT_DECAY_LAMBDA) -> float:
    """Exponential habituation decay ``exp(-lambda * count)`` for recently recalled items."""
    safe_count = max(0, int(recent_count))
    if safe_count == 0:
        return 1.0
    return math.exp(-max(0.0, float(decay_lambda)) * safe_count)


def temperature_softmax(scores: Sequence[float], *, temperature: float = DEFAULT_TEMPERATURE) -> tuple[float, ...]:
    """Numerically stable temperature-scaled Softmax probabilities."""
    if not scores:
        return ()
    temp = max(1e-4, float(temperature))
    peak = max(scores)
    exps = [math.exp((float(s) - peak) / temp) for s in scores]
    total = sum(exps)
    if total <= 0.0:
        uniform = 1.0 / len(scores)
        return tuple(uniform for _ in scores)
    return tuple(val / total for val in exps)


def split_structural_fragments(
    text: str,
    *,
    max_fragment_chars: int = DEFAULT_MAX_FRAGMENT_CHARS,
    max_fragments: int = _MAX_CANDIDATE_FRAGMENTS,
) -> list[str]:
    """Split prose into bounded natural fragments using only Unicode punctuation boundaries."""
    if not isinstance(text, str):
        return []
    cleaned = text.strip()
    if not cleaned:
        return []

    raw_units = [match.strip() for match in _SENTENCE_SPLIT_RE.findall(cleaned) if match.strip()]

    merged: list[str] = []
    for unit in raw_units:
        if merged and len(unit) < 8 and len(merged[-1]) + len(unit) <= max_fragment_chars:
            merged[-1] = merged[-1] + unit
        else:
            merged.append(unit)

    bounded: list[str] = []
    seen: set[str] = set()
    for unit in merged:
        snippet = unit if len(unit) <= max_fragment_chars else unit[: max_fragment_chars - 1].rstrip() + "…"
        if snippet and snippet not in seen:
            seen.add(snippet)
            bounded.append(snippet)
        if len(bounded) >= max_fragments:
            break
    return bounded


def _select_indices(
    probabilities: Sequence[float],
    k: int,
    *,
    sample: bool,
    seed: int | str | None,
) -> tuple[int, ...]:
    total = len(probabilities)
    limit = max(1, min(int(k), total))
    if not sample:
        ranked = sorted(range(total), key=lambda idx: (-probabilities[idx], idx))
        return tuple(sorted(ranked[:limit]))
    rng = random.Random(seed)
    remaining = list(range(total))
    weights = [max(1e-12, float(probabilities[idx])) for idx in remaining]
    chosen: list[int] = []
    for _ in range(limit):
        total_w = sum(weights)
        target = rng.random() * total_w
        acc = 0.0
        pick = len(remaining) - 1
        for pos, weight in enumerate(weights):
            acc += weight
            if acc >= target:
                pick = pos
                break
        chosen.append(remaining.pop(pick))
        weights.pop(pick)
    chosen.sort()
    return tuple(chosen)


def biomimetic_fuzzy_recall(
    candidates: Sequence[str],
    *,
    query_text: str = "",
    age_days: float = 0.0,
    half_life_days: float = BOOK_HALF_LIFE_DAYS,
    query_embedding: Sequence[float] | None = None,
    candidate_embeddings: Sequence[Sequence[float] | None] | None = None,
    recent_counts: Mapping[str, int] | None = None,
    temperature: float = DEFAULT_TEMPERATURE,
    repeat_decay_lambda: float = DEFAULT_REPEAT_DECAY_LAMBDA,
    max_fragments: int | None = None,
    sample: bool = False,
    seed: int | str | None = None,
    max_fragment_chars: int = DEFAULT_MAX_FRAGMENT_CHARS,
) -> BiomimeticRecallResult:
    """Select 1-3 most resonant memory fragments via Ebbinghaus decay + Softmax."""
    retention = ebbinghaus_retention(age_days, half_life_days)
    clarity, cap = clarity_and_cap_for_retention(retention)
    if max_fragments is not None:
        cap = max(1, min(3, int(max_fragments), cap))

    cleaned_candidates: list[str] = []
    cleaned_embeddings: list[Sequence[float] | None] = []
    seen: set[str] = set()
    for idx, raw in enumerate(candidates):
        if not isinstance(raw, str):
            continue
        snippet = raw.strip()
        if not snippet:
            continue
        if len(snippet) > max_fragment_chars:
            snippet = snippet[: max_fragment_chars - 1].rstrip() + "…"
        if snippet in seen:
            continue
        seen.add(snippet)
        cleaned_candidates.append(snippet)
        emb = (
            candidate_embeddings[idx]
            if candidate_embeddings is not None and idx < len(candidate_embeddings)
            else None
        )
        cleaned_embeddings.append(emb)
        if len(cleaned_candidates) >= _MAX_CANDIDATE_FRAGMENTS:
            break

    if not cleaned_candidates:
        return BiomimeticRecallResult(
            fragments=(),
            clarity=clarity,
            retention=round(retention, 4),
            fragment_cap=cap,
            scores=(),
            probabilities=(),
            selected_indices=(),
        )

    total = len(cleaned_candidates)
    q_counts = _char_ngram_counts(query_text) if query_text else Counter()
    norm_q = _ngram_norm(q_counts) if q_counts else 0.0
    has_query = bool(q_counts)
    has_query_vec = bool(query_embedding)
    retention_scale = 0.40 + 0.60 * retention
    scores: list[float] = []

    for idx, text in enumerate(cleaned_candidates):
        lex_sim = _char_ngram_similarity_precomputed(q_counts, norm_q, text) if has_query else 0.0
        vec_sim = (
            vector_cosine_similarity(query_embedding, cleaned_embeddings[idx])
            if has_query_vec and cleaned_embeddings[idx] is not None
            else None
        )
        if vec_sim is not None and has_query:
            sim = 0.45 * lex_sim + 0.55 * vec_sim
        elif vec_sim is not None:
            sim = vec_sim
        else:
            sim = lex_sim

        pos_prior = serial_position_prior(idx, total)
        if has_query or vec_sim is not None:
            base = 0.72 * sim + 0.28 * pos_prior
        else:
            base = pos_prior

        rep_count = 0
        if recent_counts:
            fkey = BiomimeticRecallMemory.fragment_key(text)
            rep_count = int(recent_counts.get(fkey, 0) or recent_counts.get(text, 0) or 0)
        decay = repeat_habituation_decay(rep_count, decay_lambda=repeat_decay_lambda)
        scores.append(base * retention_scale * decay)

    probs = temperature_softmax(scores, temperature=temperature)
    chosen_indices = _select_indices(probs, cap, sample=sample, seed=seed)
    fragments = tuple(cleaned_candidates[idx] for idx in chosen_indices)
    return BiomimeticRecallResult(
        fragments=fragments,
        clarity=clarity,
        retention=round(retention, 4),
        fragment_cap=cap,
        scores=tuple(round(s, 6) for s in scores),
        probabilities=tuple(round(p, 6) for p in probs),
        selected_indices=chosen_indices,
    )


def recall_book_impressions(
    reflection_text: str,
    *,
    query_text: str = "",
    age_days: float = 0.0,
    query_embedding: Sequence[float] | None = None,
    fragment_embeddings: Sequence[Sequence[float] | None] | None = None,
    recent_counts: Mapping[str, int] | None = None,
    temperature: float = DEFAULT_TEMPERATURE,
    sample: bool = False,
    seed: int | str | None = None,
) -> BiomimeticRecallResult:
    """Recall 1-3 resonant book impression fragments with ~5.0d Ebbinghaus half-life."""
    candidates = split_structural_fragments(reflection_text)
    return biomimetic_fuzzy_recall(
        candidates,
        query_text=query_text,
        age_days=age_days,
        half_life_days=BOOK_HALF_LIFE_DAYS,
        query_embedding=query_embedding,
        candidate_embeddings=fragment_embeddings,
        recent_counts=recent_counts,
        temperature=temperature,
        sample=sample,
        seed=seed,
    )


def recall_dream_fragments(
    fragments_or_body: str | Sequence[str],
    *,
    query_text: str = "",
    age_days: float = 0.0,
    query_embedding: Sequence[float] | None = None,
    fragment_embeddings: Sequence[Sequence[float] | None] | None = None,
    recent_counts: Mapping[str, int] | None = None,
    temperature: float = DEFAULT_TEMPERATURE,
    sample: bool = False,
    seed: int | str | None = None,
) -> BiomimeticRecallResult:
    """Recall 1-3 resonant dream fragments with ~1.8d Ebbinghaus half-life."""
    if isinstance(fragments_or_body, str):
        candidates = split_structural_fragments(fragments_or_body)
    else:
        candidates = []
        for entry in fragments_or_body:
            if isinstance(entry, str) and entry.strip():
                pieces = split_structural_fragments(entry)
                candidates.extend(pieces if pieces else [entry.strip()])
    return biomimetic_fuzzy_recall(
        candidates,
        query_text=query_text,
        age_days=age_days,
        half_life_days=DREAM_HALF_LIFE_DAYS,
        query_embedding=query_embedding,
        candidate_embeddings=fragment_embeddings,
        recent_counts=recent_counts,
        temperature=temperature,
        sample=sample,
        seed=seed,
    )


def _age_days_between(now: datetime | None, raw_timestamp: Any, raw_date: Any = None) -> float:
    if not isinstance(now, datetime):
        return 0.0
    anchor = now if now.tzinfo is not None else now.replace(tzinfo=timezone.utc)
    if isinstance(raw_timestamp, str) and raw_timestamp.strip():
        try:
            parsed = datetime.fromisoformat(raw_timestamp.strip())
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=anchor.tzinfo)
            return max(0.0, (anchor - parsed).total_seconds() / 86400.0)
        except ValueError:
            pass
    if isinstance(raw_date, str) and len(raw_date.strip()) >= 10:
        try:
            parsed_day = datetime.fromisoformat(raw_date.strip()[:10]).replace(tzinfo=anchor.tzinfo)
            return max(0.0, (anchor - parsed_day).total_seconds() / 86400.0)
        except ValueError:
            pass
    return 0.0


def _slim_reading_activity_doc(
    doc: dict[str, Any],
    *,
    query_text: str,
    now: datetime | None,
    recent_counts: Mapping[str, int],
    recalled_out: list[str],
) -> dict[str, Any]:
    reading = doc.get("reading")
    if not isinstance(reading, Mapping):
        return doc
    reflection = reading.get("reflection")
    if not isinstance(reflection, str) or not reflection.strip():
        return doc
    age_days = _age_days_between(now, reading.get("completed_at") or doc.get("updated_at"))
    recall = recall_book_impressions(
        reflection,
        query_text=query_text,
        age_days=age_days,
        recent_counts=recent_counts,
    )
    slim_reading = {
        k: v for k, v in reading.items()
        if k not in _STRIPPED_READING_RECEIPT_KEYS and k != "reflection"
    }
    if recall.fragments:
        slim_reading["impressions"] = list(recall.fragments)
        slim_reading["recall_clarity"] = recall.clarity
        slim_reading["retention"] = round(recall.retention, 2)
        recalled_out.extend(recall.fragments)
    slim_doc = {k: v for k, v in doc.items() if k not in ("basis", "started_at")}
    slim_doc["reading"] = slim_reading
    return slim_doc


def _slim_dream_doc(
    doc: dict[str, Any],
    *,
    query_text: str,
    now: datetime | None,
    recent_counts: Mapping[str, int],
    recalled_out: list[str],
) -> dict[str, Any]:
    raw_sources: list[str] = []
    existing_fragments = doc.get("dream_fragments")
    if isinstance(existing_fragments, list):
        raw_sources.extend(str(item) for item in existing_fragments if isinstance(item, str) and item.strip())
    elif isinstance(existing_fragments, str) and existing_fragments.strip():
        raw_sources.append(existing_fragments)
    for field_name in ("body", "summary", "continuity"):
        val = doc.get(field_name)
        if isinstance(val, str) and val.strip():
            raw_sources.append(val)
    if not raw_sources:
        return doc
    age_days = _age_days_between(now, doc.get("updated_at"), doc.get("local_date"))
    recall = recall_dream_fragments(
        raw_sources,
        query_text=query_text,
        age_days=age_days,
        recent_counts=recent_counts,
    )
    slim_doc = {k: v for k, v in doc.items() if k not in _STRIPPED_DREAM_ENVELOPE_KEYS}
    if recall.fragments:
        slim_doc["dream_fragments"] = list(recall.fragments)
        slim_doc["recall_clarity"] = recall.clarity
        slim_doc["retention"] = round(recall.retention, 2)
        recalled_out.extend(recall.fragments)
    afterglow = slim_doc.get("afterglow")
    if isinstance(afterglow, str) and len(afterglow) > 120:
        slim_doc["afterglow"] = afterglow[:119].rstrip() + "…"
    return slim_doc


def apply_biomimetic_life_recall(
    materials: Sequence[ContextContribution],
    *,
    query_text: str = "",
    now: datetime | None = None,
    scope_key: str = "",
    recall_memory: BiomimeticRecallMemory | None = None,
) -> tuple[ContextContribution, ...]:
    """Project reading reflections & dream entries into 1-3 resonant biomimetic fragments."""
    if not materials:
        return ()
    recent_counts = recall_memory.snapshot_counts(scope_key) if (recall_memory is not None and scope_key) else {}
    recalled_this_turn: list[str] = []
    projected: list[ContextContribution] = []

    for item in materials:
        if item is None or item.state is not ContributionState.READY or not item.payload:
            projected.append(item)
            continue
        if item.purpose not in ("role_life_activity", "role_life_dream", "role_life_journal"):
            projected.append(item)
            continue
        try:
            doc = json.loads(item.payload)
        except (TypeError, ValueError):
            projected.append(item)
            continue
        if not isinstance(doc, dict):
            projected.append(item)
            continue

        updated: dict[str, Any] | None = None
        if item.purpose == "role_life_activity" and isinstance(doc.get("reading"), Mapping):
            updated = _slim_reading_activity_doc(
                doc,
                query_text=query_text,
                now=now,
                recent_counts=recent_counts,
                recalled_out=recalled_this_turn,
            )
        elif item.purpose == "role_life_dream" or doc.get("kind") == "dream":
            updated = _slim_dream_doc(
                doc,
                query_text=query_text,
                now=now,
                recent_counts=recent_counts,
                recalled_out=recalled_this_turn,
            )

        if updated is not None and updated is not doc:
            projected.append(replace(item, payload=encode(updated)))
        else:
            projected.append(item)

    if recall_memory is not None and scope_key and recalled_this_turn:
        recall_memory.record_recalled(scope_key, recalled_this_turn)
    return tuple(projected)


__all__ = [
    "BOOK_HALF_LIFE_DAYS",
    "DREAM_HALF_LIFE_DAYS",
    "BiomimeticRecallMemory",
    "BiomimeticRecallResult",
    "apply_biomimetic_life_recall",
    "biomimetic_fuzzy_recall",
    "char_ngram_similarity",
    "clarity_and_cap_for_retention",
    "ebbinghaus_retention",
    "recall_book_impressions",
    "recall_dream_fragments",
    "repeat_habituation_decay",
    "serial_position_prior",
    "split_structural_fragments",
    "temperature_softmax",
    "vector_cosine_similarity",
]
