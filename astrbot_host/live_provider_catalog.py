"""Zero-spam live AstrBot provider catalog and modality helpers.

AstrBot's ``context.get_provider_by_id(pid)`` logs an unconditional Core
``[WARN] Provider <id> was not found`` every time an absent or not-yet-loaded
ID is queried. This module always indexes the live ``get_all_*_providers()``
inventory first and returns ``None`` silently when the catalog is empty (e.g.
plugin startup before providers finish loading) or the ID is absent.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
import hashlib
import json
from typing import Any


STALE_PROVIDER_REASON = "AstrBot 中已删除或停用该模型"

_MODALITY_ALIASES = {
    "image": ("image", "vision"),
    "vision": ("image", "vision"),
    "tools": ("tools", "tool_use"),
    "tool_use": ("tools", "tool_use"),
    "audio": ("audio",),
    "video": ("video",),
}


def _safe_meta(provider: Any) -> Any:
    getter = getattr(provider, "meta", None)
    if callable(getter):
        try:
            return getter()
        except Exception:
            return None
    return None


def provider_id_of(provider: Any) -> str:
    """Return the canonical string ID for a live AstrBot provider instance."""
    if provider is None:
        return ""
    meta = _safe_meta(provider)
    candidate = meta.get("id") if isinstance(meta, Mapping) else getattr(meta, "id", None)
    if not isinstance(candidate, str) or not candidate.strip():
        config = getattr(provider, "provider_config", None)
        if isinstance(config, Mapping):
            candidate = config.get("id")
    if not isinstance(candidate, str) or not candidate.strip():
        candidate = getattr(provider, "provider_id", None) or getattr(provider, "id", None)
    return candidate.strip() if isinstance(candidate, str) else ""


def _provider_model_name(provider: Any) -> str:
    getter = getattr(provider, "get_model", None)
    if callable(getter):
        try:
            value = getter()
            if isinstance(value, str) and value.strip():
                return value.strip()
        except Exception:
            pass
    config = getattr(provider, "provider_config", None)
    if isinstance(config, Mapping):
        model_cfg = config.get("model_config")
        if isinstance(model_cfg, Mapping):
            nested = model_cfg.get("model")
            if isinstance(nested, str) and nested.strip():
                return nested.strip()
        direct = config.get("model")
        if isinstance(direct, str) and direct.strip():
            return direct.strip()
    fallback = getattr(provider, "model_name", None)
    return fallback.strip() if isinstance(fallback, str) and fallback.strip() else ""


def _normalize_provider_iterable(raw: Any) -> tuple[Any, ...]:
    if raw is None:
        return ()
    if isinstance(raw, Mapping):
        values: Iterable[Any] = raw.values()
    elif isinstance(raw, (list, tuple, set, frozenset)):
        values = raw
    else:
        try:
            values = tuple(raw)
        except TypeError:
            return ()
    return tuple(item for item in values if item is not None)


def _inventory_from_context(context: Any, *, kind: str) -> tuple[tuple[Any, ...], bool]:
    """Return ``(providers, has_live_inventory_source)`` without triggering Core warnings."""
    if context is None:
        return (), False
    kind_key = str(kind or "text").strip().lower()
    if kind_key in ("text", "chat", "llm", "analysis"):
        getter_names = ("get_all_providers",)
        pm_attrs = ("provider_insts",)
    elif kind_key == "tts":
        getter_names = ("get_all_tts_providers",)
        pm_attrs = ("tts_provider_insts",)
    elif kind_key == "embedding":
        getter_names = ("get_all_embedding_providers",)
        pm_attrs = ("embedding_provider_insts",)
    elif kind_key == "rerank":
        getter_names = ("get_all_rerank_providers",)
        pm_attrs = ("rerank_provider_insts",)
    else:
        getter_names = (f"get_all_{kind_key}_providers", "get_all_providers")
        pm_attrs = (f"{kind_key}_provider_insts",)

    found_source = False
    for name in getter_names:
        getter = getattr(context, name, None)
        if callable(getter):
            found_source = True
            try:
                items = _normalize_provider_iterable(getter())
            except Exception:
                items = ()
            if items:
                return items, True
    pm = getattr(context, "provider_manager", None)
    if pm is not None:
        for attr in pm_attrs:
            if hasattr(pm, attr):
                found_source = True
                items = _normalize_provider_iterable(getattr(pm, attr, None))
                if items:
                    return items, True
    return (), found_source


def list_live_providers(context: Any, *, kind: str = "text") -> tuple[Any, ...]:
    """Return all currently live AstrBot provider instances of ``kind``."""
    items, _ = _inventory_from_context(context, kind=kind)
    return items


def list_live_text_providers(context: Any) -> tuple[Any, ...]:
    """Return all currently live AstrBot text/chat provider instances."""
    return list_live_providers(context, kind="text")


def list_live_tts_providers(context: Any) -> tuple[Any, ...]:
    """Return all currently live AstrBot TTS provider instances."""
    return list_live_providers(context, kind="tts")


def live_provider_ids(context: Any, kind: str = "text") -> frozenset[str]:
    """Return the set of currently live provider IDs for ``kind``."""
    return frozenset(
        pid for pid in (provider_id_of(item) for item in list_live_providers(context, kind=kind)) if pid
    )


def live_provider_ids_if_available(context: Any, kind: str = "text") -> frozenset[str] | None:
    """Return live provider IDs when ``context`` exposes an inventory, else ``None``."""
    items, has_inventory = _inventory_from_context(context, kind=kind)
    if not has_inventory:
        return None
    return frozenset(pid for pid in (provider_id_of(item) for item in items) if pid)


def get_live_provider(context: Any, provider_id: str, *, kind: str = "text") -> Any | None:
    """Safely look up one live provider without triggering Core ``was not found`` warnings.

    Always inspects the live provider list first:
    - When the live catalog is empty (e.g. cold startup before AstrBot finishes
      instantiating providers) or ``provider_id`` is absent, returns ``None``
      silently without calling ``context.get_provider_by_id()``.
    - Only falls back to ``get_*_provider_by_id`` when ``context`` does not
      expose any live inventory list at all (e.g. minimal unit-test stubs).
    """
    if context is None or not isinstance(provider_id, str):
        return None
    wanted = provider_id.strip()
    if not wanted:
        return None

    items, has_inventory = _inventory_from_context(context, kind=kind)
    if has_inventory:
        if not items:
            return None
        for item in items:
            if provider_id_of(item) == wanted:
                return item
        return None

    # Minimal stub fallback (no get_all_*_providers / provider_manager inventory).
    kind_key = str(kind or "text").strip().lower()
    lookup_names = (
        ("get_provider_by_id",)
        if kind_key in ("text", "chat", "llm", "analysis")
        else (f"get_{kind_key}_provider_by_id", "get_provider_by_id")
    )
    for name in lookup_names:
        getter = getattr(context, name, None)
        if callable(getter):
            try:
                found = getter(wanted)
            except Exception:
                found = None
            if found is not None:
                return found
    return None


def catalog_signature(context: Any, *, kind: str = "text") -> str:
    """Compute a lightweight deterministic signature of live providers."""
    rows: list[tuple[str, str, str, tuple[str, ...]]] = []
    for item in list_live_providers(context, kind=kind):
        pid = provider_id_of(item)
        if not pid:
            continue
        config = getattr(item, "provider_config", None)
        cfg = config if isinstance(config, Mapping) else {}
        ptype = str(cfg.get("type") or type(item).__name__)
        raw_mods = cfg.get("modalities")
        if isinstance(raw_mods, (list, tuple, set, frozenset)):
            mods = tuple(sorted({str(m).strip().lower() for m in raw_mods if isinstance(m, str) and m.strip()}))
        else:
            mods = ()
        rows.append((pid, _provider_model_name(item), ptype, mods))
    rows.sort()
    encoded = json.dumps(rows, ensure_ascii=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def provider_supports_modality(config: Any, modality: str) -> bool:
    """Return whether a provider or provider_config supports ``modality``.

    Follows the AstrBot v4 contract (matching ``host_capabilities``):
    - ``text`` is always supported as the base capability.
    - Missing ``modalities``, ``None``, or empty list ``[]`` means unrestricted
      (supports ALL modalities, including ``"image"`` and ``"audio"``).
    - A non-empty list restricts optional modalities to declared entries.
    """
    target = str(modality or "").strip().lower()
    if not target or target == "text":
        return True
    if config is None:
        return False
    cfg: Mapping[str, Any]
    if isinstance(config, Mapping):
        cfg = config
    else:
        raw_cfg = getattr(config, "provider_config", None) or getattr(config, "config", None)
        cfg = raw_cfg if isinstance(raw_cfg, Mapping) else {}
    declared = cfg.get("modalities")
    if declared is None:
        return True
    if isinstance(declared, (list, tuple, set, frozenset)):
        normalized = {str(item).strip().lower() for item in declared if isinstance(item, str) and item.strip()}
        if not normalized:
            return True
        aliases = _MODALITY_ALIASES.get(target, (target,))
        return any(alias in normalized for alias in aliases)
    return True


class LiveProviderCatalog:
    """Convenience object wrapper over the live AstrBot provider catalog helpers."""

    def __init__(self, context: Any):
        self.context = context

    def list_text(self) -> tuple[Any, ...]:
        return list_live_text_providers(self.context)

    def list_tts(self) -> tuple[Any, ...]:
        return list_live_tts_providers(self.context)

    def ids(self, kind: str = "text") -> frozenset[str]:
        return live_provider_ids(self.context, kind=kind)

    def get(self, provider_id: str, *, kind: str = "text") -> Any | None:
        return get_live_provider(self.context, provider_id, kind=kind)

    def signature(self, *, kind: str = "text") -> str:
        return catalog_signature(self.context, kind=kind)

    @staticmethod
    def supports_modality(config: Any, modality: str) -> bool:
        return provider_supports_modality(config, modality)


__all__ = [
    "LiveProviderCatalog",
    "STALE_PROVIDER_REASON",
    "catalog_signature",
    "get_live_provider",
    "list_live_providers",
    "list_live_text_providers",
    "list_live_tts_providers",
    "live_provider_ids",
    "live_provider_ids_if_available",
    "provider_id_of",
    "provider_supports_modality",
]
