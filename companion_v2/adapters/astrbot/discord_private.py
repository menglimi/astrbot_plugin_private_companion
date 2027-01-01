"""Authenticate Discord DMs and deliver Discord messages with native acknowledgements."""

from companion_v2.execution.models import TaskError
from companion_v2.foundation.refs import ScopeKind

from .native import account_number, bounded_native_lookup, native_platform_client


class DiscordNotSent(TaskError):
    """The message could not be sent and no packet was accepted."""


def bot_id(client):
    return account_number(getattr(getattr(client, "user", None), "id", None))


def _dm_matches(channel, channel_id, participant_id):
    from discord import DMChannel

    return (isinstance(channel, DMChannel) and str(channel.id) == channel_id
            and str(getattr(channel.recipient, "id", "")) == participant_id)


def event_session(event):
    from discord import DMChannel, Message
    from astrbot.core.platform.sources.discord.discord_platform_event import DiscordPlatformEvent

    if not isinstance(event, DiscordPlatformEvent):
        raise ValueError("Discord requires its original platform event")
    message, session, meta = event.message_obj, event.session, event.platform_meta
    raw = message.raw_message
    channel_id = account_number(session.session_id)
    sender_id = account_number(message.sender.user_id)
    login = bot_id(event.client)
    if (meta.name != "discord" or event.interaction_followup_webhook is not None
            or not isinstance(raw, Message) or raw.guild is not None or raw.webhook_id is not None
            or raw.author.bot or str(raw.author.id) != sender_id or sender_id == login
            or not isinstance(raw.channel, DMChannel) or str(raw.channel.id) != channel_id
            or (raw.channel.recipient is None and raw.channel.me is not event.client.user)
            or (raw.channel.recipient is not None and not _dm_matches(raw.channel, channel_id, sender_id))
            or str(raw.id) != message.message_id or message.self_id != login
            or message.group_id or getattr(message.type, "value", None) != "FriendMessage"
            or getattr(session.message_type, "value", None) != "FriendMessage"
            or session.platform_id != meta.id or session.platform_name != meta.id
            or message.session_id != channel_id
            or event.unified_msg_origin != f"{meta.id}:FriendMessage:{channel_id}"):
        raise ValueError("Discord event does not identify its original private channel")
    return channel_id


async def restore_reply_images(event):
    """Restore missing Discord quote components only after verifying the original DM."""
    import aiohttp
    import discord
    from astrbot.core.message.components import Image, Plain, Reply

    raw = event.message_obj.raw_message
    if raw.type != discord.MessageType.reply or raw.reference is None:
        return
    ref = raw.reference
    if not ref.message_id or ref.channel_id != raw.channel.id or ref.guild_id is not None:
        return
    parts = event.message_obj.message
    reply = next((p for p in parts if isinstance(p, Reply) and str(p.id) == str(ref.message_id)), None)
    if reply is None and any(isinstance(p, Reply) for p in parts):
        return
    if reply is not None and any(isinstance(p, Image) for p in reply.chain or ()):
        return
    original = ref.resolved
    if original is None:
        original = ref.cached_message
    if original is None:
        # Never repeat a failed SDK lookup when no quote was materialized.
        if reply is None:
            return
        # The SDK may have fetched a text-only Reply without retaining the original.
        try:
            original = await bounded_native_lookup(raw.channel.fetch_message(ref.message_id),
                                                   operation="discord_quote")
        except (discord.DiscordException, aiohttp.ClientError, OSError, TaskError):
            return
    if (not isinstance(original, discord.Message) or original.id != ref.message_id
            or not isinstance(original.channel, discord.DMChannel) or original.channel.id != raw.channel.id
            or original.guild is not None or original.webhook_id is not None
            or original.author.id not in (event.client.user.id, raw.author.id)
            or (reply is not None and str(original.author.id) != str(reply.sender_id))):
        return
    if reply is None:
        # AstrBot 4.28 supplies the native reference but no Reply component.
        reply = Reply(id=str(original.id), sender_id=str(original.author.id),
                      sender_nickname=original.author.display_name, message_str=original.content,
                      chain=[Plain(text=original.content)] if original.content else [])
        parts.insert(0, reply)
    append_quote_images(raw, original, parts, reply)


