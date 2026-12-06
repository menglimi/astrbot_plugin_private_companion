"""Lightweight in-memory per-provider circuit breaker for background model tasks.

Only the background lane (and background semantic workers sharing the gateway
breaker) consults this breaker.

Two failure modes share one unified per-provider state table so no competing
counters can diverge:
- Transient failures (timeouts, socket drops, 408/429/5xx): require
  ``failure_threshold`` consecutive failures within ``failure_window_seconds``
  before soft-deprioritizing the provider for ``cooldown_seconds``, then admit
  one half-open probe to restore primary prompt-cache affinity.
- Permanent configuration errors (HTTP 401/403/404, deleted/unloaded provider,
  ``host_provider_changed`` / ``model_provider_unavailable``): open immediately
  on failure #1 with exponential cooldown (``permanent_base_cooldown_seconds``
  up to ``permanent_max_cooldown_seconds``), and close immediately whenever the
  routing/catalog ``signature`` changes after an operator saves a fix.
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
    permanent: bool = False
    reason: str = ""
    signature: str = ""
    consumer_signature: str = ""


class BackgroundProviderCircuitBreaker:
    """In-memory background-lane-only soft-deprioritization breaker."""

    def __init__(
        self,
        *,
        failure_threshold: int = 2,
        failure_window_seconds: float = 300.0,
        cooldown_seconds: float = 240.0,
        permanent_base_cooldown_seconds: float = 300.0,
        permanent_max_cooldown_seconds: float = 3600.0,
    ):
        if type(failure_threshold) is not int or failure_threshold < 1:
            raise ValueError("circuit breaker failure_threshold must be a positive integer")
        if failure_window_seconds <= 0 or cooldown_seconds <= 0:
            raise ValueError("circuit breaker window and cooldown must be positive")
        if permanent_base_cooldown_seconds <= 0 or permanent_max_cooldown_seconds < permanent_base_cooldown_seconds:
            raise ValueError("circuit breaker permanent cooldown bounds are invalid")
        self.failure_threshold = failure_threshold
        self.failure_window = timedelta(seconds=float(failure_window_seconds))
        self.cooldown = timedelta(seconds=float(cooldown_seconds))
        self.permanent_base_cooldown_seconds = float(permanent_base_cooldown_seconds)
        self.permanent_max_cooldown_seconds = float(permanent_max_cooldown_seconds)
        self._lock = RLock()
        self._states: dict[str, _ProviderCircuitState] = {}

    def _clear_if_recovered(self, provider_id: str, state: _ProviderCircuitState,
                            signature: str, consumer_signature: str = "") -> bool:
        routing_changed = signature and state.signature and state.signature != signature
        consumer_changed = (consumer_signature and state.consumer_signature
                            and state.consumer_signature != consumer_signature)
        if routing_changed or consumer_changed:
            self._states.pop(provider_id, None)
            return True
        return False

    def invalidate_if_signature_changed(self, signature: str) -> int:
        """Close all signature-tagged circuits whose saved routing/catalog signature changed."""
        if not signature:
            return 0
        removed = 0
        with self._lock:
            for provider_id in tuple(self._states):
                state = self._states.get(provider_id)
                if state is not None and state.signature and state.signature != signature:
                    self._states.pop(provider_id, None)
                    removed += 1
        return removed

    def reset(self, provider_id: str | None = None) -> None:
        """Clear one provider's circuit state, or all states when ``provider_id`` is None."""
        with self._lock:
            if provider_id is None:
                self._states.clear()
            else:
                self._states.pop(provider_id, None)

    def is_open(self, provider_id: str, *, at: datetime, signature: str = "",
                consumer_signature: str = "") -> bool:
        """Return True while ``provider_id`` is actively cooled down (and not recovered by signature)."""
        if not provider_id:
            return False
        with self._lock:
            state = self._states.get(provider_id)
            if state is None or state.opened_until is None:
                return False
            if self._clear_if_recovered(provider_id, state, signature, consumer_signature):
                return False
            return at < state.opened_until

    def prioritize(self, provider_entries, *, at: datetime, signature: str = ""):
        """Reorder ``((position, provider), ...)`` placing open circuits last.

        Returns ``(ordered_entries, probed_provider_ids)``. When every provider
        is currently open, preserves the original order so work is never dropped.
        """
        entries = tuple(provider_entries)
        if len(entries) <= 1:
            if len(entries) == 1 and signature:
                _, provider = entries[0]
                provider_id = provider.binding.provider
                with self._lock:
                    state = self._states.get(provider_id)
                    if state is not None:
                        self._clear_if_recovered(provider_id, state, signature)
            return entries, frozenset()
        healthy = []
        deprioritized = []
        probed = []
        with self._lock:
            for item in entries:
                _, provider = item
                provider_id = provider.binding.provider
                state = self._states.get(provider_id)
                if state is not None and self._clear_if_recovered(provider_id, state, signature):
                    state = None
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

    def record_success(self, provider_id: str, *, at: datetime | None = None) -> None:
        if not provider_id:
            return
        with self._lock:
            self._states.pop(provider_id, None)

    def record_failure(
        self,
        provider_id: str,
        *,
        at: datetime,
        immediate: bool = False,
        cooldown_seconds: float | None = None,
        reason: str = "",
        signature: str = "",
        consumer_signature: str = "",
        failure_threshold: int | None = None,
    ) -> bool:
        """Record one background failure; return True if circuit is open after this call.

        Transient failures use ``failure_threshold`` (default 2) and ``cooldown``
        (default 240s). Permanent config errors pass ``immediate=True`` to trip on
        the first failure with exponential backoff (5m -> 60m) and instant reset
        when ``signature`` changes.
        """
        if not provider_id:
            return False
        with self._lock:
            state = self._states.get(provider_id)
            if state is None or self._clear_if_recovered(provider_id, state, signature, consumer_signature):
                state = _ProviderCircuitState()
                self._states[provider_id] = state
            if consumer_signature:
                state.consumer_signature = consumer_signature

            if immediate:
                state.probe_in_flight = False
                state.consecutive_failures += 1
                if state.first_failure_at is None:
                    state.first_failure_at = at
                state.last_failure_at = at
                state.permanent = True
                if reason:
                    state.reason = reason
                if signature:
                    state.signature = signature
                if cooldown_seconds is not None and cooldown_seconds > 0:
                    delay = float(cooldown_seconds)
                else:
                    exponent = min(max(state.consecutive_failures - 1, 0), 6)
                    delay = min(
                        self.permanent_max_cooldown_seconds,
                        self.permanent_base_cooldown_seconds * (2 ** exponent),
                    )
                state.opened_until = at + timedelta(seconds=delay)
                return True

            threshold = self.failure_threshold if failure_threshold is None else max(1, int(failure_threshold))
            active_cooldown = (
                timedelta(seconds=float(cooldown_seconds))
                if cooldown_seconds is not None and cooldown_seconds > 0
                else self.cooldown
            )
            if state.probe_in_flight:
                state.probe_in_flight = False
                state.consecutive_failures += 1
                state.last_failure_at = at
                if reason:
                    state.reason = reason
                if signature:
                    state.signature = signature
                state.opened_until = at + active_cooldown
                return True
            if (state.first_failure_at is None
                    or state.last_failure_at is None
                    or (at - state.last_failure_at) > self.failure_window):
                state.consecutive_failures = 1
                state.first_failure_at = at
                state.last_failure_at = at
                state.opened_until = None
                state.permanent = False
            else:
                state.consecutive_failures += 1
                state.last_failure_at = at
            if reason:
                state.reason = reason
            if signature:
                state.signature = signature
            if state.consecutive_failures >= threshold:
                state.opened_until = at + active_cooldown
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

    def snapshot(self, provider_id: str, *, at: datetime, signature: str = "") -> dict[str, object]:
        """Return bounded, side-effect-free circuit state for diagnostics and tests."""
        with self._lock:
            state = self._states.get(provider_id)
            if state is None:
                return {"state": "closed", "consecutive_failures": 0, "probe_in_flight": False}
            if signature and state.signature and state.signature != signature:
                return {"state": "closed", "consecutive_failures": 0, "probe_in_flight": False}
            if state.opened_until is None:
                mode = "closed"
            elif at < state.opened_until:
                mode = "open"
            else:
                mode = "half_open"
            data: dict[str, object] = {
                "state": mode,
                "consecutive_failures": state.consecutive_failures,
                "probe_in_flight": state.probe_in_flight,
                "opened_until": state.opened_until.isoformat() if state.opened_until is not None else None,
            }
            if state.permanent:
                data["permanent"] = True
            if state.reason:
                data["reason"] = state.reason
            return data
