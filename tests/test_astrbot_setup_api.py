"""Exercise the persistent first-run guide against synthetic AstrBot adapters."""

import json
import asyncio
from copy import deepcopy
import threading
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
import unittest
from unittest.mock import ANY, AsyncMock, Mock, patch
from urllib.parse import urlencode

from astrbot.api.web import PluginRequest, bind_request_context
from starlette.requests import Request

from tests.test_astrbot_staging_host import WebContext, host_config
from tests.native_adapter_support import FakeEvent, FakeProvider, FakeReverseApi, completion
from tests.staging_bootstrap_support import wait_for_batch
from tests.test_management_access import NOW
from astrbot_host.binding_store import PendingBinding, write_binding
from astrbot_host.controller import AstrBotStagingController
from astrbot_host.multi_controller import AstrBotMultiController
from astrbot_host.setup_api import (PROACTIVE_TEST_FAILURE_LABELS, PROACTIVE_TEST_STAGE_BY_CODE,
                                    PROACTIVE_TEST_SUGGESTIONS, SetupWebAPI, _settle_failed_stages)
from companion_v2.adapters.astrbot.staging import NativeAdapterTypes
from companion_v2.execution.models import TaskError
from companion_v2.proactive.diagnostic_models import DiagnosticSourceError
from companion_v2.foundation.outcome import Outcome
from companion_v2.foundation.refs import ScopeKind


class AstrBotSetupFlowTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.temporary = TemporaryDirectory(prefix="companion-v2-setup-")
        self.root = Path(self.temporary.name)
        self.native = WebContext()
        self.types = NativeAdapterTypes("4.27.2", FakeEvent, FakeProvider, NS, NS, FakeReverseApi)
        self.config = host_config(staging={"profile_id": "setup-flow", "delivery_mode": "onebot_private"})
        self.controller = self.make_single_controller()
        self.api = SetupWebAPI(self.controller)
        self.native.get_all_providers = lambda: [self.native.provider]
        self.native.provider.meta = lambda: NS(id="native-model", name="Fixture model")

    def make_single_controller(self):
        return AstrBotStagingController(self.native, self.config, self.root,
                                        native_types=self.types, now=lambda: NOW)

    def attach_config_writer(self):
        def save(candidate):
            self.config.clear()
            self.config.update(candidate)
            self.controller.refresh_settings()
        self.controller.save_plugin_config = save

    async def asyncTearDown(self):
        await self.controller.terminate()
        self.temporary.cleanup()

    async def call(self, name, body=None, *, username="administrator"):
        payload = (b"" if name in {"model_tasks", "profile"} else
                   json.dumps(body if body is not None else {}, ensure_ascii=False).encode("utf-8"))
        request = NS(username=username, query={}, body=AsyncMock(return_value=payload))
        with patch("astrbot_host.setup_api.request", request):
            return await getattr(self.api, name)()

    async def test_profile_save_accepts_the_full_field_set(self):
        body = {
            "target": "role_profile",
            "operation_key": "setup-profile-body-limit",
            "edit_token": "0" * 64,
            "changes": {"identity": "身" * 2000, "personality": "格" * 2400,
                        "world": "世" * 4200},
        }
        self.assertGreater(len(json.dumps(body, ensure_ascii=False).encode("utf-8")), 4096)
        reached = []

        async def stop_after_body():
            reached.append(True)
            raise TaskError("test_body_accepted", "profile body was accepted")

        with patch.object(self.api, "_setup_context", stop_after_body):
            result = await self.call("save_profile", body)
        self.assertTrue(reached, result)
        self.assertEqual(result["data"]["code"], "test_body_accepted")

    async def test_setup_api_has_no_runtime_mode_endpoint_or_status_field(self):
        routes = {route for route, *_ in self.api.routes()}
        self.assertNotIn("/astrbot_plugin_private_companion/setup/mode", routes)
        status = await self.call("status")
        self.assertEqual(status["status"], "ok", status)
        self.assertNotIn("mode", status["data"])

    async def test_profile_steps_complete_only_after_saving_content_or_skipping(self):
        await self.enter_model_step()
        self.assertEqual((await self.call("model", {"provider_id": "native-model"}))["status"], "ok")
        self.assertEqual((await self.call("complete", {"step": "model", "skipped": False}))["status"], "ok")

        self.api.progress.complete("knowledge", skipped=False)
        state = (await self.call("status"))["data"]
        self.assertEqual(state["step"], "knowledge")
        self.assertNotIn("knowledge", state["completed"])

        sections = (
            ("knowledge", "role_profile", "setup_profile_empty", {"name": "小伴"}),
            ("relationships", "relationship_profile", "setup_relationship_empty", {"default_nickname": "阿晴"}),
        )
        for step, target, code, changes in sections:
            with self.subTest(step=step):
                request = {"step": step, "skipped": False}
                empty = await self.call("complete", request)
                self.assertEqual(empty["data"]["code"], code, empty)
                self.assertEqual(empty["data"]["target"], target)
                skipped = await self.call("complete", {**request, "skipped": True})
                self.assertIn(step, skipped["data"]["skipped"])

                profiles = (await self.call("profile"))["data"]
                saved = await self.call("save_profile", {
                    "target": target, "operation_key": "save-" + step, "changes": changes,
                    "edit_token": profiles[target]["edit_token"],
                })
                self.assertEqual(saved["status"], "ok", saved)
                completed = await self.call("complete", request)
                self.assertIn(step, completed["data"]["completed"], completed)
                self.assertNotIn(step, completed["data"]["skipped"])

        # A saved first-run delivery still counts when optional profile content is later cleared.
        ready_state = {**self.api.progress.read(), "ready": True}
        with (patch.object(self.api.progress, "read", return_value=ready_state),
              patch.object(self.api, "_profile_and_preset_summary", return_value=(
                  {"role_profile_saved": False, "relationship_profile_saved": True}, {},
              ))):
            state = (await self.call("status"))["data"]
        self.assertEqual(state["step"], "complete")
        self.assertTrue(state["ready"])
        self.assertNotIn("knowledge", state["completed"])
        self.assertIn("relationships", state["completed"])

    async def test_invalid_progress_diagnosis_and_confirmed_backup_reset(self):
        path = self.api.progress.path
        path.parent.mkdir(parents=True)
        original = '{"completed": ["已保存的步骤"],'.encode("utf-8")
        path.write_bytes(original)
        config_before = deepcopy(self.config)

        status = await self.call("status")
        self.assertEqual(status["data"]["code"], "setup_progress_invalid_json")
        self.assertIn("setup/progress.json", status["reason"])
        self.assertIn("line 1, column", status["reason"])
        denied = await self.call("reset_progress", {"confirm": True}, username="api_key:fixture")
        self.assertEqual(denied["data"]["code"], "dashboard_identity_required")
        unconfirmed = await self.call("reset_progress", {"confirm": False})
        self.assertEqual(unconfirmed["data"]["code"], "setup_progress_reset_confirmation_required")
        self.assertEqual(path.read_bytes(), original)

        result = await self.call("reset_progress", {"confirm": True})
        self.assertEqual(result["status"], "ok", result)
        self.assertTrue(result["data"]["reset"])
        self.assertEqual((path.parent / result["data"]["backup"]).read_bytes(), original)
        self.assertEqual(self.config, config_before)
        self.assertFalse(self.api.progress.read()["ready"])
        self.assertEqual((await self.call("status"))["data"]["completed"], [])
        self.assertFalse((await self.call("reset_progress", {"confirm": True}))["data"]["reset"])

    def prepare_contact_model(self, text="想起你说过的航行计划。"):
        async def behavior(_payload, _tools):
            return completion(json.dumps({"decision": "send", "text": text,
                                          "decision_confidence": 0.96}, ensure_ascii=False))
        self.native.provider.client.state.behavior = behavior

    async def wait_for_test(self):
        for _ in range(500):
            receipt = self.api.progress.read()["proactive_test"]
            if receipt and receipt["state"] != "started":
                return receipt
            await asyncio.sleep(0.01)
        self.fail(f"proactive test did not reach a terminal receipt: {self.api.progress.read()['proactive_test']}")

    async def skip_optional_setup_sections(self):
        for step in ("proactive", "life", "group"):
            result = await self.call("complete", {"step": step, "skipped": True})
            self.assertEqual(result["status"], "ok", result)

    def test_proactive_authorization_diagnostics_distinguish_login_and_core_permission(self):
        cases = {
            "dashboard_identity_required": "Dashboard 登录身份不可用",
            "unbound_identity": "Dashboard 身份尚未完成绑定",
            "binding_revoked": "Dashboard 身份绑定已撤销",
            "binding_expired": "Dashboard 身份绑定已过期",
            "binding_not_active": "Dashboard 身份绑定尚未生效",
            "binding_rebound": "Dashboard 身份已重新绑定",
            "scope_installation_mismatch": "Dashboard 身份不属于当前安装",
            "scope_not_granted": "当前 Dashboard 身份未获该配置范围授权",
            "core_access_required": "当前 Dashboard 身份没有核心管理权限",
            "authorization_denied": "当前 Dashboard 身份没有配置管理权限",
            "authorization_revoked": "当前 Dashboard 身份的管理授权已撤销",
            "authorization_expired": "当前 Dashboard 身份的管理授权已过期",
            "authorization_not_active": "当前 Dashboard 身份的管理授权尚未生效",
        }
        for code, title in cases.items():
            with self.subTest(code=code):
                self.assertEqual(PROACTIVE_TEST_STAGE_BY_CODE[code], "authorization")
                self.assertEqual(PROACTIVE_TEST_FAILURE_LABELS[code][1], title)
                self.assertTrue(PROACTIVE_TEST_SUGGESTIONS[code])
                result = SetupWebAPI._diagnostic_failure("screen", None, "authorization", code, code)
                self.assertEqual(result["failure_title"], title)
                self.assertIn(result["suggestion"], PROACTIVE_TEST_SUGGESTIONS.values())

    def test_failed_proactive_test_closes_pending_stages_and_names_the_origin_change(self):
        stages = [{"stage": name, "state": "passed"} for name in
                  ("authorization", "binding", "runtime", "settings", "purpose", "trusted_candidate")]
        stages.extend(({"stage": "model_generation", "state": "running"},
                       {"stage": "persona_review", "state": "pending"},
                       {"stage": "delivery", "state": "pending"},
                       {"stage": "receipt", "state": "pending"}))
        self.assertEqual(PROACTIVE_TEST_STAGE_BY_CODE["contact_conversation_changed"], "trusted_candidate")
        self.assertEqual(PROACTIVE_TEST_FAILURE_LABELS["contact_conversation_changed"][0], "trusted_candidate")

        _settle_failed_stages(stages, "trusted_candidate")
        states = {item["stage"]: item["state"] for item in stages}
        self.assertEqual(states["trusted_candidate"], "failed")
        self.assertEqual({states[name] for name in ("model_generation", "persona_review", "delivery", "receipt")},
                         {"skipped"})

        # The failed attempt must not leave the UI looking as if generation is still running.
        result = SetupWebAPI._diagnostic_failure(
            "chat", None, "trusted_candidate", "contact_conversation_changed",
            "diagnostic contact lost its original conversation", stages=stages)
        self.assertEqual(result["failure_title"], "诊断来源会话在测试期间发生变化")
        self.assertEqual({item["state"] for item in result["stages"]
                          if item["stage"] in ("model_generation", "persona_review", "delivery", "receipt")},
                         {"skipped"})

    def message_calls(self):
        calls = self.native.platform.client._api._wsr_api.calls
        self.assertTrue(all(action in {"send_private_msg", "get_friend_list", "get_stranger_info", "get_login_info"}
                            for action, _ in calls))
        return [call for call in calls if call[0] == "send_private_msg"]

    async def prepare_trusted_conversation_source(self):
        started = await self.controller.start()
        self.assertIsNone(started.failure, started.failure)
        batch = (await self.controller.receive_claimed(
            FakeEvent(self.native, event_id="setup-trusted-source"))).unwrap()
        await wait_for_batch(self.controller.session, batch)
        self.assertEqual(len(self.message_calls()), 1)

    async def test_proactive_diagnostic_uses_source_backed_route_and_core_context(self):
        context = NS(scope=NS(kind=ScopeKind.PRIVATE),
                     role_binding=NS(role=NS(subject_id="core-role")))
        task = NS(task_id="diagnostic-task", state="succeeded", reason=None)
        route = {"id": "weather_event", "label": "天气观测生产器", "variant": "weather"}
        candidate = {"accepted": True, "opportunity": object(), "intents": (NS(purpose="environment",
            thought=NS(summary="角色配置地点的当前天气观测：晴，18℃。")),),
            "role_instruction": "role instructions", "route": route,
            "stages": [{"stage": "weather_fetch", "state": "passed", "detail": "真实天气接口观测"}], "diagnostic_origin": {
                "_diagnostic": {"route_id": "weather_event", "batch_id": "batch-1",
                    "purpose": "environment", "event_key": "event-1", "event_hash": "hash-1", "role_hash": "role-1"},
                "weather_event": {"slot": "slot-1"}}}
        app = NS(state="running", now=lambda: NOW)
        app.proactive = NS(contact=AsyncMock(return_value=Outcome.success(NS(task=task))),
            observe=lambda _context, _task_id: Outcome.success({"skipped": False, "delivery": "delivered",
                "judge": "allowed", "judge_allowed": True, "judge_reason": None, "receipt_ref": "receipt-1"}))
        app.tasks = NS(read=lambda _context, _task_id: Outcome.success(task))
        app.contact_schedule = NS(diagnostic_candidate=AsyncMock(return_value=candidate))
        session = NS(application=app)
        controller = NS(session=session, last_session=None, runtime=object(), now=lambda: NOW,
            start=AsyncMock(return_value=Outcome.success({})))
        api = SetupWebAPI.__new__(SetupWebAPI)
        api.controller = controller
        api._test_lock = asyncio.Lock()
        api._setup_context = AsyncMock(return_value=(session, context, "role instructions"))
        api._binding = lambda: {"bound": True, "pending": False}

        class ContactManager:
            def __init__(self, _app, _context):
                pass

            def status(self, _operator):
                return Outcome.success({"purposes": {
                    "environment": {"allowed": True, "reason": None},
                    "chat": {"allowed": True, "reason": None}}})

        payload = json.dumps({"purpose": "environment", "confirm_delivery": True}).encode("utf-8")
        request = NS(username="administrator", query={}, body=AsyncMock(return_value=payload))
        with patch("astrbot_host.setup_api.request", request), \
             patch("astrbot_host.setup_api.ContactManagement", ContactManager), \
             patch("astrbot_host.setup_api.dashboard_operator", return_value=object()):
            response = await api.proactive_diagnostic()

        result = response["data"]
        self.assertEqual(result["state"], "passed", result)
        self.assertEqual(result["recipient"], "core_administrator")
        self.assertEqual(result["purpose"], "environment")
        self.assertEqual(result["route"], route)
        self.assertIn({"stage": "weather_fetch", "state": "passed", "detail": "真实天气接口观测"}, result["stages"])
        app.contact_schedule.diagnostic_candidate.assert_awaited_once_with(context, "environment", at=NOW, test_id=ANY)
        app.proactive.contact.assert_awaited_once()
        args, kwargs = app.proactive.contact.await_args
        self.assertIs(args[0], context)
        self.assertEqual(args[2][0].purpose, "environment")
        self.assertEqual(args[2][0].thought.summary, "角色配置地点的当前天气观测：晴，18℃。")
        self.assertEqual(kwargs["role_instruction"], "role instructions")
        self.assertTrue(kwargs["administrator_test"])
        self.assertTrue(kwargs["diagnostic_source_backed"])
        self.assertEqual(kwargs["diagnostic_origin"], candidate["diagnostic_origin"])
        self.assertFalse(result["replay_allowed"])

        app.proactive.contact.return_value = Outcome.failed("model_budget_exhausted", "local model budget exhausted")
        with patch("astrbot_host.setup_api.request", request), \
             patch("astrbot_host.setup_api.ContactManagement", ContactManager), \
             patch("astrbot_host.setup_api.dashboard_operator", return_value=object()):
            budget_response = await api.proactive_diagnostic()
        budget_failure = budget_response["data"]
        self.assertEqual((budget_failure["state"], budget_failure["code"], budget_failure["stage"]),
                         ("failed", "model_budget_exhausted", "model_generation"))
        self.assertIn("硬额度", budget_failure["failure_title"])
        self.assertTrue(any(item == {"stage": "model_generation", "state": "failed"}
                            for item in budget_failure["stages"]))
        app.proactive.contact.return_value = Outcome.success(NS(task=task))

        app.proactive.observe = lambda _context, _task_id: Outcome.success({"skipped": True,
            "delivery": None, "judge": None, "judge_allowed": None, "judge_reason": None,
            "receipt_ref": None, "skip_reason": "model_decision", "model_skip_reason": "no_natural_opening",
            "dedup_reason": None, "presentation_reason": None, "decision_confidence": 0.91,
            "silence_threshold": 0.65})
        with patch("astrbot_host.setup_api.request", request), \
             patch("astrbot_host.setup_api.ContactManagement", ContactManager), \
             patch("astrbot_host.setup_api.dashboard_operator", return_value=object()):
            skipped_response = await api.proactive_diagnostic()
        skipped = skipped_response["data"]
        self.assertEqual((skipped["state"], skipped["skip_reason"], skipped["model_skip_reason"]),
                         ("skipped", "model_decision", "no_natural_opening"))
        self.assertIn({"stage": "model_generation", "state": "passed"}, skipped["stages"])

        image_candidate = {"accepted": True, "opportunity": object(), "intents": (NS(purpose="chat",
            thought=NS(summary="自然的聊天开场。")),), "role_instruction": "role instructions",
            "route": {"id": "conversation_scheduler", "label": "真实私聊来源"}, "stages": [],
            "diagnostic_origin": {"_diagnostic": {"route_id": "conversation_scheduler", "purpose": "chat",
                "batch_id": "batch-2", "event_key": "event-2", "event_hash": "hash-2", "role_hash": "role-1"}}}
        app.contact_schedule.diagnostic_candidate.return_value = image_candidate
        app.proactive.observe = lambda _context, _task_id: Outcome.success({"skipped": False,
            "delivery": "delivered", "judge": "allowed", "judge_allowed": True, "judge_reason": None,
            "receipt_ref": "receipt-2", "stage_metrics": {
                "image_attachment": {"state": "passed", "attached": True}}})
        request.body.return_value = json.dumps({"purpose": "chat", "confirm_delivery": True,
            "diagnostic_image": True}).encode("utf-8")
        with patch("astrbot_host.setup_api.request", request), \
             patch("astrbot_host.setup_api.ContactManagement", ContactManager), \
             patch("astrbot_host.setup_api.dashboard_operator", return_value=object()):
            image_response = await api.proactive_diagnostic()
        image_result = image_response["data"]
        self.assertEqual((image_result["state"], image_result["delivery_state"]), ("passed", "delivered"))
        self.assertIn({"stage": "image_attachment", "state": "passed"}, image_result["stages"])
        self.assertTrue(app.proactive.contact.await_args.kwargs["diagnostic_image_intent"])

        app.proactive.observe = lambda _context, _task_id: Outcome.success({"skipped": True,
            "delivery": None, "judge": "allowed", "judge_allowed": True, "judge_reason": None,
            "receipt_ref": None, "stage_metrics": {"image_generation": {
                "state": "unknown", "code": "proactive_image_result_unknown"}}})
        request.body.return_value = json.dumps({"purpose": "chat", "confirm_delivery": True,
            "diagnostic_generated_image": True}).encode("utf-8")
        with patch("astrbot_host.setup_api.request", request), \
             patch("astrbot_host.setup_api.ContactManagement", ContactManager), \
             patch("astrbot_host.setup_api.dashboard_operator", return_value=object()):
            generated = (await api.proactive_diagnostic())["data"]
        self.assertEqual((generated["state"], generated["stage"], generated["code"]),
                         ("unknown", "image_generation", "proactive_image_result_unknown"))
        self.assertTrue(app.proactive.contact.await_args.kwargs["diagnostic_generated_image"])
        self.assertIsNone(app.proactive.contact.await_args.kwargs["diagnostic_image_intent"])

    async def test_proactive_diagnostic_routes_mobile_location_to_reality_producer(self):
        context = NS(scope=NS(kind=ScopeKind.PRIVATE, native_scope_id="200"))
        task = NS(task_id="mobile-location-diagnostic", state="succeeded", reason=None)
        receipt = {"_diagnostic": {"route_id": "reality_location_event", "purpose": "environment",
            "batch_id": "batch-1", "event_key": "event-1", "event_hash": "hash-1", "role_hash": "role-1"}}
        candidate = {"accepted": True, "opportunity": object(), "intents": (NS(purpose="environment",
            thought=NS(summary="手机陪伴终端本次上报的地点。")),), "role_instruction": "role instructions",
            "route": {"id": "reality_location_event", "label": "手机陪伴终端地点来源",
                      "variant": "mobile_location"}, "stages": [
                {"stage": "mobile_location_fetch", "state": "passed"}],
            "diagnostic_origin": {**receipt, "reality_location_event": {"test_id": "attempt-1",
                "captured_at": 123, "source_id": "reality-location-1", "place_fingerprint": "place-1"}}}
        app = NS(state="running", now=lambda: NOW,
            contact_schedule=NS(diagnostic_candidate=AsyncMock(),
                diagnostic_receipt=Mock(return_value=(object(), object(), object(), receipt))),
            proactive=NS(contact=AsyncMock(return_value=Outcome.success(NS(task=task))),
                observe=lambda _context, _task_id: Outcome.success({"skipped": False, "delivery": "delivered",
                    "judge": "allowed", "judge_allowed": True, "judge_reason": None,
                    "receipt_ref": "receipt-1", "stage_metrics": {}})),
            tasks=NS(read=lambda _context, _task_id: Outcome.success(task)))
        session = NS(application=app)
        native_api = NS(mobile_location_diagnostic_candidate=AsyncMock(return_value=candidate))
        reality = NS(v2_api=Mock(return_value=native_api))
        controller = NS(session=session, last_session=None, runtime=object(), now=lambda: NOW,
            start=AsyncMock(return_value=Outcome.success({})),
            native_extensions=NS(active_service=Mock(return_value=reality)))
        api = SetupWebAPI.__new__(SetupWebAPI)
        api.controller = controller
        api._test_lock = asyncio.Lock()
        api._proactive_diagnostic_target = AsyncMock(return_value=object())
        api._proactive_diagnostic_context = AsyncMock(return_value=(session, context, "role instructions"))
        api._binding = lambda: {"bound": True, "pending": False}
        api._diagnostic_usage_summary = lambda _session, _context: {}

        class ContactManager:
            def __init__(self, _app, _context):
                pass

            def status(self, _operator):
                return Outcome.success({"purposes": {"environment": {"allowed": True, "reason": None}}})

        payload = json.dumps({"purpose": "environment", "confirm_delivery": True,
                              "synthetic_event": False, "variant": "mobile_location"}).encode("utf-8")
        request = NS(username="administrator", query={}, body=AsyncMock(return_value=payload))
        with patch("astrbot_host.setup_api.request", request), \
             patch("astrbot_host.setup_api.ContactManagement", ContactManager), \
             patch("astrbot_host.setup_api.dashboard_operator", return_value=object()):
            response = await api.proactive_diagnostic()

        result = response["data"]
        self.assertEqual((result.get("state"), result.get("route"), result.get("delivery_state")),
            ("passed", candidate["route"], "delivered"), result)
        controller.native_extensions.active_service.assert_called_once_with("reality")
        app.contact_schedule.diagnostic_receipt.assert_called_once_with(
            context, "environment", "reality_location_event", NOW)
        native_api.mobile_location_diagnostic_candidate.assert_awaited_once_with(
            "200", test_id=result["attempt_id"], diagnostic_origin=receipt)
        app.contact_schedule.diagnostic_candidate.assert_not_awaited()
        self.assertEqual(app.proactive.contact.await_args.kwargs["diagnostic_origin"],
                         candidate["diagnostic_origin"])

    async def test_proactive_diagnostic_uses_synthetic_candidate_and_real_delivery_pipeline(self):
        context = NS(scope=NS(kind=ScopeKind.PRIVATE))
        task = NS(task_id="synthetic-diagnostic-task", state="succeeded", reason=None)
        route = {"id": "synthetic_event", "label": "合成测试事件", "variant": "news"}
        diagnostic_origin = {"_diagnostic": {"route_id": "synthetic_event", "purpose": "news",
            "batch_id": "batch-1", "event_key": "event-1", "event_hash": "hash-1", "role_hash": "role-1"},
            "synthetic_event": {"test_id": "attempt-1", "scenario_hash": "scenario-1"}}
        candidate = {"opportunity": object(), "intents": (NS(purpose="news",
            thought=NS(summary="合成测试事件：模拟虚构资讯分享。")),),
            "role_instruction": "role instructions", "route": route, "diagnostic_origin": diagnostic_origin}
        app = NS(state="running", now=lambda: NOW)
        app.proactive = NS(contact=AsyncMock(return_value=Outcome.success(NS(task=task))),
            observe=lambda _context, _task_id: Outcome.success({"skipped": False, "delivery": "delivered",
                "judge": "allowed", "judge_allowed": True, "judge_reason": None, "receipt_ref": "receipt-1"}))
        app.tasks = NS(read=lambda _context, _task_id: Outcome.success(task))
        app.contact_schedule = NS(
            diagnostic_candidate=AsyncMock(),
            synthetic_diagnostic_candidate=AsyncMock(return_value=candidate))
        session = NS(application=app)
        controller = NS(session=session, last_session=None, runtime=object(), now=lambda: NOW,
            start=AsyncMock(return_value=Outcome.success({})))
        api = SetupWebAPI.__new__(SetupWebAPI)
        api.controller = controller
        api._test_lock = asyncio.Lock()
        api._setup_context = AsyncMock(return_value=(session, context, "role instructions"))
        api._binding = lambda: {"bound": True, "pending": False}

        class ContactManager:
            def __init__(self, _app, _context):
                pass

            def status(self, _operator):
                return Outcome.success({"purposes": {"news": {"allowed": True, "reason": None},
                                                      "screen": {"allowed": True, "reason": None}}})

        payload = json.dumps({"purpose": "news", "confirm_delivery": True,
                              "synthetic_event": True}).encode("utf-8")
        request = NS(username="administrator", query={}, body=AsyncMock(return_value=payload))
        with patch("astrbot_host.setup_api.request", request), \
             patch("astrbot_host.setup_api.ContactManagement", ContactManager), \
             patch("astrbot_host.setup_api.dashboard_operator", return_value=object()):
            response = await api.proactive_diagnostic()

        result = response["data"]
        self.assertEqual((result["state"], result["event_mode"], result["route"]),
                         ("passed", "synthetic_event", route))
        app.contact_schedule.synthetic_diagnostic_candidate.assert_awaited_once()
        call_args = app.contact_schedule.synthetic_diagnostic_candidate.await_args
        self.assertEqual(call_args.args, (context, "news"))
        self.assertEqual(call_args.kwargs["at"], NOW)
        self.assertTrue(call_args.kwargs["test_id"])
        app.contact_schedule.diagnostic_candidate.assert_not_awaited()
        app.proactive.contact.assert_awaited_once()
        kwargs = app.proactive.contact.await_args.kwargs
        self.assertTrue(kwargs["administrator_test"])
        self.assertFalse(kwargs["diagnostic_source_backed"])
        self.assertEqual(kwargs["diagnostic_origin"], diagnostic_origin)
        self.assertNotIn("diagnostic_allow_linked_accounts", kwargs, "old callers default to a pinned diagnostic")
        request.body.return_value = json.dumps({"purpose": "news", "confirm_delivery": True,
            "synthetic_event": True, "allow_linked_accounts": True}).encode("utf-8")
        with patch("astrbot_host.setup_api.request", request), \
             patch("astrbot_host.setup_api.ContactManagement", ContactManager), \
             patch("astrbot_host.setup_api.dashboard_operator", return_value=object()):
            forwarded = await api.proactive_diagnostic()
        self.assertEqual(forwarded["data"]["state"], "passed", forwarded)
        self.assertTrue(app.proactive.contact.await_args.kwargs["diagnostic_allow_linked_accounts"])
        self.assertTrue(forwarded["data"]["allow_linked_accounts"])
        task.reason = "owner_result"
        app.proactive.observe = lambda *_args: Outcome.success({"skipped": False, "delivery": "cancelled",
            "judge": None, "judge_allowed": None, "judge_reason": None, "receipt_ref": None,
            "route_rejections": [{"member": {"platform": "napcat", "account_id": "bot-a", "native_account_id": "peer-a"},
                                  "code": "account_link_transport_unavailable"}]})
        with patch("astrbot_host.setup_api.request", request), \
             patch("astrbot_host.setup_api.ContactManagement", ContactManager), \
             patch("astrbot_host.setup_api.dashboard_operator", return_value=object()):
            rejected = (await api.proactive_diagnostic())["data"]
        self.assertEqual(rejected["code"], "account_link_all_unavailable")
        self.assertIn("napcat · bot-a · peer-a", rejected["error"])
        self.assertIn("平台连接不可用", rejected["error"])
        self.assertNotIn("owner_result", rejected["error"])
        delivery_stage = next(s for s in rejected["stages"] if s["stage"] == "delivery")
        self.assertEqual(delivery_stage["state"], "failed")
        self.assertIn("account_link_transport_unavailable", delivery_stage["detail"])
        before = app.proactive.contact.await_count
        request.body.return_value = json.dumps({"purpose": "news", "confirm_delivery": True,
            "synthetic_event": True, "allow_linked_accounts": "true"}).encode("utf-8")
        with patch("astrbot_host.setup_api.request", request):
            invalid = await api.proactive_diagnostic()
        self.assertEqual(invalid["data"]["code"], "proactive_test_confirmation_required")
        self.assertEqual(app.proactive.contact.await_count, before)

    async def test_proactive_diagnostic_recovers_recipient_from_current_core_identity(self):
        context = NS(scope=NS(kind=ScopeKind.PRIVATE))
        task = NS(task_id="diagnostic-task", state="succeeded", reason=None)
        route = {"id": "weather_event", "label": "天气观测生产器", "variant": "weather"}
        candidate = {"opportunity": object(), "intents": (NS(purpose="environment",
            thought=NS(summary="角色配置地点的当前天气观测：晴，18℃。")),),
            "role_instruction": "role instructions", "route": route, "diagnostic_origin": {
                "_diagnostic": {"route_id": "weather_event", "batch_id": "batch-1",
                    "purpose": "environment", "event_key": "event-1", "event_hash": "hash-1", "role_hash": "role-1"},
                "weather_event": {"slot": "slot-1"}}}
        app = NS(state="running", now=lambda: NOW)
        app.proactive = NS(contact=AsyncMock(return_value=Outcome.success(NS(task=task))),
            observe=lambda _context, _task_id: Outcome.success({"skipped": False, "delivery": "delivered",
                "judge": "allowed", "judge_allowed": True, "judge_reason": None, "receipt_ref": "receipt-1"}))
        app.tasks = NS(read=lambda _context, _task_id: Outcome.success(task))
        app.contact_schedule = NS(diagnostic_candidate=AsyncMock(return_value=candidate))
        session = NS(application=app, synchronize=AsyncMock(return_value=(context, "role instructions")))
        target = NS(target_id="private-core", platform_id="qq-main", account_id="100",
                    bot_id="staging-bot", participant_id="200")
        controller = NS(session=session, last_session=None, runtime=object(), now=lambda: NOW,
            start=AsyncMock(return_value=Outcome.success({})), _multi_host=True,
            proactive_diagnostic_target=AsyncMock(return_value=target))
        api = SetupWebAPI.__new__(SetupWebAPI)
        api.controller = controller
        api._test_lock = asyncio.Lock()
        api._binding = lambda: ({"bound": True, "pending": False,
            "platform_id": target.platform_id, "account_id": target.account_id,
            "participant_id": target.participant_id} if controller.proactive_diagnostic_target.await_count
            else {"bound": False, "pending": False})

        class ContactManager:
            def __init__(self, _app, _context):
                pass

            def status(self, _operator):
                return Outcome.success({"purposes": {"environment": {"allowed": True, "reason": None}}})

        payload = json.dumps({"purpose": "environment", "confirm_delivery": True}).encode("utf-8")
        request = NS(username="administrator", query={}, body=AsyncMock(return_value=payload))
        with patch("astrbot_host.setup_api.request", request), \
             patch("astrbot_host.setup_api.ContactManagement", ContactManager), \
             patch("astrbot_host.setup_api.dashboard_operator", return_value=object()):
            response = await api.proactive_diagnostic()

        result = response["data"]
        self.assertEqual(result["state"], "passed", result)
        self.assertEqual(result["recipient"], "core_administrator")
        session.synchronize.assert_awaited_once_with(target)
        self.assertEqual(controller.proactive_diagnostic_target.await_count, 2)
        app.proactive.contact.assert_awaited_once()

    async def test_proactive_diagnostic_only_bypasses_master_and_time_gates(self):
        context = NS(scope=NS(kind=ScopeKind.PRIVATE))
        task = NS(task_id="diagnostic-task", state="succeeded", reason=None)
        candidate = {"opportunity": object(), "intents": (NS(purpose="care",
            thought=NS(summary="对方刚才明确说最近很累。")),), "role_instruction": "role instructions",
            "route": {"id": "relationship_event", "label": "关系语境候选", "variant": "care"},
            "diagnostic_origin": {"_diagnostic": {"route_id": "relationship_event", "batch_id": "batch-1",
                "purpose": "care", "event_key": "event-1", "event_hash": "hash-1", "role_hash": "role-1"},
                "relationship_event": {"purpose": "care"}}}
        app = NS(state="running", now=lambda: NOW)
        app.proactive = NS(
            contact=AsyncMock(return_value=Outcome.success(NS(task=task))),
            observe=lambda _context, _task_id: Outcome.success({"skipped": False, "delivery": "delivered",
                "judge": None, "judge_allowed": None, "judge_reason": None, "receipt_ref": "receipt-1"}))
        app.tasks = NS(read=lambda _context, _task_id: Outcome.success(task))
        app.contact_schedule = NS(diagnostic_candidate=AsyncMock(return_value=candidate))
        session = NS(application=app)
        controller = NS(session=session, last_session=None, runtime=object(), now=lambda: NOW,
            start=AsyncMock(return_value=Outcome.success({})))
        api = SetupWebAPI.__new__(SetupWebAPI)
        api.controller = controller
        api._test_lock = asyncio.Lock()
        api._setup_context = AsyncMock(return_value=(session, context, "role instructions"))
        api._binding = lambda: {"bound": True, "pending": False}

        preferences = {"enabled": True, "care.enabled": True}
        blocked_reason = "proactive_quiet_hours"

        class ContactManager:
            def __init__(self, _app, _context):
                pass

            def status(self, _operator):
                return Outcome.success({"settings": preferences,
                    "purposes": {"care": {"allowed": False, "reason": blocked_reason}}})

        payload = json.dumps({"purpose": "care", "confirm_delivery": True}).encode("utf-8")
        request = NS(username="administrator", query={}, body=AsyncMock(return_value=payload))
        for master, purpose_enabled, blocked_reason, permitted in (
                (True, True, "proactive_quiet_hours", True),
                (True, True, "proactive_paused", True),
                (False, True, "proactive_disabled", True),
                (False, False, "proactive_disabled", False),
                (True, False, "proactive_disabled", False),
                (True, True, "authorization_revoked", False)):
            with self.subTest(master=master, purpose=purpose_enabled, reason=blocked_reason):
                preferences.update(enabled=master, **{"care.enabled": purpose_enabled})
                app.proactive.contact.reset_mock()
                app.contact_schedule.diagnostic_candidate.reset_mock()
                with patch("astrbot_host.setup_api.request", request), \
                     patch("astrbot_host.setup_api.ContactManagement", ContactManager), \
                     patch("astrbot_host.setup_api.dashboard_operator", return_value=object()):
                    response = await api.proactive_diagnostic()
                result = response["data"]
                if permitted:
                    self.assertEqual(result["state"], "passed", result)
                    self.assertEqual(result["delivery_state"], "delivered")
                    app.proactive.contact.assert_awaited_once()
                    self.assertTrue(app.proactive.contact.await_args.kwargs["administrator_test"])
                else:
                    self.assertEqual(result["state"], "failed", result)
                    self.assertEqual(result["code"], blocked_reason)
                    app.proactive.contact.assert_not_awaited()
                    app.contact_schedule.diagnostic_candidate.assert_not_awaited()
                self.assertEqual(preferences["enabled"], master)

    async def test_proactive_diagnostic_without_a_real_source_never_calls_contact(self):
        context = NS(scope=NS(kind=ScopeKind.PRIVATE))
        app = NS(state="running", now=lambda: NOW)
        app.proactive = NS(contact=AsyncMock())
        app.contact_schedule = NS(diagnostic_candidate=AsyncMock(side_effect=TaskError(
            "contact_diagnostic_source_required", "no current news source")))
        session = NS(application=app)
        controller = NS(session=session, last_session=None, runtime=object(), now=lambda: NOW,
            start=AsyncMock(return_value=Outcome.success({})))
        api = SetupWebAPI.__new__(SetupWebAPI)
        api.controller = controller
        api._test_lock = asyncio.Lock()
        api._setup_context = AsyncMock(return_value=(session, context, "role instructions"))
        api._binding = lambda: {"bound": True, "pending": False}

        class ContactManager:
            def __init__(self, _app, _context):
                pass

            def status(self, _operator):
                return Outcome.success({"purposes": {"news": {"allowed": True, "reason": None}, "screen": {"allowed": True, "reason": None}}})

        payload = json.dumps({"purpose": "news", "confirm_delivery": True}).encode("utf-8")
        request = NS(username="administrator", query={}, body=AsyncMock(return_value=payload))
        with patch("astrbot_host.setup_api.request", request), \
             patch("astrbot_host.setup_api.ContactManagement", ContactManager), \
             patch("astrbot_host.setup_api.dashboard_operator", return_value=object()):
            response = await api.proactive_diagnostic()

        result = response["data"]
        self.assertEqual(result["state"], "failed")
        self.assertEqual(result["code"], "contact_diagnostic_source_required")
        self.assertEqual(result["stage"], "trusted_candidate")
        self.assertEqual(result["failure_title"], "当前用途没有可核验的测试机会")
        self.assertIn("阶段记录", result["explanation"])
        self.assertIn("关系表达类使用已完成的私聊窗口和用途设置", result["suggestion"])
        self.assertEqual(result["stages"][-1], {"stage": "trusted_candidate", "state": "failed"})
        self.assertTrue(all(stage["state"] == "passed" for stage in result["stages"][:-1]))
        app.proactive.contact.assert_not_awaited()
        app.contact_schedule.diagnostic_candidate.assert_awaited_once_with(context, "news", at=NOW, test_id=ANY)

        app.contact_schedule.diagnostic_candidate.side_effect = DiagnosticSourceError(
            "model_timeout", "视觉模型结果未知", stage="screen_interpretation", state="unknown",
            task_id="vision-task", stages=[{"stage": "screen_capture", "state": "passed"}])
        request.body.return_value = json.dumps({"purpose": "screen", "confirm_delivery": True}).encode("utf-8")
        with patch("astrbot_host.setup_api.request", request), \
             patch("astrbot_host.setup_api.ContactManagement", ContactManager), \
             patch("astrbot_host.setup_api.dashboard_operator", return_value=object()):
            unknown = (await api.proactive_diagnostic())["data"]
        self.assertEqual((unknown["state"], unknown["stage"], unknown["task_id"]),
                         ("unknown", "screen_interpretation", "vision-task"))
        self.assertEqual(unknown["stages"][-2:], [{"stage": "screen_capture", "state": "passed"},
                                                {"stage": "screen_interpretation", "state": "unknown"}])
        app.proactive.contact.assert_not_awaited()

    async def bind_core_window(self, persona_id="original"):
        write_binding(self.controller.binding_root,
                      PendingBinding("qq-main", "100", "200", persona_id))
        result = await self.call("confirm_binding")
        self.assertEqual(result["status"], "ok", result)

    def _binding(self):
        return self.controller.binding_state()

    async def enter_model_step(self):
        self.attach_config_writer()
        await self.bind_core_window()
        self.assertIsNone(self.controller.runtime)
        status = await self.call("status")
        self.assertEqual(status["data"]["step"], "model")

    async def test_binding_precedes_model_and_does_not_initialize_the_runtime(self):
        initial = await self.call("status")
        self.assertEqual(initial["data"]["step"], "binding")
        await self.enter_model_step()
        self.assertEqual(self.message_calls(), [])
        self.assertEqual(self.native.provider.client.state.calls, [])

    async def test_wizard_settings_save_before_workers_start_and_survive_reload(self):
        async def config_request(*, body=None, query=()):
            path = "/astrbot_plugin_private_companion/setup/config"
            is_write = body is not None
            if is_write:
                path += "/configure"
            request = Request({
                "type": "http", "method": "POST" if is_write else "GET", "path": path,
                "headers": [(b"content-type", b"application/json")],
                "query_string": urlencode(query).encode("utf-8"),
            }, receive=AsyncMock(return_value={
                "type": "http.request", "more_body": False,
                "body": json.dumps(body, ensure_ascii=False).encode("utf-8"),
            }))
            handler = self.api.config_configure if is_write else self.api.config_status
            with bind_request_context(PluginRequest(request, username="administrator")):
                return await handler()

        await self.enter_model_step()
        self.assertEqual((await self.call("model", {"provider_id": "native-model"}))["status"], "ok")
        cases = {
            "proactive.contact": ("enabled", True),
            "life": ("sleep_enabled", True),
            "group_participation": ("enable_group_interjection", True),
        }
        query = {"sections": ",".join(cases)}
        before = await config_request(query=query)
        self.assertEqual(before["status"], "ok", before)
        for rejected_query in (
            {**query, "target_id": "different-window"},
            [("sections", "proactive.contact"), ("sections", "life")],
        ):
            denied = await config_request(query=rejected_query)
            self.assertEqual(denied["data"]["code"], "configuration_request_invalid")
        for section, (field, value) in cases.items():
            with self.subTest(section=section):
                token = before["data"]["sections"][section]["edit_token"]
                result = await config_request(body={
                    "section": section, "operation_key": "setup-" + section,
                    "edit_token": token, "changes": {field: value},
                })
                self.assertEqual(result["status"], "ok", result)
        profiles = (await self.call("profile"))["data"]
        profile = await self.call("save_profile", {"target": "role_profile",
            "operation_key": "setup-role-profile", "edit_token": profiles["role_profile"]["edit_token"],
            "changes": {"occupation": "学生"}})
        self.assertEqual(profile["status"], "ok", profile)
        self.assertEqual(self.controller.session.application.state, "new")
        self.assertEqual(self.message_calls(), [])
        self.assertEqual(self.native.provider.client.state.calls, [])
        self.assertTrue((await self.controller.load_existing()).is_success)
        reread = await config_request(query=query)
        self.assertEqual(reread["status"], "ok", reread)
        for section, (field, value) in cases.items():
            self.assertEqual(reread["data"]["sections"][section]["settings"][field], value)

    async def test_fresh_active_test_can_run_without_prior_conversation(self):
        await self.enter_model_step()
        self.assertEqual((await self.call("model", {"provider_id": "native-model"}))["status"], "ok")
        for step in ("model", "knowledge", "relationships"):
            self.assertEqual((await self.call("complete", {"step": step, "skipped": step != "model"}))["status"], "ok")
        await self.skip_optional_setup_sections()
        self.prepare_contact_model("今天有件小事想和你说。")
        self.native.platform.client._api._wsr_api.result = {"message_id": -456}

        started = await self.call("proactive_test", {"enable_proactive": True})
        self.assertEqual(started["data"]["state"], "started", started)
        receipt = await self.wait_for_test()
        self.assertEqual(receipt["state"], "delivered", receipt)
        self.assertEqual(receipt["route"]["id"], "synthetic_event")
        self.assertEqual(len(self.message_calls()), 1)

    async def test_setup_saves_config_data_without_copying_host_locks(self):
        class HostConfig(dict):
            pass

        self.config = HostConfig(self.config)
        self.config.save_lock = threading.Lock()
        self.controller.config = self.config
        await self.enter_model_step()
        result = await self.call("model", {"provider_id": "native-model"})
        self.assertEqual(result["status"], "ok", result)

    async def test_model_selection_persists_and_prepares_before_knowledge(self):
        await self.enter_model_step()

        result = await self.call("model", {"provider_id": "native-model"})

        self.assertEqual(result["status"], "ok", result)
        self.assertEqual(self.config["model"]["provider_id"], "native-model")
        self.assertIsNotNone(self.controller.runtime)
        self.assertFalse(self.controller.status()["accepting"])
        status = await self.call("status")
        self.assertEqual(status["data"]["step"], "model")
        advanced = await self.call("complete", {"step": "model", "skipped": False})
        self.assertEqual(advanced["status"], "ok", advanced)
        self.assertEqual((await self.call("status"))["data"]["step"], "knowledge")
        self.assertEqual(self.message_calls(), [])
        self.assertEqual(self.native.provider.client.state.calls, [])

    async def test_model_can_be_saved_while_the_shared_host_is_running(self):
        await self.enter_model_step()
        with patch.object(self.controller, "initialize_profile",
                          AsyncMock(return_value=Outcome.failed("host_must_stop", "host is running"))):
            result = await self.call("model", {"provider_id": "native-model"})
        self.assertEqual(result["status"], "ok", result)
        self.assertTrue(result["data"].get("restart_required"))

    async def test_model_selection_rejects_unloaded_provider_without_saving(self):
        await self.enter_model_step()

        result = await self.call("model", {"provider_id": "missing-model"})

        self.assertEqual(result["data"]["code"], "host_provider_unavailable")
        self.assertEqual(self.config["model"]["provider_id"], "native-model")
        self.assertIsNone(self.controller.runtime)

    async def test_model_selection_accepts_namespaced_astrbot_provider_id(self):
        provider_id = "deepseek/deepseek-flash"
        provider = FakeProvider()
        provider.provider_config["id"] = provider_id
        provider.meta = lambda: NS(id=provider_id, name=provider_id)
        providers = {"native-model": self.native.provider, provider_id: provider}
        self.native.get_all_providers = lambda: list(providers.values())
        self.native.get_provider_by_id = lambda selected: providers.get(selected)
        await self.enter_model_step()

        result = await self.call("model", {"provider_id": provider_id})

        self.assertEqual(result["status"], "ok", result)
        self.assertEqual(self.config["model"]["provider_id"], provider_id)

    async def test_model_apply_failure_is_not_misreported_as_invalid_provider(self):
        await self.enter_model_step()
        self.controller.save_plugin_config = Mock(side_effect=ValueError("fixture write failure"))

        result = await self.call("model", {"provider_id": "native-model"})

        self.assertEqual(result["data"]["code"], "setup_model_apply_failed")
        self.assertEqual(self.config["model"]["provider_id"], "native-model")

    async def test_model_setup_uses_all_loaded_providers_without_registering_them(self):
        secondary = FakeProvider()
        secondary.provider_config["id"] = "secondary-model"
        secondary.meta = lambda: NS(id="secondary-model", name="Second model")
        providers = {"native-model": self.native.provider, "secondary-model": secondary}
        self.native.get_all_providers = lambda: list(providers.values())
        self.native.get_provider_by_id = lambda provider_id: providers.get(provider_id)
        await self.enter_model_step()

        result = await self.call("model", {"provider_id": "native-model"})

        self.assertEqual(result["status"], "ok", result)
        self.assertNotIn("additional_providers", self.config["model"])
        routes = await self.call("model_tasks")
        self.assertEqual(routes["status"], "ok", routes)
        self.assertEqual({item["id"] for item in routes["data"]["providers"]},
                         {"native-model", "secondary-model"})

    async def test_selecting_a_loaded_primary_clears_only_conflicting_legacy_routes(self):
        self.config["model"].update(
            additional_providers=[
                {"provider_id": "secondary-model", "max_output_tokens": 4096},
                {"provider_id": "other-model", "max_output_tokens": 1024},
            ],
            fallback_provider_id="secondary-model",
            replacement_rules='[{"keywords":["use other"],"provider_id":"other-model"}]',
        )
        secondary = FakeProvider()
        secondary.provider_config["id"] = "secondary-model"
        secondary.meta = lambda: NS(id="secondary-model", name="Second model")
        other = FakeProvider()
        other.provider_config["id"] = "other-model"
        other.meta = lambda: NS(id="other-model", name="Other model")
        providers = {"native-model": self.native.provider, "secondary-model": secondary, "other-model": other}
        self.native.get_all_providers = lambda: list(providers.values())
        self.native.get_provider_by_id = lambda provider_id: providers.get(provider_id)
        self.attach_config_writer()
        await self.enter_model_step()

        result = await self.call("model", {"provider_id": "secondary-model"})

        self.assertEqual(result["status"], "ok", result)
        self.assertEqual(self.config["model"]["provider_id"], "secondary-model")
        self.assertEqual(self.config["model"]["additional_providers"], [
            {"provider_id": "other-model", "max_output_tokens": 1024},
        ])
        self.assertEqual(self.config["model"]["fallback_provider_id"], "")
        self.assertIn('"provider_id":"other-model"', self.config["model"]["replacement_rules"])

    async def test_setup_reads_and_saves_task_routes_and_profiles_without_get_bodies(self):
        await self.enter_model_step()
        self.assertEqual((await self.call("model", {"provider_id": "native-model"}))["status"], "ok")

        routes = await self.call("model_tasks")
        profiles = await self.call("profile")

        self.assertEqual(routes["status"], "ok", routes)
        self.assertTrue(any(item["kind"] == "conversation.reply" for item in routes["data"]["tasks"]))
        self.assertEqual(profiles["status"], "ok", profiles)
        self.assertIn("role_profile", profiles["data"])
        self.assertIn("relationship_profile", profiles["data"])

        task = next(item for item in routes["data"]["tasks"] if item["kind"] == "conversation.reply")
        self.assertEqual(task["configuration_layer"], "role")
        saved = await self.call("configure_model_task", {
            "kind": task["kind"], "operation_key": "setup-route-test", "edit_token": task["edit_token"],
            "changes": {"provider": "native-model", "fallback": ""}, "reset": [],
        })
        self.assertEqual(saved["status"], "ok", saved)
        self.assertEqual(saved["data"]["task"]["configuration_layer"], "role")

    async def test_reset_binding_releases_the_confirmed_window_and_keeps_the_mapping(self):
        """🔴 `companion_unbind` 让操作员「先在开始使用里重置首次设置」，而此前没有任何实现。

        这条判据守三件事：
          ① 已确认的窗口能被页面重置回 pending（否则命令、页面、文档互相推责）；
          ② 重置**不动**已保存的账号/人格映射（换窗口不等于重配全部）；
          ③ 重置后能**用当前映射**重新确认 —— 这才让人设改名之类的漂移在页面上可修。
        """
        await self.controller.terminate()
        self.config["staging"]["enabled"] = False
        self.config["multi_host"] = {"enabled": True, "installation_id": "setup-reset"}
        self.controller = AstrBotMultiController(self.native, self.config, self.root,
                                                 native_types=self.types, now=lambda: NOW)
        self.api = SetupWebAPI(self.controller)
        self.native.persona_manager.get_persona_v3_by_id = lambda persona_id: (
            self.native.persona if persona_id == "original" else None)
        self.attach_config_writer()

        await self.bind_core_window()
        self.assertTrue(self._binding()["confirmed"])
        personas_before = deepcopy(self.config["multi_host"]["personas"])
        targets_before = deepcopy(self.config["multi_host"]["targets"])

        # 反向判据：不带确认字段的请求必须被拒（这不是一次随手误点的操作）。
        rejected = await self.call("reset_binding", {})
        self.assertEqual(rejected["status"], "error", rejected)
        self.assertTrue(self._binding()["confirmed"], "被拒的请求不该改动状态")

        reset = await self.call("reset_binding", {"confirm": True})
        self.assertEqual(reset["status"], "ok", reset)
        self.assertTrue(reset["data"]["reset"])
        binding = self._binding()
        self.assertFalse(binding["confirmed"])
        self.assertTrue(binding["pending"])
        self.assertEqual(self.config["multi_host"]["personas"], personas_before,
                         "重置绑定不能顺手删掉角色映射")
        self.assertEqual(self.config["multi_host"]["targets"], targets_before,
                         "重置绑定不能顺手删掉窗口目标")

        # 重置后必须能重新确认，且确认结果回到已绑定。
        again = await self.call("confirm_binding")
        self.assertEqual(again["status"], "ok", again)
        self.assertTrue(self._binding()["confirmed"])
        self.assertFalse(self._binding()["pending"])

    async def test_reset_binding_reports_a_missing_window_instead_of_pretending(self):
        """没有已确认窗口时必须如实报错，不能静默返回成功（假成功比报错更贵）。"""
        missing = await self.call("reset_binding", {"confirm": True})
        self.assertEqual(missing["status"], "error", missing)
        self.assertEqual(missing["data"]["code"], "setup_binding_missing")

    async def prepare_multi_setup(self):
        await self.controller.terminate()
        self.config["staging"]["enabled"] = False
        self.config["multi_host"] = {"enabled": True, "installation_id": "setup-shared"}
        self.controller = AstrBotMultiController(self.native, self.config, self.root,
                                                 native_types=self.types, now=lambda: NOW)
        self.api = SetupWebAPI(self.controller)
        self.native.persona_manager.get_persona_v3_by_id = lambda persona_id: (
            self.native.persona if persona_id == "original" else None)
        self.attach_config_writer()

    async def test_multi_mode_confirmation_seeds_the_first_private_target_and_persona(self):
        await self.prepare_multi_setup()
        await self.bind_core_window()

        target, persona = self.config["multi_host"]["targets"][0], self.config["multi_host"]["personas"][0]
        self.assertEqual((target["platform_id"], target["account_id"], target["participant_id"]),
                         ("qq-main", "100", "200"))
        self.assertEqual((persona["bot_id"], persona["persona_id"]), (target["bot_id"], "original"))
        self.assertIsNone(self.controller.settings_error)
        self.assertTrue(self.controller.binding_state()["configured_target"])

    async def test_binding_repairs_stale_poke_options_before_saving(self):
        self.config["poke"] = {"enabled": False, "replies": [], "back_times": 3, "retired": "old"}
        await self.prepare_multi_setup()
        await self.bind_core_window()
        self.assertIsNone(self.controller.settings_error)
        self.assertEqual(self.controller.poke_policy.back_times, 3)
        self.assertEqual(self.config["poke"], {"enabled": False, "back_times": 3})
        self.assertTrue(self._binding()["confirmed"])
        self.assertEqual((await self.call("confirm_binding"))["status"], "ok")
        self.assertEqual(len(self.config["multi_host"]["targets"]), 1)
        self.assertEqual(self.controller.repair_legacy_config(), {})

    async def test_offline_profile_uses_only_saved_confirmed_private_identity(self):
        await self.prepare_multi_setup()
        await self.bind_core_window()
        started = await self.controller.start()
        self.assertIsNone(started.failure, started.failure)
        clients = self.native.platform.client._wsr_api_clients
        online = (await self.call("profile"))["data"]
        client = clients.pop("100")
        empty = await self.call("profile")
        self.assertEqual(empty["data"]["code"], "host_account_offline")
        clients["100"] = client
        payload = {"target": "relationship_profile", "operation_key": "setup-offline",
                   "changes": {"default_nickname": "阿晴"},
                   "edit_token": online["relationship_profile"]["edit_token"]}
        saved = await self.call("save_profile", payload)
        self.assertEqual(saved["status"], "ok", saved)
        client = clients.pop("100")
        self.assertIn("101", clients)
        with patch.object(self.controller.runtime, "transaction", side_effect=AssertionError("unexpected write")):
            offline = await self.call("profile")
        self.assertEqual(offline["status"], "ok", offline)
        data = offline["data"]
        self.assertTrue(data["read_only"])
        self.assertEqual(data["offline_reason"], "host_account_offline")
        self.assertEqual(data["relationship_profile"]["settings"]["default_nickname"], "阿晴")
        for key in ("role_profile", "relationship_profile"):
            self.assertNotIn("edit_token", data[key])
        denied = await self.call("save_profile", {**payload, "changes": {"default_nickname": "修改"}})
        self.assertEqual(denied["data"]["code"], "host_account_offline")
        draft = await self.call("profile_draft")
        self.assertEqual(draft["data"]["code"], "host_account_offline")
        with patch.object(self.native, "get_platform_inst", return_value=None):
            missing = await self.call("profile")
            self.assertEqual(missing["data"]["offline_reason"], "host_platform_unavailable")
        with patch.object(self.api, "_binding", return_value={**self._binding(), "bot_id": "other-bot"}):
            rejected = await self.call("profile")
            self.assertEqual(rejected["data"]["code"], "host_account_offline")
        with patch.object(self.api, "_binding", return_value={**self._binding(), "role_id": "other-role"}):
            rejected = await self.call("profile")
            self.assertEqual(rejected["data"]["code"], "host_account_offline")
        with patch.object(self.api, "_binding", return_value={**self._binding(), "pending": True}):
            rejected = await self.call("profile")
            self.assertEqual(rejected["data"]["code"], "setup_binding_confirmation_required")
        clients["100"] = client
        restored = (await self.call("profile"))["data"]
        self.assertFalse(restored.get("read_only"))
        self.assertIn("edit_token", restored["relationship_profile"])
        self.assertEqual(restored["relationship_profile"]["settings"]["default_nickname"], "阿晴")

    async def test_proactive_diagnostic_target_uses_current_core_identity_and_rejects_ambiguity(self):
        await self.controller.terminate()
        self.config["staging"]["enabled"] = False
        self.config["multi_host"] = {"enabled": True, "installation_id": "setup-core-target"}
        self.controller = AstrBotMultiController(self.native, self.config, self.root,
                                                 native_types=self.types, now=lambda: NOW)
        self.api = SetupWebAPI(self.controller)
        self.native.persona_manager.get_persona_v3_by_id = lambda persona_id: (
            self.native.persona if persona_id == "original" else None)
        self.attach_config_writer()

        await self.bind_core_window()
        started = await self.controller.start()
        self.assertIsNone(started.failure, started.failure)
        from astrbot_host.binding_store import clear_binding
        self.assertTrue(clear_binding(self.controller.binding_root))

        target = self.controller.settings.targets[0]
        # The confirmed core window is provisioned as CORE, so clearing the
        # binding file still lets the unique configured target be recovered.
        self.assertEqual(await self.controller.proactive_diagnostic_target(), target)

        from companion_v2.identity_policy.models import AuthorizationTier
        from companion_v2.identity_policy.object_access import ObjectAccessPolicy
        policy = ObjectAccessPolicy(self.controller.runtime)
        binding = self.controller.binding_state()
        self.assertTrue(binding["bound"], binding)
        self.assertTrue(binding["recovered"], binding)
        session, context, _instruction = await self.api._setup_context()
        self.assertIs(session, self.controller.session)
        self.assertEqual(context.scope.native_scope_id, target.participant_id)
        test_session, test_context, _instruction = await self.api._test_context()
        self.assertIs(test_session, session)
        self.assertEqual(test_context.key, context.key)
        role_view = await self.api._role_view()
        self.assertEqual(role_view.target_id, target.target_id)
        self.assertEqual(role_view.role_id, context.role_binding.role.subject_id)

        from dataclasses import replace
        from astrbot_host.multi_settings import PrivateTarget
        second_target = PrivateTarget("second-core-target", target.platform_id, target.account_id,
                                      target.bot_id, "201")
        self.controller.settings = replace(self.controller.settings, targets=(target, second_target))
        second_actor = self.controller.authority.ensure_actor(second_target)
        policy.set_tier(second_actor.subject, AuthorizationTier.CORE,
                        expected_revision=policy.revision, observed_at=NOW)
        with self.assertRaises(TaskError) as ambiguous:
            await self.controller.proactive_diagnostic_target()
        self.assertEqual(ambiguous.exception.code, "setup_core_window_ambiguous")
        with self.assertRaises(TaskError) as setup_ambiguous:
            await self.api._setup_context()
        self.assertEqual(setup_ambiguous.exception.code, "setup_core_window_ambiguous")

    async def test_diagnostic_recipient_selection_is_independent_and_revalidates_core_identity(self):
        await self.controller.terminate()
        self.config["staging"]["enabled"] = False
        self.config["multi_host"] = {"enabled": True, "installation_id": "test-recipient-choice"}
        self.controller = AstrBotMultiController(self.native, self.config, self.root,
                                                 native_types=self.types, now=lambda: NOW)
        self.api = SetupWebAPI(self.controller)
        self.native.persona_manager.get_persona_v3_by_id = lambda key: self.native.persona if key == "original" else None
        self.attach_config_writer()
        await self.bind_core_window()
        self.assertIsNone((await self.controller.start()).failure)
        first = self.controller.settings.targets[0]
        original_binding = self.controller._parked_binding()
        document = await self.call("proactive_recipients")
        self.assertEqual(document["data"]["selected_target_id"], first.target_id)
        self.assertFalse(document["data"]["selection_required"])

        from dataclasses import replace
        from astrbot_host.multi_settings import PrivateTarget
        from companion_v2.identity_policy.models import AuthorizationTier
        from companion_v2.identity_policy.object_access import ObjectAccessPolicy
        second = PrivateTarget("second-core", first.platform_id, first.account_id, first.bot_id, "201")
        outsider = PrivateTarget("not-core", first.platform_id, first.account_id, first.bot_id, "202")
        self.controller.settings = replace(self.controller.settings, targets=(first, second, outsider))
        self.controller.session.sync_settings(self.controller.settings)
        actor = self.controller.authority.ensure_actor(second)
        self.controller.authority.ensure_actor(outsider)
        policy = ObjectAccessPolicy(self.controller.runtime)
        policy.set_tier(actor.subject, AuthorizationTier.CORE, expected_revision=policy.revision, observed_at=NOW)
        document = (await self.call("proactive_recipients"))["data"]
        self.assertEqual({row["target_id"] for row in document["candidates"]}, {first.target_id, second.target_id})
        self.assertTrue(document["selection_required"])
        with self.assertRaises(TaskError) as missing:
            await self.api._proactive_diagnostic_target()
        self.assertEqual(missing.exception.code, "proactive_recipient_required")
        self.assertEqual((await self.call("save_proactive_recipient", {"target_id": outsider.target_id}))["data"]["code"],
                         "proactive_recipient_invalid")
        self.assertEqual((await self.call("save_proactive_recipient", {"target_id": second.target_id}, username="api_key:test"))["data"]["code"],
                         "dashboard_identity_required")
        saved = await self.call("save_proactive_recipient", {"target_id": second.target_id})
        self.assertEqual(saved["data"]["selected_target_id"], second.target_id)
        self.api = SetupWebAPI(self.controller)  # disk preference survives API recreation
        self.assertEqual(await self.api._proactive_diagnostic_target(), second)
        _session, context, _instruction = await self.api._proactive_diagnostic_context(second)
        self.assertEqual(context.scope.native_scope_id, "201")
        self.assertEqual(self.controller._parked_binding(), original_binding, "test selection must not rebind setup")
        async with self.api._test_lock:
            self.assertEqual((await self.call("save_proactive_recipient", {"target_id": first.target_id}))["data"]["code"],
                             "proactive_test_busy")
        # Revoked CORE status is never trusted just because a target was saved.
        policy.set_tier(actor.subject, AuthorizationTier.STANDARD, expected_revision=policy.revision, observed_at=NOW)
        with self.assertRaises(TaskError) as revoked:
            await self.api._proactive_diagnostic_context(second)
        self.assertEqual(revoked.exception.code, "proactive_recipient_changed")
        self.assertEqual(await self.api._proactive_diagnostic_target(), first, "sole remaining CORE is automatic")
        # Even a stale confirmed setup window must not block a unique live CORE.
        write_binding(self.controller.binding_root, PendingBinding(first.platform_id, first.account_id, "999", "original", True))
        self.assertEqual(await self.api._proactive_diagnostic_target(), first)
        _session, context, _instruction = await self.api._proactive_diagnostic_context(first)
        self.assertEqual(context.scope.native_scope_id, first.participant_id)

    async def test_active_test_is_persisted_and_never_replayed(self):
        await self.enter_model_step()
        self.assertEqual((await self.call("model", {"provider_id": "native-model"}))["status"], "ok")
        self.assertEqual((await self.call("complete", {"step": "model", "skipped": False}))["status"], "ok")
        self.assertEqual((await self.call("complete", {"step": "knowledge", "skipped": True}))["status"], "ok")
        self.assertEqual((await self.call("complete", {"step": "relationships", "skipped": True}))["status"], "ok")
        await self.skip_optional_setup_sections()
        await self.prepare_trusted_conversation_source()

        generated_text = "想起你说过的航行计划。"
        self.prepare_contact_model(generated_text)
        self.native.platform.client._api._wsr_api.result = {"message_id": -456}
        first = await self.call("proactive_test", {"enable_proactive": True})
        again = await self.call("proactive_test", {"enable_proactive": True})
        receipt = await self.wait_for_test()

        self.assertEqual(first["data"]["state"], "started")
        self.assertEqual(again["data"]["state"], "started")
        self.assertEqual(receipt["state"], "delivered", receipt)
        calls = self.message_calls()
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[1][0], "send_private_msg")
        self.assertIn(generated_text, json.dumps(calls[1][1], ensure_ascii=False))
        self.assertEqual(len(self.native.provider.client.state.calls), 2)
        from astrbot_host.management_identity import dashboard_operator
        from companion_v2.proactive.management import ContactManagement
        session = self.controller.session or self.controller.last_session
        settings = ContactManagement(session.application, session.profile.target).status(
            dashboard_operator(self.controller.runtime, "administrator", at=NOW)).unwrap()["settings"]
        self.assertFalse(settings["enabled"])
        self.assertFalse(settings["automatic_enabled"])

    async def test_proactive_poll_does_not_load_host_catalog_or_upgrade_plan(self):
        from astrbot_host.setup_state import SETUP_STEPS
        for step in SETUP_STEPS:
            self.api.progress.complete(step)
        self.api.progress.begin_proactive_test(attempt_id="poll-only", started_at=NOW.isoformat())
        self.api._test_task = asyncio.get_running_loop().create_future()
        try:
            with patch.object(self.controller, "status", side_effect=AssertionError("host discovery")), \
                    patch("astrbot_host.upgrade_setup.UpgradeSetup.plan", new=AsyncMock(
                        side_effect=AssertionError("migration discovery"))):
                result = await self.call("proactive_test_status")
            self.assertEqual(result["status"], "ok", result)
            self.assertEqual(result["data"]["proactive_test"]["state"], "started")
            self.assertFalse(result["data"]["ready"])
            denied = await self.call("proactive_test_status", username="api_key:fixture")
            self.assertEqual(denied["data"]["code"], "dashboard_identity_required")
        finally:
            self.api._test_task.cancel()

    async def test_proactive_test_stops_when_generation_has_already_failed(self):
        from astrbot_host.setup_state import SETUP_STEPS
        for step in SETUP_STEPS:
            self.api.progress.complete(step)
        manager = NS(status=Mock(return_value=Outcome.success({"settings": {"enabled": True}})))
        candidate = {"opportunity": object(), "intents": (), "role_instruction": "fixture",
                     "route": {"id": "chat", "label": "chat", "variant": "fixture"},
                     "diagnostic_origin": {}}
        for generation in ("failed", "cancelled", "expired", "dead_letter", "uncertain"):
            with self.subTest(generation=generation):
                self.api.progress.path.unlink(missing_ok=True)
                for step in SETUP_STEPS:
                    self.api.progress.complete(step)
                self.api.progress.begin_proactive_test(attempt_id=generation, started_at=NOW.isoformat())
                app = NS(
                    contact_schedule=NS(diagnostic_candidate=AsyncMock(return_value=candidate)),
                    tasks=NS(read=Mock(return_value=Outcome.success(NS(reason="model_generation_failed")))),
                    proactive=NS(task_id=Mock(return_value="task-1"),
                        contact=AsyncMock(return_value=Outcome.success(NS(task=NS(task_id="task-1")))),
                        observe=Mock(return_value=Outcome.success({"generation": generation,
                            "delivery": None, "judge": None, "skipped": False}))))
                with patch.object(self.api, "_test_context", new=AsyncMock(return_value=(NS(application=app), object(), ""))), \
                        patch("astrbot_host.setup_api.dashboard_operator", return_value=object()), \
                        patch("astrbot_host.setup_api.ContactManagement", return_value=manager), \
                        patch.object(self.api, "_restore_test_contact_permission_with_context"), \
                        patch("astrbot_host.setup_api.asyncio.sleep", new=AsyncMock(
                            side_effect=AssertionError("a terminal generation must not keep polling"))):
                    await self.api._execute_proactive_test("administrator", generation)
                receipt = self.api.progress.read()["proactive_test"]
                self.assertEqual(receipt["state"], "unknown" if generation == "uncertain" else "failed")
                self.assertEqual(receipt["error_code"], "setup_contact_generation_failed")
                states = {item["stage"]: item["state"] for item in receipt["stages"]}
                self.assertEqual(states["model_generation"], "failed")
                self.assertEqual(states["delivery"], "skipped")
                app.proactive.observe.assert_called_once()

    async def test_recipient_confirmation_finishes_unknown_test_without_sending_again(self):
        await self.enter_model_step()
        await self.call("model", {"provider_id": "native-model"})
        await self.call("complete", {"step": "model", "skipped": False})
        await self.call("complete", {"step": "knowledge", "skipped": True})
        await self.call("complete", {"step": "relationships", "skipped": True})
        await self.skip_optional_setup_sections()
        await self.prepare_trusted_conversation_source()
        self.prepare_contact_model()
        reverse_api = self.native.platform.client._api._wsr_api
        reverse_api.error = TimeoutError("the message may have been sent")
        self.assertEqual((await self.call("proactive_test", {"enable_proactive": True}))["data"]["state"], "started")
        receipt_after_test = await self.wait_for_test()
        self.assertEqual(receipt_after_test["state"], "unknown", receipt_after_test)
        self.assertEqual((await self.call("proactive_test", {"enable_proactive": True}))["data"]["code"],
                         "setup_test_non_replayable")
        receipt = self.api.progress.read()["proactive_test"]

        stale = await self.call("confirm_proactive_test", {"attempt_id": "another-attempt"})
        self.assertEqual(stale["data"]["code"], "setup_test_confirmation_invalid")
        denied = await self.call("confirm_proactive_test", {"attempt_id": receipt["attempt_id"]},
                                 username="api_key:fixture")
        self.assertEqual(denied["data"]["code"], "dashboard_identity_required")
        self.assertFalse(self.api.progress.read()["ready"])

        sends_before_confirmation = len(self.message_calls())
        confirmed = await self.call("confirm_proactive_test", {"attempt_id": receipt["attempt_id"]})
        self.assertEqual(confirmed["data"]["state"], "received")
        self.assertTrue(confirmed["data"]["ready"])
        saved = self.api.progress.read()["proactive_test"]
        self.assertEqual(saved["finished_at"], receipt["finished_at"])
        self.assertEqual(saved["confirmed_by"], "administrator")
        self.assertEqual((await self.call("proactive_test", {"enable_proactive": True}))["data"]["state"], "received")
        self.assertEqual(len(self.message_calls()), sends_before_confirmation)

        await self.controller.terminate()
        self.controller = self.make_single_controller()
        self.api = SetupWebAPI(self.controller)
        self.assertEqual((await self.call("status"))["data"]["step"], "complete")

    async def test_recipient_confirmation_cannot_complete_setup_without_a_test(self):
        await self.enter_model_step()
        denied = await self.call("proactive_test", {"enable_proactive": False})
        self.assertEqual(denied["data"]["code"], "setup_proactive_opt_in_required")
        result = await self.call("confirm_proactive_test", {"attempt_id": "unstarted"})
        self.assertEqual(result["data"]["code"], "setup_test_confirmation_invalid")
        self.assertFalse(self.api.progress.read()["ready"])
        self.assertEqual(self.message_calls(), [])

    async def test_completed_guide_survives_plugin_restart_without_reopening_setup_steps(self):
        await self.enter_model_step()
        self.assertEqual((await self.call("model", {"provider_id": "native-model"}))["status"], "ok")
        self.assertEqual((await self.call("complete", {"step": "model", "skipped": False}))["status"], "ok")
        self.assertEqual((await self.call("complete", {"step": "knowledge", "skipped": True}))["status"], "ok")
        self.assertEqual((await self.call("complete", {"step": "relationships", "skipped": True}))["status"], "ok")
        await self.skip_optional_setup_sections()
        await self.prepare_trusted_conversation_source()
        self.prepare_contact_model()
        self.assertEqual((await self.call("proactive_test", {"enable_proactive": True}))["data"]["state"], "started")
        receipt = await self.wait_for_test()
        self.assertEqual(receipt["state"], "delivered", receipt)

        await self.controller.terminate()
        self.controller = self.make_single_controller()
        self.api = SetupWebAPI(self.controller)
        status = await self.call("status")

        self.assertEqual(status["data"]["step"], "complete")
        self.assertTrue(status["data"]["ready"])
        self.assertFalse(status["data"]["host"]["accepting"])

    async def test_interrupted_test_restores_contact_permission_after_plugin_restart(self):
        await self.enter_model_step()
        self.assertEqual((await self.call("model", {"provider_id": "native-model"}))["status"], "ok")
        self.assertEqual((await self.call("complete", {"step": "model", "skipped": False}))["status"], "ok")
        self.assertEqual((await self.call("complete", {"step": "knowledge", "skipped": True}))["status"], "ok")
        self.assertEqual((await self.call("complete", {"step": "relationships", "skipped": True}))["status"], "ok")
        await self.skip_optional_setup_sections()

        started = await self.controller.start()
        self.assertIsNone(started.failure, started.failure)
        from astrbot_host.management_identity import dashboard_operator
        from companion_v2.proactive.management import ContactManagement

        session = self.controller.session or self.controller.last_session
        context = session.profile.target
        operator = dashboard_operator(self.controller.runtime, "administrator", at=NOW)
        manager = ContactManagement(session.application, context)
        from companion_v2.configuration.management import ProactiveContactManagement
        public = ProactiveContactManagement(session.application, context)
        public.configure(operator, {"operation_key": "master-off-before-setup-test",
            "edit_token": public.status(operator).unwrap()["edit_token"], "changes": {"enabled": False}}).unwrap()
        current = manager.status(operator).unwrap()
        attempt_id = "interrupted-setup-test"
        self.api.progress.begin_proactive_test(attempt_id=attempt_id, started_at=NOW.isoformat())
        self.api.progress.record_test_contact_permission(attempt_id=attempt_id, enabled_before=False)
        manager.configure(operator, {"operation_key": "setup-test-" + attempt_id,
            "edit_token": current["edit_token"], "changes": {"enabled": True}}).unwrap()

        await self.controller.terminate()
        self.controller = self.make_single_controller()
        self.api = SetupWebAPI(self.controller)
        status = await self.call("status")

        self.assertEqual(status["status"], "ok", status)
        self.assertEqual(status["data"]["proactive_test"]["state"], "unknown")
        self.assertEqual(status["data"]["proactive_test"]["error_code"], "setup_test_interrupted")
        self.assertTrue(status["data"]["proactive_test"]["contact_permission_restored"])
        recovered_session = self.controller.session or self.controller.last_session
        restored = ContactManagement(recovered_session.application, context).status(
            dashboard_operator(self.controller.runtime, "administrator", at=NOW)).unwrap()["settings"]
        self.assertFalse(restored["enabled"])
        self.assertFalse(restored["automatic_enabled"])
        from companion_v2.proactive.configuration import GROUP, target_for
        recovered_identity = recovered_session.application.tasks.identity
        self.assertTrue(any(grant.capability == GROUP and grant.grant_id.startswith("proactive-managed:")
            and grant.state.value == "active" for grant in recovered_identity.snapshot().grants))
        legacy = recovered_session.application.configuration.store.read_one(
            "SELECT value_json FROM configuration_values WHERE target_key = ? AND field_id = ?",
            (target_for(context).key, GROUP + ".enabled"))
        self.assertEqual(legacy["value_json"], "false")
        self.assertEqual(self.message_calls(), [])

        started = await self.controller.start()
        self.assertIsNone(started.failure, started.failure)
        active_session = self.controller.session
        active_context = active_session.profile.target
        operator = dashboard_operator(self.controller.runtime, "administrator", at=NOW)
        manager = ContactManagement(active_session.application, active_context)
        current = manager.status(operator).unwrap()
        manager.configure(operator, {"operation_key": "reenable-after-setup-test",
            "edit_token": current["edit_token"], "changes": {"enabled": True}}).unwrap()
        access = active_session.application.tasks.identity.authorize(
            active_context.actor, scope=active_context.scope, capability=GROUP, observed_at=NOW)
        self.assertTrue(access.is_success, access.failure)

    async def test_reconnect_route_starts_only_a_completed_setup(self):
        denied = await self.call("reconnect_host")
        self.assertEqual(denied["data"]["code"], "setup_completion_required")

        await self.enter_model_step()
        self.assertEqual((await self.call("model", {"provider_id": "native-model"}))["status"], "ok")
        self.assertEqual((await self.call("complete", {"step": "model", "skipped": False}))["status"], "ok")
        self.assertEqual((await self.call("complete", {"step": "knowledge", "skipped": True}))["status"], "ok")
        self.assertEqual((await self.call("complete", {"step": "relationships", "skipped": True}))["status"], "ok")
        await self.skip_optional_setup_sections()
        await self.prepare_trusted_conversation_source()
        self.prepare_contact_model()
        self.assertEqual((await self.call("proactive_test", {"enable_proactive": True}))["data"]["state"], "started")
        receipt = await self.wait_for_test()
        self.assertEqual(receipt["state"], "delivered", receipt)

        connected = await self.call("reconnect_host")

        self.assertEqual(connected["status"], "ok", connected)
        self.assertTrue(connected["data"]["status"]["host"]["accepting"])

    async def test_unfinished_guide_is_not_reported_as_an_unreplayable_test(self):
        # A fresh install: the guide is still open, and no attempt has ever run.
        # Reporting setup_test_non_replayable here sent the operator looking for a
        # replay problem while proactive_test was still null.
        await self.enter_model_step()
        self.assertEqual((await self.call("model", {"provider_id": "native-model"}))["status"], "ok")
        self.assertEqual((await self.call("complete", {"step": "model", "skipped": False}))["status"], "ok")
        self.assertEqual((await self.call("complete", {"step": "knowledge", "skipped": True}))["status"], "ok")
        self.assertEqual((await self.call("complete", {"step": "relationships", "skipped": True}))["status"], "ok")
        await self.prepare_trusted_conversation_source()
        self.prepare_contact_model()
        model_calls_before = len(self.native.provider.client.state.calls)

        result = await self.call("proactive_test", {"enable_proactive": True})

        self.assertEqual(result["status"], "error", result)
        self.assertEqual(result["data"]["code"], "setup_steps_incomplete", result)
        self.assertEqual(result["message"], "setup_steps_incomplete")
        self.assertIn("guided setup steps", result["reason"])
        self.assertIsNone(self.api.progress.read()["proactive_test"])
        # Nothing was dispatched and no attempt was recorded: the refusal happened
        # before the test could start, exactly like the null receipt says.
        self.assertEqual(len(self.native.provider.client.state.calls), model_calls_before)

    async def test_a_started_test_still_reports_the_non_replayable_code(self):
        # The genuine replay refusal must keep its original code and message.
        await self.enter_model_step()
        self.assertEqual((await self.call("model", {"provider_id": "native-model"}))["status"], "ok")
        for step, skipped in (("model", False), ("knowledge", True), ("relationships", True),
                              ("proactive", True), ("life", True), ("group", True)):
            self.assertEqual((await self.call("complete", {"step": step, "skipped": skipped}))["status"], "ok")
        await self.prepare_trusted_conversation_source()
        self.prepare_contact_model()
        self.native.platform.client._api._wsr_api.error = TimeoutError("the message may have been sent")

        first = await self.call("proactive_test", {"enable_proactive": True})
        self.assertEqual(first["data"]["state"], "started", first)
        receipt = await self.wait_for_test()
        self.assertEqual(receipt["state"], "unknown", receipt)

        again = await self.call("proactive_test", {"enable_proactive": True})

        self.assertEqual(again["status"], "error", again)
        self.assertEqual(again["data"]["code"], "setup_test_non_replayable", again)
        self.assertIn("cannot be replayed", again["reason"])


if __name__ == "__main__":
    unittest.main()
