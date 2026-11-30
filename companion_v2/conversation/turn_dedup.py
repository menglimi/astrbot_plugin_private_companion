"""Pure intra-turn assistant segment deduplication and cumulative snapshot folding.

AstrBot segmented replies, voice playback, and end-of-turn ``sent_core_text()``
callbacks can record both individual bubbles (``Seg1``, ``Seg2``) and cumulative
snapshots (``Seg1\\nSeg2``) under the same ``turn_id``.  This module provides
read-side folding shared by ``private_history`` and ``private_reply_context`` so
one logical turn never inflates history round budgets or repeats its own text
while immutable source records remain untouched.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import TypeVar

T = TypeVar("T")

INTRA_TURN_DUPLICATE_MIN_CHARS = 16
CUMULATIVE_PREFIX_MIN_CHARS = 8


def _normalized_lines(text: str) -> tuple[str, ...]:
    if not isinstance(text, str):
        return ()
    return tuple(line.strip() for line in text.splitlines() if line.strip())


def _normalized_inline(text: str) -> str:
    if not isinstance(text, str):
        return ""
    return " ".join(text.split())


def _is_subsumed_parts(
    a_lines: tuple[str, ...],
    a_norm: str,
    b_lines: tuple[str, ...],
    b_norm: str,
    min_prefix_chars: int,
) -> bool:
    if not a_lines or not b_lines:
        return False
    if len(a_lines) < len(b_lines):
        span = len(a_lines)
        if any(b_lines[idx:idx + span] == a_lines for idx in range(len(b_lines) - span + 1)):
            return True
    return (
        len(a_norm) >= min_prefix_chars
        and len(b_norm) > len(a_norm)
        and b_norm.startswith(a_norm)
    )


def is_subsumed_by(
    earlier_text: str,
    superset_text: str,
    *,
    min_prefix_chars: int = CUMULATIVE_PREFIX_MIN_CHARS,
) -> bool:
    """Return True when ``earlier_text`` is strictly contained in ``superset_text``.

    Matches either a strict contiguous line-subsequence (covering ``Seg1``,
    ``Seg2``, and ``Seg1\\nSeg2`` joined with newlines regardless of line length)
    or a strict normalized prefix for inline streaming snapshots whose length is
    at least ``min_prefix_chars``.
    """
    return _is_subsumed_parts(
        _normalized_lines(earlier_text),
        _normalized_inline(earlier_text),
        _normalized_lines(superset_text),
        _normalized_inline(superset_text),
        min_prefix_chars,
    )


def is_substantial_duplicate(
    first_text: str,
    second_text: str,
    *,
    min_exact_chars: int = INTRA_TURN_DUPLICATE_MIN_CHARS,
) -> bool:
    """Return True when two assistant segments carry the same substantial lines."""
    lines_a = _normalized_lines(first_text)
    if not lines_a or lines_a != _normalized_lines(second_text):
        return False
    return len(_normalized_inline(first_text)) >= min_exact_chars


def collapse_turn_assistant_items(
    items: Sequence[T],
    *,
    text_of: Callable[[T], str],
    min_exact_chars: int = INTRA_TURN_DUPLICATE_MIN_CHARS,
    min_prefix_chars: int = CUMULATIVE_PREFIX_MIN_CHARS,
) -> list[T]:
    """Fold cumulative snapshots and substantial duplicates inside one turn.

    Preserves original item objects and chronological order without mutating
    inputs.  When two items carry identical normalized lines and meet
    ``min_exact_chars``, the earlier item is retained; when one item is strictly
    subsumed by a longer item in the same turn, the longer superset is retained.
    """
    if len(items) <= 1:
        return list(items)

    entries = []
    for index, item in enumerate(items):
        text = text_of(item)
        entries.append((index, item, _normalized_lines(text), _normalized_inline(text)))

    kept: list[T] = []
    for idx_a, item_a, lines_a, norm_a in entries:
        dropped = False
        for idx_b, _, lines_b, norm_b in entries:
            if idx_a == idx_b:
                continue
            if len(norm_b) > len(norm_a) and _is_subsumed_parts(
                lines_a, norm_a, lines_b, norm_b, min_prefix_chars
            ):
                dropped = True
                break
            if (
                idx_b < idx_a
                and lines_a
                and lines_a == lines_b
                and len(norm_a) >= min_exact_chars
            ):
                dropped = True
                break
        if not dropped:
            kept.append(item_a)
    return kept
