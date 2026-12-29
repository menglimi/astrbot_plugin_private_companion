"""Publish confirmed participation on the host's existing, window-scoped CEP bus."""
from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime, timezone
import logging
import math
from typing import Any

from companion_v2.cep import ALLOWED_ACTIVITY_DOMAINS

from .extension_bus import extension_bus_for


_LOG = logging.getLogger(__name__)
_KINDS = {"start": "created", "update": "updated", "end": "ended"}
_OUTCOME_ALIASES = {
    "human_win": "user",
    "player_win": "user",
    "human": "user",
    "bot_win": "role",
    "ai_win": "role",
    "bot": "role",
}
_RESULT_TEXT_KEYS = (("outcome", 32), ("winner", 32), ("reason", 48))
_RESULT_NUM_KEYS = ("moves", "rounds", "turns", "score", "duration_s")


def _clean_metadata_text(value: Any, limit: int) -> str:
    if not isinstance(value, str):
        return ""
    stripped = "".join(ch if ord(ch) >= 32 and ord(ch) != 127 else " " for ch in value)
    return " ".join(stripped.split()).strip()[:limit]


def _sanitize_activity_result(raw: Any) -> dict[str, Any]:
    """Keep only bounded scalar end-of-match metadata; never forward chat/turn content."""
    if not isinstance(raw, Mapping):
        return {}
    cleaned: dict[str, Any] = {}
    for key, limit in _RESULT_TEXT_KEYS:
        text = _clean_metadata_text(raw.get(key), limit)
        if not text:
            continue
        if key in ("outcome", "winner"):
            lowered = text.lower()
            text = _OUTCOME_ALIASES.get(lowered, lowered)
        cleaned[key] = text
    for key in _RESULT_NUM_KEYS:
        value = raw.get(key)
        if isinstance(value, bool):
            continue
        if isinstance(value, int) and 0 <= value <= 1000000:
            cleaned[key] = value
        elif isinstance(value, float) and math.isfinite(value) and 0.0 <= value <= 1000000.0:
            cleaned[key] = round(value, 3)
    return cleaned


def publish_activity(
    host: Any,
    *,
    source: str,
    window_id: str,
    role_id: str,
    user_id: str,
    session_id: str,
    phase: str,
    revision: int,
    mode: str = "",
    activity: str = "",
    game_type: str = "",
    room_id: str = "",
    activity_label: str = "",
    result: Mapping[str, Any] | None = None,
    immediate: bool = False,
    extension_id: str = "",
) -> bool:
    """Only activity metadata leaves the owner. No links, room titles, or turn content."""
    if phase not in _KINDS or not all((window_id, role_id, user_id, session_id)):
        return False
    bus = extension_bus_for(host)
    if bus is None:
        return False
    try:
        clean_revision = max(0, int(revision))
    except (TypeError, ValueError):
        clean_revision = 0
    clean_label = _clean_metadata_text(activity_label, 40)
    payload: dict[str, Any] = {
        "schema": "cep.activity.v1",
        "extension": source,
        "source": source,
        "kind": f"{source}_room_{_KINDS[phase]}",
        "phase": phase,
        "window_id": window_id,
        "role_id": role_id,
        "user_id": user_id,
        "session_id": session_id,
        "room_id": room_id or session_id,
        "revision": clean_revision,
        "occurred_at": datetime.now(timezone.utc).isoformat(),
        "co_present": phase != "end",
        "active": phase != "end",
    }
    if clean_label:
        payload["activity_label"] = clean_label
    if source == "game":
        payload.update(
            game_type=game_type,
            match_id=session_id,
            engine="external_game_companion",
        )
        if clean_label:
            payload["game_label"] = clean_label
    else:
        payload.update(mode=mode, activity=activity)
    if phase == "end":
        clean_result = _sanitize_activity_result(result)
        if clean_result:
            payload["result"] = clean_result
    try:
        if immediate and callable(getattr(bus, "emit_event_sync", None)):
            bus.emit_event_sync("activity.interaction", payload)
        else:
            bus.emit_event_nowait("activity.interaction", payload)
        activity_bus = getattr(bus, "activity_events", None)
        if activity_bus is not None and callable(getattr(activity_bus, "publish", None)):
            try:
                domain = source if source in ALLOWED_ACTIVITY_DOMAINS else "custom"
                owner_ext_id = _clean_metadata_text(extension_id, 120)
                if not owner_ext_id and source == "game":
                    game_reg = getattr(bus, "mobile_game_providers", None)
                    active_entries = game_reg.active_entries() if game_reg is not None and callable(getattr(game_reg, "active_entries", None)) else []
                    if len(active_entries) == 1:
                        owner_ext_id = _clean_metadata_text(getattr(active_entries[0], "provider_id", ""), 120)
                activity_bus.publish(
                    extension_id=owner_ext_id or source,
                    domain=domain,
                    phase=phase,
                    session_id=session_id,
                    user_id=user_id,
                    role_id=role_id,
                    window_id=window_id,
                    activity_label=clean_label,
                    revision=clean_revision,
                    result=payload.get("result") or {},
                    metadata={
                        "room_id": room_id or session_id,
                        **({"game_type": game_type} if source == "game" and game_type else {}),
                        **({"mode": mode, "activity": activity} if source != "game" and (mode or activity) else {}),
                    },
                )
            except Exception:
                pass
        return True
    except Exception as exc:
        _LOG.warning(
            "活动状态通知未完成 source=%s phase=%s error=%s",
            source,
            phase,
            type(exc).__name__,
        )
        return False
