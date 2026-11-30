"""Regression tests for lazy/active game gating, agenda consolidation, and image schema slimming."""

from __future__ import annotations

import asyncio
from dataclasses import replace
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
from astrbot_host.core_reply_tool_consolidation import (
    GAME_KIND_ORDER,
    GAME_OPEN_ACTION,
    active_game_kinds_for_session,
    game_kind_for_action,
    game_open_spec,
    gate_game_tools,
    resolve_game_open_call,
)
from astrbot_host.core_reply_tools import (
    CoreReplyToolSession,
    _OfferedTool,
    close_core_reply_tools,
    inject_core_reply_tools,
    native_tool_name,
)
from astrbot_host.native_extensions.image_native.adapter import NativeImageProvider
from astrbot_host.native_extensions.image_native.owner import NativeImageOwner
from companion_v2.adapters.astrbot.tools import CompositeAstrBotToolPort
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
from companion_v2.games.native import provider as game_provider
from companion_v2.model_gateway.models import ToolSpec, portable_tool_schema
from companion_v2.product import PRODUCT_VERSION
from tests.native_internal_support import internal_registry
from tests.test_astrbot_core_reply import FakeEvent
from tests.test_core_reply_tools import CoreReplyToolFixture
from tests.test_game_native_xiangqi import FakeEngine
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


