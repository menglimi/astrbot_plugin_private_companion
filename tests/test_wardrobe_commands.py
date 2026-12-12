"""Private wardrobe commands through AstrBot's adapters and the management API."""

from tests import astrbot_data_root  # noqa: F401 - isolate the SDK before import

from dataclasses import replace
from datetime import timedelta
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock

from telegram import Update
from astrbot.core.message.components import Image
from astrbot_host.functional_commands import command_instruction, parse_functional_command
from astrbot_host.wardrobe_command import receive_wardrobe_command

from companion_v2.conversation.recalls import MessageRecall
from companion_v2.identity_policy.management import PersonAuthorizationManagement
from companion_v2.identity_policy.models import AuthorizationTier
from companion_v2.identity_policy.object_access import ObjectAccessPolicy
from companion_v2.references import configuration, wardrobe
from companion_v2.references.management import ReferenceMaterialManagement
from companion_v2.relationships.private_access import DENIED_REPLY
from tests.multi_host_support import MultiFixture
from tests.test_core_reply_owner_tools import NativeOwnerCalls
from tests.test_telegram_platform import OWNER, TelegramHostFixture, telegram_bot


class WardrobeCommandSyntaxTests(unittest.TestCase):
    def test_help_lists_both_actions_and_old_commands_point_to_the_dashboard(self):
        help_text = command_instruction(parse_functional_command("陪伴 帮助", channel="private"))
        for usage in ("陪伴 衣柜新增 <名称>", "陪伴 今天换上 <名称>"):
            self.assertIn(usage, help_text)
        for text in ("陪伴 衣柜 风衣", "陪伴 今日穿搭"):
            self.assertIn("陪伴小屋", command_instruction(parse_functional_command(text, channel="private")))


class WardrobeFixture:
    async def start_wardrobe(self, target_id, role_id):
        self.app = await self.start_host()
        self.target = self.controller.settings.target(target_id)
        self.controller.authority.ensure_core_admin_tier(self.target)
        self.context = self.controller.authority.context(target_id, role_id)
        self.manager = ReferenceMaterialManagement(self.app)
        self.configure(wardrobe, enabled=True, prompt_max_items=8)

    def configure(self, group, **values):
        owner = (wardrobe.WardrobeConfigurationOwner(self.app.runtime) if group is wardrobe
                 else self.app.reference_settings.owner)
        target, fields = group.target_for(self.context), group.configuration_fields()
        owner.write(target, fields, changes={f"{group.GROUP}.{k}": v for k, v in values.items()},
                    reset=(), expected_revision=owner.read(target, fields).revision, observed_at=self.clock.now())

    def inventory(self):
        return self.manager.inventory(self.context.actor, self.context, at=self.clock.now())

    def register(self, number, name):
        return self.manager.register_wardrobe_item(self.context.actor, self.context, at=self.clock.now(),
            operation_key=f"dashboard-outfit-{number}", name=name, tags=[])


