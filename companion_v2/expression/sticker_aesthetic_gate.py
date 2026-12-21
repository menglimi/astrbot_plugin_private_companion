"""Aesthetic alignment gate for ephemeral borrowed group stickers.

Pure domain module (zero host / AstrBot imports, zero hardcoded banned-meme
wordlists). Prevents a persona from blindly echoing off-brand or visually jarring
group-member memes by measuring pure vector cosine alignment against the persona's
own curated reaction-sticker centroid (and optional persona aesthetic anchor vector),
plus structural provenance checks when a borrowed image has no semantic verification.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
import math
from typing import Any


DEFAULT_POST_REPLY_STICKER_AESTHETIC_GATE_ENABLED = True
DEFAULT_POST_REPLY_STICKER_AESTHETIC_MIN_ALIGNMENT = 0.32
DEFAULT_UNVERIFIED_CONSENSUS_REUSE_MIN = 2

# Generic platform placeholders carry zero semantic information about what an image depicts.
_GENERIC_PLATFORM_SUMMARY_TOKENS = frozenset({
    "",
    "[动画表情]",
    "[表情]",
    "[图片]",
    "动画表情",
    "表情",
    "图片",
})


@dataclass(frozen=True)
class AestheticGateDecision:
    """Result of evaluating whether a borrowed group sticker matches a persona's aesthetic."""

    allowed: bool
    score: float
    reason: str
    basis: str = "none"
    item_id: str = ""


def _coerce_vector(raw: Any) -> tuple[float, ...] | None:
    if raw is None or isinstance(raw, (str, bytes, bytearray, Mapping)):
        return None
    if not isinstance(raw, Sequence):
        return None
    vals: list[float] = []
    for item in raw:
        if isinstance(item, bool) or not isinstance(item, (int, float)):
            return None
        f = float(item)
        if not math.isfinite(f):
            return None
        vals.append(f)
    if not vals:
        return None
    norm = math.sqrt(sum(v * v for v in vals))
    if norm <= 1e-12:
        return None
    return tuple(v / norm for v in vals)


def _cosine_similarity(a: tuple[float, ...], b: tuple[float, ...]) -> float:
    if len(a) != len(b) or not a:
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    return max(-1.0, min(1.0, float(dot)))


def _item_attr(item: Any, key: str, default: Any = None) -> Any:
    if isinstance(item, Mapping):
        return item.get(key, default)
    return getattr(item, key, default)


def _extract_candidate_vector(item: Any) -> tuple[float, ...] | None:
    for key in ("content_vector", "emotion_vector", "aesthetic_vector"):
        vec = _coerce_vector(_item_attr(item, key))
        if vec is not None:
            return vec
    return None


def _has_semantic_summary(summary: Any) -> bool:
    if not isinstance(summary, str):
        return False
    cleaned = " ".join(summary.split()).strip()
    if cleaned in _GENERIC_PLATFORM_SUMMARY_TOKENS:
        return False
    return len(cleaned) >= 2


def compute_persona_aesthetic_centroid(
    catalog_candidates: Sequence[Any] = (),
    *,
    persona_aesthetic_vector: Sequence[float] | None = None,
) -> tuple[float, ...] | None:
    """Compute a normalized aesthetic centroid from a persona's curated reaction stickers."""
    vectors: list[tuple[float, ...]] = []
    anchor = _coerce_vector(persona_aesthetic_vector)
    dim: int | None = len(anchor) if anchor is not None else None

    for item in catalog_candidates or ():
        vec = _extract_candidate_vector(item)
        if vec is None:
            continue
        if dim is None:
            dim = len(vec)
        if len(vec) != dim:
            continue
        vectors.append(vec)

    if not vectors and anchor is None:
        return None
    if not vectors:
        return anchor

    accum = [0.0] * len(vectors[0])
    for vec in vectors:
        for idx, val in enumerate(vec):
            accum[idx] += val
    count = float(len(vectors))
    cat_centroid = _coerce_vector([v / count for v in accum])
    if anchor is None:
        return cat_centroid
    if cat_centroid is None:
        return anchor
    # Blend curated catalog centroid and explicit persona aesthetic vector equally.
    blended = [(a + b) * 0.5 for a, b in zip(cat_centroid, anchor)]
    return _coerce_vector(blended) or cat_centroid


