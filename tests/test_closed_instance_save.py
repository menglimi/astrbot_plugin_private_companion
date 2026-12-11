"""Closed or temporarily offline platform instances stay waiting on save, while identity tampering is rejected."""
from copy import deepcopy
import json
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, Mock, patch

from tests import astrbot_data_root  # noqa: F401
from astrbot_host.account_session_api import AccountSessionWebAPI
from companion_v2.execution.models import TaskError
from tests.group_host_support import GroupFixture, group_config
from tests.multi_host_support import MultiFixture
from tests.native_adapter_support import FakePlatform


class ClosedInstanceSaveBackendTests(MultiFixture, unittest.IsolatedAsyncioTestCase):
    def _enable_config_save(self):
        def save(document):
            self.controller.config.clear()
            self.controller.config.update(deepcopy(document))

        self.controller.save_plugin_config = save

    async def test_closed_platform_instance_allows_save_and_reports_waiting_accounts(self):
        await self.start_host()
        self._enable_config_save()
        # Simulate closing platform instance qq-second in AstrBot while qq-main stays online.
        self.native.platforms.pop("qq-second")

        candidate = deepcopy(self.controller.config)
        result = await self.controller.apply_bindings(candidate)

        self.assertTrue(result["saved"], result)
        self.assertTrue(result["started"], result)
        self.assertTrue(self.controller._accepting)
        self.assertEqual(
            result["waiting_accounts"],
            [{
                "platform_id": "qq-second",
                "account_id": "101",
                "bot_id": "bot-b",
                "reason_code": "host_platform_unavailable",
            }],
        )
        statuses = {row["platform_id"]: row for row in self.controller.status()["account_connections"]}
        self.assertIn(statuses["qq-main"]["state"], ("online", "recovering"))
        self.assertEqual(statuses["qq-second"]["state"], "waiting")
        self.assertEqual(statuses["qq-second"]["reason_code"], "host_platform_unavailable")

    async def test_offline_account_on_loaded_platform_allows_save_as_waiting(self):
        await self.start_host()
        self._enable_config_save()
        # Platform qq-second stays loaded with a live client, but account 101 disconnected.
        self.native.platforms["qq-second"].client._wsr_api_clients.pop("101", None)

        result = await self.controller.apply_bindings(deepcopy(self.controller.config))

        self.assertTrue(result["saved"], result)
        self.assertTrue(result["started"], result)
        self.assertEqual(
            result["waiting_accounts"],
            [{
                "platform_id": "qq-second",
                "account_id": "101",
                "bot_id": "bot-b",
                "reason_code": "host_account_offline",
            }],
        )

    async def test_tampered_platform_id_is_rejected_without_stopping_host(self):
        await self.start_host()
        before = deepcopy(self.controller.config)
        save = Mock()
        self.controller.save_plugin_config = save
        # Platform instance returned for qq-second claims a mismatched meta id.
        self.native.platforms["qq-second"] = FakePlatform("qq-forged")

        with self.assertRaises(TaskError) as caught:
            await self.controller.apply_bindings(deepcopy(before))

        self.assertEqual(caught.exception.code, "host_platform_changed")
        self.assertEqual(self.controller.config, before)
        self.assertTrue(self.controller._accepting)
        save.assert_not_called()

    async def test_changed_account_identity_is_rejected_without_stopping_host(self):
        await self.start_host()
        before = deepcopy(self.controller.config)
        save = Mock()
        self.controller.save_plugin_config = save
        # Replace qq-second with a different platform family carrying a live client.
        self.native.platforms["qq-second"] = NS(
            meta=lambda: NS(name="qq_official", id="qq-second"),
            get_client=lambda: NS(is_shutting_down=False, is_closed=lambda: False),
            appid="other-app",
        )

        with self.assertRaises(TaskError) as caught:
            await self.controller.apply_bindings(deepcopy(before))

        self.assertEqual(caught.exception.code, "host_account_changed")
        self.assertEqual(self.controller.config, before)
        self.assertTrue(self.controller._accepting)
        save.assert_not_called()

    async def test_brand_new_unloaded_fabricated_platform_is_rejected(self):
        await self.start_host()
        before = deepcopy(self.controller.config)
        save = Mock()
        self.controller.save_plugin_config = save
        candidate = deepcopy(before)
        candidate["multi_host"].setdefault("accounts", []).append(
            {"platform_id": "qq-ghost-new", "account_id": "999", "bot_id": "bot-a"}
        )

        with self.assertRaises(TaskError) as caught:
            await self.controller.apply_bindings(candidate)

        self.assertEqual(caught.exception.code, "host_account_unavailable")
        self.assertEqual(self.controller.config, before)
        save.assert_not_called()


