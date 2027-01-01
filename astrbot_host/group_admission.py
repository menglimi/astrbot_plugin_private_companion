"""Group trigger facts from the authenticated native message components."""

from collections.abc import Mapping
from companion_v2.adapters.astrbot.group_mentions import bot_mention_ids, official_mention_targets


def _reply_preview_text(value: str, max_chars: int) -> str:
    cleaned = " ".join(value.split())
    return cleaned[:max_chars] + ("…" if len(cleaned) > max_chars else "")


def _extract_reply_preview(part, *, max_chars: int = 120) -> str:
    for attr in ("message_str", "text"):
        val = getattr(part, attr, None)
        if isinstance(val, str) and val.strip():
            return _reply_preview_text(val, max_chars)
    chain = getattr(part, "chain", None)
    if isinstance(chain, (list, tuple)):
        pieces = []
        for item in chain:
            if isinstance(item, Mapping):
                data = item.get("data") if isinstance(item.get("data"), Mapping) else {}
                if item.get("type") == "text" and isinstance(data.get("text"), str):
                    pieces.append(data["text"])
            else:
                kind = getattr(getattr(item, "type", None), "value", getattr(item, "type", None))
                if kind == "Plain" and isinstance(getattr(item, "text", None), str):
                    pieces.append(item.text)
        return _reply_preview_text("".join(pieces), max_chars)
    return ""


