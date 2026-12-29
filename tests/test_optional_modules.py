"""Dashboard module downloads use an account-local, replace-on-success cache."""

import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from urllib.parse import urlencode

import tests.astrbot_data_root  # noqa: F401
from astrbot.api.web import PluginRequest, bind_request_context
from starlette.requests import Request

from astrbot_host.optional_modules import REQUIRED_FILES
from astrbot_host.page_api import PREFIX, PageWebAPI


MODULE = "misans-fonts"


class ModuleApiTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.controller = SimpleNamespace(data_root=Path(temp.name))
        self.api = PageWebAPI(self.controller)
        self.version = "1.0.0"
        self.bad_payload = False
        self.paths = []
        get = patch("astrbot_host.optional_modules.aiohttp.ClientSession.get", side_effect=self.get)
        get.start()
        self.addCleanup(get.stop)

    def get(self, url, **kwargs):
        self.paths.append(url)
        self.assertNotIn("role-animation-studio", url)
        data = self.version.encode()
        files = [{"path": name, "size": len(data), "sha256": hashlib.sha256(data).hexdigest()}
                 for name in REQUIRED_FILES[MODULE]]
        info = {"id": MODULE, "version": self.version, "total_size": len(files) * len(data)}
        if "catalog.json" in url:
            entry = dict(info, tag=MODULE + "-v" + self.version, manifest="modules/misans-fonts/manifest.json")
            data = json.dumps({"schema": 1, "modules": [entry]}).encode()
        elif url.endswith("manifest.json"):
            data = json.dumps(dict(info, schema=1, files=files)).encode()
        elif self.bad_payload and url.endswith("MiSans-Regular.woff2"):
            data = b"X" * len(data)

        class Response:
            status = 200

            async def __aenter__(self):
                self.content = self
                return self

            async def __aexit__(self, *args):
                pass

            async def iter_chunked(self, limit):
                yield data

        return Response()

    async def call(self, *, user="alice", action="", module_id=MODULE, content=False, refresh=False):
        query = {"id": module_id} if content else {"refresh": "1"} if refresh else {}
        path = PREFIX + "/page/optional-modules" + ("/content" if content else "")
        method = "POST" if action else "GET"
        handler = next(fn for route, fn, methods, _ in self.api.routes() if route == path and method in methods)

        async def receive():
            payload = {"id": module_id, "action": action, "version": self.version}
            return {"type": "http.request", "body": json.dumps(payload).encode()}

        raw = Request({"type": "http", "method": method, "path": path, "headers": [],
                       "query_string": urlencode(query).encode()}, receive)
        with bind_request_context(PluginRequest(raw, username=user, plugin_name=PREFIX[1:])):
            reply = await handler()
        return (reply if isinstance(reply, dict) else json.loads(reply.body))["data"]

    async def test_independent_install_offline_read_user_isolation_and_removal(self):
        self.assertEqual((await self.call(refresh=True))["available"][MODULE]["version"], self.version)
        self.assertEqual((await self.call(action="install"))["version"], self.version)
        self.assertEqual(len(self.paths), 6)
        self.paths.clear()
        self.api = PageWebAPI(self.controller)
        self.assertEqual(set((await self.call(content=True))["files"]),
                         {"MiSans-Regular.woff2", "MiSans-Demibold.woff2"})
        self.assertFalse((await self.call(user="bob"))["installed"])
        self.assertFalse(await self.call(user="bob", content=True))
        retired = await self.call(content=True, module_id="role-animation-studio")
        self.assertEqual(retired["code"], "module_unknown")
        await self.call(action="remove")
        self.assertFalse((await self.call())["installed"])
        self.assertFalse(self.paths)

    async def test_bad_update_preserves_cache_and_retry_replaces_it(self):
        await self.call(action="install")
        previous = await self.call(content=True)
        self.version = "1.0.1"
        self.bad_payload = True
        self.assertEqual((await self.call(action="install"))["code"], "module_invalid")
        self.assertEqual(await self.call(content=True), previous)
        self.bad_payload = False
        await self.call(action="install")
        self.assertEqual((await self.call(content=True))["version"], self.version)
        self.assertFalse(list(self.controller.data_root.rglob("*.tmp")))

    async def test_unknown_module_and_non_dashboard_requests_are_rejected_locally(self):
        self.assertEqual((await self.call(action="install", module_id="../other"))["code"], "module_unknown")
        self.assertEqual((await self.call(user="api_key:demo", action="install"))["code"],
                         "dashboard_identity_required")
        self.assertFalse(self.paths)
