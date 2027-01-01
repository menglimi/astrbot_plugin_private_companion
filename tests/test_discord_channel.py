"""Offline Discord guild fixtures for the AstrBot channel adapter boundary."""

from base64 import b64decode
from dataclasses import replace
from datetime import timedelta
import asyncio
import json
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, Mock, patch

from tests import astrbot_data_root  # noqa: F401
import discord
from astrbot.core.message.components import Image, Plain, Reply
from astrbot.core.message.message_event_result import MessageChain
from astrbot.core.platform.astr_message_event import AstrMessageEvent
from astrbot.core.platform.sources.discord.discord_platform_event import DiscordPlatformEvent

from astrbot_host.account_session_api import AccountSessionWebAPI
from astrbot_host.core_reply import activate_core_reply_delivery_guard, prepare_core_reply_event, restore_core_reply_event
from astrbot_host.group_admission import group_trigger_facts
from astrbot_host.group_roster import GroupRosterService
from companion_v2.adapters.astrbot.discord_channel import restore_channel_reply
from companion_v2.adapters.astrbot.discord_private import DiscordNotSent, event_session, send_discord_chain
from companion_v2.adapters.astrbot.group import group_event_route
from companion_v2.adapters.astrbot.platform_sender import AstrBotPlatformSender
from companion_v2.delivery.models import DeliveryEnvelope
from companion_v2.execution.models import ProviderBinding, TaskError, digest
from companion_v2.foundation.refs import ScopeKind
from tests.group_host_support import GroupFixture, Query, group_config
from tests.test_discord_private import BOT, CHANNEL, INSTANCE, PEER, UMO, discord_client, dm_channel, platform_for, raw_event


GUILD = 600
LOBBY = 601
OTHER = 602
ROLE = 603
BOT_ROLE = 604
OTHER_BOT_ROLE = 605


def user_payload(identifier):
    return dict(id=str(identifier), username=f"user-{identifier}", discriminator="0", avatar=None)


def photo(identifier, *, channel=LOBBY, size=90):
    url = f"https://cdn.discordapp.com/attachments/{channel}/{identifier}/image.png?ex=123"
    return dict(id=str(identifier), filename="image.png", size=size, content_type="image/png",
                url=url, proxy_url=url, width=3, height=2)


class GuildFixture:
    async def asyncSetUp(self):
        sdk = discord.Client(intents=discord.Intents.default())
        self.addAsyncCleanup(sdk.close)
        self.state = sdk._connection
        self.state.user = discord.ClientUser(state=self.state, data=user_payload(BOT))
        guild = self.state._add_guild_from_data(dict(
            id=str(GUILD), name="Test guild", owner_id=str(PEER),
            channels=[dict(id=str(cid), type=0, name=f"text-{cid}", position=i)
                      for i, cid in enumerate((LOBBY, OTHER))],
            roles=[dict(id=str(rid), name="same-name", permissions=str(3072 | (1 << 16)), position=i,
                        colors={"primary_color": 0}, managed=rid in (BOT_ROLE, OTHER_BOT_ROLE),
                        tags={"bot_id": str(BOT if rid == BOT_ROLE else 999)} if rid in (BOT_ROLE, OTHER_BOT_ROLE) else {})
                   for i, rid in enumerate((GUILD, ROLE, BOT_ROLE, OTHER_BOT_ROLE))],
            members=[dict(user=user_payload(BOT), roles=[str(ROLE), str(BOT_ROLE)])],
        ))
        client = discord_client(guild.get_channel(LOBBY))
        client.user = self.state.user
        client.get_channel = guild.get_channel
        self.platform = platform_for(client)
        self.platform.commit_event = Mock()

    async def incoming(self, text, *, channel=LOBBY, author=PEER, mentions=(), roles=(), reply_to=None, attachments=()):
        payload = dict(
            id=str(700 + self.platform.commit_event.call_count), guild_id=str(GUILD),
            channel_id=str(channel), type=0, content=text, author=user_payload(author),
            timestamp="2026-12-25T00:00:00+00:00", edited_timestamp=None,
            mentions=[user_payload(uid) for uid in mentions], mention_roles=list(map(str, roles)),
            pinned=False, mention_everyone=False, attachments=list(attachments), embeds=[], tts=False,
        )
        native, _ = self.state._get_guild_channel(payload)
        if reply_to is not None:
            payload.update(type=discord.MessageType.reply.value, message_reference=dict(
                guild_id=str(GUILD), channel_id=str(reply_to.channel.id), message_id=str(reply_to.id)))
        raw = discord.Message(state=self.state, channel=native, data=payload)
        if reply_to is not None:
            raw.reference.resolved = reply_to
        message = await self.platform.convert_message({"message": raw})
        previous = self.platform.commit_event.call_count
        await self.platform.handle_msg(message)
        self.assertEqual(self.platform.commit_event.call_count, previous + 1)
        return self.platform.commit_event.call_args.args[0]


