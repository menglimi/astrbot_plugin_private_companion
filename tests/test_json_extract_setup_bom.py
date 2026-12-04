"""Tests for general unique JSON salvage (#1004), non-OneBot adapter guard, and pre-chat installation setup unblock (#997)."""

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, patch

from astrbot_host.multi_controller import AstrBotMultiController
from astrbot_host.setup_api import SetupWebAPI
from companion_v2.adapters.astrbot.connections import NativeAccountConnections
from companion_v2.adapters.astrbot.model_wire import ModelWire, decode_text_response
from companion_v2.adapters.astrbot.native import (
    HostAccount,
    native_client_connected,
    safe_platform_client,
)
from companion_v2.execution.json_extract import (
    MAX_SALVAGE_PROSE_CHARS,
    extract_unique_json_object,
)
from companion_v2.execution.models import TaskError
from companion_v2.foundation.refs import ScopeKind


class JsonExtractAndModelWireTests(unittest.TestCase):
    def test_strict_pure_and_whole_fenced_json_stay_strict(self):
        pure = extract_unique_json_object('{"decision":"send","text":"早安"}')
        self.assertEqual(pure.parse_state, "strict")
        self.assertEqual(pure.value["decision"], "send")

        fenced = extract_unique_json_object('```json\n{"decision":"send","text":"早安"}\n```')
        self.assertEqual(fenced.parse_state, "strict")
        self.assertEqual(fenced.json_text, '{"decision":"send","text":"早安"}')

    def test_salvages_unique_object_with_leading_and_trailing_prose_and_fence(self):
        raw = '好的，结果如下：\n```json\n{"decision":"send","text":"你好","nested":{"a":1}}\n```\n希望帮到你！'
        result = extract_unique_json_object(raw)
        self.assertEqual(result.parse_state, "salvaged")
        self.assertEqual(result.value["nested"]["a"], 1)
        self.assertEqual(json.loads(result.json_text)["decision"], "send")

    def test_salvages_unfenced_json_even_with_non_json_braces_in_prose(self):
        raw = '关于{称呼}的整理结果：{"items":[{"title":"练琴"}]} 以上。'
        result = extract_unique_json_object(raw)
        self.assertEqual(result.parse_state, "salvaged")
        self.assertEqual(result.value, {"items": [{"title": "练琴"}]})

    def test_rejects_multiple_top_level_objects_and_injection(self):
        cases = [
            '{"a":1} 还有 {"b":2}',
            '```json\n{"a":1}\n```\n{"b":2}',
            '```json\n{"a":1}\n```\n```json\n{"b":2}\n```',
        ]
        for raw in cases:
            with self.subTest(raw=raw):
                with self.assertRaises(ValueError):
                    extract_unique_json_object(raw)

    def test_rejects_excessive_prose_duplicate_keys_and_nonfinite(self):
        too_much_prose = "闲聊" * (MAX_SALVAGE_PROSE_CHARS // 2 + 5) + '{"ok":true}'
        with self.assertRaises(ValueError):
            extract_unique_json_object(too_much_prose)

        for bad in (
            '{"a":1,"a":2}',
            '好的：{"a":{"b":1},"a":2}',
            '好的：{"score":NaN}',
            '好的：{"score":Infinity}',
        ):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    extract_unique_json_object(bad)

    def test_decode_text_response_returns_clean_json_for_non_content_authoring_formats(self):
        secret_prose = "PRIVATE_PROSE_MARKER_DO_NOT_LOG"
        raw = f'{secret_prose}\n```json\n{{"decision":"send","text":"记得吃午饭"}}\n```\n完成'
        for fmt in ("proactive_contact", "role_state", "calendar_planning", "content_authoring"):
            with self.subTest(output_format=fmt):
                wire = ModelWire(messages=[], tools=(), aliases={}, evidence={}, output_format=fmt)
                with self.assertLogs("companion_v2.adapters.astrbot.model_wire", level="WARNING") as captured:
                    draft, calls = decode_text_response(raw, wire)
                self.assertEqual(calls, ())
                # Downstream json.loads(draft.text) must succeed for ALL non-conversation formats (L501 fix).
                parsed = json.loads(draft.text)
                self.assertEqual(parsed["decision"], "send")
                log_output = "\n".join(captured.output)
                self.assertIn("parse_state=salvaged", log_output)
                self.assertNotIn(secret_prose, log_output)

    def test_decode_text_response_salvages_conversation_format(self):
        payload = json.dumps(
            {
                "action": "text",
                "text": "晚上好呀。",
                "claims": [{"id": "c1", "kind": "subjective", "statement": "晚上好呀。", "evidence": None}],
            },
            ensure_ascii=False,
        )
        raw = f"嗯，我想这样回：\n```json\n{payload}\n```"
        wire = ModelWire(messages=[], tools=(), aliases={}, evidence={}, output_format="conversation")
        with self.assertLogs("companion_v2.adapters.astrbot.model_wire", level="WARNING") as captured:
            draft, calls = decode_text_response(raw, wire)
        self.assertEqual(calls, ())
        self.assertEqual(draft.text, "晚上好呀。")
        self.assertEqual(len(draft.claims), 1)
        self.assertIn("parse_state=salvaged", "\n".join(captured.output))


class ClientlessAdapterProbeTests(unittest.TestCase):
    def test_non_onebot_adapter_without_get_client_is_safely_guarded(self):
        # Simulates a third-party personal WeChat adapter lacking get_client().
        adapter = NS(meta=lambda: NS(name="weixin_oc", id="wx_personal_1"), stopped=False)
        client, has_getter = safe_platform_client(adapter)
        self.assertIsNone(client)
        self.assertFalse(has_getter)
        self.assertTrue(native_client_connected(adapter, "wx_personal_1"))

        # Stopped clientless adapter reports disconnected.
        adapter.stopped = True
        self.assertFalse(native_client_connected(adapter, "wx_personal_1"))

        # Adapter whose get_client() raises NotImplementedError is also guarded.
        def broken_getter():
            raise NotImplementedError("no client")

        raising_adapter = NS(
            meta=lambda: NS(name="weixin_oc", id="wx_personal_2"),
            get_client=broken_getter,
        )
        self.assertEqual(safe_platform_client(raising_adapter), (None, False))
        self.assertTrue(native_client_connected(raising_adapter, "wx_personal_2"))

        # Connections probe succeeds instead of crashing with host_platform_probe_failed.
        account = HostAccount("wx_personal_2", "wx_personal_2", "bot-wx")
        context = NS(get_platform_inst=lambda pid: raising_adapter if pid == "wx_personal_2" else None)
        connections = NativeAccountConnections(context, (account,))
        lease = connections.acquire(account)
        self.assertIs(lease.platform, raising_adapter)
        self.assertIsNone(lease.client)
        self.assertEqual(connections.statuses()[0]["state"], "online")

    def test_onebot_adapter_without_get_client_still_reports_disconnected(self):
        onebot_no_getter = NS(meta=lambda: NS(name="aiocqhttp", id="qq_1"))
        self.assertFalse(native_client_connected(onebot_no_getter, "10001"))

    def test_multi_controller_probe_handles_missing_get_client_without_attribute_error(self):
        # Unknown/unsupported adapter lacking get_client() must raise TaskError, never AttributeError.
        unsupported = NS(meta=lambda: NS(name="weixin_personal_bshd", id="wx_bshd"))
        account = HostAccount("wx_bshd", "wx_bshd", "bot-wx")
        context = NS(
            get_platform_inst=lambda pid: unsupported if pid == "wx_bshd" else None,
            persona_manager=NS(get_persona_v3_by_id=lambda _pid: None),
        )
        controller = AstrBotMultiController.__new__(AstrBotMultiController)
        controller.context = context
        controller.native_types = NS(
            version="4.29.0",
            event=object,
            session_persona_override_lookup=None,
            persona_snapshot_lookup=None,
            persona_selection_lookup=None,
        )
        controller.now = lambda: datetime(2026, 12, 1, tzinfo=timezone.utc)
        controller.session_topology = NS(private_session_id=lambda *_a, **_kw: None)
        controller._account_connections = None
        controller._connection_accounts = ()
        settings = NS(
            installation_id="inst-1",
            personas=(),
            accounts=(account,),
            all_targets=(),
            targets=(),
        )
        controller.settings = settings
        with self.assertRaises(TaskError) as raised:
            import asyncio
            asyncio.run(
                controller._probe(
                    settings=settings,
                    include_conversations=False,
                    include_window_personas=False,
                    allow_unavailable_accounts=False,
                )
            )
        self.assertEqual(raised.exception.code, "host_account_unavailable")
        self.assertIn("get_client()", str(raised.exception))


class SetupUnblockAndDiagnosisTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.temporary = TemporaryDirectory(prefix="companion-v2-setup-unblock-")
        self.root = Path(self.temporary.name)

    def tearDown(self):
        self.temporary.cleanup()

    async def test_setup_config_decouples_installation_layer_and_emits_sub_reason(self):
        target = NS(
            target_id="wx:wx_1:u1",
            platform_id="wx_1",
            account_id="wx_1",
            participant_id="u1",
            bot_id="bot-wx",
        )
        binding = {
            "bound": True,
            "pending": False,
            "platform_id": "wx_1",
            "account_id": "wx_1",
            "participant_id": "u1",
            "bot_id": "bot-wx",
            "role_id": "role-wx",
        }
        offline_adapter = NS(meta=lambda: NS(name="weixin_personal_bshd", id="wx_1"))
        online_adapter = NS(
            meta=lambda: NS(name="qq_official", id="wx_1"),
            get_client=lambda: NS(is_shutting_down=False, is_closed=lambda: False),
        )
        session = NS(
            application=NS(runtime=NS(installation_id="inst-wx")),
            synchronize=AsyncMock(
                side_effect=TaskError("host_context_unavailable", "no resolved host conversation yet")
            ),
        )
        controller = NS(
            _multi_host=True,
            data_root=self.root,
            runtime=NS(installation_id="inst-wx"),
            session=session,
            last_session=None,
            context=NS(get_platform_inst=lambda _pid: offline_adapter),
            settings=NS(personas=(), canonical_role_id=lambda r: r),
            _parked_binding=lambda: NS(platform_id="wx_1", account_id="wx_1", participant_id="u1"),
            _core_target=lambda _parked: target,
            binding_state=lambda: binding,
        )
        api = SetupWebAPI(controller)

        # 1. INSTALLATION-layer /setup/config (GET proactive.contact) falls back to ScopeKind.SYSTEM!
        req_install_get = NS(username="admin", query={"sections": "proactive.contact"}, body=AsyncMock(return_value=b""))
        with patch("astrbot_host.setup_api.request", req_install_get):
            sess, ctx, _instr = await api._setup_config_context()
        self.assertIs(sess, session)
        self.assertIs(ctx.scope.kind, ScopeKind.SYSTEM)
        self.assertEqual(ctx.role_binding.role.subject_id, "role-wx")

        # 2. INSTALLATION-layer POST /setup/config/configure (proactive.contact) also falls back!
        install_post_body = json.dumps({"section": "proactive.contact"}).encode("utf-8")
        req_install_post = NS(username="admin", query={}, body=AsyncMock(return_value=install_post_body))
        with patch("astrbot_host.setup_api.request", req_install_post):
            _s, ctx2, _i = await api._setup_config_context()
        self.assertIs(ctx2.scope.kind, ScopeKind.SYSTEM)

        # 3. WINDOW-only /setup/config?sections=life emits structured sub_reason="account_offline"
        #    and adapter_missing_client=True when adapter lacks get_client().
        req_window = NS(username="admin", query={"sections": "life"}, body=AsyncMock(return_value=b""))
        with patch("astrbot_host.setup_api.request", req_window):
            with self.assertRaises(TaskError) as offline_err:
                await api._setup_config_context()
        self.assertEqual(offline_err.exception.code, "host_context_unavailable")
        self.assertEqual(offline_err.exception.details["sub_reason"], "account_offline")
        self.assertTrue(offline_err.exception.details["adapter_missing_client"])

        # 4. When account IS online but user hasn't sent first message -> sub_reason="no_message_yet".
        controller.context = NS(get_platform_inst=lambda _pid: online_adapter)
        with patch("astrbot_host.setup_api.request", req_window):
            with self.assertRaises(TaskError) as nomsg_err:
                await api._setup_config_context()
        self.assertEqual(nomsg_err.exception.code, "host_context_unavailable")
        self.assertEqual(nomsg_err.exception.details["sub_reason"], "no_message_yet")
        self.assertFalse(nomsg_err.exception.details["adapter_missing_client"])


if __name__ == "__main__":
    unittest.main()
