"""Two-phase hot-path request prefetch for ``on_llm_request``.

Stage 1 (``prefetch_core_reply_hotpath_io``) concurrently runs independent,
non-mutating read/IO prefetch coroutines via ``asyncio.gather(..., return_exceptions=True)``:

1. V2 relationship profile fields (``prefetch_v2_relationship_authority_io``)
2. Core reply tool catalog & optional image scene context (``prefetch_core_reply_tools_io``)
3. Passive cadence history & posture read (``prefetch_core_reply_passive_cadence_io``)
4. Group burst recall filter & joke boundary read (``prefetch_group_turn_notes_io``)
5. Perception IO bundle (``prefetch_core_reply_perception_io``)

Invariants:
- Stage 1 NEVER mutates ``req.system_prompt``, ``req.func_tool``, ``req.prompt``,
  ``req.extra_user_content_parts``, ``state["_turn_notes"]``, or ``event``.
- Stage 1 NEVER applies a short skip timeout to tool catalog construction
  (preserving ``tools_hash`` stability and preventing prompt prefix cache busts).
- Stage 1 NEVER spawns detached background/orphan tasks (all coroutines are
  owned directly by ``asyncio.gather`` and cancelled cleanly on caller cancel).
- Stage 2 applies every prefetched payload serially in the exact original
  deterministic order, guaranteeing 0 race conditions and 0 KV-cache drift.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from .core_reply_cadence import prefetch_core_reply_passive_cadence_io
from .core_reply_perception import prefetch_core_reply_perception_io
from .core_reply_tools import prefetch_core_reply_tools_io, prefetch_group_turn_notes_io
from .dsh.tools import prefetch_dsh_tools_io
from .relationship_authority_bridge import prefetch_v2_relationship_authority_io

UNSET = object()


@dataclass(frozen=True)
class HotpathPrefetchBundle:
    """Immutable container holding Stage 1 concurrent read-only prefetch outcomes."""

    relationship: Any = UNSET
    tools: Any = UNSET
    passive_cadence: Any = UNSET
    group_turn_notes: Any = UNSET
    perception: Any = UNSET
    dsh_tools: Any = UNSET
    debounced_inputs_snapshot: tuple[Any, ...] = ()
    prompt_snapshot: Any = None


def unwrap_prefetch(value: Any) -> Any:
    """Return prefetched value (or ``None`` if unset), re-raising any captured exception."""
    if value is UNSET:
        return None
    if isinstance(value, BaseException):
        raise value
    return value


async def prefetch_core_reply_hotpath_io(
    event: Any,
    req: Any,
    prepared: Any,
    *,
    application: Any = None,
    native_context: Any = None,
    now: Callable[[], Any] | None = None,
    cache: Mapping[str, Any] | None = None,
    internal_report: bool = False,
    dsh_service: Any = None,
) -> HotpathPrefetchBundle:
    """Run independent Stage 1 read-only IO prefetches concurrently via ``asyncio.gather``."""
    debounced_snapshot = (
        tuple(prepared.get("debounced_inputs", ()) or ())
        if isinstance(prepared, Mapping)
        else ()
    )
    prompt_snapshot = getattr(req, "prompt", None)

    tasks: dict[str, Any] = {
        "relationship": prefetch_v2_relationship_authority_io(
            prepared, application=application, now=now, cache=cache,
        ),
        "perception": prefetch_core_reply_perception_io(
            event, req, native_context=native_context, application=application,
        ),
    }
    if not internal_report:
        if application is not None:
            tasks["tools"] = prefetch_core_reply_tools_io(event, application=application)
        tasks["passive_cadence"] = prefetch_core_reply_passive_cadence_io(
            event, req, application=application, now=now,
        )
        if isinstance(prepared, Mapping) and prepared.get("channel") == "group":
            tasks["group_turn_notes"] = prefetch_group_turn_notes_io(
                event, prepared, application=application, now=now,
            )
        if dsh_service is not None:
            tasks["dsh_tools"] = prefetch_dsh_tools_io(
                dsh_service, event, prepared,
            )

    keys = tuple(tasks.keys())
    results = await asyncio.gather(*(tasks[key] for key in keys), return_exceptions=True)
    for item in results:
        if isinstance(item, asyncio.CancelledError):
            raise item
    resolved = dict(zip(keys, results))
    return HotpathPrefetchBundle(
        relationship=resolved.get("relationship", UNSET),
        tools=resolved.get("tools", UNSET),
        passive_cadence=resolved.get("passive_cadence", UNSET),
        group_turn_notes=resolved.get("group_turn_notes", UNSET),
        perception=resolved.get("perception", UNSET),
        dsh_tools=resolved.get("dsh_tools", UNSET),
        debounced_inputs_snapshot=debounced_snapshot,
        prompt_snapshot=prompt_snapshot,
    )


def resolve_perception_prefetch(
    bundle: HotpathPrefetchBundle,
    *,
    prepared: Any,
    req: Any,
) -> dict[str, Any] | None:
    """Return Stage 1 perception prefetch, dropping entries invalidated by mid-prep follow-ups."""
    raw = unwrap_prefetch(bundle.perception)
    if not isinstance(raw, dict):
        return None
    current_debounced = (
        tuple(prepared.get("debounced_inputs", ()) or ())
        if isinstance(prepared, Mapping)
        else ()
    )
    current_prompt = getattr(req, "prompt", None)
    debounced_changed = current_debounced != bundle.debounced_inputs_snapshot
    prompt_changed = current_prompt != bundle.prompt_snapshot
    if not debounced_changed and not prompt_changed:
        return raw
    refreshed = dict(raw)
    if debounced_changed or prompt_changed:
        refreshed.pop("private_bundle", None)
    if prompt_changed:
        refreshed.pop("recall", None)
    return refreshed


__all__ = [
    "HotpathPrefetchBundle",
    "UNSET",
    "prefetch_core_reply_hotpath_io",
    "resolve_perception_prefetch",
    "unwrap_prefetch",
]
