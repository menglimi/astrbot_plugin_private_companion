"""Offline unit tests for core-reply hot-reload delivery handover and lease rebinding."""

from __future__ import annotations

import asyncio
from collections import deque
from contextlib import ExitStack, contextmanager
import gc
import importlib
import importlib.util
import inspect
import logging
from pathlib import Path
import sys
from threading import Lock
from types import ModuleType, SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, Mock, patch

from astrbot_host import core_reply
from astrbot_host.core_reply_tracking import (
    CORE_REPLY_TRACKING_EXTRA,
    _dispatch as tracking_dispatch,
    prepare_core_reply_tracking,
)
from companion_v2.adapters.astrbot.connections import (
    NativeAccountConnections,
    NativeConnectionLease,
)
from companion_v2.adapters.astrbot.native import HostAccount
from companion_v2.execution.models import TaskError
from companion_v2.foundation.outcome import Outcome
from tests.native_adapter_support import FakePlatform


ROOT = Path(__file__).resolve().parents[1]
PLUGIN_NAME = "astrbot_plugin_private_companion"
NOW = "2026-01-01T00:00:00+00:00"
COMPONENT_NAMES = ("Plain", "Image", "Record", "At", "AtAll", "Reply", "Face",
                   "Video", "File", "Node", "Nodes", "Forward")


def _official_platform(platform_id: str = "official", appid: str = "app-a") -> FakePlatform:
    platform = FakePlatform(platform_id)
    platform.metadata.name = "qq_official"
    platform.appid = appid
    platform.client = NS(is_shutting_down=False, is_closed=lambda: False)
    return platform


def _onebot_platform(platform_id: str = "onebot", self_id: str = "100") -> FakePlatform:
    platform = FakePlatform(platform_id)
    if self_id not in platform.client._wsr_api_clients:
        platform.client._wsr_api_clients[self_id] = object()
    return platform


class _FakeEvent:
    """Just enough of ``AstrMessageEvent`` for the guard, preview and send paths."""

    def __init__(self, *, platform_name: str = "aiocqhttp", message_id: str = "msg-1"):
        self.platform_meta = NS(name=platform_name)
        self.message_obj = NS(
            type=NS(value="FriendMessage"),
            raw_message={"post_type": "message"},
            message=[NS(type="Plain", text="你好")],
            message_id=message_id,
        )
        self.message_str = "你好"
        self.unified_msg_origin = "onebot:FriendMessage:200"
        self.extra: dict = {}
        self.sent: list = []
        self.streamed: list = []
        self.send = self._send
        self.send_streaming = self._send_streaming

    def get_platform_name(self) -> str:
        return self.platform_meta.name

    def set_extra(self, key: str, value) -> None:
        self.extra[key] = value

    def get_extra(self, key: str, default=None):
        return self.extra.get(key, default)

    async def _send(self, message, *args, **kwargs):
        self.sent.append(message)
        return "sent"

    async def _send_streaming(self, generator, *args, **kwargs):
        self.streamed.append((generator, args, kwargs))
        if hasattr(generator, "__aiter__"):
            async for chunk in generator:
                self.sent.append(chunk)
        return "streamed"


def _module_available(name: str) -> bool:
    if name in sys.modules:
        return True
    try:
        return importlib.util.find_spec(name) is not None
    except (ImportError, ModuleNotFoundError, ValueError):
        return False


def _build_missing_astrbot_stubs() -> dict[str, ModuleType]:
    """Build minimal stub modules ONLY for astrbot.* modules that are genuinely missing."""
    if _module_available("astrbot"):
        return {}
    stubs: dict[str, ModuleType] = {}

    def module(name: str, **attrs) -> ModuleType:
        mod = ModuleType(name)
        mod.__path__ = []
        for key, value in attrs.items():
            setattr(mod, key, value)
        stubs[name] = mod
        return mod

    def passthrough(*_args, **_kwargs):
        def _decorator(fn):
            return fn
        return _decorator

    class _AstrMessageEvent:
        pass

    class _Star:
        def __init__(self, context=None, config=None):
            self.context, self.config = context, config

    class _Filter:
        EventMessageType = type("EventMessageType", (),
                                {"PRIVATE_MESSAGE": 1, "GROUP_MESSAGE": 2, "ALL": 3})

        def __getattr__(self, _name: str):
            return passthrough

    class _LogManager:
        @staticmethod
        def get_plugin_logger(name: str):
            return logging.getLogger(name)

    class _StarTools:
        @staticmethod
        def get_data_dir(_name=None):
            return Path("/tmp")

    base = type("BaseMessageComponent", (), {})
    parts = {name: type(name, (base,), {}) for name in COMPONENT_NAMES}
    component_type = type("ComponentType", (), {name: name for name in COMPONENT_NAMES})
    request = type("ProviderRequest", (), {})
    response = type("LLMResponse", (), {})
    specs: dict[str, dict] = {
        "astrbot": {"__version__": "4.30.3"},
        "astrbot.api": {"logger": logging.getLogger("astrbot.test_stub"),
                        "AstrBotConfig": dict, "llm_tool": passthrough},
        "astrbot.api.message_components": {**parts, "BaseMessageComponent": base,
                                           "ComponentType": component_type},
        "astrbot.api.web": {"request": NS(), "json_response": lambda data=None, **_k: data},
        "astrbot.api.event": {"AstrMessageEvent": _AstrMessageEvent, "MessageChain": list,
                              "MessageEventResult": type("MessageEventResult", (), {}),
                              "filter": _Filter()},
        "astrbot.api.star": {"Context": type("Context", (), {}), "Star": _Star,
                             "StarTools": _StarTools,
                             "register": lambda *_a, **_k: (lambda cls: cls)},
        "astrbot.api.provider": {"ProviderRequest": request, "LLMResponse": response},
        "astrbot.core": {"sp": NS()},
        "astrbot.core.db.po": {"ProviderStat": type("ProviderStat", (), {})},
        "astrbot.core.message.components": {**parts, "BaseMessageComponent": base,
                                            "ComponentType": component_type},
        "astrbot.core.message.message_event_result": {
            "MessageChain": list, "MessageEventResult": type("MessageEventResult", (), {})},
        "astrbot.core.agent.tool": {"FunctionTool": type("FunctionTool", (), {}),
                                    "ToolSet": type("ToolSet", (), {})},
        "astrbot.core.agent.message": {"TextPart": type("TextPart", (), {}),
                                       "ImageURLPart": type("ImageURLPart", (), {}),
                                       "AssistantMessageSegment": type("AssistantMessageSegment", (), {})},
        "astrbot.core.tools.message_tools": {
            "SendMessageToUserTool": type("SendMessageToUserTool", (), {})},
        "astrbot.core.provider.entities": {"ProviderRequest": request, "LLMResponse": response},
        "astrbot.core.platform.sources.aiocqhttp.aiocqhttp_message_event": {
            "AiocqhttpMessageEvent": type("AiocqhttpMessageEvent", (_AstrMessageEvent,), {})},
        "astrbot.core.platform.astr_message_event": {"AstrMessageEvent": _AstrMessageEvent},
        "astrbot.core.platform.message_session": {"MessageSession": type("MessageSession", (), {})},
        "astrbot.core.platform.message_type": {
            "MessageType": type("MessageType", (), {"FRIEND_MESSAGE": "FriendMessage",
                                                    "GROUP_MESSAGE": "GroupMessage",
                                                    "OTHER_MESSAGE": "OtherMessage"})},
        "astrbot.core.platform.astrbot_message": {
            "AstrBotMessage": type("AstrBotMessage", (), {}),
            "MessageMember": type("MessageMember", (), {})},
        "astrbot.core.platform.platform_metadata": {
            "PlatformMetadata": type("PlatformMetadata", (), {})},
        "astrbot.core.star.star_handler": {"star_handlers_registry": [],
                                           "EventType": type("EventType", (), {})},
        "astrbot.core.log": {"LogManager": _LogManager},
        "astrbot.core.utils.astrbot_path": {
            "get_astrbot_config_path": lambda: "/tmp/nonexistent-astrbot-config.json",
            "get_astrbot_data_path": lambda: "/tmp/nonexistent-astrbot-data",
            "get_astrbot_temp_path": lambda: "/tmp/nonexistent-astrbot-temp"},
        "astrbot.core.utils.media_utils": {"convert_audio_format": lambda *_a, **_k: None},
    }
    for name, attrs in specs.items():
        module(name, **attrs)
    for name, cls_name in (("openai_source", "ProviderOpenAIOfficial"),
                           ("gemini_source", "ProviderGoogleGenAI"),
                           ("openai_responses_source", "ProviderOpenAIResponses")):
        module(f"astrbot.core.provider.sources.{name}", **{cls_name: type(cls_name, (), {})})
    # Every parent package needs its own entry so real astrbot.* imports resolve.
    for parent in ("astrbot.core.db", "astrbot.core.message", "astrbot.core.agent",
                   "astrbot.core.tools", "astrbot.core.provider", "astrbot.core.provider.sources",
                   "astrbot.core.platform", "astrbot.core.platform.sources",
                   "astrbot.core.platform.sources.aiocqhttp", "astrbot.core.star",
                   "astrbot.core.utils"):
        stubs.setdefault(parent, module(parent))
    return stubs


