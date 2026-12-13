"""Zero-wordlist biomimetic book & dream recall for Zone C dynamic context.

Implements:
1. Pure mathematical Ebbinghaus forgetting-curve retention:
   ``R(delta_days) = 2 ** (-delta_days / half_life_days)``
   (books ``H = 5.0d``, dreams ``H = 1.8d``) mapped to three factual clarity
   tiers (no emotion/topic wordlists).
2. Dual-mode relevance scoring:
   - Primary: sub-millisecond L2-normalized cosine similarity when an in-memory
     embedding callable or precomputed vectors are supplied.
   - Offline fallback: existing ``companion_v2.memory.search.terms()`` structured
     token overlap (zero static Chinese emotion/intent wordlists).
3. Structural primacy/recency sentence salience + bounded thread-safe per-context
   anti-repetition cooldown ring so consecutive turns do not repeat the same
   quote verbatim.
4. Lossless foreground ``role_life`` payload slimmer removing internal byte/char
   offsets (``source_key`` / ``start_offset`` / ``end_offset`` / ``text_length``)
   and full multi-hundred-character ``reflection`` dumps while preserving every
   factual reading boundary (``book_completed``, ``book_progress``, title).

Strictly targets Zone C (per-turn dynamic tail) so Zone A/B KV-cache prefixes
stay 100% byte-identical across turns.
"""

from __future__ import annotations

from collections import OrderedDict
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
import math
import re
import threading
import time
from typing import Any

from companion_v2.decision.prototype_router import (
    _extract_embedding_vector,
    _normalize_vector_py,
)
from companion_v2.memory.search import terms as search_terms


# --- Compact Zone-C recall framing (zero AI clichés, zero wordlists) ---

BIOMIMETIC_RECALL_SECTION_TITLE = "浮现的读书与梦境印象"

BIOMIMETIC_RECALL_INSTRUCTION = (
    "以下是眼下话题顺带勾起的一点往日读书感触或残梦片段，括注代表此刻脑海里的清晰程度。"
    "只在话头自然契合时像真人随口忆起那样轻巧带过；印象模糊或只剩零星碎片时不必硬凑原句细节，不贴合当前话题就略过不提。"
)

RECALL_CLARITY_LABELS: dict[str, str] = {
    "clear": "印象尚清",      # R >= 0.65
    "hazy": "有些模糊",       # 0.30 <= R < 0.65
    "faint": "只剩零星印象",   # R < 0.30
}

BOOK_HALF_LIFE_DAYS: float = 5.0
DREAM_HALF_LIFE_DAYS: float = 1.8

DEFAULT_MAX_RECALL_ITEMS: int = 3
DEFAULT_COOLDOWN_SECONDS: float = 1800.0
DEFAULT_COOLDOWN_MAX_CONTEXTS: int = 256
DEFAULT_COOLDOWN_MAX_ENTRIES: int = 32
DEFAULT_EXCERPT_MAX_CHARS: int = 92
INLINE_REFLECTION_MAX_CHARS: int = 80
DEFAULT_LEXICAL_THRESHOLD: float = 0.18
DEFAULT_COSINE_THRESHOLD: float = 0.42

_SENTENCE_SPLIT_RE = re.compile(r"[。！？!?；;\n]+")

_STRIPPED_READING_INTERNAL_KEYS = frozenset({
    "source_key",
    "start_offset",
    "end_offset",
    "text_length",
    "covers_source",
    "reflection_basis",
    "basis",
})

_STRIPPED_PLANNED_SPAN_KEYS = frozenset({
    "source_key",
    "start_offset",
    "end_offset",
})


def ebbinghaus_retention(age_days: float, *, half_life_days: float) -> float:
    """Compute Ebbinghaus exponential memory retention ``R(t) = 2^(-t / H)``."""
    safe_age = max(0.0, float(age_days))
    safe_half = max(0.05, float(half_life_days))
    if safe_age <= 0.0:
        return 1.0
    return float(2.0 ** (-safe_age / safe_half))


def clarity_tier(retention: float) -> str:
    """Map retention score ``R in [0, 1]`` to a factual clarity tier."""
    if retention >= 0.65:
        return "clear"
    if retention >= 0.30:
        return "hazy"
    return "faint"


