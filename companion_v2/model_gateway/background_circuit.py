"""Lightweight in-memory per-provider circuit breaker for background model tasks.

Only the background lane consults this breaker. When a provider suffers repeated
consecutive timeouts, socket drops, or transient 429/5xx failures within a short
window, subsequent background tasks soft-deprioritize it behind healthy fallbacks
for a brief cooldown, then allow one half-open probe to restore primary prompt-cache
affinity as soon as the endpoint recovers.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from threading import RLock


@dataclass
class _ProviderCircuitState:
    consecutive_failures: int = 0
    first_failure_at: datetime | None = None
    last_failure_at: datetime | None = None
    opened_until: datetime | None = None
    probe_in_flight: bool = False


class BackgroundProviderCircuitBreaker:
    """In-memory background-lane-only soft-deprioritization breaker."""

    def __init__(
        self,
        *,
        failure_threshold: int = 2,
        failure_window_seconds: float = 300.0,
        cooldown_seconds: float = 240.0,
    ):
        if type(failure_threshold) is not int or failure_threshold < 1:
            raise ValueError("circuit breaker failure_threshold must be a positive integer")
        if failure_window_seconds <= 0 or cooldown_seconds <= 0:
            raise ValueError("circuit breaker window and cooldown must be positive")
        self.failure_threshold = failure_threshold
        self.failure_window = timedelta(seconds=float(failure_window_seconds))
        self.cooldown = timedelta(seconds=float(cooldown_seconds))
        self._lock = RLock()
        self._states: dict[str, _ProviderCircuitState] = {}

    def prioritize(self, provider_entries, *, at: datetime):
        """Reorder ``((position, provider), ...)`` placing open circuits last.

        Returns ``(ordered_entries, probed_provider_ids)``. When every provider
        is currently open, preserves the original order so work is never dropped.
        """
        entries = tuple(provider_entries)
        if len(entries) <= 1:
            return entries, frozenset()
        healthy = []
        deprioritized = []
        probed = []
        with self._lock:
            for item in entries:
                _, provider = item
                provider_id = provider.binding.provider
                state = self._states.get(provider_id)
                if state is None or state.opened_until is None:
                    healthy.append(item)
                    continue
                if at < state.opened_until:
                    deprioritized.append(item)
                    continue
                # Cooldown expired: allow exactly one half-open probe at a time.
                if not state.probe_in_flight:
                    state.probe_in_flight = True
                    probed.append(provider_id)
                    healthy.append(item)
                else:
                    deprioritized.append(item)
        if not healthy:
            return entries, frozenset()
        return tuple(healthy + deprioritized), frozenset(probed)

    def record_success(self, provider_id: str, *, at: datetime) -> None:
        if not provider_id:
            return
        with self._lock:
            self._states.pop(provider_id, None)

    def record_failure(self, provider_id: str, *, at: datetime) -> bool:
        """Record one background timeout/5xx/transport failure; return True if circuit opened."""
        if not provider_id:
            return False
        with self._lock:
            state = self._states.get(provider_id)
            if state is None:
                state = _ProviderCircuitState()
                self._states[provider_id] = state
            if state.probe_in_flight:
                state.probe_in_flight = False
                state.consecutive_failures += 1
                state.last_failure_at = at
                state.opened_until = at + self.cooldown
                return True
            if (state.first_failure_at is None
                    or state.last_failure_at is None
                    or (at - state.last_failure_at) > self.failure_window):
                state.consecutive_failures = 1
                state.first_failure_at = at
                state.last_failure_at = at
                state.opened_until = None
            else:
                state.consecutive_failures += 1
                state.last_failure_at = at
            if state.consecutive_failures >= self.failure_threshold:
                state.opened_until = at + self.cooldown
                return True
            return False

    def release_probe(self, provider_id: str) -> None:
        """Release an unfinished half-open probe slot (e.g. cancelled or preflight error)."""
        if not provider_id:
            return
        with self._lock:
            state = self._states.get(provider_id)
            if state is not None and state.probe_in_flight:
                state.probe_in_flight = False

    def snapshot(self, provider_id: str, *, at: datetime) -> dict[str, object]:
        """Return bounded, side-effect-free circuit state for diagnostics and tests."""
        with self._lock:
            state = self._states.get(provider_id)
            if state is None:
                return {"state": "closed", "consecutive_failures": 0, "probe_in_flight": False}
            if state.opened_until is None:
                mode = "closed"
            elif at < state.opened_until:
                mode = "open"
            else:
                mode = "half_open"
            return {
                "state": mode,
                "consecutive_failures": state.consecutive_failures,
                "probe_in_flight": state.probe_in_flight,
                "opened_until": state.opened_until.isoformat() if state.opened_until is not None else None,
            }
