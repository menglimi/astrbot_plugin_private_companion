"""Tests for NAI 3-mode negative, auto_send + review gate, private_interrupt_mode, LivingMemory, lean host tools."""

from __future__ import annotations

import asyncio
import base64
from datetime import datetime, timezone
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock

from astrbot.core.agent.tool import FunctionTool, ToolSet
from astrbot.core.message.components import Image, Plain
from astrbot.core.message.message_event_result import MessageChain
from mcp.types import CallToolResult, ImageContent

from astrbot_host.core_reply import (
    CORE_REPLY_CONTEXT_EXTRA,
    prepare_core_reply_event,
    private_reply_interrupted,
)
from astrbot_host.core_reply_decision import prepare_core_reply_decision
from astrbot_host.core_reply_tools import (
    CoreReplyToolSession,
    inject_core_reply_tools,
    is_lean_preserved_host_tool,
)
from astrbot_host.functional_commands import FunctionalCommand, command_instruction
from astrbot_host.native_extensions.image_native.adapter import NativeImageProvider
from astrbot_host.native_extensions.image_native.nai_backend import NAIImageBackend
from astrbot_host.native_extensions.image_native.types import ImageInvocation
from companion_v2.adapters.astrbot.memory_owner import (
    REASON_OWNERSHIP_SELF,
    REASON_THIRD_PARTY_UNMANAGED,
    read_memory_companion_status,
    read_memory_ownership,
)
from companion_v2.capabilities.ownership import RENDER_EXTERNAL, RENDER_SELF
from companion_v2.configuration.models import ConfigLayer, ConfigTarget
from companion_v2.conversation.media.output_settings import (
    DEFAULTS as IMAGE_DEFAULTS,
    ImageOutputConfigurationOwner,
    configuration_fields as image_config_fields,
    resolve_nai_negative_prompt,
)
from companion_v2.conversation.media.review import (
    GROUP as REVIEW_GROUP,
    ImageReviewConfigurationOwner,
    configuration_fields as review_config_fields,
)
from companion_v2.conversation.reply_settings import (
    PRIVATE_INTERRUPT_DEFAULTS,
    PRIVATE_INTERRUPT_MODES,
    configuration_fields as reply_config_fields,
    validate as validate_reply_settings,
)
from companion_v2.conversation.segmentation import SegmentationPolicy
from companion_v2.execution.models import TaskContext
from companion_v2.foundation.outcome import Outcome
from companion_v2.foundation.refs import (
    AudienceRef,
    ScopeKind,
    ScopeRef,
    SubjectKind,
    SubjectRef,
)
from companion_v2.identity_policy.models import (
    AuthenticatedHostPrincipal,
    ResolvedIdentity,
    RoleBinding,
)
from companion_v2.memory.configuration import (
    OWNERSHIP_DEFAULTS,
    configuration_fields as memory_config_fields,
)
from companion_v2.storage.runtime import StorageRuntime


def _make_valid_png() -> bytes:
    import io
    from PIL import Image as PILImage
    buf = io.BytesIO()
    PILImage.new("RGB", (4, 4), color=(120, 180, 240)).save(buf, format="PNG")
    return buf.getvalue()


_PNG_1X1 = _make_valid_png()


def _make_context(scope_kind: ScopeKind = ScopeKind.PRIVATE) -> TaskContext:
    inst = "inst-1"
    scope = ScopeRef(
        inst, "aiocqhttp", scope_kind,
        "group-77" if scope_kind is ScopeKind.GROUP else "user-77",
        "bot-1", "acc-1", "conv-1", "sess-1",
    )
    user = SubjectRef(inst, SubjectKind.HUMAN, "user-77")
    role = SubjectRef(inst, SubjectKind.BOT, "role-1")
    identity = ResolvedIdentity(
        AuthenticatedHostPrincipal(inst, "host-1", "aiocqhttp", "native-acc", "bot-1", "acc-1"),
        user, "bind-1", 2, 7,
    )
    return TaskContext(identity, RoleBinding(scope, role, 1), AudienceRef(scope, (user,)))


class _StubTool(FunctionTool):
    def __init__(self, name: str):
        super().__init__(name=name, description=f"stub {name}", parameters={"type": "object", "properties": {}})

    async def call(self, context, **kwargs):
        return "ok"


