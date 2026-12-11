"""Regression tests for lazy/active game gating, agenda consolidation, and image schema slimming."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace as NS
import unittest

from tests import test_astrbot_staging_host as _host_import  # noqa: F401
from astrbot.core.agent.message import Message, ToolCall as NativeCall
from astrbot.core.provider.entities import ProviderRequest
from astrbot_host.core_reply import CORE_REPLY_CONTEXT_EXTRA, prepare_core_reply_event
from astrbot_host.core_reply_image_prompt import core_image_tool_contract
from astrbot_host.core_reply_tools import (
    CoreReplyToolSession,
    _OfferedTool,
    close_core_reply_tools,
    inject_core_reply_tools,
    native_tool_name,
)
from astrbot_host.native_extensions.image_native.adapter import NativeImageProvider
from astrbot_host.native_extensions.image_native.owner import NativeImageOwner
from companion_v2.agenda.service import AgendaService
from companion_v2.capabilities.models import CapabilityAuthorizationState
from companion_v2.capabilities.repositories import CapabilityRepository
from companion_v2.conversation.agenda_tools import (
    AGENDA_MEMO_ACTION,
    AGENDA_REMINDER_ACTION,
    TOOL_FIELDS,
    resolve_agenda_action,
)
from companion_v2.conversation.flow import ConversationPolicy
from companion_v2.conversation.tool_loop import consolidated_agenda_specs, specification
from companion_v2.execution.models import TaskContext, TaskError, encode, require
from companion_v2.foundation.outcome import Outcome
from companion_v2.foundation.refs import AudienceRef
from companion_v2.model_gateway.models import ToolSpec, portable_tool_schema
from companion_v2.product import PRODUCT_VERSION
from tests.native_internal_support import internal_registry
from tests.test_astrbot_core_reply import FakeEvent
from tests.test_core_reply_tools import CoreReplyToolFixture
from tests.test_host_application import HostFixture
from tests.test_management_access import SCOPE


def _compact_tool_chars(tools) -> int:
    """Measure serialized compact JSON char footprint of tool declarations."""
    serialized = [
        {
            "name": tool["name"],
            "description": tool["description"],
            "parameters": portable_tool_schema(tool["parameters"]),
        }
        for tool in tools
    ]
    return len(json.dumps(serialized, ensure_ascii=False, separators=(",", ":")))


def _spec_dicts(specs) -> list[dict]:
    return [
        {
            "name": native_tool_name(spec.action),
            "description": spec.description,
            "parameters": json.loads(spec.parameters_json),
        }
        for spec in specs
    ]


def _assert_google_portable(testcase: unittest.TestCase, node, where: str) -> None:
    if isinstance(node, dict):
        values = node.get("enum")
        if values is not None:
            testcase.assertIsInstance(values, list, where)
            testcase.assertTrue(values, where)
            testcase.assertTrue(
                all(isinstance(value, str) for value in values),
                f"{where}: expected list[str] enum, got {values!r}",
            )
        for child in node.values():
            _assert_google_portable(testcase, child, where)
    elif isinstance(node, list):
        for child in node:
            _assert_google_portable(testcase, child, where)




class AgendaConsolidationBehavioralTests(CoreReplyToolFixture, unittest.IsolatedAsyncioTestCase):
    """Verify full consolidated agenda functionality, strictness, permissions, and legacy fallback."""

    def setUp(self):
        super().setUp()
        for extra in ("memo.reopen", "memo.delete"):
            self.grant(self.important, SCOPE, extra)
        self.native_event, self.request = self.prepare("agenda-consolidation-event")

    async def test_all_memo_and_reminder_subactions_work_via_consolidated_tools(self):
        # Catalog exposes ONLY agenda.memo & agenda.reminder (never legacy memo.* / reminder.* / operation.lookup).
        tool_names = {tool.name for tool in self.request.func_tool.tools}
        self.assertIn(native_tool_name(AGENDA_MEMO_ACTION), tool_names)
        self.assertIn(native_tool_name(AGENDA_REMINDER_ACTION), tool_names)
        for legacy_action in TOOL_FIELDS:
            self.assertNotIn(native_tool_name(legacy_action), tool_names)

        # Memo full lifecycle: create -> list -> read -> edit -> pin -> unpin -> complete -> reopen -> delete -> lookup.
        created = await self.call_native(
            AGENDA_MEMO_ACTION,
            {"action": "create", "title": "周末野餐", "body": "带三明治", "purpose": "open_loop"},
            "memo-create-1",
        )
        self.assertEqual(created["state"], "succeeded", created)
        memo_id = created["payload"]["object_id"]

        listed = await self.call_native(
            AGENDA_MEMO_ACTION, {"action": "list", "purpose": "open_loop"}, "memo-list-1"
        )
        self.assertEqual(listed["state"], "succeeded")
        memo_items = listed["payload"]["items"] if isinstance(listed["payload"], dict) else listed["payload"]
        self.assertTrue(any(item["memo_id"] == memo_id for item in memo_items))

        read = await self.call_native(AGENDA_MEMO_ACTION, {"action": "read", "memo_id": memo_id}, "memo-read-1")
        self.assertEqual(read["payload"]["title"], "周末野餐")

        edited = await self.call_native(
            AGENDA_MEMO_ACTION,
            {"action": "edit", "memo_id": memo_id, "expected_revision": 1, "changes": {"body": "带三明治和果汁"}},
            "memo-edit-1",
        )
        self.assertEqual(edited["payload"]["revision"], 2)

        pinned = await self.call_native(
            AGENDA_MEMO_ACTION, {"action": "pin", "memo_id": memo_id, "expected_revision": 2}, "memo-pin-1"
        )
        self.assertEqual(pinned["payload"]["revision"], 3)

        unpinned = await self.call_native(
            AGENDA_MEMO_ACTION, {"action": "unpin", "memo_id": memo_id, "expected_revision": 3}, "memo-unpin-1"
        )
        self.assertEqual(unpinned["payload"]["revision"], 4)

        completed = await self.call_native(
            AGENDA_MEMO_ACTION, {"action": "complete", "memo_id": memo_id, "expected_revision": 4}, "memo-complete-1"
        )
        self.assertEqual(completed["payload"]["revision"], 5)

        reopened = await self.call_native(
            AGENDA_MEMO_ACTION, {"action": "reopen", "memo_id": memo_id, "expected_revision": 5}, "memo-reopen-1"
        )
        self.assertEqual(reopened["payload"]["revision"], 6)

        deleted = await self.call_native(
            AGENDA_MEMO_ACTION, {"action": "delete", "memo_id": memo_id, "expected_revision": 6}, "memo-delete-1"
        )
        self.assertEqual(deleted["payload"]["revision"], 7)

        looked_up = await self.call_native(
            AGENDA_MEMO_ACTION, {"action": "lookup", "operation_id": created["operation_id"]}, "memo-lookup-1"
        )
        self.assertEqual(looked_up["state"], "succeeded")
        self.assertEqual(looked_up["payload"]["operation_id"], created["operation_id"])

        # Reminder full lifecycle: create -> list -> read -> reschedule -> cancel -> lookup.
        schedule = {"anchor": "2026-12-01T09:00:00+08:00", "timezone_name": "Asia/Shanghai"}
        rem_created = await self.call_native(
            AGENDA_REMINDER_ACTION,
            {"action": "create", "schedule": schedule, "message": "记得吃早餐"},
            "rem-create-1",
        )
        self.assertEqual(rem_created["state"], "succeeded", rem_created)
        rem_id = rem_created["payload"]["object_id"]

        rem_list = await self.call_native(AGENDA_REMINDER_ACTION, {"action": "list"}, "rem-list-1")
        rem_items = rem_list["payload"]["items"] if isinstance(rem_list["payload"], dict) else rem_list["payload"]
        self.assertTrue(any(item["reminder_id"] == rem_id for item in rem_items))

        rem_read = await self.call_native(
            AGENDA_REMINDER_ACTION, {"action": "read", "reminder_id": rem_id}, "rem-read-1"
        )
        self.assertEqual(rem_read["payload"]["message"], "记得吃早餐")

        rem_moved = await self.call_native(
            AGENDA_REMINDER_ACTION,
            {
                "action": "reschedule",
                "reminder_id": rem_id,
                "expected_revision": 1,
                "schedule": {"anchor": "2026-12-02T09:30:00+08:00", "timezone_name": "Asia/Shanghai"},
            },
            "rem-move-1",
        )
        self.assertEqual(rem_moved["payload"]["revision"], 2)

        rem_canceled = await self.call_native(
            AGENDA_REMINDER_ACTION,
            {"action": "cancel", "reminder_id": rem_id, "expected_revision": 2},
            "rem-cancel-1",
        )
        self.assertEqual(rem_canceled["payload"]["revision"], 3)

        rem_lookup = await self.call_native(
            AGENDA_REMINDER_ACTION,
            {"action": "lookup", "operation_id": rem_created["operation_id"]},
            "rem-lookup-1",
        )
        self.assertEqual(rem_lookup["state"], "succeeded")
        self.assertEqual(rem_lookup["payload"]["operation_id"], rem_created["operation_id"])

    async def test_cross_subaction_fields_and_permissions_are_strictly_enforced(self):
        # Cross-subaction parameter injection fails with invalid_tool_arguments.
        bad_read = await self.call_native(
            AGENDA_MEMO_ACTION, {"action": "read", "memo_id": "m1", "changes": {"body": "x"}}, "bad-read"
        )
        self.assertEqual(bad_read["state"], "failed")
        self.assertEqual(bad_read["code"], "invalid_tool_arguments")

        missing_rev = await self.call_native(
            AGENDA_MEMO_ACTION, {"action": "complete", "memo_id": "m1"}, "missing-rev"
        )
        self.assertEqual(missing_rev["state"], "failed")
        self.assertEqual(missing_rev["code"], "invalid_tool_arguments")

        # Partial grant trims consolidated schema strictly to authorized sub-actions and fields.
        only_lookup = consolidated_agenda_specs(("operation.lookup",))
        self.assertEqual([spec.action for spec in only_lookup], [AGENDA_MEMO_ACTION])
        lookup_schema = json.loads(only_lookup[0].parameters_json)
        self.assertEqual(lookup_schema["properties"]["action"]["enum"], ["lookup"])
        self.assertEqual(set(lookup_schema["properties"]), {"action", "operation_id"})

        only_rem_list = consolidated_agenda_specs(("reminder.list",))
        self.assertEqual([spec.action for spec in only_rem_list], [AGENDA_REMINDER_ACTION])
        rem_schema = json.loads(only_rem_list[0].parameters_json)
        self.assertEqual(rem_schema["properties"]["action"]["enum"], ["list"])
        self.assertEqual(set(rem_schema["properties"]), {"action", "limit", "after_id"})

    async def test_legacy_direct_agenda_call_remains_compatible_and_respects_profile(self):
        session = self.native_event.get_extra(CORE_REPLY_CONTEXT_EXTRA)["_tool_session"]
        self.assertIsInstance(session, CoreReplyToolSession)
        wrapper = self.wrapper("memo.create", {"title": "兼容调用", "body": "旧动作名"}, "legacy-1")
        created = json.loads(await session.call("memo.create", wrapper, {"title": "兼容调用", "body": "旧动作名"}))
        self.assertEqual(created["state"], "succeeded", created)

        # Profile "none" or custom without "agenda" blocks even legacy direct calls.
        event_none = FakeEvent()
        prepare_core_reply_event(
            event_none,
            {"context": self.context, "event_id": "no-agenda", "private_tool_profile": "none"},
            authorize=lambda _: asyncio.sleep(0, result=Outcome.success(True)),
        )
        req_none = NS(func_tool=None, system_prompt="p")
        inject_core_reply_tools(event_none, req_none, application=self.app)
        session_none = event_none.get_extra(CORE_REPLY_CONTEXT_EXTRA)["_tool_session"]
        wrapper_none = self.wrapper("memo.create", {"title": "x", "body": "y"}, "blocked-1", event=event_none)
        blocked = json.loads(await session_none.call("memo.create", wrapper_none, {"title": "x", "body": "y"}))
        self.assertEqual(blocked["state"], "failed")
        self.assertEqual(blocked["code"], "core_tool_unavailable")

        # Direct resolve_agenda_action checks both consolidated and legacy forms.
        self.assertEqual(resolve_agenda_action("memo.list", {"limit": 5}), ("memo.list", {"limit": 5}))
        self.assertEqual(
            resolve_agenda_action(AGENDA_REMINDER_ACTION, {"action": "lookup", "operation_id": "op-1"}),
            ("operation.lookup", {"operation_id": "op-1"}),
        )


if __name__ == "__main__":
    unittest.main()
