"""Regression tests for explicit role/window layer APIs, shadowed override diagnostics,
wildcard group write rejection, and 1-click window override resets.
"""

import json
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch

from astrbot_host.multi_api import PREFIX
from companion_v2.execution.models import digest
from tests.group_host_support import GroupFixture, Query
from tests.multi_host_support import MultiFixture, multi_config


async def _reply_request(handler, body=None, *, username="layer-admin", query=None):
    async def read():
        return json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else b""

    with patch("astrbot_host.reply_api.request", NS(username=username, query=query or Query(), body=read)):
        return await handler()


async def _perception_request(handler, body=None, *, username="layer-admin", query=None):
    async def read():
        return json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else b""

    with patch("astrbot_host.native_perception_api.request",
               NS(username=username, query=query or Query(), body=read, headers={})):
        return await handler()


async def _group_request(handler, *, group_id=None, body=None, username="layer-admin", query=None):
    async def read():
        return json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else b""

    with patch("astrbot_host.group_reply_api.request", NS(username=username, query=query or Query(), body=read)):
        if group_id is not None:
            return await handler(group_id=group_id)
        return await handler()


class PrivateLayerAPITests(MultiFixture, unittest.IsolatedAsyncioTestCase):
    async def test_reply_explicit_layer_shadowed_fields_and_reset_window(self):
        self.controller = self.make_controller(multi_config(delivery_mode="onebot_private"))
        await self.start_host()
        self.controller.register_routes()
        handlers = {route: handler for route, handler, _, _ in self.native.registered_web_apis}
        replies = {
            handler.__self__.controller.target_id: route
            for route, handler in handlers.items()
            if route.endswith("/reply") and handler.__self__.controller.role_id == "role-a"
        }
        first = replies["first"]

        role_before = (await _reply_request(handlers[first]))["data"]
        self.assertEqual(role_before["scope"], "role")
        self.assertEqual(role_before["configuration_layer"], "role")
        self.assertEqual(role_before["shadowed_window_fields"], [])
        self.assertEqual(role_before["shadowed_windows"], [])

        # Set a role default first.
        role_saved = await _reply_request(handlers[first + "/configure"], {
            "operation_key": "role-default-gap",
            "edit_token": role_before["edit_token"],
            "changes": {"part_gap_ms": 1200},
        })
        self.assertEqual(role_saved["status"], "ok", role_saved)
        self.assertEqual(role_saved["data"]["status"]["settings"]["part_gap_ms"], 1200)

        # Read window layer: inherits role value, no explicit window overrides yet.
        win_before = (await _reply_request(handlers[first], query=Query(layer="window")))["data"]
        self.assertEqual(win_before["scope"], "window")
        self.assertEqual(win_before["configuration_layer"], "window")
        self.assertEqual(win_before["settings"]["part_gap_ms"], 1200)
        self.assertFalse(win_before["provenance"]["part_gap_ms"]["explicit"])
        self.assertEqual(win_before["provenance"]["part_gap_ms"]["layer"], "role")
        self.assertEqual(win_before["window_override_fields"], [])

        # Save a window-layer override via explicit ?layer=window.
        win_saved = await _reply_request(handlers[first + "/configure"], {
            "operation_key": "win-override-gap",
            "edit_token": win_before["edit_token"],
            "changes": {"part_gap_ms": 2400, "voice_enabled": True},
        }, query=Query(layer="window"))
        self.assertEqual(win_saved["status"], "ok", win_saved)
        win_status = win_saved["data"]["status"]
        self.assertEqual(win_status["scope"], "window")
        self.assertEqual(win_status["settings"]["part_gap_ms"], 2400)
        self.assertTrue(win_status["provenance"]["part_gap_ms"]["explicit"])
        self.assertEqual(win_status["provenance"]["part_gap_ms"]["layer"], "window")
        self.assertEqual(win_status["window_override_fields"], ["part_gap_ms", "voice_enabled"])

        # Role layer remains intact and now reports both shadowed window fields.
        role_after = (await _reply_request(handlers[first], query=Query(layer="role")))["data"]
        self.assertEqual(role_after["settings"]["part_gap_ms"], 1200)
        self.assertEqual(role_after["shadowed_window_fields"], ["part_gap_ms", "voice_enabled"])
        self.assertEqual(len(role_after["shadowed_windows"]), 1)
        self.assertTrue(role_after["shadowed_windows"][0]["is_current_window"])
        self.assertEqual(role_after["shadowed_windows"][0]["fields"], ["part_gap_ms", "voice_enabled"])

        # Reject invalid or conflicting layer selectors.
        bad_query = await _reply_request(handlers[first], query=Query(layer="installation"))
        self.assertEqual(bad_query["data"]["code"], "reply_request_invalid")
        conflict = await _reply_request(handlers[first + "/configure"], {
            "operation_key": "conflict-layer",
            "edit_token": win_status["edit_token"],
            "changes": {"part_gap_ms": 1500},
            "layer": "window",
        }, query=Query(layer="role"))
        self.assertEqual(conflict["data"]["code"], "reply_request_invalid")

        # 1-click single-field reset from window layer.
        reset_one = await _reply_request(handlers[first + "/reset-window"], {
            "operation_key": "reset-voice-only",
            "fields": ["voice_enabled"],
            "layer": "window",
        })
        self.assertEqual(reset_one["status"], "ok", reset_one)
        self.assertEqual(reset_one["data"]["reset_fields"], ["voice_enabled"])
        self.assertEqual(reset_one["data"]["status"]["window_override_fields"], ["part_gap_ms"])

        # 1-click full reset from role layer (no edit_token needed), plus idempotent replay.
        reset_cmd = {"operation_key": "reset-all-window", "layer": "role"}
        reset_all = await _reply_request(handlers[first + "/reset-window"], reset_cmd)
        self.assertEqual(reset_all["status"], "ok", reset_all)
        self.assertFalse(reset_all["data"]["replayed"])
        self.assertEqual(reset_all["data"]["reset_fields"], ["part_gap_ms"])
        self.assertEqual(reset_all["data"]["status"]["scope"], "role")
        self.assertEqual(reset_all["data"]["status"]["shadowed_window_fields"], [])

        replayed = await _reply_request(handlers[first + "/reset-window"], reset_cmd)
        self.assertEqual(replayed["status"], "ok", replayed)
        self.assertTrue(replayed["data"]["replayed"])
        self.assertEqual(replayed["data"]["reset_fields"], ["part_gap_ms"])

        self.controller.unregister_routes()

    async def test_native_perception_explicit_layer_shadowed_fields_and_reset_window(self):
        self.controller = self.make_controller(multi_config(delivery_mode="onebot_private"))
        await self.start_host()
        self.controller.register_routes()
        handlers = {route: handler for route, handler, _, _ in self.native.registered_web_apis}
        perceptions = {
            handler.__self__.controller.target_id: route
            for route, handler in handlers.items()
            if route.endswith("/perception-native") and handler.__self__.controller.role_id == "role-a"
        }
        first = perceptions["first"]

        role_before = (await _perception_request(handlers[first]))["data"]["model"]
        self.assertEqual(role_before["scope"], "role")
        self.assertEqual(role_before["shadowed_window_fields"], [])

        win_before = (await _perception_request(handlers[first], query=Query(layer="window")))["data"]["model"]
        self.assertEqual(win_before["scope"], "window")
        self.assertEqual(win_before["window_override_fields"], [])

        win_saved = await _perception_request(handlers[first + "/configure"], {
            "section": "model",
            "layer": "window",
            "command": {
                "operation_key": "perc-win-override",
                "edit_token": win_before["edit_token"],
                "changes": {"lunar_enabled": False, "almanac_enabled": True},
            },
        })
        self.assertEqual(win_saved["status"], "ok", win_saved)
        win_model = win_saved["data"]["status"]["model"]
        self.assertEqual(win_model["scope"], "window")
        self.assertFalse(win_model["settings"]["lunar_enabled"])
        self.assertTrue(win_model["settings"]["almanac_enabled"])
        self.assertEqual(win_model["window_override_fields"], ["almanac_enabled", "lunar_enabled"])

        # Role view reports both shadowed fields.
        role_after = (await _perception_request(handlers[first], query=Query(layer="role")))["data"]["model"]
        self.assertTrue(role_after["settings"]["lunar_enabled"])
        self.assertEqual(role_after["shadowed_window_fields"], ["almanac_enabled", "lunar_enabled"])

        # Configure supports reset_to_inherit directly on window layer.
        reset_via_cfg = await _perception_request(handlers[first + "/configure"], {
            "section": "model",
            "layer": "window",
            "command": {
                "operation_key": "perc-win-reset-one",
                "edit_token": win_model["edit_token"],
                "changes": {},
                "reset_to_inherit": ["almanac_enabled"],
            },
        })
        self.assertEqual(reset_via_cfg["status"], "ok", reset_via_cfg)
        self.assertEqual(reset_via_cfg["data"]["status"]["model"]["window_override_fields"], ["lunar_enabled"])

        # 1-click reset-window clears remaining override and reports clean role view.
        reset_all = await _perception_request(handlers[first + "/reset-window"], {
            "operation_key": "perc-win-reset-all",
            "layer": "role",
        })
        self.assertEqual(reset_all["status"], "ok", reset_all)
        self.assertEqual(reset_all["data"]["result"]["reset_fields"], ["lunar_enabled"])
        self.assertEqual(reset_all["data"]["status"]["model"]["shadowed_window_fields"], [])

        # Invalid layer rejected.
        bad = await _perception_request(handlers[first], query=Query(layer="invalid"))
        self.assertEqual(bad["data"]["code"], "perception_request_invalid")

        self.controller.unregister_routes()