def evaluate_borrowed_sticker_aesthetics(
    borrowed_item: Any,
    *,
    persona_centroid: tuple[float, ...] | None = None,
    query_vector: Sequence[float] | None = None,
    has_curated_catalog: bool = False,
    min_alignment: float = DEFAULT_POST_REPLY_STICKER_AESTHETIC_MIN_ALIGNMENT,
    enabled: bool = DEFAULT_POST_REPLY_STICKER_AESTHETIC_GATE_ENABLED,
) -> AestheticGateDecision:
    """Evaluate one ephemeral borrowed group sticker against persona aesthetic harmony."""
    item_id = str(_item_attr(borrowed_item, "item_id") or _item_attr(borrowed_item, "id") or "")
    if not enabled:
        return AestheticGateDecision(allowed=True, score=1.0, reason="gate_disabled", basis="bypass", item_id=item_id)

    threshold = max(0.0, min(1.0, float(min_alignment)))
    cand_vec = _extract_candidate_vector(borrowed_item)
    q_vec = _coerce_vector(query_vector)
    centroid = _coerce_vector(persona_centroid)

    # 1. Pure vector alignment against persona centroid (and current turn query vector).
    if cand_vec is not None and (centroid is not None or q_vec is not None):
        scores: list[tuple[float, str]] = []
        if centroid is not None and len(centroid) == len(cand_vec):
            scores.append((_cosine_similarity(cand_vec, centroid), "persona_centroid"))
        if q_vec is not None and len(q_vec) == len(cand_vec):
            scores.append((_cosine_similarity(cand_vec, q_vec), "turn_query"))
        if scores:
            if len(scores) == 2:
                # Persona aesthetic consistency weighs more heavily (0.65) than momentary topic match (0.35).
                combined = round(scores[0][0] * 0.65 + scores[1][0] * 0.35, 6)
                basis = "persona_and_query_vector"
            else:
                combined = round(scores[0][0], 6)
                basis = scores[0][1]
            # Even if momentary query is high, reject strongly off-brand persona vectors.
            persona_score = scores[0][0] if scores[0][1] == "persona_centroid" else combined
            if persona_score < threshold or combined < threshold:
                return AestheticGateDecision(
                    allowed=False,
                    score=min(persona_score, combined),
                    reason="aesthetic_vector_mismatch",
                    basis=basis,
                    item_id=item_id,
                )
            return AestheticGateDecision(
                allowed=True,
                score=combined,
                reason="aesthetic_vector_aligned",
                basis=basis,
                item_id=item_id,
            )

    # 2. Structural unverified-image guard (zero wordlists):
    # When a borrowed group sticker has no semantic vector yet:
    # - If the persona already owns a curated sticker catalog, never blindly echo
    #   an uninspected meme lacking both vector and semantic caption.
    # - Without a curated catalog, allow only semantically described stickers or
    #   memes validated by group consensus (reuse_count >= 2).
    summary = _item_attr(borrowed_item, "summary", "")
    reuse_count = int(_item_attr(borrowed_item, "reuse_count", 1) or 1)
    has_caption = _has_semantic_summary(summary)

    if has_curated_catalog:
        if has_caption and reuse_count >= DEFAULT_UNVERIFIED_CONSENSUS_REUSE_MIN:
            return AestheticGateDecision(
                allowed=True,
                score=0.55,
                reason="curated_catalog_consensus_caption_pass",
                basis="structural_consensus",
                item_id=item_id,
            )
        return AestheticGateDecision(
            allowed=False,
            score=0.0,
            reason="unverified_borrowed_sticker_blocked",
            basis="structural_guard",
            item_id=item_id,
        )

    if has_caption or reuse_count >= DEFAULT_UNVERIFIED_CONSENSUS_REUSE_MIN:
        return AestheticGateDecision(
            allowed=True,
            score=0.50 if has_caption else 0.45,
            reason="structural_consensus_pass",
            basis="structural_consensus",
            item_id=item_id,
        )
    return AestheticGateDecision(
        allowed=False,
        score=0.0,
        reason="unverified_single_occurrence_blocked",
        basis="structural_guard",
        item_id=item_id,
    )


def filter_aesthetically_aligned_borrowed_stickers(
    borrowed_items: Sequence[Any],
    *,
    catalog_candidates: Sequence[Any] = (),
    persona_aesthetic_vector: Sequence[float] | None = None,
    query_vector: Sequence[float] | None = None,
    min_alignment: float = DEFAULT_POST_REPLY_STICKER_AESTHETIC_MIN_ALIGNMENT,
    enabled: bool = DEFAULT_POST_REPLY_STICKER_AESTHETIC_GATE_ENABLED,
) -> tuple[tuple[Any, ...], tuple[AestheticGateDecision, ...]]:
    """Filter borrowed group stickers to those harmonizing with the persona's aesthetic."""
    if not borrowed_items:
        return (), ()
    if not enabled:
        decisions = tuple(
            AestheticGateDecision(
                allowed=True,
                score=1.0,
                reason="gate_disabled",
                basis="bypass",
                item_id=str(_item_attr(item, "item_id") or _item_attr(item, "id") or ""),
            )
            for item in borrowed_items
        )
        return tuple(borrowed_items), decisions

    has_curated = bool(catalog_candidates)
    centroid = compute_persona_aesthetic_centroid(
        catalog_candidates,
        persona_aesthetic_vector=persona_aesthetic_vector,
    )
    kept: list[Any] = []
    decisions: list[AestheticGateDecision] = []
    for item in borrowed_items:
        dec = evaluate_borrowed_sticker_aesthetics(
            item,
            persona_centroid=centroid,
            query_vector=query_vector,
            has_curated_catalog=has_curated,
            min_alignment=min_alignment,
            enabled=enabled,
        )
        decisions.append(dec)
        if dec.allowed:
            kept.append(item)
    return tuple(kept), tuple(decisions)
