"""Nightly background task burst coalescer for shared-prefix KV cache warmth.

Nightly reflection/writing tasks (``role.self_review``, ``role.journal.diary``,
``role.journal.dream``, ``role.growth.progress``) share the same ~17 KB role
system prefix and read-only daily evidence. When scheduled independently or
concurrently, parallel cold prefills miss each other's cache writes and gaps
longer than the provider's implicit cache TTL (~5 min) reset the prefix cache.

``NightBurstCoalescer`` serializes sibling nightly tasks per role inside a
tight 60-second warm-cache window:
- At most one nightly task per ``role_key`` executes at a time so task #1
  warms the provider's prefix cache before task #2 starts.
- When task #1 finishes, ``release_slot`` opens a 60-second burst window and
  signals waiting sibling tasks to run immediately back-to-back on the same
  warm provider route.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from threading import RLock


NIGHT_BURST_WINDOW_SECONDS = 60.0
NIGHT_BURST_TASK_KINDS: frozenset[str] = frozenset({
    "role.self_review",
    "role.journal.diary",
    "role.journal.dream",
    "role.growth.progress",
})
NIGHT_BURST_ORDER: tuple[str, ...] = (
    "role.self_review",
    "role.journal.diary",
    "role.journal.dream",
    "role.growth.progress",
)


@dataclass
class _RoleBurstState:
    active_kind: str = ""
    active_since: datetime | None = None
    burst_until: datetime | None = None
    warm_provider_id: str = ""
    waiting_kinds: set[str] = field(default_factory=set)


class NightBurstCoalescer:
    """Thread-safe per-role serializer and warm-cache affinity tracker for nightly tasks."""

    def __init__(self, *, burst_window_seconds: float = NIGHT_BURST_WINDOW_SECONDS) -> None:
        if burst_window_seconds <= 0:
            raise ValueError("burst_window_seconds must be positive")
        self.burst_window = timedelta(seconds=float(burst_window_seconds))
        self._lock = RLock()
        self._roles: dict[str, _RoleBurstState] = {}

    def try_acquire(
        self,
        role_key: str,
        task_kind: str,
        *,
        at: datetime,
        provider_id: str = "",
    ) -> tuple[bool, str]:
        """Attempt to claim the per-role nightly burst slot for ``task_kind``.

        Returns ``(acquired, reason)``. When another nightly task is already
        active for ``role_key``, registers ``task_kind`` in ``waiting_kinds``
        so it is woken immediately once the active task warms the cache and
        releases the slot.
        """
        if not role_key or task_kind not in NIGHT_BURST_TASK_KINDS:
            return True, "non_burst_task"
        with self._lock:
            state = self._roles.setdefault(role_key, _RoleBurstState())
            if state.active_kind and state.active_kind != task_kind:
                state.waiting_kinds.add(task_kind)
                return False, f"waiting_for:{state.active_kind}"
            state.active_kind = task_kind
            state.active_since = at
            state.waiting_kinds.discard(task_kind)
            if provider_id:
                state.warm_provider_id = provider_id
            warm_hit = state.burst_until is not None and at <= state.burst_until
            return True, ("burst_warm_hit" if warm_hit else "burst_leader")

    def release(
        self,
        role_key: str,
        task_kind: str,
        *,
        at: datetime,
        provider_id: str = "",
    ) -> bool:
        """Release the active nightly slot and arm the 60s warm-cache burst window.

        Returns True when at least one sibling nightly task is waiting and
        should be woken immediately.
        """
        if not role_key or task_kind not in NIGHT_BURST_TASK_KINDS:
            return False
        with self._lock:
            state = self._roles.get(role_key)
            if state is None:
                return False
            if state.active_kind == task_kind:
                state.active_kind = ""
                state.active_since = None
            state.burst_until = at + self.burst_window
            if provider_id:
                state.warm_provider_id = provider_id
            return bool(state.waiting_kinds)

    def warm_provider_for(self, role_key: str, *, at: datetime) -> str:
        """Return the warm provider id while inside the active 60s burst window."""
        if not role_key:
            return ""
        with self._lock:
            state = self._roles.get(role_key)
            if state is None or state.burst_until is None or at > state.burst_until:
                return ""
            return state.warm_provider_id

    def is_busy(self, role_key: str, task_kind: str = "") -> bool:
        """Return True when another nightly task currently owns ``role_key``."""
        if not role_key:
            return False
        with self._lock:
            state = self._roles.get(role_key)
            if state is None or not state.active_kind:
                return False
            if task_kind and state.active_kind == task_kind:
                return False
            return True

    def next_waiting(self, role_key: str) -> str:
        """Return the highest-priority waiting nightly task kind for ``role_key``."""
        with self._lock:
            state = self._roles.get(role_key)
            if state is None or not state.waiting_kinds:
                return ""
            for kind in NIGHT_BURST_ORDER:
                if kind in state.waiting_kinds:
                    return kind
            return sorted(state.waiting_kinds)[0]

    def snapshot(self, role_key: str, *, at: datetime) -> dict[str, object]:
        with self._lock:
            state = self._roles.get(role_key)
            if state is None:
                return {
                    "active_kind": None,
                    "burst_warm": False,
                    "warm_provider_id": "",
                    "waiting_kinds": [],
                }
            warm = state.burst_until is not None and at <= state.burst_until
            return {
                "active_kind": state.active_kind or None,
                "burst_warm": warm,
                "warm_provider_id": state.warm_provider_id if warm else "",
                "waiting_kinds": sorted(state.waiting_kinds),
            }
