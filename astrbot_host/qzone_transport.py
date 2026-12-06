"""One place that decides which OneBot client and which manual session QQ Zone uses.

Both hosts (single target and multi target) need the same two answers, and both
must keep credentials out of the plugin configuration. The manual session is read
from ``QZONE_COOKIE`` or ``<data root>/qzone_cookie.txt`` -- never from settings,
never from the previous plugin, and never written back anywhere.
"""

from __future__ import annotations

from os import environ

from .live_provider_catalog import (
    get_live_provider,
    list_live_text_providers,
    provider_supports_modality,
)
from .qzone_client import QzoneHttpClient


COOKIE_FILE_NAME = "qzone_cookie.txt"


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
            data_url = f"data:image/jpeg;base64,{payload}"
            response = await selected.text_chat(prompt=prompt, image_urls=[data_url], max_tokens=max_tokens)
            text = getattr(response, "completion_text", response)
            return str(text or "").strip()

        return _vision_call

    return resolve


def qzone_bot_candidates(context):
    """Every loaded aiocqhttp client, in host order."""
    manager = getattr(context, "platform_manager", None)
    found = []
    for platform in (getattr(manager, "platform_insts", None) or ()):
        meta = getattr(platform, "meta", None)
        if not callable(meta) or getattr(meta(), "name", "") != "aiocqhttp":
            continue
        client = platform.get_client() if callable(getattr(platform, "get_client", None)) else None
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


def build_qzone_transport(context, *, data_root=None, bot_selector=None, preferred_provider_ids=()):
    """Build an available transport; absent accounts and credentials expose no tools."""
    if context is not None:
        try:
            from companion_v2.qzone.media import register_host_vision_resolver
            register_host_vision_resolver(
                make_host_qzone_vision_resolver(context, preferred_provider_ids=preferred_provider_ids)
            )
        except Exception:
            pass
    if not qzone_bot_candidates(context) and not manual_qzone_cookie(data_root):
        return None

    def bot():
        candidates = qzone_bot_candidates(context)
        if bot_selector is not None:
            candidates = tuple(item for item in candidates if bot_selector(item)) or candidates
        return candidates[0] if candidates else None

    return QzoneHttpClient(bot_provider=bot, manual_cookie=lambda: manual_qzone_cookie(data_root))


__all__ = [
    "COOKIE_FILE_NAME",
    "build_qzone_transport",
    "make_host_qzone_vision_resolver",
    "manual_qzone_cookie",
    "qzone_bot_candidates",
]
