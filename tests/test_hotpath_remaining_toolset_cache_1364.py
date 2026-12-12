"""Regression tests for #1364 remaining hot-path ToolSet rebuilds and DSH off-loop prefetch.

Verifies:
1. DSH, QQ emoji react, and Reality host-event tool injection perform zero
   Pydantic ``ToolSet.__init__`` rebuilds across 66-tool requests.
2. ``DshTaskTool``, ``QQEmojiReactTool``, ``RealityAudioCommandTool``,
   ``RealityPrivateManagerTool``, and ``RealityReminderTool`` reuse cached
   Pydantic-validated prototypes (zero ``FunctionTool.__init__`` on warm turns),
   isolate per-event state & mutable schemas, and invalidate when schemas change.
3. ``BridgeStore`` caches ``bindings`` / ``observation`` reads by write revision,
   invalidates on ``bind`` / ``unbind`` / ``observe``, and works safely off-thread.
4. ``prefetch_dsh_tools_io`` executes DSH SQLite reads off the asyncio event loop
   and ``inject_tools(..., prefetched=...)`` performs zero sync store reads on
   the event loop while producing byte-identical prompt and tool output.
"""

from __future__ import annotations

import asyncio
from pathlib import Path
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from weakref import WeakKeyDictionary

from astrbot.core.agent.tool import FunctionTool, ToolSet

from astrbot_host import core_reply_prefetch as prefetch_mod
from astrbot_host import qq_emoji_react
from astrbot_host.core_reply import CORE_REPLY_CONTEXT_EXTRA
from astrbot_host.core_reply_prefetch import (
    prefetch_core_reply_hotpath_io,
    unwrap_prefetch,
)
from astrbot_host.core_reply_tools import clear_core_reply_tool_caches
from astrbot_host.dsh.store import BridgeStore
from astrbot_host.dsh.tools import (
    DshTaskTool,
    PrefetchedDshTools,
    inject_tools as inject_dsh_tools,
    prefetch_dsh_tools_io,
)
from astrbot_host.fast_toolset import build_fast_toolset
from astrbot_host.native_extensions.reality.host_events import (
    RealityHostEvents,
    RealityReminderTool,
)
from astrbot_host.native_extensions.reality.host_tools import (
    RealityAudioCommandTool,
    RealityPrivateManagerTool,
)


class _DummyTool(FunctionTool):
    def __init__(self, name: str):
        super().__init__(
            name=name,
            description=f"dummy tool {name}",
            parameters={"type": "object", "properties": {"x": {"type": "string"}}},
        )

    async def call(self, context, **kwargs):
        return "ok"


def _make_66_tools() -> list[FunctionTool]:
    return [_DummyTool(f"tool_{i:02d}") for i in range(66)]


class _FakePrivateEvent:
    def __init__(
        self,
        *,
        owner: str = "qq:FriendMessage:u1",
        sender_id: str = "10001",
        self_id: str = "99999",
        platform_id: str = "qq-main",
        message_id: str = "msg-1",
        text: str = "你好",
        state: dict | None = None,
        with_onebot: bool = True,
    ):
        self.unified_msg_origin = owner
        self._sender_id = sender_id
        self._self_id = self_id
        self._platform_id = platform_id
        self.message_str = text
        self.message_obj = SimpleNamespace(message_id=message_id)
        self._extras = {}
        if state is not None:
            self._extras[CORE_REPLY_CONTEXT_EXTRA] = state
        if with_onebot:
            async def _call_action(*args, **kwargs):
                return {"status": "ok"}

            self.bot = SimpleNamespace(call_action=_call_action)

    def get_extra(self, key, default=None):
        return self._extras.get(key, default)

    def set_extra(self, key, value):
        self._extras[key] = value

    def get_platform_name(self):
        return "aiocqhttp"

    def get_platform_id(self):
        return self._platform_id

    def get_self_id(self):
        return self._self_id

    def get_sender_id(self):
        return self._sender_id

    def get_group_id(self):
        return ""


