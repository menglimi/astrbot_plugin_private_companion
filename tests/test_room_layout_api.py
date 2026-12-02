"""Room layouts survive Dashboard reloads and keep user and role boundaries."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from urllib.parse import urlencode

import tests.astrbot_data_root  # noqa: F401
from astrbot.api.web import PluginRequest, bind_request_context
from starlette.requests import Request

from astrbot_host.page_api import PageWebAPI, PREFIX


SCOPE = json.dumps(["installation", "bot", "private", "角色甲"], ensure_ascii=False)
LAYOUT = {"version": 1, "houseStyle": "cabin", "items": {
    "desk": {"x": 1.25, "y": 0, "z": -3, "rotation": 45, "style": "oak",
             "model": "basic", "surface": "floor", "stored": True},
}}


class RoomLayoutApiTests(unittest.IsolatedAsyncioTestCase):
    async def call(self, api, scope, *, layout=None, username="admin"):
        async def receive():
            body = json.dumps({"scope": scope, "layout": layout}, ensure_ascii=False).encode("utf-8")
            return {"type": "http.request", "body": body}

        raw = Request({"type": "http", "method": "GET" if layout is None else "POST",
                       "path": PREFIX + "/page/room-layout", "headers": [],
                       "query_string": urlencode({"scope": scope}).encode("ascii") if layout is None else b""},
                      receive)
        with bind_request_context(PluginRequest(raw, username=username, plugin_name=PREFIX[1:])):
            response = await (api.room_layout() if layout is None else api.save_room_layout())
        return response if isinstance(response, dict) else json.loads(response.body)

    async def test_round_trip_after_restarting_the_api_and_switching_roles(self):
        with TemporaryDirectory() as directory:
            controller = SimpleNamespace(data_root=Path(directory), _terminated=False)
            api = PageWebAPI(controller)
            self.assertIsNone((await self.call(api, SCOPE))["data"]["layout"])
            self.assertTrue((await self.call(api, SCOPE, layout=LAYOUT))["data"]["saved"])
            restarted = PageWebAPI(controller)
            self.assertEqual((await self.call(restarted, SCOPE))["data"]["layout"], LAYOUT)
            self.assertIsNone((await self.call(restarted, SCOPE.replace("甲", "乙")))["data"]["layout"])
            self.assertIsNone((await self.call(restarted, SCOPE, username="another"))["data"]["layout"])
            self.assertEqual((await self.call(restarted, SCOPE, username="api_key:fake"))["data"]["code"],
                             "dashboard_identity_required")
            invalid = {**LAYOUT, "items": {"desk": {"rotation": float("inf")}}}
            self.assertEqual((await self.call(restarted, SCOPE, layout=invalid))["data"]["code"],
                             "room_layout_invalid")
            self.assertEqual((await self.call(restarted, SCOPE))["data"]["layout"], LAYOUT)
