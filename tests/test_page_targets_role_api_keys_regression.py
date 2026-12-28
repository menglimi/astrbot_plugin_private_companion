"""Regression: /page/targets keeps the multi-target role keys config_api_borrowed and role_config_api.

``MultiHostWebAPI.target_inventory`` labels each group role with
``config_api_borrowed`` / ``role_config_api`` so batch writers can skip
window-only fields, but the public directory projection used to rebuild every
role from a fixed whitelist and silently drop both keys.
"""

import asyncio
from datetime import datetime, timezone
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, patch

from companion_v2.foundation.outcome import Outcome
from astrbot_host.page_api import PREFIX, PageWebAPI


def _controller(web_api):
    return NS(
        _control_lock=asyncio.Lock(),
        _terminated=False,
        runtime=NS(installation_id="install-page-targets-regression"),
        settings=NS(profile_id="first"),
        web_api=web_api,
        now=lambda: datetime(2026, 10, 1, tzinfo=timezone.utc),
    )


class PageTargetsRoleApiKeysRegression(unittest.IsolatedAsyncioTestCase):
    async def read_directory(self, inventory):
        web_api = NS(target_inventory=lambda *, refresh_routes=True: inventory)
        ok_policy = NS(feature_access=lambda *args, **kwargs: Outcome.success(True))
        with patch("astrbot_host.page_api.request", NS(username="admin", query={})), \
                patch("astrbot_host.page_api.dashboard_operator",
                      return_value=NS(subject=NS(subject_id="op-1"))), \
                patch("astrbot_host.page_api.ObjectAccessPolicy", return_value=ok_policy), \
                patch("astrbot_host.page_api.GroupRemarks", return_value=NS(apply=lambda rows: rows)), \
                patch("astrbot_host.page_api.display_names",
                      return_value=NS(targets=AsyncMock(side_effect=lambda rows: rows))):
            return await PageWebAPI(_controller(web_api)).targets()

    async def test_role_projection_preserves_config_api_borrowed_and_role_config_api(self):
        borrowed_config = PREFIX + "/host/targets/first/roles/role-a-hash/config"
        own_config = PREFIX + "/host/targets/reading/roles/role-a-hash/config"
        group_only_config = PREFIX + "/host/targets/group-only/roles/role-g-hash/config"
        inventory = [
            {"target_id": "first", "scope_kind": "private", "platform_id": "qq-main",
             "account_id": "100", "bot_id": "bot-a", "participant_id": "200",
             "roles": [{"role_id": "role-a", "persona_ids": ["original"], "role_name": "original",
                        "config_api": borrowed_config, "config_api_borrowed": False,
                        "role_config_api": None}]},
            {"target_id": "reading", "scope_kind": "group", "platform_id": "qq-main",
             "account_id": "100", "bot_id": "bot-a", "group_id": "300",
             "roles": [{"role_id": "role-a", "persona_ids": ["original"], "role_name": "original",
                        "config_api": borrowed_config, "config_api_borrowed": True,
                        "role_config_api": own_config}]},
            {"target_id": "group-only", "scope_kind": "group", "platform_id": "qq-main",
             "account_id": "100", "bot_id": "bot-a", "group_id": "301",
             "roles": [{"role_id": "role-g", "persona_ids": ["original"], "role_name": "group-only",
                        "config_api": group_only_config, "config_api_borrowed": False,
                        "role_config_api": group_only_config}]},
        ]

        response = await self.read_directory(inventory)

        self.assertEqual(response["status"], "ok", response)
        targets = {target["target_id"]: target for target in response["data"]["targets"]}
        borrowed = targets["reading"]["roles"][0]
        self.assertEqual(borrowed["config_api"], borrowed_config)
        self.assertIs(borrowed["config_api_borrowed"], True)
        self.assertEqual(borrowed["role_config_api"], own_config)
        self.assertNotEqual(borrowed["role_config_api"], borrowed["config_api"])
        own = targets["group-only"]["roles"][0]
        self.assertIs(own["config_api_borrowed"], False)
        self.assertEqual(own["role_config_api"], own["config_api"])
        private = targets["first"]["roles"][0]
        self.assertIs(private["config_api_borrowed"], False)
        self.assertIsNone(private["role_config_api"])

    async def test_inventory_without_the_keys_projects_safe_defaults(self):
        inventory = [{
            "target_id": "t-1", "scope_kind": "private",
            "roles": [{"role_id": "role-a", "persona_ids": ["p-a"], "config_api": "/cfg"}],
        }]

        response = await self.read_directory(inventory)

        self.assertEqual(response["status"], "ok", response)
        role = response["data"]["targets"][0]["roles"][0]
        self.assertEqual(role["config_api"], "/cfg")
        self.assertIs(role["config_api_borrowed"], False)
        self.assertIsNone(role["role_config_api"])


if __name__ == "__main__":
    unittest.main()