@contextmanager
def _missing_runtime_stubs():
    """Patch sys.modules only for missing astrbot.* modules (never pollute installed ones)."""
    stubs = _build_missing_astrbot_stubs()
    if not stubs:
        yield
        return
    with patch.dict(sys.modules, stubs):
        yield


_CACHED_MAIN_ENTRY: ModuleType | None = None


@contextmanager
def _loaded_main_entry():
    """Import main.py in isolation, injecting stubs only for genuinely missing modules."""
    global _CACHED_MAIN_ENTRY
    pkg_name = "_companion_v2_handover_entry_test"
    breeze_rel_name = f"{pkg_name}.astrbot_host.breeze_provider"
    stubs = _build_missing_astrbot_stubs()
    breeze_stub = None
    if not _module_available("astrbot_host.breeze_provider"):
        breeze_stub = ModuleType("astrbot_host.breeze_provider")
        breeze_stub.ensure_breeze_provider = lambda *_args, **_kwargs: "unavailable"

    def _load(name_prefix: str) -> ModuleType:
        spec = importlib.util.spec_from_file_location(f"{name_prefix}.main", ROOT / "main.py")
        entry = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = entry
        with patch("astrbot_host.upgrade_source.preserve_host_configuration", lambda *_a, **_k: None):
            spec.loader.exec_module(entry)
        return entry

    # With real astrbot installed, load main.py once and cache it without wrapping
    # exec_module in patch.dict(sys.modules): rolling back newly imported
    # astrbot.core.* modules would leave global adapter registries populated and
    # raise duplicate-name ValueError on the next import.
    if not stubs:
        if _CACHED_MAIN_ENTRY is not None:
            yield _CACHED_MAIN_ENTRY
            return
        pkg = ModuleType(pkg_name)
        pkg.__path__ = [str(ROOT)]
        import astrbot_host as real_astrbot_host
        sys.modules.setdefault(pkg_name, pkg)
        sys.modules.setdefault(f"{pkg_name}.astrbot_host", real_astrbot_host)
        if breeze_stub is not None:
            sys.modules.setdefault("astrbot_host.breeze_provider", breeze_stub)
            sys.modules.setdefault(breeze_rel_name, breeze_stub)
        _CACHED_MAIN_ENTRY = _load(pkg_name)
        yield _CACHED_MAIN_ENTRY
        return

    pkg = ModuleType(pkg_name)
    pkg.__path__ = [str(ROOT)]
    stubs[pkg_name] = pkg
    import astrbot_host as real_astrbot_host
    # Alias subpackages to real loaded astrbot_host modules so state/classes match live modules.
    stubs[f"{pkg_name}.astrbot_host"] = real_astrbot_host
    if breeze_stub is not None:
        stubs["astrbot_host.breeze_provider"] = breeze_stub
        stubs[breeze_rel_name] = breeze_stub
    with ExitStack() as stack:
        stack.enter_context(patch.dict(sys.modules, stubs))
        spec = importlib.util.spec_from_file_location(f"{pkg_name}.main", ROOT / "main.py")
        entry = importlib.util.module_from_spec(spec)
        stack.enter_context(patch.dict(sys.modules, {spec.name: entry}))
        # Import-time host hooks must not touch host files or mutate sys.path.
        with patch("astrbot_host.upgrade_source.preserve_host_configuration", lambda *_a, **_k: None):
            spec.loader.exec_module(entry)
        yield entry


def _make_plugin_instance(entry_module, *, session=None, context=None, terminated: bool = False,
                          authorize_result=None, target=None):
    plugin = entry_module.PrivateCompanionV2StagingPlugin.__new__(
        entry_module.PrivateCompanionV2StagingPlugin
    )
    plugin.context = context
    plugin._dsh_tasks = None

    async def _authorize(_event, _target, _current):
        return authorize_result if authorize_result is not None else Outcome.success(True)

    plugin.staging = NS(
        session=session,
        _terminated=terminated,
        runtime=None,
        now=lambda: NOW,
        target_for_event=lambda _event: target,
        authorize_core_reply=_authorize,
    )
    return plugin


def _make_multi_host_session(connections: NativeAccountConnections, *, running: bool = True):
    with _missing_runtime_stubs():
        from astrbot_host.multi_session import MultiHostSession
    session = MultiHostSession.__new__(MultiHostSession)

    def _require_running():
        if not running:
            raise TaskError("host_not_running", "the shared host is not running")

    session.application = NS(require_running=_require_running, presence=None, runtime=None, tools=None)
    session.bridge = NS(connections=connections)
    session.core_reply_observations = None
    session.voice = None
    session.voice_delivery = None
    return session


def _private_prepared(event_id: str, lease=None, *, channel: str = "private") -> dict:
    prepared = {
        "event_id": event_id,
        "event_ref": event_id,
        "origin_key": ("onebot:FriendMessage:200" if channel == "private"
                       else "onebot:GroupMessage:300"),
        "channel": channel,
    }
    if lease is not None:
        prepared["connection_lease"] = lease
    return prepared


def _registered_star(star: dict):
    return NS(get_registered_star=lambda name: star["metadata"] if name == PLUGIN_NAME else None)


def _adopting_plugin(context, owner, *, authorize=None, prepare_send=None, assert_hook=None,
                     on_adopt=None):
    """A reloaded plugin whose adoption delegates straight to ``adopt_core_reply_event``."""

    def _adopt(target):
        if on_adopt is not None:
            on_adopt(target)
        return core_reply.adopt_core_reply_event(
            target, owner=owner,
            prepared=target.get_extra(core_reply.CORE_REPLY_CONTEXT_EXTRA)["prepared"],
            authorize=authorize or AsyncMock(return_value=Outcome.success(True)),
            prepare_send=prepare_send, assert_connection_current=assert_hook,
            astrbot_context=context)

    return NS(staging=NS(_terminated=False), _core_reply_owner_token=lambda: owner,
              _adopt_core_reply_delivery=_adopt)