def append_quote_images(raw, original, parts, reply, *, channel_id=None):
    """Share the attachment budget between the direct message and its one native quote."""
    from urllib.parse import urlsplit
    from astrbot.core.message.components import Image
    from companion_v2.conversation.media.models import MAX_INPUT_IMAGES, MAX_TURN_BYTES
    from companion_v2.conversation.media.vision_cache import MAX_SOURCE_IMAGE_BYTES

    remaining = MAX_INPUT_IMAGES - sum(isinstance(p, Image) for p in parts)
    # Discord reports source bytes. AstrBot resizes the image later for the model.
    budget = MAX_TURN_BYTES - sum(a.size for a in raw.attachments if (a.content_type or "").lower().startswith("image/"))
    images = []
    for attachment in original.attachments:
        if remaining <= 0:
            break
        if ((attachment.content_type or "").lower() not in {"image/png", "image/jpeg", "image/webp", "image/gif"}
                or not 0 < attachment.size <= min(budget, MAX_SOURCE_IMAGE_BYTES)
                or not attachment.url.startswith(("https://cdn.discordapp.com/attachments/",
                                                  "https://media.discordapp.net/attachments/"))):
            continue
        if channel_id is not None:
            path = urlsplit(attachment.url).path
            prefix = f"/attachments/{channel_id}/{attachment.id}/"
            filename = path.removeprefix(prefix)
            if filename in ("", ".", "..") or "/" in filename:
                continue
        images.append(Image(file=attachment.url, filename=attachment.filename))
        remaining -= 1
        budget -= attachment.size
    if images:
        reply.chain = [*(reply.chain or ()), *images]


async def resolve_dm(client, channel_id, participant_id, *, event=None):
    """Pycord gateway DMs have no recipient until the full channel is resolved."""
    import discord

    channel = event.message_obj.raw_message.channel if event is not None else None
    if channel is None or channel.recipient is None:
        channel = client.get_channel(int(channel_id))
    if channel is None or (isinstance(channel, discord.DMChannel) and channel.recipient is None):
        try:
            channel = await bounded_native_lookup(client.fetch_channel(int(channel_id)), operation="discord_dm")
        except (discord.DiscordException, TaskError, OSError) as error:
            raise DiscordNotSent("discord_channel_unavailable", "Discord could not verify the private channel") from error
    if not _dm_matches(channel, channel_id, participant_id):
        raise DiscordNotSent("host_route_changed", "the Discord private channel belongs to a different participant")
    return channel


def _split_text(text):
    """Bound each packet in UTF-16 units, preferring lines and intact emoji."""
    import regex
    from companion_v2.conversation.markdown_stream_state import scan_markdown_state

    def units(value):
        return len(value.encode("utf-16-le")) // 2

    prefix = ""
    offset = 0
    while offset < len(text):
        # Leave room for a line break and closing fence when splitting code.
        remaining = text[offset:offset + 2001]
        if units(prefix + remaining) <= 2000:
            if (prefix + remaining).strip():
                yield prefix + remaining
            return
        limit = 1996 if prefix or "```" in remaining else 2000
        capacity = limit - units(prefix)
        end = offset
        for match in regex.finditer(r"\X", text, pos=offset):
            width = units(match[0])
            if width > capacity:
                if end == offset:
                    raise DiscordNotSent("discord_component_unsupported", "One grapheme exceeds the packet limit")
                break
            capacity -= width
            end = match.end()
        line = text.rfind("\n", offset, end) + 1
        if line > offset and text[offset:line].strip():
            end = line
        packet = prefix + text[offset:end]
        fence = scan_markdown_state(packet).open_fence
        continuation = ""
        if fence and fence.char == "`" and fence.length == 3:
            header = packet[fence.start:].partition("\n")[0]
            if header.startswith("```") and units(header) <= 80:
                # Move a new block to the next packet if it fits there. For
                # longer blocks, reopen with the same language on each packet.
                if fence.start and not prefix and packet[:fence.start].strip():
                    end = offset + fence.start
                    packet = text[offset:end]
                else:
                    continuation = header + "\n"
                    if packet == continuation and not prefix:
                        # Only the opening line fit before a very long code line.
                        offset = end
                        prefix = continuation
                        continue
                    packet += ("" if packet.endswith("\n") else "\n") + "```"
        if packet.strip():
            yield packet
        prefix, offset = continuation, end


async def send_private_chain(platform, scope, chain, *, before_send, event=None):
    if scope.kind is not ScopeKind.PRIVATE:
        raise DiscordNotSent("host_route_mismatch", "Discord delivery requires the original private route")
    return await send_discord_chain(platform, scope, chain, before_send=before_send, event=event)


