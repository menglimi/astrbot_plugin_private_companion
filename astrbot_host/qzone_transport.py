"""One place that decides which OneBot client and which manual session QQ Zone uses.

Both hosts (single target and multi target) need the same two answers, and both
must keep credentials out of the plugin configuration. The manual session is read
from ``QZONE_COOKIE`` or ``<data root>/qzone_cookie.txt`` -- never from settings,
never from the previous plugin, and never written back anywhere.
"""

from __future__ import annotations

from collections.abc import Mapping
from os import environ

from .qzone_client import QzoneHttpClient, bot_ws_ready


COOKIE_FILE_NAME = "qzone_cookie.txt"


def _has_active_ws(client) -> bool:
    clients = getattr(client, "_wsr_api_clients", None)
    if isinstance(clients, Mapping):
        return any(bool(ws) for ws in clients.values())
    return bot_ws_ready(client)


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


def build_qzone_transport(context, *, data_root=None, bot_selector=None):
    """Build an available transport; absent accounts and credentials expose no tools."""
    if not qzone_bot_candidates(context) and not manual_qzone_cookie(data_root):
        return None

    def bot():
        candidates = qzone_bot_candidates(context)
        if bot_selector is not None:
            candidates = tuple(item for item in candidates if bot_selector(item)) or candidates
        if not candidates:
            return None
        ready = tuple(item for item in candidates if _has_active_ws(item))
        return ready[0] if ready else candidates[0]

    return QzoneHttpClient(bot_provider=bot, manual_cookie=lambda: manual_qzone_cookie(data_root))


__all__ = ["COOKIE_FILE_NAME", "build_qzone_transport", "manual_qzone_cookie", "qzone_bot_candidates"]