@contextmanager
def _patched_core_delivery_pipeline(message_parts=None):
    """Stub media/voice/reaction helpers so one send stays a single wire part."""
    reply_messages = (lambda _ev, msg: message_parts) if message_parts is not None \
        else (lambda _ev, msg: (msg,))
    with patch("astrbot_host.core_reply_media_delivery.native_reply_messages", side_effect=reply_messages), \
            patch("astrbot_host.core_reply_media_delivery.native_wire_message",
                  AsyncMock(side_effect=lambda _ev, msg: msg)), \
            patch("astrbot_host.core_reply_voice.prepare_core_reply_voice_message",
                  AsyncMock(side_effect=lambda _ev, _cur, msg, **_kw: msg)), \
            patch("astrbot_host.core_reply_reaction_delivery.prepare_core_reaction_message",
                  AsyncMock(side_effect=lambda _ev, msg, **_kw: msg)), \
            patch("astrbot_host.core_reply_outbound.prepare_core_reply_outbound_message",
                  side_effect=lambda _ev, _cur, msg, **_kw: msg):
        yield


def _foreign_task_error(code: str) -> Exception:
    """Build the second ``TaskError`` class object a plugin reload produces."""
    foreign_type = type("TaskError", (Exception,), {"__module__": "companion_v2.execution.models"})
    error = foreign_type("foreign task error: " + code)
    error.code = code
    return error


def _group_task_context(group_id: str = "300"):
    """Same shape as GroupAuthority output: a real GROUP-scoped TaskContext."""
    from companion_v2.execution.models import TaskContext
    from companion_v2.foundation.refs import AudienceRef, ScopeKind, ScopeRef, SubjectKind, SubjectRef
    from companion_v2.identity_policy.models import AuthenticatedHostPrincipal, ResolvedIdentity, RoleBinding

    installation = "install-handover"
    scope = ScopeRef(installation, "qq-main", ScopeKind.GROUP, group_id, "bot-a", "100",
                     "conversation-" + group_id, group_id)
    speaker = SubjectRef(installation, SubjectKind.HUMAN, "aiocqhttp-user:200")
    collective = SubjectRef(installation, SubjectKind.GROUP, "conversation-group:" + group_id)
    principal = AuthenticatedHostPrincipal(installation, "astrbot-native", "qq-main",
                                           "aiocqhttp-user:200", "bot-a", "100")
    actor = ResolvedIdentity(principal, speaker, "host-multi-person:aiocqhttp-user:200", 1, 1)
    return TaskContext(actor, RoleBinding(scope, SubjectRef(installation, SubjectKind.BOT, "role-a"), 1),
                       AudienceRef(scope, (speaker, collective)))


class _HandoverTestBase(unittest.IsolatedAsyncioTestCase):
    def assert_task_error(self, code: str, operation) -> None:
        with self.assertRaises(TaskError) as raised:
            operation()
        self.assertEqual(raised.exception.code, code)

    def state(self, event) -> dict:
        return event.get_extra(core_reply.CORE_REPLY_CONTEXT_EXTRA)

    def onebot_host(self, entry, *, running: bool = True, generation: int = 1):
        """One reloadable OneBot host with its own platform registry and session."""
        accounts = (HostAccount("onebot", "100", "bot-b"),)
        platforms = {"onebot": _onebot_platform()}
        star = {"metadata": None}
        context = NS(get_platform_inst=platforms.get,
                     get_registered_star=lambda name: star["metadata"] if name == PLUGIN_NAME else None)
        connections = NativeAccountConnections(context, accounts)
        for _ in range(generation - 1):
            platforms["onebot"].client._wsr_api_clients["100"] = object()
            connections.refresh()
        session = _make_multi_host_session(connections, running=running)
        plugin = _make_plugin_instance(entry, session=session, context=context)
        star["metadata"] = NS(activated=True, star_cls=plugin)
        lease = connections.acquire(accounts[0])
        return NS(accounts=accounts, platforms=platforms, star=star, context=context,
                  connections=connections, generation=generation, session=session,
                  plugin=plugin, lease=lease, running=running)

    def retarget(self, host, owner):
        """Point the registered star at a new plugin instance without touching the host."""
        host.plugin.staging._terminated = True
        host.plugin.staging.session = None
        host.star["metadata"] = NS(activated=True, star_cls=owner)

    def reload(self, host, entry, *, running=True):
        """Simulate unload plus a fresh plugin instance and session."""
        connections = NativeAccountConnections(host.context, host.accounts)
        session = _make_multi_host_session(connections, running=running)
        plugin = _make_plugin_instance(entry, session=session, context=host.context)
        self.retarget(host, plugin)
        return NS(plugin=plugin, session=session, connections=connections)

    def replace_transport(self, host):
        """Replace the admitted OneBot transport, the irreversible reload hazard."""
        host.platforms["onebot"].client._wsr_api_clients["100"] = object()

    def prepare_turn(self, event_id, lease, plugin, *, channel="private", extra=None):
        event = _FakeEvent(message_id="msg-" + event_id)
        prepared = _private_prepared(event_id, lease, channel=channel)
        prepared.update(extra or {})
        core_reply.prepare_core_reply_event(
            event, prepared, owner=plugin._core_reply_owner_token(),
            **plugin._core_reply_delivery_callbacks(event, prepared, target=None))
        core_reply.activate_core_reply_delivery_guard(event)
        return event, prepared


