"""Tests for turn_id native history grouping and cumulative segment deduplication."""

import asyncio
from datetime import timedelta
import json
import unittest

from companion_v2.conversation.private_reply_context import capture_private_reply_context
from companion_v2.conversation.turn_dedup import collapse_turn_assistant_items, is_subsumed_by
from companion_v2.identity_policy.models import AuthorizationTier
from companion_v2.proactive.prompts import history_round_groups
from tests.multi_host_support import MultiFixture


class TurnDedupUnitTests(unittest.TestCase):
    def test_cumulative_newline_snapshots_fold_to_final_superset(self):
        bubbles = [
            "先喝一口热粥。",
            "先喝一口热粥。\n再把衣服晾出去。",
            "先喝一口热粥。\n再把衣服晾出去。\n等会儿就回来。",
        ]
        self.assertEqual(
            collapse_turn_assistant_items(bubbles, text_of=lambda x: x),
            ["先喝一口热粥。\n再把衣服晾出去。\n等会儿就回来。"],
        )

    def test_individual_bubbles_plus_combined_sent_core_text_fold_cleanly(self):
        bubbles = [
            "第一段回复。",
            "第二段回复。",
            "第一段回复。\n第二段回复。",
        ]
        self.assertEqual(
            collapse_turn_assistant_items(bubbles, text_of=lambda x: x),
            ["第一段回复。\n第二段回复。"],
        )

    def test_out_of_order_subset_callback_still_drops_in_favor_of_superset(self):
        bubbles = [
            "第一段回复。\n第二段回复。",
            "第一段回复。",
            "第二段回复。",
        ]
        self.assertEqual(
            collapse_turn_assistant_items(bubbles, text_of=lambda x: x),
            ["第一段回复。\n第二段回复。"],
        )

    def test_inline_streaming_prefix_subsumption_requires_min_chars(self):
        self.assertFalse(is_subsumed_by("好", "好呀，我们走吧"))
        self.assertTrue(is_subsumed_by("好", "好\n我们走吧"))
        self.assertTrue(is_subsumed_by("我准备马上下楼喝粥了", "我准备马上下楼喝粥了，你吃了吗"))

    def test_distinct_segments_and_short_repeats_stay_intact(self):
        distinct = [f"气泡{i}" for i in range(5)]
        self.assertEqual(collapse_turn_assistant_items(distinct, text_of=lambda x: x), distinct)
        short_repeats = ["哼", "哼 "]
        self.assertEqual(collapse_turn_assistant_items(short_repeats, text_of=lambda x: x), short_repeats)

    def test_substantial_whitespace_duplicate_retains_earlier_clean_text(self):
        first = "我刚刚把桌上的书整理好了，顺便泡了一杯热茶放在旁边等你回来。"
        second = " " + first + " "
        self.assertEqual(
            collapse_turn_assistant_items([first, second, "外面又下雨了。"], text_of=lambda x: x),
            [first, "外面又下雨了。"],
        )


