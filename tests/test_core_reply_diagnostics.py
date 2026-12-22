"""Existing source reads and diagnostics retain their native turn boundaries."""

from datetime import timedelta
import json
from types import SimpleNamespace
import unittest

from companion_v2.conversation.recalls import MessageRecall
from companion_v2.execution.models import require
from astrbot_host.core_reply import CORE_REPLY_CONTEXT_EXTRA, prepare_core_reply_event
from astrbot_host.core_reply_tools import inject_core_reply_tools, native_tool_name
from astrbot_host.diagnostic_command import receive_diagnostic_command
from astrbot_host.functional_commands import classify_functional_command
from tests.multi_host_support import MultiFixture
from tests.test_core_reply_owner_tools import NativeOwnerCalls


class CoreReplyDiagnosticToolsTests(NativeOwnerCalls, MultiFixture, unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.app = await self.start_host()

    async def test_offered_source_read_replays_and_rechecks_withdrawal(self):
        event = self.event(identifier="native-source-read", text="刚刚看完了一篇新闻")
        prepared, request = await self.bind(event)
        evidence = await self.call(event, request, "turn.evidence", {})
        handle = evidence["evidence_handles"][0]
        result = await self.call(event, request, "source.read", {"handle": handle}, "read-current-input")
        self.assertEqual((result["state"], result["effect"]), ("succeeded", "none"), result)
        self.assertIn("刚刚看完了一篇新闻", result["payload"])
        replay = await self.call(event, request, "source.read", {"handle": handle}, "read-current-input")
        self.assertTrue(replay["replayed"], replay)
        self.assertEqual(result["content_hash"], replay["content_hash"])
        require(self.app.messages.recalls.accept(MessageRecall.from_scope(prepared["context"].scope,
            prepared["event_id"], prepared["context"].actor.principal.native_account_id)))
        withdrawn = await self.call(event, request, "source.read", {"handle": handle}, "read-current-input")
        self.assertEqual(withdrawn["state"], "failed", withdrawn)
        self.assertNotIn("payload", withdrawn)
        self.assert_no_reply_work()

    async def test_source_handle_from_another_native_turn_is_unavailable(self):
        event = self.event(identifier="native-source-first")
        _, request = await self.bind(event)
        evidence = await self.call(event, request, "turn.evidence", {})
        second = self.event(identifier="native-source-second")
        _, second_request = await self.bind(second)
        result = await self.call(second, second_request, "source.read",
            {"handle": evidence["evidence_handles"][0]})
        self.assertEqual(result["code"], "tool_source_unavailable", result)
        self.assert_no_reply_work()

    async def test_design_explanation_and_actual_inspection_use_the_existing_owner(self):
        event = self.event(identifier="native-diagnostic-tools")
        _, request = await self.bind(event)
        explanation = await self.call(event, request, "diagnostics.explain", {"topic": "capability"})
        self.assertEqual(explanation["state"], "succeeded", explanation)
        self.assertEqual(explanation["report"]["mode"], "explain", explanation)
        self.assertEqual(explanation["report"]["results"], [], explanation)
        inspected = await self.call(event, request, "diagnostics.inspect", {"check": "execution"})
        self.assertEqual(inspected["state"], "succeeded", inspected)
        self.assertEqual(inspected["report"]["mode"], "self_check", inspected)
        self.assertTrue(inspected["report"]["results"], inspected)
        replay = await self.call(event, request, "diagnostics.inspect", {"check": "execution"})
        self.assertTrue(replay["replayed"], replay)
        self.assertEqual(replay["report"]["report_id"], inspected["report"]["report_id"])
        self.assert_no_reply_work()

    async def test_expired_diagnostic_report_is_not_replaced_during_replay(self):
        event = self.event(identifier="native-diagnostic-expiry")
        _, request = await self.bind(event)
        explanation = await self.call(event, request, "diagnostics.explain", {"topic": "operation"})
        self.assertEqual(explanation["state"], "succeeded", explanation)
        self.clock.advance(timedelta(minutes=2))
        expired = await self.call(event, request, "diagnostics.explain", {"topic": "operation"})
        self.assertEqual(expired["code"], "diagnostic_report_expired", expired)
        self.assertNotIn("report", expired)
        self.assert_no_reply_work()

    async def test_invalid_arguments_return_failure_and_partial_query_uses_defaults(self):
        event = self.event(identifier="native-diagnostic-arguments")
        _, request = await self.bind(event)
        for action, arguments in (("source.read", {"handle": []}),
                                  ("diagnostics.explain", {"topic": []}),
                                  ("diagnostics.inspect", {"query": {"window": {}}})):
            result = await self.call(event, request, action, arguments, "invalid-" + action)
            self.assertEqual(result["code"], "invalid_tool_arguments", result)
        denied = await self.call(event, request, "diagnostics.inspect", {"check": "capability", "extension_id": "content"})
        self.assertEqual(denied["code"], "authorization_denied", denied)
        self.assertNotIn("report", denied)
        result = await self.call(event, request, "diagnostics.inspect", {"check": "execution"}, "inspect-local-execution")
        self.assertEqual(result["state"], "succeeded", result)
        self.assert_no_reply_work()

    async def test_confirmation_tools_are_scoped_to_the_exact_private_command(self):
        event = self.event(identifier="native-diagnostic-confirm", text="陪伴 答疑确认 repair-123")
        _, request = await self.bind(event)
        command = classify_functional_command(event, channel="private")
        self.assertEqual((command.intent, command.argument), ("diagnostics_confirm", "repair-123"))
        inject_core_reply_tools(event, request, application=self.app)
        tool = request.func_tool.get_tool(native_tool_name("diagnostics.proposal.confirm"))
        self.assertIsNotNone(tool)
        # Schema stays static across turns (no per-turn const mutation); exact
        # proposal_id and private-command binding are enforced at execution time.
        self.assertNotIn("const", tool.parameters["properties"]["proposal_id"])
        wrong = await self.call(event, request, "diagnostics.proposal.confirm", {"proposal_id": "repair-other"})
        self.assertEqual((wrong["state"], wrong["effect"], wrong["code"]),
                         ("failed", "none", "explicit_confirmation_required"), wrong)
        missing = await self.call(event, request, "diagnostics.proposal.confirm", {"proposal_id": "repair-123"})
        self.assertEqual(missing["code"], "repair_proposal_unavailable", missing)
        self.assert_no_reply_work()

    async def test_inspect_branch_errors_are_safe_native_failures(self):
        event = self.event(identifier="native-diagnostic-branch-errors")
        _, request = await self.bind(event)
        for index, arguments in enumerate((
            {"check": "execution", "window_minutes": 60},
            {"check": "capability", "capability_id": "image.generate"},
            {"check": "storage", "private-secret-name": "private-secret-value"},
        )):
            with self.subTest(arguments=arguments):
                result = await self.call(event, request, "diagnostics.inspect", arguments, f"invalid-branch-{index}")
                self.assertEqual((result["state"], result["code"]), ("failed", "invalid_tool_arguments"), result)
                self.assertNotIn("report", result)
                self.assertNotIn("private-secret", str(result))
        self.assert_no_reply_work()

    async def test_confirmation_tool_is_not_offered_for_natural_language(self):
        from astrbot_host.core_reply_telemetry import _request_signature

        natural_event = self.event(identifier="native-diagnostic-natural-confirm", text="请确认一下建议 repair-123")
        _, natural_request = await self.bind(natural_event)
        classify_functional_command(natural_event, channel="private")
        self.assertIsNone(natural_event.get_extra(CORE_REPLY_CONTEXT_EXTRA)["functional_command"])
        inject_core_reply_tools(natural_event, natural_request, application=self.app)
        # Confirmation tools stay statically mounted for KV-cache prefix
        # stability, and natural language is strictly refused at execution time.
        self.assertIsNotNone(natural_request.func_tool.get_tool(native_tool_name("diagnostics.proposal.confirm")))
        refused = await self.call(natural_event, natural_request, "diagnostics.proposal.confirm",
                                  {"proposal_id": "repair-123"})
        self.assertEqual((refused["state"], refused["effect"], refused["code"]),
                         ("failed", "none", "explicit_confirmation_required"), refused)

        command_event = self.event(identifier="native-diagnostic-exact-confirm", text="陪伴 答疑确认 repair-123")
        _, command_request = await self.bind(command_event)
        classify_functional_command(command_event, channel="private")
        inject_core_reply_tools(command_event, command_request, application=self.app)
        self.assertEqual(
            _request_signature(natural_request)["tools_hash"],
            _request_signature(command_request)["tools_hash"],
        )
        self.assert_no_reply_work()

    def grant_role_configuration(self, context):
        from companion_v2.configuration.models import ConfigLayer, ConfigTarget
        from companion_v2.identity_policy.models import AuthorizationTier

        target = ConfigTarget(context.scope.installation_id, ConfigLayer.ROLE,
                              context.role_binding.role, bot_id=context.scope.bot_id)
        identity = self.app.tools.diagnostics.identity
        for index, capability in enumerate(("configuration.read", "configuration.write"), start=1):
            identity.issue_grant(grant_id=f"diagnostic-repair-{index}", subject=context.actor.subject,
                scope=target.authorization_scope, capability=capability, tier=AuthorizationTier.STANDARD,
                valid_from=self.clock.now(), expected_revision=identity.revision)
        return target

    async def test_group_frequency_can_be_proposed_from_command_or_folded_chat_and_confirmed_by_short_code(self):
        question = "你能不能调一下群聊的回复概率，现在太高了，我想要降低"
        group = "conversation.presentation"
        talk = group + ".group_talk_value"
        interest = group + ".group_wakeup_interest_probability"
        config = self.app.tools.diagnostics.configuration
        event = self.event(identifier="ask-frequency", text="/陪伴 答疑 " + question)
        prepared, request = await self.bind(event)
        context = prepared["context"]
        self.assertEqual(classify_functional_command(event, channel="private").intent, "diagnostics")
        arguments = {"check": "configuration", "group_id": group,
                     "field_ids": ["group_talk_value", interest, "group_wakeup_enabled", "group_wakeup_cooldown_seconds"]}
        denied = await self.call(event, request, "diagnostics.inspect", arguments, "before-grant")
        self.assertEqual(denied["code"], "scope_not_granted")
        self.assertIn("权限", denied["reason"])
        self.assertNotIn("report", denied)
        target = self.grant_role_configuration(context)

        def snapshot():
            return config.read(context.actor, target=target, group_id=group, observed_at=self.clock.now()).unwrap()

        self.controller.config.setdefault("runtime", {})["group_talk_value"] = 0.35
        self.assertIn("group_talk_value", request.system_prompt)
        inspected = await self.call(event, request, "diagnostics.inspect", arguments, "frequency")
        report = inspected["report"]
        details = json.loads(report["results"][0]["details_json"])
        fields = details["fields"]
        self.assertEqual(len(fields), 4)
        self.assertEqual((fields[talk]["value"], fields[talk]["host_fallback"]), (0.0, 0.35))
        self.assertEqual((fields[interest]["value"], fields[interest]["maximum"]), (0.18, 1))
        self.assertIs(fields[group + ".group_wakeup_enabled"]["value"], True)
        self.assertEqual(fields[group + ".group_wakeup_cooldown_seconds"]["value"], 90)
        proposed = await self.call(event, request, "diagnostics.propose", {
            "report_id": report["report_id"], "changes": {talk: 0.3}, "rationale": "少一点自然搭话",
        }, "reduce-talk")
        proposal = proposed["proposal"]
        self.assertEqual(proposal["state"], "pending")
        self.assertEqual(proposal["review"]["delta"][talk]["before"]["host_fallback"], 0.35)
        self.assertFalse(snapshot().fields[talk].explicit)
        confirm = self.event(identifier="accept-frequency", text=proposal["confirm_command"])
        confirm.message_obj.raw_message = {
            "post_type": "message", "message_type": "private", "self_id": int(confirm.message_obj.self_id),
            "user_id": int(confirm.message_obj.sender.user_id), "message_id": "accept-frequency",
        }
        receipt = (await receive_diagnostic_command(self.controller, confirm)).unwrap()
        self.assertIn("0.35 → 0.3", receipt["text"])
        self.assertEqual(snapshot().values[talk], 0.3)
        self.assertEqual(snapshot().values[interest], 0.18)

        chat = self.event(identifier="natural-frequency", text="那" + question)
        prepared = require(await self.controller.prepare_core_reply(chat))
        prepared["consolidate_low_freq_tools"] = True
        prepare_core_reply_event(chat, prepared, authorize=lambda value: self.controller.authorize_core_reply(chat, value))
        self.assertIsNone(classify_functional_command(chat, channel="private"))
        request = SimpleNamespace(func_tool=None, system_prompt="原人格")
        inject_core_reply_tools(chat, request, application=self.app)
        self.assertIn("group_talk_value", request.system_prompt)
        checked = await self.call(chat, request, "capability.dispatch",
            {"action": "diagnostics.inspect", "arguments": arguments}, "natural-check")
        actual = json.loads(checked["report"]["results"][0]["details_json"])["fields"][talk]
        self.assertEqual((actual["source"], actual["value"]), ("role", 0.3))
        self.assertNotIn("host_fallback", actual)
        proposed = await self.call(chat, request, "capability.dispatch", {
            "action": "diagnostics.propose", "arguments": {"report_id": checked["report"]["report_id"],
                "changes": {talk: 0.25}, "rationale": "再稍微降低自然搭话活跃度"},
        }, "natural-propose")
        self.assertEqual(proposed["proposal"]["review"]["delta"][talk]["before"]["value"], 0.3)
        self.assertTrue(proposed["proposal"]["cancel_command"].startswith("/陪伴 答疑取消 "))
        self.assertEqual(snapshot().values[talk], 0.3)
        self.assert_no_reply_work()

    async def test_repair_proposal_is_cancelled_or_confirmed_only_by_its_exact_private_command(self):
        check_event = self.event(identifier="native-diagnostic-repair-check", text="陪伴 答疑 检查回复配置")
        prepared, check_request = await self.bind(check_event)
        context = prepared["context"]
        target = self.grant_role_configuration(context)
        classify_functional_command(check_event, channel="private")
        report = await self.call(check_event, check_request, "diagnostics.inspect",
            {"check": "configuration", "group_id": "conversation.presentation"}, "repair-check")
        self.assertEqual(report["state"], "succeeded", report)
        before = self.app.tools.diagnostics.configuration.read(context.actor, target=target,
            group_id="conversation.presentation", observed_at=self.clock.now()).unwrap()
        field = "conversation.presentation.group_wakeup_enabled"
        self.assertTrue(before.values[field])

        async def propose(call_id):
            event = self.event(identifier="native-diagnostic-" + call_id, text="陪伴 答疑 修复配置")
            _, request = await self.bind(event)
            classify_functional_command(event, channel="private")
            result = await self.call(event, request, "diagnostics.propose", {
                "report_id": report["report"]["report_id"],
                "changes": {"conversation.presentation.group_wakeup_enabled": False},
                "rationale": "按检查结果关闭输出进行观察。",
            }, call_id)
            self.assertEqual((result["state"], result["effect"]), ("succeeded", "committed"), result)
            self.assertNotIn("review_token", result["proposal"])
            return result["proposal"]["proposal_id"]

        cancel_id = await propose("repair-cancel-propose")
        cancel_event = self.event(identifier="native-diagnostic-cancel", text=f"陪伴 答疑取消 {cancel_id}")
        _, cancel_request = await self.bind(cancel_event)
        cancel_command = classify_functional_command(cancel_event, channel="private")
        self.assertEqual((cancel_command.intent, cancel_command.argument), ("diagnostics_cancel", cancel_id))
        inject_core_reply_tools(cancel_event, cancel_request, application=self.app)
        cancel_result = await self.call(cancel_event, cancel_request, "diagnostics.proposal.cancel",
            {"proposal_id": cancel_id}, "repair-cancel")
        self.assertEqual((cancel_result["state"], cancel_result["effect"], cancel_result["proposal"]["state"]),
                         ("succeeded", "committed", "cancelled"), cancel_result)
        self.assertEqual(cancel_result["proposal"]["receipt"]["effect"], "proposal_cancelled")
        after_cancel = self.app.tools.diagnostics.configuration.read(context.actor, target=target,
            group_id="conversation.presentation", observed_at=self.clock.now()).unwrap()
        self.assertTrue(after_cancel.values[field])

        confirm_id = await propose("repair-confirm-propose")
        confirm_event = self.event(identifier="native-diagnostic-confirm-exact", text=f"陪伴 答疑确认 {confirm_id}")
        _, confirm_request = await self.bind(confirm_event)
        confirm_command = classify_functional_command(confirm_event, channel="private")
        self.assertEqual((confirm_command.intent, confirm_command.argument), ("diagnostics_confirm", confirm_id))
        inject_core_reply_tools(confirm_event, confirm_request, application=self.app)
        confirm_result = await self.call(confirm_event, confirm_request, "diagnostics.proposal.confirm",
            {"proposal_id": confirm_id}, "repair-confirm")
        self.assertEqual((confirm_result["state"], confirm_result["effect"], confirm_result["proposal"]["state"]),
                         ("succeeded", "committed", "confirmed"), confirm_result)
        after_confirm = self.app.tools.diagnostics.configuration.read(context.actor, target=target,
            group_id="conversation.presentation", observed_at=self.clock.now()).unwrap()
        self.assertFalse(after_confirm.values[field])
        self.assert_no_reply_work()


if __name__ == "__main__":
    unittest.main()