class SchemaReductionMetricsTests(unittest.TestCase):
    """Prove measurable schema count and character reductions across game, agenda, and image tools."""

    def test_game_agenda_and_image_schema_reduction_metrics(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            game_plugin = NS(
                **{f"native_v2_{kind}_enabled": True for kind in GAME_KIND_ORDER},
                xiangqi_engine=FakeEngine(),
            )
            games = game_provider.NativeGameProvider(game_plugin, root / "games", version=PRODUCT_VERSION)
            try:
                raw_game_tools = games.manifest()["tools"]
            finally:
                asyncio.run(games.close())

            raw_game_specs = [
                ToolSpec(tool["action"], tool["description"], encode(tool["parameters"]))
                for tool in raw_game_tools
            ]
            offered_games = [_OfferedTool(spec, "external") for spec in raw_game_specs]
            idle_games = gate_game_tools(offered_games, active_kinds=frozenset(), wrap_offered=_OfferedTool)
            active_gomoku_games = gate_game_tools(
                offered_games, active_kinds=frozenset({"gomoku"}), wrap_offered=_OfferedTool
            )

            game_before_chars = _compact_tool_chars(_spec_dicts(raw_game_specs))
            game_after_chars = _compact_tool_chars(_spec_dicts([item.spec for item in idle_games]))
            self.assertEqual(len(raw_game_specs), 35)
            self.assertEqual([item.spec.action for item in idle_games], [GAME_OPEN_ACTION])
            self.assertLess(game_after_chars, game_before_chars * 0.10)
            self.assertEqual(
                {item.spec.action for item in active_gomoku_games},
                {GAME_OPEN_ACTION, "game.gomoku.snapshot", "game.gomoku.move", "game.gomoku.close"},
            )

            legacy_agenda_specs = [
                specification(action, *TOOL_FIELDS[action]) for action in TOOL_FIELDS
            ]
            new_agenda_specs = consolidated_agenda_specs(TOOL_FIELDS)
            agenda_before_chars = _compact_tool_chars(_spec_dicts(legacy_agenda_specs))
            agenda_after_chars = _compact_tool_chars(_spec_dicts(new_agenda_specs))
            self.assertEqual(len(legacy_agenda_specs), 15)
            self.assertEqual([spec.action for spec in new_agenda_specs], [AGENDA_MEMO_ACTION, AGENDA_REMINDER_ACTION])
            self.assertLess(agenda_after_chars, agenda_before_chars * 0.55)

            image_owner = NativeImageOwner(root / "image", NS(operations=("generate", "edit", "mask_edit"), config={}))
            image_provider = NativeImageProvider(image_owner, package_version=PRODUCT_VERSION, artifact_hash="a" * 64)
            raw_image_tools = image_provider.manifest()["tools"]
            slimmed_image_tools = []
            slimmed_with_limit = []
            for tool in raw_image_tools:
                desc, params = core_image_tool_contract(
                    tool["action"], tool["description"], json.loads(encode(tool["parameters"]))
                )
                slimmed_image_tools.append({"name": native_tool_name(tool["action"]), "description": desc, "parameters": params})
                desc_lim, params_lim = core_image_tool_contract(
                    tool["action"],
                    tool["description"],
                    json.loads(encode(tool["parameters"])),
                    reference_limit=1 if tool["action"] == "image.edit" else None,
                )
                slimmed_with_limit.append(
                    {"name": native_tool_name(tool["action"]), "description": desc_lim, "parameters": params_lim}
                )
            image_after_chars = _compact_tool_chars(slimmed_image_tools)
            image_limit_chars = _compact_tool_chars(slimmed_with_limit)
            self.assertEqual(len(slimmed_image_tools), 3)
            self.assertLess(image_after_chars, 2600)
            self.assertLess(image_limit_chars, 2650)

            combined_before = game_before_chars + agenda_before_chars + 3579
            combined_after = game_after_chars + agenda_after_chars + image_after_chars
            self.assertLess(combined_after, combined_before * 0.36)

            for spec in (*idle_games, *active_gomoku_games):
                _assert_google_portable(self, json.loads(spec.spec.parameters_json), spec.spec.action)
            for spec in new_agenda_specs:
                _assert_google_portable(self, json.loads(spec.parameters_json), spec.action)
            for tool in (*slimmed_image_tools, *slimmed_with_limit):
                _assert_google_portable(self, portable_tool_schema(tool["parameters"]), tool["name"])

    def test_game_open_spec_tailors_optional_fields_to_authorized_kinds(self):
        only_turtle = json.loads(game_open_spec(("turtle_soup",)).parameters_json)
        self.assertEqual(only_turtle["properties"]["game_type"]["enum"], ["turtle_soup"])
        self.assertNotIn("difficulty", only_turtle["properties"])
        self.assertNotIn("human_side", only_turtle["properties"])

        only_tictactoe = json.loads(game_open_spec(("tictactoe",)).parameters_json)
        self.assertIn("difficulty", only_tictactoe["properties"])
        self.assertNotIn("human_side", only_tictactoe["properties"])

        only_gomoku = json.loads(game_open_spec(("gomoku",)).parameters_json)
        self.assertEqual(only_gomoku["properties"]["human_side"]["enum"], ["black", "white"])

        only_xiangqi = json.loads(game_open_spec(("xiangqi",)).parameters_json)
        self.assertEqual(only_xiangqi["properties"]["human_side"]["enum"], ["red", "black"])

        both_board = json.loads(game_open_spec(("xiangqi", "gomoku")).parameters_json)
        self.assertEqual(both_board["properties"]["game_type"]["enum"], ["gomoku", "xiangqi"])
        self.assertEqual(both_board["properties"]["human_side"]["enum"], ["black", "white", "red"])


class GameConsolidationUnitTests(unittest.TestCase):
    """Validate game action mapping, argument validation, and room detection."""

    def test_game_kind_for_action_and_resolve_game_open_call(self):
        self.assertIsNone(game_kind_for_action(GAME_OPEN_ACTION))
        self.assertIsNone(game_kind_for_action("image.edit"))
        self.assertIsNone(game_kind_for_action("game.unknown.create"))
        self.assertEqual(game_kind_for_action("game.gomoku.move"), "gomoku")

        all_kinds = frozenset(GAME_KIND_ORDER)
        self.assertEqual(
            resolve_game_open_call({"game_type": "gomoku", "human_side": "white"}, authorized_kinds=all_kinds),
            ("game.gomoku.create", {"difficulty": "normal", "human_side": "white"}),
        )
        self.assertEqual(
            resolve_game_open_call({"game_type": "xiangqi"}, authorized_kinds=all_kinds),
            ("game.xiangqi.create", {"difficulty": "normal", "human_side": "red"}),
        )
        self.assertEqual(
            resolve_game_open_call({"game_type": "turtle_soup"}, authorized_kinds=all_kinds),
            ("game.turtle_soup.create", {}),
        )
        self.assertEqual(
            resolve_game_open_call({"game_type": "blackjack", "difficulty": "hard"}, authorized_kinds=all_kinds),
            ("game.blackjack.create", {"difficulty": "hard"}),
        )

        with self.assertRaises(TaskError) as unauthorized:
            resolve_game_open_call({"game_type": "gomoku"}, authorized_kinds=frozenset({"tictactoe"}))
        self.assertEqual(unauthorized.exception.code, "core_tool_unavailable")

        for bad_args in (
            {"game_type": "gomoku", "human_side": "red"},
            {"game_type": "xiangqi", "human_side": "white"},
            {"game_type": "tictactoe", "human_side": "black"},
            {"game_type": "turtle_soup", "human_side": "black"},
            {"game_type": "gomoku", "difficulty": "impossible"},
            {"game_type": "gomoku", "unexpected": 1},
        ):
            with self.subTest(bad_args=bad_args):
                with self.assertRaises(TaskError) as failure:
                    resolve_game_open_call(bad_args, authorized_kinds=all_kinds)
                self.assertEqual(failure.exception.code, "invalid_tool_arguments")

    def test_active_game_kinds_detects_interactive_waiting_and_active_rooms(self):
        rooms = [
            NS(game_type="gomoku", status="waiting"),
            NS(game_type="xiangqi", status="active"),
            NS(game_type="blackjack", status="finished"),
            NS(game_type="tictactoe", status="closed"),
        ]
        service = NS(
            _native_provider=None,
            manager=NS(for_session=lambda session_id: rooms if session_id == "umo-1" else []),
        )
        session = NS(
            state={},
            event=NS(unified_msg_origin="umo-1"),
            context=NS(scope=NS(session_id="")),
            application=NS(native_tool_port=NS(service=lambda ext: service if ext == "game" else None)),
        )
        self.assertEqual(active_game_kinds_for_session(session), frozenset({"gomoku", "xiangqi"}))

    def test_active_game_kinds_unwraps_composite_tool_port_and_api_plugin_fallback(self):
        empty_port = NS(declarations=lambda: ())
        native_provider = NS(active_game_kinds=lambda _ctx: frozenset({"gomoku"}))
        runtime_service = NS(
            _native_provider=native_provider,
            manager=NS(for_session=lambda sid: [NS(game_type="xiangqi", status="waiting")] if sid == "umo-comp" else []),
        )
        service_registry = NS(
            declarations=lambda: (),
            service=lambda ext: runtime_service if ext == "game" else None,
        )
        composed = CompositeAstrBotToolPort(empty_port, CompositeAstrBotToolPort(service_registry))
        session = NS(
            state={},
            event=NS(unified_msg_origin="umo-comp"),
            context={"scope": {"session_id": ""}},
            application=NS(native_tool_port=composed),
        )
        self.assertEqual(active_game_kinds_for_session(session), frozenset({"gomoku", "xiangqi"}))

        # Also verify api("game") returning an extension API with ._plugin resolves both provider and manager.
        api_only_registry = NS(
            declarations=lambda: (),
            api=lambda ext: NS(_plugin=runtime_service) if ext == "game" else None,
        )
        composed_api = CompositeAstrBotToolPort(empty_port, api_only_registry)
        session_api = NS(
            state={},
            event=NS(unified_msg_origin="umo-comp"),
            context={"scope": {"session_id": ""}},
            application=NS(native_tool_port=composed_api),
        )
        self.assertEqual(active_game_kinds_for_session(session_api), frozenset({"gomoku", "xiangqi"}))

        # NativeGameProvider source must stay unmodified (preserving bundled artifact_hash);
        # active room detection reads provider.store under lock directly.
        self.assertFalse(hasattr(game_provider.NativeGameProvider, "active_game_kinds"))


class GameLazyGatingLifecycleTests(HostFixture, unittest.IsolatedAsyncioTestCase):
    """End-to-end game gating, KV-cache invariance, launcher dispatch, and close reset."""

    async def _game_host(self):
        plugin = NS(
            **{f"native_v2_{kind}_enabled": True for kind in GAME_KIND_ORDER},
            xiangqi_engine=FakeEngine(),
            native_v2_turtle_soup_content_level="all_ages",
            native_v2_turtle_soup_max_hints=3,
            native_v2_draw_guess_max_guesses=5,
            native_v2_draw_guess_duration_seconds=120,
        )
        self.game_port = game_provider.NativeGameProvider(
            plugin, self.root.parent / "gating-games", version=PRODUCT_VERSION
        )
        self.addAsyncCleanup(self.game_port.close)
        self.native_registry = internal_registry(self.game_port, now=self.clock.now)
        self.addAsyncCleanup(self.native_registry.aclose)

        composed_port = CompositeAstrBotToolPort(
            NS(declarations=lambda: (), current_declaration=lambda _id: None),
            self.native_registry,
        )
        host = self.host(tool_port=composed_port, policy=ConversationPolicy(0, 0, 180, 0))
        self.native_registry.register_catalog(observed_at=self.clock.now()).unwrap()
        repository = CapabilityRepository(self.runtime)
        package = self.native_registry.declarations()[0].descriptor.package
        repository.acquire(
            extension_id="game",
            package_id=package.package_id,
            package_version=package.package_version,
            expected_revision=0,
            observed_at=self.clock.now(),
        ).unwrap()
        repository.set_role_enabled(
            extension_id="game",
            role=self.window.role,
            bot_id=SCOPE.bot_id,
            enabled=True,
            expected_revision=0,
            observed_at=self.clock.now(),
        ).unwrap()
        for capability in package.capabilities:
            repository.set_authorization(
                extension_id="game",
                capability_id=capability,
                subject=self.important.subject,
                scope=SCOPE,
                state=CapabilityAuthorizationState.ACTIVE,
                expected_revision=0,
                observed_at=self.clock.now(),
            ).unwrap()
        started = await self.start(host)
        self.addAsyncCleanup(close_core_reply_tools, started.application)
        return started.application

    def _prepare_turn(self, app, context, event_id: str, *, profile: str = "full", groups=None):
        event = FakeEvent()
        prepared = {"context": context, "event_id": event_id, "private_tool_profile": profile}
        if groups is not None:
            prepared["private_tool_groups"] = groups
        prepare_core_reply_event(
            event,
            prepared,
            authorize=lambda _: asyncio.sleep(0, result=Outcome.success(True)),
        )
        req = ProviderRequest(system_prompt="原人格")
        offered = inject_core_reply_tools(event, req, application=app)
        return event, req, offered

    @staticmethod
    def _serialized_tools(req) -> str:
        return json.dumps(
            [
                {"name": tool.name, "description": tool.description, "parameters": tool.parameters}
                for tool in req.func_tool.tools
            ],
            ensure_ascii=False,
            separators=(",", ":"),
        )

    async def test_idle_kv_invariance_launch_active_mount_and_close_reset(self):
        app = await self._game_host()
        context = TaskContext(
            self.important,
            require(self.identity.resolve_role(SCOPE, observed_at=self.clock.now())),
            AudienceRef(SCOPE, (self.important.subject,)),
        )

        # Idle turns mount ONLY game.open (never the 35 individual game tools) and stay byte-identical.
        event1, req1, offered1 = self._prepare_turn(app, context, "idle-1")
        _, req2, offered2 = self._prepare_turn(app, context, "idle-2")
        self.assertEqual([action for action in offered1 if action.startswith("game.")], [GAME_OPEN_ACTION])
        self.assertEqual(offered1, offered2)
        idle_snapshot = self._serialized_tools(req1)
        self.assertEqual(idle_snapshot, self._serialized_tools(req2))

        # Private profile gating respects extensions group.
        _, _, offered_lean = self._prepare_turn(app, context, "idle-lean", profile="lean")
        self.assertFalse(any(action.startswith("game.") for action in offered_lean))
        _, _, offered_custom_no_ext = self._prepare_turn(
            app, context, "idle-custom-no-ext", profile="custom", groups=("agenda", "memory")
        )
        self.assertFalse(any(action.startswith("game.") for action in offered_custom_no_ext))
        _, _, offered_custom_ext = self._prepare_turn(
            app, context, "idle-custom-ext", profile="custom", groups=("extensions",)
        )
        self.assertEqual([action for action in offered_custom_ext if action.startswith("game.")], [GAME_OPEN_ACTION])

        # Launch gomoku via game.open -> creates durable game.gomoku.create receipt & replays idempotently.
        open_tool = req1.func_tool.get_tool(native_tool_name(GAME_OPEN_ACTION))
        open_args = {"game_type": "gomoku", "difficulty": "normal", "human_side": "white"}
        open_call = NativeCall(
            id="open-gomoku",
            function=NativeCall.FunctionBody(name=open_tool.name, arguments=encode(open_args)),
        )
        wrapper = NS(context=NS(event=event1), messages=[Message(role="assistant", tool_calls=[open_call])])
        created = json.loads(await open_tool.call(wrapper, **open_args))
        self.assertEqual(created["state"], "succeeded", created)
        game_id = json.loads(created["payload"])["native"]["result"]["game"]["game_id"]
        replayed = json.loads(await open_tool.call(wrapper, **open_args))
        self.assertEqual(replayed["state"], "succeeded")
        self.assertEqual(replayed["invocation_id"], created["invocation_id"])
        self.assertEqual(json.loads(replayed["payload"])["native"]["result"]["game"]["game_id"], game_id)

        # While gomoku is active, the next turn mounts ONLY gomoku play/snapshot/close tools (+ game.open).
        event3, req3, offered3 = self._prepare_turn(app, context, "active-gomoku")
        self.assertEqual(
            {action for action in offered3 if action.startswith("game.")},
            {GAME_OPEN_ACTION, "game.gomoku.snapshot", "game.gomoku.move", "game.gomoku.close"},
        )
        # Other scopes do NOT leak active gomoku tools.
        other_scope = replace(SCOPE, conversation_id="other-conversation")
        other_context = replace(
            context,
            role_binding=replace(context.role_binding, scope=other_scope),
            audience=replace(context.audience, scope=other_scope),
        )
        _, _, offered_other = self._prepare_turn(app, other_context, "other-scope")
        self.assertFalse(any(action.startswith("game.gomoku.") for action in offered_other))

        # Closing gomoku returns the next turn cleanly back to the exact idle prefix.
        close_tool = req3.func_tool.get_tool(native_tool_name("game.gomoku.close"))
        close_args = {"game_id": game_id}
        close_call = NativeCall(
            id="close-gomoku",
            function=NativeCall.FunctionBody(name=close_tool.name, arguments=encode(close_args)),
        )
        close_wrapper = NS(context=NS(event=event3), messages=[Message(role="assistant", tool_calls=[close_call])])
        closed = json.loads(await close_tool.call(close_wrapper, **close_args))
        self.assertEqual(closed["state"], "succeeded", closed)

        _, req4, offered4 = self._prepare_turn(app, context, "idle-after-close")
        self.assertEqual([action for action in offered4 if action.startswith("game.")], [GAME_OPEN_ACTION])
        self.assertEqual(self._serialized_tools(req4), idle_snapshot)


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
