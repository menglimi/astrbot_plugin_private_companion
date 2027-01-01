"""Multi-host Screen upgrades use the role route and preserve existing authority."""

import json
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch

from astrbot_host.management_identity import dashboard_operator
from astrbot_host.multi_api import PREFIX as MULTI_HOST_PREFIX
from astrbot_host.native_extensions.builtins import BundledNativeLease
from astrbot_host.native_extensions.screen_provider import (
    NativeScreenProvider, PLUGIN_ID as SCREEN_PACKAGE_ID,
)
from companion_v2.capabilities import CapabilityAuthorizationState, CapabilityRepository
from companion_v2.capabilities.models import FurnitureDescriptor
from companion_v2.capabilities.screen_access import ACTION, ScreenAccess
from companion_v2.identity_policy.models import AuthorizationTier
from companion_v2.identity_policy.object_access import ObjectAccessPolicy
from companion_v2.identity_policy.repository import PersistentIdentityDirectory
from companion_v2.screen import SCREEN_EXTENSION, SCREEN_PROCESS, SCREEN_READ
from tests.multi_host_support import MultiFixture
from tests.staging_bootstrap_support import database_contents
from tests.test_management_access import NOW


class MultiHostScreenUpgradeTests(MultiFixture, unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        super().setUp()
        self.screen_lease = None
        self.factory = patch(
            "astrbot_host.multi_controller.create_bundled_extensions",
            side_effect=lambda *_args, **_kwargs: ((self.screen_lease,), ()),
        )
        self.factory.start()
        self.addCleanup(self.factory.stop)

    def load_screen_provider(self, version):
        provider = NativeScreenProvider(
            self.root / ("screen-" + version.replace(".", "-")), version=version,
            capture=lambda: b"unused", now=lambda: NOW,
        )
        lease = BundledNativeLease(
            SCREEN_PACKAGE_ID, provider, package_version=version,
            furniture=FurnitureDescriptor("screen", SCREEN_EXTENSION, "屏幕台", "screen"),
        )
        self.addCleanup(lease.close)
        self.screen_lease = lease
        return lease

    @staticmethod
    def authority_snapshot(runtime):
        return tuple(
            tuple(tuple(row) for row in runtime.read_all(query, ()))
            for query in (
                "SELECT extension_id, role_kind, role_id, enabled, revision, updated_at "
                "FROM capability_role_selections ORDER BY extension_id, role_kind, role_id",
                "SELECT extension_id, capability_id, subject_kind, subject_id, installation_id, "
                "platform, scope_kind, native_scope_id, state, revision, updated_at "
                "FROM capability_authorizations ORDER BY extension_id, capability_id, subject_kind, "
                "subject_id, installation_id, platform, scope_kind, native_scope_id",
                "SELECT grant_id, subject_kind, subject_id, capability, payload_json "
                "FROM identity_grants ORDER BY grant_id",
            )
        )

    async def initialize_old_installation(self):
        self.load_screen_provider("3.3.0")
        (await self.controller.initialize_profile()).unwrap()
        runtime = self.controller.runtime
        lease = self.controller.native_extensions._lease(SCREEN_EXTENSION)
        package = lease.manifest.package
        repository = CapabilityRepository(runtime)
        repository.register_descriptor(package, registered_at=NOW).unwrap()
        installed = repository.acquire(
            extension_id=SCREEN_EXTENSION, package_id=package.package_id,
            package_version=package.package_version, expected_revision=0, observed_at=NOW,
        ).unwrap()
        context = self.controller.authority.context("first", "role-a")
        repository.set_role_enabled(
            extension_id=SCREEN_EXTENSION, role=context.role_binding.role,
            bot_id=context.scope.bot_id, enabled=True, expected_revision=0, observed_at=NOW,
        ).unwrap()
        for capability in (SCREEN_READ, SCREEN_PROCESS):
            repository.set_authorization(
                extension_id=SCREEN_EXTENSION, capability_id=capability,
                subject=context.actor.subject, scope=context.scope,
                state=CapabilityAuthorizationState.ACTIVE, expected_revision=0, observed_at=NOW,
            ).unwrap()
        identities = PersistentIdentityDirectory(runtime)
        binding = next(item for item in identities.snapshot().bindings
                       if item.binding_id == context.actor.binding_id)
        for capability in (SCREEN_READ, SCREEN_PROCESS, "extension.tool.invoke"):
            identities.issue_grant(
                grant_id="screen-upgrade-test:" + capability, subject=context.actor.subject,
                scope=context.scope, capability=capability, tier=AuthorizationTier.STANDARD,
                valid_from=NOW, expires_at=binding.expires_at, expected_revision=identities.revision,
            )
        return package, installed

    def upgrade_route(self):
        inventory = self.controller.web_api.target_inventory(refresh_routes=False)
        target = next(item for item in inventory if item["target_id"] == "first")
        role = next(item for item in target["roles"] if item["role_id"] == "role-a")
        return role["screen_access_api"] + "/upgrade-screen"

    def request(self, body, *, username="admin", query=None):
        async def read_body():
            return body

        return patch("astrbot_host.screen_access_api.request",
                     NS(username=username, query=query or {}, body=read_body))

    async def test_role_routes_register_multi_host_upgrade_endpoint(self):
        await self.initialize_old_installation()
        self.controller.register_routes()
        inventory = self.controller.web_api.target_inventory(refresh_routes=False)
        paths = [role["screen_access_api"] for target in inventory if target["scope_kind"] == "private"
                 for role in target["roles"]]
        routes = {route for route, *_ in self.native.registered_web_apis}
        self.assertTrue(paths)
        self.assertTrue(all(path.startswith(MULTI_HOST_PREFIX + "/targets/") for path in paths))
        self.assertTrue(all(path + "/upgrade-screen" in routes for path in paths))
        self.assertNotIn("/astrbot_plugin_private_companion/staging/upgrade-screen", routes)

    async def test_upgrade_uses_reviewed_package_and_preserves_authority(self):
        _, previous = await self.initialize_old_installation()
        same_version = await self.controller.upgrade_screen(
            username="admin", previous_version=previous.package_version,
            previous_hash=previous.artifact_hash, expected_revision=previous.revision,
        )
        self.assertEqual(same_version.failure.code, "staging_screen_upgrade_invalid")
        authority = self.authority_snapshot(self.controller.runtime)
        await self.controller.terminate()

        self.load_screen_provider("3.3.1")
        self.controller = self.make_controller()
        (await self.controller.load_existing()).unwrap()
        self.controller.register_routes()
        route = self.upgrade_route()
        self.assertTrue(route.startswith(MULTI_HOST_PREFIX + "/targets/first/roles/"))
        handler = next(handler for path, handler, _, _ in self.native.registered_web_apis
                       if path == route)
        payload = json.dumps({"previous_version": previous.package_version,
            "previous_hash": previous.artifact_hash,
            "expected_revision": previous.revision}).encode("utf-8")
        runtime = self.controller.runtime
        unchanged = database_contents(runtime)

        with self.request(payload, username="api_key:synthetic"):
            response = await handler()
        self.assertEqual(response["data"]["code"], "dashboard_identity_required", response)
        with self.request(payload, query={"target_id": "second"}):
            response = await handler()
        self.assertEqual(response["data"]["code"], "staging_screen_upgrade_invalid", response)
        with self.request(b'{"previous_version":"3.3.0","previous_version":"3.3.0"}',):
            response = await handler()
        self.assertEqual(response["data"]["code"], "staging_screen_upgrade_invalid", response)
        self.assertEqual(database_contents(runtime), unchanged)

        wrong_payload = json.dumps({"previous_version": previous.package_version,
            "previous_hash": "incorrect-hash", "expected_revision": previous.revision}).encode("utf-8")
        with self.request(wrong_payload):
            response = await handler()
        self.assertEqual(response["data"]["code"], "staging_screen_upgrade_conflict", response)
        self.assertEqual(database_contents(runtime), unchanged)

        viewer = dashboard_operator(runtime, "viewer", at=NOW)
        policy = ObjectAccessPolicy(runtime)
        policy.set_tier(viewer.subject, AuthorizationTier.IMPORTANT,
                        expected_revision=policy.revision, observed_at=NOW)
        unchanged = database_contents(runtime)
        with self.request(payload, username="viewer"):
            response = await handler()
        self.assertEqual(response["data"]["code"], "core_access_required", response)
        self.assertEqual(database_contents(runtime), unchanged)
        policy.set_tier(viewer.subject, AuthorizationTier.CORE,
                        expected_revision=policy.revision, observed_at=NOW)

        with self.request(payload):
            response = await handler()
        self.assertEqual(response["status"], "ok", response)
        upgraded = response["data"]
        self.assertTrue(upgraded["upgraded"])
        self.assertEqual(upgraded["previous_version"], "3.3.0")
        self.assertEqual(upgraded["package_version"], "3.3.1")
        self.assertEqual(upgraded["revision"], previous.revision + 1)
        self.assertFalse(upgraded["started"])
        self.assertEqual(upgraded["profile_id"], self.controller.settings.profile_id)
        self.assertEqual(upgraded["installation_id"], runtime.installation_id)
        installed = CapabilityRepository(runtime).installation(extension_id=SCREEN_EXTENSION).unwrap()
        self.assertEqual((installed.package_id, installed.package_version, installed.artifact_hash, installed.revision),
                         (previous.package_id, "3.3.1", upgraded["artifact_hash"], previous.revision + 1))
        self.assertEqual(self.authority_snapshot(runtime), authority)

        started = database_contents(runtime)
        with self.request(payload):
            response = await handler()
        self.assertEqual(response["data"]["code"], "staging_screen_upgrade_conflict", response)
        self.assertEqual(database_contents(runtime), started)

        context = self.controller.authority.context("first", "role-a")
        declaration = next(item for item in self.controller.native_extensions.declarations()
                           if item.descriptor.tool.action == ACTION)
        operator = dashboard_operator(runtime, "admin", at=NOW)
        state = ScreenAccess(self.controller.session.application, context,
                             declaration.descriptor).status(operator, NOW)
        self.assertFalse(state["upgrade_available"])
        self.assertEqual(state["installed_package_version"], "3.3.1")
        self.assertEqual(state["installed_revision"], previous.revision + 1)

    async def test_missing_provider_and_running_host_never_report_success(self):
        _, previous = await self.initialize_old_installation()
        runtime = self.controller.runtime
        unchanged = database_contents(runtime)
        self.controller.session.application.state = "running"
        try:
            active = await self.controller.upgrade_screen(
                username="admin", previous_version=previous.package_version,
                previous_hash=previous.artifact_hash, expected_revision=previous.revision,
            )
        finally:
            self.controller.session.application.state = "new"
        self.assertEqual(active.failure.code, "staging_screen_session_active")
        self.assertEqual(database_contents(runtime), unchanged)

        await self.screen_lease.aclose()
        missing = await self.controller.upgrade_screen(
            username="admin", previous_version=previous.package_version,
            previous_hash=previous.artifact_hash, expected_revision=previous.revision,
        )
        self.assertEqual(missing.failure.code, "staging_screen_provider_unavailable")
        self.assertEqual(database_contents(runtime), unchanged)


if __name__ == "__main__":
    unittest.main()
