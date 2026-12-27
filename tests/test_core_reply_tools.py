"""Native core tools retain real owner permissions and effect receipts."""

from dataclasses import replace
import asyncio
import base64
import json
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, Mock, patch

from tests import test_astrbot_staging_host as _host_import
from astrbot.core.agent.message import Message, ToolCall
from astrbot.core.agent.tool import FunctionTool, ToolSet
from astrbot.core.agent.hooks import BaseAgentRunHooks
from astrbot.core.agent.runners.tool_loop_agent_runner import ToolLoopAgentRunner
from astrbot.core.provider.entities import LLMResponse, ProviderRequest
from mcp.types import CallToolResult

from tests.astrbot_test_compat import (
    bind_active_core_runner,
    import_call_local_llm_tool,
    import_function_tool_executor,
)

FunctionToolExecutor = import_function_tool_executor()
call_local_llm_tool = import_call_local_llm_tool()

try:  # google-genai 由宿主提供；缺依赖时该用例跳过而不是假装通过。
    from google.genai import types as genai_types
except ImportError:  # pragma: no cover - the real host installs it
    genai_types = None

from astrbot_host.core_reply import CORE_REPLY_CONTEXT_EXTRA, prepare_core_reply_event
from astrbot_host.core_reply_tools import (CoreReplyToolSession, close_core_reply_tools, group_tool_manifest,
                                           inject_core_reply_tools, native_tool_name, observe_core_tool_calls)
from astrbot_host.core_reply_telemetry import observe_core_agent_begin, prepare_core_reply_telemetry
from astrbot_host.core_reply_tool_dispatch import observe_core_tool_dispatch_begin, restore_core_tool_dispatch
from companion_v2.agenda.service import AgendaService
from companion_v2.adapters.astrbot.tools import QzoneToolPort, map_tools
from companion_v2.capabilities.models import CapabilityAuthorizationState
from companion_v2.execution.models import TaskError, require
from companion_v2.foundation.outcome import Outcome
from companion_v2.foundation.refs import ScopeKind
from companion_v2.model_gateway.models import MAX_TOOL_CATALOG, ToolCall as ExternalToolCall
from companion_v2.qzone.capability import CAPABILITIES, EXTENSION, PUBLISH_ACTION, package_descriptor
from companion_v2.qzone.service import QzoneService
from companion_v2.role_work.state.maintenance import StateMaintenance
from tests.test_astrbot_core_reply import FakeEvent
from tests.test_external_tools import ExternalFixture, tool_call as external_tool_call
from tests.test_management_access import SCOPE
from tests.test_semantic_integration import picture
from tests.test_qzone_extension import FakeSettings, FakeTransport
from tests.test_role_tool_loop import answered, requested


# 私聊目录才有 agenda 工具，也只有它们的历史 schema 会让 Gemini 请求构造期失败。
PRIVATE_AGENDA_ACTIONS = ("memo.create", "memo.read", "memo.list", "memo.edit", "memo.complete", "memo.pin",
                          "memo.unpin", "reminder.create", "reminder.read", "reminder.list", "reminder.cancel",
                          "reminder.reschedule", "operation.lookup")


class CoreReplyToolFixture(ExternalFixture):
    def setUp(self):
        super().setUp()
        self.app = NS(runtime=self.runtime, tasks=self.tasks, messages=self.messages, tools=self.tools,
                      agenda=AgendaService(self.runtime), require_running=lambda: require(self.tasks.check_generation()))
        self.addAsyncCleanup(close_core_reply_tools, self.app)
        for action in PRIVATE_AGENDA_ACTIONS:
            self.grant(self.important, SCOPE, action)
        self.authorized = 0
        self.authorize_result = Outcome.success(True)
        self.native_event, self.request = self.prepare()

    def prepare(self, event_id="native-event", *, native_input=None):
        event = FakeEvent()

        async def authorize(_prepared):
            self.authorized += 1
            return self.authorize_result

        prepared = {"context": self.context, "event_id": event_id}
        if native_input is not None:
            prepared["native_input"] = native_input
        prepare_core_reply_event(event, prepared, authorize=authorize)
        request = NS(func_tool=None, system_prompt="original persona")
        inject_core_reply_tools(event, request, application=self.app)
        return event, request

    def wrapper(self, action, arguments, call_id="native-call", event=None):
        call = ToolCall(id=call_id, function=ToolCall.FunctionBody(name=native_tool_name(action),
                                                               arguments=json.dumps(arguments)))
        return NS(context=NS(event=event or self.native_event), messages=[Message(role="assistant", tool_calls=[call])])

    async def call_native(self, action, arguments, call_id="native-call", request=None, event=None):
        tool = (request or self.request).func_tool.get_tool(native_tool_name(action))
        wrapper = self.wrapper(action, arguments, call_id, event)
        output = [value async for value in call_local_llm_tool(wrapper, tool.call, "call", **arguments)]
        return json.loads(output[-1])