class DiscordChannelSDKTests(GuildFixture, unittest.IsolatedAsyncioTestCase):
    async def test_channel_is_the_session_and_author_is_the_participant(self):
        first = await self.incoming("one")
        second = await self.incoming("two", author=PEER + 1)
        other = await self.incoming("three", channel=OTHER)
        self.assertEqual(first.unified_msg_origin, f"{INSTANCE}:GroupMessage:{LOBBY}")
        self.assertEqual(first.get_group_id(), str(LOBBY))
        self.assertEqual(group_event_route(first).route_key, (INSTANCE, INSTANCE, str(LOBBY)))
        self.assertEqual(first.message_obj.raw_message.guild.id, GUILD)
        self.assertEqual(first.unified_msg_origin, second.unified_msg_origin)
        self.assertNotEqual(first.get_sender_id(), second.get_sender_id())
        self.assertEqual(other.unified_msg_origin, f"{INSTANCE}:GroupMessage:{OTHER}")
        self.assertFalse(first.is_at_or_wake_command)
        with self.assertRaises(ValueError):
            event_session(first)

    async def test_reply_preserves_original_author_and_channel_without_a_ping(self):
        initial = await self.incoming("original")
        original = initial.message_obj.raw_message
        reply = await self.incoming("response", author=PEER + 1, reply_to=original)
        ref = reply.message_obj.raw_message.reference
        self.assertEqual((ref.guild_id, ref.channel_id, ref.message_id), (GUILD, LOBBY, original.id))
        self.assertEqual(ref.resolved.author.id, PEER)
        self.assertEqual(reply.get_sender_id(), str(PEER + 1))
        self.assertFalse(reply.is_at_or_wake_command)

    async def test_quote_author_and_media_come_from_verified_reference_only(self):
        source = await self.incoming("source", attachments=[photo(41, channel=OTHER), photo(42, size=99999999),
                                                            photo(43), photo(44)])
        event = await self.incoming("response", reply_to=source.message_obj.raw_message,
                                    author=PEER + 1, attachments=[photo(i) for i in range(50, 57)])
        parts = event.message_obj.message
        parts.insert(0, Reply(id="555", sender_id=str(BOT), chain=[Image(file="untrusted")]))
        facts = group_trigger_facts(event, INSTANCE)
        self.assertFalse(facts["quoted_bot"])
        self.assertEqual(facts["quoted_sender_ids"], (str(PEER),))
        restore_channel_reply(event)
        restore_channel_reply(event)
        self.assertEqual(sum(isinstance(p, Reply) for p in parts), 1)
        self.assertEqual([part.file for part in parts[0].chain if isinstance(part, Image)], [photo(43)["url"]])
        self.assertEqual(parts[0].message_str, "source")

    async def test_deleted_or_inaccessible_quote_cannot_wake_or_supply_context(self):
        original = (await self.incoming("secret", author=BOT, attachments=[photo(41)])).message_obj.raw_message
        with patch.object(discord.TextChannel, "fetch_message", new_callable=AsyncMock) as fetch:
            for reason in ("history", "deleted", "missing", "webhook"):
                event = await self.incoming("response", reply_to=original, mentions=[BOT])
                restore_channel_reply(event)
                ref = event.message_obj.raw_message.reference
                with self.subTest(reason=reason):
                    if reason == "deleted":
                        ref.resolved = discord.DeletedReferencedMessage(ref)
                    elif reason == "missing":
                        ref.resolved = None
                    elif reason == "webhook":
                        original.webhook_id = 12
                    permissions = discord.Permissions(3072 if reason == "history" else 3072 | (1 << 16))
                    with patch.object(discord.TextChannel, "permissions_for", return_value=permissions):
                        restore_channel_reply(event)
                        facts = group_trigger_facts(event, INSTANCE)
                        self.assertFalse(facts["reply_ids"] or facts["native_wakeup"] or facts["mentioned"])
                        self.assertFalse(any(isinstance(p, Reply) for p in event.message_obj.message))
                        self.assertEqual(event.message_str, "response")
            fetch.assert_not_awaited()

    async def test_leading_direct_mention_is_only_preserved_in_raw_message(self):
        direct = await self.incoming(f"<@{BOT}> hello", mentions=[BOT])
        self.assertTrue(direct.is_at_or_wake_command)
        self.assertTrue(group_trigger_facts(direct, INSTANCE)["mentioned"])
        self.assertEqual(direct.message_str, "hello")
        self.assertEqual(direct.message_obj.raw_message.mentions[0].id, BOT)
        self.assertEqual(direct.message_obj.raw_message.content, f"<@{BOT}> hello")

    async def test_role_wake_is_distinct_from_direct_mention(self):
        role = await self.incoming(f"<@&{ROLE}> hello", roles=[ROLE])
        self.assertTrue(role.is_at_or_wake_command)
        facts = group_trigger_facts(role, INSTANCE)
        self.assertFalse(facts["mentioned"])
        self.assertFalse(facts["native_wakeup"])
        self.assertEqual(role.message_str, "hello")
        self.assertEqual(role.message_obj.raw_message.mentions, [])
        self.assertEqual(role.message_obj.raw_message.role_mentions[0].id, ROLE)

    async def test_only_explicit_own_bot_role_counts_as_direct(self):
        for text, roles, direct in (
            (f"<@&{BOT_ROLE}> hello", [BOT_ROLE], True),
            (f"hello <@&{ROLE}> <@&{BOT_ROLE}>", [ROLE, BOT_ROLE], True),
            (f"<@&{OTHER_BOT_ROLE}> hello", [OTHER_BOT_ROLE], False),
            (f"<@&{BOT_ROLE}> hello", [], False),
            ("hello", [BOT_ROLE], False),
            ("@everyone", [], False),
            ("@here", [], False),
        ):
            with self.subTest(text=text, roles=roles):
                event = await self.incoming(text, roles=roles)
                if text.startswith("@"):
                    event.message_obj.raw_message.mention_everyone = True
                    event.is_at_or_wake_command = True
                facts = group_trigger_facts(event, INSTANCE)
                self.assertEqual(facts["mentioned"], direct)
                self.assertFalse(facts["native_wakeup"])

    async def test_rejects_mismatched_identities_and_cross_channel_references(self):
        for field, value in (("self_id", "999"), ("group_id", str(OTHER)), ("session_id", "999"),
                             ("message_id", "888")):
            event = await self.incoming("forged")
            setattr(event.message_obj, field, value)
            with self.subTest(field=field), self.assertRaises(TaskError):
                group_event_route(event)
        source = await self.incoming("another channel", channel=OTHER)
        reply = await self.incoming("reply", reply_to=source.message_obj.raw_message)
        with self.assertRaises(TaskError):
            group_event_route(reply)
        for field, value in (("webhook_id", 8), ("type", discord.MessageType.pins_add)):
            event = await self.incoming("non-user")
            setattr(event.message_obj.raw_message, field, value)
            with self.assertRaises(TaskError):
                group_event_route(event)


    async def test_rejects_self_bots_interactions_threads_and_stale_channels(self):
        own = await self.incoming("own", author=BOT)
        robot = await self.incoming("robot")
        robot.message_obj.raw_message.author.bot = True
        interaction = await self.incoming("interaction")
        interaction.interaction_followup_webhook = object()
        thread = await self.incoming("thread")
        thread.message_obj.raw_message.channel = Mock(spec=discord.Thread, id=LOBBY)
        for event in (own, robot, interaction, thread):
            with self.assertRaises(TaskError):
                group_event_route(event)
        stale = await self.incoming("stale")
        self.platform.client.get_channel = Mock(return_value=None)
        with self.assertRaises(TaskError):
            group_event_route(stale)

    async def test_channel_roster_drops_members_on_permission_change(self):
        event = await self.incoming("test")
        channel = event.message_obj.raw_message.channel
        member = discord.Member(data=dict(user=user_payload(999), roles=[]), guild=channel.guild, state=self.state)
        channel.guild._add_member(member)
        roster = GroupRosterService()
        self.assertIn("999", (await roster.get_snapshot(event)).by_id)
        original = discord.TextChannel.permissions_for

        def revoke(current, target):
            return discord.Permissions.none() if target is member else original(current, target)

        with patch.object(discord.TextChannel, "permissions_for", revoke):
            self.assertNotIn("999", (await roster.get_snapshot(event)).by_id)
            self.assertNotIn("999", (await roster.get_snapshot(event, fresh=True)).by_id)
            self.assertEqual(await roster.probe_member(event, "999"), (None, False))

        self.platform.client.get_channel = Mock(return_value=None)
        self.assertFalse((await roster.get_snapshot(event)).members)
        self.assertEqual(await roster.probe_member(event, "999"), (None, None))

    async def test_roster_is_limited_to_members_who_can_view_this_channel(self):
        event = await self.incoming("test")
        channel = event.message_obj.raw_message.channel
        hidden = discord.Member(data=dict(user=user_payload(999), roles=[]),
                                guild=channel.guild, state=self.state)
        channel.guild._add_member(hidden)
        roster = GroupRosterService()
        original = discord.TextChannel.permissions_for

        def permissions(current, member):
            return discord.Permissions.none() if member is hidden else original(current, member)

        with patch.object(discord.TextChannel, "permissions_for", permissions):
            snapshot = await roster.get_snapshot(event)
            self.assertIn(str(BOT), snapshot.by_id)
            self.assertNotIn("999", snapshot.by_id)
            self.assertEqual(await roster.probe_member(event, "999", fresh=True), (None, False))


