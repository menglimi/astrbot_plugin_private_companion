"""Role animation documents keep Dashboard-user and role scopes isolated."""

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
DOCUMENT = {"name": "角色甲", "enabled": True, "module": {"atlas": "data:image/png;base64,AA=="}}


class RoomAnimationApiTests(unittest.IsolatedAsyncioTestCase):
    async def call(self, api, scope=SCOPE, key="resident", *, value=None, version=None, username="admin"):
        body_value = {"scope": scope, "key": key}
        if value is not None:
            body_value.update({"value": value, "version": version or ""})
        body = json.dumps(body_value, ensure_ascii=False).encode("utf-8")

        async def receive():
            return {"type": "http.request", "body": body}

        raw = Request({
            "type": "http",
            "method": "GET" if value is None else "POST",
            "path": PREFIX + "/page/room-animation",
            "headers": [],
            "query_string": urlencode({"scope": scope, "key": key}).encode("ascii") if value is None else b"",
        }, receive)
        with bind_request_context(PluginRequest(raw, username=username, plugin_name=PREFIX[1:])):
            response = await (api.room_animation() if value is None else api.save_room_animation())
        return response if isinstance(response, dict) else json.loads(response.body)

    async def test_round_trip_uses_document_versions_and_keeps_scopes_separate(self):
        with TemporaryDirectory() as directory:
            controller = SimpleNamespace(data_root=Path(directory), _terminated=False)
            api = PageWebAPI(controller)
            self.assertEqual((await self.call(api))["data"], {"value": None, "version": ""})

            saved = (await self.call(api, value=DOCUMENT))["data"]
            self.assertEqual(set(saved), {"version"})
            saved["value"] = DOCUMENT
            self.assertTrue(saved["version"])
            self.assertEqual((await self.call(api))["data"], saved)

            for key in ("draft-builtin", "draft-" + "f" * 32, "template-" + "e" * 32):
                await self.call(api, key=key, value=DOCUMENT)
                self.assertEqual((await self.call(api, key=key))["data"]["value"], DOCUMENT)
            conflict = await self.call(api, value={"name": "旧版本"})
            self.assertEqual(conflict["data"]["code"], "room_animation_conflict")
            restarted = PageWebAPI(controller)
            self.assertEqual((await self.call(restarted))["data"], saved)
            self.assertEqual((await self.call(restarted, username="another"))["data"]["value"], None)
            other_role = await self.call(restarted, scope=SCOPE.replace("甲", "乙"))
            self.assertEqual(other_role["data"]["value"], None)

    async def test_rejects_unknown_document_keys_and_api_key_identity(self):
        with TemporaryDirectory() as directory:
            api = PageWebAPI(SimpleNamespace(data_root=Path(directory), _terminated=False))
            invalid = await self.call(api, key="../resident", value=DOCUMENT)
            self.assertEqual(invalid["data"]["code"], "room_animation_unavailable")
            unauthenticated = await self.call(api, username="api_key:fake")
            self.assertEqual(unauthenticated["data"]["code"], "dashboard_identity_required")


if __name__ == "__main__":
    unittest.main()
