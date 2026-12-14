"""Tests for generic call_id disambiguation and sanitized upstream tool rejection pass-through."""

from __future__ import annotations

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock

from tests import test_astrbot_staging_host as _host_import  # noqa: F401
from astrbot_host.core_reply_tool_execution import CoreReplyToolExecutor, _is_generic_tool_call_id
from astrbot_host.core_reply_tools import native_tool_name
from astrbot_host.native_extensions.image_native.adapter import NativeImageProvider, scope_key
from astrbot_host.native_extensions.image_native.nai_backend import NAIImageBackend
from astrbot_host.native_extensions.image_native.owner import NativeImageOwner
from astrbot_host.native_extensions.image_native.types import ImageInvocation
from companion_v2.conversation.external_tools import ExternalToolResponse
from companion_v2.conversation.tool_failures import (
    failure_guidance,
    retry_disposition_for,
    sanitize_upstream_detail,
)
from tests.test_core_reply_tools import CoreReplyToolFixture


class GenericCallIdAndUpstreamErrorTests(CoreReplyToolFixture, unittest.IsolatedAsyncioTestCase):
    async def test_gemini_astrbot_invoke_tool_distinct_calls_do_not_conflict(self):
        first = await self.call_native("device.play", {"query": "track-a"}, call_id="astrbot_invoke_tool")
        second = await self.call_native("device.play", {"query": "track-b"}, call_id="astrbot_invoke_tool")
        self.assertEqual(first["state"], "succeeded")
        self.assertEqual(second["state"], "succeeded")
        self.assertNotEqual(first["invocation_id"], second["invocation_id"])
        self.assertEqual(len(self.extension_calls), 2)

    async def test_gemini_astrbot_invoke_tool_identical_args_still_dedupe(self):
        first = await self.call_native("device.play", {"query": "same-track"}, call_id="astrbot_invoke_tool")
        replay = await self.call_native("device.play", {"query": "same-track"}, call_id="astrbot_invoke_tool")
        self.assertEqual(first["state"], "succeeded")
        self.assertEqual(replay["invocation_id"], first["invocation_id"])
        self.assertEqual(len(self.extension_calls), 1)

    async def test_direct_native_tool_name_call_id_disambiguates_and_dedupes(self):
        tool_call_id = native_tool_name("device.play")
        self.assertTrue(_is_generic_tool_call_id(tool_call_id, "device.play"))
        self.assertTrue(_is_generic_tool_call_id("astrbot_invoke_tool", "image.edit"))
        self.assertFalse(_is_generic_tool_call_id("call_unique_01", "image.edit"))

        first = await self.call_native("device.play", {"query": "song-1"}, call_id=tool_call_id)
        second = await self.call_native("device.play", {"query": "song-2"}, call_id=tool_call_id)
        dup = await self.call_native("device.play", {"query": "song-1"}, call_id=tool_call_id)
        self.assertEqual(first["state"], "succeeded")
        self.assertEqual(second["state"], "succeeded")
        self.assertNotEqual(first["invocation_id"], second["invocation_id"])
        self.assertEqual(dup["invocation_id"], first["invocation_id"])
        self.assertEqual(len(self.extension_calls), 2)

    async def test_unique_call_id_rebound_to_different_args_still_conflicts(self):
        first = await self.call_native("device.play", {"query": "music"}, call_id="call_unique_abc")
        conflict = await self.call_native("device.play", {"query": "other"}, call_id="call_unique_abc")
        self.assertEqual(first["state"], "succeeded")
        self.assertEqual(conflict["code"], "tool_call_conflict")
        self.assertEqual(len(self.extension_calls), 1)

    async def test_local_generic_call_id_disambiguates_and_dedupes(self):
        executor = CoreReplyToolExecutor(self.app)
        session = NS(context=self.context, turn_id="turn-local-1")
        runs: list[str] = []

        def make_cmd(tag: str):
            def _cmd(_identifier):
                runs.append(tag)
                return {"state": "succeeded", "effect": "none", "tag": tag}
            return _cmd

        r1 = executor.local(session, "astrbot_invoke_tool", "memo.create", {"title": "A"}, make_cmd("A"))
        r2 = executor.local(session, "astrbot_invoke_tool", "memo.create", {"title": "B"}, make_cmd("B"))
        r1_dup = executor.local(session, "astrbot_invoke_tool", "memo.create", {"title": "A"}, make_cmd("A-again"))

        self.assertEqual(r1["tag"], "A")
        self.assertEqual(r2["tag"], "B")
        self.assertTrue(r1_dup["replayed"])
        self.assertEqual(r1_dup["tag"], "A")
        self.assertEqual(runs, ["A", "B"])

    async def test_upstream_policy_error_detail_propagates_through_executor_snapshot(self):
        raw_detail = (
            "🚫 上游返回 HTTP 400：暂时禁止消耗 Anlas；"
            "仅支持单张文生图、steps≤28、总像素≤1048576，且不含收费参考图。"
        )

        async def policy_blocked(invocation):
            return ExternalToolResponse(
                invocation.invocation_id,
                invocation.context.key,
                invocation.arguments_hash,
                invocation.descriptor.binding,
                "failed",
                "not_committed",
                operation_id="op-policy-1",
                receipt_ref="rcpt-policy-1",
                error_code="nai_upstream_policy_blocked",
                error_detail=raw_detail,
            )

        self.extension_behavior = policy_blocked
        result = await self.call_native("device.play", {"query": "cos"}, call_id="astrbot_invoke_tool")
        self.assertEqual(result["state"], "failed")
        self.assertEqual(result["code"], "nai_upstream_policy_blocked")
        self.assertEqual(result["retry_disposition"], "stop")
        self.assertIn("暂时禁止消耗 Anlas", result["upstream_detail"])
        self.assertNotIn("🚫", result["upstream_detail"])


