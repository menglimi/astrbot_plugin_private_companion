"""Soft-eviction and favorite lock protection for the reaction sticker library.

Pure-domain module (zero AstrBot / host imports). Mirrors ``style_eviction.py``
with a reversible three-layer protection shield when automatic sticker
collection hits ``max_active_limit``:

1. **Explicit lock protection** (``locked = True``): NEVER evicted under any
   circumstance.
2. **Newbie grace period** (default 14 days since creation/import): newly
   collected stickers get a fair trial window before becoming eviction
   candidates.
3. **LRU / low-use ordering with positive-affinity preference**: among
   unprotected stickers, never-used and lowest-use / oldest-used stickers are
   soft-archived first (``enabled = 0``, ``archived_reason = 'auto_soft_evict'``),
   preserving images & metadata for one-click restoration.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from typing import Any


DEFAULT_REACTION_NEWBIE_SHIELD_DAYS = 14
DEFAULT_REACTION_MAX_ACTIVE = 300
MIN_REACTION_MAX_ACTIVE = 0  # 0 = unlimited
MAX_REACTION_MAX_ACTIVE = 5000
AUTO_SOFT_EVICT_REASON = "auto_soft_evict"


@dataclass(frozen=True, slots=True)
class ReactionEvictionCandidate:
    """Evaluated sticker candidate for capacity soft-eviction."""

    item_id: str
    use_count: int
    last_used_at: float
    created_at: float
    affinity_score: int
    locked: bool
    protected_reason: str = ""

    @property
    def evictable(self) -> bool:
        return not self.protected_reason


@dataclass(frozen=True, slots=True)
class ReactionEvictionResult:
    """Summary of one atomic reaction library capacity enforcement pass."""

    active_before: int
    active_after: int
    max_active: int
    evicted_ids: tuple[str, ...] = ()
    locked_skipped: int = 0
    grace_skipped: int = 0

    @property
    def evicted_count(self) -> int:
        return len(self.evicted_ids)


def select_soft_eviction_candidates(
    entries: Sequence[Mapping[str, Any]],
    *,
    max_active: int,
    now: float,
    grace_days: int = DEFAULT_REACTION_NEWBIE_SHIELD_DAYS,
    exclude_ids: Collection[str] = (),
) -> tuple[tuple[str, ...], int, int]:
    """Deterministically select unlocked low-use/LRU stickers to soft-archive.

    Returns ``(evict_ids, locked_skipped, grace_skipped)``.
    """
    cap = max(0, int(max_active))
    if cap <= 0 or len(entries) <= cap:
        return (), 0, 0
    needed = len(entries) - cap
    excluded = {str(item_id) for item_id in (exclude_ids or ()) if str(item_id)}
    grace_cutoff = float(now) - max(0, int(grace_days)) * 86400.0

    locked_skipped = 0
    grace_skipped = 0
    evictable: list[ReactionEvictionCandidate] = []

    for row in entries:
        item_id = str(row.get("id") or "").strip()
        if not item_id or item_id in excluded:
            continue
        locked = bool(row.get("locked"))
        if locked:
            locked_skipped += 1
            continue
        created_at = float(row.get("created_at") or 0.0)
        if grace_days > 0 and created_at > 0.0 and created_at >= grace_cutoff:
            grace_skipped += 1
            continue
        use_count = max(0, int(row.get("use_count") or 0))
        last_used_at = float(row.get("last_used_at") or 0.0)
        affinity_score = int(row.get("affinity_score") or 0)
        evictable.append(
            ReactionEvictionCandidate(
                item_id=item_id,
                use_count=use_count,
                last_used_at=last_used_at,
                created_at=created_at,
                affinity_score=affinity_score,
                locked=False,
            )
        )

    # Lowest affinity (disliked < 0 first, then neutral 0, then liked > 0) -> lowest use_count -> oldest last_used_at -> oldest created_at -> item_id
    evictable.sort(
        key=lambda c: (
            c.affinity_score,
            c.use_count,
            c.last_used_at,
            c.created_at,
            c.item_id,
        )
    )
    chosen = tuple(candidate.item_id for candidate in evictable[:needed])
    return chosen, locked_skipped, grace_skipped


def enforce_reaction_library_capacity(
    store: Any,
    owner: str,
    *,
    max_active: int,
    now: float,
    grace_days: int = DEFAULT_REACTION_NEWBIE_SHIELD_DAYS,
    exclude_ids: Collection[str] = (),
) -> ReactionEvictionResult:
    """Atomically soft-archive unlocked low-use stickers when active count exceeds ``max_active``."""
    cap = max(0, int(max_active))
    stats_fn = getattr(store, "list_active_reaction_usage_stats", None)
    if cap <= 0 or not callable(stats_fn):
        return ReactionEvictionResult(active_before=0, active_after=0, max_active=cap)

    entries = list(stats_fn(owner))
    active_before = len(entries)
    if active_before <= cap:
        return ReactionEvictionResult(
            active_before=active_before,
            active_after=active_before,
            max_active=cap,
        )

    evict_ids, locked_skipped, grace_skipped = select_soft_eviction_candidates(
        entries,
        max_active=cap,
        now=now,
        grace_days=grace_days,
        exclude_ids=exclude_ids,
    )
    archived: list[str] = []
    if evict_ids:
        batch_archive = getattr(store, "soft_archive_reactions_atomic", None)
        if callable(batch_archive):
            archived = list(
                batch_archive(
                    owner,
                    evict_ids,
                    reason=AUTO_SOFT_EVICT_REASON,
                    now=float(now),
                )
            )
        else:
            single_archive = getattr(store, "soft_archive_reaction", None)
            if callable(single_archive):
                for item_id in evict_ids:
                    if single_archive(owner, item_id, reason=AUTO_SOFT_EVICT_REASON, now=float(now)):
                        archived.append(item_id)

    return ReactionEvictionResult(
        active_before=active_before,
        active_after=max(0, active_before - len(archived)),
        max_active=cap,
        evicted_ids=tuple(archived),
        locked_skipped=locked_skipped,
        grace_skipped=grace_skipped,
    )


__all__ = [
    "AUTO_SOFT_EVICT_REASON",
    "DEFAULT_REACTION_MAX_ACTIVE",
    "DEFAULT_REACTION_NEWBIE_SHIELD_DAYS",
    "MAX_REACTION_MAX_ACTIVE",
    "MIN_REACTION_MAX_ACTIVE",
    "ReactionEvictionCandidate",
    "ReactionEvictionResult",
    "enforce_reaction_library_capacity",
    "select_soft_eviction_candidates",
]