class OneBotWardrobeTests(WardrobeFixture, MultiFixture, unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        from astrbot.core.platform.sources.aiocqhttp.aiocqhttp_message_event import AiocqhttpMessageEvent
        from astrbot.core.platform.sources.aiocqhttp.aiocqhttp_platform_adapter import AiocqhttpAdapter
        self.types = replace(self.types, event=AiocqhttpMessageEvent)
        self.controller = self.make_controller()
        await self.start_wardrobe("first", "role-a")
        self.adapter = object.__new__(AiocqhttpAdapter)
        self.adapter.bot, self.adapter.metadata = self.native.platform.client, self.native.platform.meta()

    async def event_for(self, number):
        from aiocqhttp import Event
        raw = Event(post_type="message", message_type="private", sub_type="friend", message_id=number,
            user_id=200, self_id=100, sender={"user_id": 200}, time=int(self.clock.now().timestamp()),
            message=[{"type": "text", "data": {"text": "陪伴 衣柜新增 风衣"}}])
        event = self.adapter.create_event(await self.adapter.convert_message(raw))
        event.created_at = self.clock.now().timestamp()
        return event, raw

    async def test_native_private_text_requires_the_whole_original_onebot_message(self):
        for number, expected in ((10, 0), (11, 1)):
            event, raw = await self.event_for(number)
            if number == 10:
                raw.message.insert(0, {"type": "reply", "data": {"id": "7"}})
            await receive_wardrobe_command(self.controller, event)
            self.assertEqual(self.inventory()["wardrobe_counts"]["active"], expected)

    async def test_onebot_receipt_timeout_is_unconfirmed_and_never_retried(self):
        event, _ = await self.event_for(10)
        api = self.adapter.bot._api._wsr_api
        api.error = TimeoutError("synthetic transport detail")
        outcome = await receive_wardrobe_command(self.controller, event)
        self.assertEqual(outcome.failure.code, "wardrobe_reply_delivery_unknown")
        self.assertEqual([action for action, _ in api.calls], ["send_private_msg"])
        self.assertEqual(self.inventory()["wardrobe_counts"]["active"], 1)


class WardrobeCommandTests(NativeOwnerCalls, WardrobeFixture, TelegramHostFixture, unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        await self.start_wardrobe("tg-owner", "role-tg")
        self.plugin = self.started_plugin()
        self.platform.send_by_session = AsyncMock()

    async def event_for(self, number, text, **fields):
        message = {"message_id": number, "date": int(self.clock.now().timestamp()), "text": text,
                   "chat": {"id": OWNER, "type": "private"},
                   "from": {"id": OWNER, "first_name": "Synthetic", "is_bot": False}, **fields}
        update = Update.de_json({"update_id": number, "message": message}, self.platform.client)
        converted = await self.platform.convert_message(update, SimpleNamespace(bot=self.platform.client))
        event = self.platform.create_event(converted)
        event.created_at = self.clock.now().timestamp()
        event.set_extra("activated_handlers", [])
        return event

    async def command(self, number, text):
        self.platform.send_by_session.reset_mock()
        event = await self.event_for(number, text)
        await self.plugin.receive_companion_message(event)
        self.assertTrue(event.call_llm)
        self.platform.send_by_session.assert_awaited_once()
        session, chain = self.platform.send_by_session.await_args.args
        self.assertEqual(str(session), f"tg-main:FriendMessage:{OWNER}")
        return chain.chain[0].text

    async def test_telegram_model_and_command_share_a_ninth_item_beyond_the_prompt_limit(self):
        self.configure(wardrobe, prompt_enabled=True)
        self.configure(configuration, enabled=True, daily_outfit_enabled=True)
        for index in range(8):
            self.register(index, f"旧衣物{index}")
        self.clock.advance(timedelta(seconds=1))
        event = await self.event_for(20, "把新买的居家服收进衣柜")
        _, request = await self.bind(event)
        added = await self.call(event, request, "wardrobe.manage", {"action": "add", "name": "居家服"})
        self.assertEqual(added["effect"], "committed", added)
        item_id = added["payload"]["item_id"]
        self.assertIn("居家服", await self.command(21, "陪伴 今天换上 居家服"))
        self.assertEqual(self.inventory()["daily_outfit"]["item_id"], item_id)

        event = await self.event_for(22, "把刚才的居家服从衣柜移除")
        _, request = await self.bind(event)
        page = await self.call(event, request, "wardrobe.manage", {"action": "list", "offset": 8})
        self.assertEqual(page["payload"]["items"][0]["item_id"], item_id)
        removed = await self.call(event, request, "wardrobe.manage", {"action": "remove", "item_id": item_id})
        self.assertEqual(removed["effect"], "committed", removed)
        inventory = self.inventory()
        self.assertEqual(inventory["wardrobe_counts"]["active"], 8)
        self.assertIsNone(inventory["daily_outfit"])

    async def test_telegram_receipt_timeout_and_refusal_have_distinct_ledger_reasons(self):
        self.platform.send_by_session.side_effect = [TimeoutError("synthetic transport detail"), False]
        for number, name in ((10, "风衣"), (11, "衬衫")):
            await self.command(number, "陪伴 衣柜新增 " + name)
        rows = self.app.runtime.read_all("SELECT reason_code FROM inbound_no_replies ORDER BY rowid", ())
        self.assertEqual([row["reason_code"] for row in rows],
                         ["wardrobe_reply_delivery_unknown", "wardrobe_reply_not_sent"])
        self.assertEqual(self.inventory()["wardrobe_counts"]["active"], 2)

    async def test_ninth_text_item_appears_in_dashboard_with_references_off(self):
        for index in range(8):
            self.register(index, f"旧衣物{index}")
        receipt = await self.command(9, "陪伴 衣柜新增 蓝色风衣")
        self.assertIn("已入柜", receipt)
        self.assertIn("提示词", receipt)
        inventory = self.inventory()
        self.assertEqual(inventory["wardrobe_counts"]["active"], 9)
        added, = [item for item in inventory["wardrobe"] if item["name"] == "蓝色风衣"]
        self.assertIsNone(added["asset_id"])
        self.assertFalse(added["tags"])
        self.assertIsNone(inventory["daily_outfit"])
        self.assertFalse(inventory["settings"]["references"]["enabled"])

    async def test_today_selects_a_dashboard_item_beyond_the_prompt_limit(self):
        self.configure(wardrobe, prompt_enabled=True)
        self.configure(configuration, enabled=True, daily_outfit_enabled=True)
        for index in range(8):
            self.register(index, f"旧衣物{index}")
        self.clock.advance(timedelta(seconds=1))
        jacket = self.register(9, "深蓝 风衣")
        receipt = await self.command(10, "/私聊陪伴 今天换上 深蓝 风衣")
        selected = self.inventory()["daily_outfit"]
        self.assertEqual(selected["item_id"], jacket["item_id"])
        self.assertIn(selected["local_date"], receipt)
        self.assertIn("深蓝 风衣", receipt)
        self.assertNotIn("提示词未开启", receipt)
        self.clock.advance(timedelta(days=1))
        self.assertIsNone(self.inventory()["daily_outfit"])

    async def test_selection_explains_disabled_settings_and_requires_a_unique_active_name(self):
        first = self.register(1, "风衣")
        second = self.register(2, "风衣")
        self.assertIn("参考图", await self.command(1, "陪伴 今天换上 风衣"))
        self.configure(configuration, enabled=True)
        self.assertIn("每日穿搭", await self.command(2, "陪伴 今天换上 风衣"))
        self.configure(configuration, daily_outfit_enabled=True)
        self.assertIn("同名", await self.command(3, "陪伴 今天换上 风衣"))
        self.assertIn("未找到", await self.command(4, "陪伴 今天换上 风"))
        self.assertIsNone(self.inventory()["daily_outfit"])
        self.manager.withdraw_wardrobe_item(self.context.actor, self.context, first["item_id"], at=self.clock.now())
        self.assertIn("提示词未开启", await self.command(5, "陪伴 今天换上 风衣"))
        self.assertEqual(self.inventory()["daily_outfit"]["item_id"], second["item_id"])

    async def test_add_checks_the_wardrobe_name_and_capacity_without_overwriting(self):
        self.configure(wardrobe, enabled=False)
        self.assertIn("开启", await self.command(1, "陪伴 衣柜新增 风衣"))
        self.assertFalse(self.inventory()["settings"]["wardrobe"]["enabled"])
        self.configure(wardrobe, enabled=True)
        for number, text in enumerate(("陪伴 衣柜新增", "陪伴 今天换上   ", "陪伴 衣柜新增 风\n衣",
                                      "陪伴 衣柜新增 蓝\x00色", "陪伴 衣柜新增 " + "蓝" * 121), 2):
            with self.subTest(text=text):
                self.assertIn("名称", await self.command(number, text))
        self.assertIn("已入柜", await self.command(7, "主动陪伴 衣柜新增 " + "蓝" * 120))
        self.assertIn("已有", await self.command(8, "陪伴 衣柜新增 " + "蓝" * 120))
        for i in range(23):
            self.register(i, f"旧衣物{i}")
        self.assertIn("24", await self.command(9, "陪伴 衣柜新增 风衣"))
        self.assertEqual(self.inventory()["wardrobe_counts"]["active"], 24)

    async def test_management_uses_the_current_sender_even_after_a_downgrade(self):
        policy = ObjectAccessPolicy(self.app.runtime)
        self.configure(configuration, enabled=True, daily_outfit_enabled=True)
        self.register(1, "风衣")
        shirt = self.register(2, "衬衫")
        await self.command(5, "陪伴 今天换上 衬衫")
        for number, tier in ((2, AuthorizationTier.STANDARD), (6, AuthorizationTier.IMPORTANT)):
            policy.set_tier(self.context.actor.subject, tier, expected_revision=policy.revision,
                            observed_at=self.clock.now())
            with self.subTest(tier=tier):
                self.assertIn("核心管理员", await self.command(number, "陪伴 衣柜新增 外套"))
                self.assertIn("核心管理员", await self.command(number + 1, "陪伴 今天换上 风衣"))
        policy.set_tier(self.context.actor.subject, AuthorizationTier.CORE, expected_revision=policy.revision,
                        observed_at=self.clock.now())
        inventory = self.inventory()
        self.assertEqual(inventory["wardrobe_counts"]["active"], 2)
        self.assertEqual(inventory["daily_outfit"]["item_id"], shirt["item_id"])

    async def test_revoked_dialogue_keeps_the_normal_refusal_and_cooldown_even_for_core(self):
        actor = self.context.actor
        person = dict(target=self.target, subject_id=actor.subject.subject_id, subject=actor.subject,
                      scope=self.context.scope)
        permissions = PersonAuthorizationManagement(self.app.runtime, participants=(person,))
        permissions.configure(actor, dict(operation_key="disable-dialogue", subject_id=actor.subject.subject_id,
            capability="conversation.reply", enabled=False, expected_revision=self.controller.authority.identities.revision),
            observed_at=self.clock.now()).unwrap()
        for number in (1, 2):
            event = await self.event_for(number, "陪伴 衣柜新增 风衣")
            await self.plugin.receive_companion_message(event)
            self.assertTrue(event.call_llm)
        self.assertFalse(self.inventory()["wardrobe"])
        self.platform.send_by_session.assert_awaited_once()
        self.assertEqual(self.platform.send_by_session.await_args.args[1].chain[0].text, DENIED_REPLY)

    async def test_only_a_direct_original_plain_command_can_write(self):
        for text in ("今天换上 风衣", "把风衣加入衣柜", "提到陪伴 衣柜新增 风衣", "陪伴 衣柜 风衣", "陪伴 今日穿搭"):
            self.assertIsNone(await receive_wardrobe_command(self.controller, await self.event_for(1, text)))
        text = "陪伴 衣柜新增 风衣"
        original = (await self.event_for(1, "原文")).message_obj.raw_message.message.to_dict()
        origin = {"type": "hidden_user", "sender_user_name": "Other", "date": original["date"]}
        bot = {"id": 42, "first_name": "Other", "is_bot": True}
        for index, fields in enumerate((
            {"chat": {"id": -400, "type": "group"}}, {"forward_origin": origin},
            {"reply_to_message": original}, {"external_reply": {"origin": origin}},
            {"quote": {"text": "风衣", "position": 0}}, {"entities": [{"type": "blockquote", "offset": 0, "length": 2}]},
            {"via_bot": bot}, {"sender_business_bot": bot}, {"edit_date": original["date"]},
            {"from": {**bot, "id": OWNER}}, {"is_automatic_forward": True},
        ), 2):
            with self.subTest(source=next(iter(fields))):
                event = await self.event_for(index, text, **fields)
                await receive_wardrobe_command(self.controller, event)
                self.assertFalse(self.inventory()["wardrobe"])
        mixed = await self.event_for(20, text)
        mixed.message_obj.message.append(Image(file="synthetic"))
        transformed = await self.event_for(21, text)
        transformed.message_obj.raw_message = (await self.event_for(21, "原文")).message_obj.raw_message
        replaced = await self.event_for(22, text)
        replaced.message_str = "已被第三方中间件替换"
        stale = await self.event_for(23, text)
        stale.client = telegram_bot()
        incomplete = await self.event_for(24, text)
        raw = incomplete.message_obj.raw_message.message
        incomplete.message_obj.raw_message = SimpleNamespace(message=SimpleNamespace(
            message_id=24, chat=raw.chat, from_user=raw.from_user, text=text, date=raw.date))
        for event in (mixed, transformed, replaced, stale, incomplete):
            result = await receive_wardrobe_command(self.controller, event)
            self.assertIsNotNone(result.failure)
        self.assertFalse(self.inventory()["wardrobe"])

    async def test_recheck_the_message_and_binding_after_native_persona_lookup(self):
        text = "陪伴 衣柜新增 风衣"
        current = self.native.conversation_manager.get_curr_conversation_id
        settings = self.controller.settings
        self.app.platform_recall(MessageRecall.from_scope(self.context.scope, "1", str(OWNER))).unwrap()
        await receive_wardrobe_command(self.controller, await self.event_for(1, text))
        for number, reason in enumerate(("text", "target", "binding"), 2):
            event = await self.event_for(number, text)
            other = await self.event_for(number, "普通聊天")

            async def changed(umo):
                if reason == "text":
                    event.message_obj.raw_message = other.message_obj.raw_message
                elif reason == "target":
                    self.controller.settings = replace(settings, targets=())
                else:
                    identities = self.controller.authority.identities
                    identities.revoke_binding(self.context.actor.binding_id, revoked_at=self.clock.now(),
                                              expected_revision=identities.revision)
                return await current(umo)

            self.native.conversation_manager.get_curr_conversation_id = changed
            with self.subTest(reason=reason):
                result = await receive_wardrobe_command(self.controller, event, target=self.target)
                self.controller.settings = settings
                self.assertIsNotNone(result.failure)
                if reason != "binding":
                    self.assertFalse(self.inventory()["wardrobe"])
        self.platform.send_by_session.assert_not_awaited()

    async def test_redelivery_after_restart_cannot_restore_a_choice_or_withdrawn_item(self):
        self.configure(configuration, enabled=True, daily_outfit_enabled=True)
        self.assertIn("未找到", await self.command(9, "陪伴 今天换上 风衣"))
        await self.command(10, "陪伴 衣柜新增 风衣")
        jacket, = self.inventory()["wardrobe"]
        shirt = self.register(11, "衬衫")
        await self.command(12, "陪伴 今天换上 风衣")
        self.clock.advance(timedelta(minutes=10))
        self.manager.select_daily_outfit(self.context.actor, self.context, shirt["item_id"], at=self.clock.now())
        await self.controller.terminate()
        self.controller = self.make_controller(self.controller.config)
        self.app = await self.start_host()
        self.context = self.controller.authority.context("tg-owner", "role-tg")
        self.manager = ReferenceMaterialManagement(self.app)
        self.plugin = self.started_plugin()
        for number in (12, 9):
            with self.subTest(number=number):
                await self.command(number, "陪伴 今天换上 风衣")
                self.assertEqual(self.inventory()["daily_outfit"]["item_id"], shirt["item_id"])
        self.manager.withdraw_wardrobe_item(self.context.actor, self.context, jacket["item_id"], at=self.clock.now())
        self.assertNotIn("已入柜", await self.command(10, "陪伴 衣柜新增 风衣"))
        self.plugin = self.started_plugin()
        await self.command(12, "陪伴 衣柜新增 外套")
        self.assertEqual(self.inventory()["wardrobe_counts"]["active"], 1)

    async def test_two_queued_choices_follow_send_time_even_when_processed_later(self):
        self.configure(configuration, enabled=True, daily_outfit_enabled=True)
        coat = self.register(1, "风衣")
        shirt = self.register(2, "衬衫")
        first = await self.event_for(19, "陪伴 今天换上 风衣")
        self.clock.advance(timedelta(seconds=1))
        second = await self.event_for(20, "陪伴 今天换上 衬衫")
        self.clock.advance(timedelta(seconds=10))
        for event, item in ((first, coat), (second, shirt)):
            event.created_at = self.clock.now().timestamp()
            await self.plugin.receive_companion_message(event)
            self.assertEqual(self.inventory()["daily_outfit"]["item_id"], item["item_id"])

    async def test_delayed_first_delivery_cannot_overwrite_a_newer_choice(self):
        self.configure(configuration, enabled=True, daily_outfit_enabled=True)
        self.register(1, "风衣")
        shirt = self.register(2, "衬衫")
        older = await self.event_for(19, "陪伴 今天换上 风衣")
        await self.command(20, "陪伴 今天换上 衬衫")
        with self.subTest(newer="telegram"):
            await self.plugin.receive_companion_message(older)
            self.assertEqual(self.inventory()["daily_outfit"]["item_id"], shirt["item_id"])
        for number, delay in ((21, timedelta(milliseconds=200)), (22, timedelta(minutes=3))):
            delayed = await self.event_for(number, "陪伴 今天换上 风衣")
            self.clock.advance(delay)
            self.manager.select_daily_outfit(self.context.actor, self.context, shirt["item_id"], at=self.clock.now())
            with self.subTest(newer="dashboard", delay=delay):
                await self.plugin.receive_companion_message(delayed)
                self.assertEqual(self.inventory()["daily_outfit"]["item_id"], shirt["item_id"])
        yesterday = await self.event_for(23, "陪伴 今天换上 风衣")
        self.clock.advance(timedelta(days=1))
        await self.plugin.receive_companion_message(yesterday)
        self.assertIsNone(self.inventory()["daily_outfit"])