class ConnectionLeaseRebindTests(_HandoverTestBase):
    async def test_rebind_lease_and_assert_current_matrix(self):
        accounts = (HostAccount("official", "official", "bot-a"),
                    HostAccount("onebot", "100", "bot-b"))
        platforms = {"official": _official_platform(), "onebot": _onebot_platform()}
        context = NS(get_platform_inst=platforms.get)
        old = NativeAccountConnections(context, accounts)

        # An unchanged underlying connection rebinds even when generations collide.
        platforms["official"].client.is_shutting_down = True
        self.assert_task_error("host_account_offline", lambda: old.acquire(accounts[0]))
        platforms["official"].client.is_shutting_down = False
        old_official = old.acquire(accounts[0])
        self.assertEqual(old_official.generation, 3)
        platforms["onebot"].client._wsr_api_clients["100"] = object()
        old_onebot = old.acquire(accounts[1])
        self.assertEqual(old_onebot.generation, 2)

        fresh = NativeAccountConnections(context, accounts)
        self.assertEqual(fresh.generation(accounts[0]), 1)
        self.assert_task_error("host_connection_changed", lambda: fresh.assert_current(old_onebot))
        for lease in (old_official, old_onebot):
            rebound = fresh.rebind_lease(lease)
            self.assertEqual(rebound.generation, 1)
            for field in ("platform", "client", "transport"):
                self.assertIs(getattr(rebound, field), getattr(lease, field))
            self.assertEqual(fresh.assert_current(rebound), rebound)

        # A colliding generation with a replaced transport still fails closed.
        platforms["onebot"].client._wsr_api_clients["100"] = object()
        self.assert_task_error("host_connection_changed", lambda: fresh.rebind_lease(old_onebot))
        self.assert_task_error("host_connection_changed", lambda: fresh.assert_current(old_onebot))
        platforms["onebot"].client._wsr_api_clients["100"] = old_onebot.transport

        # Platform replacement, then client replacement, then offline, then identity change.
        original_official = old_official.platform
        platforms["official"] = _official_platform()
        self.assert_task_error("host_connection_changed",
                               lambda: NativeAccountConnections(context, accounts).rebind_lease(old_official))
        platforms["official"] = original_official
        original_official.client = NS(is_shutting_down=False, is_closed=lambda: False)
        self.assert_task_error("host_connection_changed",
                               lambda: NativeAccountConnections(context, accounts).rebind_lease(old_official))
        original_official.client = old_official.client
        original_official.client.is_shutting_down = True
        self.assert_task_error("host_account_offline",
                               lambda: NativeAccountConnections(context, accounts).rebind_lease(old_official))
        original_official.client.is_shutting_down = False
        platforms["onebot"].client._wsr_api_clients.pop("100")
        self.assert_task_error("host_account_offline",
                               lambda: NativeAccountConnections(context, accounts).rebind_lease(old_onebot))
        platforms["onebot"].client._wsr_api_clients["100"] = old_onebot.transport
        # A fresh instance has no identity baseline, so warm one up first: the
        # same instance must then notice the changed appid on the next rebind.
        warm = NativeAccountConnections(context, accounts)
        self.assertEqual(warm.rebind_lease(old_official).platform, old_official.platform)
        original_official.appid = "app-changed"
        self.assert_task_error("host_account_changed", lambda: warm.rebind_lease(old_official))

        # A lease from before the ``transport`` field existed stays rebindable.
        legacy = NS(account_key=("onebot", "100"), generation=2,
                    platform=platforms["onebot"], client=platforms["onebot"].client)
        legacy_rebound = NativeAccountConnections(context, accounts).rebind_lease(legacy)
        self.assertIs(legacy_rebound.platform, legacy.platform)
        self.assertIs(legacy_rebound.client, legacy.client)
        self.assertIs(legacy_rebound.transport, platforms["onebot"].client._wsr_api_clients["100"])
        platforms["onebot"].client = NS(_wsr_api_clients={"100": object()})
        self.assert_task_error("host_connection_changed",
                               lambda: NativeAccountConnections(context, accounts).rebind_lease(legacy))

    async def test_multi_host_session_rebind_connection_lease(self):
        accounts = (HostAccount("onebot", "100", "bot-b"),)
        platforms = {"onebot": _onebot_platform()}
        context = NS(get_platform_inst=platforms.get)
        old = NativeAccountConnections(context, accounts)
        platforms["onebot"].client._wsr_api_clients["100"] = object()
        old_lease = old.acquire(accounts[0])
        self.assertEqual(old_lease.generation, 2)

        fresh = NativeAccountConnections(context, accounts)
        original = _private_prepared("turn-1", old_lease)
        rebound = _make_multi_host_session(fresh, running=True).rebind_connection_lease(original)
        self.assertIsNot(rebound, original)
        self.assertIs(original["connection_lease"], old_lease)
        self.assertEqual(rebound["connection_lease"].generation, 1)
        self.assertEqual(rebound["event_id"], "turn-1")

        stopped = _make_multi_host_session(fresh, running=False)
        stopped.bridge.connections = Mock(wraps=fresh)
        self.assert_task_error("host_not_running", lambda: stopped.rebind_connection_lease(original))
        stopped.bridge.connections.rebind_lease.assert_not_called()
        no_lease = {"event_id": "turn-2", "channel": "private"}
        self.assertEqual(stopped.rebind_connection_lease(no_lease), no_lease)


class GuardedSendEntryHandoverTests(_HandoverTestBase):
    async def test_guarded_send_hands_over_before_presentation(self):
        with _missing_runtime_stubs():
            event = _FakeEvent()
            order: list[str] = []
            star = {"metadata": None}
            context = _registered_star(star)
            new_owner = object()

            async def _authorize(_prepared):
                order.append("authorize")
                return Outcome.success(True)

            star["metadata"] = NS(activated=True, star_cls=_adopting_plugin(
                context, new_owner, authorize=_authorize, on_adopt=lambda _t: order.append("adopt")))
            core_reply.prepare_core_reply_event(
                event, _private_prepared("turn-present"), owner=object(),
                authorize=AsyncMock(return_value=Outcome.success(True)), astrbot_context=context)
            core_reply.activate_core_reply_delivery_guard(event)
            state = self.state(event)

            def _present(_event, message, *args, **kwargs):
                order.append("present")
                state["_text_presentation"] = "policy"  # what the real helper caches
                return message

            with patch("astrbot_host.core_reply_presentation.present_core_reply_message",
                       side_effect=_present), _patched_core_delivery_pipeline():
                await event.send("正文")

            # Adoption runs first, so presentation bookkeeping survives instead of
            # being cleared by a late handover.
            self.assertEqual(order, ["adopt", "present", "authorize"])
            self.assertEqual(event.sent, ["正文"])
            self.assertEqual(state.get("_text_presentation"), "policy")
            self.assertIs(state["owner"], new_owner)

    async def test_guarded_send_hands_over_again_between_bubbles(self):
        with _missing_runtime_stubs():
            event = _FakeEvent()
            calls: list[str] = []
            star = {"metadata": None}
            context = _registered_star(star)
            owner_2, owner_3 = object(), object()
            old_authorize = AsyncMock(return_value=Outcome.success(True))

            def _plugin(owner, tag, assert_hook):
                async def _prepare(_prepared, message, _authorize, _idx, _count):
                    calls.append("prepare-" + tag + ":" + str(message))
                    return message

                return _adopting_plugin(context, owner, prepare_send=_prepare,
                                        assert_hook=assert_hook,
                                        on_adopt=lambda _t: calls.append("adopt-" + tag))

            plugin_2 = _plugin(owner_2, "2", lambda: calls.append("assert-2"))
            plugin_3 = _plugin(owner_3, "3", lambda: calls.append("assert-3"))

            def _old_assert():
                calls.append("assert-old")

            core_reply.prepare_core_reply_event(
                event, _private_prepared("turn-bubbles"), owner=object(),
                authorize=old_authorize, assert_connection_current=_old_assert,
                astrbot_context=context)
            core_reply.activate_core_reply_delivery_guard(event)
            state = self.state(event)
            original = state["_original_send"]

            async def _bubble_send(message, *args, **kwargs):
                result = await original(message, *args, **kwargs)
                if message == "bubble-1":
                    star["metadata"] = NS(activated=True, star_cls=plugin_3)
                return result

            state["_original_send"] = _bubble_send
            star["metadata"] = NS(activated=True, star_cls=plugin_2)

            with _patched_core_delivery_pipeline(("bubble-1", "bubble-2")):
                await event.send("raw-two-bubbles")

            self.assertEqual(event.sent, ["bubble-1", "bubble-2"])
            self.assertEqual(calls[:2], ["adopt-2", "prepare-2:raw-two-bubbles"])
            self.assertIn("adopt-3", calls)
            self.assertIn("assert-3", calls)
            self.assertNotIn("assert-old", calls)
            old_authorize.assert_not_awaited()