class UpstreamFailureGuidanceAndSanitizationTests(unittest.TestCase):
    def test_sanitize_upstream_detail_redacts_secrets_and_blocks_auth_noise(self):
        clean = sanitize_upstream_detail(
            "🚫 上游返回 HTTP 400：暂时禁止消耗 Anlas；仅支持单张文生图 https://relay.example/v1 sk-1234567890abcdef"
        )
        self.assertIn("暂时禁止消耗 Anlas", clean)
        self.assertNotIn("relay.example", clean)
        self.assertNotIn("sk-1234567890abcdef", clean)
        self.assertNotIn("🚫", clean)

        self.assertEqual(sanitize_upstream_detail("401 unauthorized; must-not-save"), "")
        self.assertEqual(sanitize_upstream_detail("HTTP 403 Forbidden api_key=secret"), "")
        self.assertLessEqual(len(sanitize_upstream_detail("很长的上游限制说明" * 20)), 80)

    def test_nai_policy_and_rejection_guidance_align_with_stop_disposition(self):
        self.assertEqual(retry_disposition_for("nai_upstream_policy_blocked", "failed"), "stop")
        self.assertEqual(retry_disposition_for("nai_request_rejected", "failed"), "stop")
        self.assertEqual(retry_disposition_for("native_endpoint_rejected", "failed"), "stop")

        policy_g = failure_guidance(
            "nai_upstream_policy_blocked",
            "failed",
            action="image.edit",
            upstream_detail="🚫 上游返回 HTTP 400：暂时禁止消耗 Anlas；仅支持单张文生图、不含收费参考图。",
        )
        self.assertIn("暂时禁止消耗 Anlas", policy_g["reason"])
        self.assertIn("停止调用", policy_g["next_step"])
        self.assertNotIn("核对当前参数与参考图设置后再试", policy_g["next_step"])
        self.assertIn("不要把原因归咎于本地插件", policy_g["next_step"])

        rejected_g = failure_guidance(
            "nai_request_rejected",
            "failed",
            action="image.edit",
            upstream_detail="上游请求失败",
        )
        self.assertIn("上游请求失败", rejected_g["reason"])
        self.assertIn("停止重复调用", rejected_g["next_step"])
        self.assertNotIn("核对当前参数与参考图设置后再试", rejected_g["next_step"])

        backend_g = failure_guidance("native_endpoint_rejected", "failed", action="image.generate")
        self.assertIn("停止自动重试", backend_g["next_step"])
        self.assertNotIn("调整后再试", backend_g["next_step"])

    def test_nai_backend_classifies_anlas_policy_block_and_keeps_generic_400_distinct(self):
        starbridge_block = {
            "handled": True,
            "image_path": "",
            "reason": "http_400",
            "http_status": 400,
            "retryable": False,
            "note": "🚫 上游返回 HTTP 400：暂时禁止消耗 Anlas；仅支持单张文生图、steps≤28、总像素≤1048576，且不含收费参考图。",
        }
        code, status, detail, confirmed, retryable = NAIImageBackend._classify_failure(starbridge_block)
        self.assertEqual(code, "nai_upstream_policy_blocked")
        self.assertEqual(status, 400)
        self.assertTrue(confirmed)
        self.assertFalse(retryable)
        self.assertIn("暂时禁止消耗 Anlas", detail)

        http_402 = {
            "handled": True,
            "image_path": "",
            "http_status": 402,
            "note": "🚫 Payment Required",
        }
        code402, status402, _, confirmed402, _ = NAIImageBackend._classify_failure(http_402)
        self.assertEqual(code402, "nai_upstream_policy_blocked")
        self.assertEqual(status402, 402)
        self.assertTrue(confirmed402)

        generic_400 = {
            "handled": True,
            "image_path": "",
            "reason": "http_400",
            "http_status": 400,
            "note": "🚫 上游返回 HTTP 400：上游请求失败",
        }
        code400, status400, detail400, confirmed400, _ = NAIImageBackend._classify_failure(generic_400)
        self.assertEqual(code400, "nai_request_rejected")
        self.assertEqual(status400, 400)
        self.assertTrue(confirmed400)
        self.assertIn("上游请求失败", detail400)


class AdapterOperationErrorDetailTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temporary = TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.fences = 0
        self.api = NS(
            status=lambda: {
                "call_mode": "openai",
                "reference_supported": True,
                "characters_supported": False,
                "api_profile": "starbridge",
                "default_model": "nai-diffusion-5-full",
                "default_style": "custom",
                "default_size": "竖图",
                "prompt_format": "nai tag模式",
                "reference_mode": "director",
                "artist_slot_name": "主画风",
                "api_key": "must-not-be-projected",
            },
            capability_status=lambda owner: {"available": True, "reason": "ready"},
            generate_for_companion=AsyncMock(),
        )
        metadata = NS(activated=True, star_cls=NS(extension_api=self.api))
        self.context = NS(get_registered_star=lambda _name: metadata)
        self.backend = NAIImageBackend(self.context, self.root / "transport")

    async def _dispatch(self):
        self.fences += 1

    async def test_adapter_operation_error_detail_exposes_confirmed_refusal_and_hides_unconfirmed(self):
        owner = NativeImageOwner(self.root / "owner-detail", self.backend, generation="gen-detail")
        adapter = NativeImageProvider(owner, package_version="test")
        self.addAsyncCleanup(adapter.close)

        ctx = {
            "installation_id": "inst-1",
            "platform": "qq",
            "account_id": "acc-1",
            "bot_id": "bot-1",
            "scope_kind": "private",
            "native_scope_id": "u-1",
        }
        scoped_key = scope_key(ctx)

        self.api.generate_for_companion.return_value = {
            "handled": True,
            "image_path": "",
            "reason": "http_400",
            "http_status": 400,
            "retryable": False,
            "note": "🚫 上游返回 HTTP 400：暂时禁止消耗 Anlas；不含收费参考图。https://secret.relay/v1",
        }
        scoped_inv = ImageInvocation(
            scoped_key,
            "inv-policy-1",
            "req-policy-1",
            "origin",
            "generate",
            "original",
        )
        settled = await owner.execute(scoped_inv, before_dispatch=self._dispatch)
        self.assertEqual(settled["state"], "failed")
        self.assertEqual(settled["error"], "nai_upstream_policy_blocked")
        detail = adapter.operation_error_detail({"context": ctx}, settled["id"])
        self.assertIsNotNone(detail)
        self.assertIn("暂时禁止消耗 Anlas", detail)
        self.assertNotIn("secret.relay", detail)

        # Unconfirmed opaque failure must NEVER leak detail through operation_error_detail.
        self.api.generate_for_companion.return_value = {
            "handled": True,
            "image_path": "",
            "note": "401 unauthorized; must-not-save",
        }
        unconfirmed_inv = ImageInvocation(
            scoped_key,
            "inv-unconfirmed-1",
            "req-unconfirmed-1",
            "origin",
            "generate",
            "original",
        )
        unconfirmed_op = await owner.execute(unconfirmed_inv, before_dispatch=self._dispatch)
        self.assertEqual(unconfirmed_op["state"], "unknown")
        self.assertIsNone(adapter.operation_error_detail({"context": ctx}, unconfirmed_op["id"]))