class NativeTurnHistoryGroupingTests(MultiFixture, unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.app = await self.start_host()
        self.observer = self.controller.session.core_reply_observations

    async def flush(self):
        while pending := self.observer._pending - self.observer._intervention_tasks:
            await asyncio.gather(*tuple(pending))

    async def prepare(self, text: str, identifier: str):
        prepared = (await self.controller.prepare_core_reply(
            self.event(text=text, identifier=identifier)
        )).unwrap()
        await self.flush()
        context, identity = prepared["context"], self.controller.session.authority.identities
        if not identity.authorize(
            context.actor, scope=context.scope, capability="proactive.contact", observed_at=self.clock.now()
        ).is_success:
            identity.issue_grant(
                grant_id="turn-dedup-proactive-" + context.key,
                subject=context.actor.subject,
                scope=context.scope,
                capability="proactive.contact",
                tier=AuthorizationTier.STANDARD,
                valid_from=self.clock.now(),
                expected_revision=identity.revision,
            )
        return prepared

    async def sent(self, prepared, text: str):
        await self.observer.output(prepared, text, state="send_returned")
        await self.flush()

    async def test_native_turn_shares_one_history_round_and_folds_cumulative_snapshots(self):
        turn = await self.prepare("早饭吃了吗", "native-turn-1")
        context = turn["context"]
        self.clock.advance(timedelta(seconds=2))
        await self.sent(turn, "准备下楼喝粥啦。")
        self.clock.advance(timedelta(seconds=2))
        await self.sent(turn, "顺便看看外面天晴了没。")
        self.clock.advance(timedelta(seconds=2))
        await self.sent(turn, "准备下楼喝粥啦。\n顺便看看外面天晴了没。")

        now = self.clock.now()
        conv_history = self.app.proactive.history.conversation
        snapshot = conv_history.capture(context, now, limit=8)
        items = conv_history.read(snapshot, context, now, round_metadata=True)

        self.assertEqual(
            [(item["role"], item["text"]) for item in items],
            [("user", "早饭吃了吗"), ("assistant", "准备下楼喝粥啦。\n顺便看看外面天晴了没。")],
        )
        expected_round = "native-turn:" + turn["turn_id"]
        self.assertEqual([item["_history_round"] for item in items], [expected_round, expected_round])
        groups = history_round_groups(items)
        self.assertEqual(len(groups), 1)
        self.assertEqual(len(groups[0]["item"]["messages"]), 2)

        # Immutable sources remain untouched (all 3 assistant send_returned callbacks preserved).
        obs_count = self.app.runtime.read_one(
            "SELECT COUNT(*) AS n FROM conversation_native_observations WHERE turn_id = ? AND kind = 'assistant'",
            (turn["turn_id"],),
        )["n"]
        self.assertEqual(obs_count, 3)

    async def test_segmented_native_turns_do_not_evict_early_user_turns_within_round_limit(self):
        first_context = None
        for idx in range(8):
            turn = await self.prepare(f"第{idx}轮用户发言", f"budget-turn-{idx}")
            first_context = turn["context"]
            self.clock.advance(timedelta(seconds=1))
            await self.sent(turn, f"第{idx}轮第一段")
            self.clock.advance(timedelta(seconds=1))
            await self.sent(turn, f"第{idx}轮第二段")
            self.clock.advance(timedelta(seconds=1))
            await self.sent(turn, f"第{idx}轮第一段\n第{idx}轮第二段")
            self.clock.advance(timedelta(seconds=2))

        now = self.clock.now()
        conv_history = self.app.proactive.history.conversation
        snapshot = conv_history.capture(first_context, now, limit=8)
        items = conv_history.read(snapshot, first_context, now, round_metadata=True)
        groups = history_round_groups(items)

        # All 8 logical turns fit in limit=8 (instead of only ~2 turns when split per bubble).
        self.assertEqual(len(groups), 8)
        user_texts = [item["text"] for item in items if item["role"] == "user"]
        self.assertIn("第0轮用户发言", user_texts)
        self.assertIn("第7轮用户发言", user_texts)
        assistant_texts = [item["text"] for item in items if item["role"] == "assistant"]
        self.assertEqual(len(assistant_texts), 8)
        self.assertIn("第0轮第一段\n第0轮第二段", assistant_texts)

    async def test_excluding_final_cumulative_reply_does_not_leak_subsumed_partial_bubbles(self):
        turn = await self.prepare("要去晾衣服吗", "exclude-turn-1")
        context = turn["context"]
        self.clock.advance(timedelta(seconds=1))
        await self.sent(turn, "先拿盆子。")
        self.clock.advance(timedelta(seconds=1))
        await self.sent(turn, "先拿盆子。\n马上出去晾。")

        now = self.clock.now()
        last_reply = self.app.proactive.history.latest_reply(context, now, within_minutes=60)
        self.assertEqual(last_reply["text"], "先拿盆子。\n马上出去晾。")
        snapshot = self.app.proactive.history.conversation.capture(
            context,
            now,
            limit=8,
            exclude_reply_part_id=last_reply["reference"]["observation_id"],
        )
        items = self.app.proactive.history.conversation.read(snapshot, context, now)
        self.assertEqual([(item["role"], item["text"]) for item in items], [("user", "要去晾衣服吗")])

    async def test_excluding_duplicate_single_segment_last_reply_does_not_leak_earlier_copy(self):
        turn = await self.prepare("早饭好吃吗", "exclude-dup-turn-1")
        context = turn["context"]
        reply_text = "刚喝完热腾腾的白粥，顺便把桌上的碗筷都收拾干净啦。"
        self.clock.advance(timedelta(seconds=1))
        await self.sent(turn, reply_text)
        self.clock.advance(timedelta(seconds=1))
        await self.sent(turn, reply_text)

        now = self.clock.now()
        last_reply = self.app.proactive.history.latest_reply(context, now, within_minutes=60)
        self.assertEqual(last_reply["text"], reply_text)
        snapshot = self.app.proactive.history.conversation.capture(
            context,
            now,
            limit=8,
            exclude_reply_part_id=last_reply["reference"]["observation_id"],
        )
        items = self.app.proactive.history.conversation.read(snapshot, context, now)
        self.assertEqual([(item["role"], item["text"]) for item in items], [("user", "早饭好吃吗")])

    async def test_private_reply_context_folds_cumulative_sent_core_text_within_same_turn(self):
        first = await self.prepare("你刚说什么来着", "prc-cum-1")
        self.clock.advance(timedelta(seconds=1))
        await self.sent(first, "刚泡好一杯热茶。")
        self.clock.advance(timedelta(seconds=1))
        await self.sent(first, "顺便把窗户关上了。")
        self.clock.advance(timedelta(seconds=1))
        await self.sent(first, "刚泡好一杯热茶。\n顺便把窗户关上了。")
        self.clock.advance(timedelta(seconds=2))
        second = await self.prepare("好细心", "prc-cum-2")

        ctx = capture_private_reply_context(
            self.app.messages, second["context"], second["native_input"], at=self.clock.now()
        )
        assistant = [item for item in ctx["before_input"] if item["speaker"] == "assistant"]
        self.assertEqual(len(assistant), 1)
        self.assertEqual(assistant[0]["text"], "刚泡好一杯热茶。\n顺便把窗户关上了。")


if __name__ == "__main__":
    unittest.main()
