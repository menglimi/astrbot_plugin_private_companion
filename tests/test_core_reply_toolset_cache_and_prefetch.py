"""Regression tests for cached core-reply tool wrappers, fast ToolSet assembly,
write-epoch manifest/image-access caching, and off-loop SQLite prefetching.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
import json
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from astrbot.core.agent.tool import FunctionTool, ToolSet
try:
    from astrbot.core.astr_agent_runtime.tools.message_tools import SendMessageToUserTool
except ModuleNotFoundError:
    from astrbot.core.tools.message_tools import SendMessageToUserTool

from astrbot_host.core_reply import CORE_REPLY_CONTEXT_EXTRA
from astrbot_host.core_reply_image_prompt import (
    inject_core_image_prompt,
    prefetch_core_image_reference_material,
)
from astrbot_host.core_reply_native_send import (
    CurrentReplySendTool,
    inject_core_reply_send_tool,
)
from astrbot_host.core_reply_reaction_delivery import (
    inject_core_reaction_instruction,
    prefetch_core_reaction_inputs,
)
from astrbot_host.core_reply_tools import (
    CoreReplyFunctionTool,
    CoreReplyToolSession,
    _OfferedTool,
    build_fast_toolset,
    clear_core_reply_tool_caches,
    close_core_reply_tools,
    inject_core_reply_tools_async,
)
from astrbot_host import image_access
from companion_v2.execution.models import TaskContext
from companion_v2.foundation.refs import (
    AudienceRef,
    ScopeKind,
    ScopeRef,
    SubjectKind,
    SubjectRef,
)
from companion_v2.identity_policy.models import (
    AuthenticatedHostPrincipal,
    ResolvedIdentity,
    RoleBinding,
)
from companion_v2.model_gateway.models import ToolSpec


NOW = datetime(2026, 12, 8, 12, 0, tzinfo=timezone.utc)


def _make_context(scope_kind: ScopeKind = ScopeKind.PRIVATE, *, native_scope_id: str = "s-1") -> TaskContext:
    scope = ScopeRef(
        "inst-1",
        "qq-main",
        scope_kind,
        native_scope_id,
        "bot-1",
        "acc-1",
        f"conv-{native_scope_id}",
        f"sess-{native_scope_id}",
    )
    subject = SubjectRef("inst-1", SubjectKind.HUMAN, f"sub-{native_scope_id}")
    principal = AuthenticatedHostPrincipal("inst-1", "host-1", "qq-main", native_scope_id, "bot-1", "acc-1")
    actor = ResolvedIdentity(principal, subject, f"bind-{native_scope_id}", 1, 1)
    role = SubjectRef("inst-1", SubjectKind.BOT, "role-1")
    binding = RoleBinding(scope, role, revision=1)
    audience = AudienceRef(scope, (subject,))
    return TaskContext(actor, binding, audience)


class _DummyHostTool(FunctionTool):
    def __init__(self, name: str):
        super().__init__(
            name=name,
            description=f"host tool {name}",
            parameters={"type": "object", "properties": {"q": {"type": "string"}}},
        )

    async def call(self, context, **kwargs):
        return "ok"


class _DummyEvent:
    def __init__(self, state: dict, *, origin: str = "qq:FriendMessage:u1"):
        self._extras = {CORE_REPLY_CONTEXT_EXTRA: state}
        self.unified_msg_origin = origin
        self.platform_meta = SimpleNamespace(name="aiocqhttp")

    def get_extra(self, key, default=None):
        return self._extras.get(key, default)

    def set_extra(self, key, value):
        self._extras[key] = value


class CoreReplyToolsetCacheAndPrefetchTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        clear_core_reply_tool_caches()

    def tearDown(self):
        clear_core_reply_tool_caches()

    def test_bind_cached_reuses_prototype_isolates_parameters_and_tracks_image_values(self):
        spec = ToolSpec(
            action="image.generate",
            description="Generate an image",
            parameters_json=json.dumps(
                {
                    "type": "object",
                    "properties": {"prompt": {"type": "string", "description": "scene"}},
                    "required": ["prompt"],
                }
            ),
        )
        offered = _OfferedTool(spec, "external")
        app = SimpleNamespace(native_tool_port=None)
        session1 = SimpleNamespace(application=app, _image_tool_values={"fixed_prompt_mode": "off"})
        session2 = SimpleNamespace(application=app, _image_tool_values={"fixed_prompt_mode": "off"})
        session3 = SimpleNamespace(
            application=app,
            _image_tool_values={
                "fixed_prompt_mode": "guide",
                "text2img_fixed_prompt": "soft natural daylight",
            },
        )

        with patch.object(FunctionTool, "__init__", wraps=FunctionTool.__init__) as init_spy:
            tool1 = CoreReplyFunctionTool.bind_cached(session1, offered)
            tool2 = CoreReplyFunctionTool.bind_cached(session2, offered)
            self.assertEqual(init_spy.call_count, 1, "second bind_cached must reuse validated prototype")

            # Mutating tool1's parameters must not leak to tool2 or future clones.
            tool1.parameters["properties"]["prompt"]["description"] = "MUTATED"
            tool3 = CoreReplyFunctionTool.bind_cached(session2, offered)
            self.assertNotEqual(tool2.parameters["properties"]["prompt"]["description"], "MUTATED")
            self.assertNotEqual(tool3.parameters["properties"]["prompt"]["description"], "MUTATED")
            self.assertIs(tool1._session, session1)
            self.assertIs(tool2._session, session2)
            self.assertFalse(tool1._fixed_prompt_guided)

            # Different image_values signature creates a separate prototype preserving _fixed_prompt_guided.
            tool_guided = CoreReplyFunctionTool.bind_cached(session3, offered)
            self.assertEqual(init_spy.call_count, 2)
            self.assertTrue(tool_guided._fixed_prompt_guided)

            # Clearing caches forces fresh validation on next call.
            clear_core_reply_tool_caches()
            _ = CoreReplyFunctionTool.bind_cached(session1, offered)
            self.assertEqual(init_spy.call_count, 3)

    def test_current_reply_send_tool_bind_cached_reuses_prototype_and_isolates_state(self):
        original = SendMessageToUserTool()
        state1 = {"prepared": {"channel": "group"}}
        state2 = {"prepared": {"channel": "group"}}
        ev1 = _DummyEvent(state1, origin="qq:GroupMessage:g1")
        ev2 = _DummyEvent(state2, origin="qq:GroupMessage:g2")
        req1 = SimpleNamespace(func_tool=ToolSet(tools=[original, _DummyHostTool("other_tool")]))
        req2 = SimpleNamespace(func_tool=ToolSet(tools=[original, _DummyHostTool("other_tool")]))

        orig_init = SendMessageToUserTool.__init__
        init_calls = [0]

        def _counting_init(self_tool, *args, **kwargs):
            init_calls[0] += 1
            return orig_init(self_tool, *args, **kwargs)

        with patch.object(SendMessageToUserTool, "__init__", _counting_init):
            changed1 = inject_core_reply_send_tool(ev1, req1, submit="sub-1")
            changed2 = inject_core_reply_send_tool(ev2, req2, submit="sub-2")

        self.assertTrue(changed1)
        self.assertTrue(changed2)
        self.assertEqual(init_calls[0], 1, "second event should clone cached send tool prototype")
        wrapped1 = req1.func_tool.tools[0]
        wrapped2 = req2.func_tool.tools[0]
        self.assertIsInstance(wrapped1, CurrentReplySendTool)
        self.assertIsInstance(wrapped2, CurrentReplySendTool)
        self.assertIs(wrapped1._event, ev1)
        self.assertIs(wrapped2._event, ev2)
        self.assertEqual(wrapped1._origin, "qq:GroupMessage:g1")
        self.assertEqual(wrapped2._origin, "qq:GroupMessage:g2")
        wrapped1.parameters["__mutated__"] = True
        self.assertNotIn("__mutated__", wrapped2.parameters)

    def test_build_fast_toolset_skips_redundant_pydantic_validation(self):
        host_tools = [_DummyHostTool(f"tool_{idx:02d}") for idx in range(12)]
        ts = build_fast_toolset(host_tools)
        self.assertIsInstance(ts, ToolSet)
        self.assertEqual([t.name for t in ts.tools], [t.name for t in host_tools])
        # Returns an independent list copy.
        host_tools.append(_DummyHostTool("extra"))
        self.assertEqual(len(ts.tools), 12)

    async def test_manifest_cache_invalidates_on_write_epoch_and_close_and_delegates_group_memory(self):
        ctx = _make_context(ScopeKind.GROUP, native_scope_id="grp-1")
        build_calls = [0]

        class _GroupMemoryTools:
            def catalog_for(self, _ctx):
                build_calls[0] += 1
                return (
                    ToolSpec("group.memory.query", "query group memory", '{"type":"object","properties":{}}'),
                )

        class _StubRuntime:
            def __init__(self):
                self._write_epoch = 1

        class _StubApp:
            def __init__(self, rt, tools_obj):
                self.runtime = rt
                self.tools = tools_obj
                self.messages = SimpleNamespace(memory_context=None)
                self.state_maintenance = None
                self.phone_actions = None
                self.relay_settings = None
                self.config = {}
                self.tasks = SimpleNamespace(now=lambda: NOW)

            def require_running(self):
                return None

        runtime = _StubRuntime()
        tools_holder = SimpleNamespace(
            catalog=(),
            agenda=False,
            diagnostics=None,
            memory=None,
            calendar=None,
            group_participation=None,
            group_memory=_GroupMemoryTools(),
            acquaintance=None,
            weather=None,
            semantic=None,
            external=None,
            authoring=None,
            _memory_is_external=lambda _c: False,
        )
        app = _StubApp(runtime, tools_holder)
        state = {
            "prepared": {"context": ctx, "event_id": "e1", "group_tool_profile": "full"},
            "authorize": lambda *a, **kw: True,
        }
        ev = _DummyEvent(state)

        s1 = CoreReplyToolSession(ev, state, app)
        cat1 = s1.catalog()
        self.assertTrue(any(item.spec.action == "group.memory.query" for item in cat1))
        self.assertEqual(build_calls[0], 1)

        # New session with identical write_epoch hits app manifest cache (0 rebuilds).
        s2 = CoreReplyToolSession(ev, state, app)
        cat2 = s2.catalog()
        self.assertEqual(cat1, cat2)
        self.assertEqual(build_calls[0], 1)

        # Bumping write_epoch invalidates manifest cache cleanly.
        runtime._write_epoch = 2
        s3 = CoreReplyToolSession(ev, state, app)
        _ = s3.catalog()
        self.assertEqual(build_calls[0], 2)

        # When external memory owns memory + prefer_memory_companion_memory=True, V2 group memory tools are omitted.
        tools_holder._memory_is_external = lambda _c: True
        state_delegated = {
            "prepared": {
                "context": ctx,
                "event_id": "e2",
                "group_tool_profile": "full",
                "prefer_memory_companion_memory": True,
            },
            "authorize": lambda *a, **kw: True,
        }
        s4 = CoreReplyToolSession(_DummyEvent(state_delegated), state_delegated, app)
        cat_delegated = s4.catalog()
        self.assertFalse(any(item.spec.action == "group.memory.query" for item in cat_delegated))

        # Closing tools clears manifest cache.
        await close_core_reply_tools(app)
        tools_holder._memory_is_external = lambda _c: False
        s5 = CoreReplyToolSession(ev, state, app)
        _ = s5.catalog()
        self.assertEqual(build_calls[0], 3)

    def test_image_access_write_epoch_cache_skips_redundant_sqlite_probes(self):
        ctx = _make_context(ScopeKind.PRIVATE)
        probes = [0]

        class _SnapshotCtx:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        class _FakeRuntime:
            def __init__(self):
                self._write_epoch = 10
                self._write_owner_thread_id = None

            def read_snapshot(self):
                return _SnapshotCtx()

        runtime = _FakeRuntime()

        def _fake_needs_write(_rt, _ctx, _obs):
            probes[0] += 1
            return False

        with patch.object(image_access, "_needs_image_access_write", side_effect=_fake_needs_write):
            image_access.ensure_image_access(runtime, ctx, observed_at=NOW)
            image_access.ensure_image_access(runtime, ctx, observed_at=NOW)
            self.assertEqual(probes[0], 1, "steady-state call must hit write-epoch cache")

            runtime._write_epoch = 11
            image_access.ensure_image_access(runtime, ctx, observed_at=NOW)
            self.assertEqual(probes[0], 2, "write_epoch increment must invalidate image_access cache")

    async def test_inject_core_reply_tools_async_offloads_prefetch_off_event_loop(self):
        loop_tid = threading.get_ident()
        seen_tids: dict[str, int] = {}
        call_counts = {"ref": 0, "reaction_cap": 0}
        ctx = _make_context(ScopeKind.PRIVATE)

        image_spec = ToolSpec(
            action="image.edit",
            description="Edit an image",
            parameters_json='{"type":"object","properties":{"prompt":{"type":"string"}}}',
        )

        class _ExternalTools:
            providers = {}

            def catalog_for(self, _ctx):
                seen_tids["catalog"] = threading.get_ident()
                return (image_spec,)

        class _RefMaterials:
            def prompt_material(self, _ctx, local_date=None):
                seen_tids["ref"] = threading.get_ident()
                call_counts["ref"] += 1
                return {"references": [{"id": "ref-1", "label": "portrait"}]}

        class _Semantic:
            def __init__(self, app):
                self.app = app
                self.news_context = None
                self.reaction_preferences = SimpleNamespace(
                    prepare_native=lambda *a, **kw: None,
                    allowed=lambda _c, _t: False,
                )

            def catalog_for(self, _ctx, _turn_id, mount_stable=True):
                return ()

            def reaction_capable(self, _ctx):
                seen_tids["reaction"] = threading.get_ident()
                call_counts["reaction_cap"] += 1
                return True

            def reaction_available(self, _ctx, _turn_id):
                return False

        runtime = SimpleNamespace(_write_epoch=1, _write_owner_thread_id=None)
        app = SimpleNamespace(
            runtime=runtime,
            messages=SimpleNamespace(reference_materials=_RefMaterials(), memory_context=None),
            state_maintenance=None,
            phone_actions=None,
            relay_settings=None,
            native_tool_port=None,
            config={},
            require_running=lambda: None,
            tasks=SimpleNamespace(now=lambda: NOW),
        )
        semantic = _Semantic(app)
        app.tools = SimpleNamespace(
            catalog=(),
            agenda=False,
            diagnostics=None,
            memory=None,
            calendar=None,
            group_participation=None,
            group_memory=None,
            acquaintance=None,
            weather=None,
            semantic=semantic,
            external=_ExternalTools(),
            authoring=None,
            _memory_is_external=lambda _c: False,
        )
        state = {
            "prepared": {
                "context": ctx,
                "event_id": "ev-async-1",
                "private_tool_profile": "full",
                "native_input": SimpleNamespace(event_id="ev-async-1", text="hello", at=NOW, images=()),
                "_prewarm_image_access_warmed": True,
            },
            "authorize": lambda *a, **kw: True,
        }
        event = _DummyEvent(state)
        req = SimpleNamespace(
            system_prompt="base system",
            func_tool=ToolSet(tools=[_DummyHostTool("host_z")]),
            extra_user_content_parts=[],
        )

        from companion_v2.conversation.media.output_settings import DEFAULTS as IMAGE_DEFAULTS
        image_values = {
            **IMAGE_DEFAULTS,
            "allow_user_requests": True,
            "trigger_mode": "auto",
            "image_delivery_mode": "auto_send",
            "fixed_prompt_mode": "off",
        }
        with patch(
            "astrbot_host.core_reply_image_prompt.core_image_tools",
            side_effect=lambda _s, cat: (cat, image_values),
        ), patch(
            "astrbot_host.core_reply_image_prompt.image_scene_context_requested",
            return_value=False,
        ), patch(
            "astrbot_host.core_reply_reaction_delivery.resolve_gate_engine",
            return_value="laya",
        ):
            mounted = await inject_core_reply_tools_async(event, req, application=app)

        self.assertIn("image.edit", mounted)
        self.assertIn("catalog", seen_tids)
        self.assertIn("ref", seen_tids)
        self.assertIn("reaction", seen_tids)
        self.assertNotEqual(seen_tids["catalog"], loop_tid, "catalog build must run off the event loop")
        self.assertNotEqual(seen_tids["ref"], loop_tid, "image reference prefetch must run off the event loop")
        self.assertNotEqual(seen_tids["reaction"], loop_tid, "reaction prefetch must run off the event loop")
        self.assertEqual(call_counts["ref"], 1, "precomputed reference material must not be re-fetched on event loop")
        self.assertEqual(call_counts["reaction_cap"], 1, "precomputed reaction inputs must not be re-queried on event loop")
        self.assertEqual(state["_image_reference_material"]["references"][0]["id"], "ref-1")

    def test_direct_prefetch_helpers_fall_back_cleanly(self):
        ctx = _make_context(ScopeKind.PRIVATE)
        prepared = {"context": ctx, "event_id": "e-direct", "text": "hi"}
        semantic = SimpleNamespace(
            app=SimpleNamespace(runtime=None),
            reaction_capable=lambda _c: True,
            reaction_available=lambda _c, _t: True,
            reaction_preferences=SimpleNamespace(allowed=lambda _c, _t: True),
        )
        with patch("astrbot_host.core_reply_reaction_delivery.resolve_gate_engine", return_value="laya"):
            pre = prefetch_core_reaction_inputs(prepared, semantic, "turn-1")
        self.assertEqual(pre[0], True)
        self.assertEqual(pre[1], True)
        state = {"prepared": prepared}
        event = _DummyEvent(state)
        req = SimpleNamespace(system_prompt="base")
        inject_core_reaction_instruction(event, req, semantic, "turn-1", precomputed=pre)
        self.assertTrue(state["_reaction_reply"]["capable"])
        self.assertIsNone(prefetch_core_image_reference_material(SimpleNamespace(), (), None))
        # Direct inject_core_image_prompt without precomputed argument still works.
        sess = SimpleNamespace(state={}, application=SimpleNamespace(messages=SimpleNamespace(reference_materials=None)))
        inject_core_image_prompt(sess, req, (), None)


if __name__ == "__main__":
    unittest.main()
