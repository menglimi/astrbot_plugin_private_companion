"""One place that decides which OneBot client and which manual session QQ Zone uses.

Both hosts (single target and multi target) need the same two answers, and both
must keep credentials out of the plugin configuration. The manual session is read
from ``QZONE_COOKIE`` or ``<data root>/qzone_cookie.txt`` -- never from settings,
never from the previous plugin, and never written back anywhere.
"""

from __future__ import annotations

from collections.abc import Mapping
from os import environ

from .live_provider_catalog import (
    get_live_provider,
    list_live_text_providers,
    provider_supports_modality,
)
from .qzone_client import QzoneHttpClient, bot_ws_ready


COOKIE_FILE_NAME = "qzone_cookie.txt"
ONEBOT_PLATFORM_NAMES = frozenset({"aiocqhttp", "onebot", "onebot_v11"})


def make_host_qzone_vision_resolver(context, *, preferred_provider_ids=()):
    """Build a host vision callback backed by LiveProviderCatalog instead of raw cmd_config.json."""
    def resolve():
        candidates = []
        seen = set()
        for pid in (preferred_provider_ids() if callable(preferred_provider_ids) else preferred_provider_ids) or ():
            if not isinstance(pid, str) or not pid.strip():
                continue
            prov = get_live_provider(context, pid.strip(), kind="text")
            if prov is not None and id(prov) not in seen:
                seen.add(id(prov))
                candidates.append(prov)
        for prov in list_live_text_providers(context):
            if id(prov) not in seen:
                seen.add(id(prov))
                candidates.append(prov)
        selected = next(
            (
                prov for prov in candidates
                if callable(getattr(prov, "text_chat", None)) and provider_supports_modality(prov, "image")
            ),
            None,
        )
        if selected is None:
            return None

        async def _vision_call(payload: str, prompt: str, *, max_tokens: int = 240) -> str:
            from .aux_llm import safe_aux_text_chat

            data_url = f"data:image/jpeg;base64,{payload}"
            response = await safe_aux_text_chat(selected, prompt=prompt, image_urls=[data_url], max_tokens=max_tokens)
            text = getattr(response, "completion_text", response)
            return str(text or "").strip()

        return _vision_call

    return resolve


def _platform_meta_name(platform) -> str:
    meta_attr = getattr(platform, "meta", None)
    try:
        meta = meta_attr() if callable(meta_attr) else meta_attr
    except Exception:
        return ""
    return str(getattr(meta, "name", "") or "").strip().lower()


def _is_onebot_platform(platform) -> bool:
    return _platform_meta_name(platform) in ONEBOT_PLATFORM_NAMES


def _looks_like_onebot_client(client) -> bool:
    if client is None:
        return False
    return bool(
        callable(getattr(client, "call_action", None))
        or callable(getattr(getattr(client, "api", None), "call_action", None))
        or callable(getattr(client, "get_cookies", None))
        or callable(getattr(client, "get_credentials", None))
    )


def _extract_onebot_client(platform):
    getter = getattr(platform, "get_client", None)
    if callable(getter):
        try:
            client = getter()
        except Exception:
            client = None
        if client is not None:
            return client
    for attr in ("bot", "client"):
        candidate = getattr(platform, attr, None)
        if _looks_like_onebot_client(candidate):
            return candidate
    return None


def _iter_host_platforms(context, *, platform_ids=()):
    """Collect loaded host platform instances across all AstrBot API generations."""
    if context is None:
        return ()
    found = []
    seen = set()

    def _add(item):
        if item is not None and id(item) not in seen:
            seen.add(id(item))
            found.append(item)

    manager = getattr(context, "platform_manager", None)
    if manager is not None:
        get_insts = getattr(manager, "get_insts", None)
        if callable(get_insts):
            try:
                for inst in (get_insts() or ()):
                    _add(inst)
            except Exception:
                pass
        for inst in (getattr(manager, "platform_insts", None) or ()):
            _add(inst)
        inst_map = getattr(manager, "_inst_map", None)
        if isinstance(inst_map, Mapping):
            for entry in inst_map.values():
                if isinstance(entry, Mapping):
                    _add(entry.get("inst"))
                else:
                    _add(entry)
    platforms = getattr(context, "platforms", None)
    if isinstance(platforms, Mapping):
        for inst in platforms.values():
            _add(inst)
    elif isinstance(platforms, (list, tuple, set)):
        for inst in platforms:
            _add(inst)
    single = getattr(context, "platform", None)
    if single is not None:
        _add(single)
    lookup = getattr(context, "get_platform_inst", None)
    if callable(lookup) and platform_ids:
        for pid in platform_ids:
            if not isinstance(pid, str) or not pid.strip():
                continue
            try:
                inst = lookup(pid.strip())
            except Exception:
                continue
            if inst is None:
                continue
            # When platform_manager is omitted (e.g. partial host fixtures), only
            # surface get_platform_inst entries once their OneBot channel is ready.
            if manager is None:
                client = _extract_onebot_client(inst)
                if client is None or not bot_ws_ready(client):
                    continue
            _add(inst)
    return tuple(found)