class StreamingHandoverTests(_HandoverTestBase):
    async def test_streaming_hands_over_at_entry_and_again_mid_stream(self):
        with _missing_runtime_stubs():
            event = _FakeEvent()
            adopted: list = []
            seen: list = []
            reloaded = {"done": False}
            star = {"metadata": None}
            context = _registered_star(star)
            new_owner = object()
            new_assert = Mock()

            def _old_assert():
                if reloaded["done"]:
                    raise TaskError("host_not_running", "old owner terminated")

            star["metadata"] = NS(activated=True, star_cls=_adopting_plugin(
                context, new_owner, assert_hook=new_assert, on_adopt=adopted.append))
            core_reply.prepare_core_reply_event(
                event, _private_prepared("turn-stream"), owner=object(),
                authorize=AsyncMock(return_value=Outcome.success(True)),
                assert_connection_current=_old_assert, astrbot_context=context)
            core_reply.activate_core_reply_delivery_guard(event)
            state = self.state(event)

            async def _chunks():
                yield "chunk-1"
                reloaded["done"] = True
                yield "chunk-2"

            with patch("astrbot_host.core_reply_segmentation.uses_managed_core_stream",
                       side_effect=lambda _event: (seen.append(state["owner"]), False)[1]), \
                    patch("astrbot_host.core_reply_presentation.strip_internal_expression_stream",
                          side_effect=lambda value: value), \
                    patch("astrbot_host.core_reply_presentation.core_reply_presentation",
                          side_effect=lambda _ev: seen.append(state["owner"])):
                await event.send_streaming(_chunks())

            # Entry adopts before the stream helpers run, and the old instance's
            # dying assertion no longer aborts the later chunks.
            self.assertEqual(seen, [new_owner, new_owner])
            self.assertEqual(len(adopted), 1)
            self.assertIs(state["owner"], new_owner)
            self.assertEqual(new_assert.call_count, 3)  # entry plus one per chunk
            self.assertEqual(event.sent, ["chunk-1", "chunk-2"])


class AdoptionRefusalTests(_HandoverTestBase):
    async def test_adoption_refuses_unusable_plugins_and_recalled_turns(self):
        with _missing_runtime_stubs():
            event = _FakeEvent()
            old_owner, new_owner = object(), object()
            adopt_spy = Mock(return_value=True)
            star = {"metadata": None}
            context = _registered_star(star)
            core_reply.prepare_core_reply_event(
                event, _private_prepared("turn-guard"), owner=old_owner,
                authorize=AsyncMock(return_value=Outcome.success(True)), astrbot_context=context)
            core_reply.activate_core_reply_delivery_guard(event)
            state = self.state(event)

            def _star(activated=True, star_cls=None, terminated=False, owner=new_owner):
                star_cls = star_cls if star_cls is not None else NS(
                    staging=NS(_terminated=terminated),
                    _core_reply_owner_token=lambda: owner,
                    _adopt_core_reply_delivery=adopt_spy)
                return NS(activated=activated, star_cls=star_cls)

            cases = {
                "metadata_missing": None,
                "inactive": _star(activated=False),
                "no_star_cls": _star(star_cls=object()),
                "terminated": _star(terminated=True),
                "same_owner": _star(owner=old_owner),
            }
            for label, metadata in cases.items():
                star["metadata"] = metadata
                self.assertFalse(core_reply._adopt_reloaded_owner(event), label)
            adopt_spy.assert_not_called()

            # A recalled turn never changes owner and keeps its silence.
            star["metadata"] = _star()
            state["recall_aborted"] = True
            state["silent_suppressed"] = True
            self.assertFalse(core_reply._adopt_reloaded_owner(event))
            adopt_spy.assert_not_called()
            new_authorize = AsyncMock(return_value=Outcome.success(True))
            self.assertTrue(core_reply.adopt_core_reply_event(
                event, owner=new_owner, prepared=state["prepared"], authorize=new_authorize))
            self.assertTrue(state["recall_aborted"])
            self.assertTrue(state["silent_suppressed"])
            self.assertIsNone(await event.send("撤回后绝对不能发出"))
            self.assertEqual(event.sent, [])
            new_authorize.assert_not_awaited()


class ForeignTaskErrorTests(_HandoverTestBase):
    async def test_foreign_task_error_helpers(self):
        foreign = _foreign_task_error("host_account_offline")
        self.assertFalse(isinstance(foreign, TaskError))
        self.assertTrue(core_reply.is_task_error(foreign))
        self.assertEqual(core_reply.task_error_code(foreign), "host_account_offline")
        self.assertEqual(core_reply.task_error_code(TaskError("host_not_running", "stopped")),
                         "host_not_running")
        self.assertFalse(core_reply.is_task_error(ValueError("not a task error")))
        self.assertIsNone(core_reply.task_error_code(ValueError("not a task error")))
        wrong_module = type("TaskError", (Exception,), {"__module__": "somewhere.else"})("x")
        wrong_module.code = "host_account_offline"
        self.assertFalse(core_reply.is_task_error(wrong_module))
        bare = type("TaskError", (Exception,), {"__module__": "companion_v2.execution.models"})("bare")
        self.assertFalse(core_reply.is_task_error(bare))
        self.assertTrue(core_reply._is_silent_send_denial(_foreign_task_error("message_withdrawn")))
        self.assertFalse(core_reply._is_silent_send_denial(_foreign_task_error("host_connection_changed")))


class WatcherContractTests(_HandoverTestBase):
    """``watch_core_reply_connection``: quiet watcher on TaskError, loud on real faults."""

    async def _run_watcher(self, waiter_factory, message_id):
        """Prepare a watched turn on a sleeping task and return (task, state, unhandled)."""
        loop = asyncio.get_running_loop()
        unhandled: list = []
        previous_handler = loop.get_exception_handler()
        loop.set_exception_handler(lambda _loop, context: unhandled.append(context))
        self.addCleanup(loop.set_exception_handler, previous_handler)
        trigger, ready = asyncio.Event(), asyncio.Event()

        async def _turn():
            async def _waiter():
                await trigger.wait()
                raise waiter_factory()

            event = _FakeEvent(message_id=message_id)
            core_reply.prepare_core_reply_event(
                event, _private_prepared("turn-" + message_id), owner=object(),
                authorize=AsyncMock(return_value=Outcome.success(True)),
                wait_connection_changed=_waiter)
            ready.set()
            await asyncio.sleep(30)

        task = asyncio.create_task(_turn())
        await asyncio.wait_for(ready.wait(), timeout=1.0)
        return task, trigger, unhandled

    async def test_task_error_ends_watcher_quietly_and_cancels_the_turn_once(self):
        with _missing_runtime_stubs():
            for label, maker in (("local", lambda: TaskError("host_connection_changed", "dropped")),
                                 ("foreign", lambda: _foreign_task_error("host_connection_changed"))):
                task, trigger, unhandled = await self._run_watcher(maker, "msg-watch-" + label)
                try:
                    trigger.set()
                    # The recognised TaskError is not a bug: the watcher ends without
                    # raising, the turn is cancelled exactly once, and nothing is
                    # reported to the loop's exception handler.
                    with self.assertRaises(asyncio.CancelledError):
                        await asyncio.wait_for(task, timeout=1.0)
                    await asyncio.sleep(0)
                    gc.collect()
                    await asyncio.sleep(0)
                    self.assertEqual(unhandled, [], label)
                finally:
                    task.cancel()
                    await asyncio.gather(task, return_exceptions=True)

    async def test_non_task_error_is_never_laundered_into_a_turn_cancellation(self):
        with _missing_runtime_stubs():
            task, trigger, unhandled = await self._run_watcher(
                lambda: RuntimeError("socket glue broke"), "msg-watch-fault")
            try:
                trigger.set()
                await asyncio.sleep(0.05)
                # Only a recognised TaskError may end the watcher; a real fault is
                # re-raised instead of being laundered into a turn cancellation.
                self.assertFalse(task.done())
                self.assertFalse(task.cancelled())
            finally:
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
            gc.collect()
            await asyncio.sleep(0)
            # The watcher's own done-callback cancels the failed worker, so the
            # fault never reaches the loop handler -- and never the turn either.
            self.assertEqual(unhandled, [])