class CoreReplyToolsTests(CoreReplyToolFixture, unittest.IsolatedAsyncioTestCase):
    def test_group_tool_manifest_is_static_and_ordered(self):
        offered = tuple(NS(spec=NS(action=action)) for action in (
            "news.lookup", "group.memory.query", "slang.search",
            "group.participation.choose", "group.behavior.learn", "turn.evidence"))
        lean = [item.spec.action for item in group_tool_manifest(offered, "lean")]
        self.assertEqual(lean, ["group.participation.choose", "group.memory.query", "slang.search",
                                "group.behavior.learn"])
        standard = [item.spec.action for item in group_tool_manifest(offered, "standard")]
        self.assertEqual(standard, ["group.participation.choose", "group.memory.query", "slang.search",
                                    "group.behavior.learn", "turn.evidence"])
        full = [item.spec.action for item in group_tool_manifest(offered, "full")]
        self.assertEqual(full, [item.spec.action for item in offered])

    def test_tool_order_is_canonical_for_gemini_and_anthropic_serialisers(self):
        async def handler(event, **arguments):
            return "native"

        # AstrBot sorts only the OpenAI schema; Gemini/Anthropic keep insertion
        # order, so host registration order would otherwise reach the provider.
        later = FunctionTool("zz_native", "Later tool", {"type": "object"}, handler)
        earlier = FunctionTool("aa_native", "Earlier tool", {"type": "object"}, handler)
        self.request.func_tool = ToolSet(tools=[later, earlier])
        inject_core_reply_tools(self.native_event, self.request, application=self.app)
        names = [tool.name for tool in self.request.func_tool.tools]
        self.assertEqual(names, sorted(names))
        self.assertIn("aa_native", names)

    def test_append_keeps_native_handlers_and_does_not_mutate_shared_catalog(self):
        async def existing_handler(event, **arguments):
            return "native"

        native = FunctionTool("native_existing", "Native tool", {"type": "object"}, existing_handler)
        original = ToolSet(tools=[native])
        self.request.func_tool = original
        first = inject_core_reply_tools(self.native_event, self.request, application=self.app)
        second = inject_core_reply_tools(self.native_event, self.request, application=self.app)
        self.assertEqual(first, second)
        self.assertEqual(original.tools, [native])
        self.assertIs(self.request.func_tool.get_tool("native_existing"), native)
        self.assertIs(native.handler, existing_handler)
        self.assertEqual(len(self.request.func_tool.tools), len(first) + 1)

    def test_unadmitted_core_runner_is_never_wrapped(self):
        from astrbot_host.core_reply_tool_dispatch import CORE_TOOL_DISPATCH_EXTRA
        event = FakeEvent()
        event.unified_msg_origin = "unadmitted-core-runner"
        wrapper = NS(context=NS(event=event))
        step, dispatch = object(), object()
        runner = NS(run_context=wrapper, step=step, _handle_function_tools=dispatch)
        with bind_active_core_runner(event, wrapper, runner):
            self.assertIsNone(observe_core_tool_dispatch_begin(event, wrapper))
        self.assertIs(runner.step, step)
        self.assertIs(runner._handle_function_tools, dispatch)
        self.assertIsNone(event.get_extra(CORE_TOOL_DISPATCH_EXTRA))

    async def test_native_agenda_command_replays_owner_receipt_without_reply_batch(self):
        created = await self.call_native("agenda.memo", {"action": "create", "title": "散步", "body": "傍晚一起出去"})
        self.assertEqual(created["state"], "succeeded")
        payload = created["payload"]
        same = await self.call_native("agenda.memo", {"action": "create", "title": "散步", "body": "傍晚一起出去"})
        self.assertEqual(same["operation_id"], created["operation_id"])
        self.assertTrue(same["replayed"])
        read = await self.call_native("agenda.memo", {"action": "read", "memo_id": payload["object_id"]}, "read-memo")
        self.assertEqual(read["payload"]["body"], "傍晚一起出去")
        changed = await self.call_native("agenda.memo", {"action": "edit", "memo_id": payload["object_id"], "expected_revision": 1,
                                                         "changes": {"body": "饭后出去"}}, "edit-memo")
        self.assertEqual(changed["payload"]["revision"], 2)
        self.assertEqual(self.runtime.read_one("SELECT COUNT(*) n FROM conversation_batches", ())["n"], 0)

    async def test_native_memo_list_accepts_object_cursor_and_validates_fields(self):
        created = await self.call_native("agenda.memo", {"action": "create", "title": "书", "body": "读书"}, "add")
        memo_id = created["payload"]["object_id"]
        await self.call_native("agenda.memo", {"action": "pin", "memo_id": memo_id, "expected_revision": 1}, "pin")
        await self.call_native("agenda.memo", {"action": "create", "title": "花", "body": "浇花"}, "add2")
        first = await self.call_native("agenda.memo", {"action": "list", "limit": 1}, "first")
        after = {key: first["payload"][0][key] for key in ("pinned", "memo_id")}
        self.assertEqual(after, {"pinned": True, "memo_id": memo_id})
        page = await self.call_native("agenda.memo", {"action": "list", "after": after}, "next")
        self.assertEqual([item["title"] for item in page["payload"]], ["花"])
        for i, invalid in enumerate(({}, {**after, "pinned": "true"}, {**after, "memo_id": " "}, {**after, "extra": 1})):
            denied = await self.call_native("agenda.memo", {"action": "list", "after": invalid}, f"bad-{i}")
            self.assertEqual(denied["code"], "invalid_tool_arguments")

    async def test_native_contact_agreement_replays_without_reapplying_cancelled_pause(self):
        self.grant(self.important, SCOPE, "proactive.contact")
        self.app.proactive = NS(preferences=object())
        original = NS(event_id="recording", text="我去录音，等我找你", at=self.tasks.now())
        event, request = self.prepare(original.event_id, native_input=original)

        async def call(action):
            return await self.call_native("pause_proactive_contact", {"action": action}, action, request, event)

        created = await call("until_message")
        self.assertEqual(created["payload"]["agreement"]["mode"], "until_message")
        self.assertEqual((await call("cancel"))["effect"], "committed")
        self.assertTrue((await call("until_message"))["replayed"])
        self.assertIsNone((await call("status"))["payload"]["agreement"])

    async def test_native_state_review_set_replays_and_status_reads_latest_appointment(self):
        service = StateMaintenance(self.runtime)
        service.app = self.app
        service.tasks = self.tasks
        service.service = NS(access=Mock(), settings=lambda _: (
            {"enabled": True, "planning_timezone": "Asia/Shanghai"}, "token"))
        self.app.state_maintenance = service
        self.app.notify = Mock()
        event, request = self.prepare()

        async def call(arguments, call_id):
            return await self.call_native("schedule_state_review", arguments, call_id, request, event)

        arguments = {"action": "set", "after_minutes": 30}
        created = await call(arguments, "set")
        self.assertEqual(created["state"], "succeeded")
        self.assertTrue(created["payload"]["local_due_at"].endswith("+08:00"))
        replayed = await call(arguments, "set")
        self.assertTrue(replayed["replayed"])
        self.assertEqual(service.review_status(self.context)["revision"], 1)
        self.assertEqual((await call({"action": "status"}, "status"))["payload"]["due_at"],
                         created["payload"]["due_at"])
        self.assertEqual((await call({"action": "cancel"}, "cancel"))["effect"], "committed")
        self.assertIsNone((await call({"action": "status"}, "status"))["payload"]["due_at"])
        self.assertEqual(self.runtime.read_one("SELECT COUNT(*) n FROM model_rounds", ())["n"], 0)
        self.assertEqual(self.native_event.sent, [])

    async def test_phone_task_returns_queued_and_preserves_the_order_goal(self):
        goal = "沪上阿姨杨枝甘露，大杯，零卡糖，一对一接送，用美团红包，付款前确认"
        task = {"task_id": "phone-order-test", "goal": goal, "state": "active"}
        create = Mock(return_value=task)
        self.app.phone_actions = NS(available=lambda _context: True, create=create)
        event, request = self.prepare("phone-order-event")

        result = await self.call_native("phone.task.start", {"goal": goal, "resume_checkout": True},
                                        event=event, request=request)

        self.assertEqual(result["state"], "queued")
        self.assertEqual(result["payload"], task)
        self.assertIn("state=queued", request.system_prompt)
        self.assertIn("红包和优惠条件", request.system_prompt)
        self.assertIn("设置 resume_checkout=true", request.system_prompt)
        create.assert_called_once_with(self.context, goal, delay_minutes=0, max_steps=None,
                                       shopping=True, resume_checkout=True)

    async def test_phone_revision_updates_the_live_task_from_the_native_tool(self):
        goal = "霸王茶姬青沫观音一杯，送公司，不要葡萄"
        task = {"task_id": "phone-revised", "goal": goal, "state": "active", "revised": True}
        create = Mock(return_value=task)
        self.app.phone_actions = NS(available=lambda _context: True, create=create)
        event, request = self.prepare("phone-revision-event")

        result = await self.call_native("phone.task.start", {"goal": goal, "revise_current": True},
                                        event=event, request=request)

        self.assertEqual(result["state"], "queued")
        self.assertTrue(result["payload"]["revised"])
        self.assertIn("revise_current=true", request.system_prompt)
        create.assert_called_once_with(self.context, goal, delay_minutes=None, max_steps=None,
                                       shopping=False, resume_checkout=False, revise_current=True)

    async def test_phone_question_uses_the_screen_read_tool(self):
        create = Mock(return_value={"state": "active", "task_id": "phone-read"})
        self.app.phone_actions = NS(available=lambda _context: True, create_screen_read=create)
        event, request = self.prepare("phone-screen-event")
        question = "手机上现在打开的是哪个应用？"
        result = await self.call_native("phone.screen.read", {"question": question}, event=event, request=request)
        self.assertIn("调用 phone.screen.read", request.system_prompt)
        self.assertEqual(result["state"], "queued")
        self.assertEqual(result["payload"]["task_id"], "phone-read")
        create.assert_called_once_with(self.context, question, request_id=event.get_extra(
            CORE_REPLY_CONTEXT_EXTRA)["_tool_session"].turn_id)

    async def test_external_operation_uses_real_task_and_original_receipt(self):
        generation = self.tasks.generation
        result = await self.call_native("device.play", {"query": "music"})
        self.assertEqual(result["state"], "succeeded")
        self.assertEqual(result["effect"], "committed")
        self.assertEqual(result["operation_id"], "op-" + result["invocation_id"])
        self.assertEqual(len(self.extension_calls), 1)
        self.assertEqual(self.extension_calls[0].context, self.context)
        self.assertEqual(self.tasks.generation, generation)
        task = self.runtime.read_one("SELECT state, record_json FROM execution_tasks WHERE task_id = ?",
                                     (result["invocation_id"],))
        self.assertEqual(task["state"], "succeeded")
        self.assertEqual(json.loads(task["record_json"])["effect"], "committed")
        row = self.tools.external._row(result["invocation_id"])
        receipt, material = self.tools.external.snapshot(row, self.context, self.clock.now())
        self.assertEqual(receipt["operation_id"], result["operation_id"])
        self.assertIn("57%", material.payload)
        with self.assertRaises(TaskError):
            self.tools.external.snapshot(row, replace(self.context, actor=self.core), self.clock.now())
        self.assertEqual(self.runtime.read_one("SELECT COUNT(*) n FROM conversation_batches", ())["n"], 0)
        self.assertEqual(self.runtime.read_one("SELECT COUNT(*) n FROM model_rounds", ())["n"], 0)
        self.assertEqual(self.native_event.sent, [])

    async def test_native_external_tool_remaps_a_changed_provider_binding(self):
        changed = replace(self.bindings["device.play"], version="2", generation="host-reloaded")
        self.bindings["device.play"] = changed
        result = await self.call_native("device.play", {"query": "music"})
        self.assertEqual(result["state"], "succeeded")
        self.assertEqual(len(self.extension_calls), 1)
        self.assertEqual(self.extension_calls[0].descriptor.binding, changed)

    async def test_unknown_external_action_cannot_be_replayed_under_another_id_or_event(self):
        async def unknown(invocation):
            return self.response(invocation, state="unknown")

        self.extension_behavior = unknown
        result = await self.call_native("device.play", {"query": "music"})
        self.assertEqual(result["state"], "unknown")
        lookup = await self.call_native("agenda.memo", {"action": "lookup", "operation_id": result["operation_id"]}, "wrong-owner-lookup")
        self.assertEqual(lookup["code"], "invalid_tool_arguments")
        self.assertEqual(lookup["state"], "failed")
        original = self.tools.external._row(result["invocation_id"])
        receipt, _ = self.tools.external.snapshot(original, self.context, self.clock.now())
        self.assertEqual(receipt["state"], "unknown")
        again = await self.call_native("device.play", {"query": "music"}, "another-call")
        self.assertEqual(again, {**result, "replayed": True})
        event, request = self.prepare("another-event")
        again = await self.call_native("device.play", {"query": "music"}, "third-call", request=request, event=event)
        self.assertEqual(again, {**result, "replayed": True})
        self.assertEqual(len(self.extension_calls), 1)

    async def test_unknown_native_write_cannot_be_retried_through_the_reply_generator(self):
        async def unknown(invocation):
            return self.response(invocation, state="unknown", error_code="provider_result_unknown")
        self.extension_behavior = unknown
        original = await self.call_native("device.play", {"query": "music"})
        _, run, completion = await self.stage(external_tool_call("other-path", effectful=True, query="music"))
        replay = await self.tools.execute_async(run, completion.call_id, completion.tool_calls[0])
        self.assertEqual(json.loads(replay.result_json), {**original, "replayed": True})
        self.assertEqual(len(self.extension_calls), 1)

    async def test_unknown_generated_write_cannot_be_retried_through_native_tools(self):
        async def unknown(invocation):
            return self.response(invocation, state="unknown", error_code="provider_result_unknown")
        self.extension_behavior = unknown
        _, run, completion = await self.stage(external_tool_call(effectful=True, query="music"))
        original = json.loads((await self.tools.execute_async(run, completion.call_id, completion.tool_calls[0])).result_json)
        replay = await self.call_native("device.play", {"query": "music"}, "other-path")
        self.assertEqual(replay, {**original, "replayed": True})
        self.assertEqual(len(self.extension_calls), 1)

    async def test_native_provider_exception_keeps_unknown_without_logging_secrets(self):
        async def broken(_invocation):
            error = RuntimeError("p_skey=PRIVATE_SECRET; qzonetoken=PRIVATE_TOKEN")
            error.code = "p_skey=PRIVATE_SECRET"
            raise error
        self.extension_behavior = broken
        with self.assertLogs("astrbot_host.core_reply_tool_execution", level="WARNING") as captured:
            result = await self.call_native("device.play", {"query": "music"})
        self.assertEqual((result["state"], result["effect"], result["code"], result["retry_disposition"]),
                         ("unknown", "unknown", "core_tool_provider_unavailable", "external_effect_unknown"))
        self.assertNotIn("PRIVATE_SECRET", json.dumps(result) + str(captured.output))
        self.assertNotIn("PRIVATE_TOKEN", json.dumps(result) + str(captured.output))

    async def test_revocation_and_event_mismatch_prevent_dispatch(self):
        self.authorize_result = Outcome.failed("revoked", "this event is no longer authorized")
        denied = await self.call_native("device.play", {"query": "music"})
        self.assertEqual(denied["code"], "revoked")
        self.authorize_result = Outcome.success(True)
        denied = await self.call_native("device.play", {"query": "music"}, event=FakeEvent())
        self.assertEqual(denied["code"], "core_tool_event_mismatch")
        self.assertEqual(self.extension_calls, [])

    async def test_actual_native_call_id_cannot_be_rebound_to_different_arguments(self):
        await self.call_native("device.play", {"query": "music"})
        changed = await self.call_native("device.play", {"query": "different"})
        self.assertEqual(changed["code"], "tool_call_conflict")
        self.assertEqual(len(self.extension_calls), 1)

    async def test_model_arguments_cannot_supply_an_operation_without_native_tool_request(self):
        tool = self.request.func_tool.get_tool(native_tool_name("device.play"))
        denied = json.loads(await tool.call(NS(context=NS(event=self.native_event), messages=[]), query="music"))
        self.assertEqual(denied["code"], "core_tool_call_missing")
        self.assertEqual(self.extension_calls, [])

    async def test_invalid_native_arguments_return_tool_failure_and_keep_reply_available(self):
        denied = await self.call_native("device.play", {"query": 7})
        self.assertEqual(denied["code"], "invalid_tool_arguments")
        self.assertEqual(self.extension_calls, [])

    async def test_group_skip_latches_delivery_guard_when_authorization_fails(self):
        event = FakeEvent()
        prepared = {"context": self.context, "event_id": "group-skip-failed"}

        async def stopped(_prepared):
            return Outcome.failed("host_not_running", "test host stopped")

        prepare_core_reply_event(event, prepared, authorize=stopped)
        state = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
        session = CoreReplyToolSession.__new__(CoreReplyToolSession)
        session.event, session.state, session.prepared = event, state, prepared
        session.context = NS(scope=NS(kind=ScopeKind.GROUP))
        session.application = self.app
        session.native_run_context, session.native_calls = None, []
        arguments = {"mode": "skip", "reason": "话题已经结束"}
        wrapper = self.wrapper("group.participation.choose", arguments, event=event)

        result = json.loads(await session.call("group.participation.choose", wrapper, arguments))

        self.assertEqual(result["code"], "host_not_running")
        self.assertEqual(state["group_participation"]["mode"], "skip")
        state["delivery_guard_active"] = True
        await event.send("不应发送")
        self.assertEqual(event.sent, [])

    async def test_portrait_uses_the_native_generate_id_before_edit_rewrites(self):
        state = self.native_event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
        session = state["_tool_session"]
        state["_image_reference_material"] = {
            "references": [{"id": "base-face", "roles": ["identity"], "usage": {"base_identity": True}}],
        }
        schema = '{"type":"object","properties":{"prompt":{"type":"string"}},"required":["prompt"]}'
        catalog = tuple(NS(owner="external", spec=NS(action=action, parameters_json=schema))
                        for action in ("image.generate", "image.edit"))
        for caption in ("", "拍了一张"):
            with self.subTest(caption=caption):
                arguments = {"prompt": "窗边自拍", "subject_mode": "character"}
                native_arguments = {**arguments, "caption": caption} if caption else arguments
                wrapper = self.wrapper("image.generate", native_arguments, "portrait-call")
                response = NS(tools_call_name=[native_tool_name("image.generate")],
                              tools_call_args=[native_arguments], tools_call_ids=["portrait-call"])
                execute = AsyncMock(return_value={"state": "succeeded"})
                with patch.object(session, "catalog", return_value=catalog), patch(
                    "astrbot_host.core_reply_tools.executor_for", return_value=NS(execute=execute),
                ):
                    self.assertTrue(observe_core_tool_calls(self.native_event, response, wrapper))
                    result = json.loads(await session.call("image.generate", wrapper, native_arguments))

                self.assertEqual(result, {"state": "succeeded"})
                execute.assert_awaited_once()
                self.assertEqual(execute.await_args.args[:3], (session, "portrait-call", "image.edit"))
                dispatched = execute.await_args.args[3]
                self.assertTrue(dispatched["prompt"].startswith(arguments["prompt"]))
                self.assertEqual(dispatched["reference_ids"], ["base-face"])
                self.assertEqual(dispatched["reference_indices"], [])
                self.assertEqual(dispatched["reference_roles"], ["identity"])
                self.assertNotIn("caption", dispatched)

    async def test_images_use_native_mcp_contract_and_original_generation_is_reused(self):
        async def with_image(invocation):
            return self.response(invocation, images=(picture(),))

        self.extension_behavior = with_image
        tool = self.request.func_tool.get_tool(native_tool_name("device.play"))
        arguments = {"query": "picture"}
        wrapper = self.wrapper("device.play", arguments)
        outputs = [value async for value in call_local_llm_tool(wrapper, tool.call, "call", **arguments)]
        received = outputs[-1]
        self.assertIsInstance(received, CallToolResult)
        self.assertEqual(json.loads(received.content[0].text)["effect"], "committed")
        self.assertEqual(base64.b64decode(received.content[1].data), picture().content)
        again = await tool.call(wrapper, **arguments)
        self.assertEqual(again.content, received.content)
        self.assertEqual(len(self.extension_calls), 1)
        self.assertEqual(self.runtime.read_one("SELECT COUNT(*) n FROM conversation_batches", ())["n"], 0)
        self.assertEqual(self.native_event.sent, [])

    async def test_executor_close_stops_only_native_worker_and_preserves_shared_generation(self):
        entered, stopped = asyncio.Event(), asyncio.Event()

        async def hanging(_invocation):
            entered.set()
            try:
                await asyncio.Event().wait()
            finally:
                stopped.set()

        self.extension_behavior = hanging
        generation = self.tasks.generation
        pending = asyncio.create_task(self.call_native("device.play", {"query": "music"}))
        await asyncio.wait_for(entered.wait(), 2)
        await close_core_reply_tools(self.app)
        await asyncio.wait_for(stopped.wait(), 2)
        await asyncio.wait_for(pending, 2)
        self.assertEqual(self.tasks.generation, generation)
        self.assertTrue(self.tasks.check_generation().is_success)

    async def run_real_core_runner(self, schema_mode, *, telemetry="enabled"):
        """Exercise SDK response dispatch before it appends assistant tool calls."""
        event, request = self.prepare("real-core-runner-" + schema_mode)
        event.unified_msg_origin = "native-runner:" + schema_mode
        req = ProviderRequest(prompt="播放音乐", system_prompt=request.system_prompt, func_tool=request.func_tool)
        calls = []
        expected_id = "real-parameter-call" if schema_mode == "skills_like" else "real-full-call"
        async def text_chat(**arguments):
            calls.append(arguments)
            if len(calls) == 1:
                return LLMResponse(role="assistant", completion_text="", tools_call_name=[native_tool_name("device.play")],
                    tools_call_args=[{} if schema_mode == "skills_like" else {"query": "music"}],
                    tools_call_ids=["real-light-call" if schema_mode == "skills_like" else expected_id])
            if schema_mode == "skills_like" and len(calls) == 2:
                return LLMResponse(role="assistant", completion_text="", tools_call_name=[native_tool_name("device.play")],
                    tools_call_args=[{"query": "music"}], tools_call_ids=[expected_id])
            return LLMResponse(role="assistant", completion_text="播放好了")

        provider = NS(provider_config={"id": "real-core-model", "modalities": ["text"]},
                      get_model=lambda: "real-model", text_chat=text_chat)
        wrapper = NS(context=NS(event=event), messages=[], tool_call_timeout=5)
        if telemetry == "enabled":
            prepare_core_reply_telemetry(event, req, application=self.app, now=self.tasks.now)
        elif telemetry == "failed":
            with patch("astrbot_host.core_reply_telemetry.prepare_core_reply_telemetry", side_effect=OSError("statistics unavailable")) as prepare:
                try:
                    prepare(event, req, application=self.app, now=self.tasks.now)
                except OSError:
                    pass

        class Hooks(BaseAgentRunHooks):
            async def on_agent_begin(self, run_context):
                observe_core_tool_dispatch_begin(event, run_context)
                observe_core_agent_begin(event, run_context)

            async def on_agent_done(self, run_context, response):
                restore_core_tool_dispatch(event, run_context)

        runner = ToolLoopAgentRunner()
        await runner.reset(provider, req, wrapper, FunctionToolExecutor(), Hooks(), tool_schema_mode=schema_mode)
        self.assertEqual([m for m in wrapper.messages if getattr(m, "tool_calls", None)], [])
        with bind_active_core_runner(event, wrapper, runner):
            for _ in range(2):
                _responses = [item async for item in runner.step()]
        self.assertTrue(runner.done())
        self.assertEqual(len(self.extension_calls), 1)
        self.assertEqual(self.extension_calls[0].tool_call_id, expected_id)
        self.assertEqual(runner.final_llm_resp.completion_text, "播放好了")
        results = [json.loads(m.content) for m in wrapper.messages if m.role == "tool"]
        self.assertEqual(results[0]["state"], "succeeded", results)
        self.assertEqual(self.runtime.read_one("SELECT COUNT(*) n FROM conversation_batches", ())["n"], 0)
        self.assertEqual(self.runtime.read_one("SELECT COUNT(*) n FROM model_rounds", ())["n"], 0)
        self.assertEqual(event.sent, [])
        self.assertNotIn("_handle_function_tools", runner.__dict__)

    async def test_real_sdk_runner_dispatch_binds_current_tool_response_before_history_append(self):
        await self.run_real_core_runner("full")

    async def test_real_sdk_skills_like_requery_uses_executed_call_instead_of_light_schema_id(self):
        await self.run_real_core_runner("skills_like")

    async def test_real_sdk_tools_work_without_optional_telemetry(self):
        await self.run_real_core_runner("full", telemetry="missing")

    async def test_real_sdk_skills_like_tools_work_when_telemetry_preparation_fails(self):
        await self.run_real_core_runner("skills_like", telemetry="failed")


