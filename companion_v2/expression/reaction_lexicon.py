"""Embedding Semantic Prototype emotion cluster matcher for reaction lookup.

Replaces the legacy 83-word hand-maintained ``CLUSTERS`` synonym dictionary and
``NEGATION`` regex with zero-LLM ``<0.3 ms`` normalized centroid routing via
:class:`companion_v2.decision.prototype_router.SemanticPrototypeRouter`.

When an embedding prototype router and vectors are available, both the query and
candidate reaction descriptions are projected onto the 10 canonical emotion
prototype centroids with Fail-Open threshold ``tau = 0.62``. When vectors are
absent, this module strictly Fails Open (returning empty cluster matches) rather
than guessing from brittle Chinese keyword tables.
"""

from __future__ import annotations

import re
from typing import Any

from companion_v2.decision.prototype_router import (
    DEFAULT_PROTOTYPE_THRESHOLD,
    REACTION_EMOTION_ROUTES,
    SemanticPrototypeRouter,
)
from companion_v2.memory.search import terms


EMOTION_PROTOTYPE_NAMES: tuple[str, ...] = tuple(route.name for route in REACTION_EMOTION_ROUTES)
_DEFAULT_ROUTER: SemanticPrototypeRouter | None = None


def set_default_reaction_router(router: SemanticPrototypeRouter | None) -> None:
    """Install (or clear) the active embedding-backed emotion prototype router."""
    global _DEFAULT_ROUTER
    _DEFAULT_ROUTER = router


def get_default_reaction_router() -> SemanticPrototypeRouter | None:
    """Return the active embedding-backed emotion prototype router, if built."""
    return _DEFAULT_ROUTER


def normalize(value: Any) -> str:
    """Keep word characters only, case-folded."""
    return re.sub(r"[\W_]+", "", str(value or "").casefold())


def match_emotion_clusters(
    vector: Any,
    *,
    router: SemanticPrototypeRouter | None = None,
    threshold: float = DEFAULT_PROTOTYPE_THRESHOLD,
    top_k: int = 2,
) -> frozenset[str]:
    """Match an embedding vector against the 10 emotion centroids in ``<0.3 ms``."""
    active_router = router if router is not None else _DEFAULT_ROUTER
    if active_router is None or not active_router.is_ready or vector is None:
        return frozenset()
    hits = active_router.top_k_vectors(vector, k=top_k, threshold=threshold)
    return frozenset(name for name, _score in hits)


def clusters(
    value: Any,
    *,
    vector: Any = None,
    router: SemanticPrototypeRouter | None = None,
    threshold: float = DEFAULT_PROTOTYPE_THRESHOLD,
) -> frozenset[str]:
    """Return emotion clusters strictly from embedding prototype similarity (Fail-Open)."""
    del value
    return match_emotion_clusters(vector, router=router, threshold=threshold)


def shared_clusters(
    query: Any,
    document: Any,
    *,
    query_vector: Any = None,
    document_vector: Any = None,
    router: SemanticPrototypeRouter | None = None,
    threshold: float = DEFAULT_PROTOTYPE_THRESHOLD,
) -> tuple[str, ...]:
    """Emotion clusters shared between query & document via normalized prototype vectors.

    Avoids double-scoring exact lexical matches and strictly Fails Open to ``()``
    when embedding vectors or a built prototype router are unavailable.
    """
    query_text = normalize(query)
    document_text = normalize(document)
    if not query_text or not document_text or query_text == document_text:
        return ()
    active_router = router if router is not None else _DEFAULT_ROUTER
    if active_router is None or not active_router.is_ready:
        return ()
    if query_vector is None or document_vector is None:
        return ()
    q_clusters = match_emotion_clusters(query_vector, router=active_router, threshold=threshold)
    if not q_clusters:
        return ()
    d_clusters = match_emotion_clusters(document_vector, router=active_router, threshold=threshold)
    return tuple(sorted(q_clusters & d_clusters))


shared_clusters.is_active = lambda: _DEFAULT_ROUTER is not None and bool(_DEFAULT_ROUTER.is_ready)


def query_terms(value: Any) -> tuple[str, ...]:
    """Clean deduplicated search bigrams without any hand-maintained synonym table."""
    return tuple(dict.fromkeys(terms(value)))


__all__ = [
    "EMOTION_PROTOTYPE_NAMES",
    "REACTION_EMOTION_ROUTES",
    "clusters",
    "get_default_reaction_router",
    "match_emotion_clusters",
    "normalize",
    "query_terms",
    "set_default_reaction_router",
    "shared_clusters",
]
