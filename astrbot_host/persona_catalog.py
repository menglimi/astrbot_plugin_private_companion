"""List the personas AstrBot offers, without assuming which method exists.

The guide asks the operator to pick a voice, and the pinned ``role_id`` is derived
from that choice -- so getting the list wrong means either asking for a name that
does not exist or silently pinning the wrong one.

AstrBot versions expose different enumeration methods and record shapes. The reader
below tries the supported method names, awaits asynchronous methods, and degrades to
an empty list when the host has no usable catalog.

An empty list is a legitimate answer, not a failure: the guide renders it as
"follow whichever persona this conversation uses", which is the single-persona case
and the one most installations are in. A wrong list, by contrast, would be a
silent mistake -- the operator would choose a name from it and that name would be
pinned.
"""

from __future__ import annotations

import inspect
from typing import Any


# Compatibility enumerators for hosts without the saved-persona API.
ENUMERATORS = ("get_personas", "list_personas", "get_persona_list")

# The shapes a returned record may take, from the most specific to the loosest.
NAME_KEYS = ("name", "persona_id", "id")


def _name_of(item: Any) -> str:
    """The persona's identifier, from whichever shape the host returned."""
    if isinstance(item, str):
        return item.strip()
    if isinstance(item, dict):
        for key in NAME_KEYS:
            value = item.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()
        return ""
    for key in NAME_KEYS:
        value = getattr(item, key, None)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


def _from_mapping(manager: Any) -> list[str]:
    """Some AstrBot versions keep personas in a plain mapping on the manager."""
    for attribute in ("personas", "persona_map", "_personas"):
        value = getattr(manager, attribute, None)
        if isinstance(value, dict):
            return [str(key).strip() for key in value if str(key).strip()]
        if isinstance(value, (list, tuple)):
            return [name for name in (_name_of(entry) for entry in value) if name]
    return []


async def _catalog_records(manager: Any, attribute: str):
    method = getattr(manager, attribute, None)
    if not callable(method):
        return []
    try:
        value = method()
        if inspect.isawaitable(value):
            value = await value
    except Exception:  # A fallback catalog is available when the host read fails.
        return []
    return value if isinstance(value, (dict, list, tuple, set)) else []


async def refresh_persona_mapping_cache(context: Any, persona_ids) -> None:
    """Refresh AstrBot's compiled personas if a saved mapping is missing there."""
    manager = getattr(context, "persona_manager", None)
    lookup = getattr(manager, "get_persona_v3_by_id", None)
    project = getattr(manager, "get_v3_persona_data", None)
    if not callable(lookup) or not callable(project) or not isinstance(getattr(manager, "personas", None), list):
        return
    missing = {name for name in persona_ids if name and name != "[%None]" and lookup(name) is None}
    if not missing:
        return
    saved = await _catalog_records(manager, "get_all_personas")
    if not isinstance(saved, list) or not missing <= {_name_of(item) for item in saved}:
        return
    # AstrBot derives this cache from its DB records. Use its own conversion
    # so the prompt and opening examples match the native conversation runner.
    manager.personas = saved
    project()


async def available_personas(context: Any) -> list[str]:
    """Persona names the operator may choose, sorted and free of blanks.

    Never raises. A host that exposes none of these shapes yields ``[]``, which the
    caller must treat as "no explicit choice available" rather than as an error.
    """
    manager = getattr(context, "persona_manager", None)
    if manager is None:
        return []
    # The current native cache can be narrower than the Dashboard's saved list.
    # Keep native choices such as the built-in default alongside saved personas.
    current = getattr(manager, "personas_v3", None)
    names = [_name_of(entry) for entry in await _catalog_records(manager, "get_all_personas")]
    if isinstance(current, (list, tuple)):
        names.extend(_name_of(entry) for entry in current)
    names = [name for name in names if name and name != "[%None]"]
    if not names:
        for attribute in ENUMERATORS:
            names = [name for name in (_name_of(entry) for entry in await _catalog_records(manager, attribute))
                     if name and name != "[%None]"]
            if names:
                break
    if not names:
        names = _from_mapping(manager)
    # The sentinel AstrBot uses for "this conversation has no persona" is not a
    # choice a person can make, so it never appears in the list.
    return sorted({name for name in names if name and name != "[%None]"})


async def persona_choices(context: Any, *, selected: str = "") -> list[dict[str, str]]:
    """The dropdown, as data the page can render without knowing AstrBot's shapes.

    ``selected`` is the persona currently resolved for the bound conversation, kept
    at the top so the common case -- "the one it already uses" -- is the default
    rather than something the operator has to re-identify in a list.
    """
    names = await available_personas(context)
    if selected and selected != "[%None]" and selected not in names:
        names = [selected] + names
    return [{"value": name, "label": name} for name in names]
