"""The pre-model private closing guard silences only a redundant closing."""

import asyncio
from datetime import timedelta
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch

from astrbot_host.core_reply import CORE_REPLY_CONTEXT_EXTRA
from astrbot_host.core_reply_closing import record_assistant_closing
from astrbot_host.private_reply_decision import HEAD, PrivateReplyDecision
from astrbot_host.turn_intent_router import TURN_INTENT_BUNDLE_EXTRA
from companion_v2.conversation.reply_settings import ReplyConfigurationOwner, configuration_fields, target_for
from companion_v2.decision.turn_intent_bundle import TurnIntentBundle
from companion_v2.model_gateway.core_observations import observations_for_role
from tests.multi_host_support import MultiFixture
from tests.test_main_no_reply import ENTRY


class PrivateClosingHostTests(MultiFixture, unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.app = await self.start_host()
        self.plugin = ENTRY.PrivateCompanionV2StagingPlugin.__new__(ENTRY.PrivateCompanionV2StagingPlugin)
        self.plugin.staging = self.controller
        self.observer = self.controller.session.core_reply_observations

    async def flush(self):
        while self.observer._pending:
            await asyncio.gather(*tuple(self.observer._pending), return_exceptions=False)

    async def role_replies(self, text, *, user_text="我先睡了", identifier="closing-first", closing_tag=False):
        event = self.event(identifier=identifier, text=user_text)
        prepared = (await self.controller.prepare_core_reply(event)).unwrap()
        await self.flush()
        await self.observer.output(prepared, text, state="send_returned")
        await self.flush()
        if closing_tag:
            record_assistant_closing(
                self.app.runtime,
                prepared["context"],
                reply_text=text,
                at=self.clock.now(),
                explicit_closing=True,
            )
        return prepared

    async def intake(self, text, *, identifier="closing-current", closing_intent=None):
        event = self.event(identifier=identifier, text=text)
        if closing_intent is not None:
            event.set_extra(
                TURN_INTENT_BUNDLE_EXTRA,
                TurnIntentBundle(
                    source="laya_bundle",
                    scope_kind="private",
                    evaluated_heads=("private_closing_intent",),
                    private_closing_intent=closing_intent,
                ),
            )
        await self.plugin.receive_companion_message(event)
        await self.flush()
        return event

    @staticmethod
    def prepared(event):
        return event.get_extra(CORE_REPLY_CONTEXT_EXTRA)["prepared"]

    def assert_ledger(self, reason_code):
        row = self.app.runtime.read_one(
            "SELECT * FROM inbound_no_replies WHERE reason_code = ?", (reason_code,))
        self.assertIsNotNone(row)
        self.assertEqual(row["channel"], "private")
        return row

    def configure_reply_decision(self, context, *, enabled=True, closing_enabled=False,
                                 debounce_enabled=False, debounce_ms=None):
        common = self.controller.settings.common
        fields = configuration_fields(common.segmentation, common.streaming, common.policy.part_gap_seconds)
        owner, target = ReplyConfigurationOwner(self.app.runtime), target_for(context)
        settings = dict(private_debounce_enabled=debounce_enabled, private_reply_decision_enabled=enabled,
                        private_reply_decision_wait_seconds=1, private_closing_guard_enabled=closing_enabled)
        if debounce_ms is not None:
            min_ms, max_ms, total_ms = debounce_ms
            settings.update(
                private_debounce_preset="custom",
                private_debounce_min_ms=min_ms,
                private_debounce_max_ms=max_ms,
                private_debounce_total_ms=total_ms,
            )
        owner.write(target, fields,
                    changes={"conversation.presentation." + name: value for name, value in settings.items()},
                    reset=(), expected_revision=owner.read(target, fields).revision,
                    observed_at=self.clock.now())

    def laya_reply_decision(self, action, *, confidence=0.95):
        classify = AsyncMock(return_value={"status": "ok", "answers": {
            HEAD: {"choice": action, "answer_confidence": confidence},
        }})
        async def classify_questions(*args, **kwargs):
            if kwargs.get("logical_source") == "private_reply_decision":
                return await classify(*args, **kwargs)
            return {"status": "skipped"}
        self.app.laya_decision_resolver = lambda _context: SimpleNamespace(classify_questions=classify_questions)
        return classify

    async def test_opt_in_silence_and_streak_limit_at_real_intake(self):
        prior = await self.role_replies("今天的事情都安排好了。", user_text="今天辛苦啦")
        self.configure_reply_decision(prior["context"], enabled=False)
        classify = self.laya_reply_decision("silent")
        baseline = await self.intake("嗯", identifier="undecided")
        self.assertTrue(baseline.is_at_or_wake_command)
        classify.assert_not_called()

        self.configure_reply_decision(prior["context"])
        for index in range(2):
            event = await self.intake("嗯", identifier="ack-" + str(index))
            self.assertTrue(event.call_llm)
            self.assertFalse(getattr(event, "is_at_or_wake_command", False))
        self.assert_ledger("private_reply_decision_silent")
        event = await self.intake("嗯", identifier="ack-after-two")
        self.assertTrue(event.is_at_or_wake_command)
        self.plugin._finish_private_followup_event(event)
        request = await self.intake("明天几点出门？", identifier="explicit-request")
        self.assertTrue(request.is_at_or_wake_command)
        self.assertEqual(classify.await_count, 3)
        report = self.event(identifier="ask-about-error", text="帮我看看这个报错？")
        plan = SimpleNamespace(context=prior["context"])
        assessment = await PrivateReplyDecision().assess(report, plan, self.app, event_ref="question")
        self.assertEqual((assessment.action, assessment.reason), ("reply", "explicit_or_non_text"))

    async def test_wait_merges_into_the_newest_event(self):
        prior = await self.role_replies("今天的事情都安排好了。", user_text="今天辛苦啦")
        self.configure_reply_decision(prior["context"])
        classify = self.laya_reply_decision("wait")
        judging = asyncio.Event()

        async def decide(*_args, **_kwargs):
            judging.set()
            return {"status": "ok", "answers": {HEAD: {"choice": "wait", "answer_confidence": 0.95}}}

        classify.side_effect = decide
        first = self.event(identifier="waiting-first", text="我刚想到一件事……")
        second = self.event(identifier="waiting-second", text="明天一起看电影吧")
        task = asyncio.create_task(self.plugin.receive_companion_message(first))
        try:
            await asyncio.wait_for(judging.wait(), 2)
            await asyncio.wait_for(self.plugin.receive_companion_message(second), 2)
            await asyncio.wait_for(task, 2)
        finally:
            if not task.done():
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
        self.assertFalse(getattr(first, "is_at_or_wake_command", False))
        self.assertTrue(second.is_at_or_wake_command)
        self.assertEqual(self.prepared(second)["text"], "我刚想到一件事……\n明天一起看电影吧")
        classify.assert_awaited_once()

    async def test_existing_closing_guard_runs_before_the_new_decision(self):
        prior = await self.role_replies("晚安，睡个好觉呀", closing_tag=True)
        self.configure_reply_decision(prior["context"], closing_enabled=True)
        classify = self.laya_reply_decision("silent")
        event = await self.intake("嗯", identifier="closing-precedence", closing_intent="closing")
        self.assertFalse(getattr(event, "is_at_or_wake_command", False))
        self.assertTrue(self.prepared(event)["private_closing"]["suppress_reply"])
        classify.assert_not_called()

    async def test_slow_decision_falls_back_to_the_reply(self):
        prior = await self.role_replies("今天的事情都安排好了。", user_text="今天辛苦啦")
        self.configure_reply_decision(prior["context"])
        classify = self.laya_reply_decision("wait")

        async def pending(*_args, **_kwargs):
            await asyncio.Event().wait()

        classify.side_effect = pending
        decision_module = sys.modules[type(self.plugin._private_reply_decider()).__module__]
        event = self.event(identifier="decision-timeout", text="我刚想到一件事……")
        with patch.object(decision_module, "TIMEOUT_SECONDS", 0.25):
            await asyncio.wait_for(self.plugin.receive_companion_message(event), 2)
        self.assertTrue(event.is_at_or_wake_command)
        classify.assert_awaited_once()

    async def test_adaptive_debounce_hands_off_to_reply_decision_wait_without_barge_in(self):
        from astrbot_host.private_turn_lifecycle import is_soft_barge_in_aborted

        prior = await self.role_replies("今天的事情都安排好了。", user_text="今天辛苦啦")
        self.configure_reply_decision(
            prior["context"], enabled=True, debounce_enabled=True, debounce_ms=(20, 40, 500))
        classify = self.laya_reply_decision("wait")
        judging = asyncio.Event()

        async def decide(*_args, **_kwargs):
            judging.set()
            return {"status": "ok", "answers": {HEAD: {"choice": "wait", "answer_confidence": 0.95}}}

        classify.side_effect = decide
        first = self.event(identifier="adaptive-wait-first", text="我刚想到一件事……")
        second = self.event(identifier="adaptive-wait-second", text="明天一起看电影吧")
        task = asyncio.create_task(self.plugin.receive_companion_message(first))
        try:
            await asyncio.wait_for(judging.wait(), 2)
            # While private_reply_decision waits, soft barge-in and follow-up folding must stay inactive.
            self.assertIsNone(self.plugin._private_turn_lifecycle().active_for(first))
            self.assertIsNone(self.plugin._private_reply_followups().active_for_event(first))
            await asyncio.wait_for(self.plugin.receive_companion_message(second), 2)
            await asyncio.wait_for(task, 2)
        finally:
            if not task.done():
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
        self.assertFalse(getattr(first, "is_at_or_wake_command", False))
        self.assertFalse(is_soft_barge_in_aborted(first))
        self.assertTrue(second.is_at_or_wake_command)
        self.assertEqual(self.prepared(second)["text"], "我刚想到一件事……\n明天一起看电影吧")
        classify.assert_awaited_once()

    async def test_adaptive_debounce_with_silent_decision_leaves_no_dangling_lifecycle_or_fold(self):
        from astrbot_host.private_turn_lifecycle import is_soft_barge_in_aborted

        prior = await self.role_replies("今天的事情都安排好了。", user_text="今天辛苦啦")
        self.configure_reply_decision(
            prior["context"], enabled=True, debounce_enabled=True, debounce_ms=(20, 40, 500))
        classify = self.laya_reply_decision("silent")
        silenced = await self.intake("嗯", identifier="adaptive-silent-1")
        self.assertTrue(silenced.call_llm)
        self.assertFalse(getattr(silenced, "is_at_or_wake_command", False))
        self.assert_ledger("private_reply_decision_silent")
        target = self.controller.target_for_event(silenced)
        target_key = getattr(target, "target_id", "")
        self.assertIsNone(self.plugin._private_reply_followups().active_for(target_key))
        self.assertIsNone(self.plugin._private_turn_lifecycle().active_for(silenced, target_key=target_key))

        # A subsequent question must proceed independently without folding or rolling back the silent turn.
        follow = await self.intake("明天几点出门？", identifier="adaptive-after-silent")
        self.assertFalse(is_soft_barge_in_aborted(silenced))
        self.assertTrue(follow.is_at_or_wake_command)
        self.assertEqual(self.prepared(follow)["text"], "明天几点出门？")
        classify.assert_awaited_once()

    async def test_second_goodnight_is_suppressed_before_the_model(self):
        await self.role_replies("晚安，睡个好觉呀", closing_tag=True)
        event = await self.intake("晚安", closing_intent="closing")
        self.assertTrue(getattr(event, "call_llm", False))
        self.assertFalse(getattr(event, "is_at_or_wake_command", False))
        self.assertEqual(event.sent, [])
        self.assertEqual(self.native.provider.client.state.calls, [])
        prepared = self.prepared(event)
        self.assertTrue(prepared["private_closing"]["suppress_reply"])
        self.assertEqual(prepared["private_closing"]["reason"], "laya_bundle_role_already_closed")
        self.assertEqual(prepared["private_closing"]["action"], "silent")
        self.assert_ledger("private_closing_laya_bundle_role_already_closed")
        record = observations_for_role(self.app.runtime, prepared["context"])[0]
        self.assertEqual(record["generation_state"], "suppressed")
        self.assertEqual(record["requests"], [])
        self.assertEqual(record["delivery"]["attempts"], 0)

    async def test_new_content_after_role_closing_still_gets_the_model(self):
        await self.role_replies("晚安，睡个好觉呀", closing_tag=True)
        event = await self.intake("晚安，明天七点叫我", closing_intent="continue")
        self.assertFalse(getattr(event, "call_llm", False))
        self.assertTrue(event.is_at_or_wake_command)
        prepared = self.prepared(event)
        self.assertFalse(prepared["private_closing"]["suppress_reply"])
        self.assertEqual(prepared["private_closing"]["reason"], "laya_bundle_continue")
        self.assertIn("【对话收尾】", prepared["prompt_instruction"])
        self.assertEqual(event.sent, [])

    async def test_repeated_user_closing_is_silent_even_when_the_role_did_not_close(self):
        await self.role_replies("这么早？", user_text="晚安")
        event = await self.intake("晚安", closing_intent="closing")
        # Role asked a question ("这么早？") and did not close -> Fail-Open reply unless role closed!
        self.assertFalse(getattr(event, "call_llm", False))
        self.assertTrue(event.is_at_or_wake_command)
        self.assertEqual(self.prepared(event)["private_closing"]["reason"], "role_did_not_close")

    async def test_first_goodnight_without_history_keeps_the_ordinary_reply(self):
        event = await self.intake("晚安", closing_intent="closing")
        self.assertFalse(getattr(event, "call_llm", False))
        self.assertTrue(event.is_at_or_wake_command)
        self.assertEqual(self.prepared(event)["private_closing"]["reason"], "no_role_reply")

    async def test_outside_the_window_the_ordinary_reply_resumes(self):
        await self.role_replies("晚安，睡个好觉呀", closing_tag=True)
        self.clock.advance(timedelta(seconds=3601))
        event = await self.intake("晚安", closing_intent="closing")
        self.assertFalse(getattr(event, "call_llm", False))
        self.assertTrue(event.is_at_or_wake_command)
        self.assertEqual(self.prepared(event)["private_closing"]["reason"], "outside_window")

    async def test_disabled_guard_keeps_the_ordinary_reply(self):
        prepared = await self.role_replies("晚安，睡个好觉呀", closing_tag=True)
        common = self.controller.settings.common
        fields = configuration_fields(common.segmentation, common.streaming, common.policy.part_gap_seconds)
        owner, target = ReplyConfigurationOwner(self.app.runtime), target_for(prepared["context"])
        owner.write(target, fields,
                    changes={"conversation.presentation.private_closing_guard_enabled": False},
                    reset=(), expected_revision=owner.read(target, fields).revision,
                    observed_at=self.clock.now())
        event = await self.intake("晚安", closing_intent="closing")
        self.assertFalse(getattr(event, "call_llm", False))
        self.assertTrue(event.is_at_or_wake_command)
        self.assertEqual(self.prepared(event)["private_closing"]["reason"], "disabled")


class PrivateReplySilenceBudgetTests(unittest.TestCase):
    def test_hourly_limit_and_streak_are_isolated_per_window(self):
        now = [0]
        decision = PrivateReplyDecision(clock=lambda: now[0])
        self.assertTrue(decision.allow_silent("first", max_per_hour=3))
        self.assertTrue(decision.allow_silent("first", max_per_hour=3))
        self.assertFalse(decision.allow_silent("first", max_per_hour=3))
        self.assertTrue(decision.allow_silent("first", max_per_hour=3))
        decision.note_reply("first")
        self.assertFalse(decision.allow_silent("first", max_per_hour=3))
        self.assertTrue(decision.allow_silent("second", max_per_hour=3))
        now[0] = 3600
        self.assertTrue(decision.allow_silent("first", max_per_hour=3))


if __name__ == "__main__":
    unittest.main()