class DiscordChannelHostFixture(GuildFixture, GroupFixture):
    extra_channels = ()

    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.umo = f"{INSTANCE}:GroupMessage:{LOBBY}"
        self.window_personas[self.umo] = "second"
        self.window_personas[UMO] = "original"
        self.native.selections.update({INSTANCE: "original", self.umo: "second"})
        self.native.conversations[INSTANCE] = "discord-conversation"
        self.native.platforms[INSTANCE] = self.platform
        self.native.get_config = lambda umo=None: {"platform": [dict(id=INSTANCE, type="discord", enable=True)]}
        self.types = replace(self.types, event=DiscordPlatformEvent)
        self.account = dict(platform_id=INSTANCE, account_id=INSTANCE, bot_id="bot-discord")
        self.config = group_config(group_delivery_mode="onebot_group")
        self.config["multi_host"].update(
            accounts=[self.account],
            targets=[dict(self.account, target_id="dm", participant_id=str(PEER))],
            personas=[dict(bot_id="bot-discord", persona_id=p, role_id="role-" + p)
                      for p in ("original", "second")],
            group_targets=[dict(self.account, target_id="lobby", group_id=str(LOBBY))])
        for channel in self.extra_channels:
            umo = f"{INSTANCE}:GroupMessage:{channel}"
            self.native.selections[umo] = self.window_personas[umo] = "second"
            self.config["multi_host"]["group_targets"].append(
                dict(self.account, target_id=f"room-{channel}", group_id=str(channel)))
        self.controller = self.make_controller(self.config)
        await self.start_host()

    async def turn(self, **kwargs):
        event = await self.incoming(f"<@{BOT}> hello", mentions=[BOT], **kwargs)
        event.created_at = self.clock.now().timestamp()
        return event