def clarity_label(retention: float) -> str:
    """Return the Chinese micro-label for a given retention value."""
    return RECALL_CLARITY_LABELS[clarity_tier(retention)]


def _parse_datetime(value: Any) -> datetime | None:
    if isinstance(value, datetime):
        return value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)
    if not isinstance(value, str) or not value.strip():
        return None
    raw = value.strip()
    try:
        parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        if len(raw) == 10:
            try:
                parsed = datetime.fromisoformat(raw + "T00:00:00+00:00")
            except ValueError:
                return None
        else:
            return None
    return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=timezone.utc)


def _age_days(occurred_at: datetime | None, now: datetime) -> float:
    if occurred_at is None:
        return 1.0
    ref_now = now if now.tzinfo is not None else now.replace(tzinfo=timezone.utc)
    delta = (ref_now - occurred_at).total_seconds()
    return max(0.0, delta / 86400.0)


def _format_age_label(age_days: float, *, kind: str) -> str:
    days = int(max(0.0, age_days))
    if kind == "dream":
        if days == 0:
            return "昨晚"
        if days == 1:
            return "前天夜里"
        return f"{days}天前夜里"
    if days == 0:
        return "今天读过"
    if days == 1:
        return "昨天读过"
    if days == 2:
        return "前天读过"
    return f"{days}天前读过"


def split_sentences(text: str) -> tuple[str, ...]:
    """Pure structural sentence segmentation (zero NLP wordlists)."""
    if not isinstance(text, str) or not text.strip():
        return ()
    parts: list[str] = []
    for raw in _SENTENCE_SPLIT_RE.split(text):
        cleaned = " ".join(raw.split()).strip()
        if len(cleaned) >= 4:
            parts.append(cleaned)
    if not parts:
        cleaned = " ".join(text.split()).strip()
        if cleaned:
            parts.append(cleaned)
    return tuple(parts)


def _truncate_excerpt(text: str, *, max_chars: int = DEFAULT_EXCERPT_MAX_CHARS) -> str:
    cleaned = " ".join(str(text or "").split()).strip()
    if len(cleaned) <= max_chars:
        return cleaned
    return cleaned[: max(1, max_chars - 1)].rstrip("，,、；; ") + "…"


def _sentence_hash(kind: str, title: str, sentence: str) -> str:
    digest_input = f"{kind}\x00{title}\x00{sentence}".encode("utf-8", errors="ignore")
    return hashlib.sha256(digest_input).hexdigest()[:16]


def _position_salience(index: int, total: int) -> float:
    """Primacy/recency structural weight: opening and closing sentences stand out slightly."""
    if total <= 1:
        return 1.05
    if index == 0:
        return 1.12
    if index == total - 1:
        return 1.08
    return 1.0


def _clean_book_title(raw: str) -> str:
    title = " ".join(str(raw or "").split()).strip()
    for left, right in (("《", "》"), ("「", "」"), ("\"", "\""), ("'", "'")):
        if title.startswith(left) and title.endswith(right) and len(title) > 2:
            title = title[1:-1].strip()
    return title[:48]


def _query_term_weights(query: str) -> dict[str, int]:
    """Build structured token weights using existing ``companion_v2.memory.search.terms``."""
    weights: dict[str, int] = {}
    bounded = query[-240:] if isinstance(query, str) else ""
    for token in search_terms(bounded):
        try:
            length = len(bytes.fromhex(token[1:]).decode("utf-8"))
        except Exception:
            length = 2
        if length >= 2:
            weights[token] = 2 if length >= 4 else 1
    return weights


def _lexical_relevance(
    query: str,
    query_weights: Mapping[str, int],
    *,
    title: str,
    sentence: str,
) -> tuple[float, bool]:
    """Zero-wordlist structured token overlap + exact book-title mention match."""
    title_hit = False
    clean_title = _clean_book_title(title)
    if clean_title and len(clean_title) >= 2 and clean_title.casefold() in query.casefold():
        title_hit = True
    if not query_weights:
        return (0.85 if title_hit else 0.0), title_hit
    cand_tokens = set(search_terms(f"{clean_title} {sentence}"))
    matched_weight = sum(weight for token, weight in query_weights.items() if token in cand_tokens)
    if matched_weight < 2 and not title_hit:
        return 0.0, False
    total_query_weight = max(2, sum(query_weights.values()))
    # Blend recall-of-query and absolute overlap so a crisp 2-word match scores cleanly.
    ratio = matched_weight / float(min(total_query_weight, 10))
    score = min(1.0, ratio)
    if title_hit:
        score = max(score, 0.78)
    return score, title_hit


