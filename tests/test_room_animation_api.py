"""Role animation documents keep Dashboard-user and role scopes isolated."""

import base64
import io
import json
import zipfile
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from urllib.parse import urlencode

import tests.astrbot_data_root  # noqa: F401
from astrbot.api.web import PluginRequest, bind_request_context
from PIL import Image, ImageDraw
from starlette.requests import Request

from astrbot_host.page_api import PageWebAPI, PREFIX


SCOPE = json.dumps(["installation", "bot", "private", "角色甲"], ensure_ascii=False)
DOCUMENT = {"name": "角色甲", "enabled": True, "module": {"atlas": "data:image/png;base64,AA=="}}


class RoomAnimationApiTests(unittest.IsolatedAsyncioTestCase):
    async def call(self, api, scope=SCOPE, key="resident", *, value=None, version=None, username="admin", ysm=None, view=None):
        body_value = {"scope": scope, "key": key}
        if view:
            body_value["view"] = view
        if value is not None:
            body_value.update({"value": value, "version": version or ""})
        if ysm is not None:
            body_value = {"scope": scope, **ysm}
        body = json.dumps(body_value, ensure_ascii=False).encode("utf-8")

        async def receive():
            return {"type": "http.request", "body": body}

        read = value is None and ysm is None
        raw = Request({
            "type": "http",
            "method": "GET" if read else "POST",
            "path": PREFIX + "/page/room-animation" + ("/ysm" if ysm is not None else ""),
            "headers": [],
            "query_string": urlencode(body_value).encode("ascii") if read else b"",
        }, receive)
        with bind_request_context(PluginRequest(raw, username=username, plugin_name=PREFIX[1:])):
            if ysm is not None:
                response = await api.build_room_ysm()
            else:
                response = await (api.room_animation() if read else api.save_room_animation())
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

    async def test_ysm_view_preserves_old_artwork_without_transferring_it(self):
        with TemporaryDirectory() as directory:
            api = PageWebAPI(SimpleNamespace(data_root=Path(directory), _terminated=False))
            legacy = {**DOCUMENT, "module": {"atlas": "x" * 100000}}
            version = (await self.call(api, value=legacy))["data"]["version"]
            self.assertEqual((await self.call(api, view="ysm"))["data"], {"version": version, "value": None})
            invalid = await self.call(api, version=version, view="ysm", value={"ysm": {"format": "cottage.ysm.v1"}})
            self.assertEqual(invalid["status"], "error")
            cube = {"origin": [0, 0, 0], "size": [1, 1, 1], "uv": {"north": {"uv": [0, 0], "uv_size": [1, 1]}}}
            geometry = {"description": {"texture_width": 1, "texture_height": 1},
                        "bones": [{"name": "Waist", "cubes": [cube]}]}
            module = {"format": "cottage.ysm.v1", "geometry": geometry, "atlas": "data:image/png;base64,AA=="}
            actor = {"name": "角色甲", "id": "new", "enabled": True, "ysm": module}
            saved = await self.call(api, view="ysm", version=version, value={**actor, "paper": {"ignore": True}})
            conflict = await self.call(api, view="ysm", version=version, value=actor)
            self.assertEqual(conflict["data"]["code"], "room_animation_conflict")
            self.assertEqual((await self.call(api, view="ysm"))["data"]["value"], actor)
            hidden = {**actor, "enabled": False}
            await self.call(api, view="ysm", version=saved["data"]["version"], value=hidden)
            self.assertEqual((await self.call(api, view="ysm"))["data"]["value"], hidden)
            self.assertEqual((await self.call(api))["data"]["value"], {**hidden, "paper": legacy})

    async def test_ysm_handoff_and_preview_do_not_replace_the_resident(self):
        sheet = Image.new("RGB", (540, 300), "white")
        draw = ImageDraw.Draw(sheet)
        for x in [90, 270, 450]:
            draw.rectangle((x - 40, 12, x + 40, 88), "#675042")
            draw.rectangle((x - 36, 88, x + 36, 190), "#43715d")
            draw.rectangle((x - 24, 190, x + 24, 278), "#21374d")
        buf = io.BytesIO()
        sheet.save(buf, "PNG")
        ref = {"data_url": "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode(), "face_right": True}
        with TemporaryDirectory() as directory:
            api = PageWebAPI(SimpleNamespace(data_root=Path(directory), _terminated=False))
            await self.call(api, value=DOCUMENT)
            handoff = await self.call(api, ysm={"action": "handoff", **ref})
            ticket = handoff["data"]["ticket"]
            task = api._animation_exports["admin", ticket]
            with zipfile.ZipFile(io.BytesIO(task)) as archive:
                self.assertTrue(all(path == "TASK.md" or path.startswith("reference/") for path in archive.namelist()))
                self.assertIn("reference/crops/ref_back.png", archive.namelist())
                instructions = archive.read("TASK.md").decode()
                self.assertIn("面向右", instructions)
                self.assertIn("等我确认", instructions)
                self.assertIn("delivery/resident.zip", instructions)
                self.assertNotIn("角色甲", instructions)
            preview = (await self.call(api, ysm={"action": "preview", "head_percent": 29, **ref}))["data"]
            self.assertEqual(preview["head_percent"], 29)
            self.assertTrue(json.loads(base64.b64decode(preview["bbmodel"]))["elements"])
            loaded = await self.call(api, ysm={"action": "import", "zip": preview["zip"]})
            self.assertEqual(loaded["data"]["module"]["name"], "小屋住客")
            self.assertEqual(loaded["data"]["module"], preview["module"])
            wrong_zip = {"action": "import", "zip": base64.b64encode(task).decode()}
            error = await self.call(api, ysm=wrong_zip)
            self.assertIn("delivery/resident.zip", error["data"]["hint"])
            self.assertEqual((await self.call(api))["data"]["value"], DOCUMENT)

    async def test_ysm_recognizes_published_models_and_rejects_invalid_input(self):
        with TemporaryDirectory() as directory:
            api = PageWebAPI(SimpleNamespace(data_root=Path(directory), _terminated=False))
            def pack(data):
                return {"action": "import", "zip": base64.b64encode(data).decode()}

            for header in [b"YSGP", b"\xef\xbb\xbfYSGP\r\n"]:
                result = await self.call(api, ysm=pack(header))
                self.assertEqual(result["data"]["code"], "room_ysm_published")
            result = await self.call(api, ysm=pack(b"not a zip"))
            self.assertEqual(result["data"]["code"], "room_ysm_pack_invalid")
            result = await self.call(api, scope="", ysm=pack(b"YSGP"))
            self.assertEqual(result["status"], "error")
            self.assertNotEqual(result["data"]["code"], "room_ysm_published")

    async def test_rejects_unknown_document_keys_and_api_key_identity(self):
        with TemporaryDirectory() as directory:
            api = PageWebAPI(SimpleNamespace(data_root=Path(directory), _terminated=False))
            invalid = await self.call(api, key="../resident", value=DOCUMENT)
            self.assertEqual(invalid["data"]["code"], "room_animation_unavailable")
            unauthenticated = await self.call(api, username="api_key:fake")
            self.assertEqual(unauthenticated["data"]["code"], "dashboard_identity_required")


if __name__ == "__main__":
    unittest.main()