class DiscordChannelHostTests(DiscordChannelHostFixture, unittest.IsolatedAsyncioTestCase):
    async def test_bare_user_and_managed_role_mentions_reach_core(self):
        cases = (
            (f"<@{BOT}>", {"mentions": [BOT]}),
            (f"<@!{BOT}>", {"mentions": [BOT]}),
            (f"<@&{BOT_ROLE}>", {"roles": [BOT_ROLE]}),
        )
        for event_index, (text, kwargs) in enumerate(cases):
            with self.subTest(text=text):
                self.native.conversations[self.umo] = f"bare-{event_index}"
                event = await self.incoming(text, **kwargs)
                event.created_at = self.clock.now().timestamp()
                (await self.controller.observe_group_early(event)).unwrap()
                candidate = (await self.controller.group_reply_candidate(event)).unwrap()
                self.assertEqual(candidate["reason"], "mention")
                prepared = (await self.controller.prepare_core_reply(event, group_admission=candidate)).unwrap()
                self.assertTrue(prepared["group_trigger"]["bare_mention"])
                self.assertIn("本轮只有 @、没有正文", prepared["prompt_instruction"])

    async def test_own_bot_role_wakes_on_member_quote_with_images(self):
        original = (await self.incoming("", attachments=[photo(41, size=7_494_153)])).message_obj.raw_message
        event = await self.incoming(f"<@&{BOT_ROLE}> compare", roles=[BOT_ROLE], reply_to=original,
                                    attachments=[photo(42, size=4_965_232)])
        event.created_at = self.clock.now().timestamp()
        (await self.controller.observe_group_early(event)).unwrap()
        admission = (await self.controller.group_reply_candidate(event)).unwrap()
        self.assertTrue(admission["admitted"] and admission["mentioned"])
        self.assertEqual(admission["reason"], "mention")

    async def test_reply_to_bot_without_ping_uses_shared_native_quote_admission(self):
        original = (await self.incoming("prior reply", author=BOT)).message_obj.raw_message
        event = await self.incoming("continue", reply_to=original)
        event.created_at = self.clock.now().timestamp()
        event.message_obj.message[:] = [Plain("continue")]  # older SDK has no Reply
        self.assertFalse(event.is_at_or_wake_command)
        self.assertTrue(group_trigger_facts(event, INSTANCE)["quoted_bot"])
        (await self.controller.observe_group_early(event)).unwrap()
        admission = (await self.controller.group_reply_candidate(event)).unwrap()
        self.assertEqual(admission["reason"], "native_quote")
        self.assertEqual(event.message_obj.message[0].message_str, "prior reply")

    async def test_quoting_member_or_addressing_another_user_does_not_wake_bot(self):
        member = (await self.incoming("member", author=PEER + 1)).message_obj.raw_message
        bot = (await self.incoming("prior reply", author=BOT)).message_obj.raw_message
        for event in (await self.incoming("continue", reply_to=member),
                      await self.incoming(f"<@{PEER + 1}> continue", mentions=[BOT, PEER + 1], reply_to=bot)):
            event.created_at = self.clock.now().timestamp()
            (await self.controller.observe_group_early(event)).unwrap()
            self.assertFalse((await self.controller.group_reply_candidate(event)).unwrap()["admitted"])

    async def test_new_conversation_does_not_inherit_active_follow_up(self):
        event = await self.turn()
        old = (await self.controller.observe_group_early(event)).unwrap()
        admission = (await self.controller.group_reply_candidate(event)).unwrap()
        (await self.controller.prepare_core_reply(event, group_admission=admission)).unwrap()
        self.clock.advance(timedelta(seconds=1))
        self.native.conversations[self.umo] = "new-session"
        next_event = await self.incoming("继续说")
        next_event.created_at = self.clock.now().timestamp()
        new = (await self.controller.observe_group_early(next_event)).unwrap()
        self.assertNotEqual(old.scope.key, new.scope.key)
        self.assertEqual(old.scope.native_scope_id, new.scope.native_scope_id)
        self.assertEqual(old.role_binding.role, new.role_binding.role)
        self.assertFalse((await self.controller.group_reply_candidate(next_event)).unwrap()["admitted"])

    async def test_member_quote_and_direct_image_reach_astrbot_in_order(self):
        from astrbot_host.core_reply_media import frozen_image_locators
        from tests.test_conversation_images import image_bytes
        try:
            from astrbot.core import astr_main_agent as collector
        except ImportError:
            from astrbot.core.astr_agent_runtime.main_agent import request as collector
            from astrbot.core.agent_media import append_quoted_content
        else:
            append_quoted_content = collector._process_quote_message

        original = (await self.incoming("original caption", author=PEER + 1,
                                        attachments=[photo(41, size=7_494_153)])).message_obj.raw_message
        event = await self.turn(reply_to=original, attachments=[photo(42, size=4_965_232)])
        (await self.controller.observe_group_early(event)).unwrap()
        admission = (await self.controller.group_reply_candidate(event)).unwrap()
        self.assertTrue(admission["mentioned"])
        direct, quote = frozen_image_locators(event)
        self.assertEqual(direct.locator, photo(42)["url"])
        self.assertEqual(quote.sender_id, str(PEER + 1))
        self.assertFalse(quote.needs_lookup)
        self.assertEqual(quote.images[0].locator, photo(41)["url"])
        images = [image_bytes("red"), image_bytes("blue")]
        paths = {}
        for number, data in zip((42, 41), images):
            path = self.root / f"{number}.png"
            path.write_bytes(data)
            paths[photo(number)["url"]] = str(path)

        async def local_path(part):
            return paths[part.file]

        config = NS(provider_wake_prefix="", provider_settings={}, max_quoted_fallback_images=0)
        with patch.object(Image, "convert_to_file_path", local_path), patch.object(
                collector, "_get_session_conv", AsyncMock(return_value=NS(history="[]"))):
            if hasattr(collector, "collect_initial_request"):
                request, ref = await collector.collect_initial_request(event, NS(), config)
                await append_quoted_content(event, request, "", NS(), main_provider_supports_image=True, image_ref=ref)
            else:
                # 4.27.2 collects attachments inside build_main_agent, before conversation lookup.
                class MediaCollected(Exception):
                    pass

                request = collector.ProviderRequest()
                collector._get_session_conv.side_effect = MediaCollected
                with patch.object(collector, "ProviderRequest", return_value=request), self.assertRaises(MediaCollected):
                    await collector.build_main_agent(event=event, plugin_context=NS(), config=config, provider=NS())
                await append_quoted_content(event, request, "", NS(), main_provider_supports_image=True)
            parts = (await request.assemble_context())["content"]
        self.assertEqual([b64decode(p["image_url"]["url"].split(",", 1)[1])
                          for p in parts if p["type"] == "image_url"], images)
        text = "\n".join(p.get("text", "") for p in parts)
        self.assertIn("original caption", text)
        self.assertNotIn("cdn.discordapp.com", text)

    async def test_group_admission_role_reply_and_transport(self):
        event = await self.turn()
        self.assertTrue(self.controller.claims(event))
        self.assertFalse(self.controller.claims(await self.turn(channel=OTHER)))
        early = await self.controller.observe_group_early(event)
        self.assertTrue(early.is_success, early.failure)
        topology = self.controller.session_topology
        self.assertEqual(topology.route(self.umo), (INSTANCE, "group", str(LOBBY)))
        self.assertIsNone(topology.private_session_id(INSTANCE, INSTANCE, str(PEER)))
        admission = (await self.controller.group_reply_candidate(event)).unwrap()
        self.assertTrue(admission["admitted"], admission)
        self.assertTrue(admission["mentioned"])
        prepared = (await self.controller.prepare_core_reply(event, group_admission=admission)).unwrap()
        context = prepared["context"]
        self.assertEqual(context.scope.kind, ScopeKind.GROUP)
        self.assertEqual(context.scope.native_scope_id, str(LOBBY))
        self.assertEqual(context.role_binding.role.subject_id, "role-second")
        self.assertEqual(context.actor.subject.subject_id, f"discord-user:{PEER}")
        self.assertEqual(prepared["channel"], "group")
        channel = event.message_obj.raw_message.channel

        async def authorize(prepared):
            return await self.controller.authorize_core_reply(event, prepared)

        prepare_core_reply_event(event, prepared, authorize=authorize,
                                 assert_connection_current=lambda: self.controller.session.assert_connection_current(prepared))
        self.addCleanup(restore_core_reply_event, event)
        with patch.object(event, "get_result", return_value=NS(result_content_type=NS(name="LLM_RESULT"))):
            activate_core_reply_delivery_guard(event)
        with patch.object(AstrMessageEvent, "send", new_callable=AsyncMock), patch.object(
                discord.TextChannel, "send", autospec=True, return_value=NS(id=888, channel=channel)) as send:
            self.assertTrue(await event.send(MessageChain(chain=[Plain("hello @everyone <@200>")])))
            self.assertIs(send.call_args.args[0], channel)
            self.assertFalse(send.call_args.kwargs["allowed_mentions"].everyone)
            self.assertFalse(send.call_args.kwargs["allowed_mentions"].users)
            binding = ProviderBinding("message.delivery", "synthetic-sender", "1", digest("discord"))
            sender = AstrBotPlatformSender(self.controller.session.bridge, binding=binding, version="4.29.4",
                                          reverse_api_type=object, authorize=lambda: None)
            dispatched = Mock()
            envelope = DeliveryEnvelope("channel", "op", context, 1, "text", digest("text"),
                                        binding, before_dispatch=dispatched)
            receipt = await sender.send(envelope)
            self.assertEqual(receipt.status, "delivered", receipt)
            self.assertTrue(receipt.platform_ref.startswith("discord-message:"))
            dispatched.assert_called_once()
            self.assertIs(send.call_args.args[0], channel)
            self.assertEqual(send.call_count, 2)

    async def test_discover_enable_and_disable_channel(self):
        event = await self.turn(channel=OTHER)
        self.assertFalse(self.controller.claims(event))
        observed = await self.controller.observe_group_early(event)
        self.assertEqual(observed.failure.code, "host_target_unavailable")
        await asyncio.gather(*self.controller.session_topology._pending)
        self.assertFalse(self.controller.claims(event))
        api = AccountSessionWebAPI(self.controller)
        self.controller.save_plugin_config = lambda config: setattr(self.controller, "config", config)
        for enabled in (True, False):
            body = dict(self.account, group_id=str(OTHER), enabled=enabled)
            request = NS(username="dashboard-admin", query=Query(),
                         body=AsyncMock(return_value=json.dumps(body).encode()))
            with patch("astrbot_host.account_session_api.request", request), patch("astrbot_host.setup_api.request", request):
                result = await api.save_group_target()
            self.assertEqual(result["status"], "ok", result)
            self.assertEqual(self.controller.claims(event), enabled)
            self.assertTrue(self.controller.claims(await self.turn()))

    async def test_two_speakers_share_one_channel_without_changing_the_dm(self):
        direct = raw_event(self.platform, dm_channel())
        direct.created_at = self.clock.now().timestamp()
        private = (await self.controller.prepare_core_reply_context(direct)).unwrap().context
        first = (await self.controller.observe_group_early(await self.turn())).unwrap()
        second = (await self.controller.observe_group_early(await self.turn(author=PEER + 1))).unwrap()
        self.assertEqual(first.scope, second.scope)
        self.assertNotEqual(first.actor.subject, second.actor.subject)
        self.assertNotEqual(first.scope, private.scope)
        self.assertEqual(private.role_binding.role.subject_id, "role-original")
        self.assertEqual(first.role_binding.role.subject_id, "role-second")
        topology = self.controller.session_topology
        self.assertEqual(topology.private_session_id(INSTANCE, INSTANCE, str(PEER)), str(CHANNEL))
        self.assertIsNone(topology.private_session_id(INSTANCE, INSTANCE, str(PEER + 1)))
        self.assertEqual(topology.route(UMO), (INSTANCE, "private", str(PEER)))

    async def test_restart_preserves_channel_but_not_a_replaced_bot(self):
        event = await self.turn()
        await self.controller.session_topology.observe(event)
        await self.controller.terminate()
        self.controller = self.make_controller(self.config)
        await self.start_host()
        topology = self.controller.session_topology
        self.assertEqual(topology.route(self.umo), (INSTANCE, "group", str(LOBBY)))
        self.assertIsNone(topology.private_session_id(INSTANCE, INSTANCE, str(PEER)))
        channel = event.message_obj.raw_message.channel
        replacement = discord.ClientUser(state=self.state, data=user_payload(999))
        self.platform.client.user = self.state.user = replacement
        self.platform.bot_self_id = str(replacement.id)
        channel.guild._add_member(discord.Member(data=dict(user=user_payload(999), roles=[]),
                                               guild=channel.guild, state=self.state))
        self.assertIsNone(topology.route(self.umo))
        with self.assertRaisesRegex(TaskError, "another Bot"):
            await topology.observe(await self.turn())

    async def test_no_dm_fallback_and_no_replay_after_partial_delivery(self):
        event = await self.turn()
        plan = (await self.controller.prepare_core_reply_context(event)).unwrap()
        scope = plan.context.scope
        channel = event.message_obj.raw_message.channel
        client = self.platform.client
        before = AsyncMock()

        async def send_to(target, text):
            return await send_discord_chain(self.platform, target, MessageChain(chain=[Plain(text)]),
                                            before_send=before, event=event)

        with patch.object(discord.TextChannel, "send", autospec=True, return_value=NS(id=888, channel=channel)) as send:
            with self.assertRaises(DiscordNotSent):
                await send_to(replace(scope, session_id=str(OTHER), native_scope_id=str(OTHER)), "wrong channel")
            with patch.object(discord.TextChannel, "permissions_for", return_value=discord.Permissions(1024)):
                with self.assertRaises(DiscordNotSent):
                    await send_to(scope, "no send permission")
            send.assert_not_called()
            before.assert_not_awaited()

            async def revoke():
                if before.await_count == 2:
                    client.get_channel = Mock(return_value=None)

            before.side_effect = revoke
            with self.assertRaisesRegex(TaskError, "accepted part"):
                await send_to(scope, "x" * 2100)
            self.assertEqual(send.call_count, 1)
            client.fetch_channel.assert_not_awaited()

    async def test_plugin_entry_uses_the_shared_group_reply_pipeline(self):
        from astrbot_host.core_reply import CORE_REPLY_CONTEXT_EXTRA
        from tests.test_main_no_reply import ENTRY

        plugin = ENTRY.PrivateCompanionV2StagingPlugin.__new__(ENTRY.PrivateCompanionV2StagingPlugin)
        plugin.staging = self.controller
        event = await self.turn()
        await plugin.observe_companion_group_early(event)
        await plugin.receive_companion_message(event)
        state = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
        self.assertIsNotNone(state)
        self.addCleanup(restore_core_reply_event, event)
        self.assertEqual(state["prepared"]["channel"], "group")
        self.assertEqual(state["prepared"]["target_id"], "lobby")
        self.assertTrue(event.is_wake)


