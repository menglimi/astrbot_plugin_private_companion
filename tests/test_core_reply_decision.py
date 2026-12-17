"""Native candidate intake must classify before core generation or sending."""

import asyncio
from copy import deepcopy
from datetime import timedelta
import json
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, patch

from astrbot.core.config import DEFAULT_CONFIG
from astrbot.core.pipeline.process_stage.stage import ProcessStage
from companion_v2.conversation.reply_settings import ReplyConfigurationOwner, configuration_fields, target_for
from companion_v2.conversation.participation import (CONFIG_GROUP, GroupParticipationConfigurationOwner,
                                                    configuration_fields as participation_fields)
from companion_v2.decision.client import LayaClientError
from companion_v2.decision.turn_intent_bundle import TurnIntentBundle
from astrbot_host.turn_intent_router import TURN_INTENT_BUNDLE_EXTRA
from astrbot_host.laya_client import LayaDecisionClient
from companion_v2.decision.contract import CONFIGURABLE_DECISION_FIELDS
from companion_v2.decision.prompt import DECISION_QUESTIONS, decision_questions
from companion_v2.decision.service import LayaDecisionService
from companion_v2.decision.store import LayaSettingsStore, LayaSettingsError
from companion_v2.foundation.outcome import Outcome
from companion_v2.model_gateway.core_observations import observations_for_role
from astrbot_host.core_reply import CORE_REPLY_CONTEXT_EXTRA
from astrbot_host.core_reply_decision import core_decision_facts
from astrbot_host.core_reply_tools import prepare_group_turn_notes
from tests.group_host_support import GroupFixture, group_config
from tests.test_laya_decision import laya_result
from tests.test_main_no_reply import ENTRY
from tests.test_core_reply_pipeline import PipelineEvent, CoreAgentFixture


class CoreDecisionPromptTests(unittest.TestCase):
    def test_followup_decision_respects_closed_interjection_and_encourages_natural_closure(self):
        questions = decision_questions({"scope_kind": "group", "candidate_reason": "reply_follow_up",
            "group_participation_policy": {"question_enabled": False, "interjection_enabled": False},
            "group_continuation": {"used_turns": 2, "max_turns": 3}}, {})
        action = questions["action"]
        self.assertIn("答疑", action["instructions"])
        self.assertIn("上限", action["instructions"])
        self.assertIn("逐句追答", action["criteria"]["silent"])
        self.assertNotIn("interject", action["criteria"])

    def test_group_listening_criteria_do_not_change_private_questions(self):
        enabled = dict.fromkeys(CONFIGURABLE_DECISION_FIELDS, True)
        group = decision_questions({"scope_kind": "group"}, enabled)
        private = decision_questions({"scope_kind": "private"}, enabled)
        self.assertIn("未叫机器人时旁听", group["action"]["criteria"]["silent"])
        self.assertIn("候选", group["action"]["instructions"])
        self.assertEqual(private["action"]["criteria"]["silent"], DECISION_QUESTIONS["action"]["criteria"]["silent"])
        self.assertNotIn("interject", private["action"]["criteria"])


