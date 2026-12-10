"""Bounded reads of a confirmed backend task; WebSocket-first + exponential backoff."""
from __future__ import annotations

import asyncio
from datetime import datetime

from .owner import checked
from .types import NativeImageError

DEFAULT_BACKOFF_FACTOR = 1.5
DEFAULT_MAX_INTERVAL_SECONDS = 2.5


def deadline_timestamp(value: str) -> float:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            raise ValueError("deadline needs timezone")
        return parsed.timestamp()
    except (TypeError, ValueError, OverflowError) as exc:
        raise NativeImageError("invalid_native_deadline") from exc


async def wait_for_output(
    owner,
    operation,
    *,
    authorize,
    deadline: float,
    budget_seconds: float,
    interval_seconds: float,
    now,
    monotonic,
    sleep,
    backoff_factor: float = DEFAULT_BACKOFF_FACTOR,
    max_interval_seconds: float = DEFAULT_MAX_INTERVAL_SECONDS,
):
    until = monotonic() + budget_seconds
    locator = operation.get("locator") if isinstance(operation, dict) else None
    backend = getattr(owner, "backend", None)
    ws_waiter = getattr(backend, "wait_for_locator", None)

    # 1. WebSocket-first path for ComfyUI: wakes immediately on executed/execution_error
    #    with zero HTTP polling overhead. Falls back smoothly if WS is unsupported.
    if (
        operation["state"] == "pending"
        and isinstance(locator, dict)
        and locator.get("backend") == "comfyui"
        and callable(ws_waiter)
    ):
        remaining = min(until - monotonic(), deadline - now())
        if remaining > 0:
            await checked(authorize)

            async def _ws_authorize():
                await checked(authorize)

            try:
                await asyncio.wait_for(
                    ws_waiter(dict(locator), _ws_authorize, timeout_seconds=remaining),
                    timeout=remaining,
                )
            except (TimeoutError, asyncio.TimeoutError):
                pass
            except asyncio.CancelledError:
                raise
            except Exception:
                pass

    # 2. Bounded recovery & exponential-backoff HTTP polling fallback.
    current_delay = max(0.0, float(interval_seconds))
    delay_ceiling = max(current_delay, float(max_interval_seconds))
    factor = max(1.0, float(backoff_factor))

    while operation["state"] == "pending":
        remaining = min(until - monotonic(), deadline - now())
        if remaining <= 0:
            break
        await checked(authorize)
        try:
            current = await asyncio.wait_for(
                owner.recover(operation["scope"], operation["id"], authorize=authorize),
                timeout=remaining,
            )
        except TimeoutError:
            # Keep the original locator and operation. The cancelled read does
            # not imply a new generation or a definitive backend failure.
            break
        operation = current
        if operation["state"] != "pending":
            break
        remaining = min(until - monotonic(), deadline - now())
        if remaining <= 0:
            break
        await sleep(min(current_delay, remaining))
        if current_delay < delay_ceiling:
            current_delay = min(delay_ceiling, current_delay * factor)
    return operation
