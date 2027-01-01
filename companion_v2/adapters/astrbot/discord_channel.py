"""Discord guild text channels, keyed by channel ID in AstrBot group sessions."""

from companion_v2.execution.models import TaskError

from .discord_private import DiscordNotSent, append_quote_images, bot_id
from .native import account_number


def text_channel(client, channel_id, *, sending=False):
    """Use only the current gateway cache. A cache miss must never fall back to a DM."""
    import discord

    channel = client.get_channel(int(account_number(channel_id)))
    if (not isinstance(channel, discord.TextChannel) or channel.type != discord.ChannelType.text
            or str(channel.id) != channel_id or not isinstance(channel.guild, discord.Guild)
            or channel.guild.unavailable):
        raise DiscordNotSent("host_route_changed", "Discord text channel is unavailable")
    member = channel.guild.me
    if member is None or str(member.id) != bot_id(client):
        raise DiscordNotSent("host_account_changed", "Discord guild membership changed")
    permissions = channel.permissions_for(member)
    if not permissions.view_channel or (sending and not permissions.send_messages):
        raise DiscordNotSent("discord_channel_forbidden", "Discord channel permission is unavailable")
    return channel


def verify_channel_event(event, sender, group, event_id):
    import discord
    from astrbot.core.platform.sources.discord.discord_platform_event import DiscordPlatformEvent

    message = event.message_obj
    raw = getattr(message, "raw_message", None)
    try:
        if (isinstance(event, DiscordPlatformEvent) and event.interaction_followup_webhook is None
                and isinstance(raw, discord.Message) and raw.webhook_id is None
                and raw.type in (discord.MessageType.default, discord.MessageType.reply)
                and not raw.author.bot and str(raw.author.id) == account_number(sender)
                and sender != bot_id(event.client) == message.self_id
                and str(raw.id) == account_number(event_id)
                and raw.channel is text_channel(event.client, group) and raw.guild is raw.channel.guild):
            ref = raw.reference
            if ref is None:
                return
            # Even a resolved SDK Reply must not import another channel's text.
            if (raw.type == discord.MessageType.reply and ref.channel_id == raw.channel.id
                    and ref.guild_id in (None, raw.guild.id) and ref.message_id is not None):
                quoted = ref.resolved or ref.cached_message
                if not isinstance(quoted, discord.Message) or (
                        quoted.id == ref.message_id and quoted.channel.id == raw.channel.id
                        and quoted.guild is raw.guild):
                    return
    except (AttributeError, TypeError, ValueError):
        pass
    raise TaskError("host_group_identity_mismatch", "Discord message does not match the original guild channel")


def channel_quote(raw):
    """Use the native top-level reference only. A deleted reference overrides any cached copy."""
    import discord

    if not isinstance(raw, discord.Message) or not isinstance(raw.channel, discord.TextChannel) or not raw.guild:
        return None
    ref = raw.reference
    if (raw.type != discord.MessageType.reply or ref is None or ref.channel_id != raw.channel.id
            or ref.guild_id not in (None, raw.guild.id) or not ref.message_id or ref.message_id == raw.id):
        return None
    member = raw.guild.me
    if member is None:
        return None
    permissions = raw.channel.permissions_for(member)
    if not permissions.view_channel or not permissions.read_message_history:
        return None
    original = ref.resolved if ref.resolved is not None else ref.cached_message
    if (not isinstance(original, discord.Message) or original.id != ref.message_id
            or original.guild is not raw.guild or original.channel.id != raw.channel.id
            or original.webhook_id is not None
            or original.type not in (discord.MessageType.default, discord.MessageType.reply)):
        return None
    return original


def managed_bot_role(role, login):
    return role.managed and getattr(role.tags, "bot_id", None) == login


def restore_channel_components(event):
    """AstrBot may remove a leading mention, leaving an empty chain for a bare ping."""
    from astrbot.core.message.components import At

    restore_channel_reply(event)
    message = event.message_obj
    if message.message:
        return
    raw = message.raw_message
    login = event.client.user.id
    text = raw.content.strip()
    if ((text in (f"<@{login}>", f"<@!{login}>") and any(user.id == login for user in raw.mentions))
            or any(text == f"<@&{role.id}>" and managed_bot_role(role, login) for role in raw.role_mentions)):
        message.message.append(At(qq=str(login)))


def restore_channel_reply(event):
    """Rebuild a verified one-level Reply for AstrBot's native text and image collectors."""
    from astrbot.core.message.components import Plain, Reply

    raw = event.message_obj.raw_message
    parts = event.message_obj.message
    if raw.reference is None and not any(isinstance(p, Reply) for p in parts):
        return
    original = channel_quote(raw)
    # Some SDK releases supply no Reply, others supply only the quoted text.
    # Never keep stale sender data or images when access has changed.
    parts[:] = [part for part in parts if not isinstance(part, Reply)]
    if original is None:
        return
    reply = Reply(id=str(original.id), sender_id=str(original.author.id),
                  sender_nickname=original.author.display_name, message_str=original.content,
                  chain=[Plain(text=original.content)] if original.content else [])
    append_quote_images(raw, original, parts, reply, channel_id=raw.channel.id)
    parts.insert(0, reply)