class CoreReplyDecisionTests(GroupFixture, unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.controller = self.make_controller(group_config(group_delivery_mode="onebot_group"))
        self.app = await self.start_host()
        self.native_laya_resolver = self.app.laya_decision_resolver
        self.plugin = ENTRY.PrivateCompanionV2StagingPlugin.__new__(ENTRY.PrivateCompanionV2StagingPlugin)
        self.plugin.staging = self.controller
        self.fields = dict.fromkeys(CONFIGURABLE_DECISION_FIELDS, True)
        self.enabled, self.prediction, self.calls = True, laya_result(), []

        def resolver(context):
            store = LayaSettingsStore(self.root / "decision-config", context.scope.native_scope_id,
                                      context.role_binding.role.subject_id)
            store.update(store.raw()["revision"], {
                "enabled": self.enabled,
                "decision_fields": self.fields,
                "turn_intent_bundle_enabled": False,
            })
            return LayaDecisionService(store, runtime=self.app.runtime, origin_key=context.key, client_factory=LayaDecisionClient)

        self.app.attach_laya_decision(resolver)

        def predict(state, questions):
            self.calls.append((json.loads(state)["facts"], deepcopy(questions)))
            if isinstance(self.prediction, Exception):
                raise self.prediction
            return self.prediction

        cuda_available = patch("astrbot_host.laya_client._cuda_available", return_value=True)
        cuda_available.start()
        self.addCleanup(cuda_available.stop)
        mocked = self.predict_patch = patch("astrbot_host.laya_client._local_predict", side_effect=predict)
        mocked.start()
        self.addCleanup(mocked.stop)
        context = (await self.controller.observe_group_early(self.group_event(identifier="configure-decision"))).unwrap()
        common = self.controller.settings.common
        fields = configuration_fields(common.segmentation, common.streaming, common.policy.part_gap_seconds)
        owner, target = ReplyConfigurationOwner(self.app.runtime), target_for(context)
        owner.write(target, fields, changes={"conversation.presentation.group_wakeup_question_enabled": True},
                    reset=(), expected_revision=owner.read(target, fields).revision, observed_at=self.clock.now())

    async def flush(self):
        observer = self.controller.session.core_reply_observations
        while observer._pending:
            await asyncio.gather(*tuple(observer._pending), return_exceptions=False)

    def incoming(self, identifier, text, **options):
        event = self.group_event(identifier=identifier, text=text, **options)
        event.is_wake = event.is_at_or_wake_command = False
        return event

    def public_question(self, identifier, text):
        # Isolate the downstream gate with a confirmed public candidate.
        event = self.incoming(identifier, text)
        event.set_extra(TURN_INTENT_BUNDLE_EXTRA, TurnIntentBundle(
            source="laya_bundle", group_mood="help_request", evaluated_heads=("group_mood",)))
        return event

    async def intake(self, event):
        await self.plugin.receive_companion_message(event)
        await self.flush()
        return event.get_extra(CORE_REPLY_CONTEXT_EXTRA)["prepared"]

    def assert_no_provider_or_send(self, event):
        self.assertEqual(event.sent, [])
        self.assertEqual(self.native.provider.client.state.calls, [])
        self.assertEqual(self.app.runtime.read_all("SELECT * FROM conversation_batches", ()), ())

    async def test_merged_group_candidate_keeps_original_fragment_ids(self):
        participation = self.app.tools.group_participation
        event = self.incoming("merged-latest", "小星\n帮我看看")
        with (patch.object(participation, "observe_early", wraps=participation.observe_early) as observe,
              patch.object(participation.admission, "candidate",
                           wraps=participation.admission.candidate) as candidate):
            result = await self.controller.group_reply_candidate(
                event, merged_event_ids=("merged-first",), latest_native_text="帮我看看")
        self.assertTrue(result.is_success, result.failure)
        self.assertEqual(observe.call_args.kwargs["text"], "帮我看看")
        self.assertEqual(candidate.call_args.kwargs["merged_event_ids"], ("merged-first",))

    async def test_group_wakeup_merges_two_members_at_intake(self):
        first = self.incoming("group-merge-at", "今晚几点开会？", sender="201")
        first.message_str = "今晚几点开会？"
        # Only the second participant wakes the bot. Two explicit calls
        # have separate buckets, covered by group_multitarget_reply_isolation.
        first.message_obj.raw_message["message"] = [
            {"type": "text", "data": {"text": first.message_str}},
        ]
        latest = self.incoming("group-merge-wake", "今晚几点开会？", sender="202")
        latest.message_str = "今晚几点开会？"
        latest.is_wake = latest.is_at_or_wake_command = True
        followup = self.incoming("group-merge-peer", "我也想知道", sender="203")

        manager = self.plugin._group_debounce_manager()
        enqueued = asyncio.Queue()
        reserve = manager.reserve_group

        def track_reservation(*args, **kwargs):
            reservation = reserve(*args, **kwargs)
            enqueued.put_nowait(reservation)
            return reservation

        with (
            patch.object(manager, "reserve_group", side_effect=track_reservation),
            patch.object(self.controller, "group_reply_candidate",
                         wraps=self.controller.group_reply_candidate) as candidate,
        ):
            first_task = asyncio.create_task(self.plugin.receive_companion_message(first))
            original = await asyncio.wait_for(enqueued.get(), 2)
            latest_task = asyncio.create_task(self.plugin.receive_companion_message(latest))
            current = await asyncio.wait_for(enqueued.get(), 2)
            prior_version = current.pending.version
            peer_task = asyncio.create_task(self.plugin.receive_companion_message(followup))
            peer = await asyncio.wait_for(enqueued.get(), 2)
            self.assertIs(original.pending, current.pending)
            self.assertIs(peer.pending, current.pending)
            self.assertEqual(current.pending.version, prior_version + 1)
            self.assertIs(current.pending.owner, latest)
            manager.flush(current.key)
            await asyncio.gather(first_task, latest_task, peer_task)

        candidate.assert_awaited_once_with(latest, merged_event_ids=("group-merge-at", "group-merge-peer"))
        self.assertTrue(first.call_llm)
        self.assertTrue(followup.call_llm)
        self.assertEqual(latest.message_str, "今晚几点开会？")
        state = latest.get_extra(CORE_REPLY_CONTEXT_EXTRA)
        self.assertIsNotNone(state)
        prepared = state["prepared"]
        self.assertEqual(prepared["context"].actor.principal.native_account_id, "202")
        self.assertEqual([(row["sender_id"], row["privileged"]) for row in prepared["group_burst_context"]],
                         [("201", False), ("203", False)])

        with patch.object(self.app.messages.recalls, "recalled",
                          side_effect=lambda _scope, _message, sender: sender == "201"):
            await prepare_group_turn_notes(latest, prepared, application=self.app, now=self.clock.now)
        notes = state["_turn_notes"]["group_burst_context"]
        self.assertIn("我也想知道", notes)
        self.assertNotIn("(*201)", notes)
        await self.flush()

    async def test_gray_zone_review_is_opt_in_and_rule_fallback_is_preserved(self):
        body = "你们刚才说的那个能不能继续？"
        event = self.incoming("gray-disabled", body)
        baseline = (await self.controller.group_reply_candidate(event)).unwrap()
        self.assertFalse(baseline["admitted"])
        self.assertEqual(self.calls, [])

        context = (await self.controller.observe_group_early(event)).unwrap()
        common = self.controller.settings.common
        fields = configuration_fields(common.segmentation, common.streaming, common.policy.part_gap_seconds)
        owner, target = ReplyConfigurationOwner(self.app.runtime), target_for(context)
        owner.write(target, fields,
            changes={"conversation.presentation.group_wakeup_semantic_review_enabled": True},
            reset=(), expected_revision=owner.read(target, fields).revision, observed_at=self.clock.now())

        decide = AsyncMock(side_effect=[
            {"status": "ok", "decision": {"action": "reply"}, "enabled_fields": {"action": True}},
            TimeoutError(),
        ])
        self.app.attach_laya_decision(lambda _: NS(decide=decide))
        admitted = (await self.controller.group_reply_candidate(self.incoming("gray-reply", body))).unwrap()
        self.assertEqual(admitted["reason"], "question")
        self.assertEqual(admitted["question_reference"]["score"], 54)
        self.assertTrue(decide.await_args.kwargs["action_only"])

        fallback = (await self.controller.group_reply_candidate(self.incoming("gray-fallback", body))).unwrap()
        self.assertFalse(fallback["admitted"])
        self.assertEqual(decide.await_count, 2)

        addressed = self.incoming("gray-mention", body)
        addressed.message_obj.message.insert(0, NS(type="At", qq="100"))
        self.assertEqual((await self.controller.group_reply_candidate(addressed)).unwrap()["reason"], "mention")
        self.assertEqual(decide.await_count, 2)

    async def test_silent_candidate_never_wakes_core_or_sends_and_logs_laya_source(self):
        self.prediction = laya_result({"action": "silent"})
        event = self.public_question("other-member-question", "dsh 有没有什么好玩的插件")
        with self.assertLogs(ENTRY.prepare_core_reply_tracking.__globals__["logger"], level="INFO") as captured:
            prepared = await self.intake(event)
        self.assertEqual(len(self.calls), 1)
        self.assertTrue(event.call_llm)
        self.assertFalse(event.is_at_or_wake_command)
        self.assert_no_provider_or_send(event)
        self.assertIn("reason_source=laya", "\n".join(captured.output))
        self.assertIn("action=silent", "\n".join(captured.output))
        rows = self.app.runtime.read_all("SELECT * FROM laya_decision_events WHERE batch_id = ?", (prepared["turn_id"],))
        self.assertEqual(rows[0]["status"], "ok")
        record = observations_for_role(self.app.runtime, prepared["context"])[0]
        self.assertEqual(record["generation_state"], "suppressed")
        self.assertEqual(record["requests"], [])
        self.assertEqual(record["delivery"]["attempts"], 0)

    async def test_wait_keeps_follow_up_candidate_for_same_user_and_is_not_a_sent_reply(self):
        self.prediction = laya_result({"action": "wait", "turn_state": "unfinished"})
        first = self.public_question("unfinished-question", "可以帮我看看吗？我还没说完")
        prepared = await self.intake(first)
        self.assertTrue(first.call_llm)
        self.assert_no_provider_or_send(first)
        self.clock.advance(timedelta(seconds=1))
        second = self.incoming("question-continuation", "就是选哪一款更合适")
        candidate = (await self.controller.group_reply_candidate(second)).unwrap()
        self.assertTrue(candidate["admitted"])
        self.assertEqual(candidate["reason"], "active_follow_up")
        self.prediction = laya_result({"action": "reply"})
        await self.intake(second)
        self.assertTrue(second.is_at_or_wake_command)
        self.assertTrue(any("还没说完" in item["text"] for item in self.calls[-1][0]["recent_group_messages"]))
        saved = self.app.tools.group_participation.admission.recorded_core_reply(prepared["context"], prepared["event_id"])
        self.assertEqual(saved["participation"]["decision_action"], "wait")
        laya_row = self.app.runtime.read_one("SELECT processing_json FROM laya_decision_events WHERE batch_id = ?",
                                             (prepared["turn_id"],))
        processing = json.loads(laya_row["processing_json"])
        self.assertEqual(processing["application"]["applied_decision"]["action"], "wait")
        self.assertTrue(processing["application"]["suppress_reply"])

    async def test_wait_expiry_rechecks_only_the_unsent_turn_and_never_replays(self):
        self.prediction = laya_result({"action": "wait", "turn_state": "unfinished"})
        event = self.public_question("waiting", "我再说一句")
        prepared = await self.intake(event)
        context = prepared["context"]
        admission = self.app.tools.group_participation.admission
        turn = admission.recorded_core_reply(context, "waiting")
        expires = turn["participation"]["wait_until"]
        watch = NS(wake_at=expires)
        self.clock.advance(timedelta(seconds=13))
        close = self.controller.session._on_group_rhythm_wake
        self.assertFalse(await close(context, None, reason="wait_recheck", prepared={"event_id": "other"}, watch=watch))
        self.assertTrue(await close(context, None, reason="wait_recheck", prepared={"event_id": "waiting"}, watch=watch))
        self.assertFalse(await close(context, None, reason="wait_recheck", prepared={"event_id": "waiting"}, watch=watch))
        closed = admission.recorded_core_reply(context, "waiting")
        self.assertIn("wait_closed_at", closed["participation"])
        self.assertFalse(admission._core_continuation(context, closed, self.clock.now()))
        self.assertEqual(len(self.calls), 1)
        self.assert_no_provider_or_send(event)
        followup = self.incoming("request", "帮我设个提醒")
        followup.message_obj.message.insert(0, NS(type="At", qq="100"))
        self.assertEqual((await self.controller.group_reply_candidate(followup)).unwrap()["reason"], "mention")

    async def test_reply_interject_and_clarify_reach_core_with_enabled_guidance(self):
        for action in ("reply", "interject", "clarify"):
            with self.subTest(action=action):
                self.prediction = laya_result({"action": action, "reply_style": "brief", "segment_mode": "keep_together"})
                event = self.public_question("core-advice-" + action, "有没有什么好玩的插件？")
                prepared = await self.intake(event)
                self.assertTrue(event.is_at_or_wake_command)
                self.assertFalse(getattr(event, "call_llm", False))
                req = NS(system_prompt="AstrBot 人格", extra_user_content_parts=[])
                await self.plugin.prepare_companion_core_request(event, req)
                context_text = "\n".join(
                    part.text for part in req.extra_user_content_parts
                    if isinstance(getattr(part, "text", None), str))
                self.assertIn("Laya 本轮语义判断", context_text)
                self.assertIn("步骤、列表、引用或代码应保持完整", context_text)
                self.assertNotIn("Laya 本轮语义判断", req.system_prompt)
                self.assertEqual(prepared["laya_decision"]["applied_decision"]["action"], action)
                self.assert_no_provider_or_send(event)

    async def test_disabled_action_does_not_apply_neutral_reply_default_or_silence(self):
        self.fields["action"] = self.fields["segment_mode"] = False
        self.prediction = laya_result({"action": "silent", "segment_mode": "single"})
        event = self.public_question("action-disabled", "有没有好玩的插件？")
        prepared = await self.intake(event)
        self.assertTrue(event.is_at_or_wake_command)
        self.assertNotIn("action", self.calls[0][1])
        self.assertNotIn("action", prepared["laya_decision"]["applied_decision"])
        self.assertNotIn("不必拆成多条", prepared["prompt_instruction"])

    async def test_disabled_laya_and_all_disabled_fields_skip_inference(self):
        for name, enabled, fields in (("master", False, self.fields),
                                     ("all-fields", True, dict.fromkeys(self.fields, False))):
            self.enabled, self.fields = enabled, fields
            event = self.public_question(name, "有没有好玩的插件？")
            prepared = await self.intake(event)
            self.assertEqual(prepared["laya_decision"]["status"], "skipped")
            self.assertTrue(event.is_at_or_wake_command)
        self.assertEqual(self.calls, [])

    async def test_robot_quote_is_a_native_rule_skip_and_remains_replyable(self):
        event = self.incoming("quoted-bot", "继续说说")
        event.message_obj.message.insert(0, NS(type="Reply", id="bot-message", sender_id="100"))
        prepared = await self.intake(event)
        self.assertEqual(self.calls, [])
        self.assertEqual(prepared["laya_decision"]["reason"], "robot_message_reference")
        self.assertTrue(event.is_at_or_wake_command)

    async def test_inference_failure_is_recorded_and_falls_back_to_core(self):
        self.prediction = LayaClientError("laya_inference_failed", "private error text")
        event = self.public_question("decision-failure", "有没有好玩的插件？")
        with self.assertLogs(ENTRY.prepare_core_reply_decision.__globals__["logger"], level="WARNING") as captured:
            prepared = await self.intake(event)
        self.assertNotIn("private error text", "\n".join(captured.output))
        self.assertTrue(event.is_at_or_wake_command)
        self.assertEqual(prepared["laya_decision"]["status"], "failed")
        row = self.app.runtime.read_one("SELECT * FROM laya_decision_events WHERE batch_id = ?", (prepared["turn_id"],))
        self.assertEqual(row["status"], "failed")

    async def test_settings_rejection_logs_the_real_reason_beside_its_code(self):
        """A refused configuration must say which value was wrong, not only its code."""
        reason = "mode 必须是 local、remote、jev、workers_ai"

        class Rejected:
            def set_trace(self, **_kwargs):
                pass

            async def decide(self, _facts):
                raise LayaSettingsError("laya_config_invalid", reason)

        self.app.attach_laya_decision(lambda _context: Rejected())
        event = self.public_question("settings-rejected", "有没有好玩的插件？")
        with self.assertLogs(ENTRY.prepare_core_reply_decision.__globals__["logger"], level="WARNING") as captured:
            prepared = await self.intake(event)
        output = "\n".join(captured.output)
        self.assertIn("reason=laya_config_invalid", output)
        self.assertIn("workers_ai", output)
        self.assertEqual(prepared["laya_decision"]["reason"], "laya_config_invalid")
        self.assertEqual(prepared["laya_decision"]["reason_detail"], reason)
        self.assertTrue(event.is_at_or_wake_command)

    async def test_group_history_uses_authorized_window_and_current_native_address_facts(self):
        await self.controller.observe_group_early(self.incoming("other-group-history", "别群私密内容", target="group-b"))
        await self.controller.observe_group_early(self.incoming("same-group-history", "这是本群当前讨论"))
        event = self.incoming("addressed-question", "有没有好玩的插件？")
        event.message_obj.message.insert(0, NS(type="At", qq="100"))
        prepared = await self.intake(event)
        self.assertEqual(self.calls, [])
        self.assertTrue(prepared["group_admission"]["mentioned"])
        facts = core_decision_facts(event, prepared, self.app, at=self.clock.now())
        self.assertTrue(facts["mentioned"])
        bodies = [item["text"] for item in facts["recent_group_messages"]]
        self.assertIn("这是本群当前讨论", bodies)
        self.assertNotIn("别群私密内容", bodies)
        self.assertNotIn("有没有好玩的插件？", bodies)

    async def test_explicit_at_mention_bypasses_laya_silence(self):
        self.prediction = laya_result({"action": "silent"})
        event = self.incoming("explicit-at", "怎么让 Laya 必回 @")
        event.message_obj.message.insert(0, NS(type="At", qq="100"))
        prepared = await self.intake(event)
        self.assertEqual(self.calls, [])
        self.assertTrue(event.is_at_or_wake_command)
        self.assertFalse(prepared["laya_decision"]["suppress_reply"])
        self.assertEqual(prepared["laya_decision"]["status"], "skipped")
        self.assertEqual(prepared["laya_decision"]["reason"], "explicit_mention")
        self.assertEqual(prepared["laya_decision"]["applied_decision"], {"action": "reply"})
        self.assert_no_provider_or_send(event)

    async def test_group_decision_reads_recent_bot_question_from_send_return_history(self):
        target = self.controller.settings.target("group-a")
        prior_event = self.incoming("group-context-prior", "周末想找个地方吃饭")
        await self.controller.observe_group_early(prior_event)
        prior = (await self.controller.prepare_core_reply(prior_event, target)).unwrap()
        await self.flush()
        self.clock.advance(timedelta(seconds=1))
        self.controller.session.core_reply_observations.output(
            prior, "你更想吃火锅，还是找安静一点的餐馆？", state="send_returned")
        await self.flush()

        self.clock.advance(timedelta(seconds=1))
        current = self.incoming("group-context-current", "安静点的")
        prepared = (await self.controller.prepare_core_reply(current, target)).unwrap()
        progress = {"used_turns": 2, "max_turns": 3}
        prepared.update(channel="group", group_admission={"reason": "reply_follow_up", "continuation": progress})
        facts = core_decision_facts(current, prepared, self.app, at=self.clock.now())
        self.assertEqual(facts["user_text"], "安静点的")
        self.assertEqual(facts["group_continuation"], progress)
        self.assertTrue(any("火锅" in item["text"] for item in facts["recent_group_bot_messages"]))

    async def test_repeat_participation_is_classified_before_literal_action_without_main_model(self):
        from companion_v2.configuration.models import ConfigLayer, ConfigTarget

        context = (await self.controller.observe_group_early(self.incoming("repeat-settings", "群聊讨论"))).unwrap()
        owner, fields = GroupParticipationConfigurationOwner(self.app.runtime), participation_fields()
        target = ConfigTarget(context.scope.installation_id, ConfigLayer.WINDOW, context.role_binding.role, context.scope)
        owner.write(target, fields, changes={CONFIG_GROUP + ".enable_group_interjection": True}, reset=(),
                    expected_revision=owner.read(target, fields).revision, observed_at=self.clock.now())
        for index in range(3):
            self.clock.advance(timedelta(seconds=1))
            candidate = (await self.controller.group_reply_candidate(
                self.incoming("repeat-observed-" + str(index), "好", sender=str(210 + index)))).unwrap()
            self.assertFalse(candidate["admitted"])
        self.clock.advance(timedelta(seconds=1))
        self.prediction = laya_result({"action": "silent"})
        suppressed = self.incoming("repeat-silent", "好", sender="214")
        prepared = await self.intake(suppressed)
        self.assertEqual(prepared["group_admission"]["reason"], "repeat")
        self.assertEqual(self.calls[-1][0]["candidate_reason"], "repeat")
        self.assert_no_provider_or_send(suppressed)
        self.prediction = laya_result({"action": "interject"})
        self.clock.advance(timedelta(seconds=1))
        permitted = self.incoming("repeat-permitted", "好", sender="215")
        literal = AsyncMock(return_value=Outcome.success({"action": "follow", "state": "skipped"}))
        with patch.object(self.controller, "receive_group_repeat", literal):
            await self.plugin.receive_companion_message(permitted)
        literal.assert_awaited_once()
        self.assertEqual(literal.await_args.kwargs["prepared"]["laya_decision"]["applied_decision"]["action"], "interject")
        self.assertTrue(permitted.call_llm)
        self.assert_no_provider_or_send(permitted)

    async def test_private_turn_uses_astrbot_default_without_laya_delay(self):
        self.prediction = laya_result({"action": "silent"})
        event = self.event(identifier="private-silence", text="不用回复，记一下")
        prepared = await self.intake(event)
        self.assertEqual(self.calls, [])
        self.assertEqual(prepared["laya_decision"]["reason"], "private_default_reply")
        self.assertFalse(prepared["laya_decision"]["suppress_reply"])
        self.assertTrue(event.is_at_or_wake_command)
        self.assert_no_provider_or_send(event)

    async def test_native_private_and_group_resolvers_read_same_global_configuration(self):
        private = (await self.controller.prepare_core_reply(self.event(identifier="global-private"))).unwrap()
        group = (await self.controller.prepare_core_reply(self.incoming("global-group", "群聊天"))).unwrap()
        first = self.native_laya_resolver(private["context"])
        second = self.native_laya_resolver(group["context"])
        self.assertEqual(first.store.path, second.store.path)
        self.assertNotEqual(first.origin_key, second.origin_key)
        first.save(first.status()["revision"], {"enabled": True, "decision_fields": {"action": False}})
        self.assertTrue(second.status()["enabled"])
        self.assertFalse(second.status()["decision_fields"]["action"])

    async def test_circuit_open_backs_off_non_mention_group_candidate_without_blocking_explicit_mention(self):
        self.prediction = LayaClientError("laya_circuit_open", "Laya 熔断冷却中，本轮快速放行")
        non_mention = self.public_question("circuit-open-followup", "可以帮我看看这个插件怎么配置吗？")
        prepared = await self.intake(non_mention)
        self.assertFalse(non_mention.is_at_or_wake_command)
        self.assertTrue(prepared["laya_decision"]["suppress_reply"])
        self.assertTrue(prepared["laya_decision"]["circuit_open_backoff"])
        self.assertEqual(prepared["laya_decision"]["applied_decision"], {"action": "silent"})
        self.assert_no_provider_or_send(non_mention)

        # Explicit @bot still passes immediately with 0 wait even while circuit is open.
        addressed = self.incoming("circuit-open-mention", "帮我看下这个")
        addressed.message_obj.message.insert(0, NS(type="At", qq="100"))
        prepared_at = await self.intake(addressed)
        self.assertTrue(addressed.is_at_or_wake_command)
        self.assertFalse(prepared_at["laya_decision"]["suppress_reply"])
        self.assertEqual(prepared_at["laya_decision"]["reason"], "explicit_mention")

        # Direct quote-reply to bot also passes even while circuit is open.
        quoted = self.incoming("circuit-open-quote", "那然后呢")
        quoted.message_obj.message.insert(0, NS(type="Reply", id="bot-msg-1", sender_id="100"))
        prepared_quote = await self.intake(quoted)
        self.assertTrue(quoted.is_at_or_wake_command)
        self.assertFalse(prepared_quote["laya_decision"]["suppress_reply"])

    async def test_reply_followup_timeout_cross_speaker_backs_off_safely(self):
        from astrbot_host.core_reply_decision import prepare_core_reply_decision

        event = self.incoming("timeout-followup-other", "确实啊", sender="309")
        prepared = {
            "channel": "group",
            "event_ref": "ev-timeout-other",
            "turn_id": "turn-timeout-other",
            "native_input": NS(
                text="确实啊",
                group_message_text="确实啊",
                principal=NS(native_account_id="309"),
                images=(),
                audios=(),
                videos=(),
                at=self.clock.now(),
            ),
            "group_admission": {
                "reason": "reply_follow_up",
                "continuation": {"addressed_speaker_id": "201", "used_turns": 1, "max_turns": 3},
            },
            "group_trigger": {
                "mentioned": False,
                "native_wakeup": False,
                "mentions_others": False,
                "quoted_bot": False,
                "quoted_other": False,
                "has_image": False,
            },
            "_laya_bundle_outcome": "bundle_failed",
            "_laya_bundle_included_group_decision": True,
            "_laya_bundle_reason": "laya_inference_timeout",
        }
        decision = await prepare_core_reply_decision(event, prepared, application=self.app, now=self.clock.now)
        self.assertTrue(decision["suppress_reply"])
        self.assertTrue(decision["timeout_backoff"])
        self.assertEqual(decision["applied_decision"], {"action": "silent"})


class RealCoreDecisionDispatchTests(unittest.IsolatedAsyncioTestCase):
    async def test_private_default_path_starts_native_process_agent_without_laya(self):
        plugin = ENTRY.PrivateCompanionV2StagingPlugin.__new__(ENTRY.PrivateCompanionV2StagingPlugin)
        event, target = PipelineEvent(), NS(target_id="private-target")
        plugin.staging = NS(claims=lambda _: True, target_for_event=lambda _: target,
            persona_mapping_for_event=AsyncMock(return_value=NS(role_id="persona")),
            session_topology=NS(reply_enabled=AsyncMock(return_value=True), schedule_observe=lambda _: None),
            prepare_core_reply=AsyncMock(return_value=Outcome.success({"event_id": "silence", "turn_id": "core-silence"})),
            authorize_core_reply=AsyncMock(return_value=Outcome.success(True)),
            session=NS(application=None),
            runtime=None, now=lambda: None)
        event.is_at_or_wake_command = True
        await plugin.receive_companion_message(event)
        stage = ProcessStage()
        stage.ctx = NS(astrbot_config=deepcopy(DEFAULT_CONFIG))
        agent = stage.agent_sub_stage = CoreAgentFixture(plugin)
        async for _ in stage.process(event):
            pass
        self.assertEqual(len(agent.requests), 1)
        self.assertEqual(event.sent, [])


if __name__ == "__main__":
    unittest.main()