class ClosedInstanceWriteRoutesTests(GroupFixture, unittest.IsolatedAsyncioTestCase):
    async def test_all_five_write_routes_succeed_with_a_closed_sibling_instance(self):
        await self.start_host()

        def save(document):
            self.controller.config.clear()
            self.controller.config.update(deepcopy(document))

        self.controller.save_plugin_config = save
        # Close qq-second in AstrBot while qq-main stays online.
        self.native.platforms.pop("qq-second")

        api = AccountSessionWebAPI(self.controller)
        discovered = {
            "accounts": [
                {"platform_id": "qq-main", "account_id": "100", "bot_id": "bot-a", "connection_status": "ready"},
                {"platform_id": "qq-second", "account_id": "101", "bot_id": "bot-b", "connection_status": "platform_unavailable"},
            ],
            "personas": [
                {"bot_id": "bot-a", "persona_id": "p-a"},
                {"bot_id": "bot-a", "persona_id": "p-a-extra"},
                {"bot_id": "bot-b", "persona_id": "p-b"},
            ],
            "targets": [
                {"scope_kind": "group", "platform_id": "qq-main", "account_id": "100", "bot_id": "bot-a", "group_id": "group-new"},
            ],
        }
        api._discovered = AsyncMock(return_value=discovered)

        # Ensure personas exist in persona_manager so _probe resolves them cleanly.
        for pid in ("p-a", "p-a-extra", "p-b"):
            self.native.persona_records[pid] = {"name": pid, "prompt": f"persona {pid}"}
        self.controller.config["multi_host"]["personas"] = [
            {"bot_id": "bot-a", "persona_id": "p-a", "role_id": "role-a"},
            {"bot_id": "bot-b", "persona_id": "p-b", "role_id": "role-b"},
        ]
        # Add a second private target on qq-main so window-link/unlink can operate on online targets.
        self.controller.config["multi_host"]["targets"].append({
            "target_id": "private-extra-a",
            "platform_id": "qq-main",
            "account_id": "100",
            "bot_id": "bot-a",
            "participant_id": "u-extra",
        })

        async def call(method, body):
            req = NS(username="admin", query={}, body=AsyncMock(return_value=json.dumps(body).encode("utf-8")))
            with patch("astrbot_host.account_session_api.request", req):
                return await method()

        # 1. POST /accounts (save)
        res_save = await call(api.save, {
            "enabled": True,
            "accounts": [
                {"platform_id": "qq-main", "account_id": "100", "bot_id": "bot-a"},
                {"platform_id": "qq-second", "account_id": "101", "bot_id": "bot-b"},
            ],
            "personas": self.controller.config["multi_host"]["personas"],
            "groups": self.controller.config["multi_host"]["group_targets"],
        })
        self.assertEqual(res_save["status"], "ok", res_save)
        self.assertEqual(len(res_save["data"]["waiting_accounts"]), 1)
        self.assertEqual(res_save["data"]["waiting_accounts"][0]["platform_id"], "qq-second")

        # 2. POST /accounts/role (add_role)
        res_role = await call(api.add_role, {
            "platform_id": "qq-main",
            "account_id": "100",
            "bot_id": "bot-a",
            "persona_ids": ["p-a-extra"],
            "role_id": "role-a-extra",
        })
        self.assertEqual(res_role["status"], "ok", res_role)
        self.assertEqual(len(res_role["data"]["waiting_accounts"]), 1)

        # 3. POST /accounts/group-target (save_group_target)
        res_group = await call(api.save_group_target, {
            "platform_id": "qq-main",
            "account_id": "100",
            "bot_id": "bot-a",
            "group_id": "group-new",
            "enabled": True,
        })
        self.assertEqual(res_group["status"], "ok", res_group)
        self.assertEqual(len(res_group["data"]["waiting_accounts"]), 1)

        # 4. POST /accounts/window-link (link_window)
        primary_tid = next(
            row["target_id"] for row in self.controller.config["multi_host"]["targets"]
            if row["platform_id"] == "qq-main" and row["participant_id"] != "*" and row["target_id"] != "private-extra-a"
        )
        res_link = await call(api.link_window, {
            "primary_target_id": primary_tid,
            "alias_target_ids": ["private-extra-a"],
            "mode": "primary",
        })
        self.assertEqual(res_link["status"], "ok", res_link)
        self.assertEqual(len(res_link["data"]["waiting_accounts"]), 1)

        # 5. POST /accounts/window-unlink (unlink_window)
        res_unlink = await call(api.unlink_window, {"primary_target_id": primary_tid})
        self.assertEqual(res_unlink["status"], "ok", res_unlink)
        self.assertEqual(len(res_unlink["data"]["waiting_accounts"]), 1)


