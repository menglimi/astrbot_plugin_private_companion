"""Read-only manifest decorations for the Laya Control Center payloads.

* ``intent_bundle_manifest`` is derived from the live ``TurnIntentBundle`` head
  registry so the dashboard never hard-codes the semantic head count.
* ``memory_companion_laya`` and ``ecosystem_laya`` are strictly read-only,
  duck-typed projections of sibling companion plugins' Laya/decision gate
  configurations (``memory_companion``, ``map_companion``, ``video_watch``,
  ``game_companion``). Sibling plugins are never imported, written, or required;
  every failure degrades cleanly to ``detected: False`` with null values.
"""

from __future__ import annotations

from collections.abc import Mapping
import inspect
import math
from typing import Any

from companion_v2.decision.turn_intent_bundle import (
    BUNDLE_SCHEMA_VERSION,
    CONDITIONAL_HEADS,
    CORE_HEADS,
)


MEMORY_COMPANION_PLUGIN_ID = "astrbot_plugin_memory_companion"
MAP_COMPANION_PLUGIN_ID = "astrbot_plugin_map_companion"
VIDEO_WATCH_PLUGIN_ID = "astrbot_plugin_video_watch"
GAME_COMPANION_PLUGIN_ID = "astrbot_plugin_game_companion"
MEMORY_COMPANION_SNAPSHOT_METHOD = "laya_gate_status_snapshot"

# Flat payload field -> dotted memory_companion config key.
MEMORY_COMPANION_LAYA_FIELDS: dict[str, str] = {
    "recall_gate_mode": "recall_gate.mode",
    "recall_gate_timeout_seconds": "recall_gate.timeout_seconds",
    "write_gate_engine": "memory_capture.write_gate_engine",
    "write_gate_async_timeout_seconds": "memory_capture.write_gate_async_timeout_seconds",
    "enable_p5_b1_recall_gate": "private_companion_bridge.enable_p5_b1_recall_gate",
    "summary_worthiness_gate_enabled": "memory_summary.worthiness_gate_enabled",
    "temporal_llm_fallback_enabled": "retrieval.temporal_llm_fallback_enabled",
    "temporal_llm_provider_id": "retrieval.temporal_llm_provider_id",
    "first_person_verifier_timeout_seconds": "memory_assertions.first_person_verifier_timeout_seconds",
}
_STRING_FIELDS = frozenset({
    "recall_gate_mode",
    "write_gate_engine",
    "temporal_llm_provider_id",
    "scene_auto_decision_gate",
    "provider_id",
    "adapter",
    "model",
})
_BOOL_FIELDS = frozenset({
    "enable_p5_b1_recall_gate",
    "summary_worthiness_gate_enabled",
    "temporal_llm_fallback_enabled",
    "enabled",
})
_NUMBER_FIELDS = frozenset({
    "recall_gate_timeout_seconds",
    "write_gate_async_timeout_seconds",
    "first_person_verifier_timeout_seconds",
    "timeout_seconds",
})
_STRING_LIST_FIELDS = frozenset({"enabled_scenes"})

MAP_COMPANION_LAYA_FIELDS: dict[str, str] = {
    "scene_auto_decision_gate": "autonomy.scene_auto_decision_gate",
}
VIDEO_WATCH_LAYA_FIELDS: dict[str, str] = {
    "provider_id": "decision.provider_id",
    "enabled_scenes": "decision.enabled_scenes",
}
GAME_COMPANION_LAYA_FIELDS: dict[str, str] = {
    "enabled": "decision.enabled",
    "adapter": "decision.adapter",
    "provider_id": "decision.provider_id",
    "model": "decision.model",
    "timeout_seconds": "decision.timeout_seconds",
}


def intent_bundle_manifest() -> dict[str, Any]:
    core = [str(head) for head in CORE_HEADS]
    conditional = [str(head) for head in CONDITIONAL_HEADS]
    return {
        "schema_version": BUNDLE_SCHEMA_VERSION,
        "core_heads": core,
        "conditional_heads": conditional,
        "head_count": len(core) + len(conditional),
    }


def _empty_projection(
    fields: Mapping[str, str],
    *,
    detected: bool = False,
    source: str = "absent",
) -> dict[str, Any]:
    return {"detected": detected, "source": source, **{name: None for name in fields}}


def _empty_memory_companion(*, detected: bool = False, source: str = "absent") -> dict[str, Any]:
    return _empty_projection(MEMORY_COMPANION_LAYA_FIELDS, detected=detected, source=source)


def _sanitize(name: str, value: Any) -> Any:
    if value is None:
        return None
    if name in _STRING_FIELDS:
        return (value.strip()[:64] or None) if isinstance(value, str) else None
    if name in _BOOL_FIELDS:
        return value if isinstance(value, bool) else None
    if name in _NUMBER_FIELDS:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return None
        number = float(value)
        return round(number, 4) if math.isfinite(number) else None
    if name in _STRING_LIST_FIELDS:
        if isinstance(value, (list, tuple)):
            cleaned = [
                item.strip()[:64]
                for item in value
                if isinstance(item, str) and item.strip()
            ]
            return cleaned[:16]
        return None
    return None


def _dotted(mapping: Any, dotted: str) -> Any:
    node = mapping
    for part in dotted.split("."):
        if not isinstance(node, Mapping):
            return None
        try:
            node = node.get(part)
        except Exception:
            return None
    return node


