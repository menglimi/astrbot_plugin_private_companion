"""按需戳一戳：一次明确的平台动作，不建回复批次，也不猜同名。"""

from types import SimpleNamespace as NS
import unittest

from astrbot_host.core_reply import prepare_core_reply_event
from astrbot_host.core_reply_tools import inject_core_reply_tools
from companion_v2.execution.models import require
from tests.group_host_support import GroupFixture
from tests.multi_host_support import MultiFixture
from tests.test_core_reply_owner_tools import NativeOwnerCalls


class PokePlatform:
    def __init__(self):
        self.calls = []
        self.error = None
        self.members = [
            {"user_id": 200, "nickname": "比折", "card": "比折"},
            {"user_id": 202, "nickname": "小白金", "card": "小白金"},
            {"user_id": 203, "nickname": "小白金二号", "card": "小白金二号"},
        ]

    async def call_action(self, action, **params):
        self.calls.append((action, params))
        if self.error:
            raise self.error
        if action == "get_group_member_list":
            return self.members
        return {"message_id": 1}


class CoreReplyGroupPokeTests(NativeOwnerCalls, GroupFixture, unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.poke_platform = PokePlatform()
        self.app = await self.start_host()

    def event_with_platform(self, **kwargs):
        event = self.group_event(**kwargs)
        event.message_obj.message.insert(0, NS(type="At", qq="100"))
        event.bot.call_action = self.poke_platform.call_action
        return event

    async def bind_group(self, event):
        candidate = (await self.controller.group_reply_candidate(event)).unwrap()
        prepared = require(await self.controller.prepare_core_reply(event, group_admission=candidate))
        prepare_core_reply_event(event, prepared,
            authorize=lambda value: self.controller.authorize_core_reply(event, value))
        request = NS(func_tool=None, system_prompt="原人格")
        inject_core_reply_tools(event, request, application=self.app)
        return prepared, request

    async def test_group_poke_resolves_card_and_calls_the_platform_once(self):
        event = self.event_with_platform(text="去摸摸小白金")
        _, request = await self.bind_group(event)
        result = await self.call(event, request, "interaction.poke", {"target": "小白金"})
        self.assertEqual(result["state"], "succeeded", result)
        self.assertEqual(self.poke_platform.calls[0], ("get_group_member_list", {"group_id": 300}))
        self.assertEqual(self.poke_platform.calls[1], ("group_poke", {"user_id": 202, "group_id": 300}))
        again = await self.call(event, request, "interaction.poke", {"target": "小白金"})
        self.assertEqual((again["state"], again["code"]), ("failed", "interaction_poke_repeated"), again)
        self.assertEqual([action for action, _ in self.poke_platform.calls].count("group_poke"), 1,
                         "重复调用不应再戳一次")

    async def test_ambiguous_name_requires_a_qq_instead_of_guessing(self):
        self.poke_platform.members.append({"user_id": 204, "nickname": "小白金", "card": "小白金"})
        event = self.event_with_platform(text="去摸摸小白金")
        _, request = await self.bind_group(event)
        result = await self.call(event, request, "interaction.poke", {"target": "小白金"})
        self.assertEqual((result["state"], result["code"]), ("failed", "interaction_target_ambiguous"), result)
        self.assertEqual([action for action, _ in self.poke_platform.calls], ["get_group_member_list"])

    async def test_unknown_member_is_not_poked_and_unknown_result_is_not_retried(self):
        event = self.event_with_platform(text="去摸摸不存在的人")
        _, request = await self.bind_group(event)
        missing = await self.call(event, request, "interaction.poke", {"target": "不存在的人"})
        self.assertEqual(missing["code"], "interaction_target_not_found", missing)
        self.poke_platform.error = RuntimeError("socket closed")
        failed = await self.call(event, request, "interaction.poke", {"target": "202"})
        self.assertEqual(failed["code"], "interaction_poke_unknown", failed)
        self.poke_platform.error = None
        retried = await self.call(event, request, "interaction.poke", {"target": "202"})
        self.assertEqual((retried["state"], retried["code"]),
                         ("failed", "interaction_poke_unconfirmed"), retried)
        self.assertEqual([action for action, _ in self.poke_platform.calls],
                         ["get_group_member_list", "group_poke"])

    async def test_multitarget_slot_disambiguates_colliding_nicknames_and_roster_failure(self):
        from astrbot_host.core_reply_followup_guard import GROUP_MULTITARGET_EXTRA

        # 1. Nickname collision in group roster disambiguated via active multitarget slot sender_id.
        self.poke_platform.members.append({"user_id": 204, "nickname": "小白金", "card": "小白金"})
        event = self.event_with_platform(text="戳一下小白金")
        slots = (
            {"slot": "1", "sender_id": "200", "display_name": "比折", "quote_msg_id": "m1", "recalled": False},
            {"slot": "2", "sender_id": "202", "display_name": "小白金", "quote_msg_id": "m2", "recalled": False},
        )
        event.set_extra(GROUP_MULTITARGET_EXTRA, {"slots": slots, "slot_map": {s["slot"]: s for s in slots}, "speaker_count": 2})
        _, request = await self.bind_group(event)
        res = await self.call(event, request, "interaction.poke", {"target": "小白金"})
        self.assertEqual(res["state"], "succeeded", res)
        self.assertEqual(res["payload"]["target"], "202")
        self.assertIn(("group_poke", {"user_id": 202, "group_id": 300}), self.poke_platform.calls)

        # 2. Group roster failure falls back cleanly to active non-recalled multitarget slot sender_id.
        from astrbot_host.group_roster import group_roster_service
        group_roster_service(self.app).clear()

        async def failing_roster(action, **params):
            self.poke_platform.calls.append((action, params))
            if action == "get_group_member_list":
                raise RuntimeError("roster unavailable")
            return {"message_id": 2}

        event2 = self.event_with_platform(text="戳一下小白金二号")
        event2.bot.call_action = failing_roster
        slots2 = [
            {"slot": "1", "sender_id": "200", "display_name": "比折", "quote_msg_id": "m3", "recalled": False},
            {"slot": "2", "sender_id": "203", "display_name": "小白金二号", "quote_msg_id": "m4", "recalled": False},
        ]
        event2.set_extra(GROUP_MULTITARGET_EXTRA, {"slots": tuple(slots2), "slot_map": {s["slot"]: s for s in slots2}, "speaker_count": 2})
        _, request2 = await self.bind_group(event2)
        res2 = await self.call(event2, request2, "interaction.poke", {"target": "小白金二号"})
        self.assertEqual(res2["state"], "succeeded", res2)
        self.assertEqual(res2["payload"]["target"], "203")
        self.assertIn(("group_poke", {"user_id": 203, "group_id": 300}), self.poke_platform.calls)

        # 3. Recalled multitarget slot is never used as poke fallback.
        slots2[1]["recalled"] = True
        event3 = self.event_with_platform(text="再戳")
        event3.bot.call_action = failing_roster
        event3.set_extra(GROUP_MULTITARGET_EXTRA, {"slots": tuple(slots2), "slot_map": {s["slot"]: s for s in slots2}, "speaker_count": 2})
        _, request3 = await self.bind_group(event3)
        res3 = await self.call(event3, request3, "interaction.poke", {"target": "小白金二号"})
        self.assertEqual((res3["state"], res3["code"]), ("failed", "interaction_member_unavailable"), res3)


class CoreReplyPrivatePokeTests(NativeOwnerCalls, MultiFixture, unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.poke_platform = PokePlatform()
        self.app = await self.start_host()

    async def test_private_poke_uses_the_current_peer(self):
        event = self.event(identifier="poke-private")
        event.bot.call_action = self.poke_platform.call_action
        _, request = await self.bind(event)
        result = await self.call(event, request, "interaction.poke", {})
        self.assertEqual(result["state"], "succeeded", result)
        self.assertEqual(self.poke_platform.calls[0][0], "friend_poke")
        self.assertEqual(self.poke_platform.calls[0][1], {"user_id": 200})


if __name__ == "__main__":
    unittest.main()
