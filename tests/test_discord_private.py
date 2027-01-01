"""Discord DMs through AstrBot's SDK, with only the network endpoints mocked."""

import asyncio
from base64 import b64decode, b64encode
import unittest
from dataclasses import replace
from datetime import timedelta
from io import BytesIO
from types import SimpleNamespace as NS
import wave
from unittest.mock import AsyncMock, Mock, patch

from tests import astrbot_data_root  # noqa: F401
import discord
from astrbot.core.message.components import At, AtAll, Image, Plain, Record, Reply
from astrbot.core.message.message_event_result import MessageChain
from astrbot.core.platform.astr_message_event import AstrMessageEvent
from astrbot.core.platform.sources.discord.discord_platform_adapter import DiscordPlatformAdapter
from astrbot.core.platform.sources.discord.discord_platform_event import DiscordPlatformEvent

from astrbot_host.account_session_api import AccountSessionWebAPI
from astrbot_host.core_reply import (
    CORE_REPLY_CONTEXT_EXTRA, activate_core_reply_delivery_guard,
    prepare_core_reply_event, restore_core_reply_event,
)
from companion_v2.adapters.astrbot.discord_private import event_session, send_private_chain
from companion_v2.adapters.astrbot.group import group_event_route
from companion_v2.adapters.astrbot.platform_sender import AstrBotPlatformSender
from companion_v2.delivery.models import DeliveryEnvelope
from companion_v2.execution.models import ProviderBinding, TaskError, digest
from companion_v2.foundation.outcome import Outcome
from companion_v2.foundation.refs import ScopeKind
from tests.multi_host_support import MultiFixture, multi_config


INSTANCE = "discord-test"
BOT = 100
PEER = 200
CHANNEL = 300
UMO = f"{INSTANCE}:FriendMessage:{CHANNEL}"


def dm_channel(participant=PEER, channel_id=CHANNEL):
    channel = Mock(spec=discord.DMChannel)
    channel.id = channel_id
    channel.recipient = NS(id=participant)
    channel.guild = None

    async def send(**kwargs):
        return NS(id=500 + channel.send.await_count, channel=channel)

    channel.send = AsyncMock(side_effect=send)
    return channel


def discord_client(channel, *, identifier=BOT, ready=True):
    return NS(user=NS(id=identifier, display_name="Synthetic bot"),
              is_ready=Mock(return_value=ready), is_closed=Mock(return_value=False),
              get_channel=Mock(return_value=channel), fetch_channel=AsyncMock(return_value=channel))


def platform_for(client):
    platform = DiscordPlatformAdapter({"id": INSTANCE}, {}, asyncio.Queue())
    platform.client = client
    platform.bot_self_id = str(client.user.id)
    return platform


def raw_event(platform, channel, *, author=PEER, bot=False, webhook_id=None):
    raw = Mock(spec=discord.Message)
    raw.id = 400
    raw.author = NS(id=author, display_name="Synthetic sender", bot=bot)
    raw.content = "我不喝咖啡"
    raw.channel = channel
    raw.attachments = []
    raw.guild = getattr(channel, "guild", None)
    raw.webhook_id = webhook_id
    return platform.create_event(platform._convert_message_to_abm({"message": raw}))


def rejected():
    return discord.Forbidden(NS(status=403, reason="Forbidden"), {"message": "test refusal", "code": 50007})


class DiscordWireTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.channel = dm_channel()
        self.client = discord_client(self.channel)
        self.platform = platform_for(self.client)
        self.scope = NS(kind=ScopeKind.PRIVATE, session_id=str(CHANNEL), native_scope_id=str(PEER), platform=INSTANCE)
        self.before_send = AsyncMock()

    async def test_private_burst_and_pre_token_rollback(self):
        from astrbot_host.private_debounce import PrivateDebounce
        from astrbot_host.private_turn_lifecycle import PrivateTurnLifecycle, is_soft_barge_in_aborted
        from companion_v2.conversation.private_debounce import Policy

        manager = PrivateDebounce(Policy(min_seconds=0.05, max_seconds=0.05, total_seconds=1))
        self.addAsyncCleanup(manager.close)
        tracker = PrivateTurnLifecycle()
        self.addCleanup(tracker.close)
        events = []
        for number, text in enumerate(("先说", "然后", "最后"), start=410):
            event = raw_event(self.platform, self.channel)
            event.message_obj.raw_message.id = number
            event.message_obj.message_id = str(number)
            event.message_obj.message = [Plain(text)]
            event.message_str = event.message_obj.message_str = text
            events.append(event)
        for event in events[:2]:
            reservation = manager.reserve(UMO, event, manager.private_plain_text(event))
        self.assertEqual(await manager.wait_for_quiet(reservation, events[1]), "ready")
        entries = await manager.finish(reservation, events[1])
        self.assertEqual(manager.combined(reservation, entries), "先说\n然后")
        tracker.begin_preparing(events[1], entries=entries)
        tracker.mark_llm_pre_first_token(events[1])
        self.assertFalse(tracker.can_soft_rollback(raw_event(self.platform, dm_channel(701, 702), author=701)))
        rollback = tracker.try_soft_rollback(events[2])
        self.assertEqual([entry[1] for entry in rollback.entries], ["先说", "然后"])
        self.assertTrue(is_soft_barge_in_aborted(events[1]))
        self.assertIsNone(tracker.try_soft_rollback(events[2]))

    def reaction_request(self):
        from astrbot.core.provider.entities import ProviderRequest
        from astrbot_host.discord_reaction import inject_discord_reaction
        event = raw_event(self.platform, self.channel)
        event.message_obj.raw_message.add_reaction = AsyncMock()
        prepared = dict(channel="private", context=NS(scope=self.scope), event_id="400",
                        connection_lease=NS(platform=self.platform))
        prepare_core_reply_event(event, prepared, authorize=AsyncMock(return_value=Outcome.success(True)))
        self.addCleanup(restore_core_reply_event, event)
        request = ProviderRequest()
        self.assertTrue(inject_discord_reaction(event, request))
        return event, request, NS(context=NS(event=event))

    async def test_reaction_once_even_on_concurrent_calls(self):
        event, request, wrapper = self.reaction_request()
        tool = request.func_tool.get_tool("discord_react")
        send = event.message_obj.raw_message.add_reaction
        await tool.call(wrapper, emoji="🎉", message_id="123")
        await tool.call(wrapper, emoji="not-emoji")
        send.assert_not_awaited()
        await asyncio.gather(*(tool.call(wrapper, emoji="🎉") for _ in range(2)))
        send.assert_awaited_once_with("🎉")
        self.channel.send.assert_not_awaited()

    async def test_reaction_respects_tool_profile_and_recalled_turn(self):
        from astrbot_host.discord_reaction import inject_discord_reaction
        event, request, wrapper = self.reaction_request()
        state = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
        state["prepared"]["private_tool_profile"] = "none"
        self.assertFalse(inject_discord_reaction(event, NS(func_tool=None)))
        state["recall_aborted"] = True
        await request.func_tool.get_tool("discord_react").call(wrapper, emoji="👍")
        event.message_obj.raw_message.add_reaction.assert_not_awaited()

    async def test_reaction_refusal_does_not_retry_or_claim_success(self):
        event, request, wrapper = self.reaction_request()
        send = event.message_obj.raw_message.add_reaction
        send.side_effect = rejected()
        tool = request.func_tool.get_tool("discord_react")
        self.assertIn("未确认", await tool.call(wrapper, emoji="👍"))
        await tool.call(wrapper, emoji="👍")
        send.assert_awaited_once()

    async def test_gateway_payload_reaches_native_tool_with_distinct_peer_and_channel(self):
        from astrbot.core.agent.run_context import ContextWrapper
        from astrbot.core.agent.tool import ToolSet
        from astrbot.core.astr_agent_context import AstrAgentContext
        from astrbot.core.provider.entities import ProviderRequest
        from astrbot.core.star.context import Context
        from astrbot_host.core_reply_native_send import SendMessageToUserTool, inject_core_reply_send_tool

        # Build the same Message that the gateway hands to AstrBot, including
        # a DMChannel without recipients. No Discord login or gateway needed.
        sdk = discord.Client(intents=discord.Intents.default())
        self.addAsyncCleanup(sdk.close)
        state = sdk._connection
        state.user = self.client.user
        payload = dict(id="400", channel_id=str(CHANNEL), type=0, content="hello", attachments=[],
                       author=dict(id=str(PEER), username="Synthetic", discriminator="0", avatar=None),
                       timestamp="2026-12-15T00:00:00+00:00", edited_timestamp=None,
                       pinned=False, mention_everyone=False, mentions=[], mention_roles=[], embeds=[], tts=False)
        channel, _ = state._get_guild_channel(payload)
        message = discord.Message(state=state, channel=channel, data=payload)
        event = self.platform.create_event(await self.platform.convert_message({"message": message}))
        self.assertEqual(event_session(event), str(CHANNEL))
        self.assertEqual(event.message_obj.sender.user_id, str(PEER))
        host = Context.__new__(Context)
        host.platform_manager = NS(platform_insts=[self.platform])
        host.astrbot_config_mgr = NS(get_conf=lambda _: {})
        prepared = dict(channel="private", context=NS(scope=self.scope), event_id="400",
                        connection_lease=NS(platform=self.platform))
        prepare_core_reply_event(event, prepared, authorize=AsyncMock(return_value=Outcome.success(True)))
        self.addCleanup(restore_core_reply_event, event)
        original = SendMessageToUserTool()
        request = ProviderRequest(func_tool=ToolSet(tools=[original]))
        self.assertTrue(inject_core_reply_send_tool(event, request))
        wrapper = ContextWrapper(context=AstrAgentContext(context=host, event=event))
        tool = request.func_tool.get_tool(original.name)
        with patch.object(AstrMessageEvent, "send", new_callable=AsyncMock), patch.object(
                self.platform, "send_by_session", new_callable=AsyncMock) as fallback:
            result = await tool.call(wrapper, messages=[{"type": "plain", "text": "工具私信"}])
            self.assertIn("sent", result.lower())
            fallback.assert_not_awaited()
        self.channel.send.assert_awaited_once()
        self.assertEqual(self.channel.send.await_args.kwargs["content"], "工具私信")
        self.assertEqual(event.get_extra(CORE_REPLY_CONTEXT_EXTRA)["send_returns"], 1)

    async def test_gateway_dm_resolves_recipient_before_reply(self):
        partial = discord.DMChannel._from_message(NS(user=self.client.user), CHANNEL)
        self.assertIsNone(partial.recipient)
        event = raw_event(self.platform, partial)
        self.assertEqual(event_session(event), str(CHANNEL))
        self.client.get_channel.return_value = partial
        await send_private_chain(self.platform, self.scope, MessageChain(chain=[Plain("hello")]),
                                 before_send=self.before_send, event=event)
        self.client.fetch_channel.assert_awaited_once_with(CHANNEL)
        self.channel.send.assert_awaited_once()
        self.client.fetch_channel.return_value = dm_channel(participant=999)
        with self.assertRaisesRegex(TaskError, "different participant"):
            await send_private_chain(self.platform, self.scope, MessageChain(chain=[Plain("wrong")]),
                                     before_send=self.before_send, event=event)
        self.before_send.assert_awaited_once()

    async def test_user_image_reply_is_scoped_bounded_and_idempotent(self):
        from companion_v2.adapters.astrbot.discord_private import restore_reply_images
        from astrbot_host.core_reply_media import frozen_image_locators

        event = raw_event(self.platform, self.channel)
        raw = event.message_obj.raw_message
        raw.type = discord.MessageType.reply
        reply = Reply(id="399", sender_id=str(PEER), chain=[])
        event.message_obj.message.insert(0, reply)
        raw.reference = NS(message_id=399, channel_id=CHANNEL, guild_id=None,
                           resolved=None, cached_message=None)
        original = Mock(spec=discord.Message, id=399, channel=self.channel, author=raw.author,
                        guild=None, webhook_id=None)
        def photo(url, size=90):
            return NS(content_type="image/png", size=size, url=url, filename="img.png")

        cdn = "https://cdn.discordapp.com/attachments/300/777/img.png?ex=123"
        original.attachments = [photo("https://example.com/untrusted"), photo(cdn, 99999999), photo(cdn)]
        self.channel.fetch_message = AsyncMock(return_value=original)
        raw.reference.channel_id = CHANNEL + 1
        await restore_reply_images(event)
        self.channel.fetch_message.assert_not_awaited()
        raw.reference.channel_id = CHANNEL
        raw.reference.resolved = original
        original.channel = dm_channel(channel_id=CHANNEL + 1)
        await restore_reply_images(event)
        self.assertFalse(reply.chain)
        original.channel = self.channel
        raw.reference.resolved = None
        await restore_reply_images(event)
        await restore_reply_images(event)
        self.channel.fetch_message.assert_awaited_once_with(399)
        self.assertEqual([part.file for part in reply.chain], [cdn])
        self.assertEqual(frozen_image_locators(event)[0].sender_id, str(PEER))

    async def test_quote_source_and_shared_turn_byte_limits(self):
        from companion_v2.adapters.astrbot.discord_private import restore_reply_images
        from companion_v2.conversation.media.models import MAX_TURN_BYTES
        from companion_v2.conversation.media.vision_cache import MAX_SOURCE_IMAGE_BYTES

        def attachment(number, size):
            return NS(content_type="image/png", size=size, filename="image.png",
                      url=f"https://cdn.discordapp.com/attachments/{CHANNEL}/{number}/image.png")

        for direct, sizes, expected in (
            (0, [MAX_SOURCE_IMAGE_BYTES + 1, MAX_SOURCE_IMAGE_BYTES], [1]),
            (MAX_TURN_BYTES - 7_494_153, [7_494_153, 1], [0]),
            (MAX_TURN_BYTES - 7_494_153 + 1, [7_494_153, 1], [1]),
        ):
            with self.subTest(direct=direct):
                event = raw_event(self.platform, self.channel)
                raw = event.message_obj.raw_message
                raw.type = discord.MessageType.reply
                raw.attachments = [attachment(900, direct)] if direct else []
                original = Mock(spec=discord.Message, id=399, channel=self.channel, author=raw.author,
                                guild=None, webhook_id=None, content="caption",
                                attachments=[attachment(i, size) for i, size in enumerate(sizes)])
                raw.reference = NS(message_id=399, channel_id=CHANNEL, guild_id=None, resolved=original)
                await restore_reply_images(event)
                reply = event.message_obj.message[0]
                self.assertEqual([part.file for part in reply.chain if isinstance(part, Image)],
                                 [original.attachments[i].url for i in expected])

    async def test_splits_before_sending_and_limits_mentions_and_quote(self):
        long_text = "你" * 2000 + "尾部 <@999> @everyone"
        message = MessageChain(chain=[Reply(id="400"), At(qq=str(PEER)), AtAll(), At(qq="999"), Plain(long_text),
                                      Image(file="https://example.com/synthetic.png")])
        ids = await send_private_chain(self.platform, self.scope, message, before_send=self.before_send)
        self.assertEqual(ids, ("501", "502"))
        first, second = [call.kwargs for call in self.channel.send.await_args_list]
        self.assertEqual(first["content"] + second["content"], f"<@{PEER}>" + long_text)
        self.assertLessEqual(max(len(first["content"]), len(second["content"])), 2000)
        self.assertEqual(first["reference"].channel_id, CHANNEL)
        self.assertEqual(first["reference"].message_id, 400)
        self.assertEqual(len(first["embeds"]), 1)
        self.assertNotIn("embeds", second)
        for sent in (first, second):
            allowed = sent["allowed_mentions"].to_dict()
            self.assertEqual(allowed["users"], [PEER])
            self.assertNotIn("everyone", allowed["parse"])
        self.assertEqual(self.before_send.await_count, 2)

    async def test_newline_just_past_limit_does_not_overflow_packet(self):
        text = "a" * 2000 + "\n尾部"
        await send_private_chain(self.platform, self.scope, MessageChain(chain=[Plain(text)]),
                                 before_send=self.before_send)
        self.assertEqual([call.kwargs["content"] for call in self.channel.send.await_args_list],
                         ["a" * 2000, "\n尾部"])

    async def test_multilingual_long_text_preserves_emoji_and_target(self):
        text = ("中文" * 998 + "👩🏽‍💻" + "abc" * 900 + "🎉") * 2
        await send_private_chain(self.platform, self.scope, MessageChain(chain=[Reply(id="400"), Plain(text)]),
                                 before_send=self.before_send)
        packets = [call.kwargs for call in self.channel.send.await_args_list]
        self.assertEqual("".join(p["content"] for p in packets), text)
        self.assertEqual(sum(p["content"].count("👩🏽‍💻") for p in packets), 2)
        self.assertEqual(sum("reference" in p for p in packets), 1)
        self.assertTrue(all(len(p["content"].encode("utf-16-le")) <= 4000 for p in packets))
        self.assertEqual(self.before_send.await_count, len(packets))

    async def test_long_code_block_reopens_without_losing_lines(self):
        code = "print('hello')\n" * 450
        text = "说明\n```python\n" + code + "```"
        await send_private_chain(self.platform, self.scope, MessageChain(chain=[Plain(text)]),
                                 before_send=self.before_send)
        packets = [call.kwargs["content"] for call in self.channel.send.await_args_list]
        self.assertEqual(packets[0], "说明\n")
        self.assertTrue(all(p.startswith("```python\n") and p.endswith("```") and len(p) <= 2000
                            for p in packets[1:]))
        self.assertEqual("".join(p[len("```python\n"):-3] for p in packets[1:]), code)

    async def test_reconnect_invalidates_old_lease_and_refuses_other_login(self):
        from companion_v2.adapters.astrbot.connections import NativeAccountConnections
        from companion_v2.adapters.astrbot.native import HostAccount
        account = HostAccount(INSTANCE, INSTANCE, "bot-discord")
        connections = NativeAccountConnections(NS(get_platform_inst=lambda _: self.platform), (account,))
        old = connections.acquire(account)
        self.client.is_ready.return_value = False
        with self.assertRaises(TaskError):
            connections.acquire(account)
        self.client.is_ready.return_value = True
        current = connections.acquire(account)
        with self.assertRaises(TaskError):
            connections.assert_current(old)
        connections.assert_current(current)
        self.platform.client = discord_client(self.channel, identifier=777)
        with self.assertRaises(TaskError):
            connections.acquire(account)
        self.channel.send.assert_not_awaited()

    async def test_sends_recording_as_discord_audio_attachment(self):
        with BytesIO() as buffer:
            with wave.open(buffer, "wb") as stream:
                stream.setparams((1, 2, 8000, 0, "NONE", ""))
                stream.writeframes(bytes(1600))
            recording = Record(file="base64://" + b64encode(buffer.getvalue()).decode("ascii"))
        result = await send_private_chain(self.platform, self.scope, MessageChain(chain=[recording]),
                                          before_send=self.before_send)
        self.assertEqual(result, ("501",))
        self.assertEqual(self.channel.send.await_args.kwargs["files"][0].filename, "audio.wav")

    async def test_rechecks_after_channel_lookup_before_sending(self):
        self.client.get_channel.return_value = None
        self.before_send.side_effect = TaskError("host_connection_changed", "synthetic account replacement")
        with self.assertRaises(TaskError):
            await send_private_chain(self.platform, self.scope, MessageChain(chain=[Plain("hello")]),
                                     before_send=self.before_send)
        self.client.fetch_channel.assert_awaited_once_with(CHANNEL)
        self.channel.send.assert_not_awaited()

    async def test_recipient_change_between_packets_stops_partial_delivery(self):
        async def check_route():
            if self.channel.send.await_count:
                self.channel.recipient = NS(id=901)

        with self.assertRaises(TaskError) as error:
            await send_private_chain(self.platform, self.scope, MessageChain(chain=[Plain("a" * 2500)]),
                                     before_send=check_route)
        self.assertEqual(error.exception.code, "discord_partial_delivery")
        self.channel.send.assert_awaited_once()

    async def test_reply_missing_from_sdk_only_uses_verified_embedded_message(self):
        from companion_v2.adapters.astrbot.discord_private import restore_reply_images

        event = raw_event(self.platform, self.channel)
        raw = event.message_obj.raw_message
        raw.type = discord.MessageType.reply
        original = Mock(spec=discord.Message, id=399, channel=self.channel, author=raw.author,
                        guild=None, webhook_id=None, content="quoted", attachments=[])
        raw.reference = NS(message_id=399, channel_id=CHANNEL, guild_id=None,
                           resolved=None, cached_message=None)
        await restore_reply_images(event)
        self.channel.fetch_message.assert_not_called()
        raw.reference.resolved = original
        original.channel = dm_channel(channel_id=CHANNEL + 1)
        await restore_reply_images(event)
        self.assertFalse(any(isinstance(p, Reply) for p in event.message_obj.message))
        original.channel = self.channel
        await restore_reply_images(event)
        await restore_reply_images(event)
        replies = [p for p in event.message_obj.message if isinstance(p, Reply)]
        self.assertEqual([(p.id, p.message_str) for p in replies], [("399", "quoted")])

    async def test_rejects_a_different_recipient(self):
        self.client.get_channel.return_value = dm_channel(participant=901)
        with self.assertRaisesRegex(TaskError, "different participant"):
            await send_private_chain(self.platform, self.scope, MessageChain(chain=[Plain("hello")]),
                                     before_send=self.before_send)
        self.before_send.assert_not_awaited()

    async def test_rejects_forged_events_and_group_dms(self):
        event = raw_event(self.platform, self.channel)
        self.assertEqual(event_session(event), str(CHANNEL))
        for untrusted in (raw_event(self.platform, self.channel, bot=True),
                          raw_event(self.platform, self.channel, webhook_id=9),
                          raw_event(self.platform, self.channel, author=111)):
            with self.assertRaises(ValueError):
                event_session(untrusted)
        event.message_obj.sender.user_id = "999"
        with self.assertRaises(ValueError):
            event_session(event)

        channel = Mock(spec=discord.GroupChannel)
        channel.id, channel.guild = CHANNEL, None
        with self.assertRaises(ValueError):
            event_session(raw_event(self.platform, channel))
        guild_channel = Mock(spec=discord.TextChannel)
        guild_channel.id, guild_channel.guild = CHANNEL, NS(id=601, get_member=lambda _: None)
        guild_channel.name = "synthetic-test"
        guild_event = raw_event(self.platform, guild_channel)
        with self.assertRaises(ValueError):
            event_session(guild_event)
        # A guild-shaped event on a client that only knows the DM is not trusted.
        with self.assertRaises(TaskError):
            group_event_route(guild_event)