def has_configured_onebot_platform(context) -> bool:
    """Whether AstrBot's platform config declares an enabled OneBot/aiocqhttp adapter."""
    manager = getattr(context, "platform_manager", None)
    if manager is None:
        return False
    configs = getattr(manager, "platforms_config", None)
    if not isinstance(configs, (list, tuple)):
        astrbot_config = getattr(manager, "astrbot_config", None)
        if isinstance(astrbot_config, Mapping):
            configs = astrbot_config.get("platform")
    if not isinstance(configs, (list, tuple)):
        return False
    for entry in configs:
        if not isinstance(entry, Mapping):
            continue
        if entry.get("enable") is False:
            continue
        kind = str(entry.get("type") or "").strip().lower()
        if kind in ONEBOT_PLATFORM_NAMES:
            return True
    return False


def _bot_owns_self_id(bot, self_id: str) -> bool:
    target = str(self_id or "").strip()
    if not target or bot is None:
        return False
    clients = getattr(bot, "_wsr_api_clients", None)
    if clients is None:
        wsr_api = getattr(getattr(bot, "_api", None), "_wsr_api", None)
        clients = getattr(wsr_api, "_api_clients", None) if wsr_api is not None else None
    if isinstance(clients, Mapping) and any(str(key) == target and bool(ws) for key, ws in clients.items()):
        return True
    for attr in ("self_id", "bot_self_id"):
        raw = getattr(bot, attr, None)
        if not callable(raw) and str(raw or "").strip() == target:
            return True
    return False


def qzone_bot_candidates(context, *, platform_ids=()):
    """Every loaded aiocqhttp/OneBot client, in deterministic host order."""
    found = []
    for platform in _iter_host_platforms(context, platform_ids=platform_ids):
        if not _is_onebot_platform(platform):
            continue
        client = _extract_onebot_client(platform)
        if client is not None and all(client is not item for item in found):
            found.append(client)
    return tuple(found)


def manual_qzone_cookie(data_root=None):
    text = str(environ.get("QZONE_COOKIE") or "").strip()
    if text:
        return text
    if data_root is None:
        return ""
    try:
        candidate = data_root / COOKIE_FILE_NAME
        return candidate.read_text(encoding="utf-8").strip() if candidate.is_file() else ""
    except OSError:
        return ""


def build_qzone_transport(context, *, data_root=None, bot_selector=None,
                          preferred_provider_ids=(), platform_ids=()):
    """Build an available transport; absent accounts and credentials expose no tools."""
    if context is not None:
        try:
            from companion_v2.qzone.media import register_host_vision_resolver
            register_host_vision_resolver(
                make_host_qzone_vision_resolver(context, preferred_provider_ids=preferred_provider_ids)
            )
        except Exception:
            pass
    if (not qzone_bot_candidates(context, platform_ids=platform_ids)
            and not has_configured_onebot_platform(context)
            and not manual_qzone_cookie(data_root)):
        return None

    def bot(self_id: str = ""):
        candidates = qzone_bot_candidates(context, platform_ids=platform_ids)
        if bot_selector is not None:
            candidates = tuple(item for item in candidates if bot_selector(item)) or candidates
        if not candidates:
            return None
        target = str(self_id or "").strip()
        if target:
            matched = next((item for item in candidates if _bot_owns_self_id(item, target)), None)
            if matched is not None:
                return matched
        return candidates[0]

    return QzoneHttpClient(bot_provider=bot, manual_cookie=lambda: manual_qzone_cookie(data_root))


__all__ = [
    "COOKIE_FILE_NAME",
    "ONEBOT_PLATFORM_NAMES",
    "build_qzone_transport",
    "has_configured_onebot_platform",
    "make_host_qzone_vision_resolver",
    "manual_qzone_cookie",
    "qzone_bot_candidates",
]