class MainDeliveryCallbackTests(_HandoverTestBase):
    async def test_callbacks_without_session_are_safe_and_recoverable(self):
        with _loaded_main_entry() as entry:
            plugin = _make_plugin_instance(entry, session=None)
            event = _FakeEvent()
            lease = NativeConnectionLease(("onebot", "100"), 1, object(), object(), object())
            callbacks = plugin._core_reply_delivery_callbacks(
                event, _private_prepared("turn-none", lease, channel="group"), target=None)

            with self.assertRaises(TaskError) as raised:
                callbacks["assert_connection_current"]()
            self.assertEqual(raised.exception.code, "host_not_running")
            # No session at construction: no watcher is installed, so nothing parks
            # on an uncompleted future or cancels this turn immediately.
            self.assertIsNone(callbacks["wait_connection_changed"])
            with self.assertRaises(RuntimeError):
                callbacks["media_submit"](lambda: "noop")

            tracking_state = {"submit": callbacks["media_submit"], "_record_queue": deque(),
                              "_record_lock": Lock(), "_record_draining": False}
            executed: list = []
            tracking_dispatch(tracking_state, lambda: executed.append("should-not-run"))
            self.assertFalse(tracking_state["_record_draining"])
            self.assertEqual(list(tracking_state["_record_queue"]), [])
            self.assertEqual(executed, [])

            plugin.staging.session = NS(application=NS(),
                                        core_reply_observations=NS(submit=lambda fn: fn()))
            tracking_dispatch(tracking_state, lambda: executed.append("ran-after-recovery"))
            self.assertFalse(tracking_state["_record_draining"])
            self.assertEqual(executed, ["ran-after-recovery"])

    async def test_callbacks_follow_a_recreated_session(self):
        with _loaded_main_entry() as entry:
            calls = {"1": [], "2": []}

            def _session(tag):
                return NS(
                    application=NS(tag=tag),
                    assert_connection_current=lambda _p: calls[tag[-1]].append("assert"),
                    wait_connection_changed=AsyncMock(),
                    core_reply_observations=NS(
                        output=lambda _p, text, state: calls[tag[-1]].append(f"output:{text}:{state}"),
                        submit=lambda work: (calls[tag[-1]].append("submit"), work())[1]))

            plugin = _make_plugin_instance(entry, session=_session("app-1"))
            event = _FakeEvent()
            lease = NativeConnectionLease(("onebot", "100"), 1, object(), object(), object())
            prepared = _private_prepared("turn-recreate", lease)
            callbacks = plugin._core_reply_delivery_callbacks(event, prepared, target=None)

            plugin.staging.session = _session("app-2")
            callbacks["assert_connection_current"]()
            callbacks["on_sent"](prepared, "hello")
            self.assertEqual(callbacks["media_submit"](lambda: "submitted-ok"), "submitted-ok")

            presence: list = []
            with patch.object(entry, "observe_core_reply_delivery", lambda *_a, **_k: None), \
                    patch.object(entry, "observe_native_reply_presence",
                                 lambda app, _p, stage: presence.append((app, stage))):
                callbacks["on_delivery"]("started")
                callbacks["on_delivery"]("returned")

            self.assertEqual(calls["1"], [])
            self.assertEqual(calls["2"], ["assert", "output:hello:send_returned", "submit"])
            self.assertEqual([(getattr(app, "tag", None), stage) for app, stage in presence],
                             [("app-2", "delivering"), ("app-2", "returned")])

    async def test_same_instance_session_rebuild_refreshes_application_and_watcher(self):
        with _loaded_main_entry() as entry:
            host = self.onebot_host(entry, generation=2)
            self.assertEqual(host.lease.generation, 2)
            event, _prepared = self.prepare_turn("turn-rebuild", host.lease, host.plugin)
            state = self.state(event)
            old_token, old_application = state["owner"], state["application"]

            # Same instance, brand new session object: the owner token follows it.
            gate = asyncio.Event()

            async def _wait_changed(_prepared):
                await gate.wait()

            rebuilt = _make_multi_host_session(
                NativeAccountConnections(host.context, host.accounts), running=True)
            rebuilt.application.tag = "app-rebuilt"
            rebuilt.wait_connection_changed = _wait_changed
            host.plugin.staging.session = rebuilt
            self.assertIsNot(host.plugin._core_reply_owner_token(), old_token)

            async def _turn():
                core_reply.assert_core_reply_connection(event)
                await asyncio.sleep(30)

            turn = asyncio.create_task(_turn())
            await asyncio.sleep(0.05)
            self.assertIs(state["owner"], host.plugin._core_reply_owner_token())
            self.assertIsNot(state["application"], old_application)
            self.assertIs(state["application"], rebuilt.application)
            rebound = state["prepared"]["connection_lease"]
            self.assertEqual(rebound.generation, 1)
            self.assertIs(rebound.transport, host.lease.transport)
            watcher = state.get("_connection_waiter")
            self.assertIsNotNone(watcher)
            self.assertFalse(watcher.done())

            gate.set()
            with self.assertRaises(asyncio.CancelledError):
                await asyncio.wait_for(turn, timeout=1.0)
            await asyncio.sleep(0.05)
            self.assertIsNone(state.get("_connection_waiter"))


class EndToEndHandoverTests(_HandoverTestBase):
    async def test_handover_delivers_when_the_connection_is_unchanged(self):
        with _loaded_main_entry() as entry:
            host = self.onebot_host(entry, generation=2)
            event, _prepared = self.prepare_turn("turn-e2e-ok", host.lease, host.plugin)
            new = self.reload(host, entry)
            self.assertEqual(new.connections.generation(host.accounts[0]), 1)
            with _patched_core_delivery_pipeline():
                await event.send("热重载后续发成功")

            self.assertEqual(event.sent, ["热重载后续发成功"])
            state = self.state(event)
            self.assertIs(state["owner"], new.plugin._core_reply_owner_token())
            self.assertEqual(state["prepared"]["connection_lease"].generation, 1)
            self.assertIs(state["prepared"]["connection_lease"].transport, host.lease.transport)

    async def test_handover_fails_closed_on_a_replaced_transport_and_hints_in_chinese(self):
        with _loaded_main_entry() as entry:
            host = self.onebot_host(entry)
            event, _prepared = self.prepare_turn("turn-e2e-changed", host.lease, host.plugin)
            self.replace_transport(host)
            new = self.reload(host, entry)

            warnings: list[str] = []
            real_warning = entry.logger.warning

            def _record_warning(message, *args, **kwargs):
                warnings.append(str(message) % args if args else str(message))
                return real_warning(message, *args, **kwargs)

            with patch.object(entry.logger, "warning", side_effect=_record_warning):
                with self.assertRaises(TaskError) as raised:
                    with _patched_core_delivery_pipeline():
                        await event.send("transport 变更后严禁发出")

            self.assertEqual(raised.exception.code, "host_connection_changed")
            self.assertEqual(event.sent, [])
            state = self.state(event)
            self.assertIs(state["owner"], new.plugin._core_reply_owner_token())
            self.assertIs(state["prepared"]["connection_lease"], host.lease)
            self.assertIsNone(state["wait_connection_changed"])
            self.assertTrue(
                any("热重载前后已被替换" in line or "host_connection_changed" in line
                    for line in warnings),
                warnings,
            )

    async def test_handover_fails_closed_without_a_usable_replacement_host(self):
        with _loaded_main_entry() as entry:
            host = self.onebot_host(entry)
            event, _prepared = self.prepare_turn("turn-no-active", host.lease, host.plugin)
            self.reload(host, entry)
            host.star["metadata"] = None
            with _patched_core_delivery_pipeline():
                with self.assertRaises(TaskError) as raised:
                    await event.send("无新活跃插件时严禁发出")
            self.assertEqual(raised.exception.code, "host_not_running")
            self.assertEqual(event.sent, [])

            stopped = self.onebot_host(entry)
            event2, _p2 = self.prepare_turn("turn-host-stopped", stopped.lease, stopped.plugin)
            self.reload(stopped, entry, running=False)
            with _patched_core_delivery_pipeline():
                with self.assertRaises(TaskError) as raised2:
                    await event2.send("新宿主停机时严禁发出")
            self.assertEqual(raised2.exception.code, "host_not_running")
            self.assertEqual(event2.sent, [])