async def send_discord_chain(platform, scope, chain, *, before_send, event=None):
    """Share packetization, dispatch fences and receipts across both Discord transports."""
    import discord
    from astrbot.core.message.components import At, AtAll, Face, File, Image, Plain, Record, Reply, Video
    from astrbot.core.message.message_event_result import MessageChain
    from astrbot.core.platform.astrbot_message import AstrBotMessage
    from astrbot.core.platform.message_type import MessageType
    from astrbot.core.platform.sources.discord.discord_platform_event import DiscordPlatformEvent

    channel_id = account_number(scope.session_id)
    if platform.meta().name != "discord" or platform.meta().id != scope.platform:
        raise DiscordNotSent("host_route_mismatch", "Discord delivery requires the original platform")
    client = native_platform_client(platform)
    login = bot_id(client)
    if scope.kind is ScopeKind.GROUP:
        from .discord_channel import text_channel
        from .group import group_event_route

        if scope.account_id != scope.platform or scope.native_scope_id != channel_id:
            raise DiscordNotSent("host_route_mismatch", "Discord requires the original channel")
        if event is not None and (event.client is not client or group_event_route(event).route_key != (
                scope.platform, scope.account_id, channel_id)):
            raise DiscordNotSent("host_route_changed", "the original Discord group event changed")
        participant_id = None
        channel = text_channel(client, channel_id, sending=True)
        guild_id = channel.guild.id

        def route_current():
            return text_channel(client, channel_id, sending=True) is channel and channel.guild.id == guild_id

    elif scope.kind is ScopeKind.PRIVATE:
        participant_id = account_number(scope.native_scope_id)
        if event is not None and (event.client is not client or event_session(event) != channel_id
                                  or event.message_obj.sender.user_id != participant_id):
            raise DiscordNotSent("host_route_changed", "the original Discord private event changed")
        channel = await resolve_dm(client, channel_id, participant_id, event=event)

        def route_current():
            return _dm_matches(channel, channel_id, participant_id)

    else:
        raise DiscordNotSent("host_route_mismatch", "unsupported Discord route")

    text_parts, attachments = [], []
    mention_peer = False
    reference = None
    for part in chain.chain:
        if isinstance(part, Plain):
            text_parts.append(part.text)
        elif isinstance(part, At):
            if str(part.qq) == participant_id:
                text_parts.append(f"<@{participant_id}>")
                mention_peer = True
        elif isinstance(part, AtAll):
            continue
        elif isinstance(part, Face):
            text_parts.append(f"[QQ表情 {part.id}]")
        elif isinstance(part, Reply):
            reference = discord.MessageReference(message_id=int(account_number(part.id)),
                                                 channel_id=int(channel_id), fail_if_not_exists=False)
        elif isinstance(part, (Image, Record, Video, File)):
            attachments.append(part)
        else:
            raise DiscordNotSent("discord_component_unsupported", "Discord delivery does not support this component")

    files, embeds = [], []
    if attachments:
        if event is None:
            message = AstrBotMessage()
            message.type = MessageType.GROUP_MESSAGE if scope.kind is ScopeKind.GROUP else MessageType.FRIEND_MESSAGE
            converter = DiscordPlatformEvent("", message, platform.meta(), channel_id, client)
        else:
            converter = event
        _, files, _, embeds, _ = await converter._parse_to_discord(MessageChain(chain=attachments))
    try:
        if len(files) + len(embeds) != len(attachments):
            raise DiscordNotSent("discord_attachment_unavailable", "Discord could not prepare every attachment")
        chunks = tuple(_split_text("".join(text_parts))) or (None,)
        if chunks == (None,) and not attachments:
            raise DiscordNotSent("empty_message", "the Discord message has no visible content")
        allowed_mentions = discord.AllowedMentions(
            everyone=False, roles=False, replied_user=False,
            users=[discord.Object(id=int(participant_id))] if mention_peer else False,
        )
        identifiers = []
        for index, chunk in enumerate(chunks):
            options = {"allowed_mentions": allowed_mentions}
            if chunk is not None:
                options["content"] = chunk
            if index == 0:
                if files:
                    options["files"] = files
                if embeds:
                    options["embeds"] = embeds
                if reference is not None:
                    options["reference"] = reference
            try:
                await before_send()
                if (native_platform_client(platform) is not client or bot_id(client) != login
                        or not route_current()):
                    raise TaskError("host_connection_changed", "Discord route changed during delivery")
                sent = await channel.send(**options)
            except Exception as error:
                # A refusal on packet N cannot prove packets 1..N-1 were unsent.
                # Do not expose a 4xx to the core retry classifier after a partial send.
                if identifiers:
                    raise TaskError("discord_partial_delivery", "Discord accepted part of the reply") from error
                if isinstance(error, discord.HTTPException) and error.status in {400, 403, 404}:
                    raise DiscordNotSent("discord_message_rejected", "Discord rejected the message") from error
                raise
            if str(getattr(getattr(sent, "channel", None), "id", "")) != channel_id:
                raise TaskError("discord_receipt_unknown", "Discord did not confirm the original channel")
            identifiers.append(account_number(getattr(sent, "id", None)))
        return tuple(identifiers)
    finally:
        for file in files:
            file.close()