class _FakeEvent:
    def __init__(self, origin: str = "qq-main:FriendMessage:user-77"):
        self.unified_msg_origin = origin
        self.message_str = ""
        self._extras: dict = {}
        self.sent: list = []

    def get_extra(self, key, default=None):
        return self._extras.get(key, default)

    def set_extra(self, key, value):
        self._extras[key] = value

    def get_platform_name(self):
        return "aiocqhttp"

    async def send(self, message, *args, **kwargs):
        self.sent.append(message)
        return True


class NaiNegativeThreeModeTests(unittest.IsolatedAsyncioTestCase):
    def test_resolve_nai_negative_prompt_three_modes(self):
        # 1) safe_default -> keep NAI UC base, merge only per-call user exclusions
        neg, mode = resolve_nai_negative_prompt(
            {"negative_prompt": "glasses, lowres"}, "image.generate",
            {**IMAGE_DEFAULTS, "negative_mode": "safe_default", "negative_prompt": "blurry"},
        )
        self.assertEqual(mode, "merge")
        self.assertEqual(neg, "glasses, lowres")

        # 2) merge -> merge role negative + per-call negative (deduped) on top of NAI UC
        neg, mode = resolve_nai_negative_prompt(
            {"negative_prompt": "Lowres, extra fingers"}, "image.generate",
            {**IMAGE_DEFAULTS, "negative_mode": "merge", "negative_prompt": "lowres, watermark"},
        )
        self.assertEqual(mode, "merge")
        self.assertEqual(neg, "lowres, watermark, extra fingers")

        # 3) replace -> replace NAI default UC with role + per-call negative
        neg, mode = resolve_nai_negative_prompt(
            {"negative_prompt": "nsfw"}, "image.generate",
            {**IMAGE_DEFAULTS, "negative_mode": "replace", "negative_prompt": "bad anatomy"},
        )
        self.assertEqual(mode, "replace")
        self.assertEqual(neg, "bad anatomy, nsfw")

    async def test_nai_backend_forwards_negative_mode_and_prefers_effective_negative(self):
        with tempfile.TemporaryDirectory(prefix="nai-neg-") as tmp:
            tmp_path = Path(tmp)
            out_img = tmp_path / "out.png"
            out_img.write_bytes(_PNG_1X1)
            captured_requests: list[dict] = []

            class _FakeNAIApi:
                def status(self):
                    return {"call_mode": "novelai", "operations": ["generate", "edit"], "prompt_format": "nai"}

                def capability_status(self, _caller):
                    return {"available": True, "operations": ["generate", "edit"]}

                async def generate_for_companion(self, _caller, request):
                    captured_requests.append(dict(request))
                    return {
                        "handled": True,
                        "image_path": str(out_img),
                        "metadata": {"effective_negative": "nai_uc_base, extra_fingers"},
                    }

            fake_star = NS(activated=True, star_cls=NS(extension_api=_FakeNAIApi()))
            ctx = NS(get_registered_star=lambda _name: fake_star)
            backend = NAIImageBackend(ctx, tmp_path / "work")
            invocation = ImageInvocation(
                scope_key="scope-1",
                request_id="req-1",
                invocation_id="inv-1",
                origin_key="orig-1",
                operation="generate",
                prompt="1girl, piano",
                negative_prompt="extra_fingers",
                envelope={
                    "tool_call_id": "daily-outfit",
                    "nai_prompt": {
                        "positive": "1girl, piano",
                        "negative": "extra_fingers",
                        "negative_mode": "merge",
                    },
                    "arguments": {"prompt": "1girl, piano"},
                },
            )
            res = await backend.execute(invocation, (), lambda: None)
            self.assertEqual(len(captured_requests), 1)
            self.assertEqual(captured_requests[0]["negative_mode"], "merge")
            self.assertEqual(captured_requests[0]["negative"], "extra_fingers")
            self.assertEqual(res.receipt["negative_mode"], "merge")
            self.assertEqual(res.receipt["generation_prompt"]["negative"], "nai_uc_base, extra_fingers")


class AutoSendAndInterruptTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="img-deliv-")
        self.addCleanup(self._tmp.cleanup)
        self.runtime = StorageRuntime.open(data_root=Path(self._tmp.name) / "v2", installation_id="inst-1")
        self.addCleanup(self.runtime.close)

    def _make_fake_image(self):
        return NS(
            descriptor=NS(mime_type="image/png"),
            content=_PNG_1X1,
            data_base64=base64.b64encode(_PNG_1X1).decode("ascii"),
        )

    async def test_auto_send_delivers_in_private_and_gates_nsfw_in_group(self):
        # 1) Private chat auto_send (default): sends directly, omits ImageContent when inspect=False
        priv_ctx = _make_context(ScopeKind.PRIVATE)
        event = _FakeEvent()
        app = NS(runtime=self.runtime, tools=NS(semantic=None), tasks=NS(now=lambda: datetime.now(timezone.utc)))
        prepared = {"channel": "private", "context": priv_ctx, "event_id": "e1", "event_ref": "r1"}

        async def _auth(_p):
            return Outcome.success(True)

        prepare_core_reply_event(event, prepared, authorize=_auth, application=app)
        state = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
        session = CoreReplyToolSession(event, state, app)
        result = {"state": "succeeded", "ok": True, "artifact_ids": ["imgart_1"]}
        encoded = await session._maybe_auto_send_generated_images(
            "image.generate", "call-1", result, [self._make_fake_image()]
        )
        self.assertIsInstance(encoded, str)
        parsed = json.loads(encoded)
        self.assertTrue(parsed["delivered"])
        self.assertEqual(parsed["delivery_mode"], "auto_send")
        self.assertEqual(len(event.sent), 1)
        self.assertEqual(state["send_returns"], 1)

        # 2) Group chat with image review enabled + NSFW classifier -> BLOCKED (0 sends!)
        grp_ctx = _make_context(ScopeKind.GROUP)
        rev_owner = ImageReviewConfigurationOwner(self.runtime)
        rev_target = ConfigTarget(grp_ctx.scope.installation_id, ConfigLayer.WINDOW, grp_ctx.role_binding.role, grp_ctx.scope)
        rev_owner.write(
            rev_target,
            review_config_fields(),
            changes={f"{REVIEW_GROUP}.enable_group_nsfw_private_fallback": True},
            reset=(),
            expected_revision=0,
            observed_at=datetime.now(timezone.utc),
        )
        grp_event = _FakeEvent("qq-main:GroupMessage:group-77")
        grp_prepared = {"channel": "group", "context": grp_ctx, "event_id": "e2", "event_ref": "r2"}
        prepare_core_reply_event(grp_event, grp_prepared, authorize=_auth, application=app)
        grp_state = grp_event.get_extra(CORE_REPLY_CONTEXT_EXTRA)

        async def _nsfw_classifier(**_kw):
            return {"label": "adult_nsfw", "confidence": 0.98, "provider_id": "v-test"}

        grp_state["_group_image_review_classifier"] = _nsfw_classifier
        grp_session = CoreReplyToolSession(grp_event, grp_state, app)
        grp_result = {"state": "succeeded", "ok": True, "artifact_ids": ["imgart_2"]}
        grp_encoded = await grp_session._maybe_auto_send_generated_images(
            "image.generate", "call-2", grp_result, [self._make_fake_image()]
        )
        grp_parsed = json.loads(grp_encoded)
        self.assertFalse(grp_parsed["delivered"])
        self.assertTrue(grp_parsed["blocked_by_image_review"])
        self.assertEqual(grp_event.sent, [])

        # 3) Inspect mode enabled -> returns CallToolResult with ImageContent after auto-send
        out_owner = ImageOutputConfigurationOwner(self.runtime)
        out_target = ConfigTarget(priv_ctx.scope.installation_id, ConfigLayer.ROLE, priv_ctx.role_binding.role, bot_id=priv_ctx.scope.bot_id)
        out_owner.write(
            out_target,
            image_config_fields(),
            changes={"conversation.image_output.inspect_generated_image": True},
            reset=(),
            expected_revision=0,
            observed_at=datetime.now(timezone.utc),
        )
        res_inspect = await session._maybe_auto_send_generated_images(
            "image.generate", "call-3", {"state": "succeeded", "ok": True}, [self._make_fake_image()]
        )
        self.assertIsInstance(res_inspect, CallToolResult)
        self.assertTrue(any(isinstance(item, ImageContent) for item in res_inspect.content))

    def test_private_interrupt_mode_protects_media_by_default(self):
        self.assertEqual(PRIVATE_INTERRUPT_DEFAULTS["private_interrupt_mode"], "text_only")
        self.assertEqual(PRIVATE_INTERRUPT_MODES, frozenset(("text_only", "off", "all")))
        fields = reply_config_fields(SegmentationPolicy(), False, 0.5)
        self.assertIn("conversation.presentation.private_interrupt_mode", {f.field_id for f in fields})

        sig = asyncio.Event()
        sig.set()
        base_state = {
            "_private_input_signal": sig,
            "send_returns": 0,
            "prepared": {"event_ref": "r1", "presentation_settings": {"private_interrupt_mode": "text_only"}},
        }
        # Default text_only: media is IMMUNE, plain text is interrupted
        self.assertFalse(private_reply_interrupted(dict(base_state), has_media=True))
        self.assertTrue(private_reply_interrupted(dict(base_state), has_media=False))

        # off: neither media nor text interrupted
        off_state = {**base_state, "prepared": {"event_ref": "r2", "presentation_settings": {"private_interrupt_mode": "off"}}}
        self.assertFalse(private_reply_interrupted(dict(off_state), has_media=True))
        self.assertFalse(private_reply_interrupted(dict(off_state), has_media=False))

        # all: both interrupted
        all_state = {**base_state, "prepared": {"event_ref": "r3", "presentation_settings": {"private_interrupt_mode": "all"}}}
        self.assertTrue(private_reply_interrupted(dict(all_state), has_media=True))

    async def test_group_rule_image_request_protected_from_laya_silent_suppression(self):
        event = _FakeEvent("qq-main:GroupMessage:group-77")
        event.message_str = "给我画一张雪夜海港城音乐厅的图"
        prepared = {
            "channel": "group",
            "text": "给我画一张雪夜海港城音乐厅的图",
            "group_admission": {
                "mentioned": False,
                "semantic_review": {
                    "status": "ok",
                    "decision": {"action": "silent", "confidence": 0.9},
                    "applied": True,
                },
            },
            "group_trigger": {"has_image": False},
            "event_ref": "r-img",
            "turn_id": "t-img",
        }
        res = await prepare_core_reply_decision(event, prepared, application=NS())
        self.assertFalse(res["suppress_reply"])
        self.assertEqual(res["reason"], "explicit_image_request_protected")