def locate_plugin_star(astrbot_context: Any, plugin_id: str) -> Any:
    """Return an activated sibling plugin star instance by plugin ID, or ``None``."""
    if astrbot_context is None or not plugin_id:
        return None
    getter = getattr(astrbot_context, "get_all_stars", None)
    if callable(getter):
        try:
            for metadata in tuple(getter() or ()):
                if getattr(metadata, "activated", True) is not True:
                    continue
                if plugin_id in (
                    getattr(metadata, "root_dir_name", ""),
                    getattr(metadata, "name", ""),
                ):
                    star = getattr(metadata, "star_cls", None)
                    if star is not None:
                        return star
        except Exception:
            pass
    registered = getattr(astrbot_context, "get_registered_star", None)
    if callable(registered):
        try:
            metadata = registered(plugin_id)
        except Exception:
            metadata = None
        if metadata is not None and getattr(metadata, "activated", True) is True:
            return getattr(metadata, "star_cls", None)
    return None


def locate_memory_companion(astrbot_context: Any) -> Any:
    """Return the activated memory_companion star instance, or ``None``."""
    return locate_plugin_star(astrbot_context, MEMORY_COMPANION_PLUGIN_ID)


def _snapshot(star: Any) -> Mapping[str, Any] | None:
    for owner in (star, getattr(star, "memory_companion", None), getattr(star, "service", None)):
        if owner is None:
            continue
        method = getattr(owner, MEMORY_COMPANION_SNAPSHOT_METHOD, None)
        if not callable(method):
            continue
        try:
            result = method()
        except Exception:
            continue
        if inspect.isawaitable(result):
            close = getattr(result, "close", None)
            if callable(close):
                try:
                    close()
                except Exception:
                    pass
            continue
        if isinstance(result, Mapping):
            return result
    return None


def _plugin_config(star: Any) -> Mapping[str, Any] | None:
    config = getattr(star, "config", None)
    if isinstance(config, Mapping):
        return config
    service_config = getattr(getattr(star, "service", None), "config", None)
    raw = getattr(service_config, "raw", None)
    if isinstance(raw, Mapping):
        return raw
    if isinstance(service_config, Mapping):
        return service_config
    return None


def _read_plugin_laya_status(
    astrbot_context: Any,
    plugin_id: str,
    fields: Mapping[str, str],
) -> dict[str, Any]:
    """Read-only duck-typed projection for a sibling plugin; never raises."""
    try:
        star = locate_plugin_star(astrbot_context, plugin_id)
        if star is None:
            return _empty_projection(fields)
        config = _plugin_config(star)
        snapshot = _snapshot(star)
        if snapshot is None and config is None:
            return _empty_projection(fields, detected=True, source="absent")
        result = _empty_projection(
            fields,
            detected=True,
            source="snapshot" if snapshot is not None else "config",
        )
        for name, dotted in fields.items():
            value = None
            if snapshot is not None:
                value = snapshot.get(name)
                if value is None:
                    value = snapshot.get(dotted, _dotted(snapshot, dotted))
            if value is None and config is not None:
                value = _dotted(config, dotted)
            result[name] = _sanitize(name, value)
        return result
    except Exception:
        return _empty_projection(fields)


def memory_companion_laya_status(astrbot_context: Any) -> dict[str, Any]:
    """Read-only memory_companion Laya gate summary; never raises."""
    return _read_plugin_laya_status(
        astrbot_context, MEMORY_COMPANION_PLUGIN_ID, MEMORY_COMPANION_LAYA_FIELDS
    )


def ecosystem_laya_status(astrbot_context: Any) -> dict[str, dict[str, Any]]:
    """Read-only sibling companion plugin Laya/decision summaries; never raises."""
    return {
        "map_companion": _read_plugin_laya_status(
            astrbot_context, MAP_COMPANION_PLUGIN_ID, MAP_COMPANION_LAYA_FIELDS
        ),
        "video_watch": _read_plugin_laya_status(
            astrbot_context, VIDEO_WATCH_PLUGIN_ID, VIDEO_WATCH_LAYA_FIELDS
        ),
        "game_companion": _read_plugin_laya_status(
            astrbot_context, GAME_COMPANION_PLUGIN_ID, GAME_COMPANION_LAYA_FIELDS
        ),
    }


def decorate_laya_payload(payload: Any, *, astrbot_context: Any = None) -> Any:
    """Attach the read-only manifest blocks to a Laya status/save payload in place."""
    if not isinstance(payload, dict):
        return payload
    try:
        payload["intent_bundle_manifest"] = intent_bundle_manifest()
    except Exception:
        payload["intent_bundle_manifest"] = {"core_heads": [], "conditional_heads": [], "head_count": 0}
    payload["memory_companion_laya"] = memory_companion_laya_status(astrbot_context)
    payload["ecosystem_laya"] = ecosystem_laya_status(astrbot_context)
    return payload


__all__ = [
    "GAME_COMPANION_LAYA_FIELDS",
    "GAME_COMPANION_PLUGIN_ID",
    "MAP_COMPANION_LAYA_FIELDS",
    "MAP_COMPANION_PLUGIN_ID",
    "MEMORY_COMPANION_LAYA_FIELDS",
    "MEMORY_COMPANION_PLUGIN_ID",
    "MEMORY_COMPANION_SNAPSHOT_METHOD",
    "VIDEO_WATCH_LAYA_FIELDS",
    "VIDEO_WATCH_PLUGIN_ID",
    "decorate_laya_payload",
    "ecosystem_laya_status",
    "intent_bundle_manifest",
    "locate_memory_companion",
    "locate_plugin_star",
    "memory_companion_laya_status",
]
