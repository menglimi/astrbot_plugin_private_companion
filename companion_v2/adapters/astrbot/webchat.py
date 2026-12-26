"""Authenticate AstrBot built-in WebChat (ChatUI) private routes.

AstrBot's WebChatAdapter runs in-process without an external IM client:
``platform.meta()`` exposes ``name="webchat"`` and ``id="webchat"``, while each
ChatUI conversation carries ``sender.user_id = username`` and
``session_id = f"webchat!{username}!{cid}"``.
"""

from __future__ import annotations

from .native import _platform_alive_without_client, route_id


def _valid_cid(value: object) -> bool:
    return (
        type(value) is str
        and 0 < len(value) <= 128
        and ":" not in value
        and not any(char.isspace() or ord(char) < 32 or ord(char) == 127 for char in value)
    )


def parse_webchat_session(session_id: object) -> tuple[str, str] | None:
    """Parse ``webchat!{username}!{cid}`` into ``(username, cid)``, or ``None``."""
    if type(session_id) is not str or not session_id.startswith("webchat!"):
        return None
    parts = session_id.split("!", 2)
    if len(parts) != 3 or parts[0] != "webchat":
        return None
    _, raw_username, cid = parts
    try:
        username = route_id(raw_username)
    except ValueError:
        return None
    if not _valid_cid(cid):
        return None
    return username, cid


def is_webchat_session_for(session_id: object, username: object) -> bool:
    """Return True iff ``session_id`` is a valid WebChat conversation owned by ``username``."""
    if type(session_id) is not str or type(username) is not str:
        return False
    try:
        owner = route_id(username)
    except ValueError:
        return False
    prefix = f"webchat!{owner}!"
    if not session_id.startswith(prefix):
        return False
    return _valid_cid(session_id[len(prefix):])


def event_session(event: object) -> str:
    """Validate an inbound WebChat event and return its authenticated ``webchat!{username}!{cid}``."""
    meta = getattr(event, "platform_meta", None)
    message = getattr(event, "message_obj", None)
    session = getattr(event, "session", None)
    if getattr(meta, "name", None) != "webchat":
        raise ValueError("WebChat event does not identify the webchat platform")
    platform_id = route_id(getattr(meta, "id", None))
    sender_id = route_id(getattr(getattr(message, "sender", None), "user_id", None))
    session_id = getattr(session, "session_id", None)
    raw = getattr(message, "raw_message", None)
    if (
        not isinstance(raw, tuple) or len(raw) < 3
        or raw[0] != sender_id or not _valid_cid(raw[1])
        or session_id != f"webchat!{sender_id}!{raw[1]}"
        or getattr(message, "group_id", None)
        or sender_id == platform_id
        or getattr(getattr(message, "type", None), "value", None) != "FriendMessage"
        or getattr(getattr(session, "message_type", None), "value", None) != "FriendMessage"
        or getattr(session, "platform_id", None) != platform_id
        or getattr(session, "platform_name", None) != platform_id
        or getattr(message, "session_id", None) != session_id
        or getattr(event, "unified_msg_origin", None) != f"{platform_id}:FriendMessage:{session_id}"
    ):
        raise ValueError("WebChat event does not identify its original private session")
    return session_id


def webchat_adapter_alive(platform: object) -> bool:
    """Check whether AstrBot's built-in WebChatAdapter instance is live."""
    if platform is None:
        return False
    shutdown = getattr(platform, "_shutdown_event", None)
    is_set = getattr(shutdown, "is_set", None)
    if callable(is_set):
        try:
            if is_set():
                return False
        except Exception:
            return False
    status = getattr(platform, "status", None)
    if status is not None:
        raw_status = getattr(status, "name", None) or getattr(status, "value", None) or str(status)
        if str(raw_status).strip().upper() in {"STOPPED", "ERROR"}:
            return False
    return _platform_alive_without_client(platform)
