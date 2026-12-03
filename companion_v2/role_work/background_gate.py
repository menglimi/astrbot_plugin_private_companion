"""Authoritative background state-maintenance gate with regex fallback.

When the foreground Main LLM emits ``state_delta`` in its trailing ``<pc_meta>``
block, ``state_delta["needs_maintain"]`` is strictly authoritative (0 extra LLM
calls): an explicit ``False`` overrides single-character ``STATE_CLUE_RE`` false
positives such as "热搜", "冷笑话", "客气", and "气象台", while an explicit
``True`` schedules state maintenance even without matching a static keyword.

Deterministic regex patterns (``STATE_TRANSITION_RE`` / ``STATE_CLUE_RE``) only
run as a fallback when no authoritative ``state_delta`` boolean was supplied.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
import re
from typing import Any


STATE_TRANSITION_RE = re.compile(
    r"(?:起床|醒来|刚醒|刚起|出门|到家|回来|回屋|回家|吃完|吃好|喝完|洗完|洗好|"
    r"晾完|晒完|做完|写完|忙完|下班|放学|下课|散完步|睡下|去睡|躺下|准备睡|去洗澡|洗漱)"
)

# Legacy fallback clue matcher for offline/no-meta paths; intentionally kept
# strictly below authoritative Main LLM ``state_delta.needs_maintain``.
STATE_CLUE_RE = re.compile(
    r"(?:累|困|饿|冷|热|忙|闲|烦|气|哭|难过|开心|头疼|发烧|感冒|生病|舒服)"
)


@dataclass(frozen=True)
class StateMaintainGateDecision:
    should_run: bool
    reason: str
    source: str
    mood_shift: str = ""
    activity: str = ""


def _bounded_str(value: Any, limit: int = 160) -> str:
    if not isinstance(value, str):
        return ""
    return " ".join(value.split())[:limit]


def evaluate_state_maintain_gate(
    *,
    text: str = "",
    state_delta: Mapping[str, Any] | None = None,
    force: bool = False,
    include_clues: bool = True,
) -> StateMaintainGateDecision:
    """Decide whether a turn warrants scheduling ``role.state.maintain``.

    Priority:
    1. ``force=True`` -> run immediately.
    2. Authoritative ``state_delta["needs_maintain"]`` boolean from trailing
       ``<pc_meta>`` -> strictly trusted over any regex clue/transition match.
    3. Fallback regex scan (``STATE_TRANSITION_RE``, then optional ``STATE_CLUE_RE``)
       only when ``state_delta`` did not provide a boolean ``needs_maintain``.
    """
    if force:
        return StateMaintainGateDecision(True, "force", "force")

    if isinstance(state_delta, Mapping):
        needs = state_delta.get("needs_maintain")
        mood_shift = _bounded_str(state_delta.get("mood_shift"))
        activity = _bounded_str(state_delta.get("activity"))
        if type(needs) is bool:
            if not needs:
                return StateMaintainGateDecision(
                    should_run=False,
                    reason="state_delta_false",
                    source="trailing_meta",
                )
            return StateMaintainGateDecision(
                should_run=True,
                reason="state_delta_true",
                source="trailing_meta",
                mood_shift=mood_shift,
                activity=activity,
            )

    if isinstance(text, str) and text.strip():
        if STATE_TRANSITION_RE.search(text):
            return StateMaintainGateDecision(True, "state_transition_re", "heuristic")
        if include_clues and STATE_CLUE_RE.search(text):
            return StateMaintainGateDecision(True, "state_clue_re", "heuristic")

    return StateMaintainGateDecision(False, "no_signal", "heuristic")


def should_run_state_maintain(
    *,
    text: str = "",
    state_delta: Mapping[str, Any] | None = None,
    force: bool = False,
    include_clues: bool = True,
) -> bool:
    """Boolean convenience wrapper around :func:`evaluate_state_maintain_gate`."""
    return evaluate_state_maintain_gate(
        text=text,
        state_delta=state_delta,
        force=force,
        include_clues=include_clues,
    ).should_run


__all__ = [
    "STATE_CLUE_RE",
    "STATE_TRANSITION_RE",
    "StateMaintainGateDecision",
    "evaluate_state_maintain_gate",
    "should_run_state_maintain",
]