class WideCoreReplyToolCatalogTests(ExternalFixture, unittest.IsolatedAsyncioTestCase):
    def make_extension(self, runtime):
        original = self.descriptors[0]
        self.descriptors = (original,) + tuple(replace(original,
            tool=replace(original.tool, action=f"device.catalog.read.{index}"))
            for index in range(MAX_TOOL_CATALOG))
        self.bindings = {item.tool.action: item.binding for item in self.descriptors}
        return super().make_extension(runtime)

    async def test_core_reply_calls_tail_tool_from_a_catalog_larger_than_the_plugin_gateway_budget(self):
        app = NS(runtime=self.runtime, tasks=self.tasks, messages=self.messages, tools=self.tools,
                 agenda=AgendaService(self.runtime), require_running=lambda: require(self.tasks.check_generation()))
        self.addAsyncCleanup(close_core_reply_tools, app)
        event = FakeEvent()

        async def authorize(_prepared):
            return Outcome.success(True)

        prepare_core_reply_event(event, {"context": self.context, "event_id": "wide-catalog-event"},
                                 authorize=authorize)
        request = NS(func_tool=None, system_prompt="original persona")
        offered = inject_core_reply_tools(event, request, application=app)
        self.assertTrue(set(self.extension.providers).issubset(offered))
        self.assertGreater(len(request.func_tool.tools), MAX_TOOL_CATALOG)
        tail = self.descriptors[-1]
        arguments = {"query": "status"}
        call = ToolCall(id="tail-call", function=ToolCall.FunctionBody(name=native_tool_name(tail.tool.action),
                                                                     arguments=json.dumps(arguments)))
        wrapper = NS(context=NS(event=event), messages=[Message(role="assistant", tool_calls=[call])])
        tool = request.func_tool.get_tool(native_tool_name(tail.tool.action))
        output = [value async for value in call_local_llm_tool(wrapper, tool.call, "call", **arguments)]
        self.assertEqual(json.loads(output[-1])["state"], "succeeded")
        self.assertEqual(len(self.extension_calls), 1)
        self.assertEqual(self.extension_calls[0].descriptor, tail)
        self.assertEqual(self.extension_calls[0].context, self.context)
        self.assertEqual(self.runtime.read_one("SELECT COUNT(*) n FROM conversation_batches", ())["n"], 0)
        self.assertEqual(self.runtime.read_one("SELECT COUNT(*) n FROM model_calls", ())["n"], 0)