class DiscordGroupBehaviorTests(GuildFixture, unittest.IsolatedAsyncioTestCase):
    async def test_debounce_merges_same_speaker_and_isolates_channel_and_peer(self):
        from astrbot_host.group_debounce import GroupDebounce, group_debounce_text, apply_group_debounced_merge
        from companion_v2.conversation.private_debounce import Policy

        manager = GroupDebounce(policy=Policy(min_seconds=0.03, max_seconds=0.05, total_seconds=0.12))
        self.addAsyncCleanup(manager.close)

        def reserve(event):
            route = group_event_route(event)
            text, addressed = group_debounce_text(event, account_id=INSTANCE)
            self.assertFalse(addressed)
            return manager.reserve_group(route.group_id, route.sender_id, event, text, event_id=route.event_id)

        first = await self.incoming("one")
        other = await self.incoming("elsewhere", channel=OTHER)
        last = await self.incoming("two")
        a, b, c = (reserve(e) for e in (first, other, last))
        self.assertEqual(await manager.wait_for_quiet(a, first), "superseded")
        for pending, event in ((c, last), (b, other)):
            self.assertEqual(await manager.wait_for_quiet(pending, event), "ready")
            entries = await manager.finish(pending, event)
            partition = manager.partition_entries_by_owner(entries, event, account_id=INSTANCE)
            self.assertTrue(apply_group_debounced_merge(event, partition, account_id=INSTANCE))
        self.assertEqual(last.message_str, "one\ntwo")
        self.assertEqual(other.message_str, "elsewhere")
        peer = await self.incoming("peer", author=PEER + 1)
        entries = [(first, "one"), (peer, "peer"), (last, "two")]
        partition = manager.partition_entries_by_owner(entries, last, account_id=INSTANCE)
        self.assertEqual(partition.owner_text, "one\ntwo")
        self.assertEqual(partition.peer_context_records[0]["sender_id"], str(PEER + 1))
        self.assertFalse(partition.peer_context_records[0]["privileged"])

    async def test_redirect_uses_native_mention_and_only_cancels_same_speaker(self):
        from astrbot_host.group_courtesy import GroupCourtesy, REDIRECTED
        from astrbot_host.group_debounce import group_debounce_text

        courtesy = GroupCourtesy()
        def observe(event):
            return courtesy.observe(event, group_event_route(event))

        first = observe(await self.incoming("question"))
        other = observe(await self.incoming("other", channel=OTHER))
        peer = observe(await self.incoming("peer", author=PEER + 1))
        direct = observe(await self.incoming(f"<@{BOT}> help", mentions=[BOT]))
        addressed = await self.incoming(f"<@{PEER + 2}> hi", mentions=[PEER + 2])
        observe(addressed)
        self.assertFalse(first.hold_reason())
        self.assertIsNone(group_debounce_text(addressed, account_id=INSTANCE))
        self.assertEqual(group_trigger_facts(addressed, INSTANCE)["mentioned_other_names"],
                         {str(PEER + 2): f"user-{PEER + 2}"})
        redirect = await self.incoming(f"<@{PEER + 2}>", mentions=[PEER + 2])
        observe(redirect)
        self.assertEqual(first.hold_reason(), REDIRECTED)
        self.assertFalse(any(t.hold_reason() for t in (other, peer, direct)))
        self.assertIsNone(group_debounce_text(redirect, account_id=INSTANCE))
        self.assertIsNone(group_debounce_text(await self.incoming(f"<@&{ROLE}> note", roles=[ROLE]),
                                             account_id=INSTANCE))

    async def test_peer_quote_preempts_only_unsolicited_reply_and_preserves_preview(self):
        from astrbot_host.group_courtesy import GroupCourtesy, REDIRECTED
        courtesy = GroupCourtesy()
        for direct in (False, True):
            event = await self.incoming("a" * 150) if not direct else await self.incoming(
                f"<@&{BOT_ROLE}> help", roles=[BOT_ROLE])
            turn = courtesy.observe(event, group_event_route(event))
            turn.unsolicited = not direct
            answer = await self.incoming("answer", author=PEER + 1, reply_to=event.message_obj.raw_message)
            facts = group_trigger_facts(answer, INSTANCE)
            self.assertEqual(facts["quoted_sender_id"], str(PEER))
            if not direct:
                self.assertEqual(facts["quoted_text_preview"], "a" * 120 + "…")
            courtesy.observe(answer, group_event_route(answer))
            self.assertEqual(turn.hold_reason(), "" if direct else REDIRECTED)


