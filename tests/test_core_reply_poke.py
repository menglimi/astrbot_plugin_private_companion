"""按需戳一戳：一次明确的平台动作，不建回复批次，也不猜同名。"""

from types import SimpleNamespace as NS
import asyncio
import unittest
from unittest.mock import AsyncMock, patch

from astrbot_host.core_reply import prepare_core_reply_event
from astrbot_host.core_reply_tools import TOOL_INSTRUCTION, inject_core_reply_tools
from companion_v2.conversation.interaction_tools import POKE_SPEC
from companion_v2.conversation.pokes import PokePolicy
from companion_v2.execution.models import require
from tests.group_host_support import GroupFixture
from tests.multi_host_support import MultiFixture
from tests.test_core_reply_owner_tools import NativeOwnerCalls


class PokePlatform:
    def __init__(self):
        self.calls = []
        self.error = None
        self.fail_on_poke_step = None
        self.hang_poke = False
        self.poke_steps = 0
        self.members = [
            {"user_id": 100, "nickname": "机器人自己", "card": "机器人自己"},
            {"user_id": 200, "nickname": "比折", "card": "比折"},
            {"user_id": 202, "nickname": "小白金", "card": "小白金"},
            {"user_id": 203, "nickname": "小白金二号", "card": "小白金二号"},
        ]

    async def call_action(self, action, **params):
        self.calls.append((action, params))
        if action in ("group_poke", "friend_poke"):
            self.poke_steps += 1
            if self.hang_poke:
                await asyncio.sleep(30)
            if self.fail_on_poke_step is not None and self.poke_steps == self.fail_on_poke_step:
                raise RuntimeError("platform disconnect")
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

    async def test_group_poke_resolves_card_and_allows_turn_budget_without_single_poke_lock(self):
        event = self.event_with_platform(text="去摸摸小白金")
        _, request = await self.bind_group(event)
        with patch("astrbot_host.core_reply_tools.asyncio.sleep", new_callable=AsyncMock):
            result = await self.call(event, request, "interaction.poke", {"target": "小白金"})
            self.assertEqual(result["state"], "succeeded", result)
            self.assertEqual(result["payload"]["requested_times"], 1)
            self.assertEqual(result["payload"]["delivered_times"], 1)
            self.assertFalse(result["payload"]["capped"])
            self.assertEqual(self.poke_platform.calls[0], ("get_group_member_list", {"group_id": 300}))
            self.assertEqual(self.poke_platform.calls[1], ("group_poke", {"user_id": 202, "group_id": 300}))
            # Legacy default tool_max_times=5 allows up to 5 pokes in the same turn and caps the 6th cleanly.
            again = await self.call(event, request, "interaction.poke", {"target": "小白金", "times": 4})
            self.assertEqual(again["state"], "succeeded", again)
            self.assertEqual(again["payload"]["delivered_times"], 4)
            over = await self.call(event, request, "interaction.poke", {"target": "小白金", "times": 1})
            self.assertEqual((over["state"], over["code"]), ("failed", "interaction_poke_limit"), over)
            self.assertEqual([action for action, _ in self.poke_platform.calls].count("group_poke"), 5)
            # Setting tool_max_times=0 (unlimited) unlocks >5 pokes without clamping!
            self.controller.poke_policy = PokePolicy.parse({"enabled": True, "tool_max_times": 0, "tool_rate_limit_per_min": 0})
            event_unlim = self.event_with_platform(identifier="unlim-evt", text="狂戳十下")
            _, req_unlim = await self.bind_group(event_unlim)
            unlim = await self.call(event_unlim, req_unlim, "interaction.poke", {"target": "小白金", "times": 10})
            self.assertEqual(unlim["state"], "succeeded", unlim)
            self.assertEqual(unlim["payload"]["delivered_times"], 10)
            self.assertFalse(unlim["payload"]["capped"])

    async def test_group_poke_times_5_pacing_and_clamping_and_self_guard(self):
        event = self.event_with_platform(text="戳小白金五下")
        _, request = await self.bind_group(event)
        sleeps: list[float] = []

        async def record_sleep(delay):
            sleeps.append(delay)

        with patch("astrbot_host.core_reply_tools.asyncio.sleep", side_effect=record_sleep):
            result = await self.call(event, request, "interaction.poke", {"target": "小白金", "times": 5})
        self.assertEqual(result["state"], "succeeded", result)
        self.assertEqual(result["payload"]["requested_times"], 5)
        self.assertEqual(result["payload"]["effective_times"], 5)
        self.assertEqual(result["payload"]["delivered_times"], 5)
        self.assertFalse(result["payload"]["capped"])
        self.assertEqual([a for a, _ in self.poke_platform.calls].count("group_poke"), 5)
        self.assertEqual(len(sleeps), 4)
        for gap in sleeps:
            self.assertGreaterEqual(gap, 0.35)
            self.assertLessEqual(gap, 0.70)

        # Schema now permits times up to 30 (rejects >30), and lower policy tool_max_times=3 clamps times=5 cleanly with capped=True.
        event2 = self.event_with_platform(identifier="clamp-evt", text="戳三十一下")
        _, request2 = await self.bind_group(event2)
        invalid_high = await self.call(event2, request2, "interaction.poke", {"target": "小白金", "times": 31})
        self.assertEqual((invalid_high["state"], invalid_high["code"]), ("failed", "invalid_tool_arguments"), invalid_high)

        self.controller.poke_policy = PokePolicy.parse({"enabled": True, "tool_max_times": 3, "tool_rate_limit_per_min": 20})
        with patch("astrbot_host.core_reply_tools.asyncio.sleep", new_callable=AsyncMock):
            clamped = await self.call(event2, request2, "interaction.poke", {"target": "小白金", "times": 5})
        self.assertEqual(clamped["state"], "succeeded", clamped)
        self.assertEqual(clamped["payload"]["requested_times"], 5)
        self.assertEqual(clamped["payload"]["effective_times"], 3)
        self.assertEqual(clamped["payload"]["delivered_times"], 3)
        self.assertTrue(clamped["payload"]["capped"])
        self.controller.poke_policy = PokePolicy.parse({"enabled": True, "tool_max_times": 0, "tool_rate_limit_per_min": 0})

        # Self-poke is rejected cleanly.
        event3 = self.event_with_platform(identifier="self-evt", text="戳自己")
        _, request3 = await self.bind_group(event3)
        self_res = await self.call(event3, request3, "interaction.poke", {"target": "100", "times": 2})
        self.assertEqual((self_res["state"], self_res["code"]), ("failed", "interaction_poke_self_unsupported"), self_res)

        # Prompt contract: no once-only hard lock or artificial <=5 cap.
        self.assertNotIn("只戳一次", POKE_SPEC.description)
        self.assertNotIn("只调用一次", TOOL_INSTRUCTION)
        self.assertIn("times", POKE_SPEC.parameters_json)
        self.assertIn("times=1..30", TOOL_INSTRUCTION)

    async def test_per_minute_rate_limit_truncates_gracefully_and_midway_error_returns_partial(self):
        # Set per-minute limit to 6: first turn delivers 5, second turn requesting 4 is truncated to 1!
        self.controller.poke_policy = PokePolicy.parse({
            "enabled": True,
            "tool_max_times": 5,
            "tool_rate_limit_per_min": 6,
        })
        event1 = self.event_with_platform(identifier="rl-1", text="戳五下")
        _, req1 = await self.bind_group(event1)
        with patch("astrbot_host.core_reply_tools.asyncio.sleep", new_callable=AsyncMock):
            r1 = await self.call(event1, req1, "interaction.poke", {"target": "小白金", "times": 5})
        self.assertEqual(r1["state"], "succeeded", r1)
        self.assertEqual(r1["payload"]["delivered_times"], 5)

        event2 = self.event_with_platform(identifier="rl-2", text="再戳四下")
        _, req2 = await self.bind_group(event2)
        with patch("astrbot_host.core_reply_tools.asyncio.sleep", new_callable=AsyncMock):
            r2 = await self.call(event2, req2, "interaction.poke", {"target": "小白金", "times": 4})
        self.assertEqual(r2["state"], "succeeded", r2)
        self.assertEqual(r2["payload"]["requested_times"], 4)
        self.assertEqual(r2["payload"]["effective_times"], 1)
        self.assertEqual(r2["payload"]["delivered_times"], 1)
        self.assertTrue(r2["payload"]["capped"])
        self.assertTrue(r2["payload"]["rate_limited"])

        # Next call in same minute is fully rate-limited.
        event3 = self.event_with_platform(identifier="rl-3", text="再戳")
        _, req3 = await self.bind_group(event3)
        r3 = await self.call(event3, req3, "interaction.poke", {"target": "小白金", "times": 2})
        self.assertEqual((r3["state"], r3["code"]), ("failed", "interaction_poke_rate_limited"), r3)

        # Midway failure returns honest partial receipt and marks target unconfirmed against blind retry.
        self.controller.poke_policy = PokePolicy.parse({
            "enabled": True,
            "tool_max_times": 5,
            "tool_rate_limit_per_min": 30,
        })
        self.poke_platform.poke_steps = 0
        self.poke_platform.fail_on_poke_step = 3
        event4 = self.event_with_platform(identifier="partial-1", text="戳五下")
        _, req4 = await self.bind_group(event4)
        with patch("astrbot_host.core_reply_tools.asyncio.sleep", new_callable=AsyncMock):
            partial = await self.call(event4, req4, "interaction.poke", {"target": "小白金", "times": 5})
        self.assertEqual(partial["state"], "partial", partial)
        self.assertEqual(partial["payload"]["requested_times"], 5)
        self.assertEqual(partial["payload"]["delivered_times"], 2)
        self.assertEqual(partial["payload"]["remaining_unconfirmed"], 3)
        self.poke_platform.fail_on_poke_step = None
        retry = await self.call(event4, req4, "interaction.poke", {"target": "小白金", "times": 1})
        self.assertEqual((retry["state"], retry["code"]), ("failed", "interaction_poke_unconfirmed"), retry)

        # Single-step wait_for timeout triggers interaction_poke_unknown without hanging.
        self.poke_platform.hang_poke = True
        event5 = self.event_with_platform(identifier="timeout-1", text="戳一下")
        _, req5 = await self.bind_group(event5)
        real_wait_for = asyncio.wait_for

        async def fast_poke_timeout(coro, timeout=None, *args, **kwargs):
            if timeout == 10.0:
                coro.close()
                raise asyncio.TimeoutError()
            return await real_wait_for(coro, timeout=timeout, *args, **kwargs)

        with patch("astrbot_host.core_reply_tools.asyncio.wait_for", side_effect=fast_poke_timeout):
            timed = await self.call(event5, req5, "interaction.poke", {"target": "小白金", "times": 1})
        self.assertEqual((timed["state"], timed["code"]), ("failed", "interaction_poke_unknown"), timed)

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