class GroupLayerAndWildcardAPITests(GroupFixture, unittest.IsolatedAsyncioTestCase):
    async def test_group_rejects_wildcard_static_route_and_supports_layer_and_reset(self):
        config = multi_config(group_targets=[dict(
            target_id="all-groups", platform_id="qq-main",
            account_id="100", bot_id="bot-a", group_id="*",
        )])
        self.controller = self.make_controller(config)
        await self.start_host()
        self.controller.register_routes()
        routes = {path: handler for path, handler, _, _ in self.native.registered_web_apis}
        base = PREFIX + "/targets/all-groups/roles/" + digest("role-a")
        static_reply = base + "/reply"
        dynamic_reply = base + "/groups/<path:group_id>/reply"

        # Direct reads/writes on synthetic group_id='*' static route must be rejected.
        wild_status = await _group_request(routes[static_reply])
        self.assertEqual(wild_status["data"]["code"], "group_reply_target_required")
        wild_write = await _group_request(routes[static_reply + "/configure"], body={
            "operation_key": "wild-write",
            "edit_token": "0" * 64,
            "changes": {"enabled": False},
        })
        self.assertEqual(wild_write["data"]["code"], "group_reply_target_required")
        wild_reset = await _group_request(routes[static_reply + "/reset-window"], body={
            "operation_key": "wild-reset",
        })
        self.assertEqual(wild_reset["data"]["code"], "group_reply_target_required")
        # Read-only style listing still degrades cleanly to empty page for review scanners.
        wild_style = await _group_request(routes[static_reply + "/style"])
        self.assertEqual(wild_style["status"], "ok", wild_style)
        self.assertEqual(wild_style["data"]["items"], [])

        # Concrete group route defaults to window layer and supports ?layer=role.
        grp_win = (await _group_request(routes[dynamic_reply], group_id="300"))["data"]
        self.assertEqual(grp_win["scope"], "window")
        self.assertEqual(grp_win["window_override_fields"], [])

        grp_role = (await _group_request(routes[dynamic_reply], group_id="300", query=Query(layer="role")))["data"]
        self.assertEqual(grp_role["scope"], "role")
        self.assertEqual(grp_role["shadowed_window_fields"], [])

        # Override in group 300 window.
        new_gap = 2800
        saved = await _group_request(routes[dynamic_reply + "/configure"], group_id="300", body={
            "operation_key": "group-300-gap",
            "edit_token": grp_win["edit_token"],
            "changes": {"part_gap_ms": new_gap},
        })
        self.assertEqual(saved["status"], "ok", saved)
        self.assertEqual(saved["data"]["status"]["window_override_fields"], ["part_gap_ms"])

        # Reading role layer reports group 300 shadowing part_gap_ms.
        role_shadowed = (await _group_request(routes[dynamic_reply], group_id="300", query=Query(layer="role")))["data"]
        self.assertEqual(role_shadowed["shadowed_window_fields"], ["part_gap_ms"])
        self.assertEqual(role_shadowed["shadowed_windows"][0]["scope_kind"], "group")
        self.assertEqual(role_shadowed["shadowed_windows"][0]["native_scope_id"], "300")
        self.assertTrue(role_shadowed["shadowed_windows"][0]["is_current_window"])

        # 1-click reset clears the group override and restores role inheritance.
        reset = await _group_request(routes[dynamic_reply + "/reset-window"], group_id="300", body={
            "operation_key": "group-300-reset",
            "layer": "window",
        })
        self.assertEqual(reset["status"], "ok", reset)
        self.assertEqual(reset["data"]["reset_fields"], ["part_gap_ms"])
        self.assertEqual(reset["data"]["status"]["window_override_fields"], [])

        role_clean = (await _group_request(routes[dynamic_reply], group_id="300", query=Query(layer="role")))["data"]
        self.assertEqual(role_clean["shadowed_window_fields"], [])

        self.controller.unregister_routes()


if __name__ == "__main__":
    unittest.main()