class _FakeRequest:
    def __init__(self, tools: list[FunctionTool], *, prompt: str = "hi", system_prompt: str = "SYS"):
        self.func_tool = build_fast_toolset(tools)
        self.prompt = prompt
        self.system_prompt = system_prompt
        self.extra_user_content_parts = []


def _make_dsh_context(role_key: str = "role-a", revision: int = 1):
    return SimpleNamespace(
        key=role_key,
        role_binding=SimpleNamespace(revision=revision),
    )


class _FakeDshService:
    def __init__(self, store, *, allow: bool = True):
        self.store = store
        self._allow = allow
        self._continue_offers = WeakKeyDictionary()
        self._continue_clarifications = {}

    def allowed(self, event):
        return self._allow


class RemainingHotpathToolsetCacheTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        clear_core_reply_tool_caches()

    def tearDown(self):
        clear_core_reply_tool_caches()

    def test_dsh_inject_tools_zero_toolset_rebuild_and_cached_prototypes(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = BridgeStore(Path(tmp) / "bridge.sqlite3")
            try:
                service = _FakeDshService(store)
                ctx = _make_dsh_context()
                base_tools = _make_66_tools()

                ev1 = _FakePrivateEvent(state={"prepared": {"context": ctx}})
                req1 = _FakeRequest(base_tools)
                # Warm up prototypes on turn 1 while asserting zero ToolSet.__init__ calls.
                with patch.object(ToolSet, "__init__", side_effect=AssertionError("ToolSet.__init__ must not run")):
                    inject_dsh_tools(service, ev1, req1)

                names1 = [t.name for t in req1.func_tool.tools]
                self.assertEqual(len(names1), 68)
                self.assertIn("companion_dsh_tasks", names1)
                self.assertIn("companion_dsh_control", names1)

                # Mutate turn-1 schema to ensure turn-2 prototype stays isolated.
                dsh_t1 = req1.func_tool.get_tool("companion_dsh_tasks")
                dsh_t1.parameters["properties"]["injected_mutation"] = {"type": "string"}

                ev2 = _FakePrivateEvent(state={"prepared": {"context": ctx}}, message_id="msg-2")
                req2 = _FakeRequest(base_tools)
                with (
                    patch.object(ToolSet, "__init__", side_effect=AssertionError("ToolSet.__init__ must not run")),
                    patch.object(FunctionTool, "__init__", side_effect=AssertionError("FunctionTool.__init__ must not run on cache hit")),
                ):
                    inject_dsh_tools(service, ev2, req2)

                dsh_t2 = req2.func_tool.get_tool("companion_dsh_tasks")
                dsh_c2 = req2.func_tool.get_tool("companion_dsh_control")
                self.assertIs(dsh_t2._event, ev2)
                self.assertIs(dsh_c2._event, ev2)
                self.assertIs(dsh_t2._service, service)
                self.assertNotIn("injected_mutation", dsh_t2.parameters["properties"])
                self.assertEqual([t.name for t in req2.func_tool.tools], names1)
            finally:
                store.close()

    def test_qq_emoji_react_zero_toolset_rebuild_and_schema_invalidation(self):
        base_tools = _make_66_tools()
        prepared = {
            "channel": "private",
            "private_tool_profile": "full",
            "qq_emoji_react_enabled": True,
            "qq_emoji_react_allow_private": True,
        }
        ev1 = _FakePrivateEvent(state={"prepared": prepared})
        req1 = _FakeRequest(base_tools)
        unsupported = qq_emoji_react.ChannelUnsupportedCache()

        with patch.object(ToolSet, "__init__", side_effect=AssertionError("ToolSet.__init__ must not run")):
            ok1 = qq_emoji_react.inject_qq_emoji_react_tool(ev1, req1, unsupported_cache=unsupported)
        self.assertTrue(ok1)
        names1 = [t.name for t in req1.func_tool.tools]
        self.assertEqual(names1, sorted(names1))
        self.assertIn(qq_emoji_react.TOOL_NAME, names1)

        ev2 = _FakePrivateEvent(state={"prepared": prepared}, message_id="msg-2")
        req2 = _FakeRequest(base_tools)
        with (
            patch.object(ToolSet, "__init__", side_effect=AssertionError("ToolSet.__init__ must not run")),
            patch.object(FunctionTool, "__init__", side_effect=AssertionError("FunctionTool.__init__ must not run on cache hit")),
        ):
            ok2 = qq_emoji_react.inject_qq_emoji_react_tool(ev2, req2, unsupported_cache=unsupported)
        self.assertTrue(ok2)
        react_tool = req2.func_tool.get_tool(qq_emoji_react.TOOL_NAME)
        self.assertIs(react_tool._event, ev2)
        self.assertEqual([t.name for t in req2.func_tool.tools], names1)

        # Changing TOOL_DESCRIPTION must invalidate the cached prototype automatically.
        ev3 = _FakePrivateEvent(state={"prepared": prepared}, message_id="msg-3")
        req3 = _FakeRequest(base_tools)
        with (
            patch.object(qq_emoji_react, "TOOL_DESCRIPTION", "updated emoji react description"),
            patch.object(ToolSet, "__init__", side_effect=AssertionError("ToolSet.__init__ must not run")),
        ):
            ok3 = qq_emoji_react.inject_qq_emoji_react_tool(ev3, req3, unsupported_cache=unsupported)
        self.assertTrue(ok3)
        self.assertEqual(
            req3.func_tool.get_tool(qq_emoji_react.TOOL_NAME).description,
            "updated emoji react description",
        )

    def test_reality_host_events_zero_toolset_rebuild_and_cached_prototypes(self):
        base_tools = _make_66_tools()
        runtime = SimpleNamespace(
            _official_reality_touch_metadata=lambda ev: None,
            _official_reality_touch_matches=lambda rem, meta: False,
            _safe_event_is_private=lambda ev: True,
            v2_host_api=lambda: SimpleNamespace(_reality_context=SimpleNamespace(target=lambda uid, umo: None)),
            _user=lambda uid, create=False: None,
        )
        host_events = RealityHostEvents(runtime, lambda: True)

        ev1 = _FakePrivateEvent(text="今天天气真好")
        req1 = _FakeRequest(base_tools)
        with patch.object(ToolSet, "__init__", side_effect=AssertionError("ToolSet.__init__ must not run")):
            host_events.request(ev1, req1)

        names1 = [t.name for t in req1.func_tool.tools]
        self.assertEqual(names1, sorted(names1))
        self.assertIn("pc_reality_audio_command", names1)
        self.assertIn("pc_reality_private_manage", names1)

        ev2 = _FakePrivateEvent(text="现实触及 状态", message_id="msg-2")
        req2 = _FakeRequest(base_tools)
        with (
            patch.object(ToolSet, "__init__", side_effect=AssertionError("ToolSet.__init__ must not run")),
            patch.object(FunctionTool, "__init__", side_effect=AssertionError("FunctionTool.__init__ must not run on cache hit")),
        ):
            host_events.request(ev2, req2)

        audio_tool = req2.func_tool.get_tool("pc_reality_audio_command")
        manager_tool = req2.func_tool.get_tool("pc_reality_private_manage")
        self.assertIs(audio_tool.event, ev2)
        self.assertEqual(audio_tool.command, "状态")
        self.assertIs(manager_tool.event, ev2)
        self.assertEqual([t.name for t in req2.func_tool.tools], names1)

        # Also verify RealityReminderTool prototype caching on cron path.
        rem_runtime = SimpleNamespace(
            _official_reality_touch_metadata=lambda ev: {"user_id": "u1", "reminder_id": "r1"},
            data={"users": {"u1": {"reality_touch_reminders": {"r1": {"status": "scheduled"}}}}},
            _official_reality_touch_matches=lambda rem, meta: True,
            _acknowledge_official_reality_touch_trigger=lambda ev: None,
            _create_lifecycle_background_task=lambda coro, label="": coro.close(),
        )
        rem_host = RealityHostEvents(rem_runtime, lambda: True)
        rem_ev1 = _FakePrivateEvent(message_id="cron-1")
        rem_req1 = _FakeRequest([])
        with patch.object(ToolSet, "__init__", side_effect=AssertionError("ToolSet.__init__ must not run")):
            rem_host.request(rem_ev1, rem_req1)
        self.assertEqual([t.name for t in rem_req1.func_tool.tools], ["pc_reality_touch_reminder"])

        rem_ev2 = _FakePrivateEvent(message_id="cron-2")
        rem_req2 = _FakeRequest([])
        with (
            patch.object(ToolSet, "__init__", side_effect=AssertionError("ToolSet.__init__ must not run")),
            patch.object(FunctionTool, "__init__", side_effect=AssertionError("FunctionTool.__init__ must not run on cache hit")),
        ):
            rem_host.request(rem_ev2, rem_req2)
        rem_tool2 = rem_req2.func_tool.get_tool("pc_reality_touch_reminder")
        self.assertIs(rem_tool2._event, rem_ev2)

    def test_bridge_store_revision_cache_hits_and_invalidates_on_write(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = BridgeStore(Path(tmp) / "bridge.sqlite3")
            try:
                owner = "qq:FriendMessage:u1"
                session = {
                    "externalSessionId": "ext-1",
                    "sessionId": "sid-1",
                    "title": "重构任务",
                    "role_key": "role-a",
                    "role_revision": 1,
                    "platform_id": "qq-main",
                    "account_id": "99999",
                    "peer_id": "10001",
                }
                store.bind(owner, session)
                store.observe(owner, "ext-1", "last_report", {"time": 100, "summary": "v1"})
                rev_after_write = store.revision

                # First read populates cache; second read hits cache without touching SQLite.
                first_bindings = store.bindings(owner)
                first_obs = store.observation(owner, "ext-1", "last_report")
                self.assertEqual(len(first_bindings), 1)
                self.assertEqual(first_obs["summary"], "v1")

                # Mutating returned dicts must not pollute the cache.
                first_bindings[0][1]["title"] = "MUTATED"
                first_obs["summary"] = "MUTATED"

                # Swap out db temporarily to prove cached reads do 0 SQLite queries.
                real_db = store.db
                store.db = None
                try:
                    cached_bindings = store.bindings(owner)
                    cached_obs = store.observation(owner, "ext-1", "last_report")
                finally:
                    store.db = real_db

                self.assertEqual(cached_bindings[0][1]["title"], "重构任务")
                self.assertEqual(cached_obs["summary"], "v1")

                # Writing a new observation invalidates the read cache immediately.
                store.observe(owner, "ext-1", "last_report", {"time": 200, "summary": "v2"})
                self.assertGreater(store.revision, rev_after_write)
                self.assertEqual(store.observation(owner, "ext-1", "last_report")["summary"], "v2")

                # Unbinding invalidates both bindings and observations cache.
                store.unbind(owner, "ext-1")
                self.assertEqual(store.bindings(owner), [])
                self.assertIsNone(store.observation(owner, "ext-1", "last_report"))
            finally:
                store.close()

    async def test_prefetch_dsh_tools_runs_off_event_loop_and_avoids_sync_reads(self):
        loop_thread = threading.get_ident()
        observed_threads: list[int] = []

        with tempfile.TemporaryDirectory() as tmp:
            store = BridgeStore(Path(tmp) / "bridge.sqlite3")
            try:
                owner = "qq:FriendMessage:u1"
                for idx in (1, 2):
                    store.bind(
                        owner,
                        {
                            "externalSessionId": f"ext-{idx}",
                            "sessionId": f"sid-{idx}",
                            "title": f"任务{idx}",
                            "role_key": "role-a",
                            "role_revision": 1,
                            "platform_id": "qq-main",
                            "account_id": "99999",
                            "peer_id": "10001",
                        },
                    )
                    store.observe(owner, f"ext-{idx}", "last_report", {"time": idx * 10, "summary": f"done-{idx}"})

                original_bindings = store.bindings
                original_observation = store.observation

                def _tracked_bindings(arg_owner=None):
                    observed_threads.append(threading.get_ident())
                    return original_bindings(arg_owner)

                def _tracked_observation(arg_owner, ext_id, name):
                    observed_threads.append(threading.get_ident())
                    return original_observation(arg_owner, ext_id, name)

                store.bindings = _tracked_bindings
                store.observation = _tracked_observation
                service = _FakeDshService(store)
                ctx = _make_dsh_context()
                prepared = {"context": ctx, "channel": "private"}
                event = _FakePrivateEvent(
                    owner=owner,
                    text="继续任务",
                    state={"prepared": prepared},
                )

                prefetched = await prefetch_dsh_tools_io(service, event, prepared)
                self.assertIsInstance(prefetched, PrefetchedDshTools)
                self.assertTrue(observed_threads)
                self.assertTrue(all(tid != loop_thread for tid in observed_threads))
                # Stage 1 prefetch must never mutate service._continue_offers.
                self.assertNotIn(event, service._continue_offers)

                # Stage 2 apply must produce byte-identical output with ZERO sync store calls.
                req_prefetched = _FakeRequest(_make_66_tools(), prompt="继续任务")
                with (
                    patch.object(store, "bindings", side_effect=AssertionError("sync bindings() on event loop")),
                    patch.object(store, "observation", side_effect=AssertionError("sync observation() on event loop")),
                    patch.object(ToolSet, "__init__", side_effect=AssertionError("ToolSet.__init__ must not run")),
                ):
                    inject_dsh_tools(service, event, req_prefetched, prefetched=prefetched)

                # Compare against fresh sync baseline to prove byte identity.
                sync_service = _FakeDshService(BridgeStore(Path(tmp) / "bridge.sqlite3"))
                try:
                    event_sync = _FakePrivateEvent(
                        owner=owner,
                        text="继续任务",
                        state={"prepared": prepared},
                    )
                    req_sync = _FakeRequest(_make_66_tools(), prompt="继续任务")
                    inject_dsh_tools(sync_service, event_sync, req_sync)
                    self.assertEqual(req_prefetched.prompt, req_sync.prompt)
                    self.assertEqual(
                        [t.name for t in req_prefetched.func_tool.tools],
                        [t.name for t in req_sync.func_tool.tools],
                    )
                finally:
                    sync_service.store.close()
            finally:
                store.close()

    async def test_hotpath_prefetch_gathers_dsh_and_skips_on_internal_report(self):
        dsh_calls: list[str] = []

        async def _fake_dsh_prefetch(service, event, prepared):
            dsh_calls.append("called")
            await asyncio.sleep(0.01)
            return PrefetchedDshTools(owner=event.unified_msg_origin, role_key="role-a", bindings=(), history=())

        async def _noop(*args, **kwargs):
            return None

        prepared = {"channel": "private", "context": _make_dsh_context(), "debounced_inputs": ()}
        event = _FakePrivateEvent(state={"prepared": prepared})
        req = _FakeRequest([])
        service = object()

        with (
            patch.object(prefetch_mod, "prefetch_v2_relationship_authority_io", side_effect=_noop),
            patch.object(prefetch_mod, "prefetch_core_reply_perception_io", side_effect=_noop),
            patch.object(prefetch_mod, "prefetch_core_reply_passive_cadence_io", side_effect=_noop),
            patch.object(prefetch_mod, "prefetch_dsh_tools_io", side_effect=_fake_dsh_prefetch),
        ):
            bundle = await prefetch_core_reply_hotpath_io(
                event, req, prepared, dsh_service=service, internal_report=False,
            )
            self.assertIsInstance(unwrap_prefetch(bundle.dsh_tools), PrefetchedDshTools)
            self.assertEqual(len(dsh_calls), 1)

            internal_bundle = await prefetch_core_reply_hotpath_io(
                event, req, prepared, dsh_service=service, internal_report=True,
            )
            self.assertIsNone(unwrap_prefetch(internal_bundle.dsh_tools))
            self.assertEqual(len(dsh_calls), 1)


if __name__ == "__main__":
    unittest.main()