def group_trigger_facts(event, account_id):
    message = event.message_obj
    raw = getattr(message, "raw_message", None)
    segments = raw.get("message") if isinstance(raw, Mapping) else None
    parts = segments if isinstance(segments, list) else getattr(message, "message", ())
    bot_ids = bot_mention_ids(event, account_id)
    mentioned, mentions_others, mentions_all, has_image, replies = False, False, False, False, []
    mentioned_others = []
    mentioned_other_names: dict[str, str] = {}
    for part in parts:
        if isinstance(part, Mapping):
            kind, data = part.get("type"), part.get("data", {})
            if not isinstance(data, Mapping):
                continue
            qq, identifier = data.get("qq"), data.get("id")
            inline_name = data.get("name")
        else:
            kind = getattr(getattr(part, "type", None), "value", getattr(part, "type", None))
            qq, identifier = getattr(part, "qq", None), getattr(part, "id", None)
            inline_name = getattr(part, "name", None)
        if kind in ("at", "At"):
            if str(qq) in bot_ids:
                mentioned = True
            elif str(qq) == "all":
                mentions_all = True
            else:
                mentions_others = True
                if qq is not None and str(qq).strip():
                    oid = str(qq).strip()
                    mentioned_others.append(oid)
                    if isinstance(inline_name, str) and inline_name.strip():
                        clean_nm = " ".join(inline_name.split()).strip().lstrip("@")[:48]
                        if clean_nm and clean_nm != oid and oid not in mentioned_other_names:
                            mentioned_other_names[oid] = clean_nm
        elif kind in ("reply", "Reply") and identifier is not None:
            replies.append(str(identifier))
        elif kind in ("image", "Image"):
            has_image = True
    native_wakeup = getattr(event, "is_at_or_wake_command", False) is True
    targets = official_mention_targets(event)
    if getattr(getattr(event, "platform_meta", None), "name", None) == "discord":
        # AstrBot strips the leading mention and wakes on role pings too.
        # Reply pings alone are not explicit mentions.
        content = getattr(raw, "content", "")
        targets = tuple(str(user.id) for user in getattr(raw, "mentions", ())
                        if f"<@{user.id}>" in content or f"<@!{user.id}>" in content)
        mentions_all = bool(getattr(raw, "mention_everyone", False))
        implicit_ping = any(str(user.id) in bot_ids and str(user.id) not in targets
                            for user in getattr(raw, "mentions", ()))
        roles = getattr(raw, "role_mentions", ())
        # Discord's managed bot role identifies its owner even when names collide.
        if roles:
            from companion_v2.adapters.astrbot.discord_channel import managed_bot_role
            login = getattr(getattr(getattr(event, "client", None), "user", None), "id", None)
            if login is not None and str(login) in bot_ids and any(
                managed_bot_role(role, login)
                and f"<@&{role.id}>" in content for role in roles
            ):
                mentioned = True
        if roles or mentions_all or implicit_ping:
            native_wakeup = False
        for user in getattr(raw, "mentions", ()):
            uid = str(user.id)
            if uid in targets and uid not in bot_ids:
                mentioned_other_names[uid] = " ".join(user.display_name.split())[:48]
    for target in targets:
        if target in bot_ids:
            mentioned = True
        elif target == "all":
            mentions_all = True
        else:
            mentions_others = True
            if target:
                mentioned_others.append(str(target).strip())
    # Only a top-level reply with the same native ID establishes an addressee.
    # Forwarded messages and deeper quotes are context, never invitations.
    has_raw_segments = isinstance(segments, list)
    senders = set()
    quoted_sender_id = ""
    quoted_sender_name = ""
    quoted_text_preview = ""
    if getattr(getattr(event, "platform_meta", None), "name", None) == "discord":
        # Admission may run before AstrBot has populated Reply. Only trust the verified reference.
        from companion_v2.adapters.astrbot.discord_channel import channel_quote
        original = channel_quote(raw)
        replies = []
        if original is not None:
            replies.append(str(original.id))
            quoted_sender_id = str(original.author.id)
            senders.add(quoted_sender_id)
            quoted_sender_name = " ".join(original.author.display_name.split())[:48]
            quoted_text_preview = _reply_preview_text(original.content, 120)
        reply_parts = ()
    else:
        reply_parts = getattr(message, "message", ())
    for part in reply_parts:
        kind = getattr(getattr(part, "type", None), "value", getattr(part, "type", None))
        if kind in ("Reply", "reply"):
            part_id = str(getattr(part, "id", ""))
            # When OneBot raw_message segments exist, strictly require part_id
            # to match a verified top-level raw reply segment (prevents nested
            # forward or synthetic Reply components from spoofing triggers).
            if has_raw_segments:
                if part_id not in replies:
                    continue
            elif replies and part_id not in replies:
                continue
            sender = str(getattr(part, "sender_id", "") or "").strip()
            if sender:
                senders.add(sender)
                if not quoted_sender_id:
                    quoted_sender_id = sender
            if not quoted_sender_name:
                for attr in ("sender_nickname", "sender_name"):
                    raw_qname = getattr(part, attr, None)
                    if isinstance(raw_qname, str) and raw_qname.strip():
                        quoted_sender_name = " ".join(raw_qname.split()).strip()[:48]
                        break
            if not quoted_text_preview:
                quoted_text_preview = _extract_reply_preview(part, max_chars=120)
    quoted_bot = bool(senders and senders <= bot_ids)
    quoted_other = bool(senders - bot_ids)
    # is_wake also means an event listener activated, so it is not a reply trigger.
    return {"mentioned": mentioned,
            "native_wakeup": native_wakeup,
            "mentions_others": mentions_others, "reply_ids": tuple(dict.fromkeys(replies)),
            "mentions_all": mentions_all, "quoted_bot": quoted_bot, "quoted_other": quoted_other,
            "has_image": has_image,
            "mentioned_other_ids": tuple(dict.fromkeys(mentioned_others)),
            "mentioned_other_names": mentioned_other_names,
            "quoted_sender_ids": tuple(sorted(senders - bot_ids)),
            "quoted_sender_id": quoted_sender_id,
            "quoted_sender_name": quoted_sender_name,
            "quoted_text_preview": quoted_text_preview}


def mentioned_account_ids(event):
    """Read @ targets from the authenticated native component chain."""
    message = getattr(getattr(event, "message_obj", None), "message", ())
    found = []
    for part in message or ():
        if isinstance(part, Mapping):
            kind, data = part.get("type"), part.get("data", {})
            target = data.get("qq") if isinstance(data, Mapping) else None
        else:
            kind = getattr(getattr(part, "type", None), "value", getattr(part, "type", None))
            target = getattr(part, "qq", None)
        if kind not in ("at", "At") or target is None:
            continue
        value = str(target)
        if value.isascii() and value.isdecimal():
            found.append(value)
    return tuple(dict.fromkeys(found))


def mentioned_other_account_ids(event, account_id):
    """Read non-bot, non-all @ target IDs from the authenticated native component chain."""
    if getattr(event, "message_obj", None) is None:
        return ()
    return group_trigger_facts(event, account_id)["mentioned_other_ids"]
