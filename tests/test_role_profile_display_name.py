"""Tests for resolving human-readable role profile display names over raw persona IDs."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
import tempfile
from types import SimpleNamespace as NS
import unittest

from astrbot.api.web import PluginRequest, bind_request_context
from starlette.requests import Request

from astrbot_host.identity_derivation import (
    resolve_role_profile_name,
    role_display_name,
    short_profile_display_name,
)
from astrbot_host.page_api import PREFIX
from companion_v2.configuration.models import ConfigLayer, ConfigTarget
from companion_v2.configuration.owners import SparseConfigurationOwner
from companion_v2.foundation.refs import SubjectKind, SubjectRef
from companion_v2.role_profile.configuration import configuration_fields
from companion_v2.storage.runtime import StorageRuntime
from tests import test_astrbot_staging_host as support
from tests.multi_host_support import MultiFixture, multi_config


def _write_profile_name(runtime: StorageRuntime, role_id: str, bot_id: str | None, name: str) -> None:
    target = ConfigTarget(
        runtime.installation_id,
        ConfigLayer.ROLE,
        SubjectRef(runtime.installation_id, SubjectKind.BOT, role_id),
        bot_id=bot_id,
    )
    owner = SparseConfigurationOwner(runtime.configuration_store)
    owner.write(
        target,
        configuration_fields(),
        changes={"role.profile.name": name},
        reset=(),
        expected_revision=0,
        observed_at=datetime(2026, 5, 1, 8, 0, tzinfo=timezone.utc),
    )


class RoleProfileDisplayNameTests(unittest.TestCase):
    def test_short_profile_display_name_strips_parenthetical_aliases_and_transport_suffix(self):
        self.assertEqual(short_profile_display_name("青岚（Qinglan / Star）"), "青岚")
        self.assertEqual(short_profile_display_name("星缘 (Xingyuan)"), "星缘")
        self.assertEqual(short_profile_display_name("晚星-私聊"), "晚星")
        self.assertEqual(short_profile_display_name("  晴空  "), "晴空")
        self.assertEqual(short_profile_display_name("（仅括号）"), "（仅括号）")
        self.assertEqual(short_profile_display_name(""), "")
        self.assertEqual(short_profile_display_name(None), "")

    def test_resolve_role_profile_name_prefers_stored_role_profile_over_ascii_persona_slug(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            runtime = StorageRuntime.open(data_root=Path(tmpdir), installation_id="inst-demo")
            try:
                role_id = "role-bot1001-abcdef0123456789"
                bot_id = "bot-1001"
                _write_profile_name(runtime, role_id, bot_id, "青岚（Qinglan / Companion）")

                resolved = resolve_role_profile_name(runtime, bot_id, role_id)
                self.assertEqual(resolved, "青岚")
                self.assertEqual(
                    role_display_name(role_id, ["aurora"], profile_name=resolved),
                    "青岚",
                )
                # Unknown role falls back cleanly to persona_id without raising.
                missing = resolve_role_profile_name(runtime, bot_id, "role-other-0000")
                self.assertEqual(missing, "")
                self.assertEqual(
                    role_display_name("role-other-0000", ["aurora"], profile_name=missing),
                    "aurora",
                )
            finally:
                runtime.close()

    def test_resolve_role_profile_name_falls_back_to_legacy_role_target_without_bot_id(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            runtime = StorageRuntime.open(data_root=Path(tmpdir), installation_id="inst-legacy")
            try:
                role_id = "role-legacy-12345678"
                _write_profile_name(runtime, role_id, None, "星见（Hoshimi）")
                self.assertEqual(resolve_role_profile_name(runtime, "bot-9999", role_id), "星见")
            finally:
                runtime.close()


class RoleProfileDisplayNameApiSyncTests(unittest.IsolatedAsyncioTestCase):
    async def test_single_target_page_targets_syncs_stored_role_profile_display_name(self):
        temporary = tempfile.TemporaryDirectory(prefix="companion-role-name-single-")
        self.addCleanup(temporary.cleanup)
        native = support.WebContext()
        types = support.NativeAdapterTypes(
            "4.27.2", support.FakeEvent, support.FakeProvider, NS, NS, support.FakeReverseApi
        )
        controller = support.AstrBotStagingController(
            native, support.host_config(), Path(temporary.name), native_types=types, now=lambda: support.NOW
        )
        self.addAsyncCleanup(controller.terminate)
        controller.register_routes()
        (await controller.initialize_profile()).unwrap()
        settings = controller.resolved_settings()
        _write_profile_name(controller.runtime, settings.role_id, settings.bot_id, "青岚（Qinglan）")

        handler = next(
            fn for path, fn, _, _ in native.registered_web_apis if path == PREFIX + "/page/targets"
        )
        req = Request({"type": "http", "method": "GET", "path": PREFIX + "/page/targets", "headers": [], "query_string": b""})
        with bind_request_context(PluginRequest(req, username="admin")):
            response = await handler()
        self.assertEqual(response["status"], "ok", response)
        role = response["data"]["targets"][0]["roles"][0]
        self.assertEqual(role["role_id"], settings.role_id)
        self.assertEqual(role["role_name"], "青岚")


class MultiRoleProfileDisplayNameApiSyncTests(MultiFixture, unittest.IsolatedAsyncioTestCase):
    async def test_multi_target_inventory_and_page_targets_sync_stored_role_profile_display_name(self):
        controller = self.make_controller(multi_config())
        controller.register_routes()
        (await controller.initialize_profile()).unwrap()
        _write_profile_name(controller.runtime, "role-a", "bot-a", "晴空（Haru）")

        inventory = controller.web_api.target_inventory(refresh_routes=False)
        role_names = {
            (target["bot_id"], role["role_id"]): role["role_name"]
            for target in inventory
            for role in target["roles"]
        }
        self.assertEqual(role_names[("bot-a", "role-a")], "晴空")

        handler = next(
            fn for path, fn, _, _ in self.native.registered_web_apis if path == PREFIX + "/page/targets"
        )
        req = Request({"type": "http", "method": "GET", "path": PREFIX + "/page/targets", "headers": [], "query_string": b""})
        with bind_request_context(PluginRequest(req, username="admin")):
            response = await handler()
        self.assertEqual(response["status"], "ok", response)
        page_role_names = {
            (target["bot_id"], role["role_id"]): role["role_name"]
            for target in response["data"]["targets"]
            for role in target["roles"]
        }
        self.assertEqual(page_role_names[("bot-a", "role-a")], "晴空")


if __name__ == "__main__":
    unittest.main()