def _cosine_similarity(vec_a: Sequence[float] | None, vec_b: Sequence[float] | None) -> float | None:
    if vec_a is None or vec_b is None or len(vec_a) != len(vec_b) or not vec_a:
        return None
    dot = sum(a * b for a, b in zip(vec_a, vec_b))
    if not math.isfinite(dot):
        return None
    return max(0.0, min(1.0, float(dot)))


@dataclass(frozen=True)
class RecallCandidate:
    """One sentence-level candidate extracted from a completed reading or dream."""

    kind: str  # "book" | "dream"
    title: str
    sentence: str
    occurred_at: datetime | None
    age_days: float
    retention: float
    clarity: str
    clarity_text: str
    position_weight: float
    sentence_hash: str


@dataclass(frozen=True)
class RecalledImpression:
    """One ranked biomimetic impression ready for compact Zone-C rendering."""

    candidate: RecallCandidate
    relevance: float
    cooldown_factor: float
    score: float
    rendered_line: str


class BiomimeticRecallCooldownRing:
    """Thread-safe bounded per-context cooldown ring preventing multi-turn repetition."""

    def __init__(
        self,
        *,
        cooldown_seconds: float = DEFAULT_COOLDOWN_SECONDS,
        max_contexts: int = DEFAULT_COOLDOWN_MAX_CONTEXTS,
        max_entries_per_context: int = DEFAULT_COOLDOWN_MAX_ENTRIES,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._cooldown_seconds = max(1.0, float(cooldown_seconds))
        self._max_contexts = max(1, int(max_contexts))
        self._max_entries = max(1, int(max_entries_per_context))
        self._clock = clock
        self._lock = threading.Lock()
        self._rings: OrderedDict[str, OrderedDict[str, float]] = OrderedDict()

    def factor(self, context_key: str, sentence_hash: str, *, now_ts: float | None = None) -> float:
        """Return multiplier in ``[0.18, 1.0]``: recently surfaced sentences are sharply damped."""
        if not context_key or not sentence_hash:
            return 1.0
        now = self._clock() if now_ts is None else float(now_ts)
        with self._lock:
            ring = self._rings.get(context_key)
            if not ring:
                return 1.0
            last_seen = ring.get(sentence_hash)
            if last_seen is None:
                return 1.0
            elapsed = max(0.0, now - last_seen)
            if elapsed >= self._cooldown_seconds:
                ring.pop(sentence_hash, None)
                return 1.0
            progress = elapsed / self._cooldown_seconds
            return round(0.18 + 0.82 * progress, 4)

    def record(self, context_key: str, sentence_hashes: Sequence[str], *, now_ts: float | None = None) -> None:
        if not context_key or not sentence_hashes:
            return
        now = self._clock() if now_ts is None else float(now_ts)
        with self._lock:
            ring = self._rings.get(context_key)
            if ring is None:
                ring = OrderedDict()
                self._rings[context_key] = ring
            else:
                self._rings.move_to_end(context_key)
            for h in sentence_hashes:
                if not h:
                    continue
                ring[h] = now
                ring.move_to_end(h)
                while len(ring) > self._max_entries:
                    ring.popitem(last=False)
            while len(self._rings) > self._max_contexts:
                self._rings.popitem(last=False)

    def clear(self, context_key: str | None = None) -> None:
        with self._lock:
            if context_key is None:
                self._rings.clear()
            else:
                self._rings.pop(context_key, None)


_DEFAULT_COOLDOWN_RING = BiomimeticRecallCooldownRing()


def get_default_cooldown_ring() -> BiomimeticRecallCooldownRing:
    return _DEFAULT_COOLDOWN_RING


def clear_default_cooldown_ring(context_key: str | None = None) -> None:
    _DEFAULT_COOLDOWN_RING.clear(context_key)


def extract_recall_candidates(
    materials: Sequence[Any],
    *,
    now: datetime,
) -> tuple[RecallCandidate, ...]:
    """Extract sentence-level book reflection and dream candidates from raw life materials."""
    candidates: list[RecallCandidate] = []
    seen_hashes: set[str] = set()

    for item in materials or ():
        raw_payload = getattr(item, "payload", item)
        if isinstance(raw_payload, str):
            try:
                payload = json.loads(raw_payload)
            except (TypeError, ValueError):
                continue
        elif isinstance(raw_payload, Mapping):
            payload = raw_payload
        else:
            continue
        if not isinstance(payload, Mapping):
            continue

        kind = payload.get("kind")
        if kind == "reading" and isinstance(payload.get("reading"), Mapping):
            reading = payload["reading"]
            reflection = reading.get("reflection")
            if not isinstance(reflection, str) or not reflection.strip():
                continue
            title = _clean_book_title(
                str(payload.get("description") or payload.get("title") or "读过的书")
            ) or "读过的书"
            occurred = _parse_datetime(reading.get("completed_at") or payload.get("updated_at"))
            age = _age_days(occurred, now)
            ret = ebbinghaus_retention(age, half_life_days=BOOK_HALF_LIFE_DAYS)
            tier = clarity_tier(ret)
            sents = split_sentences(reflection)
            total = len(sents)
            for idx, sent in enumerate(sents):
                sh = _sentence_hash("book", title, sent)
                if sh in seen_hashes:
                    continue
                seen_hashes.add(sh)
                candidates.append(
                    RecallCandidate(
                        kind="book",
                        title=title,
                        sentence=sent,
                        occurred_at=occurred,
                        age_days=age,
                        retention=ret,
                        clarity=tier,
                        clarity_text=RECALL_CLARITY_LABELS[tier],
                        position_weight=_position_salience(idx, total),
                        sentence_hash=sh,
                    )
                )
        elif kind == "dream":
            occurred = _parse_datetime(payload.get("updated_at") or payload.get("local_date"))
            age = _age_days(occurred, now)
            ret = ebbinghaus_retention(age, half_life_days=DREAM_HALF_LIFE_DAYS)
            tier = clarity_tier(ret)
            raw_fragments: list[str] = []
            frags = payload.get("dream_fragments")
            if isinstance(frags, list):
                raw_fragments.extend(str(f).strip() for f in frags if isinstance(f, str) and f.strip())
            if not raw_fragments:
                for field_name in ("afterglow", "body", "summary"):
                    val = payload.get(field_name)
                    if isinstance(val, str) and val.strip():
                        raw_fragments.extend(split_sentences(val))
            total = len(raw_fragments)
            for idx, frag in enumerate(raw_fragments):
                cleaned = " ".join(frag.split()).strip()
                if len(cleaned) < 4:
                    continue
                sh = _sentence_hash("dream", "", cleaned)
                if sh in seen_hashes:
                    continue
                seen_hashes.add(sh)
                candidates.append(
                    RecallCandidate(
                        kind="dream",
                        title="",
                        sentence=cleaned,
                        occurred_at=occurred,
                        age_days=age,
                        retention=ret,
                        clarity=tier,
                        clarity_text=RECALL_CLARITY_LABELS[tier],
                        position_weight=_position_salience(idx, total),
                        sentence_hash=sh,
                    )
                )
    return tuple(candidates)


def format_impression_line(candidate: RecallCandidate) -> str:
    """Format one candidate using the compact Zone-C micro-format."""
    excerpt = _truncate_excerpt(candidate.sentence)
    age_label = _format_age_label(candidate.age_days, kind=candidate.kind)
    if candidate.kind == "book":
        return f"- [读书·{candidate.clarity_text}]《{candidate.title}》（{age_label}）：{excerpt}"
    return f"- [残梦·{candidate.clarity_text}]（{age_label}）：{excerpt}"


def select_biomimetic_impressions(
    candidates: Sequence[RecallCandidate],
    *,
    current_text: str,
    context_key: str = "",
    max_items: int = DEFAULT_MAX_RECALL_ITEMS,
    cooldown_ring: BiomimeticRecallCooldownRing | None = None,
    embed_fn: Callable[[Sequence[str]], Sequence[Sequence[float]] | None] | None = None,
    query_vector: Sequence[float] | None = None,
    candidate_vectors: Mapping[str, Sequence[float]] | None = None,
    lexical_threshold: float = DEFAULT_LEXICAL_THRESHOLD,
    cosine_threshold: float = DEFAULT_COSINE_THRESHOLD,
    record_cooldown: bool = True,
    now_ts: float | None = None,
) -> tuple[RecalledImpression, ...]:
    """Deterministically rank and select up to ``max_items`` relevant book/dream impressions."""
    query = str(current_text or "").strip()
    if not query or not candidates or max_items <= 0:
        return ()

    ring = cooldown_ring if cooldown_ring is not None else _DEFAULT_COOLDOWN_RING
    norm_query_vec: list[float] | None = None
    norm_cand_vecs: dict[str, list[float]] = {}

    if query_vector is not None:
        extracted = _extract_embedding_vector(query_vector)
        if extracted is not None:
            norm_query_vec = _normalize_vector_py(extracted)
    if candidate_vectors:
        for key, raw_vec in candidate_vectors.items():
            extracted = _extract_embedding_vector(raw_vec)
            if extracted is not None:
                normed = _normalize_vector_py(extracted)
                if normed is not None:
                    norm_cand_vecs[key] = normed

    if norm_query_vec is None and callable(embed_fn):
        texts = [query[-240:], *[f"{c.title} {c.sentence}".strip() for c in candidates]]
        try:
            vectors = embed_fn(texts)
        except Exception:
            vectors = None
        if vectors is not None and len(vectors) == len(texts):
            q_ext = _extract_embedding_vector(vectors[0])
            if q_ext is not None:
                norm_query_vec = _normalize_vector_py(q_ext)
            if norm_query_vec is not None:
                for cand, raw_vec in zip(candidates, vectors[1:]):
                    c_ext = _extract_embedding_vector(raw_vec)
                    if c_ext is not None:
                        c_norm = _normalize_vector_py(c_ext)
                        if c_norm is not None:
                            norm_cand_vecs[cand.sentence_hash] = c_norm

    query_weights = _query_term_weights(query)
    scored: list[RecalledImpression] = []
    for cand in candidates:
        lex_rel, title_hit = _lexical_relevance(
            query, query_weights, title=cand.title, sentence=cand.sentence,
        )
        cos_rel = (
            _cosine_similarity(norm_query_vec, norm_cand_vecs.get(cand.sentence_hash))
            if norm_query_vec is not None
            else None
        )
        if cos_rel is not None:
            passed = (cos_rel >= cosine_threshold) or title_hit or (lex_rel >= lexical_threshold)
            relevance = max(cos_rel, lex_rel)
        else:
            passed = (lex_rel >= lexical_threshold) or title_hit
            relevance = lex_rel
        if not passed or relevance <= 0.0:
            continue
        cd_factor = ring.factor(context_key, cand.sentence_hash, now_ts=now_ts)
        # Keep old faint memories reachable when topic matches strongly, while favoring fresher ones.
        memory_strength = 0.45 + 0.55 * cand.retention
        total_score = relevance * memory_strength * cand.position_weight * cd_factor
        # Suppress heavily cooled items unless nothing fresh competes strongly.
        if cd_factor < 0.30 and total_score < 0.14:
            continue
        scored.append(
            RecalledImpression(
                candidate=cand,
                relevance=round(relevance, 4),
                cooldown_factor=cd_factor,
                score=round(total_score, 6),
                rendered_line=format_impression_line(cand),
            )
        )

    if not scored:
        return ()

    # Deterministic tie-breaking by score desc, retention desc, hash asc.
    scored.sort(key=lambda item: (-item.score, -item.candidate.retention, item.candidate.sentence_hash))
    # Cap at 2 sentences per single book so multiple sources stay balanced.
    chosen: list[RecalledImpression] = []
    per_book: dict[str, int] = {}
    for item in scored:
        if len(chosen) >= max_items:
            break
        if item.candidate.kind == "book":
            count = per_book.get(item.candidate.title, 0)
            if count >= 2:
                continue
            per_book[item.candidate.title] = count + 1
        chosen.append(item)

    if record_cooldown and context_key and chosen:
        ring.record(context_key, [item.candidate.sentence_hash for item in chosen], now_ts=now_ts)
    return tuple(chosen)


def render_biomimetic_recall_block(impressions: Sequence[RecalledImpression]) -> str:
    """Render selected impressions into a compact Zone-C prompt block."""
    if not impressions:
        return ""
    lines = "\n".join(item.rendered_line for item in impressions)
    return f"\n\n【{BIOMIMETIC_RECALL_SECTION_TITLE}】\n{BIOMIMETIC_RECALL_INSTRUCTION}\n{lines}"


def slim_foreground_life_payload(
    payload: Any,
    *,
    dream_mode: str = "auto",
) -> Any:
    """Slim Zone-C ``role_life`` payloads without touching governed storage records.

    - Reading activities: strip internal offsets (``source_key``, ``start_offset``,
      ``end_offset``, ``text_length``, ``covers_source``, ``reflection_basis``)
      and long multi-sentence ``reflection`` dumps (> ``INLINE_REFLECTION_MAX_CHARS``
      chars, surfaced selectively via Zone-C biomimetic recall when topic-relevant).
      Short one-line receipt notes (<= 80 chars) and factual reading boundaries
      (``book_completed``, ``book_progress``, ``completed_at``, ``description``)
      stay intact.
    - Dreams (in ``auto`` / ``summary`` mode): preserve ``basis`` and the
      ``dream_fragment_projection``-filtered ``dream_fragments`` list while
      bounding overly verbose ``summary`` / ``body`` / ``afterglow`` text.
    """
    if not isinstance(payload, Mapping):
        return payload
    kind = payload.get("kind")

    if kind == "reading" or isinstance(payload.get("reading"), Mapping):
        slim = dict(payload)
        slim.pop("basis", None)
        planned_span = slim.get("planned_reading_span")
        if isinstance(planned_span, Mapping):
            cleaned_span = {
                k: v for k, v in planned_span.items()
                if k not in _STRIPPED_PLANNED_SPAN_KEYS
            }
            if cleaned_span:
                slim["planned_reading_span"] = cleaned_span
            else:
                slim.pop("planned_reading_span", None)
        reading = slim.get("reading")
        if isinstance(reading, Mapping):
            slim_reading = {}
            for k, v in reading.items():
                if k in _STRIPPED_READING_INTERNAL_KEYS:
                    continue
                if k == "reflection":
                    if isinstance(v, str) and len(v.strip()) > INLINE_REFLECTION_MAX_CHARS:
                        continue
                slim_reading[k] = v
            if reading.get("covers_source") and "book_completed" not in slim_reading:
                slim_reading["book_completed"] = True
            if slim_reading:
                slim["reading"] = slim_reading
            else:
                slim.pop("reading", None)
        return slim

    if kind == "dream":
        slim = dict(payload)
        if dream_mode in ("auto", "summary"):
            if slim.get("content_form") == "derived":
                summary = slim.get("summary")
                if isinstance(summary, str) and len(summary) > 140:
                    slim["summary"] = _truncate_excerpt(summary, max_chars=140)
            elif slim.get("content_form") in ("body", "excerpt"):
                body = slim.get("body")
                if isinstance(body, str) and len(body) > 160:
                    slim["body"] = _truncate_excerpt(body, max_chars=160)
                afterglow = slim.get("afterglow")
                if isinstance(afterglow, str) and len(afterglow) > 120:
                    slim["afterglow"] = _truncate_excerpt(afterglow, max_chars=120)
        return slim

    return payload


__all__ = [
    "BIOMIMETIC_RECALL_INSTRUCTION",
    "BIOMIMETIC_RECALL_SECTION_TITLE",
    "BOOK_HALF_LIFE_DAYS",
    "BiomimeticRecallCooldownRing",
    "DEFAULT_COOLDOWN_SECONDS",
    "DEFAULT_MAX_RECALL_ITEMS",
    "DREAM_HALF_LIFE_DAYS",
    "RECALL_CLARITY_LABELS",
    "RecallCandidate",
    "RecalledImpression",
    "clarity_label",
    "clarity_tier",
    "clear_default_cooldown_ring",
    "ebbinghaus_retention",
    "extract_recall_candidates",
    "format_impression_line",
    "get_default_cooldown_ring",
    "render_biomimetic_recall_block",
    "select_biomimetic_impressions",
    "slim_foreground_life_payload",
    "split_sentences",
]