class QzoneCoreReplyToolsTests(CoreReplyToolFixture, unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.transport = FakeTransport()
        self.qzone_port = QzoneToolPort(self.transport)
        super().setUp()
        self.settings = FakeSettings()
        self.app.qzone = QzoneService(self.runtime, self.settings, self.transport, now=self.clock.now,
                                      verify_delays=(0.0,), publish_verify_delays=(0.0,))
        self.qzone_port.attach(self.app)
        at = self.clock.now()
        package = package_descriptor()
        self.capabilities.register_descriptor(package, registered_at=at).unwrap()
        self.capabilities.acquire(extension_id=EXTENSION, package_id=package.package_id,
            package_version=package.package_version, expected_revision=0, observed_at=at).unwrap()
        self.capabilities.set_role_enabled(extension_id=EXTENSION, role=self.context.role_binding.role,
            bot_id=self.context.scope.bot_id, enabled=True, expected_revision=0, observed_at=at).unwrap()
        for capability in CAPABILITIES:
            self.capabilities.set_authorization(extension_id=EXTENSION, capability_id=capability,
                subject=self.context.actor.subject, scope=self.context.scope,
                state=CapabilityAuthorizationState.ACTIVE, expected_revision=0, observed_at=at).unwrap()
        self.native_event, self.request = self.prepare("qzone-native-event")

    def make_extension(self, runtime):
        return map_tools(runtime, self.qzone_port)

    @staticmethod
    def publish_arguments(text="今天把窗台擦干净了"):
        return {"text": text, "topic": "life_documentary", "scene": "role_activity", "confidence": 0.9}

    async def test_confirmation_stops_before_credentials_or_transport_and_cannot_be_self_supplied(self):
        arguments = self.publish_arguments()
        with patch.object(self.app.qzone, "publish", wraps=self.app.qzone.publish) as publish:
            original = await self.call_native(PUBLISH_ACTION, arguments)
            self.assertEqual((original["state"], original["effect"], original["code"], original["retry_disposition"]),
                             ("failed", "not_committed", "qzone_topic_confirmation_required", "human_confirmation_required"))
            self.assertTrue(original["receipt_ref"])
            self.assertIn("陪伴小屋 → QQ 空间", original["next_step"])
            replay = await self.call_native(PUBLISH_ACTION, self.publish_arguments("换一段正文"), "changed-call")
            self.assertEqual(replay, {**original, "replayed": True})
            publish.assert_awaited_once()
            for flag in ("confirmed", "topic_confirmed"):
                result = await self.call_native(PUBLISH_ACTION, {**arguments, flag: True}, flag)
                self.assertEqual((result["state"], result["code"]), ("failed", "invalid_tool_arguments"))
            event, request = self.prepare("later-confirmation-turn")
            later = await self.call_native(PUBLISH_ACTION, self.publish_arguments("下一轮换正文"), "later-call",
                                           request=request, event=event)
            self.assertEqual(later["code"], original["code"])
            self.assertNotEqual(later["invocation_id"], original["invocation_id"])
            self.assertEqual(publish.await_count, 2)
        self.assertEqual((self.transport.acquired, self.transport.sent), (0, []))
        self.assertEqual(self.runtime.read_one("SELECT COUNT(*) n FROM operations WHERE owner = ?", ("qzone.actions",))["n"], 0)
        task = require(self.app._core_reply_tool_executor.tasks.read(self.context, original["invocation_id"]))
        self.assertEqual((task.state, task.effect), ("failed", "not_committed"))

    async def test_auto_publish_keeps_the_committed_receipt_and_exact_replay(self):
        self.settings.values.update(topic_auto_enabled=True, topic_require_confirmation=False)
        arguments = self.publish_arguments()
        original = await self.call_native(PUBLISH_ACTION, arguments)
        self.assertEqual((original["state"], original["effect"]), ("succeeded", "committed"))
        self.assertEqual(original["receipt_ref"], original["operation_id"])
        self.assertTrue(json.loads(original["payload"])["verified"])
        replay = await self.call_native(PUBLISH_ACTION, arguments)
        self.assertEqual(replay, original)
        self.assertEqual(sum(request.effectful for request in self.transport.sent), 1)
        self.assertEqual(self.transport.acquired, 1)
        task = require(self.app._core_reply_tool_executor.tasks.read(self.context, original["invocation_id"]))
        self.assertEqual((task.state, task.effect, task.operation_id), ("succeeded", "committed", original["operation_id"]))

    async def test_unknown_publish_blocks_changed_body_across_turns_and_execution_paths(self):
        self.settings.values.update(topic_auto_enabled=True, topic_require_confirmation=False)
        self.transport.delivery_unknown = True
        original = await self.call_native(PUBLISH_ACTION, self.publish_arguments())
        self.assertEqual((original["state"], original["effect"], original["code"], original["retry_disposition"]),
                         ("unknown", "unknown", "qzone_delivery_unknown", "external_effect_unknown"))
        event, request = self.prepare("later-unknown-turn")
        replay = await self.call_native(PUBLISH_ACTION, self.publish_arguments("不同正文"), "different-call",
                                        request=request, event=event)
        self.assertEqual(replay, {**original, "replayed": True})
        call = ExternalToolCall("other-path", PUBLISH_ACTION, json.dumps(self.publish_arguments("另一条正文")))
        _, run, completion = await self.stage(call)
        exchange = await self.tools.execute_async(run, completion.call_id, completion.tool_calls[0])
        self.assertEqual(json.loads(exchange.result_json), {**original, "replayed": True})
        self.assertEqual((self.transport.acquired, len(self.transport.sent)), (1, 1))
        row = self.runtime.read_one("SELECT state FROM operations WHERE owner = ?", ("qzone.actions",))
        self.assertEqual(row["state"], "unknown")
        self.assertNotIn("SECRET", json.dumps(original))
        self.assertNotIn("TOKEN", json.dumps(original))

    async def test_reply_generator_receives_confirmation_receipt_and_stops_repeated_dispatch(self):
        async def respond(envelope):
            index = len(envelope.tool_history)
            if index < 2:
                call = ExternalToolCall("call-" + str(index), PUBLISH_ACTION,
                                        json.dumps(self.publish_arguments("正文" + str(index))))
                return requested(call)
            return answered("请到陪伴小屋的 QQ 空间发布区确认正文、主题和场景。")
        self.responses["primary"] = respond
        with patch.object(self.app.qzone, "publish", wraps=self.app.qzone.publish) as publish:
            await self.generate()
            publish.assert_awaited_once()
        history = self.called[-1][1].tool_history
        original, replay = (json.loads(item.result_json) for item in history)
        self.assertEqual(replay, {**original, "replayed": True})
        self.assertEqual(original["code"], "qzone_topic_confirmation_required")
        self.assertEqual(original["retry_disposition"], "human_confirmation_required")
        self.assertTrue(original["receipt_ref"])
        self.assertEqual(len(self.rows()), 1)
        self.assertEqual((self.transport.acquired, self.transport.sent), (0, []))


class PrivateCatalogProviderSchemaTests(ExternalFixture, unittest.IsolatedAsyncioTestCase):
    """The private catalog is the only place agenda declarations reach providers."""

    def setUp(self):
        super().setUp()
        self.app = NS(runtime=self.runtime, tasks=self.tasks, messages=self.messages, tools=self.tools,
                      agenda=AgendaService(self.runtime),
                      require_running=lambda: require(self.tasks.check_generation()))
        self.addAsyncCleanup(close_core_reply_tools, self.app)
        for action in PRIVATE_AGENDA_ACTIONS:
            self.grant(self.important, SCOPE, action)
        self.event, self.request = self.prepare()

    def prepare(self):
        event = FakeEvent()

        async def authorize(_prepared):
            return Outcome.success(True)

        prepare_core_reply_event(event, {"context": self.context, "event_id": "schema-portability"},
                                 authorize=authorize)
        request = NS(func_tool=None, system_prompt="original persona")
        inject_core_reply_tools(event, request, application=self.app)
        return event, request

    def declarations(self):
        return self.request.func_tool.google_schema()["function_declarations"]

    def assert_portable(self, node, where):
        if isinstance(node, dict):
            values = node.get("enum")
            if values is not None:
                self.assertIsInstance(values, list, where)
                self.assertTrue(values, where)
                self.assertTrue(all(isinstance(value, str) for value in values),
                                f"{where}: every provider client needs a list[str] enum, got {values!r}")
            for child in node.values():
                self.assert_portable(child, where)
        elif isinstance(node, list):
            for child in node:
                self.assert_portable(child, where)

    @unittest.skipUnless(genai_types is not None, "google-genai 由宿主提供，未安装时跳过 provider 构造契约")
    def test_private_catalog_declarations_construct_in_the_google_genai_client(self):
        declarations = self.declarations()
        names = {declaration["name"] for declaration in declarations}
        # 修复前正是议程声明携带 schedule.fold 的整数 enum（现合并为 agenda.memo / agenda.reminder）。
        self.assertTrue({"companion_v2_agenda_memo", "companion_v2_agenda_reminder"} <= names, names)
        # gemini_source builds exactly this object before sending, so a schema a
        # provider client cannot construct fails the turn before any request.
        genai_types.Tool(function_declarations=declarations)

    def test_private_catalog_declarations_only_carry_string_enums(self):
        for declaration in self.declarations():
            self.assert_portable(declaration.get("parameters") or {}, declaration["name"])

    def test_every_stored_tool_schema_is_portable(self):
        for spec in self.tools.catalog:
            self.assert_portable(json.loads(spec.parameters_json), spec.action)


class AutoSendGeneratedImageGuardTests(unittest.IsolatedAsyncioTestCase):
    """Verify generated image auto_send obeys unified abort predicates, QQ pacing, and delivery recording."""

    async def test_auto_send_aborts_on_recall_silent_barge_in_or_interrupt(self):
        for flag in ("recall_aborted", "soft_barge_in_aborted", "silent_suppressed", "reply_interrupted"):
            with self.subTest(flag=flag):
                sent = []

                async def fake_send(payload):
                    sent.append(payload)

                session = CoreReplyToolSession.__new__(CoreReplyToolSession)
                session.event = NS(send=fake_send)
                session.state = {flag: True, "_original_send": fake_send}
                session.prepared = {}
                session.context = NS(scope=NS(kind=ScopeKind.PRIVATE))
                session.application = NS(runtime=None)

                result = {"state": "succeeded"}
                img = picture()
                with patch(
                    "companion_v2.conversation.media.output_settings.effective_settings",
                    return_value={"image_delivery_mode": "auto_send", "inspect_generated_image": False},
                ):
                    encoded = await session._maybe_auto_send_generated_images("image.generate", "c-1", result, (img,))
                self.assertEqual(sent, [])
                parsed = json.loads(encoded)
                self.assertFalse(parsed["delivered"])
                self.assertTrue(parsed["aborted"])
                self.assertEqual(parsed["abort_reason"], flag)

    async def test_auto_send_uses_qq_pacing_and_records_delivery_when_allowed(self):
        events_order = []

        async def fake_pace(*, current_has_record=False):
            events_order.append(("pace", current_has_record))

        def fake_record_qq(*, had_record=False):
            events_order.append(("record_qq", had_record))

        async def fake_send(_payload):
            events_order.append("send")

        def fake_record_delivery(_event, _payload):
            events_order.append("record_delivery")

        session = CoreReplyToolSession.__new__(CoreReplyToolSession)
        session.event = NS(send=fake_send, get_extra=lambda *_args, **_kwargs: None)
        session.state = {
            "_original_send": fake_send,
            "_pace_qq_send": fake_pace,
            "_record_qq_send": fake_record_qq,
        }
        session.prepared = {}
        session.context = NS(scope=NS(kind=ScopeKind.PRIVATE))
        session.application = NS(runtime=None)

        result = {"state": "succeeded"}
        img = picture()
        with (
            patch(
                "companion_v2.conversation.media.output_settings.effective_settings",
                return_value={"image_delivery_mode": "auto_send", "inspect_generated_image": False},
            ),
            patch(
                "astrbot_host.core_reply_idempotency.record_core_reply_delivery",
                side_effect=fake_record_delivery,
            ),
        ):
            encoded = await session._maybe_auto_send_generated_images("image.generate", "c-2", result, (img,))
        parsed = json.loads(encoded)
        self.assertTrue(parsed["delivered"])
        self.assertEqual(events_order, [("pace", False), "send", ("record_qq", False), "record_delivery"])


if __name__ == "__main__":
    unittest.main()
