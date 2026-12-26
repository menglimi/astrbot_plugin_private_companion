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

    def test_dual_db_epoch_token_tracks_config_store_and_ignores_runtime_metadata(self):
        import tempfile
        from pathlib import Path
        from companion_v2.storage.read_cache import capability_config_epoch_token
        from companion_v2.storage.runtime import StorageRuntime

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            main_rt = StorageRuntime.open(data_root=root / "main", installation_id="inst-1")
            cfg_rt = StorageRuntime.open_configuration(data_root=root / "cfg", installation_id="inst-1")
            main_rt.attach_configuration_store(cfg_rt)
            try:
                tok1 = capability_config_epoch_token(main_rt)
                self.assertIsNotNone(tok1)
                self.assertEqual(tok1[0], "rev")

                # High-frequency runtime_metadata writes must NOT bust the dual-DB token.
                with main_rt.transaction() as conn:
                    conn.execute(
                        "INSERT OR REPLACE INTO runtime_metadata(key, value) VALUES (?, ?)",
                        ("heartbeat.tick", "1"),
                    )
                tok2 = capability_config_epoch_token(main_rt)
                self.assertEqual(tok1, tok2, "runtime_metadata write must not invalidate capability/config token")

                # Writing to the separate configuration_store MUST immediately invalidate the token.
                with cfg_rt.transaction() as conn:
                    conn.execute(
                        "INSERT OR REPLACE INTO configuration_targets("
                        "target_key, target_json, revision, updated_at"
                        ") VALUES (?, ?, ?, ?)",
                        ("t1", "{}", 1, "2026-12-08T12:00:00Z"),
                    )
                tok3 = capability_config_epoch_token(main_rt)
                self.assertNotEqual(tok2, tok3, "configuration_store write must invalidate dual-DB token")

                # Inside an active write transaction, token must fail open (None).
                with main_rt.transaction():
                    self.assertIsNone(capability_config_epoch_token(main_rt))

                # Writing to a capability or identity table in main DB MUST invalidate the token.
                with main_rt.transaction() as conn:
                    conn.execute(
                        "INSERT OR REPLACE INTO subject_access_tiers("
                        "subject_kind, subject_id, tier, revision, updated_at"
                        ") VALUES (?, ?, ?, ?, ?)",
                        ("human", "sub-1", "core", 1, "2026-12-08T12:00:00Z"),
                    )
                tok4 = capability_config_epoch_token(main_rt)
                self.assertNotEqual(tok3, tok4, "subject_access_tiers write must invalidate dual-DB token")
            finally:
                main_rt.close()

    def test_core_image_tools_never_calls_full_catalog_diagnostics_when_disabled(self):
        from astrbot_host.core_reply_image_prompt import core_image_tools

        ctx = _make_context(ScopeKind.PRIVATE)
        diag_calls = [0]

        def _fail_diagnostics(_ctx):
            diag_calls[0] += 1
            raise AssertionError("hot path must not invoke catalog_for_with_diagnostics")

        app = SimpleNamespace(
            runtime=SimpleNamespace(),
            tasks=SimpleNamespace(now=lambda: NOW),
            tools=SimpleNamespace(catalog_for_with_diagnostics=_fail_diagnostics),
            native_tool_port=None,
        )
        session = SimpleNamespace(application=app, context=ctx, catalog=lambda: ())
        with patch("astrbot_host.image_access.provision_private_image_consent", return_value=False):
            offered, values = core_image_tools(session, ())
        self.assertEqual(offered, ())
        self.assertIsNone(values)
        self.assertEqual(diag_calls[0], 0)

    def test_image_configuration_mtime_cache_reuses_and_invalidates_on_change(self):
        import os
        import tempfile
        from pathlib import Path
        from astrbot_host import model_route_material

        model_route_material.clear_image_configuration_cache()
        calls = [0]
        with tempfile.TemporaryDirectory() as tmp:
            cfg_file = Path(tmp) / "image.json"
            cfg_file.write_text('{"enabled":true}', encoding="utf-8")

            class _FakeApi:
                enabled = True

                def __init__(self, path: Path):
                    self.config = SimpleNamespace(path=path)

                def output_configuration(self):
                    calls[0] += 1
                    return {"settings": {"enabled": True, "seq": calls[0]}}

            api = _FakeApi(cfg_file)
            port = SimpleNamespace(image_extension_api=lambda: api)

            first = model_route_material._image_configuration(port)
            second = model_route_material._image_configuration(port)
            self.assertEqual(calls[0], 1, "unchanged mtime must hit cache")
            self.assertEqual(first, second)

            # Mutate file content & bump mtime_ns so cache invalidates immediately.
            cfg_file.write_text('{"enabled":true,"v":2}', encoding="utf-8")
            st = os.stat(cfg_file)
            os.utime(cfg_file, ns=(st.st_atime_ns, st.st_mtime_ns + 1_000_000_000))
            third = model_route_material._image_configuration(port)
            self.assertEqual(calls[0], 2, "changed mtime must invalidate image config cache")
            self.assertEqual(third["settings"]["seq"], 2)

    async def test_chat_image_short_circuit_skips_image_probes_when_disabled(self):
        ctx = _make_context(ScopeKind.PRIVATE)
        image_spec = ToolSpec(
            action="image.generate",
            description="Generate an image",
            parameters_json='{"type":"object","properties":{"prompt":{"type":"string"}}}',
        )
        runtime = SimpleNamespace(_write_epoch=1, _write_owner_thread_id=None, read_one=lambda *a, **kw: None)
        app = SimpleNamespace(
            runtime=runtime,
            messages=SimpleNamespace(reference_materials=None, memory_context=None),
            state_maintenance=None,
            phone_actions=None,
            relay_settings=None,
            native_tool_port=None,
            config={},
            require_running=lambda: None,
            tasks=SimpleNamespace(now=lambda: NOW),
        )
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
            semantic=None,
            external=SimpleNamespace(providers={}, catalog_for=lambda _c: (image_spec,)),
            authoring=None,
            _memory_is_external=lambda _c: False,
        )
        state = {
            "prepared": {
                "context": ctx,
                "event_id": "ev-img-off",
                "private_tool_profile": "full",
                "native_input": SimpleNamespace(event_id="ev-img-off", text="hi", at=NOW, images=()),
            },
            "authorize": lambda *a, **kw: True,
        }
        event = _DummyEvent(state)
        req = SimpleNamespace(system_prompt="base", func_tool=ToolSet(tools=[]), extra_user_content_parts=[])

        with patch(
            "astrbot_host.image_access.is_chat_image_effectively_enabled",
            return_value=False,
        ), patch(
            "astrbot_host.image_access.ensure_image_access",
            side_effect=AssertionError("must not call ensure_image_access when chat image is disabled"),
        ), patch(
            "astrbot_host.core_reply_image_prompt.core_image_tools",
            side_effect=AssertionError("must not call core_image_tools when chat image is disabled"),
        ), patch(
            "astrbot_host.core_reply_image_prompt.prefetch_core_image_reference_material",
            side_effect=AssertionError("must not prefetch references when chat image is disabled"),
        ):
            mounted = await inject_core_reply_tools_async(event, req, application=app)
        self.assertNotIn("image.generate", mounted)

    def test_external_catalog_for_uses_batch_sql_instead_of_n_plus_1(self):
        import tempfile
        from pathlib import Path
        from companion_v2.capabilities.models import (
            CapabilityAuthorizationState,
            CapabilityPackageDescriptor,
        )
        from companion_v2.capabilities.repositories import CapabilityRepository
        from companion_v2.conversation.external_tools import (
            ExtensionToolDescriptor,
            ExternalToolExecutor,
            ExternalToolProvider,
        )
        from companion_v2.execution.models import ProviderBinding, SideEffect
        from companion_v2.foundation.outcome import Outcome
        from companion_v2.storage.runtime import StorageRuntime

        with tempfile.TemporaryDirectory() as tmp:
            rt = StorageRuntime.open(data_root=Path(tmp) / "ext", installation_id="inst-1")
            try:
                ctx = _make_context(ScopeKind.PRIVATE)
                caps = CapabilityRepository(rt)
                cap_ids = tuple(f"demo.op_{idx}" for idx in range(25))
                pkg = CapabilityPackageDescriptor(
                    extension_id="demo_ext",
                    package_id="pkg-demo",
                    publisher_id="pub-demo",
                    package_version="1.0.0",
                    artifact_hash="hash-demo",
                    capabilities=cap_ids,
                    dataset_owners=("demo.owner",),
                    furniture=(),
                )
                self.assertTrue(caps.register_descriptor(pkg, registered_at=NOW).is_success)
                self.assertTrue(
                    caps.acquire(
                        extension_id="demo_ext",
                        package_id="pkg-demo",
                        package_version="1.0.0",
                        expected_revision=0,
                        observed_at=NOW,
                    ).is_success
                )
                self.assertTrue(
                    caps.set_role_enabled(
                        extension_id="demo_ext",
                        role=ctx.role_binding.role,
                        enabled=True,
                        expected_revision=0,
                        observed_at=NOW,
                        bot_id=ctx.scope.bot_id,
                    ).is_success
                )
                for cap_id in cap_ids:
                    self.assertTrue(
                        caps.set_authorization(
                            extension_id="demo_ext",
                            capability_id=cap_id,
                            subject=ctx.actor.subject,
                            scope=ctx.scope,
                            state=CapabilityAuthorizationState.ACTIVE,
                            expected_revision=0,
                            observed_at=NOW,
                        ).is_success
                    )

                auth_calls = [0]

                class _TasksStub:
                    def now(self):
                        return NOW

                    def authorize_context(self, _ctx, *, action, observed_at):
                        auth_calls[0] += 1
                        return Outcome.success(True)

                async def _noop_invoke(_inv):
                    return None

                providers = []
                for cap_id in cap_ids:
                    binding = ProviderBinding(
                        capability=cap_id, provider="demo_ext", version="1.0.0", generation="gen-1",
                    )
                    desc = ExtensionToolDescriptor(
                        tool=ToolSpec(
                            cap_id,
                            f"desc {cap_id}",
                            '{"type":"object","properties":{},"additionalProperties":false}',
                        ),
                        package=pkg,
                        binding=binding,
                        source_owner="demo.owner",
                        side_effect=SideEffect.NONE,
                        timeout_seconds=10,
                    )
                    providers.append(
                        ExternalToolProvider(
                            descriptor=desc,
                            invoke=_noop_invoke,
                            current_binding=lambda b=binding: b,
                        )
                    )
                svc = ExternalToolExecutor(rt, tuple(providers))
                svc.tasks = _TasksStub()
                svc.capabilities = caps

                sql_reads = [0]
                orig_read_one = rt.read_one
                orig_read_all = rt.read_all

                def _count_one(*a, **kw):
                    sql_reads[0] += 1
                    return orig_read_one(*a, **kw)

                def _count_all(*a, **kw):
                    sql_reads[0] += 1
                    return orig_read_all(*a, **kw)

                with patch.object(rt, "read_one", side_effect=_count_one), patch.object(
                    rt, "read_all", side_effect=_count_all
                ):
                    offered = svc.catalog_for(ctx)

                self.assertEqual(len(offered), 25)
                self.assertEqual(auth_calls[0], 1, "authorize_context must be cached per action")
                self.assertLessEqual(
                    sql_reads[0], 8,
                    f"expected O(1) batch SQL reads for 25 providers, got {sql_reads[0]}",
                )
            finally:
                rt.close()

    def test_manifest_cache_invalidates_immediately_when_image_backend_or_switches_change(self):
        from astrbot_host.core_reply_tools import CoreReplyToolSession, clear_core_reply_tool_caches

        clear_core_reply_tool_caches()
        ctx = _make_context(ScopeKind.PRIVATE)
        image_spec = ToolSpec(
            action="image.generate",
            description="Generate an image",
            parameters_json='{"type":"object","properties":{"prompt":{"type":"string"}}}',
        )
        runtime = SimpleNamespace(_write_epoch=1, _write_owner_thread_id=None, read_one=lambda *a, **kw: None)
        backend_box = {"backend": SimpleNamespace(revision="rev-off", operations=())}
        image_enabled = {"image.generate": True, "image.edit": True, "image.mask_edit": True}

        class _NativePortStub:
            def __init__(self):
                self.image_enabled = image_enabled

            def image_extension_api(self):
                return SimpleNamespace(
                    companion_v2_native=lambda: SimpleNamespace(
                        owner=SimpleNamespace(backend=backend_box["backend"]),
                    ),
                )

        native_port = _NativePortStub()
        provider_sentinel = object()

        def _catalog_for(_context):
            if (native_port.image_enabled.get("image.generate")
                    and "generate" in backend_box["backend"].operations):
                return (image_spec,)
            return ()

        app = SimpleNamespace(
            runtime=runtime,
            messages=SimpleNamespace(reference_materials=None, memory_context=None),
            state_maintenance=None,
            phone_actions=None,
            relay_settings=None,
            native_tool_port=native_port,
            config={},
            require_running=lambda: None,
            tasks=SimpleNamespace(now=lambda: NOW),
        )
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
            semantic=None,
            external=SimpleNamespace(providers={"image.generate": provider_sentinel}, catalog_for=_catalog_for),
            authoring=None,
            _memory_is_external=lambda _c: False,
        )
        state = {
            "prepared": {"context": ctx, "event_id": "turn-hot-reload"},
            "authorize": lambda *a, **kw: True,
        }
        event = _DummyEvent(state)

        # 1) Boot with V2 image backend disabled -> manifest cached WITHOUT image.generate.
        s1 = CoreReplyToolSession(event, state, app)
        actions_before = [item.spec.action for item in s1.catalog()]
        self.assertNotIn("image.generate", actions_before)

        # 2) User enables V2 image backend in dashboard (same SQLite _write_epoch=1, same external.providers id!).
        backend_box["backend"] = SimpleNamespace(revision="rev-on", operations=("generate", "edit"))
        s2 = CoreReplyToolSession(event, state, app)
        actions_after_enable = [item.spec.action for item in s2.catalog()]
        self.assertIn("image.generate", actions_after_enable,
                      "enabling V2 image backend must bust manifest cache immediately without AstrBot restart")

        # 3) User toggles image.generate switch OFF in model_image_routes.json -> immediately removed.
        native_port.image_enabled = {**native_port.image_enabled, "image.generate": False}
        s3 = CoreReplyToolSession(event, state, app)
        actions_after_toggle = [item.spec.action for item in s3.catalog()]
        self.assertNotIn("image.generate", actions_after_toggle,
                         "toggling image.generate switch must bust manifest cache immediately without restart")


if __name__ == "__main__":
    unittest.main()