class DiscordHostTests(MultiFixture, unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        super().setUp()
        self.channel = dm_channel()
        self.client = discord_client(self.channel)
        self.platform = platform_for(self.client)
        self.native.selections[INSTANCE] = "original"
        self.native.conversations[INSTANCE] = "discord-conversation"
        self.window_personas[UMO] = "original"
        self.native.get_config = lambda umo=None: {"platform": [dict(id=INSTANCE, type="discord", enable=True)]}
        self.types = replace(self.types, event=DiscordPlatformEvent)
        self.config = multi_config(
            accounts=[dict(platform_id=INSTANCE, account_id=INSTANCE, bot_id="bot-discord")],
            targets=[dict(target_id="discord-owner", platform_id=INSTANCE, account_id=INSTANCE,
                          bot_id="bot-discord", participant_id=str(PEER))],
            personas=[dict(bot_id="bot-discord", persona_id="original", role_id="role-dm")],
            group_targets=[],
        )
        self.controller = self.make_controller(self.config)

    def event(self):
        event = raw_event(self.platform, self.channel)
        event.created_at = self.clock.now().timestamp()
        return event

    async def connect(self):
        self.native.platforms[INSTANCE] = self.platform
        await self.controller.session.account_recovery.refresh(wait=True)

    async def test_native_image_and_replied_image_reach_multimodal_request(self):
        try:
            from astrbot.core import astr_main_agent as collector
        except ImportError:
            # AstrBot 4.30 split request collection and quote rendering.
            from astrbot.core.astr_agent_runtime.main_agent import request as collector
            from astrbot.core.agent_media import append_quoted_content
        else:
            append_quoted_content = collector._process_quote_message
        from astrbot_host.core_reply_media import frozen_image_locators
        from tests.test_conversation_images import image_bytes

        await self.start_host()
        await self.connect()
        sdk = discord.Client(intents=discord.Intents.default())
        self.addAsyncCleanup(sdk.close)
        state = sdk._connection
        state.user = self.client.user
        def attachment(number):
            url = f"https://cdn.discordapp.com/attachments/{CHANNEL}/{number}/img.png?ex=123"
            return dict(id=str(number), filename="img.png", size={401: 7_494_153, 402: 4_965_232}[number], content_type="image/png",
                        url=url, proxy_url=url, width=3, height=2)

        def message(number, author, text):
            return dict(id=str(number), channel_id=str(CHANNEL), type=0, content=text,
                        attachments=[attachment(number)], author=dict(id=str(author), username="Synthetic",
                        discriminator="0", avatar=None, bot=author == BOT), timestamp="2026-12-15T00:00:00+00:00",
                        edited_timestamp=None, pinned=False, mention_everyone=False, mentions=[],
                        mention_roles=[], embeds=[], tts=False)

        payload = message(402, PEER, "compare")
        payload.update(type=19, message_reference=dict(message_id="401", channel_id=str(CHANNEL)),
                       referenced_message=message(401, BOT, "original caption"))
        channel, _ = state._get_guild_channel(payload)
        raw = discord.Message(state=state, channel=channel, data=payload)
        event = self.platform.create_event(await self.platform.convert_message({"message": raw}))
        event.created_at = self.clock.now().timestamp()
        plan = (await self.controller.prepare_core_reply_context(event)).unwrap()
        self.assertEqual(plan.context.scope.session_id, str(CHANNEL))
        reply = next(p for p in event.message_obj.message if isinstance(p, Reply))
        self.assertEqual(reply.message_str, "original caption")
        direct, quoted = frozen_image_locators(event)
        self.assertFalse(quoted.needs_lookup)
        self.assertEqual(quoted.sender_id, INSTANCE)
        self.assertEqual(quoted.message_id, "401")
        self.assertIn("/402/", direct.locator)
        self.assertIn("/401/", quoted.images[0].locator)
        red, blue = image_bytes("red"), image_bytes("blue")
        paths = {}
        for number, content in [(402, red), (401, blue)]:
            path = self.root / f"{number}.png"
            path.write_bytes(content)
            paths[attachment(number)["url"]] = str(path)

        async def local_path(part):
            return paths[part.file]

        config = NS(provider_wake_prefix="", provider_settings={}, max_quoted_fallback_images=0)
        with patch.object(Image, "convert_to_file_path", local_path), patch.object(
                collector, "_get_session_conv", AsyncMock(return_value=NS(history="[]"))):
            request, ref = await collector.collect_initial_request(event, NS(), config)
            self.assertEqual(ref, attachment(401)["url"])
            await append_quoted_content(event, request, "", NS(), main_provider_supports_image=True, image_ref=ref)
            parts = (await request.assemble_context())["content"]
            images = [b64decode(part["image_url"]["url"].split(",", 1)[1])
                      for part in parts if part["type"] == "image_url"]
            text = "\n".join(part.get("text", "") for part in parts)
            self.assertEqual(images, [red, blue])
            self.assertIn("original caption", text)
            self.assertNotIn("cdn.discordapp.com", text)

    async def test_new_conversation_history_before_first_binding(self):
        from astrbot_host.core_reply_perception import _catchup_confirmed_contacts
        from companion_v2.conversation.perception_settings import DEFAULTS

        app = await self.start_host()
        await self.connect()
        old = (await self.controller.prepare_core_reply_context(self.event())).unwrap().context
        self.native.conversations[INSTANCE] = "new-discord-conversation"
        self.clock.advance(timedelta(milliseconds=125))
        received = self.clock.now()
        event = self.event()
        self.clock.advance(timedelta(milliseconds=20))
        current = (await self.controller.prepare_core_reply_context(event)).unwrap().context
        self.assertNotEqual(old.key, current.key)
        self.assertEqual(current.role_binding.role, old.role_binding.role)
        self.assertEqual(_catchup_confirmed_contacts(
            app, current, NS(at=received), {}, (), DEFAULTS, self.clock.now()), ((), set()))
        with self.assertRaises(TaskError):
            app.background_history.capture(old, self.clock.now())

    async def test_late_loading_private_reply_and_durable_background_route(self):
        await self.start_host()
        target = self.controller.settings.target("discord-owner")
        self.assertEqual(self.controller.authority.actor(target).subject.subject_id, f"discord-user:{PEER}")
        await self.connect()
        self.assertIsNone(self.controller.session_topology.route(UMO))
        self.assertEqual(AccountSessionWebAPI._connection_status(
            self.native.get_platform_inst, {"platform_id": INSTANCE, "account_id": INSTANCE}), "ready")
        with self.assertRaises(TaskError):
            await self.controller.session.synchronize(target)
        partial = discord.DMChannel._from_message(NS(user=self.client.user), CHANNEL)
        event = raw_event(self.platform, partial)
        event.created_at = self.clock.now().timestamp()
        self.client.get_channel.return_value = None
        self.client.fetch_channel.return_value = dm_channel(participant=999)
        with self.assertRaisesRegex(TaskError, "different participant"):
            await self.controller.session_topology.observe(event)
        self.assertIsNone(self.controller.session_topology.route(UMO))
        self.client.fetch_channel.return_value = self.channel
        unauthorized = raw_event(self.platform, dm_channel(901, 903), author=901)
        self.assertFalse(self.controller.claims(unauthorized))

        captured = await self.controller.prepare_core_reply_context(event)
        self.assertTrue(captured.is_success, captured.failure)
        plan = captured.unwrap()
        self.assertEqual(plan.context.scope.native_scope_id, str(PEER))
        self.assertEqual(plan.context.scope.session_id, str(CHANNEL))
        self.assertEqual(plan.context.role_binding.role.subject_id, "role-dm")
        self.assertEqual(self.controller.session_topology.route(UMO), (INSTANCE, "private", str(PEER)))

        windows = await self.controller.session_topology.inventory(settings=self.controller.settings)
        window = next(row for row in windows if row.get("unified_msg_origin") == UMO)
        self.assertEqual((window["participant_id"], window["account_id"]), (str(PEER), INSTANCE))
        self.assertTrue(window["native"])

        prepared = {"context": plan.context, "channel": "private", "connection_lease": plan.connection_lease}
        authorize = AsyncMock(return_value=Outcome.success(True))
        prepare_core_reply_event(event, prepared, authorize=authorize,
                                 assert_connection_current=lambda: self.controller.session.assert_connection_current(prepared))
        self.addCleanup(restore_core_reply_event, event)
        with patch.object(event, "get_result", return_value=NS(result_content_type=NS(name="LLM_RESULT"))):
            activate_core_reply_delivery_guard(event)
        with patch.object(AstrMessageEvent, "send", new_callable=AsyncMock):
            self.assertTrue(await event.send(MessageChain(chain=[Plain("正常私信回复")])))
        self.channel.send.assert_awaited_once()
        self.assertEqual(self.channel.send.await_args.kwargs["content"], "正常私信回复")
        self.assertEqual(event.get_extra(CORE_REPLY_CONTEXT_EXTRA)["send_returns"], 1)

        self.channel.send.reset_mock()
        self.channel.send.side_effect = [NS(id=90, channel=self.channel), rejected()]
        with self.assertRaisesRegex(TaskError, "accepted part"):
            await event.send(MessageChain(chain=[Plain("x" * 2100)]))
        state = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
        self.assertEqual((state["send_returns"], state["send_unknown"]), (1, 1))
        with self.assertRaisesRegex(TaskError, "do not replay"):
            await event.send(MessageChain(chain=[Plain("x" * 2100)]))
        self.assertEqual(self.channel.send.await_count, 2)

        await self.controller.terminate()
        self.controller = self.make_controller(self.config)
        self.platform.client = discord_client(self.channel)
        await self.start_host()
        target = self.controller.settings.target("discord-owner")
        context, _ = await self.controller.session.synchronize(target)
        self.assertEqual(context.scope.session_id, str(CHANNEL))
        self.assertEqual(context.scope.native_scope_id, str(PEER))

        binding = ProviderBinding("message.delivery", "synthetic-sender", "1", digest("discord"))
        sender = AstrBotPlatformSender(self.controller.session.bridge, binding=binding, version="4.29.4",
                                      reverse_api_type=object, authorize=lambda: None)

        async def send(text):
            dispatched = Mock()
            envelope = DeliveryEnvelope("part-dm", "op-dm", context, 1, text, digest(text),
                                        binding, before_dispatch=dispatched)
            return await sender.send(envelope), dispatched

        self.platform.client.get_channel.return_value = None
        self.channel.send.reset_mock()
        self.channel.send.side_effect = [NS(id=91, channel=self.channel)]
        accepted, dispatched = await send("主动联系")
        self.assertEqual(accepted.status, "delivered")
        self.assertTrue(accepted.platform_ref.startswith("discord-message:"))
        self.platform.client.fetch_channel.assert_awaited_once_with(CHANNEL)
        dispatched.assert_called_once()
        self.channel.send.assert_awaited_once()

        self.channel.send.reset_mock()
        self.channel.send.side_effect = rejected()
        refused, _ = await send("forbidden")
        self.assertEqual((refused.status, refused.failure_code), ("not_sent", "discord_message_rejected"))
        self.channel.send.assert_awaited_once()

        self.channel.send.reset_mock()
        self.channel.send.side_effect = [NS(id=81, channel=self.channel), rejected()]
        partial, _ = await send("x" * 2100)
        self.assertEqual(partial.status, "unknown")
        self.assertEqual(self.channel.send.await_count, 2)

        self.channel.send.reset_mock()
        self.channel.send.side_effect = [NS(id=82, channel=dm_channel(channel_id=901))]
        mismatched, _ = await send("bad acknowledgement")
        self.assertEqual(mismatched.status, "unknown")
        self.channel.send.assert_awaited_once()

    async def test_restart_does_not_rebind_an_existing_instance_to_another_bot(self):
        self.native.platforms[INSTANCE] = self.platform
        await self.start_host()
        first = await self.controller.prepare_core_reply_context(self.event())
        self.assertTrue(first.is_success, first.failure)
        await self.controller.terminate()

        self.platform.client = discord_client(self.channel, identifier=777)
        self.platform.bot_self_id = "777"
        self.controller = self.make_controller(self.config)
        await self.start_host()
        target = self.controller.settings.target("discord-owner")
        with self.assertRaises(TaskError):
            await self.controller.session.synchronize(target)
        attempt = await self.controller.prepare_core_reply_context(self.event())
        self.assertEqual(attempt.failure.code, "host_account_changed")
        self.channel.send.assert_not_awaited()
