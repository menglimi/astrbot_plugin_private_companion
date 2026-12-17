"""Exercise dashboard review and live CEP private-window permissions."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch

from . import astrbot_data_root  # noqa: F401
from .test_cep_v1_and_game_compat_and_v2_security import NOW, _make_api, _make_private_context
from astrbot_host.extension_access import WindowGrants
from astrbot_host.integration_api import IntegrationWebAPI
from astrbot_host.integration_registry import UnifiedCompanionExtensionAPI
from astrbot_host.multi_settings import PrivateTarget
from companion_v2.execution.models import TaskContext
from companion_v2.storage.runtime import StorageRuntime

PLUGIN = "astrbot_plugin_map_companion"
CAPS = ("album.write", "room_state.sync", "external_state.write", "external_state.read",
        "memory.sync", "role_context.read", "role_activities.read", "proactive.signal", "artifacts.read",
        "image.generate", "scene_chat.reply", "scene_chat.deliver", "role_identity.read")
AUTH = ("user_id", "role_id", "window_id", "account_id", "authorization_version")


class WindowPermissionsTests(IsolatedAsyncioTestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.runtime = StorageRuntime.open(data_root=Path(folder.name), installation_id="inst-sec")
        self.addCleanup(self.runtime.close)
        self.targets = {key: PrivateTarget(key, "qq-main", key, "bot-1", "same-user")
                        for key in ("first", "second")}
        self.contexts = {key: _make_private_context(target.participant_id, account_id=key, key_suffix=key)
                         for key, target in self.targets.items()}
        self.contexts = {key: TaskContext(item.actor, item.role_binding, item.audience)
                         for key, item in self.contexts.items()}
        self.application = NS(runtime=self.runtime, tasks=NS(now=lambda: NOW))
        self.application.private_account_link_active_binding = self.active_binding
        self.controller, host, self.api = _make_api(
            session=NS(application=self.application),
            settings=NS(all_targets=tuple(self.targets.values()), personas=(
                NS(role_id="role-alpha", bot_id="bot-1", persona_id="persona-a"),)),
        )
        self.controller._control_lock = asyncio.Lock()
        self.controller.authority = NS(target=self.targets.__getitem__, context=lambda key, _: self.contexts[key])
        self.plugin = object()
        self.meta = NS(name=PLUGIN, activated=True, star_cls=self.plugin)
        host.get_registered_star = lambda name: self.meta if name == PLUGIN else None
        self.selection = dict(target_id="first", role_id="role-alpha", bot_id="bot-1")
        self.grants = WindowGrants(self.api)
        self.auth = {"extension_id": PLUGIN}
        self.assertEqual(self.api.record_external_album_image({}, **self.auth)["reason"], "unregistered_extension")
        self.register()
        self.addCleanup(self.api.close_extensions)

    def active_binding(self, member):
        target_id = member["account_id"]
        ctx = self.contexts[target_id]
        return {"ok": True, "target_id": target_id, "scope_key": ctx.scope.key,
                "role_id": ctx.role_binding.role.subject_id, "owner_bot_id": target_id,
                "role_binding_revision": ctx.role_binding.revision,
                "session_id": f"qq-main:FriendMessage:{ctx.scope.session_id}"}

    def register(self):
        token = self.api.register_extension(PLUGIN, plugin_id=PLUGIN, plugin=self.plugin, capabilities=CAPS)
        self.auth["extension_token"] = token

    def command(self, *capabilities):
        snapshot = self.grants.dashboard(self.selection)
        return dict(selection=self.selection, extension_id=PLUGIN, capabilities=list(capabilities),
                    context_key=snapshot["context_key"], edit_token=snapshot["extensions"][0]["edit_token"])

    def grant(self, *capabilities):
        self.grants.update(**self.command(*capabilities))
        target = self.api.get_extension_target(account_id=self.selection["target_id"], **self.auth)
        self.assertTrue(target["ok"], target)
        return {**self.auth, **{key: target[key] for key in AUTH}}

    async def test_single_window_requires_review_and_respects_revocation_and_hot_events(self):
        from astrbot_host.extension_access import (
            DEFAULT_SYNC_CAPABILITIES,
            EXTENSION_PERMISSIONS_CHANGED_TOPIC,
            WINDOW_CAPABILITIES,
        )
        from astrbot_host.extension_bus import STANDARD_EVENT_TOPICS

        self.assertIn(EXTENSION_PERMISSIONS_CHANGED_TOPIC, STANDARD_EVENT_TOPICS)
        expected_five = sorted(DEFAULT_SYNC_CAPABILITIES | {"device_context.read"})
        self.assertEqual(expected_five, [
            "device_context.read",
            "external_state.write",
            "role_context.read",
            "role_identity.read",
            "room_state.sync",
        ])

        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        runtime = StorageRuntime.open(data_root=Path(folder.name), installation_id="inst-sec")
        self.addCleanup(runtime.close)
        solo_target = PrivateTarget("solo", "qq-main", "solo", "bot-1", "solo-user")
        wildcard_target = PrivateTarget("wild", "qq-main", "solo", "bot-1", "*")
        group_target = NS(target_id="grp-1", platform_id="qq-main", account_id="solo", bot_id="bot-1", group_id="g-99")
        solo_ctx = _make_private_context("solo-user", account_id="solo", key_suffix="solo")
        solo_ctx = TaskContext(solo_ctx.actor, solo_ctx.role_binding, solo_ctx.audience)
        app = NS(runtime=runtime, tasks=NS(now=lambda: NOW))
        app.private_account_link_active_binding = lambda member: {
            "ok": True,
            "target_id": "solo",
            "scope_key": solo_ctx.scope.key,
            "role_id": solo_ctx.role_binding.role.subject_id,
            "owner_bot_id": "solo",
            "role_binding_revision": solo_ctx.role_binding.revision,
            "session_id": f"qq-main:FriendMessage:{solo_ctx.scope.session_id}",
        }
        controller, host, api = _make_api(
            session=NS(application=app),
            settings=NS(
                primary_targets=(solo_target, wildcard_target),
                all_targets=(solo_target, wildcard_target, group_target),
                personas=(NS(role_id="role-alpha", bot_id="bot-1", persona_id="persona-a"),),
            ),
        )
        controller._control_lock = asyncio.Lock()
        controller.authority = NS(
            target=lambda key: solo_target if key == "solo" else (_ for _ in ()).throw(KeyError(key)),
            context=lambda key, _: solo_ctx if key == "solo" else (_ for _ in ()).throw(KeyError(key)),
        )
        plugin = object()
        other_plugin = object()
        meta = {
            PLUGIN: NS(name=PLUGIN, activated=True, star_cls=plugin),
            "third_party_ext": NS(name="third_party_ext", activated=True, star_cls=other_plugin),
        }
        host.get_registered_star = meta.get
        self.addCleanup(api.close_extensions)

        events = []
        async def on_perm_changed(payload):
            events.append(payload)

        api.subscribe_event(EXTENSION_PERMISSIONS_CHANGED_TOPIC, on_perm_changed, subscriber_id=PLUGIN)

        # Untrusted extension on a single-window host MUST NOT auto-grant.
        other_tok = api.register_extension(
            "third_party_ext", plugin_id="third_party_ext", plugin=other_plugin, capabilities=WINDOW_CAPABILITIES,
        )
        self.assertEqual(
            api.get_extension_target(extension_id="third_party_ext", extension_token=other_tok)["reason"],
            "account_not_authorized",
        )

        token = api.register_extension(PLUGIN, plugin_id=PLUGIN, plugin=plugin, capabilities=WINDOW_CAPABILITIES)
        await asyncio.sleep(0.03)
        auth = {"extension_id": PLUGIN, "extension_token": token}
        selection = {"target_id": "solo", "role_id": "role-alpha", "bot_id": "bot-1"}
        grants = WindowGrants(api)
        self.assertEqual(api.get_extension_target(**auth)["reason"], "account_not_authorized")
        dash = grants.dashboard(selection)
        map_view = next(item for item in dash["extensions"] if item["extension_id"] == PLUGIN)
        self.assertEqual(map_view["granted"], [])
        self.assertEqual(map_view["recommended"], sorted(DEFAULT_SYNC_CAPABILITIES))
        self.assertNotIn("device_context.read", map_view["recommended"])
        self.assertEqual(dash["pending_count"], 2)
        self.assertFalse(grants._rows())
        self.assertFalse(events)
        dash = grants.update(
            selection, extension_id=PLUGIN, capabilities=expected_five,
            context_key=dash["context_key"], edit_token=map_view["edit_token"],
        )
        await asyncio.sleep(0.03)
        target = api.get_extension_target(**auth)
        self.assertTrue(target["ok"], target)
        self.assertEqual(target["capabilities"], expected_five)
        for sensitive in ("scene_chat.deliver", "image.generate", "artifacts.read"):
            self.assertNotIn(sensitive, target["capabilities"])
        self.assertTrue(events and events[-1] == {"extension_id": PLUGIN})

        map_view = next(item for item in dash["extensions"] if item["extension_id"] == PLUGIN)
        other_view = next(item for item in dash["extensions"] if item["extension_id"] == "third_party_ext")
        self.assertFalse(map_view["needs_review"])
        self.assertEqual(map_view["granted"], expected_five)
        self.assertTrue(other_view["needs_review"])
        self.assertEqual(dash["pending_count"], 1)

        # Write external state; revoking an unrelated cap (device_context.read) keeps external_state intact
        # and fires a clean non-sensitive extension.permissions_changed event.
        full_auth = {**auth, **{k: target[k] for k in AUTH}}
        st = api.put_external_state("map", "location", {"summary": "vienna", "busy_hint": "hard", "revision": 1}, **full_auth)
        self.assertTrue(st["ok"], st)
        self.assertTrue(api.extension_bus.is_external_busy(user_id=full_auth["user_id"], window_id=full_auth["window_id"]))

        before_events = len(events)
        four_caps = [cap for cap in expected_five if cap != "device_context.read"]
        grants.update(
            selection,
            extension_id=PLUGIN,
            capabilities=four_caps,
            context_key=dash["context_key"],
            edit_token=map_view["edit_token"],
        )
        await asyncio.sleep(0.03)
        self.assertEqual(len(events), before_events + 1)
        self.assertEqual(events[-1], {"extension_id": PLUGIN})
        self.assertTrue(
            api.extension_bus.is_external_busy(user_id=full_auth["user_id"], window_id=full_auth["window_id"]),
            "changing an unrelated capability must not wipe live external state",
        )

        # Reconnect + fresh API restart MUST NOT re-enable the revoked device_context.read capability.
        api.unregister_extension(PLUGIN, extension_token=token)
        api.close_extensions()
        api2 = UnifiedCompanionExtensionAPI(controller, claim=True)
        self.addCleanup(api2.close_extensions)
        token2 = api2.register_extension(PLUGIN, plugin_id=PLUGIN, plugin=plugin, capabilities=WINDOW_CAPABILITIES)
        reconnected = api2.get_extension_target(extension_id=PLUGIN, extension_token=token2)
        self.assertTrue(reconnected["ok"], reconnected)
        self.assertEqual(reconnected["capabilities"], four_caps)
        self.assertNotIn("device_context.read", reconnected["capabilities"])

        # HTTP POST route also emits extension.permissions_changed promptly and clears external_state on full revoke.
        events2 = []
        async def on_perm_changed2(payload):
            events2.append(payload)

        api2.subscribe_event(EXTENSION_PERMISSIONS_CHANGED_TOPIC, on_perm_changed2, subscriber_id=PLUGIN)
        dash2 = WindowGrants(api2).dashboard(selection)
        map_view2 = next(item for item in dash2["extensions"] if item["extension_id"] == PLUGIN)

        view = IntegrationWebAPI(controller)
        req = NS(
            username="admin",
            method="POST",
            query={},
            body=lambda: asyncio.sleep(0, result=json.dumps({
                **selection,
                "context_key": dash2["context_key"],
                "edit_token": map_view2["edit_token"],
                "extension_id": PLUGIN,
                "capabilities": [],
            }).encode()),
        )
        with patch("astrbot_host.integration_api.request", req):
            with patch("astrbot_host.integration_api.authorize_dashboard_request"):
                resp = await view.permissions()
        self.assertEqual(resp["status"], "ok", resp)
        await asyncio.sleep(0.03)
        self.assertEqual(events2, [{"extension_id": PLUGIN}])
        self.assertNotIn(token2, json.dumps(events2))
        self.assertFalse(api2.extension_bus.is_external_busy(user_id=full_auth["user_id"], window_id=full_auth["window_id"]))

        # Full revocation MUST stay revoked after unregister + host restart.
        api2.close_extensions()
        api3 = UnifiedCompanionExtensionAPI(controller, claim=True)
        self.addCleanup(api3.close_extensions)
        token3 = api3.register_extension(PLUGIN, plugin_id=PLUGIN, plugin=plugin, capabilities=WINDOW_CAPABILITIES)
        self.assertEqual(
            api3.get_extension_target(extension_id=PLUGIN, extension_token=token3)["reason"],
            "account_not_authorized",
        )
        dash3 = WindowGrants(api3).dashboard(selection)
        map_view3 = next(item for item in dash3["extensions"] if item["extension_id"] == PLUGIN)
        self.assertFalse(map_view3["needs_review"])

    async def test_window_receipt_controls_device_and_role_reads_after_permission_change(self):
        self.api.unregister_extension(PLUGIN, extension_token=self.auth["extension_token"])
        self.auth["extension_token"] = self.api.register_extension(
            PLUGIN, plugin_id=PLUGIN, plugin=self.plugin, capabilities=(*CAPS, "device_context.read"),
        )
        allowed = self.grant("device_context.read", "role_context.read")
        reality = NS(mobile_device_context_snapshot=lambda user_id: {"available": True, "user_id": user_id})
        with patch.object(self.api, "_active_reality_service", return_value=reality):
            self.assertTrue(self.api.get_device_context(**allowed)["ok"])
            changed = self.grant("role_context.read")
            self.assertEqual(self.api.get_device_context(**allowed)["reason"], "authorization_changed")
            self.assertEqual(self.api.get_device_context(**changed)["reason"], "capability_denied")
        with patch("astrbot_host.integration_registry.read_role_context_snapshot", return_value={"ready": True}) as read:
            self.assertIsNone(await self.api.get_role_context_snapshot(**allowed))
            self.assertTrue((await self.api.get_role_context_snapshot(**changed))["ready"])
            read.assert_called_once()
            self.assertEqual(read.call_args.args[1].key, self.contexts["first"].key)
    def test_multi_window_and_multi_role_hosts_never_auto_grant(self):
        from astrbot_host.extension_access import WINDOW_CAPABILITIES

        # Default WindowPermissionsTests fixture already has 2 private windows ("first", "second"):
        # auto-grant MUST NOT trigger and pending_count MUST flag the unreviewed map extension.
        self.assertEqual(self.api.get_extension_target(**self.auth)["reason"], "account_not_authorized")
        dash = self.grants.dashboard(self.selection)
        self.assertEqual(dash["pending_count"], 1)
        self.assertTrue(dash["extensions"][0]["needs_review"])
        self.assertTrue(dash["extensions"][0]["needs_review"])

        # 1 private window with 2 distinct roles on the same bot MUST also stay pending (no auto-grant).
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        runtime = StorageRuntime.open(data_root=Path(folder.name), installation_id="inst-sec")
        self.addCleanup(runtime.close)
        solo_target = PrivateTarget("solo", "qq-main", "solo", "bot-1", "solo-user")
        solo_ctx = _make_private_context("solo-user", account_id="solo", key_suffix="mr")
        solo_ctx = TaskContext(solo_ctx.actor, solo_ctx.role_binding, solo_ctx.audience)
        app = NS(runtime=runtime, tasks=NS(now=lambda: NOW))
        app.private_account_link_active_binding = lambda member: {
            "ok": True,
            "target_id": "solo",
            "scope_key": solo_ctx.scope.key,
            "role_id": solo_ctx.role_binding.role.subject_id,
            "owner_bot_id": "solo",
            "role_binding_revision": solo_ctx.role_binding.revision,
            "session_id": f"qq-main:FriendMessage:{solo_ctx.scope.session_id}",
        }
        controller, host, api = _make_api(
            session=NS(application=app),
            settings=NS(
                all_targets=(solo_target,),
                personas=(
                    NS(role_id="role-alpha", bot_id="bot-1", persona_id="persona-a"),
                    NS(role_id="role-beta", bot_id="bot-1", persona_id="persona-b"),
                ),
            ),
        )
        controller.authority = NS(
            target=lambda key: solo_target,
            context=lambda key, _: solo_ctx,
        )
        plugin = object()
        host.get_registered_star = lambda name: NS(name=PLUGIN, activated=True, star_cls=plugin) if name == PLUGIN else None
        self.addCleanup(api.close_extensions)
        token = api.register_extension(PLUGIN, plugin_id=PLUGIN, plugin=plugin, capabilities=WINDOW_CAPABILITIES)
        self.assertEqual(
            api.get_extension_target(extension_id=PLUGIN, extension_token=token)["reason"],
            "account_not_authorized",
        )

    def test_delayed_session_readiness_still_requires_authorization(self):
        from astrbot_host.extension_access import WINDOW_CAPABILITIES

        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        runtime = StorageRuntime.open(data_root=Path(folder.name), installation_id="inst-sec")
        self.addCleanup(runtime.close)
        solo_target = PrivateTarget("solo", "qq-main", "solo", "bot-1", "solo-user")
        solo_ctx = _make_private_context("solo-user", account_id="solo", key_suffix="late")
        solo_ctx = TaskContext(solo_ctx.actor, solo_ctx.role_binding, solo_ctx.audience)
        app = NS(runtime=runtime, tasks=NS(now=lambda: NOW))
        app.private_account_link_active_binding = lambda member: {
            "ok": True,
            "target_id": "solo",
            "scope_key": solo_ctx.scope.key,
            "role_id": solo_ctx.role_binding.role.subject_id,
            "owner_bot_id": "solo",
            "role_binding_revision": solo_ctx.role_binding.revision,
            "session_id": f"qq-main:FriendMessage:{solo_ctx.scope.session_id}",
        }
        controller, host, api = _make_api(
            session=None,
            settings=NS(
                all_targets=(solo_target,),
                personas=(NS(role_id="role-alpha", bot_id="bot-1", persona_id="persona-a"),),
            ),
        )
        controller.runtime = runtime
        controller.authority = NS(target=lambda key: solo_target, context=lambda key, _: solo_ctx)
        plugin = object()
        host.get_registered_star = lambda name: NS(name=PLUGIN, activated=True, star_cls=plugin) if name == PLUGIN else None
        self.addCleanup(api.close_extensions)

        # Register before session finishes booting: succeeds cleanly without crashing.
        token = api.register_extension(PLUGIN, plugin_id=PLUGIN, plugin=plugin, capabilities=WINDOW_CAPABILITIES)
        self.assertEqual(
            api.get_extension_target(extension_id=PLUGIN, extension_token=token)["reason"],
            "account_not_authorized",
        )

        controller.session = NS(application=app)
        resolved = api.get_extension_target(extension_id=PLUGIN, extension_token=token)
        self.assertEqual(resolved["reason"], "account_not_authorized")


class CepV2UiThemeExposureTests(IsolatedAsyncioTestCase):
    def test_read_cottage_ui_theme_reads_updates_and_validates_whitelist(self):
        import json
        import tempfile
        from astrbot_host.extension_access import read_cottage_ui_theme

        with tempfile.TemporaryDirectory(prefix="cep-theme-") as tmp:
            root = Path(tmp)
            controller = NS(data_root=root)
            self.assertEqual(read_cottage_ui_theme(controller), "courtyard")

            prefs_path = root / "dashboard_display_preferences.json"
            prefs_path.write_text(json.dumps({
                "version": 1,
                "users": {
                    "astrbot": {
                        "appearance": {"theme": "dusk", "density": "standard"},
                    }
                },
            }), encoding="utf-8")
            self.assertEqual(read_cottage_ui_theme(controller), "dusk")

            prefs_path.write_text(json.dumps({
                "version": 1,
                "users": {"astrbot": {"appearance": {"theme": "invalid_theme"}}},
            }), encoding="utf-8")
            self.assertEqual(read_cottage_ui_theme(controller), "courtyard")

    async def test_integration_registry_exposes_ui_theme_in_identity_and_snapshots(self):
        import inspect
        import json
        import tempfile
        from astrbot_host.integration_registry import UnifiedCompanionExtensionAPI
        from companion_v2.foundation.refs import ScopeKind, ScopeRef

        with tempfile.TemporaryDirectory(prefix="cep-reg-theme-") as tmp:
            root = Path(tmp)
            (root / "dashboard_display_preferences.json").write_text(
                json.dumps({"version": 1, "users": {"astrbot": {"appearance": {"theme": "walnut"}}}}),
                encoding="utf-8",
            )
            controller = NS(data_root=root, _terminated=False)
            api = UnifiedCompanionExtensionAPI.__new__(UnifiedCompanionExtensionAPI)
            api.controller = controller
            api.api_version = "2.0.0"

            fake_scope = ScopeRef("inst-1", "qq", ScopeKind.PRIVATE, "u1", "bot-1", "acc-1", "c1", "s1")
            fake_ctx = NS(scope=fake_scope, key="win-1")
            resolved = {
                "context": fake_ctx,
                "runtime": None,
                "role_id": "role-1",
                "user_id": "u1",
                "account_id": "acc-1",
                "window_id": "win-1",
                "scope_key": fake_scope.key,
                "authorization_version": "",
            }
            api._resolve_cep_v2_target = lambda **_kw: (resolved, None)
            api._persona_ids_for_role = lambda _b, _r: ["露米"]
            api._resolve_role_display_name = lambda _rt, _ctx: "露米"

            ident = await api.get_role_public_identity(
                extension_id="ext-map", extension_token="tok",
                user_id="u1", role_id="role-1",
            )
            self.assertTrue(ident["ok"])
            self.assertEqual(ident["ui_theme"], "walnut")

            snap_src = inspect.getsource(UnifiedCompanionExtensionAPI.get_companion_snapshot)
            self.assertIn('"ui_theme": ui_theme', snap_src)
            ctx_src = inspect.getsource(UnifiedCompanionExtensionAPI.get_role_context_snapshot)
            self.assertIn('"ui_theme": read_cottage_ui_theme(self.controller)', ctx_src)