class ReplacementWindowTests(_HandoverTestBase):
    def _half_state(self, kind):
        if kind == "session_none":
            return None
        if kind == "no_application":
            return NS(application=None)

        def _stopped():
            raise TaskError("host_not_running", "the shared host is not running")

        return NS(application=NS(require_running=_stopped, presence=None, runtime=None, tools=None))

    async def test_half_started_replacement_defers_adoption_until_ready(self):
        with _loaded_main_entry() as entry:
            for with_lease in (True, False):
                for kind in ("session_none", "no_application", "stopped_application"):
                    suffix = "-".join((kind, "lease" if with_lease else "nolease"))
                    host = self.onebot_host(entry, generation=2)
                    if not with_lease:
                        host.lease = None
                    event, _prepared = self.prepare_turn("turn-half-" + suffix, host.lease,
                                                         host.plugin)
                    state = self.state(event)
                    host.plugin.staging._terminated = True
                    host.plugin.staging.session = None
                    plugin = _make_plugin_instance(entry, session=self._half_state(kind),
                                                   context=host.context)
                    host.star["metadata"] = NS(activated=True, star_cls=plugin)
                    old_token = state["owner"]

                    self.assertFalse(plugin._adopt_core_reply_delivery(event), suffix)
                    self.assertIs(state["owner"], old_token)
                    if with_lease:
                        self.assertIs(state["prepared"]["connection_lease"], host.lease)

                    plugin.staging.session = _make_multi_host_session(
                        NativeAccountConnections(host.context, host.accounts), running=True)
                    self.assertTrue(plugin._adopt_core_reply_delivery(event), suffix)
                    self.assertIs(state["owner"], plugin._core_reply_owner_token())
                    if with_lease:
                        self.assertIs(state["prepared"]["connection_lease"].transport,
                                      host.lease.transport)
                    text = "半启动恢复-" + suffix
                    with _patched_core_delivery_pipeline():
                        await event.send(text)
                    self.assertEqual(event.sent, [text])

    async def test_transient_rebind_failures_keep_owner_until_recovery(self):
        with _loaded_main_entry() as entry:
            for case in ("account_offline", "host_not_running"):
                host = self.onebot_host(entry, generation=2)
                event, _prepared = self.prepare_turn("turn-transient-" + case, host.lease,
                                                     host.plugin)
                state = self.state(event)
                old_token = state["owner"]
                host.plugin.staging._terminated = True
                host.plugin.staging.session = None

                session = _make_multi_host_session(
                    NativeAccountConnections(host.context, host.accounts),
                    running=(case != "host_not_running"))
                if case == "account_offline":
                    host.platforms["onebot"].client._wsr_api_clients.pop("100")
                plugin = _make_plugin_instance(entry, session=session, context=host.context)
                host.star["metadata"] = NS(activated=True, star_cls=plugin)

                self.assertFalse(plugin._adopt_core_reply_delivery(event), case)
                self.assertIs(state["owner"], old_token)
                self.assertIs(state["prepared"]["connection_lease"], host.lease)

                if case == "account_offline":
                    host.platforms["onebot"].client._wsr_api_clients["100"] = host.lease.transport
                else:
                    session.application = NS(require_running=lambda: None, presence=None,
                                             runtime=None, tools=None)
                self.assertTrue(plugin._adopt_core_reply_delivery(event), case)
                self.assertIs(state["owner"], plugin._core_reply_owner_token())
                rebound = state["prepared"]["connection_lease"]
                self.assertIsNot(rebound, host.lease)
                self.assertIs(rebound.transport, host.lease.transport)
                text = "恢复后续发-" + case
                with _patched_core_delivery_pipeline():
                    await event.send(text)
                self.assertEqual(event.sent, [text])

    async def test_irreversible_replacement_denies_and_stops_the_old_watcher(self):
        with _loaded_main_entry() as entry:
            host = self.onebot_host(entry, generation=2)
            event, _prepared = self.prepare_turn("turn-transport-replaced", host.lease, host.plugin)
            state = self.state(event)
            old_watcher = state["_connection_waiter"]
            self.assertIsNotNone(old_watcher)
            self.assertFalse(old_watcher.done())

            self.replace_transport(host)
            new = self.reload(host, entry)
            self.assertTrue(new.plugin._adopt_core_reply_delivery(event))
            self.assertIs(state["owner"], new.plugin._core_reply_owner_token())
            self.assertIsNone(state["wait_connection_changed"])
            self.assertIsNone(state.get("_connection_waiter"))
            await asyncio.sleep(0)
            self.assertTrue(old_watcher.cancelled())

            denied: list = []
            original_denied = state["on_denied"]

            def _denied_spy(current, error):
                denied.append(getattr(error, "code", type(error).__name__))
                return original_denied(current, error)

            state["on_denied"] = _denied_spy
            with self.assertRaises(TaskError) as raised:
                with _patched_core_delivery_pipeline():
                    await event.send("连接已替换时严禁发出")
            self.assertEqual(raised.exception.code, "host_connection_changed")
            self.assertEqual(denied, ["host_connection_changed"])
            self.assertEqual(event.sent, [])

    async def test_same_owner_second_adoption_keeps_the_denial_fenced(self):
        """``on_llm_request`` already denied: ``on_decorating_result`` must not re-arm."""
        with _loaded_main_entry() as entry:
            host = self.onebot_host(entry, generation=2)
            event, _prepared = self.prepare_turn("turn-owner-twice", host.lease, host.plugin)
            state = self.state(event)
            self.replace_transport(host)
            new = self.reload(host, entry)

            self.assertTrue(new.plugin._adopt_core_reply_delivery(event))
            self.assertEqual(core_reply.task_error_code(state["_rebind_denied_error"]),
                             "host_connection_changed")
            self.assertIsNone(state["wait_connection_changed"])

            # Same owner adopts again, as ``on_decorating_result`` does; the denial
            # must survive instead of being washed away by a fresh watcher.
            self.assertTrue(new.plugin._adopt_core_reply_delivery(event))
            self.assertIs(state["owner"], new.plugin._core_reply_owner_token())
            self.assertIsNone(state["wait_connection_changed"])
            self.assertIsNone(state.get("_connection_waiter"))
            await asyncio.sleep(0)
            self.assertIsNone(state.get("_connection_waiter"))
            with self.assertRaises(TaskError) as raised:
                state["assert_connection_current"]()
            self.assertEqual(raised.exception.code, "host_connection_changed")

            with self.assertRaises(TaskError) as denied:
                with _patched_core_delivery_pipeline():
                    await event.send("二次接管不得洗白护栏")
            self.assertEqual(denied.exception.code, "host_connection_changed")
            self.assertEqual(event.sent, [])

    async def test_group_tracking_is_not_reopened_after_an_irreversible_denial(self):
        with _loaded_main_entry() as entry:
            admission = NS(mark_core_reply_logged=Mock(return_value=True),
                           mark_core_reply=Mock(return_value=True),
                           record_core_reply=Mock(), note_live_core_turn=Mock())
            host = self.onebot_host(entry)
            host.session.application.tools = NS(group_participation=NS(admission=admission))
            event, prepared = self.prepare_turn(
                "turn-group-denied", host.lease, host.plugin, channel="group",
                extra={"context": _group_task_context()})
            prepare_core_reply_tracking(event, prepared, admission=admission, now=lambda: NOW,
                                        reason="question", submit=lambda work: work())
            tracking = event.get_extra(CORE_REPLY_TRACKING_EXTRA)
            self.assertFalse(tracking["inflight"])
            admission.mark_core_reply.reset_mock()

            self.replace_transport(host)
            new = self.reload(host, entry)
            new.session.application.tools = NS(group_participation=NS(admission=admission))
            self.assertTrue(new.plugin._adopt_core_reply_delivery(event))
            # An irreversible denial must not promise an in-flight group reply.
            self.assertFalse(tracking["inflight"])
            stages = [call.kwargs.get("stage") for call in admission.mark_core_reply.call_args_list]
            self.assertNotIn("inflight", stages)

    async def test_main_adoption_treats_foreign_offline_and_connection_changed(self):
        with _loaded_main_entry() as entry:
            host = self.onebot_host(entry)
            for code, expect_adopted in (("host_account_offline", False),
                                         ("host_connection_changed", True)):
                event = _FakeEvent(message_id="msg-foreign-" + code)
                prepared = _private_prepared("turn-foreign-" + code, host.lease)
                core_reply.prepare_core_reply_event(
                    event, prepared, owner=object(),
                    authorize=AsyncMock(return_value=Outcome.success(True)),
                    assert_connection_current=Mock(), wait_connection_changed=AsyncMock())
                core_reply.activate_core_reply_delivery_guard(event)
                state = self.state(event)

                def _rebind(_prepared, _code=code):
                    raise _foreign_task_error(_code)

                session = NS(
                    application=NS(require_running=lambda: None, presence=None, runtime=None,
                                   tools=None),
                    rebind_connection_lease=_rebind,
                    assert_connection_current=lambda _p: None,
                    wait_connection_changed=AsyncMock(),
                    voice=None, voice_delivery=None,
                    core_reply_observations=NS(output=lambda *_a, **_k: None,
                                               submit=lambda work: work()))
                plugin = _make_plugin_instance(entry, session=session, context=host.context)
                # Keep auto-handover pointed at this very instance, so the send below
                # exercises the denial recorded by the direct adoption.
                host.star["metadata"] = NS(activated=True, star_cls=plugin)
                self.assertIs(plugin._adopt_core_reply_delivery(event), expect_adopted)
                if not expect_adopted:
                    self.assertIsNot(state["owner"], plugin._core_reply_owner_token())
                    self.assertIs(state["prepared"]["connection_lease"], host.lease)
                    continue
                self.assertIs(state["owner"], plugin._core_reply_owner_token())
                self.assertIsNone(state["wait_connection_changed"])
                with self.assertRaises(Exception) as raised:
                    with _patched_core_delivery_pipeline():
                        await event.send("跨重载连接已替换严禁发出")
                self.assertFalse(isinstance(raised.exception, TaskError))
                self.assertEqual(getattr(raised.exception, "code", None), "host_connection_changed")
                self.assertEqual(event.sent, [])