class SharedBotIdClosedInstanceRemovalTests(unittest.IsolatedAsyncioTestCase):
    async def test_removing_closed_instance_sharing_bot_id_preserves_online_instance_and_personas(self):
        cfg = group_config()
        section = cfg["multi_host"]
        # Two platform instances sharing the same bot_id ("bot-shared"): online qq-new + closed qq-old.
        acct_online = {"platform_id": "qq-new", "account_id": "100", "bot_id": "bot-shared"}
        acct_closed = {"platform_id": "qq-old", "account_id": "100", "bot_id": "bot-shared"}
        section["accounts"] = [acct_online, acct_closed]
        section["targets"] = [
            {"target_id": "private-new", **acct_online, "participant_id": "u1"},
            {"target_id": "private-old", **acct_closed, "participant_id": "u1"},
        ]
        section["group_targets"] = [
            {"target_id": "group-new", **acct_online, "group_id": "g1"},
            {"target_id": "group-old", **acct_closed, "group_id": "g1"},
        ]
        section["personas"] = [{"bot_id": "bot-shared", "persona_id": "persona-main", "role_id": "role-main"}]
        section["window_links"] = [
            {"primary_target_id": "private-new", "alias_target_ids": ["private-old"], "mode": "primary"},
        ]

        async def apply(candidate, *, expected_config=None):
            cfg.clear()
            cfg.update(deepcopy(candidate))
            return {"saved": True, "requires_reload": False, "requires_initialize": False, "waiting_accounts": []}

        controller = NS(config=cfg, apply_bindings=AsyncMock(side_effect=apply))
        api = AccountSessionWebAPI(controller)
        api._discovered = AsyncMock(return_value={
            "accounts": [
                {**acct_online, "connection_status": "ready"},
                {**acct_closed, "connection_status": "platform_unavailable"},
            ],
            "personas": [{"bot_id": "bot-shared", "persona_id": "persona-main"}],
            "targets": [],
        })

        req = NS(
            username="admin",
            query={},
            body=AsyncMock(return_value=json.dumps({
                "enabled": True,
                "accounts": [acct_online],
                "personas": section["personas"],
                "groups": section["group_targets"],
            }).encode("utf-8")),
        )
        with patch("astrbot_host.account_session_api.request", req):
            res = await api.save()

        self.assertEqual(res["status"], "ok", res)
        saved = cfg["multi_host"]
        self.assertEqual(saved["accounts"], [acct_online])
        self.assertTrue(all(row["platform_id"] == "qq-new" for row in saved["targets"]))
        self.assertEqual([row["platform_id"] for row in saved["group_targets"]], ["qq-new"])
        # Shared bot_id personas remain intact for the online instance.
        self.assertEqual(saved["personas"], [{"bot_id": "bot-shared", "persona_id": "persona-main", "role_id": "role-main"}])
        # Dangling window_link referencing removed closed instance target was cleanly pruned.
        self.assertEqual(saved["window_links"], [])


if __name__ == "__main__":
    unittest.main()
