# -*- coding: utf-8 -*-
"""Regression tests for thinking-model LLM, probe, media, and gateway timeouts."""

from __future__ import annotations

import ast
import asyncio
import inspect
from pathlib import Path
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, patch

from tests import astrbot_data_root  # noqa: F401 - isolate AstrBot SDK data root


ROOT = Path(__file__).resolve().parents[1]


def _keyword_int_value(call: ast.Call, name: str):
    for kw in call.keywords:
        if kw.arg == name:
            if isinstance(kw.value, ast.Constant) and isinstance(kw.value.value, (int, float)):
                return kw.value.value
            if isinstance(kw.value, ast.Name):
                return kw.value.id
    return None


class ThinkingModelTimeoutContractTests(unittest.IsolatedAsyncioTestCase):
    def test_reality_host_context_and_screen_interpretation_defaults(self):
        from astrbot_host.native_extensions.reality.host_context import RealityHostContext
        from companion_v2.screen.interpretation import TIMEOUT_SECONDS, screen_interpretation_profile

        sig = inspect.signature(RealityHostContext.generate)
        self.assertGreaterEqual(sig.parameters["timeout_seconds"].default, 90)

        profile = screen_interpretation_profile("vision-primary")
        self.assertEqual(TIMEOUT_SECONDS, 60)
        self.assertEqual(profile.timeout_seconds, TIMEOUT_SECONDS)
        self.assertGreaterEqual(profile.timeout_seconds, 60)

    async def test_mobile_gateway_game_create_timeout_exceeds_quick_tunnel_and_handles_timeout(self):
        from astrbot_host.native_extensions.reality.mobile_gateway import (
            MOBILE_GAME_CREATE_TIMEOUT_SECONDS,
            MobileGatewayMixin,
        )

        # Must exceed quick_tunnel.start(timeout=40) so tunnel startup is never clipped.
        self.assertGreaterEqual(MOBILE_GAME_CREATE_TIMEOUT_SECONDS, 60.0)
        self.assertGreater(MOBILE_GAME_CREATE_TIMEOUT_SECONDS, 40.0)

        gateway = MobileGatewayMixin()
        gateway._mobile_authorize = lambda: {"user_id": "u-1"}
        gateway._mobile_request_payload = AsyncMock(return_value={"request_id": "req-1", "game_type": "gomoku"})
        gateway._mobile_token_from_request = lambda: "tok-1"
        gateway._mobile_json_error = lambda msg, code: ({"ok": False, "error": msg}, code)

        async def slow_create(*_a, **_k):
            await asyncio.sleep(5)
            return {"room_id": "r-1", "url": "http://127.0.0.1:6331/room/1"}

        fake_provider = NS(
            room_server=NS(local_base_url="http://127.0.0.1:6331"),
            mobile_status=lambda **_k: {"ready": True, "games": [{"game_type": "gomoku", "enabled": True}]},
            mobile_create_room=slow_create,
        )
        gateway.context = NS(
            get_all_stars=lambda: (NS(root_dir_name="astrbot_plugin_game_companion", activated=True, star_cls=fake_provider),),
        )
        gateway.v2_host_api = lambda: NS()
        with patch(
            "astrbot_host.native_extensions.reality.mobile_gateway.MOBILE_GAME_CREATE_TIMEOUT_SECONDS",
            0.02,
        ):
            body, status = await gateway.mobile_create_game_room()
        self.assertEqual(status, 504)
        self.assertTrue(body.get("uncertain"))
        self.assertFalse(body.get("ok"))

    async def test_together_bilibili_media_resolver_uses_widened_timeouts(self):
        from astrbot_host.native_extensions.together import media as together_media

        observed_timeouts = []

        class _StopSession:
            def __init__(self, *, timeout=None, headers=None):
                observed_timeouts.append(timeout)

            async def __aenter__(self):
                raise RuntimeError("stop-after-timeout-capture")

            async def __aexit__(self, *_a):
                return False

        resolver = together_media.BilibiliMediaResolver(ROOT)
        with patch.object(together_media, "ClientSession", _StopSession):
            with self.assertRaisesRegex(RuntimeError, "stop-after-timeout-capture"):
                await resolver.resolve("https://www.bilibili.com/video/BV1xx411c7mD", room_id="r-1")

        self.assertEqual(len(observed_timeouts), 1)
        self.assertEqual(observed_timeouts[0].total, 90)
        self.assertEqual(observed_timeouts[0].sock_read, 60)
        self.assertEqual(observed_timeouts[0].connect, 10)

    def test_dsh_reply_enables_streaming_and_widens_tool_call_timeout(self):
        dsh_path = ROOT / "astrbot_host" / "dsh" / "reply.py"
        tree = ast.parse(dsh_path.read_text(encoding="utf-8"), filename=str(dsh_path))
        found = 0
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id in {"MainAgentBuildConfig", "build_main_agent_config"}
            ):
                found += 1
                kw_map = {kw.arg: kw.value for kw in node.keywords}
                self.assertIsInstance(kw_map["streaming_response"], ast.Constant)
                self.assertIs(kw_map["streaming_response"].value, True)
                self.assertIsInstance(kw_map["tool_call_timeout"], ast.Constant)
                self.assertGreaterEqual(kw_map["tool_call_timeout"].value, 45)
        self.assertEqual(found, 1)

    def test_setup_and_model_probe_timeouts_are_at_least_45s(self):
        from astrbot_host import model_api, setup_api

        self.assertGreaterEqual(setup_api.MODEL_PROBE_TIMEOUT_SECONDS, 45.0)
        self.assertGreaterEqual(model_api.MODEL_PROBE_TIMEOUT_SECONDS, 45.0)
        status, hint = setup_api.SetupWebAPI._probe_error_hint(asyncio.TimeoutError())
        self.assertEqual(status, "timeout")
        self.assertIn("45", hint)

        model_api_path = ROOT / "astrbot_host" / "model_api.py"
        text = model_api_path.read_text(encoding="utf-8")
        self.assertIn("asyncio.wait_for(model.probe(), timeout=MODEL_PROBE_TIMEOUT_SECONDS)", text)


if __name__ == "__main__":
    unittest.main()
