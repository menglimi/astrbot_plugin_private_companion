"""Targeted regression tests for Arthur R3 (persona_designer draining-job lock)."""

from __future__ import annotations

import asyncio
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, patch

import tests.astrbot_data_root  # noqa: F401
from astrbot_host import persona_designer_api
from astrbot_host.persona_designer_api import PersonaDesignerWebAPI, PREFIX
from tests.test_persona_designer import response, state
from tests.test_persona_designer_api import request


class PersonaDesignerDrainingLockTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.temp = TemporaryDirectory(prefix="companion-design-r3-")
        self.addCleanup(self.temp.cleanup)
        self.provider = NS(
            kind="text",
            provider_config={"id": "design-model"},
            name="设计模型",
            text_chat=AsyncMock(return_value=NS(completion_text=response())),
        )
        self.context = NS(
            persona_manager=NS(personas_v3=[], get_persona_v3_by_id=lambda _: None),
            get_config=lambda **_: {"provider_settings": {"default_personality": "default"}},
            get_all_providers=lambda: [self.provider],
        )
        self.controller = NS(
            context=self.context,
            data_root=Path(self.temp.name),
            runtime=None,
            native_types=NS(is_text_provider=lambda p: p.kind == "text"),
            _terminated=False,
        )
        self.api = PersonaDesignerWebAPI(self.controller)
        self.routes = {(path, methods[0]): handler for path, handler, methods, _ in self.api.routes()}

    async def asyncTearDown(self):
        self.api.close()
        await asyncio.sleep(0)

    async def call(self, suffix, *, method="POST", body=None, username="admin"):
        with patch("astrbot_host.persona_designer_api.request", request(body, None, username)):
            return await self.routes[(PREFIX + suffix, method)]()

    def turn_body(self, req_id: str, **changes):
        return {"request_id": req_id, "action": "draft", "state": state(), **changes}

    async def test_two_slow_draining_cancels_do_not_permanently_lock_designer(self):
        release = asyncio.Event()

        async def stubborn(**_):
            try:
                await release.wait()
            except asyncio.CancelledError:
                await release.wait()
            return NS(completion_text=response())

        self.provider.text_chat.side_effect = stubborn
        try:
            with patch.object(persona_designer_api, "MODEL_TIMEOUT", 0.01):
                first = await asyncio.wait_for(self.call("/turn", body=self.turn_body("1" * 32)), 0.5)
                second = await asyncio.wait_for(self.call("/turn", body=self.turn_body("2" * 32)), 0.5)
            self.assertEqual(first["message"], "persona_designer_timeout")
            self.assertEqual(second["message"], "persona_designer_timeout")
            self.assertEqual(len(self.api.jobs), 2)

            # Previously len(self.jobs) >= 2 permanently locked out the 3rd turn!
            self.provider.text_chat.side_effect = None
            self.provider.text_chat.return_value = NS(completion_text=response(reply="第三轮恢复正常"))
            third = await self.call("/turn", body=self.turn_body("3" * 32))
            self.assertEqual(third["status"], "ok", third)
            self.assertEqual(third["data"]["reply"], "第三轮恢复正常")
        finally:
            release.set()
            await asyncio.sleep(0)
            await asyncio.sleep(0)
        self.assertFalse(self.api.jobs)

    async def test_draining_cap_enforced_and_expires_after_drain_timeout(self):
        release = asyncio.Event()

        async def stubborn(**_):
            try:
                await release.wait()
            except asyncio.CancelledError:
                await release.wait()
            return NS(completion_text=response())

        self.provider.text_chat.side_effect = stubborn
        try:
            with (
                patch.object(persona_designer_api, "MODEL_TIMEOUT", 0.01),
                patch.object(persona_designer_api, "MAX_DRAINING_JOBS", 2),
                patch.object(persona_designer_api, "DRAIN_TIMEOUT", 0.03),
            ):
                await self.call("/turn", body=self.turn_body("a" * 32))
                await self.call("/turn", body=self.turn_body("b" * 32))
                blocked = await self.call("/turn", body=self.turn_body("c" * 32))
                self.assertEqual(blocked["message"], "persona_designer_busy")

                await asyncio.sleep(0.05)
                self.provider.text_chat.side_effect = None
                self.provider.text_chat.return_value = NS(completion_text=response(reply="超时排空后解锁"))
                recovered = await self.call("/turn", body=self.turn_body("d" * 32))
                self.assertEqual(recovered["status"], "ok", recovered)
                self.assertEqual(recovered["data"]["reply"], "超时排空后解锁")
        finally:
            release.set()
            await asyncio.sleep(0)
            await asyncio.sleep(0)


if __name__ == "__main__":
    unittest.main()