class DiscordChannelIsolationTests(DiscordChannelHostFixture, unittest.IsolatedAsyncioTestCase):
    extra_channels = (OTHER,)

    async def observe(self, text, **kwargs):
        self.clock.advance(timedelta(milliseconds=100))
        event = await self.incoming(text, **kwargs)
        event.created_at = self.clock.now().timestamp()
        self.assertTrue(self.controller.claims(event))
        return event, (await self.controller.observe_group_early(event)).unwrap()

    def history(self, context):
        admission = self.controller.session.application.tools.group_participation.admission
        rows, _ = admission.native_participation_history(context, "", at=self.clock.now())
        return [(row["speaker_id"], row["text"]) for row in rows]

    async def test_interleaved_speakers_keep_history_in_their_channel(self):
        a, first = await self.observe("lobby-first")
        _, other = await self.observe("other-only", channel=OTHER)
        direct = raw_event(self.platform, dm_channel())
        direct.created_at = self.clock.now().timestamp()
        private = (await self.controller.prepare_core_reply_context(direct)).unwrap().context
        reply, second = await self.observe("lobby-second", author=PEER + 1, reply_to=a.message_obj.raw_message)
        _, last = await self.observe("lobby-last")
        self.assertEqual(first.role_binding.role, other.role_binding.role)
        self.assertEqual(len({first.scope.key, other.scope.key, private.scope.key}), 3)
        self.assertEqual(first.scope, second.scope)
        self.assertEqual(first.actor.subject, last.actor.subject)
        self.assertNotEqual(first.actor.subject, second.actor.subject)
        self.assertEqual(group_trigger_facts(reply, INSTANCE)["quoted_sender_id"], str(PEER))
        self.assertEqual(self.history(last), [(str(PEER), "lobby-first"), (str(PEER + 1), "lobby-second"),
                                             (str(PEER), "lobby-last")])
        self.assertEqual(self.history(other), [(str(PEER), "other-only")])
        topology = self.controller.session_topology
        self.assertEqual(topology.private_session_id(INSTANCE, INSTANCE, str(PEER)), str(CHANNEL))
        self.assertIsNone(topology.private_session_id(INSTANCE, INSTANCE, str(PEER + 1)))

    async def test_active_turn_only_accepts_followup_from_same_channel_and_speaker(self):
        event = await self.turn()
        (await self.controller.observe_group_early(event)).unwrap()
        admission = (await self.controller.group_reply_candidate(event)).unwrap()
        prepared = (await self.controller.prepare_core_reply(event, group_admission=admission)).unwrap()
        from astrbot_host.core_reply_tracking import mark_core_reply_inflight, prepare_core_reply_tracking
        ledger = self.controller.session.application.tools.group_participation.admission
        prepare_core_reply_tracking(event, prepared, admission=ledger, now=self.clock.now,
                                    reason="mention", mentioned=True)
        mark_core_reply_inflight(event)
        self.assertEqual(ledger.recorded_core_reply(prepared["context"], prepared["event_id"])["state"], "inflight")
        # Activity elsewhere leaves the original window open. A peer in this channel closes it.
        cases = ((OTHER, PEER, False), (LOBBY, PEER, True), (LOBBY, PEER + 1, False), (LOBBY, PEER, False))
        for index, (channel, sender, allowed) in enumerate(cases):
            follow, _ = await self.observe(f"detail {index}", channel=channel, author=sender)
            result = (await self.controller.group_reply_candidate(follow)).unwrap()
            with self.subTest(index=index):
                self.assertEqual(result["admitted"], allowed)
                if allowed:
                    self.assertEqual(result["reason"], "active_follow_up")
        self.assertTrue((await self.controller.authorize_core_reply(event, prepared)).is_success)

    async def test_interleaved_sends_never_cross_two_authorized_channels_or_dm(self):
        lobby, one = await self.observe("a")
        other, two = await self.observe("b", channel=OTHER)
        dm = dm_channel()
        direct = raw_event(self.platform, dm)
        direct.created_at = self.clock.now().timestamp()
        private = (await self.controller.prepare_core_reply_context(direct)).unwrap().context
        packets = {LOBBY: [], OTHER: []}

        async def deliver(channel, **options):
            await asyncio.sleep(0)
            packets[channel.id].append(options["content"])
            return NS(id=channel.id * 10 + len(packets[channel.id]), channel=channel)

        async def send(event, context, text):
            return await send_discord_chain(self.platform, context.scope, MessageChain(chain=[Plain(text)]),
                                            before_send=AsyncMock(), event=event)

        with patch.object(discord.TextChannel, "send", autospec=True, side_effect=deliver):
            with self.assertRaises(DiscordNotSent):
                await send(lobby, two, "mismatched")
            with self.assertRaises(TaskError):
                await send(direct, one, "private")
            await asyncio.gather(send(lobby, one, "a" * 2400), send(other, two, "b" * 2400),
                                 send(direct, private, "dm-only"))
        self.assertEqual("".join(packets[LOBBY]), "a" * 2400)
        self.assertEqual("".join(packets[OTHER]), "b" * 2400)
        dm.send.assert_awaited_once()
        self.assertEqual(dm.send.await_args.kwargs["content"], "dm-only")

    async def start_story(self):
        event, _ = await self.observe(f"<@{BOT}> story about Xiaoman", mentions=[BOT])
        admission = (await self.controller.group_reply_candidate(event)).unwrap()
        original = (await self.controller.prepare_core_reply(event, group_admission=admission)).unwrap()
        handle = original["steering_handle"]
        handle.created_at -= 5
        return handle

    async def test_direct_mention_steers_same_speaker_before_first_bubble(self):
        handle = await self.start_story()
        for kwargs in (dict(author=PEER + 1), dict(channel=OTHER)):
            unrelated, _ = await self.observe(f"<@{BOT}> unrelated", mentions=[BOT], **kwargs)
            other = (await self.controller.group_reply_candidate(unrelated)).unwrap()
            self.assertTrue(other["admitted"])
            self.assertNotIn("steering_decision", other)
        follow, _ = await self.observe(f"<@{BOT}> change to moon", mentions=[BOT])
        candidate = (await self.controller.group_reply_candidate(follow)).unwrap()
        self.assertTrue(candidate["steering_decision"]["interrupted"])
        rerun = (await self.controller.prepare_core_reply(follow, group_admission=candidate)).unwrap()
        self.assertTrue(rerun["steering_rerun"])
        self.assertEqual(rerun["steering_interrupt_count"], 1)
        self.assertFalse(handle.claim_first_bubble())
        self.assertIn("story about Xiaoman", rerun["text"])
        self.assertIn("change to moon", rerun["text"])
        self.assertNotIn("unrelated", rerun["text"])

    async def assert_separate_followup(self, handle, text):
        follow, _ = await self.observe(f"<@{BOT}> {text}", mentions=[BOT])
        candidate = (await self.controller.group_reply_candidate(follow)).unwrap()
        self.assertTrue(candidate["admitted"])
        self.assertNotIn("steering_decision", candidate)
        self.assertFalse(handle.abort_signal.aborted)
        prepared = (await self.controller.prepare_core_reply(follow, group_admission=candidate)).unwrap()
        self.assertFalse(prepared.get("steering_rerun"))
        self.assertNotEqual(prepared["steering_handle"].turn_id, handle.turn_id)
        self.assertIn(text, prepared["text"])
        self.assertNotIn("Xiaoman", prepared["text"])
        self.assertFalse(handle.abort_signal.aborted)

    async def test_followup_after_first_bubble_starts_new_turn(self):
        handle = await self.start_story()
        self.assertTrue(handle.claim_first_bubble())
        await self.assert_separate_followup(handle, "change to moon")

    async def test_followup_after_tool_round_starts_new_turn(self):
        handle = await self.start_story()
        handle.mark_tool_round_started(("lookup",))
        await self.assert_separate_followup(handle, "change to moon")


