"""DSH orchestration tests with isolated stores and no SDK, network or platform I/O."""
from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from astrbot_host.dsh.bridge import BridgeError
from astrbot_host.dsh.progress import read_progress
from astrbot_host.dsh.provenance import InternalCause, register_internal
from astrbot_host.dsh.reply import render_notice
from astrbot_host.dsh.service import DshTasks, identity, stable_id


OWNER = "10001"
OWNER_UMO = "test-onebot:FriendMessage:" + OWNER
TASK = "task-alpha"


class FakeEvent:
    """Weak-referenceable original message, without an AstrBot event dependency."""

    def __init__(self, text="继续", *, message_id="message-1", sender=OWNER,
                 platform="aiocqhttp", group="", claimed=True):
        self.message_str = text
        self.message_obj = SimpleNamespace(message_id=message_id)
        self.unified_msg_origin = OWNER_UMO
        self.sender, self.platform, self.group = sender, platform, group
        self.claimed = claimed
        self.extras = {}

    def get_platform_name(self):
        return self.platform

    def get_platform_id(self):
        return "test-onebot"

    def get_group_id(self):
        return self.group

    def get_sender_id(self):
        return self.sender

    def get_self_id(self):
        return "90001"

    def get_extra(self, key):
        return self.extras.get(key)


def role_context(key="test-private-role", revision=3):
    return SimpleNamespace(key=key, role_binding=SimpleNamespace(revision=revision))


def bound_session(task=TASK, *, key="test-private-role", revision=3, peer=OWNER):
    return {"sessionId": "native-" + task, "externalSessionId": task,
            "title": "Synthetic task " + task, "role_key": key, "role_revision": revision,
            "platform_id": "test-onebot", "account_id": "90001", "peer_id": peer}


def approval(notice_id="approval-one", revision=1):
    return {"noticeId": notice_id, "revision": revision, "status": "open",
            "responseRequired": True, "interactionType": "approval",
            "title": "Synthetic permission request", "message": "Run the synthetic check?",
            "actions": [{"actionId": "allow-once"}, {"actionId": "reject"}]}


def input_notice(notice_id="question-one", revision=1):
    questions = [
        {"id": "format-native", "prompt": "Which format?", "multiple": False,
         "allowCustom": True, "options": [
             {"id": "format-wide", "label": "Wide", "description": "Landscape layout"},
             {"id": "format-tall", "label": "Tall", "description": "Portrait layout"}]},
        {"id": "checks-native", "prompt": "Which checks?", "multiple": True,
         "allowCustom": False, "options": [
             {"id": "check-unit", "label": "Unit"},
             {"id": "check-smoke", "label": "Smoke"}]},
    ]
    return {"noticeId": notice_id, "revision": revision, "status": "open",
            "responseRequired": True, "interactionType": "input_request",
            "title": "Synthetic choices", "message": "Choose the output and checks.",
            "actions": [{"actionId": "submit", "input": {"uiSchema": {
                "component": "inputRequest", "version": 1, "questions": questions}}},
                {"actionId": "cancel"}]}


def turn_end(item_id, *, revision=1, sequence=20, status="done"):
    return {"id": item_id, "revision": revision, "type": "turn.end", "status": status,
            "source": {"lastSeq": sequence}, "content": {"reason": {"kind": "completed"}}}


class FakeClient:
    """Only an explicit in-memory RPC surface; unexpected methods fail the test."""

    def __init__(self):
        self.features = {"readOnly": False}
        self.available = [bound_session()]
        self.state = {"status": "idle"}
        self.notices = []
        self.items = []
        self.calls = []
        self.effects = []
        self.mutation_error = None
        self.mutation_result = {"ok": True, "accepted": True}
        self.closed = False

    async def connect(self):
        self.calls.append(("connect", {}))

    async def close(self):
        self.closed = True

    async def sessions(self):
        self.calls.append(("session.list", {}))
        return deepcopy(self.available)

    async def snapshot(self, session, *, limit=1000):
        self.calls.append(("session.getSnapshot", {**identity(session), "limit": limit}))
        return {"externalSessionId": session["externalSessionId"],
                "snapshotComplete": True, "items": deepcopy(self.items)}

    async def request(self, method, params):
        params = deepcopy(params)
        self.calls.append((method, params))
        if method == "session.getState":
            return deepcopy(self.state)
        if method == "session.getNotices":
            return {"notices": deepcopy(self.notices)}
        if method in {"session.startTurn", "session.respondInteraction"}:
            self.effects.append((method, params))
            if self.mutation_error is not None:
                raise self.mutation_error
            return deepcopy(self.mutation_result)
        raise AssertionError("Unexpected RPC: " + method)


class DshServiceTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.directory = TemporaryDirectory(prefix="companion-dsh-service-test-")
        self.client = FakeClient()
        self.authorized_context = role_context()

        async def authorize_core_reply(*_args):
            return SimpleNamespace(failure=None, value=self.authorized_context)

        self.plugin = SimpleNamespace(
            config={"dsh_tasks": {"owner_ids": [int(OWNER)]}},
            context=SimpleNamespace(),
            staging=SimpleNamespace(data_root=Path(self.directory.name),
                                    claims=lambda event: event.claimed,
                                    authorize_core_reply=authorize_core_reply),
        )
        # Construction also cannot discover an endpoint or create a real transport.
        with patch("astrbot_host.dsh.service.BridgeClient", return_value=self.client):
            self.service = DshTasks(self.plugin)

        async def authorize(_event):
            return self.authorized_context

        self.service.authorize = authorize
        self.session = bound_session()
        self.service.store.bind(OWNER_UMO, self.session)

    async def asyncTearDown(self):
        await self.service.close()
        self.directory.cleanup()

    def assert_denied(self, result):
        self.assertIs(result["ok"], False, result)
        self.assertIn("error", result)
        self.assertEqual(self.client.effects, [])

    def receipt_for(self, event):
        return self.service.store.receipt(stable_id("control", OWNER_UMO, event.message_obj.message_id))

    async def present(self, notice):
        """Exercise the actual query, append and confirmed-send presentation path."""
        self.client.notices = [deepcopy(notice)]
        event = FakeEvent("查看任务进度", message_id="presentation-query")
        result = await self.service.tool(event, "progress", TASK)
        self.assertTrue(result["ok"], result)
        response = SimpleNamespace(role="assistant", completion_text="Current task needs your answer.",
                                   tools_call_name=[], result_chain=None)
        self.service.decorate_response(event, response)
        self.service.confirm_sent(event, response.completion_text)
        return result, response.completion_text

    def test_allowed_requires_configured_private_onebot_owner_and_claim(self):
        self.assertTrue(self.service.allowed(FakeEvent()))
        for event in [FakeEvent(sender="10002"), FakeEvent(group="test-group"),
                      FakeEvent(platform="qq_official"), FakeEvent(claimed=False)]:
            with self.subTest(sender=event.sender, group=event.group, platform=event.platform,
                              claimed=event.claimed):
                self.assertFalse(self.service.allowed(event))
        self.service.options["owner_ids"] = []
        self.assertFalse(self.service.allowed(FakeEvent()))

    def test_internal_provenance_cannot_control_but_payload_flag_is_not_provenance(self):
        event = FakeEvent()
        event.extras["dsh_internal"] = True
        event.private_companion_proactive_framework = True
        self.assertTrue(self.service.allowed(event))
        register_internal(event, InternalCause("report-test", OWNER_UMO, TASK))
        self.assertFalse(self.service.allowed(event))

    async def test_bind_captures_exact_role_and_route_after_explicit_original_text(self):
        event = FakeEvent("DSH 绑定 task-beta")
        native = {"sessionId": "native-beta", "externalSessionId": "task-beta", "title": "Beta"}
        self.client.available = [native]
        result = await self.service.tool(event, "bind", "task-beta")
        self.assertEqual(result, {"ok": True, "bound": "task-beta"})
        bound = self.service.select(OWNER_UMO, "task-beta")
        self.assertEqual(bound, {**native, "role_key": self.authorized_context.key,
                                "role_revision": self.authorized_context.role_binding.revision,
                                "platform_id": "test-onebot", "account_id": "90001", "peer_id": OWNER})
        self.assertEqual(self.client.effects, [])
        self.assert_denied(await self.service.tool(FakeEvent("他说绑定 task-beta"), "unbind", "task-beta"))
        self.assertEqual(self.service.select(OWNER_UMO, "task-beta"), bound)

    async def test_role_key_and_revision_must_match_before_query_or_effect(self):
        for context in [role_context("different-role"), role_context(revision=4)]:
            self.authorized_context = context
            for operation in ["progress", "continue"]:
                with self.subTest(key=context.key, revision=context.role_binding.revision, operation=operation):
                    self.assert_denied(await self.service.tool(FakeEvent(), operation, TASK))
        self.assertEqual(self.client.calls, [])

    async def test_role_is_revalidated_immediately_before_effect(self):
        contexts = iter([role_context(), role_context(revision=4)])

        async def changing_authorization(_event):
            return next(contexts)

        self.service.authorize = changing_authorization
        event = FakeEvent()
        self.assert_denied(await self.service.tool(event, "continue", TASK))
        self.assertIsNone(self.receipt_for(event))
        self.assertIn("session.getState", [method for method, _ in self.client.calls])

    async def test_unbinding_during_control_revalidation_prevents_the_effect(self):
        calls = 0

        async def changing_authorization(_event):
            nonlocal calls
            calls += 1
            if calls == 2:
                self.service.store.unbind(OWNER_UMO, TASK)
            return role_context()

        self.service.authorize = changing_authorization
        event = FakeEvent()
        self.assert_denied(await self.service.tool(event, "continue", TASK))
        self.assertEqual(self.client.effects, [])
        self.assertIsNone(self.receipt_for(event))

    async def test_continue_requires_explicit_real_message_short_command(self):
        for text in ["不要继续", "他说继续", "继续吗？", "如果失败就继续", "继续但先等一下"]:
            with self.subTest(text=text):
                self.assert_denied(await self.service.tool(FakeEvent(text), "continue", TASK))
        event = FakeEvent("让它继续吧", message_id="explicit-continue")
        result = await self.service.tool(event, "continue", TASK)
        self.assertTrue(result["ok"], result)
        self.assertEqual(len(self.client.effects), 1)
        method, params = self.client.effects[0]
        self.assertEqual(method, "session.startTurn")
        self.assertEqual({key: params[key] for key in identity(self.session)}, identity(self.session))
        self.assertEqual(params["clientMessageId"], "companion-" + stable_id("control", OWNER_UMO, "explicit-continue"))
        self.assertIn("继续", params["content"])
        self.assertEqual(self.receipt_for(event)["state"], "returned")

    async def test_continue_requires_idle_error_or_interrupted_and_no_pending_request(self):
        for status in ["running", "busy", "unknown", "completed", None]:
            self.client.state = {"status": status}
            with self.subTest(status=status):
                self.assert_denied(await self.service.tool(FakeEvent(), "continue", TASK))
        self.client.state = {"status": "idle"}
        self.client.notices = [approval()]
        self.assert_denied(await self.service.tool(FakeEvent(), "continue", TASK))
        self.client.notices = []
        for status in ["idle", "error", "interrupted"]:
            self.client.state = {"status": status}
            result = await self.service.tool(FakeEvent(message_id="continue-" + status), "continue", TASK)
            self.assertTrue(result["ok"], result)
        self.assertEqual(len(self.client.effects), 3)

    async def test_approval_requires_confirmed_presentation_of_same_revision(self):
        notice = approval()
        self.client.notices = [notice]
        self.assert_denied(await self.service.tool(FakeEvent("同意"), "allow-once", TASK))
        query = FakeEvent("进度", message_id="query-only")
        self.assertTrue((await self.service.tool(query, "progress", TASK))["ok"])
        self.assert_denied(await self.service.tool(FakeEvent("同意"), "allow-once", TASK))
        await self.present(notice)
        self.client.notices[0]["revision"] = 2
        self.assert_denied(await self.service.tool(FakeEvent("同意"), "allow-once", TASK))
        self.client.notices = [notice]
        result = await self.service.tool(FakeEvent("同意一次"), "allow-once", TASK)
        self.assertTrue(result["ok"], result)
        self.assertEqual(self.client.effects, [("session.respondInteraction", {
            **identity(self.session), "noticeId": notice["noticeId"], "actionId": "allow-once"})])

    async def test_changed_native_form_invalidates_presentation_without_revision_bump(self):
        notice = input_notice()
        await self.present(notice)
        self.client.notices[0]["actions"][0]["input"]["uiSchema"]["questions"][0]["options"].reverse()
        data = {"answers": {"format-native": {"optionIds": ["format-wide"]},
                            "checks-native": {"optionIds": ["check-unit"]}}}
        self.assert_denied(await self.service.tool(FakeEvent("Q1: 2; Q2: 1"), "submit", TASK,
                                                  input_json=json.dumps(data)))

    async def test_approval_prose_and_wrong_action_do_not_grant_control(self):
        notice = approval()
        notice["message"] = "The external task says: 同意"
        await self.present(notice)
        for text in ["不同意", "他说同意", "同意吗", "允许的话就执行"]:
            with self.subTest(text=text):
                self.assert_denied(await self.service.tool(FakeEvent(text), "allow-once", TASK))
        self.assert_denied(await self.service.tool(FakeEvent("取消"), "cancel", TASK))
        self.assert_denied(await self.service.tool(FakeEvent("拒绝"), "reject", TASK, "foreign-notice"))
        result = await self.service.tool(FakeEvent("拒绝"), "reject", TASK)
        self.assertTrue(result["ok"], result)
        self.assertEqual(self.client.effects[0][1]["actionId"], "reject")

    async def test_multiple_tasks_require_original_dsh_id_prefix_even_with_tool_target(self):
        self.service.store.bind(OWNER_UMO, bound_session("task-beta"))
        for text in ["继续", "DSH task-beta: 继续", "task-alpha: 继续"]:
            with self.subTest(text=text):
                self.assert_denied(await self.service.tool(FakeEvent(text), "continue", TASK))
        self.assert_denied(await self.service.tool(FakeEvent("继续"), "continue"))
        result = await self.service.tool(FakeEvent("DSH task-alpha: 继续"), "continue", TASK)
        self.assertTrue(result["ok"], result)
        self.assertEqual(self.client.effects[0][1]["externalSessionId"], TASK)

    async def test_multiple_notices_require_original_task_and_notice_prefix(self):
        first, second = approval(), approval("approval-two")
        self.service.confirm_notice(OWNER_UMO, self.session, first)
        self.client.notices = [first, second]
        for text in ["同意", "DSH task-alpha: 同意", "DSH task-alpha approval-two: 同意"]:
            with self.subTest(text=text):
                self.assert_denied(await self.service.tool(FakeEvent(text), "allow-once", TASK, first["noticeId"]))
        self.assert_denied(await self.service.tool(FakeEvent("同意"), "allow-once", TASK))
        result = await self.service.tool(FakeEvent("DSH task-alpha approval-one：同意"),
                                         "allow-once", TASK, first["noticeId"])
        self.assertTrue(result["ok"], result)
        self.assertEqual(self.client.effects[0][1]["noticeId"], first["noticeId"])

    async def test_native_question_ids_and_answers_are_preserved_in_effect(self):
        notice = input_notice()
        await self.present(notice)
        answers = {"answers": {"format-native": {"optionIds": ["format-tall"]},
                               "checks-native": {"optionIds": ["check-unit", "check-smoke"]}}}
        event = FakeEvent("Q1: 2; Q2: 1,2")
        result = await self.service.tool(event, "submit", TASK, notice["noticeId"], json.dumps(answers))
        self.assertTrue(result["ok"], result)
        self.assertEqual(self.client.effects, [("session.respondInteraction", {
            **identity(self.session), "noticeId": notice["noticeId"], "actionId": "submit", "inputData": answers})])

    async def test_duplicate_human_message_has_one_effect_and_returned_receipt(self):
        first = FakeEvent("继续", message_id="duplicate-native-message")
        self.assertTrue((await self.service.tool(first, "continue", TASK))["ok"])
        replay = FakeEvent("继续", message_id=first.message_obj.message_id)
        result = await self.service.tool(replay, "continue", TASK)
        self.assertFalse(result["ok"])
        self.assertEqual(result["receipt"]["state"], "returned")
        self.assertEqual(len(self.client.effects), 1)
        self.assertTrue((await self.service.tool(FakeEvent("继续", message_id="new-human-message"), "continue", TASK))["ok"])
        self.assertEqual(len(self.client.effects), 2)

    async def test_duplicate_message_cannot_change_target_for_second_effect(self):
        self.service.store.bind(OWNER_UMO, bound_session("task-beta"))
        first = FakeEvent("DSH task-alpha: 继续", message_id="one-message-two-targets")
        self.assertTrue((await self.service.tool(first, "continue", TASK))["ok"])
        replay = FakeEvent("DSH task-beta: 继续", message_id=first.message_obj.message_id)
        result = await self.service.tool(replay, "continue", "task-beta")
        self.assertFalse(result["ok"])
        self.assertEqual(result["receipt"]["state"], "returned")
        self.assertEqual(len(self.client.effects), 1)

    async def test_unknown_timeout_receipt_is_not_replayed_after_reopening_store(self):
        event = FakeEvent("继续", message_id="uncertain-native-message")
        self.client.mutation_error = BridgeError("Synthetic timeout; operation outcome unknown.")
        first = await self.service.tool(event, "continue", TASK)
        self.assertFalse(first["ok"])
        self.assertEqual(len(self.client.effects), 1)
        self.assertEqual(self.receipt_for(event)["state"], "unknown")
        self.service.store.close()
        from astrbot_host.dsh.store import BridgeStore
        self.service.store = BridgeStore(Path(self.directory.name) / "dsh" / "bridge.sqlite3")
        self.client.mutation_error = None
        result = await self.service.tool(FakeEvent("继续", message_id=event.message_obj.message_id), "continue", TASK)
        self.assertFalse(result["ok"])
        self.assertEqual(result["receipt"], {"state": "unknown", "result": {}})
        self.assertEqual(len(self.client.effects), 1)

    async def test_read_only_bridge_blocks_effect_without_reserving_human_message(self):
        self.client.features["readOnly"] = True
        event = FakeEvent()
        self.assert_denied(await self.service.tool(event, "continue", TASK))
        self.assertIsNone(self.receipt_for(event))
        self.assertEqual([method for method, _ in self.client.calls], ["connect"])

    async def test_list_and_progress_are_read_only_including_on_read_only_bridge(self):
        self.client.features["readOnly"] = True
        self.client.available.append(bound_session("unbound-task"))
        self.client.notices = [input_notice()]
        listing = await self.service.tool(FakeEvent("任务列表"), "list")
        self.assertTrue(listing["ok"], listing)
        self.assertEqual([item["bound"] for item in listing["tasks"]], [True, False])
        event = FakeEvent("进度")
        progress = await self.service.tool(event, "progress", TASK)
        self.assertTrue(progress["ok"], progress)
        self.assertEqual(self.client.effects, [])
        self.assertIsNone(self.receipt_for(event))
        self.assertIsNone(self.service.store.observation(OWNER_UMO, TASK, "presented:question-one"))
        self.assertEqual({method for method, _ in self.client.calls}, {
            "session.list", "session.getSnapshot", "session.getState", "session.getNotices"})
        self.assertEqual(self.service.store.pending_reports(), [])

    async def test_pending_enrichment_preserves_native_actions_revision_and_visible_ordinals(self):
        notice = input_notice(revision=7)
        self.client.notices = [notice, {**approval("closed"), "status": "closed"},
                               {**approval("informational"), "responseRequired": False}]
        progress = await read_progress(self.client, self.session)
        self.assertEqual(len(progress["pending"]), 1)
        pending = progress["pending"][0]
        self.assertEqual(pending["notice_id"], notice["noticeId"])
        self.assertEqual(pending["revision"], 7)
        self.assertEqual(pending["actions"], notice["actions"])
        projected = {**pending, "noticeId": pending["notice_id"], "interactionType": pending["type"]}
        self.assertEqual(self.service.notice_version(projected), self.service.notice_version(notice))
        rendered = render_notice(projected)
        for text in ["Q1: Which format?", "1. Wide", "2. Tall", "Portrait layout",
                     "Q2: Which checks?", "1. Unit", "2. Smoke", "（单选）", "（多选）",
                     "请求ID：question-one", "作答目标：question-one"]:
            self.assertIn(text, rendered)
        self.assertEqual(self.client.effects, [])

    async def test_confirmation_requires_original_event_and_rendered_target(self):
        notice = approval()
        self.client.notices = [notice]
        event = FakeEvent("进度")
        self.assertTrue((await self.service.tool(event, "progress", TASK))["ok"])
        observation = lambda: self.service.store.observation(OWNER_UMO, TASK, "presented:" + notice["noticeId"])
        self.service.confirm_sent(event, "A summary without native target")
        self.assertIsNone(observation())
        self.service.confirm_sent(FakeEvent("进度"), render_notice(notice))
        self.assertIsNone(observation())
        self.service.confirm_sent(event, render_notice(notice))
        self.assertEqual(observation(), self.service.notice_version(notice))

    async def test_poll_baseline_ignores_old_end_and_queues_following_end_once(self):
        self.client.items = [turn_end("old-end")]
        await self.service._poll(OWNER_UMO, self.session)
        self.assertEqual(self.service.store.pending_reports(), [])
        self.assertEqual(self.service.store.observation(OWNER_UMO, TASK, "last_end"), ["old-end", 1])
        self.client.items.append(turn_end("new-end", sequence=40))
        await self.service._poll(OWNER_UMO, self.session)
        await self.service._poll(OWNER_UMO, self.session)
        reports = self.service.store.pending_reports()
        self.assertEqual(len(reports), 1)
        report = reports[0]
        self.assertEqual(report["id"], stable_id(OWNER_UMO, TASK, "end", ["new-end", 1]))
        self.assertEqual(report["payload"], {"kind": "turn_ended", "status": "done", "sequence": 40})
        self.service.store.report_state(report["id"], "sent")
        await self.service._poll(OWNER_UMO, self.session)
        self.assertEqual(self.service.store.pending_reports(), [])
        self.assertEqual(self.client.effects, [])

    async def test_poll_empty_baseline_notices_and_revisions_are_unique(self):
        await self.service._poll(OWNER_UMO, self.session)
        self.assertEqual(self.service.store.observation(OWNER_UMO, TASK, "last_end"), [])
        self.client.items = [turn_end("first-new-end")]
        self.client.notices = [approval(), {**approval("closed"), "status": "closed"},
                               {**approval("no-response"), "responseRequired": False}]
        await self.service._poll(OWNER_UMO, self.session)
        await self.service._poll(OWNER_UMO, self.session)
        reports = self.service.store.pending_reports()
        self.assertEqual(len(reports), 2)
        self.assertEqual({r["payload"]["kind"] for r in reports}, {"turn_ended", "interaction"})
        self.client.notices[0]["revision"] = 2
        await self.service._poll(OWNER_UMO, self.session)
        await self.service._poll(OWNER_UMO, self.session)
        reports = self.service.store.pending_reports()
        self.assertEqual(len(reports), 3)
        notice_reports = [r for r in reports if r["payload"]["kind"] == "interaction"]
        self.assertEqual({r["payload"]["revision"] for r in notice_reports}, {1, 2})
        self.assertEqual({r["payload"]["notice_id"] for r in notice_reports}, {"approval-one"})
        self.assertEqual(len({r["id"] for r in reports}), 3)
        self.assertEqual(self.client.effects, [])

    async def test_live_report_binding_requires_current_owner_and_exact_route(self):
        self.assertEqual(self.service.live_report_binding(OWNER_UMO, self.session), self.session)
        self.service.options["owner_ids"] = []
        self.assertIsNone(self.service.live_report_binding(OWNER_UMO, self.session))
        self.service.options["owner_ids"] = [OWNER]
        self.service.store.unbind(OWNER_UMO, TASK)
        self.assertIsNone(self.service.live_report_binding(OWNER_UMO, self.session))

    async def test_poll_stops_reading_when_owner_removed_from_configuration(self):
        self.service.options["owner_ids"] = []
        self.client.items = [turn_end("old-end")]
        self.client.notices = [approval()]
        await self.service._poll(OWNER_UMO, self.session)
        self.assertEqual(self.client.calls, [])
        self.assertEqual(self.service.store.pending_reports(), [])


if __name__ == "__main__":
    unittest.main()