class LivingMemoryAndLeanToolsTests(unittest.TestCase):
    def test_memory_configuration_ownership_fields_and_livingmemory_detection(self):
        field_ids = {f.field_id for f in memory_config_fields()}
        for name, _ in OWNERSHIP_DEFAULTS:
            self.assertIn(f"memory.{name}", field_ids)

        lm_star = NS(
            name="astrbot_plugin_livingmemory",
            module_path="data.plugins.astrbot_plugin_livingmemory.main",
            root_dir_name="astrbot_plugin_livingmemory",
            activated=True,
        )
        fake_ctx = NS(get_all_stars=lambda: [lm_star])

        # auto mode detects unmanaged LivingMemory cleanly
        status = read_memory_companion_status(fake_ctx)
        self.assertEqual(status["state"], REASON_THIRD_PARTY_UNMANAGED)
        self.assertEqual(status["external_name"], "LivingMemory")
        self.assertEqual(len(status["third_party_plugins"]), 1)

        # external_passthrough yields to LivingMemory
        ext = read_memory_ownership(fake_ctx, ownership_mode="external_passthrough")
        self.assertEqual(ext.owner, RENDER_EXTERNAL)
        self.assertEqual(ext.display_name, "LivingMemory")

        # self mode forces V2 self memory
        self_own = read_memory_ownership(fake_ctx, ownership_mode="self")
        self.assertEqual(self_own.owner, RENDER_SELF)
        self.assertEqual(self_own.reason, REASON_OWNERSHIP_SELF)

        # functional command hint directs away from hidden companion_v2_memory_query
        hint = command_instruction(
            FunctionalCommand("livingmemory", "memory"),
            memory_delegated=True,
            external_memory_name="LivingMemory",
        )
        self.assertIn("LivingMemory", hint)
        self.assertIn("recall_long_term_memory", hint)
        self.assertIn("不要调用已让位隐藏的 companion_v2_memory_query", hint)

    def test_lean_preserved_host_tools_keeps_memory_kb_and_web_and_prunes_shell(self):
        kept = [
            "astr_kb_search",
            "memory_companion_query",
            "memory_companion_remember",
            "recall_long_term_memory",
            "memorize_long_term_memory",
            "web_search_deepseek",
            "deepseek_fetch_web_page",
            "web_fetch",
            "bsk_search",
        ]
        pruned = [
            "bash",
            "python_interpreter",
            "computer_exec",
            "delete_file",
            "write_file",
        ]
        for name in kept:
            self.assertTrue(is_lean_preserved_host_tool(name), f"should preserve {name}")
        for name in pruned:
            self.assertFalse(is_lean_preserved_host_tool(name), f"should prune {name}")

    def test_validate_schedule_rejects_invalid_ownership_mode(self):
        from companion_v2.memory.configuration import validate_schedule

        base = {
            "memory.reflection_response_format": "text",
            "memory.reflection_timezone": "Asia/Shanghai",
            "memory.reflection_time": "23:50",
            "memory.ownership_mode": "auto",
        }
        validate_schedule(base)
        validate_schedule({**base, "memory.ownership_mode": "self"})
        validate_schedule({**base, "memory.ownership_mode": "external_passthrough"})
        with self.assertRaises(ValueError):
            validate_schedule({**base, "memory.ownership_mode": "typo_mode"})

    def test_inject_functional_command_passes_delegated_external_memory(self):
        from astrbot.core.provider.entities import ProviderRequest
        from astrbot_host.functional_commands import inject_functional_command_instruction

        ev = _FakeEvent("qq-main:FriendMessage:user-1")
        ev.text = "陪伴 livingmemory 旅行"
        req = ProviderRequest(system_prompt="base")
        fake_app = NS(
            memory=NS(
                context=NS(
                    delegated=lambda _ctx=None: True,
                    ownership=lambda: {"display_name": "LivingMemory"},
                )
            )
        )
        cmd = inject_functional_command_instruction(
            ev, req, channel="private", application=fake_app, context=_make_context(ScopeKind.PRIVATE)
        )
        self.assertIsNotNone(cmd)
        self.assertEqual(cmd.intent, "memory")
        injected = req.extra_user_content_parts[-1].text
        self.assertIn("LivingMemory", injected)
        self.assertIn("recall_long_term_memory", injected)
        self.assertIn("不要调用已让位隐藏的 companion_v2_memory_query", injected)

    def test_multi_session_wires_private_interrupt_mode_and_preserves_active_game_tools(self):
        src = Path(__file__).resolve().parents[1] / "astrbot_host" / "multi_session.py"
        text = src.read_text(encoding="utf-8")
        self.assertIn('segmentation_settings["private_interrupt_mode"]', text)
        # Never force static_window_tools=True globally (would block active game move/close tools).
        self.assertNotIn('"static_window_tools": True', text)

        # Verify idle turns keep invariant game.open-only surface while active rooms mount game.<kind>.*
        from astrbot_host.core_reply_tool_consolidation import GAME_OPEN_ACTION, gate_game_tools
        from astrbot_host.core_reply_tools import _OfferedTool
        from companion_v2.model_gateway.models import ToolSpec

        raw = [
            _OfferedTool(ToolSpec("game.gomoku.create", "create", "{}"), "external"),
            _OfferedTool(ToolSpec("game.gomoku.move", "move", "{}"), "external"),
            _OfferedTool(ToolSpec("game.gomoku.close", "close", "{}"), "external"),
            _OfferedTool(ToolSpec("game.gomoku.snapshot", "snap", "{}"), "external"),
        ]
        idle1 = gate_game_tools(raw, active_kinds=frozenset(), wrap_offered=_OfferedTool)
        idle2 = gate_game_tools(raw, active_kinds=frozenset(), wrap_offered=_OfferedTool)
        self.assertEqual([i.spec.action for i in idle1], [GAME_OPEN_ACTION])
        self.assertEqual([i.spec.action for i in idle1], [i.spec.action for i in idle2])

        active = gate_game_tools(raw, active_kinds=frozenset({"gomoku"}), wrap_offered=_OfferedTool)
        self.assertIn("game.gomoku.move", {i.spec.action for i in active})
        self.assertIn("game.gomoku.close", {i.spec.action for i in active})


if __name__ == "__main__":
    unittest.main()