class DiscordChannelParticipationTests(DiscordChannelHostFixture, unittest.IsolatedAsyncioTestCase):
    extra_channels = (OTHER,)

    async def observe(self, text, **kwargs):
        self.clock.advance(timedelta(seconds=1))
        event = await self.incoming(text, **kwargs)
        event.created_at = self.clock.now().timestamp()
        context = (await self.controller.observe_group_early(event)).unwrap()
        return event, context

    async def candidate(self, text, *, mood=None, **kwargs):
        event, _ = await self.observe(text, **kwargs)
        if mood:
            from astrbot_host.turn_intent_router import TURN_INTENT_BUNDLE_EXTRA
            from companion_v2.decision.turn_intent_bundle import TurnIntentBundle

            event.set_extra(TURN_INTENT_BUNDLE_EXTRA, TurnIntentBundle(
                source="laya_bundle", group_mood=mood, evaluated_heads=("group_mood",)))
        return (await self.controller.group_reply_candidate(event)).unwrap()

    async def configure(self, **changes):
        from companion_v2.conversation.reply_settings import (
            GROUP, ReplyConfigurationOwner, configuration_fields, target_for,
        )

        _, context = await self.observe("配置")
        owner = ReplyConfigurationOwner(self.controller.session.application.runtime)
        common = self.controller.settings.common
        fields = configuration_fields(common.segmentation, common.streaming, common.policy.part_gap_seconds)
        target = target_for(context)
        owner.write(target, fields, changes={GROUP + "." + key: value for key, value in changes.items()},
                    reset=(), expected_revision=owner.read(target, fields).revision, observed_at=self.clock.now())

    async def test_plain_chat_stays_silent_but_persona_name_uses_shared_pipeline(self):
        from astrbot_host.core_reply import CORE_REPLY_CONTEXT_EXTRA
        from tests.test_main_no_reply import ENTRY

        plugin = ENTRY.PrivateCompanionV2StagingPlugin.__new__(ENTRY.PrivateCompanionV2StagingPlugin)
        plugin.staging = self.controller
        for text in ("今天傍晚的云很好看。", "有没有人知道怎么配置这个插件？", "second，帮我看看"):
            event = await self.incoming(text)
            event.created_at = self.clock.now().timestamp()
            await plugin.observe_companion_group_early(event)
            await plugin.receive_companion_message(event)
            state = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
            if not text.startswith("second"):
                self.assertIsNone(state)
                self.assertFalse(event.is_at_or_wake_command)
                continue
            self.addCleanup(restore_core_reply_event, event)
            self.assertEqual(state["prepared"]["target_id"], "lobby")
            self.assertTrue(event.is_wake)

    async def test_public_questions_respect_channel_settings_and_native_addressee(self):
        await self.configure(group_wakeup_question_enabled=True, group_wakeup_question_threshold=65)
        question = "急求，插件启动报错，谁知道怎么修复？"
        self.assertFalse((await self.candidate(question, mood="help_request", channel=OTHER))["admitted"])
        member, _ = await self.observe("我可以看看", author=PEER + 1)
        quoted = await self.candidate(question, mood="help_request", reply_to=member.message_obj.raw_message)
        directed = await self.candidate(f"<@{PEER + 1}> {question}", mood="help_request", mentions=[PEER + 1])
        self.assertFalse(quoted["admitted"])
        self.assertFalse(directed["admitted"])
        self.assertFalse((await self.candidate(question))["admitted"])
        public = await self.candidate(question, mood="help_request")
        self.assertEqual(public["reason"], "question")
        self.assertFalse(public["mentioned"])

    async def test_interjection_requires_opt_in_and_upstream_mood(self):
        from companion_v2.conversation.participation import (
            CONFIG_GROUP, GroupParticipationConfigurationOwner, configuration_fields,
        )
        from companion_v2.conversation.reply_settings import target_for

        _, context = await self.observe("普通聊天")
        owner = GroupParticipationConfigurationOwner(self.controller.session.application.runtime)
        fields, target = configuration_fields(), target_for(context)
        owner.write(target, fields, changes={CONFIG_GROUP + ".enable_group_interjection": True}, reset=(),
                    expected_revision=owner.read(target, fields).revision, observed_at=self.clock.now())
        self.assertFalse((await self.candidate("这也太离谱了"))["admitted"])
        for channel in (OTHER, LOBBY):
            decision = await self.candidate("这也太离谱了", channel=channel, mood="playful_tease")
            self.assertEqual(decision["admitted"], channel == LOBBY)
            if channel == LOBBY:
                self.assertEqual(decision["reason"], "interjection")

    async def test_bot_and_webhook_cannot_claim_a_named_turn(self):
        for source in ("self", "webhook", "other_bot"):
            event = await self.incoming(f"<@{BOT}> second", mentions=[BOT], author=BOT if source == "self" else PEER + 1)
            raw = event.message_obj.raw_message
            if source == "webhook":
                raw.webhook_id = 999
            if source == "other_bot":
                raw.author.bot = True
            with self.subTest(source=source):
                self.assertFalse(self.controller.claims(event))

    @patch("astrbot_host.core_reply_decision.group_admission_pre_gate_active", return_value=False)
    async def test_weak_wake_cools_down_without_laya_but_direct_mention_still_works(self, _gate):
        from astrbot_host.core_reply_tracking import prepare_core_reply_tracking

        await self.configure(group_wakeup_context_words=json.dumps(["orion"]), group_wakeup_cooldown_seconds=150)
        event, context = await self.observe("orion rising")
        decision = (await self.controller.group_reply_candidate(event)).unwrap()
        self.assertEqual(decision["reason"], "context_word")
        prepared = (await self.controller.prepare_core_reply(event, group_admission=decision)).unwrap()
        ledger = self.controller.session.application.tools.group_participation.admission
        prepare_core_reply_tracking(event, prepared, admission=ledger, now=self.clock.now, reason=decision["reason"])
        for stage in ("send_started", "send_returned"):
            self.assertIsNotNone(ledger.mark_core_reply(context, prepared["event_id"], stage=stage, at=self.clock.now()))
        self.clock.advance(timedelta(seconds=125))
        weak = await self.candidate("orion nebula")
        self.assertFalse(weak["admitted"], weak["reason"])
        direct = await self.candidate(f"<@{BOT}> orion", mentions=[BOT])
        self.assertEqual(direct["reason"], "mention")
        self.clock.advance(timedelta(seconds=30))
        self.assertEqual((await self.candidate("orion belt"))["reason"], "context_word")
