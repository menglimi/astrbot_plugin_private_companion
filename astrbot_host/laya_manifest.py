"""Read-only manifest decorations for the Laya Control Center payloads.

* ``intent_bundle_manifest`` is derived from the live ``TurnIntentBundle`` head
  registry so the dashboard never hard-codes the semantic head count.
* ``memory_companion_laya`` is a strictly read-only, duck-typed projection of the
  sibling ``astrbot_plugin_memory_companion`` Laya gate configuration. The memory
  plugin is never imported, written, or required; every failure degrades to
  ``detected: False`` with null values.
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
MEMORY_COMPANION_SNAPSHOT_METHOD = "laya_gate_status_snapshot"

# Flat payload field -> dotted memory_companion config key.
MEMORY_COMPANION_LAYA_FIELDS: dict[str, str] = {
    "recall_gate_mode": "recall_gate.mode",
    "recall_gate_timeout_seconds": "recall_gate.timeout_seconds",
    "write_gate_engine": "memory_capture.write_gate_engine",
    "enable_p5_b1_recall_gate": "private_companion_bridge.enable_p5_b1_recall_gate",
    "summary_worthiness_gate_enabled": "memory_summary.worthiness_gate_enabled",
}
_STRING_FIELDS = frozenset({"recall_gate_mode", "write_gate_engine"})
_BOOL_FIELDS = frozenset({"enable_p5_b1_recall_gate", "summary_worthiness_gate_enabled"})
_NUMBER_FIELDS = frozenset({"recall_gate_timeout_seconds"})


def intent_bundle_manifest() -> dict[str, Any]:
    core = [str(head) for head in CORE_HEADS]
    conditional = [str(head) for head in CONDITIONAL_HEADS]
    return {
        "schema_version": BUNDLE_SCHEMA_VERSION,
        "core_heads": core,
        "conditional_heads": conditional,
        "head_count": len(core) + len(conditional),
    }


def _empty_memory_companion(*, detected: bool = False, source: str = "absent") -> dict[str, Any]:
    return {"detected": detected, "source": source, **{name: None for name in MEMORY_COMPANION_LAYA_FIELDS}}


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


def _locate_memory_companion(astrbot_context: Any) -> Any:
    """Return the activated memory_companion star instance, or ``None``."""
    if astrbot_context is None:
        return None
    getter = getattr(astrbot_context, "get_all_stars", None)
    if callable(getter):
        try:
            for metadata in tuple(getter() or ()):
                if getattr(metadata, "activated", True) is not True:
                    continue
                if MEMORY_COMPANION_PLUGIN_ID in (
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
            metadata = registered(MEMORY_COMPANION_PLUGIN_ID)
        except Exception:
            metadata = None
        if metadata is not None and getattr(metadata, "activated", True) is True:
            return getattr(metadata, "star_cls", None)
    return None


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


def memory_companion_laya_status(astrbot_context: Any) -> dict[str, Any]:
    """Read-only memory_companion Laya gate summary; never raises."""
    try:
        star = _locate_memory_companion(astrbot_context)
        if star is None:
            return _empty_memory_companion()
        config = _plugin_config(star)
        snapshot = _snapshot(star)
        if snapshot is None and config is None:
            return _empty_memory_companion(detected=True, source="absent")
        result = _empty_memory_companion(detected=True, source="snapshot" if snapshot is not None else "config")
        for name, dotted in MEMORY_COMPANION_LAYA_FIELDS.items():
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
        return _empty_memory_companion()


def decorate_laya_payload(payload: Any, *, astrbot_context: Any = None) -> Any:
    """Attach the read-only manifest blocks to a Laya status/save payload in place."""
    if not isinstance(payload, dict):
        return payload
    try:
        payload["intent_bundle_manifest"] = intent_bundle_manifest()
    except Exception:
        payload["intent_bundle_manifest"] = {"core_heads": [], "conditional_heads": [], "head_count": 0}
    payload["memory_companion_laya"] = memory_companion_laya_status(astrbot_context)
    return payload


__all__ = [
    "MEMORY_COMPANION_LAYA_FIELDS",
    "MEMORY_COMPANION_PLUGIN_ID",
    "MEMORY_COMPANION_SNAPSHOT_METHOD",
    "decorate_laya_payload",
    "intent_bundle_manifest",
    "memory_companion_laya_status",
]
