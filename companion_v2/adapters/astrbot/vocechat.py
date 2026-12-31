"""VoceChat webhook identities for the AstrBot VoceChat adapter."""

from collections.abc import Mapping

from .native import account_number, native_id


def account_identity(platform):
    """UIDs are local to a VoceChat server. A key rotation keeps the same bot."""
    server = str(getattr(platform, "server_url", "") or "").strip().rstrip("/")
    try:
        uid = account_number(getattr(platform, "default_bot_self_uid", None))
    except ValueError:
        return None
    return ("vocechat", server, uid) if server else None


def adapter_ready(platform):
    # The adapter has no SDK client. Its listener is the actual connection.
    stop = getattr(platform, "_stop_event", None)
    if stop is not None and stop.is_set():
        return False
    if hasattr(platform, "_webhook_site"):
        server = getattr(platform._webhook_site, "_server", None)
        if server is None or not server.is_serving():
            return False
    status = getattr(platform, "status", None)
    return (getattr(status, "value", status) not in ("stopped", "error")
            and account_identity(platform) is not None
            and callable(getattr(platform, "send_by_session", None)))


def event_session(event):
    """Check the original recipient before accepting the adapter's projection.

    A private webhook targets the bot, but replies go to the sender. A channel
    targets the same gid in both directions. Never treat an unknown target as a DM.
    """
    message, session, meta = event.message_obj, event.session, event.platform_meta
    adapter = event.adapter
    raw = message.raw_message
    target = raw.get("target") if isinstance(raw, Mapping) else None
    if not isinstance(target, Mapping):
        raise ValueError("missing VoceChat webhook target")
    sender = account_number(raw.get("from_uid"))
    bot = account_number(adapter.default_bot_self_uid)
    origin = adapter.meta()
    mid = native_id(raw.get("mid"))
    if (sender == bot or sender != message.sender.user_id or message.self_id != bot
            or origin.name != "vocechat" or meta.name != origin.name or origin.id != meta.id
            or not mid.isascii() or not mid.isdecimal() or mid != message.message_id):
        raise ValueError("VoceChat sender, instance or message changed")
    if target.get("gid") is not None and target.get("uid") is None:
        kind, peer = "GroupMessage", account_number(target["gid"])
        if message.group_id != peer:
            raise ValueError("VoceChat channel changed")
    elif target.get("gid") is None and not message.group_id and account_number(target.get("uid")) == bot:
        kind, peer = "FriendMessage", sender
    else:
        raise ValueError("unexpected VoceChat recipient")
    if (message.type.value != kind or session.message_type.value != kind
            or session.platform_id != meta.id or session.platform_name != meta.id
            or message.session_id != peer or session.session_id != peer
            or event.unified_msg_origin != f"{meta.id}:{kind}:{peer}"):
        raise ValueError("VoceChat session changed")
    return peer