class TrackedSessionAndToolHookTests(_HandoverTestBase):
    async def test_group_tracking_submits_through_the_live_session(self):
        with _loaded_main_entry() as entry:
            admission = NS(mark_core_reply_logged=lambda *_a, **_k: True,
                           mark_core_reply=lambda *_a, **_k: True,
                           record_core_reply=lambda *_a, **_k: None)
            calls = {"1": [], "2": []}
            static_calls: list = []

            def _session(tag):
                return NS(
                    application=NS(require_running=lambda: None, presence=None, runtime=None,
                                   tools=NS(group_participation=NS(admission=admission))),
                    assert_connection_current=lambda _p: None,
                    wait_connection_changed=AsyncMock(), voice=None, voice_delivery=None,
                    core_reply_observations=NS(
                        output=lambda *_a, **_k: None,
                        submit=lambda work: (calls[tag].append("submit"), work())[1]))

            def _static_submit(work):
                static_calls.append("submit")
                return work()

            prepared = _private_prepared("turn-group-track", channel="group")
            prepared["context"] = _group_task_context()
            event = _FakeEvent(message_id="msg-group-track")
            core_reply.prepare_core_reply_event(
                event, prepared, owner=object(),
                authorize=AsyncMock(return_value=Outcome.success(True)))
            prepare_core_reply_tracking(event, prepared, admission=admission, now=lambda: NOW,
                                        reason="question", submit=_static_submit)

            plugin = _make_plugin_instance(entry, session=_session("1"), context=NS())
            self.assertTrue(plugin._adopt_core_reply_delivery(event))
            tracking = event.get_extra(CORE_REPLY_TRACKING_EXTRA)
            self.assertIsNot(tracking["submit"], _static_submit)
            self.assertEqual(calls["1"], ["submit"])
            static_after_prepare = list(static_calls)

            plugin.staging.session = _session("2")
            tracking_dispatch(tracking, lambda: calls["2"].append("work"))
            self.assertEqual(calls["1"], ["submit"])
            self.assertEqual(calls["2"], ["submit", "work"])
            self.assertEqual(static_calls, static_after_prepare)

    async def test_tool_end_hook_is_not_wrapped_and_media_observation_is_best_effort(self):
        with _loaded_main_entry() as entry:
            plugin = _make_plugin_instance(entry, session=None, context=NS())
            tool = NS(name="agnes_generate_image")
            event = _FakeEvent()
            external_images = importlib.import_module(
                entry.__package__ + ".astrbot_host.core_reply_external_images")

            # observe_external_tool_end only mutates in-memory tool windows, so the
            # hook calls it directly and a real fault is no longer swallowed.
            with patch.object(external_images, "observe_external_tool_end",
                              Mock(side_effect=RuntimeError("hook failure"))):
                with self.assertRaises(RuntimeError):
                    await plugin.observe_companion_core_tool_done(event, tool, {}, NS())

            # External media recording does submit work, so its only call site in
            # the native send tool keeps the explicit best-effort guard.
            native_send = importlib.import_module("astrbot_host.core_reply_native_send")
            self.assertRegex(
                inspect.getsource(native_send),
                r"try:\s*\n\s*from \.core_reply_external_images import "
                r"observe_external_media_send_returned\s*\n"
                r"\s*observe_external_media_send_returned\(")
            self.assertFalse(external_images.observe_external_media_send_returned(
                event, NS(chain=()), submit=Mock(side_effect=RuntimeError("session gone"))))


if __name__ == "__main__":
    unittest.main()
