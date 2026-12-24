"""Host-facing alias for the shared external ownership ledger."""

from __future__ import annotations

import asyncio
from collections.abc import Mapping
from inspect import isawaitable
import logging

from companion_v2.external_ownership import (
    KINDS, SCHEDULE_API_VERSION, STATE_API_VERSION, ExternalOwnershipError,
    ExternalOwnershipRegistry, registry_for,
)

logger = logging.getLogger(__name__)
_BACKGROUND_TASKS: set[asyncio.Task] = set()


def _reap_room_hint_task(done: asyncio.Task, *, provider_id: str) -> None:
    _BACKGROUND_TASKS.discard(done)
    if done.cancelled():
        return
    exc = done.exception()
    if exc is not None:
        logger.debug(
            "[CompanionV2] 外部世界 room_hint 异步转发失败 provider=%s error_type=%s",
            provider_id,
            type(exc).__name__,
        )


def dispatch_room_hint(installation_id: str, context, room_hint: Mapping, *, turn_id: str = "", at=None) -> int:
    """Forward a trailing ``<pc_meta>`` ``room_hint`` to registered external world providers.

    Non-blocking and fail-safe: synchronous handlers execute immediately inside
    a guard, coroutine results are scheduled on the running loop, and any third-
    party plugin exception is logged at debug level without affecting replies.
    Returns the number of targets notified.
    """
    if not installation_id or not isinstance(room_hint, Mapping) or not room_hint:
        return 0
    try:
        targets = registry_for(installation_id).world_hint_targets()
    except Exception:
        return 0
    if not targets:
        return 0
    scope = getattr(context, "scope", None)
    role = getattr(getattr(context, "role_binding", None), "role", None)
    payload = {
        "schema": "companion.room-hint.v1",
        "installation_id": installation_id,
        "turn_id": str(turn_id or ""),
        "room_hint": dict(room_hint),
        "scope_kind": getattr(getattr(scope, "kind", None), "value", None),
        "native_scope_id": getattr(scope, "native_scope_id", None),
        "bot_id": getattr(scope, "bot_id", None),
        "role_id": getattr(role, "subject_id", None),
        "at": at.isoformat() if hasattr(at, "isoformat") else None,
    }
    dispatched = 0
    for provider_id, target in targets:
        try:
            outcome = target(payload)
            if isawaitable(outcome):
                try:
                    loop = asyncio.get_running_loop()
                except RuntimeError:
                    close = getattr(outcome, "close", None)
                    if callable(close):
                        close()
                    continue
                task = loop.create_task(outcome, name=f"companion-v2:room-hint:{provider_id}")
                _BACKGROUND_TASKS.add(task)
                task.add_done_callback(lambda done, pid=provider_id: _reap_room_hint_task(done, provider_id=pid))
            dispatched += 1
        except Exception as error:
            logger.debug("[CompanionV2] 外部世界 room_hint 转发跳过 provider=%s error_type=%s",
                         provider_id, type(error).__name__)
    return dispatched


__all__ = ["ExternalOwnershipError", "ExternalOwnershipRegistry", "KINDS",
           "SCHEDULE_API_VERSION", "STATE_API_VERSION", "dispatch_room_hint", "registry_for"]
